import logging
import requests
from odoo import api, fields, models, _
from odoo.exceptions import UserError
from psycopg2.errors import SerializationFailure, DeadlockDetected
from .config import ADM, SUP, require
from . import pending_contract, pending_http

_logger=logging.getLogger(__name__)
API='getdocumentospendientes'

class PendingDocument(models.Model):
    _name='radis.dispatch.pending.document'
    _description='Documento pendiente sincronizado del ERP'
    _order='document_date, document_id, id'
    company_id=fields.Many2one('res.company',required=True,index=True,ondelete='cascade')
    company_code=fields.Char(required=True,index=True)
    control_id=fields.Many2one('radis.warehouse.control',required=True,index=True,ondelete='cascade')
    document_type=fields.Char(required=True)
    document_id=fields.Char(required=True,index=True)
    destination_warehouse=fields.Char(required=False)
    document_number=fields.Char('Documento a trasladar',required=True)
    document_date=fields.Date('Fecha',required=True)
    customer=fields.Char('Destinatario')
    pending=fields.Float('Pendiente referencial (varias unidades)',digits=(16,4))
    synced_at=fields.Datetime('Sincronizado')
    line_ids=fields.One2many('radis.dispatch.pending.line','document_ref')
    _sql_constraints=[('identity_unique','unique(company_id,control_id,document_type,document_id)','Documento pendiente duplicado.')]

    def action_plan(self):
        self.ensure_one(); require(self.env,SUP); self.check_access('read'); self.control_id._dispatch_check()
        order=self.env['radis.pick.order']._from_document(self.control_id,self.document_id)
        return {'type':'ir.actions.act_window','res_model':order._name,'res_id':order.id,'view_mode':'form','target':'current'}

    @api.model
    def _detail_for(self,control,doc):
        control._dispatch_check()
        company=(control.company_id.company_registry or '').strip()
        record=self.search([('company_id','=',control.company_id.id),('company_code','=',company),('control_id','=',control.id),('document_type','=','FA'),('document_id','=',doc)],limit=1)
        if not record or not record.line_ids: raise UserError(_('Documento sin saldo en la última carga. Sincronice pendientes.'))
        rows=record.line_ids.sudo().mapped('source_data'); h=rows[0]; products=[]
        for r in rows:
            unit=(r.get('unidad') or '').strip().lower()
            # Blank ERP unit: use the existing standard Odoo UoM, never create a new one.
            if not unit:
                p=self.env['product.product'].search([('default_code','=',r['sku']),('company_id','in',[False,control.company_id.id])],limit=2)
                if len(p)!=1: raise UserError(_('Homologue el SKU %s para conocer su unidad.')%r['sku'])
                u=p.uom_id
                known={'uom.product_uom_unit':'unidad','uom.uom_square_meter':'m2','uom.product_uom_meter':'metro','uom.product_uom_kgm':'kg'}
                unit=next((v for k,v in known.items() if self.env.ref(k,raise_if_not_found=False)==u),'')
            if not unit: raise UserError(_('Unidad no homologada para %s.')%r['sku'])
            products.append(dict(linea_id=r['linea_id'],sku=r['sku'],descripcion=r.get('descripcion'),unidad=unit,
                requiere_serie=r.get('requiere_serie'),cantidad_facturada=r['cantidad_documento'],cantidad_despachada=r['cantidad_despachada'],cantidad_pendiente=r['cantidad_pendiente']))
        return dict(empresa=company,bodega=control.code,tipo_documento='FA',documento_id=doc,numero_factura=h['numero_documento'],fecha=h['fecha'],clave_factura=h.get('clave_documento') or '',
            cliente=dict(codigo=h.get('codigo_cliente'),nombre=h.get('destinatario'),identificacion=h.get('identificacion'),direccion=h.get('direccion'),ciudad=h.get('ciudad'),destino_codigo=h.get('destino_codigo')),productos=products)

class PendingLine(models.Model):
    _name='radis.dispatch.pending.line'
    _description='Línea pendiente sincronizada ERP'
    document_ref=fields.Many2one('radis.dispatch.pending.document',required=True,ondelete='cascade',index=True)
    sku=fields.Char('SKU')
    description=fields.Char('Producto')
    product_id=fields.Many2one('product.product',string='Producto Odoo',ondelete='set null')
    unit=fields.Char('Unidad ERP')
    sold=fields.Float('Cantidad documento',digits=(16,4))
    sent=fields.Float('Despachado',digits=(16,4))
    pending=fields.Float('Pendiente',digits=(16,4))
    serial_status=fields.Selection([('yes','Sí'),('no','No'),('unknown','Por confirmar')],string='Requiere serie')
    source_data=fields.Json(groups=ADM)

