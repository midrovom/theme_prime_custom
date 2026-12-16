"""Direct dispatch -> operational logistics bridge. Original addons are untouched.
No new tc.guide, tc.guide.line or tc.product is created for local dispatches.
The existing operational detail remains as the stable FK for damages and evidence.
"""
import datetime
import logging
from psycopg2.errors import SerializationFailure, DeadlockDetected
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.addons.transcash_guias_api.models.destination_codes import (
    erp_destination_code, erp_destination_key, upsert_erp_destination)
from odoo.addons.transcash_guias_api.models.date_bridge import date_as_odoo_utc
from odoo.addons.transcash_guias_api.models.fiscal_identity import fiscal_variants
from .config import OP, SUP, ADM, require
from .dispatch import validated
from . import logic

_logger = logging.getLogger(__name__)


def local_mode(env, company_id):
    return bool(env['radis.dispatch.config'].sudo().with_context(active_test=False).search_count([
        ('company_id', '=', company_id), ('logistics_source', '=', 'dispatch')]))


class DispatchDirectLogistics(models.Model):
    _inherit = 'radis.dispatch'

    local_publication_state = fields.Selection([('pending', 'Pendiente de publicación local'),
        ('error', 'Revisar publicación local'), ('published', 'Publicada en Logística')],
        default='pending', copy=False, index=True, readonly=True)
    local_publication_error = fields.Text('Incidencia de publicación local', copy=False, readonly=True)
    local_publication_retry = fields.Datetime(copy=False, index=True, readonly=True)
    local_reference_response = fields.Json('Referencias ERP conciliadas', copy=False, groups=SUP, readonly=True)
    local_guide_ids = fields.One2many('transcash.guia', 'radis_dispatch_id', groups=OP)
    picked_summary = fields.Char('En esta salida', compute='_unit_summaries')
    pending_summary = fields.Char('Pendiente ERP (registro)', compute='_unit_summaries')

    @api.depends('line_ids.picked', 'line_ids.pending', 'line_ids.unit', 'line_ids.outgoing_summary', 'line_ids.pending_summary')
    def _unit_summaries(self):
        for d in self:
            # A single product can be shown with its exact packaging breakdown.
            # Never sum pallets/cases/plates of different SKUs.
            if len(d.line_ids) == 1:
                d.picked_summary = d.line_ids.outgoing_summary
                d.pending_summary = d.line_ids.pending_summary
                continue
            def summary(field):
                sums = {}
                for line in d.line_ids:
                    unit = line.unit or 'unidad'
                    sums[unit] = sums.get(unit, 0) + line[field]
                return ' / '.join('%s %s' % (format(n, '.6f').rstrip('0').rstrip('.'), 'm²' if u == 'm2' else u)
                                  for u, n in sorted(sums.items()) if n) or '0'
            d.picked_summary = summary('picked')
            d.pending_summary = summary('pending')

    def _partner_service(self):
        self.ensure_one()
        # Use the actual identity resolver from Logística, without creating a staging row.
        return self.env['tc.guide'].sudo().with_company(self.company_id).new({'company_id': self.company_id.id})

    def _prepare_local_identity(self):
        self.ensure_one()
        if not self.local_source:
            return
        if not self.env.su:
            raise AccessError(_('Solo el servicio interno puede homologar identidades.'))
        if not (self.customer_code or '').strip():
            raise UserError(_('Se requiere el código del cliente ERP antes de emitir la guía.'))
        if not erp_destination_code(self.destination_code):
            raise UserError(_('Se requiere el código de destino logístico del ERP.'))
        # Same transaction lock/order as the original guide importer.
        self.env.cr.execute('SELECT id FROM res_company WHERE id=%s FOR UPDATE', (self.company_id.id,))
        service = self._partner_service()
        partner, note = service._upsert_contact('recipient', self.customer_name,
            tax=self.customer_id_number, code=self.customer_code or '', street=self.destination)
        if not partner or not partner.active:
            raise UserError(note or _('No se pudo homologar el cliente en Contactos.'))
        if self.customer_partner_id and self.customer_partner_id != partner:
            raise UserError(_('La identidad del cliente cambió. Revise la preparación antes de confirmar.'))
        # Do not auto-create an inventory product; share the existing exact SKU.
        Product = self.env['product.product'].sudo().with_company(self.company_id).with_context(active_test=False)
        for line in self.line_ids:
            if not line.pending and not line.picked:
                continue
            matches = Product.search([('default_code', '=', line.sku),
                                      ('company_id', 'in', [False, self.company_id.id])], limit=2)
            if len(matches) != 1 or not matches.active:
                raise UserError(_('SKU %s ausente, archivado o duplicado en el catálogo Odoo.') % line.sku)
            if line.product_id and line.product_id != matches:
                raise UserError(_('Cambió la identidad del SKU %s.') % line.sku)
            if not line.product_id:
                line.write({'product_id': matches.id})
        self.write({'customer_partner_id': partner.id})

    def _check_local_detail(self, detail):
        self.ensure_one()
        customer = detail['cliente']
        if (erp_destination_key(customer.get('destino_codigo')) != erp_destination_key(self.destination_code)
                or (customer.get('codigo') or '') != (self.customer_code or '')
                or customer['nombre'] != self.customer_name):
            raise UserError(_('Cambió el cliente o el código de destino. Revise antes de reservar una guía.'))
        by_line = {l['linea_id']: l for l in detail['productos']}
        for line in self.line_ids.filtered(lambda l: l.picked > 0):
            current = by_line.get(line.line_key, {})
            if not current.get('unidad_informada') or current.get('unidad') != line.unit:
                raise UserError(_('Unidad de la línea %s cambió o no fue informada.') % line.sku)

    def _local_partners(self, data):
        self.ensure_one()
        service = self._partner_service()
        carrier, note = service._resolve_transport_partner(data['transportista']['nombre'], data['transportista']['identificacion'])
        if not carrier:
            raise UserError(note or _('Transportista sin contacto fiscal válido.'))
        driver, note = service._upsert_contact('driver', data['chofer']['nombre'], tax=data['chofer']['identificacion'])
        if not driver:
            raise UserError(note or _('Chofer sin contacto fiscal válido.'))
        # Do not create accounts/passwords or grant groups. The existing portal directory controls access.
        regs = self.env['transcash.chofer'].sudo().search([
            ('company_id', '=', self.company_id.id), ('activo', '=', True),
            ('usuario_id.partner_id', '=', driver.id)])
        users = regs.usuario_id.filtered(lambda u: u.active and u.share and
            u.has_group('base.group_portal') and u.has_group('logistica_transcash.group_transcash_chofer'))
        return carrier, driver, users if len(users) == 1 else self.env['res.users'].browse()

    def _prepare_local_transport(self):
        """Validate transport, destination and issuer before consuming a sequence."""
        self.ensure_one()
        data = (self.payload or {}).get('guia_remision') or {}
        if not data:
            raise UserError(_('Faltan datos del lote de transporte.'))
        sender = self.company_id.partner_id
        if not (fiscal_variants(sender.vat) & fiscal_variants(data['localidad']['ruc'])):
            raise UserError(_('El RUC de la compañía Odoo no coincide con el emisor de la guía.'))
        destination = upsert_erp_destination(self.env, self.company_id.id, self.destination_code, self.city)
        if not destination or not destination.active:
            raise UserError(_('Destino no homologado o inactivo.'))
        self._local_partners(data)

    def _publish_local_one(self):
        self.ensure_one()
        if not self.env.su:
            raise AccessError(_('Publicación reservada al servicio interno.'))
        if not self.local_source or self.state != 'confirmed' or not self.guide_number or not self.access_key:
            raise UserError(_('Solo se publican despachos locales confirmados por ERP.'))
        self.env.cr.execute('SELECT id FROM radis_dispatch WHERE id=%s FOR UPDATE', (self.id,))
        self.invalidate_recordset()
        Guide = self.env['transcash.guia'].sudo().with_company(self.company_id)
        existing = Guide.search([('radis_dispatch_id', '=', self.id)], limit=2)
        if existing:
            if (len(existing) != 1 or existing.company_id != self.company_id or
                    existing.name != self.guide_number or existing.numero_documento != self.invoice_number):
                raise UserError(_('La guía vinculada no coincide con el despacho.'))
            # A retry must never modify a trip, evidence, lines, partner or status.
            self.write({'local_publication_state': 'published', 'local_publication_error': False, 'local_publication_retry': False})
            return existing
        self.env.cr.execute('SELECT id FROM res_company WHERE id=%s FOR UPDATE', (self.company_id.id,))
        picked = self.line_ids.filtered(lambda l: l.picked > 0)
        response = self.local_reference_response or self.erp_result or {}
        external, line_map = validated(logic.confirmed_references, response, picked.mapped('line_key'))
        if self.erp_guide_external_id and external != self.erp_guide_external_id:
            raise UserError(_('Identificador de guía ERP inconsistente.'))
        domain = [('company_id', '=', self.company_id.id), '|', ('name', '=', self.guide_number), ('external_id_erp', '=', external)]
        if Guide.search_count(domain):
            raise UserError(_('Ya existe una guía logística con este número o ID. Revise el histórico; no se duplicará.'))
        if self.env['tc.guide'].sudo().search_count([('company_id', '=', self.company_id.id), '|',
                ('name', '=', self.guide_number), ('external_id', '=', external)]):
            raise UserError(_('La guía ya existe en importaciones históricas. Requiere conciliación manual.'))
        if not self.customer_partner_id or not self.customer_partner_id.active:
            raise UserError(_('El cliente homologado no está disponible.'))
        data = (self.payload or {}).get('guia_remision') or {}
        if not data or data.get('clave_acceso') != self.access_key:
            raise UserError(_('Faltan datos congelados de la guía confirmada.'))
        if not picked or any(not l.product_id for l in picked):
            raise UserError(_('Existen productos sin vínculo al catálogo Odoo.'))
        # Confirm product identity from the original prepared lines; no name-based matching.
        if any(l.product_id.company_id and l.product_id.company_id != self.company_id for l in picked):
            raise UserError(_('Producto vinculado a otra compañía.'))
        destination = upsert_erp_destination(self.env, self.company_id.id, self.destination_code, self.city)
        if not destination or not destination.active:
            raise UserError(_('Destino no homologado o inactivo.'))
        carrier, driver, user = self._local_partners(data)
        sender = self.company_id.partner_id
        if not (fiscal_variants(sender.vat) & fiscal_variants(data['localidad']['ruc'])):
            raise UserError(_('El RUC de la compañía Odoo no coincide con el emisor de la guía.'))
        tz = self.company_id.partner_id.tz or 'America/Guayaquil'
        vals = dict(radis_dispatch_id=self.id, company_id=self.company_id.id, name=self.guide_number,
            external_id_erp=external, tipo_documento='FA', numero_documento=self.invoice_number,
            estado_erp='confirmed', ultima_sync=fields.Datetime.now(),
            remitente_id=sender.id, destinatario_id=self.customer_partner_id.id,
            proveedor_id=carrier.id, chofer_contacto_id=driver.id, chofer_usuario_id=user.id or False,
            ruc_chofer=data['chofer']['identificacion'], placa=data['vehiculo']['placa'],
            bodega_usuario_id=self.owner_id.id, origen=data['direccion_origen'],
            destino=destination.codigo, destino_codigo=destination.codigo, destino_id=destination.id,
            destino_ciudad=self.city, direccion_destino_erp=self.destination,
            fecha_inicio_traslado=date_as_odoo_utc(data['fecha_inicio'],tz),
            fecha_fin_traslado=date_as_odoo_utc(data['fecha_fin'],tz),
            fecha_prevista=date_as_odoo_utc(data['fecha_fin'],tz),
            descripcion_carga=', '.join(picked.mapped('description'))[:4000])
        guide = Guide.create(vals)
        Line = self.env['transcash.guia.linea'].sudo().with_company(self.company_id)
        Line.create([dict(guia_id=guide.id, radis_dispatch_line_id=l.id, product_id=l.product_id.id,
            external_line_id=line_map[l.line_key], codigo=l.sku, producto=l.description,
            cantidad=l.picked, unidad=l.unit or 'unidad', vigente_erp=True,
            peso_kg=l.picked if l.unit=='kg' else 0.0,
            cajas_info=l.picked if l.unit=='caja' else 0.0,
            pallets_info=l.picked if l.unit=='pallet' else 0.0) for l in picked])
        # Preserve contact traceability; only use existing Portal accounts, never create credentials.
        service = self._partner_service()
        for partner, role in ((carrier, 'supplier'), (self.customer_partner_id, 'recipient')):
            if role == 'supplier' and ' '.join((partner.name or '').upper().split()) in ('TRANSPORTE PROPORCIONADO POR CLIENTE','TRANSPORTE PROPORCIONADO POR EL CLIENTE'):
                continue
            accounts = self.env['res.users'].sudo().search([('partner_id','=',partner.id),('active','=',True),('share','=',True)],limit=2)
            if len(accounts)==1 and accounts.has_group('base.group_portal') and not accounts.has_group('logistica_transcash.group_transcash_chofer'):
                incompatible = 'logistica_transcash.group_transcash_cliente' if role=='supplier' else 'logistica_transcash.group_transcash_transportista'
                if not accounts.has_group(incompatible):
                    service._tc_register_pending_access(accounts, self.company_id, role)
        self.write({'local_publication_state': 'published', 'local_publication_error': False, 'local_publication_retry': False})
        guide._track_event('Guía registrada desde Despachos Odoo', self.name, publico_cliente=False)
        self._event('Guía publicada directamente en Logística: '+guide.name)
        return guide

    def _publish_safe_local(self):
        self.ensure_one()
        try:
            with self.env.cr.savepoint():
                return self._publish_local_one()
        except (SerializationFailure, DeadlockDetected):
            raise
        except Exception as exc:
            _logger.exception('Publicación local fallida, despacho %s', self.id)
            self.invalidate_recordset()
            self.write({'local_publication_state': 'error', 'local_publication_error': str(exc)[:1500],
                        'local_publication_retry': fields.Datetime.now()+datetime.timedelta(minutes=15)})
            return self.env['transcash.guia'].browse()

    def _accept_result(self, response):
        result = super()._accept_result(response)
        if result and self.state == 'confirmed' and self.local_source:
            self._publish_safe_local()
        return result

    def action_publish_local(self):
        self._guard(supervisor=True)
        if not self.local_source or self.state != 'confirmed':
            raise UserError(_('El despacho no corresponde al flujo local confirmado.'))
        self.sudo().with_company(self.company_id)._publish_safe_local()
        return {'type': 'ir.actions.client', 'tag': 'reload'}

    def action_recover_local_references(self):
        self._guard(supervisor=True)
        self._lock()
        if not self.local_source or self.state != 'confirmed' or self.sudo().local_guide_ids:
            raise UserError(_('Solo puede conciliar referencias de un despacho confirmado aún no publicado.'))
        result = self._cfg()._request('despachos/estado', {'idempotencia':self.uid})
        if (result.get('idempotencia') != self.uid or result.get('clave_acceso') != self.access_key
                or result.get('despacho_erp') != self.erp_dispatch_id):
            raise UserError(_('La consulta no corresponde al despacho confirmado.'))
        external, mapping = validated(logic.confirmed_references, result, self.line_ids.filtered(lambda l:l.picked>0).mapped('line_key'))
        if self.erp_guide_external_id and external != self.erp_guide_external_id:
            raise UserError(_('La consulta devolvió otra identidad de guía.'))
        self.sudo().write({'erp_guide_external_id':external,'local_reference_response':result})
        self._event('Referencias de guía conciliadas mediante consulta de estado, sin registrar otra salida')
        self.sudo().with_company(self.company_id)._publish_safe_local()
        return {'type':'ir.actions.client','tag':'reload'}

    @api.model
    def _cron_publish_local(self):
        self.env.cr.execute('''SELECT id FROM radis_dispatch
            WHERE local_source AND state='confirmed' AND COALESCE(local_publication_state,'pending') != 'published'
            AND (local_publication_retry IS NULL OR local_publication_retry <= (now() AT TIME ZONE 'UTC'))
            ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED''')
        row = self.env.cr.fetchone()
        if row:
            d = self.sudo().browse(row[0])
            d.with_company(d.company_id)._publish_safe_local()
        self.env.cr.execute('''SELECT count(*) FROM radis_dispatch WHERE local_source AND state='confirmed'
            AND COALESCE(local_publication_state,'pending') != 'published'
            AND (local_publication_retry IS NULL OR local_publication_retry <= (now() AT TIME ZONE 'UTC'))''')
        self.env['ir.cron']._notify_progress(done=1 if row else 0, remaining=self.env.cr.fetchone()[0])


