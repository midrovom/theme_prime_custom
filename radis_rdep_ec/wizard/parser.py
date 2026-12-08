import csv
import io
import re
import zipfile
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from openpyxl import load_workbook

SPEC = {'empresa': 'INTEGER', 'ruc': 'TEXT', 'razon_social': 'TEXT', 'ejercicio': 'INTEGER', 'codigo_persona': 'BIGINT', 'tipo_identificacion': 'TEXT', 'identificacion': 'TEXT', 'apellidos': 'TEXT', 'nombres': 'TEXT', 'meses_pagados': 'BIGINT', 'roles_pagados': 'BIGINT', 'roles_pendientes': 'BIGINT', 'liquidaciones_pagadas': 'BIGINT', 'liquidaciones_pendientes': 'BIGINT', 'sueldo': 'NUMERIC', 'horas_suplementarias': 'NUMERIC', 'horas_extras': 'NUMERIC', 'comisiones': 'NUMERIC', 'movilizacion': 'NUMERIC', 'ingresos_base': 'NUMERIC', 'decimo_tercero_mensual': 'NUMERIC', 'decimo_cuarto_mensual': 'NUMERIC', 'fondos_reserva_mensual': 'NUMERIC', 'provision_decimo_tercero': 'NUMERIC', 'provision_decimo_cuarto': 'NUMERIC', 'fondos_reserva_acumulados': 'NUMERIC', 'provision_vacaciones': 'NUMERIC', 'aporte_personal_iess': 'NUMERIC', 'impuesto_renta_registrado': 'NUMERIC', 'aporte_patronal_iess': 'NUMERIC', 'rubros_sin_valor': 'BIGINT', 'version_esquema': 'TEXT', 'tipo_identificacion_sri': 'TEXT', 'fecha_nacimiento': 'DATE', 'edad': 'INTEGER', 'pais_domicilio': 'INTEGER', 'registros_discapacidad': 'BIGINT', 'porcentaje_discapacidad': 'INTEGER', 'dependientes_activos': 'BIGINT', 'dependientes_discapacidad': 'BIGINT', 'primer_inicio_contrato': 'DATE', 'ultimo_fin_contrato': 'DATE', 'contratos_en_periodo': 'BIGINT', 'contratos_sin_fin': 'BIGINT', 'observacion_identificacion': 'TEXT'}
OPTIONAL = {"dias_nomina": "INTEGER", "cargas_utilidades_candidatas": "INTEGER", "cargas_sri_candidatas": "INTEGER", "correo_electronico": "TEXT"}
SPEC.update(OPTIONAL)
MONEY = [k for k,v in SPEC.items() if v == 'NUMERIC']
COUNTS = [k for k,v in SPEC.items() if v in ('INTEGER','BIGINT')]
MAX_ROWS = 20000
MAX_BYTES = 20 * 1024 * 1024
REQUIRED = {'empresa','ruc','ejercicio','codigo_persona','version_esquema'}
TEXT_IDS = {'ruc','identificacion','codigo_persona'}

class ImportErrorRdep(ValueError):
    pass

def _convert(key, v):
    if v is None or (isinstance(v,str) and not v.strip()):
        if key in REQUIRED:
            raise ImportErrorRdep(f'{key}: campo obligatorio')
        return None
    # Excel puede convertir el identificador de esquema 1.0 a un número 1.
    # Normalizar exclusivamente esta versión conocida; no modificar documentos.
    if key == 'version_esquema':
        if isinstance(v, str) and v.strip() in ('1', '1.0'):
            return '1.0'
        if type(v) in (int, float) and v == 1:
            return '1.0'
        raise ImportErrorRdep('version_esquema: versión no soportada; se espera 1.0')
    if key in TEXT_IDS and not isinstance(v,str):
        # El codigo interno es entero; los documentos deben conservar ceros iniciales.
        if key != 'codigo_persona':
            raise ImportErrorRdep(f'{key}: el documento debe estar almacenado como texto en Excel')
    kind = SPEC[key]
    if kind in ('INTEGER','BIGINT','NUMERIC'):
        if isinstance(v,bool):
            raise ImportErrorRdep(f'{key}: valor booleano no válido')
        if key == 'codigo_persona' and isinstance(v,(int,float)) and abs(v) >= 10**15:
            raise ImportErrorRdep('codigo_persona: exportar como texto para evitar pérdida de precisión')
        try:
            s = str(v).strip()
            if ',' in s or not re.fullmatch(r'[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?',s):
                raise ValueError()
            d = Decimal(s)
            if not d.is_finite() or abs(d) >= Decimal('1e18'):
                raise ValueError()
            if kind != 'NUMERIC':
                if d != d.to_integral_value() or (kind == 'INTEGER' and not -2147483648 <= d <= 2147483647):
                    raise ValueError()
                if key != 'codigo_persona' and abs(d) > 2147483647:
                    raise ValueError()
                return str(int(d)) if key == 'codigo_persona' else int(d)
            if d != d.quantize(Decimal('0.01')) or abs(d) >= Decimal('1e13'):
                raise ValueError()
            return format(d.quantize(Decimal('0.01')), 'f')
        except (InvalidOperation, ValueError, OverflowError):
            raise ImportErrorRdep(f'{key}: número no válido (usar punto decimal, sin separadores de miles)') from None
    if kind == 'DATE':
        if isinstance(v,datetime):
            v=v.date()
        if isinstance(v,date):
            return v.isoformat()
        try:
            return date.fromisoformat(str(v).strip()).isoformat()
        except ValueError:
            raise ImportErrorRdep(f'{key}: fecha inválida; usar AAAA-MM-DD') from None
    if not isinstance(v,str):
        raise ImportErrorRdep(f'{key}: debe ser texto')
    return v.strip()

