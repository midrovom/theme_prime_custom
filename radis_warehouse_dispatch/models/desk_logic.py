"""Read-only balances for the dispatch desk, always in ERP base units."""
from collections import defaultdict
from math import isfinite

def q(value):
    return round(value,6)

def partition(pending, picked, consolidated, released, confirmed):
    """Return disjoint stages of the ERP balance or reject inconsistent data."""
    picked,consolidated,released,confirmed=map(q,(picked,consolidated,released,confirmed))
    if not all(map(isfinite,(picked,consolidated,released,confirmed))) or not 0 <= confirmed <= released <= consolidated <= picked:
        raise ValueError('Cantidades de preparación inconsistentes')
    to_verify=q(picked-consolidated)
    ready=q(consolidated-released)
    reserved=q(released-confirmed)
    remaining=None if pending is None else q(pending-(picked-confirmed))
    if remaining is not None and (not isfinite(remaining) or remaining<0):
        raise ValueError('El saldo ERP es menor a lo recogido sin confirmar')
    return to_verify,ready,reserved,remaining

def unit_summary(values):
    totals=defaultdict(float)
    for unit,qty in values:
        totals[unit]=q(totals[unit]+qty)
    pieces=[]
    for unit,qty in sorted(totals.items()):
        if qty:
            label='m²' if unit=='m2' else ('unidades' if unit=='unidad' and qty!=1 else unit or 'unidad')
            pieces.append('%s %s'%(format(qty,'.6f').rstrip('0').rstrip('.'),label))
    return ' · '.join(pieces) or '0'