class DirectOperationalGuide(models.Model):
    _inherit = 'transcash.guia'
    radis_dispatch_id = fields.Many2one('radis.dispatch', string='Despacho origen', index=True,
        ondelete='restrict', readonly=True, copy=False, groups=OP)
    radis_origin = fields.Selection([('erp','Histórico ERP / manual'),('dispatch','Despachos Odoo')],
        string='Origen de guía', compute='_compute_radis_origin')
    _sql_constraints = [('radis_dispatch_unique', 'unique(radis_dispatch_id)', 'El despacho ya tiene una guía logística.')]

    @api.depends('radis_dispatch_id')
    def _compute_radis_origin(self):
        for guide in self:
            guide.radis_origin = 'dispatch' if guide.sudo().radis_dispatch_id else 'erp'

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and any(v.get('radis_dispatch_id') for v in vals_list):
            raise AccessError(_('Solo Despachos crea guías de origen local.'))
        return super().create(vals_list)

    def write(self, vals):
        if 'radis_dispatch_id' in vals:
            raise AccessError(_('No se modifica el vínculo de origen.'))
        # Never replace invoice, recipient or guide identity in operational workflow.
        if {'name','company_id','external_id_erp','numero_documento','tipo_documento','destinatario_id','remitente_id','linea_ids'} & set(vals):
            if any(g.sudo().radis_dispatch_id for g in self):
                raise UserError(_('La identidad y el detalle de la guía local proceden del despacho confirmado.'))
        return super().write(vals)

    def unlink(self):
        if any(g.sudo().radis_dispatch_id for g in self):
            raise UserError(_('No se elimina una guía de despacho confirmado.'))
        return super().unlink()

    @api.model
    def action_sync_now(self):
        if not local_mode(self.env, self.env.company.id):
            return super().action_sync_now()
        if not (self.env.su or self.env.user.has_group('logistica_transcash.group_logistica_manager')):
            raise AccessError(_('Solo Logística puede verificar publicaciones.'))
        pending = self.env['radis.dispatch'].sudo().search([('company_id','=',self.env.company.id),
            ('local_source','=',True),('state','=','confirmed'),('local_publication_state','!=','published')],limit=100)
        # Manual action schedules the retry; it does not hold the UI or call ERP.
        pending.write({'local_publication_retry':False})
        return {'type':'ir.actions.client','tag':'display_notification','params':{
            'title':_('Guías desde Despachos Odoo'), 'message':_('%s publicaciones locales pendientes habilitadas para revisión. No se consultó el ERP.') % len(pending), 'type':'info','sticky':False}}

    @api.model
    def sync_payload(self, payload):
        if local_mode(self.env, self.env.company.id):
            raise UserError(_('Importación legacy desactivada para la compañía; use Despachos Odoo.'))
        return super().sync_payload(payload)

    @api.model
    def cron_sync_erp(self):
        if local_mode(self.env, self.env.company.id):
            return
        return super().cron_sync_erp()


