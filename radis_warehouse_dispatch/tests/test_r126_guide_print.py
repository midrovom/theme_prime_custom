"""Offline regression tests for the shared local/registered QWeb report."""
import ast
import base64
from decimal import Decimal
import importlib
import io
import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock
from xml.etree import ElementTree as ET

from test_r123_localities import contract
from test_local_preparation import src, UserError

ROOT=Path(__file__).resolve().parents[1]
layout=importlib.import_module(contract.__package__+'.guide_layout')
spec=importlib.util.spec_from_file_location('print_tools', ROOT/'report/print_tools.py')
graphics=importlib.util.module_from_spec(spec)
spec.loader.exec_module(graphics)


class PrintTests(unittest.TestCase):
    def line(self,qty='67.32',unit='m2',fs=(57.6,1.8,.36),mass=None):
        return layout.line_data('A','Cerámica',qty,unit,fs,mass)

    def test_exact_mixed_equivalence(self):
        row=self.line()
        self.assertEqual((row['total'],row['pallets'],row['boxes'],row['plates'],row['loose']),
                         ('67,32 m²','1','5','2','0'))
        self.assertEqual(json.loads(json.dumps(row)),row)

    def test_open_remainder_missing_vs_zero(self):
        row=self.line('17.600000',fs=('57.6','1.8',0))
        self.assertEqual((row['pallets'],row['boxes'],row['plates'],row['loose']),('0','9','—','1,4 m²'))
        self.assertEqual(self.line('0.000001')['loose'],'0,000001 m²')
        self.assertIsNone(self.line(0))

    def test_serials_and_absent_factors(self):
        f=layout.factors_for('unidad',True,dict(factor_caja=3),[10,3,1],.5)
        self.assertFalse(any(f))
        row=self.line('12','unidad',f)
        self.assertEqual(row['total'],'12,00 ud.')
        self.assertEqual({row[k] for k in ('pallets','boxes','plates','loose')},{'—'})

    def test_matching_and_ambiguity(self):
        doc={'documento_id':'A','bodega':'B','numero_documento':'001','identificacion':'123'}
        r=dict(doc,linea_id='L',sku='S')
        alt=[dict(r,**{key:'X'}) for key in doc]
        self.assertEqual(layout.source_index(alt+[None,[]],doc),{})
        self.assertEqual(layout.source_index([r]+alt,doc),{('L','S'):r})
        self.assertIsNone(layout.source_index([r,r],doc)[('L','S')])

    def test_fallback_for_older_guides(self):
        src_data=dict(factor_pallet=100,factor_caja=2)
        self.assertEqual(layout.factors_for('m2',False,src_data,[80,4,1],.25),(100,2,Decimal('.25')))
        self.assertEqual(layout.factors_for('m2',False,src_data,[80,4,1],.25,True),(80,4,1))
        self.assertEqual(layout.factors_for('m2',False,{},[70,2,.5]),(70,2,Decimal('.5')))
        self.assertEqual(layout.factors_for('pallet',False,src_data),(1,0,0))
        self.assertEqual(layout.factors_for('caja',False,src_data),(100,1,0))

    def test_partial_weight_and_units(self):
        weight=layout.weight_for(Decimal('20'),'m2',{'cantidad_pendiente':100,'peso_pendiente_kg':500})
        self.assertEqual(weight,100)
        self.assertIsNone(layout.weight_for(Decimal('200'),'m2',{'cantidad_pendiente':100,'peso_pendiente_kg':500}))
        self.assertEqual(layout.weight_for(Decimal('2'),'m2',{'peso_unitario_kg':'4.1'}),Decimal('8.2'))
        self.assertEqual(layout.weight_for(Decimal('5'),'kg',{}),5)
        rows=[self.line('20',mass=weight),self.line('2','unidad',(0,0,0))]
        self.assertEqual(layout.totals(rows),('20,00 m² · 2,00 ud.','100,00 kg (parcial)'))
        self.assertEqual(layout.totals(rows[1:])[1],'Sin dato')

    def test_optional_data_allowlist_and_conflicts(self):
        items=[dict(telefono_cliente='1',correo='prueba@example.org',token='privado'),
               dict(telefono_cliente='2',correo='prueba@example.org')]
        out=layout.supplementary(items)
        self.assertEqual(out['phone'],'')
        self.assertEqual(out['email'],'prueba@example.org')
        self.assertNotIn('privado',repr(out))

    def test_multipage_preserves_every_line_in_order(self):
        for n in (1,4,9,10,12,23,60,100):
            rows=[dict(self.line(),sku=str(i),description='REF '+('A'*i)) for i in range(n)]
            sheets=layout.pages(rows)
            self.assertEqual([r for part in sheets for r in part['rows']],rows)
            self.assertTrue(all(s['rows'] and s['count']==len(sheets) for s in sheets))
            self.assertEqual([s['index'] for s in sheets if s['last']],[len(sheets)])
        self.assertEqual(len(layout.pages([self.line()]*12)),2)
        self.assertEqual(len(layout.pages([self.line()]*4)),1)

    def test_template_and_actions(self):
        tree=ET.parse(ROOT/'report/guide.xml')
        for el in tree.iter():
            if el.tag in ('td','th','tr','table','tbody','thead','ul','ol','li','t'):
                self.assertNotIn('t-field',el.attrib)
        local=tree.find("template[@id='numbered_guide_document']/t")
        self.assertEqual(local.get('t-call'),'radis_warehouse_dispatch.guide_document')
        tags={e.get('t-out') for e in tree.find("template[@id='guide_document']").iter()}
        for key in ('pallets','boxes','plates','total','loose','sku','description'):
            self.assertIn("r['%s']"%key,tags)
        self.assertEqual(len(tree.findall(".//template[@id='manifest_document']//td/span[@t-field]")),5)
        for name in ('action_guide','action_numbered_guide'):
            self.assertEqual(tree.find(f"record[@id='{name}']/field[@name='paperformat_id']").get('ref'),'paperformat_dispatch_a4')
        self.assertIn('_assert_printable',src('report/report.py','GuideReport','_get_report_values'))
        self.assertIn('_assert_local_guides',src('report/report.py','NumberedGuideReport','_get_report_values'))
        self.assertIn('_printable',src('report/report.py','ManifestReport','_get_report_values'))

    def test_barcode_and_logo(self):
        from PIL import Image
        for key in [None,False,'1'*48,'1'*50,'1'*48+'x']:
            self.assertEqual(graphics.access_barcode(key),'')
        png=graphics.access_barcode('1234567890'*4+'123456789')
        raster=Image.open(io.BytesIO(base64.b64decode(png.split(',')[1])))
        self.assertEqual(raster.format,'PNG')
        self.assertGreater(raster.width,1000)
        self.assertEqual(raster.getextrema(),(0,255))
        self.assertTrue(graphics.reference_logo().startswith('data:image/jpeg;base64,'))

    def test_registration_does_not_imply_authorization(self):
        self.assertIn('COPIA LOCAL',layout.status('ready','authorized'))
        self.assertIn('Pendiente de autorización',layout.status('confirmed','pending'))
        self.assertEqual(layout.status('confirmed','authorized'),'AUTORIZADA')
        self.assertEqual(layout.status('confirmed','rejected'),'NO AUTORIZADA')
        self.assertEqual(layout.status('confirmed','cancelled'),'ANULADA')

    def test_reprint_only_reads_saved_rows(self):
        class Docs(list):
            ids=[8]
        fn=next(n for n in ast.parse((ROOT/'report/report.py').read_text()).body
                if isinstance(n,ast.FunctionDef) and n.name=='printable_values')
        ctx={'layout':layout,'UserError':UserError,'_':lambda msg:msg,'access_barcode':graphics.access_barcode,
             'reference_logo':graphics.reference_logo}
        exec(compile(ast.Module(body=[fn],type_ignores=[]),'report/report.py','exec'),ctx)
        stored=dict(rows=[self.line('67.32')],extra=layout.supplementary([]),civilart=False)
        doc=NS(id=8, state='ready',name='S',guide_number='001',erp_dispatch_id=False,
               payload={'guia_remision':{'localidad':{'codigo':'A'}}},electronic_state=False,
               guide_print_data=stored,authorized_at=False,access_key='1'*49,
               _guide_print_snapshot=Mock(return_value=stored))
        doc.sudo=lambda:doc
        saved=json.dumps(stored)
        report=ctx['printable_values'](Docs([doc]))
        self.assertEqual(report['copies'][8]['total'],'67,32 m²')
        self.assertEqual(saved,json.dumps(stored))
        doc._guide_print_snapshot.assert_not_called()
        doc.guide_print_data=False
        ctx['printable_values'](Docs([doc]))
        doc._guide_print_snapshot.assert_called_once_with(doc.payload,historical=True)

    def test_clean_install_forward_reference(self):
        data=ast.literal_eval((ROOT/'__manifest__.py').read_text())['data']
        self.assertLess(data.index('views/pending.xml'),data.index('views/wizards.xml'))
