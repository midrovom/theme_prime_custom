from odoo import api, fields, models, _
from odoo.exceptions import UserError, AccessError
from ..models.config import SUP, require
from ..models.planning import amount, form
from ..models.workflow import local_today, window
from ..models import planning_logic as pl
from .operations import open_wizard
from . import packaging
from ..models.packaging_logic import compact_quantity, compact_breakdown, loose_needed

PRIORITIES=[('0','Normal'),('1','Alta'),('2','Urgente')]


class AllocateTask(models.TransientModel):
    _name='radis.pick.allocate.wizard'
    _description='Cantidad a preparar'
    line_id=fields.Many2one('radis.pick.order.line',required=True,readonly=True)
    task_id=fields.Many2one('radis.pick.task',readonly=True)
    mode=fields.Selection([('plan','Cantidad del plan'),('add','Agregar tarea'),('schedule','Solo programar fecha / prioridad'),('split','Dividir / reasignar'),('unallocate','Liberar saldo')],required=True,default='add')
    quantity=fields.Float('Cantidad a preparar o redistribuir',digits=(18,6))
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

    pack_entry_text=fields.Char('A preparar',compute='_pack_preview')
    pack_after_text=fields.Char('Queda pendiente',compute='_pack_preview')
    show_loose=fields.Boolean(compute='_pack_preview')

    @api.depends('quantity_mode','quantity','pack_pallets','pack_boxes','pack_plates','pack_extra','pack_pallet_factor','pack_box_factor','pack_plate_factor','line_id','unit','requires_serial','mode','pending','remaining','limit','allocated','task_id')
    def _pack_preview(self):
        for w in self:
            packaging.preview(w,w)
            f=(w.pack_pallet_factor,w.pack_box_factor,w.pack_plate_factor)
            cap=w.remaining if w.task_id else w.limit
            w.pack_entry_text=False
            w.pack_after_text=False
            w.show_loose=loose_needed(cap,f,w.pack_extra)
            if w.mode=='schedule' or w.pack_error:
                continue
            w.pack_entry_text=compact_quantity(w.pack_total,f,w.unit, counts=(w.pack_pallets,w.pack_boxes,w.pack_plates,w.pack_extra) if w.quantity_mode == "packages" else None)
            if w.pack_total>cap:
                w.pack_error=_('La cantidad supera el saldo disponible.')
            elif w.pack_total<0 or (w.mode!='plan' and not w.pack_total):
                w.pack_error=_('Ingrese una cantidad mayor a cero.')
                if not w.pack_total:
                    w.pack_after_text=compact_quantity(cap,f,w.unit)
            elif w.mode=='plan' and w.pack_total<w.allocated:
                w.pack_error=_('No puede reducir el total por debajo de las tareas asignadas.')
            else:
                w.pack_after_text=compact_quantity(round(cap-w.pack_total,6),f,w.unit)

    @api.onchange('pack_pallets','pack_boxes','pack_plates','pack_extra','quantity')
    def _refresh_quantity_preview(self):
        self._pack_preview()

    @api.model_create_multi
    def create(self,vals_list):
        prepared=[]
        for incoming in vals_list:
            vals=dict(incoming)
            rec=self.env['radis.pick.order.line'].browse(vals.get('line_id') or []).exists()
            if rec:
                rec.check_access('read'); rec.order_id._guard()
                mode=vals.get('mode','add')
                if mode=='add':
                    # New task starts with the entire currently free balance.
                    cap=rec._allocation_limit()
                    if cap<=0:
                        raise UserError(_('No hay saldo disponible para otra tarea.'))
                    vals.setdefault('quantity',cap)
                elif mode=='plan':
                    vals.setdefault('quantity',rec.planned)
                elif vals.get('task_id'):
                    t=self.env['radis.pick.task'].browse(vals['task_id']).exists()
                    t.check_access('read')
                    if not t or t.order_line_id!=rec:
                        raise AccessError(_('La tarea no pertenece a este producto.'))
                    vals.setdefault('quantity',t.remaining)
                packaging.initialize(vals,rec,vals.get('quantity',0))
                if mode in ('add','split'):
                    pairs=rec.order_id._candidates(rec)
                    sector=vals.get('sector_id') or False
                    user=vals.get('user_id') or False
                    if mode=='add' and user and not sector:
                        raise UserError(_('Seleccione el sector del responsable.'))
                    load=rec.order_id._load() if pairs else {}
                    pair=pl.suggested_assignment(pairs,load,sector,user)
                    if mode=='split' and not pair:
                        # The old location may have lost its responsible staff.
                        pair=pl.choose_first(pairs,load)
                    if mode=='add' and (sector or user) and (
                        not pair or (user and pair[1]!=user)
                    ):
                        raise UserError(_('El sector o responsable ya no está autorizado para este producto.'))
                    vals.update(sector_id=pair[0] if pair else False,user_id=pair[1] if pair else False)
            prepared.append(vals)
        return super().create(prepared)

    task_date=fields.Date('Fecha de preparación',default=lambda s:local_today())
    task_priority=fields.Selection(PRIORITIES,string='Prioridad',default='0')
    sector_id=fields.Many2one('radis.warehouse.node',string='Sector')
    user_id=fields.Many2one('res.users',string='Responsable')
    reason=fields.Text('Motivo')
    allowed_sector_ids=fields.Many2many('radis.warehouse.node',compute='_allowed')
    allowed_user_ids=fields.Many2many('res.users',compute='_allowed')
    assignment_warning=fields.Char(compute='_allowed')
    sku=fields.Char(related='line_id.sku')
    product_id=fields.Many2one(related='line_id.product_id')
    unit=fields.Selection(related='line_id.unit')
    requires_serial=fields.Boolean(related='line_id.requires_serial')
    pending=fields.Float(related='line_id.pending',digits=(18,6))
    planned=fields.Float(related='line_id.planned')
    allocated=fields.Float(related='line_id.allocated')
    remaining=fields.Float(related='task_id.remaining')
    limit=fields.Float('Saldo disponible para agregar',compute='_limit',digits=(18,6))
    packaging_available=fields.Char('Saldo disponible',compute='_pack_available')
    total_summary=fields.Char('Total del plan',compute='_pack_available')

    @api.depends('mode','pending','planned','remaining','limit','pack_pallet_factor','pack_box_factor','pack_plate_factor','unit','requires_serial','task_id.assigned','task_id')
    def _pack_available(self):
        for w in self:
            qty = w.remaining if w.task_id else w.limit
            f=(w.pack_pallet_factor,w.pack_box_factor,w.pack_plate_factor)
            w.packaging_available=compact_quantity(qty,f,w.unit)
            w.total_summary=compact_quantity(w.task_id.assigned if w.task_id else w.planned if w.mode!='plan' else w.limit,f,w.unit)

    @api.depends('line_id','task_id','mode')
    def _limit(self):
        for w in self:
            w.limit=0
            if w.line_id and not w.task_id:
                line=w.line_id
                line.order_id._guard()
                if w.mode=='plan':
                    latest=next((r for r in line.order_id._cached_detail()['productos'] if r['linea_id']==line.line_key),{})
                    if latest.get('sku')!=line.sku or latest.get('unidad')!=line.unit or latest.get('requiere_serie')!=line.requires_serial:
                        raise UserError(_('El producto cambió. Actualice los pendientes.'))
                    w.limit=min(line.pending,latest.get('cantidad_pendiente',0))
                else:
                    w.limit=line._allocation_limit()

    @api.depends('line_id','sector_id','user_id','mode')
    def _allowed(self):
        for w in self:
            pairs=[]
            if w.line_id:
                w.line_id.order_id._guard()
                pairs=w.line_id.order_id._candidates(w.line_id)
            w.allowed_sector_ids=[fields.Command.set(sorted({s for s,u in pairs}))]
            users=sorted({u for s,u in pairs if s==w.sector_id.id})
            w.allowed_user_ids=[fields.Command.set(users)]
            w.assignment_warning=False
            if w.mode in ('add','split') and w.line_id:
                if not pairs:
                    w.assignment_warning=_('Este producto no tiene un sector con responsable autorizado en esta bodega.')
                elif w.sector_id and not users:
                    w.assignment_warning=_('Seleccione otro sector: el anterior ya no está disponible.')
                elif w.user_id and w.user_id.id not in users:
                    w.assignment_warning=_('Seleccione un responsable autorizado del sector.')

    @api.onchange('sector_id')
    def _change_sector(self):
        for w in self:
            w.user_id=False
            if w.line_id and w.sector_id and w.mode in ('add','split'):
                order=w.line_id.order_id
                order._guard()
                pair=pl.suggested_assignment(order._candidates(w.line_id),order._load(),w.sector_id.id)
                if pair:
                    w.user_id=pair[1]

    def _apply(self):
        self.ensure_one(); require(self.env,SUP); self.check_access('read')
        line=self.line_id; line.check_access('read'); o=line.order_id; o._guard(); o._lock()
        o._assert_output_resolved()
        if o.state not in ('draft','active') or o.current_dispatch_id.state not in ('preparing','ready','confirmed'):
            raise UserError(_('Orden cerrada o salida ERP sin resolver.'))
        t=self.task_id
        if self.mode=='plan':
            if t or o.state!='draft': raise UserError(_('Solo se fija el total en una orden sin publicar.'))
            n=amount(packaging.calculate(self,line,verify=True),line.unit,line.requires_serial)
            line.write({'planned':n})
            return o
        if t:
            t.check_access('read')
            if t.order_line_id!=line or t.remaining<=0 or self.mode=='add': raise AccessError(_('Tarea o modo incorrecto.'))
        elif self.mode!='add': raise AccessError(_('Seleccione una tarea existente.'))
        if self.mode=='schedule':
            t._set_individual_schedule(self.task_date,self.task_priority); return o
        n=amount(packaging.calculate(self,line,verify=True),line.unit,line.requires_serial)
        if n<=0: raise UserError(_('Ingrese una cantidad positiva.'))
        if t and (t.deferred or n>t.remaining): raise UserError(_('Solo se divide saldo no recogido y no aplazado. Reactive primero si corresponde.'))
        if self.mode=='unallocate':
            if not (self.reason or '').strip(): raise UserError(_('Indique el motivo para liberar el saldo.'))
            self._reduce_task(t,n)
            if o.state=='active': line.sudo().write({'planned':round(line.planned-n,6)})
            t._event('unallocated',n,reason=self.reason)
            return o
        if self.mode not in ('add','split'): raise UserError(_('Operación no reconocida.'))
        if not self.task_date or self.task_date<local_today(): raise UserError(_('Seleccione hoy o una fecha futura.'))
        if self.mode=='add' and n>line._allocation_limit(): raise UserError(_('La cantidad excede el saldo libre de planificación. Actualice los pendientes.'))
        candidates=o._candidates(line)
        if self.sector_id: candidates=[pair for pair in candidates if pair[0]==self.sector_id.id]
        if self.user_id:
            if not self.sector_id: raise UserError(_('Seleccione el sector del responsable.'))
            candidates=[pair for pair in candidates if pair[1]==self.user_id.id]
        pair=pl.choose_first(candidates,o._load())
        if not pair: raise UserError(_('No hay sector y responsable elegible para este producto y bodega.'))
        if t:
            self._reduce_task(t,n)
        new=o._make_task(line,n,pair,schedule={'task_date':self.task_date,'task_priority':self.task_priority or '0'},packaging_note=packaging.description(self))
        if t: t._event('transfer',n,reason='División manual → tarea %s. %s'%(new.id,self.reason or ''))
        elif o.state=='active': line.sudo().write({'planned':round(line.planned+n,6)})
        return o

    def _reduce_task(self,t,n):
        retained=round(t.assigned-n,6)
        vals={'assigned':retained}
        if t.picked and retained==t.picked and not t.completed_at:
            now=fields.Datetime.now()
            vals.update(completed_at=now,consolidated_at=now if t.consolidated==retained else False)
        t.sudo().write(vals)

    def action_apply(self):
        return form(self._apply())

    def action_add_another(self):
        self.ensure_one()
        if self.mode!='add' or self.task_id: raise UserError(_('Solo para agregar tareas.'))
        self._apply()
        limit=self.line_id._allocation_limit()
        if limit<=0: return form(self.line_id.order_id)
        return open_wizard(self.create({'line_id':self.line_id.id,'mode':'add','task_date':self.task_date,'task_priority':self.task_priority}))


