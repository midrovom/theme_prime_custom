from odoo import api, SUPERUSER_ID

def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    # Recover historical factors only where the exact ERP source still exists.
    lines = env['radis.pick.order.line'].search([]).filtered(lambda line: not line.packaging_snapshot)
    lines._store_packaging_snapshot()
