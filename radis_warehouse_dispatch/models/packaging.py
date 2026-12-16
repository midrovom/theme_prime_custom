from odoo import api, fields, models, _
from odoo.exceptions import UserError
from .packaging_logic import factor, number, compact_breakdown, compact_quantity


class PlateFactor(models.Model):
    _name = 'radis.dispatch.plate.factor'
    _description = 'Equivalencia de placa por SKU y compañía'
    _rec_name = 'sku'
    _order = 'sku'

    company_id = fields.Many2one('res.company', required=True, default=lambda s:s.env.company, index=True)
    sku = fields.Char('SKU exacto', required=True, index=True)
    plate_factor = fields.Float('Cantidad ERP por placa', digits=(18,6), required=True)
    other_unit_confirmed = fields.Boolean('Confirmar equivalencia si unidad ERP no es m²', help='Marque solo si el factor indicado corresponde a la cantidad base real del ERP para una placa, incluso cuando la unidad figura como Unidad u otra.')
    _sql_constraints = [('sku_company_unique','unique(company_id,sku)','Ya existe un factor de placa para este SKU y compañía.')]

    @api.constrains('sku','plate_factor')
    def _validate_factor(self):
        for r in self:
            if not r.sku or r.sku != r.sku.strip():
                raise UserError(_('Ingrese el SKU exacto, sin espacios exteriores.'))
            try:
                if number(r.plate_factor) <= 0:
                    raise ValueError('El factor debe ser positivo.')
            except ValueError as e:
                raise UserError(str(e)) from None


