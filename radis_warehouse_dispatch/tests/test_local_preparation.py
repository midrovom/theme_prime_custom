"""Executable isolated method tests and static call-site guards; no Odoo runtime."""
import ast
import importlib.util
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('api_contract',ROOT/'models/api_contract.py')
api_contract=importlib.util.module_from_spec(spec);spec.loader.exec_module(api_contract)
class UserError(Exception): pass

def node(file, cls, method):
    t=ast.parse((ROOT/file).read_text())
    c=next(x for x in t.body if isinstance(x,ast.ClassDef) and x.name==cls)
    return next(x for x in c.body if isinstance(x,ast.FunctionDef) and x.name==method)

def method(file,cls,name,**globs):
    n=node(file,cls,name);n.decorator_list=[]
    g={'UserError':UserError,'_':lambda s:s,'api_contract':api_contract,**globs}
    exec(compile(ast.Module(body=[n],type_ignores=[]),file,'exec'),g)
    return g[name]

def src(file,cls,name): return ast.unparse(node(file,cls,name))

class LocalPreparationTests(unittest.TestCase):
    def detail(self):
        self.cfg=NS(company_code='2'); self.control=NS(code='ABS',_dispatch_check=Mock()); self.local=Mock(return_value={'local':True})
        self.remote=Mock(return_value={'remote':True}); self.record=NS(ensure_one=Mock(),company_code='2',company_id=2,control_id=self.control,document_id='01',_identity=Mock(return_value={'documento_id':'01'}),_cfg=Mock(return_value=NS(_request=self.remote)),_check_snapshot_after_exit=Mock(),env={'radis.dispatch.config':NS(_pending_config=Mock(return_value=self.cfg)),'radis.dispatch.pending.document':NS(_detail_for=self.local)})
        return method('models/dispatch.py','Dispatch','_detail',validated=lambda fn,data,*args:data,logic=NS(invoice=None))
    def test_detail_without_post(self):
        f=self.detail(); self.assertEqual(f(self.record),{'local':True}); self.remote.assert_not_called();self.record._cfg.assert_not_called();self.control._dispatch_check.assert_called_once();self.local.assert_called_once_with(self.control,'01')
    def test_final_detail_uses_erp_without_cache(self):
        f=self.detail(); self.assertEqual(f(self.record,live=True),{'remote':True});self.local.assert_not_called();self.remote.assert_called_once_with('facturas/detalle',{'documento_id':'01'})
    def test_local_company_guard(self):
        f=self.detail();self.cfg.company_code='3'
        with self.assertRaises(UserError): f(self.record)
        self.local.assert_not_called();self.remote.assert_not_called()
    def test_local_refresh_cannot_claim_serial_validation(self):
        f=method('models/dispatch.py','Dispatch','_refresh'); r=NS(ensure_one=Mock(),_detail=Mock())
        with self.assertRaises(UserError): f(r,verify_serials=True)
        r._detail.assert_not_called()
    def test_stale_after_confirmed_exit(self):
        f=method('models/dispatch.py','Dispatch','_check_snapshot_after_exit');q=Mock(return_value=1);r=NS(sudo=lambda:NS(search_count=q));control=NS(company_id=NS(id=2),id=8,code='CDT')
        with self.assertRaises(UserError): f(r,NS(pending_last_sync='2026-12-14 10:00:00'),control,'01')
        self.assertIn(('confirmed_at','>=','2026-12-14 10:00:00'),q.call_args.args[0]);q.return_value=0;f(r,NS(pending_last_sync='2026-12-14 10:00:01'),control,'01')
    def test_final_gate_disabled_does_not_touch_api(self):
        f=method('models/config.py','ERPConfig','_check_final_services');r=NS(ensure_one=Mock(),api_ready=False,_api_record=Mock())
        with self.assertRaises(UserError): f(r)
        r._api_record.assert_not_called()
    def test_final_services_only_required_and_serial_conditional(self):
        f=method('models/config.py','ERPConfig','_check_final_services'); calls=[]
        def call_api(name,method='get',company_id=None,payload=None): calls.append(name)
        admin=NS(call_api=call_api);records=Mock(side_effect=lambda e:(admin,e));r=NS(ensure_one=Mock(),api_ready=True,_api_record=records,_post_method=lambda a:a.call_api,company_id=NS(id=2),payload_argument='payload')
        f(r); self.assertEqual([x.args[0] for x in records.call_args_list],['facturas/detalle','guias/ultima','guias/reservar','despachos/confirmar','despachos/estado']);self.assertEqual(calls,[])
        records.reset_mock(); f(r,True);self.assertEqual(records.call_args_list[-1].args[0],'series/validar');self.assertEqual(calls,[])
    def test_missing_adapter_reports_user_error(self):
        f=method('models/config.py','ERPConfig','_post_method')
        with self.assertRaisesRegex(UserError,'call_api'): f(None,NS())
    def test_preparation_calls_never_use_post_directly(self):
        for file,cls,names in [('models/dispatch.py','Dispatch',['_start','action_refresh','action_ready']),('models/planning.py','PickOrder',['action_publish','_cached_detail','_check_cached','action_release']),('wizard/planning.py','PickOperation',['action_apply']),('wizard/operations.py','PickWizard',['action_save_qty','action_scan'])]:
            for name in names:
                s=src(file,cls,name)
                for forbidden in ('._request(', '._cfg(', '._verify_serial(', 'live=True','verify_serials=True'):
                    self.assertNotIn(forbidden,s,(file,name,forbidden))
    def test_final_queue_checks_services_before_send_and_live_before_reserve(self):
        s=src('models/numbered_guide.py','NumberedDispatch','action_send_generated')
        self.assertLess(s.index('._check_final_services('),s.index("'state': 'queued'"))
        self.assertIn('numbered=True',s)
        s=src('models/batch.py','DispatchProcessing','_process_step')
        self.assertLess(s.index('._check_final_services('),s.index('._refresh(complete=True, verify_serials=True, live=True)'));self.assertLess(s.index('._refresh(complete=True, verify_serials=True, live=True)'),s.index('._reserve()'))
    def test_manual_locality_resolved_by_get_when_requested(self):
        f=method('wizard/operations.py','BatchWizard','action_last',SUP='supervisor',require=Mock(),open_wizard=lambda r:r)
        cfg=NS(_request=Mock())
        class Env(dict):
            company='2'
        env=Env({'radis.dispatch.config':NS(_locality_config=Mock(return_value=cfg))})
        r=NS(env=env,ensure_one=Mock(),check_access=Mock(),_selected_locality_code=Mock(return_value='001'),
             _fresh_locality=Mock())
        self.assertIs(f(r),r)
        r._fresh_locality.assert_called_once_with(cfg,'001')
        cfg._request.assert_not_called()
