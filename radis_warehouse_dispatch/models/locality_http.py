"""GET using existing API Administrator configuration; never reserves a guide."""
from urllib.parse import quote, urlsplit, urlunsplit

API = 'getlocalidades'

def request_url(url, end_point, registry, service=API):
    registry = (registry or '').strip()
    if not registry:
        raise ValueError('Configure company_registry en la compañía.')
    raw = (url or '').strip().rstrip('/') + '/' + (end_point or '').strip().lstrip('/')
    parts = urlsplit(raw)
    if parts.scheme not in ('http', 'https') or not parts.hostname or parts.username or parts.password or parts.fragment:
        raise ValueError('URL de localidades inválida.')
    path = parts.path.rstrip('/')
    encoded = quote(registry, safe='')
    if path.endswith('/{empresa}'):
        path = path[:-len('{empresa}')] + encoded
    elif any(path.endswith('/' + s) for s in (API,service)):
        path += '/' + encoded
    elif not any(path.endswith('/' + s + '/' + encoded) for s in (API,service)):
        raise ValueError('End Point debe terminar en getlocalidades o en {empresa}.')
    return urlunsplit((parts.scheme, parts.netloc, path, parts.query, ''))

def fetch_localities(get, url, end_point, registry, user_id, password, service=API):
    target = request_url(url, end_point, registry, service)
    if not user_id or not password:
        raise ValueError('Configure usuario y contraseña del API.')
    headers = {'Accept':'application/json', 'Cache-Control':'no-cache, no-store', 'version':'1', 'framework':'PRUEBAS',
               'userid':user_id, 'password':password, 'deviceid':'000000000000000', 'sessionid':'0'}
    result = get(target, headers=headers, timeout=60, allow_redirects=False)
    if result.status_code != 200:
        raise ValueError('El ERP devolvió HTTP %s.' % result.status_code)
    return result.json()
