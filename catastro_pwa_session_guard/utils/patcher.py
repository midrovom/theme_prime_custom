"""Targeted, fail-closed source patching of the installed Catastro PWA.

Only modifies delivered JS/HTML in memory. Never writes to the installed
Catastro addon, PostgreSQL, IndexedDB or Radis addons.
"""
import re

VERSION = "18.0.1.0.1"

SESSION_FUNCTIONS = r'''
// Perfil de tienda: acceso local vinculado a la sesión confirmada por Odoo.
let pwaSessionIdentity = null;
function pwaPendingVisible(op) {
  const s = pwaSessionIdentity;
  if (!s || !op || !op.user_id || !op.company_id) return false;
  if (Number(op.user_id) !== s.user_id || Number(op.company_id) !== s.company_id) return false;
  return !state.meta?.capabilities?.quote_retail_role || op.type === "quote";
}
function pwaPendingCount() {
  return state.pending.filter(x => pwaPendingVisible(x) && !["synced", "warning", "conflict"].includes(x.state)).length;
}
function pwaSessionPanel() {
  const name = esc(state.meta?.user?.name || "");
  const installText = window.isSecureContext
    ? "Android: use Instalar aplicación en el menú de Chrome. iPhone: Safari → Compartir → Añadir a pantalla de inicio."
    : "Para instalar la aplicación y disponer de modo offline desde cero, acceda por un dominio HTTPS. La dirección HTTP por IP no admite instalación PWA completa.";
  return `<section class="card pwa-account-panel"><div class="card-title">Mi sesión</div>
    <p class="card-sub">${name}</p><button class="btn btn-outline" type="button" data-action="pwa-logout">Cerrar sesión</button>
    <p class="small">Se conservarán las operaciones sin sincronizar de esta cuenta en el dispositivo.</p>
    <p class="small">${installText}</p></section>`;
}
function pwaRenderLogin() {
  $app.innerHTML = `<main class="boot-screen pwa-login-screen"><div class="boot-logo">✓</div>
    <strong>Gestión Comercial</strong><p>Verificando sesión. Conéctese para iniciar sesión y proteger los datos locales de cada vendedor.</p>
    <a class="btn btn-primary" href="/web/login?redirect=%2Fcatastro%2Fapp">Iniciar sesión</a>
    <button class="btn btn-outline" type="button" data-action="pwa-retry-auth">Reintentar conexión</button></main>`;
}
document.addEventListener("click", function pwaSessionActions(event) {
  const logout = event.target.closest('[data-action="pwa-logout"]');
  const retry = event.target.closest('[data-action="pwa-retry-auth"]');
  if (!logout && !retry) return;
  event.preventDefault(); event.stopImmediatePropagation();
  if (retry) { if (navigator.onLine) void refreshFromServer(false); else alert("Conéctese a Internet para verificar su sesión."); return; }
  if (!navigator.onLine) { alert("Para cerrar la sesión de Odoo debe tener conexión. Sus operaciones locales se conservarán."); return; }
  const count = pwaPendingCount();
  if (count && !confirm(`Tiene ${count} operación(es) sin sincronizar. Permanecerán en este dispositivo y solo su cuenta podrá recuperarlas. ¿Cerrar sesión?`)) return;
  pwaSessionIdentity = null;
  state.meta = null; state.partners = []; state.orders = []; state.visits = [];
  state.quoteProducts = []; state.quoteDetails = []; state.quoteDetail = null;
  state.pending = []; state.serverSnapshot = null;
  pwaRenderLogin();
  window.location.assign("/web/session/logout?redirect=%2Fcatastro%2Fapp");
}, true);
'''


def _one(text, old, new, title):
    if old not in text:
        raise ValueError("No se puede aplicar el parche de sesión: falta " + title)
    return text.replace(old, new, 1)


def _sub_once(source, pattern, replacement, title, required=False, flags=0):
    new, n = re.subn(pattern, replacement, source, count=1, flags=flags)
    if required and not n:
        raise ValueError('No se reconoce el punto crítico de seguridad: '+title)
    return new


