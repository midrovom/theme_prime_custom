"""Indicative pending freight metrics, never used to authorize a dispatch."""
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from .packaging_logic import factor, number

ZERO = Decimal(0)


def positive_mass(value):
    """Optional positive weight, with no conversion inferred from an ambiguous key."""
    if isinstance(value, bool):
        return None
    try:
        val = Decimal(str(value))
        return val if val.is_finite() and ZERO < val <= Decimal('2147483647') else None
    except (InvalidOperation, TypeError, ValueError, OverflowError):
        return None


def line_load(pending, unit, serial_status, source, product_weight_kg=None):
    """Return known pending kg and full pallets, or None for each unknown metric.
    Payload weights must explicitly refer to this line and be in kg.
    No cross-SKU packing and no rounding up to a whole pallet.
    """
    try:
        qty = number(pending)
    except ValueError:
        return None, None
    if not qty:
        return ZERO, 0
    unit = unit.strip().lower() if isinstance(unit, str) else ''
    source = source if isinstance(source, dict) else {}
    # Line weight pending (if supplied) wins; otherwise derive only from a known unit.
    weight = positive_mass(source.get('peso_pendiente_kg'))
    if weight is None:
        if unit == 'kg':
            weight = qty
        else:
            per_unit = (positive_mass(source.get('peso_unitario_kg'))
                        or positive_mass(source.get('peso_kg_por_unidad_erp'))
                        or positive_mass(product_weight_kg))
            weight = qty * per_unit if per_unit is not None else None
    if unit == 'pallet':
        pallets = int(qty)
    else:
        pallet_factor = factor(source.get('factor_pallet')) if serial_status == 'no' else ZERO
        pallets = int(qty // pallet_factor) if pallet_factor else None
    return weight, pallets


def totals(lines):
    """Totals of known quantities and coverage counts (not an inferred full total)."""
    weight = ZERO
    pallets = known_weight = known_pallets = missing_weight = missing_pallets = 0
    for mass, count in lines:
        if mass is None:
            missing_weight += 1
        else:
            weight += mass
            known_weight += 1
        if count is None:
            missing_pallets += 1
        else:
            pallets += count
            known_pallets += 1
    return dict(weight=weight, pallets=pallets, known_weight=known_weight,
                known_pallets=known_pallets, missing_weight=missing_weight,
                missing_pallets=missing_pallets)


def format_mass(value):
    if ZERO < value < Decimal('0.001'):
        return '<0,001 kg'
    rounded = value.quantize(Decimal('0.001'), rounding=ROUND_HALF_UP)
    s = format(rounded, ',.3f').rstrip('0').rstrip('.')
    return s.translate(str.maketrans({',':'.','.':','})) + ' kg'


def preparation_scope(state, order_priority, order_day, tasks):
    """Priority and range of the most relevant tasks for a preparation.
    Published/open non-deferred balances take precedence over deferred balances.
    After collection, retain the historical schedule (doesn't report overdue).
    """
    def priority(value):
        return value if value in ('0','1','2') else '0'
    work = [t for t in tasks if t['assigned'] > 0]
    open_tasks = [t for t in work if t['remaining'] > 0 and not t['deferred']]
    deferred = [t for t in work if t['remaining'] > 0 and t['deferred']]
    if state in ('closed','cancelled'):
        chosen, scope = work, 'done'
    elif open_tasks:
        chosen, scope = open_tasks, 'draft' if state == 'draft' else 'pending'
    elif deferred:
        chosen, scope = deferred, 'deferred'
    elif work:
        chosen, scope = work, 'done'
    else:
        chosen, scope = [], 'draft' if state == 'draft' else 'none'
    if chosen:
        priority_max = max(priority(t['priority']) for t in chosen)
        dates = [t['scheduled_start'] for t in chosen if t['scheduled_start']]
        undated = len(dates) != len(chosen)
    else:
        priority_max = priority(order_priority)
        dates = [order_day] if order_day else []
        undated = not dates
    return dict(priority=priority_max, start=min(dates) if dates else False,
                end=max(dates) if dates else False, undated=undated, scope=scope)
