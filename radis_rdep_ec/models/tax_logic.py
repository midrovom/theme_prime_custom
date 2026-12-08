from decimal import Decimal, ROUND_HALF_UP

def dec(value):
    return Decimal(str(value or 0))

def validate_brackets(rows):
    if not rows or len(rows)<2:
        raise ValueError('Configure al menos dos rangos.')
    end=Decimal(0)
    for i,(lo,hi,tax,rate) in enumerate(rows):
        lo,tax,rate=map(dec,(lo,tax,rate)); hi=None if hi is None else dec(hi)
        if lo!=end or tax<0 or not 0<=rate<=100 or (hi is not None and hi<=lo) or (hi is None)!=(i==len(rows)-1):
            raise ValueError('Rangos discontinuos, inválidos o sin tramo final abierto.')
        if i==0 and (tax or rate): raise ValueError('El primer tramo debe estar exento.')
        end=hi

def calculate_tax(base,rows):
    validate_brackets(rows)
    base=max(Decimal(0),dec(base))
    for lo,hi,tax,rate in rows:
        # Al límite exacto se usa el tramo que termina allí.
        if hi is None or base<=dec(hi):
            return (dec(tax)+(base-dec(lo))*dec(rate)/100).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)
    raise ValueError('Sin tramo aplicable')

def calculate_rebate(tax, expenses, loads, basket, rate, multipliers):
    tax=max(Decimal(0),dec(tax)); expenses=dec(expenses); basket=dec(basket); rate=dec(rate)
    if expenses<0 or basket<=0 or not 0<rate<=100 or loads<0 or len(multipliers)!=6 or any(dec(x)<=0 for x in multipliers):
        raise ValueError('Parámetros de rebaja inválidos.')
    cap=basket*dec(multipliers[min(int(loads),5)])
    return min(tax,(min(expenses,cap)*rate/100).quantize(Decimal('.01'),rounding=ROUND_HALF_UP))