def patch_app_js(script):
    '''Integrate session protection without tying the whole app to incidental 1.5.27 markup.

    A missing optional cosmetic anchor must never cause HTTP 500 for app.js;
    when critical privacy anchors are absent the controller serves a readable
    compatibility error instead of a broken/bare PWA that leaks pending records.
    '''
    if 'function pwaPendingVisible(' in script:
        return script
    script = _sub_once(script, r'(?=function\s+renderPending\s*\()',
        lambda m: SESSION_FUNCTIONS + '\n', 'session helpers', required=True)
    script = _sub_once(script,
        r'const\s+pending\s*=\s*\[\s*\.\.\.state\.pending\s*\]\.sort\s*\(',
        'const pending = state.pending.filter(pwaPendingVisible).sort(',
        'filtro Pendientes', required=True)
    # The queue must be filtered BEFORE dispatching a batch. This is not a UI-only change.
    script = _sub_once(script,
        r'const\s+candidates\s*=\s*state\.pending\.filter\s*\(\s*\(?x\)?\s*=>\s*',
        'const candidates = state.pending.filter(x => pwaPendingVisible(x) && ',
        'filtro de sincronización', required=True)
    script = _sub_once(script,
        r'(const\s+data\s*=\s*[^;\n]*?rpc\(\s*[\"\']\/catastro\/app\/bootstrap[\"\']\s*\)\s*;)',
        r'\1\n    pwaSessionIdentity = {user_id:Number(data.user.id), company_id:Number(data.user.company_id)};',
        'confirmación de usuario y compañía', required=True)
    script = _sub_once(script, r'function\s+render\s*\(\s*\)\s*\{',
        '''function render() {
  if (!pwaSessionIdentity || !state.meta?.user ||
      Number(state.meta.user.id) !== pwaSessionIdentity.user_id ||
      Number(state.meta.user.company_id) !== pwaSessionIdentity.company_id) {
    pwaRenderLogin(); return;
  }
''', 'pantalla autenticada', required=True)
    # The base module's old single-user guard prevented legitimate switching.
    start = script.find('if (state.meta?.user && (Number(state.meta.user.id)', script.find('async function refreshFromServer('))
    end = script.find('state.sessionBlocked=false;', start)
    if start >= 0 and end > start and end - start < 1700:
        script = script[:start] + script[end:]
    # A different session's operations are NEVER considered sendable or deletable.
    script = script.replace('const op=state.pending.find(x=>x.uuid===id); if(op?.state',
            'const op=state.pending.find(x=>x.uuid===id && pwaPendingVisible(x)); if(op?.state')
    script = script.replace('if (differentSession && hasUnsynced) {',
            'if (differentSession && hasUnsynced && !pwaSessionIdentity) {')
    script = script.replace('state.pending.filter(x=>x.state!=="synced").length',
            'state.pending.filter(x=>pwaPendingVisible(x)&&x.state!=="synced").length')
    # Keep the native login link intact; remove ONLY administrative navigation.
    script = re.sub(r'<a\b[^>]*href="\$\{nativeQuotationsUrl\(\)\}"[^>]*>[^<]*</a>', '', script)
    script = re.sub(r'<section class="card"><div class="card-title">Odoo completo</div>.*?</section>', '', script, flags=re.DOTALL)
    script = re.sub(r'<a\b[^>]*href="/web(?!/login)[^\"]*"[^>]*>[^<]*</a>', '', script)
    script = script.replace('else window.open(`/web#id=${id}&model=res.partner&view_type=form`,"_blank","noopener");',
        'else alert("El registro no está descargado. Actualice los datos para abrirlo aquí.");')
    # The "More" page owns the logout action even if a future header changes.
    script = _sub_once(script, r'(function\s+renderMore\s*\(\s*\)\s*\{[\s\S]*?const\s+body\s*=\s*)',
        r'\1pwaSessionPanel() + ', 'sesión en Más')
    script = script.replace('<div class="eyebrow">Catastro de Campo</div>',
        '<div class="eyebrow">${state.meta?.capabilities?.quote_retail_role?"Gestión Comercial":"Catastro de Campo"}</div>')
    script = script.replace('<div class="brand-lockup"><strong>CATASTRO</strong><span>App de Campo</span></div>',
        '<div class="brand-lockup"><strong>${state.meta?.capabilities?.quote_retail_role?"GESTIÓN COMERCIAL":"CATASTRO"}</strong><span>${state.meta?.capabilities?.quote_retail_role?"Cotizaciones de Tienda":"App de Campo"}</span></div>')
    script = script.replace('<button class="icon-btn" data-action="refresh" aria-label="Actualizar">↻</button></div></header>',
        '<button class="btn btn-outline pwa-header-logout" type="button" data-action="pwa-logout">Salir</button><button class="icon-btn" data-action="refresh" aria-label="Actualizar">↻</button></div></header>', 1)
    return script


