from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, UserError
import re

class RdepPeriod(models.Model):
    _name = 'radis.rdep.period'
    _description = 'Período RDEP'
    _check_company_auto = True
    _order = 'year desc, company_id'
    name = fields.Char(compute='_compute_name', store=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company, index=True)
    source_company_code = fields.Integer('Código empresa RADIS', required=True)
    source_ruc = fields.Char('RUC de origen', required=True, size=13)
    year = fields.Integer('Ejercicio fiscal', required=True, default=lambda self: fields.Date.today().year)
    currency_id = fields.Many2one(related='company_id.currency_id')
    employee_ids = fields.One2many('radis.rdep.employee','period_id', string='Trabajadores')
    employee_count = fields.Integer('Trabajadores vigentes',compute='_compute_totals')
    source_base_total = fields.Monetary('Ingresos base de origen',compute='_compute_totals',currency_field='currency_id')
    source_iess_total = fields.Monetary('IESS personal de origen',compute='_compute_totals',currency_field='currency_id')
    last_import = fields.Datetime('Última importación',readonly=True)
    log_ids = fields.One2many('radis.rdep.sync.log','period_id',string='Importaciones')
    _sql_constraints = [('rdep_company_year_unique','unique(company_id,year)','Ya existe un período para esta empresa y año.')]

    @api.depends('company_id.name','year')
    def _compute_name(self):
        for r in self:
            r.name = '%s / %s' % (r.company_id.name or '',r.year or '')

    @api.depends('employee_ids.source_missing','employee_ids.ingresos_base','employee_ids.aporte_personal_iess')
    def _compute_totals(self):
        for r in self:
            rows = r.employee_ids.filtered(lambda e: not e.source_missing)
            r.employee_count = len(rows)
            r.source_base_total = sum(rows.mapped('ingresos_base'))
            r.source_iess_total = sum(rows.mapped('aporte_personal_iess'))

    @api.constrains('source_ruc','source_company_code','year','company_id')
    def _check_source(self):
        for r in self:
            if not re.fullmatch(r'[0-9]{13}',r.source_ruc or '') or r.source_company_code <= 0 or not 1900 <= r.year <= 2100:
                raise ValidationError('Verifique RUC (13 dígitos), código RADIS y ejercicio fiscal.')
            vat = (r.company_id.vat or '').strip()
            if vat.upper().startswith('EC'):
                vat = vat[2:]
            if vat != r.source_ruc:
                raise ValidationError('El RUC debe coincidir con el NIF de la compañía Odoo.')
            if r.company_id.currency_id.name != 'USD':
                raise ValidationError('La compañía debe usar USD para este módulo.')

    def write(self, vals):
        if set(vals) & {'company_id','source_company_code','source_ruc','year'} and any(r.employee_ids or r.log_ids for r in self):
            raise UserError('No se puede cambiar el origen de un período ya importado.')
        if 'last_import' in vals and not self.env.su:
            raise UserError('La fecha de importación se actualiza únicamente mediante el asistente.')
        return super().write(vals)

    def action_import(self):
        self.ensure_one()
        return {'type':'ir.actions.act_window','name':'Importar nómina RADIS','res_model':'radis.rdep.import','view_mode':'form','target':'new','context':{'default_period_id':self.id}}

    def action_employees(self):
        self.ensure_one()
        return {'type':'ir.actions.act_window','name':'Trabajadores RDEP','res_model':'radis.rdep.employee','view_mode':'list,form','domain':[('period_id','=',self.id)]}

