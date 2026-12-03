# -*- coding: utf-8 -*-
"""PWA-specific protection for shop quotations.

Do not change stock_api_assing or global sale.order access rules: warehouse,
loyalty, ERP bridges and ordinary backend quotations retain their behavior.
"""
from odoo import http
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.http import request
from odoo.addons.conedera_odoo_census_mobile.controllers.pwa import ConederaFieldAppController


class RetailSellerGuardController(ConederaFieldAppController):
    def _pwa_is_store(self):
        return request.env.user.has_group('conedera_odoo_census_mobile.group_quote_retail')

    def _check_retail_owner(self, order):
        """A shared Consumer Final partner is not a shared quotation owner."""
        if not order or not order.exists():
            raise AccessError('Cotización no disponible para este usuario.')
        if self._quote_is_retail(order.partner_id.commercial_partner_id.id):
            if order.company_id != request.env.company or order.user_id != request.env.user:
                raise AccessError('Solo puede consultar y gestionar sus propias proformas de tienda.')
        return order

    def _require_census_role(self):
        # The store profile prevails over any other field-service groups.
        if self._pwa_is_store():
            raise AccessError('El perfil Tienda no permite acceder a funciones de Catastro.')
        return super()._require_census_role()

    @http.route()
    def bootstrap(self):
        data = super().bootstrap()
        if self._pwa_is_store():
            # Do not send data about census customers or other vendors merely
            # because a store user belongs to additional sales/team groups.
            for field in ('partners', 'visits', 'orders', 'products', 'teams',
                          'business_types', 'mobile_brands'):
                data[field] = []
            data.setdefault('capabilities', {})['census_role'] = False
        data.setdefault('capabilities', {})['retail_vendor_code_set'] = bool(
            (request.env.user.vendor_codes or '').strip())
        return data

    def _retail_quote_record(self, quote_id, operation='read'):
        return self._check_retail_owner(super()._retail_quote_record(quote_id, operation))

    @http.route()
    def quote_retail_search(self, term='', offset=0):
        """Filter BEFORE limit/offset. Never fetch a shared shopper's sales list."""
        partner = self._retail_quote_partner()
        Sale = self._quote_access('read')
        try:
            offset = int(offset or 0)
        except (ValueError, TypeError):
            offset = 0
        offset = max(0, min(1000, offset))
        query = str(term or '').strip()[:100]
        domain = [
            ('company_id', '=', request.env.company.id),
            ('partner_id.commercial_partner_id', '=', partner.id),
            ('user_id', '=', request.env.user.id),
            ('state', 'in', ['draft', 'sent', 'async']),
        ]
        if query:
            domain += ['|', ('name', 'ilike', query), ('client_order_ref', 'ilike', query)]
        orders = Sale.search(domain, order='date_order desc, id desc', limit=21, offset=offset)
        wh_ids = {wh['id'] for wh in self._quote_warehouses()}
        return {
            'items': [{
                'id': so.id, 'name': so.name, 'date_order': str(so.date_order or ''),
                'state': so.state, 'amount_total': so.amount_total,
                'currency': so.currency_id.symbol or so.currency_id.name,
                'client_order_ref': so.client_order_ref or '',
                'can_duplicate': (
                    so.state in ('draft', 'sent')
                    and not ('export_send' in so._fields and so.export_send == 'E')
                    and so.warehouse_id.id in wh_ids
                    and Sale.check_access_rights('create', raise_exception=False)
                ),
            } for so in orders[:20]],
            'has_more': len(orders) > 20, 'offset': offset,
        }

    def _quote_get_writable(self, quote_id):
        return self._check_retail_owner(super()._quote_get_writable(quote_id))

    def _quote_radis_status(self, order):
        self._check_retail_owner(order)
        result = super()._quote_radis_status(order)
        # The existing Radis sender exports order.user_id.vendor_codes for
        # manual and scheduled jobs. PWA must not send without the identifier.
        if result.get('installed') and not (order.user_id.vendor_codes or '').strip():
            result['vendor_code_missing'] = True
            result['can_send'] = False
        return result

    def _quote_record_payload(self, order):
        self._check_retail_owner(order)
        data = super()._quote_record_payload(order)
        data['salesperson_name'] = order.user_id.name or ''
        data['salesperson_erp_code'] = (order.user_id.vendor_codes or '').strip()
        return data

    @http.route()
    def quote_send_radis(self, quote_id, base_write_date=None):
        Sale = self._quote_access('read')
        try:
            quote_id = int(quote_id)
        except (TypeError, ValueError):
            raise ValidationError('Cotización inválida.')
        order = Sale.search([
            ('id', '=', quote_id),
            ('company_id', '=', request.env.company.id),
        ], limit=1)
        self._check_retail_owner(order)
        if not (order.user_id.vendor_codes or '').strip():
            raise UserError(
                'El vendedor de esta cotización no tiene Código de vendedor para Radis. '
                'Configure vendor_codes en Ajustes → Usuarios antes de enviarla.')
        return super().quote_send_radis(quote_id=quote_id, base_write_date=base_write_date)

    @http.route()
    def app(self, **kwargs):
        """Add a small visual enhancement, leaving the installed PWA JS intact.

        It is additive and therefore does not roll back newer features such as
        flexible Loyalty, ERP store codes, warehouse permissions or comments.
        """
        response = super().app(**kwargs)
        if not hasattr(response, 'get_data'):
            return response
        html = response.get_data(as_text=True)
        marker = '</body>'
        if marker in html and '/catastro_pwa_retail_seller_guard/static/src/pwa/post_save_radis.js' not in html:
            script = ('<script defer src="/catastro_pwa_retail_seller_guard/static/src/pwa/'
                      'post_save_radis.js?v=18.0.1.0.0"></script>')
            response.set_data(html.replace(marker, script + '\n' + marker, 1))
            response.headers['Cache-Control'] = 'no-cache, private, no-store'
        return response

    @http.route('/catastro/app/quote/seller/<int:quote_id>', type='http', auth='user',
                methods=['GET'], csrf=False, sitemap=False)
    def quote_seller(self, quote_id, **kwargs):
        """Read-only seller label for the PWA detail, respecting quote scope."""
        import json
        Sale = self._quote_access('read')
        order = Sale.search([
            ('id', '=', quote_id), ('company_id', '=', request.env.company.id)
        ], limit=1)
        self._check_retail_owner(order)
        if not self._quote_is_retail(order.partner_id.commercial_partner_id.id):
            self._require_census_role()
            self._visible_partner(order.partner_id.commercial_partner_id.id)
        payload = {
            'name': order.user_id.name or '',
            'vendor_code': (order.user_id.vendor_codes or '').strip(),
        }
        return request.make_response(json.dumps(payload, ensure_ascii=False), headers=[
            ('Content-Type', 'application/json; charset=utf-8'),
            ('Cache-Control', 'private, no-store'),
            ('X-Content-Type-Options', 'nosniff'),
        ])
