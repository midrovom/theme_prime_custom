from datetime import datetime
from zoneinfo import ZoneInfo
from odoo import api, fields, models, _
from odoo.exceptions import UserError, AccessError
from .config import SUP, require
from .workflow_metrics import preparation_sessions


def local_today():
    return datetime.now(ZoneInfo('America/Guayaquil')).date()


def window(records, title=None, modes='kanban,list,form'):
    return {'type':'ir.actions.act_window','name':title or records._description,
            'res_model':records._name,'domain':[('id','in',records.ids)],
            'view_mode':modes,'views':[[False,m] for m in modes.split(',')], 'target':'current'}


class DispatchWorkflow(models.Model):
    _inherit = 'radis.dispatch'
    planned_transport_id = fields.Many2one('tc.transport', string='Transportista programado', readonly=True, copy=False)
    planned_driver_id = fields.Many2one('tc.driver', string='Chofer programado', readonly=True, copy=False)
    planned_vehicle_id = fields.Many2one('tc.vehicle', string='Vehículo programado', readonly=True, copy=False)
    planned_locality = fields.Char('Código localidad ERP', readonly=True, copy=False)
    departure_date = fields.Date('Fecha de salida programada', readonly=True, copy=False, index=True)
    departure_end = fields.Date('Fin de traslado programado', readonly=True, copy=False)
    planned_origin = fields.Char('Dirección de origen', readonly=True, copy=False)
    planned_reason = fields.Char('Motivo', readonly=True, copy=False)
    planned_route = fields.Char('Ruta', readonly=True, copy=False)
    transport_saved = fields.Boolean('Transporte guardado', readonly=True, copy=False)

    def action_transport(self):
        self.ensure_one(); self._guard(supervisor=True); self._lock()
        if self.state != 'ready':
            raise UserError(_('Solo puede programar transporte de una salida por confirmar.'))
        if self.numbered_in_odoo:
            return self.action_form()
        wizard = self.env['radis.dispatch.batch.wizard'].create({
            'company_id':self.company_id.id, 'dispatch_ids':[fields.Command.set(self.ids)],
            'individual_dispatch_id':self.id,
            'tc_transport_id':self.planned_transport_id.id,
            'tc_driver_id':self.planned_driver_id.id,
            'tc_vehicle_id':self.planned_vehicle_id.id,
            'locality_code_input':self.planned_locality,
            'start_date':self.departure_date or local_today(),
            'end_date':self.departure_end or self.departure_date or local_today(),
            'origin':self.planned_origin, 'reason':self.planned_reason or 'Venta de mercadería',
            'route':self.planned_route})
        action=wizard._transport_open()
        action['name']=_('Transporte del despacho %s') % self.name
        return action

    def action_back_to_plan(self):
        self.ensure_one(); self._guard(supervisor=True)
        order=self.pick_order_id
        if not order: raise UserError(_('No existe orden por sectores.'))
        order._guard()
        return {'type':'ir.actions.act_window','res_model':order._name,'res_id':order.id,'views':[[False,'form']],'view_mode':'form','target':'current'}