class PendingConfig(models.Model):
    _inherit='radis.dispatch.config'
    pending_sync_enabled=fields.Boolean('Sincronización automática de pendientes',default=False)
    pending_last_sync=fields.Datetime('Última carga completa',readonly=True)
    pending_last_error=fields.Text('Último error de pendientes',readonly=True)

    @api.model
    def _pending_config(self,company):
        cfg=self.sudo().with_company(company).search([('company_id','=',company.id),('active','=',True)],limit=1)
        if not cfg: raise UserError(_('Cree la configuración de Despachos para esta compañía. No necesita habilitar los POST.'))
        if not (company.company_registry or '').strip(): raise UserError(_('Configure company_registry en la compañía.'))
        return cfg

    def _sync_pending(self):
        self.ensure_one()
        company=self.company_id
        registry=(company.company_registry or '').strip()
        if not registry: raise UserError(_('Configure company_registry en la compañía.'))
        self.env.cr.execute('SELECT pg_advisory_xact_lock(%s,%s)',(190319,company.id))
        admin=self.env['api.administrator'].sudo().with_company(company)
        cfg=admin.search([('name','=',API),('type','=','get'),('status','=','A'),('company_id','=',company.id)],limit=2)
        if len(cfg)!=1: raise UserError(_('Se requiere exactamente un GET activo getdocumentospendientes para la compañía.'))
        # API Administrator is the configuration registry; pass the ERP company
        # explicitly as the final URL segment, not as an Odoo context value.
        try:
            response=pending_http.fetch_pending(requests.get,cfg.url,cfg.end_point,registry,cfg.user_id,cfg.password)
        except requests.RequestException:
            raise UserError(_('No se pudo consultar getdocumentospendientes. Revise conexión y configuración.')) from None
        except (ValueError,TypeError) as exc:
            # Do not expose response bodies, URLs or credentials in error logs.
            msg=str(exc) if str(exc).startswith(('Configure ', 'URL de pendientes', 'End Point', 'El ERP devolvió HTTP')) else 'Respuesta JSON inválida del ERP.'
            raise UserError(msg) from None
        try: groups=pending_contract.snapshot(response,registry)
        except (ValueError,TypeError,KeyError) as e: raise UserError(_('Carga rechazada: %s')%e) from None
        D=self.env['radis.dispatch.pending.document'].sudo().with_company(company)
        controls=self.env['radis.warehouse.control'].sudo().search([('company_id','=',company.id)])
        by_code={}
        for c in controls:
            k=(c.code or '').strip()
            if k in by_code: raise UserError(_('Código de bodega duplicado: %s')%k)
            by_code[k]=c.id
        existing=D.search([('company_id','=',company.id)])
        by_key={(x.control_id.id,x.document_type,x.document_id):x for x in existing}
        # One batched catalog lookup, not one search per ERP row.
        skus={r['sku'] for rows in groups.values() for r in rows}
        products=self.env['product.product'].sudo().with_company(company).with_context(active_test=False).search([('default_code','in',list(skus)),('company_id','in',[False,company.id])]) if skus else self.env['product.product']
        product_map={}
        for p in products:
            sku=p.default_code
            product_map[sku]=False if sku in product_map or not p.active else p.id
        now=fields.Datetime.now(); keep=[]; ignored=0
        for (kind,doc,warehouse,destination),rows in groups.items():
            control=by_code.get(warehouse)
            if not control: ignored+=1; continue
            h=rows[0]
            vals=dict(company_id=company.id,company_code=registry,control_id=control,document_type=kind,document_id=doc,destination_warehouse=destination,
                document_number=h['numero_documento'],document_date=h['fecha'],customer=h.get('destinatario'),pending=sum(r['cantidad_pendiente'] for r in rows),synced_at=now,
                line_ids=[fields.Command.create(dict(sku=r['sku'],description=r.get('descripcion'),unit=r.get('unidad'),product_id=product_map.get(r['sku']) or False,sold=r['cantidad_documento'],sent=r['cantidad_despachada'],pending=r['cantidad_pendiente'],serial_status='unknown' if r.get('requiere_serie') is None else 'yes' if r['requiere_serie'] else 'no',source_data=r)) for r in rows])
            record=by_key.get((control,kind,doc))
            if record:
                vals['line_ids']=[fields.Command.clear()]+vals['line_ids']; record.write(vals)
            else: record=D.create(vals)
            keep.append(record.id)
        (existing-D.browse(keep)).unlink()
        self.write({'pending_last_sync':now,'pending_last_error':False})
        if ignored: _logger.warning('RADIS: %s documentos de bodegas no homologadas, compañía %s',ignored,company.id)
        return True

    def action_sync_pending(self):
        require(self.env,ADM); self.ensure_one(); self.check_access('read')
        if self.company_id!=self.env.company: raise UserError(_('Seleccione la compañía activa.'))
        self.sudo()._sync_pending()
        return {'type':'ir.actions.client','tag':'display_notification','params':{'title':'ERP','message':'Carga completa de pendientes aplicada.','type':'success'}}

    @api.model
    def _cron_sync_pending(self):
        for cfg in self.sudo().search([('pending_sync_enabled','=',True),('active','=',True)]):
            try:
                with self.env.cr.savepoint(): cfg.with_company(cfg.company_id)._sync_pending()
            except (SerializationFailure,DeadlockDetected): raise
            except Exception as exc:
                _logger.warning('RADIS: error de pendientes compañía %s (%s)',cfg.company_id.id,type(exc).__name__)
                cfg.write({'pending_last_error':str(exc)[:500] if isinstance(exc,UserError) else 'Error de integración; revise el registro del servidor.'})
