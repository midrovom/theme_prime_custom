from odoo import api, fields, models
from odoo.exceptions import UserError, AccessError, ValidationError
from .tax_logic import validate_brackets, calculate_tax, calculate_rebate

class TaxTable(models.Model):
    _name='radis.rdep.tax.table'
    _description='Tabla anual IR personas naturales'
    _order='year desc, id desc'
    name=fields.Char(required=True)
    year=fields.Integer(required=True)
    resolution=fields.Char('Resolución / fuente',required=True)
    state=fields.Selection([('draft','Borrador'),('valid','Validada')],default='draft',required=True,readonly=True)
    line_ids=fields.One2many('radis.rdep.tax.bracket','table_id',string='Tramos')
    basket=fields.Float('Canasta básica enero (USD)',digits=(16,2))
    rebate_rate=fields.Float('Rebaja (%)',digits=(8,4))
    basket_0=fields.Integer('Sin cargas')
    basket_1=fields.Integer('1 carga')
    basket_2=fields.Integer('2 cargas')
    basket_3=fields.Integer('3 cargas')
    basket_4=fields.Integer('4 cargas')
    basket_5=fields.Integer('5 o más cargas')
    def _multipliers(self):
        self.ensure_one(); return [self['basket_'+str(i)] for i in range(6)]
    def _rebate_ready(self):
        self.ensure_one(); return self.basket>0 and 0<self.rebate_rate<=100 and all(x>0 for x in self._multipliers())
    threshold=fields.Float('Fracción exenta',compute='_compute_threshold',digits=(16,2))
    @api.depends('line_ids.lower','line_ids.upper','line_ids.rate')
    def _compute_threshold(self):
        for r in self:
            lines=r.line_ids.sorted('lower'); r.threshold=lines[0].upper if lines else 0
    def _rows(self):
        self.ensure_one()
        return [(l.lower,None if l.open_end else l.upper,l.fixed_tax,l.rate) for l in self.line_ids.sorted('lower')]
    def action_validate(self):
        if not self.env.user.has_group('radis_rdep_ec.group_rdep_manager'): raise AccessError('Solo responsable RDEP.')
        for r in self:
            r.check_access('write')
            try: validate_brackets(r._rows())
            except ValueError as exc: raise UserError(str(exc)) from None
            if any([r.basket,r.rebate_rate,*r._multipliers()]) and not r._rebate_ready(): raise UserError('Complete los parámetros de rebaja o déjelos todos en cero.')
            if not 1900<=r.year<=2100: raise UserError('Ejercicio inválido.')
            r.sudo().write({'state':'valid'})
    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and any(v.get('state','draft')!='draft' for v in vals_list): raise AccessError('Valide mediante el botón.')
        return super().create(vals_list)
    def write(self, vals):
        if not self.env.su and ('state' in vals or any(r.state=='valid' for r in self)): raise AccessError('Tabla validada inmutable; cree una nueva revisión.')
        return super().write(vals)
    def unlink(self):
        if any(r.state=='valid' for r in self): raise UserError('No elimine tablas validadas.')
        return super().unlink()

class TaxBracket(models.Model):
    _name='radis.rdep.tax.bracket'
    _description='Tramo IR anual'
    _order='lower,id'
    table_id=fields.Many2one('radis.rdep.tax.table',required=True,ondelete='cascade')
    lower=fields.Float('Fracción básica',required=True,digits=(16,2))
    upper=fields.Float('Exceso hasta',digits=(16,2))
    open_end=fields.Boolean('En adelante')
    fixed_tax=fields.Float('Impuesto fracción básica',digits=(16,2))
    rate=fields.Float('Tarifa excedente (%)',digits=(8,4))
    @api.model_create_multi
    def create(self, vals_list):
        if not self.env.su and any(self.env['radis.rdep.tax.table'].browse(v.get('table_id')).state=='valid' for v in vals_list): raise AccessError('Tabla validada.')
        return super().create(vals_list)
    def write(self, vals):
        if not self.env.su and (any(r.table_id.state=='valid' for r in self) or ('table_id' in vals and self.env['radis.rdep.tax.table'].browse(vals['table_id']).state=='valid')): raise AccessError('Tabla validada.')
        return super().write(vals)
    def unlink(self):
        if not self.env.su and any(r.table_id.state=='valid' for r in self): raise AccessError('Tabla validada.')
        return super().unlink()

