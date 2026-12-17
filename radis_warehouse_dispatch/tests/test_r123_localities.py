"""Read-only locale synchronization and existing guide gate regression tests."""
import importlib
import sys
import types
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
from xml.etree import ElementTree as ET
from test_local_preparation import method, src, UserError

ROOT=Path(__file__).resolve().parents[1]
pkg=types.ModuleType('radis_locality_test_models');pkg.__path__=[str(ROOT/'models')]
sys.modules[pkg.__name__]=pkg
contract=importlib.import_module(pkg.__name__+'.locality_contract')
http=importlib.import_module(pkg.__name__+'.locality_http')
logic=importlib.import_module(pkg.__name__+'.logic')

class LocalityTests(unittest.TestCase):
    def payload(self,rows):
        return {'success':True,'carga_completa':True,'total_registros':len(rows),'data':rows}
    def row(self,**kwargs):
        return dict({'codigo':'001','nombre':'Guayaquil','direccion':'Bodega','establecimiento':'001','punto_emision':'005','ambiente':'2'},**kwargs)

    def test_full_catalogue(self):
        rows=contract.snapshot(self.payload([self.row(),self.row(codigo='0002',nombre='Durán',activo=False)]))
        self.assertEqual(rows[0]['name'],'001 — Guayaquil (001-005)')
        self.assertEqual(rows[0]['establishment'],'001')
        self.assertEqual(rows[0]['emission_point'],'005')
        self.assertEqual(rows[1]['code'],'0002')
        self.assertFalse(rows[1]['active'])
        self.assertNotIn('ultimo_secuencial',rows[0])
        self.assertEqual(contract.snapshot(self.payload([])),[])
        self.assertFalse(contract.snapshot(self.payload([{'codigo':'03','nombre':'Localidad sin dirección'}]))[0]['origin'])

    def test_reject_partial_duplicate_or_bad_codes(self):
        for payload in ({'success':True,'data':[]},dict(self.payload([]),total_registros=1),
                        dict(self.payload([]),success=False),self.payload([self.row(),self.row()]),
                        self.payload([self.row(codigo=1)]),self.payload([self.row(punto_emision=5)]),
                        self.payload([self.row(activo='N')]),self.payload([self.row(ambiente='3')])):
            with self.subTest(payload=payload),self.assertRaises(ValueError):
                contract.snapshot(payload)

    def test_get_url_and_headers(self):
        base='https://erp.example/api/'
        endpoint='inventory_odoo/consulta_odoo/getlocalidades'
        self.assertEqual(http.request_url(base,endpoint,'002'),base+endpoint+'/002')
        self.assertEqual(http.request_url(base,endpoint+'/{empresa}','002'),base+endpoint+'/002')
        self.assertEqual(http.request_url(base,endpoint+'/002','002'),base+endpoint+'/002')
        self.assertEqual(http.request_url(base,'catalogos/localidades/{empresa}','002','otro_nombre'),base+'catalogos/localidades/002')
        with self.assertRaises(ValueError):http.request_url(base,endpoint+'/003','002')
        with self.assertRaises(ValueError):http.request_url('https://user:secret@erp.example',endpoint,'002')
        response=Mock(status_code=200);response.json.return_value=self.payload([])
        get=Mock(return_value=response)
        self.assertEqual(http.fetch_localities(get,base,endpoint,'002','demo','demo'),self.payload([]))
        self.assertEqual(get.call_args.args[0],base+endpoint+'/002')
        self.assertFalse(get.call_args.kwargs['allow_redirects'])
        self.assertEqual(get.call_args.kwargs['headers']['userid'],'demo')
        with self.assertRaises(ValueError):http.fetch_localities(Mock(return_value=Mock(status_code=302)),base,endpoint,'002','demo','demo')

    def test_selection_respects_company_and_catalogue(self):
        class AccessError(Exception): pass
        fn=method('wizard/operations.py','BatchWizard','_selected_locality_code',logic=logic,
                  validated=lambda f,*args:f(*args),AccessError=AccessError)
        company=NS(id=1,company_registry='002')
        cfg=NS(locality_last_sync='now',locality_sync_registry='002')
        catalog=NS(_active_catalog=Mock(return_value=[1]))
        class Env(dict):pass
        env=Env({'radis.dispatch.locality':catalog});env.company=company
        empty=type('Empty',(),{'code':False,'__bool__':lambda s:False})()
        r=NS(ensure_one=Mock(),company_id=company,env=env,locality_id=empty,locality_code_input='',erp_locality_id=NS(code='001',active=True,company_id=company,company_code='002',check_access=Mock()),_catalog_config=Mock(return_value=cfg))
        self.assertEqual(fn(r),'001')
        r.erp_locality_id.active=False
        with self.assertRaises(UserError):fn(r)
        r.erp_locality_id.active=True;r.erp_locality_id.company_code='003'
        with self.assertRaises(UserError):fn(r)
        r.erp_locality_id=empty;r.locality_code_input='002';catalog._active_catalog.return_value=[]
        with self.assertRaises(UserError):fn(r)
        r._catalog_config.return_value=False
        self.assertEqual(fn(r),'002') # explicitly legacy/offline before initial sync

    def test_read_only_get_separate_from_confirmation(self):
        sync=src('models/locality.py','LocalityConfig','_sync_localities')
        self.assertIn('locality_contract.snapshot(response)',sync)
        self.assertLess(sync.index('locality_contract.snapshot(response)'),sync.index('record.write(vals)'))
        self.assertIn("('type', '=', 'get')",sync)
        self.assertNotIn('api_ready',sync)
        self.assertNotIn('._request(',sync)
        action=src('wizard/operations.py','BatchWizard','action_localities')
        self.assertNotIn('self._cfg()',action)
        self.assertNotIn('._request(',action)
        validate=src('models/config.py','ERPConfig','action_validate_services')
        self.assertIn("endpoint == 'localidades'",validate)
        final=src('wizard/operations.py','BatchWizard','_locality')
        self.assertIn("cfg._request('guias/ultima'",final)
        self.assertIn('validated(logic.locality',final)
        workflow=src('wizard/workflow.py','TransportWorkflow','_check_local_transport')
        self.assertNotIn('._request(',workflow)
        self.assertIn('_selected_locality_code()',workflow)

    def test_views_are_read_only_and_locality_selector(self):
        root=ET.parse(ROOT/'views/wizards.xml')
        select=root.find(".//field[@name='erp_locality_id']")
        self.assertIsNotNone(select)
        self.assertIn("('company_id','=',company_id)",select.get('domain'))
        self.assertIn("('active','=',True)",select.get('domain'))
        self.assertIsNotNone(root.find(".//button[@name='action_localities']"))
        self.assertIn('group_supervisor,1,0,0,0',next(line for line in (ROOT/'security/ir.model.access.csv').read_text().splitlines() if line.startswith('access_dispatch_locality_supervisor,')))
