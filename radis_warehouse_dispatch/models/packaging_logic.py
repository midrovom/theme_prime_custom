"""Physical packaging is an input method, not an inventory UoM conversion."""
from decimal import Decimal, InvalidOperation

MAX = Decimal('2147483647')
STEP = Decimal('0.000001')


def number(value):
    if isinstance(value, bool):
        raise ValueError('Cantidad inválida')
    try:
        n = Decimal(str(value))
        if not n.is_finite() or n < 0 or n > MAX or n != n.quantize(STEP):
            raise ValueError('Cantidad o factor inválido: máximo seis decimales y no negativo.')
        return n
    except (InvalidOperation, TypeError, OverflowError):
        raise ValueError('Cantidad o factor inválido.') from None


def factor(value):
    if value is None or value is False or value == '':
        return Decimal(0)
    try:
        return number(value)
    except ValueError:
        return Decimal(0)


def conversion(pallets, boxes, plates, extra, factors):
    """All factors are expressed in the ERP base unit per single package.
    Integer packaging counts, decimal loose base quantity, exact arithmetic.
    Never silently round or count a missing conversion as zero.
    """
    result = number(extra)
    for name, count, coefficient in zip(('pallets','cajas','placas'), (pallets, boxes, plates), factors):
        n = number(count)
        if n != n.to_integral_value():
            raise ValueError('Ingrese un número entero de '+name+'.')
        if n:
            f = factor(coefficient)
            if f <= 0:
                raise ValueError('No existe un factor válido para '+name+'.')
            result += n*f
    return number(result)


def suggestion(quantity, factors, unit="m²"):
    """A non-binding decomposition of the outstanding area. Not stock by package."""
    fs = tuple(factor(x) for x in factors)
    if not any(fs):
        return ''
    try:
        remainder = number(quantity)
    except ValueError:
        return ''
    if not remainder:
        return ''
    parts = []
    for label, f in zip(('pallet(s)', 'caja(s)', 'placa(s)'), fs):
        if not f:
            continue
        count = int(remainder // f)
        remainder -= count*f
        if count:
            parts.append(f'{count} {label}')
    if remainder:
        parts.append(f'{format(remainder.normalize(), "f")} {unit} sueltos')
    return ' + '.join(parts)


def decompose(quantity, factors):
    """Return complete packages plus exact loose base quantity; no rounding up."""
    remainder = number(quantity)
    counts = []
    for value in factors:
        coefficient = factor(value)
        count = min(int(MAX), int(remainder // coefficient)) if coefficient else 0
        counts.append(count)
        remainder -= count * coefficient
    return (*counts, remainder)

def readable_packaging(quantity, factors, unit='unidad ERP'):
    if not any(factor(x) for x in factors):
        return 'Sin equivalencias de embalaje'
    try:
        quantity = number(quantity)
        return suggestion(quantity, factors, unit) or '0'
    except ValueError:
        return 'Cantidad no válida'


def display_number(value):
    return format(number(value).normalize(), 'f')


def target_parts(quantity, factors, unit='unidad ERP'):
    """Explicit counts for the actual remaining amount, including zero/missing factors.
    Counts are a mathematical suggestion, not physical inventory. JSON-safe values.
    """
    coefficients = tuple(factor(f) for f in factors)
    p, b, l, loose = decompose(quantity, coefficients)
    return [
        {'key': key, 'label': label, 'value': str(count) if f else '—',
         'available': bool(f), 'factor': display_number(f) if f else ''}
        for key, label, count, f in zip(('pallet', 'box', 'plate'),
            ('Pallets', 'Cajas', 'Placas'), (p,b,l), coefficients)
    ] + [{'key':'loose','label':unit+' suelta' if unit != 'm²' else 'm² sueltos',
          'value':display_number(loose),'available':True,'factor':''}]


def target_summary(quantity, factors, unit='unidad ERP'):
    try:
        return ' · '.join('%s: %s' % (part['label'], part['value'] if part['available'] else 'sin factor')
                          for part in target_parts(quantity, factors, unit))
    except ValueError:
        return 'Cantidad o equivalencia inválida'


def _unit_label(unit, quantity, loose=False):
    unit = 'm²' if unit in ('m2', 'm²') else (unit or 'unidad')
    if unit == 'unidad':
        return ('unidad suelta' if quantity == 1 else 'unidades sueltas') if loose else ('unidad' if quantity == 1 else 'unidades')
    return unit + (' sueltos' if loose else '')


def compact_breakdown(quantity, factors, unit='unidad', counts=None):
    """Exact equivalent; use entered counts for the live input preview."""
    try:
        if counts is None:
            p, b, l, loose = decompose(quantity, factors)
        else:
            if conversion(*counts, factors) != number(quantity):
                raise ValueError('El desglose no coincide con el total.')
            p, b, l, loose = map(number, counts)
    except ValueError:
        return ''
    if not any(factor(f) for f in factors):
        return ''
    parts = [f'{display_number(count)} {singular if count == 1 else plural}'
             for count, singular, plural in ((p,'pallet','pallets'),(b,'caja','cajas'),(l,'placa','placas')) if count]
    if loose:
        parts.append(f'{display_number(loose)} {_unit_label(unit, loose, True)}')
    return ' + '.join(parts)


def compact_quantity(quantity, factors, unit='unidad', counts=None):
    """The equals sign explicitly identifies a decomposition, never an addition."""
    n = number(quantity)
    unit = 'm²' if unit == 'm2' else (unit or 'unidad')
    total = f'{display_number(n)} {_unit_label(unit, n)}'
    detail = compact_breakdown(n, factors, unit, counts)
    return f'{total} = {detail}' if detail else total


def quantity_display(quantity, factors, unit='unidad'):
    """Structured, JSON-safe version for the visual picking map."""
    total, _, distribution = compact_quantity(quantity, factors, unit).partition(' = ')
    return {'total': total, 'distribution': distribution}


def loose_needed(quantity, factors, extra=0):
    # Without a plate conversion the loose input is essential for partial boxes.
    return not factor(factors[2]) or bool(decompose(quantity, factors)[3]) or bool(extra)


PACKAGE_FIELDS=('pack_pallets','pack_boxes','pack_plates','pack_extra')
FACTOR_FIELDS=('pack_pallet_factor','pack_box_factor','pack_plate_factor')


def initial_packaging(quantity, factors):
    """Initialize all four fields together, including zero and loose quantity."""
    counts=decompose(quantity,factors)
    return dict(zip(PACKAGE_FIELDS,map(float,counts)))
