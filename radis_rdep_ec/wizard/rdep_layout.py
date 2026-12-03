"""Preview layout as supplied by the customer; not an official XML schema."""
from decimal import Decimal, ROUND_HALF_UP

HEADERS = [
'Es beneficiario de Galápagos',
'Trabajador con o a cargo de personas con discapacidad, enfermedades catastróficas, raras y/o huérfanas',
'Número de cargas familiares para rebaja de gastos personales',
'Tipo de identificación del trabajador',
'Número de identificación del trabajador',
'Apellidos del trabajador',
'Nombres del trabajador',
'Código del establecimiento',
'Tipo de residencia',
'País de residencia',
'¿Aplica convenio para evitar doble imposición?',
'Condición del trabajador respecto a discapacidades',
'Porcentaje de discapacidad',
'Tipo de identificación de la persona con discapacidad a quien sustituye o representa',
'Número de identificación de la persona con discapacidad a quien sustituye o representa',
'Sueldos, salarios y otros ingresos gravados de impuesto a la renta (materia gravada de la seguridad social)',
'Otros ingresos gravados de impuesto a la renta (materia no gravada de la seguridad social)',
'Participación de utilidades',
'Ingresos gravados generados con otros empleadores',
'Impuesto a la Renta asumido por este empleador',
'Décimo tercer sueldo',
'Décimo cuarto sueldo',
'Fondo de reserva',
'Compensación Económica Salario Digno',
'Otros ingresos en relación de dependencia que no constituyen materia gravada de impuesto a la renta',
'Ingresos gravados con el empleador',
'Tipo sistema salario neto',
'Aporte personal a la seguridad social con este empleador (únicamente pagado por el trabajador), aportes personales a las cajas Militar o Policial para fines de retiro o cesantía',
'Aporte personal a la seguridad social con otros empleadores (únicamente pagado por el trabajador)',
'Gastos personales por vivienda',
'Gastos personales por salud',
'Gastos personales por educación arte y cultura',
'Gastos personales por alimentación',
'Gastos personales por vestimenta',
'Gastos personales por turismo',
'Exoneración por discapacidad',
'Exoneración por tercera edad',
'Base imponible gravada',
'Impuesto a la Renta causado',
'Rebaja por gastos personales',
'Impuesto a la renta despues de la rebaja de gastos personales',
'I. Renta retenido y asumido por otros empleadores',
'I. Renta asumido por este empleador',
'I. Renta retenido al trabajador',
]
TEXT_COLUMNS={1,2,4,5,6,7,8,9,10,11,12,14,15,27}
MONEY_COLUMNS=set(range(16,27))|set(range(28,45))
ZERO=Decimal('0.00')
def money(v):
    return Decimal(str(v if v is not None and v is not False else 0)).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)

