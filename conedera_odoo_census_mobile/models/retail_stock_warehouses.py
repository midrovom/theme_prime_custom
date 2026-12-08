"""Explicit company-specific warehouse scope for the retail catalogue."""
from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError


PARAM_PREFIX = 'conedera_odoo_census_mobile.retail_visible_warehouse_ids.company_'


def retail_visible_warehouse_ids(env, company):
    """Return only existing warehouses belonging to the active company.

    An unconfigured company deliberately has no retail visibility.
    """
    raw = env['ir.config_parameter'].sudo().get_param(PARAM_PREFIX + str(company.id), '') or ''
    ids = [int(chunk) for chunk in raw.split(',') if chunk.strip().isdigit() and int(chunk) > 0]
    if not ids:
        return []
    return env['stock.warehouse'].sudo().search([
        ('id', 'in', ids), ('company_id', '=', company.id),
    ]).ids


class CatastroRetailStockWarehouseWizard(models.TransientModel):
    _name = 'catastro.retail.stock.warehouse.wizard'
    _description = 'Bodegas que determinan la visibilidad de productos en Tienda'

    company_id = fields.Many2one('res.company', string='Empresa', required=True,
                                 default=lambda self: self.env.company)
    warehouse_ids = fields.Many2many(
        'stock.warehouse', 'catastro_retail_stock_wizard_wh_rel',
        'wizard_id', 'warehouse_id', string='Bodegas consideradas para mostrar productos',
        domain="[('company_id', '=', company_id)]",
        help='Solo se mostrarán en Tienda los productos con stock físico positivo en alguna de estas bodegas.',
    )

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        if 'warehouse_ids' in fields_list:
            company = self.env['res.company'].browse(values.get('company_id') or self.env.company.id)
            values['warehouse_ids'] = [(6, 0, retail_visible_warehouse_ids(self.env, company))]
        return values

    @api.onchange('company_id')
    def _onchange_company_id(self):
        for rec in self:
            rec.warehouse_ids = [(6, 0, retail_visible_warehouse_ids(self.env, rec.company_id))] if rec.company_id else [(5, 0, 0)]

    def action_save(self):
        self.ensure_one()
        if not self.env.user.has_group('base.group_system'):
            raise AccessError('Solo un administrador puede configurar las bodegas de Tienda.')
        if self.company_id not in self.env.companies:
            raise AccessError('Active la empresa seleccionada en Odoo antes de modificar su configuración.')
        if any(warehouse.company_id != self.company_id for warehouse in self.warehouse_ids):
            raise ValidationError('Todas las bodegas seleccionadas deben pertenecer a la empresa indicada.')
        # La selección vacía se guarda como vacía: Tienda no mostrará ningún producto.
        self.env['ir.config_parameter'].sudo().set_param(
            PARAM_PREFIX + str(self.company_id.id),
            ','.join(str(item) for item in sorted(self.warehouse_ids.ids)),
        )
        return {'type': 'ir.actions.client', 'tag': 'display_notification', 'params': {
            'title': 'Bodegas de Tienda guardadas',
            'message': '%s: %d bodegas habilitadas para mostrar productos.' % (
                self.company_id.display_name, len(self.warehouse_ids)),
            'type': 'success', 'sticky': False,
        }}