class OrderLinePackaging(models.Model):
    _inherit = 'radis.pick.order.line'

    order_status = fields.Selection(related='order_id.state')
    pending_packaging = fields.Char('Pendiente en embalajes', compute='_compute_packaging_display')
    planned_packaging = fields.Char('A preparar en embalajes', compute='_compute_packaging_display')

    planned_summary = fields.Char('Total a preparar',compute='_compute_packaging_display')
    plan_balance_packaging = fields.Char('Saldo del plan', compute='_compute_packaging_display')
    pending_collection_packaging = fields.Char('Por recoger', compute='_compute_packaging_display')
    erp_pending_summary = fields.Char('Pendiente ERP',compute='_compute_packaging_display')
    free_plan_packaging = fields.Char('Por asignar', compute='_compute_packaging_display')

    packaging_snapshot = fields.Json(readonly=True, copy=False, groups="radis_warehouse_dispatch.group_supervisor")

    prepared_summary = fields.Char('Preparado', compute='_compute_packaging_display')
    confirmed_summary = fields.Char('Despachado (este plan)', compute='_compute_packaging_display')
    reserved_summary = fields.Char('En salidas sin confirmar', compute='_compute_packaging_display')
    deferred_summary = fields.Char('Pendiente por faltante', compute='_compute_packaging_display')

    @api.depends('packaging_snapshot','task_ids.picked','confirmed_output_qty','reserved_output_qty','deferred_collection_qty','pending','planned','sku','unit','requires_serial','order_id.control_id','order_id.document_id','plan_balance_qty','pending_collection_qty','allocated','erp_pending_qty','erp_pending_known','erp_pending_stale')
    def _compute_packaging_display(self):
        for line in self:
            line.pending_packaging = line.planned_packaging = False
            line.planned_summary = line.plan_balance_packaging = line.pending_collection_packaging = line.free_plan_packaging = line.erp_pending_summary = False
            line.prepared_summary = line.confirmed_summary = line.reserved_summary = line.deferred_summary = False
            if not line.order_id:
                continue
            f = line._display_packaging_factors()
            unit = 'm²' if line.unit == 'm2' else (line.unit or 'unidad ERP')
            line.pending_packaging = compact_breakdown(line.pending,f,unit)
            line.planned_packaging = compact_breakdown(line.planned,f,unit)
            line.prepared_summary = compact_quantity(round(sum(line.task_ids.mapped('picked')),6),f,unit)
            line.confirmed_summary = compact_quantity(line.confirmed_output_qty,f,unit)
            line.reserved_summary = compact_quantity(line.reserved_output_qty,f,unit)
            line.deferred_summary = compact_quantity(line.deferred_collection_qty,f,unit)
            line.planned_summary = compact_quantity(line.planned,f,unit)
            line.plan_balance_packaging = compact_quantity(line.plan_balance_qty,f,unit)
            line.pending_collection_packaging = compact_quantity(line.pending_collection_qty,f,unit)
            line.free_plan_packaging = compact_quantity(max(0,round(line.planned-line.allocated,6)),f,unit)
            line.erp_pending_summary = compact_quantity(line.erp_pending_qty,f,unit) if line.erp_pending_known else _('No figura en la última carga')
            if line.erp_pending_stale:
                line.erp_pending_summary += ' · '+_('Sincronizar ERP')

    @api.model_create_multi
    def create(self, vals_list):
        lines = super().create(vals_list)
        lines._store_packaging_snapshot()
        return lines

    def _store_packaging_snapshot(self):
        # Only a trusted exact ERP row can seed the historical display.
        for line in self.sudo():
            f = line._packaging_factors()
            if any(f):
                line.write({'packaging_snapshot': list(f)})

    def _display_packaging_factors(self):
        self.ensure_one()
        if self.requires_serial:
            return (0,0,0)
        f = self._packaging_factors(missing=None)
        if f is not None:
            return f
        stored = self.sudo().packaging_snapshot
        if isinstance(stored, list) and len(stored) == 3:
            return tuple(float(factor(x)) for x in stored)
        return (0,0,0)

    def _packaging_factors(self, missing=(0.0,0.0,0.0)):
        """Private: caller must check access on the line or its assigned task first."""
        self.ensure_one()
        line = self.sudo()
        if line.requires_serial:
            return (0.0,0.0,0.0)
        order = line.order_id
        # Source JSON is restricted. Read only the exact document/warehouse/line;
        # never search an unrelated SKU or a different company's pending document.
        doc = self.env['radis.dispatch.pending.document'].sudo().search([
            ('company_id','=',order.company_id.id), ('control_id','=',order.control_id.id),
            ('document_type','=','FA'), ('document_id','=',order.document_id),
            ('company_code','=',(order.company_id.company_registry or '').strip())],limit=1)
        rows = [r for r in doc.line_ids.mapped('source_data') if isinstance(r,dict)
                and r.get('linea_id') == line.line_key and r.get('sku') == line.sku]
        if len(rows) != 1:
            return missing
        data = rows[0]
        pallet = factor(data.get('factor_pallet'))
        box = factor(data.get('factor_caja'))
        plate = factor(data.get('factor_placa'))
        if not plate:
            conf = self.env['radis.dispatch.plate.factor'].sudo().search([
                ('company_id','=',order.company_id.id),('sku','=',line.sku)],limit=1)
            plate = factor(conf.plate_factor) if conf and (line.unit == 'm2' or conf.other_unit_confirmed) else factor(None)
        return tuple(float(x) for x in (pallet,box,plate))

    def action_plan_packaging(self):
        self.ensure_one(); self.check_access('read'); self.order_id._guard()
        if self.order_id.state != 'draft':
            raise UserError(_('Para una orden publicada use Agregar tarea / dividir.'))
        from ..wizard.operations import open_wizard
        return open_wizard(self.env['radis.pick.allocate.wizard'].create({
            'line_id':self.id,'mode':'plan','quantity':self.planned}))


