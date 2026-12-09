import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('policy_plan', Path(__file__).resolve().parents[1] / 'wizard' / 'policy_plan.py')
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class PolicyPlanTest(unittest.TestCase):
    def setUp(self):
        self.south = {1: 10, 2: 20, 3: 5}
        self.north = {1: 30, 4: 15}
        self.incoming = {1: 15, 2: 20, 5: 8}

    def test_replace(self):
        final = mod.plan_products(self.south, self.incoming, 'replace')
        self.assertEqual(final, {1: 15, 2: 20, 5: 8})
        self.assertEqual(mod.counts(self.south, final), (1, 1, 1, 1))

    def test_update(self):
        final = mod.plan_products(self.south, self.incoming, 'update')
        self.assertEqual(final, {1: 15, 2: 20, 3: 5, 5: 8})
        self.assertEqual(mod.counts(self.south, final), (1, 1, 0, 2))
        self.assertEqual(self.north, {1: 30, 4: 15})
        self.assertEqual(self.south, {1: 10, 2: 20, 3: 5})

    def test_add(self):
        final = mod.plan_products(self.south, self.incoming, 'add')
        self.assertEqual(final, {1: 10, 2: 20, 3: 5, 5: 8})
        self.assertEqual(mod.counts(self.south, final), (1, 0, 0, 3))

    def test_new_policy(self):
        for mode in ('replace', 'update', 'add'):
            self.assertEqual(mod.plan_products({}, self.incoming, mode), self.incoming)

    def test_change_rate_no_duplicate(self):
        final = mod.plan_products({1: 10, 2: 15}, {1: 15}, 'update')
        self.assertEqual(final, {1: 15, 2: 15})
        self.assertEqual([pid for pid, rate in final.items() if rate == 10], [])

    def test_invalid_operation(self):
        with self.assertRaises(ValueError):
            mod.plan_products(self.south, self.incoming, 'invalid')


if __name__ == '__main__':
    unittest.main()