class RdepEmployee(models.Model):
    _name = 'radis.rdep.employee'
    _description = 'Trabajador RDEP / datos de origen'
    _check_company_auto = True
    _rec_name = 'display_label'
    _order = 'apellidos, nombres, id'
    period_id = fields.Many2one('radis.rdep.period', required=True, ondelete='restrict', index=True, check_company=True)
    company_id = fields.Many2one(related='period_id.company_id',store=True,index=True)
    currency_id = fields.Many2one(related='period_id.currency_id')
    codigo_persona = fields.Char('Código persona RADIS',required=True,index=True)
    display_label = fields.Char(compute='_compute_label',store=True)
    raw_data = fields.Json('Datos exactos de origen',readonly=True)
    missing_values = fields.Text('Campos sin valor de origen',readonly=True)
    source_missing = fields.Boolean('Ausente de última importación',readonly=True)
    source_changed = fields.Boolean('Origen modificado en reimportación',readonly=True)
    imported_at = fields.Datetime('Última presencia en archivo',readonly=True)
    complement_ids = fields.One2many('radis.rdep.complement','employee_id',string='Complementos')
    _sql_constraints = [('rdep_employee_unique','unique(period_id,codigo_persona)','El trabajador ya existe en el período.')]
    tipo_identificacion = fields.Char('Tipo identificacion',readonly=True)
    identificacion = fields.Char('Identificacion',readonly=True)
    apellidos = fields.Char('Apellidos',readonly=True)
    nombres = fields.Char('Nombres',readonly=True)
    meses_pagados = fields.Integer('Meses pagados',readonly=True)
    roles_pagados = fields.Integer('Roles pagados',readonly=True)
    roles_pendientes = fields.Integer('Roles pendientes',readonly=True)
    liquidaciones_pagadas = fields.Integer('Liquidaciones pagadas',readonly=True)
    liquidaciones_pendientes = fields.Integer('Liquidaciones pendientes',readonly=True)
    sueldo = fields.Monetary('Sueldos',currency_field="currency_id",readonly=True)
    horas_suplementarias = fields.Monetary('Horas suplementarias ($)',currency_field="currency_id",readonly=True)
    horas_extras = fields.Monetary('Horas extraordinarias ($)',currency_field="currency_id",readonly=True)
    comisiones = fields.Monetary('Comisiones',currency_field="currency_id",readonly=True)
    movilizacion = fields.Monetary('Movilización',currency_field="currency_id",readonly=True)
    ingresos_base = fields.Monetary('Ingresos base (control)',currency_field="currency_id",readonly=True)
    decimo_tercero_mensual = fields.Monetary('Decimo tercero mensual',currency_field="currency_id",readonly=True)
    decimo_cuarto_mensual = fields.Monetary('Decimo cuarto mensual',currency_field="currency_id",readonly=True)
    fondos_reserva_mensual = fields.Monetary('Fondos reserva mensual',currency_field="currency_id",readonly=True)
    provision_decimo_tercero = fields.Monetary('Provision decimo tercero',currency_field="currency_id",readonly=True)
    provision_decimo_cuarto = fields.Monetary('Provision decimo cuarto',currency_field="currency_id",readonly=True)
    fondos_reserva_acumulados = fields.Monetary('Fondos reserva acumulados',currency_field="currency_id",readonly=True)
    provision_vacaciones = fields.Monetary('Provisión vacaciones',currency_field="currency_id",readonly=True)
    aporte_personal_iess = fields.Monetary('IESS personal',currency_field="currency_id",readonly=True)
    impuesto_renta_registrado = fields.Monetary('IR registrado',currency_field="currency_id",readonly=True)
    aporte_patronal_iess = fields.Monetary('IESS patronal',currency_field="currency_id",readonly=True)
    rubros_sin_valor = fields.Integer('Rubros sin valor',readonly=True)
    tipo_identificacion_sri = fields.Char('Tipo SRI preliminar',readonly=True)
    fecha_nacimiento = fields.Date('Fecha nacimiento',readonly=True)
    edad = fields.Integer('Edad',readonly=True)
    pais_domicilio = fields.Integer('Pais domicilio',readonly=True)
    registros_discapacidad = fields.Integer('Registros discapacidad',readonly=True)
    porcentaje_discapacidad = fields.Integer('Porcentaje discapacidad (origen)',readonly=True)
    dependientes_activos = fields.Integer('Dependientes activos',readonly=True)
    dependientes_discapacidad = fields.Integer('Dependientes discapacidad',readonly=True)
    primer_inicio_contrato = fields.Date('Primer inicio contrato',readonly=True)
    ultimo_fin_contrato = fields.Date('Ultimo fin contrato',readonly=True)
    contratos_en_periodo = fields.Integer('Contratos en periodo',readonly=True)
    contratos_sin_fin = fields.Integer('Contratos sin fin',readonly=True)
    observacion_identificacion = fields.Char('Observacion identificacion',readonly=True)

    @api.depends('apellidos','nombres','codigo_persona')
    def _compute_label(self):
        for r in self:
            r.display_label = ' '.join(filter(None,[r.apellidos,r.nombres])) or r.codigo_persona

    def action_complement(self):
        self.ensure_one()
        rec = self.complement_ids[:1]
        if not rec:
            raise UserError('No existe complemento. Reimporte el archivo.')
        return {'type':'ir.actions.act_window','name':'Complemento tributario','res_model':'radis.rdep.complement','res_id':rec.id,'view_mode':'form','target':'current'}

