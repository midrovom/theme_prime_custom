import unittest
from pathlib import Path
from xml.etree import ElementTree as ET
ROOT=Path(__file__).resolve().parents[1]
def view(file,id):
    return ET.parse(ROOT/'views'/file).find(f'.//record[@id="{id}"]/field[@name="arch"]')[0]
class TabletFlow(unittest.TestCase):
    def test_card_first_and_list_fallback(self):
        for file,id in [('planning.xml','view_pick_order_form'),('pending.xml','view_pending_document_form'),('dispatch.xml','view_dispatch_form'),('task_planning.xml','view_pick_release_select')]:
            a=view(file,id)
            for f in a.findall('.//field[@name="line_ids"]'):
                self.assertEqual(f.get('mode'),'kanban,list')
                self.assertIsNotNone(f.find('list'))
                self.assertIsNotNone(f.find('kanban/templates/t[@t-name="card"]'))
    def test_release_edit_dialog(self):
        a=view('task_planning.xml','view_pick_release_select')
        line=a.find('field[@name="line_ids"]'); self.assertEqual(line.find('kanban').get('can_open'),'1')
        self.assertEqual(line.find('.//form//field[@name="quantity"]').get('readonly'),'not include or requires_serial')
        self.assertIsNotNone(line.find('.//form//field[@name="include"]'))
    def test_transport_and_recovery_separated(self):
        a=view('wizards.xml','view_batch_wizard')
        self.assertIsNotNone(a.find('notebook/page/group/button[@name="action_last"]'))
        self.assertIsNotNone(a.find('footer/button[@name="action_save_transport"]'))
        self.assertIsNotNone(a.find('footer/button[@name="action_queue"]'))
        a=view('dispatch.xml','view_dispatch_form')
        self.assertIsNone(a.find('header/button[@name="action_restore_subdispatch"]'))
        self.assertIsNotNone(a.find('.//page//button[@name="action_restore_subdispatch"]'))
    def test_dashboard_categories(self):
        a=view('workflow.xml','view_dispatch_dashboard_form')
        self.assertEqual([p.get('string') for p in a.findall('sheet/notebook/page')],['Operación','Antigüedad ERP','Productividad'])
    def test_tablet_styles_scoped(self):
        s=(ROOT/'static/src/scss/mobile.scss').read_text();self.assertIn('.radis_tablet_flow {',s);self.assertIn('min-height: 44px',s)
