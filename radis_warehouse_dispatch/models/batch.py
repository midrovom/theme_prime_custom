import datetime
from psycopg2 import IntegrityError
from odoo import api, fields, models, _
from odoo.exceptions import UserError, AccessError
from .config import SUP, require
from .dispatch import validated
from . import logic


class Batch(models.Model):
    _name='radis.dispatch.batch'
    _description='Lote de despacho y guías'
    _order='id desc'
    name=fields.Char('Lote',required=True,index=True)
    company_id=fields.Many2one('res.company',required=True,ondelete='restrict',index=True)
    control_ids=fields.Many2many('radis.warehouse.control','radis_dispatch_batch_control_rel','batch_id','control_id',string='Bodegas')
    # Intersection of authorized users, not union. No partial leakage of multi-warehouse lots.
    allowed_user_ids=fields.Many2many('res.users','radis_dispatch_batch_user_rel','batch_id','user_id',compute='_compute_allowed',store=True)
    dispatch_ids=fields.One2many('radis.dispatch','batch_id',string='Despachos')
    carrier_id=fields.Many2one('radis.dispatch.carrier',string='Transporte R1.0 (histórico)',ondelete='restrict',readonly=True)
    tc_transport_id=fields.Many2one('tc.transport',string='Transporte compartido',ondelete='set null',check_company=True)
    driver_id=fields.Many2one('radis.dispatch.driver',string='Chofer R1.0 (histórico)',ondelete='restrict',readonly=True)
    tc_driver_id=fields.Many2one('tc.driver',string='Chofer compartido',ondelete='set null',check_company=True)
    vehicle_id=fields.Many2one('radis.dispatch.vehicle',string='Vehículo R1.0 (histórico)',ondelete='restrict',readonly=True)
    tc_vehicle_id=fields.Many2one('tc.vehicle',string='Vehículo compartido',ondelete='set null',check_company=True)
    carrier_label=fields.Char('Transporte',compute='_transport_labels')
    driver_label=fields.Char('Chofer',compute='_transport_labels')
    vehicle_label=fields.Char('Placa',compute='_transport_labels')
    locality_code=fields.Char('Localidad ERP',required=True)
    locality_name=fields.Char('Localidad',required=True)
    establishment=fields.Char('Establecimiento',required=True)
    emission_point=fields.Char('Punto emisión',required=True)
    last_sequence=fields.Char('Último secuencial ERP al generar')
    issue_date=fields.Date('Fecha emisión',required=True)
    start_date=fields.Date('Inicio traslado',required=True)
    end_date=fields.Date('Fin traslado',required=True)
    origin=fields.Char('Origen traslado',required=True)
    reason=fields.Char('Motivo',required=True)
    route=fields.Char('Ruta')
    frozen=fields.Json('Datos congelados',required=True)
    owner_id=fields.Many2one('res.users',string='Responsable',required=True,ondelete='restrict')
    total_count=fields.Integer('Despachos',compute='_counts')
    confirmed_count=fields.Integer('Confirmados',compute='_counts')
    error_count=fields.Integer('Errores',compute='_counts')
    state=fields.Selection([('local','Guías por enviar'),('processing','Procesando'),('partial','Confirmado parcialmente'),('attention','Requiere atención'),('done','Confirmado'),('cancelled','Cerrado sin confirmaciones')],compute='_counts',string='Estado')

    @api.depends('frozen')
    def _transport_labels(self):
        for b in self:
            data=b.frozen or {}
            b.carrier_label=(data.get('transportista') or {}).get('nombre')
            b.driver_label=(data.get('chofer') or {}).get('nombre')
            b.vehicle_label=(data.get('vehiculo') or {}).get('placa')

    @api.constrains('company_id','tc_transport_id','tc_driver_id','tc_vehicle_id')
    def _check_shared_company(self):
        for b in self:
            for r in (b.tc_transport_id,b.tc_driver_id,b.tc_vehicle_id):
                if r and r.company_id != b.company_id:
                    raise UserError(_('El maestro logístico pertenece a otra compañía.'))

    @api.depends('control_ids','control_ids.dispatch_user_ids')
    def _compute_allowed(self):
        for b in self:
            sets=[set(c.dispatch_user_ids.ids) for c in b.control_ids]
            b.allowed_user_ids=[fields.Command.set(sorted(set.intersection(*sets)) if sets else [])]

    @api.depends('dispatch_ids.state')
    def _counts(self):
        for b in self:
            states=b.dispatch_ids.mapped('state'); b.total_count=len(states)
            b.confirmed_count=states.count('confirmed'); b.error_count=states.count('uncertain')+states.count('rejected')+states.count('review')
            if states and all(s=='confirmed' for s in states): b.state='done'
            elif any(s in ('queued','validated','reserved') for s in states): b.state='processing'
            elif 'ready' in states and not b.error_count: b.state='local'
            elif b.confirmed_count: b.state='partial'
            elif states and all(s=='cancelled' for s in states): b.state='cancelled'
            else: b.state='attention'

    def _guard(self):
        self.ensure_one(); require(self.env,SUP); self.check_access('read')
        if self.company_id!=self.env.company or not self.control_ids:
            raise AccessError(_('Cambie a la empresa del lote.'))
        for c in self.control_ids: c._dispatch_check()

    def action_process(self):
        self._guard()
        # Actual ERP processing, bounded to one step per call; cron continues the rest.
        self.env['radis.dispatch.config']._for_company(self.company_id)
        d=self.dispatch_ids.filtered(lambda x:x.state in ('queued','validated','reserved','uncertain') and (not x.retry_at or x.retry_at<=fields.Datetime.now()))[:1]
        if d: d.sudo()._process_step()
        return True

    def action_retry(self):
        self._guard()
        for d in self.dispatch_ids.filtered(lambda x:x.state in ('uncertain','review')):
            d._lock()
            if d.state in ('uncertain','review'):
                d.sudo().write({'retry_at':False, 'state':'queued' if d.state=='review' else 'uncertain'})
                d._event('Supervisor solicitó verificación/reintento')
        return True

    def _printable(self):
        self._guard()
        docs=self.dispatch_ids.filtered(lambda d:d.state=='confirmed').sorted('guide_number')
        docs._assert_printable()
        return docs

    def action_pdf(self):
        return self.env.ref('radis_warehouse_dispatch.action_guide').report_action(self._printable())

    def action_zip(self):
        self._printable()
        return {'type':'ir.actions.act_url','url':'/radis/dispatch/batch/%s/zip'%self.id,'target':'self'}

    def action_manifest(self):
        self._printable()
        return self.env.ref('radis_warehouse_dispatch.action_manifest').report_action(self)


