from odoo.tests.common import TransactionCase, tagged
from odoo.exceptions import AccessError, ValidationError, UserError

@tagged('post_install', '-at_install')
class TestWarehouse(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.N = cls.env['radis.warehouse.node']
        cls.A = cls.env['radis.warehouse.assignment']
        cls.product = cls.env['product.product'].create({'name':'RADIS test tile','default_code':'RADIS-TEST','type':'consu'})
        def node(level,code,parent=False,x=1):
            return cls.N.create({'name':code,'code':code,'level':level,'parent_id':parent.id if parent else False,'grid_x':x})
        cls.wh=node('warehouse','TESTW')
        cls.block=node('block','A',cls.wh)
        cls.sector=node('sector','S01',cls.block)
        cls.loc=node('location','U01',cls.sector)
        cls.dest=node('location','U02',cls.sector,2)

    def test_assign_move_history(self):
        self.assertEqual(self.N.assign(self.loc.id,[self.product.id]),1)
        self.assertEqual(self.N.assign(self.loc.id,[self.product.id]),0)
        self.assertEqual(len(self.N.product_locations(self.product.id)),1)
        self.N.assign(self.dest.id,[self.product.id],self.loc.id)
        self.assertEqual(self.N.product_locations(self.product.id)[0]['id'],self.dest.id)
        a=self.A.search([('product_id','=',self.product.id)])
        self.N.remove_assignment(a.id)
        self.assertFalse(self.N.product_locations(self.product.id))
        h=self.env['radis.warehouse.history'].search([('product_label','ilike','RADIS-TEST')])
        self.assertEqual(len(h),4)

    def test_layout(self):
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.dest.write({'grid_x':1})
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.N.create({'name':'BAD','code':'BAD','level':'sector','parent_id':self.wh.id})
        with self.assertRaises(UserError):
            self.loc.write({'code':'NEW'})

    def test_move_requires_source(self):
        with self.assertRaises(UserError):
            self.N.assign(self.dest.id,[self.product.id],self.loc.id)

    def test_catalog(self):
        result=self.N.catalog('RADIS-TEST')
        self.assertIn(self.product.id,[p['id'] for p in result['products']])
        self.assertTrue(self.N.dashboard()['nodes'])

    def test_viewer_cannot_assign(self):
        user=self.env['res.users'].with_context(no_reset_password=True).create({'name':'RADIS viewer test','login':'radis_viewer_test','groups_id':[(6,0,[self.env.ref('radis_smart_warehouse.group_viewer').id])],'company_id':self.env.company.id,'company_ids':[(6,0,self.env.company.ids)]})
        with self.assertRaises(AccessError):
            self.N.with_user(user).assign(self.loc.id,[self.product.id])
