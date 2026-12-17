"""Local, deterministic tests. SQL allocator uses a SQLite compatibility adapter.
These exercise production methods without requiring an Odoo registry or a real ERP."""
import importlib
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager, nullcontext
from datetime import date, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
from xml.etree import ElementTree as ET
from zoneinfo import ZoneInfo
from test_local_preparation import method, src, UserError
from test_r123_localities import contract, logic

numbers = importlib.import_module(contract.__package__+'.guide_numbers')
ROOT = Path(__file__).resolve().parents[1]
WIZ='wizard/operations.py'
GUIDE='models/numbered_guide.py'
BATCH='models/batch.py'
COMPANY=NS(id=1, company_registry='002', vat='EC0990000000001', name='Empresa de prueba')
CBA={'codigo':'CBA','nombre':'001-001 Transcash Av. Machala',
     'direccion':'Av. Machala y Clemente Ballen','establecimiento':'001',
     'punto_emision':'001','ambiente':'2','activo':True}
LOC=dict(CBA,ultimo_secuencial='000012580',ruc='0990000000001',empresa='002',razon_social=COMPANY.name)
DATE=date(2026,12,17)


def validated(fn,*args):
    try:
        return fn(*args)
    except (ValueError,TypeError,KeyError) as exc:
        raise UserError(str(exc)) from None


def row(**values):
    data=contract.snapshot(dict(success=True,carga_completa=True,total_registros=1,
                                data=[dict(CBA,**values)]))[0]
    return NS(id=3,company_id=COMPANY,company_code='002', **data)


class AccessError(UserError): pass
class MissingError(UserError): pass


class DB:
    @contextmanager
    def savepoint(self):
        if not self.db.in_transaction:
            self.db.execute('BEGIN')
        self.db.execute('SAVEPOINT per_output')
        undo = [(d, vars(d).copy()) for d in getattr(self,'outputs',[])]
        try:
            yield
        except Exception:
            self.db.execute('ROLLBACK TO per_output')
            for d,prev in undo:
                vars(d).clear()
                vars(d).update(prev)
            raise
        finally:
            self.db.execute('RELEASE per_output')

    def __init__(self,path=':memory:',setup=True):
        self.db=sqlite3.connect(path,timeout=10)
        self.db.create_function('GREATEST',-1,max)
        if setup:
            self.db.execute('CREATE TABLE radis_dispatch(company_id int,control_id int,document_id text,state text,pick_order_id int)')
            method('models/dispatch.py','Dispatch','init')(NS(env=NS(cr=self.db)))
            self.db.commit()

    def execute(self,sql,args):
        self.cur=self.db.execute(sql.replace('%s','?'),args)

    def fetchone(self):
        return self.cur.fetchone()


class Env(dict):
    company=COMPANY
    uid=31
    user=NS(login='jefe')


class Rows(list):
    @property
    def ids(self):
        return [x.id for x in self]

    def exists(self):
        return self

    def filtered(self,key):
        return Rows(x for x in self if (getattr(x,key) if isinstance(key,str) else key(x)))


class Record(NS):
    def ensure_one(self): return self
    def sudo(self): return self
    def write(self,values): self.__dict__.update(values)

class LocalRows(Rows):
    def __getattr__(self, field):
        return getattr(self[0], field) if self else False

class FixedDate(datetime):
    @classmethod
    def now(cls, tz=None): return cls(2026,12,17,10,0,tzinfo=tz)


class TestRead(unittest.TestCase):
    def test_cba_formats_and_zero(self):
        for v in (12580,'12580','000012580',' 000012580 ','001-001-000012580'):
            with self.subTest(v=v):
                r=row(ultimo_secuencial=v)
                self.assertEqual(r.last_sequence,'000012580')
                self.assertFalse(r.metadata_warning)
        self.assertEqual(row(ultimo_secuencial=0).last_sequence,'000000000')
        self.assertEqual(row(ultimo_numero_guia='0').last_sequence,'000000000')
        self.assertEqual(row(ultima_guia='001-001-000000001').last_sequence,'000000001')
        self.assertEqual(numbers.issuer(COMPANY.vat),LOC['ruc'])

    def test_no_implicit_zero_and_invalid_metadata(self):
        self.assertFalse(row().last_sequence)
        for invalid in (False,True,1.0,-1, '١٢',None, ' ',{},'0.1','1e2','1,234','1234567890','001-002-000012580'):
            with self.subTest(v=invalid):
                r=row(ultimo_secuencial=invalid)
                self.assertFalse(r.last_sequence)
                self.assertIn('ultimo_secuencial',r.metadata_warning)
        self.assertFalse(row(ultimo_secuencial=1,ultima_guia='2').last_sequence)
        for invalid in (None,'',False,'00000000','00000000A'):
            with self.assertRaises(ValueError):
                numbers.floor_from_get(dict(LOC,ultimo_secuencial=invalid),999)

    def test_issuer_environment_and_point(self):
        for changes in (dict(ruc='002'),dict(ambiente='0'),dict(establecimiento='0'),
                        dict(establecimiento='000'),dict(punto_emision='1000')):
            with self.assertRaises(ValueError):
                numbers.series_key(dict(LOC,**changes))


