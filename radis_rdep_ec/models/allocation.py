"""Cent allocation for the ordinary Ecuador 10%/5% rule; no ORM dependency."""
from decimal import Decimal, ROUND_HALF_UP


def cents(value):
    d = Decimal(str(value))
    if not d.is_finite() or d < 0 or d >= Decimal('1e13'):
        raise ValueError('Importe inválido.')
    return int((d * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def split(total, weights):
    denom = sum(weights)
    if not denom:
        if total:
            raise ValueError('No hay factor de reparto positivo; revisar tratamiento del fondo.')
        return [0] * len(weights)
    pairs = [divmod(total * w, denom) for w in weights]
    result = [p[0] for p in pairs]
    # Largest remainder, stable tie-breaking by order of internal worker code.
    for i in sorted(range(len(weights)), key=lambda i: (-pairs[i][1], i))[:total-sum(result)]:
        result[i] += 1
    return result


def allocate(amount, mode, rows):
    if mode not in ('profit', 'pool') or not rows:
        raise ValueError('Modo o padrón inválido.')
    if any(type(d) != int or type(c) != int or not 0 <= d <= 366 or c < 0 for d,c in rows):
        raise ValueError('Días o cargas inválidos.')
    a = cents(amount)
    pool = int((Decimal(a)*Decimal('.15')).quantize(Decimal('1'), rounding=ROUND_HALF_UP)) if mode == 'profit' else a
    ten = int((Decimal(a)*Decimal('.10') if mode == 'profit' else Decimal(pool)*2/3).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    five = pool-ten
    return pool, ten, five, list(zip(split(ten,[d for d,c in rows]),split(five,[d*c for d,c in rows])))