def patch_boot_js(source):
    return (source.replace('back.href = "/web";',
                           'back.href = "/web/login?redirect=%2Fcatastro%2Fapp";')
                  .replace('back.textContent = "Abrir Odoo";',
                           'back.textContent = "Iniciar sesión";'))


def patch_html(html, digest):
    # Version query parameters and attribute order can change across PWA releases.
    script_rx = r'<script\\b[^>]*\\bsrc="[^"]*/app\\.js(?:\\?[^\"]*)?"[^>]*></script>'
    # Replace by source basename; do not load two app.js copies.
    count = 0
    def app_replace(match):
        nonlocal count
        if 'type="module"' not in match.group(0):
            return match.group(0)
        count += 1
        return '<script type="module" src="/catastro/pwa-session/app.js?v='+digest+'"></script>'
    html = re.sub(script_rx.replace('\\\\', '\\'), app_replace, html, flags=re.IGNORECASE)
    if count != 1:
        raise ValueError('No se reconoce el script principal de Catastro (app.js).')
    html = re.sub(r'<script\\b[^>]*\\bsrc="[^"]*/boot_guard\\.js(?:\\?[^\"]*)?"[^>]*></script>'.replace('\\\\','\\'),
        '<script src="/catastro/pwa-session/boot_guard.js?v='+digest+'"></script>', html, count=1, flags=re.IGNORECASE)
    html = re.sub(r'<a\\b[^>]*class="boot-odoo-link"[^>]*>.*?</a>'.replace('\\\\','\\'),
        '<a class="btn btn-outline boot-login-link" href="/web/login?redirect=%2Fcatastro%2Fapp">Iniciar sesión</a>', html)
    html = re.sub(r'<title>.*?</title>', '<title>Gestión Comercial · Catastro PWA</title>', html, count=1)
    if '/catastro/pwa-session/icon-192.png' not in html:
        html = html.replace('</head>', '<link rel="apple-touch-icon" href="/catastro/pwa-session/icon-192.png"/>\n'
          '<style>.pwa-header-logout{min-height:39px;padding:7px 11px;font-size:12px;white-space:nowrap}'
          '.pwa-account-panel{margin-bottom:14px}.pwa-account-panel .btn{margin-top:10px}'
          '.pwa-login-screen{padding:20px;max-width:440px;margin:auto}'
          '@media(max-width:390px){.pwa-header-logout{padding:6px 8px;font-size:11px}}</style>\n</head>')
    return html


def patch_service_worker(sw, digest):
    # The previous version required authenticated script downloads during SW
    # installation; that could prevent the cache from activating. The JS routes
    # are now public static assets and optional for precache compatibility.
    sw = re.sub(r'const CACHE\s*=\s*[\"\'][^\"\']+[\"\'];',
                'const CACHE = "catastro-field-session-'+digest+'";', sw, count=1)
    anchor = '"/conedera_odoo_census_mobile/static/description/icon.svg",'
    if anchor in sw:
        sw = sw.replace(anchor, anchor + '\n  "/catastro/pwa-session/app.js?v='+digest+'",'
                                      '\n  "/catastro/pwa-session/boot_guard.js?v='+digest+'",', 1)
    # The stock SW may use different mandatory-asset indices across versions.
    # Never change the indices unless the exact original predicate is known.
    sw = sw.replace('for (const index of [2, 3, 4])',
                    'for (const index of [2, 3, 4])')
    needle = 'url.pathname === "/catastro/manifest.webmanifest")'
    if needle in sw:
        sw = sw.replace(needle, 'url.pathname === "/catastro/manifest.webmanifest" || '
                                 'url.pathname.startsWith("/catastro/pwa-session/"))', 1)
    return sw
