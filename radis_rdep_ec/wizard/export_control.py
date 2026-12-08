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

    def action_download_rdep(self, simulation=False):
        self.ensure_one()
        p = self.period_id
        p.check_access('read')
        from .rdep_layout import HEADERS, TEXT_COLUMNS, MONEY_COLUMNS, build_row
        wb = Workbook()
        sheet = wb.active
        sheet.title = 'RDEP'
        append_safe(sheet, HEADERS)
        obs = wb.create_sheet('Observaciones')
        append_safe(obs, ['Código RADIS','Identificación','Trabajador','Observación'])
        audit = wb.create_sheet('Conciliacion beneficios')
        append_safe(audit,['Código RADIS','Identificación','Trabajador','Registros discapacidad RADIS','Porcentaje discapacidad RADIS','Décimo tercero mensual','Provisión décimo tercero','Décimo tercero adicional','Décimo tercero en Excel','Décimo cuarto mensual','Provisión décimo cuarto','Décimo cuarto adicional','Décimo cuarto en Excel','Fondos reserva mensual','Fondos reserva acumulados','Fondos reserva adicional','Fondos reserva en Excel','13.º conciliado','Referencia pago 13.º','14.º conciliado','Referencia pago 14.º','Reserva conciliada','Referencia pago reserva','Utilidad calculada vigente (año de generación)','Utilidad registrada (año de pago)','Utilidad en Excel'])
        control = wb.create_sheet('Control')
        append_safe(control, ['Concepto','Valor'])
        for row in [
            ['Estado','SIMULACIÓN — NO DECLARAR' if simulation else 'BORRADOR — formato de revisión, no archivo oficial SRI'],
            ['Empresa',p.company_id.name],['RUC',p.source_ruc],['Ejercicio',p.year],
            ['Última importación',str(p.last_import or '')],
            ['Reparto del ejercicio','VIGENTE' if p.utility_valid else 'NO CALCULADO O DESACTUALIZADO; no se incluye como simulación'],
            ['Clasificación','Ingreso base como materia IESS, provisional; revisar reclasificaciones.'],
            ['Utilidades','SIMULACIÓN: si no existe utilidad registrada, muestra reparto vigente de este período (año de generación), no acredita pago.' if simulation else 'Solo importes registrados en complementos del año de pago; no el reparto simulado.'],
            ['Provisiones','SIMULACIÓN: suma provisiones positivas de 13.º, 14.º y reserva al valor mensualizado únicamente si no existe pago adicional ni confirmación del beneficio/complemento. No es pago.' if simulation else 'No sumadas automáticamente; registrar pagos/acreditaciones adicionales.'],
            ['Impuesto','Simulación: IR causado con tabla anual si hay datos; normal: solo valores confirmados. Rebaja ordinaria requiere confirmación de gastos y cargas.'],
            ['Tabla IR',p.tax_table_id.name or 'Sin tabla asignada'],
            ['Ceros','Importes preliminares; consultar Observaciones para NULL de origen y complementos no confirmados.'],
            ['Códigos','Valores por defecto según ejemplo del usuario, no catálogo oficial verificado.'],
        ]: append_safe(control,row)
        defaults={'establishment':p.rdep_default_establishment,'residence':p.rdep_default_residence,'country':p.rdep_default_country,'treaty':p.rdep_default_treaty,'net_salary':p.rdep_default_net_salary}
        keys = ('amounts_confirmed family_confirmed family_count establishment fiscal_residence identification_override identification_type_override disability_condition disability_percent utilidades otros_gravados_iess otros_gravados_no_iess otros_exentos indemnizaciones_gravadas indemnizaciones_exentas decimo_tercero_adicional decimo_cuarto_adicional fondos_reserva_adicional gastos_vivienda gastos_salud gastos_educacion gastos_alimentacion gastos_vestimenta gastos_turismo ingresos_otros_empleadores iess_otros_empleadores retenciones_otros_empleadores retencion_adicional impuesto_asumido exoneracion_discapacidad exoneracion_tercera_edad rdep_galapagos rdep_special_condition rdep_country rdep_treaty rdep_substitute_type rdep_substitute_id rdep_net_salary rdep_salary_digno rdep_reclassify_no_iess rdep_reclassify_exempt rdep_tax_due rdep_tax_rebate rdep_tax_entered benefit_dec3_reviewed benefit_dec4_reviewed benefit_reserve_reviewed').split()
        rows = 0
        for e in p.employee_ids:
            if e.source_missing:
                append_safe(obs,[e.codigo_persona,e.identificacion,e.display_label,'Ausente en última importación: excluido del RDEP preliminar; conciliar.'])
                continue
            c=e.complement_ids[:1]
            raw=e.raw_data or {}
            calculated = c.utility_total if c and p.utility_valid else None
            values,issues=build_row(raw,{k:c[k] for k in keys} if c else {},defaults,simulation=simulation,calculated_utility=calculated)
            if simulation and p.tax_table_id and values[37] is not None:
                from ..models.tax_logic import calculate_tax
                values[38]=calculate_tax(values[37],p.tax_table_id._rows())
                issues=[i for i in issues if 'columnas AM:AO sin valor' not in i]
                issues.append('IR causado simulado con tabla anual; no acredita exoneraciones, residencia ni rebaja. Revisar casos especiales.')
                if c and c._ordinary_rebate_ready():
                    from ..models.tax_logic import calculate_rebate
                    t=p.tax_table_id
                    values[39]=calculate_rebate(values[38],sum(values[29:35]),c.family_count,t.basket,t.rebate_rate,t._multipliers())
                    values[40]=values[38]-values[39]
            def source_amount(key):
                return float(raw[key]) if raw.get(key) is not None else None
            append_safe(audit,[e.codigo_persona,e.identificacion,e.display_label,raw.get('registros_discapacidad'),raw.get('porcentaje_discapacidad'),
                source_amount('decimo_tercero_mensual'),source_amount('provision_decimo_tercero'),c.decimo_tercero_adicional if c else None,values[20],
                source_amount('decimo_cuarto_mensual'),source_amount('provision_decimo_cuarto'),c.decimo_cuarto_adicional if c else None,values[21],
                source_amount('fondos_reserva_mensual'),source_amount('fondos_reserva_acumulados'),c.fondos_reserva_adicional if c else None,values[22],
                c.benefit_dec3_reviewed if c else None,c.benefit_dec3_evidence if c else None,c.benefit_dec4_reviewed if c else None,c.benefit_dec4_evidence if c else None,c.benefit_reserve_reviewed if c else None,c.benefit_reserve_evidence if c else None,
                calculated,c.utilidades if c else None,values[17]])
            for j in list(range(6,18))+[24,25,26]: audit.cell(audit.max_row,j).number_format='#,##0.00'
            if not c: issues.append('No existe complemento tributario.')
            if e.source_changed: issues.append('Origen modificado en reimportación: revisar.')
            # Numeric amounts, literal text codes; no formulas from untrusted source.
            append_safe(sheet,[str(v) if i in TEXT_COLUMNS and v is not None else v for i,v in enumerate(values,1)])
            for j in TEXT_COLUMNS: sheet.cell(sheet.max_row,j).number_format='@'
            for j in MONEY_COLUMNS: sheet.cell(sheet.max_row,j).number_format='#,##0.00'
            for issue in issues: append_safe(obs,[e.codigo_persona,e.identificacion,e.display_label,issue])
            rows+=1
        append_safe(control,['Registros exportados',rows])
        append_safe(control,['Registros ausentes excluidos',len(p.employee_ids)-rows])
        format_sheet(sheet,{i:(28 if i in MONEY_COLUMNS else 24) for i in range(1,45)})
        sheet.row_dimensions[1].height=130
        sheet.freeze_panes='H2'
        for i in range(1,45):
            cell=sheet.cell(1,i)
            # distinguish tax columns and preliminary derived values.
            if i in (26,38,39,40,41): cell.fill=PatternFill('solid',fgColor='714B67')
        format_sheet(audit,{3:42})
        format_sheet(obs,{1:20,2:22,3:42,4:100})
        format_sheet(control,{1:30,2:100})
        out=io.BytesIO(); wb.save(out)
        self.write({'file':base64.b64encode(out.getvalue()),'filename':('RDEP_SIMULACION_%s_%s.xlsx' if simulation else 'RDEP_PRELIMINAR_%s_%s.xlsx')%(p.source_company_code,p.year)})
        return {'type':'ir.actions.act_url','url':'/web/content?'+urlencode({'model':self._name,'id':self.id,'field':'file','filename_field':'filename','download':'true'}),'target':'self'}
