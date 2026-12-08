# -*- coding: utf-8 -*-
"""Session-safe UX without rewriting or proxying the original PWA JavaScript.

Never patch app.js / boot_guard.js / sw.js at runtime. The source modules,
IndexedDB and Odoo business models are left intact.
"""
import json
from html.parser import HTMLParser
from pathlib import Path
from odoo import http
from odoo.http import request
from odoo.tools import file_open
from odoo.addons.catastro_pwa_retail_seller_guard.controllers.retail_security import RetailSellerGuardController

VERSION = '18.0.1.0.5'


class _ProductInfoText(HTMLParser):
    """Convierte HTML de ecommerce en texto seguro con párrafos."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style', 'iframe'):
            self.skip += 1
        if not self.skip and tag in ('p', 'div', 'br', 'h1', 'h2', 'h3', 'h4', 'li', 'tr'):
            self.parts.append('\n')
        if not self.skip and tag == 'li':
            self.parts.append('• ')

    def handle_endtag(self, tag):
        if tag in ('script', 'style', 'iframe'):
            self.skip = max(0, self.skip - 1)
        elif not self.skip and tag in ('p', 'div', 'h1', 'h2', 'h3', 'h4', 'li', 'tr'):
            self.parts.append('\n')

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def _product_info_text(value, limit=9000):
    if not value:
        return ''
    parser = _ProductInfoText()
    parser.feed(str(value)[:limit * 3])
    lines = [' '.join(line.split()) for line in ''.join(parser.parts).splitlines()]
    return '\n'.join(line for line in lines if line)[:limit]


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
                '<link rel="stylesheet" href="/catastro/pwa-session/product-info.css?v=' + VERSION + '">'
                '<script defer src="/catastro/pwa-session/product-info.js?v=' + VERSION + '"></script>'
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

    @http.route('/catastro/pwa-session/product-info', type='json', auth='user',
                methods=['POST'], readonly=True)
    def pwa_product_info(self, product_id=None, partner_id=None):
        """Lee datos comerciales del producto ya accesible al cotizador.

        Sin sudo ni cargas masivas. Se valida el cliente y producto con los
        mismos métodos de la ruta original de fotografía de Catastro PWA.
        """
        from odoo.exceptions import AccessError, ValidationError
        try:
            pid = int(product_id)
        except (TypeError, ValueError):
            raise ValidationError('Producto inválido.')
        if pid <= 0:
            raise ValidationError('Producto inválido.')
        self._quote_partner(partner_id)
        self._quote_access('read')
        product = self._quote_find_products(product_ids=[pid])
        if not product or len(product) != 1:
            raise AccessError('Producto no disponible para este usuario.')
        template = product.product_tmpl_id

        def info_from(records, names):
            for record in records:
                for key in names:
                    if key not in record._fields:
                        continue
                    value = record[key]
                    if value:
                        result = _product_info_text(value)
                        if result:
                            return result
            return ''

        # website_sale puede no estar instalado: no declarar dependencia.
        website_description = info_from([template, product],
            ['description_ecommerce', 'website_description'])
        sales_description = info_from([product, template], ['description_sale'])
        variant_description = info_from([product], ['product_variant_description'])

        brand = ''
        for record in (product, template):
            for field_name in ('product_brand_id', 'brand_id', 'mobile_brand_id'):
                if field_name in record._fields and record[field_name]:
                    value = record[field_name]
                    brand = value.display_name if hasattr(value, 'display_name') else str(value)
                    break
            if brand:
                break

        # Atributos reales de la variante, sin incluir los valores de otras
        # variantes como si fueran propios del producto seleccionado.
        attributes = []
        selected = {}
        if 'product_template_attribute_value_ids' in product._fields:
            for item in product.product_template_attribute_value_ids:
                attribute = item.attribute_id
                if attribute and item.name:
                    selected[attribute.id] = item.name

        if 'attribute_line_ids' in template._fields:
            for line in template.attribute_line_ids:
                attribute = line.attribute_id
                if not attribute:
                    continue
                value = selected.get(attribute.id)
                if not value:
                    values = line.value_ids.mapped('name') if 'value_ids' in line._fields else []
                    values = [v for v in values if v]
                    if len(values) == 1:
                        value = values[0]
                    elif len(values) > 1:
                        # No afirmar que un valor opcional es el de esta variante.
                        value = 'Opciones disponibles: ' + ' · '.join(values[:15])
                if value:
                    attributes.append({'name': attribute.display_name or '', 'value': value})
                if len(attributes) >= 35:
                    break
        else:
            # Compatibilidad con instalaciones donde la línea no está expuesta.
            for item in product.product_template_attribute_value_ids[:35] if 'product_template_attribute_value_ids' in product._fields else []:
                attributes.append({'name': item.attribute_id.display_name or '',
                                   'value': item.name or ''})

        # Solo categorías públicas de eCommerce. Nunca usar categ_id.
        website_categories = []
        for field_name in ('public_categ_ids', 'website_public_categ_ids'):
            if field_name in template._fields:
                website_categories = template[field_name][:20].mapped('display_name')
                break

        tags = []
        for field_name in ('website_tag_ids', 'product_tag_ids'):
            if field_name in template._fields:
                tags = template[field_name][:20].mapped('display_name')
                break

        return {
            'id': product.id,
            'name': product.display_name,
            'sku': product.default_code or '',
            'category': ' · '.join(website_categories),
            'brand': brand,
            'website_description': website_description,
            'sales_description': sales_description,
            'variant_description': variant_description,
            'attributes': attributes,
            'website_categories': website_categories,
            'tags': tags,
        }

    @http.route('/catastro/pwa-session/product-info.js', type='http', auth='public',
                methods=['GET'], csrf=False, sitemap=False)
    def pwa_product_info_js(self, **kwargs):
        path = Path(__file__).resolve().parent.parent / 'static' / 'src' / 'pwa' / 'product_info.js'
        return request.make_response(path.read_bytes(), headers=[
            ('Content-Type', 'application/javascript; charset=utf-8'),
            ('Cache-Control', 'no-store, max-age=0'),
            ('X-Content-Type-Options', 'nosniff'),
        ])

    @http.route('/catastro/pwa-session/product-info.css', type='http', auth='public',
                methods=['GET'], csrf=False, sitemap=False)
    def pwa_product_info_css(self, **kwargs):
        path = Path(__file__).resolve().parent.parent / 'static' / 'src' / 'pwa' / 'product_info.css'
        return request.make_response(path.read_bytes(), headers=[
            ('Content-Type', 'text/css; charset=utf-8'),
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
