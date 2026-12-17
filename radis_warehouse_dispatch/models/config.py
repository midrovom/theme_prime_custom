from . import api_contract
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
    company_code = fields.Char('Código empresa ERP', related='company_id.company_registry', store=True, readonly=True)
    base_url = fields.Char('URL antigua (no utilizada)', readonly=True)
    token = fields.Char('Token antiguo (no utilizado)', copy=False, groups=ADM, readonly=True)
    timeout = fields.Integer('Timeout antiguo (no utilizado)', default=15, readonly=True)
    payload_argument = fields.Char('Argumento JSON de call_api', groups=ADM, help='Nombre exacto del parámetro de cuerpo POST del API Administrator. Confirmar en su código antes de configurar.')
    api_ping = fields.Char('Prueba de conexión', default='radis_dispatch_ping', groups=ADM)
    api_facturas_pendientes = fields.Char('Facturas pendientes', default='radis_dispatch_facturas_pendientes', groups=ADM)
    api_facturas_detalle = fields.Char('Detalle factura', default='radis_dispatch_facturas_detalle', groups=ADM)
    api_series_validar = fields.Char('Validar series', default='radis_dispatch_series_validar', groups=ADM)
    api_localidades = fields.Char('Localidades', default='radis_dispatch_localidades', groups=ADM)
    api_guias_ultima = fields.Char('Última guía', default='radis_dispatch_guias_ultima', groups=ADM)
    api_guias_reservar = fields.Char('Reservar guía', default='radis_dispatch_guias_reservar', groups=ADM)
    api_despachos_confirmar = fields.Char('Confirmar despacho', default='radis_dispatch_confirmar', groups=ADM)
    api_despachos_estado = fields.Char('Estado despacho', default='radis_dispatch_estado', groups=ADM)
    api_guias_estado = fields.Char('Estado electrónico', default='radis_dispatch_guias_estado', groups=ADM)
    logistics_source = fields.Selection([('erp','Importación ERP (histórico)'),('dispatch','Despachos Odoo')], string='Origen de nuevas guías logísticas', default='erp', required=True, help='Active Despachos Odoo al realizar el corte operativo por compañía.')
    api_enabled = fields.Boolean('Habilitar confirmación definitiva ERP (POST)', default=False, help='La generación de guías en Odoo usa únicamente el GET de localidades. Active después de validar los servicios definitivos.')
    api_ready = fields.Boolean('Integración configurada', compute='_compute_api_ready', store=True)
    active = fields.Boolean(default=True)
    _sql_constraints = [('company_unique','unique(company_id)','Solo una configuración por empresa.')]

    def _service_names(self):
        self.ensure_one()
        return {'ping': self.api_ping, 'facturas/pendientes': self.api_facturas_pendientes, 'facturas/detalle': self.api_facturas_detalle, 'series/validar': self.api_series_validar, 'localidades': self.api_localidades or api_contract.DEFAULT_NAMES['localidades'], 'guias/ultima': self.api_guias_ultima, 'guias/reservar': self.api_guias_reservar, 'despachos/confirmar': self.api_despachos_confirmar, 'despachos/estado': self.api_despachos_estado, 'guias/estado': self.api_guias_estado}

    @api.depends('payload_argument', 'api_enabled', 'active', 'api_ping', 'api_facturas_pendientes', 'api_facturas_detalle', 'api_series_validar', 'api_localidades', 'api_guias_ultima', 'api_guias_reservar', 'api_despachos_confirmar', 'api_despachos_estado', 'api_guias_estado')
    def _compute_api_ready(self):
        for r in self:
            try:
                api_contract.validate_mapping(r._service_names(), r.payload_argument)
                r.api_ready = bool(r.active and r.api_enabled)
            except ValueError:
                r.api_ready = False

    @api.constrains('company_code','payload_argument','api_enabled','api_ping', 'api_facturas_pendientes', 'api_facturas_detalle', 'api_series_validar', 'api_localidades', 'api_guias_ultima', 'api_guias_reservar', 'api_despachos_confirmar', 'api_despachos_estado', 'api_guias_estado')
    def _validate(self):
        for r in self:
            if not (r.company_code or '').strip():
                raise ValidationError(_('Indique código ERP.'))
            if r.payload_argument or r.api_enabled:
                try:
                    api_contract.validate_mapping(r._service_names(), r.payload_argument)
                except ValueError as exc:
                    raise ValidationError(str(exc)) from None

    @api.model
    def _for_company(self, company):
        cfg = self.sudo().search([('company_id','=',company.id),('active','=',True),('api_ready','=',True)],limit=1)
        if not cfg:
            raise UserError(_('Configure los servicios POST para enviar al ERP. Puede generar guías en Odoo con el GET de localidades.'))
        return cfg

    def _api_record(self, endpoint):
        self.ensure_one()
        if not self.active:
            raise UserError(_('Integración API Administrator sin configurar.'))
        if endpoint not in api_contract.DEFAULT_NAMES:
            raise UserError(_('Servicio ERP no permitido.'))
        try:
            api_contract.validate_mapping(self._service_names(), self.payload_argument)
        except ValueError as exc:
            raise UserError(str(exc)) from None
        name = self._service_names()[endpoint]
        admin = self.env['api.administrator'].sudo().with_company(self.company_id)
        records = admin.search([('name','=',name),('type','=','post'),
            ('status','=','A'),('company_id','=',self.company_id.id)], limit=2)
        if len(records) != 1:
            raise UserError(_('Se requiere exactamente una API POST activa %s para la empresa.') % name)
        return admin, name

    def _post_method(self, admin):
        method=getattr(admin,'call_api',None)
        if not callable(method):
            raise UserError(_('El adaptador POST call_api no está disponible en API Administrator. Configure la integración definitiva; la preparación local permanece guardada.'))
        return method

    def _check_final_services(self, requires_serial=False, numbered=False):
        self.ensure_one()
        if not self.api_ready:
            raise UserError(_('Habilite los servicios POST para registrar el despacho en RADIS.'))
        endpoints=['facturas/detalle','guias/ultima','guias/reservar','despachos/confirmar','despachos/estado']
        if numbered:
            endpoints=['facturas/detalle','despachos/confirmar','despachos/estado']
        if requires_serial:
            endpoints.append('series/validar')
        for endpoint in endpoints:
            admin, name=self._api_record(endpoint)
            try:
                api_contract.call_kwargs(self._post_method(admin),self.company_id.id,self.payload_argument,{})
            except ValueError as exc:
                raise UserError(str(exc)) from None

    def _request(self, endpoint, payload=None):
        admin, name = self._api_record(endpoint)
        method=self._post_method(admin)
        try:
            kwargs = api_contract.call_kwargs(method, self.company_id.id,
                self.payload_argument, dict(payload or {}, empresa=self.company_code))
        except ValueError as exc:
            raise UserError(str(exc)) from None
        # Una única llamada. Nunca probar firmas alternativas después de un error:
        # el ERP podría haber registrado una operación definitiva.
        try:
            response = method(name, **kwargs)
        except Exception:
            raise UserError(_('API Administrator no confirmó la operación %s. Verifique el estado antes de repetir.') % name) from None
        try:
            return api_contract.unwrap(response)
        except ValueError as exc:
            raise UserError(str(exc)) from None

    def action_validate_services(self):
        require(self.env, ADM)
        self.ensure_one(); self.check_access('read')
        for endpoint in api_contract.DEFAULT_NAMES:
            if endpoint=='localidades' or endpoint in ('guias/ultima','guias/reservar'):
                continue  # GET catalogue is independent of definitive POST services.
            admin, name = self.sudo()._api_record(endpoint)
            try:
                api_contract.call_kwargs(self._post_method(admin), self.company_id.id, self.payload_argument, {})
            except ValueError as exc:
                raise UserError(str(exc)) from None
        return {'type':'ir.actions.client','tag':'display_notification','params':{'title':'API Administrator','message':'Servicios POST verificados para numeración en Odoo. Falta probar el envío real.','type':'success','sticky':False}}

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
