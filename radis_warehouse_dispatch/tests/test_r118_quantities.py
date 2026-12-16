"""R1.18 shared quantity presentation; independent of an Odoo registry."""
import unittest
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree as ET
from types import SimpleNamespace as NS
from unittest.mock import Mock
from test_packaging_r110 import logic
from test_local_preparation import method

ROOT = Path(__file__).resolve().parents[1]
F = (80, 3.6, 1)

class Quantities(unittest.TestCase):
    def test_exact_example(self):
        self.assertEqual(logic.compact_quantity(100,F,'m2'),
                         '100 m² = 1 pallet + 5 cajas + 2 placas')
        self.assertEqual(logic.quantity_display(100,F,'m2'),
                         {'total':'100 m²','distribution':'1 pallet + 5 cajas + 2 placas'})

    def test_remaining_and_prepared_exact(self):
        for q in ('100','99.999999','80','17.6','0.000001','0'):
            with self.subTest(q=q):
                parts=logic.decompose(q,F)
                self.assertEqual(logic.conversion(*parts,F),Decimal(q))
        self.assertEqual(logic.compact_quantity(20,F,'m2'),'20 m² = 5 cajas + 2 placas')

    def test_loose_and_incomplete_factors(self):
        self.assertEqual(logic.compact_quantity(17.6,(57.6,1.8,0),'unidad'),
                         '17.6 unidades = 9 cajas + 1.4 unidades sueltas')
        self.assertEqual(logic.compact_quantity(1.4,(57.6,1.8,0),'m2'),
                         '1.4 m² = 1.4 m² sueltos')

    def test_entered_mix_not_regrouped(self):
        self.assertEqual(logic.compact_quantity(57.6,(57.6,1.8,0),'m2',counts=(0,32,0,0)),
                         '57.6 m² = 32 cajas')
        self.assertEqual(logic.compact_quantity(57.6,(57.6,1.8,0),'m2'),
                         '57.6 m² = 1 pallet')
        self.assertNotIn('=',logic.compact_quantity(57.6,(57.6,1.8,0),'m2',counts=(0,31,0,0)))

    def test_zero_and_no_factors(self):
        self.assertEqual(logic.compact_quantity(0,F,'m2'),'0 m²')
        self.assertEqual(logic.compact_quantity(2,(0,0,0),'unidad'),'2 unidades')

    def test_history_snapshot_is_display_only_and_never_for_serial(self):
        fn=method('models/packaging.py','OrderLinePackaging','_display_packaging_factors',factor=logic.factor)
        l=NS(ensure_one=Mock(),requires_serial=False,_packaging_factors=Mock(return_value=None),packaging_snapshot=[80,3.6,1])
        l.sudo=lambda:l
        self.assertEqual(fn(l),F)
        l._packaging_factors.return_value=(90,4,1)
        self.assertEqual(fn(l),(90,4,1))
        l._packaging_factors.return_value=(0,0,0)
        self.assertEqual(fn(l),(0,0,0))
        l.requires_serial=True
        self.assertEqual(fn(l),(0,0,0))

    def test_operational_views_use_shared_widget(self):
        cases = [
            ('views/planning.xml','view_pick_order_form',('planned_summary','prepared_summary','erp_pending_summary','confirmed_summary','pending_collection_packaging')),
            ('views/planning.xml','view_pick_task_form',('assigned_summary','picked_summary','remaining_summary','consolidated_summary','released_summary')),
            ('views/mobile.xml','view_pick_task_kanban',('assigned_summary','picked_summary','remaining_summary')),
            ('views/planning.xml','view_pick_operation',('total_summary','prepared_summary','pack_target','pack_entry_text','pack_after_text')),
            ('views/pending.xml','view_pending_document_form',('sold_summary','sent_summary','pending_summary')),
            ('views/dispatch.xml','view_dispatch_form',('outgoing_summary','sold_summary','sent_summary','pending_summary')),
            ('views/task_planning.xml','view_pick_allocate_wizard',('total_summary','packaging_available','pack_entry_text','pack_after_text')),
            ('views/task_planning.xml','view_pick_release_select',('total_summary','packaging_out','after_summary')),
        ]
        for path,view,fields in cases:
            record=ET.parse(ROOT/path).find(f'.//record[@id="{view}"]')
            for name in fields:
                with self.subTest(view=view,field=name):
                    self.assertIsNotNone(record.find(f'.//field[@name="{name}"][@widget="radis_quantity_summary"]'))
        t=ET.parse(ROOT/'static/src/xml/quantity_summary.xml')
        self.assertIsNotNone(t.find('.//strong[@class="radis_qty_total"]'))
        self.assertIn('Equivale a:',(ROOT/'static/src/xml/quantity_summary.xml').read_text())
