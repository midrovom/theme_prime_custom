import re

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class ERPPolicyGroup(models.Model):
    _name = 'catastro.erp.policy.group'
    _description = 'Grupo de políticas comerciales ERP'
    _order = 'company_id, name, id'
    _check_company_auto = True

    name = fields.Char(required=True, string='Política comercial')
    code = fields.Char(required=True, copy=False, string='Código ERP estable',
                       help='Use el código exacto de una política existente para vincularla. No se cambia después de crear el grupo.')
    company_id = fields.Many2one('res.company', required=True, default=lambda self: self.env.company)
    warehouse_ids = fields.Many2many('stock.warehouse', 'catastro_erp_policy_group_wh_rel',
                                     'group_id', 'warehouse_id', required=True, check_company=True,
                                     string='Bodegas aplicables')
    history_ids = fields.One2many('catastro.erp.policy.import.log', 'group_id', string='Importaciones')
    _sql_constraints = [('company_code_unique', 'unique(company_id, code)', 'El código ERP ya existe en esta empresa.')]

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if 'code' in vals:
                vals['code'] = (vals['code'] or '').strip()
        return super().create(vals_list)

    @api.constrains('code', 'warehouse_ids', 'company_id')
    def _check_group(self):
        for group in self:
            if not re.fullmatch(r'[A-Za-z0-9_.-]{1,64}', group.code or ''):
                raise ValidationError('El código ERP admite 1-64 letras, números, guiones, punto o _.')
            if not group.warehouse_ids or any(w.company_id != group.company_id for w in group.warehouse_ids):
                raise ValidationError('Seleccione al menos una bodega de la empresa del grupo.')

    def _programs(self):
        self.ensure_one()
        prefix = '%s:%s:' % (self.company_id.id, self.code)
        return self.env['loyalty.program'].with_company(self.company_id).with_context(active_test=False).search([
            ('company_id', '=', self.company_id.id), ('catastro_erp_batch_key', '!=', False)
        ]).filtered(lambda p: p.catastro_erp_batch_key.startswith(prefix))

    def write(self, vals):
        for group in self:
            if ('code' in vals and vals['code'] != group.code) or ('company_id' in vals and vals['company_id'] != group.company_id.id):
                raise ValidationError('El código y la empresa son permanentes. Cree otro grupo si necesita una política independiente.')
        # No cambiar el alcance de promociones existentes silenciosamente.
        before = {g.id: set(g.warehouse_ids.ids) for g in self} if 'warehouse_ids' in vals else {}
        result = super().write(vals)
        for group in self:
            if group.id in before and before[group.id] != set(group.warehouse_ids.ids) and group._programs():
                raise ValidationError('Este grupo ya tiene programas ERP. Cree otro grupo para un alcance distinto; no se cambiarán promociones existentes.')
        return result

    @api.ondelete(at_uninstall=False)
    def _unlink_if_unused(self):
        for group in self:
            if group._programs() or group.history_ids:
                raise ValidationError('No puede eliminar un grupo con programas o historial de importación.')

    def action_duplicate_group(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': _('Duplicar configuración de política'),
                'res_model': self._name, 'view_mode': 'form', 'target': 'current',
                'context': {'default_name': self.name + ' (copia)', 'default_company_id': self.company_id.id,
                            'default_warehouse_ids': [(6, 0, self.warehouse_ids.ids)]}}

    def action_import_excel(self):
        self.ensure_one()
        return {'type': 'ir.actions.act_window', 'name': _('Importar descuentos del grupo'),
                'res_model': 'catastro.erp.excel.import.wizard', 'view_mode': 'form', 'target': 'new',
                'context': {'default_import_kind': 'policy', 'default_policy_flow': 'group',
                            'default_policy_group_id': self.id, 'default_company_id': self.company_id.id,
                            'default_campaign_name': self.name, 'default_campaign_key': self.code,
                            'default_apply_warehouse_scope': True,
                            'default_warehouse_ids': [(6, 0, self.warehouse_ids.ids)]}}


class ERPPolicyImportLog(models.Model):
    _name = 'catastro.erp.policy.import.log'
    _description = 'Historial de importación de políticas ERP'
    _order = 'create_date desc, id desc'

    group_id = fields.Many2one('catastro.erp.policy.group', required=True, ondelete='restrict', index=True)
    company_id = fields.Many2one(related='group_id.company_id', store=True, index=True)
    user_id = fields.Many2one('res.users', required=True, string='Importado por')
    filename = fields.Char(string='Archivo')
    operation = fields.Selection([('replace', 'Reemplazar'), ('update', 'Actualizar SKU'), ('add', 'Añadir nuevos')], required=True)
    warehouse_names = fields.Char(string='Bodegas al importar')
    summary = fields.Text(string='Resultado')
