"""Regression for the R1.11 operator queue, packaging and supervisor split output."""
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
from collections import defaultdict
from xml.etree import ElementTree as ET
from test_local_preparation import method, src, UserError
from test_logic import logic
from test_packaging_r110 import calculate, logic as pack_logic

ROOT=Path(__file__).resolve().parents[1]
SUP='radis_warehouse_dispatch.group_supervisor'

class SimpleDispatchTests(unittest.TestCase):
    def test_generic_unit_packaging_uses_base_quantity_not_relabeling(self):
        w=NS(quantity_mode='packages',pack_pallet_factor=57.6,pack_box_factor=1.44,pack_plate_factor=.36,pack_pallets=3,pack_boxes=4,pack_plates=2,pack_extra=0)
        l=NS(unit='unidad',requires_serial=False,_packaging_factors=lambda:(57.6,1.44,.36))
        self.assertEqual(calculate(w,l,True),179.28)
        self.assertEqual(pack_logic.suggestion('179.4',(57.6,1.44,.36),'unidad'),'3 pallet(s) + 4 caja(s) + 2 placa(s) + 0.12 unidad sueltos')
        self.assertNotIn("line.unit != 'm2'",src('models/packaging.py','OrderLinePackaging','_packaging_factors'))
    def test_wizard_default_visible_for_nonserial_and_factors_not_inferred(self):
        for path,cls in [('wizard/planning.py','PickOperation'),('wizard/task_planning.py','AllocateTask')]:
            s=src(path,cls,'create')
            self.assertIn('packaging.initialize(',s)
        init=(ROOT/'wizard/packaging.py').read_text()
        self.assertIn("vals['quantity_mode']='direct'",init)
        self.assertIn("vals.setdefault('quantity_mode','packages')",init)
        s=src('models/packaging.py','OrderLinePackaging','_packaging_factors')
        self.assertIn('conf.other_unit_confirmed',s)
        self.assertIn("data.get('factor_caja')",s)
        self.assertIn("data.get('factor_pallet')",s)
        for path,rid in [('views/planning.xml','view_pick_operation'),('views/task_planning.xml','view_pick_allocate_wizard')]:
            r=ET.parse(ROOT/path).find(f'.//record[@id="{rid}"]')
            for n in ('pack_pallets','pack_boxes','pack_plates','pack_extra'):
                self.assertIsNotNone(r.find(f'.//field[@name="{n}"]'))
            g=r.find('.//div[@class="radis_min_inputs"]')
            self.assertNotIn("unit != 'm2'",g.get('invisible',''))
    def test_operator_card_one_action_and_supervisor_mutations_protected(self):
        r=ET.parse(ROOT/'views/mobile.xml').find('.//record[@id="view_pick_task_kanban"]')
        self.assertEqual(set(b.get('name') for b in r.findall('.//templates//button')),{'action_visual_pick'})
        for name in ('action_shortage','action_defer'):
            self.assertIn('self._guard(supervisor=True)',src('models/planning.py','PickTask',name))
        s=src('wizard/planning.py','PickOperation','action_apply')
        self.assertIn("'defer', 'shortage'",s)
        x=ET.parse(ROOT/'static/src/xml/visual.xml').find('.//t[@t-name="radis_warehouse_dispatch.VisualPick"]')
        self.assertEqual(set(b.get('t-on-click') for b in x.iter('button') if b.get('t-on-click')),{'openQueue','openOperation','nextTask','finishPartial','()=>this.select(l)'})
    def test_only_active_pending_in_main_queue(self):
        s=src('models/task_planning.py','TaskPlanning','action_my_pending')
        self.assertIn("('remaining', '>', 0)",s)
        self.assertIn("('deferred', '=', False)",s)
    def test_split_output_partial_quantity_preserves_remaining(self):
        def rec(**kw):
            x=NS(**kw);x.sudo=lambda:x;x.write=Mock(side_effect=lambda vals:x.__dict__.update(vals));return x
        line=rec(id=1,line_key='A',product_id=11,unit='unidad',requires_serial=False,pending=200,picked=0,sku='A')
        t=rec(id=2,order_line_id=NS(id=1,line_key='A'),product_id=11,unit='unidad',requires_serial=False,assigned=150,picked=150,consolidated=150,released=0,_event=Mock())
        d=rec(id=3,state='preparing',line_ids=[line],name='D',_lock=Mock(),_refresh=Mock(),_event=Mock(),action_form=Mock(return_value='form'))
        releases=Mock();releases.sudo.return_value=releases
        class Env(dict): uid=7
        o=NS(name='O',state='active',current_dispatch_id=d,task_ids=[t],_guard=Mock(),_lock=Mock(),_assert_output_resolved=Mock(),_ready_reserved=Mock(return_value=0),env=Env({'radis.pick.release':releases}))
        f=method('models/planning.py','PickOrder','action_release',defaultdict=defaultdict,fields=NS(Datetime=NS(now=lambda:'now')),amount=logic.quantity)
        for qty in ({'2':151},{'2':0},{'9':10},{'2':10,'9':1}):
            with self.assertRaises(UserError):f(o,[2],qty)
        t.requires_serial=True
        with self.assertRaises(UserError):f(o,[2],{'2':100})
        t.requires_serial=False
        releases.create.assert_not_called()
        self.assertEqual(f(o,[2],{'2':100.123456}),'form')
        self.assertEqual((t.picked,t.consolidated,t.released),(150,150,100.123456))
        self.assertAlmostEqual(t.consolidated-t.released,49.876544,6)
        releases.create.assert_called_once_with({'task_id':2,'dispatch_id':3,'quantity':100.123456})
        self.assertEqual(line.picked,100.123456)
    def test_split_and_packaging_actions_visible_on_order_header(self):
        root=ET.parse(ROOT/'views/planning.xml').find('.//record[@id="view_pick_order_form"]')
        for name in ('action_choose_allocation','action_choose_release'):
            self.assertIsNotNone(root.find(f'.//header/button[@name="{name}"]'))
        r=ET.parse(ROOT/'views/task_planning.xml').find('.//record[@id="view_pick_release_select"]')
        self.assertIsNotNone(r.find('.//list/field[@name="packaging_out"]'))
        self.assertIsNotNone(r.find('.//list/field[@name="after_summary"]'))
        self.assertIn('task_quantities',src('wizard/task_planning.py','SelectRelease','action_apply'))
