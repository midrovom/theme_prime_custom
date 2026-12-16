"""Pending-load and live preparation summary regression tests outside Odoo."""
import importlib.util
import sys
import types
import unittest
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace as NS
from xml.etree import ElementTree as ET
from test_local_preparation import method
from test_r119_quick_prepare import Record, Rows

ROOT=Path(__file__).resolve().parents[1]
pkg=types.ModuleType('radis_load_test_models');pkg.__path__=[str(ROOT/'models')]
sys.modules[pkg.__name__]=pkg
logic=importlib.import_module(pkg.__name__+'.load_overview_logic')
aging=importlib.import_module(pkg.__name__+'.aging_logic')


class FreightLogic(unittest.TestCase):
    def test_pending_not_sold_and_exact_pallets(self):
        mass,pallets=logic.line_load(179.28,'m2','no',{'cantidad_documento':1000,'factor_pallet':57.6,'peso_unitario_kg':20})
        self.assertEqual(mass,Decimal('3585.60'))
        self.assertEqual(pallets,3)
        self.assertEqual(logic.line_load(57.599999,'m2','no',{'factor_pallet':57.6})[1],0)
        self.assertEqual(logic.line_load(4.5,'pallet','no',{})[1],4)

    def test_weight_precedence_and_partial_dispatch(self):
        self.assertEqual(logic.line_load(5,'unidad','no',{'peso_pendiente_kg':10,'peso_unitario_kg':9},100)[0],Decimal(10))
        self.assertEqual(logic.line_load(25,'kg','no',{})[0],Decimal(25))
        self.assertEqual(logic.line_load(12,'m2','no',{'peso_kg_por_unidad_erp':2})[0],Decimal(24))
        self.assertEqual(logic.line_load(3,'unidad','no',{},Decimal('0.5'))[0],Decimal('1.5'))
        self.assertIsNone(logic.line_load(3,'m2','no',{'peso':100,'peso_kg':456})[0]) # ambiguous fields
        self.assertIsNone(logic.line_load(3,'m2','yes',{'factor_pallet':1})[1])
        self.assertIsNone(logic.line_load(3,'m2','unknown',{'factor_pallet':1})[1])

    def test_invalid_optional_data_can_never_break_list(self):
        for value in ('',None,float('nan'),-1,True,'bad','Infinity',0):
            with self.subTest(value=value):
                self.assertEqual(logic.line_load(2,'m2','no',{'peso_pendiente_kg':value,'factor_pallet':value}), (None,None))
        self.assertEqual(logic.line_load(-1,'kg','no',{}),(None,None))
        self.assertEqual(logic.line_load(5,'kg','no',None),(Decimal(5),None))

    def test_partial_metrics_and_no_combining_different_rows(self):
        a=logic.line_load(100,'m2','no',{'factor_pallet':57.6,'peso_unitario_kg':10})
        b=logic.line_load(30,'m2','no',{'factor_pallet':57.6})
        c=logic.line_load(10,'unidad','no',{})
        sumdata=logic.totals([a,b,c])
        self.assertEqual(sumdata['weight'],Decimal(1000))
        self.assertEqual(sumdata['pallets'],1)
        self.assertEqual((sumdata['known_weight'],sumdata['missing_weight'],sumdata['missing_pallets']),(1,2,1))
        self.assertEqual(logic.format_mass(Decimal('1234.5678')),'1.234,568 kg')
        self.assertEqual(logic.format_mass(Decimal('1000')),'1.000 kg')

    def test_empty_and_unknown_not_zero_total(self):
        data=logic.totals([(None,None),(None,None)])
        self.assertEqual(data['known_weight'],0)
        self.assertEqual(data['known_pallets'],0)
        self.assertEqual(data['missing_weight'],2)


class FreightModel(unittest.TestCase):
    def setUp(self):
        self.compute=method('models/load_overview.py','PendingFreight','_compute_pending_freight',
                            line_load=logic.line_load,totals=logic.totals,format_mass=logic.format_mass,
                            positive_mass=logic.positive_mass)
        self.company=NS(id=2)
        self.category=NS(id=1)
        self.kg=NS(id=1,category_id=self.category)
        self.m2=NS(id=2)
        self.unit=NS(id=3)
        self.meter=NS(id=4)
        self.weight_uom=NS(category_id=self.category,_compute_quantity=lambda n,to,round:n*0.45359237)
        class Env(dict):
            def ref(self,key,raise_if_not_found=False):
                return self.refs.get(key)
        self.env=Env({'product.template':NS(_get_weight_uom_id_from_ir_config_parameter=lambda:self.weight_uom)})
        self.env.refs={'uom.product_uom_kgm':self.kg,'uom.uom_square_meter':self.m2,
                       'uom.product_uom_unit':self.unit,'uom.product_uom_meter':self.meter}

    def line(self,qty,unit,source=None,product=None,sku='A',serial='no'):
        return Record(pending=qty,unit=unit,source_data=source,product_id=product,sku=sku,serial_status=serial)

    def product(self,uom,weight=10,company=None,code='A'):
        return NS(uom_id=uom,weight=weight,active=True,default_code=code,company_id=company or self.company)

    def run_doc(self,lines):
        doc=Record(company_id=self.company,line_ids=Rows(lines))
        docs=Rows([doc]);docs.env=self.env
        self.compute(docs)
        return doc

    def test_matched_product_lb_to_kg_and_explicit_weight(self):
        doc=self.run_doc([self.line(2,'unidad',{},self.product(self.unit)),
                          self.line(40,'m2',{'peso_pendiente_kg':100,'factor_pallet':20})])
        self.assertEqual(doc.pending_weight_summary,'109,072 kg')
        self.assertEqual(doc.pending_pallet_summary,'2 · parcial')
        self.assertEqual(doc.pending_weight_missing,0)

    def test_uom_mismatch_and_foreign_product_not_used(self):
        doc=self.run_doc([self.line(5,'m2',{},self.product(self.unit)),
                          self.line(2,'unidad',{},self.product(self.unit,company=NS(id=99))),
                          self.line(5,'kg',None)])
        self.assertEqual(doc.pending_weight_summary,'5 kg · parcial')
        self.assertEqual(doc.pending_weight_missing,2)
        self.assertEqual(doc.pending_pallet_summary,'Sin factor')

    def test_blank_unit_exact_link_and_missing_weight_method(self):
        doc=self.run_doc([self.line(2,'',None,self.product(self.kg))])
        self.assertEqual(doc.pending_weight_summary,'2 kg')
        self.env['product.template']=NS()
        doc=self.run_doc([self.line(2,'unidad',{},self.product(self.unit))])
        self.assertEqual(doc.pending_weight_summary,'Sin dato')
        self.assertEqual(doc.pending_weight_missing,1)

    def test_all_unknown_weight_and_pallets_clear_labels(self):
        doc=self.run_doc([self.line(100,'m2')])
        self.assertEqual(doc.pending_weight_summary,'Sin dato')
        self.assertEqual(doc.pending_pallet_summary,'Sin factor')

    def test_no_unrelated_search_or_raw_json_exposure(self):
        text=(ROOT/'models/load_overview.py').read_text()
        self.assertNotIn('.search(',text)
        self.assertIn('doc.line_ids.sudo()',text)
        # No access changes and only computed display fields in the pending view.
        xml=(ROOT/'views/pending.xml').read_text()
        self.assertNotIn('source_data',xml)


