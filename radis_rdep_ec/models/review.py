import hashlib
import json
from odoo import api, fields, models
from odoo.exceptions import UserError, AccessError, ValidationError
from .allocation import allocate


class RdepEmployeeReview(models.Model):
    _inherit = 'radis.rdep.employee'
    dias_nomina = fields.Integer('Días de rol sugeridos', readonly=True)
    cargas_utilidades_candidatas = fields.Integer('Cargas candidatas utilidades', readonly=True)
    cargas_sri_candidatas = fields.Integer('Cargas candidatas SRI', readonly=True)


class RdepComplementReview(models.Model):
    _inherit = 'radis.rdep.complement'
    family_confirmed = fields.Boolean('Cargas SRI acreditadas')
    utility_days = fields.Integer('Días de servicio para utilidades')
    utility_loads = fields.Integer('Cargas acreditadas para utilidades')
    utility_confirmed = fields.Boolean('Días y cargas de utilidades revisados')
    utility_ten = fields.Monetary('Participación 10% calculada', currency_field='currency_id', readonly=True)
    utility_five = fields.Monetary('Participación 5% calculada', currency_field='currency_id', readonly=True)
    utility_total = fields.Monetary('Total calculado (no es pago)', currency_field='currency_id', compute='_compute_utility_total')
    utility_calculation_valid = fields.Boolean(related='employee_id.period_id.utility_valid')
    utility_source = fields.Char('Referencia de pago de utilidades', readonly=True)
    dependientes_origen = fields.Integer(related='employee_id.dependientes_activos', string='Dependientes de nómina')
    dias_origen = fields.Integer(related='employee_id.dias_nomina', string='Días de rol (referencia)')
    cargas_utilidades_origen = fields.Integer(related='employee_id.cargas_utilidades_candidatas')
    cargas_sri_origen = fields.Integer(related='employee_id.cargas_sri_candidatas')

    @api.depends('utility_ten','utility_five')
    def _compute_utility_total(self):
        for r in self:
            r.utility_total = r.utility_ten + r.utility_five

    @api.constrains('utility_days','utility_loads')
    def _check_utility_inputs(self):
        for r in self:
            if not 0 <= r.utility_days <= 366 or r.utility_loads < 0:
                raise ValidationError('Revise días (0 a 366) y cargas de utilidades.')

    def write(self, vals):
        if not self.env.su and set(vals) & {'utility_ten','utility_five','utility_source'}:
            raise AccessError('Los resultados se generan desde el período.')
        vals = dict(vals)
        if 'family_count' in vals and 'family_confirmed' not in vals:
            vals['family_confirmed'] = False
        if set(vals) & {'utility_days','utility_loads'} and 'utility_confirmed' not in vals:
            vals['utility_confirmed'] = False
        return super().write(vals)


