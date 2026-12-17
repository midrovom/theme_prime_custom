import uuid
from psycopg2 import IntegrityError
from odoo import api, fields, models, _
from odoo.exceptions import UserError, AccessError
from .config import OP, SUP, require
from . import logic

ACTIVE = ('preparing','ready','queued','validated','review','reserved','uncertain','rejected')
STATES = [('preparing','En preparación'),('ready','Por confirmar'),('queued','En cola'),('validated','Datos validados'),('review','Revisar antes de enviar'),('reserved','Guía reservada'),('uncertain','Resultado pendiente / error'),('rejected','Rechazado por ERP'),('confirmed','Confirmado'),('cancelled','Cancelado')]


def validated(fn,*args,**kwargs):
    try:
        return fn(*args,**kwargs)
    except (ValueError, TypeError, KeyError) as e:
        raise UserError(_('Datos ERP inválidos o inconsistentes: %s') % str(e)) from None


class Dispatch(models.Model):
    _name = 'radis.dispatch'
    _description = 'Despacho de factura ERP'
    _order = 'id desc'
    _check_company_auto = True

    name = fields.Char('Despacho',required=True,copy=False,index=True)
    uid = fields.Char('ID integración',required=True,copy=False,index=True)
    company_id = fields.Many2one('res.company', required=True, index=True, ondelete='restrict')
    control_id = fields.Many2one('radis.warehouse.control',string='Bodega',required=True,check_company=True,ondelete='restrict',index=True)
    company_code = fields.Char('Empresa ERP',required=True)
    document_id = fields.Char('Documento ERP',required=True,index=True)
    invoice_number = fields.Char('Factura',required=True,index=True)
    invoice_date = fields.Date('Fecha factura',required=True)
    invoice_key = fields.Char('Clave factura')
    local_source = fields.Boolean('Origen local', readonly=True, copy=False, index=True)
    customer_partner_id = fields.Many2one('res.partner', string='Cliente Odoo', ondelete='restrict', check_company=True, readonly=True, index=True)
    customer_code = fields.Char('Código cliente ERP', readonly=True)
    destination_code = fields.Char('Código destino ERP', readonly=True)
    customer_name = fields.Char('Cliente',required=True)
    customer_id_number = fields.Char('Identificación cliente',required=True)
    destination = fields.Char('Destino',required=True)
    city = fields.Char('Ciudad')
    owner_id = fields.Many2one('res.users',string='Preparado por',required=True,ondelete='restrict',index=True)
    ready_at = fields.Datetime('Preparado el')
    confirmed_at = fields.Datetime('Confirmado el')
    state = fields.Selection(STATES,default='preparing',required=True,index=True)
    line_ids = fields.One2many('radis.dispatch.line','dispatch_id',string='Productos')
    event_ids = fields.One2many('radis.dispatch.event','dispatch_id',string='Auditoría')
    total_picked = fields.Float('Unidades recogidas',digits=(18,6),compute='_totals',store=True)
    total_pending = fields.Float('Pendiente ERP (última consulta)',digits=(18,6),compute='_totals',store=True)
    batch_id = fields.Many2one('radis.dispatch.batch',string='Lote',ondelete='restrict',index=True)
    numbered_in_odoo = fields.Boolean('Guía generada en Odoo', default=False, copy=False, readonly=True)
    numbering_series = fields.Char('Serie de emisión', readonly=True, copy=False)
    numbering_sequence = fields.Integer('Secuencial Odoo', readonly=True, copy=False)
    guide_number = fields.Char('Número guía',copy=False,index=True)
    access_key = fields.Char('Clave de acceso',copy=False,index=True)
    reservation = fields.Char('Reserva ERP',copy=False)
    erp_dispatch_id = fields.Char('Despacho ERP',copy=False)
    electronic_state = fields.Selection([('pending','Pendiente de autorización'),('authorized','Autorizada'),('rejected','No autorizada'),('cancelled','Anulada')],string='Estado electrónico')
    authorized_at = fields.Char('Fecha autorización ERP')
    last_error = fields.Text('Último resultado / error')
    payload = fields.Json('Solicitud congelada',copy=False,groups=SUP)
    erp_result = fields.Json('Respuesta ERP',copy=False,groups=SUP)
    attempts = fields.Integer('Intentos',default=0)
    retry_at = fields.Datetime('Próxima verificación',index=True)
    _sql_constraints = [
        ('numbering_unique','unique(numbering_series,numbering_sequence)','El número de guía ya fue asignado en esta serie.'),
        ('uid_unique','unique(uid)','ID integración duplicado.'),('key_unique','unique(access_key)','Clave de acceso repetida.')]

    def init(self):
        self.env.cr.execute('''CREATE TABLE IF NOT EXISTS radis_dispatch_guide_counter (
            series VARCHAR(32) PRIMARY KEY,
            last_number INTEGER NOT NULL CHECK(last_number BETWEEN 0 AND 999999999)
        )''')
        self.env.cr.execute("""CREATE UNIQUE INDEX IF NOT EXISTS radis_dispatch_exclusive_invoice_uq
            ON radis_dispatch(company_id,control_id,document_id)
            WHERE state IN ('preparing','ready','queued','validated','review','reserved','uncertain','rejected')
              AND (state != 'ready' OR pick_order_id IS NULL)""")
        # Replace the older, stricter index only after the new guard exists.
        self.env.cr.execute('DROP INDEX IF EXISTS radis_dispatch_active_invoice_uq')

    @api.depends('line_ids.picked','line_ids.pending')
    def _totals(self):
        for r in self:
            r.total_picked = sum(r.line_ids.mapped('picked'))
            r.total_pending = sum(r.line_ids.mapped('pending'))

    @api.model
    def _start(self, control, doc, pick_order=None):
        control._dispatch_check()
        cfg = self.env['radis.dispatch.config']._pending_config(control.company_id)
        doc = validated(logic.text,doc,'documento_id',120)
        domain=[('company_id','=',control.company_id.id),('control_id','=',control.id),('document_id','=',doc),('state','in',ACTIVE)]
        if pick_order:
            pick_order.ensure_one(); pick_order._guard()
            if (pick_order.company_id != control.company_id or pick_order.control_id != control
                    or pick_order.document_id != doc or pick_order.state != 'active'):
                raise UserError(_('Orden de preparación incompatible con esta salida.'))
            # A ready sibling is already reserved; it is not a reusable shell.
            domain.append(('state','!=','ready'))
        existing=self.sudo().search(domain,limit=1)
        if existing:
            if existing.owner_id != self.env.user and not self.env.user.has_group(SUP):
                raise UserError(_('La factura ya está en preparación o confirmación por otro usuario.'))
            return existing.with_env(self.env)
        # A previously confirmed exit is not reflected in an older GET snapshot.
        self._check_snapshot_after_exit(cfg, control, doc)
        data = self.env['radis.dispatch.pending.document']._detail_for(control,doc)
        info=validated(logic.invoice,data,cfg.company_code,control.code,doc)
        if not any(l['cantidad_pendiente'] for l in info['productos']):
            raise UserError(_('Factura sin saldo pendiente.'))
        try:
            date=fields.Date.to_date(info['fecha'])
        except ValueError:
            raise UserError(_('Fecha de factura inválida.')) from None
        local = cfg.logistics_source == 'dispatch'
        # Fiscal/logistics identity is validated at final registration, not at picking.
        vals=dict(local_source=local, customer_code=info['cliente']['codigo'], destination_code=info['cliente']['destino_codigo'], name=self.env['ir.sequence'].sudo().next_by_code('radis.dispatch') or 'DSP-'+uuid.uuid4().hex[:10], uid=str(uuid.uuid4()),
            company_id=control.company_id.id,control_id=control.id,company_code=cfg.company_code,document_id=doc,invoice_number=info['numero_factura'],invoice_date=date,
            invoice_key=info['clave_factura'],customer_name=info['cliente']['nombre'],customer_id_number=info['cliente']['identificacion'],destination=info['cliente']['direccion'],city=info['cliente']['ciudad'],owner_id=self.env.uid,
            line_ids=[fields.Command.create(self._line_vals(l,control.company_id)) for l in info['productos'] if l['cantidad_pendiente']])
        if pick_order:
            vals['pick_order_id']=pick_order.id
        try:
            with self.env.cr.savepoint():
                rec=self.sudo().create(vals)
        except IntegrityError:
            raise UserError(_('Otro usuario inició este documento simultáneamente. Actualice la consulta.')) from None
        rec._event('Inicio de preparación',actor=self.env.uid)
        return rec.with_env(self.env)

    @api.model
    def _line_vals(self,l,company):
        products=self.env['product.product'].search([('default_code','=',l['sku']),('company_id','in',[False,company.id])],limit=2)
        return dict(unit=l['unidad'], line_key=l['linea_id'],sku=l['sku'],description=l['descripcion'],product_id=products.id if len(products)==1 else False,
            sold=l['cantidad_facturada'],sent=l['cantidad_despachada'],pending=l['cantidad_pendiente'],requires_serial=l['requiere_serie'])

    def _guard(self, supervisor=False, owner=False):
        self.ensure_one(); require(self.env,SUP if supervisor else OP)
        self.check_access('read'); self.control_id._dispatch_check()
        if owner and self.owner_id != self.env.user:
            raise AccessError(_('La preparación pertenece a otro usuario.'))

    def _lock(self):
        self.ensure_one()
        self.flush_recordset()
        self.env.cr.execute('SELECT id FROM radis_dispatch WHERE id=%s FOR UPDATE', [self.id])
        self.invalidate_recordset()
        # All operations updating lines first lock the parent. Update parent to make
        # concurrent REPEATABLE READ transactions conflict even for line-only changes.
        self.sudo().write({'write_date':fields.Datetime.now()})
        return self

    def _event(self,message,actor=None):
        self.ensure_one()
        self.env['radis.dispatch.event'].sudo().create({'dispatch_id':self.id,'message':message,'actor_id':actor or self.env.uid})

    def _cfg(self):
        self.ensure_one()
        cfg=self.env['radis.dispatch.config']._for_company(self.company_id)
        if cfg.company_code != self.company_code:
            raise UserError(_('Cambió el código empresa de la conexión ERP.'))
        return cfg

    @api.model
    def _check_snapshot_after_exit(self, cfg, control, doc):
        if not cfg.pending_last_sync:
            raise UserError(_('Sincronice documentos pendientes antes de preparar.'))
        if self.sudo().search_count([('company_id','=',control.company_id.id),('control_id','=',control.id),
                ('document_id','=',doc),('state','=','confirmed'),('confirmed_at','>=',cfg.pending_last_sync)]):
            raise UserError(_('Sincronice Documentos pendientes después de la última salida confirmada del documento ERP %s, bodega %s.') % (doc,control.code))

    def _detail(self, live=False):
        self.ensure_one()
        if live:
            data=self._cfg()._request('facturas/detalle',self._identity())
        else:
            self.control_id._dispatch_check()
            cfg=self.env['radis.dispatch.config']._pending_config(self.company_id)
            if cfg.company_code != self.company_code:
                raise UserError(_('Cambió el código empresa de la conexión ERP.'))
            self._check_snapshot_after_exit(cfg,self.control_id,self.document_id)
            data=self.env['radis.dispatch.pending.document']._detail_for(self.control_id,self.document_id)
        return validated(logic.invoice,data,self.company_code,self.control_id.code,self.document_id)

    def _identity(self):
        return {'bodega':self.control_id.code,'tipo_documento':'FA','documento_id':self.document_id}

    def _picks(self):
        return [{'linea_id':l.line_key,'sku':l.sku,'cantidad':l.picked,'requiere_serie':l.requires_serial,'unidad':l.unit or 'unidad',
                 'series':l.serial_ids.sorted('id').mapped('serial')} for l in self.line_ids]

    def _refresh(self, complete=False, verify_serials=False, validate=True, live=False):
        self.ensure_one()
        if verify_serials and not live:
            raise UserError(_('La verificación ERP de series corresponde a la confirmación definitiva.'))
        info=self._detail(live=live)
        if validate:
            validated(logic.validate_picks,self._picks(),info['productos'],complete)
        by_id={l['linea_id']:l for l in info['productos']}
        for line in self.line_ids:
            l=by_id.get(line.line_key)
            if l and l['sku']==line.sku and l['requiere_serie']==line.requires_serial and l['unidad']==(line.unit or 'unidad'):
                line.sudo().write(dict(sold=l['cantidad_facturada'],sent=l['cantidad_despachada'],pending=l['cantidad_pendiente']))
            else:
                line.sudo().write({'pending':0})
        if verify_serials:
            for line in self.line_ids.filtered('requires_serial'):
                for serial in line.serial_ids:
                    line._verify_serial(serial.serial)
        return info

    def action_refresh(self):
        self._guard(owner=True); self._lock()
        if self.state not in ('preparing','ready'):
            raise UserError(_('Solo puede consultar saldos de una preparación.'))
        self._refresh(validate=False)
        self._event('Saldos consultados desde la última sincronización GET; no validados en tiempo real')
        return True

    def action_ready(self):
        self._guard(owner=True); self._lock()
        if self.state!='preparing':
            raise UserError(_('El despacho no está en preparación.'))
        self._refresh(complete=True)
        self.sudo().write({'state':'ready','ready_at':fields.Datetime.now()})
        self._event('Preparación local terminada; pendiente de validación ERP y guía')
        return True

    def action_reopen(self):
        self._guard(owner=True); self._lock()
        if self.numbered_in_odoo:
            raise UserError(_('Una salida con guía numerada no se puede reabrir. Revise la guía con el supervisor.'))
        if self.state!='ready':
            raise UserError(_('Solo puede reabrir un despacho por confirmar.'))
        self.sudo().write({'state':'preparing','ready_at':False})
        self._event('Preparación reabierta')
        return True

    def action_takeover(self):
        self._guard(supervisor=True); self._lock()
        if self.state not in ('preparing','ready'):
            raise UserError(_('No puede reasignar este despacho.'))
        old=self.owner_id.display_name
        self.sudo().write({'owner_id':self.env.uid})
        self._event('Supervisor asumió preparación de '+old)
        return True

    def action_cancel(self):
        self._guard(owner=not self.env.user.has_group(SUP)); self._lock()
        if self.numbered_in_odoo:
            raise UserError(_('Utilice Descartar guía local para conservar el número en el historial.'))
        if self.state not in ('preparing','ready'):
            raise UserError(_('No puede cancelar después de solicitar una guía.'))
        self.sudo().write({'state':'cancelled'})
        self.line_ids.serial_ids.sudo().write({'active_hold':False})
        self._event('Preparación cancelada sin registro ERP')
        return True

    def action_form(self):
        self._guard()
        return {'type':'ir.actions.act_window','res_model':self._name,'res_id':self.id,'view_mode':'form','views':[[False,'form']],'target':'current'}

    def action_print(self):
        self._guard()
        self._assert_printable()
        return self.env.ref('radis_warehouse_dispatch.action_guide').report_action(self)

    def _assert_printable(self):
        require(self.env,OP)
        self.check_access('read')
        if not self or any(r.state!='confirmed' or not r.access_key or not r.guide_number for r in self):
            raise UserError(_('Solo se imprimen guías de despachos registrados por el ERP.'))

    def action_electronic(self):
        self._guard(); self._lock()
        if self.state!='confirmed':
            raise UserError(_('Despacho no confirmado.'))
        response=self._cfg()._request('guias/estado',{'clave_acceso':self.access_key})
        if response.get('clave_acceso') != self.access_key or response.get('estado') not in ('pending','authorized','rejected','cancelled'):
            raise UserError(_('Estado electrónico no verificable.'))
        if response['estado']=='authorized' and not response.get('fecha_autorizacion'):
            raise UserError(_('Falta fecha de autorización.'))
        self.sudo().write({'electronic_state':response['estado'],'authorized_at':response.get('fecha_autorizacion') or False})
        self._event('Estado electrónico: '+response['estado'])
        return True


