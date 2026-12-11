"""Preserve R1.0 history; make legacy references optional for R1.1 batches."""
def migrate(cr, version):
    if not version:
        return
    cr.execute("ALTER TABLE radis_dispatch_batch ALTER COLUMN carrier_id DROP NOT NULL, ALTER COLUMN driver_id DROP NOT NULL, ALTER COLUMN vehicle_id DROP NOT NULL")
    cr.execute("ALTER TABLE radis_dispatch_config ALTER COLUMN base_url DROP NOT NULL, ALTER COLUMN token DROP NOT NULL, ALTER COLUMN timeout DROP NOT NULL")
