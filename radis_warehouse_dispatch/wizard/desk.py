"""Review exactly the selected physical quantities, without creating ERP confirmations."""
from odoo import api, fields, models, _
from odoo.exceptions import UserError
from ..models.config import SUP, require
from ..models.planning import amount, company_lock
from ..models.desk_logic import q
from ..models.packaging_logic import compact_quantity
from .operations import open_wizard

class DeskWizard(models.TransientModel):
    _name='radis.pick.desk.wizard'
    _description='Verificar cantidades de despacho'
    order_ids=fields.Many2many('radis.pick.order',required=True,readonly=True)
    mode=fields.Selection([('consolidate','Consolidar recogido'),('release','Crear salidas')],required=True,readonly=True)
    line_ids=fields.One2many('radis.pick.desk.line','wizard_id',string='Productos')
    serial_count=fields.Integer(readonly=True)
    verified=fields.Boolean('He verificado físicamente las cantidades seleccionadas')
    done=fields.Boolean(readonly=True,copy=False)
    result=fields.Text(readonly=True)
    output_ids=fields.Many2many('radis.dispatch',readonly=True,copy=False)
    has_selection=fields.Boolean(compute='_selection')
    can_prepare_transport=fields.Boolean(compute='_compute_can_prepare_transport')

    @api.depends('line_ids.include')
    def _selection(self):
        for w in self:
            w.has_selection=any(w.line_ids.mapped('include'))

    @api.model
    def _open_orders(self,orders,mode):
        require(self.env,SUP)
        if not orders or mode not in ('consolidate','release'):
            raise UserError(_('Seleccione documentos.'))
        rows=[]; serial_count=0
        for o in orders.sorted('id'):
            o._guard()
            if o.state!='active':
                continue
            for t in o.task_ids.sorted('id'):
                cap=q(t.picked-t.consolidated) if mode=='consolidate' else q(t.consolidated-t.released)
                if cap<=0: continue
                serial=mode=='consolidate' and t.requires_serial
                serial_count+=int(serial)
                rows.append(fields.Command.create({'task_id':t.id,'include':not serial,
                    'picked_snapshot':t.picked,'consolidated_snapshot':t.consolidated,'released_snapshot':t.released,
                    'quantity':cap}))
        if not rows:
            raise UserError(_('No hay cantidades disponibles para esta operación.'))
        w=self.create({'order_ids':[fields.Command.set(orders.ids)],'mode':mode,'line_ids':rows,'serial_count':serial_count})
        return open_wizard(w)

    def action_products(self):
        self.ensure_one(); require(self.env,SUP); self.check_access('read')
        action=self.order_ids.action_desk_products()
        if self.mode=='consolidate': action['context']={'search_default_to_verify':1}
        else: action['context']={'search_default_to_release':1}
        return action

    def action_back(self):
        self.ensure_one(); require(self.env,SUP); self.check_access('read')
        return self.env.ref('radis_warehouse_dispatch.action_pick_desk').read()[0]

    def action_outputs(self):
        self.ensure_one(); require(self.env,SUP); self.check_access('read')
        if not self.done or not self.output_ids: raise UserError(_('No se han generado salidas.'))
        for o in self.order_ids: o._guard()
        action=self.env.ref('radis_warehouse_dispatch.action_dispatch_ready').read()[0]
        action['domain']=[('id','in',self.output_ids.ids),('pick_order_id','in',self.order_ids.ids),('state','=','ready')]
        return action

    def _transport_eligible(self, outputs):
        return bool(0 < len(outputs) <= 100 and outputs.company_id == self.env.company
                    and len(outputs.control_id.physical_root_id) == 1
                    and len({(d.departure_date, d.departure_end) for d in outputs}) == 1
                    and all(d.state == 'ready' and not d.numbered_in_odoo and not d.batch_id
                            and not d.transport_saved for d in outputs))

    @api.depends('done','mode','output_ids.state','output_ids.transport_saved','output_ids.numbered_in_odoo','output_ids.batch_id',
                 'output_ids.departure_date','output_ids.departure_end')
    @api.depends_context('company')
    def _compute_can_prepare_transport(self):
        for wizard in self:
            wizard.can_prepare_transport = bool(wizard.done and wizard.mode == 'release'
                                                and wizard._transport_eligible(wizard.output_ids))

    def action_prepare_transport(self):
        self.ensure_one(); require(self.env,SUP); self.check_access('read')
        outputs=self.output_ids.exists()
        if (not self.done or self.mode != 'release' or outputs != self.output_ids
                or not self._transport_eligible(outputs)):
            raise UserError(_('Revise las salidas y seleccione las pendientes de un mismo galpón y con la misma programación.'))
        for d in outputs:
            d._guard(supervisor=True)
            if d.pick_order_id not in self.order_ids:
                raise UserError(_('La salida no corresponde a los documentos de esta revisión.'))
        if len(outputs)==1:
            return outputs.action_transport()
        vals={'company_id':self.env.company.id, 'dispatch_ids':[fields.Command.set(outputs.ids)]}
        first=outputs[0]
        if first.departure_date:
            vals['start_date']=first.departure_date
            vals['end_date']=first.departure_end or first.departure_date
        batch=self.env['radis.dispatch.batch.wizard'].create(vals)
        action=batch._transport_open()
        action['name']=_('Asignar transporte / generar guías')
        return action

    def action_apply(self):
        self.ensure_one(); require(self.env,SUP); self.check_access('write')
        orders=self.order_ids.exists()
        if not orders: raise UserError(_('Seleccione documentos.'))
        for o in orders: o._guard()
        # Deterministic locks, including repeat clicks and concurrent confirmations.
        for company in orders.company_id.sorted('id'):
            company_lock(self.env,company)
        self.invalidate_recordset()
        if self.done: return open_wizard(self)
        if orders!=self.order_ids:
            raise UserError(_('Cambió la selección. Abra nuevamente el asistente.'))
        selected=self.line_ids.filtered('include')
        if not selected or len(selected)!=len(set(selected.task_id.ids)):
            raise UserError(_('Seleccione cantidades sin repetir tareas.'))
        if self.mode not in ('consolidate','release'):
            raise UserError(_('Operación inválida.'))
        if self.mode=='consolidate' and not self.verified:
            raise UserError(_('Confirme que verificó físicamente la mercadería.'))
        if any(not r.task_id or r.task_id.order_id not in orders for r in selected):
            raise UserError(_('Hay tareas fuera de los documentos seleccionados.'))
        errors=[]; completed=0; task_count=0; outputs=self.env['radis.dispatch']
        for o in orders.sorted('id'):
            rows=selected.filtered(lambda r:r.task_id.order_id==o)
            if not rows: continue
            try:
                with self.env.cr.savepoint():
                    o._guard(); o._lock()
                    if o.state!='active': raise UserError(_('La orden ya no está activa.'))
                    o._assert_output_resolved()
                    if o.current_dispatch_id.state not in ('preparing','ready','confirmed'):
                        raise UserError(_('Resuelva primero la salida anterior.'))
                    if self.mode=='consolidate' and not o.staging:
                        raise UserError(_('Indique el área de consolidación de la orden.'))
                    quantities={}
                    for row in rows:
                        t=row.task_id
                        t._guard(supervisor=True)
                        if t.order_id!=o or (t.picked,t.consolidated,t.released)!=(row.picked_snapshot,row.consolidated_snapshot,row.released_snapshot):
                            raise UserError(_('Cambió la mercadería desde que abrió la revisión. Actualice la selección.'))
                        cap=q(t.picked-t.consolidated) if self.mode=='consolidate' else q(t.consolidated-t.released)
                        n=amount(row.quantity,t.unit,t.requires_serial)
                        # The desk confirms full selected task balances; partials/serial
                        # scanning retain the existing per-product validated wizards.
                        if n<=0 or n!=cap:
                            raise UserError(_('La cantidad ya no coincide con el saldo seleccionado.'))
                        if self.mode=='consolidate' and t.requires_serial:
                            raise UserError(_('Consolide las series mediante escaneo individual.'))
                        quantities[str(t.id)]=n
                    if self.mode=='consolidate':
                        for row in rows:
                            t=row.task_id
                            self.env['radis.pick.operation'].create({'task_id':t.id,'mode':'consolidate',
                                'quantity_mode':'direct','quantity':quantities[str(t.id)]}).action_apply()
                    else:
                        o.action_release(task_ids=rows.task_id.ids,task_quantities=quantities)
                        output=o.current_dispatch_id
                if self.mode=='release': outputs|=output
                completed+=1; task_count+=len(rows)
            except UserError as exc:
                errors.append('%s: %s'%(o.document_number,str(exc)))
        text=(_('%s documento(s), %s tarea(s) consolidadas.') if self.mode=='consolidate' else
              _('%s salida(s) creada(s), %s tarea(s) incluidas. Pendientes de confirmación ERP.'))%(completed,task_count)
        if errors:
            text+='\n'+_('Documentos no procesados; permanecen pendientes:')+'\n'+'\n'.join(errors)
        self.write({'done':True,'result':text,'output_ids':[fields.Command.set(outputs.ids)]})
        return open_wizard(self)

