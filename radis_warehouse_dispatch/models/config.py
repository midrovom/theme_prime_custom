import requests
from urllib.parse import urlsplit
from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError, AccessError

OP = 'radis_warehouse_dispatch.group_operator'
SUP = 'radis_warehouse_dispatch.group_supervisor'
ADM = 'radis_warehouse_dispatch.group_admin'


def require(env, group):
    if not env.user.has_group(group):
        raise AccessError(_('No tiene permiso para esta operación de despachos.'))


class WarehouseControl(models.Model):
    _inherit = 'radis.warehouse.control'
    dispatch_user_ids = fields.Many2many('res.users', 'radis_dispatch_control_user_rel', 'control_id', 'user_id', string='Usuarios autorizados para despachos', copy=False)

    @api.model_create_multi
    def create(self, vals_list):
        if any('dispatch_user_ids' in vals for vals in vals_list):
            require(self.env, ADM)
        return super().create(vals_list)

    def write(self, vals):
        if 'dispatch_user_ids' in vals:
            require(self.env, ADM)
        return super().write(vals)

    def _dispatch_check(self):
        self.ensure_one()
        require(self.env, OP)
        self.check_access('read')
        if self.company_id != self.env.company or self.env.user not in self.dispatch_user_ids:
            raise AccessError(_('Bodega no autorizada para despachos en la empresa activa.'))


class ERPConfig(models.Model):
    _name = 'radis.dispatch.config'
    _description = 'Conexión ERP de despachos'
    company_id = fields.Many2one('res.company', required=True, default=lambda s:s.env.company, ondelete='restrict')
    name = fields.Char(default='Integración ERP', required=True)
    company_code = fields.Char('Código empresa ERP', required=True)
    base_url = fields.Char('URL base HTTPS', required=True)
    token = fields.Char('Token Bearer', required=True, copy=False, groups=ADM)
    timeout = fields.Integer('Tiempo de espera (segundos)', default=15, required=True)
    active = fields.Boolean(default=True)
    _sql_constraints = [('company_unique','unique(company_id)','Solo una configuración por empresa.')]

    @api.constrains('base_url','timeout','company_code')
    def _validate(self):
        for r in self:
            u = urlsplit(r.base_url or '')
            if u.scheme != 'https' or not u.hostname or u.username or u.password or u.query or u.fragment or not 3 <= r.timeout <= 60 or not r.company_code.strip():
                raise ValidationError(_('Configure URL HTTPS sin credenciales, parámetros ni fragmentos, empresa y timeout de 3–60 segundos.'))

    @api.model
    def _for_company(self, company):
        cfg = self.sudo().search([('company_id','=',company.id),('active','=',True)],limit=1)
        if not cfg:
            raise UserError(_('No existe conexión ERP activa para esta empresa.'))
        return cfg

    def _request(self, endpoint, payload=None):
        self.ensure_one()
        # Endpoints are internal constants, never caller-provided URLs.
        allowed = {'ping','facturas/pendientes','facturas/detalle','series/validar','localidades','guias/ultima','guias/reservar','despachos/confirmar','despachos/estado','guias/estado'}
        if endpoint not in allowed:
            raise UserError(_('Servicio ERP no permitido.'))
        try:
            with requests.post(self.base_url.rstrip('/')+'/'+endpoint, json=dict(payload or {}, empresa=self.company_code),
                headers={'Authorization':'Bearer '+self.token,'Accept':'application/json'},
                timeout=(min(5,self.timeout),self.timeout), allow_redirects=False) as response:
                if response.status_code != 200:
                    raise UserError(_('ERP devolvió HTTP %s. Consulte el estado antes de repetir una operación definitiva.') % response.status_code)
                data = response.json()
        except (requests.RequestException, ValueError):
            raise UserError(_('No se pudo obtener una respuesta JSON válida del ERP.')) from None
        if not isinstance(data, dict):
            raise UserError(_('Respuesta ERP inválida.'))
        return data

    def action_test(self):
        require(self.env, ADM)
        self.ensure_one(); self.check_access('read')
        result = self.sudo()._request('ping')
        if result.get('ok') is not True:
            raise UserError(_('El ERP no confirmó la conexión.'))
        return {'type':'ir.actions.client','tag':'display_notification','params':{'title':'ERP','message':'Conexión correcta','type':'success','sticky':False}}


class Carrier(models.Model):
    _name = 'radis.dispatch.carrier'
    _description = 'Empresa de transporte'
    _order = 'name'
    name = fields.Char('Razón social',required=True)
    identification = fields.Char('RUC / identificación',required=True)
    phone = fields.Char('Teléfono')
    active = fields.Boolean(default=True)
    _sql_constraints = [('ident_unique','unique(identification)','La identificación ya existe.')]


class Driver(models.Model):
    _name = 'radis.dispatch.driver'
    _description = 'Chofer independiente'
    _order = 'name'
    name = fields.Char('Nombre',required=True)
    identification = fields.Char('Cédula / identificación',required=True)
    phone = fields.Char('Teléfono')
    active = fields.Boolean(default=True)
    _sql_constraints = [('ident_unique','unique(identification)','La identificación ya existe.')]


class Vehicle(models.Model):
    _name = 'radis.dispatch.vehicle'
    _description = 'Vehículo independiente'
    _order = 'name'
    name = fields.Char('Placa', required=True)
    description = fields.Char('Descripción')
    active = fields.Boolean(default=True)
    _sql_constraints = [('plate_unique','unique(name)','La placa ya existe.')]

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([dict(v,name=(v.get('name') or '').strip().upper()) for v in vals_list])

    def write(self, vals):
        if 'name' in vals:
            vals=dict(vals,name=(vals['name'] or '').strip().upper())
        return super().write(vals)
