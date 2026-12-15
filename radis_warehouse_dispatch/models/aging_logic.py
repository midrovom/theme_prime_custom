"""Calendar-day operational indicators, independent of ERP/Odoo runtime."""
from datetime import date
from decimal import Decimal, InvalidOperation

AGE_BUCKETS = [('d0_2','0 a 2 días'),('d3_7','3 a 7 días'),('d8_15','8 a 15 días'),('d16_30','16 a 30 días'),('d31','Más de 30 días')]

def days_since(day,today):
    return max(0,(today-day).days) if day else 0

def age_bucket(day,today):
    n=days_since(day,today)
    return next((k for k,maximum in [('d0_2',2),('d3_7',7),('d8_15',15),('d16_30',30)] if n<=maximum),'d31')

def schedule_bucket(day,today):
    return 'undated' if not day else 'late' if day<today else 'today' if day==today else 'future'

def physical_status(rows):
    """Pending-only detail cannot prove zero across the whole document/bodega."""
    flags=[]
    for row in rows:
        flag=row.get('documento_con_despacho_fisico')
        if type(flag) is bool: flags.append(flag)
        elif type(flag) is int and flag in (0,1): flags.append(bool(flag))
        elif isinstance(flag,str) and flag in ('0','1'): flags.append(flag=='1')
        try:
            n=Decimal(str(row.get('cantidad_despacho_fisico')))
            if n.is_finite() and n>0: return 'partial'
        except (InvalidOperation,ValueError,TypeError): pass
    if any(flags): return 'partial'
    if rows and len(flags)==len(rows) and not any(flags): return 'none'
    return 'unknown'
