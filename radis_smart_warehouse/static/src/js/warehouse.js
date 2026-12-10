/** @odoo-module **/
import { Component, useState, onWillStart, onWillUnmount, useRef } from '@odoo/owl';
import { registry } from '@web/core/registry';
import { useService } from '@web/core/utils/hooks';
import { ConfirmationDialog } from '@web/core/confirmation_dialog/confirmation_dialog';

const MODEL = 'radis.warehouse.node';
const nextLevel = {warehouse:'block', block:'sector', sector:'location'};
const labels = {warehouse:'Galpón',block:'Bloque',sector:'Sector',location:'Ubicación'};
export class WarehouseDashboard extends Component {
    static template = 'radis_smart_warehouse.Dashboard';
    static props = ['*'];
    setup() {
        this.orm = useService('orm'); this.action = useService('action');
        this.notification = useService('notification'); this.dialog = useService('dialog');
        this.video = useRef('video');
        this.state = useState({nodes:[],controls:[],control:0,counts:{},company:'',manager:false,operator:false,wh:0,block:0,loc:0,products:[],selected:[],focus:0,locations:[],rows:[],locOffset:0,locMore:false,query:'',offset:0,more:false,pending:false,mode:'search',busy:false,scan:'',scanning:false,form:null,source:0,qr:false,view:'iso',bulk:null});
        this.limitIds = this.props.action?.params?.product_ids || null;
        this.searchSeq=0; this.focusSeq=0; this.locationSeq=0; this.timer=null; this.stream=null; this.cameraTimer=null; this.cameraEpoch=0;
        onWillStart(async()=>{await this.refresh(); await this.search(); if(this.limitIds && this.state.products.length===1) await this.selectProduct(this.state.products[0]);});
        onWillUnmount(()=>{clearTimeout(this.timer); this.stopCamera();});
    }
    call(method,args=[]) { return this.orm.call(MODEL,method,args); }
    get activeControl(){return this.state.controls.find(c=>c.id===this.state.control);}
    get sharedControls(){return this.state.controls.filter(c=>c.physical_root_id?.[0]===this.state.wh).map(c=>c.code).join(', ');}
    get warehouses(){return this.state.nodes.filter(n=>n.level==='warehouse' && (!this.activeControl || n.id===this.activeControl.physical_root_id[0]));}
    children(id){return this.state.nodes.filter(n=>n.parent_id && n.parent_id[0]===id);}
    node(id){return this.state.nodes.find(n=>n.id===id);}
    get blocks(){return this.children(this.state.wh);}
    get sectors(){return this.children(this.state.block);}
    get location(){return this.node(this.state.loc);}
    get focusProduct(){return this.state.selected.find(p=>p.id===this.state.focus);}
    get selectedIds(){return this.state.selected.map(p=>p.id);}
    get assignmentBlockReason(){
        if(!this.state.operator) return 'No tiene permiso de bodeguero.';
        if(this.state.busy) return 'Procesando operación…';
        if(!this.location || this.location.level!=='location') return 'Seleccione la ubicación destino en el mapa.';
        if(!this.selectedIds.length) return 'Seleccione al menos un producto del catálogo.';
        if(this.state.source && this.state.loc===this.state.source) return 'Seleccione una ubicación distinta del origen.';
        if(this.activeControl && this.location.physical_root_id?.[0]!==this.activeControl.physical_root_id[0]) return 'La ubicación no pertenece al galpón de la bodega seleccionada.';
        if(this.state.source && this.node(this.state.source)?.physical_root_id?.[0]!==this.location.physical_root_id?.[0]) return 'El origen y destino deben estar en el mismo galpón.';
        return '';
    }
    get canAssign(){return this.state.mode==='assign' && !this.assignmentBlockReason;}
    operationContext(){return this.activeControl ? `Operación desde ${this.activeControl.code}.` : 'Operación directa en el espacio físico (sin bodega administrativa).';}
    sharingMessage(){return this.sharedControls ? `El registro físico se comparte con todas las bodegas del galpón (${this.sharedControls}).` : 'El registro pertenece al galpón físico seleccionado.';}
    get stats(){return {locations:this.state.nodes.filter(n=>n.level==='location' && (!this.activeControl || n.physical_root_id?.[0]===this.activeControl.physical_root_id[0])).length,registered:Object.keys(this.state.counts).length,assignments:Object.values(this.state.counts).reduce((s,n)=>s+n,0)};}
    label(n){return labels[n.level];}
    photo(id){return `/web/image/product.product/${id}/image_256`;}
    qrUrl(n){return '/report/barcode/?barcode_type=QR&value='+encodeURIComponent('RADIS-ID:'+n.id)+'&width=220&height=220';}
    isFound(id){return this.state.locations.some(x=>x.id===id);}
    matchCount(node){return this.state.locations.filter(l=>l.code===node.full_code || l.code.startsWith(node.full_code+'/')).length;}
    gridStyle(sector){const nodes=this.children(sector.id);const cols=Math.max(4,...nodes.map(n=>n.grid_x+n.grid_w-1));return `grid-template-columns:repeat(${cols}, minmax(78px,1fr));`;}
    cellStyle(n){return `grid-column:${n.grid_x}/span ${n.grid_w};grid-row:${n.grid_y}/span ${n.grid_h};`;}
    cellClass(n){return 'rw-cell '+(this.state.loc===n.id?'rw-selected ':'')+(this.isFound(n.id)?'rw-found':this.state.counts[n.id]?'rw-used':'rw-empty');}
    async refresh(){const d=await this.call('dashboard',[this.state.control]);Object.assign(this.state,d);if(!this.warehouses.some(n=>n.id===this.state.wh))this.state.wh=this.warehouses[0]?.id||0;if(!this.blocks.some(n=>n.id===this.state.block))this.state.block=this.blocks[0]?.id||0;if(!this.node(this.state.loc) || (this.activeControl && this.location?.physical_root_id?.[0]!==this.activeControl.physical_root_id[0]))this.clearLocation(); }
    async changeControl(ev){const value=Number(ev.target.value)||0;await this.run(async()=>{const previousRoot=this.state.wh;this.state.control=value;const nextRoot=this.activeControl?.physical_root_id?.[0]||previousRoot;this.state.offset=0;if(previousRoot!==nextRoot){this.state.source=0;this.clearLocation();this.state.locations=[];}await this.sync();});}
    openControls(){return this.action.doAction('radis_smart_warehouse.action_controls');}
    async search(){const seq=++this.searchSeq; const d=await this.call('catalog',[this.state.query,this.state.offset,this.state.pending,this.limitIds,this.state.control]);if(seq===this.searchSeq){this.state.products=d.products;this.state.more=d.more;}}
    onQuery(ev){this.state.query=ev.target.value;this.state.offset=0;clearTimeout(this.timer);this.timer=setTimeout(()=>this.search().catch(e=>this.error(e)),250);}
    async resetFilter(){this.limitIds=null;this.state.query='';this.state.offset=0;this.state.pending=false;await this.search();}
    async togglePending(){this.state.pending=!this.state.pending;this.state.offset=0;await this.search();}
    async page(delta){this.state.offset=Math.max(0,this.state.offset+delta*24);await this.search();}
    async selectProduct(p){if(this.state.mode==='assign'){if(this.selectedIds.includes(p.id)){this.state.selected=this.state.selected.filter(x=>x.id!==p.id);if(this.state.focus===p.id)this.state.focus=this.state.selected[0]?.id||0;}else{if(this.state.selected.length>=100){this.notification.add('Máximo 100 productos.',{type:'warning'});return;}this.state.selected.push(p);this.state.focus=p.id;}}else{this.state.selected=[p];this.state.focus=p.id;}await this.loadMatches();if(this.state.mode==='search' && this.state.locations.length)await this.goLocation(this.state.locations[0].id);}
    async loadMatches(){const seq=++this.focusSeq;const id=this.state.focus;const locs=id?await this.call('product_locations',[id,this.state.control]):[];if(seq===this.focusSeq){this.state.locations=locs;}}
    async clearSelected(){this.state.selected=[];this.state.focus=0;await this.loadMatches();}
    async setMode(mode){this.state.mode=mode;this.state.form=null;this.state.bulk=null;this.state.source=0;if(mode==='edit' && this.state.control){this.state.control=0;this.clearLocation();await this.sync();}if(mode==='search'&&this.state.selected.length>1){this.state.selected=this.state.selected.filter(p=>p.id===this.state.focus);await this.loadMatches();}}
    selectWarehouse(id){this.state.wh=id;this.state.block=this.blocks[0]?.id||0;this.clearLocation();}
    selectBlock(id){this.state.block=id;this.clearLocation();}
    clearLocation(){++this.locationSeq;this.state.loc=0;this.state.rows=[];this.state.qr=false;this.state.locMore=false;}
    async goLocation(id){const n=this.node(id);if(!n)return;if(this.activeControl && n.physical_root_id?.[0]!==this.activeControl.physical_root_id[0]){this.notification.add('La ubicación pertenece a otro galpón. Cambie el filtro de bodega.',{type:'warning'});return;}const s=this.node(n.parent_id?.[0]);const b=this.node(s?.parent_id?.[0]);if(!b)return;this.state.wh=b.parent_id[0];this.state.block=b.id;await this.selectLocation(id);}
    async selectLocation(id){this.state.loc=id;this.state.rows=[];this.state.locMore=false;this.state.qr=false;this.state.locOffset=0;await this.loadLocation();}
    async loadLocation(){const seq=++this.locationSeq;const id=this.state.loc;if(!id)return;const d=await this.call('location_products',[id,this.state.locOffset,this.state.control]);if(seq===this.locationSeq){this.state.rows=d.rows;this.state.locMore=d.more;}}
    async locationPage(delta){this.state.locOffset=Math.max(0,this.state.locOffset+delta*50);await this.loadLocation();}
    error(e){this.notification.add(e?.data?.message||e?.message||'No se pudo completar la operación.',{type:'danger'});}
    async run(fn){if(this.state.busy)return;this.state.busy=true;try{await fn();}catch(e){this.error(e);}finally{this.state.busy=false;}}
    async sync(){await this.refresh();await Promise.all([this.search(),this.loadMatches(),this.loadLocation()]);}
    confirm(title,body,fn){this.dialog.add(ConfirmationDialog,{title,body,confirm:()=>this.run(fn),cancel:()=>{}});}
    assign(){
        if(!this.canAssign){this.notification.add(this.assignmentBlockReason||'Active el modo Organizar.',{type:'warning'});return;}
        const control=this.state.control||false,dest=this.state.loc,ids=[...this.selectedIds],src=this.state.source;
        const body=src?`Se retirarán las asignaciones seleccionadas de ${this.node(src)?.full_code} y se registrarán en ${this.location.full_code}. No se mueve inventario.`:`Registrar ${ids.length} producto(s) en ${this.location.full_code}. No se modifica stock.`;
        this.confirm(src?'Reubicar productos':'Confirmar asignación',`${body} ${this.sharingMessage()} ${this.operationContext()}`,async()=>{await this.call('assign',[dest,ids,src||false,control]);this.state.source=0;await this.sync();this.notification.add('Ubicaciones compartidas actualizadas.',{type:'success'});});
    }
    remove(row){if(!this.state.operator||this.state.busy||!this.location)return;const control=this.state.control||false;this.confirm('Retirar asignación',`¿Retirar ${row.name} de ${this.location.full_code}? ${this.sharingMessage()} ${this.operationContext()}`,async()=>{await this.call('remove_assignment',[row.id,control]);await this.sync();this.notification.add('Ubicación retirada.',{type:'success'});});}
    async startMove(){if(!this.state.operator||this.state.busy||!this.location)return;this.state.mode='assign';this.state.source=this.state.loc;this.state.selected=[];this.state.focus=0;await this.loadMatches();this.notification.add('Seleccione los productos del origen y luego la ubicación destino.',{type:'info'});}
    async selectRow(row){const p={id:row.product_id,display_name:row.name,default_code:row.sku};await this.selectProduct(p);}
    dragProduct(ev,p){if(this.state.mode!=='assign')return;ev.dataTransfer.setData('text/plain','product:'+p.id);ev.dataTransfer.effectAllowed='copy';}
    dragLocation(ev,n){if(this.state.mode!=='edit')return;ev.dataTransfer.setData('text/plain','location:'+n.id);ev.dataTransfer.effectAllowed='move';}
    allowDrop(ev){ev.preventDefault();}
    async dropProduct(ev,n){ev.preventDefault();ev.stopPropagation();if(this.state.mode!=='assign'||!this.state.operator||this.state.busy)return;const val=ev.dataTransfer.getData('text/plain');if(!val.startsWith('product:'))return;const p=this.state.products.find(x=>x.id===Number(val.slice(8)));if(!p)return;if(!this.selectedIds.includes(p.id))await this.selectProduct(p);await this.selectLocation(n.id);this.assign();}
    openForm(parent=null,existing=null){const level=existing?.level||(parent?nextLevel[parent.level]:'warehouse');if(!level)return;const siblings=parent?this.children(parent.id):[];const y=level==='location'?Math.max(0,...siblings.map(n=>n.grid_y+n.grid_h-1))+1:1;this.state.bulk=null;this.state.form={id:existing?.id||0,parent_id:parent?.id||false,level,name:existing?.name||'',code:existing?.code||'',grid_x:existing?.grid_x||1,grid_y:existing?.grid_y||y,grid_w:existing?.grid_w||1,grid_h:existing?.grid_h||1,note:existing?.note||''};}
    editNode(n){this.openForm(this.node(n.parent_id?.[0]),n);}
    async saveForm(){await this.run(async()=>{const f=this.state.form;if(!f.name.trim()||!f.code.trim())throw new Error('Ingrese nombre y código.');const values={name:f.name.trim(),note:f.note,grid_x:Number(f.grid_x),grid_y:Number(f.grid_y),grid_w:Number(f.grid_w),grid_h:Number(f.grid_h)};if(f.id){await this.orm.write(MODEL,[f.id],values);}else{await this.orm.create(MODEL,[{...values,code:f.code,level:f.level,parent_id:f.parent_id}]);}this.state.form=null;await this.refresh();this.notification.add('Espacio guardado.',{type:'success'});});}
    async shift(n,dx,dy){await this.run(async()=>{await this.orm.write(MODEL,[n.id],{grid_x:n.grid_x+dx,grid_y:n.grid_y+dy});await this.refresh();});}
    deleteNode(n){this.confirm('Eliminar espacio',`Eliminar ${n.full_code}. Solo se permite si no tiene espacios hijos ni productos asociados.`,async()=>{await this.orm.unlink(MODEL,[n.id]);this.state.form=null;await this.refresh();});}
    openBulk(s){this.state.form=null;this.state.bulk={id:s.id,prefix:'U',rows:2,cols:4};}
    async saveBulk(){await this.run(async()=>{const b=this.state.bulk;await this.call('bulk_locations',[b.id,b.prefix,Number(b.rows),Number(b.cols)]);this.state.bulk=null;await this.refresh();});}
    onScanKeydown(ev) {
        if (ev.key !== 'Enter') return;
        ev.preventDefault();
        return this.submitScan();
    }
    submitScan() { return this.run(() => this.scanCode(this.state.scan)); }
    async createFirstWarehouse() {
        await this.setMode('edit');
        this.openForm();
    }
    toggleView() { this.state.view = this.state.view === 'iso' ? 'flat' : 'iso'; }
    cancelForm() { this.state.form = null; }
    cancelBulk() { this.state.bulk = null; }
    cancelMove() { this.state.source = 0; }
    toggleQR() { this.state.qr = !this.state.qr; }
    async scanCode(raw){const code=String(raw||'').trim();if(!code)return;this.state.scan='';const path=code.replace(/^RADIS:/i,'').toUpperCase();const n=this.state.nodes.find(n=>n.level==='location'&&(n.full_code===path||'RADIS-ID:'+n.id===path));if(n){await this.goLocation(n.id);return;}if(/^RADIS-ID:/i.test(code)){this.notification.add('Ubicación no disponible en la empresa activa.',{type:'warning'});return;}this.limitIds=null;this.state.pending=false;this.state.query=code;this.state.offset=0;await this.search();const exact=this.state.products.filter(p=>p.barcode===code||p.default_code===code);if(exact.length===1){await this.selectProduct(exact[0]);}else{this.notification.add('Revise los resultados del catálogo.',{type:'info'});}}
    async startCamera(){if(!window.BarcodeDetector||!navigator.mediaDevices?.getUserMedia){this.notification.add('Cámara no compatible en este navegador. Use lector USB/Bluetooth o escriba el código.',{type:'warning'});return;}const epoch=++this.cameraEpoch;try{this.state.scanning=true;const stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:{ideal:'environment'}},audio:false});if(epoch!==this.cameraEpoch){stream.getTracks().forEach(t=>t.stop());return;}this.stream=stream;const detector=new window.BarcodeDetector();const loop=async()=>{if(epoch!==this.cameraEpoch)return;try{const video=this.video.el;if(video){if(!video.srcObject){video.srcObject=stream;await video.play();}if(video.readyState>=2){const results=await detector.detect(video);if(results.length){this.stopCamera();await this.scanCode(results[0].rawValue);return;}}}}catch(e){this.stopCamera();this.error(e);return;}this.cameraTimer=setTimeout(loop,250);};await loop();}catch(e){this.stopCamera();this.error(e);}}
    stopCamera(){++this.cameraEpoch;clearTimeout(this.cameraTimer);this.stream?.getTracks().forEach(t=>t.stop());this.stream=null;this.state.scanning=false;}
    printQR(){const n=this.location;if(!n)return;const w=window.open('','_blank');if(!w){this.notification.add('Permita ventanas emergentes para imprimir.',{type:'warning'});return;}const doc=w.document;doc.title='Etiqueta RADIS';const wrap=doc.createElement('div');wrap.style.cssText='font-family:Arial;text-align:center;border:2px solid #111;padding:18px;width:290px;margin:20px';const title=doc.createElement('h2');title.textContent='RADIS WAREHOUSE';const code=doc.createElement('h3');code.textContent=n.full_code;const name=doc.createElement('p');name.textContent=n.name;const img=doc.createElement('img');img.width=220;img.height=220;img.onload=()=>w.print();img.src=this.qrUrl(n);wrap.append(title,code,img,name);doc.body.append(wrap);}
}
registry.category('actions').add('radis_smart_warehouse.dashboard',WarehouseDashboard);
