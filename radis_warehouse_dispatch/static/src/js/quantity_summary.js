/** @odoo-module **/
import { Component } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";

export class QuantitySummary extends Component {
    static template = "radis_warehouse_dispatch.QuantitySummary";
    static props = { ...standardFieldProps };
    get parts() {
        const [value, ...notes] = (this.props.record.data[this.props.name] || "").split(" · ");
        const [total, ...distribution] = value.split(" = ");
        return { total, distribution: distribution.join(" = "), note: notes.join(" · ") };
    }
}
registry.category("fields").add("radis_quantity_summary", {
    component: QuantitySummary,
    supportedTypes: ["char"],
});