class TestCounter(unittest.TestCase):
    def setUp(self):
        self.cr=DB()
        self.addCleanup(self.cr.db.close)

    def alloc(self, last, count=1, local=0, **kw):
        loc=dict(LOC,ultimo_secuencial='%09d'%last,**kw)
        return list(numbers.allocate(self.cr,loc,local,count))

    def test_erp_behind_ahead_other_code_and_historical_numbers(self):
        self.assertEqual(self.alloc(12580,2),[12581,12582])
        self.assertEqual(self.alloc(100,codigo='OTRA'),[12583])
        self.assertEqual(self.alloc(13000),[13001])
        self.assertEqual(self.alloc(0,local=14000),[14001])
        self.assertEqual(numbers.formatted(LOC,14001),'001-001-000014001')

    def test_scoped_by_issuer_environment_and_series(self):
        self.assertEqual(self.alloc(12580),[12581])
        for kw in (dict(ruc='0990000000002'),dict(ambiente='1'),dict(establecimiento='002'),dict(punto_emision='002')):
            self.assertEqual(self.alloc(0,**kw),[1])
        self.assertEqual(self.alloc(0),[12582])

    def test_no_wraparound_or_overlarge_batch(self):
        for n in (0,101,True):
            with self.assertRaises(ValueError): self.alloc(100,n)
        with self.assertRaises(ValueError): self.alloc(999999998,2)
        self.assertEqual(self.alloc(999999998),[999999999])
        with self.assertRaises(ValueError): self.alloc(0)

    def test_rollback_and_no_reuse_of_committed_number(self):
        self.alloc(500)
        self.cr.db.commit()
        self.assertEqual(self.alloc(500,3),[502,503,504])
        self.cr.db.rollback()
        self.assertEqual(self.alloc(500),[502])

    def test_concurrent_workers_same_series(self):
        with tempfile.TemporaryDirectory() as folder:
            name=Path(folder)/'counter.db'
            DB(name).db.close()
            start=threading.Barrier(2)
            def worker():
                cr=DB(name,False)
                try:
                    start.wait(timeout=10)
                    rows=[]
                    for _ in range(12):
                        rows.extend(numbers.allocate(cr,LOC,0,3))
                        cr.db.commit()
                    return rows
                finally:
                    cr.db.close()
            with ThreadPoolExecutor(max_workers=2) as pool:
                a,b=pool.submit(worker),pool.submit(worker)
                self.assertEqual(sorted(a.result()+b.result()),list(range(12581,12653)))


