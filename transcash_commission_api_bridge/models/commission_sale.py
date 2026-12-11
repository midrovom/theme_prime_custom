import hashlib
import json
import math
from collections import Counter, defaultdict, deque
import re
import unicodedata
from decimal import Decimal, InvalidOperation

from odoo import api, fields, models, _
from odoo.exceptions import UserError

API_SOURCE = "comisiones_transcash_retail"

# Keep the order aligned with transcash_commission.models.sale.API_FIELDS.
SOURCE_FIELDS = [
    "Tipo", "Numero", "Factura", "Fecha_Registro", "Vence", "Cliente",
    "Vendedor", "CodVendedor", "bodega", "Linea", "Marca", "Codproducto",
    "nProducto", "Cantidad", "costo", "Total_Costo", "Total_Precio",
    "Porc_Descuento", "pTarjeta", "Total_Neto", "Indica_Precio", "Descuento",
    "Utilidad", "PorcUtilidad", "Forma_pago", "Proveedor", "Origen",
    "localidad", "nLocal",
]

DATE_FIELDS = {"Fecha_Registro", "Vence"}
NUMERIC_FIELDS = {
    "Cantidad", "costo", "Total_Costo", "Total_Precio", "Porc_Descuento",
    "pTarjeta", "Total_Neto", "Indica_Precio", "Descuento", "Utilidad",
    "PorcUtilidad",
}


def _normalize_text(value):
    text = unicodedata.normalize("NFKC", str(value or ""))
    # API values historically contain padded fixed-width strings and line breaks.
    text = re.sub(r"\s+", " ", text).strip()
    return text.casefold()


def _normalize_decimal(value):
    if value in (None, ""):
        return "0"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float, Decimal)):
        text = str(value)
    else:
        text = str(value).strip().replace(" ", "")
        if "," in text and "." not in text:
            text = text.replace(",", ".")
        elif "," in text and "." in text:
            text = text.replace(",", "")
    try:
        number = Decimal(text)
    except (InvalidOperation, ValueError):
        # Let the base importer report the precise numeric validation error later.
        return _normalize_text(value)
    if number == 0:
        return "0"
    normalized = number.normalize()
    # Avoid scientific notation so 12000, 12000.0 and "12000.000" hash equally.
    result = format(normalized, "f")
    if "." in result:
        result = result.rstrip("0").rstrip(".")
    return result or "0"


