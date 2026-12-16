from odoo import api, fields, models, _
from odoo.exceptions import UserError
from psycopg2 import IntegrityError
from ..models.planning import amount, company_lock
from ..models.config import SUP
from ..models import planning_logic as pl
from .operations import open_wizard
from . import packaging
from ..models.packaging_logic import compact_quantity, loose_needed


class PendingPlan(models.TransientModel):
    _inherit='radis.dispatch.pending.row'

    selected=fields.Boolean('Planificar')

    def action_prepare(self):
        self.ensure_one(); self.check_access('read'); self.wizard_id.check_access('read')
        self.wizard_id.control_id._dispatch_check()
        self.document_ref.check_access('read')
        if not self.document_ref or self.document_ref.control_id!=self.wizard_id.control_id:
            raise UserError(_('Actualice los documentos pendientes.'))
        return self.document_ref.action_plan()


class LegacyPickGuard(models.TransientModel):
    _inherit='radis.dispatch.pick.wizard'

    pending_summary = fields.Char(related='line_id.pending_summary',compute_sudo=False)
    prepared_summary = fields.Char(related='line_id.outgoing_summary',compute_sudo=False)

    def _line(self):
        self.ensure_one(); self.check_access('read'); self.line_id.check_access('read')
        self.line_id.dispatch_id._no_direct_picking()
        company_lock(self.env,self.line_id.dispatch_id.company_id)
        return super()._line()

    def action_scan(self):
        self.ensure_one(); self.check_access('read'); self.line_id.check_access('read')
        company_lock(self.env,self.line_id.dispatch_id.company_id)
        if self.env['radis.pick.serial'].sudo().search_count([('company_id','=',self.line_id.dispatch_id.company_id.id),('serial','=',(self.serial or '').strip()),('active_hold','=',True)]):
            raise UserError(_('Serie reservada por una tarea de picking por sectores.'))
        return super().action_scan()


