import importlib.util
from pathlib import Path
from copy import deepcopy
import unittest
spec=importlib.util.spec_from_file_location('pending_contract',Path(__file__).resolve().parents[1]/'models'/'pending_contract.py')
p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)

class PendingContract(unittest.TestCase):
    def setUp(self):
        self.row=dict(empresa='2',tipo_documento='FA',documento_id='000125',numero_documento='001-001-000000125',fecha='2026-12-14',bodega='ABS',bodega_destino='',codigo_cliente='00036',identificacion='123',destinatario='Cliente',direccion='Calle',ciudad='GYE',clave_documento='',destino_codigo=None,linea_id='0001',sku='0001',descripcion='Producto',unidad=None,requiere_serie=None,cantidad_documento=10.1234,cantidad_despachada=2.1,cantidad_pendiente=8.0234)
    def response(self,*rows): return dict(success=True,carga_completa=True,total_registros=len(rows),data=list(rows))
    def test_flat_grouping(self):
        r=dict(self.row,linea_id='0002',sku='0002')
        g=p.snapshot(self.response(self.row,r),'2'); self.assertEqual(len(g),1);self.assertEqual(len(next(iter(g.values()))),2)
    def test_warehouse_separate(self): self.assertEqual(len(p.snapshot(self.response(self.row,dict(self.row,bodega='CDT')),'2')),2)
    def test_empty_complete(self): self.assertEqual(p.snapshot(self.response(),'2'),{})
    def test_failure(self):
        for changes in (dict(success=False),dict(carga_completa=False),dict(total_registros=2),dict(data=None)):
            with self.subTest(changes=changes),self.assertRaises(ValueError): p.snapshot(dict(self.response(self.row),**changes),'2')
    def test_company_response_ignored(self):
        for value in ('TRANSCASH','3',2,None,''):
            with self.subTest(value=value):
                row=next(iter(p.snapshot(self.response(dict(self.row,empresa=value)),'2').values()))[0]
                self.assertEqual(row['empresa'],'2')
    def test_company_response_missing(self):
        r=dict(self.row); r.pop('empresa')
        row=next(iter(p.snapshot(self.response(r),'2').values()))[0]
        self.assertEqual(row['empresa'],'2')
    def test_duplicate(self):
        with self.assertRaises(ValueError): p.snapshot(self.response(self.row,self.row),'2')
    def test_header_mismatch(self):
        with self.assertRaises(ValueError): p.snapshot(self.response(self.row,dict(self.row,linea_id='X',destinatario='Otro')),'2')
    def test_preserve_leading_zero_and_precision(self):
        row=next(iter(p.snapshot(self.response(self.row),'2').values()))[0]
        self.assertEqual(row['sku'],'0001');self.assertEqual(row['codigo_cliente'],'00036');self.assertEqual(row['cantidad_pendiente'],8.0234)
        self.assertIsNone(row['requiere_serie'])
    def test_six_decimals(self):
        r=dict(self.row,cantidad_documento=10.123456,cantidad_despachada=2.1,cantidad_pendiente=8.023456)
        self.assertEqual(next(iter(p.snapshot(self.response(r),'2').values()))[0]['cantidad_pendiente'],8.023456)
        with self.assertRaises(ValueError): p.quantity(0.0000001)
    def test_invalid_quantities(self):
        for v in (0,-1,True,'NaN',8.02345,8):
            with self.subTest(v=v),self.assertRaises(ValueError): p.snapshot(self.response(dict(self.row,cantidad_pendiente=v)),'2')
    def test_no_transfers_yet(self):
        with self.assertRaises(ValueError): p.snapshot(self.response(dict(self.row,tipo_documento='TR',bodega_destino='CDT')),'2')
    def test_no_numeric_codes(self):
        with self.assertRaises(ValueError): p.snapshot(self.response(dict(self.row,sku=1)),'2')
    def test_invalid_serial(self):
        with self.assertRaises(ValueError): p.snapshot(self.response(dict(self.row,requiere_serie='false')),'2')
