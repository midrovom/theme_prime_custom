"""Collection quantity prefill and tablet UI regressions; no Odoo server needed."""
import ast
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
import unittest
from xml.etree import ElementTree as ET
from test_local_preparation import node, method, src
from test_packaging_r110 import logic, calculate

ROOT=Path(__file__).resolve().parents[1]

class PickUX(unittest.TestCase):
    def test_real_capture_factors(self):
        parts=logic.target_parts(50,(112,2,0),'unidad ERP')
        self.assertEqual([p['value'] for p in parts],['0','25','—','0'])
        self.assertFalse(parts[2]['available'])
        self.assertEqual(logic.decompose(50,(112,2,0)),(0,25,0,Decimal('0')))
        self.assertIn('Placas: sin factor',logic.target_summary(50,(112,2,0)))
    def test_six_decimal_remainder_without_overshoot(self):
        for qty,factors in [('179.403456',(57.6,1.44,.36)),('0.123456',(112,2,0)),('5.123456',(0,0,0)),('0',(112,2,0))]:
            self.assertEqual(logic.conversion(*logic.decompose(qty,factors),factors),Decimal(qty))
    def create_wizard(self, task, values):
        # Execute the actual create method, including super(), on a fake ORM base.
        n=node('wizard/planning.py','PickOperation','create'); n.decorator_list=[]
        class Base:
            def create(self, vals): return vals
        c=ast.ClassDef(name='FakeOperation',bases=[ast.Name(id='Base',ctx=ast.Load())],keywords=[],body=[n],decorator_list=[])
        globs={'Base':Base,'decompose':logic.decompose,'packaging':NS(factor_values=lambda l:{'pack_pallet_factor':112,'pack_box_factor':2,'pack_plate_factor':0})}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[c],type_ignores=[])),'fake','exec'),globs)
        w=globs['FakeOperation']();task.exists=lambda:task;task.sudo=lambda:task
        w.env={'radis.pick.task':NS(browse=lambda ids:task)}
        return w.create([values])[0]
    def task(self, remaining=50, serial=False):
        return NS(remaining=remaining,picked=20,consolidated=5,requires_serial=serial,check_access=Mock(),control_id=NS(_dispatch_check=Mock()),order_line_id=NS())
    def test_pick_prefill_remaining_only(self):
        task=self.task(50)
        vals=self.create_wizard(task,{'task_id':1,'mode':'pick'})
        self.assertEqual([vals[k] for k in ('pack_pallets','pack_boxes','pack_plates','pack_extra')],[0,25,0,0])
        vals=self.create_wizard(self.task(3.123456),{'task_id':1,'mode':'pick'})
        self.assertEqual(vals['pack_boxes'],1)
        self.assertEqual(vals['pack_extra'],1.123456)
    def test_serial_not_prefilled_and_supervisor_operations_preload_only_applicable_limit(self):
        vals=self.create_wizard(self.task(serial=True),{'task_id':1,'mode':'pick'})
        self.assertNotIn('pack_boxes',vals)
        for mode in ('consolidate',):
            vals=self.create_wizard(self.task(),{'task_id':1,'mode':mode})
            self.assertEqual(vals['pack_boxes'],7)
            self.assertEqual(vals['pack_extra'],1)
        self.assertNotIn('pack_boxes', self.create_wizard(self.task(),{'task_id':1,'mode':'correct'}))
    def test_preview_remaining_live_and_no_overage(self):
        def preview(w,l):
            w.pack_error=False;w.pack_total=calculate(w,l)
        w=NS(mode='pick',requires_serial=False,unit='unidad',remaining=50,picked=0,consolidated=0,task_id=NS(assigned=50),quantity_mode='packages',pack_pallet_factor=112,pack_box_factor=2,pack_plate_factor=0,pack_pallets=0,pack_boxes=25,pack_plates=0,pack_extra=0)
        f=method('wizard/planning.py','PickOperation','_pack_preview',packaging=NS(preview=preview),compact_quantity=logic.compact_quantity,loose_needed=logic.loose_needed)
        f([w]);self.assertEqual(w.pack_after,0);self.assertFalse(w.pack_error)
        w.pack_boxes=20;f([w]);self.assertEqual(w.pack_after,10)
        w.pack_boxes=26;f([w]);self.assertEqual(w.pack_after,-2);self.assertIn('supera',w.pack_error)
    def test_current_task_limit_stays_authoritative(self):
        s=src('wizard/planning.py','PickOperation','action_apply')
        self.assertLess(s.index('t._guard('),s.index('packaging.calculate('))
        self.assertIn('0 < n <= t.remaining',s)
        self.assertIn('o._check_cached(line, n)',s)
    def test_task_form_and_queue_show_packaging(self):
        t=ET.parse(ROOT/'views/planning.xml').find('.//record[@id="view_pick_task_form"]')
        for name in ('assigned_packaging','remaining_packaging'):
            self.assertIsNotNone(t.find(f'.//field[@name="{name}"]'))
        q=ET.parse(ROOT/'views/mobile.xml').find('.//record[@id="view_pick_task_kanban"]')
        self.assertIsNotNone(q.find('.//field[@name="remaining_summary"]'))
    def test_register_and_map_have_compact_target(self):
        w=ET.parse(ROOT/'views/planning.xml').find('.//record[@id="view_pick_operation"]')
        for name in ('pack_target','pack_entry_text','pack_after_text','pack_after','pack_total','pack_error'):
            self.assertIsNotNone(w.find(f'.//field[@name="{name}"]'))
        x=ET.parse(ROOT/'static/src/xml/visual.xml').find('.//t[@t-name="radis_warehouse_dispatch.VisualPick"]')
        self.assertIsNotNone(x.find('.//div[@class="radis_pick_layout"]'))
        self.assertIsNotNone(x.find('.//div[@t-foreach="d.packaging_parts"]'))
        self.assertIsNotNone(x.find('.//button[@t-on-click="openOperation"]'))
        self.assertIn('position: sticky; bottom: 0',(ROOT/'static/src/scss/visual.scss').read_text())
