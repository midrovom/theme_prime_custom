"""Dispatch desk: disjoint quantities and static wiring (no running Odoo needed)."""
import importlib.util
import sys
import types
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET
ROOT=Path(__file__).resolve().parents[1]
pkg=types.ModuleType('radis_desk_test_models');pkg.__path__=[str(ROOT/'models')]
sys.modules[pkg.__name__]=pkg
logic=importlib.import_module(pkg.__name__+'.desk_logic')

class DeskBalances(unittest.TestCase):
    def test_partial_balance(self):
        self.assertEqual(logic.partition(90,70,40,25,10),(30,15,15,30))
        self.assertEqual(sum(logic.partition(90,70,40,25,10)),90)
        # Consolidate another 30 then create a new 45 m² output. ERP stays pending.
        self.assertEqual(logic.partition(90,70,70,70,10),(0,0,60,30))
        # Confirm it: only the genuinely remaining 30 are pending after sync.
        self.assertEqual(logic.partition(30,70,70,70,70),(0,0,0,30))

    def test_zero_and_unknown(self):
        self.assertEqual(logic.partition(0,90,90,90,90),(0,0,0,0))
        self.assertEqual(logic.partition(None,70,40,25,10),(30,15,15,None))

    def test_invalid_balance(self):
        for args in [(10,11,0,0,0),(100,2,3,0,0),(100,5,3,4,0),(100,5,3,2,3),(float('nan'),1,0,0,0)]:
            with self.subTest(args=args),self.assertRaises(ValueError):
                logic.partition(*args)

    def test_precision_and_mixed_units(self):
        self.assertEqual(logic.partition(1.4,1.2,0.91,0.3,0.1),(0.29,0.61,0.2,0.3))
        self.assertEqual(logic.unit_summary([('m2',1.8),('m2',0.36),('unidad',3)]),'2.16 m² · 3 unidades')
        self.assertEqual(logic.unit_summary([('m2',0.000001)]),'0.000001 m²')

    def test_wizard_preserves_existing_business_validations(self):
        src=(ROOT/'wizard/desk.py').read_text()
        for token in ('require(self.env,SUP)','company_lock(self.env,company)','t._guard(supervisor=True)',
                      'o._assert_output_resolved()', 'self.env.cr.savepoint()', 'o.action_release(task_ids=',
                      "'quantity_mode':'direct'", 'self.verified','t.requires_serial','row.picked_snapshot',
                      'n!=cap'):
            self.assertIn(token,src)
        self.assertNotIn('action_confirm(',src)
        self.assertNotIn('.post(',src)
        menu=ET.parse(ROOT/'views/desk.xml')
        self.assertIsNotNone(menu.find(".//menuitem[@id='menu_pick_desk'][@groups='group_supervisor']"))
        self.assertEqual(len(menu.findall(".//record[@id='view_pick_desk_list']//header/button")),4)
        self.assertIn('views/desk.xml',(ROOT/'__manifest__.py').read_text())

if __name__=='__main__': unittest.main()
