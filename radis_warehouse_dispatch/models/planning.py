"""Zone picking. Keep physical assignments, preparation and ERP outputs distinct."""
from collections import defaultdict
from psycopg2 import IntegrityError
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError
from .config import OP, SUP, ADM, require
from .dispatch import validated, ACTIVE
from . import logic, planning_logic as pl


def amount(n, unit, serial=False):
    return validated(logic.quantity, n, unit, serial)


def company_lock(env, company):
    # Serialize assignment/reassignment and series holds per company, including legacy picking.
    env.cr.execute('SELECT pg_advisory_xact_lock(%s,%s)', (190318, company.id))
    # A row version change forces a serialization failure on stale REPEATABLE READ snapshots.
    env.cr.execute('INSERT INTO radis_pick_company_mutex(company_id, version) VALUES (%s,1) ON CONFLICT (company_id) DO UPDATE SET version=radis_pick_company_mutex.version+1', (company.id,))


def form(rec):
    return {'type':'ir.actions.act_window','res_model':rec._name,'res_id':rec.id,'view_mode':'form','views':[[False,'form']],'target':'current'}


class NodeResponsibility(models.Model):
    _inherit = 'radis.warehouse.node'
    dispatch_responsible_ids = fields.Many2many('res.users','radis_pick_node_user_rel','node_id','user_id',string='Responsables de picking')

    @api.model_create_multi
    def create(self, vals_list):
        if any('dispatch_responsible_ids' in v for v in vals_list): require(self.env, ADM)
        return super().create(vals_list)

    def write(self, vals):
        if 'dispatch_responsible_ids' in vals:
            require(self.env, ADM)
            for company in self.mapped('company_id').sorted('id'): company_lock(self.env,company)
        return super().write(vals)


