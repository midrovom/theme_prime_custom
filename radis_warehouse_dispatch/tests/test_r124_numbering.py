"""Local, deterministic tests. SQL allocator uses a SQLite compatibility adapter.
These exercise production methods without requiring an Odoo registry or a real ERP."""
import importlib
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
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


class DB:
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
                      _save_transport=lambda docs,code:self.log.append('transport'))
        self.cfg=NS(company_id=COMPANY,company_code='002',_sync_localities=Mock(side_effect=self.refresh),api_ready=False,
                    _request=Mock(side_effect=AssertionError('unexpected POST')))
        self.env['radis.dispatch.config']=NS(_locality_config=lambda c:self.cfg)
        self.w._fresh_locality=lambda cfg,code:self.fresh(self.w,cfg,code)
        self.env['ir.sequence']=Record(next_by_code=lambda code:'L01')
        self.env['radis.dispatch.batch']=Record(create=lambda values:Record(id=14,**values))
        self.fields=NS(Date=NS(to_string=lambda d:d.isoformat()),Command=NS(set=lambda ids:list(ids)))
        self.generate=method(WIZ,'BatchWizard','_generate_batch',logic=logic,validated=validated,
                             datetime=FixedDate,ZoneInfo=ZoneInfo,fields=self.fields)
        self.assign=method(GUIDE,'NumberedDispatch','_number_guide',logic=logic,validated=validated,guide_numbers=numbers,fields=self.fields)
        self.check=method(GUIDE,'NumberedDispatch','_check_frozen_number',validated=validated,guide_numbers=numbers,logic=logic)

    def refresh(self):
        self.log.append('GET')
        self.rows[:]=[row(ultimo_secuencial='000012580')]

    def setup_docs(self):
        docs=Rows()
        docs.control_id=NS(ids=[2])
        for i in (1,2):
            d=Record(env=self.env, uid='id-%d'%i, name='D%s'%i, customer_name='Cliente',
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
        def allocate(loc,count):
            self.log.append('allocate')
            return numbers.allocate(self.cr,loc,0,count)
        docs._allocate_guide_numbers=allocate
        return docs

    def test_batch_refreshes_once_even_after_preview_disabled_post(self):
        docs=self.setup_docs()
        self.assertEqual(self.old.last_sequence,'000000010')
        self.generate(self.w,docs,'CBA')
        self.assertEqual(self.log,['validated','validated','GET','allocate','transport'])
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

    def test_invalid_output_stops_before_numbering(self):
        docs=self.setup_docs()
        docs[1]._check_before_numbering=Mock(side_effect=UserError('saldo'))
        with self.assertRaises(UserError): self.generate(self.w,docs,'CBA')
        self.cfg._sync_localities.assert_not_called()
        self.assertNotIn('allocate',self.log)

    def test_retry_generation_does_not_renumber(self):
        action=method('wizard/workflow.py','TransportWorkflow','action_queue',local_today=lambda:DATE)
        docs=self.setup_docs()
        self.w._check_local_transport=lambda:(docs,'CBA')
        self.w._generate_batch=Mock()
        self.generate(self.w,docs,'CBA')
        self.assertIs(action(self.w),docs)
        self.w._generate_batch.assert_not_called()
        docs[1].numbered_in_odoo=False
        with self.assertRaises(UserError): action(self.w)
        self.w._generate_batch.assert_not_called()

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