class OperationalLineProduct(models.Model):
    _inherit = 'transcash.guia.linea'
    # Preserve the exact dispatch quantity when publishing the operational guide.
    cantidad = fields.Float(digits=(18,6))
    product_id = fields.Many2one('product.product', string='Producto Odoo', ondelete='restrict', index=True,
        readonly=True, groups='base.group_user')
    radis_dispatch_line_id = fields.Many2one('radis.dispatch.line', string='Renglón de despacho', ondelete='restrict',
        readonly=True, copy=False, index=True, groups=OP)
    _sql_constraints = [('radis_dispatch_line_unique', 'unique(radis_dispatch_line_id)', 'Renglón de despacho ya publicado.')]

    @api.constrains('radis_dispatch_line_id','product_id','guia_id','cantidad','unidad')
    def _check_radis_line(self):
        for ln in self.sudo():
            source = ln.radis_dispatch_line_id
            if ln.guia_id.radis_dispatch_id and (not source or source.dispatch_id != ln.guia_id.radis_dispatch_id or
                    source.product_id != ln.product_id or source.picked != ln.cantidad or source.unit != ln.unidad):
                raise ValidationError(_('El detalle operativo debe corresponder al renglón confirmado.'))
            if ln.product_id and ln.product_id.company_id and ln.product_id.company_id != ln.guia_id.company_id:
                raise ValidationError(_('El producto no corresponde a la compañía de la guía.'))
            if source and not ln.guia_id.radis_dispatch_id:
                raise ValidationError(_('Renglón vinculado a guía sin despacho.'))

    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and any(v.get('radis_dispatch_line_id') for v in vals_list):
            raise AccessError(_('Solo Despachos publica el detalle.'))
        return super().create(vals_list)

    def write(self, vals):
        protected = {'guia_id','radis_dispatch_line_id','product_id','external_line_id','codigo','producto','cantidad','unidad','vigente_erp'}
        if protected & set(vals) and any(l.sudo().radis_dispatch_line_id for l in self):
            raise UserError(_('El producto y cantidad de esta guía son históricos del despacho.'))
        if 'radis_dispatch_line_id' in vals and not self.env.su:
            raise AccessError(_('No se modifica el origen del detalle.'))
        return super().write(vals)

    def unlink(self):
        if any(l.sudo().radis_dispatch_line_id for l in self):
            raise UserError(_('No se elimina el detalle de un despacho confirmado.'))
        return super().unlink()