class OrderWorkflow(models.Model):
    _inherit = 'radis.pick.order'
    scheduled_start = fields.Date('Día programado de preparación', index=True,
        help='Fecha por defecto de las tareas. Se permite adelantar la recogida sin cambiar la salida prevista.')
    planned_departure = fields.Date('Día previsto de salida', index=True, help='Opcional. Se propone al programar transporte; no genera guía ni autoriza salida.')
    pending_consolidation_count = fields.Integer('Tareas por consolidar', compute='_flow_counts', store=True)
    available_release_count = fields.Integer('Tareas listas para salida', compute='_flow_counts', store=True)
    open_pick_count = fields.Integer('Tareas por preparar', compute='_flow_counts', store=True)
    next_step = fields.Char('Siguiente paso', compute='_flow_counts', store=True)

    @api.depends('state','current_dispatch_id.state','dispatch_ids.state','task_ids.picked','task_ids.consolidated','task_ids.released','task_ids.remaining','task_ids.deferred')
    def _flow_counts(self):
        for o in self:
            o.pending_consolidation_count=sum(t.picked>t.consolidated for t in o.task_ids)
            o.available_release_count=sum(t.consolidated>t.released for t in o.task_ids)
            o.open_pick_count=sum(t.remaining>0 and not t.deferred for t in o.task_ids)
            state=o.current_dispatch_id.state
            if o.state=='draft': step='Publicar tareas'
            elif o.state!='active': step='Consultar historial'
            elif o._output_blockers(): step='Consultar resultado ERP o restituir salida'
            elif o.pending_consolidation_count: step='Consolidar mercadería recogida'
            elif o.available_release_count: step='Generar otra salida con lo consolidado'
            elif o.dispatch_ids.filtered(lambda d:d.state=='ready'): step='Asignar transporte / confirmar salidas'
            elif o.open_pick_count: step='Continuar preparación'
            elif any(t.remaining>0 and t.deferred for t in o.task_ids): step='Reactivar saldo para próximo envío'
            else: step='Revisar saldo ERP / cerrar orden'
            o.next_step=step

    def write(self, vals):
        # Preserve the original write whitelist for all non-scheduling fields.
        scheduling={k:v for k,v in vals.items() if k in ('scheduled_start','planned_departure')}
        if not scheduling or self.env.su:
            return super().write(vals)
        for o in self.sorted('id'):
            o._guard(); o._lock()
            if o.state not in ('draft','active'):
                raise UserError(_('No puede programar una orden cerrada.'))
            for value in scheduling.values():
                if value and fields.Date.to_date(value)<local_today():
                    raise UserError(_('Seleccione hoy o una fecha futura.'))
            preparation=fields.Date.to_date(scheduling['scheduled_start']) if 'scheduled_start' in scheduling else o.scheduled_start
            departure=fields.Date.to_date(scheduling['planned_departure']) if 'planned_departure' in scheduling else o.planned_departure
            if preparation and departure and departure<preparation:
                raise UserError(_('La salida prevista no puede ser anterior al día de preparación.'))
        rest={k:v for k,v in vals.items() if k not in scheduling}
        if rest: super().write(rest)
        self.sudo().write(scheduling)
        for o in self:
            d=o.current_dispatch_id
            # A saved transport is never overwritten by a subsequent planning edit.
            if 'planned_departure' in scheduling and d.state=='preparing' and not d.transport_saved:
                d._lock(); d.sudo().write({'departure_date':o.planned_departure})
            d._event('Programación: preparación %s / salida prevista %s' % (o.scheduled_start or 'Sin fecha',o.planned_departure or 'Sin fecha'))
        return True

    def action_release(self, task_ids=None, task_quantities=None):
        result=super().action_release(task_ids=task_ids, task_quantities=task_quantities)
        d=self.current_dispatch_id
        if self.planned_departure and not d.transport_saved:
            d.sudo().write({'departure_date':self.planned_departure})
        return result

    def action_schedule_selected(self):
        require(self.env,SUP)
        if not self: raise UserError(_('Seleccione órdenes de preparación.'))
        for o in self: o._guard()
        from ..wizard.operations import open_wizard
        return open_wizard(self.env['radis.pick.schedule.wizard'].create({'order_ids':[fields.Command.set(self.ids)]}))

    def action_consolidate_all(self):
        self._guard(); self._lock()
        if self.state!='active' or not self.staging:
            raise UserError(_('La orden debe estar activa y tener zona de consolidación.'))
        self._assert_output_resolved()
        if self.current_dispatch_id.state not in ('preparing','ready','confirmed'):
            raise UserError(_('Resuelva primero la salida ERP.'))
        tasks=self.task_ids.filtered(lambda t:t.picked>t.consolidated)
        if not tasks: raise UserError(_('No hay cantidades recogidas pendientes de consolidar.'))
        # Serial products retain individual physical verification in the existing wizard.
        normal=tasks.filtered(lambda t:not t.requires_serial)
        if not normal:
            raise UserError(_('Los productos con serie deben consolidarse individualmente mediante escaneo.'))
        for t in normal:
            n=round(t.picked-t.consolidated,6)
            self.env['radis.pick.operation'].create({'task_id':t.id,'mode':'consolidate','quantity':n}).action_apply()
        return self.action_continue()

    def action_continue(self):
        self._guard()
        d=self.current_dispatch_id
        blockers=self._output_blockers()
        if self.state=='active' and blockers:
            return blockers[0].action_form()
        if self.state=='active' and self.pending_consolidation_count:
            return window(self.task_ids.filtered(lambda t:t.picked>t.consolidated),'Mercadería pendiente de consolidar')
        if self.state=='active' and self.available_release_count and not self.pending_consolidation_count:
            # Navigation only; do not create a shipment implicitly.
            return {'type':'ir.actions.act_window','res_model':self._name,'res_id':self.id,'views':[[False,'form']],'view_mode':'form','target':'current'}
        ready=self.dispatch_ids.filtered(lambda x:x.state=='ready')
        if self.state=='active' and ready and not self.pending_consolidation_count and not self.available_release_count:
            return ready.action_form() if len(ready)==1 else window(ready,'Subdespachos por confirmar')
        if self.state=='active' and self.open_pick_count and not self.pending_consolidation_count and not self.available_release_count:
            return window(self.task_ids.filtered(lambda t:t.remaining>0 and not t.deferred),'Tareas de esta orden')
        return {'type':'ir.actions.act_window','res_model':self._name,'res_id':self.id,'views':[[False,'form']],'view_mode':'form','target':'current'}