class DispatchLine(models.Model):
    _name='radis.dispatch.line'
    _description='Producto del despacho'
    _order='id'
    dispatch_id=fields.Many2one('radis.dispatch',required=True,ondelete='cascade',index=True)
    line_key=fields.Char('Línea ERP',required=True)
    sku=fields.Char('SKU',required=True,index=True)
    description=fields.Char('Producto ERP',required=True)
    product_id=fields.Many2one('product.product',string='Producto Odoo',ondelete='restrict')
    unit=fields.Selection([(u,u) for u in logic.UNITS], string='Unidad', default='unidad', required=True)
    sold=fields.Float('Facturado', digits=(18,6))
    sent=fields.Float('Despachado ERP', digits=(18,6))
    pending=fields.Float('Pendiente ERP', digits=(18,6))
    picked=fields.Float('Recogido', digits=(18,6))
    requires_serial=fields.Boolean('Requiere serie')
    serial_ids=fields.One2many('radis.dispatch.serial','line_id',string='Series')
    location_ids=fields.Many2many('radis.warehouse.node',compute='_locations',string='Ubicaciones sugeridas')
    location_paths=fields.Text('Rutas físicas',compute='_locations')
    _sql_constraints=[('line_unique','unique(dispatch_id,line_key)','Línea ERP repetida.'),('picked_nonnegative','check(picked >= 0)','Cantidad negativa.')]

    def _locations(self):
        A=self.env['radis.warehouse.assignment']
        for l in self:
            # Resolve exact SKU on each lookup; catalog may change after preparation.
            if l.dispatch_id.local_source:
                p=l.product_id
            else:
                candidates=self.env['product.product'].search([('default_code','=',l.sku),('company_id','in',[False,l.dispatch_id.company_id.id])],limit=2)
                p=candidates if len(candidates)==1 else candidates.browse()
            locations=A.search([('company_id','=',l.dispatch_id.company_id.id),('physical_root_id','=',l.dispatch_id.control_id.physical_root_id.id),('product_id','=',p.id)]).location_id if p else self.env['radis.warehouse.node']
            l.location_ids=locations
            l.location_paths='\n'.join(sorted(locations.mapped('full_code'))) or ('SKU sin ubicación asignada' if p else 'SKU no encontrado o duplicado en Odoo')

    def _verify_serial(self,serial):
        self.ensure_one()
        d=self.dispatch_id
        result=d._cfg()._request('series/validar',dict(d._identity(),linea_id=self.line_key,sku=self.sku,serie=serial))
        if result.get('valida') is not True or result.get('serie') != serial or result.get('sku') != self.sku or result.get('bodega') != d.control_id.code:
            raise UserError(_('Serie no disponible o no correspondiente al producto y bodega: %s') % serial)

    def action_pick(self):
        self.ensure_one(); self.check_access('read'); d=self.dispatch_id; d._guard(owner=True)
        if d.state!='preparing': raise UserError(_('El despacho no está en preparación.'))
        wizard=self.env['radis.dispatch.pick.wizard'].create({'line_id':self.id,'quantity':self.picked})
        return wizard._open()

    def action_map(self):
        self.ensure_one(); self.check_access('read'); self.dispatch_id._guard()
        if self.dispatch_id.local_source:
            if not self.product_id: raise UserError(_('SKU no homologado.'))
            return self.product_id.action_radis_locations()
        products=self.env['product.product'].search([('default_code','=',self.sku),('company_id','in',[False,self.dispatch_id.company_id.id])],limit=2)
        if len(products)!=1: raise UserError(_('SKU no identificado de forma única en Odoo.'))
        return products.action_radis_locations()


