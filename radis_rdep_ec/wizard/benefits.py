from odoo import fields, models, api
from odoo.exceptions import UserError
from .benefit_logic import BENEFITS, plan_benefit


class RdepBenefitRegister(models.TransientModel):
    _name = 'radis.rdep.benefit.register'
    _description = 'Registro masivo de beneficios efectivamente pagados'

    period_id = fields.Many2one('radis.rdep.period', required=True, readonly=True)
    currency_id = fields.Many2one(related='period_id.currency_id')
    kind = fields.Selection([(k,v[0]) for k,v in BENEFITS.items()], required=True, default='dec3')
    payment_date = fields.Date('Fecha efectiva de pago / acreditación', required=True)
    evidence = fields.Char('Referencia de nómina de pago, comprobante o conciliación', required=True)
    confirmed = fields.Boolean('Confirmo que estos importes coinciden con pagos/acreditaciones reales del ejercicio y no están incluidos en otros rubros')
    candidate_count = fields.Integer('Candidatos', compute='_compute_preview')
    candidate_total = fields.Monetary('Importe propuesto', compute='_compute_preview', currency_field='currency_id')
    skipped_count = fields.Integer('Registros excluidos del proceso masivo', compute='_compute_preview')

    def _plan(self):
        self.ensure_one()
        p=self.period_id
        p.check_access('read')
        rows=p.employee_ids.filtered(lambda e:not e.source_missing)
        plan=[]
        if self.kind:
            _, _, _, additional=BENEFITS[self.kind]
            flag='benefit_'+self.kind+'_reviewed'
            for e in rows:
                r=e.complement_ids[:1]
                if not r: continue
                value,_=plan_benefit(e.raw_data or {}, {additional:r[additional],flag:r[flag],'amounts_confirmed':r.amounts_confirmed}, self.kind)
                if value is not None:
                    plan.append((r,value))
        return plan,len(rows)-len(plan)

    @api.depends('period_id','kind')
    def _compute_preview(self):
        for w in self:
            plan,skipped=w._plan() if w.period_id else ([],0)
            w.candidate_count=len(plan)
            w.candidate_total=float(sum(v for r,v in plan))
            w.skipped_count=skipped

    def action_register(self):
        self.ensure_one()
        p=self.period_id
        p._require_manager()
        if not self.confirmed or not (self.evidence or '').strip() or not self.payment_date:
            raise UserError('Confirme el pago efectivo, su fecha y referencia documental.')
        if self.payment_date.year != p.year or self.payment_date > fields.Date.today():
            raise UserError('La fecha efectiva debe corresponder al ejercicio RDEP y no ser futura.')
        # Serialize against payroll reimports. Lock current complements before re-reading.
        self.env.cr.execute('SELECT id FROM radis_rdep_period WHERE id = %s FOR UPDATE', [p.id])
        p.invalidate_recordset()
        current=p.employee_ids.filtered(lambda e:not e.source_missing).mapped('complement_ids')
        current.check_access('write')
        if current:
            self.env.cr.execute('SELECT id FROM radis_rdep_complement WHERE id IN %s ORDER BY id FOR UPDATE', [tuple(current.ids)])
            current.invalidate_recordset()
        plan,skipped=self._plan()
        if not plan:
            raise UserError('No hay candidatos. Los registros mixtos, ya conciliados, con pagos existentes o sin datos completos se revisan individualmente.')
        _,_,_,additional=BENEFITS[self.kind]
        reference='%s | pago %s | %s | %s' % (self.evidence.strip(),self.payment_date,self.env.user.name,fields.Datetime.now())
        for r,amount in plan:
            r.write({additional:float(amount),'benefit_'+self.kind+'_reviewed':True,'benefit_'+self.kind+'_evidence':reference})
        return {'type':'ir.actions.client','tag':'display_notification','params':{'title':'Beneficios registrados','message':'%s registros; USD %.2f. Excluidos: %s.' % (len(plan),sum(v for r,v in plan),skipped),'type':'success','sticky':True,'next':{'type':'ir.actions.act_window_close'}}}
