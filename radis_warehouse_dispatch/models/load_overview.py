"""Supervisor's pending freight and effective preparation schedule."""
from odoo import api, fields, models, _
from .load_overview_logic import line_load, totals, format_mass, preparation_scope, positive_mass
from .aging_logic import schedule_bucket
from .workflow import local_today

PRIORITIES = [('0','Normal'),('1','Alta'),('2','Urgente')]
SCOPES = [('draft','Borrador'),('pending','Por preparar'),('deferred','Aplazada'),
          ('done','Sin saldo por recoger'),('none','Sin tareas')]
SCHEDULE = [('late','Atrasada'),('today','Hoy'),('future','Futura'),('undated','Sin fecha'),
            ('deferred','Aplazada'),('done','Sin saldo por recoger'),('none','Sin tareas')]


class PendingFreight(models.Model):
    _inherit = 'radis.dispatch.pending.document'

    pending_weight_summary = fields.Char('Peso total pendiente', compute='_compute_pending_freight',
        help='Peso del saldo ERP en kg, referencial. Si faltan pesos se muestra el subtotal conocido.')
    pending_pallet_summary = fields.Char('Pallets completos', compute='_compute_pending_freight',
        help='Equivalencia de pallets completos del saldo ERP por línea. No es el número de posiciones de carga ni incluye pallets incompletos.')
    pending_weight_missing = fields.Integer(compute='_compute_pending_freight')
    pending_pallet_missing = fields.Integer(compute='_compute_pending_freight')

    @api.depends('line_ids.pending','line_ids.unit','line_ids.serial_status','line_ids.source_data',
                 'line_ids.sku','line_ids.product_id','line_ids.product_id.weight',
                 'line_ids.product_id.uom_id','line_ids.product_id.default_code',
                 'line_ids.product_id.company_id','line_ids.product_id.active')
    def _compute_pending_freight(self):
        # Scope is the exact authorized documents, not a global search on products/ERP rows.
        # The restricted JSON is read only from the lines already visible to the caller.
        known_units = {unit:self.env.ref(xmlid,raise_if_not_found=False)
                       for unit,xmlid in [('unidad','uom.product_uom_unit'),('m2','uom.uom_square_meter'),
                           ('metro','uom.product_uom_meter'),('kg','uom.product_uom_kgm')]}
        # Odoo's product weight can be configured in kg or lb; never assume pounds are kg.
        weight_uom = getattr(self.env['product.template'], '_get_weight_uom_id_from_ir_config_parameter', None)
        kg = known_units['kg']
        mass_conversion = None
        if weight_uom and kg:
            configured_uom = weight_uom()
            if configured_uom and configured_uom.category_id == kg.category_id:
                mass_conversion = positive_mass(configured_uom._compute_quantity(1,kg,round=False))
        for doc in self:
            measures = []
            for line in doc.line_ids.sudo():
                unit = (line.unit or '').strip().lower()
                unit = 'm2' if unit == 'm²' else unit
                product = line.product_id
                product_weight = None
                # The linked SKU is exact, and we only use a weight per ERP base unit
                # if the standard Odoo stock UoM is the same (or the blank unit is
                # homologated using the same method as the ERP detail).
                matched = bool(product and product.active and product.default_code==line.sku
                               and (not product.company_id or product.company_id==doc.company_id))
                if matched:
                    if not unit:
                        unit = next((name for name,uom in known_units.items() if uom and product.uom_id==uom),'')
                    weight = positive_mass(product.weight)
                    if (weight is not None and mass_conversion is not None
                            and known_units.get(unit) and product.uom_id==known_units[unit]):
                        product_weight = weight * mass_conversion
                measures.append(line_load(line.pending,unit,line.serial_status,line.source_data,product_weight))
            payload = totals(measures)
            doc.pending_weight_missing = payload['missing_weight']
            doc.pending_pallet_missing = payload['missing_pallets']
            doc.pending_weight_summary = (format_mass(payload['weight']) if payload['known_weight'] else _('Sin dato'))
            doc.pending_pallet_summary = (str(payload['pallets']) if payload['known_pallets'] else _('Sin factor'))
            if payload['known_weight'] and payload['missing_weight']:
                doc.pending_weight_summary += ' · '+_('parcial')
            if payload['known_pallets'] and payload['missing_pallets']:
                doc.pending_pallet_summary += ' · '+_('parcial')


class PreparationOverview(models.Model):
    _inherit = 'radis.pick.order'

    preparation_priority = fields.Selection(PRIORITIES, string='Prioridad preparación', compute='_compute_preparation_overview', store=True, index=True,
        help='Prioridad más alta de las tareas con saldo activo. Si no las hay, usa las aplazadas o la última programación.')
    preparation_date_start = fields.Date('Próxima fecha de preparación', compute='_compute_preparation_overview', store=True, index=True)
    preparation_date_end = fields.Date('Última fecha programada', compute='_compute_preparation_overview', store=True)
    preparation_undated = fields.Boolean(compute='_compute_preparation_overview', store=True)
    preparation_scope = fields.Selection(SCOPES,compute='_compute_preparation_overview',store=True)
    preparation_date_summary = fields.Char('Fecha(s) de preparación', compute='_compute_preparation_display')
    preparation_schedule_status = fields.Selection(SCHEDULE, string='Situación de preparación',compute='_compute_preparation_display')

    @api.depends('state','priority','scheduled_start','planned_date','task_ids.assigned',
                 'task_ids.remaining','task_ids.deferred','task_ids.priority','task_ids.scheduled_start')
    def _compute_preparation_overview(self):
        for order in self:
            order_day = order.scheduled_start
            if not order_day and order.planned_date:
                order_day = fields.Datetime.context_timestamp(order.with_context(tz='America/Guayaquil'),order.planned_date).date()
            overview = preparation_scope(order.state,order.priority,order_day,[
                dict(assigned=t.assigned,remaining=t.remaining,deferred=t.deferred,
                     priority=t.priority,scheduled_start=t.scheduled_start) for t in order.task_ids])
            order.preparation_priority=overview['priority']
            order.preparation_date_start=overview['start']
            order.preparation_date_end=overview['end']
            order.preparation_undated=overview['undated']
            order.preparation_scope=overview['scope']

    @api.depends('preparation_date_start','preparation_date_end','preparation_undated','preparation_scope')
    def _compute_preparation_display(self):
        today=local_today()
        for order in self:
            start,end=order.preparation_date_start,order.preparation_date_end
            if not start:
                summary=_('Sin fecha')
            else:
                summary=start.strftime('%d/%m/%Y')
                if end and end!=start:
                    summary+=' – '+end.strftime('%d/%m/%Y')
                if order.preparation_undated:
                    summary+=' · '+_('sin fecha en otras tareas')
            order.preparation_date_summary=summary
            scope=order.preparation_scope
            order.preparation_schedule_status=scope if scope in ('deferred','done','none') else schedule_bucket(start,today)
