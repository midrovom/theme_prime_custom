"""R1.7 regression tests for timing, local transport, scheduling and UI contracts."""
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
import importlib.util
import unittest
import xml.etree.ElementTree as ET
from test_local_preparation import method, src, UserError

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('workflow_metrics_r17',ROOT/'models/workflow_metrics.py')
metrics=importlib.util.module_from_spec(spec); spec.loader.exec_module(metrics)
BASE=datetime(2026,12,15,14)


class WorkflowR17Tests(unittest.TestCase):
    def test_partial_work_visible_before_completion(self):
        events=[('start',BASE),('pick',BASE+timedelta(minutes=20))]
        self.assertEqual(metrics.preparation_sessions(events),(20,1))

    def test_deferred_days_are_not_preparation_minutes(self):
        events=[('start',BASE),('pick',BASE+timedelta(minutes=20)),('deferred',BASE+timedelta(minutes=25)),
                ('resumed',BASE+timedelta(days=3)),('start',BASE+timedelta(days=3,minutes=10)),
                ('pick',BASE+timedelta(days=3,minutes=25))]
        m=metrics.period_metrics(events,BASE,BASE+timedelta(days=4))
        self.assertEqual(m['minutes'],35);self.assertEqual(m['picks'],2)
        self.assertEqual(m['deferred_minutes'],3*1440-25)
        self.assertEqual(m['deferrals'],1)

    def test_partial_stock_wait_clipped_to_period(self):
        events=[('deferred',BASE-timedelta(days=2)),('resumed',BASE+timedelta(minutes=90))]
        m=metrics.period_metrics(events,BASE,BASE+timedelta(minutes=60))
        self.assertEqual(m['deferred_minutes'],60);self.assertEqual(m['minutes'],0)
        self.assertEqual(m['deferrals'],0)

    def test_first_pick_without_start_has_no_invented_time(self):
        self.assertEqual(metrics.preparation_sessions([('assigned',BASE),('pick',BASE+timedelta(hours=5))]),(0,1))

    def test_new_period_includes_cross_boundary_observed_interval(self):
        events=[('start',BASE-timedelta(minutes=20)),('pick',BASE+timedelta(minutes=5))]
        self.assertEqual(metrics.preparation_sessions(events,BASE,BASE+timedelta(hours=1)),(25,1))

    def test_partial_consolidation_metric_available(self):
        events=[('start',BASE),('pick',BASE+timedelta(minutes=10)),('consolidate',BASE+timedelta(minutes=15))]
        m=metrics.period_metrics(events,BASE,BASE+timedelta(hours=1))
        self.assertEqual(m['consolidation_count'],1);self.assertEqual(m['consolidation_minutes'],5)

    def test_future_date_allows_pick_with_existing_access_guard(self):
        f=method('models/workflow.py','TaskWorkflow','_check_scheduled',local_today=lambda:date(2026,12,15))
        t=NS(ensure_one=Mock(),check_access=Mock(),control_id=NS(_dispatch_check=Mock()),scheduled_start=date(2026,12,16))
        f(t);t.control_id._dispatch_check.assert_called_once()
        t.scheduled_start=date(2026,12,15);f(t)
        t.scheduled_start=False;f(t)

    def test_transport_save_local_does_not_request_erp(self):
        docs=Mock();docs.__len__=Mock(return_value=1);docs.action_form.return_value={'local':True}
        w=NS(_check_local_transport=Mock(return_value=(docs,'2')),_save_transport=Mock())
        f=method('wizard/workflow.py','TransportWorkflow','action_save_transport')
        self.assertEqual(f(w),{'local':True});w._save_transport.assert_called_once_with(docs,'2')
        for name in ('_check_local_transport','_save_transport','action_save_transport'):
            text=src('wizard/workflow.py','TransportWorkflow',name)
            for forbidden in ('._cfg(', '._request(', '._check_final_services(', '._locality(', '._reserve('): self.assertNotIn(forbidden,text)

    def test_future_confirmation_blocked_before_save_and_queue(self):
        f=method('wizard/workflow.py','TransportWorkflow','action_queue',local_today=lambda:date(2026,12,15))
        w=NS(start_date=date(2026,12,16),_check_local_transport=Mock(return_value=('docs','2')),_save_transport=Mock())
        with self.assertRaises(UserError):f(w)
        w._save_transport.assert_not_called()

    def test_bulk_consolidation_uses_existing_validated_operation(self):
        text=src('models/workflow.py','OrderWorkflow','action_consolidate_all')
        self.assertIn('not t.requires_serial',text);self.assertIn('.action_apply()',text)
        self.assertIn('t.picked - t.consolidated',text);self.assertNotIn('._request(',text)

    def test_local_transport_and_final_confirm_are_separate_buttons(self):
        root=ET.parse(ROOT/'views/wizards.xml')
        for name in ('action_save_transport','action_queue'):
            self.assertIsNotNone(root.find(f".//record[@id='view_batch_wizard']//button[@name='{name}']"))
        self.assertIsNotNone(ET.parse(ROOT/'views/dispatch.xml').find(".//record[@id='view_dispatch_form']//button[@name='action_transport']"))

    def test_scheduling_and_dashboard_views(self):
        root=ET.parse(ROOT/'views/workflow.xml')
        for attr in ('scheduled_start','departure_date'):
            self.assertIsNotNone(root.find(f".//calendar[@date_start='{attr}']"))
        menu=root.find(".//menuitem[@id='menu_dispatch_dashboard']")
        self.assertEqual(menu.get('sequence'),'1');self.assertEqual(menu.get('groups'),'group_supervisor')
        task_form=ET.parse(ROOT/'views/planning.xml').find(".//record[@id='view_pick_task_form']")
        self.assertIsNotNone(task_form.find(".//field[@name='scheduled_start']"))
        self.assertIsNotNone(task_form.find(".//field[@name='measured_minutes']"))

    def test_dashboard_data_read_without_sudo(self):
        for name in ('_dashboard_guard','_stages','_metric_scope','action_refresh'):
            s=src('wizard/dashboard.py','DispatchDashboard',name)
            self.assertNotIn('.sudo(',s)
        self.assertIn('dispatch_user_ids',src('wizard/dashboard.py','DispatchDashboard','_dashboard_guard'))
        self.assertIn('period_metrics',src('wizard/dashboard.py','DispatchDashboard','action_refresh'))

if __name__=='__main__': unittest.main()
