from datetime import datetime
from zoneinfo import ZoneInfo
from psycopg2 import IntegrityError
from odoo import api, fields, models, _
from odoo.exceptions import UserError, AccessError, MissingError
from ..models.config import OP, SUP, require
from ..models.dispatch import ACTIVE, validated
from ..models import logic, guide_numbers


def open_wizard(record):
    # Direct OWL/ORM calls bypass the web call_button action normalizer.
    # Odoo's action service requires an explicit views array in that case.
    return {'type': 'ir.actions.act_window', 'name': record._description,
            'res_model': record._name, 'res_id': record.id,
            'view_mode': 'form', 'views': [[False, 'form']], 'target': 'new'}


class PendingWizard(models.TransientModel):
    _name='radis.dispatch.pending.wizard'
    _description='Consultar facturas pendientes ERP'
    control_id=fields.Many2one('radis.warehouse.control',string='Bodega',required=True)
    available_control_ids=fields.Many2many('radis.warehouse.control',compute='_available_controls')

    def _available_controls(self):
        for w in self:
            w.available_control_ids=self.env['radis.warehouse.control'].search([('company_id','=',self.env.company.id),('dispatch_user_ids','in',[self.env.uid])])
    company_id=fields.Many2one('res.company',default=lambda s:s.env.company,readonly=True)
    search_text=fields.Char('Factura / cliente')
    date_from=fields.Date('Desde')
    date_to=fields.Date('Hasta')
    page=fields.Integer(default=1,readonly=True)
    has_more=fields.Boolean(readonly=True)
    row_ids=fields.One2many('radis.dispatch.pending.row','wizard_id')

    last_sync=fields.Datetime('Última carga completa',readonly=True)
    sync_error=fields.Text('Último error automático',readonly=True)

    def action_sync_pending(self):
        self.ensure_one(); require(self.env,SUP); self.check_access('read'); self.control_id._dispatch_check()
        cfg=self.env['radis.dispatch.config']._pending_config(self.env.company)
        cfg._sync_pending()
        return self._fetch(1)

    def _fetch(self,page):
        self.ensure_one(); require(self.env,SUP); self.check_access('read'); self.control_id._dispatch_check()
        if self.date_from and self.date_to and self.date_from>self.date_to: raise UserError(_('Rango de fechas inválido.'))
        cfg=self.env['radis.dispatch.config']._pending_config(self.env.company)
        if not cfg.pending_last_sync: raise UserError(_('Ejecute Sincronizar ERP para obtener la primera carga.'))
        domain=[('company_id','=',self.env.company.id),('company_code','=',cfg.company_code),('control_id','=',self.control_id.id)]
        if self.date_from: domain.append(('document_date','>=',self.date_from))
        if self.date_to: domain.append(('document_date','<=',self.date_to))
        if self.search_text: domain+=['|',('document_number','ilike',self.search_text),('customer','ilike',self.search_text)]
        rows=self.env['radis.dispatch.pending.document'].search(domain,offset=(page-1)*100,limit=101)
        existing=self.env['radis.dispatch'].search([('company_id','=',self.env.company.id),('control_id','=',self.control_id.id),('state','in',ACTIVE)])
        by_doc={d.document_id:d for d in existing}
        plans={o.document_id:o for o in self.env['radis.pick.order'].search([('company_id','=',self.env.company.id),('control_id','=',self.control_id.id),('state','in',['draft','active'])])}
        vals=[]
        for r in rows[:100]:
            d=by_doc.get(r.document_id); plan=plans.get(r.document_id)
            vals.append(fields.Command.create(dict(document_id=r.document_id,document_ref=r.id,invoice_number=r.document_number,customer=r.customer,pending=r.pending,
                status=('Sin publicar' if plan.state=='draft' else 'Planificado por sectores') if plan else dict(d._fields['state'].selection).get(d.state) if d else 'Disponible',owner=(plan.planned_by.display_name or '') if plan else d.owner_id.display_name if d else '')))
        self.write({'row_ids':[fields.Command.clear()]+vals,'page':page,'has_more':len(rows)>100,'last_sync':cfg.pending_last_sync,'sync_error':cfg.pending_last_error})
        return open_wizard(self)

    def action_search(self): return self._fetch(1)
    def action_next(self): return self._fetch(self.page+1 if self.has_more else self.page)
    def action_previous(self): return self._fetch(max(1,self.page-1))


