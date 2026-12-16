"""Prevent using native CSS math as Sass built-ins in the quick dialog."""
import ast
import re
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]

class StyleCompatibility(unittest.TestCase):
    def test_new_styles_in_css_asset_not_scss(self):
        manifest=ast.literal_eval((ROOT/'__manifest__.py').read_text())
        self.assertIn('radis_warehouse_dispatch/static/src/css/quick_prepare.css',manifest['assets']['web.assets_backend'])
        for file in (ROOT/'static/src/scss').glob('*.scss'):
            source=file.read_text()
            self.assertNotIn('.radis_quick_prepare',source)
            self.assertNotRegex(source,r'(?<![\w-])(?:min|max)\s*\(')

    def test_responsive_dimensions_and_scope(self):
        css=(ROOT/'static/src/css/quick_prepare.css').read_text()
        self.assertNotRegex(css,r'(?<![\w-])(?:min|max)\s*\(')
        self.assertIn('width: calc(100vw - 24px);',css)
        self.assertIn('max-width: 1300px;',css)
        self.assertIn('.modal-dialog:has(.radis_quick_prepare .radis_quick_lines)',css)
        self.assertIn('@media (max-width: 768px)',css)
        self.assertEqual(css.count('{'),css.count('}'))
