# -*- coding: utf-8 -*-
"""Session-safe UX without rewriting or proxying the original PWA JavaScript.

Never patch app.js / boot_guard.js / sw.js at runtime. The source modules,
IndexedDB and Odoo business models are left intact.
"""
import json
from pathlib import Path
from odoo import http
from odoo.http import request
from odoo.tools import file_open
from odoo.addons.catastro_pwa_retail_seller_guard.controllers.retail_security import RetailSellerGuardController

VERSION = '18.0.1.0.2'


class PwaSessionGuard(RetailSellerGuardController):

    @http.route()
    def app(self, **kwargs):
        response = super().app(**kwargs)
        if not hasattr(response, 'get_data'):
            return response
        html = response.get_data(as_text=True)
        # Only *add* a separate, stable module. The base app.js, which loads
        # directly as a static file, is never replaced or edited.
        if '/catastro/pwa-session/guard.js' not in html:
            tag = (
                '<link rel="apple-touch-icon" href="/catastro/pwa-session/icon-192.png">'
                '<style id="pwa-session-privacy-css">'
                'html:not(.pwa-session-verified) #app{visibility:hidden!important}'
                '.pending-item{display:none!important}'
                '.pending-item[data-pwa-own="yes"]{display:flex!important}'
                '#pwa-session-check{font:16px system-ui,sans-serif;color:#2e293b;'
                'max-width:480px;margin:14vh auto;padding:20px;line-height:1.55}'
                '#pwa-session-check a,#pwa-session-check button{display:inline-block;'
                'margin:6px 5px 0 0;border:1px solid #b7a9da;border-radius:12px;'
                'padding:12px 16px;background:white;color:#6f5aa7;font-weight:600}'
                '#pwa-session-check[hidden]{display:none!important}'
                '@media(max-width:560px){#pwa-session-check{margin:16vh 20px 0}}'
                '</style>'
                '<script defer src="/catastro/pwa-session/guard.js?v=' + VERSION + '"></script>'
            )
            if '</head>' in html:
                html = html.replace('</head>', tag + '</head>', 1)
            else:
                # Fail visibly instead of breaking startup with a rewritten JS.
                html = tag + html
            if '<body' in html and '<div id="pwa-session-check"' not in html:
                # This page remains actionable even when a script fails to load.
                import re
                html = re.sub(r'(<body[^>]*>)',
                    r'\1<div id="pwa-session-check" role="status">'
                    '<strong>Verificando la sesión de Gestión Comercial…</strong>'
                    '<p>Si la aplicación no abre, revise su conexión o inicie sesión en Odoo. '
                    'No borre los datos locales ni las cotizaciones pendientes.</p>'
                    '<a href="/web/login?redirect=%2Fcatastro%2Fapp">Iniciar sesión</a>'
                    '<button type="button" onclick="location.reload()">Reintentar</button>'
                    '</div>', html, count=1, flags=re.I)
            response.set_data(html)
        response.headers['Cache-Control'] = 'private, no-store, max-age=0'
        response.headers['Pragma'] = 'no-cache'
        response.headers['X-Catastro-Session-Guard'] = VERSION
        return response

    @http.route()
    def service_worker(self, **kwargs):
        # Deliver the original service worker without source rewriting.
        return super().service_worker(**kwargs)

    @http.route()
    def manifest(self, **kwargs):
        payload = {
            'id': '/catastro/app',
            'name': 'Gestión Comercial - Cotizaciones y Catastro',
            'short_name': 'Gestión Comercial',
            'description': 'Cotizaciones y Catastro por perfil de usuario',
            'start_url': '/catastro/app',
            'scope': '/catastro/',
            'display': 'standalone',
            'background_color': '#f7f6fb',
            'theme_color': '#6f5aa7',
            'icons': [
                {'src': '/catastro/pwa-session/icon-192.png', 'sizes': '192x192',
                 'type': 'image/png', 'purpose': 'any maskable'},
                {'src': '/catastro/pwa-session/icon-512.png', 'sizes': '512x512',
                 'type': 'image/png', 'purpose': 'any maskable'},
            ],
        }
        return request.make_response(json.dumps(payload, ensure_ascii=False), headers=[
            ('Content-Type', 'application/manifest+json; charset=utf-8'),
            ('Cache-Control', 'no-store'),
        ])

    @http.route('/catastro/pwa-session/identity', type='json', auth='user',
                methods=['POST'], readonly=True)
    def pwa_identity(self):
        user = request.env.user
        return {
            'user_id': user.id,
            'company_id': request.env.company.id,
            'user_name': user.name,
            'retail': user.has_group('conedera_odoo_census_mobile.group_quote_retail'),
        }

    @http.route('/catastro/pwa-session/guard.js', type='http', auth='public',
                methods=['GET'], csrf=False, sitemap=False)
    def guard_js(self, **kwargs):
        path = Path(__file__).resolve().parent.parent / 'static' / 'src' / 'pwa' / 'guard.js'
        return request.make_response(path.read_bytes(), headers=[
            ('Content-Type', 'application/javascript; charset=utf-8'),
            ('Cache-Control', 'no-store, max-age=0'),
            ('X-Content-Type-Options', 'nosniff'),
        ])

    @http.route('/catastro/pwa-session/app.js', type='http', auth='public',
                methods=['GET'], csrf=False, sitemap=False)
    def legacy_app_js(self, **kwargs):
        # Pages cached from 1.0.0/1.0.1 still reference this endpoint.
        # Return the ORIGINAL unmodified app.js instead of 404 or a patched JS.
        with file_open('conedera_odoo_census_mobile/static/src/pwa/app.js', 'rb') as stream:
            content = stream.read()
        return request.make_response(content, headers=[
            ('Content-Type', 'application/javascript; charset=utf-8'),
            ('Cache-Control', 'no-store, max-age=0'),
            ('X-Content-Type-Options', 'nosniff'),
        ])

    @http.route('/catastro/pwa-session/boot_guard.js', type='http', auth='public',
                methods=['GET'], csrf=False, sitemap=False)
    def legacy_boot_guard_js(self, **kwargs):
        with file_open('conedera_odoo_census_mobile/static/src/pwa/boot_guard.js', 'rb') as stream:
            content = stream.read()
        return request.make_response(content, headers=[
            ('Content-Type', 'application/javascript; charset=utf-8'),
            ('Cache-Control', 'no-store, max-age=0'),
            ('X-Content-Type-Options', 'nosniff'),
        ])

    @http.route('/catastro/pwa-session/health', type='http', auth='user',
                methods=['GET'], csrf=False, sitemap=False)
    def pwa_session_health(self, **kwargs):
        # This check is the truth: no dynamic modification of app.js is used.
        payload = {'session_guard_version': VERSION,
                   'app_js_mode': 'original_static_no_rewrite',
                   'security': 'server_retail_guard_plus_local_pending_overlay',
                   'user_id': request.env.user.id,
                   'company_id': request.env.company.id}
        return request.make_response(json.dumps(payload), headers=[
            ('Content-Type', 'application/json; charset=utf-8'),
            ('Cache-Control', 'private, no-store'),
        ])

    @http.route('/catastro/pwa-session/icon-<int:size>.png', type='http',
                auth='public', methods=['GET'], csrf=False, sitemap=False)
    def pwa_session_icon(self, size, **kwargs):
        if size not in (192, 512):
            return request.not_found()
        path = (Path(__file__).resolve().parent.parent / 'static' / 'description'
                / ('icon-%s.png' % size))
        return request.make_response(path.read_bytes(), headers=[
            ('Content-Type', 'image/png'), ('Cache-Control', 'public, max-age=86400'),
        ])