class PendingRow(models.TransientModel):
    _name='radis.dispatch.pending.row'
    _description='Resultado de facturas ERP'
    wizard_id=fields.Many2one('radis.dispatch.pending.wizard',required=True,ondelete='cascade')
    document_id=fields.Char(readonly=True)
    document_ref=fields.Many2one('radis.dispatch.pending.document',readonly=True,ondelete='set null')

    def action_detail(self):
        self.ensure_one(); require(self.env,SUP); self.check_access('read'); self.wizard_id.control_id._dispatch_check()
        rec=self.document_ref
        if not rec: raise UserError(_('Documento ya no disponible. Actualice el listado.'))
        rec.check_access('read')
        if rec.control_id!=self.wizard_id.control_id or rec.document_id!=self.document_id: raise AccessError(_('Documento fuera del alcance.'))
        return {'type':'ir.actions.act_window','res_model':rec._name,'res_id':rec.id,'view_mode':'form','target':'new'}

    invoice_number=fields.Char('Factura',readonly=True)
    customer=fields.Char('Cliente',readonly=True)
    pending=fields.Float('Pendiente (referencial ERP)',digits=(18,6),readonly=True)
    status=fields.Char('Situación',readonly=True)
    owner=fields.Char('Responsable',readonly=True)

    def action_prepare(self):
        self.ensure_one(); self.check_access('read'); self.wizard_id.check_access('read')
        d=self.env['radis.dispatch']._start(self.wizard_id.control_id,self.document_id)
        return d.action_form()


class PickWizard(models.TransientModel):
    _name='radis.dispatch.pick.wizard'
    _description='Recoger cantidades o escanear series'
    line_id=fields.Many2one('radis.dispatch.line',required=True,readonly=True)
    sku=fields.Char(related='line_id.sku',compute_sudo=False)
    description=fields.Char(related='line_id.description',compute_sudo=False)
    pending=fields.Float(related='line_id.pending',compute_sudo=False)
    picked=fields.Float(related='line_id.picked',compute_sudo=False)
    requires_serial=fields.Boolean(related='line_id.requires_serial',compute_sudo=False)
    serial_ids=fields.One2many(related='line_id.serial_ids',compute_sudo=False)
    location_ids=fields.Many2many(related='line_id.location_ids',compute_sudo=False)
    location_paths=fields.Text(related='line_id.location_paths',compute_sudo=False)
    quantity=fields.Float('Cantidad total recogida',digits=(18,6))
    unit=fields.Selection(related='line_id.unit',compute_sudo=False)
    serial=fields.Char('Serie / IMEI')
    remove_serial_id=fields.Many2one('radis.dispatch.serial',string='Serie a retirar')
    location_id=fields.Many2one('radis.warehouse.node',string='Ubicación recogida (opcional)')

    def _open(self): return open_wizard(self)

    def _line(self):
        self.ensure_one(); self.check_access('read'); l=self.line_id; l.check_access('read')
        d=l.dispatch_id; d._guard(owner=True); d._lock()
        if d.state!='preparing': raise UserError(_('Despacho no editable.'))
        return l,d

    def _validate_location(self,l):
        if self.location_id and self.location_id not in l.location_ids:
            raise UserError(_('Ubicación no asignada al SKU en este galpón.'))

    def action_save_qty(self):
        l,d=self._line()
        if l.requires_serial: raise UserError(_('Este producto requiere escaneo de series.'))
        n=validated(logic.quantity,self.quantity,l.unit or 'unidad')
        l.sudo().write({'picked':n}); info=d._refresh(validate=False)
        validated(logic.validate_picks,[p for p in d._picks() if p['linea_id']==l.line_key],info['productos'])
        d._event('Cantidad %s: %s' %(l.sku,n))
        return {'type':'ir.actions.act_window_close'}

    def action_scan(self):
        l,d=self._line()
        if not l.requires_serial: raise UserError(_('Este producto no requiere serie.'))
        serial=validated(logic.text,self.serial,'serie',160)
        self._validate_location(l)
        # Local scan; ERP availability is verified when generating the guide.
        try:
            with self.env.cr.savepoint():
                self.env['radis.dispatch.serial'].sudo().create({'line_id':l.id,'serial':serial,'actor_id':self.env.uid,
                    'location_id':self.location_id.id or False,'location_path':self.location_id.full_code or False})
                l.sudo().write({'picked':self.env['radis.dispatch.serial'].sudo().search_count([('line_id','=',l.id)])})
                info=d._refresh(validate=False)
                validated(logic.validate_picks,[p for p in d._picks() if p['linea_id']==l.line_key],info['productos'])
        except IntegrityError:
            raise UserError(_('La serie ya se encuentra en otra preparación activa o en esta línea.')) from None
        d._event('Serie recogida: '+l.sku+' / '+serial)
        self.write({'serial':False})
        return self._open()

    def action_remove(self):
        l,d=self._line(); s=self.remove_serial_id
        if not s or s not in l.serial_ids: raise UserError(_('Seleccione una serie de esta línea.'))
        value=s.serial; s.sudo().unlink(); l.sudo().write({'picked':self.env['radis.dispatch.serial'].sudo().search_count([('line_id','=',l.id)])})
        # Always allow correcting/reducing local picks, even when API is down or remaining picks exceed new saldo.
        d._event('Serie retirada: '+l.sku+' / '+value)
        self.write({'remove_serial_id':False})
        return self._open()