class LegacySyncCutover(models.Model):
    _inherit = 'tc.guide.sync'

    @api.model
    def sync_from_api(self, company_id):
        if local_mode(self.env, company_id):
            raise UserError(_('Esta compañía recibe nuevas guías desde Despachos Odoo; importación ERP desactivada.'))
        return super().sync_from_api(company_id)

    def _commercial_api_response(self, company_id):
        if local_mode(self.env, company_id):
            raise UserError(_('La auditoría por getguiaslogistica es histórica. Los productos nuevos se consultan en el catálogo Odoo.'))
        return super()._commercial_api_response(company_id)

    @api.model
    def _import_one(self, data, company_id):
        if local_mode(self.env, company_id):
            raise UserError(_('No se importan nuevas guías ERP después del corte a Despachos.'))
        return super()._import_one(data, company_id)


class LegacyGuideGuard(models.Model):
    _inherit = 'tc.guide'

    def _publish_one(self):
        self.ensure_one()
        # Preserve historical reconciliation, but never publish over a local guide,
        # even if the company later re-enables legacy imports.
        if self.env['radis.dispatch'].sudo().search_count([('company_id','=',self.company_id.id),
                ('local_source','=',True), '|', ('guide_number','=',self.name), ('erp_guide_external_id','=',self.external_id)]):
            raise UserError(_('Esta numeración corresponde a Despachos Odoo; no se republica desde el histórico ERP.'))
        return super()._publish_one()


