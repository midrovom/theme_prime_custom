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
        this.rwSelection = useState({ ids: [], busy: false });
        useSubEnv({
            rwPendingSelection: {
                state: this.rwSelection,
                toggle: (id) => this.rwToggle(id),
            },
        });
    }
    rwToggle(id) {
        if (!Number.isInteger(id) || id <= 0 || this.rwSelection.busy) return;
        const ids = this.rwSelection.ids;
        this.rwSelection.ids = ids.includes(id) ? ids.filter((value) => value !== id) : [...ids, id];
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
    get id() { return this.props.record.resId; }
    get state() { return this.env.rwPendingSelection?.state; }
    get selected() { return this.state?.ids.includes(this.id); }
    toggle() { this.env.rwPendingSelection?.toggle(this.id); }
}

registry.category('views').add('radis_pending_select_kanban', {
    ...kanbanView,
    Controller: PendingSelectionController,
    buttonTemplate: 'radis_warehouse_dispatch.PendingSelectionButtons',
});
registry.category('view_widgets').add('radis_pending_select_card', { component: PendingSelectionCard });
