from decimal import Decimal, ROUND_HALF_UP

BENEFITS = {
    'dec3': ('Décimo tercero', 'decimo_tercero_mensual', 'provision_decimo_tercero', 'decimo_tercero_adicional'),
    'dec4': ('Décimo cuarto', 'decimo_cuarto_mensual', 'provision_decimo_cuarto', 'decimo_cuarto_adicional'),
    'reserve': ('Fondos de reserva', 'fondos_reserva_mensual', 'fondos_reserva_acumulados', 'fondos_reserva_adicional'),
}


def money(v):
    return Decimal(str(v or 0)).quantize(Decimal('.01'), rounding=ROUND_HALF_UP)


def plan_benefit(raw, complement, kind):
    """Only unreviewed, nonmixed, positive known provisions without any additional payment."""
    _, monthly, provision, additional = BENEFITS[kind]
    if complement.get('amounts_confirmed') or complement.get('benefit_'+kind+'_reviewed'):
        return None, 'Ya revisado'
    if money(complement.get(additional)) != 0:
        return None, 'Pago adicional existente'
    if raw.get(monthly) is None or raw.get(provision) is None:
        return None, 'Origen incompleto'
    if money(raw[provision]) <= 0:
        return None, 'Sin provisión positiva'
    if money(raw[monthly]) != 0:
        return None, 'Modalidad mixta: revisión individual'
    return money(raw[provision]), None
