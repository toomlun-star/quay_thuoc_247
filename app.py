"""HTTP server, REST API router, and background CRM automation worker."""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import re
import threading
import time
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

import db
import services

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
DB_WRITE_LOCK = threading.Lock()


class PharmacyRequestHandler(BaseHTTPRequestHandler):
    """Serve static frontend assets and JSON REST APIs."""

    server_version = "PharmaCare/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        # Keep console output clean and readable
        pass

    def _send_json(self, payload: Any, status: int = HTTPStatus.OK, extra_headers: dict[str, str] | None = None) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _extract_token(self, qs: dict[str, list[str]] | None = None) -> str:
        tok = (self.headers.get("X-Auth-Token") or "").strip()
        if tok:
            return tok
        auth = (self.headers.get("Authorization") or "").strip()
        if auth.lower().startswith("bearer "):
            return auth[7:].strip()
        cookie_hdr = self.headers.get("Cookie") or ""
        for part in cookie_hdr.split(";"):
            k, _, v = part.strip().partition("=")
            if k == "pharmacy_token" and v:
                return v.strip()
        if qs and qs.get("token"):
            return (qs["token"][0] or "").strip()
        return ""

    def _require_user(self, conn: Any, qs: dict[str, list[str]] | None = None) -> dict[str, Any]:
        token = self._extract_token(qs)
        user = services.get_session_user(conn, token)
        if not user:
            raise services.AuthError("Vui lòng đăng nhập bằng tài khoản nhân viên & mã PIN.")
        return user

    @staticmethod
    def _require_perm(user: dict[str, Any], perm_key: str, msg: str) -> None:
        if not user.get("permissions", {}).get(perm_key):
            raise PermissionError(msg)

    def _send_bytes(
        self,
        data: bytes,
        content_type: str,
        filename: str | None = None,
        cache_control: str | None = None,
    ) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        if cache_control:
            self.send_header("Cache-Control", cache_control)
            if "no-store" in cache_control:
                self.send_header("Pragma", "no-cache")
                self.send_header("Expires", "0")
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(data)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _serve_static(self, rel_path: str) -> None:
        clean_path = rel_path.lstrip("/") or "index.html"
        full_path = os.path.normpath(os.path.join(STATIC_DIR, clean_path))
        if not full_path.startswith(os.path.normpath(STATIC_DIR)) or not os.path.isfile(full_path):
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return
        ctype, _ = mimetypes.guess_type(full_path)
        with open(full_path, "rb") as f:
            data = f.read()
        is_image = clean_path.replace("\\", "/").startswith("images/")
        cache_hdr = "public, max-age=86400" if is_image else "no-store, no-cache, must-revalidate"
        self._send_bytes(data, f"{ctype or 'application/octet-stream'}; charset=utf-8", cache_control=cache_hdr)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if not path.startswith("/api/"):
            self._serve_static("index.html" if path == "/" else path)
            return

        db_path = getattr(self.server, "db_path", None)
        conn = db.get_connection(db_path)
        try:
            if path == "/api/auth/accounts":
                self._send_json(services.list_auth_accounts(conn))
                return

            user = self._require_user(conn, qs)
            perms = user["permissions"]
            can_cost = bool(perms.get("view_cost_profit"))

            if path == "/api/auth/me":
                self._send_json({"user": user})
            elif path == "/api/overview":
                ov = services.get_overview(conn)
                self._send_json(ov if can_cost else services.redact_overview(ov))
            elif path == "/api/medicines":
                q = qs.get("q", [""])[0]
                meds = services.list_medicines_with_stock(conn, q)
                self._send_json(meds if can_cost else services.redact_medicines(meds))
            elif path == "/api/batches":
                only_avail = qs.get("available", ["false"])[0].lower() == "true"
                batches = services.list_batches(conn, only_available=only_avail)
                self._send_json(batches if can_cost else services.redact_batches(batches))
            elif path == "/api/inventory/reorder":
                self._require_perm(user, "manage_import", "Tài khoản của bạn không có quyền xem Dự trù nhập hàng.")
                sup_raw = qs.get("supplier_id", [""])[0]
                sup_id = int(sup_raw) if sup_raw.strip() else None
                days = int(qs.get("days", ["30"])[0])
                self._send_json(services.get_supplier_reorder_plan(conn, supplier_id=sup_id, days=days))
            elif path == "/api/reorders":
                self._require_perm(user, "manage_import", "Tài khoản của bạn không có quyền xem Phiếu dự trù nhập.")
                self._send_json(services.list_reorder_orders(conn))
            elif m := re.fullmatch(r"/api/reorders/(\d+)", path):
                self._require_perm(user, "manage_import", "Tài khoản của bạn không có quyền xem chi tiết Phiếu dự trù.")
                self._send_json(services.get_reorder_order_detail(conn, int(m.group(1))))
            elif path == "/api/suppliers":
                self._send_json(services.list_suppliers(conn))
            elif path == "/api/medicine-categories":
                self._send_json(services.list_medicine_categories(conn))
            elif path == "/api/staff":
                inc_inactive = qs.get("all", ["0"])[0] == "1"
                if inc_inactive:
                    self._require_perm(user, "manage_settings", "Chỉ Chủ nhà thuốc mới có quyền xem bảng phân quyền nhân viên.")
                    self._send_json(services.list_staff(conn, include_inactive=True))
                else:
                    staff_list = services.list_staff(conn, include_inactive=False)
                    if not perms.get("manage_settings"):
                        staff_list = [{k: v for k, v in s.items() if k != "permissions"} for s in staff_list]
                    self._send_json(staff_list)
            elif path == "/api/imports":
                self._require_perm(user, "manage_import", "Tài khoản của bạn không có quyền xem Lịch sử nhập kho.")
                self._send_json(services.list_import_orders(conn))
            elif path == "/api/imports/sample-vat-xml":
                self._require_perm(user, "manage_import", "Tài khoản của bạn không có quyền truy cập mẫu hóa đơn nhập.")
                sample_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "samples", "mau_hoa_don_vat_tt78.xml")
                with open(sample_path, "r", encoding="utf-8") as f:
                    xml_str = f.read()
                if qs.get("download", ["0"])[0] == "1":
                    self._send_bytes(xml_str.encode("utf-8"), "application/xml; charset=utf-8", filename="mau_hoa_don_vat_tt78.xml")
                else:
                    self._send_json({"xml": xml_str})
            elif path == "/api/imports/lookup-invoice":
                self._require_perm(user, "manage_import", "Tài khoản của bạn không có quyền tra cứu hóa đơn nhập.")
                inv_no = qs.get("invoice_no", [""])[0]
                self._send_json(services.lookup_import_by_invoice(conn, inv_no))
            elif path == "/api/imports/opening-stock/template":
                self._require_perm(user, "manage_import", "Tài khoản của bạn không có quyền tải mẫu tồn đầu kỳ.")
                include_existing = qs.get("existing", ["0"])[0] in ("1", "true")
                xlsx_bytes = services.export_opening_stock_xlsx(conn, include_existing=include_existing)
                fname = "kho-hien-tai-de-chinh-sua.xlsx" if include_existing else "mau-nhap-ton-dau-ky-thomcare.xlsx"
                self._send_bytes(
                    xlsx_bytes,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    filename=fname,
                )
            elif m := re.fullmatch(r"/api/imports/(\d+)", path):
                self._require_perm(user, "manage_import", "Tài khoản của bạn không có quyền xem chi tiết phiếu nhập.")
                self._send_json(services.get_import_order_detail(conn, int(m.group(1))))
            elif path == "/api/stocktakes":
                rows = services.list_stocktake_orders(conn)
                self._send_json(rows if can_cost else services.redact_stocktake_data(rows))
            elif m := re.fullmatch(r"/api/stocktakes/(\d+)", path):
                st = services.get_stocktake_order_detail(conn, int(m.group(1)))
                self._send_json(st if can_cost else services.redact_stocktake_data(st))
            elif path == "/api/sales":
                limit = int(qs.get("limit", ["100"])[0])
                q = qs.get("q", [""])[0]
                cust_raw = qs.get("customer_id", [""])[0]
                customer_id = int(cust_raw) if cust_raw.strip() else None
                start_d = qs.get("start", [None])[0]
                end_d = qs.get("end", [None])[0]
                orders = services.list_sale_orders(
                    conn,
                    limit=limit,
                    search=q,
                    customer_id=customer_id,
                    start_date=start_d,
                    end_date=end_d,
                )
                self._send_json(orders if can_cost else services.redact_sale_orders(orders))
            elif m := re.fullmatch(r"/api/sales/(\d+)", path):
                detail = services.get_sale_order_detail(conn, int(m.group(1)))
                self._send_json(detail if can_cost else services.redact_sale_orders([detail])[0])
            elif path == "/api/reports":
                self._require_perm(user, "view_reports", "Tài khoản của bạn không có quyền xem Báo cáo doanh thu & lợi nhuận.")
                start_d = qs.get("start", [None])[0]
                end_d = qs.get("end", [None])[0]
                self._send_json(services.get_reports(conn, start_d, end_d))
            elif path == "/api/reports/export":
                self._require_perm(user, "view_reports", "Tài khoản của bạn không có quyền xuất file Báo cáo.")
                r_type = qs.get("type", ["sales"])[0]
                start_d = qs.get("start", [None])[0]
                end_d = qs.get("end", [None])[0]
                csv_bytes = services.export_report_csv(conn, r_type, start_d, end_d)
                fname = f"bao-cao-{r_type}-{time.strftime('%Y%m%d')}.csv"
                self._send_bytes(csv_bytes, "text/csv; charset=utf-8", filename=fname)
            elif path == "/api/export/excel":
                scope = qs.get("scope", ["all"])[0].strip().lower()
                if scope not in ("inventory", "all"):
                    scope = "all"
                perms = user.get("permissions") or {}
                if scope == "all" and not (
                    perms.get("view_reports") or perms.get("manage_import") or perms.get("view_finance")
                ):
                    self._send_json(
                        {"error": "Tài khoản của bạn không có quyền xuất toàn bộ dữ liệu Excel."},
                        HTTPStatus.FORBIDDEN,
                    )
                    return
                start_d = qs.get("start", [None])[0]
                end_d = qs.get("end", [None])[0]
                xlsx_bytes = services.export_data_xlsx(
                    conn,
                    scope=scope,
                    permissions=perms,
                    start_date=start_d,
                    end_date=end_d,
                )
                prefix = "ton-kho-thomcare" if scope == "inventory" else "du-lieu-thomcare"
                fname = f"{prefix}-{time.strftime('%Y%m%d')}.xlsx"
                self._send_bytes(
                    xlsx_bytes,
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    filename=fname,
                )
            elif path == "/api/analytics":
                self._require_perm(user, "view_analytics", "Tài khoản của bạn không có quyền xem Phân tích kinh doanh.")
                days = int(qs.get("days", ["30"])[0])
                self._send_json(services.get_analytics(conn, days=days))
            elif path == "/api/customers":
                q = qs.get("q", [""])[0]
                self._send_json(services.list_customers(conn, q))
            elif path == "/api/crm":
                self._send_json(services.get_crm_dashboard(conn))
            elif path == "/api/finance":
                self._require_perm(user, "view_finance", "Tài khoản của bạn không có quyền xem Sổ quỹ Thu - Chi & Công nợ.")
                start_d = qs.get("start", [None])[0]
                end_d = qs.get("end", [None])[0]
                e_type = qs.get("type", [""])[0]
                q = qs.get("q", [""])[0]
                cat = qs.get("category", [""])[0]
                method = qs.get("method", [""])[0]
                staff = qs.get("staff", [""])[0]
                self._send_json(services.get_finance_overview(conn, start_d, end_d, e_type, q, cat, method, staff))
            elif path == "/api/payroll":
                self._require_perm(user, "view_finance", "Tài khoản của bạn không có quyền xem Bảng tính lương nhân viên.")
                month_str = qs.get("month", [None])[0]
                self._send_json(services.get_monthly_payroll(conn, month_str))
            elif path == "/api/payroll/export":
                self._require_perm(user, "view_finance", "Tài khoản của bạn không có quyền xuất CSV Bảng lương.")
                month_str = qs.get("month", [None])[0]
                csv_bytes = services.export_payroll_csv(conn, month_str)
                fname = f"bang-luong-{month_str or time.strftime('%Y-%m')}.csv"
                self._send_bytes(csv_bytes, "text/csv; charset=utf-8", filename=fname)
            elif path == "/api/attendance":
                self._require_perm(user, "view_finance", "Tài khoản của bạn không có quyền xem Bảng chấm công.")
                month_str = qs.get("month", [None])[0]
                self._send_json(services.get_monthly_attendance(conn, month_str))
            elif path == "/api/store-settings":
                self._send_json(services.get_store_settings(conn))
            else:
                self._send_json({"error": "Không tìm thấy API endpoint."}, HTTPStatus.NOT_FOUND)
        except services.AuthError as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.UNAUTHORIZED)
        except PermissionError as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.FORBIDDEN)
        except ValueError as exc:
            self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            self._send_json({"error": f"Lỗi hệ thống: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)
        finally:
            conn.close()

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        db_path = getattr(self.server, "db_path", None)

        with DB_WRITE_LOCK:
            conn = db.get_connection(db_path)
            try:
                body = self._read_json_body()
                if path == "/api/auth/login":
                    res = services.login_staff(
                        conn,
                        staff_id=body.get("staff_id"),
                        username=str(body.get("username") or ""),
                        pin=str(body.get("pin") or ""),
                    )
                    self._send_json(
                        res,
                        HTTPStatus.OK,
                        extra_headers={"Set-Cookie": f"pharmacy_token={res['token']}; Path=/; SameSite=Lax"},
                    )
                    return
                if path == "/api/auth/logout":
                    services.logout_session(conn, self._extract_token())
                    self._send_json(
                        {"ok": True},
                        HTTPStatus.OK,
                        extra_headers={"Set-Cookie": "pharmacy_token=; Path=/; Max-Age=0; SameSite=Lax"},
                    )
                    return

                user = self._require_user(conn)
                perms = user["permissions"]

                if path == "/api/auth/change-pin":
                    self._send_json(
                        services.change_own_pin(
                            conn,
                            user["id"],
                            str(body.get("old_pin") or ""),
                            str(body.get("new_pin") or ""),
                        )
                    )
                elif path == "/api/medicines":
                    self._require_perm(user, "manage_import", "Tài khoản của bạn không có quyền thêm thuốc mới.")
                    self._send_json(services.create_medicine(conn, body), HTTPStatus.CREATED)
                elif path == "/api/medicines/prices":
                    self._require_perm(user, "manage_import", "Tài khoản của bạn không có quyền sửa giá thuốc.")
                    self._send_json(services.update_medicine_prices(conn, body.get("items") or []))
                elif m := re.fullmatch(r"/api/medicines/(\d+)/auto-image", path):
                    res = services.auto_assign_medicine_image(conn, int(m.group(1)))
                    if not perms.get("view_cost_profit") and res.get("medicine"):
                        res["medicine"] = services.redact_medicines([res["medicine"]])[0]
                    self._send_json(res)
                elif path == "/api/suppliers":
                    self._require_perm(user, "manage_import", "Tài khoản của bạn không có quyền thêm nhà cung cấp.")
                    self._send_json(services.create_supplier(conn, body), HTTPStatus.CREATED)
                elif path == "/api/staff":
                    self._require_perm(user, "manage_settings", "Chỉ Chủ nhà thuốc mới có quyền thêm nhân viên & phân quyền.")
                    self._send_json(services.create_staff(conn, body), HTTPStatus.CREATED)
                elif path == "/api/imports":
                    self._require_perm(user, "manage_import", "Tài khoản của bạn không có quyền lập phiếu nhập kho.")
                    self._send_json(services.create_import_order(conn, body), HTTPStatus.CREATED)
                elif path == "/api/imports/parse-vat-xml":
                    self._require_perm(user, "manage_import", "Tài khoản của bạn không có quyền nhập hóa đơn VAT.")
                    res = services.parse_vat_xml(
                        conn,
                        body.get("xml", ""),
                        include_vat=bool(body.get("include_vat", True)),
                        auto_create=bool(body.get("auto_create", False)),
                    )
                    self._send_json(res)
                elif path == "/api/imports/opening-stock/parse":
                    self._require_perm(user, "manage_import", "Tài khoản của bạn không có quyền đọc file Excel tồn đầu kỳ.")
                    self._send_json(services.parse_opening_stock_file(conn, body))
                elif path == "/api/imports/opening-stock/commit":
                    self._require_perm(user, "manage_import", "Tài khoản của bạn không có quyền nhập tồn đầu kỳ.")
                    self._send_json(services.commit_opening_stock(conn, body, staff_name=user["name"]), HTTPStatus.CREATED)
                elif path == "/api/stocktakes":
                    self._send_json(services.create_stocktake_order(conn, body), HTTPStatus.CREATED)
                elif m := re.fullmatch(r"/api/stocktakes/(\d+)/balance", path):
                    self._require_perm(user, "balance_stocktake", "Chỉ Quản lý hoặc Chủ nhà thuốc mới có quyền Cân bằng kiểm kê kho.")
                    self._send_json(services.balance_stocktake_order(conn, int(m.group(1))))
                elif path == "/api/sales":
                    max_disc = float(perms.get("max_discount_pct") or 0)
                    order = services.create_sale_order(conn, body, max_discount_pct=max_disc)
                    self._send_json(order if perms.get("view_cost_profit") else services.redact_sale_orders([order])[0], HTTPStatus.CREATED)
                elif m := re.fullmatch(r"/api/sales/(\d+)/cancel", path):
                    self._require_perm(user, "cancel_order", "Tài khoản của bạn không có quyền Hủy hóa đơn.")
                    self._send_json(services.cancel_sale_order(conn, int(m.group(1))))
                elif path == "/api/customers":
                    self._send_json(services.create_customer(conn, body), HTTPStatus.CREATED)
                elif path == "/api/medicine-categories":
                    self._require_perm(user, "manage_import", "Tài khoản của bạn không có quyền thêm nhóm thuốc.")
                    self._send_json(services.create_medicine_category(conn, body), HTTPStatus.CREATED)
                elif path == "/api/crm/run":
                    self._send_json(services.run_crm_automation(conn))
                elif path == "/api/crm/send-all":
                    sent_count = services.send_all_pending_crm(conn)
                    self._send_json({"sent_count": sent_count})
                elif path == "/api/crm/test":
                    cid = int(body.get("customer_id") or 0)
                    msg = str(body.get("message") or "")
                    mark_sent = bool(body.get("mark_sent"))
                    self._send_json(services.create_test_crm_message(conn, cid, msg, mark_sent), HTTPStatus.CREATED)
                elif path == "/api/reorders":
                    self._require_perm(user, "manage_import", "Tài khoản của bạn không có quyền lưu phiếu dự trù nhập.")
                    self._send_json(services.create_reorder_order(conn, body), HTTPStatus.CREATED)
                elif path == "/api/finance/entries":
                    self._require_perm(user, "view_finance", "Tài khoản của bạn không có quyền lập phiếu Thu - Chi.")
                    self._send_json(services.create_cashbook_entry(conn, body), HTTPStatus.CREATED)
                elif path == "/api/finance/settle-customer":
                    self._require_perm(user, "view_finance", "Tài khoản của bạn không có quyền thu công nợ.")
                    self._send_json(services.settle_customer_debt(conn, body), HTTPStatus.CREATED)
                elif path == "/api/finance/settle-supplier":
                    self._require_perm(user, "view_finance", "Tài khoản của bạn không có quyền trả nợ nhà cung cấp.")
                    self._send_json(services.settle_supplier_debt(conn, body), HTTPStatus.CREATED)
                elif path == "/api/payroll/save":
                    self._require_perm(user, "view_finance", "Tài khoản của bạn không có quyền lưu Bảng lương nhân viên.")
                    self._send_json(services.save_payroll_month(conn, body))
                elif path == "/api/payroll/pay":
                    self._require_perm(user, "view_finance", "Tài khoản của bạn không có quyền chi lương nhân viên.")
                    self._send_json(services.pay_payroll_entries(conn, body, payer_staff_name=user["name"]), HTTPStatus.CREATED)
                elif path == "/api/attendance":
                    self._require_perm(user, "view_finance", "Tài khoản của bạn không có quyền chỉnh Bảng chấm công.")
                    self._send_json(services.mark_attendance(conn, body))
                elif path == "/api/attendance/bulk":
                    self._require_perm(user, "view_finance", "Tài khoản của bạn không có quyền chấm công hàng loạt.")
                    self._send_json(services.bulk_fill_attendance(conn, body))
                elif path == "/api/attendance/overtime":
                    self._require_perm(user, "view_finance", "Tài khoản của bạn không có quyền chấm tăng ca.")
                    self._send_json(services.mark_overtime(conn, body))
                elif path == "/api/attendance/sync-payroll":
                    self._require_perm(user, "view_finance", "Tài khoản của bạn không có quyền đồng bộ chấm công sang bảng lương.")
                    self._send_json(services.sync_attendance_to_payroll(conn, body.get("month")))
                elif path == "/api/attendance/checkin":
                    self._send_json(
                        services.checkin_self_attendance(
                            conn,
                            user["id"],
                            overtime_hours=body.get("overtime_hours"),
                            note=body.get("note") or "",
                        )
                    )
                else:
                    self._send_json({"error": "Không tìm thấy API endpoint."}, HTTPStatus.NOT_FOUND)
            except services.AuthError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.UNAUTHORIZED)
            except PermissionError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.FORBIDDEN)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
            except Exception as exc:
                self._send_json({"error": f"Lỗi hệ thống: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)
            finally:
                conn.close()

    def do_PUT(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        db_path = getattr(self.server, "db_path", None)

        with DB_WRITE_LOCK:
            conn = db.get_connection(db_path)
            try:
                user = self._require_user(conn)
                body = self._read_json_body()
                if m := re.fullmatch(r"/api/medicines/(\d+)/opening-stock", path):
                    self._require_perm(user, "manage_import", "Tài khoản của bạn không có quyền sửa tồn đầu và giá nhập.")
                    self._send_json(services.update_medicine_opening_stock(conn, int(m.group(1)), body, staff_name=user["name"]))
                elif m := re.fullmatch(r"/api/medicines/(\d+)/pos-quick", path):
                    can_cost = bool(user.get("permissions", {}).get("view_cost_profit"))
                    can_import = bool(user.get("permissions", {}).get("manage_import"))
                    has_imp = "import_price" in body or "default_import_price" in body
                    has_sale = "sale_price" in body or "default_sale_price" in body
                    if has_imp and not (can_cost and can_import):
                        raise PermissionError("Tài khoản của bạn không có quyền xem/sửa giá nhập.")
                    if has_sale and not can_import:
                        raise PermissionError("Tài khoản của bạn không có quyền sửa giá bán mặc định.")
                    updated = services.quick_update_medicine_pos(conn, int(m.group(1)), body, allow_cost_edit=can_cost and can_import)
                    self._send_json(updated if can_cost else services.redact_medicines([updated])[0])
                elif m := re.fullmatch(r"/api/sales/(\d+)/dosage", path):
                    can_cost = bool(user.get("permissions", {}).get("view_cost_profit"))
                    updated_order = services.update_sale_order_dosage(
                        conn,
                        int(m.group(1)),
                        body.get("items") or [],
                        save_default=bool(body.get("save_default", True)),
                    )
                    self._send_json(updated_order if can_cost else services.redact_sale_orders([updated_order])[0])
                elif m := re.fullmatch(r"/api/crm/rules/(\d+)", path):
                    self._send_json(services.update_crm_rule(conn, int(m.group(1)), body))
                elif m := re.fullmatch(r"/api/suppliers/(\d+)", path):
                    self._require_perm(user, "manage_import", "Tài khoản của bạn không có quyền sửa thông tin nhà cung cấp.")
                    self._send_json(services.update_supplier(conn, int(m.group(1)), body))
                elif m := re.fullmatch(r"/api/reorders/(\d+)", path):
                    self._require_perm(user, "manage_import", "Tài khoản của bạn không có quyền cập nhật phiếu dự trù.")
                    self._send_json(services.update_reorder_status(conn, int(m.group(1)), body))
                elif m := re.fullmatch(r"/api/staff/(\d+)", path):
                    self._require_perm(user, "manage_settings", "Chỉ Chủ nhà thuốc mới có quyền sửa tài khoản & phân quyền.")
                    self._send_json(services.update_staff_account(conn, int(m.group(1)), body))
                elif path == "/api/store-settings":
                    self._require_perm(user, "manage_settings", "Chỉ Chủ nhà thuốc mới có quyền cập nhật thông tin & Hotline nhà thuốc.")
                    self._send_json(services.update_store_settings(conn, body))
                elif m := re.fullmatch(r"/api/crm/logs/(\d+)", path):
                    status = body.get("status", "sent")
                    reply = body.get("customer_reply", "")
                    self._send_json(services.update_crm_log_status(conn, int(m.group(1)), status, reply))
                else:
                    self._send_json({"error": "Không tìm thấy API endpoint."}, HTTPStatus.NOT_FOUND)
            except services.AuthError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.UNAUTHORIZED)
            except PermissionError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.FORBIDDEN)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
            except Exception as exc:
                self._send_json({"error": f"Lỗi hệ thống: {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)
            finally:
                conn.close()


def _crm_background_loop(db_path: str | None, stop_event: threading.Event) -> None:
    """Periodically run automated CRM triggers in background."""
    while not stop_event.is_set():
        try:
            with DB_WRITE_LOCK:
                conn = db.get_connection(db_path)
                try:
                    services.run_crm_automation(conn)
                finally:
                    conn.close()
        except Exception:
            pass
        stop_event.wait(1800)


def create_server(host: str = "127.0.0.1", port: int = 8000, db_path: str | None = None) -> ThreadingHTTPServer:
    db.init_db(db_path=db_path, seed=True)
    # Run initial CRM scan so pending automated tasks are ready immediately
    with DB_WRITE_LOCK:
        conn = db.get_connection(db_path)
        try:
            services.run_crm_automation(conn)
        finally:
            conn.close()

    server = ThreadingHTTPServer((host, port), PharmacyRequestHandler)
    server.db_path = db_path  # type: ignore[attr-defined]
    return server


def main() -> None:
    parser = argparse.ArgumentParser(description="ThơmCare — Phần mềm Quản lý Nhà thuốc Nguyễn Bàng")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8088")))
    args = parser.parse_args()

    server = create_server(host=args.host, port=args.port)
    stop_event = threading.Event()
    worker = threading.Thread(target=_crm_background_loop, args=(None, stop_event), daemon=True)
    worker.start()

    print(f"============================================================")
    print(f"  THOMCARE - QUAN LY NHA THUOC NGUYEN BANG (CHU: TRAN THOM)")
    print(f"  Dang chay tai: http://{args.host}:{args.port}")
    print(f"  Nhan Ctrl+C de dung chuong trinh.")
    print(f"============================================================")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        server.server_close()


if __name__ == "__main__":
    main()