class PickOperation(models.TransientModel):
    _name='radis.pick.operation'
    _description='Registrar avance, faltante o consolidación'
    task_id=fields.Many2one('radis.pick.task',required=True,readonly=True)
    mode=fields.Selection([('pick','Preparación'),('transfer','Reasignar pendiente'),('shortage','Faltante / reasignar'),('defer','Dejar saldo para próximo envío'),('consolidate','Consolidación'),('correct','Corregir / devolver al sector')],required=True,readonly=True)
    product_id=fields.Many2one(related='task_id.product_id',compute_sudo=False)
    unit=fields.Selection(related='task_id.unit',compute_sudo=False)
    requires_serial=fields.Boolean(related='task_id.requires_serial',compute_sudo=False)
    remaining=fields.Float(related='task_id.remaining',compute_sudo=False)
    priority=fields.Selection(related='task_id.priority',compute_sudo=False,readonly=True)
    scheduled_start=fields.Date(related='task_id.scheduled_start',compute_sudo=False,readonly=True)
    picked=fields.Float(related='task_id.picked',compute_sudo=False)
    consolidated=fields.Float(related='task_id.consolidated',compute_sudo=False)
    location_ids=fields.Many2many(related='task_id.location_ids',compute_sudo=False)
    location_id=fields.Many2one('radis.warehouse.node',string='Ubicación de recogida')
    quantity=fields.Float('Cantidad de este movimiento',digits=(18,6))
    quantity_mode=fields.Selection([('direct','Cantidad en unidad ERP'),('packages','Pallets + cajas + placas + cantidad suelta')],string='Forma de ingresar',default='direct',required=True)
    pack_pallet_factor=fields.Float('Cantidad ERP por pallet',digits=(18,6),readonly=True)
    pack_box_factor=fields.Float('Cantidad ERP por caja',digits=(18,6),readonly=True)
    pack_plate_factor=fields.Float('Cantidad ERP por placa',digits=(18,6),readonly=True)
    pack_pallets=fields.Float('Pallets',digits=(18,6))
    pack_boxes=fields.Float('Cajas',digits=(18,6))
    pack_plates=fields.Float('Placas',digits=(18,6))
    pack_extra=fields.Float('Cantidad suelta',digits=(18,6))
    pack_total=fields.Float('Total equivalente (unidad ERP)',compute='_pack_preview',digits=(18,6))
    pack_error=fields.Char('Validación de equivalencia',compute='_pack_preview')
    pack_target=fields.Char('Objetivo pendiente',compute='_pack_preview')
    pack_entry_text=fields.Char('A registrar',compute='_pack_preview')
    pack_after_text=fields.Char('Queda pendiente',compute='_pack_preview')
    total_summary=fields.Char('Total de la tarea',compute='_pack_preview')
    prepared_summary=fields.Char('Ya preparado',compute='_pack_preview')
    show_loose=fields.Boolean(compute='_pack_preview')
    pack_after=fields.Float('Saldo después de registrar',compute='_pack_preview',digits=(18,6))

    @api.depends('quantity_mode','quantity','pack_pallets','pack_boxes','pack_plates','pack_extra','pack_pallet_factor','pack_box_factor','pack_plate_factor','task_id','unit','requires_serial','mode','remaining','picked','consolidated','task_id.assigned')
    def _pack_preview(self):
        for w in self:
            packaging.preview(w,w)
            f=(w.pack_pallet_factor,w.pack_box_factor,w.pack_plate_factor)
            cap=round(w.picked-w.consolidated,6) if w.mode in ('correct','consolidate') else w.remaining
            w.pack_target=compact_quantity(cap,f,w.unit)
            w.total_summary=compact_quantity(w.task_id.assigned,f,w.unit)
            w.prepared_summary=compact_quantity(w.picked,f,w.unit)
            w.pack_entry_text=w.pack_after_text=False
            w.show_loose=loose_needed(cap,f,w.pack_extra)
            w.pack_after=round(cap-w.pack_total,6)
            if w.mode in ('shortage','defer') or (w.requires_serial and w.mode!='transfer') or w.pack_error:
                continue
            w.pack_entry_text=compact_quantity(w.pack_total,f,w.unit, counts=(w.pack_pallets,w.pack_boxes,w.pack_plates,w.pack_extra) if w.quantity_mode == "packages" else None)
            if w.pack_total>cap:
                w.pack_error=_('La cantidad supera lo pendiente.')
            elif w.pack_total<=0:
                w.pack_error=_('Ingrese una cantidad mayor a cero.')
                if not w.pack_total:
                    w.pack_after_text=compact_quantity(cap,f,w.unit)
            else:
                w.pack_after_text=compact_quantity(w.pack_after,f,w.unit)

    @api.onchange('pack_pallets','pack_boxes','pack_plates','pack_extra','quantity')
    def _refresh_quantity_preview(self):
        self._pack_preview()

    @api.model_create_multi
    def create(self,vals_list):
        prepared=[]
        for incoming in vals_list:
            vals=dict(incoming)
            rec=self.env['radis.pick.task'].browse(vals.get('task_id') or []).exists()
            if rec:
                rec.check_access('read'); rec.control_id._dispatch_check()
                mode=vals.get('mode')
                # Corrections deliberately start at zero; ordinary picking/consolidation
                # uses the complete remaining quantity of this particular operation.
                cap=0
                if mode=='consolidate':
                    cap=max(0,round(rec.picked-rec.consolidated,6))
                elif mode in ('pick','transfer'):
                    cap=rec.remaining
                if rec.requires_serial and mode in ('pick','consolidate','correct'):
                    cap=0 # a physical serial is scanned, not a quantity
                packaging.initialize(vals,rec.sudo().order_line_id,cap)
            prepared.append(vals)
        return super().create(prepared)

    serial=fields.Char('Serie / IMEI')
    reason=fields.Text('Motivo')
    retry_sectors=fields.Boolean('Reconsiderar sectores descartados (supervisor)')

    def _open(self):
        action = open_wizard(self)
        action['name'] = {'pick': _('Registrar recogida'), 'consolidate': _('Consolidar'), 'correct': _('Corregir cantidad'), 'transfer': _('Reasignar saldo'), 'shortage': _('Reportar faltante'), 'defer': _('Aplazar saldo')}.get(self.mode, action['name'])
        return action

    def action_apply(self):
        self.ensure_one(); self.check_access('read'); t=self.task_id
        t._guard(supervisor=self.mode in ('transfer','consolidate','correct','defer','shortage'))
        o=t.order_id.sudo(); line=t.order_line_id.sudo(); d=o.current_dispatch_id
        if self.mode=='defer':
            t._check_not_deferred()
            if not (self.reason or '').strip() or t.remaining<=0:
                raise UserError(_('Indique el motivo y conserve un saldo pendiente positivo.'))
            t.sudo().write({'deferred':True,'deferred_reason':self.reason})
            t._event('deferred',t.remaining,reason=self.reason)
            return {'type':'ir.actions.act_window_close'}
        if self.mode in ('transfer','shortage'):
            t._check_not_deferred()
            if not (self.reason or '').strip(): raise UserError(_('Indique el motivo del traspaso.'))
            n=t.remaining if self.mode=='shortage' else amount(packaging.calculate(self,line,verify=True),t.unit,t.requires_serial)
            if not 0<n<=t.remaining: raise UserError(_('Solo puede transferir cantidad pendiente de preparación.'))
            excluded=set(t.excluded_sector_ids.ids)
            if t.sector_id: excluded.add(t.sector_id.id)
            if self.retry_sectors and self.mode=='transfer': excluded=set()
            # Even when retrying discarded sectors, do not recreate the exact same assignment.
            candidates=[p for p in o._candidates(line) if p!=(t.sector_id.id,t.user_id.id)]
            pair=pl.choose_first(candidates,o._load(),excluded)
            if pair and pair==(t.sector_id.id,t.user_id.id): raise UserError(_('Seleccione otro sector o corrija la ubicación antes de reasignar.'))
            t.sudo().write({'assigned':round(t.assigned-n,6)})
            if t.picked and not t.remaining and not t.completed_at:
                t.sudo().write({'completed_at':fields.Datetime.now(),'consolidated_at':fields.Datetime.now() if t.consolidated==t.assigned else False})
            new=o._make_task(line,n,pair,excluded,schedule={'task_date':t.task_date,'task_priority':t.task_priority})
            t._event('shortage' if self.mode=='shortage' else 'transfer',n,reason='%s → tarea %s: %s'%(t.sector_id.full_code or 'Sin asignar',new.id,self.reason))
            return {'type':'ir.actions.act_window_close'}
        if self.mode=='correct':
            if not (self.reason or '').strip(): raise UserError(_('Indique motivo y devuelva físicamente el producto al sector.'))
            if d.state not in ('preparing','ready','confirmed'): raise UserError(_('Resuelva primero el envío al ERP.'))
            if t.requires_serial:
                serial=(self.serial or '').strip()
                s=t.sudo().serial_ids.filtered(lambda x:x.serial==serial and not x.consolidated and not x.release_id)
                if len(s)!=1: raise UserError(_('Serie no disponible para corrección: solo sin consolidar.'))
                s.unlink(); n=1
            else: n=amount(packaging.calculate(self,line,verify=True),t.unit,t.requires_serial); serial=False
            if not 0<n<=round(t.picked-t.consolidated,6): raise UserError(_('Solo se corrige cantidad preparada no consolidada.'))
            t.sudo().write({'picked':round(t.picked-n,6),'completed_at':False,'consolidated_at':False})
            t._event('corrected',-n,serial=serial,reason=' · '.join(filter(None,[self.reason,packaging.description(self)])))
            return {'type':'ir.actions.act_window_close'}
        if self.mode=='consolidate':
            if not o.staging: raise UserError(_('Orden sin posición de consolidación.'))
            if t.requires_serial:
                serial=(self.serial or '').strip()
                s=t.sudo().serial_ids.filtered(lambda x:x.serial==serial and not x.consolidated and not x.release_id)
                if len(s)!=1: raise UserError(_('La serie no está pendiente de consolidación en esta tarea.'))
                s.write({'consolidated':True}); n=1
            else: n=amount(packaging.calculate(self,line,verify=True),t.unit,t.requires_serial); serial=False
            if not 0<n<=round(t.picked-t.consolidated,6): raise UserError(_('No puede consolidar más de lo preparado.'))
            new=round(t.consolidated+n,6)
            t.sudo().write({'consolidated':new,'consolidated_at':fields.Datetime.now() if new==t.assigned else False})
            t._event('consolidate',n,serial=serial,reason=' · '.join(filter(None,[o.staging,packaging.description(self)])))
            if t.requires_serial:
                self.write({'serial':False}); return self._open()
            return {'type':'ir.actions.act_window_close'}
        if self.mode!='pick': raise UserError(_('Operación no reconocida.'))
        t._check_not_deferred()
        if not self.location_id or self.location_id not in t.location_ids: raise UserError(_('Seleccione una ubicación válida del sector asignado.'))
        n=1 if t.requires_serial else amount(packaging.calculate(self,line,verify=True),t.unit,t.requires_serial)
        if not 0<n<=t.remaining: raise UserError(_('Cantidad superior al saldo asignado o igual a cero.'))
        o._check_cached(line,n)
        serial=False
        if t.requires_serial:
            serial=(self.serial or '').strip()
            if not serial or len(serial)>160: raise UserError(_('Serie inválida.'))
            # All local pick/legacy scan paths take the same company advisory lock.
            if self.env['radis.dispatch.serial'].sudo().search_count([('company_id','=',t.company_id.id),('serial','=',serial),('active_hold','=',True)]): raise UserError(_('Serie reservada en otra salida.'))
            # Local syntax, quantity, sector and uniqueness checks only.
            # ERP availability and SKU/warehouse association are checked at final preflight.
            try:
                with self.env.cr.savepoint():
                    self.env['radis.pick.serial'].sudo().create({'task_id':t.id,'serial':serial,'actor_id':self.env.uid,'location_id':self.location_id.id})
            except IntegrityError:
                raise UserError(_('Serie ya preparada en otra tarea.')) from None
        now=fields.Datetime.now(); new=round(t.picked+n,6)
        t.sudo().write({'picked':new,'started_at':t.started_at or now,'completed_at':now if new==t.assigned else False})
        t._event('pick',n,location=self.location_id,serial=serial,reason=packaging.description(self) if not t.requires_serial else None)
        if t.requires_serial:
            self.write({'serial':False}); return self._open()
        return {'type':'ir.actions.act_window_close'}


class PendingBatchPlan(models.TransientModel):
    _inherit='radis.dispatch.pending.wizard'

    def action_plan_selected(self):
        self.ensure_one(); self.check_access('read'); self.control_id._dispatch_check()
        from ..models.config import require
        require(self.env,SUP)
        rows=self.row_ids.filtered('selected')
        docs=rows.mapped('document_ref')
        if not docs or len(docs)!=len(rows) or any(d.control_id!=self.control_id for d in docs):
            raise UserError(_('Seleccione documentos vigentes de esta bodega.'))
        return docs.action_plan_selected()
