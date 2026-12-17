"""Numeración de guías 06. Sin llamadas de red ni commits propios."""
import re

MAX_NUMBER = 999_999_999
LAST_KEYS = ('ultimo_secuencial', 'ultimo_numero_guia', 'ultima_guia', 'ultimo_secuencial_guia')


def read_last(row, establishment, point):
    """Return False if absent. Zero must be explicit, never inferred."""
    results = set()
    for key in LAST_KEYS:
        if key not in row:
            continue
        raw = row[key]
        if raw is None or (type(raw) is str and not raw.strip()):
            raise ValueError('El último secuencial viene vacío')
        if type(raw) not in (str, int):
            raise ValueError('El último secuencial debe ser texto o entero')
        value = str(raw).strip()
        match = re.fullmatch(r'(?:([0-9]{3})-([0-9]{3})-)?([0-9]{1,9})', value)
        if not match:
            raise ValueError('El último secuencial requiere de 1 a 9 dígitos')
        if match[1] and (match[1], match[2]) != (establishment, point):
            raise ValueError('La última guía corresponde a otra serie')
        results.add(match[3].zfill(9))
    if len(results) > 1:
        raise ValueError('Se recibieron dos últimos secuenciales distintos')
    return results.pop() if results else False


def issuer(value):
    value = (value or '').strip().upper()
    if value.startswith('EC'):
        value = value[2:].strip()
    if not re.fullmatch('[0-9]{13}', value):
        raise ValueError('Configure el RUC de 13 dígitos de la compañía en Odoo')
    return value


def series_key(locality):
    env = locality.get('ambiente')
    est, point = locality.get('establecimiento'), locality.get('punto_emision')
    if env not in ('1', '2') or not all(re.fullmatch(r'[0-9]{3}', x or '') and x != '000' for x in (est, point)):
        raise ValueError('Verifique ambiente, establecimiento y punto de emisión de la localidad')
    return '/'.join((issuer(locality.get('ruc')), env, est, point))


def formatted(loc, number):
    if type(number) is not int or not 0 <= number <= MAX_NUMBER:
        raise ValueError('Serie de guías agotada')
    return '%s-%s-%09d' % (loc['establecimiento'], loc['punto_emision'], number)


def floor_from_get(loc, local_floor):
    value = loc.get('ultimo_secuencial')
    if not isinstance(value, str) or not re.fullmatch('[0-9]{9}', value):
        raise ValueError('Falta ultimo_secuencial válido en el GET de la localidad %s' % loc['codigo'])
    return max(int(value), local_floor)


def allocate(cr, loc, local_floor, count):
    """Atomic range. Rollback restores the counter if any dispatch in this lot fails."""
    key = series_key(loc)
    floor = floor_from_get(loc, local_floor)
    if type(count) is not int or not 1 <= count <= 100:
        raise ValueError('Se requieren de 1 a 100 salidas')
    if floor + count > MAX_NUMBER:
        raise ValueError('Serie agotada. El lote excede el secuencial 999999999')
    cr.execute("""
        INSERT INTO radis_dispatch_guide_counter (series, last_number) VALUES (%s, %s)
        ON CONFLICT (series) DO UPDATE
           SET last_number = GREATEST(radis_dispatch_guide_counter.last_number, %s) + %s
         WHERE radis_dispatch_guide_counter.last_number <= %s
        RETURNING last_number
    """, (key, floor + count, floor, count, MAX_NUMBER - count))
    row = cr.fetchone()
    if not row:
        raise ValueError('Serie agotada. No se asignaron números al lote')
    return range(row[0] - count + 1, row[0] + 1)
