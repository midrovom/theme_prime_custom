"""Pure helpers for the printable copy. They never change stock, totals or the ERP message."""
from collections import defaultdict
from decimal import Decimal, ROUND_HALF_UP
import re

from .packaging_logic import factor, number, decompose
from .load_overview_logic import positive_mass

EMPTY = '—'
BRAND_RUC = '0992153903001'
FACTORS = ('factor_pallet', 'factor_caja', 'factor_placa')


def text(value):
    if isinstance(value, str):
        return value.strip()
    return str(value) if type(value) is int else ''


def normalized_unit(unit):
    return text(unit).lower().replace('m²','m2')


def unit_label(unit):
    return {'m2':'m²', 'unidad':'ud.', 'metro':'m', 'pallet':'pallet', 'caja':'caja'}.get(unit,unit)


def decimal_label(n, minimum=0):
    s = format(n, 'f')
    a, _, b = s.partition('.')
    b = b.rstrip('0').ljust(minimum,'0')
    return a + (','+b if b else '')


def source_index(rows, doc):
    """Only accept rows belonging to the original invoice in the exact warehouse."""
    matched = {}
    for r in rows:
        if not isinstance(r,dict):
            continue
        if any(text(r.get(k)) != text(v) for k,v in doc.items()):
            continue
        key = (text(r.get('linea_id')),text(r.get('sku')))
        if all(key):
            matched[key] = r if key not in matched else None
    return matched


def factors_for(unit, serial, source, planned=None, plate=None, historical=False):
    if serial:
        return (0,0,0)
    stored = (tuple(factor(x) for x in planned)
              if isinstance(planned,(tuple,list)) and len(planned)==3 else (0,0,0))
    provided = tuple(factor(source.get(k)) for k in FACTORS)
    # Reprints of earlier versions prefer the preparation's saved conversion.
    if (historical or not any(provided)) and any(stored):
        provided = stored
    p,b,l = provided
    if unit=='pallet':
        return (1,0,0)
    if unit=='caja':
        b = Decimal(1)
    return p,b,l or factor(plate)


def weight_for(qty,unit,source,product_kg=None):
    if unit=='kg':
        return qty
    rate = positive_mass(source.get('peso_unitario_kg')) or positive_mass(source.get('peso_kg_por_unidad_erp'))
    if rate:
        return qty * rate
    # The GET refers to the whole outstanding LINE, not the partial shipment.
    pending = factor(source.get('cantidad_pendiente'))
    mass = positive_mass(source.get('peso_pendiente_kg'))
    if mass and pending and qty <= pending:
        return mass * qty / pending
    rate = positive_mass(product_kg)
    return qty * rate if rate else None


def line_data(sku, description, quantity, unit, factors, mass=None):
    qty = number(quantity)
    if not qty:
        return None
    unit = normalized_unit(unit) or 'unidad'
    f = tuple(factor(x) for x in factors)
    p,b,l,loose = decompose(qty,f)
    values = [str(n) if coeff else EMPTY for n,coeff in zip((p,b,l),f)]
    return dict(sku=sku, description=description, unit=unit, quantity=format(qty,'f'),
                total=decimal_label(qty,2)+' '+unit_label(unit),
                pallets=values[0], boxes=values[1], plates=values[2],
                loose=(decimal_label(loose)+' '+unit_label(unit) if loose else '0') if any(f) else EMPTY,
                kg=format(mass,'f') if mass is not None else None)


def supplementary(sources):
    """Optional fields are whitelisted, never expose raw ERP JSON in a report."""
    def value(*names):
        for key in names:
            found = {text(r.get(key)) for r in sources if text(r.get(key))}
            if len(found)==1:
                return found.pop()
        return ''
    return dict(phone=value('telefono_destinatario','telefono_cliente','telefono','celular'),
                email=value('email_destinatario','email_cliente','email','correo'),
                condition=value('condicion_entrega','condicion_de_entrega'),
                seller=value('nombre_vendedor','vendedor'), comment=value('comentario_entrega','comentario'),
                observations=value('observaciones_guia','observaciones'),
                order=value('orden_despacho','numero_orden_despacho','numero_od'))


def pages(rows, guide=None, extra=None):
    # The last sheet needs room for the signatures. Fill it backwards first.
    # Intermediate pages can use that same space for more products.
    def lines(s, width):
        return sum(max(1,(len(v)+width-1)//width) for v in str(s or '').split('\n'))

    def cost_of(row):
        return max(lines(row['sku'],13),lines(row['description'],34),
                   lines(row['total'],12),lines(row['loose'],10))

    guide, extra = guide or {}, extra or {}
    address = guide.get('direccion_destino')
    header = sum(lines(value,width)-1 for value,width in (
        (address,76),(guide.get('direccion_origen'),76),(guide.get('ruta'),76),
        ((guide.get('localidad') or {}).get('razon_social'),36),
        ((guide.get('transportista') or {}).get('nombre'),32),
        ((guide.get('chofer') or {}).get('nombre'),32),
        ((guide.get('destinatario') or {}).get('nombre'),76),
        ((guide.get('documento_sustento') or {}).get('numero'),29)))
    notes = max(0,lines(extra.get('observations'),47)-4,
                sum(lines(extra.get(k),41)-1 for k in ('email','seller','comment','condition'))
                + lines(address,44)-2)
    limit = max(1,9-header-notes)
    groups, group, used = [], [], 0
    for row in reversed(rows):
        cost = cost_of(row)
        if group and used+cost > limit:
            groups.append(group[::-1])
            group,used = [],0
            limit = max(1,22-header)
        group.append(row)
        used+=cost
    if group:
        groups.append(group[::-1])
    # Avoid a nearly empty first page when one more product triggers a page break.
    groups.reverse()
    if len(groups)>1 and len(groups[0])<len(groups[1]):
        move = (len(groups[1])-len(groups[0]))//2
        if move and used + sum(map(cost_of, groups[1][:move])) <= limit:
            groups[0].extend(groups[1][:move])
            groups[1] = groups[1][move:]
    return [dict(rows=part,index=i+1,count=len(groups),last=i+1==len(groups))
            for i,part in enumerate(groups)]


def totals(rows):
    units = defaultdict(Decimal)
    known, weight = 0, Decimal(0)
    for row in rows:
        units[row['unit']] += number(row['quantity'])
        if row.get('kg') is not None:
            known += 1
            weight += Decimal(row['kg'])
    label = ' · '.join(decimal_label(v,2)+' '+unit_label(k) for k,v in sorted(units.items()))
    if known:
        rounded = weight.quantize(Decimal('0.01'),rounding=ROUND_HALF_UP)
        kg = ('<0,01' if weight and not rounded else decimal_label(rounded,2))+' kg'
        if known!=len(rows):
            kg+=' (parcial)'
    else:
        kg='Sin dato'
    return label,kg


def status(state, electronic):
    if state!='confirmed':
        return 'COPIA LOCAL · Pendiente de registro en RADIS y de autorización electrónica'
    return {'authorized':'AUTORIZADA', 'rejected':'NO AUTORIZADA', 'cancelled':'ANULADA'}.get(
        electronic,'REGISTRADA EN RADIS · Pendiente de autorización electrónica')


def date_label(day):
    s=text(day)
    return s.replace('-','.') if re.fullmatch(r'[0-9]{4}-[0-9]{2}-[0-9]{2}',s) else s
