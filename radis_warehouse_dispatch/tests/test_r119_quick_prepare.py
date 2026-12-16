"""Regression tests for the one-step warehouse supervisor flow.
Isolated production method execution, not an Odoo registry test.
"""
import unittest
from decimal import Decimal
from datetime import date
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
from contextlib import nullcontext
from xml.etree import ElementTree as ET
from test_local_preparation import method, src, UserError
from test_packaging_r110 import logic as pack
from test_logic import logic
from test_r114_subdispatch import Record, Records

ROOT=Path(__file__).resolve().parents[1]
# Extract the actual small pure helpers without importing Odoo modules.
source=(ROOT/'models/quick_prepare_logic.py').read_text()
namespace={'Decimal':Decimal,'number':pack.number}
exec(source[source.index('def preparation_balance'):],namespace)
balance=namespace['preparation_balance']
split=namespace['split_reactivation']
TODAY=date(2026,12,16)
F=(57.6,1.8,0.)

class Rows(Records):
    def filtered(self,f):
        if isinstance(f,str): return Rows(r for r in self if getattr(r,f))
        return Rows(r for r in self if f(r))
    def sorted(self,key): return Rows(sorted(self,key=(lambda r:getattr(r,key)) if isinstance(key,str) else key))
    def sudo(self): return self
    def write(self,vals):
        for r in self:r.write(vals)
        return True
    def exists(self): return self
    def mapped(self,k): return [getattr(r,k) for r in self]

