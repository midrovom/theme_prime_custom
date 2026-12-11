import io
import zipfile
from odoo import http
from odoo.http import request, content_disposition
from werkzeug.exceptions import NotFound
from odoo.exceptions import AccessError, UserError


class BatchDownload(http.Controller):
    @http.route('/radis/dispatch/batch/<int:batch_id>/zip', type='http', auth='user', methods=['GET'])
    def download(self,batch_id):
        batch=request.env['radis.dispatch.batch'].browse(batch_id).exists()
        if not batch: raise NotFound()
        try:
            docs=batch._printable()
        except (AccessError,UserError):
            raise NotFound() from None
        output=io.BytesIO()
        report=request.env['ir.actions.report']
        with zipfile.ZipFile(output,'w',compression=zipfile.ZIP_DEFLATED) as z:
            for d in docs:
                pdf,_=report._render_qweb_pdf('radis_warehouse_dispatch.action_guide',res_ids=d.ids)
                z.writestr('Guia-'+d.guide_number+'.pdf',pdf)
        return request.make_response(output.getvalue(),headers=[('Content-Type','application/zip'),('Content-Disposition',content_disposition(batch.name+'.zip')),('Cache-Control','no-store')])