def _rows(raw, filename):
    if not raw or len(raw) > MAX_BYTES:
        raise ImportErrorRdep('Archivo vacío o superior a 20 MB')
    if filename.lower().endswith('.xlsx'):
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            if len(z.infolist()) > 500 or sum(i.file_size for i in z.infolist()) > 100*1024*1024:
                raise ImportErrorRdep('Excel demasiado grande al descomprimir')
        book=load_workbook(io.BytesIO(raw),read_only=True,data_only=False,keep_links=False)
        try:
            sheet=book.active
            if sheet.max_column and sheet.max_column > len(SPEC):
                raise ImportErrorRdep('Excel contiene columnas adicionales')
            for row in sheet.iter_rows(max_col=len(SPEC)):
                if any(c.data_type == 'f' for c in row):
                    raise ImportErrorRdep('No se admiten fórmulas en el archivo de origen')
                values = [c.value for c in row]
                while values and values[-1] is None:
                    values.pop()
                yield values
        finally:
            book.close()
    elif filename.lower().endswith('.csv'):
        text=raw.decode('utf-8-sig')
        dialect=csv.Sniffer().sniff(text.splitlines()[0],delimiters=',;\t')
        yield from csv.reader(io.StringIO(text),dialect)
    else:
        raise ImportErrorRdep('Usar archivo .xlsx o .csv UTF-8')

def parse(raw,filename,empresa,anio,ruc):
    iterator=_rows(raw,filename)
    try:
        header=next(iterator,None)
        if not header:
            raise ImportErrorRdep('No se encontraron encabezados')
        header=[str(x).strip().lower() if x is not None else '' for x in header]
        if len(set(header))!=len(header) or not (set(SPEC)-set(OPTIONAL)) <= set(header) or not set(header) <= set(SPEC):
            raise ImportErrorRdep('Encabezados incompatibles. Faltan: %s. Sobran: %s' % (', '.join(sorted(set(SPEC)-set(header))), ', '.join(sorted(set(header)-set(SPEC)))))
        records={}
        for line,row in enumerate(iterator,2):
            if line > MAX_ROWS+1:
                raise ImportErrorRdep('Máximo 20.000 filas por archivo')
            if all(v is None or v == '' for v in row):
                continue
            if len(row) < len(header) and filename.lower().endswith(".xlsx"):
                row += [None]*(len(header)-len(row))
            if len(row)!=len(header):
                raise ImportErrorRdep(f'Fila {line}: número de columnas incorrecto')
            try:
                d={k:_convert(k,v) for k,v in zip(header,row)}
                for k in OPTIONAL:
                    d.setdefault(k,None)
                if d['empresa']!=empresa or d['ejercicio']!=anio or d['ruc']!=ruc:
                    raise ImportErrorRdep('empresa, ejercicio o RUC no coinciden con el período seleccionado')
                if d['version_esquema']!='1.0':
                    raise ImportErrorRdep('versión de esquema no soportada')
                if int(d['codigo_persona'])<=0 or d['codigo_persona'] in records:
                    raise ImportErrorRdep('código de persona no válido o duplicado')
                for k in COUNTS:
                    if k not in ('codigo_persona',) and d[k] is not None and d[k] < 0:
                        raise ImportErrorRdep(f'{k}: valor negativo no permitido')
                if d['porcentaje_discapacidad'] is not None and d['porcentaje_discapacidad']>100:
                    raise ImportErrorRdep('porcentaje de discapacidad fuera de rango')
                records[d['codigo_persona']]=d
            except ImportErrorRdep as exc:
                raise ImportErrorRdep(f'Fila {line}: {exc}') from None
        if not records:
            raise ImportErrorRdep('El archivo no contiene trabajadores')
        return records
    finally:
        iterator.close()
