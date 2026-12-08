import re
import secrets
from urllib.parse import urlparse, urlencode
from markupsafe import Markup, escape
from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

GASTOS=('gastos_vivienda','gastos_salud','gastos_educacion','gastos_alimentacion','gastos_vestimenta','gastos_turismo')
OTHER=('ingresos_otros_empleadores','iess_otros_empleadores','retenciones_otros_empleadores')
AMOUNTS=GASTOS+OTHER
EMAIL=re.compile(r'[^\s@<>,;]+@[^\s@<>,;]+\.[^\s@<>,;]+')

class EmployeeEmail(models.Model):
    _inherit='radis.rdep.employee'
    correo_electronico=fields.Char('Correo electrónico RADIS',readonly=True)

class PeriodDeclaration(models.Model):
    _inherit='radis.rdep.period'
    def action_prepare_declarations(self):
        self._require_manager()
        if not self.tax_table_id: self.action_assign_tax_table()
        self.env.cr.execute('SELECT id FROM radis_rdep_period WHERE id=%s FOR UPDATE',[self.id])
        Declaration=self.env['radis.rdep.declaration']
        existing={r.employee_id.id for r in self.declaration_ids}
        for c in self.employee_ids.filtered(lambda e:not e.source_missing).mapped('complement_ids'):
            e=c.employee_id
            if c.tax_invite_candidate and e.id not in existing:
                Declaration.sudo().create({'employee_id':e.id,'identity_code':e.codigo_persona,'identity_document':e.identificacion or '', 'email':e.correo_electronico or False,'family_count':e.cargas_sri_candidatas})
        return self.action_declarations()
    def action_declarations(self):
        self._require_manager()
        return {'type':'ir.actions.act_window','name':'Declaraciones de gastos personales','res_model':'radis.rdep.declaration','view_mode':'list,form','domain':[('period_id','=',self.id)]}
    def action_invite_ready(self):
        self._require_manager()
        if not self._portal_is_open(): raise UserError('Habilite la recepción de declaraciones del período.')
        rows=self.declaration_ids.filtered(lambda r:r.state=='draft' and r.email_verified and r.email and r.employee_id.complement_ids[:1].tax_invite_candidate and r._identity_ok())
        count=0
        for r in rows:
            r.action_invite(); count+=1
        return {'type':'ir.actions.client','tag':'display_notification','params':{'title':'Invitaciones en cola','message':f'{count} invitaciones preparadas. Revise correos pendientes y la cola de correo.','type':'success','sticky':True}}