class PeriodTax(models.Model):
    _inherit='radis.rdep.period'
    tax_table_id=fields.Many2one('radis.rdep.tax.table',string='Tabla IR del ejercicio',ondelete='restrict',domain="[('year','=',year),('state','=','valid')]")
    tax_threshold=fields.Float(related='tax_table_id.threshold',string='Fracción exenta')
    portal_open=fields.Boolean('Recepción de declaraciones habilitada')
    portal_deadline=fields.Date('Fecha límite (opcional)')
    portal_status=fields.Selection([('closed','Cerrado'),('expired','Vencido'),('open','Abierto')],compute='_compute_portal_status',string='Estado de recepción')
    declaration_ids=fields.One2many('radis.rdep.declaration','period_id',string='Declaraciones')
    @api.constrains('year','tax_table_id')
    def _check_tax_table(self):
        for r in self:
            if r.tax_table_id and (r.tax_table_id.year!=r.year or r.tax_table_id.state!='valid'):
                raise ValidationError('Seleccione una tabla validada del mismo ejercicio.')
    @api.model_create_multi
    def create(self, vals_list):
        rows=super().create(vals_list)
        for r in rows.filtered(lambda r:not r.tax_table_id):
            tables=self.env['radis.rdep.tax.table'].search([('year','=',r.year),('state','=','valid')])
            if len(tables)==1: r.tax_table_id=tables.id
        return rows
    def action_assign_tax_table(self):
        self._require_manager()
        if self.tax_table_id: return True
        tables=self.env['radis.rdep.tax.table'].search([('year','=',self.year),('state','=','valid')])
        if len(tables)!=1: raise UserError('Seleccione manualmente una tabla validada del ejercicio.')
        self.tax_table_id=tables.id
        return True
    def write(self, vals):
        if 'tax_table_id' in vals and any(r.tax_table_id.id != (vals['tax_table_id'] or False) and r.declaration_ids for r in self):
            raise UserError('No cambie la tabla de un período con declaraciones. Requiere una revisión controlada.')
        changed=self.filtered(lambda r:'tax_table_id' in vals and r.tax_table_id.id!=(vals['tax_table_id'] or False))
        result=super().write(vals)
        if changed:
            changed.mapped('employee_ids.complement_ids').sudo().write({'rdep_tax_entered':False})
        return result
    def _portal_status_value(self):
        self.ensure_one()
        if not self.portal_open:
            return 'closed'
        if self.portal_deadline and fields.Date.today()>self.portal_deadline:
            return 'expired'
        return 'open'

    @api.depends('portal_open','portal_deadline')
    def _compute_portal_status(self):
        for r in self:
            r.portal_status=r._portal_status_value()

    def _portal_is_open(self):
        return self._portal_status_value()=='open'

    def _portal_blocker(self):
        self.ensure_one()
        status=self._portal_status_value()
        if status=='closed':
            return 'Período cerrado: habilite Recepción de declaraciones en IR y portal.'
        if status=='expired':
            return 'Fecha límite vencida (%s): revise la fecha de recepción en IR y portal.' % self.portal_deadline
        return False

    def action_tax_review(self):
        self.ensure_one(); self.check_access('read')
        return {'type':'ir.actions.act_window','name':'Revisión impuesto a la renta','res_model':'radis.rdep.complement','view_mode':'list,form','views':[(self.env.ref('radis_rdep_ec.view_tax_review').id,'list'),(False,'form')],'domain':[('employee_id.period_id','=',self.id),('employee_id.source_missing','=',False)]}

