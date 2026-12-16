/** @odoo-module **/
import { Component, useState, onWillStart } from '@odoo/owl';
import { patch } from '@web/core/utils/patch';
import { registry } from '@web/core/registry';
import { useService } from '@web/core/utils/hooks';
import { ConfirmationDialog } from '@web/core/confirmation_dialog/confirmation_dialog';
import { WarehouseDashboard } from '@radis_smart_warehouse/js/warehouse';

patch(WarehouseDashboard.prototype, {
    setup() {
        super.setup(...arguments);
        this._radisInitialOrganize = this.props.action?.context?.radis_organize === true;
        this.resp = useState({open:false, busy:false, selected:[], users:[], data:{sectors:{}, users:[]}, replace:false, reassign:false});
    },
    async refresh() {
        await super.refresh(...arguments);
        if (this._radisInitialOrganize) {
            this._radisInitialOrganize = false;
            // Never give a read-only warehouse user permission to organize.
            if (this.state.operator) await this.setMode('assign');
        }
    },
    async toggleResponsibilities() {
        this.resp.open = !this.resp.open;
        this.resp.selected = []; this.resp.users = [];
        if (this.resp.open) {
            await this.setMode('search');
            await this.refreshResponsibilities();
        }
    },
    async refreshResponsibilities() {
        if (this.resp.busy) return;
        const control=this.state.control || false;
        this.resp.busy = true;
        this.resp.data = {sectors:{}, users:[]};
        try {
            this.resp.data = await this.call('dispatch_map_data', [control]);
        } catch (e) { this.error(e); }
        finally { this.resp.busy = false; if (this.resp.open && control !== (this.state.control || false)) await this.refreshResponsibilities(); }
    },
    async changeControl(ev) {
        this.resp.selected = []; this.resp.users = [];
        await super.changeControl(ev);
    },
    async selectWarehouse(id) {
        this.resp.selected=[];this.resp.users=[];
        return super.selectWarehouse(id);
    },
    async selectBlock(id) {
        this.resp.selected=[];this.resp.users=[];
        return super.selectBlock(id);
    },
    async sync() {
        await super.sync(...arguments);
        if (this.resp.open) await this.refreshResponsibilities();
    },
    async setMode(mode) {
        if (mode !== 'search') this.resp.open = false;
        return super.setMode(mode);
    },
    responsibilityInfo(s) { return this.resp.data.sectors[s.id]; },
    get responsibilitySectors() { return this.sectors.filter(s => this.responsibilityInfo(s)); },
    get responsibilitySelected() { return this.responsibilitySectors.filter(s => this.resp.selected.includes(s.id)); },
    get responsibilityUsers() {
        const selected = this.responsibilitySelected;
        const relevant = selected.length ? selected : this.responsibilitySectors;
        return this.resp.data.users.filter(u => relevant.length && (selected.length ? relevant.every(s => this.responsibilityInfo(s).eligible.includes(u.id)) : relevant.some(s => this.responsibilityInfo(s).eligible.includes(u.id))));
    },
    toggleResponsibilitySector(id) {
        const current = this.responsibilitySelected.map(s => s.id);
        this.resp.selected = current.includes(id) ? current.filter(x => x !== id) : [...current,id];
        this.resp.users = this.resp.users.filter(id => this.responsibilityUsers.some(u => u.id === id));
    },
    selectAllResponsibilitySectors() {
        this.resp.selected = this.responsibilitySectors.map(s => s.id);
        this.resp.users = this.resp.users.filter(id => this.responsibilityUsers.some(u => u.id === id));
    },
    toggleResponsibilityUser(id) { this.resp.users = this.resp.users.includes(id) ? this.resp.users.filter(x => x !== id) : [...this.resp.users,id]; },
    editResponsibilitySector(s) {
        this.resp.selected = [s.id];
        this.resp.users = this.responsibilityInfo(s).ids.filter(id => this.responsibilityUsers.some(u => u.id === id));
        this.resp.replace = true; this.resp.reassign = false;
        // Keep the existing map in place; the assignment toolbar is immediately above it.
        document.querySelector('.radis_resp_panel')?.scrollIntoView({block:'start',behavior:'smooth'});
    },
    dragResponsibility(ev,u) {
        if (!this.state.dispatchMapEdit) return;
        ev.dataTransfer.setData('application/radis-responsible',String(u.id));
        ev.dataTransfer.effectAllowed = 'copy';
    },
    allowResponsibilityDrop(ev,s) {
        if (!this.state.dispatchMapEdit || !this.responsibilityInfo(s) || !Array.from(ev.dataTransfer.types).includes('application/radis-responsible')) return;
        ev.preventDefault(); ev.stopPropagation(); ev.dataTransfer.dropEffect='copy';
    },
    dropResponsibility(ev,s) {
        const id = Number(ev.dataTransfer.getData('application/radis-responsible'));
        if (!this.state.dispatchMapEdit || !this.responsibilityInfo(s)?.eligible.includes(id)) return;
        ev.preventDefault(); ev.stopPropagation();
        this.confirmResponsibility([s],[id],false,false);
    },
    saveResponsibilities() {
        const selected = this.responsibilitySelected;
        const users = this.resp.users.filter(id => this.responsibilityUsers.some(u => u.id === id));
        if (!selected.length || (!users.length && !this.resp.replace)) return;
        this.confirmResponsibility(selected,users,this.resp.replace,this.resp.replace && this.resp.reassign);
    },
    confirmResponsibility(sectors, users, replace, reassign) {
        if (this.resp.busy || !this.state.dispatchMapEdit) return;
        const changes = sectors.map(s => ({id:s.id,expected:[...this.responsibilityInfo(s).ids]}));
        const names = users.map(id => this.resp.data.users.find(u=>u.id===id)?.name).filter(Boolean).join(', ') || 'Sin responsables';
        this.dialog.add(ConfirmationDialog, {title:'Confirmar responsables', body:`${replace?'Reemplazar':'Agregar'} responsables en ${sectors.length} sector(es): ${names}. ${reassign?'Se transferirá solo el saldo pendiente de las tareas afectadas y autorizadas, si hay otro responsable elegible.':'Las tareas existentes no se modificarán.'} Si un usuario autorizado aún no tiene el perfil Preparador, se habilitará al guardar. No se concede acceso a otras bodegas. La configuración aplica al espacio físico compartido.`, confirm:async()=>{
            this.resp.busy = true;
            try {
                const r=await this.call('dispatch_map_assign',[changes,users,replace,reassign]);
                this.notification.add(`${r.updated} sector(es) actualizados; ${r.moved} tarea(s) reasignadas; ${r.unresolved} pendiente(s) requieren revisión.`,{type:r.unresolved?'warning':'success'});
                this.resp.selected=[];this.resp.users=[];
            } catch(e){this.error(e);}
            finally {this.resp.busy=false;await this.refreshResponsibilities();}
        }});
    },
});

