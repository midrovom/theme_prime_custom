"""Regression for direct ORM -> OWL action service, no running Odoo required."""
import ast
import json
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]


def load_method(path, name, **globs):
    node = next(n for n in ast.walk(ast.parse((ROOT / path).read_text()))
                if isinstance(n, ast.FunctionDef) and n.name == name)
    exec(compile(ast.Module(body=[node], type_ignores=[]), path, 'exec'), globs)
    return globs[name]


class VisualWizardActionTests(unittest.TestCase):
    def setUp(self):
        self.open_wizard = load_method('wizard/operations.py', 'open_wizard')
        self.record = NS(_name='radis.pick.operation', _description='Registrar operación', id=91)
        self.record._open = lambda: self.open_wizard(self.record)

    def test_action_contains_explicit_form_views_after_json_round_trip(self):
        action = json.loads(json.dumps(self.open_wizard(self.record)))
        self.assertEqual(action['views'], [[False, 'form']])
        self.assertEqual(action['view_mode'], 'form')
        self.assertEqual(action['target'], 'new')
        self.assertEqual(action['res_model'], 'radis.pick.operation')
        self.assertEqual(action['res_id'], 91)

    def test_visual_pick_at_returns_complete_action_for_existing_wizard(self):
        action_pick_at = load_method('models/visual.py', 'action_pick_at',
                                     UserError=ValueError, _=lambda s: s)
        create = Mock(return_value=self.record)
        task = NS(id=18, remaining=5, location_ids=NS(ids=[23, 24]),
                  _visual_read_guard=Mock(), _guard=Mock(), _check_not_deferred=Mock(), action_start=Mock(),
                  env={'radis.pick.operation': NS(create=create)})
        action = action_pick_at(task, 23)
        create.assert_called_once_with({'task_id': 18, 'mode': 'pick', 'location_id': 23})
        task._visual_read_guard.assert_called_once()
        task._guard.assert_called_once()
        task.action_start.assert_called_once()
        self.assertEqual(action['views'], [[False, 'form']])
        self.assertEqual(action['res_id'], 91)
        with self.assertRaises(ValueError):
            action_pick_at(task, 999)
        self.assertEqual(create.call_count, 1)

    def test_shared_wizard_helper_keeps_each_wizard_model_and_id(self):
        for model in ('radis.dispatch.pick.wizard', 'radis.dispatch.pending.wizard', 'radis.pick.operation'):
            with self.subTest(model=model):
                a = self.open_wizard(NS(_name=model, _description=model, id=27))
                self.assertEqual((a['res_model'], a['res_id'], a['target']), (model, 27, 'new'))
                self.assertEqual(a['views'], [[False, 'form']])


if __name__ == '__main__':
    unittest.main()