class PickOrder(models.Model):
    _name = 'radis.pick.order'
    _description = 'Orden de preparación por sectores'
    _order = 'priority desc, planned_date, id'
    name = fields.Char(required=True, readonly=True)
    company_id = fields.Many2one('res.company', required=True, index=True)
    control_id = fields.Many2one('radis.warehouse.control', required=True, index=True, ondelete='restrict')
    document_id = fields.Char(required=True, index=True)
    document_number = fields.Char('Documento a trasladar', required=True)
    customer = fields.Char('Destinatario')
    current_dispatch_id = fields.Many2one('radis.dispatch', ondelete='restrict', string='Salida actual')
    dispatch_ids = fields.One2many('radis.dispatch','pick_order_id',string='Salidas')
    line_ids = fields.One2many('radis.pick.order.line','order_id',string='Planificación')
    task_ids = fields.One2many('radis.pick.task','order_id',string='Tareas')
    state = fields.Selection([('draft','Sin publicar'),('active','Planificada'),('closed','Cerrada'),('cancelled','Cancelada')],default='draft',required=True,index=True)
    priority = fields.Selection([('0','Normal'),('1','Alta'),('2','Urgente')],default='0',required=True)
    planned_date = fields.Datetime('Fecha objetivo',default=fields.Datetime.now,required=True)
    planned_by = fields.Many2one('res.users',string='Planificado por',readonly=True)
    published_at = fields.Datetime('Publicado el',readonly=True)
    staging = fields.Char('Zona de consolidación',help='Código físico del área o posición de staging.')
    close_reason=fields.Text('Motivo de cierre de pendientes')
    progress = fields.Float('Avance por líneas (%)',compute='_progress',store=True)
    complete_lines = fields.Integer('Líneas preparadas',compute='_progress',store=True)
    task_count = fields.Integer('Tareas',compute='_progress',store=True)
    exception_count = fields.Integer('Sin asignar',compute='_progress',store=True)
    deferred_count = fields.Integer('Tareas para próximo envío',compute='_progress',store=True)

    def init(self):
        self.env.cr.execute('CREATE TABLE IF NOT EXISTS radis_pick_company_mutex (company_id INTEGER PRIMARY KEY, version BIGINT NOT NULL)')
        self.env.cr.execute("CREATE UNIQUE INDEX IF NOT EXISTS radis_pick_order_active_uq ON radis_pick_order(company_id,control_id,document_id) WHERE state IN ('draft','active')")

    @api.depends('line_ids.planned','task_ids.assigned','task_ids.picked','task_ids.user_id','task_ids.deferred','task_ids.consolidated','task_ids.released')
    def _progress(self):
        for o in self:
            lines = o.line_ids.filtered(lambda l:l.planned>0)
            ratios = [min(1, sum(l.task_ids.mapped('picked')) / l.planned) for l in lines]
            o.progress = 100 * sum(ratios) / len(ratios) if ratios else 0
            o.complete_lines = sum(x >= 1-1e-9 for x in ratios)
            o.task_count = len(o.task_ids.filtered(lambda t:t.assigned>0))
            o.exception_count = len(o.task_ids.filtered(lambda t:not t.user_id and t.assigned>t.picked and not t.deferred))
            o.deferred_count = len(o.task_ids.filtered(lambda t:t.deferred and t.assigned>t.picked))

    def _guard(self):
        self.ensure_one(); require(self.env,SUP); self.check_access('read'); self.control_id._dispatch_check()

    def _lock(self):
        self.ensure_one(); company_lock(self.env,self.company_id)
        self.flush_recordset()
        self.env.cr.execute('SELECT id FROM radis_pick_order WHERE id=%s FOR UPDATE',(self.id,))
        self.invalidate_recordset(); self.line_ids.invalidate_recordset(); self.task_ids.invalidate_recordset(); self.sudo().write({'write_date':fields.Datetime.now()})

    def write(self, vals):
        if not self.env.su:
            if set(vals)-{'priority','planned_date','staging','line_ids','close_reason'}: raise AccessError(_('Use las acciones de planificación.'))
            for o in self: o._guard(); o._lock()
            if any(o.state not in ('draft','active') for o in self): raise UserError(_('Orden cerrada.'))
            if 'line_ids' in vals:
                if len(self)!=1 or self.state!='draft' or any(c[0]!=1 or c[1] not in self.line_ids.ids or set(c[2])!={'planned'} for c in vals['line_ids']): raise AccessError(_('Solo se permite modificar cantidades de líneas existentes en borrador.'))
        return super().write(vals)

    @api.model
    def _from_document(self, control, doc):
        require(self.env,SUP); control._dispatch_check(); company_lock(self.env,control.company_id)
        existing=self.search([('company_id','=',control.company_id.id),('control_id','=',control.id),('document_id','=',doc),('state','in',['draft','active'])],limit=1)
        if existing: return existing
        d=self.env['radis.dispatch']._start(control,doc)
        if d.state!='preparing' or d.pick_order_id or any(d.line_ids.mapped('picked')) or d.line_ids.serial_ids:
            raise UserError(_('Existe una preparación anterior. Finalícela o cancele antes de planificar por sectores.'))
        if any(not l.product_id for l in d.line_ids): raise UserError(_('Homologue todos los SKU en el catálogo Odoo antes de planificar.'))
        o=self.sudo().create({'name':'OP-'+d.name,'company_id':d.company_id.id,'control_id':control.id,'document_id':d.document_id,
            'document_number':d.invoice_number,'customer':d.customer_name,'current_dispatch_id':d.id,
            'line_ids':[fields.Command.create({'source_line_id':l.id,'planned':l.pending}) for l in d.line_ids]})
        d.sudo().write({'pick_order_id':o.id})
        return o.with_env(self.env)

    def _candidate_locations(self, line):
        self.ensure_one()
        A=self.env['radis.warehouse.assignment'].sudo()
        return A.search([('company_id','=',self.company_id.id),('physical_root_id','=',self.control_id.physical_root_id.id),('product_id','=',line.product_id.id)]).location_id

    def _candidates(self,line):
        locations=self._candidate_locations(line)
        operator_group=self.env.ref(OP)
        eligible=self.control_id.sudo().dispatch_user_ids.filtered(lambda u:u.active and not u.share and self.company_id in u.company_ids and operator_group.id in u.groups_id.ids)
        # Only explicit responsibility over an actual SKU sector qualifies.
        # Block/galpón responsibility is not a picking authorization.
        sectors=locations.parent_id.filtered(lambda n:n.level=='sector')
        return pl.sector_candidates(
            {sector.id: sector.dispatch_responsible_ids.ids for sector in sectors},
            eligible.ids,
        )

    def _load(self):
        load=defaultdict(int)
        for t in self.env['radis.pick.task'].sudo().search([('company_id','=',self.company_id.id),('order_id.state','=','active'),('user_id','!=',False)]):
            if t.picked < t.assigned and not t.deferred: load[t.user_id.id]+=1
        return load

    def _make_task(self,line,qty,pair,excluded=(),schedule=None,packaging_note=None):
        task=self.env['radis.pick.task'].sudo().create({'order_id':self.id,'order_line_id':line.id,'assigned':qty,
            'sector_id':pair[0] if pair else False,'user_id':pair[1] if pair else False,'initial_assigned':qty,
            'excluded_sector_ids':[fields.Command.set(list(excluded))], 'assigned_at':fields.Datetime.now(), **(schedule or {})})
        task._event('assigned',0,reason=' · '.join(filter(None,[('Asignación automática' if pair else 'Sin sector/responsable disponible'),packaging_note])))
        return task

    def action_publish_selected(self):
        require(self.env,SUP)
        for o in self.sorted('id'): o.action_publish()
        return True

    def action_publish(self):
        self._guard(); self._lock()
        if self.state!='draft': raise UserError(_('La orden ya fue publicada.'))
        if not self.staging: raise UserError(_('Identifique la posición de consolidación.'))
        d=self.current_dispatch_id; d._lock(); info=d._refresh(validate=False)
        by={x['linea_id']:x for x in info['productos']}
        if not any(l.planned for l in self.line_ids): raise UserError(_('Planifique al menos una cantidad positiva.'))
        load=self._load()
        for l in self.line_ids:
            n=amount(l.planned,l.unit,l.requires_serial)
            manual=l.task_ids
            allocated=round(sum(manual.mapped('assigned')),6)
            if allocated>n: raise UserError(_('La división supera la cantidad planificada de %s.') % l.sku)
            if not n: continue
            latest=by.get(l.line_key,{})
            if latest.get('sku')!=l.sku or latest.get('unidad')!=l.unit or latest.get('requiere_serie')!=l.requires_serial or n>latest.get('cantidad_pendiente',0): raise UserError(_('Cambió el saldo o identidad de %s.') % l.sku)
            candidates=self._candidates(l)
            for task in manual.filtered(lambda t:t.assigned>0):
                if (task.sector_id.id,task.user_id.id) not in candidates:
                    raise UserError(_('Revise el sector y responsable de la tarea %s antes de publicar.') % task.task_label)
                task.sudo().write({'assigned_at':fields.Datetime.now()})
                task._event('assigned',0,reason='Tarea publicada')
                load[task.user_id.id]+=1
            remainder=round(n-allocated,6)
            if remainder>0:
                pair=pl.choose(candidates,load)
                self._make_task(l,remainder,pair)
                if pair: load[pair[1]]+=1
        self.sudo().write({'state':'active','planned_by':self.env.uid,'published_at':fields.Datetime.now()})
        return True

    def _cached_detail(self):
        return self.current_dispatch_id._detail()

    def _check_cached(self,line,new_prepared=0):
        data=self._cached_detail(); by={x['linea_id']:x for x in data['productos']}; latest=by.get(line.line_key,{})
        if latest.get('sku')!=line.sku or latest.get('unidad')!=line.unit or latest.get('requiere_serie')!=line.requires_serial:
            raise UserError(_('La línea cambió en la última sincronización ERP.'))
        # Released counts only include currently reserved or confirmed output. For a pending output, ERP
        # may already have registered it; do not allow more picks until it is resolved.
        d=self.current_dispatch_id
        if d.state not in ('preparing','ready','confirmed'): raise UserError(_('Espere la resolución de la salida actual antes de registrar más preparación.'))
        # Ready is still local, hence its release counts toward pending ERP.
        ready_qty=sum(r.quantity for r in self.env['radis.pick.release'].sudo().search([('dispatch_id','=',d.id),('task_id.order_line_id','=',line.id),('restored','=',False)])) if d.state=='ready' else 0
        outstanding=round(sum(t.picked-t.released for t in line.task_ids)+new_prepared+ready_qty,6)
        if outstanding>latest.get('cantidad_pendiente',0): raise UserError(_('Saldo de la última sincronización insuficiente para la preparación acumulada de %s.')%line.sku)

    def action_release(self, task_ids=None, task_quantities=None):
        self._guard(); self._lock()
        if self.state!='active': raise UserError(_('Orden no activa.'))
        previous=self.current_dispatch_id
        if previous.state not in ('preparing','confirmed'): raise UserError(_('Existe una salida pendiente de resolución.'))
        allocations=[(t,round(t.consolidated-t.released,6)) for t in self.task_ids if round(t.consolidated-t.released,6)>0]
        if task_ids is not None:
            if not isinstance(task_ids,list) or any(type(i) is not int for i in task_ids) or not task_ids or not set(task_ids).issubset({t.id for t,q in allocations}):
                raise UserError(_('Seleccione tareas de esta orden con cantidades consolidadas disponibles.'))
            allocations=[(t,q) for t,q in allocations if t.id in task_ids]
        if task_quantities is not None:
            if not isinstance(task_quantities, dict) or set(task_quantities) != {str(t.id) for t,q in allocations}:
                raise UserError(_('Selección de cantidades inválida.'))
            selected=[]
            for t,q in allocations:
                n=amount(task_quantities[str(t.id)],t.unit,t.requires_serial)
                if not 0<n<=q or (t.requires_serial and n!=q):
                    raise UserError(_('Cantidad de salida inválida: no supere lo consolidado; para series seleccione la tarea completa.'))
                selected.append((t,n))
            allocations=selected
        if not allocations: raise UserError(_('No hay mercadería consolidada disponible.'))
        if previous.state=='confirmed':
            d=self.env['radis.dispatch']._start(self.control_id,self.document_id)
            if d.pick_order_id or d.state!='preparing' or any(d.line_ids.mapped('picked')): raise UserError(_('Existe otra salida activa.'))
            if any(d[k]!=previous[k] for k in ('invoice_number','invoice_key','customer_id_number','customer_code','destination','destination_code')): raise UserError(_('El documento o destinatario cambió desde la salida anterior. Concilie antes de continuar.'))
            d.sudo().write({'pick_order_id':self.id}); self.sudo().write({'current_dispatch_id':d.id})
        else: d=previous
        d._lock(); info=d._refresh(validate=False)
        lines={l.line_key:l for l in d.line_ids}; totals=defaultdict(float)
        for t,q in allocations:
            l=lines.get(t.order_line_id.line_key)
            if not l or l.product_id!=t.product_id or l.unit!=t.unit or l.requires_serial!=t.requires_serial: raise UserError(_('La línea de salida ya no coincide con la preparación.'))
            totals[l.id]=round(totals[l.id]+q,6)
            if totals[l.id]>l.pending: raise UserError(_('El saldo ERP cambió; revise %s.')%l.sku)
            release=self.env['radis.pick.release'].sudo().create({'task_id':t.id,'dispatch_id':d.id,'quantity':q})
            if t.requires_serial:
                serials=t.serial_ids.filtered(lambda s:s.consolidated and not s.release_id)
                if len(serials)!=q: raise UserError(_('Series consolidadas inconsistentes.'))
                for s in serials:
                    # Local unique holds remain enforced; ERP checks every series at final preflight.
                    self.env['radis.dispatch.serial'].sudo().create({'line_id':l.id,'serial':s.serial,'actor_id':s.actor_id.id,'location_id':s.location_id.id,'location_path':s.location_id.full_code})
                serials.sudo().write({'release_id':release.id,'active_hold':False})
            t.sudo().write({'released':round(t.released+q,6)})
            t._event('released',q,reason=d.name)
        for l in d.line_ids: l.sudo().write({'picked':totals.get(l.id,0)})
        d._refresh(complete=True)
        d.sudo().write({'state':'ready','ready_at':fields.Datetime.now(),'owner_id':self.env.uid})
        d._event('Salida consolidada localmente desde '+self.name+'; pendiente de validación ERP')
        return d.action_form()

    def action_restore(self):
        self._guard(); self._lock(); d=self.current_dispatch_id; d._lock()
        if self.state!='active' or d.state not in ('ready','cancelled'): raise UserError(_('Solo salida sin envío o cancelada definitivamente por el flujo ERP.'))
        if d.state=='ready':
            if d.reservation or d.access_key or d.batch_id: raise UserError(_('Salida con integración iniciada.'))
            d.sudo().write({'state':'cancelled'}); d.line_ids.serial_ids.sudo().write({'active_hold':False})
        for r in self.env['radis.pick.release'].sudo().search([('dispatch_id','=',d.id),('restored','=',False)]):
            t=r.task_id; serials=t.serial_ids.filtered(lambda s:s.release_id==r)
            for s in serials:
                if self.env['radis.dispatch.serial'].sudo().search_count([('company_id','=',self.company_id.id),('serial','=',s.serial),('active_hold','=',True)]): raise UserError(_('Serie ahora reservada en otra salida: %s')%s.serial)
                if self.env['radis.pick.serial'].sudo().search_count([('company_id','=',self.company_id.id),('serial','=',s.serial),('active_hold','=',True)]): raise UserError(_('Serie ahora reservada en otra tarea: %s')%s.serial)
            serials.sudo().write({'release_id':False,'active_hold':True})
            t.sudo().write({'released':round(t.released-r.quantity,6)}); r.write({'restored':True}); t._event('restored',r.quantity,reason=d.name)
        # The cancelled output is historical. Start a fresh shell from ERP before allowing picks/releases.
        fresh=self.env['radis.dispatch']._start(self.control_id,self.document_id)
        if fresh.pick_order_id or fresh.state!='preparing' or any(fresh.line_ids.mapped('picked')): raise UserError(_('Existe otra preparación activa.'))
        fresh.sudo().write({'pick_order_id':self.id}); self.sudo().write({'current_dispatch_id':fresh.id})
        return True

    def action_close(self):
        self._guard(); self._lock()
        if self.state!='active' or self.current_dispatch_id.state!='confirmed' or any(round(t.assigned-t.released,6)>0 for t in self.task_ids): raise UserError(_('Hay cantidades planificadas sin despacho confirmado.'))
        self.sudo().write({'state':'closed'}); return True

    def action_close_pending(self):
        self._guard(); self._lock(); d=self.current_dispatch_id; d._lock()
        if self.state!='active' or d.state not in ('preparing','confirmed') or not (self.close_reason or '').strip(): raise UserError(_('Indique motivo y resuelva primero la salida actual.'))
        if any(round(t.picked-t.released,6)>0 for t in self.task_ids): raise UserError(_('Existe mercadería preparada sin salida. Debe consolidarla o devolverla al sector antes de cerrar.'))
        for t in self.task_ids.filtered(lambda t:t.remaining>0):
            t._event('closed_pending',t.remaining,reason=self.close_reason)
        if d.state=='preparing': d.sudo().write({'state':'cancelled'})
        self.sudo().write({'state':'closed'}); return True

    def action_cancel_draft(self):
        self._guard(); self._lock()
        if self.state!='draft': raise UserError(_('Solo se cancela una planificación no publicada.'))
        d=self.current_dispatch_id; d._lock()
        if d.state!='preparing': raise UserError(_('Salida no editable.'))
        d.sudo().write({'state':'cancelled'}); self.sudo().write({'state':'cancelled'}); return True


