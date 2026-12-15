from decimal import Decimal


def available_quantity(pending, assignments, confirmed, planned=None):
    """ERP pending already excludes confirmed shipments; local ready outputs do not."""
    def D(x): return Decimal(str(x))
    assigned=sum(map(D,assignments),Decimal(0))
    sent=sum(map(D,confirmed),Decimal(0))
    free=D(pending)-(assigned-sent)
    if planned is not None:
        free=min(free,D(planned)-assigned)
    return float(max(Decimal(0),free))
