"""Pure adapter helpers. Actual POST signature is supplied by administrator, never guessed."""
import inspect
import re

DEFAULT_NAMES = {
    'ping': 'radis_dispatch_ping',
    'facturas/pendientes': 'radis_dispatch_facturas_pendientes',
    'facturas/detalle': 'radis_dispatch_facturas_detalle',
    'series/validar': 'radis_dispatch_series_validar',
    'localidades': 'radis_dispatch_localidades',
    'guias/ultima': 'radis_dispatch_guias_ultima',
    'guias/reservar': 'radis_dispatch_guias_reservar',
    'despachos/confirmar': 'radis_dispatch_confirmar',
    'despachos/estado': 'radis_dispatch_estado',
    'guias/estado': 'radis_dispatch_guias_estado',
}


def validate_mapping(mapping, argument):
    if not isinstance(argument, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*', argument) or argument in {'name','method','company_id','self','api_name'}:
        raise ValueError('Configure el nombre real del argumento JSON POST de call_api.')
    if not isinstance(mapping, dict) or set(mapping) != set(DEFAULT_NAMES) or any(not isinstance(n, str) or not n.strip() or n != n.strip() for n in mapping.values()) or len(set(mapping.values())) != len(mapping):
        raise ValueError('Configure diez nombres de API distintos, uno por servicio.')


def call_kwargs(method, company_id, argument, payload):
    validate_mapping(DEFAULT_NAMES, argument)
    kwargs = {'method':'post','company_id':company_id,argument:payload}
    try:
        inspect.signature(method).bind('api_name', **kwargs)
    except (TypeError, ValueError):
        raise ValueError('La firma de call_api no admite los parámetros POST configurados. Revise el módulo API Administrator.') from None
    return kwargs


def unwrap(response):
    if not isinstance(response, dict) or response.get('success') is False:
        raise ValueError('API Administrator devolvió un error o una respuesta no válida.')
    if 'success' in response or 'data' in response:
        if ('success' in response and response.get('success') is not True) or not isinstance(response.get('data'), dict):
            raise ValueError('Se esperaba data como objeto JSON, con success=true si está presente.')
        return response['data']
    return response


def exact_guide_match(number, invoice, imported_number, imported_invoice):
    return bool(number and invoice and number == imported_number and invoice == imported_invoice)
