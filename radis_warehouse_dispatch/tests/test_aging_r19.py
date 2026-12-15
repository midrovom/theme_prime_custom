"""Isolated regression checks for calendar aging and pending-only ERP evidence."""
import importlib.util
from datetime import date, timedelta
from pathlib import Path
import unittest
from xml.etree import ElementTree as ET
from test_local_preparation import src
ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('aging_logic',ROOT/'models/aging_logic.py')
logic=importlib.util.module_from_spec(spec);spec.loader.exec_module(logic)

class AgingTests(unittest.TestCase):
    def test_calendar_bands_at_boundaries(self):
        today=date(2026,12,15)
        for days,band in [(0,'d0_2'),(2,'d0_2'),(3,'d3_7'),(7,'d3_7'),(8,'d8_15'),(15,'d8_15'),(16,'d16_30'),(30,'d16_30'),(31,'d31'),(365,'d31')]:
            self.assertEqual(logic.age_bucket(today-timedelta(days=days),today),band)
            self.assertEqual(logic.days_since(today-timedelta(days=days),today),days)
    def test_due_today_tomorrow_yesterday(self):
        today=date(2026,12,15)
        for days,kind in [(-1,'late'),(0,'today'),(1,'future')]:
            self.assertEqual(logic.schedule_bucket(today+timedelta(days=days),today),kind)
        self.assertEqual(logic.schedule_bucket(None,today),'undated')
    def test_future_dates_never_negative_aging(self):
        self.assertEqual(logic.days_since(date(2027,1,1),date(2026,12,15)),0)
    def test_pending_only_zero_cannot_prove_no_dispatch(self):
        self.assertEqual(logic.physical_status([{'cantidad_despacho_fisico':0}]),'unknown')
        self.assertEqual(logic.physical_status([{'cantidad_despachada':5,'cantidad_devolucion':5}]),'unknown')
    def test_positive_physical_evidence(self):
        self.assertEqual(logic.physical_status([{'cantidad_despacho_fisico':'0.000001'}]),'partial')
    def test_whole_document_positive_even_when_pending_line_zero(self):
        self.assertEqual(logic.physical_status([{'cantidad_despacho_fisico':0,'documento_con_despacho_fisico':True}]),'partial')
    def test_whole_document_negative_requires_all_rows(self):
        self.assertEqual(logic.physical_status([{'documento_con_despacho_fisico':False},{'documento_con_despacho_fisico':0}]),'none')
        self.assertEqual(logic.physical_status([{'documento_con_despacho_fisico':False},{}]),'unknown')
    def test_invalid_or_conflicting_evidence(self):
        self.assertEqual(logic.physical_status([{'documento_con_despacho_fisico':'false','cantidad_despacho_fisico':'NaN'}]),'unknown')
        self.assertEqual(logic.physical_status([{'documento_con_despacho_fisico':False},{'documento_con_despacho_fisico':True}]),'partial')
        self.assertEqual(logic.physical_status([]),'unknown')
    def test_all_pending_includes_planned_and_uses_scope(self):
        text=src('wizard/dashboard.py','DispatchDashboard','_stages')
        self.assertIn('all_pending = P.search(scope',text)
        self.assertIn('self._metric_scope()',text)
        self.assertIn('not t.deferred',text)
        self.assertNotIn('.sudo(',text)
    def test_my_shortcut_has_user_and_active_scope(self):
        text=src('models/task_planning.py','TaskPlanning','_my_schedule_action')
        self.assertIn("('user_id', '=', self.env.uid)",text)
        self.assertIn("('remaining', '>', 0)",text)
        self.assertIn("('order_state', '=', 'active')",text)
    def test_every_new_dashboard_tile_has_drilldown(self):
        doc=ET.parse(ROOT/'views/workflow.xml')
        view=doc.find('.//record[@id="view_dispatch_dashboard_form"]')
        for section in ('task_late','task_today','task_future','erp_pending','erp_none','erp_unknown','age_d31','departure_late','planned_late'):
            self.assertIsNotNone(view.find('.//field[@name="'+section+'_count"]'))
            self.assertIsNotNone(view.find('.//button[@name="action_'+section+'"]'))
            self.assertIn('_open_stage',src('wizard/dashboard.py','DispatchDashboard','action_'+section))
    def test_pending_status_is_readable_without_exposing_json(self):
        s=(ROOT/'models/aging.py').read_text();self.assertIn('compute_sudo=True',s)
        self.assertIn('source_data',s)
        self.assertNotIn('source_data',(ROOT/'views/pending.xml').read_text())

if __name__=='__main__':unittest.main()
