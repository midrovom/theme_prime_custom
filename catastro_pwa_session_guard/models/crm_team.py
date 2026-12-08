# -*- coding: utf-8 -*-
"""Default the active Odoo company when a commercial team is created.

This compatibility change intentionally does not replace constraints defined by
other Catastro modules. It leaves explicit company choices and existing teams
untouched and provides a fallback for team creation through APIs/imports.
"""
from odoo import api, models


class CrmTeam(models.Model):
    _inherit = 'crm.team'

    @api.model
    def default_get(self, fields_list):
        values = super().default_get(fields_list)
        if 'company_id' in fields_list and not values.get('company_id'):
            company = self.env.company
            if company:
                values['company_id'] = company.id
        return values

    @api.model_create_multi
    def create(self, vals_list):
        company = self.env.company
        if company:
            vals_list = [
                dict(vals, company_id=company.id)
                if not vals.get('company_id') else vals
                for vals in vals_list
            ]
        return super().create(vals_list)
