"""Quantity-first UX, using real conversion and business methods without an Odoo registry."""
import unittest
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
from xml.etree import ElementTree as ET

from test_packaging_r110 import logic, calculate, ns
from test_local_preparation import method, src, UserError

ROOT=Path(__file__).resolve().parents[1]
F=(57.6,1.8,0)
KEYS=('pack_pallets','pack_boxes','pack_plates','pack_extra')

def wizard(q, **kwargs):
    f=kwargs.pop('factors',F)
    values=dict(quantity_mode='packages',quantity=999,unit='m2',requires_serial=False,
                pack_pallet_factor=f[0],pack_box_factor=f[1],pack_plate_factor=f[2])
    values.update(dict(zip(KEYS,map(float,logic.decompose(q,f)))))
    values.update(kwargs)
    return NS(**values)

def preview(w,l):
    w.pack_total=calculate(w,l)
    w.pack_error=False

class Lines(list):
    def filtered(self,key): return Lines(l for l in self if getattr(l,key))
    def mapped(self,key): return NS(ids=[getattr(l,key).id for l in self])

class Minimal(unittest.TestCase):
    def test_capture_example_without_technical_factors(self):
        self.assertEqual(logic.compact_quantity(17.6,F,'m2'),'17.6 m² · 9 cajas + 1.4 m² sueltos')
        self.assertEqual(logic.compact_quantity(57.6,F,'m2'),'57.6 m² · 1 pallet')
        self.assertEqual(logic.compact_quantity(179.28,(57.6,1.44,.36),'m2'),'179.28 m² · 3 pallets + 4 cajas + 2 placas')
        self.assertEqual(logic.compact_quantity(0,F,'m2'),'0 m²')
        self.assertEqual(logic.compact_quantity(5.123456,(0,0,0),'m2'),'5.123456 m²')

    def test_fallback_loose_essential(self):
        self.assertTrue(logic.loose_needed(17.6,F))
        self.assertTrue(logic.loose_needed(50,(0,0,0)))
        self.assertFalse(logic.loose_needed(179.28,(57.6,1.44,.36)))
        self.assertTrue(logic.loose_needed(179.280001,(57.6,1.44,.36)))
        self.assertTrue(logic.loose_needed(179.28,(57.6,1.44,.36),.1))

    def test_allocate_preview_exact_and_overlimit(self):
        f=method('wizard/task_planning.py','AllocateTask','_pack_preview',
                 packaging=NS(preview=preview),compact_quantity=logic.compact_quantity,loose_needed=logic.loose_needed)
        w=wizard(10.8,mode='add',task_id=False,remaining=0,limit=17.6,allocated=0)
        f([w]); self.assertEqual(w.pack_entry_text,'10.8 m² · 6 cajas')
        self.assertEqual(w.pack_after_text,'6.8 m² · 3 cajas + 1.4 m² sueltos')
        w.pack_boxes=10;f([w]);self.assertIn('supera',w.pack_error);self.assertFalse(w.pack_after_text)
        w.pack_boxes=9;w.pack_extra=1.4;f([w]);self.assertEqual(w.pack_after_text,'0 m²')
        w.mode='plan';w.allocated=17.6;w.pack_boxes=2;f([w]);self.assertIn('asignadas',w.pack_error)

    def test_allocate_blocks_stale_quantity_under_lock(self):
        f=method('wizard/task_planning.py','AllocateTask','_apply',
                 SUP='sup',require=lambda *a:None,packaging=NS(calculate=calculate,description=ns['description']),
                 amount=lambda n,*a:n,local_today=lambda:1,pl=NS(choose_first=lambda *a:(1,2)))
        order=NS(state='draft',current_dispatch_id=NS(state='preparing'),_guard=Mock(),_lock=Mock(),
                 _assert_output_resolved=Mock(),_candidates=lambda l:[(1,2)],_load=lambda:{},_make_task=Mock())
        line=NS(order_id=order,unit='m2',requires_serial=False,_packaging_factors=lambda:F,
                check_access=Mock(),_allocation_limit=Mock(return_value=17.6))
        w=wizard(17.6,ensure_one=Mock(),check_access=Mock(),env=None,line_id=line,task_id=False,mode='add',
                 task_date=1,task_priority='0',sector_id=False,user_id=False)
        self.assertIs(f(w),order)
        self.assertEqual(order._make_task.call_args.args[1],17.6)
        order._make_task.reset_mock();line._allocation_limit.return_value=17.599999
        with self.assertRaisesRegex(UserError,'saldo libre'):f(w)
        order._make_task.assert_not_called()
        order._lock.assert_called()

    def test_release_recalculates_and_rejects_concurrent_overage(self):
        f=method('wizard/task_planning.py','SelectRelease','action_apply',
                 SUP='sup',require=lambda *a:None,packaging=NS(calculate=calculate),amount=lambda n,*a:n)
        order=NS(_guard=Mock(),_lock=Mock(),action_release=Mock(return_value='ok'))
        line=NS(unit='m2',requires_serial=False,_packaging_factors=lambda:F)
        task=NS(id=7,order_id=order,order_line_id=line,unit='m2',requires_serial=False,
                consolidated=17.6,released=0,check_access=Mock())
        row=wizard(10.8,include=True,task_id=task)
        w=NS(ensure_one=Mock(),env=None,check_access=Mock(),order_id=order,line_ids=Lines([row]))
        self.assertEqual(f(w),'ok')
        order.action_release.assert_called_once_with(task_ids=[7],task_quantities={'7':10.8})
        order.action_release.reset_mock();task.released=7
        with self.assertRaisesRegex(UserError,'supera'):f(w)
        order.action_release.assert_not_called()
        task.released=0;line._packaging_factors=lambda:(57.6,2,0)
        with self.assertRaisesRegex(UserError,'Cambió'):f(w)
        order.action_release.assert_not_called()

    def test_inputs_hide_technical_fields_and_missing_conversions(self):
        for file,rid in [('views/planning.xml','view_pick_operation'),('views/task_planning.xml','view_pick_allocate_wizard'),('views/task_planning.xml','view_pick_release_select')]:
            r=ET.parse(ROOT/file).find(f'.//record[@id="{rid}"]')
            g=r.find('.//div[@class="radis_min_inputs"]')
            self.assertIsNotNone(g)
            for count,factor in [('pack_pallets','pack_pallet_factor'),('pack_boxes','pack_box_factor'),('pack_plates','pack_plate_factor')]:
                self.assertEqual(r.find(f'.//field[@name="{factor}"]').get('invisible'),'1')
                self.assertEqual(next(d for d in g if d.find(f'field[@name="{count}"]') is not None).get('invisible'),factor+' <= 0')
            self.assertTrue(all('show_loose' in d.get('invisible','') for d in g if d.find('field[@name="pack_extra"]') is not None))
        self.assertNotIn('pack_factors_text',(ROOT/'views/planning.xml').read_text())

    def test_plan_limit_validates_latest_snapshot(self):
        f=method('wizard/task_planning.py','AllocateTask','_limit')
        latest={'linea_id':'a','sku':'abc','unidad':'m2','requiere_serie':False,'cantidad_pendiente':8.2}
        o=NS(_cached_detail=lambda:{'productos':[latest]},_guard=Mock())
        l=NS(order_id=o,line_key='a',sku='abc',unit='m2',requires_serial=False,pending=17.6)
        w=NS(mode='plan',line_id=l,task_id=False)
        f([w]);self.assertEqual(w.limit,8.2)
        latest['sku']='different'
        with self.assertRaises(UserError):f([w])

if __name__=='__main__':unittest.main()