class ComplementTax(models.Model):
    _inherit='radis.rdep.complement'
    tax_gross_preview=fields.Float('Ingreso gravado estimado',compute='_compute_tax_preview',digits=(16,2))
    tax_base_preview=fields.Float('Base imponible estimada',compute='_compute_tax_preview',digits=(16,2))
    tax_due_preview=fields.Float('IR causado estimado',compute='_compute_tax_preview',digits=(16,2))
    tax_preview_status=fields.Selection([('missing','Sin tabla/datos'),('review','Caso especial / revisar'),('exempt','No supera base'),('taxable','Supera base')],compute='_compute_tax_preview')
    tax_invite_candidate=fields.Boolean('Candidato a declarar gastos',compute='_compute_tax_preview')
    def _tax_preview(self):
        self.ensure_one(); e=self.employee_id; p=e.period_id; raw=e.raw_data or {}
        if not p.tax_table_id or raw.get('ingresos_base') is None or raw.get('aporte_personal_iess') is None or e.source_missing:
            return 0,0,0,'missing',False
        gross=e.ingresos_base-self.rdep_reclassify_exempt+self.otros_gravados_iess+self.otros_gravados_no_iess+self.indemnizaciones_gravadas+self.utilidades+self.impuesto_asumido+self.ingresos_otros_empleadores
        base=max(0,round(gross-e.aporte_personal_iess-self.iess_otros_empleadores-self.exoneracion_discapacidad-self.exoneracion_tercera_edad,2))
        special=(self.fiscal_residence and self.fiscal_residence!='01') or self.rdep_galapagos=='SI' or self.rdep_special_condition=='SI' or self.disability_condition in ('02','03') or e.registros_discapacidad or e.edad>=65 or self.impuesto_asumido or self.exoneracion_discapacidad or self.exoneracion_tercera_edad or (self.rdep_net_salary and self.rdep_net_salary!='1')
        gross=round(gross,2)
        due=float(calculate_tax(base,p.tax_table_id._rows()))
        return gross,base,due,'review' if special else ('taxable' if base>p.tax_threshold else 'exempt'),gross>p.tax_threshold
    @api.depends('employee_id.raw_data','employee_id.source_missing','employee_id.period_id.tax_table_id','utilidades','otros_gravados_iess','otros_gravados_no_iess','indemnizaciones_gravadas','rdep_reclassify_exempt','impuesto_asumido','ingresos_otros_empleadores','iess_otros_empleadores','exoneracion_discapacidad','exoneracion_tercera_edad','fiscal_residence','rdep_galapagos','rdep_special_condition','disability_condition','rdep_net_salary')
    def _compute_tax_preview(self):
        for r in self:
            r.tax_gross_preview,r.tax_base_preview,r.tax_due_preview,r.tax_preview_status,r.tax_invite_candidate=r._tax_preview()

    def _ordinary_rebate_ready(self):
        self.ensure_one()
        return (self.tax_preview_status in ('taxable','exempt') and self.family_confirmed and self.amounts_confirmed
                and self.rdep_galapagos=='NO' and self.rdep_special_condition=='NO' and self.fiscal_residence=='01'
                and self.employee_id.period_id.tax_table_id._rebate_ready())

    def action_confirm_tax_from_table(self):
        self.ensure_one()
        if not self.env.user.has_group('radis_rdep_ec.group_rdep_manager'): raise AccessError('Solo responsable RDEP.')
        self.check_access('write')
        if not self._ordinary_rebate_ready():
            raise UserError('Confirme complementos, cargas, residencia 01 y condiciones especiales NO. Los casos especiales requieren liquidación manual.')
        p=self.employee_id.period_id; t=p.tax_table_id
        expenses=sum(self[k] for k in ('gastos_vivienda','gastos_salud','gastos_educacion','gastos_alimentacion','gastos_vestimenta','gastos_turismo'))
        rebate=calculate_rebate(self.tax_due_preview,expenses,self.family_count,t.basket,t.rebate_rate,t._multipliers())
        self.sudo().write({'rdep_tax_due':self.tax_due_preview,'rdep_tax_rebate':float(rebate),'rdep_tax_entered':True})
        return True
