"""Check the physical uniqueness after ORM schema update."""


def migrate(cr, version):
    # Also covers direct upgrades from R1/R1.1, whose earlier post migration
    # makes the legacy control_id field required.
    cr.execute('ALTER TABLE radis_warehouse_assignment ALTER COLUMN control_id DROP NOT NULL')
    cr.execute('''SELECT location_id, product_id FROM radis_warehouse_assignment
        GROUP BY location_id, product_id HAVING count(*) > 1 LIMIT 1''')
    if cr.fetchone():
        raise RuntimeError('RADIS R1.3: quedan asignaciones físicas duplicadas; se cancela la actualización.')
