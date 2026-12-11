from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError
from .config import OP
from .api_contract import exact_guide_match


class DispatchLogistics(models.Model):
    _inherit = 'radis.dispatch'

    erp_guide_external_id = fields.Char('ID externo de guía ERP', copy=False, index=True)
    logistics_status = fields.Selection([
        ('not_confirmed','Sin confirmar'), ('waiting','Pendiente de publicación'),
        ('ambiguous','Identidad por verificar'), ('staged','Importada, pendiente de publicación'),
        ('destination','Destino pendiente'), ('error','Error de publicación'),
        ('published','Disponible en logística'), ('assigned','En operación'),
    ], string='Seguimiento logístico', compute='_compute_logistics')
    logistics_guide_id = fields.Many2one('transcash.guia', string='Guía en Logística',
        compute='_compute_logistics')

    def _find_logistics_stage(self):
        self.ensure_one()
        if self.state != 'confirmed' or not self.guide_number:
            return self.env['tc.guide'].browse(), 'not_confirmed'
        # Never use despacho_erp as id_externo: they are different identities.
        # Use exact company and guide number plus invoice as supporting document.
        Stage = self.env['tc.guide'].sudo().with_company(self.company_id)
        domain = [('company_id','=',self.company_id.id)]
        if self.erp_guide_external_id:
            rows = Stage.search(domain+[('external_id','=',self.erp_guide_external_id)],limit=2)
        else:
            rows = Stage.search(domain+[('name','=',self.guide_number)],limit=2)
        if not rows:
            return rows, 'waiting'
        if len(rows)!=1 or not exact_guide_match(self.guide_number,self.invoice_number,rows.name,rows.document_number):
            return Stage.browse(), 'ambiguous'
        return rows, rows.publication_state or 'pending'

    @api.depends_context('uid','company')
    @api.depends('state','guide_number','invoice_number','erp_guide_external_id','company_id','local_source','local_publication_state','local_guide_ids.state','local_guide_ids.hoja_ruta_id','local_guide_ids.embarque_id')
    def _compute_logistics(self):
        for d in self:
            d.logistics_guide_id=False
            d.logistics_status='not_confirmed'
            if not d.env.su and (not d.env.user.has_group(OP) or d.company_id not in d.env.companies or d.env.user not in d.control_id.dispatch_user_ids):
                continue
            if d.local_source:
                guide=d.sudo().local_guide_ids
                if guide and len(guide)==1:
                    d.logistics_status='assigned' if guide.state!='registrada' or guide.hoja_ruta_id or guide.embarque_id else 'published'
                    try:
                        guide.with_env(d.env).check_access('read')
                        d.logistics_guide_id=guide.with_env(d.env)
                    except AccessError:
                        pass
                elif d.state=='confirmed':
                    d.logistics_status='error' if d.local_publication_state=='error' else 'waiting'
                continue
            stage, state=d._find_logistics_stage()
            d.logistics_status='staged' if state=='pending' else state
            if stage and stage.operational_guide_id and stage.operational_guide_id.company_id==d.company_id:
                # Only disclose a link if the current user can access Logistics normally.
                guide=stage.operational_guide_id.with_env(d.env)
                try:
                    guide.check_access('read')
                except AccessError:
                    continue
                d.logistics_guide_id=guide

    def action_open_logistics(self):
        self._guard(supervisor=True)
        if self.local_source:
            guide=self.sudo().local_guide_ids.with_env(self.env)
            if len(guide)!=1: raise UserError(_('Guía local aún no publicada.'))
            guide.check_access('read')
            return {'type':'ir.actions.act_window','res_model':'transcash.guia','res_id':guide.id,'view_mode':'form','target':'current'}
        stage, status=self._find_logistics_stage()
        if not stage or not stage.operational_guide_id:
            raise UserError(_('Guía aún no publicada por la sincronización existente de Logística.'))
        guide=stage.operational_guide_id.with_env(self.env)
        guide.check_access('read')
        if guide.company_id != self.company_id:
            raise UserError(_('La guía no pertenece a la compañía del despacho.'))
        return {'type':'ir.actions.act_window','res_model':'transcash.guia','res_id':guide.id,'view_mode':'form','target':'current'}


class OperationalGuideDispatch(models.Model):
    _inherit = 'transcash.guia'

    radis_dispatch_count=fields.Integer('Despachos RADIS', compute='_compute_radis_dispatch_count', groups=OP)

    def _radis_matching_dispatches(self):
        self.ensure_one()
        if self.env.user.has_group(OP) and self.sudo().radis_dispatch_id:
            return self.env['radis.dispatch'].search([('id','=',self.sudo().radis_dispatch_id.id),('company_id','=',self.company_id.id)])
        if not self.env.user.has_group(OP) or not self.external_id_erp or not self.numero_documento:
            return self.env['radis.dispatch'].browse()
        # Respect original dispatcher ACL and per-warehouse record rules (no sudo).
        stage=self.env['tc.guide'].sudo().search([('company_id','=',self.company_id.id),('external_id','=',self.external_id_erp),('operational_guide_id','=',self.id)],limit=2)
        if len(stage)!=1 or not exact_guide_match(self.name,self.numero_documento,stage.name,stage.document_number):
            return self.env['radis.dispatch'].browse()
        docs=self.env['radis.dispatch'].search([('company_id','=',self.company_id.id),('state','=','confirmed'),('guide_number','=',self.name),('invoice_number','=',self.numero_documento),'|',('erp_guide_external_id','=',False),('erp_guide_external_id','=',self.external_id_erp)])
        return docs.filtered(lambda d:d._find_logistics_stage()[0].id==stage.id)

    @api.depends_context('uid','company')
    @api.depends('company_id','external_id_erp','name','numero_documento','radis_dispatch_id')
    def _compute_radis_dispatch_count(self):
        for guide in self:
            guide.radis_dispatch_count=len(guide._radis_matching_dispatches())

    def action_open_radis_dispatches(self):
        self.ensure_one(); self.check_access('read')
        docs=self._radis_matching_dispatches()
        if not docs:
            raise UserError(_('No hay despacho RADIS relacionado al que tenga acceso.'))
        if len(docs)==1:
            return {'type':'ir.actions.act_window','res_model':'radis.dispatch','res_id':docs.id,'view_mode':'form','target':'current'}
        return {'type':'ir.actions.act_window','res_model':'radis.dispatch','view_mode':'list,form','domain':[('id','in',docs.ids)],'target':'current'}