class DriverDirectoryLocal(models.Model):
    _inherit = 'res.partner'

    def _tc_driver_partner_ids(self):
        ids = super()._tc_driver_partner_ids()
        guides = self.env['transcash.guia'].sudo().search([('company_id','in',self.env.companies.ids),
            ('radis_dispatch_id','!=',False),('chofer_contacto_id','!=',False)])
        return ids | set(guides.chofer_contacto_id.ids)


class LegacyApiWizardLocal(models.TransientModel):
    _inherit = 'transcash.api.wizard'

    def action_test(self):
        self.ensure_one()
        self._check_manager()
        if local_mode(self.env, self.env.company.id):
            return {'type':'ir.actions.client','tag':'display_notification','params':{
                'title':_('Origen: Despachos Odoo'), 'message':_('La importación de guías ERP está desactivada para esta compañía.'), 'type':'info'}}
        return super().action_test()


class DamageProductLink(models.Model):
    _inherit = 'transcash.rotura'
    product_id = fields.Many2one(related='linea_id.product_id', string='Producto Odoo', readonly=True, groups='base.group_user')


class CreditLineProductLink(models.Model):
    _inherit = 'transcash.nota.credito.linea'
    product_id = fields.Many2one(related='linea_guia_id.product_id', string='Producto Odoo', readonly=True, groups='base.group_user')


