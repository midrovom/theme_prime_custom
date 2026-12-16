"""Execute the production compute responsible for the reported RPC and audit its callers."""
import ast
import symtable
import unittest
from collections import defaultdict
from datetime import datetime
from types import SimpleNamespace as NS
from unittest.mock import Mock
from pathlib import Path
from test_local_preparation import method, UserError
from test_r119_quick_prepare import Rows, Record, balance, F, pack, logic

ROOT = Path(__file__).resolve().parents[1]
FILE = 'models/quick_prepare.py'
CLS = 'QuickPendingDocument'
NOW = datetime(2026,12,16,21,12)
BASE = dict(linea_id='A', sku='SKU', unidad='m2', requiere_serie=False,
            cantidad_facturada=100, cantidad_despachada=0, cantidad_pendiente=100,
            descripcion='Cerámica')


class DocumentRows(Rows):
    @property
    def company_id(self):
        return NS(ids=list({d.company_id.id for d in self}))

    @property
    def control_id(self):
        return NS(ids=list({d.control_id.id for d in self}))


def model(rows):
    return Record(search=Mock(return_value=rows))


class PendingOverviewTests(unittest.TestCase):
    def setUp(self):
        self.fn = method(FILE, CLS, '_quick_overview', defaultdict=defaultdict,
                         preparation_balance=balance)
        self.doc = Record(company_id=NS(id=1), control_id=NS(id=2),
                          document_id='A', line_count=1,
                          line_ids=Rows([Record(source_data=BASE.copy())]))
        self.task = Record(assigned=40, remaining=40, user_id=NS(id=7), deferred=False)
        self.line = Record(id=10, line_key='A', sku='SKU', unit='m2',
                           requires_serial=False, task_ids=Rows([self.task]))
        self.order = Record(id=4, company_id=self.doc.company_id,
                            control_id=self.doc.control_id, document_id='A',
                            state='active', task_ids=Rows([self.task]),
                            dispatch_ids=Rows(), line_ids=Rows([self.line]),
                            _output_blockers=Mock(return_value=False),
                            exception_count=0, pending_consolidation_count=0,
                            available_release_count=0, open_pick_count=1)
        self.set = DocumentRows([self.doc])
        self.cfg = Record(company_id=self.doc.company_id, pending_last_sync=NOW)
        self.orders = model([self.order])
        self.releases = model([])
        self.configs = model([self.cfg])
        self.set.env = {'radis.pick.order':self.orders,
                        'radis.pick.release':self.releases,
                        'radis.dispatch.config':self.configs}

    def result(self, status, free, plan=True):
        self.fn(self.set)
        self.assertEqual((self.doc.quick_status, self.doc.quick_free_lines,
                          self.doc.quick_has_plan), (status, free, plan))

    def test_new_document_exact_traceback(self):
        self.orders.search.return_value = []
        self.result('Por enviar', 1, False)
        self.releases.search.assert_not_called()

    def test_empty_recordset(self):
        self.set.clear()
        self.orders.search.return_value = []
        self.fn(self.set)

    def test_batch_multiple_documents(self):
        other = Record(company_id=NS(id=2), control_id=NS(id=3), document_id='A',
                       line_count=4)
        self.set.append(other)
        self.result('Preparación parcial / saldo por enviar', 1)
        self.assertEqual((other.quick_status, other.quick_free_lines, other.quick_has_plan),
                         ('Por enviar',4,False))
        self.orders.search.assert_called_once()
        self.configs.search.assert_called_once()
        self.releases.search.assert_called_once()
        self.assertIn(('task_id.order_id','in',[4]),self.releases.search.call_args.args[0])
        self.assertIn(('restored','=',False),self.releases.search.call_args.args[0])

    def test_draft(self):
        self.order.state='draft'
        self.result('Borrador anterior',1)
        self.task.assigned=0
        self.result('Por enviar',1)
        self.releases.search.assert_not_called()

    def test_missing_config(self):
        self.configs.search.return_value=[]
        self.result('Sincronizar ERP',0)

    def test_missing_sync(self):
        self.cfg.pending_last_sync=False
        self.result('Sincronizar ERP',0)

    def test_confirmed_exit_invalidates_snapshot(self):
        self.order.dispatch_ids=Rows([Record(state='confirmed',confirmed_at=NOW)])
        self.result('Sincronizar ERP',0)

    def test_partial_balance(self):
        self.result('Preparación parcial / saldo por enviar',1)

    def test_confirmed_subdispatch_not_double_counted(self):
        self.task.assigned=100
        self.doc.line_ids[0].source_data['cantidad_pendiente']=60
        self.releases.search.return_value=[Record(quantity=40,task_id=NS(order_line_id=self.line))]
        self.result('En preparación',0)
        self.doc.line_ids[0].source_data['cantidad_pendiente']=70
        self.result('Preparación parcial / saldo por enviar',1)

    def test_deferred_reusable(self):
        self.task.assigned=100
        self.task.remaining=60
        self.task.deferred=True
        self.result('Preparación parcial / saldo por enviar',1)

    def test_unassigned_reusable(self):
        self.task.assigned=100
        self.task.user_id=False
        self.order.exception_count=1
        self.result('Revisar responsables',1)

    def test_blocked_exit(self):
        self.order._output_blockers.return_value=True
        self.result('Revisar salida ERP',1)

    def test_complete_statuses(self):
        self.task.assigned=100
        self.result('En preparación',0)
        self.order.pending_consolidation_count=1
        self.result('Por consolidar',0)
        self.order.pending_consolidation_count=0
        self.order.available_release_count=1
        self.result('Listo para salida',0)
        self.order.available_release_count=0
        self.order.open_pick_count=0
        self.result('Ya comprometido / por despachar',0)

    def test_inconsistent_rows_do_not_break_whole_list(self):
        malformed = [None, {}, dict(BASE, linea_id=[]), dict(BASE, linea_id='NEW'),
                     dict(BASE, sku='NEW'), dict(BASE, unidad='kg'),
                     dict(BASE, requiere_serie=None), dict(BASE, requiere_serie=True),
                     dict(BASE, cantidad_pendiente=None), dict(BASE, cantidad_pendiente=-1),
                     dict(BASE, cantidad_pendiente=float('nan')),
                     {k:v for k,v in BASE.items() if k!='cantidad_pendiente'}]
        for bad in malformed:
            with self.subTest(bad=bad):
                self.doc.line_ids=Rows([Record(source_data=bad)])
                self.result('Revisar saldo',0)

    def test_duplicate_source_row(self):
        self.doc.line_ids.append(Record(source_data=BASE.copy()))
        self.result('Revisar saldo',0)

    def test_inconsistent_release_balance(self):
        self.releases.search.return_value=[Record(quantity=50,task_id=NS(order_line_id=self.line))]
        self.result('Revisar saldo',0)

    def test_missing_unit_can_use_original_homologation(self):
        self.doc.line_ids[0].source_data['unidad']=''
        self.result('Preparación parcial / saldo por enviar',1)


