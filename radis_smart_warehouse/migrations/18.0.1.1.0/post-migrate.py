from odoo import api, SUPERUSER_ID


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    Node = env['radis.warehouse.node'].sudo()
    Control = env['radis.warehouse.control'].sudo()
    for root in Node.search([('level', '=', 'warehouse')]):
        control = Control.search([('company_id', '=', root.company_id.id), ('code', '=', root.code)], limit=1)
        if not control:
            control = Control.with_company(root.company_id).create({
                'name': root.name, 'code': root.code, 'company_id': root.company_id.id,
                'physical_root_id': root.id,
            })
        elif control.physical_root_id != root:
            raise RuntimeError('Conflicto de códigos al migrar bodega RADIS: %s' % root.code)
        env.flush_all()
        cr.execute('''UPDATE radis_warehouse_assignment a SET control_id = %s
            FROM radis_warehouse_node n
            WHERE a.location_id = n.id AND n.company_id = %s
              AND split_part(n.full_code, '/', 1) = %s AND a.control_id IS NULL''',
            (control.id, root.company_id.id, root.code))
        cr.execute('''UPDATE radis_warehouse_history SET control_id = %s, control_label = %s
            WHERE company_id = %s AND split_part(location_code, '/', 1) = %s AND control_id IS NULL''',
            (control.id, control.display_name, root.company_id.id, root.code))
    cr.execute("UPDATE radis_warehouse_history SET control_label = 'Registro anterior a R1.2 (sin bodega identificada)' WHERE control_label IS NULL")
    cr.execute('SELECT count(*) FROM radis_warehouse_assignment WHERE control_id IS NULL')
    if cr.fetchone()[0]:
        raise RuntimeError('Existen asignaciones RADIS antiguas sin galpón identificable; se cancela la actualización.')
    cr.execute('ALTER TABLE radis_warehouse_assignment ALTER COLUMN control_id SET NOT NULL')
    env.invalidate_all()
