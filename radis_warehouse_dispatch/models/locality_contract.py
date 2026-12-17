"""Read-only ERP locality catalogue: complete snapshot, no sequence allocation."""
from .logic import text, digits

MAX_ROWS = 10000

def snapshot(response):
    if not isinstance(response, dict) or response.get('success') is not True or response.get('carga_completa') is not True:
        raise ValueError('ERP no confirmó una carga completa de localidades.')
    rows = response.get('data')
    if not isinstance(rows, list) or type(response.get('total_registros')) is not int or response['total_registros'] != len(rows) or len(rows) > MAX_ROWS:
        raise ValueError('Cantidad de localidades inválida o incompleta.')
    seen = set()
    result = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('Fila de localidad inválida.')
        code = text(row.get('codigo'), 'codigo', 80)
        if code in seen:
            raise ValueError('Código de localidad duplicado.')
        seen.add(code)
        name = text(row.get('nombre'), 'nombre', 250)
        address = text(row['direccion'], 'direccion', 500) if row.get('direccion') else ''
        est = digits(row['establecimiento'], 3, 'establecimiento') if row.get('establecimiento') else ''
        point = digits(row['punto_emision'], 3, 'punto_emision') if row.get('punto_emision') else ''
        env = row.get('ambiente') or ''
        if env not in ('', '1', '2'):
            raise ValueError('Ambiente de localidad inválido.')
        active = row.get('activo', True)
        if type(active) is not bool:
            raise ValueError('Indicador activo de localidad inválido.')
        # The requested company scopes the catalogue. No issuer/sequence
        # data from this read-only response is used to authorize a guide.
        label = code + ' — ' + name + (' ('+est+'-'+point+')' if est and point else '')
        result.append(dict(code=code, name=label, locality_name=name, origin=address,
                           establishment=est, emission_point=point, environment=env or False, active=active))
    return result
