import importlib.util
from pathlib import Path
import unittest

spec=importlib.util.spec_from_file_location('planning_logic',Path(__file__).resolve().parents[1]/'models/planning_logic.py')
p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)

class PlanningLogic(unittest.TestCase):
    def test_unrelated_lowest_load_is_ignored(self):
        candidates=p.sector_candidates({1:[10],2:[20]},[10,20,30])
        self.assertEqual(p.choose(candidates,{10:9,20:4,30:0}),(2,20))
    def test_empty_sector_no_fallback(self):
        self.assertEqual(p.sector_candidates({1:[],2:[]},[10,20]),[])
    def test_warehouse_permission_required(self):
        self.assertEqual(p.sector_candidates({1:[10],2:[20]},[20,30]),[(2,20)])
    def test_shortage_only_eligible_alternate(self):
        candidates=p.sector_candidates({1:[10],2:[20],3:[]},[10,20,30])
        self.assertEqual(p.choose(candidates,{10:0,20:8,30:0},[1]),(2,20))
        self.assertIsNone(p.choose(candidates,{},[1,2]))
    def test_multiple_responsibles_same_sector(self):
        self.assertEqual(p.choose(p.sector_candidates({1:[10,20]},[10,20]),{10:5,20:1}),(1,20))
    def test_least_load(self): self.assertEqual(p.choose([(1,10),(2,20)],{10:9,20:4}),(2,20))
    def test_tie_stable(self): self.assertEqual(p.choose([(3,5),(2,9),(2,8)],{}),(2,8))
    def test_exclude_shortage(self): self.assertEqual(p.choose([(1,10),(2,20)],{10:0,20:7},[1]),(2,20))
    def test_no_alternative(self): self.assertIsNone(p.choose([(1,10)],{},[1]))
    def test_no_location(self): self.assertIsNone(p.choose([],{}))
    def test_balance_increments(self):
        load={10:0,20:0}; chosen=[]
        for _ in range(7):
            s,u=p.choose([(1,10),(2,20)],load); chosen.append(u); load[u]+=1
        self.assertEqual(load,{10:4,20:3})
    def test_partials(self): self.assertTrue(p.check_quantities(100,60,50,40))
    def test_no_overpick(self):
        with self.assertRaises(ValueError): p.check_quantities(10,11,0,0)
    def test_no_overconsolidation(self):
        with self.assertRaises(ValueError): p.check_quantities(10,5,6,0)
    def test_no_overrelease(self):
        with self.assertRaises(ValueError): p.check_quantities(10,5,4,5)
    def test_no_negative(self):
        with self.assertRaises(ValueError): p.check_quantities(10,5,4,-1)
    def test_decimal(self): self.assertEqual(p.remaining(0.3,0.1),0.2)
    def test_full_transfer_keeps_picked(self):
        # 100 assigned, 35 picked. Only 65 moves; original 35 stays.
        missing=p.remaining(100,35)
        self.assertEqual(missing,65); self.assertTrue(p.check_quantities(100-missing,35,0,0))
    def test_nan(self):
        with self.assertRaises(ValueError): p.check_quantities(float('nan'),0,0,0)

if __name__=='__main__': unittest.main()
