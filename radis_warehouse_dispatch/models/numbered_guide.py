"""Generación local y envío explícito de guías numeradas por Odoo."""
from odoo import api, fields, models, _
from odoo.exceptions import UserError
from .config import require, SUP
from .dispatch import validated
from .planning import company_lock
from .workflow import local_today
from . import guide_numbers, logic


class NumberedDispatch(models.Model):
    _inherit = 'radis.dispatch'

    can_send_guide = fields.Boolean(compute='_compute_can_send_guide')

    @api.depends_context('company', 'uid')
    @api.depends('company_id', 'state', 'numbered_in_odoo')
    def _compute_can_send_guide(self):
        active = self.env.company
        enabled = self.env.user.has_group(SUP) and self.env['radis.dispatch.config'].sudo().search_count([
            ('company_id', '=', active.id), ('active', '=', True), ('api_ready', '=', True)])
        for d in self:
            d.can_send_guide = bool(enabled and d.company_id == active and d.numbered_in_odoo and d.state == 'ready')

    @api.model
    def _guide_floor(self, loc):
        """Include committed numbers, cancellations and historical ERP reservations."""
        series = validated(guide_numbers.series_key, loc)
        self.flush_model(['numbering_sequence','numbering_series','guide_number','batch_id','numbered_in_odoo'])
        self.env['radis.dispatch.batch'].flush_model(['frozen'])
        self.env.cr.execute("""
            SELECT GREATEST(
                COALESCE((SELECT last_number FROM radis_dispatch_guide_counter WHERE series=%s), 0),
                COALESCE((SELECT MAX(numbering_sequence) FROM radis_dispatch WHERE numbering_series=%s), 0),
                COALESCE((SELECT MAX(RIGHT(d.guide_number,9)::int)
                    FROM radis_dispatch d JOIN radis_dispatch_batch b ON b.id=d.batch_id
                    WHERE d.numbered_in_odoo IS NOT TRUE AND d.guide_number ~ %s
                      AND b.frozen->'localidad'->>'ruc'=%s
                      AND b.frozen->'localidad'->>'ambiente'=%s), 0)
            )
        """, (series, series, '^%s-%s-[0-9]{9}$' % (loc['establecimiento'],loc['punto_emision']),
              loc['ruc'],loc['ambiente']))
        return self.env.cr.fetchone()[0]

    @api.model
    def _starting_guide_floor(self, loc):
        """Never allow an earlier ERP reservation job to compete for this series."""
        self.flush_model(['state','batch_id','numbered_in_odoo','reservation'])
        self.env.cr.execute("""
            SELECT 1 FROM radis_dispatch d JOIN radis_dispatch_batch b ON b.id=d.batch_id
            WHERE d.numbered_in_odoo IS NOT TRUE AND d.state IN ('queued','validated','uncertain','review')
              AND COALESCE(d.reservation,'')='' AND b.establishment=%s AND b.emission_point=%s
              AND b.frozen->'localidad'->>'ruc'=%s AND b.frozen->'localidad'->>'ambiente'=%s LIMIT 1
        """, (loc['establecimiento'],loc['punto_emision'],loc['ruc'],loc['ambiente']))
        if self.env.cr.fetchone():
            raise UserError(_('Resuelva el lote anterior que aún puede reservar números en RADIS para esta serie.'))
        return self._guide_floor(loc)

    @api.model
    def _allocate_guide_numbers(self, loc, count, floor=None):
        # The authoritative high-water mark is locked and advanced by the
        # atomic upsert on every call. Historical rows need only one scan.
        if floor is None:
            floor = self._starting_guide_floor(loc)
        numbers = validated(guide_numbers.allocate, self.env.cr, loc, floor, count)
        names = [guide_numbers.formatted(loc, n) for n in numbers]
        # Logística keys imported guides by company and formatted number.
        if loc['ambiente'] == '2':
            domain = [('company_id','=',self.env.company.id), ('name','in',names)]
            for model in ('transcash.guia','tc.guide'):
                if self.env[model].sudo().search_count(domain):
                    raise UserError(_('Una de estas guías ya figura en Logística. Revise el último número de la serie en RADIS.'))
        return numbers

    def _check_before_numbering(self, cfg):
        self.ensure_one()
        if self.company_id != cfg.company_id or self.company_code != cfg.company_code:
            raise UserError(_('Revise la empresa de esta salida antes de generar la guía.'))
        if self.state != 'ready' or self.guide_number or self.reservation or self.batch_id or self.access_key:
            raise UserError(_('La salida ya tiene guía o está en proceso. Abra la salida para revisarla.'))
        if cfg.logistics_source == 'dispatch' and not self.local_source:
            raise UserError(_('Preparación anterior al cambio de origen logístico. Revise la salida.'))
        detail = self._refresh(complete=True)
        client = detail['cliente']
        if (detail['numero_factura'] != self.invoice_number or
                detail['fecha'] != fields.Date.to_string(self.invoice_date) or
                (detail['clave_factura'] or '') != (self.invoice_key or '') or
                client['identificacion'] != self.customer_id_number or client['nombre'] != self.customer_name or
                client['direccion'] != self.destination):
            raise UserError(_('El documento o el destino de %s cambió. Revise la preparación.') % self.name)
        if self.pick_order_id:
            keys = {l.line_key for l in self.line_ids if l.picked}
            lines = self.pick_order_id.line_ids.filtered(lambda l: l.line_key in keys)
            if len(lines) != len(keys):
                raise UserError(_('Hay productos sin correspondencia con la preparación.'))
            by = {item['linea_id']:item for item in detail['productos']}
            for line in lines:
                self.pick_order_id._check_cached(line, by=by)
        if self.local_source:
            self._check_local_detail(detail)

    def _number_guide(self, batch, frozen, n):
        self.ensure_one()
        loc = frozen['localidad']
        seq = '%09d' % n
        name = guide_numbers.formatted(loc, n)
        numeric = logic.numeric_code(self.uid)
        key = validated(logic.access_key, batch.issue_date, loc['ruc'], loc['ambiente'],
                        loc['establecimiento'], loc['punto_emision'], seq, numeric)
        guide = dict(frozen, numeracion='odoo', secuencial=seq, numero=name,
                     clave_acceso=key, codigo_numerico=numeric, tipo_emision='1',
                     direccion_destino=self.destination,
                     destinatario={'nombre': self.customer_name, 'identificacion': self.customer_id_number},
                     documento_sustento={'tipo':'01', 'numero':self.invoice_number,
                       'fecha':fields.Date.to_string(self.invoice_date), 'clave_acceso':self.invoice_key or ''})
        if self.local_source:
            guide['destinatario']['codigo'] = self.customer_code or ''
            guide['destino_codigo'] = self.destination_code
        payload = dict(self._identity(), idempotencia=self.uid, despacho=self.name, usuario=self.owner_id.login,
                       generado_por=self.env.user.login,
                       productos=[{k:v for k,v in line.items() if k!='requiere_serie'}
                                  for line in self._picks() if line['cantidad']], guia_remision=guide)
        # Keep 'ready' so partial-output balances and serial holds stay in force.
        print_data = self.sudo()._guide_print_snapshot(payload)
        self.sudo().write({'numbered_in_odoo':True, 'numbering_sequence':n, 'guide_print_data':print_data,
            'numbering_series':guide_numbers.series_key(loc), 'guide_number':name, 'access_key':key,
            'batch_id':batch.id, 'payload':payload, 'retry_at':False, 'last_error':False})
        self._event(_('Guía %s generada en Odoo. Último ERP %s. Pendiente de envío.') %
                    (name, loc['ultimo_secuencial']))

    def _assert_local_guides(self):
        require(self.env, SUP)
        self.check_access('read')
        if not self or len(self)>100:
            raise UserError(_('Seleccione de 1 a 100 guías generadas.'))
        for d in self:
            d._guard(supervisor=True)
            if (not d.numbered_in_odoo or d.state not in ('ready','review','queued','validated','uncertain')
                    or not d.guide_number or not d.access_key or d.reservation or d.erp_dispatch_id):
                raise UserError(_('Esta salida no tiene una guía de Odoo pendiente de registro.'))
            d.sudo()._check_frozen_number()

    def _check_frozen_number(self):
        self.ensure_one()
        g = (self.payload or {}).get('guia_remision', {})
        loc = self.batch_id.frozen['localidad']
        expected_key = validated(logic.access_key, self.batch_id.issue_date, loc['ruc'], loc['ambiente'],
                                 loc['establecimiento'], loc['punto_emision'], '%09d' % self.numbering_sequence,
                                 logic.numeric_code(self.uid))
        if (not self.numbered_in_odoo or self.reservation or not self.guide_number or not self.access_key
                or g.get('numeracion')!='odoo' or self.numbering_series != validated(guide_numbers.series_key, loc)
                or self.guide_number != validated(guide_numbers.formatted, loc, self.numbering_sequence)
                or g.get('numero') != self.guide_number or g.get('clave_acceso') != self.access_key or self.access_key != expected_key
                or g.get('secuencial') != '%09d' % self.numbering_sequence or g.get('localidad') != loc
                or self.payload.get('idempotencia') != self.uid):
            raise UserError(_('El número o la clave no coincide con la guía original. Revise la salida.'))

    def action_print_local_guide(self):
        self._assert_local_guides()
        return self.env.ref('radis_warehouse_dispatch.action_numbered_guide').report_action(self)

    def action_send_generated(self):
        require(self.env, SUP)
        self.check_access('read')
        if not self or len(self)>100:
            raise UserError(_('Seleccione de 1 a 100 guías.'))
        docs = self.sorted('id')
        for d in docs:
            d._guard(supervisor=True)
        company_lock(self.env, self.env.company)
        for d in docs:
            d._lock()
        docs._assert_local_guides()
        cfg = self.env['radis.dispatch.config']._for_company(self.env.company)
        cfg._check_final_services(any(l.requires_serial and l.picked for d in docs for l in d.line_ids), numbered=True)
        seen = set()
        for d in docs:
            if d.state != 'ready' or d.company_code != cfg.company_code:
                raise UserError(_('Solo se pueden enviar guías locales pendientes de esta empresa.'))
            loc = d.batch_id.frozen['localidad']
            if validated(guide_numbers.issuer, d.company_id.vat) != loc['ruc']:
                raise UserError(_('El RUC de la compañía cambió. Revise la guía.'))
            if d.batch_id.start_date > local_today():
                raise UserError(_('Revise la fecha de traslado antes de enviar la guía.'))
            key = (d.control_id.id, d.document_id)
            if key in seen:
                raise UserError(_('Envíe una salida por documento y bodega a la vez.'))
            seen.add(key)
            if d.pick_order_id:
                d.pick_order_id._assert_output_resolved()
                if d.pick_order_id.dispatch_ids.filtered(lambda x: x.state=='preparing'):
                    raise UserError(_('Resuelva primero la preparación abierta de este documento.'))
        for d in docs:
            payload = dict(d.sudo().payload, confirmado_por=self.env.user.login)
            d.sudo().write({'state':'queued','payload':payload,'retry_at':False,'last_error':False})
            d._event(_('Guía %s en cola para registro ERP con el número de Odoo.') % d.guide_number)
        return {'type':'ir.actions.client', 'tag':'reload'}

    def action_void_generated(self):
        self.ensure_one()
        self._guard(supervisor=True)
        company_lock(self.env, self.env.company)
        self._lock()
        self._assert_local_guides()
        if self.state not in ('ready','review'):
            raise UserError(_('No se puede descartar una guía enviada o en proceso de registro.'))
        self.sudo().write({'state':'cancelled'})
        self.line_ids.serial_ids.sudo().write({'active_hold':False})
        self._event(_('Guía local descartada antes del envío. El número %s no se reutilizará.') % self.guide_number)
        if self.pick_order_id:
            self.pick_order_id.action_restore(self.id)
        return self.action_form()


class NumberedBatch(models.Model):
    _inherit = 'radis.dispatch.batch'

    local_count = fields.Integer('Guías por enviar', compute='_compute_local_count')
    can_send_guide = fields.Boolean(compute='_compute_local_count')

    @api.depends_context('company','uid')
    @api.depends('dispatch_ids.state','dispatch_ids.numbered_in_odoo','dispatch_ids.can_send_guide')
    def _compute_local_count(self):
        for b in self:
            local = b.dispatch_ids.filtered(lambda d: d.numbered_in_odoo and d.state=='ready')
            b.local_count = len(local)
            b.can_send_guide = bool(local and local[0].can_send_guide)

    def action_print_local_batch(self):
        self._guard()
        return self.dispatch_ids.filtered(lambda d: d.numbered_in_odoo and d.state=='ready').sorted('guide_number').action_print_local_guide()

    def action_send_local_batch(self):
        self._guard()
        return self.dispatch_ids.filtered(lambda d: d.numbered_in_odoo and d.state=='ready').action_send_generated()
