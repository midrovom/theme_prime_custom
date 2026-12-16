"""R1.17: new task defaults, first-sector rule, quantity editing and guardrails."""
import ast
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
from xml.etree import ElementTree as ET

from test_local_preparation import node, method, src, UserError
from test_packaging_r110 import logic, calculate, ns
from test_planning_logic import p as pl

ROOT=Path(__file__).resolve().parents[1]
F=(57.6,1.8,0)
class AccessError(Exception): pass

def create_method(file, cls, env):
    """Use the real create override (including super) on a lightweight ORM facade."""
    n=node(file,cls,'create');n.decorator_list=[]
    class Base:
        def create(self,vals): return vals
    c=ast.ClassDef(name='Fake',bases=[ast.Name(id='Base',ctx=ast.Load())],keywords=[],body=[n],decorator_list=[])
    globs={'Base':Base,'packaging':NS(**ns),'pl':pl,'_':lambda s:s,'UserError':UserError,'AccessError':AccessError}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[c],type_ignores=[])),'fake','exec'),globs)
    w=globs['Fake']();w.env=env
    return w.create

def model(rec):
    rec.exists=lambda:rec
    return NS(browse=lambda ids:rec)

class AssignmentDefaults(unittest.TestCase):
    def setUp(self):
        # Sector IDs do not reflect location order. A-2 must precede A-10.
        self.pairs=pl.ordered_sector_candidates({30:[11,12],10:[13],2:[99]},[11,12,13],{30:'GAL/A-2',10:'GAL/A-10',2:'GAL/A-1'})
        self.order=NS(_guard=Mock(),_candidates=lambda l:self.pairs,_load=lambda:{11:8,12:3,13:0})
        self.line=NS(id=1,order_id=self.order,planned=40,requires_serial=False,_allocation_limit=lambda:17.6,
                     _packaging_factors=Mock(return_value=F),check_access=Mock())
        self.task=NS(id=4,order_line_id=self.line,remaining=17.6,requires_serial=False,consolidated=17.6,released=0,check_access=Mock())
        self.env={'radis.pick.order.line':model(self.line),'radis.pick.task':model(self.task)}
        self.create=create_method('wizard/task_planning.py','AllocateTask',self.env)

    def test_first_eligible_sector_not_global_load_or_id(self):
        self.assertEqual(self.pairs,[(30,11),(30,12),(10,13)])
        self.assertEqual(pl.choose_first(self.pairs,self.order._load()),(30,12))
        self.assertEqual(pl.choose_first(self.pairs,self.order._load(),[30]),(10,13))
        self.assertIsNone(pl.choose_first(self.pairs,{},[30,10]))

    def test_new_task_autofills_exact_free_balance_and_responsible(self):
        result=self.create([{'line_id':1,'mode':'add'}])[0]
        self.assertEqual((result['sector_id'],result['user_id']),(30,12))
        self.assertEqual((result['pack_pallets'],result['pack_boxes'],result['pack_plates'],result['pack_extra']),(0,9,0,1.4))
        self.assertEqual(result['quantity'],17.6)
        self.assertEqual(calculate(NS(**result),self.line,True),17.6)
        self.line._packaging_factors.assert_called() # one initial snapshot; verification is separate
        self.assertEqual(self.line._packaging_factors.call_count,2)

    def test_second_task_reads_new_balance(self):
        self.line._allocation_limit=lambda:6.8
        result=self.create([{'line_id':1,'mode':'add'}])[0]
        self.assertEqual((result['pack_boxes'],result['pack_extra']),(3,1.4))
        self.assertEqual(result['quantity'],6.8)

    def test_no_eligible_pair_not_assigned_to_unrelated_user(self):
        self.pairs=[]
        result=self.create([{'line_id':1,'mode':'add'}])[0]
        self.assertFalse(result['sector_id']);self.assertFalse(result['user_id'])
        self.assertEqual(result['pack_extra'],1.4)

    def test_explicit_sector_and_user_preserved_if_valid(self):
        result=self.create([{'line_id':1,'mode':'add','sector_id':10,'user_id':13}])[0]
        self.assertEqual((result['sector_id'],result['user_id']),(10,13))
        with self.assertRaisesRegex(UserError,'autorizado'):
            self.create([{'line_id':1,'mode':'add','sector_id':10,'user_id':12}])

    def test_split_prefers_existing_valid_assignment(self):
        result=self.create([{'line_id':1,'task_id':4,'mode':'split','sector_id':10,'user_id':13}])[0]
        self.assertEqual((result['sector_id'],result['user_id']),(10,13))
        self.assertEqual(result['pack_extra'],1.4)
        self.pairs=[(30,11),(30,12)]
        result=self.create([{'line_id':1,'task_id':4,'mode':'split','sector_id':10,'user_id':13}])[0]
        self.assertEqual((result['sector_id'],result['user_id']),(30,12))

    def test_onchange_sector_selects_responsible_of_that_sector(self):
        onchange=method('wizard/task_planning.py','AllocateTask','_change_sector',pl=pl)
        w=NS(line_id=self.line,sector_id=NS(id=10),user_id=12,mode='add')
        onchange([w]); self.assertEqual(w.user_id,13)
        w.sector_id=NS(id=30);onchange([w]);self.assertEqual(w.user_id,12)
        w.sector_id=False;onchange([w]);self.assertFalse(w.user_id)

    def test_no_balance_rejects_open(self):
        self.line._allocation_limit=lambda:0
        with self.assertRaisesRegex(UserError,'saldo disponible'):
            self.create([{'line_id':1,'mode':'add'}])

    def test_plan_preloads_saved_amount_not_document_balance(self):
        vals=self.create([{'line_id':1,'mode':'plan'}])[0]
        self.assertEqual((vals['pack_boxes'],vals['pack_extra']),(22,.4))
        self.assertNotIn('sector_id',vals)

    def test_release_uses_same_exact_defaults(self):
        create=create_method('wizard/task_planning.py','SelectReleaseLine',self.env)
        vals=create([{'task_id':4}])[0]
        self.assertEqual((vals['pack_boxes'],vals['pack_extra']),(9,1.4))
        self.assertEqual(calculate(NS(**vals),self.line,True),17.6)

    def test_edits_recalculate_without_resetting_entered_fields(self):
        vals=self.create([{'line_id':1,'mode':'add'}])[0]
        w=NS(**vals,unit='unidad',requires_serial=False,task_id=False,remaining=0,limit=17.6,allocated=22.4)
        compute=method('wizard/task_planning.py','AllocateTask','_pack_preview',packaging=NS(**ns),compact_quantity=logic.compact_quantity,loose_needed=logic.loose_needed)
        compute([w]);self.assertEqual(w.pack_total,17.6);self.assertEqual(w.pack_after_text,'0 unidades')
        w.pack_boxes=8;compute([w]);self.assertEqual(w.pack_total,15.8);self.assertEqual(w.pack_extra,1.4)
        self.assertEqual(w.pack_after_text,'1.8 unidades = 1 caja')
        w.pack_extra=0;compute([w]);self.assertEqual(w.pack_total,14.4)
        w.pack_boxes=10;compute([w]);self.assertEqual(w.pack_total,18);self.assertIn('supera',w.pack_error)
        self.assertIn('18 unidad',w.pack_entry_text);self.assertFalse(w.pack_after_text)

    def test_release_edit_total_and_remaining_update(self):
        row=NS(**create_method('wizard/task_planning.py','SelectReleaseLine',self.env)([{'task_id':4}])[0],
               available=17.6,include=True,unit='unidad',requires_serial=False)
        compute=method('wizard/task_planning.py','SelectReleaseLine','_packaging_summary',
                       packaging=NS(**ns),compact_quantity=logic.compact_quantity,
                       compact_breakdown=logic.compact_breakdown,loose_needed=logic.loose_needed)
        compute([row]);self.assertEqual(row.after_summary,'0 unidades')
        row.pack_boxes=8;compute([row])
        self.assertEqual(row.packaging_out,'15.8 unidades = 8 cajas + 1.4 unidades sueltas')
        self.assertEqual(row.after_summary,'1.8 unidades = 1 caja')
        row.pack_boxes=10;compute([row]);self.assertTrue(row.pack_error);self.assertFalse(row.after_summary)

    def test_explicit_zero_not_reinterpreted_as_full_balance(self):
        vals={'quantity':17.6,'pack_boxes':0,'pack_extra':0}
        ns['initialize'](vals,self.line,17.6)
        # Explicit values must remain as entered. Actual Odoo missing float fields default to zero.
        self.assertEqual(vals['pack_boxes'],0);self.assertEqual(vals['pack_extra'],0)
        self.assertNotIn('pack_plates',vals)

    def test_automatic_publication_and_shortage_use_first_sector(self):
        self.assertIn('choose_first',src('models/planning.py','PickOrder','action_publish'))
        transfer=src('wizard/planning.py','PickOperation','action_apply')
        self.assertIn('choose_first',transfer)
        self.assertIn('p != (t.sector_id.id, t.user_id.id)',transfer)

    def test_one_loose_input_per_form_and_assignment_layout(self):
        for file,rid in [('views/task_planning.xml','view_pick_allocate_wizard'),('views/planning.xml','view_pick_operation'),('views/task_planning.xml','view_pick_release_select')]:
            r=ET.parse(ROOT/file).find(f'.//record[@id="{rid}"]')
            self.assertEqual(len(r.findall('.//field[@name="pack_extra"]')),1)
        r=ET.parse(ROOT/'views/task_planning.xml').find('.//record[@id="view_pick_allocate_wizard"]')
        grid=r.find('.//div[@class="radis_assign_grid"]')
        self.assertIsNotNone(grid)
        for field in ('sector_id','user_id'):
            f=grid.find(f'.//field[@name="{field}"]')
            self.assertIn('required',f.attrib)
            self.assertNotEqual(f.get('placeholder'),'Automático')
        self.assertIsNotNone(grid.find('.//field[@name="assignment_warning"]'))

if __name__=='__main__':unittest.main()
