"""Keep prior tasks' inherited dates/priorities; populate newly stored effective fields."""
from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env=api.Environment(cr,SUPERUSER_ID,{})
    Task=env['radis.pick.task'].with_context(active_test=False)
    last=0
    while True:
        tasks=Task.search([('id','>',last)],order='id',limit=1000)
        if not tasks: break
        last=tasks[-1].id
        tasks._effective_schedule()
        tasks._task_priority()
        tasks.flush_recordset(['scheduled_start','priority'])
