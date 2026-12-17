"""Regression: Desk views must not become default views of order/task models."""
import ast
import unittest
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
MANIFEST=ast.literal_eval((ROOT/'__manifest__.py').read_text())
RECORDS={}
BINDINGS={}
for path in MANIFEST['data']:
    if not path.endswith('.xml'):
        continue
    for rec in ET.parse(ROOT/path).iter('record'):
        RECORDS[rec.get('id')]=rec
        if rec.get('model')=='ir.actions.act_window.view':
            action=rec.find("./field[@name='act_window_id']").get('ref')
            BINDINGS.setdefault(action,[]).append(rec)

def value(rec,name,default=None):
    f=rec.find(f"./field[@name='{name}']")
    if f is None: return default
    return f.get('ref') or f.get('eval') or f.text

def arch(rec):
    return rec.find("./field[@name='arch']")[0]

def bindings(action):
    return [(value(r,'view_mode'),value(r,'view_id')) for r in sorted(BINDINGS[action],key=lambda r:int(value(r,'sequence')))]

def get_default(model,kind):
    candidates=[r for r in RECORDS.values() if r.get('model')=='ir.ui.view' and
                value(r,'model')==model and value(r,'inherit_id') is None and arch(r).tag==kind]
    return min(candidates,key=lambda r:(int(value(r,'priority','16')),value(r,'name'),r.get('id'))).get('id')

class ViewIsolation(unittest.TestCase):
    def test_dynamic_fallback_is_safe(self):
        # action_my_pending(), window(), and calendar drill-downs may use False IDs.
        for model,prefix in [('radis.pick.order','view_pick_order'),('radis.pick.task','view_pick_task')]:
            for mode in ('kanban','list','form','search'):
                self.assertEqual(get_default(model,mode),prefix+'_'+mode)
        self.assertEqual(get_default('radis.pick.task','pivot'),'view_pick_task_pivot')

    def test_ordinary_menus_use_canonical_views(self):
        order=[('kanban','view_pick_order_kanban'),('list','view_pick_order_list'),('form','view_pick_order_form')]
        task=[('kanban','view_pick_task_kanban'),('list','view_pick_task_list'),('form','view_pick_task_form')]
        pivot=('pivot','view_pick_task_pivot')
        graph=('graph','view_pick_task_graph')
        expected={
            'action_pick_orders':order,
            'action_pick_schedule_calendar':[('calendar','view_pick_schedule_calendar')]+order,
            'action_pick_tasks':task,
            'action_pick_monitor':task+[pivot,graph],
            'action_pick_metrics':[pivot,graph]+task[1:],
            'action_pick_task_calendar':[('calendar','view_pick_task_schedule_calendar')]+task,
            'action_pick_consolidation_metrics':[('pivot','view_pick_consolidation_pivot')]+task[1:],
        }
        for action,views in expected.items():
            with self.subTest(action=action):
                self.assertEqual(bindings(action),views)
                search=value(RECORDS[action],'search_view_id')
                self.assertEqual(search,'view_pick_order_search' if value(RECORDS[action],'res_model')=='radis.pick.order' else 'view_pick_task_search')

    def test_desk_keeps_separate_views(self):
        self.assertEqual(bindings('action_pick_desk'),[
            ('list','view_pick_desk_list'),('kanban','view_pick_desk_kanban'),('form','view_pick_order_form')])
        self.assertEqual(bindings('action_desk_products'),[
            ('list','view_desk_products_list'),('kanban','view_desk_products_kanban'),('form','view_pick_task_form')])
        for name in ('view_pick_desk_search','view_pick_desk_list','view_pick_desk_kanban',
                     'view_desk_products_search','view_desk_products_list','view_desk_products_kanban'):
            self.assertGreater(int(value(RECORDS[name],'priority')),16)

    def test_all_explicit_bindings_match_action_model_and_modes(self):
        for action,records in BINDINGS.items():
            with self.subTest(action=action):
                rec=RECORDS[action]
                modes=value(rec,'view_mode').split(',')
                self.assertEqual([m for m,_ in bindings(action)],modes)
                for mode,view in bindings(action):
                    v=RECORDS[view]
                    self.assertEqual(value(v,'model'),value(rec,'res_model'))
                    self.assertEqual(arch(v).tag,mode)
                if value(rec,'search_view_id'):
                    search=RECORDS[value(rec,'search_view_id')]
                    self.assertEqual(value(search,'model'),value(rec,'res_model'))
                    self.assertEqual(arch(search).tag,'search')

    def test_default_search_filters_are_present(self):
        for action in ('action_pick_orders','action_pick_tasks','action_pick_monitor','action_pick_metrics'):
            rec=RECORDS[action]
            context=ast.literal_eval(value(rec,'context','{}'))
            search=arch(RECORDS[value(rec,'search_view_id')])
            for key in context:
                if key.startswith('search_default_'):
                    self.assertIsNotNone(search.find(f".//filter[@name='{key[15:]}']"),(action,key))

    def test_priorities_dates_status_and_no_desk_leak(self):
        for name,fields in [
            ('view_pick_order_kanban',('preparation_priority','preparation_date_summary','preparation_schedule_status','progress')),
            ('view_pick_order_list',('preparation_priority','preparation_date_summary','preparation_schedule_status','progress')),
            ('view_pick_task_kanban',('priority','scheduled_start','schedule_status','overdue_days')),
            ('view_pick_task_list',('priority','scheduled_start','schedule_status','overdue_days')),
            ('view_pick_desk_kanban',('preparation_priority','preparation_date_summary','preparation_schedule_status','desk_verify')),
            ('view_pick_desk_list',('preparation_priority','preparation_date_summary','preparation_schedule_status','desk_verify')),
            ('view_desk_products_kanban',('priority','scheduled_start','schedule_status','overdue_days')),
            ('view_desk_products_list',('priority','scheduled_start','schedule_status','overdue_days')),
        ]:
            with self.subTest(view=name):
                a=arch(RECORDS[name])
                for f in fields:
                    self.assertIsNotNone(a.find(f".//field[@name='{f}']"))
                if name in ('view_pick_order_kanban','view_pick_order_list','view_pick_task_kanban','view_pick_task_list'):
                    self.assertFalse(any(f.get('name','').startswith('desk_') for f in a.iter('field')))
                if a.tag=='kanban':
                    self.assertTrue(any('radis_priority_chip' in n.get('t-att-class','') for n in a.iter()))
                    self.assertTrue(any('radis_schedule_' in n.get('t-att-class','') for n in a.iter()))
        css=(ROOT/'static/src/css/pwa_navigation.css').read_text()
        block=css.split('.radis_task_schedule_item .radis_priority_chip {',1)[1].split('}',1)[0]
        self.assertIn('white-space: nowrap',block)
        self.assertIn('overflow-wrap: normal',block)
        self.assertIn('word-break: normal',block)
