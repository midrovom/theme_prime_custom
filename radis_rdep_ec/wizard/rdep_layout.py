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

def build_row(raw, c, defaults, simulation=False, calculated_utility=None):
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
    if not txt('rdep_galapagos'): note('Pendiente: rdep_galapagos')
    condition=txt('disability_condition')
    own_count=raw.get('registros_discapacidad')
    own_pct=raw.get('porcentaje_discapacidad')
    own_valid=own_count==1 and own_pct is not None and 0 < own_pct <= 100
    pct=c.get('disability_percent') if condition else None
    if not condition:
        if own_count == 0:
            condition='01'; pct=0
            note('Condición 01 propuesta; verificar si existe sustitución acreditada.')
        elif own_valid:
            condition='02'; pct=own_pct
            note('Discapacidad propia y porcentaje tomados de RADIS; verificar acreditación y vigencia.')
        else:
            note('Discapacidad de origen sin porcentaje válido, duplicada o ausente; revisar.')
    elif condition=='02':
        if not pct and own_valid:
            pct=own_pct
            note('Porcentaje propio tomado de RADIS; verificar acreditación.')
        elif own_valid and pct!=own_pct:
            note('Porcentaje manual difiere del origen RADIS; verificar justificación.')
    if condition=='01':
        pct=0
        if own_valid: note('Condición manual 01 contradice discapacidad propia de RADIS; revisar.')
    if condition in ('02','03') and not (pct is not None and 0 < pct <= 100):
        pct=None; note('Falta porcentaje acreditado de discapacidad propia o de la persona sustituida.')
    sub_type=txt('rdep_substitute_type'); sub_id=txt('rdep_substitute_id')
    if condition in ('01','02'):
        if sub_type not in (None,'N') or sub_id not in (None,'999'):
            note('No corresponde identificación de sustituido para condición 01/02; revisar datos manuales.')
        sub_type='N'; sub_id='999'
        note('N/999 provisional para no sustitución; verificar catálogo del ejercicio.')
    elif condition=='03':
        if sub_type not in ('C','E','P') or not sub_id or sub_id=='999':
            note('Sustituto: falta tipo y número reales de la persona representada.')
        elif sub_type=='C' and not (len(sub_id)==10 and sub_id.isascii() and sub_id.isdigit()):
            note('Cédula de persona sustituida inválida; revisar.')
    special=txt('rdep_special_condition')
    if not special and (own_valid or condition in ('02','03') or (raw.get('dependientes_discapacidad') or 0)>0):
        special='SI'; note('Condición especial SI propuesta por discapacidad propia/dependiente; verificar acreditación.')
    elif not special:
        note('Pendiente: rdep_special_condition')
    elif special=='NO' and own_valid:
        note('Condición especial NO contradice discapacidad de origen; revisar.')
    base=src('ingresos_base')
    x=val('rdep_reclassify_no_iess'); y=val('rdep_reclassify_exempt')
    if x+y>max(base,ZERO): note('Reclasificación supera ingreso base; corregir antes de declarar.')
    iess_income=base-x-y+val('otros_gravados_iess')
    no_iess=x+val('otros_gravados_no_iess')+val('indemnizaciones_gravadas')
    note('Materia gravada IESS provisional: ingreso base de nómina menos reclasificaciones. Indemnizaciones gravadas adicionales clasificadas provisionalmente como no IESS.')
    utilities=val('utilidades'); other=val('ingresos_otros_empleadores'); assumed=val('impuesto_asumido')
    if not utilities and simulation and calculated_utility is not None:
        utilities=money(calculated_utility)
        if utilities: note('SIMULACIÓN: utilidad calculada del ejercicio de generación, no pago acreditado ni necesariamente del año declarado.')
    elif not utilities and calculated_utility is not None and money(calculated_utility)>0:
        note('Existe reparto calculado, pero no utilidad percibida registrada en este ejercicio; usar simulación o trasladar al año de pago.')
    elif utilities and simulation and calculated_utility is not None:
        note('Se conserva utilidad registrada del año de pago; no se suma el reparto calculado.')
    def benefit(kind, label, monthly, provision, additional):
        registered=src(monthly)+val(additional)
        accrued=money(raw.get(provision))
        if accrued>ZERO:
            if not c.get('benefit_'+kind+'_reviewed') and not c.get('amounts_confirmed') and val(additional)==ZERO:
                if simulation:
                    registered+=accrued
                    note('SIMULACIÓN: '+label+' incluye provisión de '+str(accrued)+' además de lo mensualizado; no es pago acreditado. Conciliar período y duplicidades.')
                else:
                    note(label+': existe provisión de '+str(accrued)+' sin pago adicional registrado; revisar.')
            elif val(additional)!=ZERO and not c.get('benefit_'+kind+'_reviewed'):
                note(label+': se conserva pago adicional existente sin sumar provisión; conciliar si queda saldo.')
        if registered==ZERO and kind=='dec3' and accrued<=ZERO and money(raw.get('ingresos_base'))>ZERO:
            note('Décimo tercero sin pago ni provisión positiva; revisar rubros y estado de roles.')
        return registered
    dec3=benefit('dec3','Décimo tercero','decimo_tercero_mensual','provision_decimo_tercero','decimo_tercero_adicional')
    dec4=benefit('dec4','Décimo cuarto','decimo_cuarto_mensual','provision_decimo_cuarto','decimo_cuarto_adicional')
    reserve=benefit('reserve','Fondos de reserva','fondos_reserva_mensual','fondos_reserva_acumulados','fondos_reserva_adicional')
    exempt=y+val('otros_exentos')+val('indemnizaciones_exentas')
    employer=iess_income+no_iess+utilities+assumed
    iess=src('aporte_personal_iess'); iess_other=val('iess_otros_empleadores')
    ex_dis=val('exoneracion_discapacidad'); ex_age=val('exoneracion_tercera_edad')
    taxable=max(ZERO,employer+other-iess-iess_other-ex_dis-ex_age)
    if ex_dis and ex_age: note('Revisar concurrencia de exoneraciones; base preliminar no valida límites ni compatibilidad.')
    tax=rebate=net=None
    if c.get('rdep_tax_entered') and not simulation:
        tax=val('rdep_tax_due'); rebate=val('rdep_tax_rebate'); net=max(ZERO,tax-rebate)
        note('Impuesto causado y rebaja ingresados externamente; no recalculados por el módulo.')
    else: note('Impuesto causado y rebaja pendientes o simulación; columnas AM:AO sin valor.')
    if raw.get('ingresos_base') is None or raw.get('aporte_personal_iess') is None:
        note('Base gravada incompleta por datos de origen ausentes.')
        taxable=None
    id_type=txt('identification_type_override') or raw.get('tipo_identificacion_sri')
    ident=txt('identification_override') or raw.get('identificacion')
    if not id_type or not ident: note('Identificación incompleta.')
    row=[txt('rdep_galapagos'),special,c.get('family_count',0),id_type,ident,raw.get('apellidos'),raw.get('nombres'),fallback('establishment','establishment'),fallback('fiscal_residence','residence'),fallback('rdep_country','country'),fallback('rdep_treaty','treaty'),condition,pct,sub_type,sub_id,iess_income,no_iess,utilities,other,assumed,dec3,dec4,reserve,val('rdep_salary_digno'),exempt,employer,fallback('rdep_net_salary','net_salary'),iess,iess_other,*[val('gastos_'+k) for k in ('vivienda','salud','educacion','alimentacion','vestimenta','turismo')],ex_dis,ex_age,taxable,tax,rebate,net,val('retenciones_otros_empleadores'),assumed,src('impuesto_renta_registrado')+val('retencion_adicional')]
    if raw.get('ingresos_base') is None:
        row[15]=None; row[25]=None
    if raw.get('aporte_personal_iess') is None and not iess:
        row[27]=None
    if raw.get('impuesto_renta_registrado') is None and not val('retencion_adicional'):
        row[43]=None
    assert len(row)==len(HEADERS)==44
    return row,issues
