"""One supervisor queue across preparation orders; shipment and ERP remain separate."""
from collections import defaultdict
from odoo import api, fields, models, _
from odoo.exceptions import UserError
from .config import SUP, require
from .desk_logic import q, partition, unit_summary
from .logic import UNITS
from .packaging_logic import compact_quantity

class PickDesk(models.Model):
    _inherit='radis.pick.order'

    desk_verify=fields.Char('Recogido por consolidar',compute='_desk_quantities')
    desk_ready=fields.Char('Listo para generar salida',compute='_desk_quantities')
    desk_reserved=fields.Char('En salidas sin confirmar',compute='_desk_quantities')
    desk_remaining=fields.Char('Por recoger (documento)',compute='_desk_quantities')
    desk_erp=fields.Char('Saldo ERP',compute='_desk_quantities')
    desk_plan=fields.Char('Por recoger programado',compute='_desk_quantities')
    desk_warning=fields.Char('Revisión',compute='_desk_quantities')
    desk_ready_count=fields.Integer('Salidas listas',compute='_desk_output_counts',store=True)
    desk_serial_count=fields.Integer('Tareas con series por verificar',compute='_desk_output_counts',store=True)

    @api.depends('dispatch_ids.state','task_ids.picked','task_ids.consolidated','task_ids.requires_serial')
    def _desk_output_counts(self):
        for o in self:
            o.desk_ready_count=sum(d.state=='ready' for d in o.dispatch_ids)
            o.desk_serial_count=sum(t.requires_serial and q(t.picked-t.consolidated)>0 for t in o.task_ids)

    @api.depends('task_ids.picked','task_ids.consolidated','task_ids.released','task_ids.remaining',
                 'dispatch_ids.state','dispatch_ids.confirmed_at','line_ids.line_key')
    def _desk_quantities(self):
        # Match exact permitted orders to ERP snapshots. Never use reference totals across units.
        keys={(o.company_id.id,o.control_id.id,o.document_id):o for o in self}
        docs=self.env['radis.dispatch.pending.document'].search([
            ('company_id','in',self.company_id.ids),('control_id','in',self.control_id.ids),
            ('document_id','in',self.mapped('document_id')),('document_type','=','FA')])
        matched={}
        for doc in docs:
            key=(doc.company_id.id,doc.control_id.id,doc.document_id)
            if key in keys and doc.company_code==(doc.company_id.company_registry or '').strip():
                matched[key]=doc
        configs=self.env['radis.dispatch.config'].sudo().search([('company_id','in',self.company_id.ids),('active','=',True)])
        sync={c.company_id.id:c.pending_last_sync for c in configs}
        confirmed=defaultdict(float)
        # Release ACL and record rules follow the same supervisor scope.
        releases=self.env['radis.pick.release'].search([('task_id.order_id','in',self.ids),
            ('restored','=',False),('dispatch_id.state','=','confirmed')])
        for r in releases:
            confirmed[r.task_id.order_line_id.id]+=r.quantity
        for o in self:
            verify,ready,reserved,planned,remain,erp=[],[],[],[],[],[]
            warning=False
            key=(o.company_id.id,o.control_id.id,o.document_id)
            doc=matched.get(key)
            stamp=sync.get(o.company_id.id)
            stale=not stamp or any(d.confirmed_at and d.confirmed_at>=stamp for d in o.dispatch_ids if d.state=='confirmed')
            source={}
            if doc and not stale:
                for row in doc.line_ids.sudo().mapped('source_data'):
                    if isinstance(row,dict) and row.get('linea_id'):
                        source[row['linea_id']]=row
            known=bool(doc and not stale and source)
            for l in o.line_ids:
                ts=l.task_ids
                p,c,r=(q(sum(ts.mapped(k))) for k in ('picked','consolidated','released'))
                f=q(confirmed[l.id])
                planned.append((l.unit,q(sum(ts.mapped('remaining')))))
                row=source.pop(l.line_key,None)
                pending=None
                if known and row and row.get('sku')==l.sku and row.get('unidad')==l.unit and row.get('requiere_serie')==l.requires_serial:
                    pending=row.get('cantidad_pendiente')
                    if pending is None:
                        known=False
                elif known and row is None and q(p-f)==0:
                    # The ERP returns only positive pending lines. A fully shipped
                    # line may legitimately be absent from an otherwise current document.
                    pending=0
                elif known:
                    known=False
                try:
                    a,b,d,left=partition(pending,p,c,r,f)
                except (ValueError,TypeError):
                    known=False
                    warning=_('Revisar cantidades y saldo ERP')
                    a,b,d,left=max(0,q(p-c)),max(0,q(c-r)),max(0,q(r-f)),None
                verify.append((l.unit,a)); ready.append((l.unit,b)); reserved.append((l.unit,d))
                if left is not None:
                    remain.append((l.unit,left)); erp.append((l.unit,pending))
            # A new ERP line not yet present on the preparation remains entirely to be picked.
            for row in source.values():
                if row.get('unidad') not in UNITS or row.get('cantidad_pendiente') is None:
                    known=False
                    continue
                try:
                    qty=q(row['cantidad_pendiente'])
                    if not 0<=qty<=2147483647: raise ValueError()
                    remain.append((row['unidad'],qty)); erp.append((row['unidad'],qty))
                except (TypeError,ValueError):
                    known=False
            o.desk_verify=unit_summary(verify)
            o.desk_ready=unit_summary(ready)
            o.desk_reserved=unit_summary(reserved)
            o.desk_plan=unit_summary(planned)
            o.desk_remaining=unit_summary(remain) if known else _('Revisar saldo ERP')
            o.desk_erp=unit_summary(erp) if known else _('Sin saldo ERP verificable')
            blocked=any(d.state in ('queued','validated','review','reserved','uncertain','rejected') for d in o.dispatch_ids)
            o.desk_warning=warning or (_('Resolver salida en revisión ERP') if blocked else (_('Sincronizar / revisar documento ERP') if not known else False))

    def action_desk_consolidate(self):
        return self.env['radis.pick.desk.wizard']._open_orders(self,'consolidate')

    def action_desk_release(self):
        return self.env['radis.pick.desk.wizard']._open_orders(self,'release')

    def action_desk_products(self):
        require(self.env,SUP)
        for o in self: o._guard()
        action=self.env.ref('radis_warehouse_dispatch.action_desk_products').read()[0]
        action['domain']=[('order_id','in',self.ids),('order_state','=','active')]
        return action

    def action_desk_outputs(self):
        require(self.env,SUP)
        for o in self: o._guard()
        action=self.env.ref('radis_warehouse_dispatch.action_dispatch_ready').read()[0]
        action['domain']=[('pick_order_id','in',self.ids),('state','=','ready')]
        return action

