"""Pure contract and Ecuador access-key helpers. No Odoo dependency."""
import re
import hashlib
from decimal import Decimal, InvalidOperation


def text(value, field, maxlen=500):
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > maxlen:
        raise ValueError('Campo inválido: ' + field)
    return value.strip()


def digits(value, length, field):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9]{%d}' % length, value):
        raise ValueError('Formato numérico inválido: ' + field)
    return value


UNITS = ('unidad', 'm2', 'metro', 'kg', 'caja', 'pallet')

def quantity(value, unit='unidad', serial=False):
    if unit not in UNITS:
        raise ValueError('Unidad no reconocida')
    # ERP may send fractional quantities even for generic unit/caja/pallet. Only serial items are indivisible.
    if isinstance(value, bool):
        raise ValueError('Cantidad inválida')
    try:
        n = Decimal(str(value))
        if not n.is_finite() or n < 0 or (n != n.to_integral_value() if serial else n != n.quantize(Decimal('0.000001'))) or n > 2147483647:
            raise ValueError('Cantidad inválida: máximo 6 decimales, saldo no negativo y cantidades enteras para productos con serie')
        return int(n) if n == n.to_integral_value() else float(n)
    except (InvalidOperation, TypeError, OverflowError):
        raise ValueError('Cantidad inválida') from None


def invoice(data, company, warehouse, document=None):
    if not isinstance(data, dict):
        raise ValueError('Detalle ERP inválido')
    if data.get('empresa') != company or data.get('bodega') != warehouse or data.get('tipo_documento') != 'FA':
        raise ValueError('El documento ERP no pertenece a la empresa/bodega/tipo solicitado')
    doc = text(data.get('documento_id'), 'documento_id', 120)
    if document is not None and doc != document:
        raise ValueError('Identidad de factura no coincide')
    customer = data.get('cliente')
    if not isinstance(customer, dict):
        raise ValueError('Cliente ERP inválido')
    lines = data.get('productos')
    if not isinstance(lines, list) or not lines or len(lines) > 2000:
        raise ValueError('Detalle de productos ausente o excede límite')
    seen = set()
    normalized = []
    for line in lines:
        if not isinstance(line, dict):
            raise ValueError('Línea inválida')
        line_id = text(line.get('linea_id'), 'linea_id', 120)
        if line_id in seen:
            raise ValueError('Identificador de línea repetido')
        seen.add(line_id)
        unit = line.get('unidad') or 'unidad'
        sold, sent, pending = [quantity(line.get(k), unit, serial=line.get('requiere_serie') is True) for k in ('cantidad_facturada','cantidad_despachada','cantidad_pendiente')]
        if sent > sold or Decimal(str(pending)) > Decimal(str(sold)) - Decimal(str(sent)):
            raise ValueError('Cantidades ERP inconsistentes')
        if type(line.get('requiere_serie')) is not bool:
            raise ValueError('Falta indicador booleano requiere_serie')
        if line['requiere_serie'] and unit != 'unidad':
            raise ValueError('Producto serializado debe usar unidad')
        normalized.append(dict(unidad=unit, unidad_informada=bool(line.get('unidad')), linea_id=line_id, sku=text(line.get('sku'), 'sku', 120),
            descripcion=text(line.get('descripcion'), 'descripcion'), cantidad_facturada=sold,
            cantidad_despachada=sent, cantidad_pendiente=pending, requiere_serie=line['requiere_serie']))
    return dict(documento_id=doc, numero_factura=text(data.get('numero_factura'),'numero_factura',120),
        fecha=text(data.get('fecha'),'fecha',10), clave_factura=digits(data['clave_factura'],49,'clave_factura') if data.get('clave_factura') else '',
        cliente=dict(nombre=text(customer.get('nombre'),'cliente.nombre'), identificacion=text(customer.get('identificacion'),'cliente.identificacion',30),
            direccion=text(customer.get('direccion'),'cliente.direccion'), ciudad=customer.get('ciudad') or '', codigo=text(customer['codigo'],'cliente.codigo',120) if customer.get('codigo') else '', destino_codigo=text(customer.get('destino_codigo') or data.get('destino_codigo'),'destino_codigo',80) if customer.get('destino_codigo') or data.get('destino_codigo') else ''), productos=normalized)