class RdepComplement(models.Model):
    _name = 'radis.rdep.complement'
    _description = 'Información tributaria complementaria'
    _check_company_auto = True
    _rec_name = 'employee_id'
    employee_id = fields.Many2one('radis.rdep.employee',required=True,ondelete='restrict',check_company=True,readonly=True,index=True)
    company_id = fields.Many2one(related='employee_id.company_id',store=True,index=True)
    currency_id = fields.Many2one(related='employee_id.currency_id')
    state = fields.Selection([('draft','Pendiente'),('reviewed','Complemento revisado')],default='draft',required=True)
    notes = fields.Text('Observaciones / evidencia')
    establishment = fields.Char('Establecimiento SRI')
    fiscal_residence = fields.Char('Residencia fiscal (por homologar)')
    social_security = fields.Char('Régimen de seguridad social (por homologar)')
    identification_override = fields.Char('Identificación corregida (justificar)')
    identification_type_override = fields.Char('Tipo de identificación corregido')
    disability_condition = fields.Char('Condición tributaria de discapacidad')
    disability_percent = fields.Float('Porcentaje acreditado')
    family_count = fields.Integer('Cargas familiares validadas')
    amounts_confirmed = fields.Boolean('Importes complementarios verificados (incluye ceros)')
    _sql_constraints = [('rdep_complement_unique','unique(employee_id)','Solo un complemento por trabajador.')]
    utilidades = fields.Monetary('Utilidades',currency_field="currency_id")
    otros_gravados_iess = fields.Monetary('Otros gravados iess',currency_field="currency_id")
    otros_gravados_no_iess = fields.Monetary('Otros gravados no iess',currency_field="currency_id")
    otros_exentos = fields.Monetary('Otros exentos',currency_field="currency_id")
    decimo_tercero_adicional = fields.Monetary('Decimo tercero adicional',currency_field="currency_id")
    decimo_cuarto_adicional = fields.Monetary('Decimo cuarto adicional',currency_field="currency_id")
    fondos_reserva_adicional = fields.Monetary('Fondos reserva adicional',currency_field="currency_id")
    indemnizaciones_gravadas = fields.Monetary('Indemnizaciones gravadas',currency_field="currency_id")
    indemnizaciones_exentas = fields.Monetary('Indemnizaciones exentas',currency_field="currency_id")
    gastos_vivienda = fields.Monetary('Gastos vivienda',currency_field="currency_id")
    gastos_salud = fields.Monetary('Gastos salud',currency_field="currency_id")
    gastos_educacion = fields.Monetary('Gastos educacion',currency_field="currency_id")
    gastos_alimentacion = fields.Monetary('Gastos alimentacion',currency_field="currency_id")
    gastos_vestimenta = fields.Monetary('Gastos vestimenta',currency_field="currency_id")
    gastos_turismo = fields.Monetary('Gastos turismo',currency_field="currency_id")
    ingresos_otros_empleadores = fields.Monetary('Ingresos otros empleadores',currency_field="currency_id")
    iess_otros_empleadores = fields.Monetary('Iess otros empleadores',currency_field="currency_id")
    retenciones_otros_empleadores = fields.Monetary('Retenciones otros empleadores',currency_field="currency_id")
    retencion_adicional = fields.Monetary('Retencion adicional',currency_field="currency_id")
    impuesto_asumido = fields.Monetary('Impuesto asumido',currency_field="currency_id")
    exoneracion_discapacidad = fields.Monetary('Exoneracion discapacidad',currency_field="currency_id")
    exoneracion_tercera_edad = fields.Monetary('Exoneracion tercera edad',currency_field="currency_id")

    @api.constrains('family_count','disability_percent','state','amounts_confirmed')
    def _check_values(self):
        for r in self:
            if r.family_count < 0 or not 0 <= r.disability_percent <= 100:
                raise ValidationError('Revise cargas familiares y porcentaje de discapacidad.')
            if r.state == 'reviewed' and not r.amounts_confirmed:
                raise ValidationError('Confirme los importes complementarios antes de marcar revisado.')

    def write(self, vals):
        if 'employee_id' in vals:
            raise UserError('No se puede cambiar el trabajador del complemento.')
        if set(vals) - {'state','amounts_confirmed','rdep_tax_entered'} and not self.env.su:
            vals = dict(vals,state='draft',amounts_confirmed=False)
        return super().write(vals)

class RdepSyncLog(models.Model):
    _name = 'radis.rdep.sync.log'
    _description = 'Bitácora de importación RDEP'
    _check_company_auto = True
    _order = 'id desc'
    _rec_name = 'filename'
    period_id = fields.Many2one('radis.rdep.period',required=True,ondelete='restrict',check_company=True,index=True)
    company_id = fields.Many2one(related='period_id.company_id',store=True,index=True)
    filename = fields.Char(required=True)
    checksum = fields.Char('SHA-256',required=True)
    imported_by = fields.Many2one('res.users',required=True)
    imported_at = fields.Datetime(required=True)
    created_count = fields.Integer('Nuevos')
    changed_count = fields.Integer('Actualizados')
    unchanged_count = fields.Integer('Sin cambios')
    missing_count = fields.Integer('Ausentes')