class ScheduleOverview(unittest.TestCase):
    def setUp(self):
        self.day=date(2026,12,16)
        self.next=date(2026,12,19)
        self.old=date(2026,12,14)

    def task(self,priority,day,remaining=20,deferred=False,assigned=20):
        return dict(priority=priority,scheduled_start=day,remaining=remaining,
                    deferred=deferred,assigned=assigned)

    def test_actual_tasks_override_general_default(self):
        summary=logic.preparation_scope('active','0',self.day,[
            self.task('1',self.day),self.task('2',self.next),
            self.task('2',self.old,remaining=0),
            self.task('2',self.old,deferred=True)])
        self.assertEqual(summary,dict(priority='2',start=self.day,end=self.next,undated=False,scope='pending'))

    def test_deferred_and_done_and_draft(self):
        s=logic.preparation_scope('active','0',self.day,[self.task('2',self.old,deferred=True)])
        self.assertEqual((s['scope'],s['priority'],s['start']),('deferred','2',self.old))
        s=logic.preparation_scope('active','0',self.day,[self.task('1',self.old,remaining=0)])
        self.assertEqual((s['scope'],s['priority']),('done','1'))
        s=logic.preparation_scope('draft','1',self.day,[])
        self.assertEqual((s['scope'],s['start'],s['priority']),('draft',self.day,'1'))

    def test_undated_and_completed_not_late(self):
        s=logic.preparation_scope('active','0',self.day,[self.task('1',False),self.task('2',self.next)])
        self.assertEqual((s['start'],s['end'],s['undated']),(self.next,self.next,True))
        s=logic.preparation_scope('closed','0',self.day,[self.task('2',self.old)])
        self.assertEqual(s['scope'],'done')

    def test_production_computes_and_formats_range(self):
        compute=method('models/load_overview.py','PreparationOverview','_compute_preparation_overview',
                       preparation_scope=logic.preparation_scope)
        display=method('models/load_overview.py','PreparationOverview','_compute_preparation_display',
                       local_today=lambda:self.day,schedule_bucket=aging.schedule_bucket)
        order=Record(state='active',priority='0',scheduled_start=self.day,planned_date=False,
                     task_ids=Rows([Record(**self.task('2',self.next)),Record(**self.task('1',self.old))]))
        compute([order]);display([order])
        self.assertEqual(order.preparation_priority,'2')
        self.assertEqual(order.preparation_date_summary,'14/12/2026 – 19/12/2026')
        self.assertEqual(order.preparation_schedule_status,'late')
        order.task_ids[1].remaining=0
        compute([order]);display([order])
        self.assertEqual(order.preparation_date_summary,'19/12/2026')
        self.assertEqual(order.preparation_schedule_status,'future')
        order.task_ids[0].remaining=0
        compute([order]);display([order])
        self.assertEqual(order.preparation_schedule_status,'done')

    def test_fields_on_all_views(self):
        for filename,xmlid,fields in [
            ('mobile.xml','view_pick_order_kanban',('preparation_priority','preparation_date_summary')),
            ('planning.xml','view_pick_order_list',('preparation_priority','preparation_date_summary')),
            ('planning.xml','view_pick_order_form',('preparation_priority','preparation_date_summary')),
            ('pending.xml','view_pending_document_list',('pending_weight_summary','pending_pallet_summary')),
            ('pending.xml','view_pending_document_kanban',('pending_weight_summary','pending_pallet_summary')),
            ('pending.xml','view_pending_document_form',('pending_weight_summary','pending_pallet_summary')),
        ]:
            view=ET.parse(ROOT/'views'/filename).find(f'.//record[@id="{xmlid}"]')
            for field in fields:
                self.assertIsNotNone(view.find(f'.//field[@name="{field}"]'),(xmlid,field))
