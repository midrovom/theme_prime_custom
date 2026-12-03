"""Targeted, fail-closed source patching of the installed Catastro PWA.

Only modifies delivered JS/HTML in memory. Never writes to the installed
Catastro addon, PostgreSQL, IndexedDB or Radis addons.
"""
import re

VERSION = "18.0.1.0.0"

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


def patch_app_js(script):
    if 'pwaSessionIdentity' in script:
        raise ValueError('El parche de sesión ya está incluido en el JS original.')
    script = _one(script, 'function renderPending() {', SESSION_FUNCTIONS + '\nfunction renderPending() {', 'renderPending')
    script = _one(script, 'const pending = [...state.pending].sort(', 'const pending = state.pending.filter(pwaPendingVisible).sort(', 'filtro Pendientes')
    # User AND company AND profile are enforced at queue selection time.
    needle = 'const candidates = state.pending.filter(x => !["synced","warning","conflict"].includes(x.state) && ('
    script = _one(script, needle,
                  'const candidates = state.pending.filter(x => pwaPendingVisible(x) && !["synced","warning","conflict"].includes(x.state) && (',
                  'filtro de sincronización')
    # We retain all other sessions' operations; they are neither synchronized nor rendered.
    start = script.find('if (state.meta?.user && (Number(state.meta.user.id)', script.find('async function refreshFromServer('))
    end = script.find('state.sessionBlocked=false;', start)
    if start < 0 or end < 0 or end-start > 1500:
        raise ValueError('No se reconoce el control de sesiones de refreshFromServer')
    script = script[:start] + 'state.sessionBlocked=false;\n    ' + script[end+len('state.sessionBlocked=false;'):]
    target = 'const data = prefetchedBootstrap || await rpc("/catastro/app/bootstrap");'
    replacement = target + '\n    pwaSessionIdentity = {user_id:Number(data.user.id), company_id:Number(data.user.company_id)};'
    script = _one(script, target, replacement, 'confirmación de sesión')
    script = _one(script, 'if (differentSession && hasUnsynced) {',
                  'if (differentSession && hasUnsynced && !pwaSessionIdentity) {',
                  'rehidratación tras cambiar usuario')
    script = _one(script, 'function render() {', '''function render() {
  if (!pwaSessionIdentity || !state.meta?.user ||
      Number(state.meta.user.id) !== pwaSessionIdentity.user_id ||
      Number(state.meta.user.company_id) !== pwaSessionIdentity.company_id) {
    pwaRenderLogin(); return;
  }
''', 'pantalla autenticada')
    script = _one(script, 'const op=state.pending.find(x=>x.uuid===id); if(op?.state',
                  'const op=state.pending.find(x=>x.uuid===id && pwaPendingVisible(x)); if(op?.state',
                  'eliminación protegida de pendientes')
    script = _one(script, 'const body = `<section class="card ${secure?',
                  'const body = pwaSessionPanel() + `<section class="card ${secure?',
                  'panel de sesión')
    # Correct badge counts in the user's interface, not global device queue.
    script = script.replace('state.pending.filter(x=>x.state!=="synced").length',
                            'state.pending.filter(x=>pwaPendingVisible(x)&&x.state!=="synced").length')
    # Remove links to the backend while retaining login/logout through Odoo authentication.
    script = re.sub(r'<a\b[^>]*href="/web[^\"]*"[^>]*>[^<]*</a>', '', script)
    script = re.sub(r'<a\b[^>]*href="\$\{nativeQuotationsUrl\(\)\}"[^>]*>[^<]*</a>', '', script)
    script = re.sub(r'<section class="card"><div class="card-title">Odoo completo</div>.*?</section>', '', script, flags=re.DOTALL)
    script = script.replace('else window.open(`/web#id=${id}&model=res.partner&view_type=form`,"_blank","noopener");',
                            'else alert("El registro no está descargado. Actualice los datos para abrirlo aquí.");')
    # Always available session exit in the header and retail-friendly labels.
    script = script.replace('<div class="eyebrow">Catastro de Campo</div>',
        '<div class="eyebrow">${state.meta?.capabilities?.quote_retail_role?"Gestión Comercial":"Catastro de Campo"}</div>')
    script = script.replace('<div class="brand-lockup"><strong>CATASTRO</strong><span>App de Campo</span></div>',
        '<div class="brand-lockup"><strong>${state.meta?.capabilities?.quote_retail_role?"GESTIÓN COMERCIAL":"CATASTRO"}</strong><span>${state.meta?.capabilities?.quote_retail_role?"Cotizaciones de Tienda":"App de Campo"}</span></div>')
    script = _one(script, '<button class="icon-btn" data-action="refresh" aria-label="Actualizar">↻</button></div></header>',
                  '<button class="btn btn-outline pwa-header-logout" type="button" data-action="pwa-logout">Salir</button><button class="icon-btn" data-action="refresh" aria-label="Actualizar">↻</button></div></header>',
                  'botón de salida')
    # Boot error fallback must not expose the native backend shortcut.
    script = script.replace('href="/web">Volver a Odoo', 'href="/web/login?redirect=%2Fcatastro%2Fapp">Iniciar sesión')
    return script