class TaskWorkflow(models.Model):
    _inherit='radis.pick.task'
    task_date=fields.Date('Fecha individual de preparación',copy=False,index=True)
    scheduled_start=fields.Date('Día programado de preparación',compute='_effective_schedule',store=True,index=True)

    @api.depends('task_date','order_id.scheduled_start','order_id.planned_date')
    def _effective_schedule(self):
        for t in self:
            base=t.order_id.planned_date
            t.scheduled_start=t.task_date or t.order_id.scheduled_start or (fields.Datetime.context_timestamp(t.with_context(tz='America/Guayaquil'),base).date() if base else False)
    measured_minutes=fields.Float('Minutos observados de preparación',compute='_measured',store=True,aggregator='avg')
    pick_movements=fields.Integer('Movimientos de recogida',compute='_measured',store=True)
    worked_count=fields.Integer('Tareas con recogida',compute='_measured',store=True)

    @api.depends('event_ids.kind','event_ids.create_date')
    def _measured(self):
        for t in self:
            minutes,count=preparation_sessions([(e.kind,e.create_date) for e in t.event_ids.sorted('id')])
            t.measured_minutes=minutes; t.pick_movements=count; t.worked_count=int(count>0)

    def _check_scheduled(self):
        self.ensure_one(); self.check_access('read'); self.control_id._dispatch_check()
        # Future dates set queue order, not an execution block. Existing task guard still applies.

    def action_start(self):
        self._check_scheduled()
        result=super().action_start()
        # The legacy method only stamps the first start. After an interruption,
        # record an explicit restart so deferred days never count as work.
        last=self.sudo().event_ids.filtered(lambda e:e.kind in ('start','pick','resumed','deferred','transfer','shortage','corrected','unallocated')).sorted('id')[-1:]
        if last and last.kind in ('resumed','transfer','shortage','corrected','unallocated'):
            self._event('start',0,reason='Reinicio de preparación')
        return result

    def action_operate(self):
        self._check_scheduled(); return super().action_operate()

    def action_pick_at(self, location_id):
        self._check_scheduled(); return super().action_pick_at(location_id)

    @api.depends('user_id','order_state','remaining','deferred','scheduled_start')
    @api.depends_context('uid')
    def _compute_can_operate(self):
        super()._compute_can_operate()
        # Scheduled dates are informational; permission and task state remain decisive.

    def visual_pick_data(self):
        data=super().visual_pick_data()
        data['scheduled_start']=self.scheduled_start.strftime('%d/%m/%Y') if self.scheduled_start else False
        data['scheduled_future']=bool(self.scheduled_start and self.scheduled_start>local_today())
        return data
