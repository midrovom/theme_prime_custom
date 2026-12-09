from decimal import Decimal, InvalidOperation
from odoo import http, fields
from odoo.http import request
from werkzeug.exceptions import NotFound
from ..models.declaration import AMOUNTS

LABELS={'gastos_vivienda':'Vivienda','gastos_salud':'Salud','gastos_educacion':'Educación, arte y cultura','gastos_alimentacion':'Alimentación','gastos_vestimenta':'Vestimenta','gastos_turismo':'Turismo nacional','ingresos_otros_empleadores':'Ingresos gravados de otros empleadores','iess_otros_empleadores':'IESS personal de otros empleadores','retenciones_otros_empleadores':'IR retenido / asumido por otros empleadores'}

class RdepPortal(http.Controller):
    def _domain(self):
        user=request.env.user
        if not user._is_portal() or user._is_internal(): raise NotFound()
        return [('portal_user_id','=',user.id),('state','in',['invited','submitted','approved'])]
    def _get(self, rid):
        r=request.env['radis.rdep.declaration'].sudo().search(self._domain()+[('id','=',rid)],limit=1)
        if not r or not r._identity_ok(): raise NotFound()
        return r
    def _form_blockers(self, r):
        # Keep the authorization decision independent from Website's editable flag.
        reasons = []
        if r.state == 'submitted':
            reasons.append('Declaración enviada para revisión. RRHH puede reabrirla si necesita corregirla.')
        elif r.state == 'approved':
            reasons.append('Declaración aprobada. Contacte a RRHH para una corrección controlada.')
        elif r.state != 'invited':
            reasons.append('La declaración no está habilitada para edición.')
        status = r.period_id._portal_status_value()
        if status == 'closed':
            reasons.append('La recepción de declaraciones está cerrada. Contacte a RRHH.')
        elif status == 'expired':
            reasons.append('La fecha límite de recepción ha vencido. Contacte a RRHH.')
        return reasons

    def _render(self, template, values):
        # The native portal layout needs the frontend request context.
        values=dict(values, page_name='rdep', no_breadcrumbs=True)
        response=request.render('radis_rdep_ec.'+template,values)
        response.headers['Cache-Control']='no-store, private'
        response.headers['Referrer-Policy']='no-referrer'
        response.headers['X-Frame-Options']='DENY'
        response.headers['Content-Security-Policy']="frame-ancestors 'none'"
        return response
    @http.route('/my/rdep',type='http',auth='user',website=True,methods=['GET'])
    def index(self,**kw):
        rows=request.env['radis.rdep.declaration'].sudo().search(self._domain()).filtered(lambda r:r._identity_ok())
        return self._render('portal_rdep_index',{'rows':[{'id':r.id,'company':r.company_id.name,'year':r.year,'state':dict(r._fields['state'].selection)[r.state]} for r in rows]})
    @http.route('/my/rdep/<int:rid>',type='http',auth='user',website=True,methods=['GET','POST'],csrf=True)
    def form(self,rid,**post):
        r=self._get(rid); error=''
        if request.httprequest.method=='POST':
            r._lock(); r=self._get(rid)
            if self._form_blockers(r): raise NotFound()
            try:
                vals={}
                for k in AMOUNTS:
                    v=Decimal(post.get(k,''))
                    if not v.is_finite() or v<0 or v>Decimal('1e10') or v!=v.quantize(Decimal('.01')): raise ValueError()
                    vals[k]=float(v)
                count=int(post.get('family_count',''))
                detail=post.get('family_detail','').strip(); phone=post.get('phone','').strip(); kind=post.get('declaration_kind')
                if not 0<=count<=100 or (count and not detail) or len(detail)>4000 or len(phone)>80 or kind not in ('actual','projection') or post.get('confirm')!='yes': raise ValueError()
                vals.update(family_count=count,family_detail=detail,phone=phone,declaration_kind=kind,galapagos=post.get('galapagos')=='yes',special_condition=post.get('special_condition')=='yes',declaration_confirmed=True,state='submitted',submitted_at=fields.Datetime.now(),review_evidence=False)
            except (ValueError,InvalidOperation,TypeError):
                error='Revise todos los campos, montos con máximo dos decimales, detalle de cargas y confirmación.'
            else:
                r.write(vals)
                return request.redirect('/my/rdep/%s'%rid,code=303)
        data={k:r[k] for k in AMOUNTS+('family_count','family_detail','phone','declaration_kind','galapagos','special_condition')}
        blockers = self._form_blockers(r)
        return self._render('portal_rdep_form',{'rid':r.id,'rdep_company':r.company_id.name,'year':r.year,'rdep_name':r.employee_id.display_label,'document':r.identity_document,'email':r.email,'candidate_loads':r.employee_id.cargas_sri_candidatas,'rdep_data':data,'amounts':LABELS,'rdep_can_edit':not blockers,'rdep_form_blockers':blockers,'rdep_state':dict(r._fields['state'].selection)[r.state],'rdep_error':error})