class Declaration(models.Model):
    _name='radis.rdep.declaration'
    _description='Declaración de gastos personales del trabajador'
    _rec_name='employee_id'
    _order='period_id desc,id'
    _check_company_auto=True
    employee_id=fields.Many2one('radis.rdep.employee',required=True,ondelete='restrict',readonly=True,index=True,check_company=True)
    period_id=fields.Many2one(related='employee_id.period_id',store=True,index=True)
    company_id=fields.Many2one(related='employee_id.company_id',store=True,index=True)
    year=fields.Integer(related='period_id.year')
    currency_id=fields.Many2one(related='employee_id.currency_id')
    identity_code=fields.Char(readonly=True,required=True,index=True)
    identity_document=fields.Char(readonly=True)
    email=fields.Char('Correo de invitación')
    email_verified=fields.Boolean('Correo e identidad comprobados por RRHH')
    portal_user_id=fields.Many2one('res.users',readonly=True,copy=False,index=True)
    state=fields.Selection([('draft','Pendiente invitación'),('invited','Invitado / pendiente'),('submitted','Enviado por trabajador'),('approved','Aprobado'),('revoked','Acceso revocado')],default='draft',required=True,readonly=True,index=True)
    invitation_at=fields.Datetime(readonly=True)
    submitted_at=fields.Datetime(readonly=True)
    approved_at=fields.Datetime(readonly=True)
    approved_by=fields.Many2one('res.users',readonly=True)
    mail_id=fields.Many2one('mail.mail',readonly=True,groups='radis_rdep_ec.group_rdep_manager')
    delivery_state=fields.Selection(related='mail_id.state',string='Estado correo',groups='radis_rdep_ec.group_rdep_manager')
    tax_gross=fields.Float(compute='_compute_tax',string='Ingreso gravado estimado',digits=(16,2))
    tax_base=fields.Float(compute='_compute_tax',string='Base estimada',digits=(16,2))
    tax_candidate=fields.Boolean(compute='_compute_tax',string='Candidato vigente')
    declaration_kind=fields.Selection([('actual','Gastos del ejercicio informado'),('projection','Proyección de gastos')],default='actual',required=True)
    phone=fields.Char('Teléfono de contacto')
    family_count=fields.Integer('Número de cargas declaradas')
    family_detail=fields.Text('Detalle de cargas: parentesco y nombres; no incluir datos clínicos')
    galapagos=fields.Boolean('Beneficiario de Galápagos')
    special_condition=fields.Boolean('Condición especial de salud propia o de carga (sin diagnóstico)')
    gastos_vivienda=fields.Monetary(currency_field='currency_id')
    gastos_salud=fields.Monetary(currency_field='currency_id')
    gastos_educacion=fields.Monetary(currency_field='currency_id')
    gastos_alimentacion=fields.Monetary(currency_field='currency_id')
    gastos_vestimenta=fields.Monetary(currency_field='currency_id')
    gastos_turismo=fields.Monetary(currency_field='currency_id')
    ingresos_otros_empleadores=fields.Monetary(currency_field='currency_id')
    iess_otros_empleadores=fields.Monetary(currency_field='currency_id')
    retenciones_otros_empleadores=fields.Monetary(currency_field='currency_id')
    declaration_confirmed=fields.Boolean('Confirmación del trabajador',readonly=True)
    review_note=fields.Text('Observación de revisión')
    review_evidence=fields.Boolean('Verifiqué identidad, cargas, importes y respaldo')
    _sql_constraints=[('unique_employee','unique(employee_id)','Ya existe una declaración para el trabajador y ejercicio.')]
    @api.depends('employee_id.complement_ids.tax_gross_preview','employee_id.complement_ids.tax_base_preview','employee_id.complement_ids.tax_invite_candidate')
    def _compute_tax(self):
        for r in self:
            c=r.employee_id.complement_ids[:1]
            r.tax_gross=c.tax_gross_preview if c else 0; r.tax_base=c.tax_base_preview if c else 0; r.tax_candidate=bool(c and c.tax_invite_candidate)
    def _identity_ok(self):
        self.ensure_one(); e=self.employee_id
        return bool(self.identity_document and self.identity_code==e.codigo_persona and self.identity_document==e.identificacion and not e.source_missing)
    def _manager(self):
        self.ensure_one()
        if not self.env.user.has_group('radis_rdep_ec.group_rdep_manager'): raise AccessError('Solo responsable RDEP.')
        self.check_access('write')
    def write(self, vals):
        if not self.env.su:
            self.check_access('write')
            allowed={'email','email_verified','review_note','review_evidence'}
            if set(vals)-allowed: raise AccessError('Utilice las acciones de declaración.')
            if 'email' in vals and any(r.portal_user_id and (r.email or '').lower()!=(vals['email'] or '').lower() for r in self): raise UserError('Correo asociado a una cuenta. Revise identidad y gestione el cambio de cuenta con el administrador; no reasigne directamente.')
            if 'email' in vals and 'email_verified' not in vals: vals=dict(vals,email_verified=False)
        return super().write(vals)
    @api.constrains('family_count',*AMOUNTS)
    def _check_amounts(self):
        for r in self:
            if not 0<=r.family_count<=100 or any(not 0<=r[k]<=1e10 for k in AMOUNTS): raise ValidationError('Revise las cargas y los importes no negativos.')
    def _lock(self):
        self.ensure_one(); self.env.cr.execute('SELECT id FROM radis_rdep_declaration WHERE id=%s FOR UPDATE',[self.id]); self.invalidate_recordset()
    def action_invite(self):
        self._manager(); self._lock()
        if self.state not in ('draft','invited') or not self._identity_ok() or not self.period_id._portal_is_open() or not self.tax_candidate:
            raise UserError('La declaración debe estar pendiente, con identidad vigente, ser candidata y estar abierto el período.')
        email=(self.email or '').strip().lower()
        if not self.email_verified or not EMAIL.fullmatch(email): raise UserError('Verifique el correo y la identidad del trabajador.')
        base=self.env['ir.config_parameter'].sudo().get_param('web.base.url','').rstrip('/')
        parsed=urlparse(base)
        if parsed.scheme!='https' or not parsed.netloc or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment: raise UserError('Configure web.base.url con el dominio público HTTPS de Odoo.')
        sender=self.company_id.email_formatted
        if not self.company_id.email: raise UserError('Configure el correo remitente de la compañía.')
        Users=self.env['res.users'].sudo().with_context(active_test=False)
        # Serialize provisioning across periods for the same identity and email.
        self.env.cr.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',['radis-rdep-email:'+email])
        prior=self.sudo().search([('identity_code','=',self.identity_code),('identity_document','=',self.identity_document),('portal_user_id','!=',False)])
        linked=prior.mapped('portal_user_id')
        if len(linked)>1: raise UserError('Identidad con varias cuentas; conciliar manualmente.')
        user=self.portal_user_id.sudo() or linked
        if user:
            if not user.active or not user._is_portal() or user._is_internal() or (user.login or '').lower()!=email or (user.email or '').lower()!=email:
                raise UserError('Cuenta existente incompatible; revise con el administrador.')
            conflicts=self.sudo().search_count([('portal_user_id','=',user.id),'|',('identity_code','!=',self.identity_code),('identity_document','!=',self.identity_document)])
            if conflicts: raise UserError('Cuenta vinculada a otra identidad.')
        else:
            if Users.search_count(['|',('login','=ilike',email),('email','=ilike',email)]): raise UserError('El correo ya pertenece a una cuenta no vinculada a esta identidad. No se asignará automáticamente.')
            user=Users.with_context(no_reset_password=True).create({'name':self.employee_id.display_label,'login':email,'email':email,'password':secrets.token_urlsafe(48),'groups_id':[(6,0,[self.env.ref('base.group_portal').id])],'company_id':self.company_id.id,'company_ids':[(6,0,[self.company_id.id])]})
        path='/my/rdep/%s'%self.id
        login=base+'/web/login?'+urlencode({'db':self.env.cr.dbname,'redirect':path})
        setup=''
        if not user.login_date:
            partner=user.partner_id.sudo(); partner.signup_prepare(signup_type='signup')
            # Native signed signup token; no password is emailed.
            setup=base+'/web/signup?'+urlencode({'db':self.env.cr.dbname,'token':partner._generate_signup_token(),'redirect':path})
        body=Markup('<p>Estimado/a colaborador/a:</p><p>Está invitado a completar su declaración de gastos personales del ejercicio <strong>%s</strong> de %s.</p>')%(self.year,escape(self.company_id.name))
        if setup: body+=Markup('<p><a href="%s">Crear contraseña y activar acceso</a></p>')%setup
        body+=Markup('<p><a href="%s">Ingresar al formulario del período</a></p><p>Si ya dispone de contraseña, utilice el segundo enlace. No comparta su acceso.</p>')%login
        mail=self.env['mail.mail'].sudo().create({'subject':'RADIS RDEP — Invitación ejercicio %s'%self.year,'email_from':sender,'email_to':email,'body_html':body,'auto_delete':False})
        self.sudo().write({'portal_user_id':user.id,'state':'invited','invitation_at':fields.Datetime.now(),'mail_id':mail.id})
        return True
    def action_revoke(self):
        self._manager(); self._lock()
        if self.state not in ('draft','invited'): raise UserError('Solo se revocan invitaciones pendientes.')
        self.sudo().write({'state':'revoked'})
    def action_reopen(self):
        self._manager(); self._lock()
        if self.state not in ('submitted','revoked'): raise UserError('Solo declaraciones enviadas o revocadas; las aprobadas requieren revisión controlada.')
        if not self.review_note: raise UserError('Indique motivo de reapertura.')
        self.sudo().write({'state':'invited' if self.portal_user_id else 'draft','declaration_confirmed':False,'review_evidence':False})
    def action_approve(self):
        self._manager(); self._lock()
        if self.state!='submitted' or not self.declaration_confirmed or not self.review_evidence or not self.review_note or not self._identity_ok(): raise UserError('Revise la declaración y registre evidencia y observación.')
        if self.declaration_kind!='actual': raise UserError('Una proyección no se traslada al RDEP anual; solicite una declaración de gastos del ejercicio.')
        c=self.employee_id.complement_ids[:1]
        if not c: raise UserError('No existe complemento.')
        c.check_access('write')
        # Approval explicitly overwrites only employee-declared inputs, not payroll or benefits.
        vals={k:self[k] for k in AMOUNTS}
        vals.update(family_count=self.family_count,family_confirmed=True,rdep_galapagos='SI' if self.galapagos else 'NO',rdep_special_condition='SI' if self.special_condition else 'NO',state='draft',amounts_confirmed=False,rdep_tax_entered=False)
        c.sudo().write(vals)
        self.sudo().write({'state':'approved','approved_at':fields.Datetime.now(),'approved_by':self.env.uid})