class QuickPrepareTests(unittest.TestCase):
    def test_first_selection_full_and_partial(self):
        self.assertEqual(balance(100), (0,100))
        self.assertEqual(balance(100,[40]), (40,60))
        self.assertEqual(balance(100,[40,60]), (100,0))
        self.assertEqual(balance(60,[40,60],[40]), (60,0))

    def test_deferred_is_reusable_but_prepared_and_ready_are_not(self):
        # 100 booked, 40 already picked/reserved, 60 deferred.
        self.assertEqual(balance(100,[40,60],[],[60]),(40,60))
        self.assertEqual(balance(60,[40,60],[40],[60]),(0,60))
        self.assertEqual(split(20,[(1,60)]),([(1,20)],0))
        self.assertEqual(split(80,[(1,60)]),([(1,60)],20))
        # external ERP reduction limits even deferred reactivation
        self.assertEqual(balance(70,[100],[],[60]),(40,30))

    def test_exact_decimals_and_no_negative_capacity(self):
        self.assertEqual(balance(17.6,[16.2]),(16.2,1.4))
        self.assertEqual(balance(17.6,[20]),(20,0))
        self.assertEqual(split(0.000006,[(1,0.000003)]),([(1,0.000003)],0.000003))
        with self.assertRaises(ValueError):balance(10,[2],[3])
        with self.assertRaises(ValueError):balance(10,[2],[],[3])

    def fixture(self,state='draft',free=100,deferred=0):
        l=Record(id=1,line_key='A',planned=100 if deferred else 0,task_ids=Rows())
        unused=Record(id=2,line_key='B',planned=100,task_ids=Rows())
        if deferred:
            old=Record(id=9,assigned=deferred,picked=0,remaining=deferred,deferred=True,user_id=NS(id=7),
                 excluded_sector_ids=NS(ids=[]),completed_at=False,_event=Mock())
            l.task_ids.append(old)
        o=Record(state=state,staging=False,planned_departure=False,line_ids=Rows([l,unused]),
            task_ids=Rows(),_lock=Mock(),_load=lambda:{},_candidates=lambda line:[(2,7)],
            _make_task=Mock(return_value=Record(id=22)),action_publish=Mock())
        task=Record(id=10,assigned=40,user_id=NS(id=7))
        def publish():
            o.state='active'
            o.task_ids=Rows([task])
        o.action_publish.side_effect=publish
        rows={'A':dict(sku='SKU',unidad='m2',requiere_serie=False,factors=F,free=free),
              'B':dict(sku='OTHER',unidad='m2',requiere_serie=False,factors=F,free=0)}
        control=Record(dispatch_staging='C-1')
        doc=Record(_quick_guard=Mock(),company_id=NS(id=1),control_id=control,document_id='001',
              _quick_order=Mock(return_value=o),_quick_snapshot=Mock(return_value=(o,rows)),env={})
        fn=method('models/quick_prepare.py','QuickPendingDocument','_quick_send',
            local_today=lambda:TODAY,company_lock=Mock(),amount=logic.quantity,split_reactivation=split,
            pl=NS(choose_first=lambda c,load,excluded=():c[0] if c else None),fields=NS(Datetime=NS(now=lambda:'now')))
        return fn,doc,o,l,unused

    def requested(self,n):
        return {'A':{'quantity':n,'identity':('SKU','m2',False),'factors':F}}

    def test_partial_publishes_only_selected_quantities_and_date(self):
        fn,d,o,l,b=self.fixture()
        self.assertEqual(fn(d,TODAY,'1',self.requested(40)),(1,0))
        self.assertEqual((l.planned,b.planned),(40,0))
        self.assertEqual((o.scheduled_start,o.staging),(TODAY,'C-1'))
        o.action_publish.assert_called_once_with()
        self.assertEqual(o.task_ids[0].task_date,TODAY)
        self.assertEqual(o.task_ids[0].task_priority,'1')

    def test_active_adds_new_balance_without_changing_existing_dates(self):
        fn,d,o,l,b=self.fixture('active',60)
        l.planned=40
        current=Record(id=8,user_id=NS(id=7),task_date=date(2026,12,17),assigned=40,picked=0,remaining=40,deferred=False)
        l.task_ids.append(current)
        self.assertEqual(fn(d,TODAY,'0',self.requested(20)),(1,0))
        self.assertEqual(l.planned,60)
        self.assertEqual(current.task_date,date(2026,12,17))
        o.action_publish.assert_not_called()
        self.assertEqual(o._make_task.call_args.kwargs['schedule']['task_date'],TODAY)
        self.assertEqual(o._make_task.call_args.args[1],20)

    def test_reactivation_does_not_grow_plan(self):
        fn,d,o,l,b=self.fixture('active',60,60)
        old=l.task_ids[0]
        self.assertEqual(fn(d,TODAY,'2',self.requested(20)),(1,0))
        self.assertEqual((l.planned,old.assigned),(100,40))
        self.assertTrue(old.deferred)
        self.assertEqual(o._make_task.call_args.args[1],20)
        old._event.assert_called_once()

    def test_overage_and_changed_factor_no_tasks(self):
        fn,d,o,l,b=self.fixture('active',60)
        with self.assertRaisesRegex(UserError,'supera'):fn(d,TODAY,'0',self.requested(60.000001))
        req=self.requested(20);req['A']['factors']=(1.,2.,3.)
        with self.assertRaisesRegex(UserError,'equivalencia'):fn(d,TODAY,'0',req)
        o._make_task.assert_not_called()
        self.assertEqual(l.planned,0)

    def test_unpublished_draft_is_replaced_not_duplicated(self):
        fn,d,o,l,b=self.fixture()
        old=Record(id=8,assigned=100,picked=0,consolidated=0,released=0,serial_ids=[],_event=Mock())
        o.task_ids.append(old)
        self.assertEqual(fn(d,TODAY,'0',self.requested(40)),(1,0))
        self.assertEqual(old.assigned,0)
        old._event.assert_called_once()
        self.assertEqual(l.planned,40)

    def test_unassigned_can_be_scheduled_without_increasing_plan(self):
        fn,d,o,l,b=self.fixture('active',60,60)
        old=l.task_ids[0]
        old.deferred=False
        old.user_id=False
        self.assertEqual(fn(d,TODAY,'0',self.requested(20)),(1,0))
        self.assertEqual((l.planned,old.assigned),(100,40))

    def test_existing_exception_is_not_recreated_without_responsible(self):
        fn,d,o,l,b=self.fixture('active',60,60)
        o._candidates=lambda line:[]
        old=l.task_ids[0]
        self.assertEqual(fn(d,TODAY,'0',self.requested(20)),(0,1))
        self.assertEqual((l.planned,old.assigned),(100,60))
        o._make_task.assert_not_called()

    def test_full_resubmission_skips_without_draft_or_task(self):
        fn,d,o,l,b=self.fixture('active',0)
        self.assertEqual(fn(d,TODAY,'0'),(0,0))
        o._make_task.assert_not_called()
        o.action_publish.assert_not_called()

    def test_bulk_uses_date_for_each_doc_and_keeps_errors_visible(self):
        good=Record(id=1,control_id=NS(id=1),document_date=TODAY,document_number='01',_quick_guard=Mock(),_quick_send=Mock(return_value=(2,0)))
        bad=Record(id=2,control_id=NS(id=1),document_date=TODAY,document_number='02',_quick_guard=Mock(),_quick_send=Mock(side_effect=UserError('Sincronice ERP')))
        skip=Record(id=3,control_id=NS(id=1),document_date=TODAY,document_number='03',_quick_guard=Mock(),_quick_send=Mock(return_value=(0,0)))
        w=Record(ensure_one=Mock(),check_access=Mock(),invalidate_recordset=Mock(),done=False,document_count=3,
                 document_ids=Rows([good,bad,skip]),mode='bulk',task_date=TODAY,task_priority='1',
                 env=NS(company=NS(id=1),cr=NS(savepoint=nullcontext)))
        fn=method('wizard/quick_prepare.py','QuickPrepare','action_send',require=Mock(),SUP='supervisor',
                  company_lock=Mock(),local_today=lambda:TODAY,open_wizard=lambda w:'result')
        self.assertEqual(fn(w),'result')
        good._quick_send.assert_called_once_with(TODAY,'1')
        self.assertIn('02: Sincronice ERP',w.result)
        self.assertIn('03',w.result)
        self.assertTrue(w.done)
        self.assertEqual(fn(w),{'type':'ir.actions.act_window_close'})
        good._quick_send.assert_called_once()

    def test_no_creation_when_opening_partial_and_no_erp_post(self):
        s=src('wizard/quick_prepare.py','QuickPrepare','_open_for_documents')
        self.assertNotIn('_from_document',s)
        self.assertNotIn('action_publish',s)
        s=src('models/quick_prepare.py','QuickPendingDocument','_quick_send')
        self.assertIn('order.action_publish()',s)
        self.assertNotIn('._request(',s)
        self.assertNotIn('live=True',s)

    def test_one_dialog_and_list_selection(self):
        r=ET.parse(ROOT/'views/pending.xml')
        l=r.find('.//record[@id="view_pending_document_list"]')
        self.assertIsNotNone(l.find('.//header/button[@name="action_plan_selected"]'))
        w=ET.parse(ROOT/'views/quick_prepare.xml')
        self.assertIsNotNone(w.find('.//field[@name="task_date"]'))
        self.assertIsNotNone(w.find('.//field[@name="line_ids"]/list[@editable="bottom"]'))
        for n in ('pack_pallets','pack_boxes','pack_plates','pack_extra','entry_summary','after_summary'):
            self.assertIsNotNone(w.find(f'.//field[@name="{n}"]'))
        self.assertEqual(len(w.findall('.//button[@name="action_send"]')),1)