class CommissionSale(models.Model):
    _inherit = "commission.sale"

    api_bridge_source = fields.Char(
        string="Origen API bridge",
        readonly=True,
        copy=False,
        index=True,
    )
    api_bridge_key = fields.Char(
        string="Clave API bridge",
        readonly=True,
        copy=False,
        index=True,
        help="Clave determinística usada para que una resincronización no duplique ventas.",
    )

    _sql_constraints = [
        (
            "commission_sale_api_bridge_key_unique",
            "unique(api_bridge_source, api_bridge_key)",
            "La venta ya fue importada desde esta fuente API.",
        ),
    ]

    @api.model
    def _bridge_normalized_mapping(self, mapping):
        canonical = []
        for field_name in SOURCE_FIELDS:
            value = mapping.get(field_name)
            if field_name in DATE_FIELDS:
                if not value:
                    normalized = ""
                else:
                    try:
                        parsed = self._parse_date(value)
                        normalized = parsed.isoformat() if parsed else ""
                    except Exception:
                        normalized = _normalize_text(value)
            elif field_name in NUMERIC_FIELDS:
                normalized = _normalize_decimal(value)
            else:
                normalized = _normalize_text(value)
            canonical.append(normalized)
        return canonical

    @api.model
    def _bridge_row_hash(self, mapping):
        payload = json.dumps(
            self._bridge_normalized_mapping(mapping),
            ensure_ascii=False,
            separators=(",", ":"),
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    @api.model
    def _bridge_source_name(self, sync=None):
        company = sync.company_id if sync and "company_id" in sync._fields else self.env.company
        company_id = company.id or self.env.company.id
        return "%s:%s" % (API_SOURCE, company_id)

    @api.model
    def _bridge_key(self, row_hash, occurrence):
        raw = "%s:%s" % (row_hash, int(occurrence or 1))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    @api.model
    def _bridge_prepare_snapshot(self, rows, sync):
        """Validate the entire remote dataset before changing a single sale."""
        required = {
            "Tipo", "Fecha_Registro", "Cliente", "CodVendedor", "localidad",
            "nProducto", "Codproducto", "Origen", "Cantidad", "Total_Neto",
            "Total_Precio", "Utilidad",
        }
        required_numbers = {"Cantidad", "Total_Neto", "Total_Precio", "Utilidad"}
        def norm_key(value):
            return re.sub(r"[^a-z0-9]", "", str(value or "").strip().lower())

        source = self._bridge_source_name(sync)
        occurrences = Counter()
        prepared = []
        for index, row in enumerate(rows, 1):
            try:
                if isinstance(row, dict):
                    keys = {norm_key(key) for key in row}
                    missing = sorted(key for key in required if norm_key(key) not in keys)
                    if missing:
                        raise UserError(_("Faltan columnas: %s") % ", ".join(missing))
                elif not isinstance(row, (tuple, list)) or len(row) != len(SOURCE_FIELDS):
                    raise UserError(_("Se esperan exactamente %s columnas, incluida Cantidad.") % len(SOURCE_FIELDS))
                mapping = self._row_as_mapping(row)
                if not str(mapping.get("Tipo") or "").strip() or not any(
                    str(mapping.get(key) or "").strip() for key in ("Numero", "Factura")
                ):
                    raise UserError(_("Falta el tipo o la identificación del documento."))
                for key in NUMERIC_FIELDS:
                    value = mapping.get(key)
                    if key in required_numbers and (value is None or str(value).strip() == ""):
                        raise UserError(_("Falta el valor numérico de %s.") % key)
                    if not math.isfinite(self._to_float(value)):
                        raise UserError(_("El valor de %s no es un número finito.") % key)
                vals = self._mapping_to_vals(mapping)
                date = vals["registration_date"]
                if not date or not sync.date_from <= date <= sync.date_to:
                    raise UserError(_("Fecha de registro fuera del rango solicitado: %s") % date)
                row_hash = self._bridge_row_hash(mapping)
                occurrences[row_hash] += 1
                key = self._bridge_key(row_hash, occurrences[row_hash])
                vals.update({
                    "api_bridge_source": source,
                    "api_bridge_key": key,
                    "fingerprint": hashlib.sha1(
                        ("api-bridge:%s:%s" % (source, key)).encode("utf-8")
                    ).hexdigest(),
                    "sync_id": sync.id,
                })
                prepared.append((row_hash, vals))
            except Exception as exc:
                raise UserError(_("Fila %(row)s inválida: %(error)s") % {
                    "row": index, "error": str(exc),
                }) from exc
        return prepared

    @api.model
    def _bridge_snapshot_domain(self, sync):
        """Scope to the API and company, including identifiable legacy imports."""
        source = self._bridge_source_name(sync)
        company_id = sync.company_id.id
        date_domain = [
            ("registration_date", ">=", sync.date_from),
            ("registration_date", "<=", sync.date_to),
        ]
        # A previous version backfilled source keys without checking the company.
        # Never guess when the historical sync and source disagree.
        Audit = self.sudo()
        conflict = Audit.search(date_domain + [
            "|",
            "&", ("api_bridge_source", "=", source),
            "&", ("sync_id.company_id", "!=", False),
                 ("sync_id.company_id", "!=", company_id),
            "&", ("api_bridge_source", "=like", API_SOURCE + ":%"),
            "&", ("api_bridge_source", "!=", source),
                 ("sync_id.company_id", "=", company_id),
        ], limit=1)
        if conflict:
            raise UserError(_(
                "La venta ID %s tiene un origen API y una compañía de sincronización contradictorios. "
                "Revise su procedencia antes de reemplazar el período."
            ) % conflict.id)
        ambiguous = Audit.search(date_domain + [
            ("api_bridge_source", "=", False),
            ("sync_id.company_id", "=", False),
            "|", ("raw_payload", "!=", False), ("sync_id", "!=", False),
        ], limit=1)
        if ambiguous:
            raise UserError(_(
                "La venta histórica ID %s tiene datos importados pero no identifica una compañía/fuente. "
                "No se eliminará información de procedencia incierta. Revise la venta y su sincronización."
            ) % ambiguous.id)
        return date_domain + [
            "|", ("api_bridge_source", "=", source),
            "&", ("api_bridge_source", "=", False),
                 ("sync_id.company_id", "=", company_id),
        ]

    @api.model
    def _bridge_preserve_manual_exclusions(self, previous, prepared, sync):
        """Keep manual sale exclusions; never silently start paying an excluded row."""
        incoming = defaultdict(deque)
        for row_hash, vals in prepared:
            incoming[row_hash].append(vals)
        unmatched = []
        for sale in previous.filtered(lambda row: row.excluded or row.exclusion_reason):
            try:
                row_hash = self._bridge_row_hash(self._row_as_mapping(json.loads(sale.raw_payload)))
            except (TypeError, ValueError, UserError):
                row_hash = None
            if row_hash and incoming[row_hash]:
                vals = incoming[row_hash].popleft()
                vals.update({"excluded": sale.excluded, "exclusion_reason": sale.exclusion_reason})
            else:
                unmatched.append(sale.id)
        if unmatched and not sync.allow_unmatched_exclusions:
            raise UserError(_(
                "Hay exclusiones manuales sin coincidencia en la respuesta nueva (ventas ID: %s). "
                "Revise si cambiaron o desaparecieron los documentos. Solo después de revisar, "
                "autorice descartar las exclusiones sin coincidencia en la sincronización."
            ) % ", ".join(map(str, unmatched[:10])))
        return len(unmatched)

    @api.model
    def _bridge_replace_snapshot(self, rows, sync):
        """Called exclusively by run_sync, inside the outer atomic savepoint."""
        domain = self._bridge_snapshot_domain(sync)
        previous = self.sudo().search(domain, order="id")
        # Read via sudo for complete scope, but execute deletes and inserts with
        # the actual user rights, not sudo.
        previous = self.browse(previous.ids)
        if not rows and previous and not sync.allow_empty_snapshot:
            raise UserError(_(
                "La API devolvió cero ventas. Se conservaron las ventas existentes. "
                "Si comprobó que el período realmente está vacío, habilite 'Autorizar respuesta vacía' "
                "en el registro de sincronización y vuelva a ejecutarlo."
            ))
        prepared = self._bridge_prepare_snapshot(rows, sync)
        unmatched = self._bridge_preserve_manual_exclusions(previous, prepared, sync)
        removed = len(previous)
        if previous:
            previous.unlink()
        # Odoo create_multi preserves all master-data hooks, including clients.
        # No per-row savepoints: any failure rolls back the entire replacement.
        batch_size = 500
        created = 0
        for start in range(0, len(prepared), batch_size):
            batch = [vals for _, vals in prepared[start:start + batch_size]]
            # Include archived masters so their unique codes/names are reused,
            # rather than attempting to create duplicates during a reload.
            records = self.with_context(active_test=False).create(batch)
            if len(records) != len(batch):
                raise UserError(_("La cantidad de ventas insertadas no coincide con el lote recibido."))
            created += len(records)
        self.flush_model()
        actual = self.sudo().search_count(domain)
        if created != len(rows) or actual != len(rows):
            raise UserError(_("La cantidad final de ventas no coincide con la respuesta de la API."))
        return {"created": created, "skipped": 0, "errors": [],
                "removed": removed, "unmatched_exclusions": unmatched}

    @api.model
    def import_rows(self, rows, sync=None):
        """Retain direct non-sync imports; do not allow an incremental sync path."""
        if sync:
            raise UserError(_("Las importaciones vinculadas a una sincronización deben usar commission.sync.run_sync()."))
        return super().import_rows(rows, sync=sync)