class PickOrderLine(models.Model):
    _name='radis.pick.order.line'
    _description='Producto planificado'
    _rec_name='product_id'
    order_id=fields.Many2one('radis.pick.order',required=True,ondelete='cascade',index=True)
    source_line_id=fields.Many2one('radis.dispatch.line',required=True,ondelete='restrict')
    product_id=fields.Many2one(related='source_line_id.product_id',store=True)
    line_key=fields.Char(related='source_line_id.line_key',store=True)
    sku=fields.Char(related='source_line_id.sku',store=True)
    unit=fields.Selection(related='source_line_id.unit',store=True)
    requires_serial=fields.Boolean(related='source_line_id.requires_serial',store=True)
    pending=fields.Float(related='source_line_id.pending',digits=(18,6))
    planned=fields.Float('A preparar',digits=(18,6),required=True)
    task_ids=fields.One2many('radis.pick.task','order_line_id')

    def write(self,vals):
        if not self.env.su:
            if set(vals)!={'planned'}: raise AccessError(_('Solo se modifica la cantidad planificada.'))
            for l in self:
                l.order_id._guard(); l.order_id._lock()
                if l.order_id.state!='draft' or amount(vals['planned'],l.unit,l.requires_serial)>l.pending: raise UserError(_('Cantidad o estado inválido.'))
                if round(sum(l.task_ids.mapped('assigned')),6)>amount(vals['planned'],l.unit,l.requires_serial):
                    raise UserError(_('La cantidad no puede ser menor a las tareas ya distribuidas.'))
        return super().write(vals)


