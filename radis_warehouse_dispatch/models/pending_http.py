"""GET de pendientes con los campos y encabezados existentes de API Administrator."""
from urllib.parse import quote, urlsplit, urlunsplit

API = 'getdocumentospendientes'


def request_url(url, end_point, registry):
    registry = (registry or '').strip()
    if not registry:
        raise ValueError('Configure company_registry en la compañía.')
    # La ruta configurada puede terminar en el servicio, en {empresa},
    # o en el código correcto (compatibilidad con configuraciones existentes).
    raw = (url or '').strip().rstrip('/') + '/' + (end_point or '').strip().lstrip('/')
    parts = urlsplit(raw)
    if parts.scheme not in ('http', 'https') or not parts.hostname or parts.username or parts.password or parts.fragment:
        raise ValueError('URL de pendientes inválida.')
    path = parts.path.rstrip('/')
    encoded = quote(registry, safe='')
    if path.endswith('/' + API):
        path += '/' + encoded
    elif path.endswith('/' + API + '/{empresa}'):
        path = path[:-len('{empresa}')] + encoded
    elif not path.endswith('/' + API + '/' + encoded):
        raise ValueError('End Point debe terminar en getdocumentospendientes o getdocumentospendientes/{empresa}.')
    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, ''))


def fetch_pending(get, url, end_point, registry, user_id, password):
    target = request_url(url, end_point, registry)
    if not user_id or not password:
        raise ValueError('Configure usuario y contraseña del API.')
    headers = {
        'Accept': 'application/json',
        'version': '1',
        'framework': 'PRUEBAS',
        'userid': user_id,
        'password': password,
        'deviceid': '000000000000000',
        'sessionid': '0',
    }
    result = get(target, headers=headers, timeout=60, allow_redirects=False)
    if result.status_code != 200:
        raise ValueError('El ERP devolvió HTTP %s.' % result.status_code)
    return result.json()