class CreditRequestCustomerGuard(models.Model):
    _inherit = 'transcash.nota.credito'

    def action_send(self):
        self.ensure_one()
        self.check_access('read')
        if self.guia_id.sudo().radis_dispatch_id:
            d = self.guia_id.sudo().radis_dispatch_id
            if not d.customer_code or self.guia_id.destinatario_id.ref != d.customer_code:
                raise UserError(_('El código de cliente del contacto no coincide con el de la factura ERP. Revise la homologación antes de enviar la nota de crédito.'))
        return super().action_send()


class ERPConfigCutover(models.Model):
    _inherit = 'radis.dispatch.config'

    def write(self, vals):
        if 'logistics_source' in vals:
            require(self.env, ADM)
            for cfg in self:
                if cfg.logistics_source == vals['logistics_source']:
                    continue
                self.env.cr.execute('SELECT id FROM res_company WHERE id=%s FOR UPDATE', (cfg.company_id.id,))
                Dispatch = self.env['radis.dispatch'].sudo().with_company(cfg.company_id)
                domain = [('company_id','=',cfg.company_id.id)]
                if vals['logistics_source'] == 'dispatch':
                    if Dispatch.search_count(domain + [('local_source','=',False),
                            ('state','in',['preparing','ready','queued','validated','review','reserved','uncertain','rejected'])]):
                        raise UserError(_('Cierre o confirme las preparaciones anteriores antes de cambiar el origen de guías.'))
                    historical = Dispatch.search(domain + [('local_source','=',False),('state','=','confirmed')])
                    for d in historical:
                        stage, status = d._find_logistics_stage()
                        if not stage or not stage.operational_guide_id:
                            raise UserError(_('Aún existe un despacho anterior no publicado en Logística: %s. Complete la última sincronización ERP antes del corte.') % d.name)
                elif Dispatch.search_count(domain + [('local_source','=',True)]):
                    raise UserError(_('Ya existen despachos de origen local. No reactive la importación ERP sin un plan de conciliación y revisión técnica.'))
        return super().write(vals)
