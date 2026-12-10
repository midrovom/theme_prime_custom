import re
from collections import Counter
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError, AccessError, UserError
from odoo.osv import expression
from .area_metrics import summarize_areas

LEVELS = ['warehouse', 'block', 'sector', 'location']
GROUP = 'radis_smart_warehouse.'

class WarehouseNode(models.Model):
    _name = 'radis.warehouse.node'
    _description = 'Espacio físico RADIS'
    _order = 'sequence, code, id'
    _check_company_auto = True
    _parent_store = True

    name = fields.Char('Nombre', required=True)
    code = fields.Char('Código', required=True, index=True)
    level = fields.Selection([('warehouse','Galpón / espacio físico'),('block','Bloque'),('sector','Sector'),('location','Ubicación')], required=True, default='warehouse', string='Nivel')
    company_id = fields.Many2one('res.company', required=True, default=lambda s:s.env.company, index=True)
    parent_id = fields.Many2one('radis.warehouse.node', string='Espacio superior', ondelete='restrict', check_company=True, index=True)
    parent_path = fields.Char(index=True)
    child_ids = fields.One2many('radis.warehouse.node','parent_id')
    full_code = fields.Char('Ruta', compute='_compute_full_code', store=True, recursive=True, index=True)
    physical_root_id = fields.Many2one('radis.warehouse.node', string='Galpón', compute='_compute_physical_root', store=True, recursive=True, index=True)
    control_ids = fields.One2many('radis.warehouse.control', 'physical_root_id', string='Bodegas de control')
    sequence = fields.Integer(default=10)
    grid_x = fields.Integer('Columna', default=1)
    grid_y = fields.Integer('Fila', default=1)
    grid_w = fields.Integer('Ancho', default=1)
    grid_h = fields.Integer('Alto', default=1)
    note = fields.Text('Referencia física')
    _sql_constraints = [('path_unique','unique(company_id, full_code)','Ya existe un espacio con esa ruta en esta empresa.')]

    @api.depends('code','parent_id.full_code')
    def _compute_full_code(self):
        for rec in self:
            rec.full_code = (rec.parent_id.full_code + '/' if rec.parent_id else '') + (rec.code or '')

    @api.depends('parent_id', 'parent_id.physical_root_id')
    def _compute_physical_root(self):
        for rec in self:
            rec.physical_root_id = rec.parent_id.physical_root_id if rec.parent_id else rec

    @api.constrains('level','parent_id','company_id','code','grid_x','grid_y','grid_w','grid_h')
    def _validate_structure(self):
        for rec in self:
            if not re.fullmatch(r'[A-Z0-9_-]{1,24}', rec.code or ''):
                raise ValidationError(_('Código: use 1 a 24 caracteres A-Z, 0-9, guion o guion bajo.'))
            idx = LEVELS.index(rec.level)
            if (idx == 0 and rec.parent_id) or (idx > 0 and (not rec.parent_id or rec.parent_id.level != LEVELS[idx-1] or rec.parent_id.company_id != rec.company_id)):
                raise ValidationError(_('Respete la jerarquía Galpón / Bloque / Sector / Ubicación y la misma empresa.'))
            if not all(1 <= v <= 100 for v in (rec.grid_x,rec.grid_y)) or not all(1 <= v <= 12 for v in (rec.grid_w,rec.grid_h)):
                raise ValidationError(_('Coordenadas 1–100; ancho y alto 1–12.'))
            if rec.level == 'location':
                siblings = self.search([('parent_id','=',rec.parent_id.id),('id','!=',rec.id)])
                if any(rec.grid_x < n.grid_x+n.grid_w and n.grid_x < rec.grid_x+rec.grid_w and rec.grid_y < n.grid_y+n.grid_h and n.grid_y < rec.grid_y+rec.grid_h for n in siblings):
                    raise ValidationError(_('La ubicación se superpone con otra del mismo sector.'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if 'code' in vals:
                vals['code'] = (vals['code'] or '').strip().upper()
        return super().create(vals_list)

    def write(self, vals):
        if {'parent_id','company_id','level','code'} & vals.keys():
            for rec in self:
                if any(vals[k] != (rec[k].id if k in ('parent_id','company_id') else rec[k]) for k in {'parent_id','company_id','level','code'} & vals.keys()):
                    raise UserError(_('La identidad del espacio es permanente. Cree una nueva ubicación y traslade sus asignaciones.'))
        return super().write(vals)

    @api.model
    def _scope(self):
        self.check_access('read')
        return [('company_id','=',self.env.company.id)]

    @api.model
    def _control(self, control_id=False):
        C = self.env['radis.warehouse.control']
        C.check_access('read')
        if not control_id:
            return C.browse()
        control = C.search([('id','=',int(control_id)),('company_id','=',self.env.company.id)], limit=1)
        if not control:
            raise AccessError(_('Bodega de control no disponible en la empresa activa.'))
        return control

    @api.model
    def _assignment_scope(self, control_id=False):
        control = self._control(control_id)
        return self._scope() + ([('location_id.physical_root_id','=',control.physical_root_id.id)] if control else [])

    @api.model
    def dashboard(self, control_id=False):
        nodes = self.search_read(self._scope(), ['name','code','full_code','level','parent_id','grid_x','grid_y','grid_w','grid_h','note','physical_root_id'])
        A = self.env['radis.warehouse.assignment']
        groups = A._read_group(self._assignment_scope(control_id), ['location_id'], ['__count', 'product_id:recordset'])
        controls = self.env['radis.warehouse.control'].search_read(self._scope(), ['name','code','physical_root_id'])
        counts = {loc.id: n for loc,n,products in groups}
        control = self._control(control_id)
        metrics, totals = summarize_areas(nodes, ((loc.id, n, products.ids) for loc,n,products in groups),
                                         control.physical_root_id.id if control else None)
        return {'nodes':nodes, 'controls':controls, 'counts':counts, 'areaMetrics':metrics,
                'scopeTotals':totals, 'company':self.env.company.name,
                'manager':self.env.user.has_group(GROUP+'group_manager'),
                'operator':self.env.user.has_group(GROUP+'group_operator')}

    @api.model
    def catalog(self, query='', offset=0, pending=False, product_ids=None, control_id=False):
        scope = self._assignment_scope(control_id)
        P = self.env['product.product']
        domain = [('company_id','in',[False,self.env.company.id]),('type','!=','service')]
        query = str(query or '').strip()[:150]
        if query:
            domain = expression.AND([domain, expression.OR([[('name','ilike',query)],[('default_code','ilike',query)],[('barcode','ilike',query)],[('categ_id.complete_name','ilike',query)],[('display_name','ilike',query)]])])
        if pending:
            assigned = self.env['radis.warehouse.assignment']._read_group(scope,['product_id'],['__count'])
            domain.append(('id','not in',[p.id for p,n in assigned]))
        if product_ids is not None:
            domain.append(('id','in',product_ids[:100]))
        rows = P.search_read(domain,['display_name','default_code','categ_id','barcode'], offset=max(0,int(offset)),limit=25,order='name,id')
        groups = self.env['radis.warehouse.assignment']._read_group(scope+[('product_id','in',[p['id'] for p in rows])],['product_id'],['__count'])
        counts = {p.id:n for p,n in groups}
        for p in rows:
            p['count'] = counts.get(p['id'],0)
        return {'products':rows[:24], 'more':len(rows)>24}

    @api.model
    def _shared_control_labels(self):
        labels = {}
        for control in self.env['radis.warehouse.control'].search(self._scope()):
            labels.setdefault(control.physical_root_id.id, []).append(control.code)
        return {root: ', '.join(codes) for root, codes in labels.items()}

    @api.model
    def product_locations(self, product_id, control_id=False):
        scope = self._assignment_scope(control_id)
        p = self.env['product.product'].browse(int(product_id)).exists()
        p.check_access('read')
        if not p or (p.company_id and p.company_id != self.env.company):
            return []
        assignments = self.env['radis.warehouse.assignment'].search(scope+[('product_id','=',p.id)])
        shared = self._shared_control_labels()
        rows = []
        for a in assignments:
            loc = a.location_id
            sector = loc.parent_id
            block = sector.parent_id
            root = loc.physical_root_id
            rows.append({'id': loc.id, 'assignment_id': a.id, 'code': loc.full_code,
                         'name': loc.name, 'note': loc.note,
                         'warehouse_id': root.id, 'warehouse_name': root.name,
                         'block_id': block.id, 'block_name': block.name,
                         'sector_id': sector.id, 'sector_name': sector.name,
                         'shared_controls': shared.get(root.id, '')})
        return sorted(rows, key=lambda row: (row['code'], row['id']))

    @api.model
    def location_products(self, location_id, offset=0, control_id=False):
        loc = self._location(location_id)
        records = self.env['radis.warehouse.assignment'].search(self._assignment_scope(control_id)+[('location_id','=',loc.id)],offset=max(0,int(offset)),limit=51,order='id')
        shared = self._shared_control_labels().get(loc.physical_root_id.id, '')
        return {'rows':[{'id':a.id,'product_id':a.product_id.id,'name':a.product_id.display_name,'sku':a.product_id.default_code,'shared_controls':shared} for a in records[:50]],'more':len(records)>50}

    @api.model
    def area_products(self, area_id, offset=0, control_id=False):
        """One row per SKU in a physical subtree, independently of control aliases."""
        area = self.browse(int(area_id)).exists()
        area.check_access('read')
        if not area or area.company_id != self.env.company:
            raise UserError(_('Seleccione un espacio de la empresa activa.'))
        domain = self._assignment_scope(control_id) + [('location_id', 'child_of', area.id)]
        A = self.env['radis.warehouse.assignment']
        offset = max(0, int(offset))
        totals = A._read_group(domain, [], ['product_id:count_distinct', '__count', 'location_id:count_distinct'])
        distinct, assignments, registered = totals[0] if totals else (0, 0, 0)
        shared = self._shared_control_labels().get(area.physical_root_id.id, '')
        if area.level == 'location':
            data = self.location_products(area.id, offset, control_id)
            for row in data['rows']:
                row.update(location_count=1, paths=[area.full_code], first_location_id=area.id)
        else:
            groups = A._read_group(domain, ['product_id'], ['__count', 'location_id:recordset'],
                                   offset=offset, limit=51, order='product_id')
            rows = []
            for product, count, locations in groups[:50]:
                paths = locations.sorted('full_code')
                rows.append({'id':product.id, 'product_id':product.id, 'name':product.display_name,
                             'sku':product.default_code, 'location_count':count,
                             'paths':paths[:3].mapped('full_code'), 'first_location_id':paths[0].id,
                             'shared_controls':shared})
            data = {'rows':rows, 'more':len(groups)>50}
        data.update(distinct=distinct or 0, assignments=assignments or 0, registered=registered or 0)
        return data

    @api.model
    def reorder_layout(self, source_id, target_id, after=False):
        """Change visual ordering only, never a node's parent or its identity."""
        if not self.env.user.has_group(GROUP+'group_manager'):
            raise AccessError(_('Solo el administrador puede modificar el plano.'))
        source, target = self.browse(int(source_id)).exists(), self.browse(int(target_id)).exists()
        (source | target).check_access('write')
        if (not source or not target or source.company_id != self.env.company or
                target.company_id != self.env.company or source.level == 'location' or
                source.level != target.level or source.parent_id != target.parent_id):
            raise UserError(_('Solo se pueden ordenar espacios del mismo nivel y padre.'))
        if source == target:
            return True
        siblings = self.search(self._scope() + [('parent_id','=',source.parent_id.id or False),
                                                ('level','=',source.level)])
        ordered = [n for n in siblings if n != source]
        index = ordered.index(target) + int(bool(after))
        ordered.insert(index, source)
        for i, node in enumerate(ordered, 1):
            if node.sequence != i * 10:
                node.write({'sequence':i * 10})
        return True

    @api.model
    def move_layout(self, location_id, sector_id, x, y):
        """Move a physical position within its original sector; ORM rejects overlaps."""
        if not self.env.user.has_group(GROUP+'group_manager'):
            raise AccessError(_('Solo el administrador puede modificar el plano.'))
        loc = self._location(location_id)
        loc.check_access('write')
        if loc.parent_id.id != int(sector_id):
            raise UserError(_('Mueva la ubicación dentro de su propio sector.'))
        loc.write({'grid_x':int(x), 'grid_y':int(y)})
        return True

    @api.model
    def _location(self, location_id):
        loc = self.browse(int(location_id)).exists()
        loc.check_access('read')
        if not loc or loc.level != 'location' or loc.company_id != self.env.company:
            raise UserError(_('Seleccione una ubicación de la empresa activa.'))
        return loc

    @api.model
    def assign(self, location_id, product_ids, source_id=False, control_id=False):
        loc = self._location(location_id)
        if not self.env.user.has_group(GROUP+'group_operator'):
            raise AccessError(_('No tiene permiso para organizar productos.'))
        control = self._control(control_id)
        if control and loc.physical_root_id != control.physical_root_id:
            raise UserError(_('La ubicación no pertenece al galpón de la bodega de control.'))
        scope = self._scope() + [('location_id.physical_root_id','=',loc.physical_root_id.id)]
        ids = list(dict.fromkeys(int(i) for i in product_ids))
        if not ids or len(ids)>100:
            raise UserError(_('Seleccione entre 1 y 100 productos.'))
        source = self._location(source_id) if source_id else self.browse()
        if source and source.physical_root_id != loc.physical_root_id:
            raise UserError(_('El origen y destino deben pertenecer al mismo galpón físico.'))
        if source == loc:
            raise UserError(_('El origen y destino deben ser diferentes.'))
        A = self.env['radis.warehouse.assignment']
        source_records = A.search(scope+[('location_id','=',source.id),('product_id','in',ids)]) if source else A.browse()
        if source and set(source_records.product_id.ids) != set(ids):
            raise UserError(_('Todos los productos seleccionados deben estar registrados en la ubicación de origen.'))
        existing = A.search(scope+[('location_id','=',loc.id),('product_id','in',ids)])
        missing = set(ids)-set(existing.product_id.ids)
        if missing:
            A.create([{'location_id':loc.id,'product_id':i,'control_id':control.id or False} for i in sorted(missing)])
        if source:
            source_records.with_context(radis_origin_control_id=control.id or False).unlink()
        return len(missing)

    @api.model
    def remove_assignment(self, assignment_id, control_id=False):
        if not self.env.user.has_group(GROUP+'group_operator'):
            raise AccessError(_('No tiene permiso para retirar productos.'))
        control = self._control(control_id)
        rec = self.env['radis.warehouse.assignment'].search(self._assignment_scope(control.id or False)+[('id','=',int(assignment_id))])
        if not rec:
            raise UserError(_('La asignación no existe en el espacio físico seleccionado o en la empresa activa.'))
        rec.with_context(radis_origin_control_id=control.id or False).unlink()
        return True

    @api.model
    def bulk_locations(self, sector_id, prefix, rows, cols):
        sector = self.browse(int(sector_id)).exists()
        sector.check_access('write')
        if not sector or sector.level != 'sector' or sector.company_id != self.env.company:
            raise UserError(_('Seleccione un sector de la empresa activa.'))
        rows,cols = int(rows),int(cols)
        prefix = str(prefix).strip().upper()
        if not (1<=rows<=20 and 1<=cols<=20 and rows*cols<=200 and re.fullmatch(r'[A-Z0-9_-]{1,16}',prefix)):
            raise UserError(_('Use un prefijo válido y hasta 200 posiciones (máximo 20 filas/columnas).'))
        if sector.child_ids:
            raise UserError(_('La generación masiva requiere un sector vacío.'))
        self.create([{'name':f'{prefix}{r*cols+c+1:03d}','code':f'{prefix}{r*cols+c+1:03d}','level':'location','parent_id':sector.id,'company_id':sector.company_id.id,'grid_x':c+1,'grid_y':r+1} for r in range(rows) for c in range(cols)])
        return rows*cols

class WarehouseControl(models.Model):
    _name = 'radis.warehouse.control'
    _description = 'Bodega administrativa de control'
    _order = 'code, id'
    _check_company_auto = True

    name = fields.Char('Nombre', required=True)
    code = fields.Char('Código', required=True, index=True)
    company_id = fields.Many2one('res.company', required=True, default=lambda s:s.env.company, index=True)
    physical_root_id = fields.Many2one('radis.warehouse.node', string='Galpón compartido', required=True, ondelete='restrict', check_company=True, index=True, domain=[('level','=','warehouse')])
    note = fields.Text('Observaciones')
    _sql_constraints = [('control_code_unique','unique(company_id, code)','El código de bodega de control ya existe en la empresa.')]

    @api.depends('name','code')
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = f'[{rec.code}] {rec.name}'

    @api.constrains('code','physical_root_id','company_id')
    def _check_physical_root(self):
        for rec in self:
            if not re.fullmatch(r'[A-Z0-9_-]{1,24}', rec.code or ''):
                raise ValidationError(_('Código de control inválido.'))
            if rec.physical_root_id.level != 'warehouse' or rec.physical_root_id.company_id != rec.company_id:
                raise ValidationError(_('Seleccione un galpón de la misma empresa.'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            vals['code'] = (vals.get('code') or '').strip().upper()
        return super().create(vals_list)

    def write(self, vals):
        for rec in self:
            for key in ('physical_root_id','company_id','code'):
                if key in vals and vals[key] != (rec[key].id if key != 'code' else rec[key]):
                    raise UserError(_('La identidad de la bodega de control es permanente. Cree otra si necesita una distribución distinta.'))
        return super().write(vals)

class WarehouseAssignment(models.Model):
    _name = 'radis.warehouse.assignment'
    _description = 'Asignación física de producto'
    _order = 'id desc'
    _check_company_auto = True
    # Provenance only. Never used as the identity or scope of a physical assignment.
    control_id = fields.Many2one('radis.warehouse.control', ondelete='set null', index=True, check_company=True, string='Bodega de registro inicial')
    location_id = fields.Many2one('radis.warehouse.node', required=True, ondelete='restrict', index=True, check_company=True, string='Ubicación')
    product_id = fields.Many2one('product.product', required=True, ondelete='restrict', index=True, check_company=True, string='Producto')
    company_id = fields.Many2one('res.company', related='location_id.company_id', store=True, index=True)
    location_code = fields.Char(related='location_id.full_code', store=True, string='Ruta')
    physical_root_id = fields.Many2one(related='location_id.physical_root_id', store=True, index=True, string='Galpón compartido')
    shared_control_ids = fields.Many2many('radis.warehouse.control', compute='_compute_shared_controls', string='Bodegas asociadas')

    @api.depends('physical_root_id.control_ids')
    def _compute_shared_controls(self):
        for a in self:
            a.shared_control_ids = a.physical_root_id.control_ids
    _sql_constraints = [('unique_physical_assignment','unique(location_id,product_id)','El producto ya está registrado en esta ubicación física compartida.')]

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            loc = self.env['radis.warehouse.node']._location(vals.get('location_id'))
            control = self.env['radis.warehouse.node']._control(vals.get('control_id'))
            if control and loc.physical_root_id != control.physical_root_id:
                raise ValidationError(_('La ubicación no pertenece al galpón de la bodega de control.'))
            p = self.env['product.product'].browse(vals.get('product_id')).exists()
            p.check_access('read')
            if not p or not p.active or p.type == 'service' or (p.company_id and p.company_id != loc.company_id):
                raise ValidationError(_('Producto inválido o de otra empresa.'))
        records = super().create(vals_list)
        records._log('assign')
        return records

    def write(self, vals):
        raise UserError(_('Para cambiar una asignación, retire la anterior y cree la nueva.'))

    def unlink(self):
        self.check_access('unlink')
        if any(a.company_id != self.env.company for a in self):
            raise AccessError(_('Cambie a la empresa de la asignación antes de retirarla.'))
        origin = self.env['radis.warehouse.node']._control(self.env.context.get('radis_origin_control_id'))
        if origin and any(a.location_id.physical_root_id != origin.physical_root_id for a in self):
            raise ValidationError(_('La bodega de operación no pertenece al galpón de la asignación.'))
        self._log('remove', origin)
        return super().unlink()

    def _log(self, action, origin=None):
        if not self:
            return
        vals = []
        for a in self:
            control = a.control_id if action == 'assign' else origin
            vals.append({'company_id':a.company_id.id,'product_label':a.product_id.display_name,'location_code':a.location_id.full_code,'control_id':control.id if control else False,'control_label':control.display_name if control else _('Sin bodega de operación'),'event':action,'user_id':self.env.uid})
        self.env['radis.warehouse.history'].sudo().create(vals)

class WarehouseHistory(models.Model):
    _name = 'radis.warehouse.history'
    _description = 'Auditoría de ubicación física'
    _order = 'create_date desc, id desc'
    company_id = fields.Many2one('res.company', required=True, index=True)
    control_id = fields.Many2one('radis.warehouse.control', string='Bodega de operación', ondelete='set null', index=True)
    control_label = fields.Char('Bodega de operación')
    product_label = fields.Char('Producto', required=True)
    location_code = fields.Char('Ubicación', required=True)
    event = fields.Selection([('assign','Asignado'),('remove','Retirado')],required=True,string='Evento')
    user_id = fields.Many2one('res.users',string='Usuario',ondelete='set null')
