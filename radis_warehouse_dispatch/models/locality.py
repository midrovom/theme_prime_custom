"""Per-company synchronized emission-location catalogue. This is not a SRI counter."""
import logging
import requests
from psycopg2.errors import SerializationFailure, DeadlockDetected
from odoo import api, fields, models, _
from odoo.exceptions import UserError
from .config import ADM, require
from . import locality_contract, locality_http

_logger = logging.getLogger(__name__)

class DispatchLocality(models.Model):
    _name = 'radis.dispatch.locality'
    _description = 'Localidad de emisión ERP'
    _order = 'locality_name, code, id'
    company_id = fields.Many2one('res.company', required=True, index=True,ondelete='cascade')
    company_code = fields.Char('Empresa ERP', required=True, index=True)
    code = fields.Char('Código ERP', required=True, index=True)
    name = fields.Char('Localidad', required=True)
    locality_name = fields.Char('Nombre', required=True)
    origin = fields.Char('Dirección de origen')
    establishment = fields.Char('Establecimiento')
    emission_point = fields.Char('Punto de emisión')
    environment = fields.Selection([('1','Pruebas'),('2','Producción')],string='Ambiente informado')
    last_sequence = fields.Char('Último secuencial ERP', readonly=True, copy=False)
    metadata_warning = fields.Char('Observaciones de datos ERP',readonly=True)
    active = fields.Boolean(default=True,index=True)
    synced_at = fields.Datetime('Sincronizado',readonly=True)
    _sql_constraints = [('locality_scope_unique','unique(company_id,company_code,code)','Código de localidad duplicado para esta empresa ERP.')]

    @api.model
    def _active_catalog(self, company, code=None):
        domain = [('company_id','=',company.id), ('company_code','=',(company.company_registry or '').strip()), ('active','=',True)]
        if code:
            domain.append(('code','=',code))
        return self.search(domain)

class LocalityConfig(models.Model):
    _inherit = 'radis.dispatch.config'

    api_get_localities = fields.Char('Nombre GET localidades', default=locality_http.API, groups=ADM)
    locality_sync_enabled = fields.Boolean('Sincronización automática de localidades',default=False)
    locality_last_sync = fields.Datetime('Última carga de localidades',readonly=True)
    locality_sync_registry = fields.Char('Empresa de última carga',readonly=True)
    locality_saved_count = fields.Integer('Localidades activas',readonly=True)
    locality_warning_count = fields.Integer('Localidades con observaciones',readonly=True)
    locality_last_error = fields.Text('Último error de localidades',readonly=True)

    @api.model
    def _locality_config(self, company):
        cfg = self.sudo().with_company(company).search([('company_id','=',company.id),('active','=',True)],limit=1)
        if not cfg:
            raise UserError(_('Cree la configuración de Despachos para esta compañía. No necesita habilitar POST.'))
        if not (company.company_registry or '').strip():
            raise UserError(_('Configure company_registry en la compañía.'))
        return cfg

    def _sync_localities(self):
        self.ensure_one()
        company = self.company_id
        registry = (company.company_registry or '').strip()
        service = (self.api_get_localities or locality_http.API).strip()
        if not registry:
            raise UserError(_('Configure company_registry en la compañía.'))
        self.env.cr.execute('SELECT pg_advisory_xact_lock(%s,%s)', (190325, company.id))
        admin = self.env['api.administrator'].sudo().with_company(company)
        cfg = admin.search([('name','=',service),('type','=','get'),('status','=','A'),('company_id','=',company.id)],limit=2)
        if len(cfg)!=1:
            raise UserError(_('Configure exactamente un GET activo %s para la empresa.') % service)
        try:
            response = locality_http.fetch_localities(requests.get,cfg.url,cfg.end_point,registry,cfg.user_id,cfg.password,service)
        except requests.RequestException:
            raise UserError(_('No se pudo consultar localidades. Revise conexión y configuración.')) from None
        except (ValueError,TypeError) as exc:
            msg=str(exc) if str(exc).startswith(('Configure ', 'URL de localidades','End Point','El ERP devolvió HTTP')) else 'Respuesta JSON inválida del ERP.'
            raise UserError(msg) from None
        try:
            rows = locality_contract.snapshot(response)
        except (ValueError,TypeError) as exc:
            raise UserError(_('Carga de localidades rechazada: %s') % exc) from None
        # Validate the whole response before any modification; inactive/missing
        # rows remain available for historical reference, never for selection.
        model = self.env['radis.dispatch.locality'].sudo().with_company(company).with_context(active_test=False)
        existing = model.search([('company_id','=',company.id)])
        by_code = {r.code:r for r in existing if r.company_code==registry}
        keep = model.browse()
        now = fields.Datetime.now()
        for row in rows:
            vals = dict(row, company_id=company.id, company_code=registry, synced_at=now)
            record = by_code.get(row['code'])
            if record:
                record.write(vals)
            else:
                record = model.create(vals)
            keep |= record
        (existing-keep).filtered('active').write({'active':False})
        self.write({'locality_last_sync':now,'locality_sync_registry':registry,
                    'locality_saved_count':sum(1 for r in rows if r['active']),
                    'locality_warning_count':sum(1 for r in rows if r['metadata_warning']), 'locality_last_error':False})
        return True

    def action_sync_localities(self):
        require(self.env, ADM)
        self.ensure_one(); self.check_access('read')
        if self.company_id!=self.env.company:
            raise UserError(_('Seleccione la compañía activa.'))
        self.sudo()._sync_localities()
        message=_('%s localidades activas sincronizadas.') % self.locality_saved_count
        if self.locality_warning_count:
            message+=_(' %s localidad(es) tienen datos opcionales inválidos. Revise Ver localidades.') % self.locality_warning_count
        return {'type':'ir.actions.client','tag':'display_notification','params':{'title':_('Localidades ERP'),
                'message':message,'type':'warning' if self.locality_warning_count else 'success',
                'sticky':bool(self.locality_warning_count),'next':{'type':'ir.actions.client','tag':'reload'}}}

    def action_view_localities(self):
        require(self.env, ADM)
        self.ensure_one(); self.check_access('read')
        if self.company_id!=self.env.company:
            raise UserError(_('Seleccione la compañía activa.'))
        return {'type':'ir.actions.act_window','name':_('Localidades ERP'),'res_model':'radis.dispatch.locality',
                'domain':[('company_id','=',self.company_id.id),('company_code','=',(self.company_id.company_registry or '').strip())],
                'view_mode':'list','views':[[self.env.ref('radis_warehouse_dispatch.view_dispatch_locality_list').id,'list']],
                'context':{'active_test':False},'target':'current'}

    @api.model
    def _cron_sync_localities(self):
        for cfg in self.sudo().search([('active','=',True),('locality_sync_enabled','=',True)]):
            try:
                with self.env.cr.savepoint():
                    cfg.with_company(cfg.company_id)._sync_localities()
            except (SerializationFailure,DeadlockDetected):
                raise
            except Exception as exc:
                _logger.warning('RADIS: error de localidades compañía %s (%s)',cfg.company_id.id,type(exc).__name__)
                cfg.write({'locality_last_error':str(exc)[:500] if isinstance(exc,UserError) else 'Error de integración; revise el servidor.'})
