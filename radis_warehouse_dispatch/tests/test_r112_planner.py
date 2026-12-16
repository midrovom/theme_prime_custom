"""R1.12 isolated regression checks, no Odoo registry or real users required."""
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
from xml.etree import ElementTree as ET
import unittest
from test_local_preparation import method, src, UserError
from test_packaging_r110 import logic

ROOT=Path(__file__).resolve().parents[1]
OP='radis_warehouse_dispatch.group_operator'
ADM='radis_warehouse_dispatch.group_admin'

class Users(list):
    @property
    def ids(self): return [u.id for u in self]
    def filtered(self, f): return Users(u for u in self if f(u))
    def sudo(self): return self
    def write(self, vals):
        for u in self: u.write(vals)

class PlannerTests(unittest.TestCase):
    def test_prefill_combination_roundtrip(self):
        for quantity, factors in [('179.28',(57.6,1.44,.36)),('179.403456',(57.6,1.44,.36)),('5.5',(0,1.44,0)),('10.123456',(0,0,0)),('0',(57.6,1.44,.36))]:
            p,b,l,extra=logic.decompose(quantity,factors)
            self.assertEqual(logic.conversion(p,b,l,extra,factors),Decimal(quantity))
        self.assertEqual(logic.decompose('179.28',(57.6,1.44,.36)),(3,4,2,Decimal('0')))
    def test_missing_or_bad_factors(self):
        self.assertEqual(logic.readable_packaging(50,(0,0,0)),'Sin equivalencias de embalaje')
        self.assertEqual(logic.decompose('5.5',(None,'bad',0)),(0,0,0,Decimal('5.5')))
        self.assertEqual(logic.readable_packaging(-1,(10,1,0)),'Cantidad no válida')
    def test_admin_candidate_filter_keeps_scope_and_excludes_portal(self):
        def u(id,active=True,share=False,companies=(2,),groups=()):
            return NS(id=id,active=active,share=share,company_ids=companies,groups_id=NS(ids=groups))
        users=Users([u(1,groups=(7,)),u(2),u(3,active=False),u(4,share=True),u(5,companies=(3,))])
        f=method('models/visual.py','VisualNode','_visual_eligible',OP=OP)
        self.assertEqual(f(NS(env=NS(company=2,ref=lambda _:NS(id=7))),NS(dispatch_user_ids=users)).ids,[1])
        self.assertEqual(f(NS(env=NS(company=2,ref=lambda _:NS(id=7))),NS(dispatch_user_ids=users),True).ids,[1,2])
    def test_activation_only_selected_untrained(self):
        users=Users([NS(id=1,groups_id=NS(ids=[7]),write=Mock()),NS(id=2,groups_id=NS(ids=[]),write=Mock()),NS(id=3,groups_id=NS(ids=[]),write=Mock())])
        require=Mock(); f=method('models/visual.py','VisualNode','_activate_selected_preparers',OP=OP,ADM=ADM,require=require,fields=NS(Command=NS(link=lambda i:(4,i))))
        model=NS(env=NS(ref=lambda _:NS(id=7)))
        with self.assertRaises(UserError): f(model,users,[9])
        f(model,users,[1,2]); users[0].write.assert_not_called();users[2].write.assert_not_called();users[1].write.assert_called_once_with({'groups_id':[(4,7)]})
        require.assert_called_with(model.env,ADM)
    def test_assignment_checks_before_activation(self):
        s=src('models/visual.py','VisualNode','dispatch_map_assign')
        self.assertLess(s.index('issubset(eligible.ids)'),s.index('_activate_selected_preparers'))
        self.assertLess(s.index('company_lock'),s.index('_activate_selected_preparers'))
        self.assertIn('include_untrained=edit',src('models/visual.py','VisualNode','dispatch_map_data'))
        self.assertIn('self._activate_selected_preparers(eligible, added)',src('models/visual.py','VisualNode','write'))
    def test_planning_and_release_show_equivalence_without_opening_wizard(self):
        for path,rid,names in [('views/pending.xml','view_pending_document_form',('pending_packaging',)),('views/planning.xml','view_pick_order_form',('pending_packaging','planned_packaging')),('views/task_planning.xml','view_pick_release_select',('packaging_available','packaging_out')),('views/dispatch.xml','view_dispatch_form',('outgoing_packaging',))]:
            r=ET.parse(ROOT/path).find(f'.//record[@id="{rid}"]')
            for name in names: self.assertIsNotNone(r.find(f'.//field[@name="{name}"]'))
        self.assertIn('packaging.initialize(',src('wizard/task_planning.py','AllocateTask','create'))
    def test_simple_menu_and_advanced_buttons_retained(self):
        m=ET.parse(ROOT/'views/menu.xml'); p=ET.parse(ROOT/'views/planning.xml');
        for name in ('menu_agendas','menu_analysis','menu_more'):
            self.assertIsNotNone(m.find(f'.//menuitem[@id="{name}"]'))
        for name in ('menu_ready','menu_confirmed'):
            self.assertEqual(m.find(f'.//menuitem[@id="{name}"]').get('groups'),'group_supervisor')
        r=p.find('.//record[@id="view_pick_order_form"]'); extra=r.find('.//page[@string="Otras acciones"]')
        for name in ('action_restore','action_close','action_close_pending','action_cancel_draft'):
            self.assertIsNotNone(extra.find(f'.//button[@name="{name}"]'))
        self.assertIsNotNone(r.find('.//header/button[@name="action_choose_release"]'))