class PickTask(models.Model):
    _name='radis.pick.task'
    _description='Tarea de picking por producto y sector'
    _rec_name='task_label'
    task_label=fields.Char(compute='_label')
    can_operate=fields.Boolean(compute='_compute_can_operate')

    @api.depends('user_id','order_state','remaining','deferred')
    @api.depends_context('uid')
    def _compute_can_operate(self):
        for task in self:
            task.can_operate=task.user_id==self.env.user and task.order_state=='active' and task.remaining>0 and not task.deferred


    @api.depends('sku','scheduled_start','user_id','consolidated','released')
    def _label(self):
        for t in self:
            t.task_label='TAR-%s · %s · %s · %s · consolidado libre %s'%(t.id or 'Nuevo',t.sku or '',t.scheduled_start or 'Sin fecha',t.user_id.name or 'Sin responsable',round(t.consolidated-t.released,6))
    _order='priority desc, scheduled_start, id'
    order_id=fields.Many2one('radis.pick.order',required=True,ondelete='restrict',index=True)
    order_line_id=fields.Many2one('radis.pick.order.line',required=True,ondelete='restrict')
    company_id=fields.Many2one(related='order_id.company_id',store=True,index=True)
    control_id=fields.Many2one(related='order_id.control_id',store=True,index=True)
    document_number=fields.Char(related='order_id.document_number',store=True)
    order_state=fields.Selection(related='order_id.state',store=True,index=True)
    priority=fields.Selection([('0','Normal'),('1','Alta'),('2','Urgente')],compute='_task_priority',store=True,index=True)
    task_priority=fields.Selection([('0','Normal'),('1','Alta'),('2','Urgente')],string='Prioridad individual',copy=False)

    @api.depends('task_priority','order_id.priority')
    def _task_priority(self):
        for t in self: t.priority=t.task_priority or t.order_id.priority or '0'
    planned_date=fields.Datetime(related='order_id.planned_date',store=True)
    staging=fields.Char(related='order_id.staging',store=True)
    product_id=fields.Many2one(related='order_line_id.product_id',store=True)
    sku=fields.Char(related='order_line_id.sku',store=True)
    unit=fields.Selection(related='order_line_id.unit',store=True)
    requires_serial=fields.Boolean(related='order_line_id.requires_serial',store=True)
    sector_id=fields.Many2one('radis.warehouse.node',string='Sector',ondelete='restrict',index=True)
    user_id=fields.Many2one('res.users',string='Responsable',ondelete='restrict',index=True)
    excluded_sector_ids=fields.Many2many('radis.warehouse.node','radis_pick_task_excluded_rel','task_id','sector_id')
    initial_assigned=fields.Float('Asignado originalmente',digits=(18,6),required=True)
    transferred_out=fields.Float('Transferido a otros sectores',compute='_status',store=True,digits=(18,6))
    assigned=fields.Float('Asignado',digits=(18,6),required=True)
    picked=fields.Float('Preparado',digits=(18,6),default=0)
    consolidated=fields.Float('Consolidado',digits=(18,6),default=0)
    released=fields.Float('Incluido en salidas',digits=(18,6),default=0)
    remaining=fields.Float('Por preparar',compute='_status',store=True,digits=(18,6))
    deferred=fields.Boolean('Saldo para próximo envío',default=False,readonly=True)
    deferred_reason=fields.Text('Motivo del faltante',readonly=True)
    state=fields.Selection([('deferred','Para próximo envío'),('unassigned','Sin asignar'),('pending','Pendiente'),('progress','En preparación'),('partial','Parcial'),('prepared','Preparada'),('consolidated','Consolidada'),('released','En salida'),('transferred','Transferida')],compute='_status',store=True,index=True)
    assigned_at=fields.Datetime('Asignado el',required=True)
    started_at=fields.Datetime('Inicio')
    completed_at=fields.Datetime('Fin preparación')
    consolidated_at=fields.Datetime('Consolidación completa')
    wait_minutes=fields.Float('Espera hasta inicio (min)',compute='_times',store=True,aggregator='avg')
    work_minutes=fields.Float('Tiempo transcurrido preparación (min)',compute='_times',store=True,aggregator='avg')
    finished_count=fields.Integer('Tareas preparadas',compute='_status',store=True)
    consolidation_minutes=fields.Float('Espera hasta consolidación (min)',compute='_times',store=True,aggregator='avg')
    event_ids=fields.One2many('radis.pick.event','task_id')
    serial_ids=fields.One2many('radis.pick.serial','task_id')
    location_ids=fields.Many2many('radis.warehouse.node',compute='_locations',string='Ubicaciones del sector')
    _sql_constraints=[('quantities','check(assigned >= picked AND picked >= consolidated AND consolidated >= released AND released >= 0)','Cantidades de tarea inconsistentes.')]

    @api.constrains('assigned','picked','consolidated','released')
    def _check_quantities(self):
        for t in self: validated(pl.check_quantities,t.assigned,t.picked,t.consolidated,t.released)

    @api.depends('initial_assigned','assigned','picked','consolidated','released','user_id','started_at','deferred')
    def _status(self):
        for t in self:
            t.remaining=round(t.assigned-t.picked,6)
            t.transferred_out=round(t.initial_assigned-t.assigned,6)
            t.finished_count=int(t.assigned>0 and t.remaining==0)
            t.state=('transferred' if not t.assigned else 'deferred' if t.deferred and t.remaining>0 else 'unassigned' if not t.user_id else 'released' if t.released==t.assigned else 'consolidated' if t.consolidated==t.assigned else 'prepared' if t.picked==t.assigned else 'partial' if t.picked else 'progress' if t.started_at else 'pending')

    @api.depends('assigned_at','started_at','completed_at','consolidated_at')
    def _times(self):
        for t in self:
            t.wait_minutes=(t.started_at-t.assigned_at).total_seconds()/60 if t.started_at and t.assigned_at else 0
            t.work_minutes=(t.completed_at-t.started_at).total_seconds()/60 if t.completed_at and t.started_at else 0
            t.consolidation_minutes=max(0,(t.consolidated_at-t.completed_at).total_seconds()/60) if t.consolidated_at and t.completed_at else 0

    def _locations(self):
        for t in self:
            t.location_ids=t.order_id.sudo()._candidate_locations(t.order_line_id.sudo()).filtered(lambda n:n.parent_id==t.sector_id)

    def _guard(self, supervisor=False):
        self.ensure_one(); require(self.env,SUP if supervisor else OP); self.check_access('read'); self.control_id._dispatch_check()
        if not supervisor:
            if self.user_id!=self.env.user: raise AccessError(_('Tarea asignada a otro responsable.'))
            if (self.sector_id.id,self.env.uid) not in self.order_id.sudo()._candidates(self.order_line_id.sudo()): raise AccessError(_('Ya no tiene autorización sobre este sector o producto.'))
        self.order_id.sudo()._lock(); self.invalidate_recordset()
        self.check_access('read')
        if not supervisor and self.user_id!=self.env.user: raise AccessError(_('Responsable cambió.'))
        if not supervisor and (self.sector_id.id,self.env.uid) not in self.order_id.sudo()._candidates(self.order_line_id.sudo()): raise AccessError(_('La autorización del sector o producto cambió.'))
        if self.order_state!='active': raise UserError(_('La orden no está publicada o ya cerró.'))

    def _event(self,kind,qty,location=None,serial=None,reason=None):
        self.env['radis.pick.event'].sudo().create({'task_id':self.id,'kind':kind,'quantity':qty,'location_id':location.id if location else False,
            'serial':serial or False,'reason':reason or False,'actor_id':self.env.uid,
            'scheduled_on':self.scheduled_start,'priority_on':self.priority})

    def _check_not_deferred(self):
        if self.deferred: raise UserError(_('Saldo reservado para próximo envío. El supervisor debe reactivarlo.'))

    def action_defer(self):
        self._guard(supervisor=True)
        self._check_not_deferred()
        if self.remaining<=0: raise UserError(_('No hay saldo por dejar pendiente.'))
        return self.env['radis.pick.operation'].create({'task_id':self.id,'mode':'defer'})._open()

    def action_resume(self):
        self._guard(supervisor=True)
        if not self.deferred or self.remaining<=0: raise UserError(_('No hay saldo aplazado.'))
        if self.order_id.current_dispatch_id.state not in ('preparing','confirmed'):
            raise UserError(_('Resuelva primero la salida actual.'))
        self.sudo().write({'deferred':False})
        self._event('resumed',self.remaining,reason=self.deferred_reason)
        return True

    def action_start(self):
        self._guard()
        self._check_not_deferred()
        if self.remaining<=0: raise UserError(_('No hay saldo por preparar.'))
        if not self.started_at:
            self.sudo().write({'started_at':fields.Datetime.now()}); self._event('start',0)
        return True

    def action_operate(self):
        self._guard()
        self._check_not_deferred()
        return self.env['radis.pick.operation'].create({'task_id':self.id,'mode':'pick'})._open()

    def action_correct(self):
        self._guard(supervisor=True)
        return self.env['radis.pick.operation'].create({'task_id':self.id,'mode':'correct'})._open()

    def action_transfer(self):
        self._guard(supervisor=True)
        return self.env['radis.pick.operation'].create({'task_id':self.id,'mode':'transfer'})._open()

    def action_shortage(self):
        self._guard(supervisor=True)
        self._check_not_deferred()
        return self.env['radis.pick.operation'].create({'task_id':self.id,'mode':'shortage'})._open()

    def action_consolidate(self):
        self._guard(supervisor=True)
        return self.env['radis.pick.operation'].create({'task_id':self.id,'mode':'consolidate'})._open()


