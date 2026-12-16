"""Visual responsibility management and task-specific collection map."""
from collections import defaultdict
from .packaging_logic import suggestion, target_parts, compact_breakdown, compact_quantity, quantity_display
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError
from .config import OP, SUP, ADM, require
from .planning import company_lock
from . import planning_logic as pl


class ResponsibilityHistory(models.Model):
    _name = 'radis.pick.responsibility.history'
    _description = 'Historial de responsables por sector'
    _order = 'id desc'
    company_id = fields.Many2one('res.company', required=True, index=True)
    sector_id = fields.Many2one('radis.warehouse.node', ondelete='set null')
    sector_path = fields.Char(required=True)
    actor_id = fields.Many2one('res.users', required=True)
    before = fields.Char('Responsables anteriores')
    after = fields.Char('Responsables nuevos')


class VisualNode(models.Model):
    _inherit = 'radis.warehouse.node'

    dispatch_candidate_user_ids = fields.Many2many('res.users', compute='_compute_dispatch_candidates', groups=ADM)

    @api.depends('physical_root_id','company_id','level')
    @api.depends_context('company','uid')
    def _compute_dispatch_candidates(self):
        controls = self._visual_controls(False)
        for node in self:
            node.dispatch_candidate_user_ids = self.env['res.users'].browse()
            if node.company_id == self.env.company and node.level == 'sector':
                node.dispatch_candidate_user_ids = self._visual_eligible(
                    controls.filtered(lambda c: c.physical_root_id == node.physical_root_id), include_untrained=True)

    def _activate_selected_preparers(self, eligible, user_ids):
        require(self.env, ADM)
        if not set(user_ids).issubset(eligible.ids):
            raise UserError(_('Seleccione usuarios internos activos autorizados en este espacio físico.'))
        group = self.env.ref(OP)
        activate = eligible.filtered(lambda u: u.id in user_ids and group.id not in u.groups_id.ids)
        if activate:
            activate.sudo().write({'groups_id': [fields.Command.link(group.id)]})

    def write(self, vals):
        if 'dispatch_responsible_ids' not in vals:
            return super().write(vals)
        require(self.env, ADM)
        self.check_access('write')
        if any(n.company_id != self.env.company or n.level != 'sector' for n in self):
            raise AccessError(_('Solo se configuran sectores de la empresa activa.'))
        company_lock(self.env, self.env.company)
        self.invalidate_recordset(['dispatch_responsible_ids'])
        before = {n.id: n.dispatch_responsible_ids for n in self}
        result = super().write(vals)
        history = []
        controls = self._visual_controls(False)
        for n in self:
            after = n.dispatch_responsible_ids
            # The tabular assignment obeys the same restrictions as the map.
            added = set(after.ids) - set(before[n.id].ids)
            if added:
                eligible = self._visual_eligible(controls.filtered(lambda c: c.physical_root_id == n.physical_root_id), include_untrained=True)
                self._activate_selected_preparers(eligible, added)
            if set(before[n.id].ids) != set(after.ids):
                history.append({'company_id': n.company_id.id, 'sector_id': n.id, 'sector_path': n.full_code,
                                'actor_id': self.env.uid, 'before': ', '.join(before[n.id].sudo().mapped('name')),
                                'after': ', '.join(after.sudo().mapped('name'))})
        if history:
            self.env['radis.pick.responsibility.history'].sudo().create(history)
        return result

    @api.model
    def dashboard(self, control_id=False):
        data = super().dashboard(control_id)
        data['dispatchMapAllowed'] = self.env.user.has_group(SUP)
        data['dispatchMapEdit'] = self.env.user.has_group(ADM)
        return data

    @api.model
    def _visual_controls(self, authorized_only=True):
        domain = [('company_id', '=', self.env.company.id)]
        if authorized_only:
            domain.append(('dispatch_user_ids', 'in', [self.env.uid]))
        return self.env['radis.warehouse.control'].sudo().search(domain)

    @api.model
    def _visual_eligible(self, controls, include_untrained=False):
        group = self.env.ref(OP)
        company = self.env.company
        return controls.dispatch_user_ids.filtered(lambda u: u.active and not u.share and company in u.company_ids
            and (include_untrained or group.id in u.groups_id.ids))

    @api.model
    def dispatch_map_data(self, control_id=False):
        require(self.env, SUP)
        edit = self.env.user.has_group(ADM)
        allowed = self._visual_controls()
        config = self._visual_controls(False) if edit else allowed
        if control_id:
            selected = config.filtered(lambda c: c.id == control_id)
            if not selected:
                return {'sectors': {}, 'users': [], 'editable': edit}
            config = config.filtered(lambda c: c.physical_root_id == selected.physical_root_id)
            allowed = allowed.filtered(lambda c: c.id == control_id)
        sectors = self.search([('company_id', '=', self.env.company.id), ('level', '=', 'sector'),
                               ('physical_root_id', 'in', config.physical_root_id.ids)])
        users = self._visual_eligible(config, include_untrained=edit)
        by_sector = {}
        for n in sectors:
            eligible = self._visual_eligible(config.filtered(lambda c: c.physical_root_id == n.physical_root_id), include_untrained=edit)
            assigned = n.sudo().dispatch_responsible_ids
            by_sector[str(n.id)] = {'ids': assigned.ids, 'names': assigned.mapped('name'), 'eligible': eligible.ids,
                                    'pending': 0, 'done': 0, 'unassigned': 0}
        # Task metrics are strictly limited to administrative warehouses authorized for the caller.
        tasks = self.env['radis.pick.task'].search([('company_id', '=', self.env.company.id),
                    ('control_id', 'in', allowed.ids), ('order_state', '=', 'active'), ('assigned', '>', 0)])
        load = defaultdict(int); done = defaultdict(int)
        for t in tasks:
            row = by_sector.get(str(t.sector_id.id))
            if t.remaining > 0:
                if t.user_id: load[t.user_id.id] += 1
                if row:
                    row['pending'] += 1
                    if not t.user_id: row['unassigned'] += 1
            else:
                if t.user_id: done[t.user_id.id] += 1
                if row: row['done'] += 1
        return {'editable': edit, 'sectors': by_sector,
                'users': [{'id': u.id, 'name': u.name, 'needs_operator': self.env.ref(OP).id not in u.groups_id.ids, 'pending': load[u.id], 'done': done[u.id],
                           'sectors': sum(u.id in s['ids'] for s in by_sector.values())} for u in users.sorted('name')],
                'unassigned': sum(t.remaining > 0 and not t.user_id for t in tasks)}

    @api.model
    def dispatch_map_assign(self, changes, user_ids, replace=False, reassign=False):
        """Assign to real physical sectors. Only explicit opt-in moves active task balances."""
        require(self.env, ADM)
        if not isinstance(changes, list) or not 1 <= len(changes) <= 200 or not isinstance(user_ids, list) or len(user_ids) > 200:
            raise UserError(_('Seleccione entre 1 y 200 sectores.'))
        if any(not isinstance(x, dict) or type(x.get('id')) is not int or not isinstance(x.get('expected'), list) or any(type(v) is not int for v in x.get('expected', [])) for x in changes):
            raise UserError(_('Selección de sectores inválida.'))
        if any(type(x) is not int or x <= 0 for x in user_ids) or (not replace and not user_ids):
            raise UserError(_('Seleccione responsables válidos.'))
        ids = [x['id'] for x in changes]
        if len(ids) != len(set(ids)):
            raise UserError(_('Sectores duplicados.'))
        company_lock(self.env, self.env.company)
        sectors = self.search([('id', 'in', ids), ('company_id', '=', self.env.company.id), ('level', '=', 'sector')])
        if set(sectors.ids) != set(ids):
            raise AccessError(_('Sector fuera de la empresa activa.'))
        sectors.invalidate_recordset(['dispatch_responsible_ids'])
        expected = {x['id']: x['expected'] for x in changes}
        controls = self._visual_controls(False)
        old = {}
        for n in sectors:
            existing = set(n.dispatch_responsible_ids.ids)
            if existing != set(expected[n.id]):
                raise UserError(_('La asignación cambió. Actualice el mapa antes de guardar.'))
            eligible = self._visual_eligible(controls.filtered(lambda c: c.physical_root_id == n.physical_root_id), include_untrained=True)
            if not set(user_ids).issubset(eligible.ids):
                raise UserError(_('Algún usuario no tiene permisos de despacho en el galpón %s.') % n.full_code)
            # Explicit confirmation by dispatch administrator activates only the basic
            # preparer role, for selected internal users already authorized in this galpón.
            self._activate_selected_preparers(eligible, user_ids)
            old[n.id] = existing
            new = set(user_ids) if replace else existing | set(user_ids)
            n.write({'dispatch_responsible_ids': [fields.Command.set(sorted(new))]})
        moved = 0; unresolved = 0
        # Reassignment never touches picked, consolidated or released quantities.
        allowed = self._visual_controls()
        tasks = self.env['radis.pick.task'].search([('company_id', '=', self.env.company.id), ('control_id', 'in', allowed.ids),
                ('sector_id', 'in', sectors.ids), ('order_state', '=', 'active'), ('remaining', '>', 0)], order='id')
        for t in tasks:
            n = t.sector_id
            removed = old[n.id] - set(n.dispatch_responsible_ids.ids)
            if t.user_id.id not in removed:
                continue
            if not reassign:
                unresolved += 1; continue
            t._guard(supervisor=True)
            if not t.remaining or t.user_id.id not in removed:
                continue
            o = t.order_id.sudo(); line = t.order_line_id.sudo()
            load = o._load()
            transfer = pl.responsibility_transfer(n.id, t.user_id.id, t.assigned, t.picked, t.consolidated, t.released, o._candidates(line), load)
            if not transfer:
                unresolved += 1; continue
            pair, qty, retained = transfer
            former = t.user_id.sudo().name
            was_deferred = t.deferred
            t.sudo().write({'assigned': retained, 'deferred':False})
            if t.picked and not t.remaining and not t.completed_at:
                t.sudo().write({'completed_at': fields.Datetime.now(), 'consolidated_at': fields.Datetime.now() if t.consolidated == t.assigned else False})
            new = o._make_task(line, qty, pair, t.excluded_sector_ids.ids,schedule={'task_date':t.task_date,'task_priority':t.task_priority})
            if was_deferred:
                new.write({'deferred':True,'deferred_reason':t.deferred_reason})
                new._event('deferred',qty,reason=t.deferred_reason)
            t._event('transfer', qty, reason='Cambio de responsable en el mismo sector: %s → tarea %s' % (former, new.id))
            moved += 1
        return {'updated': len(sectors), 'moved': moved, 'unresolved': unresolved}