class DeskLine(models.TransientModel):
    _name='radis.pick.desk.line'
    _description='Cantidad seleccionada para verificar o generar salida'
    wizard_id=fields.Many2one('radis.pick.desk.wizard',required=True,ondelete='cascade')
    task_id=fields.Many2one('radis.pick.task',required=True,readonly=True)
    document_number=fields.Char(related='task_id.document_number')
    product_id=fields.Many2one(related='task_id.product_id')
    sector_id=fields.Many2one(related='task_id.sector_id')
    staging=fields.Char(related='task_id.staging')
    series_required=fields.Boolean(compute='_summary')
    quantity=fields.Float(readonly=True,digits=(18,6))
    picked_snapshot=fields.Float(readonly=True,digits=(18,6))
    consolidated_snapshot=fields.Float(readonly=True,digits=(18,6))
    released_snapshot=fields.Float(readonly=True,digits=(18,6))
    include=fields.Boolean('Seleccionar')
    quantity_summary=fields.Char('Cantidad',compute='_summary')

    @api.depends('quantity','task_id','wizard_id.mode')
    def _summary(self):
        for row in self:
            t=row.task_id
            row.series_required=bool(row.wizard_id.mode=='consolidate' and t.requires_serial)
            row.quantity_summary=compact_quantity(row.quantity,t.order_line_id._packaging_factors(),t.unit) if t else ''
