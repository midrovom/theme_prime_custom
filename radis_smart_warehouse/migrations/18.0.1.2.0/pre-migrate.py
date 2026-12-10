"""Consolidate legacy R1.2 rows before the new physical unique constraint."""
import logging

_logger = logging.getLogger(__name__)


def migrate(cr, version):
    # Keep the oldest surviving ID per physical product/location. All audit
    # events in radis_warehouse_history are independent and remain untouched.
    cr.execute('''DELETE FROM radis_warehouse_assignment AS a
        USING radis_warehouse_assignment AS b
        WHERE a.location_id = b.location_id AND a.product_id = b.product_id
          AND a.id > b.id''')
    _logger.info('RADIS R1.3: consolidated %s redundant physical assignments', cr.rowcount)
    cr.execute('''ALTER TABLE radis_warehouse_assignment
        DROP CONSTRAINT IF EXISTS radis_warehouse_assignment_unique_control_assignment''')
    # The field stays as optional provenance, never the assignment key.
    cr.execute('''SELECT 1 FROM information_schema.columns
        WHERE table_schema = current_schema()
          AND table_name = 'radis_warehouse_assignment' AND column_name = 'control_id' ''')
    if cr.fetchone():
        cr.execute('ALTER TABLE radis_warehouse_assignment ALTER COLUMN control_id DROP NOT NULL')