def patch_boot_js(source):
    source = source.replace('back.href = "/web";', 'back.href = "/web/login?redirect=%2Fcatastro%2Fapp";')
    source = source.replace('back.textContent = "Abrir Odoo";', 'back.textContent = "Iniciar sesión";')
    return source


def patch_html(html, digest):
    pattern = r'<script\b[^>]*type="module"[^>]*src="[^"]*/app\.js\?v=[^"]+"[^>]*></script>'
    link = '<script type="module" src="/catastro/pwa-session/app.js?v=' + digest + '"></script>'
    html, count = re.subn(pattern, link, html, count=1)
    if count != 1:
        raise ValueError('No se reconoce el enlace al app.js de Catastro.')
    html, count = re.subn(r'<script\b[^>]*src="[^"]*/boot_guard\.js\?v=[^"]+"[^>]*></script>',
                          '<script src="/catastro/pwa-session/boot_guard.js?v=' + digest + '"></script>', html, count=1)
    if count != 1:
        raise ValueError('No se reconoce el enlace al boot_guard.js de Catastro.')
    html = re.sub(r'<a\b[^>]*class="boot-odoo-link"[^>]*>.*?</a>',
                  '<a class="btn btn-outline boot-login-link" href="/web/login?redirect=%2Fcatastro%2Fapp">Iniciar sesión</a>', html)
    html = re.sub(r'<title>.*?</title>', '<title>Gestión Comercial · Catastro PWA</title>', html, count=1)
    html = html.replace('</head>',
        '<link rel="apple-touch-icon" href="/catastro/pwa-session/icon-192.png"/>\n'
        '<style>.pwa-header-logout{min-height:39px;padding:7px 11px;font-size:12px;white-space:nowrap}'
        '.pwa-account-panel{margin-bottom:14px}.pwa-account-panel .btn{margin-top:10px}'
        '.pwa-login-screen{padding:20px;max-width:440px;margin:auto}'
        '@media(max-width:390px){.pwa-header-logout{padding:6px 8px;font-size:11px}}</style>\n</head>')
    return html


def patch_service_worker(sw, digest):
    sw = re.sub(r'const CACHE = "[^"]+";', 'const CACHE = "catastro-field-session-' + digest + '";', sw, count=1)
    anchor = '  "/conedera_odoo_census_mobile/static/description/icon.svg",'
    sw = _one(sw, anchor, anchor + '\n  "/catastro/pwa-session/app.js?v=' + digest + '",\n  "/catastro/pwa-session/boot_guard.js?v=' + digest + '",', 'assets SW')
    sw = _one(sw, 'for (const index of [2, 3, 4])', 'for (const index of [2, 3, 4, 6, 7])', 'assets obligatorios SW')
    needle = 'url.pathname === "/catastro/manifest.webmanifest")'
    sw = _one(sw, needle, 'url.pathname === "/catastro/manifest.webmanifest" || url.pathname.startsWith("/catastro/pwa-session/"))', 'rutas SW')
    return sw
