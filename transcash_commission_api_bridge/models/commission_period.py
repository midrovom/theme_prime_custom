from odoo import api, models, _
from odoo.exceptions import UserError


class CommissionPeriod(models.Model):
    _inherit = "commission.period"

    def action_import_api(self):
        self.ensure_one()
        if self.state in ("approved", "paid", "cancelled"):
            raise UserError(_("No se puede sincronizar un período aprobado, pagado o cancelado."))
        sync = self.env["commission.sync"].create({
            "name": _("Recarga %(start)s a %(end)s") % {"start": self.date_start, "end": self.date_end},
            "date_from": self.date_start, "date_to": self.date_end,
            # Do not force env.company: preserve the original ORM defaults,
            # including default_company_id in the context and ir.default.
        })
        return sync._bridge_notification(sync.run_sync())

    def action_approve(self):
        self.env["commission.sync"]._bridge_lock_operations()
        return super().action_approve()

    def action_mark_paid(self):
        self.env["commission.sync"]._bridge_lock_operations()
        return super().action_mark_paid()

    def action_reset_draft(self):
        self.env["commission.sync"]._bridge_lock_operations()
        return super().action_reset_draft()


class CommissionSettlement(models.Model):
    _inherit = "commission.settlement"

    @api.model
    def create_or_recalculate(self, period):
        self.env["commission.sync"]._bridge_lock_operations()
        return super().create_or_recalculate(period)

    def action_rebuild_dashboard(self):
        self.env["commission.sync"]._bridge_lock_operations()
        if any(s.state == "draft" or s.period_id.state == "draft" for s in self):
            raise UserError(_("Primero calcule nuevamente la liquidación antes de actualizar el dashboard."))
        return super().action_rebuild_dashboard()