class PendingFlowTests(unittest.TestCase):
    def setUp(self):
        self.doc = Record(id=1, company_id=NS(id=1), control_id=NS(code='ABS'),
                          document_id='1', document_number='0001', customer='Cliente',
                          line_ids=Rows([Record(source_data=BASE.copy())]),
                          _quick_guard=Mock(), _quick_order=Mock(return_value=False),
                          _detail_for=Mock(return_value={'productos':[BASE.copy()]}),
                          _quick_factors=Mock(return_value=F))
        self.cfg = NS(company_code='1')
        self.check = Mock()
        self.release = model([])
        self.doc.env={'radis.dispatch.config':NS(_pending_config=Mock(return_value=self.cfg)),
                      'radis.dispatch':NS(_check_snapshot_after_exit=self.check),
                      'radis.pick.release':self.release}
        self.snapshot=method(FILE,CLS,'_quick_snapshot',defaultdict=defaultdict,
                             preparation_balance=balance,validated=lambda f,v,*args:v,logic=logic)
        self.doc._quick_snapshot=self.snapshot.__get__(self.doc)

    def test_snapshot_initial_balance(self):
        order,rows=self.doc._quick_snapshot()
        self.assertFalse(order)
        self.assertEqual((rows['A']['covered'],rows['A']['free'],rows['A']['factors']),(0,100,F))
        self.check.assert_called_once_with(self.cfg,self.doc.control_id,'1')
        self.release.search.assert_not_called()

    def active(self):
        t=Record(assigned=60,remaining=20,user_id=NS(id=7),deferred=False)
        line=Record(id=2,line_key='A',sku='SKU',unit='m2',requires_serial=False,task_ids=Rows([t]))
        order=Record(id=3,state='active',line_ids=Rows([line]),task_ids=Rows([t]),
                     _guard=Mock(),_assert_output_resolved=Mock(),
                     current_dispatch_id=NS(state='preparing'),
                     _cached_detail=Mock(return_value={'productos':[BASE.copy()]}))
        self.doc._quick_order.return_value=order
        return order,line,t

    def test_snapshot_existing_plan_and_deferred(self):
        order,line,task=self.active()
        self.assertEqual(self.doc._quick_snapshot()[1]['A']['free'],40)
        task.deferred=True
        self.assertEqual(self.doc._quick_snapshot()[1]['A']['free'],60)
        task.deferred=False
        self.release.search.return_value=[Record(quantity=40,task_id=NS(order_line_id=line))]
        order._cached_detail.return_value['productos'][0]['cantidad_pendiente']=60
        self.assertEqual(self.doc._quick_snapshot()[1]['A']['free'],40)

    def test_snapshot_changed_product_and_blocked_exit(self):
        order,line,task=self.active()
        line.sku='OTHER'
        with self.assertRaisesRegex(UserError,'identidad'):self.doc._quick_snapshot()
        line.sku='SKU'
        order.current_dispatch_id.state='uncertain'
        with self.assertRaisesRegex(UserError,'salida ERP'):self.doc._quick_snapshot()

    def test_open_one_document_prefills_exact_packaging(self):
        self.doc._detail_for.return_value['productos'][0]['cantidad_pendiente']=17.6
        docs=Rows([self.doc])
        docs.ids=[1]
        wizard=Record(env={},create=Mock(side_effect=lambda vals:vals))
        fn=method('wizard/quick_prepare.py','QuickPrepare','_open_for_documents',
                  require=Mock(),SUP='supervisor',decompose=pack.decompose,
                  fields=NS(Command=NS(set=lambda ids:ids,create=lambda vals:vals)),
                  open_wizard=lambda w:w)
        vals=fn(wizard,docs,partial=True)
        row=vals['line_ids'][0]
        self.assertTrue(row['include'])
        self.assertEqual((row['pack_pallets'],row['pack_boxes'],row['pack_plates'],row['pack_extra']),(0,9,0,1.4))
        wizard.create.assert_called_once()

    def test_live_preview_and_overage(self):
        row=Record(ensure_one=Mock(),include=True,pack_pallets=0,pack_boxes=9,pack_plates=0,
                   pack_extra=1.4,pending=40,covered=22.4,available=17.6,unit='m2',requires_serial=False,
                   _factors=lambda:F)
        entry=method('wizard/quick_prepare.py','QuickPrepareLine','_entry',conversion=pack.conversion,amount=logic.quantity)
        row._entry=entry.__get__(row)
        preview=method('wizard/quick_prepare.py','QuickPrepareLine','_preview',compact_quantity=pack.compact_quantity)
        preview([row])
        self.assertFalse(row.entry_error)
        self.assertEqual(row.entry_summary,'17.6 m² = 9 cajas + 1.4 m² sueltos')
        self.assertEqual(row.after_summary,'0 m²')
        row.pack_extra=1
        preview([row])
        self.assertEqual(row.after_summary,'0.4 m² = 0.4 m² sueltos')
        row.pack_extra=1.400001
        preview([row])
        self.assertIn('Supera',row.entry_error)
        row.pack_extra=0; row.pack_boxes=1.5
        preview([row])
        self.assertIn('entero',row.entry_error)
        row.include=False
        preview([row])
        self.assertFalse(row.entry_error)
        self.assertEqual(row.entry_summary,'0 m²')


class TranslationAuditTests(unittest.TestCase):
    def test_odoo_translation_is_never_a_local_variable(self):
        # CPython resolves locals for the entire scope, even before assignment.
        for folder in ('models','wizard','controllers','migrations'):
            for file in (ROOT/folder).rglob('*.py'):
                source=file.read_text()
                imports_translation=any(isinstance(n,ast.ImportFrom) and n.module=='odoo'
                    and any(a.name=='_' and a.asname in (None,'_') for a in n.names)
                    for n in ast.parse(source).body)
                if not imports_translation: continue
                def visit(sym):
                    for child in sym.get_children():
                        if child.get_type()=='function' and '_' in child.get_identifiers():
                            self.assertFalse(child.lookup('_').is_local(),
                                             (str(file),child.get_name(),child.get_lineno()))
                        visit(child)
                visit(symtable.symtable(source,str(file),'exec'))
