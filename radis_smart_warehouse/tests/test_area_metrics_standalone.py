"""Run directly with Python, without an Odoo instance."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('area_metrics', Path(__file__).resolve().parents[1] / 'models' / 'area_metrics.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def node(i, level, root, parent=None):
    return {'id':i, 'level':level, 'physical_root_id':[root,'root'], 'parent_id':[parent,'parent'] if parent else False}


class AreaMetricsTest(unittest.TestCase):
    def test_distinct_per_level_and_scope(self):
        nodes = [node(1,'warehouse',1),node(2,'block',1,1),node(3,'sector',1,2),node(4,'location',1,3),node(5,'location',1,3),node(6,'sector',1,2),node(7,'location',1,6),node(8,'block',1,1),node(9,'sector',1,8),node(10,'location',1,9),node(11,'location',1,9),node(12,'warehouse',12),node(13,'block',12,12),node(14,'sector',12,13),node(15,'location',12,14)]
        grouped = [(4,2,[101,102]),(5,2,[101,103]),(7,1,[101]),(10,1,[102]),(15,2,[101,104])]
        metrics, total = module.summarize_areas(nodes,grouped)
        self.assertEqual(total,{'distinct':4,'assignments':8,'registered':5,'locations':6})
        self.assertEqual(metrics[1],{'distinct':3,'assignments':6,'registered':4,'locations':5})
        self.assertEqual(metrics[2]['distinct'],3)
        self.assertEqual(metrics[3],{'distinct':3,'assignments':4,'registered':2,'locations':2})
        self.assertEqual(metrics[11],{'distinct':0,'assignments':0,'registered':0,'locations':1})
        self.assertEqual(metrics[12]['distinct'],2)
        selected, scoped = module.summarize_areas(nodes,grouped,1)
        self.assertEqual(scoped,metrics[1]);self.assertNotIn(12,selected)
        self.assertEqual(module.summarize_areas([],[]),({}, {'distinct':0,'assignments':0,'registered':0,'locations':0}))

if __name__ == '__main__':
    unittest.main()
