import ast
import importlib.util
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET
from lxml import etree

ROOT = Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('visual_planning_logic', ROOT/'models/planning_logic.py')
pl=importlib.util.module_from_spec(spec);spec.loader.exec_module(pl)

def method(name):
    return ast.unparse(next(n for n in ast.walk(ast.parse((ROOT/'models/visual.py').read_text())) if isinstance(n,ast.FunctionDef) and n.name==name))

class VisualContract(unittest.TestCase):
    def test_partial_transfer_preserves_picked_and_consolidated(self):
        self.assertEqual(pl.responsibility_transfer(4,10,100,30,20,5,[(4,11),(5,12)],{11:3,12:0}),((4,11),70,30))
    def test_transfer_with_no_same_sector_user(self):
        self.assertIsNone(pl.responsibility_transfer(4,10,100,0,0,0,[(4,10),(5,12)],{}))
    def test_completed_task_not_transferred(self):
        self.assertIsNone(pl.responsibility_transfer(4,10,100,100,100,5,[(4,11)],{}))
    def test_transfer_chooses_least_loaded_eligible_user(self):
        self.assertEqual(pl.responsibility_transfer(4,10,9.125,2.25,1,0,[(4,11),(4,12),(5,13)],{11:4,12:2,13:0}),((4,12),6.875,2.25))
    def test_map_change_server_permission_and_stale_guard(self):
        s=method('dispatch_map_assign');self.assertIn('require(self.env, ADM)',s);self.assertIn('company_lock',s);self.assertIn('existing != set(expected[n.id])',s);self.assertIn('issubset(eligible.ids)',s);self.assertIn("('level', '=', 'sector')",s)
    def test_only_explicitly_opt_in_to_move_tasks(self):
        s=method('dispatch_map_assign');self.assertLess(s.index('if not reassign:'),s.index('pl.responsibility_transfer'));self.assertIn("('control_id', 'in', allowed.ids)",s);self.assertIn("('order_state', '=', 'active')",s);self.assertIn("t._guard(supervisor=True)",s)
    def test_task_access_and_selected_location_validation(self):
        s=method('_visual_read_guard');self.assertIn("self.check_access('read')",s);self.assertIn('self.control_id._dispatch_check()',s);self.assertIn('self.user_id != self.env.user',s)
        s=method('action_pick_at');self.assertIn('self._guard()',s);self.assertIn('location_id not in self.location_ids.ids',s);self.assertIn("'location_id': location_id",s)
    def test_task_map_only_actual_sector_locations(self):
        s=method('visual_pick_data');self.assertIn('sector.physical_root_id != self.control_id.physical_root_id',s);self.assertIn("('parent_id', '=', sector.id)",s);self.assertIn("'match': n in matches",s);self.assertIn("'x': n.grid_x",s)
    def test_no_new_erp_calls(self):
        s=(ROOT/'models/visual.py').read_text();self.assertNotIn('._request(',s);self.assertNotIn('requests.',s)
    def test_mobile_primary_button_visual(self):
        view=ET.parse(ROOT/'views/mobile.xml').find(".//record[@id='view_pick_task_kanban']");self.assertIsNotNone(view.find(".//button[@name='action_visual_pick']"));self.assertIsNone(view.find(".//button[@name='action_operate']"))
    def test_history_read_only_and_company_rule(self):
        s=(ROOT/'security/ir.model.access.csv').read_text();self.assertIn('model_radis_pick_responsibility_history,group_admin,1,0,0,0',s)
        domain=ET.parse(ROOT/'security/rules.xml').find(".//record[@id='rule_responsibility_history_company']/field[@name='domain_force']").text;self.assertIn("'=',company_id",domain)
    def test_template_extension_and_task_template(self):
        x=etree.parse(str(ROOT/'static/src/xml/visual.xml'));ext=x.xpath('//t[@t-inherit="radis_smart_warehouse.Dashboard"]')[0];self.assertEqual(ext.get('t-inherit-mode'),'extension');self.assertEqual(len(ext.xpath('xpath')),3);self.assertTrue(x.xpath('//t[@t-name="radis_warehouse_dispatch.VisualPick"]'))
