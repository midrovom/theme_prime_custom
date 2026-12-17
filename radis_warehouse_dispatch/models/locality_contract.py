"""Read-only ERP locality catalogue: complete snapshot, no sequence allocation."""
import re
from .logic import text
from .guide_numbers import read_last

MAX_ROWS = 10000


def optional_value(raw, field, warnings, numeric=False):
    """Normalize optional fixed-width ERP columns without guessing invalid data."""
    if raw is None or raw is False or (isinstance(raw, str) and not raw.strip()):
        return ''
    if numeric:
        if type(raw) is int:
            value = raw
        elif type(raw) is float and raw.is_integer():
            value = int(raw)
        elif isinstance(raw, str) and re.fullmatch(r'[0-9]{1,12}', raw.strip()):
            value = int(raw.strip())
        else:
            value = -1
        if 1 <= value <= 999:
            return '%03d' % value
    elif field=='ambiente':
        value = str(raw).strip() if type(raw) in (int,str) else ''
        if value in ('1','2'):
            return value
    elif field=='direccion':
        if isinstance(raw,str) and len(raw.strip())<=500:
            return raw.strip()
    # Do not discard the locality or silently invent emission information.
    warnings.append('%s inválido; no importado' % field)
    return ''


def snapshot(response):
    if not isinstance(response, dict) or response.get('success') is not True or response.get('carga_completa') is not True:
        raise ValueError('ERP no confirmó una carga completa de localidades.')
    rows = response.get('data')
    if not isinstance(rows, list) or type(response.get('total_registros')) is not int or response['total_registros'] != len(rows) or len(rows) > MAX_ROWS:
        raise ValueError('Cantidad de localidades inválida o incompleta.')
    seen = set()
    result = []
    for idx,row in enumerate(rows,1):
        if not isinstance(row, dict):
            raise ValueError('Fila %s de localidad inválida.' % idx)
        try:
            code = text(row.get('codigo'), 'codigo', 80)
        except ValueError as exc:
            raise ValueError('Fila %s: %s' % (idx,exc)) from None
        if code in seen:
            raise ValueError('Código de localidad duplicado: %s.' % code)
        seen.add(code)
        try:
            name = text(row.get('nombre'), 'nombre', 250)
        except ValueError as exc:
            raise ValueError('Localidad %s: %s' % (code,exc)) from None
        active = row.get('activo', True)
        if type(active) is not bool:
            raise ValueError('Localidad %s: indicador activo inválido.' % code)
        warnings = []
        address = optional_value(row.get('direccion'), 'direccion', warnings)
        est = optional_value(row.get('establecimiento'), 'establecimiento', warnings, numeric=True)
        point = optional_value(row.get('punto_emision'), 'punto_emision', warnings, numeric=True)
        env = optional_value(row.get('ambiente'), 'ambiente', warnings)
        # A missing or invalid sequence must clear any previous value.
        # Planning remains available even for rows not usable for numbering.
        try:
            last = read_last(row, est, point)
        except ValueError as exc:
            last = False
            warnings.append('ultimo_secuencial inválido. %s' % exc)
        label = code + ' — ' + name + (' ('+est+'-'+point+')' if est and point else '')
        result.append(dict(code=code, name=label, locality_name=name, origin=address,
                           establishment=est, emission_point=point, environment=env or False,
                           last_sequence=last, active=active, metadata_warning='; '.join(warnings) or False))
    return result
