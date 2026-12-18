"""Preparation schedule data and PWA-style navigation: isolated, not an Odoo registry test."""
import ast
import json
import shutil
import subprocess
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
from xml.etree import ElementTree as ET
from test_local_preparation import method
from test_r119_quick_prepare import Record, Rows, pack

ROOT = Path(__file__).resolve().parents[1]


class PreparationVisibilityTests(unittest.TestCase):
    def setUp(self):
        self.today=date(2026,12,16)
        self.labels=method('models/task_planning.py','TaskPlanning','_queue_label',
                           local_today=lambda:self.today)
        self.data=method('models/visual.py','VisualTask','visual_pick_data',
                         suggestion=pack.suggestion,target_parts=pack.target_parts,
                         compact_quantity=pack.compact_quantity,quantity_display=pack.quantity_display,
                         SUP='supervisor')

    def fixture(self, day, priority, schedule_status, overdue=0):
        node=Record(id=5,name='01',code='01',full_code='G/B/S/01',note=False,grid_x=1,grid_y=1,grid_w=1,grid_h=1)
        company=NS(id=1); physical=NS(name='Galpón')
        sector=Record(id=3,company_id=company,physical_root_id=physical,name='Sector 2',parent_id=NS(name='Bloque'),full_code='G/B/S',note=False)
        line=Record(_display_packaging_factors=lambda:(57.6,1.8,.36))
        class Env(dict): pass
        env=Env({'radis.warehouse.node':NS(search=lambda d:[node])})
        env.uid=7;env.user=NS(has_group=lambda group:False)
        task=Record(id=1,sku='SKU',product_id=NS(id=4,display_name='Cerámica'),
                    company_id=company,control_id=NS(physical_root_id=physical,display_name='Bodega'),
                    sector_id=sector,location_ids=[node],document_number='01',env=env,
                    _fields={'unit':NS(_description_selection=lambda env:[('m2','m²')]),
                            'priority':NS(_description_selection=lambda env:[('0','Normal'),('1','Alta'),('2','Urgente')])},
                    _visual_read_guard=Mock(),order_line_id=line,requires_serial=False,
                    unit='m2',assigned=17.6,picked=0,remaining=17.6,deferred=False,
                    staging='Consolidación',user_id=NS(name='Operador'),can_operate=True,
                    order_id=Record(_candidates=lambda line:[(3,7)]),partial_closed_at=False,
                    scheduled_start=day,priority=priority,schedule_status=schedule_status,overdue_days=overdue)
        self.labels([task])
        return task

    def test_map_exposes_effective_individual_date_and_priority(self):
        for day,priority,status,overdue,label,formatted in [
            (date(2026,12,15),'2','late',1,'Urgente','15/12/2026'),
            (self.today,'1','today',0,'Alta','16/12/2026'),
            (date(2026,12,19),'0','future',0,'Normal','19/12/2026'),
            (False,'0','undated',0,'Normal',False),
        ]:
            with self.subTest(status=status):
                t=self.fixture(day,priority,status,overdue)
                d=self.data(t)
                self.assertEqual((d['priority'],d['priority_label'],d['scheduled_start'],
                    d['schedule_status'],d['overdue_days']),(priority,label,formatted,status,overdue))
                self.assertEqual(d['scheduled_future'],status=='future')
                self.assertTrue(d['can_pick'])  # future dates do not block work
                json.dumps(d)
                t._visual_read_guard.assert_called_once()

    def test_queue_without_date_not_mislabelled_today(self):
        t=self.fixture(False,'0','undated')
        self.assertEqual(t.queue_label,'Sin fecha')
        self.assertEqual(self.data(t)['queue_label'],'Sin fecha')

    def test_queue_statuses_unchanged(self):
        for day,label in [(date(2026,12,15),'Atrasada'),(self.today,'Hoy'),(date(2026,12,17),'Futura · se puede adelantar')]:
            t=self.fixture(day,'0','today');self.assertEqual(t.queue_label,label)
            t.deferred=True;self.labels([t]);self.assertEqual(t.queue_label,'Aplazada')
            t.deferred=False;t.remaining=0;self.labels([t]);self.assertEqual(t.queue_label,'Terminada')

    def test_visual_views_include_priority_and_preparation_date(self):
        mobile=ET.parse(ROOT/'views/mobile.xml').find('.//record[@id="view_pick_task_kanban"]')
        strip=mobile.find('.//div[@class="radis_task_schedule_strip"]')
        self.assertIsNotNone(strip)
        for name in ('priority','scheduled_start','queue_label'):
            self.assertIsNotNone(strip.find(f'.//field[@name="{name}"]'))
        self.assertEqual(mobile.find('.//kanban').get('default_order'),'priority desc, scheduled_start asc, id asc')
        mapxml=ET.parse(ROOT/'static/src/xml/visual.xml')
        self.assertIsNotNone(mapxml.find('.//t[@t-esc="d.priority_label"]'))
        self.assertIsNotNone(mapxml.find('.//t[@t-esc="d.scheduled_start || \'Sin fecha\'"]'))
        form=ET.parse(ROOT/'views/planning.xml').find('.//record[@id="view_pick_operation"]')
        strip=form.find('.//div[@class="radis_task_schedule_strip"]')
        self.assertEqual(strip.get('invisible'),"mode != 'pick'")
        for name in ('priority','scheduled_start'):
            self.assertIsNotNone(strip.find(f'.//field[@name="{name}"]'))

    def test_related_fields_read_only_and_not_elevated(self):
        s=(ROOT/'wizard/planning.py').read_text()
        for name in ('priority','scheduled_start'):
            self.assertIn("related='task_id."+name+"',compute_sudo=False,readonly=True",s)


