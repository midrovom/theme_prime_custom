import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';

const source = readFileSync(new URL('../static/src/js/pending_selection.js', import.meta.url), 'utf8')
    .replace(/^import .+;$/gm, '');
const template = readFileSync(new URL('../static/src/xml/pending_selection.xml', import.meta.url), 'utf8');

function setup(onClick) {
    const registryData = {};
    const env = {};
    const rpc = { doActionButton: onClick };
    vm.runInNewContext(source, {
        Component: class {},
        KanbanController: class { setup() {} },
        kanbanView: { type: 'kanban' },
        useState: (state) => state,
        useSubEnv: (data) => Object.assign(env, data),
        useService: () => rpc,
        registry: { category: () => ({ add: (key, value) => { registryData[key] = value; } }) },
    });
    const view = new registryData.radis_pending_select_kanban.Controller();
    const model = { loadCount: 0, async load() { this.loadCount++; } };
    view.model = { root: model };
    view.props = { resModel: 'radis.dispatch.pending.document', context: { lang: 'es_EC' } };
    view.setup();
    function card(id) {
        const card = new registryData.radis_pending_select_card.component();
        card.env = env;
        card.props = { record: { resId: id } };
        card.setup();
        return card;
    }
    return { view, model, card };
}

test('card A and C call existing bulk button, no form open, no duplicate RPC', async () => {
    const requests = [];
    let resolve;
    const { view, model, card } = setup((request) => {
        requests.push(request);
        return new Promise((done) => { resolve = done; });
    });
    const a = card(1), c = card(3);
    a.onSelectionChange({ target: { checked: true } });
    c.onSelectionChange({ target: { checked: true } });
    c.onSelectionChange({ target: { checked: true } });
    assert.equal(a.selected, true);
    assert.equal(c.selected, true);
    card(-1).onSelectionChange({ target: { checked: true } });
    const inProgress = view.rwPrepare();
    await view.rwPrepare();
    assert.equal(requests.length, 1);
    assert.equal(requests[0].name, 'action_plan_selected');
    assert.equal(requests[0].resModel, 'radis.dispatch.pending.document');
    assert.deepEqual(Array.from(requests[0].resIds), [1,3]);
    assert.equal(requests[0].context.lang, 'es_EC');
    await requests[0].onClose();
    assert.equal(model.loadCount, 1);
    assert.equal(a.selected, false);
    resolve();
    await inProgress;
    assert.equal(view.rwSelection.ids.length, 0);
    assert.match(template, /t-on-click\.stop="stopCardClick"/);
});

test('clear/toggle off and failed request keep selection recoverable', async () => {
    const { view, card } = setup(async () => { throw Error('RPC failed'); });
    card(2).onSelectionChange({ target: { checked: true } });
    card(2).onSelectionChange({ target: { checked: false } });
    assert.equal(view.rwSelection.ids.length, 0);
    card(3).onSelectionChange({ target: { checked: true } });
    await assert.rejects(view.rwPrepare(), /RPC failed/);
    assert.equal(view.rwSelection.busy, false);
    assert.equal(card(3).selected, true);
    view.rwClear();
    assert.equal(card(3).selected, false);
});
