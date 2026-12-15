"""Populate stored physical evidence summaries from existing ERP snapshots."""
from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env=api.Environment(cr,SUPERUSER_ID,{})
    Document=env['radis.dispatch.pending.document']
    last=0
    while True:
        docs=Document.search([('id','>',last)],order='id',limit=500)
        if not docs: break
        last=docs[-1].id
        docs._physical_status()
        docs.flush_recordset(['physical_status','last_physical_date'])