class DispatchProcessing(models.Model):
    _inherit='radis.dispatch'

    def _reserve(self):
        self.ensure_one()
        if self.numbered_in_odoo:
            raise UserError(_('Esta guía ya fue numerada en Odoo. No se puede reservar otro número.'))
        batch=self.batch_id; snapshot=batch.frozen['localidad']
        result=self._cfg()._request('guias/reservar',{'localidad':snapshot['codigo'],'idempotencia':self.uid,'cantidad':1,'fecha_emision':fields.Date.to_string(batch.issue_date),
            'establecimiento':snapshot['establecimiento'],'punto_emision':snapshot['punto_emision'],'ambiente':snapshot['ambiente'],'ruc':snapshot['ruc']})
        if result.get('idempotencia')!=self.uid or result.get('localidad')!=snapshot['codigo'] or any(result.get(k)!=snapshot[k] for k in ('establecimiento','punto_emision','ambiente','ruc')):
            raise UserError(_('Respuesta de reserva ERP no coincide con la solicitud.'))
        seq=validated(logic.digits,result.get('secuencial'),9,'secuencial')
        reservation=validated(logic.text,result.get('reserva'),'reserva',160)
        code=logic.numeric_code(self.uid)
        key=validated(logic.access_key,batch.issue_date,snapshot['ruc'],snapshot['ambiente'],snapshot['establecimiento'],snapshot['punto_emision'],seq,code)
        guide=snapshot['establecimiento']+'-'+snapshot['punto_emision']+'-'+seq
        payload=dict(self.payload)
        payload['guia_remision']=dict(payload['guia_remision'],secuencial=seq,numero=guide,clave_acceso=key,codigo_numerico=code,tipo_emision='1',reserva=reservation)
        print_data = self.sudo()._guide_print_snapshot(payload)
        self.write({'guide_number':guide,'access_key':key,'guide_print_data':print_data,'reservation':reservation,'payload':payload,'state':'reserved','last_error':False,'retry_at':False})
        self._event('Secuencial reservado en ERP: '+guide)

    def _accept_result(self,response):
        self.ensure_one()
        if response.get('idempotencia')!=self.uid:
            raise UserError(_('Respuesta de despacho sin identidad de integración coincidente.'))
        state=response.get('estado')
        if state=='confirmed':
            if self.numbered_in_odoo:
                self._check_frozen_number()
                if (response.get('numero',self.guide_number)!=self.guide_number or
                    response.get('numero_guia',self.guide_number)!=self.guide_number or
                    response.get('secuencial',self.guide_number[-9:])!=self.guide_number[-9:]):
                    raise UserError(_('RADIS devolvió un número diferente. Se conserva la guía de Odoo.'))
            if response.get('clave_acceso')!=self.access_key or not self.access_key:
                raise UserError(_('Clave de acceso no coincide en la confirmación ERP.'))
            erp_id=validated(logic.text,response.get('despacho_erp'),'despacho_erp',160)
            external=response.get('guia_id_externo')
            if external is not None and not self.local_source:
                external=validated(logic.text,external,'guia_id_externo',160)
            if self.local_source and (not isinstance(external,str) or not external.strip() or len(external.strip())>160):
                external=False
            elif self.local_source:
                external=external.strip()
            self.write({'state':'confirmed','erp_dispatch_id':erp_id,'erp_guide_external_id':external or False,'confirmed_at':fields.Datetime.now(),
                        'electronic_state':'pending','erp_result':response,'last_error':False,'retry_at':False})
            self.line_ids.serial_ids.write({'active_hold':False})
            self._event('Despacho registrado por ERP: '+erp_id)
            return True
        if state=='rejected' and response.get('definitivo') is True and response.get('sin_registro') is True and (self.numbered_in_odoo or response.get('reserva_retirada') is True):
            self.write({'state':'rejected','erp_result':response,'last_error':str(response.get('mensaje') or 'Rechazo definitivo ERP')[:1000],'retry_at':False})
            self._event('ERP confirmó rechazo definitivo sin registro')
            return True
        if state=='not_found':
            return False
        raise UserError(_('ERP aún no devuelve un resultado definitivo.'))

    def _process_step(self):
        self.ensure_one(); self._lock()
        if self.state not in ('queued','validated','reserved','uncertain'): return
        self.write({'attempts':self.attempts+1})
        # Persist preflight separately: if this stage fails, no reservation API
        # has ever been called, so it is safe to release or retry the preparation.
        if self.state=='queued':
            try:
                with self.env.cr.savepoint():
                    self._cfg()._check_final_services(any(l.requires_serial and l.picked for l in self.line_ids), numbered=self.numbered_in_odoo)
                    if self.numbered_in_odoo:
                        self._check_frozen_number()
                    detail=self._refresh(complete=True,verify_serials=True,live=True)
                    if (not self.invoice_key or detail['numero_factura']!=self.invoice_number or
                        detail['cliente']['identificacion']!=self.customer_id_number or
                        detail['cliente']['direccion']!=self.destination or
                        detail['clave_factura']!=self.invoice_key):
                        raise UserError(_('Factura cambió sustento/destino o falta su clave de acceso.'))
                    if self.local_source:
                        self._check_local_detail(detail)
                        self._prepare_local_identity()
                        self._prepare_local_transport()
                    if not self.numbered_in_odoo and self.batch_id.start_date < fields.Date.context_today(self.with_context(tz='America/Guayaquil')):
                        raise UserError(_('Fecha de inicio vencida; genere un nuevo lote.'))
                    self.write({'state':'validated','last_error':False,'retry_at':False})
                    self._event('Saldo verificado antes de confirmar la guía')
            except UserError as e:
                self.invalidate_recordset()
                self.write({'state':'review','last_error':str(e)[:1500],'retry_at':False})
                self._event('Revisión requerida antes de confirmar')
            return
        try:
            with self.env.cr.savepoint():
                if not self.reservation and not self.numbered_in_odoo:
                    # Idempotent reservation. Freeze key in DB before first confirm call.
                    self._reserve()
                else:
                    if self.numbered_in_odoo:
                        self._check_frozen_number()
                    if self.state=='uncertain':
                        status=self._cfg()._request('despachos/estado',{'idempotencia':self.uid})
                        if self._accept_result(status): return
                    result=self._cfg()._request('despachos/confirmar',self.payload)
                    if not self._accept_result(result):
                        raise UserError(_('El ERP no confirmó el registro.'))
        except (UserError,IntegrityError) as e:
            self.invalidate_recordset()
            message=str(e)[:1500] if isinstance(e,UserError) else 'Conflicto de integridad local. Verifique reserva/clave con ERP.'
            self.write({'state':'uncertain','last_error':message,
                        'retry_at':fields.Datetime.now()+datetime.timedelta(minutes=min(30,2**min(self.attempts,5)))})
            self._event('Integración pendiente de verificación; no se libera la factura')

    @api.model
    def _cron_process(self):
        # One job step per cron transaction. The ERP must provide durable idempotency.
        # SKIP LOCKED allows cron and a manual supervisor to coexist.
        self.env.cr.execute("""SELECT id FROM radis_dispatch WHERE EXISTS (SELECT 1 FROM radis_dispatch_config c WHERE c.company_id=radis_dispatch.company_id AND c.active AND c.api_ready AND c.company_code=radis_dispatch.company_code) AND state IN ('queued','validated','reserved','uncertain')
            AND (retry_at IS NULL OR retry_at <= (now() AT TIME ZONE 'UTC'))
            ORDER BY CASE WHEN state='uncertain' THEN 1 ELSE 0 END, id
            LIMIT 1 FOR UPDATE SKIP LOCKED""")
        row=self.env.cr.fetchone()
        if row:
            d=self.sudo().browse(row[0]); d.with_company(d.company_id)._process_step()
        self.env.cr.execute("""SELECT count(*) FROM radis_dispatch d WHERE EXISTS (SELECT 1 FROM radis_dispatch_config c WHERE c.company_id=d.company_id AND c.active AND c.api_ready AND c.company_code=d.company_code) AND d.state IN ('queued','validated','reserved','uncertain') AND (d.retry_at IS NULL OR d.retry_at <= (now() AT TIME ZONE 'UTC'))""")
        remaining=self.env.cr.fetchone()[0]
        self.env['ir.cron']._notify_progress(done=1 if row else 0,remaining=remaining)

    def action_close_rejected(self):
        self._guard(supervisor=True); self._lock()
        guarantees = ('definitivo','sin_registro') if self.numbered_in_odoo else ('definitivo','sin_registro','reserva_retirada')
        if self.state!='rejected' or not all(self.sudo().erp_result.get(k) is True for k in guarantees):
            raise UserError(_('No existe garantía ERP de rechazo sin registro.'))
        self.sudo().write({'state':'cancelled'})
        self.line_ids.serial_ids.sudo().write({'active_hold':False})
        self._event('Supervisor cerró rechazo definitivo; puede iniciar una nueva preparación')
        return True

    def action_close_review(self):
        self._guard(supervisor=True); self._lock()
        if self.state!='review' or self.reservation or self.access_key:
            raise UserError(_('Solo puede liberar una revisión previa a la reserva.'))
        self.sudo().write({'state':'cancelled'})
        self.line_ids.serial_ids.sudo().write({'active_hold':False})
        self._event('Supervisor liberó factura sin reserva ni registro ERP')
        return True
