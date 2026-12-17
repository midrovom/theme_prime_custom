/** @odoo-module **/
import { Component, useState, useSubEnv } from '@odoo/owl';
import { registry } from '@web/core/registry';
import { useService } from '@web/core/utils/hooks';
import { KanbanController } from '@web/views/kanban/kanban_controller';
import { kanbanView } from '@web/views/kanban/kanban_view';

class PendingSelectionController extends KanbanController {
    setup() {
        super.setup();
        this.rwAction = useService('action');
        const sharedState = { ids: [], busy: false };
        this.rwSelection = useState(sharedState);
        useSubEnv({
            rwPendingSelection: {
                state: sharedState,
                setSelected: (id, checked) => this.rwSetSelected(id, checked),
            },
        });
    }
    rwSetSelected(id, checked) {
        if (!Number.isInteger(id) || id <= 0 || this.rwSelection.busy) return;
        const ids = this.rwSelection.ids;
        if (ids.includes(id) === checked) return;
        this.rwSelection.ids = checked ? [...ids, id] : ids.filter((value) => value !== id);
    }
    rwClear() {
        if (!this.rwSelection.busy) this.rwSelection.ids = [];
    }
    async rwPrepare() {
        const state = this.rwSelection;
        if (!state.ids.length || state.busy) return;
        state.busy = true;
        try {
            await this.rwAction.doActionButton({
                name: 'action_plan_selected',
                type: 'object',
                resModel: this.props.resModel,
                resIds: [...state.ids],
                context: { ...this.props.context },
                onClose: async () => {
                    state.ids = [];
                    await this.model.root.load();
                },
            });
        } finally {
            state.busy = false;
        }
    }
}

class PendingSelectionCard extends Component {
    static template = 'radis_warehouse_dispatch.PendingSelectionCard';
    static props = { record: Object, readonly: { type: Boolean, optional: true } };
    setup() {
        this.selection = this.env.rwPendingSelection;
        // Each card subscribes independently; updating the toolbar alone does
        // not render a KanbanRecord whose props have not changed.
        this.state = this.selection ? useState(this.selection.state) : null;
    }
    get id() { return this.props.record.resId; }
    get selected() { return this.state?.ids.includes(this.id); }
    stopCardClick() {}
    onSelectionChange(ev) {
        if (this.state?.busy) {
            ev.target.checked = this.selected;
            return;
        }
        this.selection?.setSelected(this.id, ev.target.checked);
    }
}

registry.category('views').add('radis_pending_select_kanban', {
    ...kanbanView,
    Controller: PendingSelectionController,
    buttonTemplate: 'radis_warehouse_dispatch.PendingSelectionButtons',
});
registry.category('view_widgets').add('radis_pending_select_card', { component: PendingSelectionCard });
