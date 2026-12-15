"""Static regression: scoped responsive toolbar and unchanged native actions."""
from pathlib import Path
from xml.etree import ElementTree as ET
import unittest

ROOT = Path(__file__).resolve().parents[1]
NAMES = ('action_my_pending', 'action_my_late', 'action_my_today',
         'action_my_future', 'action_my_deferred')

class QueueLayoutTests(unittest.TestCase):
    def test_queue_scope_is_unique_and_all_shortcuts_are_native(self):
        tree = ET.parse(ROOT / 'views/mobile.xml')
        scoped = [k for k in tree.iter('kanban') if 'radis_task_queue' in k.get('class', '').split()]
        self.assertEqual(len(scoped), 1)
        view = tree.find(".//record[@id='view_pick_task_kanban']//kanban")
        self.assertIs(scoped[0], view)
        buttons = view.findall('header/button')
        self.assertEqual(tuple(b.get('name') for b in buttons), NAMES)
        for b in buttons:
            self.assertEqual(b.get('type'), 'object')
            self.assertEqual(b.get('display'), 'always')
            self.assertEqual(b.get('groups'), 'radis_warehouse_dispatch.group_operator')
            self.assertIn('radis_queue_filter', b.get('class', '').split())

    def test_grid_separates_toolbar_search_and_navigation(self):
        css = (ROOT / 'static/src/scss/mobile.scss').read_text()
        rules = css.split('// R1.9.2:', 1)[1]
        for token in ('grid-column: 1 / -1', 'grid-template-columns: minmax(0, 1fr) auto',
                      'flex-wrap: wrap', 'min-height: 44px', 'max-width: 991.98px',
                      'grid-template-columns: minmax(0, 1fr);'):
            self.assertIn(token, rules)
        for line in rules.splitlines():
            if '.o_control_panel' in line:
                self.assertIn('.radis_task_queue', line)
