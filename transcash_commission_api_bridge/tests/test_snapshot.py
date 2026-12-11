from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestCommissionSnapshot(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.Sale = cls.env["commission.sale"]
        cls.Sync = cls.env["commission.sync"]
        cls.Period = cls.env["commission.period"]
        cls.period = cls.Period.create({
            "name": "Prueba recarga enero 2099", "date_start": "2099-01-01", "date_end": "2099-01-31",
        })
        cls.sync = cls.Sync.create({
            "date_from": "2099-01-01", "date_to": "2099-01-31", "company_id": cls.env.company.id,
        })

    def row(self, number="snapshot-1", total=100, date="2099.01.05"):
        return {
            "Tipo": "FA", "Numero": number, "Factura": number,
            "Fecha_Registro": date, "Vence": date, "Cliente": "TEST SNAPSHOT CLIENT",
            "Vendedor": "TEST SNAPSHOT SELLER", "CodVendedor": "SNAP2099",
            "bodega": "SNP", "Linea": "CERAMICA", "Marca": "SNP",
            "Codproducto": "SNP1", "nProducto": "CERAMICA SNAPSHOT", "Cantidad": 2,
            "costo": 10, "Total_Costo": 20, "Total_Precio": total,
            "Porc_Descuento": 0, "pTarjeta": 0, "Total_Neto": total,
            "Indica_Precio": 0, "Descuento": 0, "Utilidad": total - 20,
            "PorcUtilidad": 0, "Forma_pago": "", "Proveedor": "", "Origen": "Local",
            "localidad": "SNP2099", "nLocal": "TEST SNAPSHOT LOCAL",
        }

    def run_rows(self, rows, sync=None):
        sync = sync or self.sync
        with patch.object(type(sync), "_fetch_remote_rows", return_value=rows):
            return sync.run_sync()

    def own_sales(self):
        return self.Sale.search([
            ("api_bridge_source", "=", self.Sale._bridge_source_name(self.sync)),
            ("registration_date", ">=", self.sync.date_from),
            ("registration_date", "<=", self.sync.date_to),
        ])

    def test_replace_repeat_update_delete(self):
        first = self.run_rows([self.row(), self.row("snapshot-2", 200)])
        self.assertEqual(first["created"], 2, first["errors"])
        second = self.run_rows([self.row(), self.row("snapshot-2", 200)])
        self.assertEqual((second["removed"], second["created"]), (2, 2), second["errors"])
        third = self.run_rows([self.row(total=150)])
        self.assertEqual((third["removed"], third["created"]), (2, 1), third["errors"])
        self.assertEqual(self.own_sales().mapped("total_net"), [150])

    def test_identical_occurrences_are_not_collapsed(self):
        row = self.row()
        result = self.run_rows([row, row])
        self.assertEqual(result["created"], 2, result["errors"])
        self.assertEqual(len(set(self.own_sales().mapped("api_bridge_key"))), 2)
        result = self.run_rows([row, row])
        self.assertEqual(result["removed"], 2, result["errors"])
        self.assertEqual(len(self.own_sales()), 2)

    def test_insert_failure_rolls_back_deletion(self):
        self.assertFalse(self.run_rows([self.row()])["errors"])
        ids = self.own_sales().ids
        with patch.object(type(self.Sale), "create", side_effect=UserError("Simulated insert failure")):
            result = self.run_rows([self.row(total=300)])
        self.assertTrue(result["errors"])
        self.assertEqual(self.own_sales().ids, ids)
        self.assertEqual(self.own_sales().mapped("total_net"), [100])
        self.assertEqual(self.sync.state, "error")
        self.assertEqual(self.sync.removed_count, 0)

    def test_api_failure_and_invalid_rows(self):
        self.assertFalse(self.run_rows([self.row()])["errors"])
        ids = self.own_sales().ids
        with patch.object(type(self.sync), "_fetch_remote_rows", side_effect=UserError("Sin conexión")):
            self.assertTrue(self.sync.run_sync()["errors"])
        for row in (self.row(date="2099.02.01"), dict(self.row(), Total_Neto="NaN"), {"Tipo": "FA"}):
            self.assertTrue(self.run_rows([row])["errors"])
            self.assertEqual(self.own_sales().ids, ids)

    def test_empty_requires_explicit_permission(self):
        self.assertFalse(self.run_rows([self.row()])["errors"])
        self.assertTrue(self.run_rows([])["errors"])
        self.assertEqual(len(self.own_sales()), 1)
        self.sync.allow_empty_snapshot = True
        result = self.run_rows([])
        self.assertFalse(result["errors"])
        self.assertEqual(result["removed"], 1)
        self.assertFalse(self.own_sales())
        self.assertFalse(self.sync.allow_empty_snapshot)

    def test_legacy_and_outside_scope(self):
        legacy = self.Sale.create(dict(self.Sale._mapping_to_vals(self.row()), sync_id=self.sync.id))
        manual = self.Sale.create({"registration_date": "2099-01-05", "total_net": 777})
        outside = self.Sale.create({"registration_date": "2099-02-01", "sync_id": self.sync.id})
        other_company = self.env["res.company"].create({"name": "Snapshot Other Company"})
        other_sync = self.Sync.create({"date_from": "2099-01-01", "date_to": "2099-01-31", "company_id": other_company.id})
        other_sale = self.Sale.create({"registration_date": "2099-01-05", "sync_id": other_sync.id})
        result = self.run_rows([self.row()])
        self.assertEqual(result["removed"], 1, result["errors"])
        self.assertFalse(legacy.exists())
        self.assertTrue(manual.exists())
        self.assertTrue(outside.exists())
        self.assertTrue(other_sale.exists())

    def test_unknown_source_blocks_replacement(self):
        self.assertFalse(self.run_rows([self.row()])["errors"])
        unknown = self.Sale.create(dict(self.Sale._mapping_to_vals(self.row("unknown")), sync_id=False))
        result = self.run_rows([self.row(total=200)])
        self.assertTrue(result["errors"])
        self.assertTrue(unknown.exists())
        self.assertEqual(self.own_sales().mapped("total_net"), [100])

    def test_manual_exclusion_preserved_and_changed_requires_review(self):
        self.assertFalse(self.run_rows([self.row()])["errors"])
        self.own_sales().write({"excluded": True, "exclusion_reason": "Prueba"})
        self.assertFalse(self.run_rows([self.row()])["errors"])
        self.assertTrue(self.own_sales().excluded)
        self.assertEqual(self.own_sales().exclusion_reason, "Prueba")
        self.assertTrue(self.run_rows([self.row(total=200)])["errors"])
        self.assertTrue(self.own_sales().excluded)
        self.sync.allow_unmatched_exclusions = True
        self.assertFalse(self.run_rows([self.row(total=200)])["errors"])
        self.assertFalse(self.own_sales().excluded)
        self.assertFalse(self.sync.allow_unmatched_exclusions)

    def test_invalidate_calculation_and_dashboard(self):
        self.assertFalse(self.run_rows([self.row()])["errors"])
        seller = self.own_sales().seller_id
        settlement = self.env["commission.settlement"].create({
            "period_id": self.period.id, "state": "calculated",
        })
        result = self.env["commission.result"].create({
            "settlement_id": settlement.id, "seller_id": seller.id, "total_sales": 100, "total_commission": 1,
        })
        dashboard = self.env["commission.dashboard.line"].create({
            "settlement_id": settlement.id, "result_id": result.id, "period_id": self.period.id,
            "period_month": "2099-01-01", "component": "sales", "gross_sales": 100,
        })
        self.period.write({"settlement_id": settlement.id, "state": "calculated"})
        response = self.run_rows([self.row(total=200)])
        self.assertFalse(response["errors"])
        self.assertEqual(self.period.state, "draft")
        self.assertEqual(settlement.state, "draft")
        self.assertEqual(self.period.settlement_id, settlement)
        self.assertFalse(result.exists())
        self.assertFalse(dashboard.exists())
        with self.assertRaises(UserError):
            self.period.action_approve()

    def test_protected_overlapping_period(self):
        self.assertFalse(self.run_rows([self.row()])["errors"])
        self.period.state = "approved"
        sync = self.Sync.create({"date_from": "2099-01-05", "date_to": "2099-02-01"})
        with patch.object(type(sync), "_fetch_remote_rows") as fetch:
            result = sync.run_sync()
        self.assertTrue(result["errors"])
        fetch.assert_not_called()
        self.assertEqual(self.own_sales().mapped("total_net"), [100])

    def test_archived_masters_are_reused(self):
        self.assertFalse(self.run_rows([self.row()])["errors"])
        sale = self.own_sales()
        seller, location, client = sale.seller_id, sale.location_id, sale.client_id
        seller.active = False
        location.active = False
        client.active = False
        result = self.run_rows([self.row(total=200)])
        self.assertFalse(result["errors"])
        self.assertEqual(self.own_sales().seller_id, seller)
        self.assertEqual(self.own_sales().location_id, location)
        self.assertEqual(self.own_sales().client_id, client)
        self.assertFalse(seller.active or location.active or client.active)

    def test_failure_during_invalidation_rolls_back_reload(self):
        self.assertFalse(self.run_rows([self.row()])["errors"])
        ids = self.own_sales().ids
        with patch.object(type(self.sync), "_bridge_invalidate_settlements", side_effect=UserError("Simulated dashboard failure")):
            result = self.run_rows([self.row(total=200)])
        self.assertTrue(result["errors"])
        self.assertEqual(self.own_sales().ids, ids)
        self.assertEqual(self.own_sales().mapped("total_net"), [100])

    def test_response_validation(self):
        for response in ({}, {"data": None}, {"data": [], "success": False},
                         {"data": [], "has_more": True}, {"data": [], "total_count": 5}):
            with self.assertRaises(UserError):
                self.sync._bridge_extract_rows(response)
        self.assertEqual(self.sync._bridge_extract_rows({"data": [], "total_count": 0}), [])
        self.assertEqual(self.sync._bridge_extract_rows({"data": [self.row()], "success": True}), [self.row()])

    def test_period_sync_preserves_context_company_default(self):
        # Original period action let ORM resolve the company; an explicit
        # env.company in create() must not override a configured default.
        company = self.env["res.company"].create({"name": "Snapshot API Default Company"})
        period = self.period.with_context(
            allowed_company_ids=[self.env.company.id, company.id],
            default_company_id=company.id,
        )
        captured = []

        def fake_run(sync):
            captured.append((sync.company_id.id, sync._api_search_domain()))
            return {"created": 0, "removed": 0, "skipped": 0, "errors": []}

        with patch.object(type(self.Sync), "run_sync", new=fake_run):
            period.action_import_api()
        self.assertEqual(len(captured), 1)
        self.assertEqual(captured[0][0], company.id)
        self.assertIn(("company_id", "=", company.id), captured[0][1])
        self.assertIn(("name", "=", "comisiones_transcash_retail"), captured[0][1])
        self.assertIn(("type", "=", "get"), captured[0][1])
