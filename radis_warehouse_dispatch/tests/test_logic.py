import datetime
import importlib.util
import pathlib
import unittest
from copy import deepcopy

spec=importlib.util.spec_from_file_location('dispatch_logic',pathlib.Path(__file__).resolve().parents[1]/'models'/'logic.py')
logic=importlib.util.module_from_spec(spec); spec.loader.exec_module(logic)


class LogicTests(unittest.TestCase):
    def setUp(self):
        self.current=[dict(linea_id='1',sku='A',cantidad_pendiente=4,requiere_serie=True),dict(linea_id='2',sku='B',cantidad_pendiente=3,requiere_serie=False)]
        self.picks=[dict(linea_id='1',sku='A',cantidad=2,requiere_serie=True,series=['S1','S2']),dict(linea_id='2',sku='B',cantidad=1,requiere_serie=False,series=[])]
        self.detail=dict(empresa='T',bodega='ABS',tipo_documento='FA',documento_id='D1',numero_factura='001-001-000000001',fecha='2026-12-10',clave_factura='0'*49,
                         cliente=dict(nombre='Cliente',identificacion='123',direccion='Calle',ciudad='GYE'),
                         productos=[dict(linea_id='1',sku='A',descripcion='A',cantidad_facturada=5,cantidad_despachada=1,cantidad_pendiente=4,requiere_serie=True)])
    def test_partial(self): self.assertEqual(logic.validate_picks(self.picks,self.current,True),3)
    def test_exact(self):
        p=deepcopy(self.picks);p[0]['cantidad']=4;p[0]['series']=['S1','S2','S3','S4'];self.assertEqual(logic.validate_picks(p,self.current),5)
    def test_over(self):
        p=deepcopy(self.picks);p[0]['cantidad']=5
        with self.assertRaises(ValueError): logic.validate_picks(p,self.current)
    def test_pending_changed(self):
        cur=deepcopy(self.current);cur[0]['cantidad_pendiente']=1
        with self.assertRaises(ValueError): logic.validate_picks(self.picks,cur)
    def test_negative(self):
        with self.assertRaises(ValueError): logic.quantity(-1)
    def test_invalid_quantities(self):
        for q in (0.0000001,True,'NaN','Infinity','bad',None,2147483648):
            with self.subTest(q=q),self.assertRaises(ValueError): logic.quantity(q)
    def test_six_decimals(self):
        for unit in logic.UNITS: self.assertEqual(logic.quantity(12.345678,unit),12.345678)
        self.assertRaises(ValueError,logic.quantity,1.000001,'unidad',True)
        self.assertRaises(ValueError,logic.quantity,1.0000001,'m2')
    def test_duplicate_serial(self):
        p=deepcopy(self.picks);p[0]['series']=['S1','S1']
        with self.assertRaises(ValueError): logic.validate_picks(p,self.current)
    def test_serial_count(self):
        p=deepcopy(self.picks);p[0]['series']=['S1']
        with self.assertRaises(ValueError): logic.validate_picks(p,self.current)
    def test_nonserial_no_serials(self):
        p=deepcopy(self.picks);p[1]['series']=['S3']
        with self.assertRaises(ValueError): logic.validate_picks(p,self.current)
    def test_no_empty(self):
        with self.assertRaises(ValueError): logic.validate_picks([],self.current,True)
    def test_line_changed(self):
        cur=deepcopy(self.current);cur[0]['sku']='OTHER'
        with self.assertRaises(ValueError): logic.validate_picks(self.picks,cur)
    def test_duplicate_across_lines(self):
        cur=deepcopy(self.current);cur[1]['requiere_serie']=True
        p=deepcopy(self.picks);p[1]['requiere_serie']=True;p[1]['series']=['S1']
        with self.assertRaises(ValueError): logic.validate_picks(p,cur)
    def test_valid_invoice(self): self.assertEqual(logic.invoice(self.detail,'T','ABS','D1')['productos'][0]['cantidad_pendiente'],4)
    def test_cross_warehouse(self):
        with self.assertRaises(ValueError): logic.invoice(self.detail,'T','CDT','D1')
    def test_duplicate_lines(self):
        detail=deepcopy(self.detail);detail['productos']*=2
        with self.assertRaises(ValueError): logic.invoice(detail,'T','ABS','D1')
    def test_inconsistent_pending(self):
        detail=deepcopy(self.detail);detail['productos'][0]['cantidad_pendiente']=5
        with self.assertRaises(ValueError): logic.invoice(detail,'T','ABS','D1')
    def test_bool_serial_flag(self):
        detail=deepcopy(self.detail);detail['productos'][0]['requiere_serie']='S'
        with self.assertRaises(ValueError): logic.invoice(detail,'T','ABS','D1')
    def test_access_key_known(self):
        # Independent expected check digit calculated from the 48-digit base.
        date=datetime.date(2026,12,10)
        k=logic.access_key(date,'0990000000001','1','001','005','000012581','12345678')
        self.assertEqual(k,'1012202606099000000000110010050000125811234567818')
        self.assertEqual(len(k),49)
    def test_key_checks(self):
        for sequence in ('000000000','1','00000000X'):
            with self.subTest(sequence=sequence),self.assertRaises(ValueError): logic.access_key(datetime.date(2026,12,10),'0990000000001','1','001','005',sequence,'12345678')
    def test_code_stable(self):
        code=logic.numeric_code('11111111-1111-4111-8111-111111111111'); self.assertEqual(code,logic.numeric_code('11111111-1111-4111-8111-111111111111'));self.assertEqual(len(code),8)
    def test_locality(self):
        l=dict(empresa='T',codigo='L1',nombre='GYE',ruc='0990000000001',razon_social='T',establecimiento='001',punto_emision='005',ambiente='1',direccion='Origen',ultimo_secuencial='000000000')
        self.assertEqual(logic.locality(l,'T','L1')['ultimo_secuencial'],'000000000')
        with self.assertRaises(ValueError): logic.locality(l,'T','L2')
        l['punto_emision']=5
        with self.assertRaises(ValueError): logic.locality(l,'T','L1')


if __name__=='__main__': unittest.main(verbosity=2)
