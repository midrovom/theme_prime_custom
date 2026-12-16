"""Independent task planning; no external writes or ERP calls before final dispatch."""
from odoo import api, fields, models, _
from odoo.exceptions import UserError
from .config import OP, SUP, require
from .planning import amount
from .workflow import local_today, window
from .task_planning_logic import available_quantity


class OrderLineTasks(models.Model):
    _inherit='radis.pick.order.line'
    allocated=fields.Float('Distribuido en tareas',compute='_allocated',digits=(18,6))
    @api.depends('task_ids.assigned')
    def _allocated(self):
        for line in self:
            line.allocated=round(sum(line.task_ids.mapped('assigned')),6)

    def _allocation_limit(self):
        self.ensure_one()
        order=self.order_id
        if order.state not in ('draft','active'):
            raise UserError(_('La orden ya está cerrada.'))
        order._assert_output_resolved()
        if order.current_dispatch_id.state not in ('preparing','ready','confirmed'):
            raise UserError(_('Resuelva primero la salida ERP.'))
        info=order._cached_detail()
        latest=next((l for l in info['productos'] if l['linea_id']==self.line_key),None)
        if not latest or latest['sku']!=self.sku or latest['unidad']!=self.unit or latest['requiere_serie']!=self.requires_serial:
            raise UserError(_('La línea cambió en la última sincronización ERP.'))
        confirmed=self.env['radis.pick.release'].sudo().search([('task_id.order_line_id','=',self.id),('dispatch_id.state','=','confirmed'),('restored','=',False)])
        return available_quantity(latest['cantidad_pendiente'], self.task_ids.mapped('assigned'), confirmed.mapped('quantity'), self.planned if order.state=='draft' else None)

    def action_allocate_task(self):
        self.ensure_one(); self.order_id._guard()
        if self.order_id.state not in ('draft','active'): raise UserError(_('Orden cerrada.'))
        from ..wizard.operations import open_wizard
        limit=self._allocation_limit()
        if limit<=0: raise UserError(_('No hay saldo libre para otra tarea. Para redistribuir use Dividir / programar en la tarea existente.'))
        w=self.env['radis.pick.allocate.wizard'].create({'line_id':self.id,'mode':'add',
            'task_date':max(local_today(),self.order_id.scheduled_start or fields.Datetime.context_timestamp(self.with_context(tz='America/Guayaquil'),self.order_id.planned_date).date()),'task_priority':self.order_id.priority or '0'})
        return open_wizard(w)