class TaskSchedule(models.TransientModel):
    _name='radis.pick.task.schedule'
    _description='Programación masiva de tareas pendientes'
    task_ids=fields.Many2many('radis.pick.task',required=True,readonly=True)
    task_date=fields.Date('Fecha de preparación',required=True,default=lambda s:local_today())
    task_priority=fields.Selection(PRIORITIES,string='Prioridad (vacío conserva la actual)')

    def action_apply(self):
        self.ensure_one(); require(self.env,SUP); self.check_access('read')
        if not self.task_ids: raise UserError(_('Seleccione tareas.'))
        for t in self.task_ids.sorted(lambda t:(t.company_id.id,t.order_id.id,t.id)):
            t._set_individual_schedule(self.task_date,self.task_priority)
        return window(self.task_ids,'Tareas programadas')


class SelectRelease(models.TransientModel):
    _name='radis.pick.release.select'
    _description='Elegir tareas consolidadas para esta salida'
    order_id=fields.Many2one('radis.pick.order',required=True,readonly=True)
    task_ids=fields.Many2many('radis.pick.task','radis_pick_release_select_task_rel','wizard_id','task_id',string='Incluir en esta salida',required=True)
    available_task_ids=fields.Many2many('radis.pick.task','radis_pick_release_select_available_rel','wizard_id','task_id',compute='_available')

    @api.depends('order_id')
    def _available(self):
        for w in self:
            if w.order_id: w.order_id._guard()
            w.available_task_ids=w.order_id.task_ids.filtered(lambda t:t.consolidated>t.released)

    line_ids=fields.One2many('radis.pick.release.select.line','wizard_id',string='Cantidades para esta salida')

    def action_apply(self):
        self.ensure_one(); require(self.env,SUP); self.check_access('read'); self.order_id._guard()
        lines=self.line_ids.filtered('include')
        if not lines or len(lines)!=len(set(lines.mapped('task_id').ids)):
            raise UserError(_('Seleccione al menos una tarea sin duplicados.'))
        if any(l.task_id.order_id!=self.order_id for l in lines):
            raise UserError(_('Hay tareas que no pertenecen a esta orden.'))
        self.order_id._lock()
        quantities={}
        for l in lines:
            t=l.task_id
            t.check_access('read')
            n=l.quantity if t.requires_serial else amount(packaging.calculate(l,t.order_line_id,verify=True),t.unit,False)
            if not 0<n<=round(t.consolidated-t.released,6):
                raise UserError(_('La cantidad de salida supera lo disponible o es cero.'))
            quantities[str(t.id)]=n
        return self.order_id.action_release(task_ids=lines.mapped('task_id').ids,task_quantities=quantities)


