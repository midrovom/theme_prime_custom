from odoo import api, fields, models
from .workflow import local_today
from .aging_logic import AGE_BUCKETS, days_since, age_bucket, schedule_bucket, physical_status

SCHEDULE=[('late','Atrasada'),('today','Hoy'),('future','Futura'),('undated','Sin fecha'),('done','Sin saldo activo'),('deferred','Aplazada')]

class PendingAging(models.Model):
    _inherit='radis.dispatch.pending.document'
    age_days=fields.Integer('Días desde documento',compute='_aging')
    age_band=fields.Selection(AGE_BUCKETS,string='Antigüedad',compute='_aging')
    physical_status=fields.Selection([('none','Sin despacho (confirmado por ERP)'),('partial','Con despacho físico y saldo pendiente'),('unknown','Historial físico no concluyente')],string='Situación de despacho físico',compute='_physical_status',store=True,compute_sudo=True,index=True)
    last_physical_date=fields.Date('Último despacho informado',compute='_physical_status',store=True,compute_sudo=True)

    @api.depends('document_date')
    def _aging(self):
        today=local_today()
        for doc in self:
            doc.age_days=days_since(doc.document_date,today)
            doc.age_band=age_bucket(doc.document_date,today)

    @api.depends('line_ids.source_data')
    def _physical_status(self):
        for doc in self:
            rows=[r for r in doc.line_ids.mapped('source_data') if isinstance(r,dict)]
            doc.physical_status=physical_status(rows)
            dates=[]
            for row in rows:
                for key in ('ultimo_despacho_documento','ultimo_despacho'):
                    value=row.get(key)
                    if isinstance(value,str):
                        try:
                            parsed=fields.Date.to_date(value[:10])
                            if parsed: dates.append(parsed)
                        except (ValueError,TypeError): pass
            doc.last_physical_date=max(dates) if dates else False

class TaskAging(models.Model):
    _inherit='radis.pick.task'
    schedule_status=fields.Selection(SCHEDULE,string='Situación de preparación',compute='_schedule_aging')
    overdue_days=fields.Integer('Días de atraso preparación',compute='_schedule_aging')

    @api.depends('scheduled_start','remaining','deferred','order_state')
    def _schedule_aging(self):
        today=local_today()
        for t in self:
            status=schedule_bucket(t.scheduled_start,today)
            t.schedule_status='done' if t.order_state!='active' or t.remaining<=0 else 'deferred' if t.deferred else status
            t.overdue_days=days_since(t.scheduled_start,today) if t.order_state=='active' and t.remaining>0 else 0

class DepartureAging(models.Model):
    _inherit='radis.dispatch'
    document_age_days=fields.Integer('Días desde documento',compute='_departure_aging')
    departure_overdue_days=fields.Integer('Días de atraso salida',compute='_departure_aging')
    departure_status=fields.Selection(SCHEDULE,string='Situación de salida',compute='_departure_aging')

    @api.depends('invoice_date','departure_date','state')
    def _departure_aging(self):
        today=local_today()
        for d in self:
            d.document_age_days=days_since(d.invoice_date,today)
            d.departure_status='done' if d.state in ('confirmed','cancelled') else schedule_bucket(d.departure_date,today)
            d.departure_overdue_days=days_since(d.departure_date,today) if d.state not in ('confirmed','cancelled') else 0