class VisualTask(models.Model):
    _inherit = 'radis.pick.task'

    visual_sector_path = fields.Char(related='sector_id.full_code', string='Ruta física', readonly=True)
    assigned_packaging = fields.Char('Asignado en embalajes', compute='_compute_task_packaging')
    remaining_packaging = fields.Char('Por recoger en embalajes', compute='_compute_task_packaging')
    assigned_summary = fields.Char('Total de la tarea',compute='_compute_task_packaging')
    remaining_summary = fields.Char('Pendiente',compute='_compute_task_packaging')

    picked_summary = fields.Char('Preparado',compute='_compute_task_packaging')
    consolidated_summary = fields.Char('Consolidado',compute='_compute_task_packaging')
    released_summary = fields.Char('Incluido en salidas',compute='_compute_task_packaging')
    initial_assigned_summary = fields.Char('Asignado originalmente',compute='_compute_task_packaging')
    transferred_out_summary = fields.Char('Saldo transferido / aplazado',compute='_compute_task_packaging')

    @api.depends('assigned','remaining','picked','consolidated','released','initial_assigned','transferred_out','requires_serial','unit','order_line_id')
    def _compute_task_packaging(self):
        for t in self:
            f = t.order_line_id.sudo()._display_packaging_factors() if t.order_line_id and not t.requires_serial else (0,0,0)
            unit = t.unit or 'unidad'
            t.assigned_packaging = compact_breakdown(t.assigned, f, unit)
            t.remaining_packaging = compact_breakdown(t.remaining, f, unit)
            t.assigned_summary = compact_quantity(t.assigned,f,unit)
            t.remaining_summary = compact_quantity(t.remaining,f,unit)
            t.picked_summary = compact_quantity(t.picked,f,unit)
            t.consolidated_summary = compact_quantity(t.consolidated,f,unit)
            t.released_summary = compact_quantity(t.released,f,unit)
            t.initial_assigned_summary = compact_quantity(t.initial_assigned,f,unit)
            t.transferred_out_summary = compact_quantity(t.transferred_out,f,unit)

    def _visual_read_guard(self):
        self.ensure_one(); require(self.env, OP); self.check_access('read'); self.control_id._dispatch_check()
        if self.user_id != self.env.user and not self.env.user.has_group(SUP):
            raise AccessError(_('Tarea asignada a otro responsable.'))

    def action_visual_pick(self):
        self._visual_read_guard()
        return {'type': 'ir.actions.client', 'tag': 'radis_dispatch_visual_pick', 'name': _('Recogida visual'),
                'params': {'task_id': self.id}, 'target': 'current'}

    def visual_pick_data(self):
        self._visual_read_guard()
        sector = self.sector_id
        if sector and (sector.company_id != self.company_id or sector.physical_root_id != self.control_id.physical_root_id):
            raise AccessError(_('Sector fuera de la bodega de la tarea.'))
        matches = self.location_ids
        locations = self.env['radis.warehouse.node'].search([('parent_id', '=', sector.id), ('level', '=', 'location')]) if sector else self.env['radis.warehouse.node']
        unit_labels = dict(self._fields['unit']._description_selection(self.env))
        factors = self.order_line_id.sudo()._display_packaging_factors() if not self.requires_serial else (0,0,0)
        base_unit = 'm²' if self.unit == 'm2' else (self.unit or 'unidad')
        priorities = dict(self._fields['priority']._description_selection(self.env))
        return {'priority': self.priority or '0', 'priority_label': priorities.get(self.priority or '0', _('Normal')),
                'scheduled_start': self.scheduled_start.strftime('%d/%m/%Y') if self.scheduled_start else False,
                'schedule_status': self.schedule_status, 'queue_label': self.queue_label,
                'overdue_days': self.overdue_days, 'scheduled_future': self.schedule_status == 'future',
                'task_id': self.id, 'sku': self.sku, 'product': self.product_id.display_name, 'product_id': self.product_id.id,
                'document': self.document_number, 'warehouse': self.control_id.display_name,
                'root': sector.physical_root_id.name if sector else self.control_id.physical_root_id.name,
                'block': sector.parent_id.name if sector else '', 'sector': sector.name if sector else '',
                'sector_path': sector.full_code if sector else '', 'sector_note': sector.note if sector else '',
                'assigned': self.assigned, 'picked': self.picked, 'remaining': self.remaining, 'unit': unit_labels.get(self.unit, self.unit),
                'packaging_hint': suggestion(self.remaining, factors, base_unit) if not self.requires_serial else '',
                'packaging_parts': [p for p in target_parts(self.remaining, factors, base_unit) if p['available'] and p['value'] != '0'] if not self.requires_serial and any(factors) else [],
                'base_unit': base_unit,
                'assigned_summary': compact_quantity(self.assigned,factors,base_unit),
                'quantity_metrics': [
                    dict(key=key, label=label, **quantity_display(value, factors, base_unit))
                    for key,label,value in [('remaining',_('Por recoger'),self.remaining),
                        ('assigned',_('Total de la tarea'),self.assigned),('picked',_('Preparado'),self.picked)]
                ],
                'can_manage': self.env.user.has_group(SUP),
                'deferred': self.deferred, 'serial': self.requires_serial, 'staging': self.staging, 'user': self.user_id.name,
                'can_pick': bool(self.can_operate and (sector.id, self.env.uid) in self.order_id.sudo()._candidates(self.order_line_id.sudo())),
                'partial_closed': bool(self.partial_closed_at),
                'locations': [{'id': n.id, 'code': n.code, 'name': n.name, 'path': n.full_code, 'note': n.note,
                               'x': n.grid_x, 'y': n.grid_y, 'w': n.grid_w, 'h': n.grid_h, 'match': n in matches} for n in locations]}

    def action_pick_at(self, location_id):
        self._visual_read_guard()
        self._guard()
        self._check_not_deferred()
        if self.remaining <= 0 or type(location_id) is not int or location_id not in self.location_ids.ids:
            raise UserError(_('Seleccione una ubicación válida y una tarea con saldo pendiente.'))
        self.action_start()
        return self.env['radis.pick.operation'].create({'task_id': self.id, 'mode': 'pick', 'location_id': location_id})._open()


class VisualPickEvent(models.Model):
    _inherit = 'radis.pick.event'

    quantity_summary = fields.Char('Cantidad',compute='_compute_quantity_summary')

    @api.depends('quantity','unit','task_id.order_line_id','task_id.requires_serial')
    def _compute_quantity_summary(self):
        for event in self:
            task = event.task_id
            factors = task.order_line_id.sudo()._display_packaging_factors() if task and not task.requires_serial else (0,0,0)
            value = event.quantity
            event.quantity_summary = ('−' if value < 0 else '') + compact_quantity(abs(value),factors,event.unit)
