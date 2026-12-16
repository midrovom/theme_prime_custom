from odoo import fields, models, _
from odoo.exceptions import UserError, AccessError
from ..models.config import SUP, require
from ..models.workflow import local_today
from ..models.planning import company_lock
from .operations import open_wizard


class TransportWorkflow(models.TransientModel):
    _inherit='radis.dispatch.batch.wizard'
    _description='Programar transporte y confirmar despachos'
    individual_dispatch_id=fields.Many2one('radis.dispatch',readonly=True)

    def action_load_saved_transport(self):
        self.ensure_one(); require(self.env,SUP); self.check_access('read')
        docs=self.dispatch_ids.sorted('id')
        if not docs: raise UserError(_('Seleccione los despachos.'))
        for d in docs:
            d._guard(supervisor=True)
            if d.state!='ready' or not d.transport_saved:
                raise UserError(_('Todos los despachos deben tener transporte guardado y estar por confirmar.'))
        keys=('planned_transport_id','planned_driver_id','planned_vehicle_id','planned_locality','departure_date','departure_end','planned_origin','planned_reason','planned_route')
        first=docs[0]
        if any(any(d[k]!=first[k] for k in keys) for d in docs):
            raise UserError(_('Los despachos tienen transportes o fechas diferentes. Seleccione un grupo con los mismos datos.'))
        self.write({'tc_transport_id':first.planned_transport_id.id,'tc_driver_id':first.planned_driver_id.id,
            'tc_vehicle_id':first.planned_vehicle_id.id,'locality_id':False,'locality_code_input':first.planned_locality,
            'start_date':first.departure_date,'end_date':first.departure_end,'origin':first.planned_origin,
            'reason':first.planned_reason,'route':first.planned_route,'last_sequence':False})
        return self._transport_open()

    def _transport_open(self):
        return open_wizard(self)

    def _check_local_transport(self):
        self.ensure_one(); require(self.env,SUP); self.check_access('read')
        docs=self.dispatch_ids.sorted('id')
        if self.company_id!=self.env.company or not docs or len(docs)>100:
            raise UserError(_('Seleccione de 1 a 100 despachos de la empresa activa.'))
        if self.individual_dispatch_id and docs!=self.individual_dispatch_id:
            raise AccessError(_('El asistente individual solo permite el despacho seleccionado.'))
        for master in (self.tc_transport_id,self.tc_driver_id,self.tc_vehicle_id):
            if not master.exists(): raise UserError(_('Seleccione transportista, chofer y vehículo.'))
            master.check_access('read')
            if master.company_id!=self.env.company: raise AccessError(_('Maestro logístico de otra empresa.'))
        for d in docs: d._guard(supervisor=True)
        company_lock(self.env,self.env.company)
        for d in docs:
            d._lock()
            if d.company_id!=self.env.company or d.state!='ready': raise UserError(_('Solo despachos por confirmar.'))
        if len(docs.control_id.physical_root_id)!=1: raise UserError(_('Seleccione despachos de un mismo galpón físico.'))
        if not self.start_date or not self.end_date or self.start_date<local_today() or self.end_date<self.start_date:
            raise UserError(_('Fechas inválidas: programe hoy o un día posterior.'))
        if self.locality_id and self.locality_id.wizard_id!=self: raise UserError(_('Localidad fuera del asistente.'))
        manual=(self.locality_code_input or '').strip()
        if self.locality_id and manual and manual!=self.locality_id.code: raise UserError(_('Seleccione una sola localidad.'))
        code=self.locality_id.code or manual
        if not code or len(code)>80 or not (self.origin or '').strip() or not (self.reason or '').strip():
            raise UserError(_('Ingrese código de localidad, origen y motivo.'))
        return docs,code

    def _save_transport(self, docs, code):
        vals={'planned_transport_id':self.tc_transport_id.id,'planned_driver_id':self.tc_driver_id.id,
              'planned_vehicle_id':self.tc_vehicle_id.id,'planned_locality':code,'departure_date':self.start_date,
              'departure_end':self.end_date,'planned_origin':self.origin.strip(),'planned_reason':self.reason.strip(),
              'planned_route':self.route or False,'transport_saved':True}
        for d in docs:
            d.sudo().write(vals)
            d._event('Transporte guardado / salida programada: %s; localidad %s (sin emitir guía)'%(self.start_date,code))

    def action_save_transport(self):
        docs,code=self._check_local_transport()
        self._save_transport(docs,code)
        if len(docs)==1: return docs.action_form()
        return {'type':'ir.actions.act_window','name':'Despachos programados','res_model':docs._name,'domain':[('id','in',docs.ids)],'view_mode':'kanban,list,form','views':[[False,'kanban'],[False,'list'],[False,'form']]}

    def _check_subdispatch_queue(self,docs):
        keys=set()
        for d in docs:
            key=(d.company_id.id,d.control_id.id,d.document_id)
            if key in keys:
                raise UserError(_('Confirme un subdespacho por documento y bodega a la vez. Puede incluir otros documentos en el lote.'))
            keys.add(key)
            if d.pick_order_id:
                d.pick_order_id._assert_output_resolved()
                if d.pick_order_id.dispatch_ids.filtered(lambda x:x.state=='preparing'):
                    raise UserError(_('Resuelva la preparación abierta de este documento antes de confirmar.'))

    def action_queue(self):
        docs,code=self._check_local_transport()
        if self.start_date>local_today():
            raise UserError(_('La salida está programada para una fecha futura. Guarde el transporte y confirme el día de salida.'))
        self._check_subdispatch_queue(docs)
        self._save_transport(docs,code)
        # Existing final gate, locality validation, frozen payload and ERP queue.
        # Any exception rolls back the local changes made in this transaction.
        result=super().action_queue()
        if self.individual_dispatch_id:
            return self.individual_dispatch_id.action_form()
        return result


class PickSchedule(models.TransientModel):
    _inherit='radis.pick.operation'

    def action_apply(self):
        self.ensure_one(); self.check_access('read')
        if self.mode=='pick':
            self.task_id.check_access('read'); self.task_id._check_scheduled()
        return super().action_apply()


class ScheduleWizard(models.TransientModel):
    _name='radis.pick.schedule.wizard'
    _description='Programar órdenes de preparación'
    order_ids=fields.Many2many('radis.pick.order',string='Órdenes',required=True,readonly=True)
    scheduled_start=fields.Date('Día de preparación',required=True,default=lambda s:local_today())

    def action_apply(self):
        self.ensure_one(); require(self.env,SUP); self.check_access('read')
        orders=self.order_ids.sorted('id')
        if not orders or not self.scheduled_start or self.scheduled_start<local_today():
            raise UserError(_('Seleccione órdenes y una fecha de hoy o posterior.'))
        for o in orders: o.write({'scheduled_start':self.scheduled_start})
        return {'type':'ir.actions.act_window','name':'Órdenes programadas','res_model':orders._name,
                'domain':[('id','in',orders.ids)],'view_mode':'kanban,list,form','views':[[False,'kanban'],[False,'list'],[False,'form']]}
