from odoo import api, fields, models, _
from odoo.exceptions import UserError
from .packaging_logic import factor, number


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