class VisualPick extends Component {
    static template = 'radis_warehouse_dispatch.VisualPick';
    static props = ['*'];
    setup() {
        this.orm=useService('orm');this.action=useService('action');this.notification=useService('notification');this.dialog=useService('dialog');
        this.state=useState({data:null,busy:false,selected:0,error:false});
        this.taskId=this.props.action?.params?.task_id;
        onWillStart(()=>this.reload());
    }
    async reload() {
        if (this.state.busy) return;
        this.state.busy=true;this.state.error=false;
        try {
            this.state.data=await this.orm.call('radis.pick.task','visual_pick_data',[[this.taskId]]);
            if (!this.matches.some(l=>l.id===this.state.selected)) this.state.selected=this.matches[0]?.id||0;
        } catch(e) {this.state.error=true;this.state.data=null;this.notification.add(e.data?.message||e.message||'No se pudo abrir la tarea.',{type:'danger'});}
        finally {this.state.busy=false;}
    }
    get matches(){return (this.state.data?.locations||[]).filter(l=>l.match);}
    get selected(){return this.matches.find(l=>l.id===this.state.selected);}
    get gridStyle(){const loc=this.state.data?.locations||[];const cols=Math.max(1,...loc.map(l=>l.x+l.w-1));const rows=Math.max(1,...loc.map(l=>l.y+l.h-1));return `grid-template-columns:repeat(${cols},minmax(68px,1fr));grid-template-rows:repeat(${rows},minmax(50px,auto));min-width:${cols*68}px`;}
    cellStyle(l){return `grid-column:${l.x}/span ${l.w};grid-row:${l.y}/span ${l.h}`;}
    select(l){if(l.match)this.state.selected=l.id;}
    async startPicking(){
        if (!this.state.data?.can_pick || this.state.busy) return;
        this.state.busy=true;
        try {await this.orm.call('radis.pick.task','action_start',[[this.taskId]]);this.notification.add('Inicio de preparación registrado.',{type:'success'});}
        catch(e){this.notification.add(e.data?.message||e.message||'No se pudo iniciar.',{type:'danger'});}
        finally{this.state.busy=false;}
        await this.reload();
    }
    async openOperation(){
        if (!this.selected||!this.state.data.can_pick||this.state.busy) return;
        this.state.busy=true;
        try {const a=await this.orm.call('radis.pick.task','action_pick_at',[[this.taskId],this.selected.id]);this.state.busy=false;await this.action.doAction(a,{onClose:()=>this.reload()});}
        catch(e){this.notification.add(e.data?.message||e.message||'No se pudo iniciar la preparación.',{type:'danger'});}
        finally{this.state.busy=false;}
    }
    finishPartial(){
        if (!this.state.data?.can_pick || this.state.busy) return;
        this.dialog.add(ConfirmationDialog, {title:'¿Finalizar recogida con faltante?',
            body:`Quedan ${this.state.data.remaining} ${this.state.data.base_unit || this.state.data.unit}. Se guardará lo recogido y el saldo quedará pendiente para el jefe de bodega.`,
            confirmLabel:'Finalizar recogida', cancelLabel:'Seguir recogiendo', confirm:()=>this.confirmPartial()});
    }
    async confirmPartial(){
        if (this.state.busy) return;
        this.state.busy=true;
        try {
            await this.orm.call('radis.pick.task','action_finish_partial',[[this.taskId]]);
            this.notification.add('Recogida finalizada. El saldo queda pendiente para otro envío.',{type:'success'});
        } catch(e){this.notification.add(e.data?.message||e.message||'No se pudo finalizar la recogida.',{type:'danger'});}
        finally{this.state.busy=false;}
        await this.reload();
    }
    async deferBalance(){
        if (!this.state.data?.can_pick || this.state.busy) return;
        this.state.busy=true;
        try {const a=await this.orm.call('radis.pick.task','action_defer',[[this.taskId]]);this.state.busy=false;await this.action.doAction(a,{onClose:()=>this.reload()});}
        catch(e){this.notification.add(e.data?.message||e.message||'No se pudo dejar pendiente.',{type:'danger'});}
        finally{this.state.busy=false;}
    }
    async navigateQueue(method){
        if(this.state.busy)return;
        this.state.busy=true;
        try{const a=await this.orm.call('radis.pick.task',method,[]);await this.action.doAction(a);}
        catch(e){this.notification.add(e.data?.message||e.message||'No se pudo abrir la cola de trabajo.',{type:'danger'});}
        finally{this.state.busy=false;}
    }
    async openQueue(){await this.navigateQueue('action_my_pending');}
    async nextTask(){await this.navigateQueue('action_next_my_task');}
    async openTask(){await this.action.doAction({type:'ir.actions.act_window',res_model:'radis.pick.task',res_id:this.taskId,views:[[false,'form']],target:'current'});}
}
registry.category('actions').add('radis_dispatch_visual_pick',VisualPick);
