"""R1.10 conversion and integration guards; no Odoo runtime required."""
import importlib.util
from pathlib import Path
from decimal import Decimal
from types import SimpleNamespace as NS
from unittest.mock import Mock
import unittest
from test_local_preparation import method, src, UserError

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('packaging_logic',ROOT/'models/packaging_logic.py')
logic=importlib.util.module_from_spec(spec);spec.loader.exec_module(logic)
# Load the shared wizard function without importing Odoo itself.
import ast
source=ast.parse((ROOT/'wizard/packaging.py').read_text())
funcs=[n for n in source.body if isinstance(n,ast.FunctionDef)]
ns={'UserError':UserError,'_':lambda s:s, **{n:getattr(logic,n) for n in ('conversion','initial_packaging','PACKAGE_FIELDS','FACTOR_FIELDS','number')}}
exec(compile(ast.Module(body=funcs,type_ignores=[]),'packaging.py','exec'),ns)
calculate=ns['calculate']


class Packaging(unittest.TestCase):
    def test_combined(self):
        self.assertEqual(logic.conversion(3,4,2,0,('57.6','1.44','0.36')),Decimal('179.28'))
    def test_combined_with_loose_area(self):
        self.assertEqual(logic.conversion(3,4,2,'0.123456',('57.6','1.44','0.36')),Decimal('179.403456'))
    def test_missing_factor_only_blocks_used_package(self):
        self.assertEqual(logic.conversion(0,4,0,0,(0,'1.44',0)),Decimal('5.76'))
        for counts in [(1,0,0),(0,1,0),(0,0,1)]:
            with self.assertRaises(ValueError):logic.conversion(*counts,0,(0,0,0))
    def test_fractional_packages_rejected(self):
        for counts in [('1.5',0,0),(0,'0.1',0),(0,0,'2.000001')]:
            with self.assertRaises(ValueError):logic.conversion(*counts,0,(10,2,1))
    def test_negative_nonfinite_overprecision(self):
        for value in (-1,'NaN','Infinity','0.0000001',True):
            with self.assertRaises(ValueError):logic.conversion(0,0,0,value,(10,2,1))
    def test_suggestion_no_rounding_up(self):
        self.assertEqual(logic.suggestion('179.403456',('57.6','1.44','0.36')),'3 pallet(s) + 4 caja(s) + 2 placa(s) + 0.123456 m² sueltos')
        self.assertEqual(logic.suggestion('0.123456',(0,0,0)),'')
        self.assertEqual(logic.suggestion('0.123456',(10,2,1)),'0.123456 m² sueltos')
    def test_overflow_rejected(self):
        with self.assertRaises(ValueError):logic.conversion(2147483647,0,0,0,(2,1,1))
    def test_server_total_ignores_tampered_preview_and_direct(self):
        w=NS(quantity_mode='packages',quantity=999,pack_total=999,pack_pallets=3,pack_boxes=4,pack_plates=2,pack_extra=0,pack_pallet_factor=57.6,pack_box_factor=1.44,pack_plate_factor=.36)
        l=NS(unit='m2',requires_serial=False,_packaging_factors=Mock(return_value=(57.6,1.44,.36)))
        self.assertEqual(calculate(w,l,True),179.28)
        w.quantity_mode='direct';self.assertEqual(calculate(w,l,True),999)
    def test_stale_factor_and_incompatible_unit(self):
        w=NS(quantity_mode='packages',pack_pallet_factor=10,pack_box_factor=2,pack_plate_factor=1)
        l=NS(unit='m2',requires_serial=False,_packaging_factors=Mock(return_value=(12,2,1)))
        with self.assertRaisesRegex(UserError,'Cambió'):calculate(w,l,True)
        l.unit='m2';l.requires_serial=True
        with self.assertRaises(UserError):calculate(w,l,True)
        l.unit='unidad';l.requires_serial=False;l._packaging_factors.return_value=(10,2,1)
        w.pack_pallets=3;w.pack_boxes=4;w.pack_plates=2;w.pack_extra=0
        self.assertEqual(calculate(w,l,True),40)
    def test_scope_and_latest_row(self):
        s=src('models/packaging.py','OrderLinePackaging','_packaging_factors')
        for expected in ('order.company_id.id','order.control_id.id','order.document_id','line.line_key','line.sku','factor_caja','factor_pallet','factor_placa'):
            self.assertIn(expected,s)
    def test_existing_balance_checks_still_applied(self):
        s=src('wizard/planning.py','PickOperation','action_apply')
        self.assertIn('packaging.calculate(self, line, verify=True)',s)
        self.assertLess(s.index('t._guard('),s.index('packaging.calculate('))
        self.assertIn('o._check_cached(line, n)',s)
        self.assertIn('0 < n <= t.remaining',s)
        a=src('wizard/task_planning.py','AllocateTask','_apply')
        self.assertLess(a.index('o._lock()'),a.index('packaging.calculate('))
        self.assertIn("line.write({'planned': n})",a)
        self.assertIn('n > line._allocation_limit()',a)
    def test_pick_combination_commits_only_base_and_rejects_excess(self):
        line=NS(unit='m2',requires_serial=False,_packaging_factors=lambda:(57.6,1.44,.36));line.sudo=lambda:line
        order=NS(current_dispatch_id=NS(),_check_cached=Mock());order.sudo=lambda:order
        task=NS(order_id=order,order_line_id=line,requires_serial=False,unit='m2',remaining=200,assigned=200,picked=0,started_at=False,location_ids=[8],_guard=Mock(),_check_not_deferred=Mock(),_event=Mock(),write=Mock());task.sudo=lambda:task
        w=NS(ensure_one=Mock(),check_access=Mock(),task_id=task,mode='pick',location_id=8,quantity_mode='packages',quantity=0,pack_pallets=3,pack_boxes=4,pack_plates=2,pack_extra=0,pack_pallet_factor=57.6,pack_box_factor=1.44,pack_plate_factor=.36)
        f=method('wizard/planning.py','PickOperation','action_apply',SUP='supervisor',packaging=NS(calculate=calculate,description=ns['description']),amount=lambda n,*args:n,fields=NS(Datetime=NS(now=lambda:'now')))
        self.assertEqual(f(w),{'type':'ir.actions.act_window_close'})
        order._check_cached.assert_called_once_with(line,179.28)
        self.assertEqual(task.write.call_args.args[0]['picked'],179.28)
        self.assertIn('Pallets: 3',task._event.call_args.kwargs['reason'])
        task.remaining=179.27;task.write.reset_mock()
        with self.assertRaisesRegex(UserError,'Cantidad superior'):f(w)
        task.write.assert_not_called()
    def test_plan_combination_uses_existing_guarded_line_write(self):
        order=NS(state='draft',current_dispatch_id=NS(state='preparing'),_guard=Mock(),_lock=Mock(),_assert_output_resolved=Mock())
        line=NS(order_id=order,unit='m2',requires_serial=False,_packaging_factors=lambda:(57.6,1.44,.36),check_access=Mock(),write=Mock())
        w=NS(ensure_one=Mock(),check_access=Mock(),env=None,line_id=line,task_id=False,mode='plan',quantity_mode='packages',pack_pallets=3,pack_boxes=4,pack_plates=2,pack_extra=0,pack_pallet_factor=57.6,pack_box_factor=1.44,pack_plate_factor=.36)
        f=method('wizard/task_planning.py','AllocateTask','_apply',SUP='supervisor',require=lambda *a:None,packaging=NS(calculate=calculate),amount=lambda n,*a:n)
        self.assertIs(f(w),order);line.write.assert_called_once_with({'planned':179.28})
        order.state='active';line.write.reset_mock()
        with self.assertRaises(UserError):f(w)
        line.write.assert_not_called()
    def test_forms_include_input_and_total(self):
        import xml.etree.ElementTree as ET
        for path,rec in [('views/planning.xml','view_pick_operation'),('views/task_planning.xml','view_pick_allocate_wizard')]:
            r=ET.parse(ROOT/path).find(f'.//record[@id="{rec}"]')
            for k in ['quantity_mode','quantity','pack_pallets','pack_boxes','pack_plates','pack_extra','pack_total']:
                self.assertIsNotNone(r.find(f'.//field[@name="{k}"]'))

if __name__=='__main__':unittest.main()