class DispatchSerial(models.Model):
    _name='radis.dispatch.serial'
    _description='Serie recogida'
    line_id=fields.Many2one('radis.dispatch.line',required=True,ondelete='cascade',index=True)
    dispatch_id=fields.Many2one(related='line_id.dispatch_id',store=True,index=True)
    company_id=fields.Many2one(related='dispatch_id.company_id',store=True,index=True)
    serial=fields.Char('Serie / IMEI',required=True,index=True)
    location_id=fields.Many2one('radis.warehouse.node',string='Ubicación recogida',ondelete='restrict')
    location_path=fields.Char('Ruta al recoger')
    active_hold=fields.Boolean(default=True,index=True)
    actor_id=fields.Many2one('res.users',string='Escaneado por',required=True)
    _sql_constraints=[('line_serial_unique','unique(line_id,serial)','Serie repetida en la línea.')]

    def init(self):
        self.env.cr.execute('CREATE UNIQUE INDEX IF NOT EXISTS radis_dispatch_serial_hold_uq ON radis_dispatch_serial(company_id,serial) WHERE active_hold')


class DispatchEvent(models.Model):
    _name='radis.dispatch.event'
    _description='Auditoría de despachos'
    _order='id desc'
    dispatch_id=fields.Many2one('radis.dispatch',required=True,ondelete='cascade',index=True)
    actor_id=fields.Many2one('res.users',string='Usuario',required=True,ondelete='restrict')
    message=fields.Text('Evento',required=True)
