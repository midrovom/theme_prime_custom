"""Web-only proxy of current installed PWA assets; does not alter the base addon.

The existing seller guard is retained, and the PWA operates with a server-
verified current account. External Odoo routes and stock_api_assing are untouched.
"""
import hashlib
import json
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


def _asset(name):
    with file_open(BASE + name, 'rb') as stream:
        return stream.read().decode('utf-8')


def _digest():
    return hashlib.sha256((_asset('app.js') + 'session-18.0.1.0.0').encode()).hexdigest()[:12]


class CatastroPwaSessionGuard(RetailSellerGuardController):
    @http.route()
    def app(self, **kwargs):
        result = super().app(**kwargs)
        if not hasattr(result, 'get_data'):
            return result
        page = result.get_data(as_text=True)
        result.set_data(patch_html(page, _digest()))
        result.headers['Cache-Control'] = 'private, no-store'
        return result

    @http.route()
    def service_worker(self, **kwargs):
        response = super().service_worker(**kwargs)
        if hasattr(response, 'get_data'):
            response.set_data(patch_service_worker(response.get_data(as_text=True), _digest()))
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

    @http.route('/catastro/pwa-session/app.js', type='http', auth='user', methods=['GET'], csrf=False)
    def pwa_session_app_js(self, **kwargs):
        code = patch_app_js(_asset('app.js'))
        return request.make_response(code, headers=[
            ('Content-Type', 'application/javascript; charset=utf-8'),
            ('Cache-Control', 'private, no-cache'),
            ('X-Content-Type-Options', 'nosniff'),
        ])

    @http.route('/catastro/pwa-session/boot_guard.js', type='http', auth='user', methods=['GET'], csrf=False)
    def pwa_session_boot_guard(self, **kwargs):
        return request.make_response(patch_boot_js(_asset('boot_guard.js')), headers=[
            ('Content-Type', 'application/javascript; charset=utf-8'),
            ('Cache-Control', 'private, no-cache'),
            ('X-Content-Type-Options', 'nosniff'),
        ])

    @http.route('/catastro/pwa-session/icon-<int:size>.png', type='http', auth='public', methods=['GET'], csrf=False)
    def pwa_session_icon(self, size, **kwargs):
        if size not in (192, 512):
            return request.not_found()
        path = Path(__file__).resolve().parent.parent / 'static' / 'description' / f'icon-{size}.png'
        return request.make_response(path.read_bytes(), headers=[
            ('Content-Type', 'image/png'), ('Cache-Control', 'public, max-age=86400'),
        ])
