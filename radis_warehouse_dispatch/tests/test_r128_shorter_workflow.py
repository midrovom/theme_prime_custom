from pathlib import Path
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock
from xml.etree import ElementTree as ET
from test_local_preparation import method, UserError


ROOT = Path(__file__).resolve().parents[1]


class Outputs(list):
    def __init__(self, rows, company=1, roots=(10,)):
        super().__init__(rows)
        self.company_id = company
        self.control_id = NS(physical_root_id=roots)
        self.action_transport = Mock(return_value={'target': 'new'})
        self.ids = [d.id for d in rows]

    def exists(self):
        return self


class ShorterDispatchWorkflowTests(TestCase):
    def setUp(self):
        self.require = Mock()
        self.records = Outputs([self.dispatch(17), self.dispatch(21)])
        self.batch = NS(_transport_open=Mock(return_value={'target': 'new'}))
        self.create = Mock(return_value=self.batch)
        class Env(dict):
            company = NS(id=1)
        self.wizard = NS(output_ids=self.records, order_ids=[5], mode='release', done=True,
                         ensure_one=Mock(), check_access=Mock(), env=Env({
                             'radis.dispatch.batch.wizard': NS(create=self.create),
                         }))
        self.records.company_id = self.wizard.env.company
        self.wizard._transport_eligible = method('wizard/desk.py','DeskWizard','_transport_eligible').__get__(self.wizard)
        self.fn = method('wizard/desk.py','DeskWizard','action_prepare_transport',
                         require=self.require,SUP='supervisor',
                         fields=NS(Command=NS(set=lambda ids:('set',ids))))

    def dispatch(self, id):
        return NS(id=id, state='ready', numbered_in_odoo=False, batch_id=False,
                  transport_saved=False, pick_order_id=5, departure_date=False, departure_end=False, _guard=Mock())

    def test_exact_created_outputs_open_in_existing_wizard(self):
        action = self.fn(self.wizard)
        self.assertEqual(action['target'],'new')
        self.require.assert_called_once_with(self.wizard.env,'supervisor')
        self.wizard.check_access.assert_called_once_with('read')
        self.create.assert_called_once_with({'company_id':1,'dispatch_ids':[('set',[17,21])]})
        self.batch._transport_open.assert_called_once_with()
        for d in self.records:
            d._guard.assert_called_once_with(supervisor=True)

    def test_single_output_reuses_single_dispatch_defaults(self):
        self.wizard.output_ids = Outputs(self.records[:1], company=self.wizard.env.company)
        self.fn(self.wizard)
        self.wizard.output_ids.action_transport.assert_called_once_with()
        self.create.assert_not_called()

    def test_stale_or_incompatible_outputs_cannot_use_shortcut(self):
        configs = [{'roots':(10,11)}, {'roots':()}, {'company':2},
                   {'changes':{'numbered_in_odoo':True}}, {'changes':{'transport_saved':True}},
                   {'changes':{'batch_id':True}}, {'changes':{'state':'confirmed'}},
                   {'changes':{'pick_order_id':99}}]
        for cfg in configs:
            with self.subTest(cfg=cfg):
                rec = self.dispatch(7)
                for key,value in cfg.get('changes',{}).items(): setattr(rec,key,value)
                self.wizard.output_ids = Outputs([rec],company=cfg.get('company',self.wizard.env.company),
                                                  roots=cfg.get('roots',(10,)))
                with self.assertRaises(UserError): self.fn(self.wizard)
        self.create.assert_not_called()

    def test_preserves_common_departure_date_and_does_not_merge_different_dates(self):
        for d in self.records:
            d.departure_date = '2026-12-21'
        self.fn(self.wizard)
        self.assertEqual(self.create.call_args.args[0]['start_date'], '2026-12-21')
        self.assertEqual(self.create.call_args.args[0]['end_date'], '2026-12-21')
        self.records[1].departure_date = '2026-12-22'
        self.create.reset_mock()
        with self.assertRaises(UserError): self.fn(self.wizard)
        self.create.assert_not_called()

    def test_requires_completed_release(self):
        for mode, done in [('consolidate',True),('release',False)]:
            self.wizard.mode = mode
            self.wizard.done = done
            with self.assertRaises(UserError): self.fn(self.wizard)
        self.create.assert_not_called()

    def test_shortcuts_keep_existing_actions(self):
        pending = ET.parse(ROOT/'views/pending.xml')
        kanban = pending.find(".//record[@id='view_pending_document_kanban']")
        for name in ('action_plan_selected','action_plan','action_open_preparation'):
            self.assertIsNotNone(kanban.find(f".//button[@name='{name}']"))
        desk = ET.parse(ROOT/'views/desk.xml')
        self.assertIn('search_default_attention',desk.find(".//record[@id='action_pick_desk']/field[@name='context']").text)
        self.assertIsNotNone(desk.find(".//record[@id='view_pick_desk_wizard']//button[@name='action_outputs']"))
