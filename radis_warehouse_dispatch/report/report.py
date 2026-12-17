from odoo import api, models, _
from odoo.exceptions import UserError
from ..models import guide_layout as layout
from .print_tools import access_barcode, reference_logo


def printable_values(docs):
    """Both entry points perform their own access and document-state checks first."""
    copies = {}
    for doc in docs:
        d = doc.sudo()
        payload = d.payload or {}
        guide = payload.get('guia_remision') or {}
        if not guide or not guide.get('localidad'):
            raise UserError(_('La guía %s no conserva su información de emisión. Revise el despacho.') % d.guide_number)
        stored = d.guide_print_data or d._guide_print_snapshot(payload, historical=True)
        qty, weight = layout.totals(stored['rows'])
        barcode = access_barcode(d.access_key)
        if not barcode:
            raise UserError(_('La guía %s no tiene una clave válida de 49 dígitos.') % d.guide_number)
        copies[d.id] = dict(stored, guide=guide, pages=layout.pages(stored['rows'],guide,stored['extra']),
            number=d.guide_number, key=d.access_key, barcode=barcode,
            logo=reference_logo() if stored['civilart'] else '',
            total=qty, weight=weight, dispatch=d.name, erp=d.erp_dispatch_id or '',
            status=layout.status(d.state,d.electronic_state),
            authorized=d.state=='confirmed' and d.electronic_state=='authorized',
            authorization_date=d.authorized_at or '',
            issue=layout.date_label(guide.get('fecha_emision')),
            invoice_date=layout.date_label((guide.get('documento_sustento') or {}).get('fecha')),
            start=layout.date_label(guide.get('fecha_inicio')), end=layout.date_label(guide.get('fecha_fin')))
    return {'doc_ids':docs.ids,'doc_model':'radis.dispatch','docs':docs,'copies':copies}


class GuideReport(models.AbstractModel):
    _name='report.radis_warehouse_dispatch.guide_document'
    _description='Representación impresa de guía ERP'

    @api.model
    def _get_report_values(self, docids, data=None):
        docs=self.env['radis.dispatch'].browse(docids).exists()
        docs._assert_printable()
        return printable_values(docs)


class ManifestReport(models.AbstractModel):
    _name='report.radis_warehouse_dispatch.manifest_document'
    _description='Manifiesto de carga'

    @api.model
    def _get_report_values(self, docids, data=None):
        docs=self.env['radis.dispatch.batch'].browse(docids).exists()
        for b in docs: b._printable()
        return {'doc_ids':docs.ids,'doc_model':'radis.dispatch.batch','docs':docs}


class NumberedGuideReport(models.AbstractModel):
    _name='report.radis_warehouse_dispatch.numbered_guide_document'
    _description='Guía de Odoo pendiente de registro ERP'

    @api.model
    def _get_report_values(self, docids, data=None):
        docs=self.env['radis.dispatch'].browse(docids).exists()
        docs._assert_local_guides()
        return printable_values(docs)