def locality(data, company, code=None):
    if not isinstance(data, dict) or data.get('empresa') != company:
        raise ValueError('Localidad de otra empresa o inválida')
    key = text(data.get('codigo'), 'localidad', 80)
    if code is not None and key != code:
        raise ValueError('Localidad incorrecta')
    env = data.get('ambiente')
    if env not in ('1','2'):
        raise ValueError('Ambiente debe ser 1 o 2')
    return dict(empresa=company, codigo=key, nombre=text(data.get('nombre'),'nombre localidad'),
        ruc=digits(data.get('ruc'),13,'ruc'), razon_social=text(data.get('razon_social'),'razon_social'),
        establecimiento=digits(data.get('establecimiento'),3,'establecimiento'),
        punto_emision=digits(data.get('punto_emision'),3,'punto_emision'), ambiente=env,
        direccion=text(data.get('direccion'),'direccion localidad'),
        ultimo_secuencial=digits(data.get('ultimo_secuencial'),9,'ultimo_secuencial'))


def access_key(date, ruc, environment, establishment, point, sequence, code):
    base = date.strftime('%d%m%Y') + '06' + digits(ruc,13,'ruc') + digits(environment,1,'ambiente') + digits(establishment,3,'establecimiento') + digits(point,3,'punto') + digits(sequence,9,'secuencial') + digits(code,8,'codigo numerico') + '1'
    if environment not in ('1','2') or int(sequence) == 0:
        raise ValueError('Ambiente/secuencial inválido')
    result = 11 - sum(int(d)*(2+i%6) for i,d in enumerate(reversed(base)))%11
    return base + str(0 if result == 11 else 1 if result == 10 else result)


def numeric_code(uid):
    return str(int(hashlib.sha256(uid.encode()).hexdigest(),16)%100000000).zfill(8)


def validate_picks(lines, current, complete=False):
    current_by_id = {l['linea_id']:l for l in current}
    count = 0
    used = set()
    for l in lines:
        unit = l.get('unidad','unidad')
        n = quantity(l['cantidad'], unit, serial=l['requiere_serie'])
        if not n:
            continue
        match = current_by_id.get(l['linea_id'])
        if not match or match['sku'] != l['sku'] or match['requiere_serie'] != l['requiere_serie'] or match.get('unidad','unidad') != unit:
            raise ValueError('La línea %s cambió en el ERP' % l['linea_id'])
        if n > match['cantidad_pendiente']:
            raise ValueError('SKU %s: solicitado %s, pendiente ERP %s' % (l['sku'], n, match['cantidad_pendiente']))
        ss = l.get('series', [])
        if l['requiere_serie'] and len(ss) != n:
            raise ValueError('El número de series no coincide con la cantidad')
        if not l['requiere_serie'] and ss:
            raise ValueError('Producto sin control de serie')
        for s in ss:
            if s in used:
                raise ValueError('Serie duplicada en el despacho')
            used.add(s)
        count += n
    if complete and count == 0:
        raise ValueError('Prepare al menos una unidad')
    return count


def confirmed_references(response, picked_keys):
    """The ERP returns identifiers only; the guide content originates in Odoo."""
    if not isinstance(response, dict) or response.get('estado') != 'confirmed':
        raise ValueError('Falta confirmación definitiva ERP')
    external = text(response.get('guia_id_externo'), 'guia_id_externo', 160)
    rows = response.get('lineas_guia')
    if not isinstance(rows, list):
        raise ValueError('Falta correspondencia de líneas de guía ERP')
    mapping = {}
    ids = set()
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('Referencia de línea inválida')
        source = text(row.get('linea_id_factura'), 'linea_id_factura', 120)
        target = text(row.get('linea_id_guia'), 'linea_id_guia', 160)
        if source in mapping or target in ids:
            raise ValueError('Identificadores de línea duplicados')
        mapping[source] = target
        ids.add(target)
    if set(mapping) != set(picked_keys):
        raise ValueError('Referencias ERP no corresponden a las líneas despachadas')
    return external, mapping
