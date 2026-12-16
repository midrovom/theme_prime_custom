from collections import defaultdict
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo
from odoo import api, fields, models, _
from odoo.exceptions import UserError, AccessError
from ..models.config import SUP, require
from ..models.dispatch import ACTIVE
from ..models.workflow import local_today, window
from ..models.workflow_metrics import period_metrics
from ..models.aging_logic import days_since, age_bucket, schedule_bucket, AGE_BUCKETS


class DispatchDashboard(models.TransientModel):
    _name='radis.dispatch.dashboard'
    _description='Control despachos'
    company_id=fields.Many2one('res.company',default=lambda s:s.env.company,readonly=True)
    control_id=fields.Many2one('radis.warehouse.control',string='Bodega')
    date_from=fields.Date('Métricas desde',default=lambda s:local_today(),required=True)
    date_to=fields.Date('Métricas hasta',default=lambda s:local_today(),required=True)
    user_id=fields.Many2one('res.users',string='Responsable (métricas)')
    sector_id=fields.Many2one('radis.warehouse.node',string='Sector (métricas)')
    unplanned_count=fields.Integer('Documentos por planificar',readonly=True)
    draft_count=fields.Integer('Planes sin publicar',readonly=True)
    picking_count=fields.Integer('Órdenes por preparar',readonly=True)
    consolidation_count=fields.Integer('Órdenes por consolidar',readonly=True)
    release_count=fields.Integer('Órdenes listas para salida',readonly=True)
    ready_count=fields.Integer('Salidas por confirmar',readonly=True)
    no_transport_count=fields.Integer('Sin transporte guardado',readonly=True)
    future_count=fields.Integer('Preparaciones futuras',readonly=True)
    departure_count=fields.Integer('Salidas programadas a futuro',readonly=True)
    deferred_count=fields.Integer('Órdenes con saldo aplazado',readonly=True)
    confirmed_count=fields.Integer('Salidas confirmadas en período',readonly=True)
    integration_count=fields.Integer('En trámite / incidencia ERP',readonly=True)
    worked_count=fields.Integer('Tareas con recogidas en período',readonly=True)
    finished_count=fields.Integer('Tareas terminadas en período',readonly=True)
    movements=fields.Integer('Movimientos de recogida',readonly=True)
    shortage_count=fields.Integer('Faltantes / aplazamientos registrados',readonly=True)
    preparation_progress=fields.Float('Avance medio actual de tareas con recogidas (%)',digits=(16,2),readonly=True)
    observed_avg=fields.Float('Minutos observados / tarea con recogida',digits=(16,2),readonly=True)
    stock_wait_hours=fields.Float('Horas-tarea aplazadas por disponibilidad',digits=(16,2),readonly=True)
    consolidation_avg=fields.Float('Minutos desde última recogida a consolidación',digits=(16,2),readonly=True)
    task_late_count=fields.Integer('Tareas atrasadas',readonly=True)
    task_today_count=fields.Integer('Tareas para hoy',readonly=True)
    task_future_count=fields.Integer('Tareas futuras',readonly=True)
    task_undated_count=fields.Integer('Tareas sin fecha',readonly=True)
    task_deferred_count=fields.Integer('Tareas aplazadas',readonly=True)
    task_deferred_late_count=fields.Integer('Aplazadas vencidas',readonly=True)
    task_unassigned_count=fields.Integer('Tareas sin responsable',readonly=True)
    erp_pending_count=fields.Integer('Documentos ERP pendientes',readonly=True)
    erp_none_count=fields.Integer('Sin despacho (confirmado por ERP)',readonly=True)
    erp_partial_count=fields.Integer('Con despacho físico parcial',readonly=True)
    erp_unknown_count=fields.Integer('Historial físico no concluyente',readonly=True)
    age_d0_2_count=fields.Integer('0 a 2 días',readonly=True)
    age_d3_7_count=fields.Integer('3 a 7 días',readonly=True)
    age_d8_15_count=fields.Integer('8 a 15 días',readonly=True)
    age_d16_30_count=fields.Integer('16 a 30 días',readonly=True)
    age_d31_count=fields.Integer('Más de 30 días',readonly=True)
    departure_late_count=fields.Integer('Salidas atrasadas (sin confirmar ERP)',readonly=True)
    departure_today_count=fields.Integer('Salidas para hoy (con salida creada)',readonly=True)
    departure_undated_count=fields.Integer('Salidas listas sin fecha',readonly=True)
    planned_late_count=fields.Integer('Órdenes con salida prevista vencida y saldo operativo',readonly=True)
    planned_today_count=fields.Integer('Órdenes con salida prevista hoy y saldo operativo',readonly=True)
    planned_future_count=fields.Integer('Órdenes con salida prevista futura y saldo operativo',readonly=True)
    oldest_age=fields.Integer('Mayor antigüedad (días)',readonly=True)
    average_age=fields.Float('Antigüedad promedio (días)',digits=(16,2),readonly=True)
    max_pick_delay=fields.Integer('Mayor atraso de preparación (días)',readonly=True)
    snapshot_at=fields.Datetime('Última carga completa ERP',readonly=True)
    snapshot_warning=fields.Char('Estado de datos ERP',readonly=True)
    refreshed_at=fields.Datetime('Actualizado',readonly=True)
    row_ids=fields.One2many('radis.dispatch.dashboard.row','dashboard_id',readonly=True)

    @api.model
    def action_open_dashboard(self):
        require(self.env,SUP)
        d=self.create({}); return d.action_refresh()

    def _dashboard_guard(self):
        self.ensure_one(); require(self.env,SUP); self.check_access('read')
        if self.company_id!=self.env.company: raise AccessError(_('Seleccione la compañía activa.'))
        controls=self.env['radis.warehouse.control'].search([('company_id','=',self.env.company.id),('dispatch_user_ids','in',[self.env.uid])])
        if self.control_id:
            self.control_id._dispatch_check(); controls=controls & self.control_id
        if self.sector_id and (self.sector_id.company_id!=self.env.company or self.sector_id.level!='sector' or self.sector_id.physical_root_id not in controls.physical_root_id):
            raise AccessError(_('Sector fuera de las bodegas autorizadas.'))
        if not self.date_from or not self.date_to or self.date_from>self.date_to or (self.date_to-self.date_from).days>366:
            raise UserError(_('Seleccione un rango válido de hasta 367 días.'))
        return [('company_id','=',self.env.company.id),('control_id','in',controls.ids)]

    def _period(self):
        tz=ZoneInfo('America/Guayaquil')
        def boundary(day): return datetime.combine(day,time.min,tzinfo=tz).astimezone(timezone.utc).replace(tzinfo=None)
        return boundary(self.date_from),boundary(self.date_to+timedelta(days=1))

    def _stages(self):
        scope=self._dashboard_guard(); start,end=self._period(); today=local_today()
        O=self.env['radis.pick.order']; D=self.env['radis.dispatch']; P=self.env['radis.dispatch.pending.document']
        orders=O.search(scope+[('state','in',['draft','active'])]); active=orders.filtered(lambda o:o.state=='active')
        dispatches=D.search(scope+[('state','in',ACTIVE)])
        busy={(r.control_id.id,r.document_id) for r in orders}|{(r.control_id.id,r.document_id) for r in dispatches}
        pending=P.search(scope).filtered(lambda p:(p.control_id.id,p.document_id) not in busy)
        ready=dispatches.filtered(lambda d:d.state=='ready')
        stages={'unplanned':pending,'draft':orders.filtered(lambda o:o.state=='draft'),
                'picking':active.filtered(lambda o:any(t.remaining>0 and not t.deferred and (not t.scheduled_start or t.scheduled_start<=today) for t in o.task_ids)),
                'consolidation':active.filtered(lambda o:o.pending_consolidation_count>0),
                'release':active.filtered(lambda o:o.available_release_count>0 and o.current_dispatch_id.state in ('preparing','ready','confirmed') and not o._output_blockers()),
                'ready':ready,'no_transport':ready.filtered(lambda d:not d.transport_saved),
                'future':orders.filtered(lambda o:any(t.remaining>0 and not t.deferred and t.scheduled_start and t.scheduled_start>today for t in o.task_ids) or (o.state=='draft' and o.scheduled_start and o.scheduled_start>today)),
                'departure':dispatches.filtered(lambda d:d.state!='preparing' and d.departure_date and d.departure_date>today),
                'deferred':active.filtered(lambda o:o.deferred_count>0),
                'confirmed':D.search(scope+[('state','=','confirmed'),('confirmed_at','>=',start),('confirmed_at','<',end)]),
                 'integration':dispatches.filtered(lambda d:d.state not in ('ready','preparing'))}
        T=self.env['radis.pick.task']
        tasks=T.search(self._metric_scope()+[('order_state','=','active'),('remaining','>',0)])
        working=tasks.filtered(lambda t:not t.deferred)
        for bucket in ('late','today','future','undated'):
            stages['task_'+bucket]=working.filtered(lambda t:schedule_bucket(t.scheduled_start,today)==bucket)
        stages['task_deferred']=tasks.filtered(lambda t:t.deferred)
        stages['task_deferred_late']=stages['task_deferred'].filtered(lambda t:t.scheduled_start and t.scheduled_start<today)
        stages['task_unassigned']=working.filtered(lambda t:not t.user_id)
        all_pending=P.search(scope,order='document_date asc,id asc')
        stages['erp_pending']=all_pending
        for status in ('none','partial','unknown'):
            stages['erp_'+status]=all_pending.filtered(lambda p:p.physical_status==status or (status=='unknown' and not p.physical_status))
        for band,_label in AGE_BUCKETS:
            stages['age_'+band]=all_pending.filtered(lambda p:age_bucket(p.document_date,today)==band)
        # A preparing dispatch is a placeholder until release. Track the outstanding order work independently of an already created partial exit.
        outgoing=dispatches.filtered(lambda d:d.state!='preparing')
        for bucket in ('late','today'):
            stages['departure_'+bucket]=outgoing.filtered(lambda d:schedule_bucket(d.departure_date,today)==bucket)
        stages['departure_undated']=ready.filtered(lambda d:not d.departure_date)
        unreleased=orders.filtered(lambda o:o.state=='draft' or o.open_pick_count or o.pending_consolidation_count or o.available_release_count or o.deferred_count)
        for bucket in ('late','today','future'):
            stages['planned_'+bucket]=unreleased.filtered(lambda o:schedule_bucket(o.planned_departure,today)==bucket)
        return stages

    def _metric_scope(self):
        scope=self._dashboard_guard()
        if self.user_id: scope.append(('user_id','=',self.user_id.id))
        if self.sector_id: scope.append(('sector_id','=',self.sector_id.id))
        return scope

    def action_refresh(self):
        stages=self._stages(); scope=self._metric_scope(); start,end=self._period()
        T=self.env['radis.pick.task']; E=self.env['radis.pick.event']
        # Include tasks with prior deferred events, even when no picks occur in the selected period.
        event_scope=[('task_id.'+k,op,v) for k,op,v in scope]
        period_events=E.search(event_scope+[('create_date','>=',start),('create_date','<',end)])
        tasks=T.search(scope+[('order_state','in',['active','closed']),('assigned_at','<',end),'|',('order_state','=','active'),('write_date','>=',start)]) | period_events.task_id.filtered(lambda t:t.order_state in ('active','closed'))
        active_load=T.search(scope+[('order_state','=','active'),('remaining','>',0)])
        events=E.search([('task_id','in',tasks.ids),('create_date','<',end)],order='create_date,id')
        grouped=defaultdict(list)
        for e in events: grouped[e.task_id.id].append((e.kind,e.create_date))
        stats=defaultdict(lambda:dict(worked=0,finished=0,movements=0,minutes=0.0,stock_wait=0.0,shortages=0,pending=0,deferred=0,late=0,today=0,future=0,undated=0,deferred_late=0,max_delay=0,consolidation=0.0,consolidations=0))
        def key(t): return (t.user_id.id,t.sector_id.id,t.control_id.id)
        operational_day=local_today()
        for t in active_load:
            s=stats[key(t)]; s['deferred' if t.deferred else 'pending']+=1
            bucket=schedule_bucket(t.scheduled_start,operational_day)
            if not t.deferred: s[bucket]+=1
            elif bucket=='late': s['deferred_late']+=1
            s['max_delay']=max(s['max_delay'],days_since(t.scheduled_start,operational_day))
        progress_sum=0.0
        for t in tasks:
            metric=period_metrics(grouped[t.id],start,min(end,fields.Datetime.now())) if start<fields.Datetime.now() else period_metrics([],start,end)
            finished=int(bool(t.completed_at and start<=t.completed_at<end))
            if not (metric['picks'] or metric['deferred_minutes'] or metric['consolidation_count'] or metric['deferrals'] or metric['shortages'] or finished): continue
            s=stats[key(t)]; s['worked']+=int(metric['picks']>0); s['finished']+=finished
            if metric['picks'] and t.assigned>0:
                denominator=t.initial_assigned if t.partial_closed_at else t.assigned
                progress_sum+=min(1.0,t.picked/denominator) if denominator else 0
            s['movements']+=metric['picks']; s['minutes']+=metric['minutes']; s['stock_wait']+=metric['deferred_minutes']
            s['shortages']+=metric['shortages']+metric['deferrals']; s['consolidation']+=metric['consolidation_minutes']; s['consolidations']+=metric['consolidation_count']
        sums={k:sum(s[k] for s in stats.values()) for k in ('worked','finished','movements','minutes','stock_wait','shortages','consolidation','consolidations')}
        rows=[]
        for (u,n,c),s in sorted(stats.items(),key=lambda item:(-item[1]['pending'],-item[1]['worked'],item[0])):
            rows.append(fields.Command.create(dict(user_id=u,sector_id=n,control_id=c,worked=s['worked'],finished=s['finished'],movements=s['movements'],pending=s['pending'],deferred=s['deferred'],late=s['late'],today=s['today'],future=s['future'],undated=s['undated'],deferred_late=s['deferred_late'],max_delay=s['max_delay'],minutes=s['minutes'],stock_wait_hours=s['stock_wait']/60,shortages=s['shortages'])))
        vals={k+'_count':len(v) for k,v in stages.items()}
        vals.update(worked_count=sums['worked'],finished_count=sums['finished'],movements=sums['movements'],shortage_count=sums['shortages'],
                    preparation_progress=100*progress_sum/sums['worked'] if sums['worked'] else 0,
                    observed_avg=sums['minutes']/sums['worked'] if sums['worked'] else 0,stock_wait_hours=sums['stock_wait']/60,
                    consolidation_avg=sums['consolidation']/sums['consolidations'] if sums['consolidations'] else 0,
                    refreshed_at=fields.Datetime.now(),row_ids=[fields.Command.clear()]+rows)
        today=local_today()
        ages=[days_since(p.document_date,today) for p in stages['erp_pending']]
        delays=[days_since(t.scheduled_start,today) for t in stages['task_late']|stages['task_deferred_late']]
        last,warning=self._snapshot_health()
        vals.update(oldest_age=max(ages,default=0),average_age=sum(ages)/len(ages) if ages else 0,
                    max_pick_delay=max(delays,default=0),snapshot_at=last,snapshot_warning=warning)
        self.write(vals)
        return {'type':'ir.actions.act_window','name':self._description,'res_model':self._name,'res_id':self.id,'view_mode':'form','views':[[False,'form']],'target':'current'}

    def _snapshot_health(self):
        self._dashboard_guard()
        # Only company-level freshness metadata, not unrestricted ERP document counts.
        cfg=self.env['radis.dispatch.config'].sudo().search([('company_id','=',self.env.company.id),('active','=',True)],limit=1)
        last=cfg.pending_last_sync if cfg else False
        if not last: warning='Sin carga completa registrada'
        elif cfg.pending_last_error: warning='Última consulta con error; se conserva la carga anterior'
        elif fields.Datetime.now()-last>timedelta(minutes=30): warning='Carga con más de 30 minutos; sincronice antes de decidir'
        else: warning='Carga reciente (no sustituye validación ERP final)'
        if cfg and cfg.pending_unmapped_count:
            warning += ' | Hay bodegas no vinculadas; revise Conexión ERP con el administrador.'
        return last,warning

    def _open_stage(self,stage):
        action=window(self._stages()[stage],self._fields[stage+'_count'].string)
        action['context']={'tz':'America/Guayaquil'}
        return action
    def action_unplanned(self): return self._open_stage('unplanned')
    def action_draft(self): return self._open_stage('draft')
    def action_picking(self): return self._open_stage('picking')
    def action_consolidation(self): return self._open_stage('consolidation')
    def action_release(self): return self._open_stage('release')
    def action_ready(self): return self._open_stage('ready')
    def action_no_transport(self): return self._open_stage('no_transport')
    def action_future(self): return self._open_stage('future')
    def action_departure(self): return self._open_stage('departure')
    def action_deferred(self): return self._open_stage('deferred')
    def action_confirmed(self): return self._open_stage('confirmed')
    def action_integration(self): return self._open_stage('integration')

    def action_task_late(self): return self._open_stage('task_late')
    def action_task_today(self): return self._open_stage('task_today')
    def action_task_future(self): return self._open_stage('task_future')
    def action_task_undated(self): return self._open_stage('task_undated')
    def action_task_deferred(self): return self._open_stage('task_deferred')
    def action_task_deferred_late(self): return self._open_stage('task_deferred_late')
    def action_task_unassigned(self): return self._open_stage('task_unassigned')
    def action_erp_pending(self): return self._open_stage('erp_pending')
    def action_erp_none(self): return self._open_stage('erp_none')
    def action_erp_partial(self): return self._open_stage('erp_partial')
    def action_erp_unknown(self): return self._open_stage('erp_unknown')
    def action_age_d0_2(self): return self._open_stage('age_d0_2')
    def action_age_d3_7(self): return self._open_stage('age_d3_7')
    def action_age_d8_15(self): return self._open_stage('age_d8_15')
    def action_age_d16_30(self): return self._open_stage('age_d16_30')
    def action_age_d31(self): return self._open_stage('age_d31')
    def action_departure_late(self): return self._open_stage('departure_late')
    def action_departure_today(self): return self._open_stage('departure_today')
    def action_departure_undated(self): return self._open_stage('departure_undated')
    def action_planned_late(self): return self._open_stage('planned_late')
    def action_planned_today(self): return self._open_stage('planned_today')
    def action_planned_future(self): return self._open_stage('planned_future')


class DashboardRow(models.TransientModel):
    _name='radis.dispatch.dashboard.row'
    _description='Indicadores por responsable, sector y bodega'
    dashboard_id=fields.Many2one('radis.dispatch.dashboard',required=True,ondelete='cascade')
    user_id=fields.Many2one('res.users',string='Responsable')
    sector_id=fields.Many2one('radis.warehouse.node',string='Sector')
    control_id=fields.Many2one('radis.warehouse.control',string='Bodega')
    worked=fields.Integer('Con recogidas')
    finished=fields.Integer('Terminadas')
    movements=fields.Integer('Recogidas')
    pending=fields.Integer('Pendientes activos')
    deferred=fields.Integer('Aplazadas activas')
    minutes=fields.Float('Minutos observados',digits=(16,2))
    stock_wait_hours=fields.Float('Horas-tarea aplazadas',digits=(16,2))
    shortages=fields.Integer('Faltantes / aplazamientos')

    late=fields.Integer('Atrasadas')
    today=fields.Integer('Hoy')
    future=fields.Integer('Futuras')
    undated=fields.Integer('Sin fecha')
    deferred_late=fields.Integer('Aplazadas vencidas')
    max_delay=fields.Integer('Mayor atraso (días)')
