"""Balance for the supervisor's single entry point (no ORM dependencies)."""
from decimal import Decimal
from .packaging_logic import number


def preparation_balance(pending, assigned=(), confirmed=(), reusable=()):
    """ERP already subtracts confirmed exits; keep every other commitment.
    Only unpicked deferred or unassigned tasks can be scheduled again.
    """
    p = number(pending)
    a = sum((number(x) for x in assigned), Decimal(0))
    c = sum((number(x) for x in confirmed), Decimal(0))
    d = sum((number(x) for x in reusable), Decimal(0))
    if c > a or d > a - c:
        raise ValueError('Las cantidades de la preparación son inconsistentes.')
    covered = a - c - d
    free = max(Decimal(0), p - covered)
    return float(covered), float(free)


def split_reactivation(requested, reusable):
    """Consume reusable unpicked balances first; only the rest grows the plan."""
    left = number(requested)
    portions = []
    for key, value in reusable:
        take = min(left, number(value))
        if take:
            portions.append((key, float(take)))
            left -= take
        if not left:
            break
    return portions, float(left)
