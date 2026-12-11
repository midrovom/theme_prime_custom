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
        C = cls.env['radis.warehouse.control']
        cls.control = C.create({'name':'Control A','code':'TEST-A','physical_root_id':cls.wh.id})
        cls.other = C.create({'name':'Control B','code':'TEST-B','physical_root_id':cls.wh.id})

    def test_assign_move_history(self):
        self.assertEqual(self.N.assign(self.loc.id,[self.product.id],control_id=self.control.id),1)
        self.assertEqual(self.N.assign(self.loc.id,[self.product.id],control_id=self.control.id),0)
        self.assertEqual(len(self.N.product_locations(self.product.id)),1)
        self.N.assign(self.dest.id,[self.product.id],self.loc.id,self.control.id)
        self.assertEqual(self.N.product_locations(self.product.id)[0]['id'],self.dest.id)
        a=self.A.search([('product_id','=',self.product.id)])
        self.N.remove_assignment(a.id,self.control.id)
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
            self.N.assign(self.dest.id,[self.product.id],self.loc.id,self.control.id)

    def test_catalog(self):
        result=self.N.catalog('RADIS-TEST')
        self.assertIn(self.product.id,[p['id'] for p in result['products']])
        self.assertTrue(self.N.dashboard()['nodes'])

    def test_viewer_cannot_assign(self):
        user=self.env['res.users'].with_context(no_reset_password=True).create({'name':'RADIS viewer test','login':'radis_viewer_test','groups_id':[(6,0,[self.env.ref('radis_smart_warehouse.group_viewer').id])],'company_id':self.env.company.id,'company_ids':[(6,0,self.env.company.ids)]})
        with self.assertRaises(AccessError):
            self.N.with_user(user).assign(self.loc.id,[self.product.id],control_id=self.control.id)
        with self.assertRaises(AccessError):
            self.N.with_user(user).assign(self.loc.id,[self.product.id])
        self.N.assign(self.loc.id,[self.product.id])
        a=self.A.search([('product_id','=',self.product.id)])
        with self.assertRaises(AccessError):
            self.N.with_user(user).remove_assignment(a.id)

    def test_shared_layout_and_assignments(self):
        self.assertEqual(self.N.assign(self.loc.id,[self.product.id],control_id=self.control.id),1)
        self.assertEqual(self.N.assign(self.loc.id,[self.product.id],control_id=self.other.id),0)
        rows=self.N.product_locations(self.product.id)
        self.assertEqual(len(rows),1)
        self.assertEqual(self.N.product_locations(self.product.id,self.control.id),rows)
        self.assertEqual(self.N.product_locations(self.product.id,self.other.id),rows)
        self.assertEqual(self.N.dashboard(self.control.id)['counts'][self.loc.id],1)
        self.assertEqual(self.N.dashboard(self.other.id)['counts'][self.loc.id],1)
        self.assertEqual(self.N.dashboard()['counts'][self.loc.id],1)
        self.assertEqual(len(self.N.location_products(self.loc.id,control_id=self.other.id)['rows']),1)
        # New control inherits existing physical records immediately.
        third=self.env['radis.warehouse.control'].create({'name':'Third','code':'TEST-D','physical_root_id':self.wh.id})
        self.assertEqual(self.N.product_locations(self.product.id,third.id)[0]['id'],self.loc.id)
        self.assertFalse(self.N.catalog('RADIS-TEST',pending=True,control_id=third.id)['products'])
        # Move from the other control and see the result in every alias.
        self.N.assign(self.dest.id,[self.product.id],self.loc.id,self.other.id)
        for control in (self.control,self.other,third):
            self.assertEqual(self.N.product_locations(self.product.id,control.id)[0]['id'],self.dest.id)
        a=self.A.search([('product_id','=',self.product.id)])
        self.assertEqual(len(a),1)
        self.assertEqual(set(a.shared_control_ids.ids),set((self.control | self.other | third).ids))
        self.N.remove_assignment(a.id,self.control.id)
        for control in (self.control,self.other,third):
            self.assertFalse(self.N.product_locations(self.product.id,control.id))
        history=self.env['radis.warehouse.history'].search([('product_label','ilike','RADIS-TEST')],order='id')
        self.assertEqual(history.mapped('event'),['assign','assign','remove','remove'])
        self.assertEqual([h.control_id.id for h in history],[self.control.id,self.other.id,self.other.id,self.control.id])

    def test_separate_physical_root(self):
        self.N.assign(self.loc.id,[self.product.id],control_id=self.control.id)
        root=self.N.create({'name':'Separate','code':'TESTW3','level':'warehouse'})
        other=self.env['radis.warehouse.control'].create({'name':'Separate','code':'TEST-E','physical_root_id':root.id})
        self.assertFalse(self.N.product_locations(self.product.id,other.id))
        self.assertFalse(self.N.location_products(self.loc.id,control_id=other.id)['rows'])
        self.assertFalse(self.N.dashboard(other.id)['counts'])
        row=self.A.search([('product_id','=',self.product.id)])
        with self.assertRaises(UserError):
            self.N.remove_assignment(row.id,other.id)

    def test_matching_root_when_control_selected(self):
        other_root=self.N.create({'name':'Other','code':'TESTW2','level':'warehouse'})
        wrong=self.env['radis.warehouse.control'].create({'name':'Other control','code':'TEST-C','physical_root_id':other_root.id})
        with self.assertRaises(UserError):
            self.N.assign(self.loc.id,[self.product.id],control_id=wrong.id)
        with self.assertRaises(ValidationError):
            self.A.create({'product_id':self.product.id,'location_id':self.loc.id,'control_id':wrong.id})
        self.assertEqual(self.loc.physical_root_id,self.wh)
        self.loc.write({'note':'Nueva referencia'})
        self.assertEqual(self.control.physical_root_id,self.other.physical_root_id)

    def test_global_organize_shared_physical(self):
        self.assertEqual(self.N.assign(self.loc.id,[self.product.id]),1)
        self.assertEqual(self.N.assign(self.loc.id,[self.product.id],control_id=self.other.id),0)
        for control in (self.control,self.other):
            self.assertEqual(self.N.product_locations(self.product.id,control.id)[0]['id'],self.loc.id)
        self.N.assign(self.dest.id,[self.product.id],self.loc.id)
        a=self.A.search([('product_id','=',self.product.id)])
        self.assertEqual(a.location_id,self.dest)
        self.assertFalse(a.control_id)
        self.N.remove_assignment(a.id)
        self.assertFalse(self.N.product_locations(self.product.id,self.control.id))
        self.assertFalse(self.N.product_locations(self.product.id,self.other.id))
        history=self.env['radis.warehouse.history'].search([('product_label','ilike','RADIS-TEST')])
        self.assertEqual(len(history),4)
        self.assertFalse(history.mapped('control_id'))

    def test_global_move_across_roots_rejected(self):
        self.N.assign(self.loc.id,[self.product.id])
        root=self.N.create({'name':'Other root','code':'OTHER-ROOT','level':'warehouse'})
        b=self.N.create({'name':'Block','code':'B','level':'block','parent_id':root.id})
        s=self.N.create({'name':'Sector','code':'S','level':'sector','parent_id':b.id})
        dest=self.N.create({'name':'Location','code':'U','level':'location','parent_id':s.id})
        with self.assertRaises(UserError):
            self.N.assign(dest.id,[self.product.id],self.loc.id)
        self.assertEqual(self.N.product_locations(self.product.id)[0]['id'],self.loc.id)

    def test_area_unique_skus_and_shared_counts(self):
        other_product = self.env['product.product'].create({'name':'RADIS second tile','default_code':'RADIS-SECOND','type':'consu'})
        self.N.assign(self.loc.id,[self.product.id],control_id=self.control.id)
        self.N.assign(self.dest.id,[self.product.id,other_product.id],control_id=self.other.id)
        for area in (self.wh,self.block,self.sector):
            for control in (self.control,self.other):
                data = self.N.area_products(area.id,control_id=control.id)
                self.assertEqual((data['distinct'],data['assignments'],data['registered']),(2,3,2))
                row = next(r for r in data['rows'] if r['product_id']==self.product.id)
                self.assertEqual(row['location_count'],2)
                self.assertEqual(set(row['paths']),set((self.loc | self.dest).mapped('full_code')))
        data=self.N.area_products(self.loc.id)
        self.assertEqual((data['distinct'],data['assignments'],data['registered']),(1,1,1))
        self.assertEqual(data['rows'][0]['id'],self.A.search([('location_id','=',self.loc.id)]).id)
        separate=self.N.create({'name':'Other','code':'OTHER-AREA','level':'warehouse'})
        self.assertEqual(self.N.area_products(separate.id)['distinct'],0)

    def test_drag_layout_preserves_identity(self):
        self.N.assign(self.loc.id,[self.product.id])
        code=self.loc.full_code
        self.N.move_layout(self.loc.id,self.sector.id,3,2)
        self.assertEqual((self.loc.grid_x,self.loc.grid_y),(3,2))
        self.assertEqual(self.loc.full_code,code)
        self.assertEqual(self.N.product_locations(self.product.id,self.other.id)[0]['id'],self.loc.id)
        with self.assertRaises(ValidationError), self.cr.savepoint():
            self.N.move_layout(self.loc.id,self.sector.id,2,1)
        sector2=self.N.create({'name':'Second','code':'S02','level':'sector','parent_id':self.block.id})
        with self.assertRaises(UserError):
            self.N.move_layout(self.loc.id,sector2.id,3,2)
        self.N.reorder_layout(sector2.id,self.sector.id)
        self.assertEqual(self.N.search([('parent_id','=',self.block.id)]).ids,[sector2.id,self.sector.id])
        self.N.reorder_layout(sector2.id,self.sector.id,True)
        self.assertEqual(self.N.search([('parent_id','=',self.block.id)]).ids,[self.sector.id,sector2.id])
        with self.assertRaises(UserError):
            self.N.reorder_layout(self.block.id,self.sector.id)

    def test_multiple_locations_across_sectors_blocks_and_roots(self):
        # Same physical product can occupy several positions, including other galpones.
        b2 = self.N.create({'name':'Block B','code':'B','level':'block','parent_id':self.wh.id})
        s2 = self.N.create({'name':'Sector 2','code':'S02','level':'sector','parent_id':b2.id})
        l3 = self.N.create({'name':'Location 3','code':'U03','level':'location','parent_id':s2.id})
        root = self.N.create({'name':'Second warehouse','code':'MULTI-W','level':'warehouse'})
        b3 = self.N.create({'name':'Block C','code':'C','level':'block','parent_id':root.id})
        s3 = self.N.create({'name':'Sector 3','code':'S03','level':'sector','parent_id':b3.id})
        l4 = self.N.create({'name':'Location 4','code':'U04','level':'location','parent_id':s3.id})
        for loc, control in ((self.loc,self.control),(self.dest,self.other),(l3,self.control),(l4,False)):
            self.assertEqual(self.N.assign(loc.id,[self.product.id],control_id=control.id if control else False),1)
        self.assertEqual(self.N.assign(l3.id,[self.product.id],control_id=self.other.id),0)
        rows = self.N.product_locations(self.product.id)
        self.assertEqual({r['id'] for r in rows},set((self.loc|self.dest|l3|l4).ids))
        self.assertEqual({r['warehouse_id'] for r in rows},{self.wh.id,root.id})
        row = next(r for r in rows if r['id']==l3.id)
        self.assertEqual((row['block_id'],row['sector_id'],row['warehouse_id']),(b2.id,s2.id,self.wh.id))
        for control in (self.control,self.other):
            self.assertEqual(len(self.N.product_locations(self.product.id,control.id)),3)
        # Moving one relation to an already registered destination preserves all others.
        self.N.assign(self.dest.id,[self.product.id],self.loc.id,self.other.id)
        self.assertEqual({r['id'] for r in self.N.product_locations(self.product.id)},set((self.dest|l3|l4).ids))
        self.assertEqual(self.N.area_products(self.wh.id)['distinct'],1)
        self.assertEqual(self.N.area_products(self.wh.id)['assignments'],2)

    def test_dashboard_sku_metrics_for_shared_and_separate_roots(self):
        p2 = self.env['product.product'].create({'name':'RADIS second metric tile','default_code':'METRIC-2','type':'consu'})
        self.N.assign(self.loc.id,[self.product.id],control_id=self.control.id)
        self.N.assign(self.dest.id,[self.product.id,p2.id],control_id=self.other.id)
        self.assertEqual(self.N.assign(self.loc.id,[self.product.id],control_id=self.other.id),0)
        s2 = self.N.create({'name':'Empty sector','code':'METRIC-S','level':'sector','parent_id':self.block.id})
        l2 = self.N.create({'name':'Empty location','code':'METRIC-U','level':'location','parent_id':s2.id})
        expected = {'distinct':2,'assignments':3,'registered':2,'locations':3}
        for control in (self.control,self.other):
            d = self.N.dashboard(control.id)
            self.assertEqual(d['scopeTotals'],expected)
            self.assertEqual(d['areaMetrics'][self.wh.id],expected)
            self.assertEqual(d['areaMetrics'][self.sector.id],dict(expected,locations=2))
            self.assertEqual(d['areaMetrics'][l2.id],{'distinct':0,'assignments':0,'registered':0,'locations':1})
        root = self.N.create({'name':'Second root','code':'METRIC-W','level':'warehouse'})
        block = self.N.create({'name':'Block','code':'B','level':'block','parent_id':root.id})
        sector = self.N.create({'name':'Sector','code':'S','level':'sector','parent_id':block.id})
        loc = self.N.create({'name':'Location','code':'U','level':'location','parent_id':sector.id})
        self.N.assign(loc.id,[self.product.id])
        d = self.N.dashboard()
        self.assertEqual(d['scopeTotals']['distinct'],2)
        self.assertEqual(d['scopeTotals']['assignments'],4)
        self.assertEqual(d['areaMetrics'][root.id]['distinct'],1)
        self.assertEqual(d['areaMetrics'][self.wh.id],expected)
