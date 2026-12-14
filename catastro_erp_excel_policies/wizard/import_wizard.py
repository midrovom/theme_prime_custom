import base64
from collections import defaultdict
from hashlib import sha256
import html
import math
import re
import unicodedata

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError
from .xlsx_reader import read_first_sheet
from .policy_plan import plan_products, counts


HEADERS = {
    'sku': {'sku', 'codigo sku', 'codigo erp', 'codigo_erp', 'referencia interna', 'default_code', 'internal reference'},
    'discount': {'descuento', 'descuento %', 'descuento_pct', 'discount', 'discount_percent', 'porcentaje descuento', 'porcentaje de descuento'},
    'fixed': {'precio', 'precio fijo', 'precio_fijo', 'fixed_price', 'precio venta'},
    'minimum_qty': {'cantidad minima', 'cantidad_minima', 'min_quantity', 'minimo'},
}


def _norm(text):
    return ' '.join(''.join(ch for ch in unicodedata.normalize('NFKD', str(text or ''))
                           if not unicodedata.combining(ch)).lower().replace('_', ' ').split())


def _number(value, row_num, label, required=False):
    value = str(value or '').strip().replace('%', '')
    if not value:
        if required:
            raise ValueError('Fila %s: falta %s.' % (row_num, label))
        return None
    if ',' in value and '.' in value:
        raise ValueError('Fila %s: formato ambiguo en %s (use decimal con punto).' % (row_num, label))
    try:
        result = float(value.replace(',', '.'))
    except ValueError as exc:
        raise ValueError('Fila %s: %s debe ser numérico.' % (row_num, label)) from exc
    if not math.isfinite(result):
        raise ValueError('Fila %s: %s no es un número finito.' % (row_num, label))
    return result


def _parse_rows(matrix, kind, omitted=None, row_numbers=None):
    header = [_norm(s) for s in matrix[0]]
    indexes = {}
    for column, aliases in HEADERS.items():
        if kind == 'policy' and omitted is not None and column not in ('sku', 'discount'):
            continue
        found = [i for i, label in enumerate(header) if label in {_norm(a) for a in aliases}]
        if len(found) > 1:
            raise ValueError('Hay dos columnas para %s; use una sola.' % column)
        if found:
            indexes[column] = found[0]
    if 'sku' not in indexes:
        raise ValueError('Falta columna SKU / Referencia interna.')
    if kind in ('reward', 'policy') and 'discount' not in indexes:
        raise ValueError('Falta columna descuento_pct. Use 15 para 15 %, no 0.15.')
    if kind == 'pricelist' and not any(c in indexes for c in ('fixed', 'discount')):
        raise ValueError('Incluya precio_fijo o descuento_pct para cada SKU.')
    result = []
    seen = {}
    for offset, values in enumerate(matrix[1:], 1):
        rowno = row_numbers[offset] if row_numbers is not None else offset + 1
        def cell(column):
            i = indexes.get(column)
            return values[i] if i is not None and i < len(values) else ''
        if not any(str(v).strip() for v in values):
            continue
        sku = str(cell('sku')).strip()
        if kind == 'policy' and omitted is not None:
            # El archivo crudo solo necesita SKU y descuento. Las demás columnas
            # no intervienen en la política plana ni pueden invalidar una fila.
            try:
                if not sku:
                    raise ValueError('Fila %s: SKU vacío.' % rowno)
                raw = str(cell('discount')).strip()
                if not re.fullmatch(r'[+-]?(?:[0-9]+(?:[.,][0-9]*)?|[.,][0-9]+)(?:[eE][+-]?[0-9]+)?\s*%?', raw):
                    raise ValueError('Fila %s: descuento_pct vacío o no numérico.' % rowno)
                disc = _number(raw, rowno, 'descuento_pct', required=True)
                if not 0 < disc <= 100 or round(disc, 6) <= 0:
                    raise ValueError('Fila %s: descuento fuera del rango permitido (>0 y <=100, hasta seis decimales).' % rowno)
            except ValueError as exc:
                omitted.append((rowno, sku, str(exc)))
                continue
            # Duplicados se revisan después de resolver SKU: los inexistentes
            # pueden repetirse en el archivo crudo sin bloquear el lote.
            result.append({'row': rowno, 'sku': sku, 'discount': round(disc, 6),
                           'fixed': None, 'minimum_qty': 0})
            continue
        if not sku:
            raise ValueError('Fila %s: SKU vacío.' % rowno)
        if sku in seen:
            raise ValueError('SKU %s repetido en filas %s y %s.' % (sku, seen[sku], rowno))
        seen[sku] = rowno
        disc = _number(cell('discount'), rowno, 'descuento_pct')
        price = _number(cell('fixed'), rowno, 'precio_fijo')
        minqty = _number(cell('minimum_qty'), rowno, 'cantidad_minima')
        if disc is not None and not 0 <= disc <= 100:
            raise ValueError('Fila %s: el descuento debe estar entre 0 y 100.' % rowno)
        if kind in ('reward', 'policy') and (disc is None or disc <= 0):
            raise ValueError('Fila %s: la recompensa requiere descuento mayor que cero.' % rowno)
        if kind == 'pricelist':
            if (disc is None) == (price is None):
                raise ValueError('Fila %s: ingrese solo precio_fijo o descuento_pct.' % rowno)
            if price is not None and price < 0:
                raise ValueError('Fila %s: el precio no puede ser negativo.' % rowno)
        if minqty is not None and minqty < 0:
            raise ValueError('Fila %s: cantidad mínima inválida.' % rowno)
        result.append({'row': rowno, 'sku': sku, 'discount': disc,
                       'fixed': price, 'minimum_qty': minqty or 0})
    if not result and not (kind == 'policy' and omitted is not None):
        raise ValueError('El Excel no contiene productos debajo de las cabeceras.')
    return result


