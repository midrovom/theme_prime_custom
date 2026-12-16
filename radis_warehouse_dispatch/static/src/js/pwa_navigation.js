/** @odoo-module **/
import { Component, useState, onMounted, onWillUnmount, useEffect, useRef } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useBus, useService } from "@web/core/utils/hooks";
import { ROOT, buildNavigation, currentTab, COMPACT_QUERY, isCompactDevice } from "./pwa_menu_logic";

export class WarehouseBottomNavigation extends Component {
    static template = "radis_warehouse_dispatch.BottomNavigation";
    setup() {
        this.menu = useService("menu");
        this.action = useService("action");
        this.notification = useService("notification");
        this.moreButton = useRef("moreButton");
        this.closeButton = useRef("closeButton");
        this.state = useState({nav: null, active: "dispatch", more: false, busy: false});
        this.deviceMedia = window.matchMedia(COMPACT_QUERY);
        this.deviceChanged = () => this.refresh();
        onMounted(() => {
            if (this.deviceMedia.addEventListener) this.deviceMedia.addEventListener("change", this.deviceChanged);
            else if (this.deviceMedia.addListener) this.deviceMedia.addListener(this.deviceChanged);
            this.refresh();
        });
        onWillUnmount(() => {
            if (this.deviceMedia.removeEventListener) this.deviceMedia.removeEventListener("change", this.deviceChanged);
            else if (this.deviceMedia.removeListener) this.deviceMedia.removeListener(this.deviceChanged);
        });
        useBus(this.env.bus, "MENUS:APP-CHANGED", () => this.refresh());
        useBus(this.env.bus, "ACTION_MANAGER:UI-UPDATED", () => this.refresh());
        useEffect(
            (enabled) => {
                document.body.classList.toggle("radis_warehouse_pwa", enabled);
                return () => document.body.classList.remove("radis_warehouse_pwa");
            },
            () => [Boolean(this.state.nav)]
        );
        useEffect(
            (open) => { if (open) this.closeButton.el?.focus(); },
            () => [this.state.more]
        );
    }
    refresh() {
        // If the active app is no longer Smart Warehouse, restore the native UI.
        // A custom theme with a different menu service must not block the web client.
        try {
            const app = this.menu.getCurrentApp();
            if (!app || app.xmlid !== ROOT || !isCompactDevice(this.deviceMedia.matches, window.navigator)) {
                this.state.nav = null;
                this.state.more = false;
                return;
            }
            this.state.nav = buildNavigation(this.menu.getMenuAsTree(app.id));
            if (!this.state.nav) this.state.more = false;
            this.state.active = currentTab(this.state.nav, this.action.currentController?.action, this.state.active);
        } catch (error) {
            this.state.nav = null;
            this.state.more = false;
        }
    }
    toggleMore() {
        if (!this.state.busy) this.state.more ? this.closeMore() : this.state.more = true;
    }
    closeMore() {
        this.state.more = false;
        this.moreButton.el?.focus();
    }
    onKeydown(ev) {
        if (ev.key === "Escape" && this.state.more) {
            ev.preventDefault();
            this.closeMore();
        }
    }
    async openMenu(menu, tab) {
        if (!menu || this.state.busy) return;
        this.state.busy = true;
        this.state.more = false;
        try {
            await this.menu.selectMenu(menu.id);
            this.state.active = tab;
        } catch (error) {
            this.notification.add("No se pudo abrir la opción. Intente nuevamente.", {type: "warning"});
        } finally {
            this.state.busy = false;
            this.refresh();
        }
    }
}
registry.category("main_components").add("radis_warehouse_dispatch.bottom_navigation", {Component: WarehouseBottomNavigation});
