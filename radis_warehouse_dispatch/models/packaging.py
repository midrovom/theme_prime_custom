from odoo import api, fields, models, _
from odoo.exceptions import UserError
from .packaging_logic import factor, number, readable_packaging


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

    pending_packaging = fields.Char('Pendiente en embalajes', compute='_compute_packaging_display')
    planned_packaging = fields.Char('A preparar en embalajes', compute='_compute_packaging_display')

    @api.depends('pending','planned','sku','unit','requires_serial','order_id.control_id','order_id.document_id')
    def _compute_packaging_display(self):
        for line in self:
            line.pending_packaging = line.planned_packaging = False
            if line.requires_serial or not line.order_id:
                continue
            f = line._packaging_factors()
            unit = 'm²' if line.unit == 'm2' else (line.unit or 'unidad ERP')
            line.pending_packaging = readable_packaging(line.pending,f,unit)
            line.planned_packaging = readable_packaging(line.planned,f,unit)

    def _packaging_factors(self):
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
            return (0.0,0.0,0.0)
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

    @api.depends('pending','unit','sku','serial_status','source_data')
    def _compute_pending_packaging(self):
        # Only expose the decomposition of the authorized line, never the restricted JSON.
        for line in self:
            line.pending_packaging = False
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
            line.pending_packaging = readable_packaging(line.pending,(p,b,l),'m²' if unit in ('m2','m²') else (unit or 'unidad ERP'))


class DispatchLinePackaging(models.Model):
    _inherit = 'radis.dispatch.line'

    outgoing_packaging = fields.Char('Embalajes de esta salida', compute='_compute_outgoing_packaging')

    @api.depends('picked','sku','line_key','requires_serial','unit','dispatch_id.pick_order_id')
    def _compute_outgoing_packaging(self):
        for line in self:
            line.outgoing_packaging = False
            if line.requires_serial or not line.picked:
                continue
            # Read only the exact related order's SKU. No cross-company/catalog guessing.
            order = line.sudo().dispatch_id.pick_order_id
            matches = order.line_ids.filtered(lambda r: r.line_key == line.line_key and r.sku == line.sku and r.unit == line.unit)
            if len(matches) == 1:
                line.outgoing_packaging = readable_packaging(line.picked,matches._packaging_factors(),'m²' if line.unit=='m2' else (line.unit or 'unidad ERP'))
