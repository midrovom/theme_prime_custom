from odoo import fields, models, api
from odoo.exceptions import ValidationError


class RdepPeriodFormat(models.Model):
    _inherit = 'radis.rdep.period'

    rdep_default_establishment = fields.Char('Establecimiento por defecto (propuesta)', default='001', size=3)
    rdep_default_residence = fields.Char('Tipo residencia por defecto (propuesta)', default='01')
    rdep_default_country = fields.Char('País residencia por defecto (propuesta)', default='593')
    rdep_default_treaty = fields.Char('Convenio por defecto (propuesta)', default='NA')
    rdep_default_net_salary = fields.Char('Sistema salario neto por defecto (propuesta)', default='1')

    def action_export_rdep_simulation(self):
        self.ensure_one()
        self.check_access('read')
        return self.env['radis.rdep.export.control'].create({'period_id': self.id}).action_download_rdep(simulation=True)

    def action_export_rdep_format(self):
        self.ensure_one()
        self.check_access('read')
        return self.env['radis.rdep.export.control'].create({'period_id': self.id}).action_download_rdep()


class RdepComplementFormat(models.Model):
    _inherit = 'radis.rdep.complement'

    rdep_origin_disability_count = fields.Integer(related='employee_id.registros_discapacidad', string='Registros discapacidad RADIS')
    rdep_origin_disability_percent = fields.Integer(related='employee_id.porcentaje_discapacidad', string='Porcentaje discapacidad RADIS')
    rdep_origin_dec3_monthly = fields.Monetary(related='employee_id.decimo_tercero_mensual', string='Décimo tercero mensual de origen', currency_field='currency_id')
    rdep_origin_dec3_provision = fields.Monetary(related='employee_id.provision_decimo_tercero', string='Provisión décimo tercero de origen', currency_field='currency_id')

    rdep_galapagos = fields.Selection([('NO','NO'),('SI','SI')], string='Beneficiario de Galápagos')
    rdep_special_condition = fields.Selection([('NO','NO'),('SI','SI')], string='Discapacidad / enfermedad catastrófica, rara o huérfana (propia o a cargo)')
    rdep_country = fields.Char('Código país de residencia SRI')
    rdep_treaty = fields.Char('Convenio doble imposición (código SRI)')
    rdep_substitute_type = fields.Char('Tipo identificación sustituido')
    rdep_substitute_id = fields.Char('Identificación sustituido')
    rdep_net_salary = fields.Char('Tipo sistema salario neto')
    rdep_salary_digno = fields.Monetary('Compensación económica salario digno', currency_field='currency_id')
    rdep_reclassify_no_iess = fields.Monetary('Reclasificación de ingreso base hacia no IESS', currency_field='currency_id', help='Resta del ingreso base importado y suma a otros ingresos gravados no IESS; no aumenta los ingresos totales.')
    rdep_reclassify_exempt = fields.Monetary('Reclasificación de ingreso base hacia exentos', currency_field='currency_id')
    rdep_tax_due = fields.Monetary('Impuesto causado (valor verificado externo)', currency_field='currency_id')
    rdep_tax_rebate = fields.Monetary('Rebaja gastos personales (valor verificado externo)', currency_field='currency_id')
    rdep_tax_entered = fields.Boolean('Confirmo impuesto causado y rebaja ingresados externamente')

    @api.constrains('rdep_tax_due','rdep_tax_rebate','rdep_reclassify_no_iess','rdep_reclassify_exempt','rdep_salary_digno')
    def _check_format_amounts(self):
        for r in self:
            if min(r.rdep_tax_due,r.rdep_tax_rebate,r.rdep_reclassify_no_iess,r.rdep_reclassify_exempt,r.rdep_salary_digno)<0:
                raise ValidationError('Los importes RDEP adicionales no pueden ser negativos.')
            if r.rdep_reclassify_no_iess+r.rdep_reclassify_exempt > max(0,r.employee_id.ingresos_base):
                raise ValidationError('La reclasificación no puede superar los ingresos base de origen.')
            if r.rdep_tax_rebate > r.rdep_tax_due:
                raise ValidationError('La rebaja ingresada no puede superar el impuesto causado.')

    def write(self, vals):
        vals = dict(vals)
        # Invalidate previously entered tax whenever source review or relevant inputs change.
        relevant = {'state','amounts_confirmed','family_confirmed','family_count','utilidades','otros_gravados_iess','otros_gravados_no_iess','otros_exentos','indemnizaciones_gravadas','indemnizaciones_exentas','ingresos_otros_empleadores','iess_otros_empleadores','impuesto_asumido','exoneracion_discapacidad','exoneracion_tercera_edad','disability_condition','disability_percent','rdep_galapagos','rdep_special_condition','rdep_reclassify_no_iess','rdep_reclassify_exempt','rdep_tax_due','rdep_tax_rebate','rdep_country','fiscal_residence','gastos_vivienda','gastos_salud','gastos_educacion','gastos_alimentacion','gastos_vestimenta','gastos_turismo'}
        if set(vals)&relevant and 'rdep_tax_entered' not in vals:
            vals['rdep_tax_entered'] = False
        return super().write(vals)
