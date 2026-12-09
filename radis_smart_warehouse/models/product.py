from odoo import fields, models

class ProductProduct(models.Model):
    _inherit = 'product.product'

    def action_radis_locations(self):
        self.ensure_one()
        self.check_access('read')
        return {'type':'ir.actions.client','tag':'radis_smart_warehouse.dashboard','name':'Localizador RADIS','params':{'product_ids':self.ids}}

class ProductTemplate(models.Model):
    _inherit = 'product.template'

    def action_radis_locations(self):
        self.ensure_one()
        self.check_access('read')
        return {'type':'ir.actions.client','tag':'radis_smart_warehouse.dashboard','name':'Localizador RADIS','params':{'product_ids':self.product_variant_ids.ids}}