class SelectReleaseLine(models.TransientModel):
    _name='radis.pick.release.select.line'
    _description='Cantidad consolidada seleccionada para una salida'
    wizard_id=fields.Many2one('radis.pick.release.select',required=True,ondelete='cascade')
    task_id=fields.Many2one('radis.pick.task',required=True,readonly=True)
    include=fields.Boolean('Incluir',default=True)
    sku=fields.Char(related='task_id.sku',compute_sudo=False)
    product_id=fields.Many2one(related='task_id.product_id',compute_sudo=False)
    user_id=fields.Many2one(related='task_id.user_id',compute_sudo=False)
    scheduled_start=fields.Date(related='task_id.scheduled_start',compute_sudo=False)
    unit=fields.Selection(related='task_id.unit',compute_sudo=False)
    requires_serial=fields.Boolean(related='task_id.requires_serial',compute_sudo=False)
    available=fields.Float('Consolidado disponible',compute='_available',digits=(18,6))
    quantity=fields.Float('Enviar ahora',digits=(18,6))
    remaining=fields.Float('Queda para otra salida',compute='_available',digits=(18,6))
    packaging_available=fields.Char('Disponible en embalajes',compute='_packaging_summary')
    packaging_out=fields.Char('Enviar ahora',compute='_packaging_summary')
    after_summary=fields.Char('Queda pendiente',compute='_packaging_summary')
    total_summary=fields.Char('Disponible',compute='_packaging_summary')
    quantity_mode=fields.Selection([('direct','Unidad'),('packages','Embalajes')],default='packages',required=True)
    pack_pallet_factor=fields.Float(digits=(18,6),readonly=True)
    pack_box_factor=fields.Float(digits=(18,6),readonly=True)
    pack_plate_factor=fields.Float(digits=(18,6),readonly=True)
    pack_pallets=fields.Float('Pallets',digits=(18,6))
    pack_boxes=fields.Float('Cajas',digits=(18,6))
    pack_plates=fields.Float('Placas',digits=(18,6))
    pack_extra=fields.Float('Cantidad suelta',digits=(18,6))
    pack_error=fields.Char(compute='_packaging_summary')
    show_loose=fields.Boolean(compute='_packaging_summary')

    @api.model_create_multi
    def create(self,vals_list):
        prepared=[]
        for incoming in vals_list:
            vals=dict(incoming)
            t=self.env['radis.pick.task'].browse(vals.get('task_id') or []).exists()
            if t:
                t.check_access('read')
                vals['quantity_mode']='direct' if t.requires_serial else 'packages'
                packaging.initialize(vals,t.order_line_id,max(0,round(t.consolidated-t.released,6)))
            prepared.append(vals)
        return super().create(prepared)

    @api.onchange('pack_pallets','pack_boxes','pack_plates','pack_extra')
    def _change_packages(self):
        for l in self:
            if l.task_id and not l.requires_serial:
                try:
                    l.quantity=packaging.calculate(l,l)
                except UserError:
                    l.quantity=0

    @api.depends('task_id','available','quantity','include','unit','requires_serial','pack_pallets','pack_boxes','pack_plates','pack_extra','pack_pallet_factor','pack_box_factor','pack_plate_factor','quantity_mode')
    def _packaging_summary(self):
        for l in self:
            f=(l.pack_pallet_factor,l.pack_box_factor,l.pack_plate_factor)
            l.pack_error=False
            l.total_summary=compact_quantity(l.available,f,l.unit)
            l.packaging_available=compact_breakdown(l.available,f,l.unit)
            l.show_loose=loose_needed(l.available,f,l.pack_extra)
            l.packaging_out=l.after_summary=False
            try:
                n=(l.quantity if l.requires_serial else packaging.calculate(l,l)) if l.include else 0
                l.packaging_out=compact_quantity(n,f,l.unit, counts=(l.pack_pallets,l.pack_boxes,l.pack_plates,l.pack_extra) if l.include and l.quantity_mode == "packages" and not l.requires_serial else None)
                if l.include and not 0<n<=l.available:
                    raise UserError(_('Ingrese una cantidad positiva que no supere lo disponible.'))
                l.after_summary=compact_quantity(round(l.available-n,6),f,l.unit)
            except (UserError,ValueError) as exc:
                l.pack_error=str(exc)

    @api.depends('task_id.consolidated','task_id.released','quantity','include','pack_pallets','pack_boxes','pack_plates','pack_extra','pack_pallet_factor','pack_box_factor','pack_plate_factor','quantity_mode','requires_serial')
    def _available(self):
        for l in self:
            l.available=max(0,round(l.task_id.consolidated-l.task_id.released,6))
            try:
                n=(l.quantity if l.requires_serial else packaging.calculate(l,l)) if l.include else 0
            except UserError:
                n=0
            l.remaining=round(l.available-n,6)



