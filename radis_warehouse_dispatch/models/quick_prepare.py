"""One-step scheduling from the synchronized ERP pending document."""
from collections import defaultdict
from odoo import api, fields, models, _
from odoo.exceptions import UserError
from .config import SUP, ADM, require
from .dispatch import validated
from .planning import amount, company_lock, form
from .workflow import local_today
from . import logic, planning_logic as pl
from .packaging_logic import factor
from .quick_prepare_logic import preparation_balance, split_reactivation


class QuickWarehouseControl(models.Model):
    _inherit = 'radis.warehouse.control'

    dispatch_staging = fields.Char('Zona de consolidación habitual',
        default='Área de consolidación', help='Indique la posición física habitual donde se deja lo preparado. Si existe una zona en la orden se conserva.')

    @api.model_create_multi
    def create(self, vals_list):
        if any('dispatch_staging' in vals for vals in vals_list):
            require(self.env, ADM)
        return super().create(vals_list)

    def write(self, vals):
        if 'dispatch_staging' in vals:
            require(self.env, ADM)
        return super().write(vals)


class QuickPendingDocument(models.Model):
    _inherit = 'radis.dispatch.pending.document'

    quick_status = fields.Char('Planificación', compute='_quick_overview')
    quick_free_lines = fields.Integer('Líneas por enviar', compute='_quick_overview')
    quick_has_plan = fields.Boolean(compute='_quick_overview')

    quick_picked_summary = fields.Char('Preparado en bodega', compute='_quick_picked_overview',
        help='Cantidades recogidas en Odoo que aún no tienen una salida confirmada. No incluye cantidades solo asignadas.')

    def _quick_picked_overview(self):
        # Keep this separate from schedule coverage: assigned != picked.
        key = lambda r: (r.company_id.id, r.control_id.id, r.document_id)
        orders = self.env['radis.pick.order'].search([
            ('company_id', 'in', self.company_id.ids), ('control_id', 'in', self.control_id.ids),
            ('document_id', 'in', self.mapped('document_id')), ('state', '=', 'active')])
        docs_by_key = {key(doc): doc for doc in self if doc.document_type == 'FA'}
        active = {key(order): order for order in orders if key(order) in docs_by_key}
        closed_by_task = defaultdict(float)
        if active:
            # Restrict the elevated query to orders already visible to this user.
            for release in self.env['radis.pick.release'].sudo().search([
                ('task_id.order_id', 'in', [order.id for order in active.values()]),
                ('dispatch_id.state', '=', 'confirmed'), ('restored', '=', False)]):
                closed_by_task[release.task_id.id] += release.quantity
        units = {'m2': 'm²', 'metro': 'm', 'kg': 'kg',
                 'unidad': _('ud.'), 'caja': _('cajas'), 'pallet': _('pallets')}
        for doc in self:
            order = active.get(key(doc)) if doc.document_type == 'FA' else None
            totals = defaultdict(float)
            if order:
                for task in order.task_ids:
                    picked = round(task.picked - closed_by_task.get(task.id, 0), 6)
                    if picked > 0:
                        totals[task.order_line_id.unit] += picked
            doc.quick_picked_summary = (' · '.join(
                '%s %s' % (format(total, '.6f').rstrip('0').rstrip('.').replace('.', ','),
                           units.get(unit, unit))
                for unit, total in sorted(totals.items())) if totals else _('Sin preparar'))

    def _quick_overview(self):
        # Batch read; no external requests, writes or creation of drafts on list opening.
        keys = lambda x: (x.company_id.id, x.control_id.id, x.document_id)
        scope = [('company_id','in',self.company_id.ids),('control_id','in',self.control_id.ids),
                 ('document_id','in',self.mapped('document_id')),('state','in',['draft','active'])]
        orders = {keys(o):o for o in self.env['radis.pick.order'].search(scope)}
        configs = {c.company_id.id:c for c in self.env['radis.dispatch.config'].sudo().search([
            ('company_id','in',self.company_id.ids),('active','=',True)])}
        # Read confirmed (non-restored) exits in one query. The computed
        # order-line balance also reads the ERP snapshot, which is not needed here.
        active_ids = [o.id for o in orders.values() if o.state == 'active']
        confirmed = defaultdict(list)
        if active_ids:
            for release in self.env['radis.pick.release'].sudo().search([
                ('task_id.order_id','in',active_ids),('dispatch_id.state','=','confirmed'),('restored','=',False)]):
                confirmed[release.task_id.order_line_id.id].append(release.quantity)
        for doc in self:
            o = orders.get(keys(doc))
            doc.quick_has_plan = bool(o)
            doc.quick_free_lines = doc.line_count
            doc.quick_status = _('Por enviar')
            if not o:
                continue
            if o.state == 'draft':
                doc.quick_status = _('Borrador anterior') if any(o.task_ids.mapped('assigned')) else _('Por enviar')
                continue
            cfg=configs.get(doc.company_id.id)
            if not cfg or not cfg.pending_last_sync or any(d.state=='confirmed' and d.confirmed_at and d.confirmed_at>=cfg.pending_last_sync for d in o.dispatch_ids):
                doc.quick_status=_('Sincronizar ERP')
                doc.quick_free_lines=0
                continue
            by = {l.line_key:l for l in o.line_ids}
            free = 0
            inconsistent=False
            seen = set()
            for data in doc.line_ids.sudo().mapped('source_data'):
                if not isinstance(data, dict):
                    inconsistent = True
                    continue
                key = data.get('linea_id')
                if not isinstance(key, str) or not key or key in seen:
                    inconsistent = True
                    continue
                seen.add(key)
                line = by.get(key)
                unit = data.get('unidad') or ''
                # A newly added or changed ERP row needs review, just as in
                # _quick_snapshot; do not advertise it as schedulable.
                if (not line or data.get('sku') != line.sku
                        or not isinstance(unit, str)
                        or (unit.strip() and unit.strip().lower() != line.unit)
                        or type(data.get('requiere_serie')) is not bool
                        or data['requiere_serie'] != line.requires_serial):
                    inconsistent = True
                    continue
                try:
                    balance = preparation_balance(data.get('cantidad_pendiente'), line.task_ids.mapped('assigned'),
                        confirmed.get(line.id, []), line.task_ids.filtered(lambda t:(t.deferred or not t.user_id) and t.remaining>0).mapped('remaining'))[1]
                    free += int(balance > 0)
                except ValueError:
                    inconsistent = True
            doc.quick_free_lines = 0 if inconsistent else free
            if inconsistent:
                doc.quick_status = _('Revisar saldo')
            elif o._output_blockers():
                doc.quick_status = _('Revisar salida ERP')
            elif o.exception_count:
                doc.quick_status = _('Revisar responsables')
            elif free:
                doc.quick_status = _('Saldo por programar')
            elif o.pending_consolidation_count:
                doc.quick_status = _('Por consolidar')
            elif o.available_release_count:
                doc.quick_status = _('Listo para salida')
            elif o.open_pick_count:
                doc.quick_status = _('En preparación')
            else:
                doc.quick_status = _('Ya comprometido / por despachar')

    def _quick_guard(self):
        self.ensure_one()
        require(self.env,SUP)
        self.check_access('read')
        self.control_id._dispatch_check()
        if self.document_type != 'FA' or self.company_code != (self.company_id.company_registry or '').strip():
            raise UserError(_('El documento no corresponde a la conexión ERP activa.'))

    def _quick_order(self):
        self.ensure_one()
        return self.env['radis.pick.order'].search([
            ('company_id','=',self.company_id.id),('control_id','=',self.control_id.id),
            ('document_id','=',self.document_id),('state','in',['draft','active'])],limit=1)

    def action_open_preparation(self):
        self._quick_guard()
        o = self._quick_order()
        if not o:
            return self.action_plan()
        return form(o)

    def _quick_factors(self, row, source):
        if row['requiere_serie']:
            return (0.,0.,0.)
        f = [factor(source.get(k)) for k in ('factor_pallet','factor_caja','factor_placa')]
        if not f[2]:
            conf = self.env['radis.dispatch.plate.factor'].sudo().search([
                ('company_id','=',self.company_id.id),('sku','=',row['sku'])],limit=1)
            if conf and (row['unidad']=='m2' or conf.other_unit_confirmed):
                f[2] = factor(conf.plate_factor)
        return tuple(float(x) for x in f)

    def _quick_snapshot(self, order=None):
        self._quick_guard()
        o = order if order is not None else self._quick_order()
        cfg = self.env['radis.dispatch.config']._pending_config(self.company_id)
        D = self.env['radis.dispatch']
        D._check_snapshot_after_exit(cfg,self.control_id,self.document_id)
        if o:
            o._guard()
            o._assert_output_resolved()
            if o.current_dispatch_id.state not in ('preparing','ready','confirmed'):
                raise UserError(_('Resuelva primero la salida ERP de este documento.'))
            if o.state == 'draft' and any(t.picked or t.consolidated or t.released or t.serial_ids for t in o.task_ids):
                raise UserError(_('El borrador anterior contiene movimientos físicos; revíselo antes de continuar.'))
            info = o._cached_detail()
        else:
            info = validated(logic.invoice,self._detail_for(self.control_id,self.document_id),
                             cfg.company_code,self.control_id.code,self.document_id)
        raw = {d.get('linea_id'):d for d in self.sudo().line_ids.mapped('source_data') if isinstance(d,dict)}
        by = {l.line_key:l for l in o.line_ids} if o else {}
        confirmed = defaultdict(list)
        if o and o.state == 'active':
            for release in self.env['radis.pick.release'].sudo().search([
                ('task_id.order_id','=',o.id),('dispatch_id.state','=','confirmed'),('restored','=',False)]):
                confirmed[release.task_id.order_line_id.id].append(release.quantity)
        rows = {}
        for row in info['productos']:
            key = row['linea_id']
            line = by.get(key)
            if line and (line.sku != row['sku'] or line.unit != row['unidad'] or line.requires_serial != row['requiere_serie']):
                raise UserError(_('Cambió la identidad del producto %s en el ERP.') % row['sku'])
            if o and not line:
                raise UserError(_('El ERP agregó el producto %s a una preparación existente. Revise el documento antes de continuar.') % row['sku'])
            try:
                covered, free = preparation_balance(row['cantidad_pendiente'],
                    line.task_ids.mapped('assigned') if line and o.state=='active' else [],
                    confirmed.get(line.id,[]) if line else [],
                    line.task_ids.filtered(lambda t:(t.deferred or not t.user_id) and t.remaining>0).mapped('remaining') if line and o.state=='active' else [])
            except ValueError as exc:
                raise UserError(str(exc)) from None
            rows[key] = dict(row, line=line, covered=covered, free=free,
                             factors=self._quick_factors(row,raw.get(key,{})))
        return o, rows

    def _quick_send(self, day, priority, requested=None):
        """Private, called from the transient wizard after access+company checks.
        requested=None means every currently available quantity, not every ERP unit.
        """
        self._quick_guard()
        if not day or day < local_today() or priority not in ('0','1','2'):
            raise UserError(_('Seleccione hoy o una fecha futura y una prioridad válida.'))
        company_lock(self.env,self.company_id)
        order = self._quick_order()
        if order:
            order._lock()
        order, rows = self._quick_snapshot(order)
        chosen = {}
        if requested is None:
            chosen = {key:r['free'] for key,r in rows.items() if r['free']>0}
        else:
            for key, entry in requested.items():
                r = rows.get(key)
                if not r or (r['sku'],r['unidad'],r['requiere_serie']) != entry['identity']:
                    raise UserError(_('Cambió un producto. Vuelva a abrir el documento.'))
                if r['factors'] != entry['factors']:
                    raise UserError(_('Cambió una equivalencia de %s. Vuelva a abrir el documento.') % r['sku'])
                qty = amount(entry['quantity'],r['unidad'],r['requiere_serie'])
                if qty > r['free']:
                    raise UserError(_('La cantidad de %s supera el saldo disponible para enviar a preparación. Actualice el documento.') % r['sku'])
                if qty:
                    chosen[key] = qty
        if not chosen:
            return (0,0)
        if not order:
            order = self.env['radis.pick.order']._from_document(self.control_id,self.document_id)
            order._lock()
        by = {l.line_key:l for l in order.line_ids}
        if not set(chosen).issubset(by):
            raise UserError(_('El detalle del documento cambió. Vuelva a abrirlo.'))
        staging = (order.staging or self.control_id.sudo().dispatch_staging or 'Área de consolidación').strip() or 'Área de consolidación'
        if order.state=='draft':
            if any(t.picked or t.consolidated or t.released or t.serial_ids for t in order.task_ids):
                raise UserError(_('El borrador contiene movimientos físicos y requiere revisión.'))
            # Replace only unpublished assignments. Keep their audit trail;
            # a published task is never moved implicitly.
            for task in order.task_ids.filtered(lambda t:t.assigned>0):
                previous=task.assigned
                task.sudo().write({'assigned':0,'deferred':False})
                task._event('unallocated',previous,reason=_('Borrador sustituido por programación directa antes de publicar.'))
            # No second publication screen.
            if order.planned_departure and order.planned_departure < day:
                raise UserError(_('La fecha de preparación supera la salida prevista anterior. Revise la programación.'))
            order.sudo().write({'staging':staging,'scheduled_start':day,'priority':priority})
            for line in order.line_ids:
                line.sudo().write({'planned':chosen.get(line.line_key,0)})
            order.action_publish()
            # Explicit task dates prevent a later order date change from moving the original tasks.
            tasks = order.task_ids.filtered(lambda t:t.assigned>0)
            tasks.sudo().write({'task_date':day,'task_priority':priority})
            return len(tasks), len(tasks.filtered(lambda t:not t.user_id))
        if order.state != 'active':
            raise UserError(_('La preparación ya está cerrada.'))
        if not order.staging:
            order.sudo().write({'staging':staging})
        load=order._load()
        total=unassigned=0
        for key, qty in chosen.items():
            line=by[key]
            candidates=order._candidates(line)
            reusable=line.task_ids.filtered(lambda t:(t.deferred or not t.user_id) and t.remaining>0).sorted('id')
            parts, fresh=split_reactivation(qty,[(t.id,t.remaining) for t in reusable])
            old_by={t.id:t for t in reusable}
            schedule={'task_date':day,'task_priority':priority}
            for task_id, n in parts:
                old=old_by[task_id]
                excluded=old.excluded_sector_ids.ids
                pair=pl.choose_first(candidates,load,excluded)
                if not pair:
                    # No duplicate or churn of an existing exception.
                    unassigned+=1
                    continue
                retained=round(old.assigned-n,6)
                vals={'assigned':retained}
                if retained==old.picked:
                    vals['deferred']=False
                    if old.picked and not old.completed_at:
                        now=fields.Datetime.now()
                        vals.update(completed_at=now,consolidated_at=now if old.consolidated==retained else False)
                old.sudo().write(vals)
                new=order._make_task(line,n,pair,excluded,schedule=schedule)
                old._event('transfer',n,reason=_('Saldo pendiente reprogramado → tarea %s') % new.id)
                if pair: load[pair[1]]=load.get(pair[1],0)+1
                total+=1; unassigned+=int(not pair)
            if fresh:
                pair=pl.choose_first(candidates,load)
                order._make_task(line,fresh,pair,schedule=schedule)
                line.sudo().write({'planned':round(line.planned+fresh,6)})
                if pair: load[pair[1]]=load.get(pair[1],0)+1
                total+=1; unassigned+=int(not pair)
        return total,unassigned


class QuickPickOrder(models.Model):
    _inherit='radis.pick.order'

    def action_quick_prepare(self):
        self._guard()
        doc=self.env['radis.dispatch.pending.document'].search([
            ('company_id','=',self.company_id.id),('control_id','=',self.control_id.id),
            ('document_type','=','FA'),('document_id','=',self.document_id)],limit=1)
        if not doc:
            raise UserError(_('No hay saldo en la última sincronización ERP.'))
        return doc.action_plan()
