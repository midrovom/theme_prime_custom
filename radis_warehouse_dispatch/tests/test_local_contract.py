import importlib.util
import pathlib
import unittest
from copy import deepcopy

spec=importlib.util.spec_from_file_location('local_logic',pathlib.Path(__file__).resolve().parents[1]/'models'/'logic.py')
logic=importlib.util.module_from_spec(spec); spec.loader.exec_module(logic)

class LocalContractTests(unittest.TestCase):
    def setUp(self):
        self.response={'estado':'confirmed','guia_id_externo':'G-1','lineas_guia':[{'linea_id_factura':'F-1','linea_id_guia':'L-12'},{'linea_id_factura':'F-2','linea_id_guia':'L-13'}]}
        self.detail={'empresa':'TC','bodega':'ABS','tipo_documento':'FA','documento_id':'F','numero_factura':'001-001-000000001','fecha':'2026-12-10','cliente':{'nombre':'Cliente','identificacion':'0123456789','codigo':'CL01','destino_codigo':'GYE','direccion':'Dirección','ciudad':'Guayaquil'},'productos':[{'linea_id':'F-1','sku':'SKU1','descripcion':'Piso','cantidad_facturada':12.345,'cantidad_despachada':2.1,'cantidad_pendiente':10.245,'requiere_serie':False,'unidad':'m2'}]}
    def test_exact_reference_map(self):
        self.assertEqual(logic.confirmed_references(self.response,['F-1','F-2']),('G-1',{'F-1':'L-12','F-2':'L-13'}))
    def test_mapping_cannot_invent_external(self):
        r=deepcopy(self.response);r.pop('guia_id_externo')
        with self.assertRaises(ValueError): logic.confirmed_references(r,['F-1','F-2'])
    def test_missing_line_rejected(self):
        r=deepcopy(self.response);r['lineas_guia'].pop()
        with self.assertRaises(ValueError): logic.confirmed_references(r,['F-1','F-2'])
    def test_duplicate_line_rejected(self):
        r=deepcopy(self.response);r['lineas_guia'][1]['linea_id_guia']='L-12'
        with self.assertRaises(ValueError): logic.confirmed_references(r,['F-1','F-2'])
    def test_pending_not_confirmed(self):
        r=deepcopy(self.response);r['estado']='pending'
        with self.assertRaises(ValueError): logic.confirmed_references(r,['F-1','F-2'])
    def test_fractional_unit(self):
        info=logic.invoice(self.detail,'TC','ABS','F')
        self.assertEqual(info['productos'][0]['cantidad_pendiente'],10.245)
        self.assertEqual(info['productos'][0]['unidad'],'m2')
        self.assertEqual(info['cliente']['codigo'],'CL01')
        self.assertEqual(info['cliente']['destino_codigo'],'GYE')
    def test_precision(self):
        self.assertEqual(logic.quantity('2.123','m2'),2.123)
        self.assertEqual(logic.quantity('2.123456','m2'),2.123456)
        with self.assertRaises(ValueError): logic.quantity('2.1234567','m2')
        self.assertEqual(logic.quantity('1.5','unidad'),1.5)
        with self.assertRaises(ValueError): logic.quantity('1.5','unidad',serial=True)
    def test_serial_measured_rejected(self):
        d=deepcopy(self.detail);d['productos'][0]['requiere_serie']=True
        with self.assertRaises(ValueError): logic.invoice(d,'TC','ABS','F')
    def test_fractional_balance(self):
        lines=logic.invoice(self.detail,'TC','ABS','F')['productos']
        picked=[dict(linea_id='F-1',sku='SKU1',cantidad=10.245,requiere_serie=False,unidad='m2',series=[])]
        self.assertEqual(logic.validate_picks(picked,lines,True),10.245)
        picked[0]['cantidad']=10.246
        with self.assertRaises(ValueError): logic.validate_picks(picked,lines,True)
    def test_unit_change_rejected(self):
        lines=logic.invoice(self.detail,'TC','ABS','F')['productos']
        picked=[dict(linea_id='F-1',sku='SKU1',cantidad=1,requiere_serie=False,unidad='unidad',series=[])]
        with self.assertRaises(ValueError): logic.validate_picks(picked,lines,True)
    def test_invalid_destination_code_type(self):
        d=deepcopy(self.detail);d['cliente']['destino_codigo']=123
        with self.assertRaises(ValueError): logic.invoice(d,'TC','ABS','F')

if __name__=='__main__': unittest.main(verbosity=2)
