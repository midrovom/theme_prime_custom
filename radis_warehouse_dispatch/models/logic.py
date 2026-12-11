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


def quantity(value):
    # Phase 1: discrete units, no fractional or negative quantities.
    if isinstance(value, bool):
        raise ValueError('Cantidad inválida')
    try:
        n = Decimal(str(value))
        if not n.is_finite() or n < 0 or n != n.to_integral_value() or n > 2147483647:
            raise ValueError('Cantidad inválida: se requieren unidades enteras no negativas')
        return int(n)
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
        sold, sent, pending = [quantity(line.get(k)) for k in ('cantidad_facturada','cantidad_despachada','cantidad_pendiente')]
        if sent > sold or pending > sold - sent:
            raise ValueError('Cantidades ERP inconsistentes')
        if type(line.get('requiere_serie')) is not bool:
            raise ValueError('Falta indicador booleano requiere_serie')
        normalized.append(dict(linea_id=line_id, sku=text(line.get('sku'), 'sku', 120),
            descripcion=text(line.get('descripcion'), 'descripcion'), cantidad_facturada=sold,
            cantidad_despachada=sent, cantidad_pendiente=pending, requiere_serie=line['requiere_serie']))
    return dict(documento_id=doc, numero_factura=text(data.get('numero_factura'),'numero_factura',120),
        fecha=text(data.get('fecha'),'fecha',10), clave_factura=digits(data['clave_factura'],49,'clave_factura') if data.get('clave_factura') else '',
        cliente=dict(nombre=text(customer.get('nombre'),'cliente.nombre'), identificacion=text(customer.get('identificacion'),'cliente.identificacion',30),
            direccion=text(customer.get('direccion'),'cliente.direccion'), ciudad=customer.get('ciudad') or ''), productos=normalized)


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
        n = quantity(l['cantidad'])
        if not n:
            continue
        match = current_by_id.get(l['linea_id'])
        if not match or match['sku'] != l['sku'] or match['requiere_serie'] != l['requiere_serie']:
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