class ChooseAllocation(models.TransientModel):
    _name='radis.pick.allocate.choose'
    _description='Elegir producto o tarea para dividir la preparación'
    order_id=fields.Many2one('radis.pick.order',required=True,readonly=True)
    order_state=fields.Selection(related='order_id.state',compute_sudo=False)
    operation=fields.Selection([('total','Definir cantidad total / embalajes'),('add','Agregar una tarea nueva'),('split','Dividir o programar una tarea existente')],required=True,default='add')
    line_id=fields.Many2one('radis.pick.order.line',string='Producto')
    task_id=fields.Many2one('radis.pick.task',string='Tarea a dividir')

    @api.onchange('line_id')
    def _change_line(self):
        self.task_id=False

    def action_continue_allocation(self):
        self.ensure_one(); require(self.env,SUP); self.check_access('read'); self.order_id._guard()
        self.line_id.check_access('read')
        if not self.line_id or self.line_id.order_id!=self.order_id:
            raise UserError(_('El producto no pertenece a esta orden.'))
        if self.operation=='total':
            if self.order_id.state!='draft': raise UserError(_('Solo se modifica el total antes de publicar.'))
            return self.line_id.action_plan_packaging()
        if self.operation=='add': return self.line_id.action_allocate_task()
        if self.operation=='split':
            if not self.task_id or self.task_id.order_line_id!=self.line_id:
                raise UserError(_('Seleccione una tarea de este producto.'))
            return self.task_id.action_split_task()
        raise UserError(_('Operación desconocida.'))
