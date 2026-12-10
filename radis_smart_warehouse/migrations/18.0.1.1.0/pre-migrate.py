def migrate(cr, version):
    # Remove the old product/location uniqueness; the new constraint includes control_id.
    cr.execute('ALTER TABLE radis_warehouse_assignment DROP CONSTRAINT IF EXISTS radis_warehouse_assignment_unique_assignment')