class RdepPeriodReview(models.Model):
    _inherit = 'radis.rdep.period'
    utility_mode = fields.Selection([('pool','15% listo para repartir'),('profit','Utilidad líquida de la empresa')], default='pool', required=True)
    utility_amount = fields.Monetary('Monto a distribuir / base líquida', currency_field='currency_id')
    utility_roster_confirmed = fields.Boolean('Padrón completo (incluye extrabajadores) y ejercicio cerrado')
    utility_fingerprint = fields.Char(readonly=True, copy=False)
    utility_pool = fields.Monetary('Total calculado 15%', currency_field='currency_id', readonly=True)
    utility_pool_ten = fields.Monetary('Fondo 10%', currency_field='currency_id', readonly=True)
    utility_pool_five = fields.Monetary('Fondo 5%', currency_field='currency_id', readonly=True)
    utility_valid = fields.Boolean('Cálculo vigente', compute='_compute_utility_valid')
    utility_payment_date = fields.Date('Fecha efectiva de pago')
    utility_payment_confirmed = fields.Boolean('Confirmo pago efectivo de todos los importes calculados')

    def _require_manager(self):
        self.ensure_one()
        if not self.env.user.has_group('radis_rdep_ec.group_rdep_manager'):
            raise AccessError('Operación reservada al responsable RDEP.')
        self.check_access('write')

    def write(self, vals):
        if not self.env.su and set(vals) & {'utility_fingerprint','utility_pool','utility_pool_ten','utility_pool_five'}:
            raise AccessError('Resultados protegidos.')
        return super().write(vals)

    def _utility_rows(self):
        self.ensure_one()
        return self.employee_ids.filtered(lambda e: not e.source_missing).sorted(key=lambda e: int(e.codigo_persona)).mapped('complement_ids').sorted(key=lambda r: int(r.employee_id.codigo_persona))

    def _utility_signature(self):
        self.ensure_one()
        rows = self._utility_rows()
        obj = [self.utility_mode, self.utility_amount, self.utility_roster_confirmed, str(self.last_import),
               [[r.employee_id.codigo_persona,r.utility_days,r.utility_loads,r.utility_confirmed] for r in rows]]
        return hashlib.sha256(json.dumps(obj).encode()).hexdigest()

    @api.depends('utility_mode','utility_amount','utility_roster_confirmed','utility_fingerprint','last_import',
                 'employee_ids.source_missing','employee_ids.complement_ids.utility_days',
                 'employee_ids.complement_ids.utility_loads','employee_ids.complement_ids.utility_confirmed')
    def _compute_utility_valid(self):
        for r in self:
            r.utility_valid = bool(r.utility_fingerprint and r.utility_fingerprint == r._utility_signature())

    def action_suggest_loads(self):
        self._require_manager()
        # Never overwrite existing nonzero inputs or accredited values.
        for r in self._utility_rows():
            e = r.employee_id
            raw = e.raw_data or {}
            vals = {}
            if not r.family_confirmed and not r.family_count and raw.get('cargas_sri_candidatas') is not None:
                vals['family_count'] = e.cargas_sri_candidatas
            if not r.utility_confirmed:
                if not r.utility_days and raw.get('dias_nomina') is not None and 0 <= e.dias_nomina <= 366:
                    vals['utility_days'] = e.dias_nomina
                if not r.utility_loads and raw.get('cargas_utilidades_candidatas') is not None:
                    vals['utility_loads'] = e.cargas_utilidades_candidatas
            if vals:
                r.write(vals)
        return True

    def action_utility_inputs(self):
        self.ensure_one()
        self.check_access('read')
        return {'type':'ir.actions.act_window','name':'Revisar días y cargas','res_model':'radis.rdep.complement','view_mode':'list,form','views':[(self.env.ref('radis_rdep_ec.view_utility_inputs').id,'list'),(False,'form')], 'domain':[('employee_id.period_id','=',self.id),('employee_id.source_missing','=',False)]}

    def action_calculate_utilities(self):
        self._require_manager()
        rows = self._utility_rows()
        if not self.utility_roster_confirmed or not rows or len(rows) != len(self.employee_ids.filtered(lambda e:not e.source_missing)) or any(not r.utility_confirmed for r in rows):
            raise UserError('Confirme padrón completo y días/cargas de cada trabajador y extrabajador antes de calcular.')
        try:
            pool, ten, five, results = allocate(self.utility_amount,self.utility_mode,[(r.utility_days,r.utility_loads) for r in rows])
        except ValueError as exc:
            raise UserError(str(exc)) from None
        for r,(a,b) in zip(rows,results):
            r.sudo().write({'utility_ten':a/100,'utility_five':b/100})
        self.sudo().write({'utility_pool':pool/100,'utility_pool_ten':ten/100,'utility_pool_five':five/100,'utility_fingerprint':self._utility_signature(),'utility_payment_confirmed':False})
        return True

    def action_transfer_utilities(self):
        self._require_manager()
        if not self.utility_valid or not self.utility_payment_confirmed or not self.utility_payment_date or self.utility_payment_date.year <= self.year or self.utility_payment_date > fields.Date.today():
            raise UserError('Se requiere cálculo vigente, pago efectivamente realizado y fecha posterior al ejercicio de generación.')
        target = self.search([('company_id','=',self.company_id.id),('year','=',self.utility_payment_date.year),('source_company_code','=',self.source_company_code),('source_ruc','=',self.source_ruc)],limit=1)
        if not target:
            raise UserError('Cree e importe el período RDEP del año de pago.')
        target.check_access('write')
        dest = {e.codigo_persona:e for e in target.employee_ids if not e.source_missing}
        source = self._utility_rows().filtered(lambda r:r.utility_total > 0)
        missing = [r.employee_id.codigo_persona for r in source if r.employee_id.codigo_persona not in dest or not dest[r.employee_id.codigo_persona].complement_ids]
        if missing:
            raise UserError('Hay beneficiarios ausentes del RDEP del año de pago (p. ej. extrabajadores): %s. No se transfirió ningún importe; exporte el reparto y concilie el padrón.' % ', '.join(missing[:25]))
        ref = 'Utilidades %s / pago %s / cálculo %s' % (self.year,self.utility_payment_date,self.utility_fingerprint[:12])
        for r in source:
            d = dest[r.employee_id.codigo_persona].complement_ids
            if (d.utilidades or d.utility_source) and (d.utility_source != ref or abs(d.utilidades-r.utility_total)>0.001):
                raise UserError('Existe un valor de utilidades previamente registrado para %s. Conciliar antes de transferir.' % r.employee_id.codigo_persona)
        for r in source:
            d = dest[r.employee_id.codigo_persona].complement_ids
            d.sudo().write({'utilidades':r.utility_total,'utility_source':ref,'state':'draft','amounts_confirmed':False})
        return True

    def action_export_control(self):
        self.ensure_one()
        self.check_access('read')
        return self.env['radis.rdep.export.control'].create({'period_id':self.id}).action_download()