class PickEvent(models.Model):
    _name='radis.pick.event'
    _description='Movimiento y auditoría de picking'
    _order='id desc'
    task_id=fields.Many2one('radis.pick.task',required=True,ondelete='restrict',index=True)
    company_id=fields.Many2one(related='task_id.company_id',store=True)
    control_id=fields.Many2one(related='task_id.control_id',store=True)
    sector_id=fields.Many2one(related='task_id.sector_id',store=True)
    product_id=fields.Many2one(related='task_id.product_id',store=True)
    unit=fields.Selection(related='task_id.unit',store=True)
    actor_id=fields.Many2one('res.users',required=True,index=True)
    kind=fields.Selection([(k,v) for k,v in [('assigned','Asignación'),('start','Inicio'),('pick','Preparación'),('consolidate','Consolidación'),('transfer','Traspaso'),('shortage','Faltante'),('released','Salida'),('restored','Restitución'),('corrected','Corrección / devolución al sector'),('closed_pending','Cierre de saldo planificado'),('deferred','Saldo para próximo envío'),('resumed','Saldo reactivado'),('scheduled','Programación de tarea'),('unallocated','Saldo liberado para nueva planificación')]],required=True)
    scheduled_on=fields.Date('Fecha programada al registrar',readonly=True)
    priority_on=fields.Selection([('0','Normal'),('1','Alta'),('2','Urgente')],string='Prioridad al registrar',readonly=True)
    quantity=fields.Float(digits=(18,6))
    location_id=fields.Many2one('radis.warehouse.node',ondelete='restrict')
    serial=fields.Char()
    reason=fields.Text('Motivo / referencia')


