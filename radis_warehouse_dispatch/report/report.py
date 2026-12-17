from odoo import api, models


class GuideReport(models.AbstractModel):
    _name='report.radis_warehouse_dispatch.guide_document'
    _description='Representación impresa de guía ERP'

    @api.model
    def _get_report_values(self, docids, data=None):
        docs=self.env['radis.dispatch'].browse(docids).exists()
        docs._assert_printable()
        # The payload contains a frozen, authorized view of each selected document;
        # do not give ordinary operators unrestricted read access to integration JSON.
        guides={d.id:d.sudo().payload['guia_remision'] for d in docs}
        return {'doc_ids':docs.ids,'doc_model':'radis.dispatch','docs':docs,'guides':guides}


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
        return {'doc_ids':docs.ids,'doc_model':'radis.dispatch','docs':docs,
                'guides':{d.id:d.sudo().payload['guia_remision'] for d in docs}}
