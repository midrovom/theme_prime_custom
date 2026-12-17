/* Browser integration smoke: node tests/browser_r1271_pending_selection.cjs /path/to/odoo/owl.js
 * Uses Odoo 18's actual Owl runtime, real touch/click events and the addon's
 * production templates. The surrounding Kanban and RPC are substitutes. */
const { chromium } = require('playwright');
const { readFileSync } = require('node:fs');
const { join } = require('node:path');
const assert = require('node:assert/strict');
const root = process.env.RADIS_ADDON_ROOT || join(__dirname, '..');
const read = (file) => readFileSync(join(root,file),'utf8');
const source = read('static/src/js/pending_selection.js').replace(/^import .+;$/gm, '');
const templates = read('static/src/xml/pending_selection.xml').replace(/^<\?xml.*\?>\s*/,'');
const appTemplate = `<t t-name="Harness">
  <div class="radis_pending_select_cards">
    <t t-call="radis_warehouse_dispatch.PendingSelectionButtons"/>
    <div class="o_kanban_record" t-on-click="openDocument"><Card record="first"/></div>
    <div class="o_kanban_record" t-on-click="openDocument"><Card record="second"/></div>
    <div class="o_kanban_record" t-on-click="openDocument"><Card record="third"/></div>
  </div>
</t>`;
const xml = templates.replace('</templates>', appTemplate + '</templates>');

(async () => {
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM || '/usr/bin/chromium', args: ['--no-sandbox'], headless: true });
    try {
        const page = await browser.newPage({ viewport: { width: 768, height: 900 }, isMobile: true, hasTouch: true, deviceScaleFactor: 1 });
        const errors = [];
        page.on('pageerror', e => errors.push(e.message));
        await page.setContent('<meta name="viewport" content="width=device-width, initial-scale=1"><div id="demo"></div>');
        await page.addScriptTag({path: process.argv[2]});
        if (!process.env.RADIS_BASELINE) await page.addStyleTag({content: read('static/src/css/pending_selection.css')});
        await page.addScriptTag({content: `
            const { Component, useState, useSubEnv } = owl;
            window.opens = 0;
            window.calls = [];
            const registryData = {};
            const registry = { category: () => ({ add: (k, v) => registryData[k]=v }) };
            const useService = () => ({ doActionButton: async (params) => { window.calls.push(params); } });
            const kanbanView = {};
            class KanbanController extends Component { setup() {} }
            ${source}
            class Harness extends registryData.radis_pending_select_kanban.Controller {
                static template = "Harness";
                static components = { Card: registryData.radis_pending_select_card.component };
                first = {resId:1};
                second = {resId:2};
                third = {resId:3};
                props = { showButtons:true, resModel:"radis.dispatch.pending.document", context:{} };
                openDocument() { window.opens++; }
                model = {root:{load:async()=>{}}};
            }
            owl.mount(Harness, document.querySelector('#demo'), { templates: ${JSON.stringify(xml)} });
        `});
        const cards = page.locator('.o_kanban_record');
        const selector = process.env.RADIS_BASELINE ? 'button' : 'label';
        await cards.nth(0).locator(selector).tap();
        await page.getByRole('button', {name:'Enviar a preparar (1)',exact:true}).waitFor();
        await cards.nth(0).getByText('Seleccionado', {exact:true}).waitFor({timeout:1600});
        await cards.nth(2).locator(selector).tap();
        await page.getByRole('button', {name:'Enviar a preparar (2)',exact:true}).waitFor();
        assert(await cards.nth(0).getByRole('checkbox').isChecked());
        assert(!(await cards.nth(1).getByRole('checkbox').isChecked()));
        assert(await cards.nth(2).getByRole('checkbox').isChecked());
        assert.match(await cards.nth(2).locator('label').getAttribute('class'), /radis_pending_checkbox_selected/);
        assert.notEqual(await cards.nth(2).evaluate(el=>getComputedStyle(el).boxShadow), 'none');
        assert.equal(await page.evaluate(()=>window.opens), 0);
        await page.getByRole('button', {name:'Enviar a preparar (2)',exact:true}).tap();
        assert.deepEqual(await page.evaluate(()=>window.calls.map(({name,resIds})=>[name,resIds])), [['action_plan_selected',[1,3]]]);
        await cards.nth(0).locator(selector).tap();
        await page.getByRole('button', {name:'Enviar a preparar (1)',exact:true}).waitFor();
        assert(!(await cards.nth(0).getByRole('checkbox').isChecked()));
        await page.getByRole('button', {name:'Limpiar selección'}).tap();
        await page.getByRole('button', {name:/Enviar a preparar/}).waitFor({state:'hidden'});
        assert.equal(await page.locator('input:checked').count(),0);
        assert.deepEqual(errors, []);
        console.log('Owl + Chromium táctil: marca, borde, contador, envío [1,3], desmarca y limpia.');
    } finally {
        await browser.close();
    }
})().catch(e=>{ console.error(e);process.exitCode=1; });
