"""Freeze the printable content separately from the immutable ERP request."""
from odoo import fields, models, _
from odoo.exceptions import AccessError, UserError

from . import guide_layout as layout
from .config import SUP
from .packaging_logic import number
from .load_overview_logic import positive_mass


class GuideConfig(models.Model):
    _inherit = 'radis.dispatch.config'

    guide_company_logo = fields.Boolean('Usar siempre el logo de la compañía',
        help='Por defecto se utiliza el logo del formato Civil Art para su emisor y el logo de Odoo para las demás compañías.')
    guide_accounting = fields.Selection([('yes','Sí'),('no','No')],string='Obligado a llevar contabilidad')
    guide_resolution = fields.Char('Resolución de contribuyente especial')


class GuideCopy(models.Model):
    _inherit = 'radis.dispatch'

    guide_print_data = fields.Json('Copia para impresión', readonly=True, copy=False, groups=SUP)

    def _unit_masses(self, lines):
        """A product's nominal weight is usable only for an exact SKU and matching base UoM."""
        kg = self.env.ref('uom.product_uom_kgm',raise_if_not_found=False)
        get_uom = getattr(self.env['product.template'],'_get_weight_uom_id_from_ir_config_parameter',None)
        mass_uom = get_uom() if callable(get_uom) else None
        if not kg or not mass_uom or mass_uom.category_id!=kg.category_id:
            return {}
        scale = positive_mass(mass_uom._compute_quantity(1,kg,round=False))
        if scale is None:
            return {}
        units = {u:self.env.ref(xmlid,raise_if_not_found=False) for u,xmlid in
                 [('unidad','uom.product_uom_unit'),('m2','uom.uom_square_meter'),('metro','uom.product_uom_meter')]}
        result = {}
        for line in lines:
            p = line.product_id
            if (p and p.active and p.default_code==line.sku and (not p.company_id or p.company_id==self.company_id)
                    and units.get(line.unit) and units[line.unit]==p.uom_id):
                weight = positive_mass(p.weight)
                if weight is not None:
                    result[line.line_key]=weight*scale
        return result

    def _guide_print_snapshot(self, payload, historical=False):
        self.ensure_one()
        if not self.env.su:
            raise AccessError(_('La copia de la guía se prepara desde el servicio de impresión.'))
        company = self.company_id
        cfg = self.env['radis.dispatch.config'].with_context(active_test=False).search([
            ('company_id','=',company.id)],limit=1)
        g = payload.get('guia_remision') or {}
        loc = g.get('localidad') or {}
        # A historical reprint may no longer have an ERP pending record.
        doc = self.env['radis.dispatch.pending.document'].search([
            ('company_id','=',company.id),('company_code','=',self.company_code),
            ('control_id','=',self.control_id.id),('document_type','=','FA'),
            ('document_id','=',self.document_id),('document_number','=',self.invoice_number)],limit=1)
        index = layout.source_index(doc.line_ids.mapped('source_data'),{
            'documento_id':self.document_id, 'bodega':self.control_id.code,
            'numero_documento':self.invoice_number,'identificacion':self.customer_id_number})
        planned = {(l.line_key,l.sku,l.unit):l.packaging_snapshot for l in self.pick_order_id.line_ids}
        lines = self.line_ids.filtered(lambda l:l.picked>0)
        factors = self.env['radis.dispatch.plate.factor'].search([
            ('company_id','=',company.id), ('sku','in',lines.mapped('sku'))])
        plate_defaults = {f.sku:f for f in factors}
        masses = self._unit_masses(lines)
        products = payload.get('productos') or self._picks()
        details = {(l.line_key,l.sku):l for l in lines}
        rows, sources = [], []
        for item in products:
            if not item.get('cantidad'):
                continue
            sku = item['sku']
            key = (item['linea_id'],sku)
            line = details.get(key)
            unit = layout.normalized_unit(item.get('unidad')) or (line.unit if line else 'unidad')
            qty = number(item['cantidad'])
            if not qty:
                continue
            source = index.get(key) or {}
            # A reused line number or another unit can never supply a conversion.
            if not line or line.unit!=unit or layout.normalized_unit(source.get('unidad')) not in ('',unit):
                source = {}
            if source:
                sources.append(source)
            conf = plate_defaults.get(sku)
            fallback = conf.plate_factor if conf and (unit=='m2' or conf.other_unit_confirmed) else None
            stored = planned.get((*key,unit))
            serial = bool(item.get('series') or (line and line.requires_serial))
            f = layout.factors_for(unit, serial, source, stored, fallback, historical=historical)
            mass = layout.weight_for(qty, unit, source, masses.get(key[0]) if line and line.unit==unit else None)
            description = line.description if line else (layout.text(item.get('descripcion')) or sku)
            rows.append(layout.line_data(sku,description,qty,unit,f,mass))
        if not rows:
            raise UserError(_('La salida %s no tiene productos para imprimir.') % self.name)
        extra = layout.supplementary(sources)
        partner = self.customer_partner_id
        if (partner and partner.active and (not partner.company_id or partner.company_id==company)
                and partner.vat and partner.vat==self.customer_id_number):
            extra['phone'] = extra['phone'] or partner.phone or partner.mobile or ''
            extra['email'] = extra['email'] or partner.email or ''
        stamp = None if historical else fields.Datetime.now()
        local_time = fields.Datetime.context_timestamp(self.with_context(tz='America/Guayaquil'),stamp) if stamp else None
        issued_time = local_time.strftime('%H:%M:%S') if local_time and local_time.date().isoformat()==g.get('fecha_emision') else ''
        accounting = {'yes':'Sí', 'no':'No'}.get(cfg.guide_accounting,'')
        return dict(rows=rows, extra=extra, issued_time=issued_time,
                    emitter_address=company.partner_id.street or loc.get('direccion') or '',
                    emitter_phone=company.partner_id.phone or '', accounting=accounting,
                    resolution=cfg.guide_resolution or '', civilart=bool(not cfg.guide_company_logo and
                        loc.get('ruc')==layout.BRAND_RUC and (company.vat or '').strip().upper().removeprefix('EC').strip()==layout.BRAND_RUC))
