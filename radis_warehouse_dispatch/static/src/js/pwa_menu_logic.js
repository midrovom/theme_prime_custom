/** @odoo-module **/
/* Derive navigation exclusively from Odoo's already permission-filtered menu tree. */
export const ROOT = "radis_smart_warehouse.menu_root";
const ORGANIZE = "radis_warehouse_dispatch.menu_warehouse_organize";
const DASHBOARD = "radis_smart_warehouse.menu_dashboard";
const PENDING = "radis_warehouse_dispatch.menu_pending";
const MY_TASKS = "radis_warehouse_dispatch.menu_pick_tasks";
const DESK = "radis_warehouse_dispatch.menu_pick_desk";
const READY = "radis_warehouse_dispatch.menu_ready";
const DISPATCH = "radis_warehouse_dispatch.menu_dispatch";

export function menuLeaves(tree) {
    if (!tree) return [];
    const children = Array.isArray(tree.childrenTree) ? tree.childrenTree : [];
    return children.length ? children.flatMap(menuLeaves) : tree.actionID ? [tree] : [];
}

export function buildNavigation(tree) {
    if (!tree || tree.xmlid !== ROOT) return null;
    const leaves = menuLeaves(tree);
    const find = (xmlid) => leaves.find((m) => m.xmlid === xmlid);
    const organize = find(ORGANIZE) || find(DASHBOARD);
    const dispatch = find(PENDING) || find(MY_TASKS);
    // Do not change the normal Odoo UI if the user has no dispatch menu.
    if (!organize || !dispatch) return null;
    const desk = find(DESK) || null;
    const excluded = new Set([organize.id, dispatch.id, desk?.id]);
    const sections = [];
    function visit(node, heading) {
        const children = node.childrenTree || [];
        if (children.length) {
            const names = {
                [ROOT]: "",
                [DISPATCH]: "Despachos",
                "radis_smart_warehouse.menu_config": "Configuración de ubicaciones",
                "radis_warehouse_dispatch.menu_settings": "Configuración de despachos",
            };
            const next = Object.prototype.hasOwnProperty.call(names, node.xmlid) ? names[node.xmlid] : node.name;
            for (const child of children) visit(child, next || heading);
        } else if (node.actionID && !excluded.has(node.id)) {
            const title = heading || "Ubicaciones";
            let section = sections.find((s) => s.title === title);
            if (!section) {
                section = {title, items: []};
                sections.push(section);
            }
            section.items.push(node);
        }
    }
    visit(tree, "");
    return {organize, dispatch, desk, ready: find(READY) || null, dispatchLabel: dispatch.xmlid === PENDING ? "Planificar" : "Mis tareas", organizeLabel: organize.xmlid === ORGANIZE ? "Organizar" : "Ubicaciones", sections};
}

export function currentTab(nav, action, fallback = "dispatch") {
    if (!nav || !action) return fallback;
    if (action.id && action.id === nav.organize.actionID) return "organize";
    if (action.id && action.id === nav.dispatch.actionID) return "dispatch";
    if (action.id && nav.desk && (action.id === nav.desk.actionID || action.id === nav.ready?.actionID)) return "desk";
    if (action.id && nav.sections.some((s) => s.items.some((m) => m.actionID === action.id))) return "more";
    if (action.tag === "radis_dispatch_visual_pick" || action.res_model === "radis.pick.task" ||
        action.res_model === "radis.dispatch.pending.document" || action.res_model === "radis.pick.order" ||
        action.res_model === "radis.dispatch") return "dispatch";
    if (action.tag === "radis_smart_warehouse.dashboard") return "organize";
    return fallback;
}

// Compact viewport OR actual mobile/tablet. Preserve top desktop menus even on
// a large touchscreen laptop with a mouse; iPads in desktop-UA mode are tablets.
export const COMPACT_QUERY = "(max-width: 767px), (pointer: coarse) and (hover: none)";
export function isCompactDevice(matches, device = {}) {
    const agent = device.userAgent || "";
    return Boolean(matches || device.userAgentData?.mobile
        || /Android|iPhone|iPad|iPod|Mobile/i.test(agent)
        || (device.platform === "MacIntel" && Number(device.maxTouchPoints) > 1));
}
