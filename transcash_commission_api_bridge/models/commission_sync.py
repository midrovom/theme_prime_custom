import logging

from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError

_logger = logging.getLogger(__name__)


API_NAME = "comisiones_transcash_retail"


class CommissionSync(models.Model):
    _inherit = "commission.sync"

    company_id = fields.Many2one(
        "res.company",
        string="Compañía",
        required=False,
        default=lambda self: self.env.company,
        index=True,
    )
    api_administrator_id = fields.Many2one(
        "api.administrator",
        string="Configuración API",
        compute="_compute_api_administrator_id",
        readonly=True,
    )
    api_request_url = fields.Char(
        string="URL de consulta",
        compute="_compute_api_request_url",
        readonly=True,
    )

    removed_count = fields.Integer(string="Ventas reemplazadas", readonly=True, copy=False)
    allow_empty_snapshot = fields.Boolean(
        string="Autorizar respuesta vacía", copy=False,
        help="Solo marque después de verificar que la API realmente no tiene ventas para el rango. "
             "Permite eliminar las ventas API anteriores aunque la respuesta esté vacía.",
    )
    allow_unmatched_exclusions = fields.Boolean(
        string="Autorizar descartar exclusiones sin coincidencia", copy=False,
        help="Solo marque después de revisar las exclusiones manuales de ventas que cambiaron o desaparecieron. "
             "Las exclusiones por cliente y otras configuraciones del período no se modifican.",
    )

    def _api_search_domain(self):
        self.ensure_one()
        api_model = self.env["api.administrator"].sudo()
        domain = [
            ("name", "=", API_NAME),
            ("type", "=", "get"),
            ("company_id", "=", self.company_id.id or self.env.company.id),
        ]
        if "status" in api_model._fields:
            domain.append(("status", "=", "A"))
        return domain

    def _get_api_administrator(self, required=True):
        self.ensure_one()
        api_model = self.env["api.administrator"].sudo()
        records = api_model.search(self._api_search_domain(), limit=2)
        if len(records) > 1:
            raise UserError(_(
                "Existe más de una configuración activa '%(api)s' tipo GET para "
                "la compañía %(company)s. Deje una sola configuración activa."
            ) % {
                "api": API_NAME,
                "company": self.company_id.display_name or self.env.company.display_name,
            })
        if not records and required:
            raise UserError(_(
                "No se encontró una API activa llamada '%(api)s', tipo GET, para "
                "la compañía %(company)s en api.administrator. "
                "Abra el registro de sincronización y compruebe la compañía configurada "
                "antes de volver a ejecutar."
            ) % {
                "api": API_NAME,
                "company": self.company_id.display_name or self.env.company.display_name,
            })
        return records[:1]

    @api.depends("company_id")
    def _compute_api_administrator_id(self):
        for rec in self:
            rec.api_administrator_id = rec._get_api_administrator(required=False)

    @api.depends("company_id", "date_from", "date_to")
    def _compute_api_request_url(self):
        for rec in self:
            rec.api_request_url = False
            api_record = rec._get_api_administrator(required=False)
            if api_record and rec.date_from and rec.date_to:
                try:
                    # Keep credentials out of the preview. URL contains only the
                    # configured endpoint and period dates.
                    rec.api_request_url = api_record._commission_build_request_url(
                        rec.date_from, rec.date_to
                    )
                except UserError:
                    rec.api_request_url = False

    def _fetch_remote_rows(self):
        """Use api.administrator instead of the generic commission connector."""
        self.ensure_one()
        if not self.date_from or not self.date_to:
            raise UserError(_("Indique fecha desde y fecha hasta antes de sincronizar."))
        if self.date_to < self.date_from:
            raise UserError(_("La fecha hasta no puede ser anterior a la fecha desde."))

        api_record = self._get_api_administrator(required=True)
        payload = api_record.call_commission_sales_api(self.date_from, self.date_to)

        return self._bridge_extract_rows(payload)

    @api.model
    def _bridge_extract_rows(self, payload):
        """A missing data property or an explicit partial response is not an empty snapshot."""
        if isinstance(payload, dict):
            status = payload.get("success", True)
            if status is False or status == 0 or str(status).strip().lower() in ("false", "error", "no") or payload.get("error"):
                raise UserError(_("La API respondió con error: %s") % (
                    payload.get("message") or payload.get("error") or _("Error no especificado")))
            for key in ("data", "result", "rows"):
                if key in payload:
                    rows = payload[key]
                    break
            else:
                raise UserError(_("La API no incluyó una lista de ventas (data, result o rows)."))
            if not isinstance(rows, list):
                raise UserError(_("La propiedad de ventas de la API debe ser una lista."))
            metadata = [payload]
            for key in ("pagination", "meta"):
                if isinstance(payload.get(key), dict):
                    metadata.append(payload[key])
            for info in metadata:
                if any(info.get(k) not in (None, False, 0, "", "0", "false", "False") for k in (
                    "has_more", "has_next", "next_page", "next_page_url", "next", "next_cursor", "truncated",
                )):
                    raise UserError(_("La API indica que existen más registros o una respuesta truncada. No se reemplazarán las ventas."))
                for key in ("total_count", "total_records", "recordsTotal", "total_rows"):
                    if key in info and info[key] is not None:
                        try:
                            count = int(info[key])
                        except (ValueError, TypeError, OverflowError) as exc:
                            raise UserError(_("Total de registros API inválido.")) from exc
                        if count != len(rows):
                            raise UserError(_("La API informa %(total)s registros, pero entregó %(received)s.") % {
                                "total": count, "received": len(rows),
                            })
                if info.get("total_pages") is not None:
                    try:
                        pages = int(info["total_pages"])
                    except (ValueError, TypeError, OverflowError) as exc:
                        raise UserError(_("Número de páginas API inválido.")) from exc
                    if pages > 1:
                        raise UserError(_("La API informa varias páginas. Se requiere una respuesta completa."))
        else:
            rows = payload
        if not isinstance(rows, list):
            raise UserError(_("La respuesta de '%s' debe contener una lista de ventas.") % API_NAME)
        return rows

    @api.model
    def _bridge_lock_operations(self):
        """Serialize reloads and settlement lifecycle operations database-wide.

        The base sales/period models are global (not company-specific). A shared
        lock prevents both overlapping ranges and approval/recalculation races.
        Updating the guard row also makes stale REPEATABLE READ snapshots fail
        rather than silently reusing an obsolete data snapshot.
        """
        self.env.cr.execute("SELECT pg_try_advisory_xact_lock(%s, %s)", (7843261, 1200))
        if not self.env.cr.fetchone()[0]:
            raise UserError(_("Hay otra sincronización o cálculo de comisiones en ejecución. Vuelva a intentarlo cuando termine."))
        self.env.cr.execute("""
            UPDATE ir_config_parameter
               SET write_date = timezone('UTC', clock_timestamp())
             WHERE key = %s
         RETURNING id
        """, ("transcash_commission_api_bridge.snapshot_lock",))
        if not self.env.cr.fetchone():
            raise UserError(_("Falta el control de concurrencia. Actualice el módulo API Bridge antes de continuar."))

    def _bridge_affected_periods(self):
        self.ensure_one()
        # Periods/settlements are global in the supplied base addon. Even when
        # another company is loaded, any overlapping closed period is protected.
        Period = self.env["commission.period"]
        periods = Period.sudo().search([
            ("date_start", "<=", self.date_to),
            ("date_end", ">=", self.date_from),
        ])
        settlements = self.env["commission.settlement"].sudo().search([
            ("period_id", "in", periods.ids),
        ])
        closed = periods.filtered(lambda p: p.state in ("approved", "paid"))
        closed |= settlements.filtered(lambda s: s.state in ("approved", "paid")).mapped("period_id")
        if closed:
            raise UserError(_("No se puede reemplazar ventas de períodos aprobados o pagados: %s.") % ", ".join(closed.mapped("name")))
        return Period.browse(periods.ids), self.env["commission.settlement"].browse(settlements.ids)

    def _bridge_invalidate_settlements(self, periods, settlements):
        """Clear obsolete results and analytics, keeping settings and settlement IDs."""
        if settlements:
            # Dashboard snapshots are intentionally read-only for commission
            # managers. Like _rebuild_dashboard_lines() in goal_rules, elevate
            # ONLY the derived analytics cleanup, never the sales or results.
            # run_sync already checks the manager role, locks the operation and
            # rejects closed periods before reaching this private method.
            settlements.check_access("write")
            self.env["commission.dashboard.line"].sudo().search([
                ("settlement_id", "in", settlements.ids),
            ]).unlink()
            settlements.mapped("result_ids").unlink()
            settlements.write({"state": "draft", "calculated_at": False})
        affected = periods.filtered(lambda p: p.state == "calculated")
        if affected:
            affected.write({"state": "draft"})
        return len(settlements)

    def run_sync(self):
        """Replace an authoritative snapshot; never retain a partial import."""
        self.ensure_one()
        if not (self.env.su or self.env.user.has_group("transcash_commission.group_commission_manager")):
            raise AccessError(_("Solo un administrador de comisiones puede sincronizar ventas."))
        self.check_access("write")
        if not self.company_id or self.company_id not in self.env.companies:
            raise UserError(_("Seleccione una compañía habilitada para la sincronización."))
        if not self.date_from or not self.date_to or self.date_from > self.date_to:
            raise UserError(_("Indique un rango de fechas válido."))
        self._bridge_lock_operations()
        self.write({
            "state": "running", "started_at": fields.Datetime.now(), "finished_at": False,
            "rows_received": 0, "created_count": 0, "skipped_count": 0,
            "removed_count": 0, "error_count": 0, "log_text": False,
        })
        received = 0
        try:
            # The base run_sync commits partial successes; do not call it here.
            # The outer savepoint rolls back deletes, inserts, master creation,
            # settlement invalidation and dashboard cleanup together.
            with self.env.cr.savepoint():
                periods, settlements = self._bridge_affected_periods()
                rows = self._fetch_remote_rows()
                if not isinstance(rows, list):
                    raise UserError(_("La respuesta de ventas no es una lista válida."))
                received = len(rows)
                result = self.env["commission.sale"]._bridge_replace_snapshot(rows, self)
                invalidated = self._bridge_invalidate_settlements(periods, settlements)
                log = _("Recarga completa: %(received)s recibidas, %(removed)s anteriores eliminadas, "
                        "%(created)s insertadas; %(invalidated)s liquidaciones pendientes de recalcular.") % {
                    "received": received, "removed": result["removed"], "created": result["created"],
                    "invalidated": invalidated,
                }
                if result["unmatched_exclusions"]:
                    log += "\n" + _("Exclusiones sin coincidencia descartadas con autorización: %s.") % result["unmatched_exclusions"]
                self.write({
                    "state": "done", "finished_at": fields.Datetime.now(), "rows_received": received,
                    "created_count": result["created"], "removed_count": result["removed"],
                    "skipped_count": 0, "error_count": 0, "log_text": log,
                    "allow_empty_snapshot": False, "allow_unmatched_exclusions": False,
                })
                result["invalidated"] = invalidated
            return result
        except Exception as exc:
            _logger.exception("Error en la recarga completa de ventas de comisiones")
            message = _("No se reemplazaron las ventas anteriores. %s") % str(exc)
            self.write({
                "state": "error", "finished_at": fields.Datetime.now(), "rows_received": received,
                "created_count": 0, "removed_count": 0, "skipped_count": 0,
                "error_count": 1, "log_text": message,
                "allow_empty_snapshot": False, "allow_unmatched_exclusions": False,
            })
            return {"created": 0, "skipped": 0, "removed": 0, "errors": [message]}

    def action_run(self):
        self.ensure_one()
        result = self.run_sync()
        return self._bridge_notification(result)

    @api.model
    def _bridge_notification(self, result):
        errors = result["errors"]
        message = ("\n".join(errors[:3]) if errors else _(
            "Ventas anteriores reemplazadas: %(removed)s. Ventas cargadas: %(created)s. "
            "Liquidaciones pendientes de recalcular: %(invalidated)s."
        ) % {"removed": result["removed"], "created": result["created"],
             "invalidated": result.get("invalidated", 0)})
        return {"type": "ir.actions.client", "tag": "display_notification", "params": {
            "title": _("Recarga de ventas"), "message": message,
            "type": "warning" if errors else "success", "sticky": bool(errors),
            "next": {"type": "ir.actions.client", "tag": "reload"},
        }}