class PickDeskTask(models.Model):
    _inherit='radis.pick.task'
    desk_task_verify=fields.Char('Por consolidar',compute='_desk_task_quantities')
    desk_task_ready=fields.Char('Listo para generar salida',compute='_desk_task_quantities')
    desk_task_pending=fields.Char('Por recoger (tarea)',compute='_desk_task_quantities')
    desk_task_to_verify=fields.Boolean(compute='_desk_task_status',store=True)
    desk_task_to_release=fields.Boolean(compute='_desk_task_status',store=True)

    @api.depends('picked','consolidated','released')
    def _desk_task_status(self):
        for t in self:
            t.desk_task_to_verify=q(t.picked-t.consolidated)>0
            t.desk_task_to_release=q(t.consolidated-t.released)>0

    @api.depends('picked','consolidated','released','remaining','order_line_id')
    def _desk_task_quantities(self):
        for t in self:
            f=t.order_line_id._packaging_factors()
            t.desk_task_verify=compact_quantity(max(0,q(t.picked-t.consolidated)),f,t.unit)
            t.desk_task_ready=compact_quantity(max(0,q(t.consolidated-t.released)),f,t.unit)
            t.desk_task_pending=compact_quantity(max(0,q(t.remaining)),f,t.unit)

    def action_desk_partial_output(self):
        self.ensure_one(); self.order_id._guard()
        return self.order_id.action_choose_release()