class BatchWizard(models.TransientModel):
    _name='radis.dispatch.batch.wizard'
    _description='Crear lote de guías'
    company_id=fields.Many2one('res.company',default=lambda s:s.env.company,readonly=True)
    dispatch_ids=fields.Many2many('radis.dispatch',string='Despachos por confirmar')
    tc_transport_id=fields.Many2one('tc.transport',string='Transporte')
    tc_driver_id=fields.Many2one('tc.driver',string='Chofer')
    tc_vehicle_id=fields.Many2one('tc.vehicle',string='Vehículo')
    locality_ids=fields.One2many('radis.dispatch.locality.row','wizard_id',readonly=True)
    locality_id=fields.Many2one('radis.dispatch.locality.row',string='Localidad de emisión',domain="[('wizard_id','=',id)]")
    erp_locality_id=fields.Many2one('radis.dispatch.locality',string='Localidad de emisión')
    locality_catalog_ready=fields.Boolean(compute='_compute_locality_catalog')
    locality_catalog_registry=fields.Char(compute='_compute_locality_catalog')
    locality_catalog_status=fields.Char('Catálogo de localidades',compute='_compute_locality_catalog')
    locality_code_input=fields.Char('Código localidad ERP (manual)', help='Opcional: ingrese el código real si no ha consultado las localidades. Se valida con el ERP al generar el lote.')
    last_sequence=fields.Char('Última guía consultada',readonly=True)
    result_summary=fields.Char('Resultado',readonly=True)
    result_failures=fields.Text('Sin generar',readonly=True)
    result_existing=fields.Text('Con guía previa',readonly=True)
    result_batch_id=fields.Many2one('radis.dispatch.batch',readonly=True,ondelete='set null')
    retry_ids=fields.Many2many('radis.dispatch','radis_dispatch_guide_retry_rel',
                              'wizard_id','dispatch_id',string='Salidas por reintentar',readonly=True)
    number_preview=fields.Char('Próxima guía estimada',compute='_compute_number_preview')
    start_date=fields.Date('Inicio traslado',default=lambda s:datetime.now(ZoneInfo('America/Guayaquil')).date(),required=True)
    end_date=fields.Date('Fin traslado',default=lambda s:datetime.now(ZoneInfo('America/Guayaquil')).date(),required=True)
    origin=fields.Char('Dirección origen')
    reason=fields.Char('Motivo',default='Venta de mercadería',required=True)
    route=fields.Char('Ruta')

    @api.model
    def default_get(self,fields_list):
        res=super().default_get(fields_list)
        if 'dispatch_ids' in fields_list and self.env.context.get('active_model')=='radis.dispatch':
            require(self.env,SUP)
            docs=self.env['radis.dispatch'].browse(self.env.context.get('active_ids',[])).exists(); docs.check_access('read')
            if any(d.company_id!=self.env.company for d in docs):
                raise AccessError(_('Seleccione únicamente salidas de la empresa activa.'))
            # Keep every selected document visible, including stale and already numbered rows.
            res['dispatch_ids']=[fields.Command.set(docs.ids)]
        return res

    def _catalog_config(self):
        self.ensure_one()
        if self.company_id!=self.env.company:
            return self.env['radis.dispatch.config'].browse()
        return self.env['radis.dispatch.config'].sudo().search([('company_id','=',self.company_id.id),('active','=',True)],limit=1)

    @api.depends('company_id','company_id.company_registry')
    def _compute_locality_catalog(self):
        for wizard in self:
            registry=(wizard.company_id.company_registry or '').strip()
            cfg=wizard._catalog_config()
            ready=bool(cfg and cfg.locality_last_sync and registry and cfg.locality_sync_registry==registry)
            wizard.locality_catalog_registry=registry
            wizard.locality_catalog_ready=ready
            if ready:
                wizard.locality_catalog_status=_('%s localidades activas · catálogo sincronizado') % cfg.locality_saved_count
                if cfg.locality_warning_count:
                    wizard.locality_catalog_status+=_(' · %s con observaciones') % cfg.locality_warning_count
            else:
                wizard.locality_catalog_status=_('Sin catálogo sincronizado: consulte localidades ERP.')

    def _remap_saved_catalog(self):
        self.ensure_one()
        if self.company_id!=self.env.company:
            return
        code=(self.locality_code_input or '').strip()
        if not code:
            return
        local=self.env['radis.dispatch.locality']._active_catalog(self.company_id,code)
        if len(local)==1:
            vals={'erp_locality_id':local.id,'locality_id':False,'locality_code_input':False}
            if local.establishment and local.emission_point and local.last_sequence:
                vals['last_sequence']='-'.join((local.establishment,local.emission_point,local.last_sequence))
            if not self.origin and local.origin:
                vals['origin']=local.origin
            self.write(vals)

    @api.model_create_multi
    def create(self,vals_list):
        records=super().create(vals_list)
        for wizard in records:
            if not wizard.erp_locality_id:
                wizard._remap_saved_catalog()
        return records

    def action_localities(self):
        self.ensure_one(); require(self.env,SUP); self.check_access('read')
        if self.company_id!=self.env.company:
            raise AccessError(_('Seleccione la compañía activa.'))
        cfg=self.env['radis.dispatch.config']._locality_config(self.env.company)
        previous = self.erp_locality_id.origin
        cfg._sync_localities()
        # Preserve an existing valid selection; remap legacy saved codes.
        current=self.erp_locality_id
        if current and (not current.active or current.company_id!=self.company_id or current.company_code!=(self.company_id.company_registry or '').strip()):
            self.write({'erp_locality_id':False,'locality_code_input':current.code})
        elif not current and self.locality_id:
            self.write({'locality_code_input':self.locality_id.code,'locality_id':False})
        if not self.erp_locality_id:
            self._remap_saved_catalog()
        local=self.erp_locality_id
        last='-'.join((local.establishment,local.emission_point,local.last_sequence)) if local and local.establishment and local.emission_point and local.last_sequence else False
        updates={'last_sequence':last}
        if local and (not self.origin or previous==self.origin):
            updates['origin']=local.origin or False
        self.write(updates)
        self.invalidate_recordset(['locality_catalog_ready','locality_catalog_registry','locality_catalog_status','number_preview'])
        return open_wizard(self)

    @api.onchange('erp_locality_id')
    def _onchange_erp_locality(self):
        if self.erp_locality_id:
            self.locality_id=False
            self.locality_code_input=False
            self.origin=self.erp_locality_id.origin or False
        self.last_sequence=False
        local=self.erp_locality_id
        if local and local.establishment and local.emission_point and local.last_sequence:
            self.last_sequence='-'.join((local.establishment,local.emission_point,local.last_sequence))

    @api.onchange('locality_id')
    def _onchange_loc(self):
        if self.locality_id:
            self.erp_locality_id=False
            self.origin=self.locality_id.origin
            self.locality_code_input=False
        self.last_sequence=False

    def _selected_locality_code(self):
        self.ensure_one()
        if self.company_id!=self.env.company:
            raise AccessError(_('Localidad fuera de la empresa activa.'))
        if self.locality_id and self.locality_id.wizard_id!=self:
            raise UserError(_('Localidad fuera de este lote.'))
        manual=(self.locality_code_input or '').strip()
        legacy=self.locality_id.code
        local=self.erp_locality_id
        if local:
            local.check_access('read')
            registry=(self.company_id.company_registry or '').strip()
            if not local.active or local.company_id!=self.company_id or local.company_code!=registry:
                raise UserError(_('Seleccione una localidad vigente de la empresa activa.'))
        values={v for v in (manual,legacy,local.code) if v}
        if len(values)>1:
            raise UserError(_('Seleccione una sola localidad de emisión.'))
        code=next(iter(values),False)
        code=validated(logic.text,code,'código de localidad ERP',80)
        cfg=self._catalog_config()
        ready=bool(cfg and cfg.locality_last_sync and cfg.locality_sync_registry==(self.company_id.company_registry or '').strip())
        if ready and not self.env['radis.dispatch.locality']._active_catalog(self.company_id,code):
            raise UserError(_('La localidad ya no está activa en el catálogo ERP. Seleccione otra localidad vigente.'))
        return code

    def _locality_data(self, local):
        self.ensure_one()
        if not local.last_sequence:
            raise UserError(_('La localidad %s debe devolver ultimo_secuencial en getlocalidades. '
                              'Si la serie es nueva, envíe 0 de forma explícita. %s') %
                            (local.code, local.metadata_warning or ''))
        company=self.company_id
        if not (local.establishment and local.emission_point and local.environment):
            raise UserError(_('Falta establecimiento, punto de emisión o ambiente en la localidad %s.') % local.code)
        data = dict(empresa=local.company_code, codigo=local.code, nombre=local.locality_name,
                    ruc=validated(guide_numbers.issuer, company.vat), razon_social=company.name,
                    establecimiento=local.establishment, punto_emision=local.emission_point,
                    ambiente=local.environment, direccion=local.origin or self.origin,
                    ultimo_secuencial=local.last_sequence)
        return validated(logic.locality, data, (company.company_registry or '').strip(), local.code)

    def _fresh_locality(self, cfg, code):
        """Get one complete current snapshot per generation, even after a preview."""
        self.ensure_one()
        if cfg.company_id != self.env.company or self.company_id != self.env.company:
            raise AccessError(_('La localidad no pertenece a la empresa activa.'))
        old = self.erp_locality_id
        before = (old.establishment, old.emission_point, old.environment) if old else ()
        old_origin = old.origin if old else False
        cfg._sync_localities()
        model = self.env['radis.dispatch.locality']
        local = model._active_catalog(self.company_id,code)
        if len(local)!=1:
            raise UserError(_('RADIS no devolvió la localidad %s activa. Actualice las localidades.') % code)
        if before and any(a and a!=b for a,b in zip(before,
                (local.establishment,local.emission_point,local.environment))):
            raise UserError(_('La serie o el ambiente de %s cambió en RADIS. Actualice las localidades y vuelva a seleccionar.') % code)
        if old_origin and old_origin == self.origin and old_origin != local.origin:
            raise UserError(_('Cambió la dirección de origen en RADIS. Actualice las localidades y revise el origen.'))
        loc = self._locality_data(local)
        peers = model.search([('company_id','=',self.company_id.id), ('company_code','=',local.company_code),
            ('active','=',True), ('establishment','=',local.establishment), ('emission_point','=',local.emission_point),
            ('environment','=',local.environment)])
        if any(row.last_sequence and row.last_sequence!=local.last_sequence for row in peers):
            raise UserError(_('RADIS informó distintos últimos números para la misma serie. Revise las localidades.'))
        self.write({'erp_locality_id':local.id, 'locality_id':False, 'locality_code_input':False,
                    'last_sequence':guide_numbers.formatted(loc, int(local.last_sequence)),
                    'origin':self.origin or loc['direccion']})
        self.invalidate_recordset(['locality_catalog_ready','locality_catalog_registry',
                                  'locality_catalog_status','number_preview'])
        return loc

    @api.depends('erp_locality_id', 'erp_locality_id.last_sequence', 'erp_locality_id.establishment',
                 'erp_locality_id.emission_point', 'erp_locality_id.environment', 'company_id',
                 'dispatch_ids', 'dispatch_ids.state', 'dispatch_ids.guide_number', 'origin')
    def _compute_number_preview(self):
        for w in self:
            w.number_preview = False
            local = w.erp_locality_id
            if (not local or w.company_id != self.env.company or not local.active or
                    local.company_id != w.company_id or local.company_code != (w.company_id.company_registry or '').strip()):
                continue
            try:
                loc = w._locality_data(local)
                last = guide_numbers.floor_from_get(loc, self.env['radis.dispatch']._guide_floor(loc))
                count = sum(d.state=='ready' and not d.guide_number for d in w.dispatch_ids)
                if w.dispatch_ids and not count:
                    continue
                first = guide_numbers.formatted(loc, last+1)
                end = guide_numbers.formatted(loc, last+max(1,count))
                w.number_preview = first if first == end else _('%s a %s') % (first,end)
            except (UserError,ValueError) as exc:
                w.number_preview = str(exc)

    def action_last(self):
        self.ensure_one()
        require(self.env, SUP)
        self.check_access('read')
        code = self._selected_locality_code()
        cfg = self.env['radis.dispatch.config']._locality_config(self.env.company)
        self._fresh_locality(cfg, code)
        return open_wizard(self)

    def _generate_batch(self, docs, code):
        """The caller has checked access, taken the company mutex and locked the outputs."""
        cfg = self.env['radis.dispatch.config']._locality_config(self.env.company)
        candidates, existing, failures = [], [], {}
        for d in docs:
            if d.guide_number and d.state not in ('cancelled','rejected'):
                existing.append(d)
                continue
            if d.state != 'ready':
                failures[d.id] = _('La salida ya no está por confirmar. Revise su estado actual.')
                continue
            try:
                # _refresh updates cached balances. Roll them back if validation fails.
                with self.env.cr.savepoint():
                    self._check_subdispatch_queue(d)
                    d._check_before_numbering(cfg)
            except (AccessError, MissingError):
                raise
            except UserError as exc:
                failures[d.id] = str(exc)
            else:
                candidates.append(d)

        if not candidates:
            return self._guide_result(docs, None, 0, failures, existing)

        # A shared error must not be mistaken for a document rejection.
        transport = {'nombre':validated(logic.text,self.tc_transport_id.name,'transportista'),
                     'identificacion':validated(logic.text,self.tc_transport_id.ruc,'RUC del transportista')}
        driver = {'nombre':validated(logic.text,self.tc_driver_id.name,'chofer'),
                  'identificacion':validated(logic.text,self.tc_driver_id.identification,'identificación del chofer')}
        plate = validated(logic.text,self.tc_vehicle_id.plate,'placa')
        loc = self._fresh_locality(cfg, code)
        issue = datetime.now(ZoneInfo('America/Guayaquil')).date()
        if issue != self.start_date:
            raise UserError(_('La fecha cambió. Revise la fecha de traslado antes de generar la guía.'))
        frozen = {'localidad':loc,'transportista':transport,'chofer':driver,'vehiculo':{'placa':plate},
                  'direccion_origen':self.origin.strip(),'fecha_inicio':fields.Date.to_string(self.start_date),
                  'fecha_fin':fields.Date.to_string(self.end_date),'motivo':self.reason.strip(),
                  'ruta':self.route or '','fecha_emision':fields.Date.to_string(issue)}
        floor = docs._starting_guide_floor(loc)
        batch = None
        issued = {}
        controls = set()
        for d in candidates:
            key = (d.company_id.id, d.control_id.id, d.document_id)
            if key in issued:
                failures[d.id] = _('Ya se generó la guía %s para otra salida del mismo documento y bodega. '
                                   'Procese esta salida por separado.') % issued[key]
                continue
            document_step = False
            try:
                # Counter, transport and guide belong to the SAME savepoint.
                # A failed write leaves the number free for the next eligible output.
                with self.env.cr.savepoint():
                    n = docs._allocate_guide_numbers(loc, 1, floor=floor)[0]
                    current = batch or self._new_guide_batch(d, loc, frozen, issue)
                    document_step = True
                    self._save_transport(d, code)
                    d._number_guide(current, frozen, n)
            except (AccessError, MissingError):
                raise
            except UserError as exc:
                if not document_step:
                    raise  # Shared series, counter and batch errors are fatal.
                failures[d.id] = str(exc)
            else:
                batch = current
                issued[key] = d.guide_number
                controls.add(d.control_id.id)
        if batch and len(controls)>1:
            batch.write({'control_ids':[fields.Command.set(sorted(controls))]})
        if failures or existing:
            return self._guide_result(docs, batch, len(issued), failures, existing)
        return self._generated_window(docs)

    def _new_guide_batch(self, d, loc, frozen, issue):
        return self.env['radis.dispatch.batch'].sudo().create({
            'name':self.env['ir.sequence'].sudo().next_by_code('radis.dispatch.batch'),
            'company_id':self.env.company.id,'control_ids':[fields.Command.set([d.control_id.id])],
            'tc_transport_id':self.tc_transport_id.id, 'tc_driver_id':self.tc_driver_id.id,
            'tc_vehicle_id':self.tc_vehicle_id.id, 'locality_code':loc['codigo'],'locality_name':loc['nombre'],
            'establishment':loc['establecimiento'],'emission_point':loc['punto_emision'],
            'last_sequence':loc['ultimo_secuencial'], 'issue_date':issue,'start_date':self.start_date,
            'end_date':self.end_date,'origin':self.origin.strip(),'reason':self.reason.strip(),
            'route':self.route,'frozen':frozen,'owner_id':self.env.uid})

    def _guide_result(self, docs, batch, count, failures, existing):
        """Keep one readable report in the wizard and a trace on each failed output."""
        def label(d):
            return '%s · %s · %s · %s' % (d.invoice_number, d.customer_name, d.control_id.code, d.name)

        details, retry = [], []
        for d in docs:
            if d.id not in failures:
                continue
            reason = failures[d.id]
            details.append('%s\n%s' % (label(d), reason))
            if d.state=='ready' and not (d.guide_number or d.batch_id or d.reservation or d.access_key):
                retry.append(d.id)
                message = _('Guía sin generar. %s') % reason
                if d.last_error != message:
                    d.sudo().write({'last_error':message})
                    d._event(message)
        summary = _('Seleccionadas %s · Generadas %s · Sin generar %s · Con guía previa %s') % (
            len(docs), count, len(failures), len(existing))
        self.write({'result_summary':summary, 'result_failures':'\n\n'.join(details) or False,
                    'result_existing':'\n'.join('%s · %s' % (label(d),d.guide_number) for d in existing) or False,
                    'result_batch_id':batch.id if batch else False,
                    'retry_ids':[fields.Command.set(retry)]})
        view = self.env.ref('radis_warehouse_dispatch.view_batch_guide_result')
        return dict(open_wizard(self), name=_('Resultado de la generación'), views=[[view.id,'form']])

    def action_view_generated(self):
        self.ensure_one()
        require(self.env,SUP)
        self.check_access('read')
        batch = self.result_batch_id.exists()
        if not batch:
            raise UserError(_('No hay guías nuevas para consultar.'))
        batch._guard()
        return self._generated_window(batch.dispatch_ids)

    def action_retry_unissued(self):
        """Review the same settings with only the remaining eligible outputs selected."""
        self.ensure_one()
        require(self.env,SUP)
        self.check_access('write')
        if self.company_id!=self.env.company:
            raise AccessError(_('Seleccione la empresa original.'))
        docs = self.retry_ids.exists()
        for d in docs:
            d._guard(supervisor=True)
        remaining = docs.filtered(lambda d: d.state=='ready' and not (
            d.guide_number or d.numbered_in_odoo or d.reservation or d.batch_id or d.access_key))
        if not remaining:
            raise UserError(_('Las salidas ya tienen guía o cambiaron de estado. Actualice Salidas por confirmar.'))
        if self.individual_dispatch_id and remaining!=self.individual_dispatch_id:
            raise AccessError(_('No puede cambiar la salida de un asistente individual.'))
        self.write({'dispatch_ids':[fields.Command.set(remaining.ids)], 'retry_ids':[fields.Command.clear()],
                    'result_batch_id':False,'result_summary':False,'result_failures':False,'result_existing':False})
        return open_wizard(self)

    def _generated_window(self, docs):
        if len(docs)==1:
            return docs.action_form()
        if len(docs.batch_id)==1:
            return {'type':'ir.actions.act_window','res_model':'radis.dispatch.batch','res_id':docs.batch_id.id,
                    'view_mode':'form','views':[[False,'form']],'target':'current'}
        return {'type':'ir.actions.act_window','name':_('Guías generadas'),'res_model':'radis.dispatch',
                'domain':[('id','in',docs.ids)],'view_mode':'list,form','views':[[False,'list'],[False,'form']]}


class LocalityRow(models.TransientModel):
    _name='radis.dispatch.locality.row'
    _description='Localidad consultada ERP'
    wizard_id=fields.Many2one('radis.dispatch.batch.wizard',required=True,ondelete='cascade')
    code=fields.Char(readonly=True)
    name=fields.Char(readonly=True)
    origin=fields.Char(readonly=True)