def build_row(raw, c, defaults):
    """Plain mapping for reproducible tests. Missing source values are diagnosed."""
    issues=[]
    def note(text): issues.append(text)
    def src(k):
        v=raw.get(k)
        if v is None: note('Origen sin valor: '+k)
        return money(v)
    def val(k): return money(c.get(k))
    def txt(k): return c.get(k) or None
    def fallback(k,d):
        if txt(k): return txt(k)
        if defaults.get(d): note('Código propuesto del período sin validar: '+d)
        else: note('Falta código: '+d)
        return defaults.get(d) or None
    if not c.get('amounts_confirmed'): note('Complementos no confirmados; ceros e importes son preliminares.')
    if not c.get('family_confirmed'): note('Cargas familiares no acreditadas; se muestra valor registrado/propuesto.')
    if raw.get('cargas_sri_candidatas') is None and not c.get('family_confirmed'): note('No se importaron candidatos de cargas SRI.')
    if raw.get('roles_pendientes') or raw.get('liquidaciones_pendientes'): note('Roles o liquidaciones pendientes de confirmar.')
    if raw.get('observacion_identificacion'): note(str(raw['observacion_identificacion']))
    for k in ('rdep_galapagos','rdep_special_condition'):
        if not txt(k): note('Pendiente: '+k)
    condition=txt('disability_condition')
    pct=c.get('disability_percent') if condition else None
    if not condition and raw.get('registros_discapacidad') == 0:
        condition='01'; pct=0; note('Condición 01 propuesta según ejemplo; verificar discapacidad/sustitución.')
    elif not condition:
        note('Condición de discapacidad sin validar.')
    sub_type=txt('rdep_substitute_type'); sub_id=txt('rdep_substitute_id')
    if condition=='01' and not sub_type and not sub_id:
        sub_type='N'; sub_id='999'
        note('Identificación de sustituido N/999 según ejemplo; verificar.')
    elif not sub_type or not sub_id: note('Identificación de sustituido incompleta.')
    base=src('ingresos_base')
    x=val('rdep_reclassify_no_iess'); y=val('rdep_reclassify_exempt')
    if x+y>max(base,ZERO): note('Reclasificación supera ingreso base; corregir antes de declarar.')
    iess_income=base-x-y+val('otros_gravados_iess')
    no_iess=x+val('otros_gravados_no_iess')+val('indemnizaciones_gravadas')
    note('Materia gravada IESS provisional: ingreso base de nómina menos reclasificaciones. Indemnizaciones gravadas adicionales clasificadas provisionalmente como no IESS.')
    utilities=val('utilidades'); other=val('ingresos_otros_empleadores'); assumed=val('impuesto_asumido')
    dec3=src('decimo_tercero_mensual')+val('decimo_tercero_adicional')
    dec4=src('decimo_cuarto_mensual')+val('decimo_cuarto_adicional')
    reserve=src('fondos_reserva_mensual')+val('fondos_reserva_adicional')
    if any(money(raw.get(k)) for k in ('provision_decimo_tercero','provision_decimo_cuarto','fondos_reserva_acumulados')):
        note('Existen provisiones no sumadas como pagos; conciliar beneficios efectivamente pagados/acreditados.')
    exempt=y+val('otros_exentos')+val('indemnizaciones_exentas')
    employer=iess_income+no_iess+utilities+assumed
    iess=src('aporte_personal_iess'); iess_other=val('iess_otros_empleadores')
    ex_dis=val('exoneracion_discapacidad'); ex_age=val('exoneracion_tercera_edad')
    taxable=max(ZERO,employer+other-iess-iess_other-ex_dis-ex_age)
    if ex_dis and ex_age: note('Revisar concurrencia de exoneraciones; base preliminar no valida límites ni compatibilidad.')
    tax=rebate=net=None
    if c.get('rdep_tax_entered'):
        tax=val('rdep_tax_due'); rebate=val('rdep_tax_rebate'); net=max(ZERO,tax-rebate)
        note('Impuesto causado y rebaja ingresados externamente; no recalculados por el módulo.')
    else: note('Impuesto causado y rebaja pendientes; columnas AM:AO sin valor.')
    if raw.get('ingresos_base') is None or raw.get('aporte_personal_iess') is None:
        note('Base gravada incompleta por datos de origen ausentes.')
        taxable=None
    id_type=txt('identification_type_override') or raw.get('tipo_identificacion_sri')
    ident=txt('identification_override') or raw.get('identificacion')
    if not id_type or not ident: note('Identificación incompleta.')
    row=[txt('rdep_galapagos'),txt('rdep_special_condition'),c.get('family_count',0),id_type,ident,raw.get('apellidos'),raw.get('nombres'),fallback('establishment','establishment'),fallback('fiscal_residence','residence'),fallback('rdep_country','country'),fallback('rdep_treaty','treaty'),condition,pct,sub_type,sub_id,iess_income,no_iess,utilities,other,assumed,dec3,dec4,reserve,val('rdep_salary_digno'),exempt,employer,fallback('rdep_net_salary','net_salary'),iess,iess_other,*[val('gastos_'+k) for k in ('vivienda','salud','educacion','alimentacion','vestimenta','turismo')],ex_dis,ex_age,taxable,tax,rebate,net,val('retenciones_otros_empleadores'),assumed,src('impuesto_renta_registrado')+val('retencion_adicional')]
    if raw.get('ingresos_base') is None:
        row[15]=None; row[25]=None
    if raw.get('aporte_personal_iess') is None and not iess:
        row[27]=None
    if raw.get('impuesto_renta_registrado') is None and not val('retencion_adicional'):
        row[43]=None
    assert len(row)==len(HEADERS)==44
    return row,issues
