"""Comprehensive automated tests for all 5 Pharmacy Management modules."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app
import db
import services


TEST_OWNER_PIN = "88112233"
TEST_STAFF_PIN = "99445566"


class PharmacySystemTests(unittest.TestCase):
    def setUp(self) -> None:
        os.environ["OWNER_INITIAL_PIN"] = TEST_OWNER_PIN
        os.environ["STAFF_INITIAL_PIN"] = TEST_STAFF_PIN
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "test_pharmacy.db")
        self.server = app.create_server(host="127.0.0.1", port=0, db_path=self.db_path)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.auth_token = ""
        _, login_res = self._req(
            "/api/auth/login",
            method="POST",
            body={"username": "thom", "pin": TEST_OWNER_PIN},
            token="",
        )
        self.auth_token = login_res["token"]

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.tmp_dir.cleanup()

    def _req(self, path: str, method: str = "GET", body: dict | None = None, token: str | None = None):
        url = f"http://127.0.0.1:{self.port}{path}"
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if body is not None else {}
        tok = self.auth_token if token is None else token
        if tok:
            headers["X-Auth-Token"] = tok
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req) as resp:
                raw = resp.read()
                ctype = resp.headers.get("Content-Type", "")
                if "application/json" in ctype:
                    return resp.status, json.loads(raw.decode("utf-8"))
                return resp.status, raw
        except urllib.error.HTTPError as err:
            raw = err.read()
            try:
                return err.code, json.loads(raw.decode("utf-8"))
            except Exception:
                return err.code, raw

    def test_1_import_inventory_and_batches(self) -> None:
        status, meds = self._req("/api/medicines")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(meds), 16)

        # Create a new medicine and import 2 batches with different expiry dates
        status, new_med = self._req(
            "/api/medicines",
            method="POST",
            body={
                "sku": "TEST01",
                "name": "Thuốc Test FEFO",
                "category": "Kháng sinh",
                "unit": "Hộp",
                "is_rx": True,
                "min_stock": 5,
                "default_import_price": 50000,
                "default_sale_price": 80000,
            },
        )
        self.assertEqual(status, 201)

        exp_near = (datetime.now().date() + timedelta(days=20)).strftime("%Y-%m-%d")
        exp_far = (datetime.now().date() + timedelta(days=200)).strftime("%Y-%m-%d")
        status, imp = self._req(
            "/api/imports",
            method="POST",
            body={
                "supplier_id": 1,
                "invoice_no": "HD-TEST-01",
                "items": [
                    {
                        "medicine_id": new_med["id"],
                        "batch_no": "LO-NEAR",
                        "expiry_date": exp_near,
                        "quantity": 3,
                        "import_price": 45000,
                        "sale_price": 80000,
                    },
                    {
                        "medicine_id": new_med["id"],
                        "batch_no": "LO-FAR",
                        "expiry_date": exp_far,
                        "quantity": 10,
                        "import_price": 50000,
                        "sale_price": 80000,
                    },
                ],
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(imp["total_amount"], 3 * 45000 + 10 * 50000)

        # Verify FEFO deduction across both batches when selling 5 units
        status, sale = self._req(
            "/api/sales",
            method="POST",
            body={
                "customer_id": 1,
                "payment_method": "Chuyển khoản",
                "items": [{"medicine_id": new_med["id"], "quantity": 5}],
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(len(sale["items"]), 2)
        self.assertEqual(sale["items"][0]["batch_no"], "LO-NEAR")
        self.assertEqual(sale["items"][0]["quantity"], 3)
        self.assertEqual(sale["items"][1]["batch_no"], "LO-FAR")
        self.assertEqual(sale["items"][1]["quantity"], 2)
        # COGS should reflect 3*45000 + 2*50000 = 235000
        self.assertEqual(sale["total_cost"], 235000.0)

        # Cancel sale and verify stock restoration
        status, cancelled = self._req(f"/api/sales/{sale['id']}/cancel", method="POST")
        self.assertEqual(status, 200)
        self.assertEqual(cancelled["status"], "cancelled")

    def test_2_pos_skips_expired_batch(self) -> None:
        # THU016 has an expired batch (qty=5, expired) and a valid batch (qty=34)
        _, meds = self._req("/api/medicines?q=THU016")
        ber = meds[0]
        self.assertEqual(ber["valid_stock"], 34)
        _, sale = self._req(
            "/api/sales",
            method="POST",
            body={"items": [{"medicine_id": ber["id"], "quantity": 2}]},
        )
        self.assertEqual(sale["items"][0]["batch_no"], "BER-2509")

    def test_3_reports_and_csv_export(self) -> None:
        status, rep = self._req("/api/reports")
        self.assertEqual(status, 200)
        self.assertGreater(rep["summary"]["revenue"], 0)
        self.assertGreater(rep["summary"]["gross_profit"], 0)
        self.assertGreater(len(rep["expiry_alerts"]), 0)

        status, csv_bytes = self._req("/api/reports/export?type=sales")
        self.assertEqual(status, 200)
        self.assertTrue(csv_bytes.startswith(b"\xef\xbb\xbf"))
        self.assertIn("Doanh thu", csv_bytes.decode("utf-8"))

    def test_4_business_analytics(self) -> None:
        status, ana = self._req("/api/analytics?days=30")
        self.assertEqual(status, 200)
        self.assertGreater(len(ana["daily_trend"]), 0)
        self.assertGreater(len(ana["categories"]), 0)
        self.assertGreater(len(ana["top_products"]), 0)
        self.assertIn("A", ana["abc_summary"])
        self.assertGreater(len(ana["reorder_suggestions"]), 0)

    def test_5_automated_crm_workflow(self) -> None:
        status, crm = self._req("/api/crm")
        self.assertEqual(status, 200)
        self.assertGreater(crm["stats"]["pending_tasks"], 0)
        self.assertEqual(crm["stats"]["active_rules"], 4)

        # Update a rule and run scan
        rule_id = crm["rules"][0]["id"]
        status, updated_rule = self._req(
            f"/api/crm/rules/{rule_id}",
            method="PUT",
            body={"is_active": 1, "delay_days": 2},
        )
        self.assertEqual(status, 200)
        self.assertEqual(updated_rule["delay_days"], 2)

        status, scan = self._req("/api/crm/run", method="POST")
        self.assertEqual(status, 200)
        self.assertIn("created_tasks", scan)

        # Send all pending tasks
        status, sent = self._req("/api/crm/send-all", method="POST")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(sent["sent_count"], 1)

        _, crm_after = self._req("/api/crm")
        self.assertEqual(crm_after["stats"]["pending_tasks"], 0)

    def test_6_stocktake_draft_and_balance(self) -> None:
        _, batches = self._req("/api/batches?available=true")
        target = batches[0]
        orig_qty = target["quantity_remaining"]
        new_qty = max(0, orig_qty - 2)

        # Save as draft first (should not alter batch quantity yet)
        status, draft = self._req(
            "/api/stocktakes",
            method="POST",
            body={
                "stocktake_date": datetime.now().date().strftime("%Y-%m-%d"),
                "staff_name": "Trần Thơm",
                "scope_note": "Kiểm thử phiếu nháp",
                "apply_balance": False,
                "items": [{"batch_id": target["id"], "actual_qty": new_qty, "reason": "Vỡ 2 đơn vị"}],
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(draft["status"], "draft")
        self.assertEqual(draft["diff_items"], 1)

        _, batches_mid = self._req("/api/batches?available=true")
        mid_target = next(b for b in batches_mid if b["id"] == target["id"])
        self.assertEqual(mid_target["quantity_remaining"], orig_qty)

        # Balance the draft stocktake -> should update batch quantity
        status, balanced = self._req(f"/api/stocktakes/{draft['id']}/balance", method="POST")
        self.assertEqual(status, 200)
        self.assertEqual(balanced["status"], "balanced")
        self.assertEqual(balanced["items"][0]["diff_qty"], new_qty - orig_qty)

        _, batches_after = self._req("/api/batches?available=true")
        after_target = next(b for b in batches_after if b["id"] == target["id"])
        self.assertEqual(after_target["quantity_remaining"], new_qty)

        _, history = self._req("/api/stocktakes")
        self.assertGreaterEqual(len(history), 1)

    def test_7_import_unit_conversion(self) -> None:
        status, med = self._req(
            "/api/medicines",
            method="POST",
            body={
                "sku": "CONV01",
                "name": "Thuốc Quy Đổi Hộp-Vỉ",
                "category": "Giảm đau - Hạ sốt",
                "unit": "Vỉ",
                "import_unit": "Hộp",
                "conversion_factor": 10,
                "default_import_price": 25000,
                "default_sale_price": 35000,
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(med["import_unit"], "Hộp")
        self.assertEqual(med["conversion_factor"], 10)

        exp = (datetime.now().date() + timedelta(days=365)).strftime("%Y-%m-%d")
        status, imp = self._req(
            "/api/imports",
            method="POST",
            body={
                "supplier_id": 1,
                "items": [
                    {
                        "medicine_id": med["id"],
                        "batch_no": "LO-CONV-01",
                        "expiry_date": exp,
                        "import_unit": "Hộp",
                        "conversion_factor": 10,
                        "import_qty": 3,
                        "import_unit_price": 250000,
                        "sale_price": 35000,
                    }
                ],
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(imp["total_amount"], 750000.0)
        self.assertEqual(imp["items"][0]["import_qty"], 3)
        self.assertEqual(imp["items"][0]["import_unit"], "Hộp")
        self.assertEqual(imp["items"][0]["quantity"], 30)
        self.assertEqual(imp["items"][0]["import_price"], 25000.0)

        _, meds = self._req("/api/medicines?q=CONV01")
        self.assertEqual(meds[0]["valid_stock"], 30)

    def test_8_parse_vat_xml_and_invoice_lookup(self) -> None:
        status, sample = self._req("/api/imports/sample-vat-xml")
        self.assertEqual(status, 200)
        self.assertIn("<HDon>", sample["xml"])

        # Parse with VAT included and auto_create=True
        status, parsed = self._req(
            "/api/imports/parse-vat-xml",
            method="POST",
            body={"xml": sample["xml"], "include_vat": True, "auto_create": True},
        )
        self.assertEqual(status, 200)
        self.assertEqual(parsed["invoice_no"], "1C26TDH-0004892")
        self.assertEqual(parsed["matched_supplier_id"], 1)
        self.assertEqual(len(parsed["items"]), 3)
        # First item: 210000 + 5% VAT = 220500
        self.assertEqual(parsed["items"][0]["import_unit_price"], 220500)
        self.assertEqual(parsed["items"][0]["batch_no"], "PAN-2611V")
        # Third item (Hapacol 650mg) was auto-created
        self.assertIn("Hapacol 650mg (Hộp 100 viên)", parsed["auto_created_medicines"])
        self.assertIsNotNone(parsed["items"][2]["matched_medicine_id"])

        # Test invoice lookup against seeded HD-DHG-8821
        status, found = self._req("/api/imports/lookup-invoice?invoice_no=HD-DHG-8821")
        self.assertEqual(status, 200)
        self.assertEqual(found["invoice_no"], "HD-DHG-8821")
        self.assertGreater(len(found["items"]), 0)

    def test_9_medicine_unique_barcode_and_search(self) -> None:
        _, meds = self._req("/api/medicines")
        barcodes = [m["barcode"] for m in meds]
        self.assertTrue(all(b and len(b) == 13 and b.startswith("893") for b in barcodes))
        self.assertEqual(len(barcodes), len(set(barcodes)))

        # Search by exact barcode
        target = meds[0]
        _, matched = self._req(f"/api/medicines?q={target['barcode']}")
        self.assertEqual(len(matched), 1)
        self.assertEqual(matched[0]["id"], target["id"])

        # Create medicine with custom barcode
        _, custom_med = self._req(
            "/api/medicines",
            method="POST",
            body={"name": "Thuốc Mã Vạch Hãng", "barcode": "8934567890128"},
        )
        self.assertEqual(custom_med["barcode"], "8934567890128")

    def test_10_batch_update_medicine_prices(self) -> None:
        _, meds = self._req("/api/medicines")
        m1, m2 = meds[0], meds[1]
        status, res = self._req(
            "/api/medicines/prices",
            method="POST",
            body={
                "items": [
                    {"medicine_id": m1["id"], "sale_price": 45000},
                    {"medicine_id": m2["id"], "sale_price": 260000},
                ]
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(res["updated"], 2)

        _, meds_after = self._req("/api/medicines")
        by_id = {m["id"]: m for m in meds_after}
        self.assertEqual(by_id[m1["id"]]["default_sale_price"], 45000.0)
        self.assertEqual(by_id[m2["id"]]["default_sale_price"], 260000.0)

    def test_11_import_vat_and_discounts(self) -> None:
        _, meds = self._req("/api/medicines")
        m1, m2 = meds[0], meds[1]
        exp = (datetime.now().date() + timedelta(days=365)).strftime("%Y-%m-%d")

        # Line 1: 10 * 100,000 = 1,000,000 -> -10% CK = 900,000 -> +5% VAT = 945,000
        # Line 2: 5 * 200,000 = 1,000,000 -> 0% CK -> +10% VAT = 1,100,000
        # Subtotal = 2,045,000; Order discount = 45,000 -> Total = 2,000,000
        status, imp = self._req(
            "/api/imports",
            method="POST",
            body={
                "supplier_id": 1,
                "discount_type": "amount",
                "discount_value": 45000,
                "items": [
                    {
                        "medicine_id": m1["id"],
                        "batch_no": "VAT-01",
                        "expiry_date": exp,
                        "import_unit": m1["unit"],
                        "conversion_factor": 1,
                        "import_qty": 10,
                        "import_unit_price": 100000,
                        "discount_pct": 10,
                        "vat_pct": 5,
                        "sale_price": 130000,
                    },
                    {
                        "medicine_id": m2["id"],
                        "batch_no": "VAT-02",
                        "expiry_date": exp,
                        "import_unit": m2["unit"],
                        "conversion_factor": 1,
                        "import_qty": 5,
                        "import_unit_price": 200000,
                        "discount_pct": 0,
                        "vat_pct": 10,
                        "sale_price": 260000,
                    },
                ],
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(imp["subtotal_amount"], 2045000.0)
        self.assertEqual(imp["discount_amount"], 45000.0)
        self.assertEqual(imp["total_amount"], 2000000.0)
        self.assertEqual(imp["items"][0]["subtotal"], 945000.0)
        self.assertEqual(imp["items"][0]["discount_pct"], 10.0)
        self.assertEqual(imp["items"][0]["vat_pct"], 5.0)
        self.assertEqual(imp["items"][1]["subtotal"], 1100000.0)

    def test_12_overview_month_growth_series(self) -> None:
        status, ov = self._req("/api/overview")
        self.assertEqual(status, 200)
        self.assertIn("month_growth", ov)
        mg = ov["month_growth"]
        today_d = datetime.now().date()
        self.assertEqual(len(mg["daily"]), today_d.day)
        self.assertEqual(mg["daily"][0]["day_num"], 1)
        self.assertEqual(mg["daily"][-1]["day_num"], today_d.day)
        self.assertGreater(mg["revenue"], 0)
        self.assertEqual(mg["daily"][-1]["cum_revenue"], mg["revenue"])

        self.assertIn("year_growth", ov)
        yg = ov["year_growth"]
        self.assertEqual(len(yg["monthly"]), 12)
        self.assertEqual(yg["monthly"][0]["label"], "T1")
        self.assertEqual(yg["monthly"][-1]["label"], "T12")
        self.assertGreaterEqual(yg["revenue"], mg["revenue"])

    def test_13_detailed_reports_and_csv_exports(self) -> None:
        status, rep = self._req("/api/reports")
        self.assertEqual(status, 200)
        self.assertGreater(len(rep["sales_by_product_batch"]), 0)
        self.assertGreater(len(rep["sale_orders_detail"]), 0)
        self.assertGreater(len(rep["import_items_detail"]), 0)
        self.assertIn("total_vat", rep["import_totals"])
        self.assertGreaterEqual(len(rep["xnt_detail"]), 16)

        for r_type, expected_header in [
            ("sales_detail", "Số lô"),
            ("imports_detail", "Thuế") if False else ("imports_detail", "VAT (%)"),
            ("xnt", "Tồn đầu kỳ"),
        ]:
            s, csv_bytes = self._req(f"/api/reports/export?type={r_type}")
            self.assertEqual(s, 200)
            self.assertTrue(csv_bytes.startswith(b"\xef\xbb\xbf"))
            self.assertIn(expected_header, csv_bytes.decode("utf-8"))

    def test_14_staff_management_and_staff_report(self) -> None:
        status, staff_list = self._req("/api/staff")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(staff_list), 2)

        status, new_stf = self._req(
            "/api/staff",
            method="POST",
            body={"name": "Dược sĩ Thảo", "role": "Dược sĩ ca tối", "commission_pct": 2.0, "pin": "11223344"},
        )
        self.assertEqual(status, 201)
        self.assertEqual(new_stf["name"], "Dược sĩ Thảo")

        _, meds = self._req("/api/medicines")
        target = next(m for m in meds if m["valid_stock"] > 0)
        _, sale = self._req(
            "/api/sales",
            method="POST",
            body={
                "staff_name": "Dược sĩ Thảo",
                "items": [{"medicine_id": target["id"], "quantity": 2}],
            },
        )
        self.assertEqual(sale["staff_name"], "Dược sĩ Thảo")

        _, rep = self._req("/api/reports")
        thao_row = next(r for r in rep["staff_report"] if r["staff_name"] == "Dược sĩ Thảo")
        self.assertEqual(thao_row["sale_orders_count"], 1)
        self.assertEqual(thao_row["revenue"], sale["total_amount"])
        self.assertEqual(thao_row["estimated_commission"], round(sale["total_amount"] * 0.02))

        s, csv_bytes = self._req("/api/reports/export?type=staff")
        self.assertEqual(s, 200)
        self.assertIn("Dược sĩ Thảo", csv_bytes.decode("utf-8"))

    def test_15_pos_flexible_sale_unit(self) -> None:
        _, meds = self._req("/api/medicines")
        target = next(m for m in meds if m["valid_stock"] >= 20)
        stock_before = target["valid_stock"]
        box_price = target["default_sale_price"] * 10 - 2000

        status, sale = self._req(
            "/api/sales",
            method="POST",
            body={
                "items": [
                    {
                        "medicine_id": target["id"],
                        "sale_unit": "Hộp",
                        "conversion_factor": 10,
                        "quantity": 2,
                        "unit_price": box_price,
                    }
                ]
            },
        )
        self.assertEqual(status, 201)
        self.assertEqual(sale["total_amount"], box_price * 2)
        self.assertEqual(sum(it["quantity"] for it in sale["items"]), 20)
        self.assertEqual(sum(it["sale_qty"] for it in sale["items"]), 2)
        self.assertEqual(sale["items"][0]["sale_unit"], "Hộp")
        self.assertEqual(sale["items"][0]["conversion_factor"], 10)

        _, meds_after = self._req("/api/medicines")
        target_after = next(m for m in meds_after if m["id"] == target["id"])
        self.assertEqual(target_after["valid_stock"], stock_before - 20)

        s_cancel, cancelled = self._req(f"/api/sales/{sale['id']}/cancel", method="POST")
        self.assertEqual(s_cancel, 200)
        self.assertEqual(cancelled["status"], "cancelled")

        _, meds_restored = self._req("/api/medicines")
        target_restored = next(m for m in meds_restored if m["id"] == target["id"])
        self.assertEqual(target_restored["valid_stock"], stock_before)

        # Also test selling smaller split unit (conversion_divisor = 2)
        aug = next(m for m in meds_restored if m["sku"] == "THU002")
        aug_stock_before = aug["valid_stock"]
        s2, split_sale = self._req(
            "/api/sales",
            method="POST",
            body={
                "items": [
                    {
                        "medicine_id": aug["id"],
                        "sale_unit": "Vỉ",
                        "conversion_divisor": 2,
                        "quantity": 1,
                    }
                ]
            },
        )
        self.assertEqual(s2, 201)
        self.assertEqual(split_sale["total_amount"], round(aug["default_sale_price"] / 2))
        self.assertAlmostEqual(split_sale["items"][0]["quantity"], 0.5, places=3)
        self.assertEqual(split_sale["items"][0]["conversion_divisor"], 2)

        _, meds_after_split = self._req("/api/medicines")
        aug_after = next(m for m in meds_after_split if m["id"] == aug["id"])
        self.assertAlmostEqual(aug_after["valid_stock"], aug_stock_before - 0.5, places=3)

        self._req(f"/api/sales/{split_sale['id']}/cancel", method="POST")
        _, meds_after_cancel = self._req("/api/medicines")
        aug_restored = next(m for m in meds_after_cancel if m["id"] == aug["id"])
        self.assertAlmostEqual(aug_restored["valid_stock"], aug_stock_before, places=3)

    def test_16_loyalty_points_100k_per_point(self) -> None:
        _, custs = self._req("/api/customers")
        cust = custs[0]
        pts_before = cust["points"]

        _, meds = self._req("/api/medicines")
        aug = next(m for m in meds if m["sku"] == "THU002")  # 235.000/Hộp
        status, sale = self._req(
            "/api/sales",
            method="POST",
            body={
                "customer_id": cust["id"],
                "points_used": 1,
                "items": [{"medicine_id": aug["id"], "quantity": 1}],
            },
        )
        self.assertEqual(status, 201)
        # 235.000 - 1.000 = 234.000 -> floor(234.000 / 100.000) = 2 points
        self.assertEqual(sale["total_amount"], 234000.0)
        self.assertEqual(sale["points_earned"], 2)

        _, custs_after = self._req("/api/customers")
        c_after = next(c for c in custs_after if c["id"] == cust["id"])
        self.assertEqual(c_after["points"], pts_before - 1 + 2)

    def test_17_crm_test_message(self) -> None:
        _, custs = self._req("/api/customers")
        c = custs[0]
        s, log = self._req("/api/crm/test", method="POST", body={"customer_id": c["id"]})
        self.assertEqual(s, 201)
        self.assertEqual(log["customer_id"], c["id"])
        self.assertEqual(log["status"], "pending")
        self.assertIn("Nhà Thuốc Nguyễn Bàng", log["message"])

    def test_18_search_customer_purchase_history(self) -> None:
        _, custs = self._req("/api/customers")
        target_cust = custs[0]

        _, orders_by_id = self._req(f"/api/sales?customer_id={target_cust['id']}")
        self.assertGreaterEqual(len(orders_by_id), 1)
        self.assertTrue(all(o["customer_id"] == target_cust["id"] for o in orders_by_id))
        self.assertTrue(all(o.get("items_summary") for o in orders_by_id))

        _, orders_by_phone = self._req(f"/api/sales?q={target_cust['phone']}")
        self.assertGreaterEqual(len(orders_by_phone), 1)
        self.assertTrue(any(o["customer_id"] == target_cust["id"] for o in orders_by_phone))

        _, orders_by_med = self._req("/api/sales?q=Augmentin")
        self.assertGreaterEqual(len(orders_by_med), 1)
        self.assertTrue(all("Augmentin" in (o.get("items_summary") or "") for o in orders_by_med))

    def test_19_supplier_smart_reorder_and_rep_phone(self) -> None:
        s, sup = self._req(
            "/api/suppliers",
            method="POST",
            body={
                "name": "Công ty Dược Test A",
                "phone": "0281111222",
                "rep_name": "Anh Tuấn TDV",
                "rep_phone": "0909888777",
            },
        )
        self.assertEqual(s, 201)
        self.assertEqual(sup["rep_phone"], "0909888777")

        # Update rep phone via PUT
        s_upd, sup_upd = self._req(
            f"/api/suppliers/{sup['id']}",
            method="PUT",
            body={"rep_name": "Chị Mai TDV", "rep_phone": "0911222333"},
        )
        self.assertEqual(s_upd, 200)
        self.assertEqual(sup_upd["rep_name"], "Chị Mai TDV")
        self.assertEqual(sup_upd["rep_phone"], "0911222333")

        # Create a zero-stock medicine imported from this supplier + an adequate-stock medicine
        _, m_out = self._req(
            "/api/medicines",
            method="POST",
            body={
                "sku": "TST-OUT-01",
                "name": "Thuốc Hết Hàng Test",
                "category": "Kháng sinh",
                "unit": "Hộp",
                "min_stock": 10,
                "default_import_price": 50000,
                "default_sale_price": 75000,
            },
        )
        _, m_ok = self._req(
            "/api/medicines",
            method="POST",
            body={
                "sku": "TST-OK-01",
                "name": "Thuốc Đủ Tồn Test",
                "category": "Vitamin & TPCN",
                "unit": "Hộp",
                "min_stock": 5,
                "default_import_price": 40000,
                "default_sale_price": 60000,
            },
        )
        future_exp = (datetime.now() + timedelta(days=365)).strftime("%Y-%m-%d")
        self._req(
            "/api/imports",
            method="POST",
            body={
                "supplier_id": sup["id"],
                "items": [
                    {"medicine_id": m_out["id"], "batch_no": "L-OUT", "expiry_date": future_exp, "quantity": 2, "import_price": 50000, "sale_price": 75000},
                    {"medicine_id": m_ok["id"], "batch_no": "L-OK", "expiry_date": future_exp, "quantity": 50, "import_price": 40000, "sale_price": 60000},
                ],
            },
        )
        # Sell all 2 units of m_out so valid_stock becomes 0
        self._req("/api/sales", method="POST", body={"items": [{"medicine_id": m_out["id"], "quantity": 2}]})

        s_ro, plan = self._req(f"/api/inventory/reorder?supplier_id={sup['id']}&days=30")
        self.assertEqual(s_ro, 200)
        self.assertEqual(plan["total_products"], 2)
        self.assertEqual(plan["out_of_stock_count"], 1)
        self.assertEqual(plan["need_reorder_count"], 1)
        first_item = plan["items"][0]
        self.assertEqual(first_item["medicine_id"], m_out["id"])
        self.assertEqual(first_item["need_status"], "out")
        self.assertTrue(first_item["needs_reorder"])
        self.assertGreaterEqual(first_item["suggested_qty"], 10)

    def test_20_saved_reorder_orders_check_and_import(self) -> None:
        _, sups = self._req("/api/suppliers")
        sup = sups[0]
        _, meds = self._req("/api/medicines")
        med = meds[0]

        s, ro = self._req(
            "/api/reorders",
            method="POST",
            body={
                "supplier_id": sup["id"],
                "rep_name": "Anh Minh TDV",
                "rep_phone": "0908111222",
                "status": "sent",
                "items": [{"medicine_id": med["id"], "ordered_qty": 12, "estimated_price": 20000}],
            },
        )
        self.assertEqual(s, 201)
        self.assertTrue(ro["code"].startswith("DT-"))
        self.assertEqual(ro["status"], "sent")
        self.assertEqual(ro["items"][0]["ordered_qty"], 12)

        s_list, ro_list = self._req("/api/reorders")
        self.assertEqual(s_list, 200)
        self.assertTrue(any(r["id"] == ro["id"] for r in ro_list))

        future_exp = (datetime.now() + timedelta(days=365)).strftime("%Y-%m-%d")
        s_imp, imp = self._req(
            "/api/imports",
            method="POST",
            body={
                "supplier_id": sup["id"],
                "reorder_order_id": ro["id"],
                "items": [
                    {
                        "medicine_id": med["id"],
                        "batch_no": "DT-IMP-01",
                        "expiry_date": future_exp,
                        "quantity": 10,
                        "import_price": 20000,
                        "sale_price": 30000,
                    }
                ],
            },
        )
        self.assertEqual(s_imp, 201)

        _, ro_after = self._req(f"/api/reorders/{ro['id']}")
        self.assertEqual(ro_after["status"], "imported")
        self.assertEqual(ro_after["import_code"], imp["code"])
        self.assertEqual(ro_after["items"][0]["received_qty"], 10)

    def test_21_debt_management_and_cashbook(self) -> None:
        _, custs = self._req("/api/customers")
        cust = custs[0]
        _, meds = self._req("/api/medicines")
        aug = next(m for m in meds if m["sku"] == "THU002")  # 235.000/Hộp

        # 1. Partial-paid POS sale -> records customer debt
        s_sale, sale = self._req(
            "/api/sales",
            method="POST",
            body={
                "customer_id": cust["id"],
                "paid_amount": 100000,
                "items": [{"medicine_id": aug["id"], "quantity": 1}],
            },
        )
        self.assertEqual(s_sale, 201)
        self.assertEqual(sale["paid_amount"], 100000.0)
        self.assertEqual(sale["debt_amount"], 135000.0)

        # 2. Partial-paid import -> records supplier debt
        _, sups = self._req("/api/suppliers")
        sup = sups[0]
        future_exp = (datetime.now() + timedelta(days=365)).strftime("%Y-%m-%d")
        s_imp, imp = self._req(
            "/api/imports",
            method="POST",
            body={
                "supplier_id": sup["id"],
                "paid_amount": 200000,
                "items": [
                    {
                        "medicine_id": aug["id"],
                        "batch_no": "DEBT-IMP-01",
                        "expiry_date": future_exp,
                        "quantity": 4,
                        "import_price": 150000,
                        "sale_price": 235000,
                    }
                ],
            },
        )
        self.assertEqual(s_imp, 201)
        self.assertEqual(imp["total_amount"], 600000.0)
        self.assertEqual(imp["paid_amount"], 200000.0)
        self.assertEqual(imp["debt_amount"], 400000.0)

        # 3. Manual cashbook expense entry
        s_cb, cb = self._req(
            "/api/finance/entries",
            method="POST",
            body={
                "entry_type": "payment",
                "category": "Chi phí điện nước",
                "amount": 50000,
                "target_name": "Điện lực",
                "note": "Tiền điện test",
            },
        )
        self.assertEqual(s_cb, 201)
        self.assertTrue(cb["code"].startswith("PC-"))

        # 4. Settle customer & supplier debts
        s_sc, sc = self._req(
            "/api/finance/settle-customer",
            method="POST",
            body={"sale_order_id": sale["id"], "amount": 135000},
        )
        self.assertEqual(s_sc, 201)
        self.assertEqual(sc["settled_amount"], 135000.0)

        s_ss, ss = self._req(
            "/api/finance/settle-supplier",
            method="POST",
            body={"import_order_id": imp["id"], "amount": 400000},
        )
        self.assertEqual(s_ss, 201)
        self.assertEqual(ss["settled_amount"], 400000.0)

        _, fin = self._req("/api/finance")
        self.assertFalse(any(o["id"] == sale["id"] for o in fin["unpaid_sale_orders"]))
        self.assertFalse(any(i["id"] == imp["id"] for i in fin["unpaid_import_orders"]))

        # 5. Verify dropdown filters on /api/finance
        import urllib.parse
        _, fin_cat = self._req(f"/api/finance?category={urllib.parse.quote('Chi phí điện nước')}&method={urllib.parse.quote('Tiền mặt')}")
        self.assertEqual(fin_cat["filtered_summary"]["count"], 1)
        self.assertEqual(fin_cat["filtered_summary"]["payments"], 50000.0)

    def test_22_net_profit_report_and_csv(self) -> None:
        today = datetime.now().date().strftime("%Y-%m-%d")
        _, base_rep = self._req(f"/api/reports?start_date={today}&end_date={today}")
        base_np = base_rep["net_profit_report"]

        # 1. Operational receipt (included in other_income) & operational payment (included in operating_expenses)
        s1, _ = self._req(
            "/api/finance/entries",
            method="POST",
            body={
                "entry_type": "receipt",
                "category": "Thu nhập khác",
                "amount": 120000,
                "entry_date": today,
                "note": "Thưởng doanh số hãng",
            },
        )
        self.assertEqual(s1, 201)

        s2, _ = self._req(
            "/api/finance/entries",
            method="POST",
            body={
                "entry_type": "payment",
                "category": "Chi phí thuê mặt bằng",
                "amount": 250000,
                "entry_date": today,
                "note": "Tiền thuê quầy",
            },
        )
        self.assertEqual(s2, 201)

        # 2. Import order cashbook payment MUST be excluded from operating_expenses (COGS covers inventory)
        _, meds = self._req("/api/medicines")
        med = meds[0]
        _, sups = self._req("/api/suppliers")
        future_exp = (datetime.now().date() + timedelta(days=365)).strftime("%Y-%m-%d")
        s_imp, _ = self._req(
            "/api/imports",
            method="POST",
            body={
                "supplier_id": sups[0]["id"],
                "paid_amount": 300000,
                "items": [
                    {
                        "medicine_id": med["id"],
                        "batch_no": "NP-IMP-01",
                        "expiry_date": future_exp,
                        "quantity": 3,
                        "import_price": 100000,
                        "sale_price": 180000,
                    }
                ],
            },
        )
        self.assertEqual(s_imp, 201)

        _, rep = self._req(f"/api/reports?start_date={today}&end_date={today}")
        np = rep["net_profit_report"]
        self.assertEqual(np["other_income"], round(base_np["other_income"] + 120000, 2))
        self.assertEqual(np["operating_expenses"], round(base_np["operating_expenses"] + 250000, 2))
        expected_net = round(
            np["gross_profit"] + np["other_income"] - np["operating_expenses"] + np["stocktake_adj_value"],
            2,
        )
        self.assertEqual(np["net_profit"], expected_net)
        self.assertTrue(any(x["category"] == "Chi phí thuê mặt bằng" and x["amount"] == 250000 for x in np["expense_breakdown"]))

        # 3. CSV export for net_profit
        csv_status, csv_bytes = self._req(f"/api/reports/export?type=net_profit&start_date={today}&end_date={today}")
        self.assertEqual(csv_status, 200)
        csv_text = csv_bytes.decode("utf-8-sig")
        self.assertIn("LỢI NHUẬN RÒNG", csv_text)
        self.assertIn("Chi phí thuê mặt bằng", csv_text)
        self.assertIn("Thu nhập khác", csv_text)

    def test_23_bank_transfer_accounts_filter(self) -> None:
        import urllib.parse

        _, meds = self._req("/api/medicines")
        med = next(m for m in meds if m["sku"] == "THU002")
        s1, o1 = self._req(
            "/api/sales",
            method="POST",
            body={
                "payment_method": "Chuyển khoản - MB (Hộ KD)",
                "items": [{"medicine_id": med["id"], "quantity": 1}],
            },
        )
        self.assertEqual(s1, 201)
        self.assertEqual(o1["payment_method"], "Chuyển khoản - MB (Hộ KD)")

        s2, o2 = self._req(
            "/api/sales",
            method="POST",
            body={
                "payment_method": "Chuyển khoản - Vietcombank (Cá nhân)",
                "items": [{"medicine_id": med["id"], "quantity": 1}],
            },
        )
        self.assertEqual(s2, 201)
        self.assertEqual(o2["payment_method"], "Chuyển khoản - Vietcombank (Cá nhân)")

        _, fin_mb = self._req(
            f"/api/finance?method={urllib.parse.quote('Chuyển khoản - MB (Hộ KD)')}"
        )
        self.assertTrue(any(e["sale_order_id"] == o1["id"] for e in fin_mb["entries"]))
        self.assertFalse(any(e["sale_order_id"] == o2["id"] for e in fin_mb["entries"]))

        _, fin_all_ck = self._req(
            f"/api/finance?method={urllib.parse.quote('Chuyển khoản')}"
        )
        self.assertTrue(any(e["sale_order_id"] == o1["id"] for e in fin_all_ck["entries"]))
        self.assertTrue(any(e["sale_order_id"] == o2["id"] for e in fin_all_ck["entries"]))

    def test_24_import_custom_medicine_name_autocreate(self) -> None:
        future_exp = (datetime.now().date() + timedelta(days=365)).strftime("%Y-%m-%d")
        custom_name = "Siro Ho Thảo Dược Mới 125ml"
        s_imp, imp = self._req(
            "/api/imports",
            method="POST",
            body={
                "supplier_id": 1,
                "items": [
                    {
                        "medicine_id": None,
                        "medicine_name": custom_name,
                        "batch_no": "NEW-SP-01",
                        "expiry_date": future_exp,
                        "import_unit": "Chai",
                        "conversion_factor": 1,
                        "import_qty": 5,
                        "import_unit_price": 45000,
                        "sale_price": 75000,
                    }
                ],
            },
        )
        self.assertEqual(s_imp, 201)
        self.assertEqual(imp["total_amount"], 225000.0)

        _, meds = self._req("/api/medicines")
        created_meds = [m for m in meds if m["name"] == custom_name]
        self.assertEqual(len(created_meds), 1)
        self.assertEqual(created_meds[0]["unit"], "Chai")

        # Re-importing same medicine_name with medicine_id=None matches existing medicine cleanly
        s_imp2, _ = self._req(
            "/api/imports",
            method="POST",
            body={
                "supplier_id": 1,
                "items": [
                    {
                        "medicine_id": None,
                        "medicine_name": custom_name,
                        "batch_no": "NEW-SP-02",
                        "expiry_date": future_exp,
                        "import_unit": "Chai",
                        "conversion_factor": 1,
                        "import_qty": 2,
                        "import_unit_price": 46000,
                        "sale_price": 75000,
                    }
                ],
            },
        )
        self.assertEqual(s_imp2, 201)
        _, meds_after = self._req("/api/medicines")
        self.assertEqual(len([m for m in meds_after if m["name"] == custom_name]), 1)

    def test_25_custom_category_and_product_type(self) -> None:
        # 1. TPCN with custom new category
        s1, m_tpcn = self._req(
            "/api/medicines",
            method="POST",
            body={
                "name": "Sữa Ensure Gold 850g",
                "category": "Sữa & Dinh dưỡng",
                "unit": "Lon",
                "product_type": "tpcn",
            },
        )
        self.assertEqual(s1, 201)
        self.assertEqual(m_tpcn["category"], "Sữa & Dinh dưỡng")
        self.assertEqual(m_tpcn["product_type"], "tpcn")
        self.assertEqual(m_tpcn["is_rx"], 0)

        # 2. OTC / Không kê đơn
        s2, m_otc = self._req(
            "/api/medicines",
            method="POST",
            body={
                "name": "Nước muối sinh lý 500ml",
                "category": "Vật tư y tế",
                "unit": "Chai",
                "product_type": "otc",
            },
        )
        self.assertEqual(s2, 201)
        self.assertEqual(m_otc["product_type"], "otc")
        self.assertEqual(m_otc["is_rx"], 0)

        # 3. Rx / Thuốc kê đơn
        s3, m_rx = self._req(
            "/api/medicines",
            method="POST",
            body={
                "name": "Cefixime 200mg",
                "category": "Kháng sinh",
                "unit": "Hộp",
                "product_type": "rx",
            },
        )
        self.assertEqual(s3, 201)
        self.assertEqual(m_rx["product_type"], "rx")
        self.assertEqual(m_rx["is_rx"], 1)

    def test_26_medicine_categories_api(self) -> None:
        s0, cats0 = self._req("/api/medicine-categories")
        self.assertEqual(s0, 200)
        self.assertGreaterEqual(len(cats0), 15)

        s1, c1 = self._req(
            "/api/medicine-categories",
            method="POST",
            body={"name": "Sản phẩm Chăm sóc Răng miệng"},
        )
        self.assertEqual(s1, 201)
        self.assertEqual(c1["name"], "Sản phẩm Chăm sóc Răng miệng")

        _, cats1 = self._req("/api/medicine-categories")
        self.assertTrue(any(c["name"] == "Sản phẩm Chăm sóc Răng miệng" for c in cats1))

    def test_27_rbac_and_pin_auth(self) -> None:
        # 1. Unauthenticated requests rejected with 401 (except /api/auth/accounts & login)
        s_acc, accs = self._req("/api/auth/accounts", token="")
        self.assertEqual(s_acc, 200)
        self.assertGreaterEqual(len(accs), 2)
        self.assertTrue(any(a["username"] == "thom" and a["name"] == "Trần Thơm" for a in accs))
        self.assertTrue(any(a["username"] == "phuong" and a["name"] == "Thu Phương" for a in accs))
        s_unauth, _ = self._req("/api/overview", token="")
        self.assertEqual(s_unauth, 401)

        # Wrong PIN -> 401
        s_bad_pin, _ = self._req(
            "/api/auth/login",
            method="POST",
            body={"username": "phuong", "pin": "99999999"},
            token="",
        )
        self.assertEqual(s_bad_pin, 401)

        # 2. Staff login (phuong) -> restricted RBAC & redacted cost/profit
        s_stf, stf_login = self._req(
            "/api/auth/login",
            method="POST",
            body={"username": "phuong", "pin": TEST_STAFF_PIN},
            token="",
        )
        self.assertEqual(s_stf, 200)
        stf_tok = stf_login["token"]
        stf_id = stf_login["user"]["id"]
        self.assertEqual(stf_login["user"]["role_group"], "staff")
        self.assertFalse(stf_login["user"]["permissions"]["view_cost_profit"])

        _, ov = self._req("/api/overview", token=stf_tok)
        self.assertIsNone(ov["today"]["profit"])
        self.assertIsNone(ov["month_growth"]["profit"])

        _, meds = self._req("/api/medicines", token=stf_tok)
        self.assertIsNone(meds[0]["default_import_price"])

        _, batches = self._req("/api/batches", token=stf_tok)
        self.assertIsNone(batches[0]["import_price"])

        # Staff cannot access Reports, Analytics, Finance, Imports, or Admin Settings -> 403
        for restricted_path in ["/api/reports", "/api/analytics", "/api/finance", "/api/imports", "/api/staff?all=1"]:
            code, _ = self._req(restricted_path, token=stf_tok)
            self.assertEqual(code, 403, f"Expected 403 for staff on {restricted_path}")

        # Staff POS discount > 5% blocked with 403
        _, owner_meds = self._req("/api/medicines")
        aug = next(m for m in owner_meds if m["sku"] == "THU002")  # 235.000
        s_over_disc, _ = self._req(
            "/api/sales",
            method="POST",
            body={
                "discount_amount": 50000,  # >21% (>5% limit)
                "items": [{"medicine_id": aug["id"], "quantity": 1}],
            },
            token=stf_tok,
        )
        self.assertEqual(s_over_disc, 403)

        # Staff POS sale within <= 5% succeeds and redacts cost/profit, but Cancel returns 403
        s_ok_sale, sale_ok = self._req(
            "/api/sales",
            method="POST",
            body={
                "discount_amount": 5000,  # ~2.1%
                "items": [{"medicine_id": aug["id"], "quantity": 1}],
            },
            token=stf_tok,
        )
        self.assertEqual(s_ok_sale, 201)
        self.assertIsNone(sale_ok["total_cost"])
        s_cancel_forb, _ = self._req(f"/api/sales/{sale_ok['id']}/cancel", method="POST", token=stf_tok)
        self.assertEqual(s_cancel_forb, 403)

        # Staff stocktake draft allowed, balance forbidden (403)
        _, b_list = self._req("/api/batches")
        s_st_draft, st_draft = self._req(
            "/api/stocktakes",
            method="POST",
            body={
                "apply_balance": False,
                "items": [{"batch_id": b_list[0]["id"], "actual_qty": b_list[0]["quantity_remaining"], "reason": "Test"}],
            },
            token=stf_tok,
        )
        self.assertEqual(s_st_draft, 201)
        s_bal_forb, _ = self._req(f"/api/stocktakes/{st_draft['id']}/balance", method="POST", token=stf_tok)
        self.assertEqual(s_bal_forb, 403)

        # 3. Owner updates Staff permissions (grant cancel_order, reset PIN to 55667788, set max_discount_pct=15)
        s_upd, upd_stf = self._req(
            f"/api/staff/{stf_id}",
            method="PUT",
            body={
                "new_pin": "55667788",
                "permissions": {
                    **stf_login["user"]["permissions"],
                    "cancel_order": True,
                    "max_discount_pct": 15.0,
                },
            },
        )
        self.assertEqual(s_upd, 200)
        self.assertTrue(upd_stf["permissions"]["cancel_order"])

        # Re-login with new PIN and verify cancel succeeds now!
        s_relogin, relogin_res = self._req(
            "/api/auth/login",
            method="POST",
            body={"username": "phuong", "pin": "55667788"},
            token="",
        )
        self.assertEqual(s_relogin, 200)
        new_tok = relogin_res["token"]
        s_cancel_ok, _ = self._req(f"/api/sales/{sale_ok['id']}/cancel", method="POST", token=new_tok)
        self.assertEqual(s_cancel_ok, 200)

        # Logout invalidates session
        self._req("/api/auth/logout", method="POST", body={}, token=new_tok)
        s_after_logout, _ = self._req("/api/auth/me", token=new_tok)
        self.assertEqual(s_after_logout, 401)

    def test_28_staff_payroll_and_cashbook_sync(self) -> None:
        nov_month = "2026-11"  # 30 days
        s_pay, pay_data = self._req(f"/api/payroll?month={nov_month}")
        self.assertEqual(s_pay, 200)
        self.assertEqual(pay_data["month_days"], 30)
        self.assertGreaterEqual(len(pay_data["items"]), 2)

        thom_row = next(it for it in pay_data["items"] if it["staff_name"] == "Trần Thơm")
        self.assertEqual(thom_row["base_salary"], 7_000_000.0)
        self.assertEqual(thom_row["responsibility_allowance"], 500_000.0)
        self.assertEqual(thom_row["daily_rate"], 233_333.0)
        self.assertEqual(thom_row["hourly_rate"], 29_167.0)
        # Worked full 30 days in 30-day month + 2 paid leave days = 32 days -> 7,466,667 + 500,000 = 7,966,667
        self.assertEqual(thom_row["effective_days"], 32.0)
        self.assertEqual(thom_row["prorated_base"], 7_466_667.0)
        self.assertEqual(thom_row["net_salary"], 7_966_667.0 + thom_row["commission_amount"])

        phuong_row = next(it for it in pay_data["items"] if it["staff_name"] == "Thu Phương")

        # Save draft for Thu Phương: 28 actual days + 2 paid leave = 30/30 days (7,000,000) + 500,000 + 2h overtime (58,333) + 200k bonus - 50k ded
        s_save, saved_data = self._req(
            "/api/payroll/save",
            method="POST",
            body={
                "month": nov_month,
                "items": [
                    {
                        "staff_id": phuong_row["staff_id"],
                        "base_salary": 7_000_000,
                        "responsibility_allowance": 500_000,
                        "standard_days": 30,
                        "actual_days": 28,
                        "paid_leave_days": 2,
                        "pay_unused_leave": True,
                        "overtime_hours": 2,
                        "commission_pct": phuong_row["commission_pct"],
                        "bonus": 200_000,
                        "deduction": 50_000,
                    }
                ],
            },
        )
        self.assertEqual(s_save, 200)
        phuong_saved = next(it for it in saved_data["items"] if it["staff_id"] == phuong_row["staff_id"])
        self.assertEqual(phuong_saved["effective_days"], 30.0)
        self.assertEqual(phuong_saved["overtime_amount"], 58_333.0)
        expected_net = 7_500_000.0 + 58_333.0 + phuong_saved["commission_amount"] + 150_000.0
        self.assertEqual(phuong_saved["net_salary"], expected_net)

        # Pay Thu Phương via MB HKD bank transfer -> automatically records PC-... in cashbook
        s_paid, paid_res = self._req(
            "/api/payroll/pay",
            method="POST",
            body={
                "month": nov_month,
                "staff_id": phuong_row["staff_id"],
                "payment_method": "Chuyển khoản - MB (Hộ KD)",
            },
        )
        self.assertEqual(s_paid, 201)
        self.assertEqual(paid_res["paid_count"], 1)
        self.assertTrue(paid_res["cashbook_codes"][0].startswith("PC-"))
        phuong_paid = next(it for it in paid_res["payroll"]["items"] if it["staff_id"] == phuong_row["staff_id"])
        self.assertEqual(phuong_paid["status"], "paid")

        # Verify cashbook payment records exact net amount
        _, fin = self._req("/api/finance")
        self.assertTrue(any(e["code"] == paid_res["cashbook_codes"][0] and e["amount"] == expected_net for e in fin["entries"]))

        csv_s, csv_bytes = self._req(f"/api/payroll/export?month={nov_month}")
        self.assertEqual(csv_s, 200)
        self.assertIn("Đơn giá/giờ", csv_bytes.decode("utf-8-sig"))

        # Non-finance staff cannot access payroll
        _, stf_login = self._req("/api/auth/login", method="POST", body={"username": "phuong", "pin": TEST_STAFF_PIN}, token="")
        s_forb, _ = self._req(f"/api/payroll?month={nov_month}", token=stf_login["token"])
        self.assertEqual(s_forb, 403)

    def test_29_staff_attendance_and_payroll_sync(self):
        nov_month = "2026-11"
        _, stf_login = self._req("/api/auth/login", method="POST", body={"username": "phuong", "pin": TEST_STAFF_PIN}, token="")
        stf_token = stf_login["token"]

        # Staff without view_finance gets 403 on attendance board & bulk, 200 on self checkin
        s_att, _ = self._req(f"/api/attendance?month={nov_month}", token=stf_token)
        self.assertEqual(s_att, 403)
        s_bulk, _ = self._req("/api/attendance/bulk", method="POST", body={"month": nov_month, "up_to": "today"}, token=stf_token)
        self.assertEqual(s_bulk, 403)
        s_chk, chk_res = self._req("/api/attendance/checkin", method="POST", body={}, token=stf_token)
        self.assertEqual(s_chk, 200)
        self.assertTrue(chk_res["ok"])
        self.assertEqual(chk_res["status"], "present")

        # Owner gets attendance board & bulk-fills 30 days for Thu Phương
        s_get, att = self._req(f"/api/attendance?month={nov_month}")
        self.assertEqual(s_get, 200)
        self.assertEqual(att["month_days"], 30)
        phuong_row = next(r for r in att["staff_rows"] if "Phương" in r["staff_name"])
        phuong_id = phuong_row["staff_id"]

        s_b2, att2 = self._req(
            "/api/attendance/bulk",
            method="POST",
            body={"month": nov_month, "up_to": "month_end", "staff_id": phuong_id, "status": "present", "overwrite": True},
        )
        self.assertEqual(s_b2, 200)
        p2 = next(r for r in att2["staff_rows"] if r["staff_id"] == phuong_id)
        self.assertEqual(p2["summary"]["attended_days"], 30.0)

        # Mark 2 days paid_leave & 1 day half with 2h overtime
        self._req("/api/attendance", method="POST", body={"staff_id": phuong_id, "work_date": "2026-11-28", "status": "paid_leave"})
        self._req("/api/attendance", method="POST", body={"staff_id": phuong_id, "work_date": "2026-11-29", "status": "paid_leave"})
        s_m, att3 = self._req(
            "/api/attendance",
            method="POST",
            body={"staff_id": phuong_id, "work_date": "2026-11-30", "status": "half", "overtime_hours": 2, "note": "Trực tối"},
        )
        self.assertEqual(s_m, 200)
        p3 = next(r for r in att3["staff_rows"] if r["staff_id"] == phuong_id)
        self.assertEqual(p3["summary"]["attended_days"], 27.5)
        self.assertEqual(p3["summary"]["leave_days"], 2)
        self.assertEqual(p3["summary"]["overtime_hours"], 2.0)

        # Sync to payroll and verify actual_days=27.5, overtime_hours=2.0, effective_days=29.5
        s_sync, pay = self._req("/api/attendance/sync-payroll", method="POST", body={"month": nov_month})
        self.assertEqual(s_sync, 200)
        p_sync = next(r for r in pay["items"] if r["staff_id"] == phuong_id)
        self.assertEqual(p_sync["actual_days"], 27.5)
        self.assertEqual(p_sync["overtime_hours"], 2.0)
        self.assertEqual(p_sync["effective_days"], 29.5)

    def test_30_overtime_quick_entry_and_multiplier(self):
        nov_month = "2026-11"
        _, stf_login = self._req("/api/auth/login", method="POST", body={"username": "phuong", "pin": TEST_STAFF_PIN}, token="")
        stf_token = stf_login["token"]

        _, att = self._req(f"/api/attendance?month={nov_month}")
        phuong_id = next(r["staff_id"] for r in att["staff_rows"] if "Phương" in r["staff_name"])

        # Non-finance staff cannot call /api/attendance/overtime, but can self-report today's OT via checkin
        s_forb, _ = self._req(
            "/api/attendance/overtime",
            method="POST",
            body={"staff_id": phuong_id, "work_date": "2026-11-10", "overtime_hours": 2},
            token=stf_token,
        )
        self.assertEqual(s_forb, 403)
        s_self_ot, self_res = self._req(
            "/api/attendance/checkin",
            method="POST",
            body={"overtime_hours": 1.5, "note": "Bán thêm ca tối"},
            token=stf_token,
        )
        self.assertEqual(s_self_ot, 200)
        self.assertEqual(self_res["overtime_hours"], 1.5)

        # Marking overtime on an empty date auto-marks present (1.0 day)
        s_ot, att1 = self._req(
            "/api/attendance/overtime",
            method="POST",
            body={"staff_id": phuong_id, "work_date": "2026-11-12", "overtime_hours": 2.0, "mode": "set", "note": "Kiểm kho tối"},
        )
        self.assertEqual(s_ot, 200)
        p1 = next(r for r in att1["staff_rows"] if r["staff_id"] == phuong_id)
        self.assertEqual(p1["records"]["2026-11-12"]["status"], "present")
        self.assertEqual(p1["records"]["2026-11-12"]["overtime_hours"], 2.0)

        # Cycling status without sending overtime_hours must preserve existing overtime & note!
        s_cyc, att2 = self._req(
            "/api/attendance",
            method="POST",
            body={"staff_id": phuong_id, "work_date": "2026-11-12", "status": "half"},
        )
        self.assertEqual(s_cyc, 200)
        p2 = next(r for r in att2["staff_rows"] if r["staff_id"] == phuong_id)
        self.assertEqual(p2["records"]["2026-11-12"]["overtime_hours"], 2.0)
        self.assertEqual(p2["records"]["2026-11-12"]["note"], "Kiểm kho tối")

        # Mode 'toggle' with same hours turns OT off -> 0
        s_tog, att3 = self._req(
            "/api/attendance/overtime",
            method="POST",
            body={"staff_id": phuong_id, "work_date": "2026-11-12", "overtime_hours": 2.0, "mode": "toggle"},
        )
        self.assertEqual(s_tog, 200)
        p3 = next(r for r in att3["staff_rows"] if r["staff_id"] == phuong_id)
        self.assertEqual(p3["records"]["2026-11-12"]["overtime_hours"], 0.0)

        # Overtime multiplier 1.5x in payroll calculation
        s_save, saved_pay = self._req(
            "/api/payroll/save",
            method="POST",
            body={
                "month": nov_month,
                "items": [{
                    "staff_id": phuong_id,
                    "base_salary": 7_000_000,
                    "responsibility_allowance": 500_000,
                    "standard_days": 30,
                    "actual_days": 30,
                    "paid_leave_days": 2,
                    "pay_unused_leave": True,
                    "overtime_hours": 4,
                    "overtime_multiplier": 1.5,
                }],
            },
        )
        self.assertEqual(s_save, 200)
        pm = next(r for r in saved_pay["items"] if r["staff_id"] == phuong_id)
        self.assertEqual(pm["overtime_multiplier"], 1.5)
        self.assertEqual(pm["overtime_amount"], round((7_000_000 / 30 / 8) * 4 * 1.5, 0))

    def test_31_store_settings_hotline_and_crm_sync(self):
        # Owner reads default settings
        s0, cfg0 = self._req("/api/store-settings")
        self.assertEqual(s0, 200)
        self.assertEqual(cfg0["pharmacy_name"], "Nhà Thuốc Nguyễn Bàng")
        self.assertEqual(cfg0["hotline"], "0386 637 069")

        # Regular staff can read settings (for receipt printing) but cannot update (403)
        _, stf_login = self._req("/api/auth/login", method="POST", body={"username": "phuong", "pin": TEST_STAFF_PIN}, token="")
        stf_tok = stf_login["token"]
        s_r, _ = self._req("/api/store-settings", token=stf_tok)
        self.assertEqual(s_r, 200)
        s_w, _ = self._req("/api/store-settings", method="PUT", body={"hotline": "0999 888 777"}, token=stf_tok)
        self.assertEqual(s_w, 403)

        # Owner updates hotline, pharmacy_name, address, receipt_footer
        s_upd, cfg1 = self._req(
            "/api/store-settings",
            method="PUT",
            body={
                "pharmacy_name": "Nhà Thuốc Nguyễn Bàng",
                "hotline": "0988 123 456",
                "address": "Số 18 Đường Mới",
                "receipt_footer": "Cảm ơn quý khách!",
            },
        )
        self.assertEqual(s_upd, 200)
        self.assertEqual(cfg1["hotline"], "0988 123 456")
        self.assertEqual(cfg1["zalo_digits"], "0988123456")
        self.assertEqual(cfg1["address"], "Số 18 Đường Mới")

        # Verify CRM rules & manual test message automatically use the new hotline
        _, crm = self._req("/api/crm")
        self.assertTrue(any("0988123456" in r["template"] or "0988 123 456" in r["template"] for r in crm["rules"]))
        _, custs = self._req("/api/customers")
        _, log = self._req("/api/crm/test", method="POST", body={"customer_id": custs[0]["id"]})
        self.assertIn("0988 123 456", log["message"])

    def test_32_opening_stock_excel_import_and_cashbook_isolation(self):
        import base64
        import excel_io

        # Non-import staff forbidden (403)
        _, stf_login = self._req("/api/auth/login", method="POST", body={"username": "phuong", "pin": TEST_STAFF_PIN}, token="")
        stf_tok = stf_login["token"]
        s_f1, _ = self._req("/api/imports/opening-stock/template", token=stf_tok)
        self.assertEqual(s_f1, 403)
        s_f2, _ = self._req("/api/imports/opening-stock/parse", method="POST", body={}, token=stf_tok)
        self.assertEqual(s_f2, 403)

        # Download blank template and existing-stock workbook
        s_t0, tpl_bytes = self._req("/api/imports/opening-stock/template?existing=0")
        self.assertEqual(s_t0, 200)
        self.assertTrue(tpl_bytes.startswith(b"PK"))
        s_t1, exist_bytes = self._req("/api/imports/opening-stock/template?existing=1")
        self.assertEqual(s_t1, 200)
        parsed_sheet = excel_io.read_spreadsheet_rows("exist.xlsx", exist_bytes)
        self.assertGreaterEqual(len(parsed_sheet), 17)

        # Build custom .xlsx with 1 matched existing SKU (with unit conversion) and 1 brand-new medicine (MM/YYYY expiry)
        wb_bytes = excel_io.build_xlsx_workbook([(
            "Ton_Dau_Ky",
            [
                [
                    "Mã SKU", "Mã vạch", "Tên thuốc / Hàng hóa *", "Hoạt chất", "Nhóm thuốc",
                    "Phân loại", "Đơn vị bán *", "Đơn vị nhập", "Quy đổi", "Số lô *",
                    "Hạn sử dụng *", "Số lượng tồn *", "Giá vốn / ĐV nhập *", "Giá bán lẻ / ĐV bán *",
                ],
                [
                    "THU002", "", "Augmentin 1g (Hộp 14 viên)", "Amoxicillin", "Kháng sinh",
                    "RX", "Vỉ", "Hộp", 2, "AUG-EXCEL-01",
                    "31/12/2027", 10, "220.000", "128.000",
                ],
                [
                    "", "", "Hoạt Huyết Nhất Nhất (Hộp 30v)", "Đương quy, Ích mẫu", "Thảo dược tuần hoàn",
                    "TPCN", "Hộp", "Hộp", 1, "HHNN-2026",
                    "06/2028", 25, 85000, 115000,
                ],
            ],
            None,
        )])

        b64 = base64.b64encode(wb_bytes).decode("ascii")
        s_p, parsed = self._req(
            "/api/imports/opening-stock/parse",
            method="POST",
            body={"filename": "ton_dau_ky_nha_thuoc.xlsx", "content_base64": b64},
        )
        self.assertEqual(s_p, 200)
        self.assertEqual(parsed["summary"]["valid_rows"], 2)
        self.assertEqual(parsed["summary"]["error_rows"], 0)
        self.assertEqual(parsed["summary"]["matched_existing"], 1)
        self.assertEqual(parsed["summary"]["new_medicines"], 1)
        self.assertEqual(parsed["summary"]["total_base_qty"], 45)  # 10*2 + 25*1

        r_aug, r_hh = parsed["rows"]
        self.assertEqual(r_aug["expiry_date"], "2027-12-31")
        self.assertEqual(r_aug["base_qty"], 20)
        self.assertEqual(r_aug["base_import_price"], 110_000.0)
        self.assertEqual(r_hh["expiry_date"], "2028-06-30")
        self.assertEqual(r_hh["product_type"], "tpcn")

        # Snapshot cashbook & supplier debts before commit
        _, fin_before = self._req("/api/finance")
        cb_count_before = len(fin_before["entries"])
        debt_count_before = len(fin_before["supplier_debts"])

        # Commit opening stock with replace_matched (zeroes old THU002 stock before loading 20 units)
        s_c, res = self._req(
            "/api/imports/opening-stock/commit",
            method="POST",
            body={
                "mode": "replace_matched",
                "opening_date": "2026-12-01",
                "items": parsed["rows"],
            },
        )
        self.assertEqual(s_c, 201)
        self.assertTrue(res["import_order"]["code"].startswith("TDK-"))
        self.assertEqual(res["import_order"]["supplier_name"], "Tồn đầu kỳ (Nội bộ)")
        self.assertEqual(res["import_order"]["is_opening_stock"], 1)
        self.assertEqual(res["import_order"]["paid_amount"], 0.0)
        self.assertEqual(res["import_order"]["debt_amount"], 0.0)
        self.assertEqual(res["created_medicines"], 1)
        self.assertEqual(res["matched_medicines"], 1)

        _, imp_list = self._req("/api/imports")
        tdk_row = next(r for r in imp_list if r["id"] == res["import_order"]["id"])
        self.assertEqual(tdk_row["supplier_name"], "Tồn đầu kỳ (Nội bộ)")
        self.assertEqual(tdk_row["is_opening_stock"], 1)

        # Verify inventory counts & new medicine category
        _, meds = self._req("/api/medicines")
        aug = next(m for m in meds if m["sku"] == "THU002")
        self.assertEqual(aug["valid_stock"], 20)
        hh = next(m for m in meds if "Hoạt Huyết Nhất Nhất" in m["name"])
        self.assertEqual(hh["valid_stock"], 25)
        self.assertEqual(hh["category"], "Thảo dược tuần hoàn")
        self.assertEqual(hh["product_type"], "tpcn")
        self.assertTrue(str(hh["barcode"]).startswith("893"))

        # Verify Cashbook & Supplier debts were NOT polluted by opening stock
        _, fin_after = self._req("/api/finance")
        self.assertEqual(len(fin_after["entries"]), cb_count_before)
        self.assertEqual(len(fin_after["supplier_debts"]), debt_count_before)

    def test_33_env_initial_pin_and_four_digit_pin_no_lockout(self) -> None:
        # 1. Fresh DB requires OWNER_INITIAL_PIN & STAFF_INITIAL_PIN (>= 4 digits)
        old_owner = os.environ.get("OWNER_INITIAL_PIN")
        old_staff = os.environ.get("STAFF_INITIAL_PIN")
        try:
            with tempfile.TemporaryDirectory() as td:
                fresh_db = os.path.join(td, "fresh_no_env.db")
                os.environ.pop("OWNER_INITIAL_PIN", None)
                os.environ.pop("STAFF_INITIAL_PIN", None)
                with self.assertRaises(ValueError):
                    db.init_db(db_path=fresh_db, seed=True)

                fresh_short = os.path.join(td, "fresh_short_pin.db")
                os.environ["OWNER_INITIAL_PIN"] = "123"
                os.environ["STAFF_INITIAL_PIN"] = "000"
                with self.assertRaises(ValueError):
                    db.init_db(db_path=fresh_short, seed=True)
        finally:
            if old_owner is not None:
                os.environ["OWNER_INITIAL_PIN"] = old_owner
            if old_staff is not None:
                os.environ["STAFF_INITIAL_PIN"] = old_staff

        # 2. Old 4-digit defaults ("1234" / "0000") must be rejected when env PINs are configured differently
        for u, legacy_pin in (("thom", "1234"), ("phuong", "0000")):
            s_legacy, _ = self._req("/api/auth/login", method="POST", body={"username": u, "pin": legacy_pin}, token="")
            self.assertEqual(s_legacy, 401)

        # 3. Minimum 4 numeric digits enforced on staff create, staff update, and own PIN change
        s_short_stf, _ = self._req(
            "/api/staff",
            method="POST",
            body={"name": "Nhân viên Test", "username": "nvtest", "pin": "123"},
        )
        self.assertEqual(s_short_stf, 400)
        s_alpha_stf, _ = self._req(
            "/api/staff",
            method="POST",
            body={"name": "Nhân viên Test", "username": "nvtest", "pin": "12ab"},
        )
        self.assertEqual(s_alpha_stf, 400)

        s_ok_stf, new_stf = self._req(
            "/api/staff",
            method="POST",
            body={"name": "Nhân viên Test 4", "username": "nvtest8", "pin": "1234"},
        )
        self.assertEqual(s_ok_stf, 201)

        s_short_own, _ = self._req(
            "/api/auth/change-pin",
            method="POST",
            body={"old_pin": TEST_OWNER_PIN, "new_pin": "765"},
        )
        self.assertEqual(s_short_own, 400)

        # 4. Unlimited wrong PIN retries NEVER trigger a 15-min lockout (always 401, then 200 on right PIN)
        for _ in range(7):
            s_bad, _ = self._req(
                "/api/auth/login",
                method="POST",
                body={"username": "nvtest8", "pin": "00000000"},
                token="",
            )
            self.assertEqual(s_bad, 401)

        s_good, good_res = self._req(
            "/api/auth/login",
            method="POST",
            body={"username": "nvtest8", "pin": "1234"},
            token="",
        )
        self.assertEqual(s_good, 200)
        self.assertEqual(good_res["user"]["username"], "nvtest8")

        # Self PIN change with >= 4 digits succeeds
        s_chg, _ = self._req(
            "/api/auth/change-pin",
            method="POST",
            body={"old_pin": "1234", "new_pin": "5678"},
            token=good_res["token"],
        )
        self.assertEqual(s_chg, 200)
        s_relog, _ = self._req(
            "/api/auth/login",
            method="POST",
            body={"username": "nvtest8", "pin": "5678"},
            token="",
        )
        self.assertEqual(s_relog, 200)

    def test_34_kiotviet_opening_stock_and_edit_opening_stock(self) -> None:
        import base64
        import excel_io

        wb_bytes = excel_io.build_xlsx_workbook([(
            "Tong_Hop_Ton_Kho",
            [
                ["", "TỔNG HỢP TỒN KHO", "", "", "", "", ""],
                ["", "Kho: Tất cả", "", "", "", "", ""],
                ["STT", "Tên hàng hóa", "Mã hàng hóa", "Đơn vị tính", "Tồn ", "Cuối kỳ - Giá trị", "Giá Nhập"],
                [1, "(1)", "(2)", "(3)", "(10)", "(11)", ""],
                [2, "Bơm tiểu đường BD", "0382903267255", "Cái", 10, 26000, 2600],
                [3, "Metasone viên", "8902399005296", "Vi", -3, 0, 1500],
                [4, "Osalte m viên", "3558280364093", "Lo", 0.25, 0, "#DIV/0!"],
            ],
            None,
        )])
        b64 = base64.b64encode(wb_bytes).decode("ascii")
        s_p, parsed = self._req(
            "/api/imports/opening-stock/parse",
            method="POST",
            body={"filename": "tong_hop_ton_kho.xlsx", "content_base64": b64},
        )
        self.assertEqual(s_p, 200)
        self.assertEqual(parsed["summary"]["total_rows"], 3)
        self.assertEqual(parsed["summary"]["error_rows"], 0)
        r_bom, r_met, r_osa = parsed["rows"]
        self.assertEqual(r_met["base_qty"], 0.0)
        self.assertEqual(r_met["import_unit_price"], 1500.0)
        self.assertEqual(r_osa["base_qty"], 0.25)
        self.assertEqual(r_osa["base_unit"], "Lọ")
        self.assertEqual(r_osa["import_unit_price"], 0.0)

        s_c, _ = self._req(
            "/api/imports/opening-stock/commit",
            method="POST",
            body={"mode": "add", "items": parsed["rows"]},
        )
        self.assertEqual(s_c, 201)

        _, meds = self._req("/api/medicines?q=Metasone")
        met = next(m for m in meds if "Metasone" in m["name"])
        self.assertEqual(met["valid_stock"], 0.0)
        self.assertEqual(met["default_import_price"], 1500.0)

        # Edit opening stock & import price -> non-import staff forbidden (403)
        _, stf_login = self._req("/api/auth/login", method="POST", body={"username": "phuong", "pin": TEST_STAFF_PIN}, token="")
        s_f, _ = self._req(
            f"/api/medicines/{met['id']}/opening-stock",
            method="PUT",
            body={"opening_qty": 12.5, "import_price": 2200},
            token=stf_login["token"],
        )
        self.assertEqual(s_f, 403)

        # Owner updates opening_qty, import_price, sale_price, sku
        _, fin_before = self._req("/api/finance")
        s_edit, edited = self._req(
            f"/api/medicines/{met['id']}/opening-stock",
            method="PUT",
            body={
                "sku": "TH-EDIT-01",
                "opening_qty": 12.5,
                "import_price": 2200,
                "sale_price": 4000,
            },
        )
        self.assertEqual(s_edit, 200)
        self.assertEqual(edited["sku"], "TH-EDIT-01")
        self.assertEqual(edited["valid_stock"], 12.5)
        self.assertEqual(edited["default_import_price"], 2200.0)
        self.assertEqual(edited["default_sale_price"], 4000.0)

        _, fin_after = self._req("/api/finance")
        self.assertEqual(len(fin_after["entries"]), len(fin_before["entries"]))

    def test_35_five_way_product_type_classification(self):
        # Verify 5-way heuristic classifier across all 5 categories AND accurate pharmacology groups
        cases = [
            ("Augmentin 625mg", "rx", "Kháng sinh"),
            ("Acyclovir STD 800mg", "rx", "Kháng virus"),
            ("Acyclovir STD cream 2g", "otc", "Kháng virus"),
            ("Tamiflu", "rx", "Kháng virus"),
            ("Sporal hộp 4 viên", "rx", "Kháng nấm"),
            ("Canesten tube 10g", "otc", "Kháng nấm"),
            ("Cravit 0,5%", "rx", "Mắt - Tai - Mũi"),
            ("Avamys 120 liều xịt", "rx", "Mắt - Tai - Mũi"),
            ("Betamethason 30 g", "rx", "Da liễu"),
            ("Medrol 16mg", "rx", "Corticoid - Kháng viêm"),
            ("Waisan Eperison 50mg", "rx", "Giảm đau - Cơ xương khớp"),
            ("Panadol extra", "otc", "Giảm đau - Hạ sốt"),
            ("Gaviscon 10ml", "otc", "Tiêu hóa"),
            ("Povidine Povidon iod 10% sát khuẩn lọ 90ml", "otc", "Da liễu"),
            ("Conipa ( Kẽm )", "tpcn", "Vitamin & TPCN"),
            ("Vitamin 3B Gold", "tpcn", "Vitamin & TPCN"),
            ("Sữa rửa mặt Cetaphil", "cosmetic", "Dược mỹ phẩm"),
            ("Kem đánh răng Ngọc Châu 100g", "cosmetic", "Dược mỹ phẩm"),
            ("Bơm tiêm 5ml", "supply", "Vật tư y tế"),
            ("Bao cao su Durex Fetherlite", "supply", "Vật tư y tế"),
        ]
        for name, expected_pt, expected_cat in cases:
            pt, cat, _ = services.classify_product_by_name(name)
            self.assertEqual(pt, expected_pt, f"Expected type {expected_pt} for '{name}', got {pt}")
            self.assertEqual(cat, expected_cat, f"Expected category {expected_cat} for '{name}', got {cat}")

        # Verify POST /api/medicines supports cosmetic & supply
        s_cos, cos = self._req(
            "/api/medicines",
            method="POST",
            body={
                "sku": "MP9001",
                "name": "Sữa rửa mặt Cetaphil 125ml",
                "category": "Dược mỹ phẩm",
                "unit": "Chai",
                "product_type": "cosmetic",
                "default_import_price": 120000,
                "default_sale_price": 150000,
            },
        )
        self.assertEqual(s_cos, 201)
        self.assertEqual(cos["product_type"], "cosmetic")
        self.assertEqual(cos["is_rx"], 0)

        s_sup, sup = self._req(
            "/api/medicines",
            method="POST",
            body={
                "sku": "VT9001",
                "name": "Bơm tiêm 5ml",
                "category": "Vật tư y tế",
                "unit": "Chiếc",
                "product_type": "supply",
                "default_import_price": 1000,
                "default_sale_price": 2000,
            },
        )
        self.assertEqual(s_sup, 201)
        self.assertEqual(sup["product_type"], "supply")
        self.assertEqual(sup["is_rx"], 0)

        # Verify PUT /api/medicines/<id>/opening-stock can switch between all 5 product_type values
        s_up1, up1 = self._req(
            f"/api/medicines/{sup['id']}/opening-stock",
            method="PUT",
            body={"product_type": "rx", "opening_qty": 10},
        )
        self.assertEqual(s_up1, 200)
        self.assertEqual(up1["product_type"], "rx")
        self.assertEqual(up1["is_rx"], 1)

        s_up2, up2 = self._req(
            f"/api/medicines/{sup['id']}/opening-stock",
            method="PUT",
            body={"product_type": "supply"},
        )
        self.assertEqual(s_up2, 200)
        self.assertEqual(up2["product_type"], "supply")
        self.assertEqual(up2["is_rx"], 0)

    def test_36_pos_quick_price_and_image_update(self):
        # Create a medicine and two distinct batches to prove pos-quick never wipes batch quantities
        s_m, med = self._req(
            "/api/medicines",
            method="POST",
            body={
                "sku": "PQ9001",
                "name": "Thuốc test giá nhanh POS",
                "category": "Thuốc khác",
                "unit": "Hộp",
                "default_import_price": 0,
                "default_sale_price": 0,
            },
        )
        self.assertEqual(s_m, 201)
        med_id = med["id"]

        _, sups = self._req("/api/suppliers")
        sup_id = sups[0]["id"]
        for batch_no, exp, qty in [("LOT-A", "2027-06-30", 5), ("LOT-B", "2027-12-31", 8)]:
            s_i, _ = self._req(
                "/api/imports",
                method="POST",
                body={
                    "supplier_id": sup_id,
                    "import_date": "2026-12-01",
                    "paid_amount": 0,
                    "items": [
                        {
                            "medicine_id": med_id,
                            "batch_no": batch_no,
                            "expiry_date": exp,
                            "quantity": qty,
                            "import_price": 10000,
                            "sale_price": 0,
                        }
                    ],
                },
            )
            self.assertEqual(s_i, 201)

        # Sales staff cannot edit import_price or default sale_price from pos-quick
        _, stf_login = self._req("/api/auth/login", method="POST", body={"username": "phuong", "pin": TEST_STAFF_PIN}, token="")
        stf_tok = stf_login["token"]

        s_f1, _ = self._req(
            f"/api/medicines/{med_id}/pos-quick",
            method="PUT",
            body={"import_price": 12000},
            token=stf_tok,
        )
        self.assertEqual(s_f1, 403)

        s_f2, _ = self._req(
            f"/api/medicines/{med_id}/pos-quick",
            method="PUT",
            body={"sale_price": 25000},
            token=stf_tok,
        )
        self.assertEqual(s_f2, 403)

        # Sales staff CAN attach a product photo; import_price remains redacted
        # Staff updates image_url and dosage_guide (allowed), import_price field is NOT exposed
        s_img, img_res = self._req(
            f"/api/medicines/{med_id}/pos-quick",
            method="PUT",
            body={
                "image_url": "https://example.com/panadol.jpg",
                "dosage_guide": "Ngày uống 2 lần, sáng 1, tối 1 sau ăn",
            },
            token=stf_tok,
        )
        self.assertEqual(s_img, 200)
        self.assertEqual(img_res["image_url"], "https://example.com/panadol.jpg")
        self.assertEqual(img_res["dosage_guide"], "Ngày uống 2 lần, sáng 1, tối 1 sau ăn")
        self.assertIsNone(img_res["default_import_price"])

        # Owner updates import_price, sale_price, and data-URL photo without altering multi-lot stock (5 + 8 = 13)
        s_own, own_res = self._req(
            f"/api/medicines/{med_id}/pos-quick",
            method="PUT",
            body={
                "import_price": 15000,
                "sale_price": 25000,
                "image_url": "data:image/jpeg;base64,/9j/4AAQSkZJRg==",
            },
        )
        self.assertEqual(s_own, 200)
        self.assertEqual(own_res["default_import_price"], 15000.0)
        self.assertEqual(own_res["default_sale_price"], 25000.0)
        self.assertEqual(own_res["valid_stock"], 13.0)
        self.assertEqual(own_res["image_url"], "data:image/jpeg;base64,/9j/4AAQSkZJRg==")

        _, batches = self._req("/api/batches")
        med_batches = [b for b in batches if b["medicine_id"] == med_id and b["quantity_remaining"] > 0]
        self.assertEqual(len(med_batches), 2)
        for b in med_batches:
            self.assertEqual(b["import_price"], 15000.0)
            self.assertEqual(b["sale_price"], 25000.0)

        # Verify POST /api/medicines/<id>/auto-image saves real image when matched & returns found=False when blank
        from unittest import mock

        with mock.patch("services.find_medicine_real_image", return_value="https://ts4.mm.bing.net/th?id=OIP.test&pid=15.1"):
            s_a1, a1 = self._req(f"/api/medicines/{med_id}/auto-image", method="POST", body={})
        self.assertEqual(s_a1, 200)
        self.assertTrue(a1["found"])
        self.assertEqual(a1["medicine"]["image_url"], "https://ts4.mm.bing.net/th?id=OIP.test&pid=15.1")

        with mock.patch("services.find_medicine_real_image", return_value=""):
            s_a2, a2 = self._req(f"/api/medicines/{med_id}/auto-image", method="POST", body={})
        self.assertEqual(s_a2, 200)
        self.assertFalse(a2["found"])

    def test_37_excel_data_export_and_rbac(self) -> None:
        import io
        import zipfile
        import excel_io

        # Owner exports full workbook (.xlsx)
        req_all = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/export/excel?scope=all",
            headers={"X-Auth-Token": self.auth_token},
        )
        with urllib.request.urlopen(req_all) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("spreadsheetml.sheet", resp.headers.get("Content-Type", ""))
            xlsx_all = resp.read()
        self.assertTrue(xlsx_all.startswith(b"PK"))
        with zipfile.ZipFile(io.BytesIO(xlsx_all)) as zf:
            wb_xml = zf.read("xl/workbook.xml").decode("utf-8")
            for sheet in ("Ton kho hang hoa", "Chi tiet Lo HSD", "Don ban hang", "Phieu nhap kho", "Thu chi - So quy", "Khach hang &amp; NCC"):
                self.assertIn(sheet, wb_xml)

        parsed_rows = excel_io.read_spreadsheet_rows("ton-kho.xlsx", xlsx_all)
        self.assertGreater(len(parsed_rows), 1)
        self.assertIn("Giá nhập (VNĐ)", parsed_rows[0])

        # Staff without view_cost_profit/view_reports/view_finance/manage_import:
        # - scope=all is forbidden (403)
        # - scope=inventory succeeds (200) and redacts cost columns
        s_login, staff_login = self._req(
            "/api/auth/login",
            method="POST",
            body={"username": "phuong", "pin": TEST_STAFF_PIN},
            token="",
        )
        self.assertEqual(s_login, 200)
        staff_token = staff_login["token"]

        s_staff_all, _ = self._req("/api/export/excel?scope=all", token=staff_token)
        self.assertEqual(s_staff_all, 403)

        req_staff_inv = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/api/export/excel?scope=inventory",
            headers={"X-Auth-Token": staff_token},
        )
        with urllib.request.urlopen(req_staff_inv) as resp:
            self.assertEqual(resp.status, 200)
            xlsx_staff = resp.read()
        staff_rows = excel_io.read_spreadsheet_rows("ton-kho-nv.xlsx", xlsx_staff)
        self.assertNotIn("Giá nhập (VNĐ)", staff_rows[0])
        self.assertNotIn("Trị giá tồn vốn (VNĐ)", staff_rows[0])

    def test_38_static_print_pipeline_and_no_cache(self) -> None:
        for path in ("/", "/app.js", "/styles.css"):
            with urllib.request.urlopen(f"http://127.0.0.1:{self.port}{path}") as resp:
                self.assertEqual(resp.status, 200)
                cc = resp.headers.get("Cache-Control", "")
                self.assertIn("no-store", cc)
                body = resp.read().decode("utf-8")
            if path == "/":
                self.assertIn("printInvoiceModal()", body)
                self.assertIn("printImportDetailModal()", body)
                self.assertIn("printBarcodeModal()", body)
                self.assertNotIn('onclick="window.print()"', body)
            elif path == "/app.js":
                self.assertIn("function printAreaInIframe(", body)
                self.assertIn("thomcare-print-frame", body)
                self.assertIn("PRINT_MODAL_IDS", body)
                self.assertIn("HÓA ĐƠN BÁN LẺ", body)
                self.assertIn("inv-dosage-line", body)
                self.assertIn("DOSAGE_PRESETS", body)
                self.assertIn("saveInvoiceItemDosage", body)
                self.assertIn("inv-item-top-row", body)
                self.assertIn("inv-item-val-row", body)
                self.assertIn("function setCartQty(", body)
                self.assertIn("qty-input", body)
                self.assertIn("clearCartRowDosage", body)
            if path == "/":
                self.assertIn('option value="k80" selected', body)
                self.assertIn('id="pos-dosage-datalist"', body)
                self.assertIn('id="inv-show-dosage-print"', body)

    def test_39_update_sale_order_dosage_and_medicine_default(self) -> None:
        _, meds = self._req("/api/medicines")
        med = meds[0]
        _, order = self._req(
            "/api/sales",
            method="POST",
            body={
                "items": [{"medicine_id": med["id"], "quantity": 1, "unit_price": med["default_sale_price"]}],
                "payment_method": "Tiền mặt",
            },
        )
        si_id = order["items"][0]["id"]
        s_upd, updated = self._req(
            f"/api/sales/{order['id']}/dosage",
            method="PUT",
            body={
                "items": [{"sale_item_id": si_id, "dosage_instruction": "Hòa tan 1 viên vào nước, uống cách nhau 4-6 giờ"}],
                "save_default": True,
            },
        )
        self.assertEqual(s_upd, 200)
        self.assertEqual(updated["items"][0]["dosage_instruction"], "Hòa tan 1 viên vào nước, uống cách nhau 4-6 giờ")
        _, meds_after = self._req(f"/api/medicines?q={urllib.parse.quote(med['sku'])}")
        target = [m for m in meds_after if m["id"] == med["id"]][0]
        self.assertEqual(target["dosage_guide"], "Hòa tan 1 viên vào nước, uống cách nhau 4-6 giờ")

        # Explicitly clearing dosage_instruction on POS should NOT fall back to med.dosage_guide
        _, cleared_order = self._req(
            "/api/sales",
            method="POST",
            body={
                "items": [{"medicine_id": med["id"], "quantity": 1, "unit_price": med["default_sale_price"], "dosage_instruction": ""}],
                "payment_method": "Tiền mặt",
            },
        )
        self.assertEqual(cleared_order["items"][0]["dosage_instruction"], "")

    def test_40_leaflet_dosage_guide_inference_and_seed(self) -> None:
        import dosage_guides

        self.assertIn("Pha tan 1 viên", dosage_guides.infer_dosage_guide("Efferalgan 500mg viên sủi", "Giảm đau - Hạ sốt", "otc", "Viên"))
        self.assertIn("Đặt hậu môn", dosage_guides.infer_dosage_guide("Efferalgan 150mg viên đặt hộp 10 viên", "Giảm đau - Hạ sốt", "otc", "Viên"))
        self.assertIn("5 lần/ngày", dosage_guides.infer_dosage_guide("Acypes 800 ( Acyclovir 800mg )", "Kháng virus", "rx", "Viên"))
        self.assertIn("Đặt sâu", dosage_guides.infer_dosage_guide("Canesten 6Viên", "Kháng nấm", "rx", "Viên"))
        self.assertIn("2-3 lần/ngày", dosage_guides.infer_dosage_guide("Gel giảm sẹo Urgo 7g", "Vật tư y tế", "supply", "Tuýp"))

        s_c, created = self._req(
            "/api/medicines",
            method="POST",
            body={
                "sku": "EFFE500T",
                "name": "Efferalgan 500mg viên sủi test",
                "category": "Giảm đau - Hạ sốt",
                "unit": "Viên",
                "default_sale_price": 5000,
            },
        )
        self.assertEqual(s_c, 201)
        self.assertIn("Pha tan 1 viên", created["dosage_guide"])

    def test_41_strict_image_lookup_rejects_wrong_brand_and_strength(self) -> None:
        from unittest import mock
        import html as _html
        import services

        fake_blocks = [
            {"murl": "https://nhathuoclongchau.com.vn/oracortia.jpg", "turl": "https://ts1.mm.bing.net/th?id=OIP.wrong1", "purl": "https://nhathuoclongchau.com.vn/gel-nhiet-mieng-oracortia", "t": "Gel nhiệt miệng Oracortia 5g"},
            {"murl": "https://nhathuoclongchau.com.vn/kamizetap.jpg", "turl": "https://ts1.mm.bing.net/th?id=OIP.right1", "purl": "https://nhathuoclongchau.com.vn/gel-nhiet-mieng-kamizetap", "t": "Gel nhiệt miệng Kamizetap 10g"},
        ]
        body1 = "".join(f'm="{_html.escape(json.dumps(b))}"' for b in [fake_blocks[0]])
        body2 = "".join(f'm="{_html.escape(json.dumps(b))}"' for b in fake_blocks)

        class _Resp:
            def __init__(self, txt: str) -> None:
                self._b = txt.encode("utf-8")
            def read(self) -> bytes:
                return self._b

        with mock.patch("urllib.request.urlopen", side_effect=[_Resp(body1), _Resp(body1), _Resp(body1)]):
            self.assertEqual(services.find_medicine_real_image("Gel Nhiệt miệng Kamizetap 10G"), "")

        with mock.patch("urllib.request.urlopen", return_value=_Resp(body2)):
            self.assertEqual(services.find_medicine_real_image("Gel Nhiệt miệng Kamizetap 10G"), "https://ts1.mm.bing.net/th?id=OIP.right1")


if __name__ == "__main__":
    unittest.main(verbosity=2)
