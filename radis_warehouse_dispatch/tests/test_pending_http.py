import importlib.util
from pathlib import Path
import unittest
from unittest.mock import Mock

spec=importlib.util.spec_from_file_location('pending_http',Path(__file__).resolve().parents[1]/'models'/'pending_http.py')
p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)

class PendingHTTP(unittest.TestCase):
    base='https://erp.example/api/'
    endpoint='inventory_odoo/consulta_odoo/getdocumentospendientes'

    def test_registry_is_final_segment(self):
        self.assertEqual(p.request_url(self.base,self.endpoint,'2'),self.base+self.endpoint+'/2')

    def test_template(self):
        self.assertEqual(p.request_url(self.base,self.endpoint+'/{empresa}','003'),self.base+self.endpoint+'/003')

    def test_slashes(self):
        self.assertEqual(p.request_url(self.base.rstrip('/'),'/'+self.endpoint+'/','2'),self.base+self.endpoint+'/2')

    def test_existing_correct_registry(self):
        self.assertEqual(p.request_url(self.base,self.endpoint+'/2','2'),self.base+self.endpoint+'/2')

    def test_wrong_company_rejected(self):
        with self.assertRaises(ValueError): p.request_url(self.base,self.endpoint+'/5','2')

    def test_missing_registry(self):
        with self.assertRaises(ValueError): p.request_url(self.base,self.endpoint,' ')

    def test_request_headers_and_url(self):
        response=Mock(status_code=200)
        response.json.return_value={'success':True,'data':[]}
        get=Mock(return_value=response)
        self.assertEqual(p.fetch_pending(get,self.base,self.endpoint,'2','testuser','testpass'),response.json.return_value)
        get.assert_called_once_with(self.base+self.endpoint+'/2',headers={'Accept':'application/json','version':'1','framework':'PRUEBAS','userid':'testuser','password':'testpass','deviceid':'000000000000000','sessionid':'0'},timeout=60,allow_redirects=False)

    def test_http_error(self):
        get=Mock(return_value=Mock(status_code=500))
        with self.assertRaises(ValueError): p.fetch_pending(get,self.base,self.endpoint,'2','u','p')

    def test_no_credentials(self):
        get=Mock()
        with self.assertRaises(ValueError): p.fetch_pending(get,self.base,self.endpoint,'2','','p')
        get.assert_not_called()