class NavigationTests(unittest.TestCase):
    def test_manifest_assets_and_action(self):
        m=ast.literal_eval((ROOT/'__manifest__.py').read_text())
        self.assertGreaterEqual(tuple(map(int, m['version'].split('.'))), (18, 0, 1, 20, 0))
        self.assertIn('views/pwa_navigation.xml',m['data'])
        paths=['static/src/css/pwa_navigation.css','static/src/js/pwa_menu_logic.js',
               'static/src/js/pwa_navigation.js','static/src/xml/pwa_navigation.xml']
        for path in paths:
            self.assertIn('radis_warehouse_dispatch/'+path,m['assets']['web.assets_backend'])
            self.assertTrue((ROOT/path).is_file())
        xml=ET.parse(ROOT/'views/pwa_navigation.xml')
        self.assertEqual(xml.find('.//menuitem').get('groups'),'radis_smart_warehouse.group_operator')
        self.assertEqual(xml.find('.//field[@name="tag"]').text,'radis_smart_warehouse.dashboard')
        self.assertEqual(ast.literal_eval(xml.find('.//field[@name="context"]').text),{'radis_organize':True})

    def test_css_scoped_no_scss_math_or_overlaying_modal(self):
        s=(ROOT/'static/src/css/pwa_navigation.css').read_text()
        self.assertIn('body.radis_warehouse_pwa .o_action_manager',s)
        self.assertIn('margin-bottom: var(--radis-pwa-space)',s)
        self.assertIn('body.radis_warehouse_pwa .o_main_navbar .o_menu_sections',s)
        self.assertIn('env(safe-area-inset-bottom, 0px)',s)
        self.assertIn('min-height: 48px',s)
        self.assertIn('z-index: 1021',s)
        self.assertNotRegex(s,r'(?<![\w-])(?:min|max)\s*\(')
        self.assertEqual(s.count('{'),s.count('}'))
        j=(ROOT/'static/src/js/visual.js').read_text()
        self.assertIn("if (this.state.operator) await this.setMode('assign');",j)

    def test_template_has_core_buttons_and_authorized_desk(self):
        root=ET.parse(ROOT/'static/src/xml/pwa_navigation.xml')
        nav=root.find('.//nav[@class="radis_pwa_bar"]')
        self.assertEqual(len(nav.findall('button')),4)
        self.assertIsNotNone(nav.find("button[@t-if='state.nav.desk']"))
        self.assertTrue(all(b.get('t-on-click') for b in nav.findall('button')))
        self.assertIsNotNone(root.find('.//section[@id="radis_pwa_more"]'))

    @unittest.skipUnless(shutil.which('node'),'Node.js unavailable')
    def test_navigation_js_with_test_services(self):
        result=subprocess.run(['node','--test',str(ROOT/'tests/test_pwa_nav.mjs')],capture_output=True,text=True,timeout=30)
        self.assertEqual(result.returncode,0,result.stdout+result.stderr)
