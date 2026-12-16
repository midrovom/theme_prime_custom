"""R1.8 isolated arithmetic, method and UI regressions (not an Odoo registry test)."""
from datetime import date
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
from collections import defaultdict
import importlib.util
import unittest
import xml.etree.ElementTree as ET
from test_local_preparation import method, src, UserError
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('task_planning_logic',ROOT/'models/task_planning_logic.py')
logic=importlib.util.module_from_spec(spec);spec.loader.exec_module(logic)

class TaskPlanningR18(unittest.TestCase):
    def test_draft_only_planned_fraction_distributable(self):
        self.assertEqual(logic.available_quantity(300,[100,80],[],200),20)
    def test_active_extend_same_order(self):
        self.assertEqual(logic.available_quantity(300,[100,80],[]),120)
    def test_ready_exit_remains_reserved(self):
        self.assertEqual(logic.available_quantity(300,[100,80],[]),120)
    def test_confirmed_exit_already_deducted_by_erp(self):
        self.assertEqual(logic.available_quantity(200,[100,80],[100]),120)
    def test_three_way_split_does_not_duplicate_reservation(self):
        self.assertEqual(logic.available_quantity(300,[100,120,80],[]),0)
    def test_six_decimal_exact_arithmetic(self):
        self.assertEqual(logic.available_quantity(10.123456,[1.000001,2.000002],[]),7.123453)
    def test_erp_reduction_never_yields_negative_available(self):
        self.assertEqual(logic.available_quantity(10,[20],[]),0)
    def test_split_keeps_collected_consolidated_and_released(self):
        task=NS(assigned=100,picked=30,consolidated=20,released=5,completed_at=False)
        task.sudo=lambda:task;task.write=Mock(side_effect=lambda v:task.__dict__.update(v))
        f=method('wizard/task_planning.py','AllocateTask','_reduce_task',fields=NS(Datetime=NS(now=lambda:'now')))
        f(None,task,50)
        self.assertEqual((task.assigned,task.picked,task.consolidated,task.released),(50,30,20,5))
        self.assertEqual(task.write.call_args.args[0],{'assigned':50})
        f(None,task,20);self.assertEqual(task.assigned,30);self.assertEqual(task.completed_at,'now')
    def test_draft_publish_allocates_only_remainder(self):
        s=src('models/planning.py','PickOrder','action_publish')
        self.assertIn('remainder = round(n - allocated, 6)',s)
        self.assertIn('self._make_task(l, remainder, pair)',s)
        self.assertIn('not in candidates',s)
    def test_allocate_revalidates_lock_balance_and_eligible_pair(self):
        s=src('wizard/task_planning.py','AllocateTask','_apply')
        self.assertLess(s.index('o._lock()'),s.index('line._allocation_limit()'))
        self.assertIn('n > t.remaining',s);self.assertIn('o._candidates(line)',s)
        self.assertIn('line.sudo().write',s);self.assertNotIn('._request(',s)
    def test_priority_and_date_own_queue(self):
        s=src('models/task_planning.py','TaskPlanning','action_next_my_task')
        self.assertIn('priority desc, scheduled_start asc, id asc',s)
        self.assertIn("('user_id', '=', self.env.uid)",s)
        self.assertIn("('deferred', '=', False)",s)
        self.assertIn('o._candidates',s)
        for f,tag,view in [('views/mobile.xml','kanban','view_pick_task_kanban'),('views/planning.xml','list','view_pick_task_list')]:
            xml=ET.parse(ROOT/f).find(f'.//record[@id="{view}"]//{tag}')
            self.assertEqual(xml.get('default_order'),'priority desc, scheduled_start asc, id asc')
    def test_date_future_is_not_gate(self):
        s=src('models/workflow.py','TaskWorkflow','_check_scheduled');self.assertNotIn('raise UserError',s)
        self.assertIn('_dispatch_check()',s)
        self.assertIn('start_date > local_today()',src('wizard/workflow.py','TransportWorkflow','action_queue'))
    def test_task_schedule_not_order_departure(self):
        s=src('models/task_planning.py','TaskPlanning','_set_individual_schedule')
        self.assertIn('task_date',s);self.assertNotIn('planned_departure',s);self.assertIn('_event(',s)
    def test_selected_release_rejects_foreign_task(self):
        d=NS(state='preparing'); t=NS(id=2,consolidated=3,released=0)
        o=NS(state='active',current_dispatch_id=d,task_ids=[t],_guard=Mock(),_lock=Mock(),_assert_output_resolved=Mock())
        f=method('models/planning.py','PickOrder','action_release',defaultdict=defaultdict)
        for ids in ([3],[],[True],'2'):
            with self.assertRaises(UserError):f(o,ids)
    def test_next_and_back_buttons_in_visual(self):
        x=ET.parse(ROOT/'static/src/xml/visual.xml')
        self.assertIsNotNone(x.find('.//button[@t-on-click="openQueue"]'))
        self.assertIsNotNone(x.find('.//button[@t-on-click="nextTask"]'))
    def test_selected_release_preserves_default_and_validates_server(self):
        s=src('models/planning.py','PickOrder','action_release')
        self.assertIn('if task_ids is not None:',s); self.assertIn('if t.id in task_ids',s)
        self.assertIn('round(totals[l.id] + reserved[t.order_line_id.id], 6) > l.pending',s)

if __name__=='__main__':unittest.main()
