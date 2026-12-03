from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError


class RdepComplementBenefits(models.Model):
    _inherit = 'radis.rdep.complement'

    benefit_dec3_monthly = fields.Monetary(related='employee_id.decimo_tercero_mensual', string='13.º mensual', currency_field='currency_id')
    benefit_dec3_provision = fields.Monetary(related='employee_id.provision_decimo_tercero', string='13.º provisionado', currency_field='currency_id')
    benefit_dec4_monthly = fields.Monetary(related='employee_id.decimo_cuarto_mensual', string='14.º mensual', currency_field='currency_id')
    benefit_dec4_provision = fields.Monetary(related='employee_id.provision_decimo_cuarto', string='14.º provisionado', currency_field='currency_id')
    benefit_reserve_monthly = fields.Monetary(related='employee_id.fondos_reserva_mensual', string='Reserva mensual', currency_field='currency_id')
    benefit_reserve_provision = fields.Monetary(related='employee_id.fondos_reserva_acumulados', string='Reserva provisionada', currency_field='currency_id')
    benefit_dec3_reviewed = fields.Boolean('13.º conciliado')
    benefit_dec4_reviewed = fields.Boolean('14.º conciliado')
    benefit_reserve_reviewed = fields.Boolean('Reserva conciliada')
    benefit_dec3_evidence = fields.Char('Referencia pago 13.º')
    benefit_dec4_evidence = fields.Char('Referencia pago 14.º')
    benefit_reserve_evidence = fields.Char('Referencia pago reserva')

    @api.constrains('benefit_dec3_reviewed','benefit_dec4_reviewed','benefit_reserve_reviewed','benefit_dec3_evidence','benefit_dec4_evidence','benefit_reserve_evidence')
    def _check_benefit_evidence(self):
        for r in self:
            for k in ('dec3','dec4','reserve'):
                if r['benefit_'+k+'_reviewed'] and not (r['benefit_'+k+'_evidence'] or '').strip():
                    raise ValidationError('Indique la referencia de conciliación del beneficio, incluso si el importe confirmado es cero.')

    def write(self, vals):
        vals=dict(vals)
        for k, field in [('dec3','decimo_tercero_adicional'),('dec4','decimo_cuarto_adicional'),('reserve','fondos_reserva_adicional')]:
            if field in vals and 'benefit_'+k+'_reviewed' not in vals:
                vals['benefit_'+k+'_reviewed']=False
                vals['benefit_'+k+'_evidence']=False
        return super().write(vals)


class RdepPeriodBenefits(models.Model):
    _inherit = 'radis.rdep.period'

    def action_benefit_review(self):
        self.ensure_one()
        self.check_access('read')
        return {'type':'ir.actions.act_window','name':'Conciliación de beneficios sociales','res_model':'radis.rdep.complement','view_mode':'list,form','views':[(self.env.ref('radis_rdep_ec.view_benefit_review').id,'list'),(False,'form')],'domain':[('employee_id.period_id','=',self.id),('employee_id.source_missing','=',False)]}

    def action_benefit_register(self):
        self._require_manager()
        return {'type':'ir.actions.act_window','name':'Registrar pagos acumulados confirmados','res_model':'radis.rdep.benefit.register','view_mode':'form','target':'new','context':{'default_period_id':self.id}}
