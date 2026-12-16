"""Isolated executable tests of local defer and release, no Odoo runtime."""
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock
from collections import defaultdict
from test_local_preparation import method, UserError
from test_logic import logic

class PartialSix(unittest.TestCase):
    def test_defer_preserves_every_quantity(self):
        t=NS(remaining=4.123456,assigned=10.123456,picked=6,consolidated=2,released=0,
             _guard=Mock(),_check_not_deferred=Mock(),_event=Mock(),sudo=Mock(),
             order_id=NS(sudo=lambda:NS(current_dispatch_id=NS())),order_line_id=NS(sudo=lambda:NS()))
        t.sudo.return_value=NS(write=Mock())
        w=NS(ensure_one=Mock(),check_access=Mock(),task_id=t,mode='defer',reason='Falta stock',env=NS(user=NS(has_group=lambda g:False)))
        f=method('wizard/planning.py','PickOperation','action_apply',SUP='supervisor')
        self.assertEqual(f(w),{'type':'ir.actions.act_window_close'})
        t.sudo.return_value.write.assert_called_once_with({'deferred':True,'deferred_reason':'Falta stock'})
        t._event.assert_called_once_with('deferred',4.123456,reason='Falta stock')
        self.assertEqual((t.assigned,t.picked,t.consolidated,t.released),(10.123456,6,2,0))
        w.reason='';t.sudo.return_value.write.reset_mock()
        with self.assertRaises(UserError): f(w)
        t.sudo.return_value.write.assert_not_called()
    def test_resume_requires_resolved_exit(self):
        d=NS(state='queued');t=NS(deferred=True,remaining=4.123456,deferred_reason='Falta stock',order_id=NS(current_dispatch_id=d,_assert_output_resolved=Mock()),_guard=Mock(),sudo=Mock(),_event=Mock())
        t.sudo.return_value=NS(write=Mock())
        f=method('models/planning.py','PickTask','action_resume')
        with self.assertRaises(UserError): f(t)
        t.sudo.return_value.write.assert_not_called()
        d.state='ready';self.assertTrue(f(t));t.sudo.return_value.write.assert_called_once_with({'deferred':False})
        t._event.assert_called_once_with('resumed',4.123456,reason='Falta stock')
    def test_release_only_consolidated_even_with_deferred_line(self):
        def rec(**kw):
            x=NS(**kw);x.sudo=lambda:x;x.write=Mock(side_effect=lambda vals: x.__dict__.update(vals));return x
        l1=rec(id=1,line_key='A',product_id=11,unit='unidad',requires_serial=False,pending=10.123456,picked=0,sku='A')
        l2=rec(id=2,line_key='B',product_id=12,unit='unidad',requires_serial=False,pending=20,picked=0,sku='B')
        t1=rec(id=1,order_line_id=NS(id=1,line_key='A'),product_id=11,unit='unidad',requires_serial=False,consolidated=6.123456,released=0,assigned=10.123456,picked=6.123456,deferred=True,_event=Mock())
        t2=rec(id=2,order_line_id=NS(id=2,line_key='B'),product_id=12,unit='unidad',requires_serial=False,consolidated=0,released=0,assigned=20,picked=0,deferred=True,_event=Mock())
        d=rec(id=3,state='preparing',line_ids=[l1,l2],name='D',_lock=Mock(),_refresh=Mock(),_event=Mock(),action_form=Mock(return_value='form'))
        releases=Mock(); releases.sudo.return_value=releases
        class Env(dict): uid=7
        o=NS(name='O',state='active',current_dispatch_id=d,task_ids=[t1,t2],_guard=Mock(),_lock=Mock(),_assert_output_resolved=Mock(),_ready_reserved=Mock(return_value=0),env=Env({'radis.pick.release':releases}))
        f=method('models/planning.py','PickOrder','action_release',defaultdict=defaultdict,fields=NS(Datetime=NS(now=lambda:'now')))
        self.assertEqual(f(o),'form');self.assertEqual(d.state,'ready')
        self.assertEqual((l1.picked,l2.picked),(6.123456,0))
        self.assertEqual((t1.released,t2.released),(6.123456,0))
        self.assertEqual(t1.assigned,10.123456);self.assertEqual(t2.assigned,20)
        releases.create.assert_called_once_with({'task_id':1,'dispatch_id':3,'quantity':6.123456})
    def test_no_empty_exit_and_no_excess(self):
        cur=[dict(linea_id='A',sku='A',unidad='unidad',requiere_serie=False,cantidad_pendiente=6.123456)]
        p=dict(linea_id='A',sku='A',unidad='unidad',requiere_serie=False,cantidad=6.123456,series=[])
        self.assertEqual(logic.validate_picks([p],cur,True),6.123456)
        with self.assertRaises(ValueError): logic.validate_picks([dict(p,cantidad=6.123457)],cur,True)
        with self.assertRaises(ValueError): logic.validate_picks([dict(p,cantidad=0)],cur,True)