class TaskPlanning(models.Model):
    _inherit='radis.pick.task'

    def action_split_task(self):
        self.ensure_one(); self.check_access('read'); self.order_id._guard()
        if self.order_state not in ('draft','active') or self.remaining<=0:
            raise UserError(_('Solo se redistribuye el saldo sin recoger de órdenes abiertas.'))
        from ..wizard.operations import open_wizard
        return open_wizard(self.env['radis.pick.allocate.wizard'].create({'line_id':self.order_line_id.id,'task_id':self.id,
            'mode':'split','quantity':self.remaining,'task_date':max(local_today(),self.scheduled_start or local_today()),
            'task_priority':self.priority or '0','sector_id':self.sector_id.id,'user_id':self.user_id.id}))

    def action_schedule_tasks(self):
        require(self.env,SUP)
        if not self: raise UserError(_('Seleccione tareas.'))
        for t in self:
            t.check_access('read'); t.order_id._guard()
        from ..wizard.operations import open_wizard
        return open_wizard(self.env['radis.pick.task.schedule'].create({'task_ids':[fields.Command.set(self.ids)]}))

    def _set_individual_schedule(self, day, priority):
        self.ensure_one()
        self.check_access('read'); self.order_id._guard(); self.order_id._lock()
        if self.order_state not in ('draft','active') or self.remaining<=0:
            raise UserError(_('Solo se programa saldo pendiente de órdenes abiertas.'))
        if not day or day<local_today(): raise UserError(_('Seleccione hoy o una fecha futura.'))
        old=self.scheduled_start; old_priority=self.priority
        vals={'task_date':day,'task_priority':priority or self.priority or '0'}
        self.sudo().write(vals)
        self._event('scheduled',0,reason='Preparación %s → %s; prioridad %s → %s' %(old,day,old_priority,self.priority))

    queue_label=fields.Char('Turno de preparación',compute='_queue_label')

    @api.depends('scheduled_start','remaining','deferred')
    def _queue_label(self):
        today=local_today()
        for t in self:
            day=t.scheduled_start
            t.queue_label=('Aplazada' if t.deferred else 'Terminada' if t.remaining<=0 else 'Atrasada' if day and day<today else 'Futura · se puede adelantar' if day and day>today else 'Hoy' if day else 'Sin fecha')

    # Kanban header object buttons pass a list of selected IDs, even if empty.
    # Model-level RPC calls from the visual picker and server menu omit it.
    # Ignore these IDs: the queue always belongs to the current user/company.
    @api.model
    def action_my_pending(self, record_ids=None):
        require(self.env,OP)
        return {'type':'ir.actions.act_window','name':'Mis pendientes de preparación','res_model':self._name,
                'domain':[('company_id','=',self.env.company.id),('user_id','=',self.env.uid),('order_state','=','active'),('remaining','>',0),('deferred','=',False)],
                'context':{'search_default_pending':1,'tz':'America/Guayaquil'},'views':[[False,'kanban'],[False,'list'],[False,'form']],
                'view_mode':'kanban,list,form','target':'current'}

    @api.model
    def _my_schedule_action(self, bucket):
        require(self.env,OP)
        today=local_today()
        domain=[('company_id','=',self.env.company.id),('user_id','=',self.env.uid),('order_state','=','active'),('remaining','>',0)]
        if bucket=='deferred': domain.append(('deferred','=',True))
        else:
            domain.extend([('deferred','=',False),('scheduled_start','!=',False),('scheduled_start',{'late':'<','today':'=','future':'>'}[bucket],today)])
        action=self.action_my_pending()
        action.update(domain=domain,context={'tz':'America/Guayaquil'},name={'late':'Mis tareas atrasadas','today':'Mis tareas de hoy','future':'Mis tareas futuras','deferred':'Mis tareas aplazadas'}[bucket])
        return action

    @api.model
    def action_my_late(self, record_ids=None): return self._my_schedule_action('late')
    @api.model
    def action_my_today(self, record_ids=None): return self._my_schedule_action('today')
    @api.model
    def action_my_future(self, record_ids=None): return self._my_schedule_action('future')
    @api.model
    def action_my_deferred(self, record_ids=None): return self._my_schedule_action('deferred')

    @api.model
    def action_next_my_task(self):
        require(self.env,OP)
        tasks=self.search([('company_id','=',self.env.company.id),('user_id','=',self.env.uid),('order_state','=','active'),('remaining','>',0),('deferred','=',False)],order='priority desc, scheduled_start asc, id asc')
        for t in tasks:
            o=t.order_id.sudo()
            if o._output_blockers() or o.current_dispatch_id.state not in ('preparing','ready','confirmed'): continue
            if (t.sector_id.id,self.env.uid) in o._candidates(t.order_line_id.sudo()) and t.location_ids:
                return t.action_visual_pick()
        return self.action_my_pending()


class OrderReleaseSelection(models.Model):
    _inherit='radis.pick.order'

    def action_choose_allocation(self):
        self._guard()
        if self.state not in ('draft','active'):
            raise UserError(_('La orden ya está cerrada.'))
        from ..wizard.operations import open_wizard
        return open_wizard(self.env['radis.pick.allocate.choose'].create({'order_id':self.id,'operation':'add'}))

    def action_choose_release(self):
        self._guard()
        self._assert_output_resolved()
        if self.state!='active' or self.current_dispatch_id.state not in ('preparing','ready','confirmed'):
            raise UserError(_('Resuelva primero la salida actual.'))
        tasks=self.task_ids.filtered(lambda t:t.consolidated>t.released)
        if not tasks: raise UserError(_('No hay mercadería consolidada disponible.'))
        from ..wizard.operations import open_wizard
        return open_wizard(self.env['radis.pick.release.select'].create({'order_id':self.id,'task_ids':[fields.Command.set(tasks.ids)],
            'line_ids':[fields.Command.create({'task_id':t.id,'quantity':round(t.consolidated-t.released,6)}) for t in tasks]}))
