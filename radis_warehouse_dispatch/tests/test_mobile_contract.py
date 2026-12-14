import ast
import importlib.util
from pathlib import Path
import unittest
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('pending_contract_mobile',ROOT/'models/pending_contract.py')
p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)

def record(file, xmlid):
    return ET.parse(ROOT/file).find(f".//record[@id='{xmlid}']")

class MobileContract(unittest.TestCase):
    def test_report_counts_documents_not_lines(self):
        groups={('FA','01','ABS',''):[{},{}],('FA','02','ABS',''):[{}],('FA','01','CDT',''):[{}]}
        self.assertEqual(p.warehouse_summary(groups,{'ABS':8}),[('ABS',2,True),('CDT',1,False)])
    def test_report_no_implicit_physical_mapping(self):
        self.assertEqual(p.warehouse_summary({('FA','01','001',''):[{}]}, {'1':9}), [('001',1,False)])
    def test_report_empty(self):
        self.assertEqual(p.warehouse_summary({}, {'ABS':4}), [])
    def test_pending_direct_kanban(self):
        a=record('views/wizards.xml','action_pending')
        self.assertEqual(a.find("field[@name='res_model']").text,'radis.dispatch.pending.document')
        self.assertEqual(a.find("field[@name='view_mode']").text,'kanban,list,form')
        self.assertEqual(a.find("field[@name='target']").text,'current')
    def test_sync_without_selection(self):
        for v in ['kanban','list']:
            arch=record('views/pending.xml','view_pending_document_'+v)
            self.assertIsNotNone(arch.find(".//header/button[@name='action_sync_from_ui'][@display='always']"))
        tree=ast.parse((ROOT/'models/pending.py').read_text())
        m=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='action_sync_from_ui')
        self.assertNotIn('ensure_one',ast.unparse(m));self.assertNotIn('_dispatch_check',ast.unparse(m))
    def test_pending_rules_keep_explicit_permission_and_active_company(self):
        for name in ('rule_pending_document_scope','rule_pending_line_scope'):
            domain=record('security/rules.xml',name).find("field[@name='domain_force']").text
            self.assertIn('dispatch_user_ids',domain);self.assertIn("'=',company_id",domain)
    def test_operational_cards_no_drag(self):
        for f in ['views/pending.xml','views/mobile.xml']:
            for node in ET.parse(ROOT/f).iter('kanban'):
                self.assertEqual(node.get('records_draggable'),'0')
                self.assertIsNotNone(node.find("templates/t[@t-name='card']"))
    def test_list_and_form_still_available(self):
        for f,ids in [('views/planning.xml',['action_pick_orders','action_pick_tasks','action_pick_monitor']),('views/dispatch.xml',['action_dispatch_preparing','action_dispatch_ready','action_dispatch_history','action_dispatch_confirmed','action_batches'])]:
            for xmlid in ids:
                self.assertTrue(record(f,xmlid).find("field[@name='view_mode']").text.startswith('kanban,list,form'))
    def test_asset_packaged(self):
        manifest=ast.literal_eval((ROOT/'__manifest__.py').read_text())
        self.assertIn('views/mobile.xml',manifest['data'])
        for asset in manifest['assets']['web.assets_backend']:
            self.assertTrue((ROOT/asset.split('/',1)[1]).is_file())

    def test_kanban_open_links_are_native_and_accessible(self):
        arch=ET.parse(ROOT/'views/mobile.xml')
        for xmlid in ('view_pick_order_kanban','view_pick_task_kanban','view_dispatch_kanban','view_dispatch_batch_kanban'):
            node=arch.find(f".//record[@id='{xmlid}']")
            links=node.findall(".//a[@type='open']")
            self.assertEqual(len(links),1,xmlid)
            self.assertEqual(links[0].get('role'),'button')
            self.assertIn('radis_touch',links[0].get('class','').split())
            self.assertTrue((links[0].text or '').strip())
    def test_typed_buttons_satisfy_odoo_name_validation(self):
        for file in (ROOT/'views').glob('*.xml'):
            for btn in ET.parse(file).iter('button'):
                if btn.get('type') and btn.get('type')!='edit' and not btn.get('special'):
                    self.assertTrue(btn.get('name'),(file,btn.attrib))