class CatastroERPExcelImportWizard(models.TransientModel):
    _name = 'catastro.erp.excel.import.wizard'
    _description = 'Importador Excel SKU ERP (Loyalty y listas de precios)'

    import_kind = fields.Selection([
        ('policy', 'Política completa: SKU y porcentaje'),
        ('rule', 'SKU para regla Loyalty'),
        ('reward', 'SKU y descuento para recompensa Loyalty'),
        ('pricelist', 'SKU y precio para lista de precios'),
    ], required=True, default='policy')
    company_id = fields.Many2one('res.company', required=True,
                                  default=lambda self: self.env.company)
    program_id = fields.Many2one('loyalty.program', string='Programa Loyalty existente')
    rule_id = fields.Many2one('loyalty.rule', string='Regla a actualizar')
    reward_id = fields.Many2one('loyalty.reward', string='Recompensa a actualizar')
    policy_flow = fields.Selection([('group', 'Grupo de políticas guardado'),
                                    ('legacy', 'Código ERP manual (compatibilidad)')],
                                   required=True, default='group', string='Destino de la política')
    policy_group_id = fields.Many2one('catastro.erp.policy.group', string='Política comercial',
                                      domain="[('company_id', '=', company_id)]")
    group_operation = fields.Selection([
        ('replace', 'Reemplazar todos los descuentos de esta política'),
        ('update', 'Actualizar solo los SKU del Excel'),
        ('add', 'Añadir únicamente SKU nuevos'),
    ], required=True, default='replace', string='Operación del grupo')
    campaign_name = fields.Char(string='Nombre de política ERP')
    campaign_key = fields.Char(string='Código de política ERP',
                               help='Identificador estable para actualizar la misma política en futuras importaciones.')
    pricelist_id = fields.Many2one('product.pricelist', string='Lista de precios existente')
    new_pricelist = fields.Boolean(string='Crear lista de precios nueva')
    pricelist_name = fields.Char(string='Nombre de la lista nueva')
    currency_id = fields.Many2one('res.currency', string='Moneda',
                                  default=lambda self: self.env.company.currency_id)
    restrict_users = fields.Boolean(string='Solo usuarios autorizados')
    allowed_user_ids = fields.Many2many('res.users', string='Usuarios autorizados',
                                       domain=[('share', '=', False)])
    apply_warehouse_scope = fields.Boolean(
        string='Asignar bodegas a todas las reglas importadas', default=False,
        help='Opcional. Si no se marca, la asignación de bodegas existente no cambia.')
    warehouse_ids = fields.Many2many(
        'stock.warehouse', 'catastro_erp_excel_import_warehouse_rel',
        'wizard_id', 'warehouse_id', string='Bodegas aplicables al lote',
        help='Las bodegas elegidas se aplican a todas las políticas o reglas de este lote.')
    update_mode = fields.Selection([
        ('append', 'Añadir/actualizar sin quitar productos anteriores'),
        ('replace', 'Reemplazar productos gestionados desde Excel'),
    ], required=True, default='append')
    allow_empty_policy = fields.Boolean(
        string='Confirmo retirar todos los descuentos si no hay SKU válidos', default=False,
        help='Solo para reemplazar una política completa que deba quedar sin descuentos.')
    file_data = fields.Binary(string='Archivo Excel (.xlsx)', required=True, attachment=False)
    filename = fields.Char(string='Nombre del archivo')
    preview_html = fields.Html(string='Resultado de validación', readonly=True, sanitize=True)
    preview_hash = fields.Char(readonly=True)
    preview_ok = fields.Boolean(readonly=True)
    imported_summary = fields.Text(readonly=True)

    @api.model
    def default_get(self, fields_list):
        vals = super().default_get(fields_list)
        company_id = vals.get('company_id') or self.env.context.get('default_company_id') or self.env.company.id
        company = self.env['res.company'].browse(company_id).exists()
        import_kind = vals.get('import_kind') or self.env.context.get('default_import_kind') or 'policy'
        if import_kind == 'policy' and 'update_mode' in fields_list and 'default_update_mode' not in self.env.context:
            vals['update_mode'] = 'replace'
        if company and import_kind != 'pricelist' and not (
                import_kind == 'policy' and vals.get('policy_flow', self.env.context.get('default_policy_flow', 'group')) == 'group'):
            warehouses = company.catastro_erp_default_warehouse_ids.filtered(
                lambda wh: wh.company_id == company)
            if warehouses:
                if 'warehouse_ids' in fields_list and 'warehouse_ids' not in vals:
                    vals['warehouse_ids'] = [(6, 0, warehouses.ids)]
                if 'apply_warehouse_scope' in fields_list and 'default_apply_warehouse_scope' not in self.env.context:
                    vals['apply_warehouse_scope'] = True
        return vals

    @api.onchange('import_kind')
    def _onchange_import_kind_mode(self):
        self.update_mode = 'replace' if self.import_kind == 'policy' else 'append'
        self.allow_empty_policy = False

    @api.onchange('company_id')
    def _onchange_company_warehouse_defaults(self):
        # La selección sigue siendo editable para cada lote; cambiar la empresa
        # vuelve a cargar sus valores, evitando mezclar bodegas de compañías.
        if self.import_kind == 'policy' and self.policy_flow == 'group':
            if self.policy_group_id.company_id != self.company_id:
                self.policy_group_id = False
            self._onchange_policy_group()
            return
        warehouses = self.company_id.catastro_erp_default_warehouse_ids.filtered(
            lambda wh: wh.company_id == self.company_id)
        self.warehouse_ids = [(6, 0, warehouses.ids)]
        self.apply_warehouse_scope = bool(warehouses) and self.import_kind != 'pricelist'

    @api.onchange('policy_group_id', 'policy_flow', 'import_kind')
    def _onchange_policy_group(self):
        if self.import_kind == 'policy' and self.policy_flow == 'group':
            group = self.policy_group_id
            if group and group.company_id != self.company_id:
                self.policy_group_id = False
                group = self.policy_group_id
            self.campaign_name = group.name
            self.campaign_key = group.code
            self.warehouse_ids = group.warehouse_ids
            self.apply_warehouse_scope = bool(group)
        elif self.import_kind != 'pricelist':
            self._onchange_company_warehouse_defaults()
        else:
            self.apply_warehouse_scope = False

    def _is_group_policy(self):
        return self.import_kind == 'policy' and self.policy_flow == 'group'

    def _policy_group_check(self):
        if self._is_group_policy():
            group = self.policy_group_id
            if not group or group.company_id != self.company_id:
                raise ValidationError('Seleccione un grupo de políticas de la empresa.')
            group.check_access('read')
            if self.company_id not in self.env.companies:
                raise AccessError('Seleccione una empresa activa y autorizada.')
            if (self.campaign_key != group.code or self.campaign_name != group.name
                    or not self.apply_warehouse_scope or set(self.warehouse_ids.ids) != set(group.warehouse_ids.ids)):
                raise ValidationError('La configuración del grupo cambió. Vuelva a seleccionar el grupo y valide el Excel.')
        elif self.import_kind == 'policy' and self.campaign_key:
            if self.env['catastro.erp.policy.group'].search_count([
                ('company_id', '=', self.company_id.id), ('code', '=', self.campaign_key.strip())
            ]):
                raise ValidationError('Este código ERP ya pertenece a un grupo. Selecciónelo en el modo Grupo de políticas guardado.')

    def _existing_policy_programs(self):
        prefix = '%s:%s:' % (self.company_id.id, self.campaign_key.strip())
        return self.env['loyalty.program'].with_company(self.company_id).with_context(active_test=False).search([
            ('company_id', '=', self.company_id.id), ('catastro_erp_batch_key', '!=', False)
        ]).filtered(lambda p: p.catastro_erp_batch_key.startswith(prefix))

    def _scope_values(self, *records):
        # Read the same fields used by the existing warehouse integration.
        values = []
        for recordset in records:
            for record in recordset:
                info = self._warehouse_target_field(record)
                if info:
                    values.append(set(record[info[0]].ids))
        return values

    def _group_plan(self, rows):
        previous, programs, keys = {}, self._existing_policy_programs(), set()
        scope = set(self.warehouse_ids.ids)
        prefix = '%s:%s:' % (self.company_id.id, self.campaign_key.strip())
        snapshot = []
        for program in programs:
            key = program.catastro_erp_batch_key
            if key in keys:
                raise ValidationError('Hay programas ERP duplicados: %s.' % key)
            keys.add(key)
            rule, reward = program.rule_ids, program.reward_ids
            if len(rule) != 1 or len(reward) != 1:
                raise ValidationError('El programa %s fue modificado manualmente. Revíselo.' % program.name)
            rate = round(reward.discount, 6)
            if (program.program_type != 'promotion' or reward.reward_type != 'discount'
                    or reward.discount_mode != 'percent' or reward.discount_applicability != 'specific'
                    or key != prefix + ('%.6f' % rate)
                    or set(rule.product_ids.ids) != set(reward.discount_product_ids.ids)):
                raise ValidationError('La estructura de %s no coincide con una política plana ERP. Revísela antes de importar.' % program.name)
            values = self._scope_values(program, rule, reward)
            if program.active and (not values or any(v != scope for v in values)):
                raise ValidationError('Las bodegas de %s no coinciden con el grupo. Revise la asignación existente antes de vincularlo.' % program.name)
            snapshot.append((program.id, str(program.write_date), str(rule.write_date), str(reward.write_date),
                             program.active, rate, tuple(sorted(rule.product_ids.ids)),
                             tuple(tuple(sorted(v)) for v in values)))
            if program.active:
                for product in rule.product_ids:
                    if product.id in previous:
                        raise ValidationError('El SKU %s tiene más de un descuento en esta política. Corrija la duplicidad antes de importar.' % product.default_code)
                    previous[product.id] = rate
        incoming = {r['product'].id: round(r['discount'], 6) for r in rows}
        if any(rate <= 0 for rate in incoming.values()):
            raise ValidationError('Los descuentos deben ser positivos con un máximo de seis decimales.')
        final = plan_products(previous, incoming, self.group_operation)
        self._check_group_conflicts(final, programs)
        return previous, final, tuple(sorted(snapshot))

    def _check_group_conflicts(self, final, own_programs):
        if not final:
            return
        scope = set(self.warehouse_ids.ids)
        # Only explicit SKU percentage rewards can be compared reliably here.
        # Empty/unknown warehouse scope is conservatively treated as unrestricted.
        rewards = self.env['loyalty.reward'].with_company(self.company_id).search([
            ('program_id.active', '=', True),
            ('program_id.company_id', 'in', [False, self.company_id.id]),
            ('program_id', 'not in', own_programs.ids),
            ('reward_type', '=', 'discount'), ('discount_mode', '=', 'percent'),
            ('discount_applicability', '=', 'specific'),
            ('discount_product_ids', 'in', list(final)),
        ])
        conflicts = []
        for reward in rewards:
            program = reward.program_id
            values = self._scope_values(program, program.rule_ids, reward)
            possible = set().union(*values) if values and all(values) else scope
            if not scope.intersection(possible):
                continue
            for product in reward.discount_product_ids:
                if product.id in final:
                    conflicts.append('%s — %s (%s%%)' % (product.default_code, program.name, reward.discount))
                    if len(conflicts) >= 20:
                        break
            if len(conflicts) >= 20:
                break
        if conflicts:
            raise ValidationError('Posible conflicto de promociones por SKU y bodega. Revise estos descuentos activos antes de importar (hasta 20):\n' + '\n'.join(conflicts))

    def _group_preview_html(self, plan):
        previous, final, _snapshot = plan
        added, changed, removed, unchanged = counts(previous, final)
        product_model = self.env['product.product'].with_context(active_test=False)
        ids = sorted(set(previous) | set(final), key=lambda p: (previous.get(p) == final.get(p), p))
        sample = []
        for product in product_model.browse(ids[:30]):
            old, new = previous.get(product.id), final.get(product.id)
            state = 'Nuevo' if old is None else 'Retirado' if new is None else 'Sin cambio' if old == new else 'Actualizado'
            sample.append('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
                html.escape(product.default_code or product.display_name),
                '—' if old is None else '%g %%' % old,
                '—' if new is None else '%g %%' % new, state))
        return ('<p><strong>Política: %s (%s)</strong><br/>Bodegas: %s</p>'
                '<p>SKU nuevos: %d | Actualizados: %d | Retirados: %d | Sin cambios: %d. '
                'Total final: %d. No se modifican otras políticas.</p>'
                '<table class="table table-sm"><thead><tr><th>SKU</th><th>Anterior</th><th>Nuevo</th><th>Estado</th></tr></thead>'
                '<tbody>%s</tbody></table><p>Muestra de hasta 30 SKU, cambios primero.</p>') % (
                    html.escape(self.policy_group_id.name), html.escape(self.policy_group_id.code),
                    html.escape(', '.join(self.warehouse_ids.mapped('display_name'))),
                    added, changed, removed, unchanged, len(final), ''.join(sample))

    @api.onchange('program_id')
    def _onchange_program(self):
        if self.program_id:
            self.company_id = self.program_id.company_id or self.env.company

    @api.onchange('pricelist_id')
    def _onchange_pricelist(self):
        if self.pricelist_id:
            self.company_id = self.pricelist_id.company_id or self.env.company
            self.currency_id = self.pricelist_id.currency_id
            self.restrict_users = self.pricelist_id.catastro_access_restricted
            self.allowed_user_ids = self.pricelist_id.catastro_allowed_user_ids

    def _check_manager(self):
        if not (self.env.user.has_group('sales_team.group_sale_manager')
                or self.env.user.has_group('base.group_system')):
            raise AccessError('Solo Gerentes de Ventas o administradores pueden importar políticas ERP.')

    # El campo de restricción lo proporciona el módulo de Loyalty por bodega.
    # No se crea un campo paralelo que la PWA pudiera ignorar.
    _WAREHOUSE_FIELD_NAMES = (
        'catastro_warehouse_ids', 'catastro_allowed_warehouse_ids',
        'allowed_warehouse_ids', 'applicable_warehouse_ids',
        'warehouse_ids', 'warehouse_id', 'catastro_warehouse_id',
    )

    def _warehouse_target_field(self, recordset):
        for name in self._WAREHOUSE_FIELD_NAMES:
            field = recordset._fields.get(name)
            if field and field.type in ('many2many', 'many2one') and field.comodel_name == 'stock.warehouse':
                return name, field.type
        return None

    def _warehouse_scope_targets(self):
        if self.import_kind == 'policy':
            names = ('loyalty.program', 'loyalty.rule', 'loyalty.reward')
        elif self.import_kind == 'rule':
            names = ('loyalty.rule',)
        elif self.import_kind == 'reward':
            names = ('loyalty.reward',)
        else:
            names = ()
        return [(model, self._warehouse_target_field(self.env[model]))
                for model in names if self._warehouse_target_field(self.env[model])]

    def _check_warehouse_scope(self):
        if not self.apply_warehouse_scope:
            return
        if self.import_kind == 'pricelist':
            raise ValidationError('La asignación masiva de bodegas aplica a políticas y reglas Loyalty, no a listas de precios.')
        if not self.warehouse_ids:
            raise ValidationError('Seleccione al menos una bodega para aplicar al lote.')
        bad = self.warehouse_ids.filtered(lambda wh: wh.company_id != self.company_id)
        if bad:
            raise ValidationError('Las bodegas seleccionadas deben pertenecer a la empresa de la importación: %s.' % ', '.join(bad.mapped('display_name')))
        targets = self._warehouse_scope_targets()
        if not targets:
            raise ValidationError(
                'No se encontró el campo de bodegas del complemento Loyalty por bodega. '
                'Instale o actualice ese complemento antes de realizar la asignación masiva. '
                'Puede importar sin marcar esta opción para conservar el funcionamiento anterior.')
        if len(self.warehouse_ids) > 1 and any(field[1] == 'many2one' for _, field in targets):
            raise ValidationError('El módulo de bodegas solo permite una bodega por regla. Seleccione una o actualice el complemento.')

    def _assign_warehouse_scope(self, *records):
        if not self.apply_warehouse_scope:
            return
        for recordset in records:
            if not recordset:
                continue
            info = self._warehouse_target_field(recordset)
            if not info:
                continue
            name, field_type = info
            if field_type == 'many2many':
                recordset.write({name: [(6, 0, self.warehouse_ids.ids)]})
            else:
                recordset.write({name: self.warehouse_ids.id})

    def _get_payload(self):
        self.ensure_one()
        self._check_manager()
        if self.company_id not in self.env.user.company_ids:
            raise AccessError('La empresa no está autorizada para este usuario.')
        if not self.filename or not self.filename.lower().endswith('.xlsx'):
            raise ValidationError('Seleccione un archivo .xlsx (Excel moderno).')
        try:
            payload = base64.b64decode(self.file_data, validate=True)
        except (ValueError, TypeError) as exc:
            raise ValidationError('No se pudo leer el archivo Excel.') from exc
        return payload

    def _load_rows(self):
        payload = self._get_payload()
        omitted = []
        try:
            if self.import_kind == 'policy':
                row_numbers = []
                matrix = read_first_sheet(payload, row_numbers=row_numbers)
                rows = _parse_rows(matrix, self.import_kind, omitted, row_numbers)
            else:
                rows = _parse_rows(read_first_sheet(payload), self.import_kind)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc
        return rows, payload, omitted

    def _resolve_skus(self, rows, omitted=None):
        codes = [r['sku'] for r in rows]
        products = self.env['product.product'].with_company(self.company_id).search([
            ('default_code', 'in', codes), ('active', '=', True), ('sale_ok', '=', True),
            ('company_id', 'in', [False, self.company_id.id]),
        ])
        by_sku = defaultdict(list)
        for product in products:
            by_sku[product.default_code].append(product)
        mistakes = []
        valid = []
        resolved = {}
        for row in rows:
            matches = by_sku.get(row['sku'], [])
            if len(matches) == 0:
                message = 'Fila %s: SKU %s inexistente, inactivo o no vendible.' % (row['row'], row['sku'])
                if self.import_kind == 'policy' and omitted is not None:
                    omitted.append((row['row'], row['sku'], message))
                else:
                    mistakes.append(message)
            elif len(matches) > 1:
                mistakes.append('Fila %s: SKU %s ambiguo (%s productos).' % (row['row'], row['sku'], len(matches)))
            else:
                if self.import_kind == 'policy' and omitted is not None and row['sku'] in resolved:
                    mistakes.append('SKU %s repetido en filas válidas %s y %s.' % (
                        row['sku'], resolved[row['sku']], row['row']))
                    continue
                resolved[row['sku']] = row['row']
                row['product'] = matches[0]
                valid.append(row)
        if mistakes:
            raise ValidationError('No se importó ningún producto.\n' + '\n'.join(mistakes[:60]) +
                                  ('\n… y más errores.' if len(mistakes) > 60 else ''))
        return valid

    def _check_context(self, rows):
        self._policy_group_check()
        self._check_warehouse_scope()
        if self.import_kind in ('rule', 'reward'):
            if not self.program_id:
                raise ValidationError('Seleccione un programa Loyalty existente.')
            if self.program_id.company_id and self.program_id.company_id != self.company_id:
                raise ValidationError('El programa pertenece a otra empresa.')
            if self.rule_id and self.rule_id.program_id != self.program_id:
                raise ValidationError('La regla seleccionada pertenece a otro programa.')
            if self.reward_id and self.reward_id.program_id != self.program_id:
                raise ValidationError('La recompensa seleccionada pertenece a otro programa.')
            if self.import_kind == 'reward':
                rates = {r['discount'] for r in rows}
                if len(rates) != 1:
                    raise ValidationError('Una recompensa nativa solo tiene un porcentaje. '
                                          'Use «Política completa» para SKU con porcentajes diferentes.')
        elif self.import_kind == 'policy':
            if not self.campaign_name or not self.campaign_key:
                raise ValidationError('Indique nombre y código estable de la política ERP.')
            if not re.fullmatch(r'[A-Za-z0-9_.-]{1,64}', self.campaign_key.strip()):
                raise ValidationError('El código de política admite 1-64 letras, números, guiones, punto o _.')
            if self.program_id and self.program_id.company_id and self.program_id.company_id != self.company_id:
                raise ValidationError('La política seleccionada pertenece a otra empresa.')
        elif self.import_kind == 'pricelist':
            if self.new_pricelist:
                if not self.pricelist_name or not self.currency_id:
                    raise ValidationError('Indique nombre y moneda para crear la lista de precios.')
            elif not self.pricelist_id:
                raise ValidationError('Elija una lista existente o marque Crear lista nueva.')
            if self.pricelist_id and not self.new_pricelist:
                if self.pricelist_id.company_id and self.pricelist_id.company_id != self.company_id:
                    raise ValidationError('La lista de precios pertenece a otra compañía.')
            if self.restrict_users and not self.allowed_user_ids:
                raise ValidationError('Seleccione al menos un usuario autorizado para la lista restringida.')
            if self.allowed_user_ids and any(self.company_id not in user.company_ids for user in self.allowed_user_ids):
                raise ValidationError('Los usuarios autorizados deben tener acceso a la empresa de la lista.')
        return rows

    def _validated(self):
        rows, payload, omitted = self._load_rows()
        self._check_context(rows)
        rows = self._resolve_skus(rows, omitted)
        if self.import_kind == 'policy' and not rows:
            if not (self._is_policy_replace() and self.allow_empty_policy):
                raise ValidationError('No hay SKU válidos. No se modificará la política. '
                                      'Para dejarla sin descuentos, elija Reemplazar y confirme explícitamente '
                                      'la retirada total. Filas omitidas: %d.\n%s' % (
                                          len(omitted), '\n'.join(x[2] for x in sorted(omitted)[:20])))
        if self.import_kind == 'pricelist' and self.pricelist_id and not self.new_pricelist:
            items = self.env['product.pricelist.item'].search([
                ('pricelist_id', '=', self.pricelist_id.id),
                ('applied_on', '=', '0_product_variant'),
                ('product_id', 'in', [r['product'].id for r in rows]),
            ])
            wanted = {(r['product'].id, round(r['minimum_qty'], 6)): r['sku'] for r in rows}
            hits = defaultdict(list)
            for item in items:
                key = (item.product_id.id, round(item.min_quantity, 6))
                if key in wanted:
                    hits[key].append(item)
            for key, found in hits.items():
                if len(found) > 1 or any(not it.catastro_excel_managed for it in found):
                    raise ValidationError('SKU %s: ya existe una regla manual o duplicada. '
                                          'No se sobrescribirá.' % wanted[key])
        if self.import_kind == 'policy':
            prefix = '%s:%s:' % (self.company_id.id, self.campaign_key.strip())
            existing = self.env['loyalty.program'].with_context(active_test=False).search([
                ('company_id', '=', self.company_id.id), ('catastro_erp_batch_key', '!=', False)
            ]).filtered(lambda p: (p.catastro_erp_batch_key or '').startswith(prefix))
            for program in existing:
                if len(program.rule_ids) != 1 or len(program.reward_ids) != 1:
                    raise ValidationError('El programa ERP %s fue modificado manualmente. Revíselo.' % program.name)
        return rows, payload, sorted(omitted)

    def _is_policy_replace(self):
        return self.import_kind == 'policy' and (
            self.group_operation == 'replace' if self._is_group_policy() else self.update_mode == 'replace')

    def _omitted_preview(self, rows, omitted):
        if self.import_kind != 'policy':
            return ''
        warning = ('Los SKU ausentes o sin una fila válida perderán el descuento de esta política.'
                   if self._is_policy_replace() else
                   'Las filas omitidas no modifican descuentos existentes en esta modalidad.')
        if not rows and self._is_policy_replace():
            warning += ' ATENCIÓN: se retirarán TODOS los descuentos de esta política.'
        items = ''.join('<tr><td>%s</td><td>%s</td><td>%s</td></tr>' % (
            num, html.escape(sku), html.escape(reason)) for num, sku, reason in omitted[:100])
        return ('<p><strong>SKU válidos: %d | Filas omitidas: %d.</strong> %s</p>' % (
                    len(rows), len(omitted), html.escape(warning)) +
                ('<table class="table table-sm"><thead><tr><th>Fila Excel</th><th>SKU</th><th>Motivo</th></tr></thead>'
                 '<tbody>%s</tbody></table><p>Mostrando %d de %d filas omitidas.</p>' % (
                     items, min(100, len(omitted)), len(omitted)) if omitted else ''))

    def _reopen(self):
        return {'type': 'ir.actions.act_window', 'res_model': self._name,
                'res_id': self.id, 'view_mode': 'form', 'target': 'new'}

    def _preview_signature(self, payload, plan=None, rows=None, omitted=None):
        controls = (self.import_kind, self.company_id.id, self.program_id.id,
                    self.rule_id.id, self.reward_id.id, self.campaign_name,
                    self.campaign_key, self.pricelist_id.id, self.new_pricelist,
                    self.pricelist_name, self.currency_id.id, self.restrict_users,
                    tuple(sorted(self.allowed_user_ids.ids)), self.update_mode,
                    self.apply_warehouse_scope, tuple(sorted(self.warehouse_ids.ids)))
        if self._is_group_policy():
            previous, final, snapshot = plan
            controls += (self.policy_group_id.id, self.group_operation, snapshot,
                         tuple(sorted(previous.items())), tuple(sorted(final.items())))
        else:
            controls += (self.policy_flow,)
        if self.import_kind == 'policy':
            controls += (self.allow_empty_policy,
                         tuple((r['row'], r['sku'], r['product'].id, r['discount']) for r in rows),
                         tuple(omitted))
        return sha256(payload + repr(controls).encode('utf-8')).hexdigest()

    def action_preview(self):
        self.ensure_one()
        rows, payload, omitted = self._validated()
        preview_lines = []
        for r in rows[:20]:
            info = ('%s %%' % r['discount'] if r['discount'] is not None else
                    ('Precio: %s' % r['fixed'] if r['fixed'] is not None else 'SKU asociado'))
            preview_lines.append('<tr><td>%s</td><td>%s</td><td>%s</td></tr>' %
                                 (html.escape(r['sku']), html.escape(r['product'].display_name), html.escape(info)))
        rates = len({r['discount'] for r in rows if r['discount'] is not None})
        if self._is_group_policy():
            plan = self._group_plan(rows)
            self.write({'preview_hash': self._preview_signature(payload, plan, rows, omitted), 'preview_ok': True,
                        'preview_html': self._omitted_preview(rows, omitted) + self._group_preview_html(plan)})
            return self._reopen()
        self.write({
            'preview_hash': self._preview_signature(payload, rows=rows, omitted=omitted), 'preview_ok': True,
            'preview_html': self._omitted_preview(rows, omitted) + '<p><strong>Válido: %d SKU, %d porcentajes diferentes.</strong> '
                            'Muestra de las primeras 20 filas. Ningún dato ha cambiado aún.</p>'
                            '<table class="table table-sm"><thead><tr><th>SKU</th><th>Producto</th><th>Valor</th></tr></thead>'
                            '<tbody>%s</tbody></table>' % (len(rows), rates, ''.join(preview_lines)),
        })
        return self._reopen()

    def _upsert_policy(self, rows, force_replace=False):
        by_rate = defaultdict(list)
        for row in rows:
            by_rate[row['discount']].append(row['product'])
        Program = self.env['loyalty.program'].with_company(self.company_id)
        prefix = '%s:%s:' % (self.company_id.id, self.campaign_key.strip())
        existing = Program.with_context(active_test=False).search([
            ('company_id', '=', self.company_id.id), ('catastro_erp_batch_key', '!=', False)
        ]).filtered(lambda p: (p.catastro_erp_batch_key or '').startswith(prefix))
        current_keys = set()
        for percent, products in sorted(by_rate.items()):
            key = prefix + ('%.6f' % percent)
            current_keys.add(key)
            program = existing.filtered(lambda p: p.catastro_erp_batch_key == key)
            if len(program) > 1:
                raise ValidationError('Existen programas duplicados para la política %s.' % key)
            prod_ids = list({p.id for p in products})
            rule_vals = {'product_ids': [(6, 0, prod_ids)], 'minimum_qty': 1,
                         'minimum_amount': 0, 'reward_point_amount': 1,
                         'reward_point_mode': 'order'}
            reward_vals = {'reward_type': 'discount', 'discount_mode': 'percent',
                           'discount': percent, 'discount_applicability': 'specific',
                           'discount_product_ids': [(6, 0, prod_ids)], 'required_points': 1,
                           'description': '%s: %s%%' % (self.campaign_name, percent)}
            label = '%s | %s%%' % (self.campaign_name.strip(), percent)
            if program and self._is_group_policy() and program.active:
                if set(program.rule_ids.product_ids.ids) != set(prod_ids):
                    program.rule_ids.write({'product_ids': [(6, 0, prod_ids)]})
                    program.reward_ids.write({'discount_product_ids': [(6, 0, prod_ids)]})
                if any(v != set(self.warehouse_ids.ids) for v in self._scope_values(program, program.rule_ids, program.reward_ids)):
                    raise ValidationError('Cambió la asignación de bodegas de %s.' % program.name)
                # The preview already checked the exact warehouse scope. Preserve
                # existing dates, custom descriptions and other rule attributes.
                continue
            if program:
                program.write({'name': label, 'active': True})
                if not program.rule_ids or not program.reward_ids:
                    raise ValidationError('La política %s fue alterada manualmente. Revísela antes de importar.' % key)
                program.rule_ids[:1].write(rule_vals)
                program.reward_ids[:1].write(reward_vals)
                if len(program.rule_ids) != 1 or len(program.reward_ids) != 1:
                    raise ValidationError('La política %s tiene reglas o recompensas adicionales: no se sobrescribirá.' % key)
            else:
                created = Program.create({
                    'name': label, 'company_id': self.company_id.id,
                    'currency_id': self.company_id.currency_id.id,
                    'program_type': 'promotion', 'trigger': 'auto', 'applies_on': 'current',
                    'catastro_erp_batch_key': key,
                    'rule_ids': [(0, 0, rule_vals)],
                    'reward_ids': [(0, 0, reward_vals)],
                })
                if len(created.rule_ids) != 1 or len(created.reward_ids) != 1:
                    raise ValidationError('Odoo generó más de una regla/recompensa al crear %s. '
                                          'No se importará parcialmente.' % label)
                created.rule_ids.write(rule_vals)
                created.reward_ids.write(reward_vals)
                program = created
            self._assign_warehouse_scope(program, program.rule_ids, program.reward_ids)
            if self._is_group_policy():
                values = self._scope_values(program, program.rule_ids, program.reward_ids)
                if not values or any(v != set(self.warehouse_ids.ids) for v in values):
                    raise ValidationError('No se pudo confirmar la asignación de bodegas de %s.' % program.name)
        if force_replace or self.update_mode == 'replace':
            (existing.filtered(lambda p: p.catastro_erp_batch_key not in current_keys and (p.active or not force_replace))).write({'active': False})
        return 'Política %s: %d productos, %d programas por porcentaje.' % (
            self.campaign_name, len(rows), len(by_rate))

    def _import_rule(self, rows):
        rule = self.rule_id or self.program_id.rule_ids[:1]
        if not rule:
            rule = self.env['loyalty.rule'].create({'program_id': self.program_id.id})
        ids = set(row['product'].id for row in rows)
        if self.update_mode == 'append':
            ids.update(rule.product_ids.ids)
        rule.write({'product_ids': [(6, 0, list(ids))]})
        self._assign_warehouse_scope(rule)
        return 'Regla %s: %s SKU importados.' % (rule.id, len(rows))

    def _import_reward(self, rows):
        reward = self.reward_id or self.program_id.reward_ids[:1]
        if not reward:
            reward = self.env['loyalty.reward'].create({'program_id': self.program_id.id})
        if reward.reward_type != 'discount':
            raise ValidationError('La recompensa seleccionada no es de tipo descuento. No se sustituirán productos gratis ni regalos.')
        percent = rows[0]['discount']
        ids = set(row['product'].id for row in rows)
        if self.update_mode == 'append' and reward.discount_applicability == 'specific' and reward.discount == percent:
            ids.update(reward.discount_product_ids.ids)
        reward.write({'reward_type': 'discount', 'discount_mode': 'percent',
                      'discount_applicability': 'specific', 'discount': percent,
                      'discount_product_ids': [(6, 0, list(ids))]})
        self._assign_warehouse_scope(reward)
        return 'Recompensa %s: %d SKU, descuento %s %%.' % (reward.id, len(rows), percent)

    def _import_pricelist(self, rows):
        pl = self.pricelist_id
        if self.new_pricelist:
            # Restrict the list only after creating its items. Otherwise an
            # importing manager not in allowed_user_ids loses access mid-import.
            pl = self.env['product.pricelist'].create({
                'name': self.pricelist_name.strip(), 'company_id': self.company_id.id,
                'currency_id': self.currency_id.id,
                'catastro_access_restricted': False,
            })
        Item = self.env['product.pricelist.item'].with_company(self.company_id)
        existing = Item.search([('pricelist_id', '=', pl.id)])
        # Avoid competing Odoo rules at exactly the same product/quantity scope.
        # Other manual rules (category/global/dates) are intentionally preserved.
        by_key = defaultdict(list)
        for item in existing.filtered(lambda it: it.applied_on == '0_product_variant'):
            by_key[(item.product_id.id, round(item.min_quantity, 6))].append(item)
        imported_keys = set()
        for row in rows:
            product = row['product']
            key = (product.id, round(row['minimum_qty'], 6))
            imported_keys.add(key)
            found = by_key.get(key, [])
            if len(found) > 1 or any(not item.catastro_excel_managed for item in found):
                raise ValidationError('SKU %s ya tiene una regla manual o duplicada en la lista. '
                                      'No se sobrescribirá.' % row['sku'])
            vals = {
                'pricelist_id': pl.id,
                'applied_on': '0_product_variant',
                'product_id': product.id,
                'product_tmpl_id': product.product_tmpl_id.id,
                'min_quantity': row['minimum_qty'],
                'catastro_excel_managed': True,
                'base': 'list_price',
                'compute_price': 'fixed' if row['fixed'] is not None else 'percentage',
                'fixed_price': row['fixed'] if row['fixed'] is not None else 0,
                'percent_price': row['discount'] if row['discount'] is not None else 0,
            }
            if found:
                found[0].write(vals)
            else:
                Item.create(vals)
        if self.update_mode == 'replace':
            stale = existing.filtered(lambda i: i.catastro_excel_managed and i.applied_on == '0_product_variant'
                                        and (i.product_id.id, round(i.min_quantity, 6)) not in imported_keys)
            stale.unlink()
        pl.write({'catastro_allowed_user_ids': [(6, 0, self.allowed_user_ids.ids)],
                  'catastro_access_restricted': self.restrict_users})
        return 'Lista %s: %d reglas SKU importadas. Acceso restringido: %s.' % (
            pl.name, len(rows), 'Sí' if self.restrict_users else 'No')

    def action_import(self):
        self.ensure_one()
        self._check_manager()
        if self.import_kind == 'policy' and self.company_id not in self.env.companies:
            raise AccessError('Seleccione una empresa activa y autorizada.')
        if self.import_kind == 'policy':
            # Serialize ERP policy imports within the same company, including legacy mode.
            self.env.cr.execute('SELECT pg_advisory_xact_lock(%s, %s)', (179024811, self.company_id.id))
        rows, payload, omitted = self._validated()
        plan = self._group_plan(rows) if self._is_group_policy() else None
        if not self.preview_ok or self.preview_hash != self._preview_signature(payload, plan, rows, omitted):
            raise ValidationError('Valide nuevamente el Excel antes de aplicar cambios.')
        if self._is_group_policy():
            previous, final, _snapshot = plan
            added, changed, removed, unchanged = counts(previous, final)
            products = self.env['product.product'].with_context(active_test=False)
            # Rebuild the complete rate buckets. A changed SKU is removed from its old rate.
            planned = [{'product': products.browse(pid), 'discount': rate} for pid, rate in final.items()]
            self._upsert_policy(planned, force_replace=True)
            summary = ('Política %s: %d nuevos, %d actualizados, %d retirados, %d sin cambios. Total %d.' %
                       (self.policy_group_id.name, added, changed, removed, unchanged, len(final)))
            summary += ' Filas omitidas: %d.' % len(omitted)
            self.env['catastro.erp.policy.import.log'].sudo().create({
                'group_id': self.policy_group_id.id, 'user_id': self.env.uid,
                'filename': self.filename, 'operation': self.group_operation,
                'warehouse_names': ', '.join(self.warehouse_ids.mapped('display_name')),
                'summary': summary + ('\n' + '\n'.join(x[2] for x in omitted) if omitted else ''),
            })
        elif self.import_kind == 'policy':
            summary = self._upsert_policy(rows) + ' Filas omitidas: %d.' % len(omitted)
        elif self.import_kind == 'rule':
            summary = self._import_rule(rows)
        elif self.import_kind == 'reward':
            summary = self._import_reward(rows)
        else:
            summary = self._import_pricelist(rows)
        self.write({'imported_summary': summary, 'preview_ok': False})
        return {'type': 'ir.actions.client', 'tag': 'display_notification',
                'params': {'title': _('Importación completada'), 'message': summary,
                           'type': 'success', 'sticky': True}}
