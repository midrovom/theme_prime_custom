const assert=require('node:assert/strict');const fs=require('node:fs');const path=require('node:path');const source=fs.readFileSync(path.join(__dirname,'../static/src/js/warehouse.js'),'utf8').split('\n').filter(l=>!l.startsWith('import ')&&!l.startsWith('registry.category')).join('\n').replace('export class WarehouseDashboard extends Component','class WarehouseDashboard extends Component');const W=new Function('Component',source+'\nreturn WarehouseDashboard;')(class {});
(async()=>{
 const w=Object.create(W.prototype);const node=(id,level,root,parent)=>({id,level,physical_root_id:[root],parent_id:parent?[parent]:false});
 const nodes=[node(1,'warehouse',1),node(2,'block',1,1),node(3,'sector',1,2),node(4,'location',1,3),node(5,'warehouse',5),node(6,'block',5,5),node(7,'sector',5,6),node(8,'location',5,7)];
 const m={distinct:2,assignments:3,registered:1,locations:1};
 w.state={nodes,controls:[{id:91,code:'ABS',physical_root_id:[1]},{id:92,code:'CDT',physical_root_id:[1]}],control:0,areaMetrics:{1:m,2:m,3:m,4:m},scopeTotals:m,overviewOpen:false,overviewLocations:false,source:0,busy:false};
 assert.equal(w.stats.distinct,2);assert.equal(w.areaMetricLabel(nodes[0]),'2 SKU · 3 asig.');
 assert.deepEqual(w.overviewRows.map(r=>r.node.id),[1,2,3,5,6,7]);w.toggleOverviewLocations();assert.deepEqual(w.overviewRows.map(r=>r.node.id),[1,2,3,4,5,6,7,8]);
 w.state.control=91;assert.deepEqual(w.overviewRows.map(r=>r.node.id),[1,2,3,4]);assert.equal(w.overviewControls(nodes[0]),'ABS, CDT');w.state.control=92;assert.deepEqual(w.overviewRows.map(r=>r.node.id),[1,2,3,4]);
 w.state.control=0;w.selectArea=async id=>{w.state.area=id};await w.openOverviewArea(7);assert.equal(w.state.wh,5);assert.equal(w.state.block,6);assert.equal(w.state.area,7);
 w.toggleOverview();assert.equal(w.state.overviewOpen,true);console.log('PASS: area counts, tree, location toggle, shared filters, navigation');
})().catch(e=>{console.error(e);process.exit(1)});
