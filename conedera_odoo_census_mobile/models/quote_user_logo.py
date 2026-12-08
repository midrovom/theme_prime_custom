# -*- coding: utf-8 -*-
"""Brand logo used on sales quotations, configured on the assigned salesperson."""
from odoo import fields, models


class ResUsers(models.Model):
    _inherit = 'res.users'

    catastro_quote_logo = fields.Image(
        string='Logo para imprimir cotizaciones',
        max_width=1024, max_height=512,
        attachment=True,
        help='Se utiliza en la cabecera del PDF de las cotizaciones asignadas a este usuario. '
             'Si no se configura, se conserva el logo de la empresa.',
    )
