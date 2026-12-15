"""Regression for model-level actions called from Kanban object buttons."""
import ast
from collections import defaultdict
from datetime import date
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
import unittest
from xml.etree import ElementTree as ET
from test_local_preparation import method, node

ROOT=Path(__file__).resolve().parents[1]
FILE='models/task_planning.py'
CLS='TaskPlanning'
NAMES=('action_my_pending','action_my_late','action_my_today','action_my_future','action_my_deferred')

class QueueRPCTests(unittest.TestCase):
    def setUp(self):
        self.guard=Mock()
        self.record=NS(_name='radis.pick.task',env=NS(company=NS(id=7),uid=42))
        self.day=date(2026,12,15)
        for name in NAMES+('_my_schedule_action',):
            f=method(FILE,CLS,name,require=self.guard,OP='operator',local_today=lambda:self.day)
            setattr(self.record,name,f.__get__(self.record))

    def test_all_five_accept_empty_and_selected_ids_and_model_calls(self):
        for name in NAMES:
            with self.subTest(name=name):
                f=getattr(self.record,name)
                baseline=f()
                self.assertEqual(f([]),baseline)
                self.assertEqual(f([999,1000]),baseline)
                self.assertEqual(f(record_ids=[]),baseline)
                self.assertIn(('company_id','=',7),baseline['domain'])
                self.assertIn(('user_id','=',42),baseline['domain'])
                self.assertIn(('order_state','=','active'),baseline['domain'])
                self.assertEqual(baseline['views'],[[False,'kanban'],[False,'list'],[False,'form']])
        self.guard.assert_called_with(self.record.env,'operator')

    def test_date_shortcuts_preserve_domains(self):
        for name,op in [('action_my_late','<'),('action_my_today','='),('action_my_future','>')]:
            domain=getattr(self.record,name)([])['domain']
            self.assertIn(('remaining','>',0),domain)
            self.assertIn(('deferred','=',False),domain)
            self.assertIn(('scheduled_start',op,self.day),domain)
        self.assertIn(('deferred','=',True),self.record.action_my_deferred([])['domain'])
        self.assertEqual(self.record.action_my_pending()['context']['search_default_pending'],1)

    def test_visual_navigation_without_ids_stays_supported(self):
        self.record.search=Mock(return_value=[])
        f=method(FILE,CLS,'action_next_my_task',require=self.guard,OP='operator')
        self.assertEqual(f(self.record),self.record.action_my_pending())
        self.assertIn(('user_id','=',42),self.record.search.call_args.args[0])

    def test_all_object_buttons_accept_rpc_positional_arguments(self):
        # Record methods consume IDs in call_kw; @api.model methods receive
        # them as an extra argument. Audit every local candidate definition,
        # including methods with the same name on different models.
        methods=defaultdict(list)
        for folder in ('models','wizard'):
            for p in (ROOT/folder).glob('*.py'):
                for cls in ast.parse(p.read_text()).body:
                    if isinstance(cls,ast.ClassDef):
                        for f in cls.body:
                            if isinstance(f,ast.FunctionDef): methods[f.name].append((p,cls.name,f))
        checked=0
        for p in (ROOT/'views').glob('*.xml'):
            for element in ET.parse(p).iter():
                if element.tag not in ('button','a') or element.get('type')!='object':continue
                name=element.get('name');self.assertIn(name,methods)
                for source,cls,f in methods[name]:
                    with self.subTest(view=p.name,method=name,cls=cls):
                        args=f.args
                        pos=len(args.posonlyargs)+len(args.args)
                        required=pos-len(args.defaults)
                        model=any(ast.unparse(d) in ('api.model','api.model_create_multi') for d in f.decorator_list)
                        supplied=2 if model else 1
                        self.assertLessEqual(required,supplied)
                        self.assertTrue(args.vararg or pos>=supplied)
                        self.assertFalse(any(d is None for d in args.kw_defaults))
                        checked+=1
        self.assertGreaterEqual(checked,100)

if __name__=='__main__':unittest.main()
