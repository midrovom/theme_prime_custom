// Pure menu logic and isolated component navigation: no live Odoo service.
import assert from "node:assert/strict";
import test from "node:test";
import fs from "node:fs";
const logic = fs.readFileSync(new URL("../static/src/js/pwa_menu_logic.js", import.meta.url),"utf8");
const component = fs.readFileSync(new URL("../static/src/js/pwa_navigation.js", import.meta.url),"utf8").replace(/^import .*;$/gm, "");
const load = source => import("data:text/javascript;base64,"+Buffer.from(source).toString("base64"));
const {buildNavigation,currentTab,ROOT,isCompactDevice,COMPACT_QUERY} = await load(logic);
function leaf(id, xmlid, name) {return {id,xmlid,name,actionID:id+100,childrenTree:[]};}
const dashboard = leaf(1,"radis_smart_warehouse.menu_dashboard","Centro de control");
const organize = leaf(2,"radis_warehouse_dispatch.menu_warehouse_organize","Organizar");
const tasks = leaf(3,"radis_warehouse_dispatch.menu_pick_tasks","Mis pendientes");
const pending = leaf(4,"radis_warehouse_dispatch.menu_pending","Documentos pendientes");
const controls = leaf(5,"radis_warehouse_dispatch.menu_dispatch_dashboard","Control despachos");
const ready = leaf(6,"radis_warehouse_dispatch.menu_ready","Salidas por confirmar");
const history = leaf(7,"radis_smart_warehouse.menu_history","Historial");
const desk = leaf(9,"radis_warehouse_dispatch.menu_pick_desk","Mesa de despacho");
const cfg = leaf(8,"radis_warehouse_dispatch.menu_config","Conexión ERP");
const section=(id,xmlid,name,childrenTree)=>({id,xmlid,name,childrenTree});
const tree = (operator, supervisor, admin=false) => section(90,ROOT,"Smart Warehouse", [
    dashboard, ...(operator ? [organize] : []), history,
    section(20,"radis_warehouse_dispatch.menu_dispatch","Despachos",[
        tasks, ...(supervisor ? [pending, controls,ready,desk] : []),
        ...(admin ? [section(21,"radis_warehouse_dispatch.menu_settings","Configuración",[cfg])] : []),
    ]),
]);
const all = nav => nav.sections.flatMap(s=>s.items.map(m=>m.id));
test("warehouse operator and dispatch preparer default to their personal queue", () => {
    const nav=buildNavigation(tree(true,false));
    assert.equal(nav.organize.id,organize.id);
    assert.equal(nav.dispatch.id,tasks.id);
    assert.equal(nav.dispatchLabel,"Mis tareas");
    assert.equal(nav.desk,null);
    assert.deepEqual(all(nav),[dashboard.id,history.id]);
});
test("dispatch preparer without organize permission keeps readonly access", () => {
    const nav=buildNavigation(tree(false,false));
    assert.equal(nav.organize.id,dashboard.id);
    assert.equal(nav.organizeLabel,"Ubicaciones");
    assert(!all(nav).includes(organize.id));
});
test("supervisor goes directly to pending documents and finds controls in Más", () => {
    const nav=buildNavigation(tree(true,true));
    assert.equal(nav.dispatch.id,pending.id);
    assert.equal(nav.dispatchLabel,"Planificar");
    assert.equal(nav.desk.id,desk.id);
    assert.deepEqual(all(nav),[dashboard.id,history.id,tasks.id,controls.id,ready.id]);
    assert(!all(nav).includes(cfg.id));
});
test("admin only receives allowed configuration; no other application", () => {
    const nav=buildNavigation(tree(true,true,true));
    assert(all(nav).includes(cfg.id));
    assert(nav.sections.some(s=>s.title==="Configuración de despachos"));
    assert.equal(buildNavigation({...tree(true,true),xmlid:"sale.sale_menu_root"}),null);
    assert.equal(buildNavigation(section(90,ROOT,"Warehouse",[dashboard])),null);
});
test("active section follows original actions and dynamic picking screens", () => {
    const nav=buildNavigation(tree(true,true));
    for (const [action,tab] of [
        [{id:organize.actionID},"organize"],[{id:pending.actionID},"dispatch"],
        [{id:controls.actionID},"more"],[{id:desk.actionID},"desk"],[{id:ready.actionID},"desk"],[{tag:"radis_dispatch_visual_pick"},"dispatch"],
        [{res_model:"radis.pick.task"},"dispatch"],[{tag:"radis_smart_warehouse.dashboard"},"organize"]
    ]) assert.equal(currentTab(nav,action),tab);
});
test("component navigation calls Odoo menu service and clears outside Warehouse",async () => {
    // Run the actual component class with minimal hooks instead of importing Owl.
    const mocks = `
        const classes=new Set();
        const document={body:{classList:{toggle:(c,on)=>on?classes.add(c):classes.delete(c),remove:c=>classes.delete(c)}}};
        class Component {}
        const registry={category:()=>({add:()=>{}})};
        const hooks={mounted:[],unmount:[],effects:[],bus:{}};
        const media={matches:true,handler:null,addEventListener:(e,fn)=>{media.handler=fn},removeEventListener:()=>{media.handler=null}};
        const window={matchMedia:()=>media,navigator:{userAgent:"Desktop",platform:"Win32",maxTouchPoints:0}};
        const services={};
        const useState=s=>s, useRef=()=>({el:null}),useService=n=>services[n];
        const useBus=(bus,name,fn)=>{hooks.bus[name]=fn;};
        const onMounted=fn=>hooks.mounted.push(fn), onWillUnmount=fn=>hooks.unmount.push(fn);
        const useEffect=(fn,dep)=>hooks.effects.push({fn,dep});
        export {services,hooks,classes,media};
    `;
    const mod=await load(logic+"\n"+mocks+"\n"+component);
    const app=tree(true,true); let current=app; let selected=[];
    mod.services.action={currentController:{action:{id:pending.actionID}}};
    mod.services.menu={getCurrentApp:()=>current,getMenuAsTree:id=>app,selectMenu:async id=>{selected.push(id);mod.services.action.currentController.action={id:id+100};}};
    mod.services.notification={add:()=>{}};
    const c=new mod.WarehouseBottomNavigation();c.env={bus:{}};
    c.setup();mod.hooks.mounted[0]();
    assert.equal(c.state.active,"dispatch");
    let effect=mod.hooks.effects[0]; const cleanup=effect.fn(...effect.dep());
    assert(mod.classes.has("radis_warehouse_pwa"));
    c.toggleMore();assert.equal(c.state.more,true);
    await c.openMenu(c.state.nav.organize,"organize");
    assert.deepEqual(selected,[organize.id]);assert.equal(c.state.more,false);
    assert.equal(c.state.active,"organize");
    await c.openMenu(c.state.nav.desk,"desk");
    assert.deepEqual(selected,[organize.id,desk.id]);
    assert.equal(c.state.active,"desk");
    mod.services.menu.selectMenu=async()=>{throw Error("no")};
    await c.openMenu(c.state.nav.dispatch,"dispatch");
    assert.equal(c.state.busy,false);assert.equal(c.state.active,"desk");
    // Device detection changes the bar, not the active native action or selection.
    mod.media.matches=false; mod.media.handler();
    assert.equal(c.state.nav,null);
    cleanup();assert(!mod.classes.has("radis_warehouse_pwa"));
    const count=selected.length;
    mod.media.matches=true; mod.media.handler();
    assert(c.state.nav);assert.equal(selected.length,count);
    current={xmlid:"sale.sale_menu_root"};
    mod.hooks.bus["MENUS:APP-CHANGED"]();
    assert.equal(c.state.nav,null);
    cleanup();assert(!mod.classes.has("radis_warehouse_pwa"));
    mod.hooks.unmount[0]();assert.equal(mod.media.handler,null);
});

test("desktop, tablet, mobile and resize detection", () => {
    const desktop={userAgent:"Mozilla/5.0 Windows NT",platform:"Win32",maxTouchPoints:0};
    assert.equal(isCompactDevice(false,desktop),false);
    assert.equal(isCompactDevice(false,{...desktop,maxTouchPoints:10}),false); // wide touchscreen laptop
    assert.equal(isCompactDevice(true,desktop),true); // narrow viewport
    assert.equal(isCompactDevice(false,{userAgent:"Mozilla/5.0 Android tablet"}),true);
    assert.equal(isCompactDevice(false,{userAgent:"Mozilla/5.0 iPhone"}),true);
    assert.equal(isCompactDevice(false,{platform:"MacIntel",maxTouchPoints:5,userAgent:"Macintosh"}),true); // iPad desktop UA
    assert.equal(isCompactDevice(false,{platform:"MacIntel",maxTouchPoints:0}),false);
    assert.equal(isCompactDevice(false,{userAgentData:{mobile:true}}),true);
    assert(COMPACT_QUERY.includes("pointer: coarse"));
});
