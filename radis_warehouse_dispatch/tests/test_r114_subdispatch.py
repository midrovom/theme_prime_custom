"""Local regression cases for operator closure and cumulative subdispatches.
These exercise extracted production methods using fake records, plus SQL predicate in SQLite.
They are not Odoo ORM or PostgreSQL concurrency tests.
"""
import unittest
import sqlite3
from collections import defaultdict
from types import SimpleNamespace as NS
from unittest.mock import Mock
from test_local_preparation import method, src, UserError
from test_logic import logic

class Records(list):
    def mapped(self, k): return [getattr(r,k) for r in self]
    def filtered(self, f): return Records(r for r in self if f(r))

class Record(NS):
    def sudo(self): return self
    def __getitem__(self,k): return getattr(self,k)
    def write(self,v): self.__dict__.update(v); return True

class SubdispatchTests(unittest.TestCase):
    def test_close_partial_keeps_picked_and_creates_deferred_balance(self):
        for picked, assigned in [(70,100),(0,100),(1.123456,4.123456)]:
            n=round(assigned-picked,6)
            new=Record(id=25,_event=Mock())
            order=Record(_make_task=Mock(return_value=new))
            line=Record(id=10)
            task=Record(remaining=n,unit='unidad',requires_serial=False,picked=picked,assigned=assigned,consolidated=0,released=0,consolidated_at=False,order_id=order,order_line_id=line,
                sector_id=NS(id=1),user_id=NS(id=5),excluded_sector_ids=NS(ids=[]),task_date='2026-12-15',task_priority='1',_guard=Mock(),_check_not_deferred=Mock(),_event=Mock())
            f=method('models/planning.py','PickTask','action_finish_partial',amount=logic.quantity,fields=NS(Datetime=NS(now=lambda:'now')))
            self.assertTrue(f(task));task._guard.assert_called_once_with()
            self.assertEqual(task.assigned,picked);self.assertEqual(task.picked,picked)
            self.assertEqual(task.completed_at,'now');self.assertEqual(task.continuation_task_id,25)
            self.assertTrue(new.deferred);self.assertEqual(order._make_task.call_args.args[1],n)
            self.assertEqual(round(task.assigned+n,6),assigned)
            task.remaining=0
            with self.assertRaises(UserError): f(task)
            self.assertEqual(order._make_task.call_count,1)
    def test_close_no_permission_no_write(self):
        t=Record(_guard=Mock(side_effect=UserError('denegado')),_check_not_deferred=Mock(),write=Mock())
        f=method('models/planning.py','PickTask','action_finish_partial')
        with self.assertRaises(UserError):f(t)
        t.write.assert_not_called()
    def make_output(self,id,order):
        l=Record(id=id,line_key='A',product_id=11,unit='unidad',requires_serial=False,pending=100,picked=0,sku='A')
        d=Record(id=id,state='preparing',line_ids=Records([l]),name='D%s'%id,_lock=Mock(),_refresh=Mock(),_event=Mock(),action_form=Mock(return_value='form'),pick_order_id=order,
            invoice_number='01',invoice_key='key',customer_id_number='x',customer_code='c',destination='dest',destination_code='d')
        return d
    def test_multiple_ready_outputs_accumulate_and_never_double_reserve(self):
        class Env(dict):uid=7
        line=Record(id=1,line_key='A')
        task=Record(id=9,order_line_id=line,product_id=11,unit='unidad',requires_serial=False,assigned=100,picked=100,consolidated=100,released=0,_event=Mock())
        ledger=[];outputs=[]
        o=Record(id=10,state='active',name='O',task_ids=[task],control_id=NS(id=2),document_id='01',_guard=Mock(),_lock=Mock(),_assert_output_resolved=Mock())
        def start(*a,**kw):
            self.assertIs(kw['pick_order'],o)
            d=self.make_output(len(outputs)+1,o);outputs.append(d);return d
        first=self.make_output(1,o);outputs.append(first);o.current_dispatch_id=first
        def write(v):
            if 'current_dispatch_id' in v:o.current_dispatch_id=next(d for d in outputs if d.id==v['current_dispatch_id'])
        o.write=write
        release=Mock();release.sudo.return_value=release
        release.create.side_effect=lambda v:ledger.append(v)
        o.env=Env({'radis.pick.release':release,'radis.dispatch':NS(_start=start)})
        o._ready_reserved=lambda l:sum(r['quantity'] for r in ledger if next(d for d in outputs if d.id==r['dispatch_id']).state=='ready')
        f=method('models/planning.py','PickOrder','action_release',defaultdict=defaultdict,amount=logic.quantity,fields=NS(Datetime=NS(now=lambda:'now')))
        for q,expected in [(60,60),(30,90),(10,100)]:
            self.assertEqual(f(o,[9],{'9':q}),'form');self.assertEqual(task.released,expected)
        self.assertEqual([d.state for d in outputs],['ready']*3)
        self.assertEqual([d.line_ids[0].picked for d in outputs],[60,30,10])
        self.assertEqual(sum(r['quantity'] for r in ledger),100)
        with self.assertRaises(UserError):f(o,[9],{'9':1})
        self.assertEqual(len(ledger),3)
    def test_cached_pick_counts_all_ready_outputs(self):
        line=NS(line_key='A',sku='A',unit='unidad',requires_serial=False,task_ids=[NS(picked=85,released=80)])
        o=NS(_cached_detail=lambda:{'productos':[{'linea_id':'A','sku':'A','unidad':'unidad','requiere_serie':False,'cantidad_pendiente':100}]},_assert_output_resolved=Mock(),_ready_reserved=Mock(return_value=80))
        f=method('models/planning.py','PickOrder','_check_cached')
        f(o,line,15)
        with self.assertRaises(UserError):f(o,line,15.000001)
    def test_release_rejects_erp_reduction_before_new_reservation(self):
        line=Record(id=1,line_key='A');t=Record(id=9,order_line_id=line,product_id=11,unit='unidad',requires_serial=False,consolidated=100,released=60)
        o=Record(id=10,state='active',task_ids=[t],control_id=NS(id=2),document_id='01',_guard=Mock(),_lock=Mock(),_assert_output_resolved=Mock(),_ready_reserved=Mock(return_value=60))
        d=self.make_output(1,o);d.line_ids[0].pending=80;o.current_dispatch_id=d
        release=Mock();release.sudo.return_value=release;o.env={'radis.pick.release':release}
        f=method('models/planning.py','PickOrder','action_release',defaultdict=defaultdict,amount=logic.quantity)
        with self.assertRaisesRegex(UserError,'saldo ERP'):f(o,[9],{'9':30})
        release.create.assert_not_called();self.assertEqual(t.released,60)
    def test_restore_older_ready_only_releases_its_quantity(self):
        class Rows(Records):
            def __sub__(self, other):
                return Rows(x for x in self if x.id!=other.id)
            def filtered(self,f):
                result=Rows(r for r in self if f(r))
                return result[0] if len(result)==1 else result
        class Single(Record):
            def __len__(self):return 1
        serials=Mock();serials.sudo.return_value=serials;serials.filtered.return_value=[]
        # No serials in this example. Support the same empty recordset interface.
        class Empty(Records):
            def sudo(self):return self
            def write(self,v):return True
            def filtered(self,f):return self
        empty=Empty()
        first=Single(id=1,state='ready',name='D1',reservation=False,access_key=False,batch_id=False,line_ids=NS(serial_ids=empty),_guard=Mock(),_lock=Mock())
        second=Single(id=2,state='ready',name='D2')
        task=Record(released=90,serial_ids=empty,_event=Mock())
        release=Record(task_id=task,quantity=60,restored=False,id=5)
        model=Mock();model.sudo.return_value=model;model.search.return_value=[release]
        o=Record(state='active',current_dispatch_id=second,dispatch_ids=Rows([first,second]),_guard=Mock(),_lock=Mock(),_output_blockers=lambda:Rows([]),env={'radis.pick.release':model})
        f=method('models/planning.py','PickOrder','action_restore')
        self.assertTrue(f(o,1));self.assertEqual(task.released,30)
        self.assertEqual(first.state,'cancelled');self.assertEqual(second.state,'ready');self.assertIs(o.current_dispatch_id,second)
        self.assertTrue(release.restored)
        task._event.assert_called_once_with('restored',60,reason='D1')
    def test_index_predicate_allows_ready_siblings_but_not_two_erp_jobs(self):
        db=sqlite3.connect(':memory:');self.addCleanup(db.close);db.execute('CREATE TABLE radis_dispatch (company_id int,control_id int,document_id text,state text,pick_order_id int)')
        f=method('models/dispatch.py','Dispatch','init');f(NS(env=NS(cr=db)))
        db.execute("insert into radis_dispatch values (1,2,'01','ready',10)")
        db.execute("insert into radis_dispatch values (1,2,'01','ready',10)")
        db.execute("insert into radis_dispatch values (1,2,'01','queued',10)")
        with self.assertRaises(sqlite3.IntegrityError):db.execute("insert into radis_dispatch values (1,2,'01','reserved',10)")
        db.execute("update radis_dispatch set state='confirmed' where state='queued'")
        db.execute("insert into radis_dispatch values (1,2,'01','reserved',10)")
    def test_queue_one_per_document_and_block_uncertain(self):
        o=Record(_assert_output_resolved=Mock(),dispatch_ids=Records([]))
        d=Record(company_id=NS(id=1),control_id=NS(id=2),document_id='01',pick_order_id=o)
        f=method('wizard/workflow.py','TransportWorkflow','_check_subdispatch_queue')
        f(None,[d]);o._assert_output_resolved.assert_called_once()
        with self.assertRaises(UserError):f(None,[d,d])
        o._assert_output_resolved.side_effect=UserError('incierto')
        with self.assertRaises(UserError):f(None,[d])
    def test_release_and_restore_use_ledger_and_close_checks_document(self):
        restore=src('models/planning.py','PickOrder','action_restore')
        self.assertIn("('dispatch_id', '=', d.id)",restore)
        self.assertIn("t.released - r.quantity",restore)
        close=src('models/planning.py','PickOrder','action_close')
        self.assertIn('_check_snapshot_after_exit',close);self.assertIn('if pending:',close)
        sync=src('models/pending.py','PendingConfig','_sync_pending')
        self.assertLess(sync.index('snapshot_started ='),sync.index('pending_http.fetch_pending'))
        self.assertIn("'pending_last_sync': snapshot_started",sync)
    def test_erp_live_preflight_retained(self):
        s=src('models/batch.py','DispatchProcessing','_process_step')
        self.assertIn('_refresh(complete=True, verify_serials=True, live=True)',s)
        self.assertIn("_request('despachos/confirmar', self.payload)",s)