class TestWorkflow(unittest.TestCase):
    def setUp(self):
        self.cr=DB()
        self.addCleanup(self.cr.db.close)
        self.log=[]
        self.env=Env()
        self.env.cr=self.cr
        self.env.ref=lambda name:NS(id=7)
        self.old=row(ultimo_secuencial=10)
        self.rows=LocalRows([self.old])
        self.env['radis.dispatch.locality']=NS(_active_catalog=lambda company,code:self.rows, search=lambda domain:self.rows)
        self.data=method(WIZ,'BatchWizard','_locality_data',validated=validated,logic=logic,guide_numbers=numbers)
        self.fresh=method(WIZ,'BatchWizard','_fresh_locality',AccessError=UserError,guide_numbers=numbers)
        self.w=Record(env=self.env,company_id=COMPANY,erp_locality_id=self.old,origin=CBA['direccion'],
                      invalidate_recordset=Mock(),_locality_data=lambda r:self.data(self.w,r),
                      tc_transport_id=NS(id=3,name='Transportista',ruc='0990000000001'),
                      tc_driver_id=NS(id=4,name='Chofer',identification='0900000000'),
                      tc_vehicle_id=NS(id=5,plate='GXX0001'),start_date=DATE,end_date=DATE,
                      reason='Venta',route='GYE',_generated_window=lambda docs:docs,
                      _check_subdispatch_queue=Mock(),individual_dispatch_id=False,
                      _save_transport=lambda docs,code:self.log.append('transport'))
        self.cfg=NS(company_id=COMPANY,company_code='002',_sync_localities=Mock(side_effect=self.refresh),api_ready=False,
                    _request=Mock(side_effect=AssertionError('unexpected POST')))
        self.env['radis.dispatch.config']=NS(_locality_config=lambda c:self.cfg)
        self.w._fresh_locality=lambda cfg,code:self.fresh(self.w,cfg,code)
        self.env['ir.sequence']=Record(next_by_code=lambda code:'L01')
        self.env['radis.dispatch.batch']=Record(create=Mock(side_effect=lambda values:Record(id=14,**values)))
        self.fields=NS(Date=NS(to_string=lambda d:d.isoformat()),Command=NS(set=lambda ids:list(ids),clear=lambda:[]))
        create=method(WIZ,'BatchWizard','_new_guide_batch',fields=self.fields)
        self.w._new_guide_batch=lambda *args:create(self.w,*args)
        result=method(WIZ,'BatchWizard','_guide_result',fields=self.fields,open_wizard=lambda w:{'target':'new'})
        self.w._guide_result=lambda *args:result(self.w,*args)
        self.generate=method(WIZ,'BatchWizard','_generate_batch',logic=logic,validated=validated,
                             AccessError=AccessError, MissingError=MissingError,
                             datetime=FixedDate,ZoneInfo=ZoneInfo,fields=self.fields)
        self.assign=method(GUIDE,'NumberedDispatch','_number_guide',logic=logic,validated=validated,guide_numbers=numbers,fields=self.fields)
        self.check=method(GUIDE,'NumberedDispatch','_check_frozen_number',validated=validated,guide_numbers=numbers,logic=logic)

    def refresh(self):
        self.log.append('GET')
        self.rows[:]=[row(ultimo_secuencial='000012580')]

    def setup_docs(self,count=2):
        docs=Rows()
        docs.control_id=NS(ids=[2])
        self.cr.outputs=docs
        for i in range(1,count+1):
            d=Record(id=i, company_id=COMPANY, control_id=NS(id=2,code='CDT'), document_id=str(40000+i),
                     numbered_in_odoo=False, last_error=False, guide_number=False, access_key=False,
                     _guide_print_snapshot=Mock(return_value={'rows':[]}),
                     batch_id=False, _guard=Mock(), env=self.env, uid='id-%d'%i, name='D%s'%i, customer_name='Cliente',
                     customer_id_number='0900000000', invoice_number='F%d'%i, invoice_date=DATE,
                     invoice_key='1'*49, destination='Guayaquil', owner_id=NS(login='usuario'),
                     _check_before_numbering=lambda cfg:self.log.append('validated'),
                     _event=Mock(), local_source=False, reservation=False, state='ready', _identity=lambda:{'bodega':'CDT'},
                     _picks=lambda:[{'sku':'A','cantidad':3,'requiere_serie':False,'series':[]}])
            def n_guide(batch, frozen, number, d=d):
                self.assign(d,batch,frozen,number)
                d.batch_id=batch
            d._number_guide=n_guide
            docs.append(d)
        docs._starting_guide_floor=Mock(return_value=0)
        def allocate(loc,count,floor=None):
            self.log.append('allocate')
            return numbers.allocate(self.cr,loc,floor,count)
        docs._allocate_guide_numbers=allocate
        return docs

    def test_batch_refreshes_once_even_after_preview_disabled_post(self):
        docs=self.setup_docs()
        self.assertEqual(self.old.last_sequence,'000000010')
        self.generate(self.w,docs,'CBA')
        self.assertEqual(self.log,['validated','validated','GET','allocate','transport','allocate','transport'])
        self.cfg._sync_localities.assert_called_once()
        self.cfg._request.assert_not_called()
        self.assertEqual(self.w.last_sequence,'001-001-000012580')
        self.assertEqual([d.guide_number for d in docs],['001-001-000012581','001-001-000012582'])
        for d in docs:
            self.check(d)
            self.assertEqual(d.state,'ready')
            self.assertEqual(len(d.access_key),49)
            self.assertFalse(d.reservation)
            self.assertNotIn('reserva',d.payload['guia_remision'])
            self.assertEqual(d.payload['guia_remision']['numeracion'],'odoo')
            self.assertEqual(d.batch_id.last_sequence,'000012580')
        self.assertNotEqual(docs[0].access_key,docs[1].access_key)
        docs[0].payload['guia_remision']['numero']='otro'
        with self.assertRaises(UserError): self.check(docs[0])

    def test_invalid_new_data_never_uses_cached_number(self):
        for values in ([],[row()], [row(ultimo_secuencial=None)],[row(ultimo_secuencial=5,punto_emision='002')],
                       [row(ultimo_secuencial=2,ambiente='1')],[row(ultimo_secuencial=6, ),row(ultimo_secuencial=7)]):
            docs=self.setup_docs()
            self.cfg._sync_localities.side_effect=lambda:self.rows.__setitem__(slice(None),values)
            with self.assertRaises(UserError): self.generate(self.w,docs,'CBA')
        self.cfg._sync_localities.side_effect=UserError('GET no disponible')
        with self.assertRaises(UserError): self.generate(self.w,docs,'CBA')
        self.assertNotIn('allocate',self.log)
        self.assertNotIn('transport',self.log)

    def test_disagreeing_locality_codes_same_series(self):
        self.env['radis.dispatch.locality'].search=lambda domain:[self.rows[0],row(codigo='OTRA',ultimo_secuencial='20')]
        with self.assertRaisesRegex(UserError,'distintos'):
            self.generate(self.w,self.setup_docs(),'CBA')
        self.assertNotIn('allocate',self.log)

    def test_invalid_output_is_reported_and_others_continue(self):
        docs=self.setup_docs(3)
        docs[1]._check_before_numbering=Mock(side_effect=UserError('sin saldo'))
        action=self.generate(self.w,docs,'CBA')
        self.assertEqual(action['views'],[[7,'form']])
        self.cfg._sync_localities.assert_called_once()
        self.assertEqual([d.guide_number for d in docs],['001-001-000012581',False,'001-001-000012582'])
        self.assertIn('F2 · Cliente · CDT · D2',self.w.result_failures)
        self.assertIn('sin saldo',self.w.result_failures)
        self.assertEqual(self.w.retry_ids,[[2]])
        self.assertEqual(self.w.result_batch_id,14)
        self.assertEqual(docs[0].batch_id,docs[2].batch_id)
        self.assertFalse(docs[1].batch_id)
        self.assertIn('sin saldo',docs[1].last_error)

    def test_retry_generation_does_not_renumber(self):
        action=method('wizard/workflow.py','TransportWorkflow','action_queue',local_today=lambda:DATE)
        docs=self.setup_docs()
        self.w._check_local_transport=lambda:(docs,'CBA')
        self.w._generate_batch=Mock()
        self.generate(self.w,docs,'CBA')
        self.assertIs(action(self.w),docs)
        self.w._generate_batch.assert_not_called()
        docs[1].numbered_in_odoo=False
        action(self.w)
        self.w._generate_batch.assert_called_once_with(docs,'CBA')

    def test_local_queue_never_calls_reservation_and_checks_status_on_retry(self):
        step=method(BATCH,'DispatchProcessing','_process_step',IntegrityError=RuntimeError,
                    datetime=NS(timedelta=timedelta),fields=NS(Datetime=NS(now=lambda:DATE)))
        self.env.cr=NS(savepoint=nullcontext)
        cfg=NS(_request=Mock(return_value={'estado':'confirmed'}))
        d=Record(env=self.env,uid='id',_lock=Mock(),state='validated',attempts=0,
            _check_frozen_number=Mock(),payload={'guia_remision':{'numero':'001-001-000012581'}},
            numbered_in_odoo=True,reservation=False,_reserve=Mock(),_cfg=lambda:cfg,_accept_result=Mock(return_value=True))
        step(d)
        cfg._request.assert_called_once_with('despachos/confirmar',d.payload)
        d._reserve.assert_not_called()
        d.state='uncertain'
        cfg._request.reset_mock()
        step(d)
        cfg._request.assert_called_once_with('despachos/estado',{'idempotencia':'id'})
        d._reserve.assert_not_called()
        d.state='validated'
        d.numbered_in_odoo=False
        cfg._request.reset_mock()
        step(d)
        d._reserve.assert_called_once()
        cfg._request.assert_not_called()

    def test_erp_must_match_number_and_key(self):
        accept=method(BATCH,'DispatchProcessing','_accept_result',logic=logic,validated=validated,
                      fields=NS(Datetime=NS(now=lambda:DATE)))
        d=Record(uid='uid',_check_frozen_number=Mock(),numbered_in_odoo=True,access_key='key',
                 guide_number='001-001-000012581',local_source=False,line_ids=NS(serial_ids=Mock()),_event=Mock())
        response=dict(estado='confirmed',idempotencia='uid',clave_acceso='key',despacho_erp='123')
        for change in (dict(idempotencia='other'),dict(clave_acceso='other'),dict(numero='other'),
                       dict(numero_guia='other'),dict(secuencial='000012582')):
            with self.assertRaises(UserError): accept(d,dict(response,**change))
        self.assertTrue(accept(d,dict(response,numero=d.guide_number)))
        self.assertEqual(d.state,'confirmed')

    def test_post_endpoints_for_odoo_numbering(self):
        f=method('models/config.py','ERPConfig','_check_final_services')
        def call_api(name,method='get',company_id=None,payload=None): pass
        admin=NS(call_api=call_api)
        records=Mock(side_effect=lambda e:(admin,e))
        r=Record(api_ready=True,_api_record=records,_post_method=lambda a:a.call_api,company_id=COMPANY,payload_argument='payload')
        f(r,numbered=True)
        self.assertEqual([c.args[0] for c in records.call_args_list],['facturas/detalle','despachos/confirmar','despachos/estado'])

    def test_print_guard_and_generation_order(self):
        self.assertIn('docs._assert_printable()',src('report/report.py','GuideReport','_get_report_values'))
        self.assertIn('docs._assert_local_guides()',src('report/report.py','NumberedGuideReport','_get_report_values'))
        wiz=ET.parse(ROOT/'views/wizards.xml')
        self.assertEqual(wiz.find(".//button[@name='action_queue']").get('string'),'Generar guía en Odoo')
        self.assertIsNotNone(wiz.find(".//field[@name='number_preview']"))
        for name in ('_generate_batch','_fresh_locality','action_last'):
            body=src(WIZ,'BatchWizard',name)
            for forbidden in ('._cfg(', '._request(', '._check_final_services(', '._reserve('):
                self.assertNotIn(forbidden,body)
        self.assertIn('company_lock(',src('wizard/workflow.py','TransportWorkflow','_check_local_transport'))
        self.assertIn('unique(numbering_series,numbering_sequence)',(ROOT/'models/dispatch.py').read_text())

    def test_local_guide_discard_is_guarded_and_preserves_number(self):
        lock=Mock()
        void=method(GUIDE,'NumberedDispatch','action_void_generated',company_lock=lock)
        d=Record(id=4,state='ready',env=self.env,_guard=Mock(),_lock=Mock(),_assert_local_guides=Mock(),
                 action_form=lambda:'form',line_ids=NS(serial_ids=Record(active_hold=True)),_event=Mock(),
                 pick_order_id=NS(action_restore=Mock()),guide_number='001-001-000012581')
        self.assertEqual(void(d),'form')
        d._guard.assert_called_once_with(supervisor=True)
        d.pick_order_id.action_restore.assert_called_once_with(4)
        self.assertFalse(d.line_ids.serial_ids.active_hold)
        self.assertEqual(d.state,'cancelled')
        self.assertEqual(d.guide_number,'001-001-000012581')
        for state in ('uncertain','queued','validated','confirmed','reserved','rejected','cancelled'):
            d.state=state
            with self.assertRaises(UserError):void(d)
            self.assertEqual(d.state,state)
        d.pick_order_id.action_restore.assert_called_once()

    def test_balance_validation_counts_all_subdispatches_before_get(self):
        before=method(GUIDE,'NumberedDispatch','_check_before_numbering',fields=self.fields)
        cached=method('models/planning.py','PickOrder','_check_cached')
        self.cfg.logistics_source='erp'
        detail=dict(numero_factura='F01',fecha=DATE.isoformat(),clave_factura='',
            cliente=dict(identificacion='x',nombre='Cliente',direccion='GYE'),
            productos=[dict(linea_id='A',sku='A',unidad='m2',requiere_serie=False,cantidad_pendiente=100)])
        line=Record(sku='A',line_key='A',unit='m2',requires_serial=False,task_ids=[Record(picked=100,released=90)])
        order=Record(line_ids=Rows([line]),_cached_detail=Mock(side_effect=AssertionError('duplicate detail lookup')),
                     _assert_output_resolved=Mock(),_ready_reserved=Mock(return_value=90))
        order._check_cached=lambda l,by:cached(order,l,by=by)
        d=Record(company_id=COMPANY,company_code='002',state='ready',batch_id=False,access_key=False,
                 guide_number=False,reservation=False,local_source=False,pick_order_id=order,
                 line_ids=[Record(line_key='A',picked=40)],invoice_number='F01',invoice_date=DATE,
                 invoice_key=False,customer_name='Cliente',customer_id_number='x',destination='GYE',
                 _refresh=Mock(return_value=detail),name='D1')
        before(d,self.cfg)
        d._refresh.assert_called_once_with(complete=True)
        order._cached_detail.assert_not_called()
        detail['productos'][0]['cantidad_pendiente']=99.999999
        with self.assertRaisesRegex(UserError,'Saldo'): before(d,self.cfg)
        detail['cliente']['direccion']='Otra'
        with self.assertRaisesRegex(UserError,'destino'): before(d,self.cfg)
        d.guide_number='001-001-000000001'
        with self.assertRaisesRegex(UserError,'ya tiene guía'): before(d,self.cfg)

    def test_local_guide_can_be_queued_later_without_changing_its_identity(self):
        send=method(GUIDE,'NumberedDispatch','action_send_generated',company_lock=Mock(),require=Mock(),
                    SUP='SUP',validated=validated,guide_numbers=numbers,local_today=lambda:DATE+timedelta(days=1))
        docs=self.setup_docs()
        self.generate(self.w,docs,'CBA')
        old=[(d.guide_number,d.access_key,d.uid) for d in docs]
        self.cfg._check_final_services=Mock()
        self.env['radis.dispatch.config']._for_company=Mock(side_effect=UserError('POST deshabilitado'))
        docs.env=self.env
        docs.check_access=Mock()
        docs.sorted=lambda name:docs
        docs._assert_local_guides=Mock()
        for i,d in enumerate(docs,1):
            d._guard=Mock()
            d._lock=Mock()
            d.company_id=COMPANY
            d.company_code='002'
            d.control_id=NS(id=4)
            d.line_ids=[]
            d.pick_order_id=False
            d.document_id=str(i)
        with self.assertRaisesRegex(UserError,'POST'):send(docs)
        self.assertEqual([d.state for d in docs],['ready','ready'])
        self.env['radis.dispatch.config']._for_company=lambda company:self.cfg
        send(docs)
        self.cfg._check_final_services.assert_called_once_with(False,numbered=True)
        self.assertEqual([d.state for d in docs],['queued','queued'])
        self.assertEqual(old,[(d.guide_number,d.access_key,d.uid) for d in docs])
        self.assertEqual(docs[0].payload['confirmado_por'],'jefe')
        self.assertEqual(docs[0].payload['guia_remision']['fecha_emision'],DATE.isoformat())
        self.cfg._request.assert_not_called()
        with self.assertRaises(UserError):send(docs)

    def test_only_scoped_local_records_are_printable(self):
        guards=Mock()
        check=method(GUIDE,'NumberedDispatch','_assert_local_guides',require=guards,SUP='SUP')
        docs=self.setup_docs()
        self.generate(self.w,docs,'CBA')
        docs.env=self.env
        docs.check_access=Mock()
        for d in docs:
            d._guard=Mock()
            d.erp_dispatch_id=False
            d._check_frozen_number=lambda d=d:self.check(d)
        check(docs)
        guards.assert_called_once_with(self.env,'SUP')
        docs[0]._guard.assert_called_once_with(supervisor=True)
        for state in ('cancelled','rejected','confirmed','preparing'):
            docs[0].state=state
            with self.assertRaises(UserError):check(docs)
        docs[0].state='ready'
        docs[0].numbered_in_odoo=False
        with self.assertRaises(UserError):check(docs)

    def test_source_missing_balance_names_erp_reference_and_warehouse(self):
        detail=method('models/pending.py','PendingDocument','_detail_for')
        control=Record(company_id=COMPANY,id=2,code='CDT',_dispatch_check=Mock())
        model=Record(with_company=lambda company:Record(search=Mock(return_value=False)))
        with self.assertRaisesRegex(UserError,'40351.*CDT.*saldo'):
            detail(model,control,'40351')
        control._dispatch_check.assert_called_once()

    def test_first_and_last_missing_even_if_only_one_output_succeeds(self):
        docs=self.setup_docs(3)
        for d in (docs[0],docs[2]):
            d._check_before_numbering=Mock(side_effect=UserError('Sin saldo en la última carga'))
        self.generate(self.w,docs,'CBA')
        self.assertEqual([d.guide_number for d in docs],[False,'001-001-000012581',False])
        self.assertIn('F1 · Cliente · CDT · D1',self.w.result_failures)
        self.assertIn('F3 · Cliente · CDT · D3',self.w.result_failures)
        self.assertNotIn('F2',self.w.result_failures)
        self.assertIn('Generadas 1',self.w.result_summary)
        self.assertIn('Sin generar 2',self.w.result_summary)
        self.assertEqual(self.w.retry_ids,[[1,3]])
        self.cfg._sync_localities.assert_called_once()
        docs._starting_guide_floor.assert_called_once()
        self.env['radis.dispatch.batch'].create.assert_called_once()

    def test_single_or_all_missing_never_create_empty_batch(self):
        for count in (1,3):
            docs=self.setup_docs(count)
            for d in docs:
                d._check_before_numbering=Mock(side_effect=UserError('Sin saldo'))
            self.generate(self.w,docs,'CBA')
            self.assertFalse(self.w.result_batch_id)
            self.assertEqual(self.w.retry_ids,[docs.ids])
            self.assertIn('Generadas 0',self.w.result_summary)
            for d in docs:
                self.assertIn(d.invoice_number,self.w.result_failures)
                self.assertFalse(d.batch_id)
                self.assertFalse(d.guide_number)
                self.assertEqual(d.state,'ready')
                d._event.assert_called_once()
            docs._starting_guide_floor.assert_not_called()
        self.cfg._sync_localities.assert_not_called()
        self.env['radis.dispatch.batch'].create.assert_not_called()
        self.assertNotIn('allocate',self.log)

    def test_late_write_rollback_reuses_uncommitted_number_only(self):
        docs=self.setup_docs(4)
        self.w._save_transport=lambda d,code:d.write({'saved':True})
        for d in (docs[0],docs[2]):
            def failing(batch,frozen,n,d=d):
                self.assign(d,batch,frozen,n)
                raise UserError('Datos de la salida incompletos')
            d._number_guide=failing
        self.generate(self.w,docs,'CBA')
        self.assertEqual([d.guide_number for d in docs],[False,'001-001-000012581',False,'001-001-000012582'])
        self.assertEqual(self.w.retry_ids,[[1,3]])
        self.assertEqual([getattr(d,'saved',False) for d in docs],[False,True,False,True])
        self.assertFalse(docs[0].batch_id)
        self.assertFalse(docs[2].access_key)
        self.assertEqual(self.cr.db.execute('SELECT last_number FROM radis_dispatch_guide_counter').fetchone()[0],12582)
        self.cfg._sync_localities.assert_called_once()

    def test_existing_guides_and_duplicate_subdispatches_are_separate(self):
        docs=self.setup_docs(5)
        docs[0].numbered_in_odoo=True
        docs[0].guide_number='001-001-000012111'
        docs[0].state='confirmed'
        docs[2].document_id=docs[1].document_id
        docs[3].state='cancelled'
        self.generate(self.w,docs,'CBA')
        self.assertIn('Con guía previa 1',self.w.result_summary)
        self.assertIn('Generadas 2',self.w.result_summary)
        self.assertIn('Sin generar 2',self.w.result_summary)
        self.assertIn(docs[0].guide_number,self.w.result_existing)
        self.assertEqual([d.guide_number for d in docs],['001-001-000012111','001-001-000012581',False,False,'001-001-000012582'])
        self.assertIn('F3',self.w.result_failures)
        self.assertIn('F4',self.w.result_failures)
        self.assertEqual(self.w.retry_ids,[[3]])
        self.assertFalse(docs[3].last_error)

    def test_subdispatch_blocker_is_scoped_to_one_document(self):
        docs=self.setup_docs(2)
        self.w._check_subdispatch_queue.side_effect=[UserError('Preparación abierta'),None]
        self.generate(self.w,docs,'CBA')
        self.assertIn('Preparación abierta',self.w.result_failures)
        self.assertFalse(docs[0].guide_number)
        self.assertEqual(docs[1].guide_number,'001-001-000012581')

    def test_retry_excludes_newly_numbered_or_closed_rows_and_keeps_transport(self):
        retry=method(WIZ,'BatchWizard','action_retry_unissued',require=Mock(),SUP='SUP',fields=self.fields,
                     AccessError=AccessError,open_wizard=lambda w:w)
        docs=self.setup_docs(3)
        self.w.retry_ids=docs
        self.w.check_access=Mock()
        docs[0].numbered_in_odoo=True
        docs[0].guide_number='001-001-000012111'
        docs[2].state='cancelled'
        self.assertIs(retry(self.w),self.w)
        self.assertEqual(self.w.dispatch_ids,[[2]])
        self.assertEqual(self.w.tc_transport_id.id,3)
        self.assertEqual(self.w.tc_driver_id.id,4)
        self.assertEqual(self.w.tc_vehicle_id.id,5)
        self.assertEqual(self.w.erp_locality_id.code,'CBA')
        self.assertFalse(self.w.result_failures)
        for d in docs:d._guard.assert_called_once_with(supervisor=True)
        self.cfg._sync_localities.assert_not_called()

    def test_replay_complete_selection_only_processes_corrected_document(self):
        docs=self.setup_docs(3)
        docs[1]._check_before_numbering=Mock(side_effect=UserError('Sin saldo'))
        self.generate(self.w,docs,'CBA')
        self.cr.db.commit()
        # Emulate the ORM dereferencing the M2O written by _fresh_locality on reload.
        self.w.erp_locality_id=self.rows[0]
        docs[1]._check_before_numbering=Mock()
        self.generate(self.w,docs,'CBA')
        self.assertEqual([d.guide_number for d in docs],['001-001-000012581','001-001-000012583','001-001-000012582'])
        self.assertIn('Con guía previa 2',self.w.result_summary)
        self.assertIn('Generadas 1',self.w.result_summary)
        self.assertFalse(self.w.result_failures)
        self.assertFalse(docs[1].last_error)
        self.assertEqual(self.cfg._sync_localities.call_count,2)
        self.assertEqual(self.log.count('allocate'),3)

    def test_access_and_unknown_errors_are_not_ignored(self):
        for exc in (AccessError('permiso'),MissingError('salida eliminada'),RuntimeError('error técnico')):
            docs=self.setup_docs(2)
            docs[1]._check_before_numbering=Mock(side_effect=exc)
            with self.assertRaises(type(exc)):
                self.generate(self.w,docs,'CBA')
        self.cfg._sync_localities.assert_not_called()

    def test_shared_counter_error_is_fatal(self):
        docs=self.setup_docs()
        docs._allocate_guide_numbers=Mock(side_effect=UserError('Serie agotada'))
        with self.assertRaisesRegex(UserError,'Serie agotada'):
            self.generate(self.w,docs,'CBA')
        self.env['radis.dispatch.batch'].create.assert_not_called()

    def test_result_view_is_explicit_and_has_clear_actions(self):
        views=ET.parse(ROOT/'views/wizards.xml')
        result=views.find(".//record[@id='view_batch_guide_result']")
        self.assertGreater(int(result.find("field[@name='priority']").get('eval')),16)
        self.assertIsNotNone(result.find(".//field[@name='result_failures']"))
        self.assertIsNotNone(result.find(".//button[@name='action_view_generated']"))
        self.assertIsNotNone(result.find(".//button[@name='action_retry_unissued']"))
        self.assertIsNotNone(ET.parse(ROOT/'views/dispatch.xml').find(".//filter[@name='generation_issue']"))

    def test_100_outputs_from_snapshot_through_numbering(self):
        # Use the real detail, validation, balance refresh, payload and SQL-counter methods.
        # The catalog, ERP snapshot, ORM records, and savepoints are local test doubles.
        docs=self.setup_docs(100)
        self.cfg.logistics_source='erp'
        self.env['radis.dispatch.config']._pending_config=lambda company:self.cfg
        pending=method('models/pending.py','PendingDocument','_detail_for')
        detail=method('models/dispatch.py','Dispatch','_detail',validated=validated,logic=logic)
        refresh=method('models/dispatch.py','Dispatch','_refresh',validated=validated,logic=logic)
        before=method(GUIDE,'NumberedDispatch','_check_before_numbering',fields=self.fields)
        def search(domain,limit):
            doc_id=next(value for key,op,value in domain if key=='document_id')
            i=int(doc_id)-40000
            if i in (1,51,100):
                return False
            header=dict(linea_id='1',sku='A',descripcion='Producto A',unidad='unidad',
                        requiere_serie=False,cantidad_documento=3,cantidad_despachada=0,cantidad_pendiente=3,
                        numero_documento='F%d'%i,fecha=DATE.isoformat(),clave_documento='1'*49,
                        destinatario='Cliente',identificacion='0900000000',direccion='Guayaquil')
            return Record(line_ids=Record(mapped=lambda k:[header]))
        catalog=Record(with_company=lambda c:Record(search=search))
        catalog._detail_for=lambda control,doc:pending(catalog,control,doc)
        self.env['radis.dispatch.pending.document']=catalog
        for d in docs:
            d.company_code='002'
            d.control_id.company_id=COMPANY
            d.control_id._dispatch_check=Mock()
            d.pick_order_id=False
            d._check_snapshot_after_exit=Mock()
            d._detail=lambda live=False,d=d:detail(d,live)
            d._refresh=lambda complete=False,d=d:refresh(d,complete)
            d._check_before_numbering=lambda cfg,d=d:before(d,cfg)
            d.line_ids=[Record(line_key='1',picked=3,sku='A',unit='unidad',requires_serial=False)]
            d._picks=lambda:[dict(linea_id='1',sku='A',cantidad=3,unidad='unidad',serie=False,
                                 requiere_serie=False,series=[])]
        self.generate(self.w,docs,'CBA')
        ok=[d for d in docs if d.guide_number]
        self.assertEqual([d.numbering_sequence for d in ok],list(range(12581,12678)))
        self.assertEqual(len({d.access_key for d in ok}),97)
        self.assertEqual(self.w.retry_ids,[[1,51,100]])
        self.assertIn('Generadas 97',self.w.result_summary)
        self.assertIn('Sin generar 3',self.w.result_summary)
        self.assertIn('F51 · Cliente · CDT · D51',self.w.result_failures)
        self.assertIn('documento ERP 40051 de la bodega CDT',self.w.result_failures)
        self.assertNotIn('F52 · Cliente',self.w.result_failures)
        self.cfg._sync_localities.assert_called_once()
        self.cfg._request.assert_not_called()
        docs._starting_guide_floor.assert_called_once()
        self.env['radis.dispatch.batch'].create.assert_called_once()

    def test_all_late_rejections_leave_counter_empty(self):
        docs=self.setup_docs()
        for d in docs:
            d._number_guide=Mock(side_effect=UserError('Inconsistencia en línea'))
        self.generate(self.w,docs,'CBA')
        self.assertFalse(self.w.result_batch_id)
        self.assertEqual(self.w.retry_ids,[[1,2]])
        self.assertEqual(self.cr.db.execute('SELECT count(*) FROM radis_dispatch_guide_counter').fetchone()[0],0)

    def test_selected_warehouse_access_denial_stops_retry(self):
        retry=method(WIZ,'BatchWizard','action_retry_unissued',require=Mock(),SUP='SUP',fields=self.fields,
                     AccessError=AccessError,open_wizard=lambda w:w)
        docs=self.setup_docs()
        docs[1]._guard=Mock(side_effect=AccessError('denegado'))
        self.w.retry_ids=docs
        self.w.check_access=Mock()
        with self.assertRaises(AccessError):retry(self.w)
        self.cfg._sync_localities.assert_not_called()
