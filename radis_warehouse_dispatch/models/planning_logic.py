"""Pure allocation and quantity rules; no Odoo dependency."""
from decimal import Decimal


def sector_candidates(sector_staff, eligible_users):
    """Only explicit staff of sectors containing the SKU, intersected with authorized users."""
    eligible = set(eligible_users)
    return sorted({(sector, user) for sector, staff in sector_staff.items()
                   for user in staff if user in eligible})


def choose(candidates, load, excluded=()):
    """(sector_id, user_id) candidates; load counts unfinished product tasks."""
    available = [c for c in candidates if c[0] not in excluded]
    return min(available, key=lambda c: (load.get(c[1], 0), c[0], c[1])) if available else None


def remaining(assigned, picked):
    return float(Decimal(str(assigned)) - Decimal(str(picked)))


def check_quantities(assigned, picked, consolidated, released):
    values = [Decimal(str(x)) for x in (assigned, picked, consolidated, released)]
    if any(not x.is_finite() for x in values) or not (values[0] >= values[1] >= values[2] >= values[3] >= 0):
        raise ValueError('Cantidades inconsistentes: asignado >= preparado >= consolidado >= liberado >= 0.')
    return True
