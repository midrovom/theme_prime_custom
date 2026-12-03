import base64
import io
from urllib.parse import urlencode
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter
from odoo import fields, models
from .parser import SPEC, MONEY


def append_safe(sheet, values):
    sheet.append(values)
    for c in sheet[sheet.max_row]:
        if isinstance(c.value,str):
            c.data_type = 's'  # Never export untrusted values as formulas.


def format_sheet(sheet, widths=None):
    for c in sheet[1]:
        c.font = Font(bold=True,color='FFFFFF')
        c.fill = PatternFill('solid',fgColor='26435B')
        c.alignment = Alignment(wrap_text=True,vertical='center')
    sheet.row_dimensions[1].height = 32
    sheet.freeze_panes = 'A2'
    sheet.auto_filter.ref = sheet.dimensions
    for i,c in enumerate(sheet[1],1):
        sheet.column_dimensions[get_column_letter(i)].width = (widths or {}).get(i,min(38,max(16,len(str(c.value))+2)))


class RdepExportControl(models.TransientModel):
    _name = 'radis.rdep.export.control'
    _description = 'Exportación Excel de control RDEP'
    period_id = fields.Many2one('radis.rdep.period',required=True)
    file = fields.Binary(attachment=False,readonly=True)
    filename = fields.Char(readonly=True)

    def action_download(self):
        self.ensure_one()
        p = self.period_id
        p.check_access('read')
        wb = Workbook()
        s = wb.active
        s.title = 'Resumen'
        current = p.employee_ids.filtered(lambda e:not e.source_missing)
        for row in [('Concepto','Valor'),('Documento','BORRADOR DE CONTROL — NO OFICIAL SRI'),('Empresa',p.company_id.name),('RUC',p.source_ruc),('Ejercicio fiscal',p.year),('Trabajadores presentes',len(current)),('Ausentes',len(p.employee_ids)-len(current)),('Ingresos base origen',p.source_base_total),('IESS personal origen',p.source_iess_total),('IR registrado',sum(current.mapped('impuesto_renta_registrado'))),('Utilidades registradas en RDEP (año de pago)',sum(current.mapped('complement_ids.utilidades'))),('Reparto utilidades del ejercicio','VIGENTE' if p.utility_valid else 'NO CALCULADO O DESACTUALIZADO'),('Fondo total vigente',p.utility_pool if p.utility_valid else None),('Fecha última importación',str(p.last_import or '')),('Advertencia','No usar para declarar. Provisiones no equivalen a pagos; revisar complementos y cargas.')]:
            append_safe(s,list(row))
        format_sheet(s,{1:53,2:85})
        a = wb.create_sheet('Nomina origen')
        headers=list(SPEC)
        append_safe(a,headers+['ausente','origen_modificado'])
        for e in p.employee_ids:
            raw=e.raw_data or {}
            append_safe(a,[float(raw[k]) if k in MONEY and raw.get(k) is not None else raw.get(k) for k in headers]+[e.source_missing,e.source_changed])
            for j,k in enumerate(headers,1):
                if k in MONEY: a.cell(a.max_row,j).number_format='#,##0.00'
        format_sheet(a)
        b=wb.create_sheet('Complementos RDEP')
        cols=['state','amounts_confirmed','family_confirmed','family_count','establishment','fiscal_residence','social_security','identification_override','identification_type_override','disability_condition','disability_percent','utilidades','utility_source','otros_gravados_iess','otros_gravados_no_iess','otros_exentos','indemnizaciones_gravadas','indemnizaciones_exentas','decimo_tercero_adicional','decimo_cuarto_adicional','fondos_reserva_adicional','gastos_vivienda','gastos_salud','gastos_educacion','gastos_alimentacion','gastos_vestimenta','gastos_turismo','ingresos_otros_empleadores','iess_otros_empleadores','retenciones_otros_empleadores','retencion_adicional','impuesto_asumido','exoneracion_discapacidad','exoneracion_tercera_edad','notes']
        append_safe(b,['codigo_persona','identificacion','trabajador','ausente','dependientes_origen']+cols)
        for e in p.employee_ids:
            r=e.complement_ids[:1]
            append_safe(b,[e.codigo_persona,e.identificacion,e.display_label,e.source_missing,e.dependientes_activos]+[(r[k] if r else None) for k in cols])
        format_sheet(b)
        u=wb.create_sheet('Reparto utilidades')
        append_safe(u,['codigo_persona','identificacion','trabajador','dias_rol_referencia','dependientes_origen','dias_revisados','cargas_utilidades','confirmado','factor_A','10_por_ciento','5_por_ciento','total_calculado','vigencia'])
        for r in p._utility_rows():
            e=r.employee_id
            append_safe(u,[e.codigo_persona,e.identificacion,e.display_label,e.dias_nomina,e.dependientes_activos,r.utility_days,r.utility_loads,r.utility_confirmed,r.utility_days*r.utility_loads,r.utility_ten if p.utility_valid else None,r.utility_five if p.utility_valid else None,r.utility_total if p.utility_valid else None,'VIGENTE' if p.utility_valid else 'PENDIENTE'])
            for j in (10,11,12): u.cell(u.max_row,j).number_format='#,##0.00'
        format_sheet(u)
        out=io.BytesIO(); wb.save(out)
        self.write({'file':base64.b64encode(out.getvalue()),'filename':'RDEP_CONTROL_%s_%s.xlsx'%(p.source_company_code,p.year)})
        return {'type':'ir.actions.act_url','url':'/web/content?'+urlencode({'model':self._name,'id':self.id,'field':'file','filename_field':'filename','download':'true'}),'target':'self'}
