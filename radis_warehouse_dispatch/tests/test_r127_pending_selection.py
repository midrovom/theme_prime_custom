"""Exercise production picking summary and limit custom view changes to Documentos pendientes."""
import unittest
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
from xml.etree import ElementTree

from test_local_preparation import method
from test_r1192_pending_overview import DocumentRows, FILE, CLS
from test_r119_quick_prepare import Rows, Record
ROOT = Path(__file__).resolve().parents[1]


class PendingPickingSummaryTests(unittest.TestCase):
    def run_overview(self, documents, orders, releases=()):
        rows = DocumentRows(documents)
        order_search = Mock(return_value=orders)
        release_search = Mock(return_value=releases)
        rows.env = {'radis.pick.order': NS(search=order_search),
                    'radis.pick.release': NS(sudo=lambda: NS(search=release_search))}
        method(FILE, CLS, '_quick_picked_overview', defaultdict=defaultdict)(rows)
        return order_search, release_search

    def doc(self, id, warehouse=1, type_='FA'):
        return Record(company_id=NS(id=1), control_id=NS(id=warehouse), document_id=id, document_type=type_)

    def order(self, doc, tasks, id=1):
        return Record(id=id, company_id=doc.company_id, control_id=doc.control_id,
                      document_id=doc.document_id, task_ids=Rows(tasks))

    def task(self, id, quantity, unit='m2'):
        return NS(id=id, picked=quantity, assigned=100, order_line_id=NS(unit=unit))

    def test_no_plan_assigned_only_and_picked_not_yet_consolidated(self):
        a, b, c, other_warehouse = self.doc('A'), self.doc('B'), self.doc('C'), self.doc('C', 99)
        orders = [self.order(b, [self.task(10, 0)]), self.order(c, [self.task(20, 40)], id=2)]
        order_search, release_search = self.run_overview([a,b,c,other_warehouse], orders)
        self.assertEqual([r.quick_picked_summary for r in (a,b,c,other_warehouse)],
                         ['Sin preparar','Sin preparar','40 m²','Sin preparar'])
        self.assertIn(('state','=','active'), order_search.call_args.args[0])
        self.assertIn(('dispatch_id.state','=','confirmed'), release_search.call_args.args[0])
        self.assertIn(('restored','=',False), release_search.call_args.args[0])

    def test_excludes_confirmed_quantities_and_does_not_mix_units(self):
        doc = self.doc('A')
        m2, unit, pallet = self.task(1, 43.125), self.task(2, 9, 'unidad'), self.task(3, 0, 'pallet')
        self.run_overview([doc], [self.order(doc,[m2,unit,pallet])],
                          [NS(task_id=m2, quantity=3), NS(task_id=unit, quantity=7)])
        self.assertEqual(doc.quick_picked_summary, '40,125 m² · 2 ud.')

    def test_all_confirmed_or_different_document_type(self):
        doc, other = self.doc('A'), self.doc('A', type_='TR')
        picked = self.task(1, 9)
        self.run_overview([doc,other], [self.order(doc,[picked])], [NS(task_id=picked,quantity=9)])
        self.assertEqual(doc.quick_picked_summary,'Sin preparar')
        self.assertEqual(other.quick_picked_summary,'Sin preparar')

    def test_empty_recordset(self):
        _, release_search = self.run_overview([], [])
        release_search.assert_not_called()

    def test_list_and_cards_expose_same_summary_without_changing_neighbors(self):
        views = ElementTree.parse(ROOT / 'views/pending.xml')
        for view in ('list','kanban'):
            self.assertIsNotNone(views.find(
                f".//record[@id='view_pending_document_{view}']//{view}//field[@name='quick_picked_summary']"))
        self.assertIsNotNone(views.find(".//kanban[@js_class='radis_pending_select_kanban']//widget[@name='radis_pending_select_card']"))
        bindings = ElementTree.parse(ROOT / 'views/view_bindings.xml')
        self.assertEqual(bindings.find(".//record[@id='bind_action_pick_orders_kanban']/field[@name='view_id']").get('ref'),
                         'view_pick_order_kanban')
        self.assertEqual(bindings.find(".//record[@id='bind_action_pending_kanban']/field[@name='view_id']").get('ref'),
                         'view_pending_document_kanban')

if __name__ == '__main__':
    unittest.main()
