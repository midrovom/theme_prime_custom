"""Web-only proxy of current installed PWA assets; does not alter the base addon.

The existing seller guard is retained, and the PWA operates with a server-
verified current account. External Odoo routes and stock_api_assing are untouched.
"""
import hashlib
import json
import logging
import re
from functools import lru_cache
from pathlib import Path

from odoo import http
from odoo.http import request
from odoo.tools import file_open
from odoo.addons.catastro_pwa_retail_seller_guard.controllers.retail_security import RetailSellerGuardController
from odoo.addons.catastro_pwa_session_guard.utils.patcher import (
    patch_app_js, patch_boot_js, patch_html, patch_service_worker,
)

BASE = 'conedera_odoo_census_mobile/static/src/pwa/'
_logger = logging.getLogger(__name__)
SESSION_PATCH_VERSION = "18.0.1.0.1"


def _asset(name):
    with file_open(BASE + name, 'rb') as stream:
        return stream.read().decode('utf-8')


def _digest():
    return hashlib.sha256((_asset('app.js') + 'session-'+SESSION_PATCH_VERSION).encode()).hexdigest()[:12]


class CatastroPwaSessionGuard(RetailSellerGuardController):
    @http.route()
    def app(self, **kwargs):
        result = super().app(**kwargs)
        if not hasattr(result, 'get_data'):
            return result
        page = result.get_data(as_text=True)
        try:
            result.set_data(patch_html(page, _digest()))
        except Exception:
            _logger.exception("Catastro PWA: no se pudo adaptar el HTML de la versión instalada")
            # Fail closed: do not load an unprotected app with a shared local queue.
            result.set_data('<!doctype html><html lang="es"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Catastro - actualización requerida</title><main style="font:16px sans-serif;max-width:520px;margin:10vh auto;padding:24px"><h2>No se pudo cargar la versión de Catastro</h2><p>La interfaz instalada no es compatible con el complemento de sesiones. Consulte al administrador para actualizar el módulo. Los pendientes del dispositivo no han sido eliminados.</p><button onclick="location.reload()">Reintentar</button></main></html>')
            result.status_code = 503
        result.headers['Cache-Control'] = 'private, no-store'
        return result

    @http.route()
    def service_worker(self, **kwargs):
        response = super().service_worker(**kwargs)
        if hasattr(response, 'get_data'):
            try:
                response.set_data(patch_service_worker(response.get_data(as_text=True), _digest()))
            except Exception:
                _logger.exception("Catastro PWA: error adaptando service worker; se entrega el original")
            response.headers['Cache-Control'] = 'no-cache, no-store'
            response.headers['Service-Worker-Allowed'] = '/catastro/'
        return response

    @http.route()
    def manifest(self, **kwargs):
        payload = {
            'id': '/catastro/app',
            'name': 'Gestión Comercial - Cotizaciones y Catastro',
            'short_name': 'Gestión Comercial',
            'description': 'Gestión comercial y cotizaciones con control de vendedores',
            'start_url': '/catastro/app', 'scope': '/catastro/',
            'display': 'standalone', 'background_color': '#f7f6fb',
            'theme_color': '#6f5aa7',
            'icons': [
                {'src': '/catastro/pwa-session/icon-192.png', 'sizes': '192x192', 'type': 'image/png', 'purpose': 'any maskable'},
                {'src': '/catastro/pwa-session/icon-512.png', 'sizes': '512x512', 'type': 'image/png', 'purpose': 'any maskable'},
            ],
        }
        return request.make_response(json.dumps(payload, ensure_ascii=False), headers=[
            ('Content-Type', 'application/manifest+json; charset=utf-8'),
            ('Cache-Control', 'no-cache'),
        ])

    @http.route('/catastro/pwa-session/app.js', type='http', auth='public', methods=['GET'], csrf=False)
    def pwa_session_app_js(self, **kwargs):
        try:
            code = patch_app_js(_asset('app.js'))
        except Exception:
            _logger.exception("Catastro PWA: parche de seguridad incompatible con app.js")
            # Always deliver JavaScript, never an Odoo HTML/500 response masquerading
            # as a module. The user gets a clear error without deleting offline data.
            code = ("window.catastroBootError?.(" + json.dumps(
                "El complemento de sesiones no es compatible con la versión de Catastro instalada. "
                "Actualice los módulos sin borrar los pendientes locales.", ensure_ascii=False) + ");")
        return request.make_response(code, headers=[
            ('Content-Type', 'application/javascript; charset=utf-8'),
            ('Cache-Control', 'public, no-store'),
            ('X-Content-Type-Options', 'nosniff'),
        ])

    @http.route('/catastro/pwa-session/boot_guard.js', type='http', auth='public', methods=['GET'], csrf=False)
    def pwa_session_boot_guard(self, **kwargs):
        return request.make_response(patch_boot_js(_asset('boot_guard.js')), headers=[
            ('Content-Type', 'application/javascript; charset=utf-8'),
            ('Cache-Control', 'public, no-store'),
            ('X-Content-Type-Options', 'nosniff'),
        ])

    @http.route('/catastro/pwa-session/health', type='http', auth='user', methods=['GET'], csrf=False)
    def pwa_session_health(self, **kwargs):
        try:
            patch_app_js(_asset('app.js'))
            state = 'compatible'
        except Exception:
            state = 'incompatible'
        payload = {'session_guard_version': SESSION_PATCH_VERSION,
                   'app_js_status': state, 'source_digest': _digest()}
        return request.make_response(json.dumps(payload), headers=[
            ('Content-Type', 'application/json'), ('Cache-Control', 'no-store')])

    @http.route('/catastro/pwa-session/icon-<int:size>.png', type='http', auth='public', methods=['GET'], csrf=False)
    def pwa_session_icon(self, size, **kwargs):
        if size not in (192, 512):
            return request.not_found()
        path = Path(__file__).resolve().parent.parent / 'static' / 'description' / f'icon-{size}.png'
        return request.make_response(path.read_bytes(), headers=[
            ('Content-Type', 'image/png'), ('Cache-Control', 'public, max-age=86400'),
        ])