class PickSerial(models.Model):
    _name='radis.pick.serial'
    _description='Serie preparada en sector'
    task_id=fields.Many2one('radis.pick.task',required=True,ondelete='restrict',index=True)
    company_id=fields.Many2one(related='task_id.company_id',store=True,index=True)
    serial=fields.Char(required=True,index=True)
    actor_id=fields.Many2one('res.users',required=True)
    location_id=fields.Many2one('radis.warehouse.node',required=True,ondelete='restrict')
    consolidated=fields.Boolean(default=False)
    active_hold=fields.Boolean(default=True,index=True)
    release_id=fields.Many2one('radis.pick.release',ondelete='restrict')

    def init(self):
        self.env.cr.execute('CREATE UNIQUE INDEX IF NOT EXISTS radis_pick_serial_hold_uq ON radis_pick_serial(company_id,serial) WHERE active_hold')


class PickRelease(models.Model):
    _name='radis.pick.release'
    _description='Asignación de mercadería consolidada a una salida'
    task_id=fields.Many2one('radis.pick.task',required=True,ondelete='restrict')
    dispatch_id=fields.Many2one('radis.dispatch',required=True,ondelete='restrict',index=True)
    quantity=fields.Float(required=True,digits=(18,6))
    restored=fields.Boolean(default=False)


class DispatchPlanning(models.Model):
    _inherit='radis.dispatch'
    pick_order_id=fields.Many2one('radis.pick.order',string='Orden de preparación',ondelete='restrict',index=True,copy=False)
    zone_planned=fields.Boolean(compute='_zone_planned',compute_sudo=True)

    def _zone_planned(self):
        for d in self: d.zone_planned=bool(d.sudo().pick_order_id)

    @api.model
    def _start(self,control,doc):
        require(self.env,SUP)
        return super()._start(control,doc)

    def _no_direct_picking(self):
        if any(d.sudo().pick_order_id for d in self): raise UserError(_('Gestione la preparación y consolidación desde la orden por sectores.'))

    def action_ready(self): self._no_direct_picking(); return super().action_ready()
    def action_reopen(self): self._no_direct_picking(); return super().action_reopen()
    def action_cancel(self): self._no_direct_picking(); return super().action_cancel()
    def action_takeover(self): self._no_direct_picking(); return super().action_takeover()


class DispatchLinePlanning(models.Model):
    _inherit='radis.dispatch.line'
    def action_pick(self): self.dispatch_id._no_direct_picking(); return super().action_pick()
