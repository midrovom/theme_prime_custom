import importlib.util
import pathlib
import unittest

spec=importlib.util.spec_from_file_location('api_contract',pathlib.Path(__file__).resolve().parents[1]/'models'/'api_contract.py')
ac=importlib.util.module_from_spec(spec);spec.loader.exec_module(ac)

class AdapterTests(unittest.TestCase):
    def test_explicit_body(self):
        def call_api(name, method='get', company_id=None, payload=None):
            return name,method,company_id,payload
        payload={'empresa':'T','idempotencia':'x'}
        kw=ac.call_kwargs(call_api,2,'payload',payload)
        self.assertEqual(call_api('test',**kw),('test','post',2,payload))
    def test_unknown_signature(self):
        def call_api(name,method='get',company_id=None): pass
        with self.assertRaises(ValueError): ac.call_kwargs(call_api,2,'payload',{})
    def test_no_call_when_binding_fails(self):
        calls=[]
        def call_api(name,method='get',company_id=None): calls.append(name)
        with self.assertRaises(ValueError): ac.call_kwargs(call_api,2,'payload',{})
        self.assertEqual(calls,[])
    def test_invalid_arg(self):
        for arg in (None,'','company_id','method','a-b','name','self'):
            with self.assertRaises(ValueError): ac.validate_mapping(ac.DEFAULT_NAMES,arg)
    def test_names_complete_unique(self):
        ac.validate_mapping(ac.DEFAULT_NAMES,'payload')
        with self.assertRaises(ValueError): ac.validate_mapping({},'payload')
        duplicate={k:'same' for k in ac.DEFAULT_NAMES}
        with self.assertRaises(ValueError): ac.validate_mapping(duplicate,'payload')
    def test_direct(self):
        self.assertEqual(ac.unwrap({'estado':'confirmed'}),{'estado':'confirmed'})
    def test_wrapped(self):
        self.assertEqual(ac.unwrap({'success':True,'data':{'ok':True}}),{'ok':True})
    def test_wrapped_without_success(self):
        self.assertEqual(ac.unwrap({'data':{'ok':True}}),{'ok':True})
    def test_errors(self):
        for resp in (None,[],{'success':False,'data':{'ok':True}},{'success':True,'data':[]},{'success':1,'data':{}},{'success':True}):
            with self.assertRaises(ValueError): ac.unwrap(resp)
    def test_exact_match(self):
        self.assertTrue(ac.exact_guide_match('001-001-000001234','001-001-000000002','001-001-000001234','001-001-000000002'))
    def test_identity_mismatch(self):
        self.assertFalse(ac.exact_guide_match('G1','F1','G1','F2'))
        self.assertFalse(ac.exact_guide_match('G1','F1','G2','F1'))
        self.assertFalse(ac.exact_guide_match('G1','', 'G1',''))

if __name__=='__main__': unittest.main(verbosity=2)