class PendingLinePackaging(models.Model):
    _inherit = 'radis.dispatch.pending.line'

    pending_packaging = fields.Char('Pendiente en embalajes', compute='_compute_pending_packaging')

    sold_packaging = fields.Char('Total del documento',compute='_compute_pending_packaging')
    sold_summary = fields.Char('Total documento',compute='_compute_pending_packaging')
    pending_summary = fields.Char('Pendiente',compute='_compute_pending_packaging')

    sent_summary = fields.Char('Despachado ERP', compute='_compute_pending_packaging')

    @api.depends('sent','pending','sold','unit','sku','serial_status','source_data')
    def _compute_pending_packaging(self):
        # Only expose the decomposition of the authorized line, never the restricted JSON.
        for line in self:
            line.sold_packaging = line.pending_packaging = False
            base_unit=(line.unit or 'unidad').strip().lower()
            line.sold_summary=compact_quantity(line.sold,(0,0,0),base_unit)
            line.pending_summary=compact_quantity(line.pending,(0,0,0),base_unit)
            line.sent_summary=compact_quantity(line.sent,(0,0,0),base_unit)
            if line.serial_status != 'no' or not line.document_ref:
                continue
            data = line.sudo().source_data or {}
            if not isinstance(data,dict):
                continue
            p,b,l = (factor(data.get(k)) for k in ('factor_pallet','factor_caja','factor_placa'))
            unit = (line.unit or '').strip().lower()
            if not unit and line.product_id:
                square = self.env.ref('uom.uom_square_meter',raise_if_not_found=False)
                if square and line.product_id.uom_id == square:
                    unit = 'm2'
            if not l:
                conf = self.env['radis.dispatch.plate.factor'].sudo().search([
                    ('company_id','=',line.document_ref.company_id.id),('sku','=',line.sku)],limit=1)
                if conf and (unit in ('m2','m²') or conf.other_unit_confirmed):
                    l = factor(conf.plate_factor)
            unit = 'm²' if unit in ('m2','m²') else (unit or 'unidad')
            line.pending_packaging = compact_breakdown(line.pending,(p,b,l),unit)
            line.sold_packaging = compact_breakdown(line.sold,(p,b,l),unit)
            line.sold_summary=compact_quantity(line.sold,(p,b,l),unit)
            line.pending_summary=compact_quantity(line.pending,(p,b,l),unit)
            line.sent_summary=compact_quantity(line.sent,(p,b,l),unit)


class DispatchLinePackaging(models.Model):
    _inherit = 'radis.dispatch.line'

    outgoing_packaging = fields.Char('Embalajes de esta salida', compute='_compute_outgoing_packaging')
    outgoing_summary = fields.Char('En esta salida',compute='_compute_outgoing_packaging')

    sold_summary = fields.Char('Total documento',compute='_compute_outgoing_packaging')
    sent_summary = fields.Char('Despachado ERP (registro)',compute='_compute_outgoing_packaging')
    pending_summary = fields.Char('Pendiente ERP (registro)',compute='_compute_outgoing_packaging')

    @api.depends('sold','sent','pending','picked','sku','line_key','requires_serial','unit','dispatch_id.pick_order_id')
    def _compute_outgoing_packaging(self):
        for line in self:
            f = (0,0,0)
            if not line.requires_serial:
                # Exact related order line, never an unrelated SKU.
                order = line.sudo().dispatch_id.pick_order_id
                matches = order.line_ids.filtered(lambda r: r.line_key == line.line_key and r.sku == line.sku and r.unit == line.unit)
                if len(matches) == 1:
                    f = matches._display_packaging_factors()
                elif not order:
                    # Legacy direct dispatch: look up the exact authorized document only.
                    d = line.sudo().dispatch_id
                    doc = self.env['radis.dispatch.pending.document'].sudo().search([
                        ('company_id','=',d.company_id.id),('control_id','=',d.control_id.id),
                        ('document_type','=','FA'),('document_id','=',d.document_id),
                        ('company_code','=',(d.company_id.company_registry or '').strip())],limit=1)
                    rows = [r for r in doc.line_ids.mapped('source_data') if isinstance(r,dict)
                            and r.get('linea_id') == line.line_key and r.get('sku') == line.sku]
                    if len(rows) == 1:
                        f = tuple(factor(rows[0].get(k)) for k in ('factor_pallet','factor_caja','factor_placa'))
                        if not f[2]:
                            conf = self.env['radis.dispatch.plate.factor'].sudo().search([
                                ('company_id','=',d.company_id.id),('sku','=',line.sku)],limit=1)
                            if conf and (line.unit == 'm2' or conf.other_unit_confirmed):
                                f = (*f[:2],factor(conf.plate_factor))
            line.outgoing_packaging = compact_breakdown(line.picked,f,line.unit)
            line.outgoing_summary = compact_quantity(line.picked,f,line.unit)
            line.sold_summary = compact_quantity(line.sold,f,line.unit)
            line.sent_summary = compact_quantity(line.sent,f,line.unit)
            line.pending_summary = compact_quantity(line.pending,f,line.unit)
