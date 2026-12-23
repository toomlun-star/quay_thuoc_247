"""Core business logic for Pharmacy Management System (5 modules)."""

from __future__ import annotations

import base64
import calendar
import csv
import html
import io
import json
import re
import secrets
import sqlite3
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta
from typing import Any

import db as _db
import dosage_guides as _dosage
import excel_io as _excel


class AuthError(Exception):
    """Raised when authentication fails or session token is missing/invalid."""


def _now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _today() -> date:
    return datetime.now().date()


def _compute_tier(total_spent: float) -> str:
    if total_spent >= 2_000_000:
        return "VIP"
    if total_spent >= 1_000_000:
        return "Vàng"
    if total_spent >= 400_000:
        return "Bạc"
    return "Thành viên"


def _insert_cashbook_entry(
    conn: sqlite3.Connection,
    *,
    entry_type: str,
    category: str,
    amount: float,
    payment_method: str = "Tiền mặt",
    entry_date: str | None = None,
    staff_name: str = "Trần Thơm",
    target_type: str | None = None,
    target_id: int | None = None,
    target_name: str | None = None,
    sale_order_id: int | None = None,
    import_order_id: int | None = None,
    note: str = "",
) -> int:
    d_str = (entry_date or _today().strftime("%Y-%m-%d")).strip()[:10]
    prefix = "PT" if entry_type == "receipt" else "PC"
    seq = int(conn.execute("SELECT COALESCE(MAX(id), 0) FROM cashbook_entries").fetchone()[0]) + 1
    code = f"{prefix}-{d_str.replace('-', '')}-{seq:03d}"
    cur = conn.execute(
        """INSERT INTO cashbook_entries (
            code, entry_type, category, target_type, target_id, target_name,
            sale_order_id, import_order_id, amount, payment_method, entry_date, staff_name, note, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            code,
            entry_type,
            category.strip(),
            target_type,
            target_id,
            target_name,
            sale_order_id,
            import_order_id,
            round(float(amount), 2),
            (payment_method or "Tiền mặt").strip(),
            d_str,
            (staff_name or "Trần Thơm").strip(),
            (note or "").strip(),
            _now_str(),
        ),
    )
    return cur.lastrowid


# ==============================================================================
# 1. NHẬP HÀNG & KHO THUỐC (INVENTORY & IMPORT)
# ==============================================================================

def list_suppliers(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM suppliers ORDER BY id DESC").fetchall()
    return [dict(r) for r in rows]


def create_supplier(conn: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
    name = (data.get("name") or "").strip()
    if not name:
        raise ValueError("Tên nhà cung cấp không được để trống.")
    cur = conn.execute(
        "INSERT INTO suppliers (name, phone, rep_name, rep_phone, address, tax_code, note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            name,
            (data.get("phone") or "").strip(),
            (data.get("rep_name") or "").strip(),
            (data.get("rep_phone") or "").strip(),
            (data.get("address") or "").strip(),
            (data.get("tax_code") or "").strip(),
            (data.get("note") or "").strip(),
            _now_str(),
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM suppliers WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


def update_supplier(conn: sqlite3.Connection, supplier_id: int, data: dict[str, Any]) -> dict[str, Any]:
    existing = conn.execute("SELECT * FROM suppliers WHERE id = ?", (supplier_id,)).fetchone()
    if not existing:
        raise ValueError("Không tìm thấy nhà cung cấp.")
    name = (data.get("name") if data.get("name") is not None else existing["name"]).strip()
    if not name:
        raise ValueError("Tên nhà cung cấp không được để trống.")
    phone = (data.get("phone") if data.get("phone") is not None else (existing["phone"] or "")).strip()
    rep_name = (data.get("rep_name") if data.get("rep_name") is not None else (existing["rep_name"] or "")).strip()
    rep_phone = (data.get("rep_phone") if data.get("rep_phone") is not None else (existing["rep_phone"] or "")).strip()
    address = (data.get("address") if data.get("address") is not None else (existing["address"] or "")).strip()
    tax_code = (data.get("tax_code") if data.get("tax_code") is not None else (existing["tax_code"] or "")).strip()
    note = (data.get("note") if data.get("note") is not None else (existing["note"] or "")).strip()
    conn.execute(
        """UPDATE suppliers
           SET name = ?, phone = ?, rep_name = ?, rep_phone = ?, address = ?, tax_code = ?, note = ?
           WHERE id = ?""",
        (name, phone, rep_name, rep_phone, address, tax_code, note, supplier_id),
    )
    conn.commit()
    return dict(conn.execute("SELECT * FROM suppliers WHERE id = ?", (supplier_id,)).fetchone())


def _serialize_staff(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    d = dict(row)
    rg = (d.get("role_group") or "staff").strip().lower()
    if rg not in _db.ROLE_PERMISSION_PRESETS:
        rg = "staff"
    perms = _db.resolve_staff_permissions(rg, d.get("permissions_json"))
    d.pop("pin_hash", None)
    d.pop("permissions_json", None)
    d["role_group"] = rg
    d["role_group_label"] = _db.ROLE_GROUP_LABELS.get(rg, "Nhân viên bán hàng")
    d["permissions"] = perms
    return d


def list_auth_accounts(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT id, name, username, role, role_group FROM staff WHERE is_active = 1 ORDER BY CASE role_group WHEN 'owner' THEN 0 WHEN 'manager' THEN 1 ELSE 2 END, id ASC"
    ).fetchall()
    result = []
    for r in rows:
        d = dict(r)
        rg = (d.get("role_group") or "staff").lower()
        d["role_group_label"] = _db.ROLE_GROUP_LABELS.get(rg, "Nhân viên bán hàng")
        result.append(d)
    return result


def login_staff(conn: sqlite3.Connection, *, staff_id: int | None = None, username: str = "", pin: str = "") -> dict[str, Any]:
    pin_clean = str(pin or "").strip()
    if not pin_clean:
        raise AuthError("Vui lòng nhập mã PIN để đăng nhập.")
    row = None
    if staff_id:
        row = conn.execute("SELECT * FROM staff WHERE id = ? AND is_active = 1", (int(staff_id),)).fetchone()
    elif (username or "").strip():
        u = username.strip().lower()
        row = conn.execute(
            "SELECT * FROM staff WHERE is_active = 1 AND (LOWER(COALESCE(username, '')) = ? OR LOWER(name) = ?)",
            (u, u),
        ).fetchone()
    if not row:
        raise AuthError("Không tìm thấy tài khoản nhân viên đang hoạt động.")
    if _db.hash_pin(pin_clean) != (row["pin_hash"] or ""):
        raise AuthError("Mã PIN không đúng, vui lòng kiểm tra lại.")

    token = secrets.token_urlsafe(32)
    conn.execute(
        "INSERT INTO staff_sessions (token, staff_id, created_at) VALUES (?, ?, ?)",
        (token, row["id"], _now_str()),
    )
    conn.commit()
    return {"token": token, "user": _serialize_staff(row)}


def get_session_user(conn: sqlite3.Connection, token: str) -> dict[str, Any] | None:
    t = (token or "").strip()
    if not t:
        return None
    row = conn.execute(
        """
        SELECT s.*
        FROM staff_sessions ss
        JOIN staff s ON s.id = ss.staff_id
        WHERE ss.token = ? AND s.is_active = 1
        """,
        (t,),
    ).fetchone()
    if not row:
        return None
    return _serialize_staff(row)


def logout_session(conn: sqlite3.Connection, token: str) -> None:
    t = (token or "").strip()
    if t:
        conn.execute("DELETE FROM staff_sessions WHERE token = ?", (t,))
        conn.commit()


MIN_PIN_LENGTH = 4


def _validate_pin(pin_value: Any) -> str:
    pin_clean = str(pin_value or "").strip()
    if not re.fullmatch(rf"\d{{{MIN_PIN_LENGTH},}}", pin_clean):
        raise ValueError(f"Mã PIN phải gồm ít nhất {MIN_PIN_LENGTH} chữ số (0-9).")
    return pin_clean


def change_own_pin(conn: sqlite3.Connection, staff_id: int, old_pin: str, new_pin: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM staff WHERE id = ? AND is_active = 1", (staff_id,)).fetchone()
    if not row:
        raise ValueError("Không tìm thấy tài khoản nhân viên.")
    if _db.hash_pin(old_pin) != (row["pin_hash"] or ""):
        raise AuthError("Mã PIN hiện tại không đúng.")
    new_clean = _validate_pin(new_pin)
    conn.execute("UPDATE staff SET pin_hash = ? WHERE id = ?", (_db.hash_pin(new_clean), staff_id))
    conn.commit()
    return {"ok": True}


def list_staff(conn: sqlite3.Connection, include_inactive: bool = False) -> list[dict[str, Any]]:
    where = "" if include_inactive else "WHERE is_active = 1"
    rows = conn.execute(f"SELECT * FROM staff {where} ORDER BY CASE role_group WHEN 'owner' THEN 0 WHEN 'manager' THEN 1 ELSE 2 END, id ASC").fetchall()
    return [_serialize_staff(r) for r in rows]


def create_staff(conn: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
    name = (data.get("name") or "").strip()
    if not name:
        raise ValueError("Tên nhân viên không được để trống.")
    existing = conn.execute("SELECT id FROM staff WHERE LOWER(name) = LOWER(?)", (name,)).fetchone()
    if existing:
        raise ValueError(f"Nhân viên '{name}' đã tồn tại.")

    rg = (data.get("role_group") or "staff").strip().lower()
    if rg not in _db.ROLE_PERMISSION_PRESETS:
        rg = "staff"
    pin_raw = _validate_pin(data.get("pin"))

    raw_user = (data.get("username") or "").strip().lower()
    if not raw_user:
        base_u = _db.slugify_username(name, 99)
        cand = base_u
        suffix = 2
        while conn.execute("SELECT 1 FROM staff WHERE LOWER(COALESCE(username, '')) = ?", (cand,)).fetchone():
            cand = f"{base_u}{suffix}"
            suffix += 1
        raw_user = cand
    elif conn.execute("SELECT 1 FROM staff WHERE LOWER(COALESCE(username, '')) = ?", (raw_user,)).fetchone():
        raise ValueError(f"Tên đăng nhập '{raw_user}' đã tồn tại.")

    perms = _db.resolve_staff_permissions(rg, data.get("permissions"))
    commission_pct = max(0.0, float(data.get("commission_pct") or 0))
    base_salary = max(0.0, float(data.get("base_salary") if data.get("base_salary") is not None else 7_000_000.0))
    resp_allow = max(0.0, float(data.get("responsibility_allowance") if data.get("responsibility_allowance") is not None else 500_000.0))
    role_label = (data.get("role") or _db.ROLE_GROUP_LABELS[rg]).strip()
    cur = conn.execute(
        """INSERT INTO staff (
            name, username, pin_hash, role, role_group, permissions_json, phone, commission_pct, base_salary, responsibility_allowance, is_active, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?)""",
        (
            name,
            raw_user,
            _db.hash_pin(pin_raw),
            role_label,
            rg,
            json.dumps(perms),
            (data.get("phone") or "").strip(),
            commission_pct,
            base_salary,
            resp_allow,
            _now_str(),
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM staff WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _serialize_staff(row)


def update_staff_account(conn: sqlite3.Connection, staff_id: int, data: dict[str, Any]) -> dict[str, Any]:
    existing = conn.execute("SELECT * FROM staff WHERE id = ?", (staff_id,)).fetchone()
    if not existing:
        raise ValueError("Không tìm thấy nhân viên.")

    new_rg = (data.get("role_group") if data.get("role_group") is not None else (existing["role_group"] or "staff")).strip().lower()
    if new_rg not in _db.ROLE_PERMISSION_PRESETS:
        new_rg = "staff"
    new_active = 1 if (data.get("is_active") if data.get("is_active") is not None else existing["is_active"]) else 0

    if (existing["role_group"] == "owner" and existing["is_active"] == 1) and (new_rg != "owner" or new_active == 0):
        other_owners = conn.execute(
            "SELECT COUNT(*) FROM staff WHERE id != ? AND is_active = 1 AND role_group = 'owner'",
            (staff_id,),
        ).fetchone()[0]
        if other_owners == 0:
            raise ValueError("Phải giữ lại ít nhất 1 tài khoản Chủ nhà thuốc đang hoạt động.")

    name = (data.get("name") if data.get("name") is not None else existing["name"]).strip()
    if not name:
        raise ValueError("Tên nhân viên không được để trống.")
    if conn.execute("SELECT 1 FROM staff WHERE id != ? AND LOWER(name) = LOWER(?)", (staff_id, name)).fetchone():
        raise ValueError(f"Tên nhân viên '{name}' đã tồn tại.")

    username = (data.get("username") if data.get("username") is not None else (existing["username"] or "")).strip().lower()
    if username and conn.execute("SELECT 1 FROM staff WHERE id != ? AND LOWER(COALESCE(username, '')) = ?", (staff_id, username)).fetchone():
        raise ValueError(f"Tên đăng nhập '{username}' đã tồn tại.")

    role_label = (data.get("role") if data.get("role") is not None else existing["role"]).strip() or _db.ROLE_GROUP_LABELS[new_rg]
    phone = (data.get("phone") if data.get("phone") is not None else (existing["phone"] or "")).strip()
    commission_pct = max(0.0, float(data["commission_pct"]) if data.get("commission_pct") is not None else float(existing["commission_pct"] or 0))
    base_salary = max(
        0.0,
        float(data["base_salary"])
        if data.get("base_salary") is not None
        else float(existing["base_salary"] if existing["base_salary"] is not None else 7_000_000.0),
    )
    resp_allow = max(
        0.0,
        float(data["responsibility_allowance"])
        if data.get("responsibility_allowance") is not None
        else float(existing["responsibility_allowance"] if existing["responsibility_allowance"] is not None else 500_000.0),
    )

    raw_perms = data.get("permissions")
    if raw_perms is None:
        if data.get("role_group") is not None and data.get("role_group") != existing["role_group"]:
            raw_perms = _db.ROLE_PERMISSION_PRESETS[new_rg]
        else:
            raw_perms = existing["permissions_json"]
    perms = _db.resolve_staff_permissions(new_rg, raw_perms)

    pin_hash = existing["pin_hash"]
    new_pin = str(data.get("new_pin") or data.get("pin") or "").strip()
    if new_pin:
        pin_hash = _db.hash_pin(_validate_pin(new_pin))

    conn.execute(
        """UPDATE staff
           SET name = ?, username = ?, pin_hash = ?, role = ?, role_group = ?, permissions_json = ?,
               phone = ?, commission_pct = ?, base_salary = ?, responsibility_allowance = ?, is_active = ?
           WHERE id = ?""",
        (name, username or existing["username"], pin_hash, role_label, new_rg, json.dumps(perms), phone, commission_pct, base_salary, resp_allow, new_active, staff_id),
    )
    if new_active == 0:
        conn.execute("DELETE FROM staff_sessions WHERE staff_id = ?", (staff_id,))
    conn.commit()
    return _serialize_staff(conn.execute("SELECT * FROM staff WHERE id = ?", (staff_id,)).fetchone())


def redact_overview(data: dict[str, Any]) -> dict[str, Any]:
    d = dict(data)
    if isinstance(d.get("today"), dict):
        d["today"] = {**d["today"], "profit": None}
    if isinstance(d.get("month_growth"), dict):
        mg = dict(d["month_growth"])
        mg["profit"] = None
        mg["daily"] = [{**p, "profit": None, "cum_profit": None} for p in mg.get("daily", [])]
        d["month_growth"] = mg
    if isinstance(d.get("year_growth"), dict):
        yg = dict(d["year_growth"])
        yg["profit"] = None
        yg["monthly"] = [{**m, "profit": None} for m in yg.get("monthly", [])]
        d["year_growth"] = yg
    if isinstance(d.get("recent_orders"), list):
        d["recent_orders"] = redact_sale_orders(d["recent_orders"])
    return d


def redact_medicines(meds: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{**m, "default_import_price": None} for m in meds]


def redact_batches(batches: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [{**b, "import_price": None} for b in batches]


def redact_sale_orders(orders: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for o in orders:
        c = {**o, "total_cost": None, "profit": None}
        if isinstance(c.get("items"), list):
            c["items"] = [{**it, "cost_price": None} for it in c["items"]]
        out.append(c)
    return out


def redact_stocktake_data(obj: Any) -> Any:
    if isinstance(obj, list):
        return [{**s, "total_diff_value": None} for s in obj]
    if isinstance(obj, dict):
        c = {**obj, "total_diff_value": None}
        if isinstance(c.get("items"), list):
            c["items"] = [{**it, "import_price": None, "diff_value": None} for it in c["items"]]
        return c
    return obj


def create_medicine(conn: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
    name = (data.get("name") or "").strip()
    if not name:
        raise ValueError("Tên thuốc không được để trống.")
    sku = (data.get("sku") or "").strip().upper()
    if not sku:
        count = conn.execute("SELECT COUNT(*) FROM medicines").fetchone()[0] + 1
        sku = f"THU{count:03d}"

    existing = conn.execute("SELECT id FROM medicines WHERE sku = ?", (sku,)).fetchone()
    if existing:
        raise ValueError(f"Mã thuốc '{sku}' đã tồn tại.")

    unit = (data.get("unit") or "Hộp").strip()
    import_unit = (data.get("import_unit") or unit).strip()
    conversion_factor = max(1, int(data.get("conversion_factor") or 1))
    barcode = (data.get("barcode") or "").strip()
    raw_type = (data.get("product_type") or "").strip().lower()
    if raw_type not in VALID_PRODUCT_TYPES:
        if data.get("is_rx"):
            raw_type = "rx"
        elif "product_type" in data or "is_rx" in data:
            raw_type = "otc"
        else:
            raw_type = classify_product_by_name(name, data.get("category") or "")[0]
    is_rx_flag = 1 if raw_type == "rx" else 0

    image_url = str(data.get("image_url") or "").strip()
    if len(image_url) > 350000:
        raise ValueError("Ảnh quá lớn (vui lòng chọn ảnh nhẹ hơn).")
    if image_url and not (image_url.startswith("data:image/") or image_url.startswith("http://") or image_url.startswith("https://") or image_url.startswith("/")):
        raise ValueError("Đường dẫn ảnh không hợp lệ.")

    cat_val = (data.get("category") or "Thuốc khác").strip()
    dosage_guide = (data.get("dosage_guide") or "").strip()
    if not dosage_guide:
        dosage_guide = _dosage.infer_dosage_guide(name, cat_val, raw_type, unit)

    cur = conn.execute(
        """INSERT INTO medicines (
            sku, barcode, name, active_ingredient, category, unit, import_unit, conversion_factor, is_rx, product_type, is_chronic,
            default_days_supply, min_stock, default_import_price, default_sale_price, dosage_guide, image_url, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            sku,
            barcode or None,
            name,
            (data.get("active_ingredient") or "").strip(),
            cat_val,
            unit,
            import_unit,
            conversion_factor,
            is_rx_flag,
            raw_type,
            1 if data.get("is_chronic") else 0,
            int(data.get("default_days_supply") or 5),
            int(data.get("min_stock") or 10),
            float(data.get("default_import_price") or 0),
            float(data.get("default_sale_price") or 0),
            dosage_guide,
            image_url,
            _now_str(),
        ),
    )
    med_id = cur.lastrowid
    if not barcode:
        import db as _db
        conn.execute("UPDATE medicines SET barcode = ? WHERE id = ?", (_db.generate_ean13(med_id), med_id))
    if cat_val:
        conn.execute("INSERT OR IGNORE INTO medicine_categories (name, created_at) VALUES (?, ?)", (cat_val, _now_str()))
    conn.commit()
    row = conn.execute("SELECT * FROM medicines WHERE id = ?", (med_id,)).fetchone()
    return dict(row)


def populate_missing_dosage_guides(conn: sqlite3.Connection) -> dict[str, int]:
    """Populate blank medicines.dosage_guide entries using Vietnamese leaflet rules without overwriting custom values."""
    rows = conn.execute(
        "SELECT id, name, category, product_type, unit, dosage_guide FROM medicines"
    ).fetchall()
    updated = 0
    try:
        conn.execute("BEGIN")
        for r in rows:
            if (r["dosage_guide"] or "").strip():
                continue
            guide = _dosage.infer_dosage_guide(
                r["name"] or "",
                r["category"] or "",
                r["product_type"] or "otc",
                r["unit"] or "",
            )
            conn.execute("UPDATE medicines SET dosage_guide = ? WHERE id = ?", (guide, r["id"]))
            updated += 1
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"total": len(rows), "updated": updated}


def list_medicine_categories(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM medicine_categories ORDER BY id ASC").fetchall()
    existing = {r["name"].strip().lower() for r in rows}
    result = [dict(r) for r in rows]
    for mr in conn.execute("SELECT DISTINCT TRIM(category) AS cat FROM medicines WHERE TRIM(COALESCE(category, '')) != '' ORDER BY cat ASC").fetchall():
        if mr["cat"].lower() not in existing:
            existing.add(mr["cat"].lower())
            result.append({"id": None, "name": mr["cat"], "created_at": ""})
    return result


def create_medicine_category(conn: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
    name = (data.get("name") or "").strip()
    if not name:
        raise ValueError("Tên nhóm thuốc không được để trống.")
    existing = conn.execute(
        "SELECT * FROM medicine_categories WHERE LOWER(TRIM(name)) = LOWER(?)",
        (name,),
    ).fetchone()
    if existing:
        return dict(existing)
    cur = conn.execute(
        "INSERT INTO medicine_categories (name, created_at) VALUES (?, ?)",
        (name, _now_str()),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM medicine_categories WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


def update_medicine_prices(conn: sqlite3.Connection, items: list[dict[str, Any]]) -> dict[str, Any]:
    """Update default retail sale prices for one or more medicines (and optionally specific batches)."""
    if not items:
        raise ValueError("Danh sách cập nhật giá bán đang trống.")
    updated = 0
    try:
        conn.execute("BEGIN")
        for it in items:
            med_id = int(it["medicine_id"])
            sale_price = float(it["sale_price"])
            if sale_price < 0:
                raise ValueError("Giá bán không được âm.")
            cur = conn.execute(
                "UPDATE medicines SET default_sale_price = ? WHERE id = ?",
                (sale_price, med_id),
            )
            if it.get("batch_id"):
                conn.execute(
                    "UPDATE batches SET sale_price = ? WHERE id = ?",
                    (sale_price, int(it["batch_id"])),
                )
            updated += cur.rowcount
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return {"updated": updated}


def list_medicines_with_stock(conn: sqlite3.Connection, search: str = "") -> list[dict[str, Any]]:
    today_str = _today().strftime("%Y-%m-%d")
    q = f"%{search.strip().lower()}%"
    sql = """
        SELECT
            m.*,
            COALESCE(SUM(CASE WHEN b.expiry_date >= ? THEN b.quantity_remaining ELSE 0 END), 0) AS valid_stock,
            COALESCE(SUM(b.quantity_remaining), 0) AS total_stock,
            MIN(CASE WHEN b.quantity_remaining > 0 AND b.expiry_date >= ? THEN b.expiry_date END) AS nearest_expiry,
            (SELECT ii.import_unit FROM import_items ii WHERE ii.medicine_id = m.id AND ii.conversion_factor > 1 ORDER BY ii.id DESC LIMIT 1) AS last_import_unit,
            COALESCE((SELECT ii.conversion_factor FROM import_items ii WHERE ii.medicine_id = m.id AND ii.conversion_factor > 1 ORDER BY ii.id DESC LIMIT 1), 1) AS last_conversion_factor
        FROM medicines m
        LEFT JOIN batches b ON b.medicine_id = m.id
        WHERE (? = '%%' OR LOWER(m.name) LIKE ? OR LOWER(m.sku) LIKE ? OR LOWER(COALESCE(m.barcode, '')) LIKE ? OR LOWER(COALESCE(m.active_ingredient, '')) LIKE ? OR LOWER(m.category) LIKE ?)
        GROUP BY m.id
        ORDER BY m.name ASC
    """
    rows = conn.execute(sql, (today_str, today_str, q, q, q, q, q, q)).fetchall()
    result: list[dict[str, Any]] = []
    today_d = _today()
    for r in rows:
        item = dict(r)
        v_stock = item["valid_stock"]
        if v_stock <= 0:
            item["stock_status"] = "out"
        elif v_stock <= item["min_stock"]:
            item["stock_status"] = "low"
        else:
            item["stock_status"] = "ok"

        if item["nearest_expiry"]:
            exp_d = datetime.strptime(item["nearest_expiry"], "%Y-%m-%d").date()
            item["days_to_expiry"] = (exp_d - today_d).days
        else:
            item["days_to_expiry"] = None
        result.append(item)
    return result


def list_batches(conn: sqlite3.Connection, only_available: bool = False) -> list[dict[str, Any]]:
    where = "WHERE b.quantity_remaining > 0" if only_available else ""
    rows = conn.execute(
        f"""
        SELECT b.*, m.sku, m.barcode, m.name AS medicine_name, m.unit, m.category, m.is_rx
        FROM batches b
        JOIN medicines m ON m.id = b.medicine_id
        {where}
        ORDER BY b.expiry_date ASC, b.id ASC
        """
    ).fetchall()
    today_d = _today()
    out: list[dict[str, Any]] = []
    for r in rows:
        d = dict(r)
        exp_d = datetime.strptime(d["expiry_date"], "%Y-%m-%d").date()
        days_left = (exp_d - today_d).days
        d["days_left"] = days_left
        if days_left < 0:
            d["expiry_status"] = "expired"
        elif days_left <= 30:
            d["expiry_status"] = "critical"
        elif days_left <= 90:
            d["expiry_status"] = "warning"
        else:
            d["expiry_status"] = "ok"
        out.append(d)
    return out


def create_import_order(conn: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
    items = data.get("items") or []
    if not items:
        raise ValueError("Phiếu nhập phải có ít nhất 1 mặt hàng.")

    supplier_id = data.get("supplier_id")
    import_date = (data.get("import_date") or _today().strftime("%Y-%m-%d")).strip()
    invoice_no = (data.get("invoice_no") or "").strip()
    staff_name = (data.get("staff_name") or "Trần Thơm").strip()
    note = (data.get("note") or "").strip()
    discount_type = (data.get("discount_type") or "amount").strip()
    if discount_type not in ("amount", "percent"):
        discount_type = "amount"
    discount_value = max(0.0, float(data.get("discount_value") or 0))
    now_str = _now_str()

    count = conn.execute("SELECT COUNT(*) FROM import_orders").fetchone()[0] + 1
    code = f"PN-{datetime.now().strftime('%Y%m%d')}-{count:03d}"

    try:
        conn.execute("BEGIN")
        cur = conn.execute(
            """INSERT INTO import_orders (
                code, supplier_id, invoice_no, import_date, subtotal_amount,
                discount_type, discount_value, discount_amount, total_amount, staff_name, note, created_at
            ) VALUES (?, ?, ?, ?, 0, ?, ?, 0, 0, ?, ?, ?)""",
            (code, supplier_id, invoice_no, import_date, discount_type, discount_value, staff_name, note, now_str),
        )
        import_order_id = cur.lastrowid
        subtotal_amount = 0.0
        prepared_lines: list[dict[str, Any]] = []

        for idx, it in enumerate(items, start=1):
            raw_med_id = it.get("medicine_id")
            med_id = int(raw_med_id) if raw_med_id not in (None, "", 0, "0") else 0
            med_name_input = (it.get("medicine_name") or it.get("name") or "").strip()
            med = None
            if med_id > 0:
                med = conn.execute("SELECT * FROM medicines WHERE id = ?", (med_id,)).fetchone()
                if not med:
                    raise ValueError(f"Dòng {idx}: Không tìm thấy thuốc ID {med_id}.")
            elif med_name_input:
                med = conn.execute(
                    "SELECT * FROM medicines WHERE LOWER(TRIM(name)) = LOWER(?) OR LOWER(TRIM(sku)) = LOWER(?)",
                    (med_name_input, med_name_input),
                ).fetchone()

            batch_no = (it.get("batch_no") or "").strip()
            expiry_date = (it.get("expiry_date") or "").strip()
            conversion_factor = int(it.get("conversion_factor") or 1)
            import_qty = int(it.get("import_qty") if it.get("import_qty") is not None else it.get("quantity") or 0)
            import_unit_price = float(
                it.get("import_unit_price") if it.get("import_unit_price") is not None else it.get("import_price") or 0
            )
            discount_pct = float(it.get("discount_pct") or 0)
            vat_pct = float(it.get("vat_pct") or 0)
            sale_price = float(it.get("sale_price") or 0)

            if not med:
                if not med_name_input:
                    raise ValueError(f"Dòng {idx}: Vui lòng chọn hoặc nhập tên thuốc/hàng hóa.")
                # Auto-create new medicine inside current transaction
                next_seq = conn.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM medicines").fetchone()[0]
                sku = f"THU{next_seq:03d}"
                while conn.execute("SELECT 1 FROM medicines WHERE sku = ?", (sku,)).fetchone():
                    next_seq += 1
                    sku = f"THU{next_seq:03d}"
                new_imp_unit = (it.get("import_unit") or "Hộp").strip() or "Hộp"
                new_base_unit = (it.get("base_unit") or new_imp_unit).strip() or "Hộp"
                new_conv = max(1, conversion_factor)
                base_imp_est = round(import_unit_price / new_conv, 2) if new_conv > 0 else 0.0
                m_cur = conn.execute(
                    """INSERT INTO medicines (
                        sku, barcode, name, active_ingredient, category, unit, import_unit, conversion_factor,
                        is_rx, product_type, is_chronic, default_days_supply, min_stock, default_import_price, default_sale_price,
                        dosage_guide, created_at
                    ) VALUES (?, NULL, ?, '', 'Thuốc khác', ?, ?, ?, 0, 'otc', 0, 5, 10, ?, ?, '', ?)""",
                    (sku, med_name_input, new_base_unit, new_imp_unit, new_conv, base_imp_est, sale_price, now_str),
                )
                med_id = m_cur.lastrowid
                import db as _db
                conn.execute("UPDATE medicines SET barcode = ? WHERE id = ?", (_db.generate_ean13(med_id), med_id))
                med = conn.execute("SELECT * FROM medicines WHERE id = ?", (med_id,)).fetchone()
            else:
                med_id = int(med["id"])

            import_unit = (it.get("import_unit") or med["unit"]).strip()

            if not batch_no:
                raise ValueError(f"Dòng {idx}: Số lô không được để trống.")
            try:
                datetime.strptime(expiry_date, "%Y-%m-%d")
            except ValueError:
                raise ValueError(f"Dòng {idx}: Hạn sử dụng phải theo định dạng YYYY-MM-DD.")
            if conversion_factor <= 0:
                raise ValueError(f"Dòng {idx}: Hệ số quy đổi phải lớn hơn 0.")
            if import_qty <= 0:
                raise ValueError(f"Dòng {idx}: Số lượng nhập phải lớn hơn 0.")
            if import_unit_price < 0 or sale_price < 0:
                raise ValueError(f"Dòng {idx}: Giá nhập/giá bán không hợp lệ.")
            if not (0 <= discount_pct <= 100):
                raise ValueError(f"Dòng {idx}: Chiết khấu sản phẩm phải từ 0% đến 100%.")
            if not (0 <= vat_pct <= 100):
                raise ValueError(f"Dòng {idx}: Thuế suất VAT phải từ 0% đến 100%.")

            base_qty = import_qty * conversion_factor
            gross = import_qty * import_unit_price
            line_disc_amt = round(gross * (discount_pct / 100.0), 2)
            after_disc = gross - line_disc_amt
            line_vat_amt = round(after_disc * (vat_pct / 100.0), 2)
            line_sub = round(after_disc + line_vat_amt, 0)
            subtotal_amount += line_sub

            prepared_lines.append({
                "med_id": med_id,
                "batch_no": batch_no,
                "expiry_date": expiry_date,
                "import_unit": import_unit,
                "conversion_factor": conversion_factor,
                "import_qty": import_qty,
                "import_unit_price": import_unit_price,
                "discount_pct": discount_pct,
                "discount_amount": line_disc_amt,
                "vat_pct": vat_pct,
                "vat_amount": line_vat_amt,
                "base_qty": base_qty,
                "sale_price": sale_price,
                "line_sub": line_sub,
            })

        if discount_type == "percent":
            if not (0 <= discount_value <= 100):
                raise ValueError("Chiết khấu % tổng đơn phải từ 0% đến 100%.")
            order_discount_amount = round(subtotal_amount * (discount_value / 100.0), 2)
        else:
            order_discount_amount = min(subtotal_amount, discount_value)

        total_amount = max(0.0, round(subtotal_amount - order_discount_amount, 2))
        ratio = (total_amount / subtotal_amount) if subtotal_amount > 0 else 1.0

        for ln in prepared_lines:
            effective_line_total = ln["line_sub"] * ratio
            base_import_price = round(effective_line_total / ln["base_qty"], 2)

            b_cur = conn.execute(
                """INSERT INTO batches (
                    medicine_id, batch_no, expiry_date, quantity_initial, quantity_remaining,
                    import_price, sale_price, import_order_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    ln["med_id"],
                    ln["batch_no"],
                    ln["expiry_date"],
                    ln["base_qty"],
                    ln["base_qty"],
                    base_import_price,
                    ln["sale_price"],
                    import_order_id,
                    now_str,
                ),
            )
            batch_id = b_cur.lastrowid

            conn.execute(
                """INSERT INTO import_items (
                    import_order_id, medicine_id, batch_id, batch_no, expiry_date,
                    import_unit, conversion_factor, import_qty, import_unit_price,
                    discount_pct, discount_amount, vat_pct, vat_amount,
                    quantity, import_price, sale_price, subtotal
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    import_order_id,
                    ln["med_id"],
                    batch_id,
                    ln["batch_no"],
                    ln["expiry_date"],
                    ln["import_unit"],
                    ln["conversion_factor"],
                    ln["import_qty"],
                    ln["import_unit_price"],
                    ln["discount_pct"],
                    ln["discount_amount"],
                    ln["vat_pct"],
                    ln["vat_amount"],
                    ln["base_qty"],
                    base_import_price,
                    ln["sale_price"],
                    ln["line_sub"],
                ),
            )
            conn.execute(
                """UPDATE medicines
                   SET default_import_price = ?, default_sale_price = ?, import_unit = ?, conversion_factor = ?
                   WHERE id = ?""",
                (
                    base_import_price,
                    ln["sale_price"] if ln["sale_price"] > 0 else round(base_import_price * 1.25),
                    ln["import_unit"],
                    ln["conversion_factor"],
                    ln["med_id"],
                ),
            )

        raw_paid = data.get("paid_amount")
        paid_amount = total_amount if raw_paid is None else min(total_amount, max(0.0, float(raw_paid)))
        debt_amount = round(max(0.0, total_amount - paid_amount), 2)

        conn.execute(
            """UPDATE import_orders
               SET subtotal_amount = ?, discount_amount = ?, total_amount = ?, paid_amount = ?, debt_amount = ?, reorder_order_id = ?
               WHERE id = ?""",
            (subtotal_amount, order_discount_amount, total_amount, paid_amount, debt_amount, int(data["reorder_order_id"]) if data.get("reorder_order_id") else None, import_order_id),
        )
        if paid_amount > 0:
            sup_name = "Nhà cung cấp"
            if supplier_id:
                srow = conn.execute("SELECT name FROM suppliers WHERE id = ?", (int(supplier_id),)).fetchone()
                if srow:
                    sup_name = srow["name"]
            _insert_cashbook_entry(
                conn,
                entry_type="payment",
                category="Nhập hàng",
                amount=paid_amount,
                payment_method=(data.get("payment_method") or "Chuyển khoản").strip(),
                entry_date=import_date[:10],
                staff_name=staff_name,
                target_type="supplier",
                target_id=int(supplier_id) if supplier_id else None,
                target_name=sup_name,
                import_order_id=import_order_id,
                note=f"Thanh toán phiếu nhập {code}" + (f" (còn nợ {debt_amount:,.0f}đ)" if debt_amount > 0 else ""),
            )
        if data.get("reorder_order_id"):
            ro_id = int(data["reorder_order_id"])
            conn.execute(
                """UPDATE reorder_orders
                   SET status = 'imported', import_order_id = ?, import_code = ?
                   WHERE id = ?""",
                (import_order_id, code, ro_id),
            )
            for ln in prepared_lines:
                conn.execute(
                    """UPDATE reorder_items
                       SET received_qty = received_qty + ?
                       WHERE reorder_order_id = ? AND medicine_id = ?""",
                    (ln["base_qty"], ro_id, ln["med_id"]),
                )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    return get_import_order_detail(conn, import_order_id)


def get_supplier_reorder_plan(
    conn: sqlite3.Connection, supplier_id: int | None = None, days: int = 30
) -> dict[str, Any]:
    """Compute smart reorder quantities by supplier based on past imports, valid stock, and sales velocity."""
    today_d = _today()
    start_date = (today_d - timedelta(days=max(1, int(days)))).strftime("%Y-%m-%d")

    sup_obj = None
    if supplier_id is not None:
        sup_row = conn.execute("SELECT * FROM suppliers WHERE id = ?", (int(supplier_id),)).fetchone()
        if not sup_row:
            raise ValueError("Không tìm thấy nhà cung cấp.")
        sup_obj = dict(sup_row)
        med_rows = conn.execute(
            """
            SELECT DISTINCT m.*
            FROM medicines m
            JOIN import_items ii ON ii.medicine_id = m.id
            JOIN import_orders io ON io.id = ii.import_order_id
            WHERE io.supplier_id = ?
            ORDER BY m.name ASC
            """,
            (int(supplier_id),),
        ).fetchall()
    else:
        med_rows = conn.execute("SELECT * FROM medicines ORDER BY name ASC").fetchall()

    stock_map = {m["id"]: m for m in list_medicines_with_stock(conn)}
    sales_rows = conn.execute(
        """
        SELECT si.medicine_id, COALESCE(SUM(si.quantity), 0) AS qty_sold
        FROM sale_items si
        JOIN sale_orders so ON so.id = si.sale_order_id
        WHERE so.status = 'completed' AND DATE(so.sale_date) >= ?
        GROUP BY si.medicine_id
        """,
        (start_date,),
    ).fetchall()
    sold_map = {r["medicine_id"]: float(r["qty_sold"]) for r in sales_rows}

    items: list[dict[str, Any]] = []
    out_count = 0
    low_count = 0
    soon_count = 0

    for m in med_rows:
        med_id = m["id"]
        st = stock_map.get(med_id, {})
        valid_stock = round(float(st.get("valid_stock", 0)), 2)
        min_stock = int(m["min_stock"])
        sold_qty = round(sold_map.get(med_id, 0.0), 2)
        daily_rate = sold_qty / max(days, 1)
        days_of_supply = round(valid_stock / daily_rate, 1) if daily_rate > 0 else 999.0

        last_imp_sql = """
            SELECT ii.import_price, ii.import_unit, ii.conversion_factor, io.import_date, s.name AS supplier_name
            FROM import_items ii
            JOIN import_orders io ON io.id = ii.import_order_id
            LEFT JOIN suppliers s ON s.id = io.supplier_id
            WHERE ii.medicine_id = ?
        """
        imp_params: list[Any] = [med_id]
        if supplier_id is not None:
            last_imp_sql += " AND io.supplier_id = ?"
            imp_params.append(int(supplier_id))
        last_imp_sql += " ORDER BY io.import_date DESC, ii.id DESC LIMIT 1"
        last_imp = conn.execute(last_imp_sql, tuple(imp_params)).fetchone()

        last_import_price = float(last_imp["import_price"]) if last_imp else float(m["default_import_price"])
        last_import_date = last_imp["import_date"] if last_imp else None
        last_supplier_name = last_imp["supplier_name"] if last_imp else None

        if valid_stock <= 0:
            need_status = "out"
            reason = "Đã bán hết hàng"
            needs_reorder = True
            out_count += 1
        elif valid_stock <= min_stock:
            need_status = "low"
            reason = f"Dưới định mức ({valid_stock:g}/{min_stock})"
            needs_reorder = True
            low_count += 1
        elif daily_rate > 0 and days_of_supply < 14:
            need_status = "soon"
            reason = f"Chỉ đủ bán ~{days_of_supply} ngày"
            needs_reorder = True
            soon_count += 1
        else:
            need_status = "ok"
            reason = "Đủ tồn kho"
            needs_reorder = False

        target_qty = max(min_stock * 2, int(round(daily_rate * 30)))
        suggested_qty = max(min_stock, int(round(target_qty - valid_stock))) if needs_reorder else 0

        items.append({
            "medicine_id": med_id,
            "sku": m["sku"],
            "name": m["name"],
            "unit": m["unit"],
            "category": m["category"],
            "valid_stock": valid_stock,
            "min_stock": min_stock,
            "sold_qty": sold_qty,
            "daily_rate": round(daily_rate, 2),
            "days_of_supply": days_of_supply,
            "need_status": need_status,
            "needs_reorder": needs_reorder,
            "reason": reason,
            "suggested_qty": suggested_qty,
            "last_import_price": last_import_price,
            "last_import_date": last_import_date,
            "last_supplier_name": last_supplier_name or (sup_obj["name"] if sup_obj else ""),
            "last_import_unit": (last_imp["import_unit"] if last_imp and last_imp["import_unit"] else m["unit"]),
            "last_conversion_factor": int(last_imp["conversion_factor"]) if last_imp and last_imp["conversion_factor"] else 1,
        })

    rank_order = {"out": 0, "low": 1, "soon": 2, "ok": 3}
    items.sort(key=lambda x: (rank_order.get(x["need_status"], 9), x["valid_stock"], x["name"]))

    return {
        "supplier": sup_obj,
        "days": int(days),
        "total_products": len(items),
        "out_of_stock_count": out_count,
        "low_stock_count": low_count,
        "soon_count": soon_count,
        "need_reorder_count": out_count + low_count + soon_count,
        "items": items,
    }


def create_reorder_order(conn: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
    items = data.get("items") or []
    valid_items = [it for it in items if int(it.get("ordered_qty") or 0) > 0]
    if not valid_items:
        raise ValueError("Phiếu dự trù phải có ít nhất 1 sản phẩm với số lượng > 0.")

    sup_id = int(data["supplier_id"]) if data.get("supplier_id") else None
    sup_name = (data.get("supplier_name") or "").strip()
    rep_name = (data.get("rep_name") or "").strip()
    rep_phone = (data.get("rep_phone") or "").strip()
    if sup_id:
        srow = conn.execute("SELECT * FROM suppliers WHERE id = ?", (sup_id,)).fetchone()
        if srow:
            sup_name = sup_name or srow["name"]
            rep_name = rep_name or (srow["rep_name"] or "")
            rep_phone = rep_phone or (srow["rep_phone"] or srow["phone"] or "")
    if not sup_name:
        sup_name = "Nhiều nhà cung cấp"

    status = (data.get("status") or "pending").strip()
    if status not in ("pending", "sent", "imported", "cancelled"):
        status = "pending"
    reorder_date = (data.get("reorder_date") or _today().strftime("%Y-%m-%d")).strip()
    note = (data.get("note") or "").strip()
    now_str = _now_str()

    count = conn.execute("SELECT COUNT(*) FROM reorder_orders").fetchone()[0] + 1
    code = f"DT-{datetime.now().strftime('%Y%m%d')}-{count:03d}"

    try:
        conn.execute("BEGIN")
        cur = conn.execute(
            """INSERT INTO reorder_orders (
                code, supplier_id, supplier_name, rep_name, rep_phone,
                reorder_date, total_items, estimated_total, status, note, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, 0, 0, ?, ?, ?)""",
            (code, sup_id, sup_name, rep_name, rep_phone, reorder_date, status, note, now_str),
        )
        ro_id = cur.lastrowid
        est_total = 0.0
        for it in valid_items:
            med_id = int(it["medicine_id"])
            med = conn.execute("SELECT * FROM medicines WHERE id = ?", (med_id,)).fetchone()
            if not med:
                raise ValueError(f"Không tìm thấy thuốc ID {med_id}.")
            qty = int(it["ordered_qty"])
            est_price = max(0.0, float(it.get("estimated_price") if it.get("estimated_price") is not None else med["default_import_price"]))
            sub = round(qty * est_price, 2)
            est_total += sub
            conn.execute(
                """INSERT INTO reorder_items (
                    reorder_order_id, medicine_id, sku, medicine_name, unit,
                    ordered_qty, received_qty, estimated_price, estimated_subtotal
                ) VALUES (?, ?, ?, ?, ?, ?, 0, ?, ?)""",
                (ro_id, med_id, med["sku"], med["name"], med["unit"], qty, est_price, sub),
            )

        conn.execute(
            "UPDATE reorder_orders SET total_items = ?, estimated_total = ? WHERE id = ?",
            (len(valid_items), est_total, ro_id),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    return get_reorder_order_detail(conn, ro_id)


def list_reorder_orders(conn: sqlite3.Connection, limit: int = 50) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT ro.*,
               (SELECT GROUP_CONCAT(ri.medicine_name || ' (SL: ' || ri.ordered_qty || ' ' || ri.unit || ')', ', ')
                FROM reorder_items ri WHERE ri.reorder_order_id = ro.id) AS items_summary
        FROM reorder_orders ro
        ORDER BY ro.id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    return [dict(r) for r in rows]


def get_reorder_order_detail(conn: sqlite3.Connection, reorder_id: int) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM reorder_orders WHERE id = ?", (reorder_id,)).fetchone()
    if not row:
        raise ValueError("Không tìm thấy phiếu dự trù.")
    today_str = _today().strftime("%Y-%m-%d")
    items = conn.execute(
        """
        SELECT ri.*,
               m.default_sale_price,
               COALESCE((SELECT SUM(b.quantity_remaining) FROM batches b WHERE b.medicine_id = ri.medicine_id AND b.expiry_date >= ?), 0) AS valid_stock
        FROM reorder_items ri
        JOIN medicines m ON m.id = ri.medicine_id
        WHERE ri.reorder_order_id = ?
        ORDER BY ri.id ASC
        """,
        (today_str, reorder_id),
    ).fetchall()
    data = dict(row)
    data["items"] = [dict(i) for i in items]
    return data


def update_reorder_status(conn: sqlite3.Connection, reorder_id: int, data: dict[str, Any]) -> dict[str, Any]:
    existing = conn.execute("SELECT * FROM reorder_orders WHERE id = ?", (reorder_id,)).fetchone()
    if not existing:
        raise ValueError("Không tìm thấy phiếu dự trù.")
    status = (data.get("status") or existing["status"]).strip()
    if status not in ("pending", "sent", "imported", "cancelled"):
        raise ValueError("Trạng thái phiếu dự trù không hợp lệ.")
    conn.execute("UPDATE reorder_orders SET status = ? WHERE id = ?", (status, reorder_id))
    conn.commit()
    return get_reorder_order_detail(conn, reorder_id)


_SUPPLIER_LABEL_SQL = (
    "CASE "
    "WHEN io.supplier_id IS NULL AND (UPPER(COALESCE(io.invoice_no, '')) = 'TON-DAU-KY' OR UPPER(COALESCE(io.code, '')) LIKE 'TDK-%') "
    "THEN 'Tồn đầu kỳ (Nội bộ)' "
    "ELSE COALESCE(s.name, 'Nhà cung cấp lẻ') "
    "END"
)
_OPENING_STOCK_FLAG_SQL = (
    "CASE "
    "WHEN UPPER(COALESCE(io.invoice_no, '')) = 'TON-DAU-KY' OR UPPER(COALESCE(io.code, '')) LIKE 'TDK-%' "
    "THEN 1 ELSE 0 END"
)


def list_import_orders(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        f"""
        SELECT io.*, {_SUPPLIER_LABEL_SQL} AS supplier_name,
               {_OPENING_STOCK_FLAG_SQL} AS is_opening_stock,
               (SELECT COUNT(*) FROM import_items ii WHERE ii.import_order_id = io.id) AS item_count,
               (SELECT COALESCE(SUM(ii.quantity), 0) FROM import_items ii WHERE ii.import_order_id = io.id) AS total_qty
        FROM import_orders io
        LEFT JOIN suppliers s ON s.id = io.supplier_id
        ORDER BY io.id DESC
        """
    ).fetchall()
    return [dict(r) for r in rows]


def get_import_order_detail(conn: sqlite3.Connection, order_id: int) -> dict[str, Any]:
    row = conn.execute(
        f"""
        SELECT io.*, {_SUPPLIER_LABEL_SQL} AS supplier_name,
               {_OPENING_STOCK_FLAG_SQL} AS is_opening_stock
        FROM import_orders io
        LEFT JOIN suppliers s ON s.id = io.supplier_id
        WHERE io.id = ?
        """,
        (order_id,),
    ).fetchone()
    if not row:
        raise ValueError("Không tìm thấy phiếu nhập.")
    items = conn.execute(
        """
        SELECT ii.*, m.sku, m.barcode, m.name AS medicine_name, m.unit,
               COALESCE(ii.import_unit, m.unit) AS import_unit,
               COALESCE(ii.conversion_factor, 1) AS conversion_factor,
               COALESCE(ii.import_qty, ii.quantity) AS import_qty,
               COALESCE(ii.import_unit_price, ii.import_price) AS import_unit_price
        FROM import_items ii
        JOIN medicines m ON m.id = ii.medicine_id
        WHERE ii.import_order_id = ?
        """,
        (order_id,),
    ).fetchall()
    data = dict(row)
    data["items"] = [dict(i) for i in items]
    return data


def _strip_xml_ns(elem: ET.Element) -> ET.Element:
    """Strip XML namespace prefixes in-place for uniform tag lookups."""
    for el in elem.iter():
        if "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
    return elem


def _xml_text(parent: ET.Element | None, *tags: str) -> str:
    if parent is None:
        return ""
    for tag in tags:
        found = parent.find(f".//{tag}")
        if found is not None and found.text:
            return found.text.strip()
    return ""


def _parse_vat_rate(raw: str) -> float:
    m = re.search(r"(\d+(?:\.\d+)?)", raw or "")
    return float(m.group(1)) / 100.0 if m else 0.0


def parse_vat_xml(
    conn: sqlite3.Connection,
    xml_content: str,
    include_vat: bool = True,
    auto_create: bool = False,
) -> dict[str, Any]:
    """Parse a Vietnamese TT78 VAT e-invoice XML file and match supplier/medicines."""
    if not (xml_content or "").strip():
        raise ValueError("Nội dung file XML hóa đơn VAT đang trống.")
    try:
        root = _strip_xml_ns(ET.fromstring(xml_content.strip()))
    except ET.ParseError as exc:
        raise ValueError(f"File XML không hợp lệ: {exc}")

    shdon = _xml_text(root, "SHDon", "InvoiceNo")
    khhdon = _xml_text(root, "KHHDon", "SerialNo")
    khmshdon = _xml_text(root, "KHMSHDon")
    nlap = _xml_text(root, "NLap", "ArisingDate")[:10] or _today().strftime("%Y-%m-%d")

    invoice_no = f"{khmshdon}{khhdon}-{shdon}".strip("-") if (khhdon and shdon) else (shdon or khhdon)

    nban = root.find(".//NBan")
    seller = {
        "name": _xml_text(nban, "Ten", "ComName") or _xml_text(root, "ComName"),
        "tax_code": _xml_text(nban, "MST", "ComTaxCode") or _xml_text(root, "ComTaxCode"),
        "address": _xml_text(nban, "DChi", "ComAddress"),
        "phone": _xml_text(nban, "SDThoai", "ComPhone"),
    }

    # Match existing supplier by tax_code or name
    matched_sup = None
    if seller["tax_code"]:
        matched_sup = conn.execute(
            "SELECT * FROM suppliers WHERE TRIM(tax_code) = ?", (seller["tax_code"],)
        ).fetchone()
    if not matched_sup and seller["name"]:
        matched_sup = conn.execute(
            "SELECT * FROM suppliers WHERE LOWER(name) LIKE ?", (f"%{seller['name'].lower()}%",)
        ).fetchone()

    item_nodes = root.findall(".//DSHHDVu/HHDVu")
    if not item_nodes:
        item_nodes = root.findall(".//HHDVu")
    if not item_nodes:
        raise ValueError("Không tìm thấy danh sách hàng hóa (<HHDVu>) trong file XML hóa đơn VAT.")

    all_meds = [dict(r) for r in conn.execute("SELECT * FROM medicines").fetchall()]
    parsed_items: list[dict[str, Any]] = []
    auto_created_sup = False
    auto_created_meds: list[str] = []

    if auto_create and not matched_sup and seller["name"]:
        created_sup = create_supplier(conn, {
            "name": seller["name"],
            "tax_code": seller["tax_code"],
            "address": seller["address"],
            "phone": seller["phone"],
            "note": "Tự động thêm từ hóa đơn VAT XML",
        })
        matched_sup = created_sup
        auto_created_sup = True

    for idx, node in enumerate(item_nodes, start=1):
        name = _xml_text(node, "THHDVu", "ProdName")
        if not name:
            continue
        unit = _xml_text(node, "DVTinh", "ProdUnit") or "Hộp"
        qty_raw = _xml_text(node, "SLuong", "ProdQuantity") or "1"
        price_raw = _xml_text(node, "DGia", "ProdPrice") or "0"
        thtien_raw = _xml_text(node, "ThTien", "Amount") or "0"
        tsuat_raw = _xml_text(node, "TSuat", "VATRate")
        tlckhau_raw = _xml_text(node, "TLCKhau", "DiscountRate")
        batch_no = _xml_text(node, "SoLo", "BatchNo", "LotNo")
        expiry_date = _xml_text(node, "HanDung", "HanSD", "ExpiryDate")[:10]

        qty = max(1, int(round(float(qty_raw))))
        unit_price_excl = float(price_raw)
        if unit_price_excl <= 0 and float(thtien_raw) > 0:
            unit_price_excl = float(thtien_raw) / qty
        vat_rate = _parse_vat_rate(tsuat_raw)
        unit_price = round(unit_price_excl * (1 + vat_rate)) if include_vat else round(unit_price_excl)

        # Match medicine by exact lowercase name, or substring match
        name_l = name.lower()
        base_name = re.sub(r"\s*\([^)]*\)", "", name_l).strip()
        matched_med = next((m for m in all_meds if m["name"].lower() == name_l), None)
        if not matched_med and base_name:
            matched_med = next(
                (
                    m
                    for m in all_meds
                    if base_name in m["name"].lower() or re.sub(r"\s*\([^)]*\)", "", m["name"].lower()).strip() == base_name
                ),
                None,
            )

        conv = max(1, int(matched_med["conversion_factor"])) if matched_med else 1
        sale_price = float(matched_med["default_sale_price"]) if matched_med else round((unit_price / conv) * 1.25)

        if auto_create and not matched_med:
            matched_med = create_medicine(conn, {
                "name": name,
                "category": "Thuốc khác",
                "unit": unit,
                "import_unit": unit,
                "conversion_factor": 1,
                "default_import_price": unit_price,
                "default_sale_price": sale_price,
            })
            all_meds.append(matched_med)
            auto_created_meds.append(matched_med["name"])

        parsed_items.append({
            "line_no": idx,
            "name": name,
            "import_unit": unit,
            "import_qty": qty,
            "conversion_factor": conv,
            "unit_price_excl_vat": unit_price_excl,
            "discount_pct": _parse_vat_rate(tlckhau_raw) * 100 if "%" in tlckhau_raw else float(tlckhau_raw or 0),
            "vat_rate_pct": round(vat_rate * 100, 1),
            "import_unit_price": unit_price,
            "sale_price": sale_price,
            "batch_no": batch_no,
            "expiry_date": expiry_date,
            "matched_medicine_id": matched_med["id"] if matched_med else None,
            "matched_medicine_name": matched_med["name"] if matched_med else None,
            "base_unit": matched_med["unit"] if matched_med else unit,
        })

    if not parsed_items:
        raise ValueError("Hóa đơn XML không có dòng hàng hóa hợp lệ.")

    return {
        "invoice_no": invoice_no,
        "invoice_date": nlap,
        "seller": seller,
        "matched_supplier_id": matched_sup["id"] if matched_sup else None,
        "matched_supplier_name": matched_sup["name"] if matched_sup else None,
        "auto_created_supplier": auto_created_sup,
        "auto_created_medicines": auto_created_meds,
        "items": parsed_items,
    }


def lookup_import_by_invoice(conn: sqlite3.Connection, invoice_no: str) -> dict[str, Any]:
    """Find an existing import order matching a VAT invoice number to prefill or detect duplicates."""
    q = (invoice_no or "").strip()
    if not q:
        raise ValueError("Vui lòng nhập số hóa đơn VAT cần tra cứu.")
    row = conn.execute(
        "SELECT id FROM import_orders WHERE LOWER(invoice_no) = LOWER(?) OR LOWER(invoice_no) LIKE LOWER(?) ORDER BY id DESC LIMIT 1",
        (q, f"%{q}%"),
    ).fetchone()
    if not row:
        raise ValueError(
            f"Chưa tìm thấy hóa đơn '{q}' trong lịch sử nhập kho. Vui lòng chọn file .xml hóa đơn điện tử VAT để đẩy tự động."
        )
    return get_import_order_detail(conn, row["id"])


# ==============================================================================
# 1B. KIỂM KÊ KHO & CÂN BẰNG TỒN KHO (STOCKTAKE)
# ==============================================================================

def create_stocktake_order(conn: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
    items = data.get("items") or []
    if not items:
        raise ValueError("Phiếu kiểm kê phải có ít nhất 1 lô thuốc.")

    stocktake_date = (data.get("stocktake_date") or _today().strftime("%Y-%m-%d")).strip()
    staff_name = (data.get("staff_name") or "Trần Thơm").strip()
    scope_note = (data.get("scope_note") or "Kiểm kê định kỳ kho GPP").strip()
    apply_balance = bool(data.get("apply_balance", True))
    status = "balanced" if apply_balance else "draft"
    now_str = _now_str()

    count = conn.execute("SELECT COUNT(*) FROM stocktake_orders").fetchone()[0] + 1
    code = f"KK-{datetime.now().strftime('%Y%m%d')}-{count:03d}"

    try:
        conn.execute("BEGIN")
        cur = conn.execute(
            """INSERT INTO stocktake_orders (
                code, stocktake_date, staff_name, scope_note, total_items, diff_items, total_diff_value, status, created_at
            ) VALUES (?, ?, ?, ?, 0, 0, 0, ?, ?)""",
            (code, stocktake_date, staff_name, scope_note, status, now_str),
        )
        stocktake_id = cur.lastrowid

        diff_items = 0
        total_diff_value = 0.0

        for it in items:
            batch_id = int(it["batch_id"])
            actual_qty = round(float(it["actual_qty"]), 4)
            if actual_qty < 0:
                raise ValueError("Số lượng thực tế kiểm đếm không được âm.")
            reason = (it.get("reason") or "").strip()

            batch = conn.execute(
                """
                SELECT b.*, m.sku, m.name AS medicine_name, m.unit
                FROM batches b
                JOIN medicines m ON m.id = b.medicine_id
                WHERE b.id = ?
                """,
                (batch_id,),
            ).fetchone()
            if not batch:
                raise ValueError(f"Không tìm thấy lô thuốc ID {batch_id}.")

            system_qty = round(float(batch["quantity_remaining"]), 4)
            diff_qty = round(actual_qty - system_qty, 4)
            cost_price = float(batch["import_price"])
            diff_value = diff_qty * cost_price

            if diff_qty != 0:
                diff_items += 1
                total_diff_value += diff_value
                if not reason:
                    reason = "Thừa kiểm kê" if diff_qty > 0 else "Hao hụt / kiểm thiếu"
            elif not reason:
                reason = "Khớp sổ"

            conn.execute(
                """INSERT INTO stocktake_items (
                    stocktake_order_id, medicine_id, batch_id, sku, medicine_name, unit,
                    batch_no, expiry_date, system_qty, actual_qty, diff_qty, cost_price, diff_value, reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    stocktake_id,
                    batch["medicine_id"],
                    batch_id,
                    batch["sku"],
                    batch["medicine_name"],
                    batch["unit"],
                    batch["batch_no"],
                    batch["expiry_date"],
                    system_qty,
                    actual_qty,
                    diff_qty,
                    cost_price,
                    diff_value,
                    reason,
                ),
            )

            if apply_balance:
                conn.execute(
                    "UPDATE batches SET quantity_remaining = ? WHERE id = ?",
                    (actual_qty, batch_id),
                )

        conn.execute(
            """UPDATE stocktake_orders
               SET total_items = ?, diff_items = ?, total_diff_value = ?
               WHERE id = ?""",
            (len(items), diff_items, total_diff_value, stocktake_id),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    return get_stocktake_order_detail(conn, stocktake_id)


def balance_stocktake_order(conn: sqlite3.Connection, stocktake_id: int) -> dict[str, Any]:
    try:
        conn.execute("BEGIN")
        order = conn.execute("SELECT * FROM stocktake_orders WHERE id = ?", (stocktake_id,)).fetchone()
        if not order:
            raise ValueError("Không tìm thấy phiếu kiểm kê.")
        if order["status"] == "balanced":
            raise ValueError("Phiếu kiểm kê này đã được cân bằng kho trước đó.")

        items = conn.execute("SELECT * FROM stocktake_items WHERE stocktake_order_id = ?", (stocktake_id,)).fetchall()
        diff_items = 0
        total_diff_value = 0.0

        for it in items:
            batch = conn.execute("SELECT quantity_remaining, import_price FROM batches WHERE id = ?", (it["batch_id"],)).fetchone()
            if not batch:
                continue
            system_qty = round(float(batch["quantity_remaining"]), 4)
            actual_qty = round(float(it["actual_qty"]), 4)
            diff_qty = round(actual_qty - system_qty, 4)
            cost_price = float(batch["import_price"])
            diff_value = diff_qty * cost_price

            if diff_qty != 0:
                diff_items += 1
                total_diff_value += diff_value

            conn.execute(
                """UPDATE stocktake_items
                   SET system_qty = ?, diff_qty = ?, diff_value = ?
                   WHERE id = ?""",
                (system_qty, diff_qty, diff_value, it["id"]),
            )
            conn.execute(
                "UPDATE batches SET quantity_remaining = ? WHERE id = ?",
                (actual_qty, it["batch_id"]),
            )

        conn.execute(
            """UPDATE stocktake_orders
               SET status = 'balanced', diff_items = ?, total_diff_value = ?
               WHERE id = ?""",
            (diff_items, total_diff_value, stocktake_id),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return get_stocktake_order_detail(conn, stocktake_id)


def list_stocktake_orders(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute("SELECT * FROM stocktake_orders ORDER BY id DESC").fetchall()
    return [dict(r) for r in rows]


def get_stocktake_order_detail(conn: sqlite3.Connection, stocktake_id: int) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM stocktake_orders WHERE id = ?", (stocktake_id,)).fetchone()
    if not row:
        raise ValueError("Không tìm thấy phiếu kiểm kê.")
    items = conn.execute(
        "SELECT * FROM stocktake_items WHERE stocktake_order_id = ? ORDER BY ABS(diff_qty) DESC, id ASC",
        (stocktake_id,),
    ).fetchall()
    data = dict(row)
    data["items"] = [dict(i) for i in items]
    return data


# ==============================================================================
# 2. BÁN HÀNG POS & HÓA ĐƠN (FEFO)
# ==============================================================================

def create_sale_order(conn: sqlite3.Connection, data: dict[str, Any], *, max_discount_pct: float | None = None) -> dict[str, Any]:
    items = data.get("items") or []
    if not items:
        raise ValueError("Giỏ hàng đang trống, vui lòng chọn thuốc trước khi thanh toán.")

    customer_id = data.get("customer_id")
    customer_name = (data.get("customer_name") or "Khách lẻ").strip()
    customer_phone = (data.get("customer_phone") or "").strip()
    payment_method = (data.get("payment_method") or "Tiền mặt").strip()
    staff_name = (data.get("staff_name") or "Trần Thơm").strip()
    prescription_code = (data.get("prescription_code") or "").strip()
    note = (data.get("note") or "").strip()
    discount_amount = max(0.0, float(data.get("discount_amount") or 0))
    points_used = max(0, int(data.get("points_used") or 0))
    today_str = _today().strftime("%Y-%m-%d")
    now_str = _now_str()

    try:
        conn.execute("BEGIN")

        cust_row = None
        if customer_id:
            cust_row = conn.execute("SELECT * FROM customers WHERE id = ?", (int(customer_id),)).fetchone()
            if not cust_row:
                raise ValueError("Khách hàng không tồn tại.")
            customer_name = cust_row["name"]
            customer_phone = cust_row["phone"]
            if points_used > cust_row["points"]:
                raise ValueError(f"Khách hàng chỉ có {cust_row['points']} điểm khả dụng.")
        else:
            points_used = 0

        point_discount = points_used * 1000.0
        total_discount = discount_amount + point_discount

        count = conn.execute("SELECT COUNT(*) FROM sale_orders").fetchone()[0] + 1
        code = f"HD-{datetime.now().strftime('%Y%m%d')}-{count:03d}"

        cur = conn.execute(
            """INSERT INTO sale_orders (
                code, customer_id, customer_name, customer_phone, sale_date,
                subtotal, discount_amount, points_used, points_earned,
                total_amount, total_cost, payment_method, staff_name, prescription_code, note, status, created_at
            ) VALUES (?, ?, ?, ?, ?, 0, ?, ?, 0, 0, 0, ?, ?, ?, ?, 'completed', ?)""",
            (
                code,
                int(customer_id) if customer_id else None,
                customer_name,
                customer_phone,
                now_str,
                total_discount,
                points_used,
                payment_method,
                staff_name,
                prescription_code,
                note,
                now_str,
            ),
        )
        sale_order_id = cur.lastrowid

        subtotal = 0.0
        total_cost = 0.0

        for it in items:
            med_id = int(it["medicine_id"])
            req_qty = round(float(it.get("quantity") or 0), 4)
            if req_qty <= 0:
                raise ValueError("Số lượng bán phải lớn hơn 0.")

            med = conn.execute("SELECT * FROM medicines WHERE id = ?", (med_id,)).fetchone()
            if not med:
                raise ValueError(f"Không tìm thấy thuốc ID {med_id}.")

            conversion_factor = max(1, int(it.get("conversion_factor") or 1))
            conversion_divisor = max(1, int(it.get("conversion_divisor") or 1))
            if conversion_divisor > 1:
                conversion_factor = 1
            sale_unit = (it.get("sale_unit") or med["unit"]).strip() or med["unit"]
            deduct_qty = round(req_qty * conversion_factor / conversion_divisor, 4)
            default_unit_price = round(float(med["default_sale_price"]) * conversion_factor / conversion_divisor)
            unit_price = float(
                it.get("unit_price") if it.get("unit_price") is not None else default_unit_price
            )
            if "dosage_instruction" in it:
                dosage = str(it.get("dosage_instruction") or "").strip()
            else:
                dosage = str(med["dosage_guide"] or "").strip()

            # FEFO: pick valid (not expired) batches ordered by nearest expiry_date first
            valid_batches = conn.execute(
                """
                SELECT * FROM batches
                WHERE medicine_id = ? AND quantity_remaining > 0 AND expiry_date >= ?
                ORDER BY expiry_date ASC, id ASC
                """,
                (med_id, today_str),
            ).fetchall()

            avail = round(sum(float(b["quantity_remaining"]) for b in valid_batches), 4)
            if avail + 1e-6 < deduct_qty:
                if conversion_divisor > 1:
                    need_note = f"{deduct_qty:g} {med['unit']} ({req_qty} {sale_unit}, 1 {med['unit']} = {conversion_divisor} {sale_unit})"
                elif conversion_factor > 1:
                    need_note = f"{deduct_qty:g} {med['unit']} ({req_qty} {sale_unit} × {conversion_factor})"
                else:
                    need_note = f"{deduct_qty:g} {med['unit']}"
                raise ValueError(f"Thuốc '{med['name']}' chỉ còn {avail:g} {med['unit']} còn hạn (cần {need_note}).")

            total_line_sub = req_qty * unit_price
            allocated_sub = 0.0
            allocated_sale_qty = 0.0
            remaining_to_take = deduct_qty
            is_converted = conversion_factor > 1 or conversion_divisor > 1
            for b in valid_batches:
                if remaining_to_take <= 1e-6:
                    break
                take = round(min(float(b["quantity_remaining"]), remaining_to_take), 4)
                conn.execute(
                    "UPDATE batches SET quantity_remaining = ROUND(quantity_remaining - ?, 4) WHERE id = ?",
                    (take, b["id"]),
                )
                remaining_to_take = round(remaining_to_take - take, 4)
                is_last = remaining_to_take <= 1e-6
                if is_last:
                    line_sub = round(total_line_sub - allocated_sub, 2)
                    part_sale_qty = round(req_qty - allocated_sale_qty, 4) if is_converted else take
                else:
                    ratio = take / deduct_qty if deduct_qty else 0
                    line_sub = round(total_line_sub * ratio, 2)
                    allocated_sub += line_sub
                    part_sale_qty = round(req_qty * ratio, 4) if is_converted else take
                    allocated_sale_qty += part_sale_qty

                line_cost = round(take * float(b["import_price"]), 2)
                subtotal += line_sub
                total_cost += line_cost

                conn.execute(
                    """INSERT INTO sale_items (
                        sale_order_id, medicine_id, batch_id, batch_no, medicine_name,
                        unit, sale_unit, conversion_factor, conversion_divisor, sale_qty,
                        quantity, unit_price, cost_price, subtotal, dosage_instruction
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        sale_order_id,
                        med_id,
                        b["id"],
                        b["batch_no"],
                        med["name"],
                        med["unit"],
                        sale_unit,
                        conversion_factor,
                        conversion_divisor,
                        part_sale_qty,
                        take,
                        unit_price,
                        b["import_price"],
                        line_sub,
                        dosage,
                    ),
                )

        if max_discount_pct is not None and max_discount_pct < 100.0 and subtotal > 0:
            allowed_disc = round(subtotal * (float(max_discount_pct) / 100.0), 2)
            if discount_amount > allowed_disc + 1.0:
                raise PermissionError(
                    f"Tài khoản của bạn chỉ được giảm giá tối đa {max_discount_pct:g}% "
                    f"({int(allowed_disc):,} ₫) trên đơn hàng này."
                )

        total_amount = max(0.0, subtotal - total_discount)
        raw_paid = data.get("paid_amount")
        paid_amount = total_amount if raw_paid is None else min(total_amount, max(0.0, float(raw_paid)))
        debt_amount = round(max(0.0, total_amount - paid_amount), 2)
        if debt_amount > 0 and not customer_id:
            raise ValueError("Vui lòng chọn khách hàng thành viên khi ghi công nợ.")
        points_earned = int(total_amount // 100000) if customer_id else 0

        conn.execute(
            """UPDATE sale_orders
               SET subtotal = ?, total_amount = ?, paid_amount = ?, debt_amount = ?, total_cost = ?, points_earned = ?
               WHERE id = ?""",
            (subtotal, total_amount, paid_amount, debt_amount, total_cost, points_earned, sale_order_id),
        )
        if paid_amount > 0:
            _insert_cashbook_entry(
                conn,
                entry_type="receipt",
                category="Bán hàng",
                amount=paid_amount,
                payment_method=payment_method,
                entry_date=today_str,
                staff_name=staff_name,
                target_type="customer",
                target_id=int(customer_id) if customer_id else None,
                target_name=customer_name,
                sale_order_id=sale_order_id,
                note=f"Thu tiền đơn {code}" + (f" (còn nợ {debt_amount:,.0f}đ)" if debt_amount > 0 else ""),
            )

        if customer_id and cust_row:
            new_points = cust_row["points"] - points_used + points_earned
            new_spent = cust_row["total_spent"] + total_amount
            new_tier = _compute_tier(new_spent)
            conn.execute(
                """UPDATE customers
                   SET points = ?, total_spent = ?, tier = ?, visit_count = visit_count + 1, last_purchase_at = ?
                   WHERE id = ?""",
                (new_points, new_spent, new_tier, now_str, int(customer_id)),
            )

        conn.commit()
    except Exception:
        conn.rollback()
        raise

    return get_sale_order_detail(conn, sale_order_id)


def list_sale_orders(
    conn: sqlite3.Connection,
    limit: int = 100,
    search: str = "",
    customer_id: int | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> list[dict[str, Any]]:
    where: list[str] = ["1 = 1"]
    params: list[Any] = []

    if customer_id is not None:
        where.append("so.customer_id = ?")
        params.append(int(customer_id))
    if start_date:
        where.append("DATE(so.sale_date) >= ?")
        params.append(start_date.strip())
    if end_date:
        where.append("DATE(so.sale_date) <= ?")
        params.append(end_date.strip())

    raw_q = (search or "").strip().lower()
    if raw_q:
        q = f"%{raw_q}%"
        where.append(
            """(
                LOWER(so.code) LIKE ?
                OR LOWER(COALESCE(so.customer_name, '')) LIKE ?
                OR LOWER(COALESCE(so.customer_phone, '')) LIKE ?
                OR EXISTS (
                    SELECT 1 FROM sale_items si2
                    WHERE si2.sale_order_id = so.id AND LOWER(si2.medicine_name) LIKE ?
                )
            )"""
        )
        params.extend([q, q, q, q])

    params.append(int(limit))
    rows = conn.execute(
        f"""
        SELECT so.*,
               (SELECT COALESCE(SUM(si.quantity), 0) FROM sale_items si WHERE si.sale_order_id = so.id) AS total_qty,
               (SELECT GROUP_CONCAT(DISTINCT si.medicine_name) FROM sale_items si WHERE si.sale_order_id = so.id) AS items_summary
        FROM sale_orders so
        WHERE {' AND '.join(where)}
        ORDER BY so.id DESC
        LIMIT ?
        """,
        tuple(params),
    ).fetchall()
    return [dict(r) for r in rows]


def get_sale_order_detail(conn: sqlite3.Connection, order_id: int) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM sale_orders WHERE id = ?", (order_id,)).fetchone()
    if not row:
        raise ValueError("Không tìm thấy hóa đơn bán hàng.")
    items = conn.execute(
        """
        SELECT si.*,
               COALESCE(si.sale_unit, si.unit) AS sale_unit,
               COALESCE(si.conversion_factor, 1) AS conversion_factor,
               COALESCE(si.conversion_divisor, 1) AS conversion_divisor,
               COALESCE(si.sale_qty, si.quantity) AS sale_qty,
               m.sku, m.is_rx,
               b.expiry_date AS batch_expiry_date
        FROM sale_items si
        JOIN medicines m ON m.id = si.medicine_id
        LEFT JOIN batches b ON b.id = si.batch_id
        WHERE si.sale_order_id = ?
        """,
        (order_id,),
    ).fetchall()
    data = dict(row)
    data["items"] = [dict(i) for i in items]
    return data


def update_sale_order_dosage(
    conn: sqlite3.Connection,
    order_id: int,
    items: list[dict[str, Any]],
    save_default: bool = True,
) -> dict[str, Any]:
    """Update dosage_instruction on sale_items of an existing order and optionally save as medicine default."""
    order = conn.execute("SELECT id FROM sale_orders WHERE id = ?", (order_id,)).fetchone()
    if not order:
        raise ValueError("Không tìm thấy hóa đơn bán hàng.")
    try:
        conn.execute("BEGIN")
        for it in items:
            si_id = it.get("sale_item_id") or it.get("id")
            if not si_id:
                continue
            dosage = str(it.get("dosage_instruction") or "").strip()
            row = conn.execute(
                "SELECT id, medicine_id FROM sale_items WHERE id = ? AND sale_order_id = ?",
                (int(si_id), order_id),
            ).fetchone()
            if not row:
                continue
            conn.execute(
                "UPDATE sale_items SET dosage_instruction = ? WHERE id = ?",
                (dosage, int(si_id)),
            )
            if save_default and dosage:
                conn.execute(
                    "UPDATE medicines SET dosage_guide = ? WHERE id = ?",
                    (dosage, int(row["medicine_id"])),
                )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return get_sale_order_detail(conn, order_id)


def cancel_sale_order(conn: sqlite3.Connection, order_id: int) -> dict[str, Any]:
    try:
        conn.execute("BEGIN")
        order = conn.execute("SELECT * FROM sale_orders WHERE id = ?", (order_id,)).fetchone()
        if not order:
            raise ValueError("Không tìm thấy hóa đơn.")
        if order["status"] == "cancelled":
            raise ValueError("Hóa đơn này đã được hủy trước đó.")

        items = conn.execute("SELECT * FROM sale_items WHERE sale_order_id = ?", (order_id,)).fetchall()
        for it in items:
            conn.execute(
                "UPDATE batches SET quantity_remaining = ROUND(quantity_remaining + ?, 4) WHERE id = ?",
                (it["quantity"], it["batch_id"]),
            )

        if order["customer_id"]:
            cust = conn.execute("SELECT * FROM customers WHERE id = ?", (order["customer_id"],)).fetchone()
            if cust:
                new_points = max(0, cust["points"] - order["points_earned"] + order["points_used"])
                new_spent = max(0.0, cust["total_spent"] - order["total_amount"])
                new_visits = max(0, cust["visit_count"] - 1)
                conn.execute(
                    "UPDATE customers SET points = ?, total_spent = ?, tier = ?, visit_count = ? WHERE id = ?",
                    (new_points, new_spent, _compute_tier(new_spent), new_visits, cust["id"]),
                )

        conn.execute("UPDATE sale_orders SET status = 'cancelled', paid_amount = 0, debt_amount = 0 WHERE id = ?", (order_id,))
        conn.execute("DELETE FROM cashbook_entries WHERE sale_order_id = ?", (order_id,))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return get_sale_order_detail(conn, order_id)


# ==============================================================================
# 3. BÁO CÁO QUẢN TRỊ & GPP (REPORTS)
# ==============================================================================

def get_reports(conn: sqlite3.Connection, start_date: str | None = None, end_date: str | None = None) -> dict[str, Any]:
    today_d = _today()
    if not end_date:
        end_date = today_d.strftime("%Y-%m-%d")
    if not start_date:
        start_date = (today_d - timedelta(days=30)).strftime("%Y-%m-%d")

    summary_row = conn.execute(
        """
        SELECT
            COUNT(*) AS order_count,
            COALESCE(SUM(total_amount), 0) AS revenue,
            COALESCE(SUM(total_cost), 0) AS cogs,
            COALESCE(SUM(discount_amount), 0) AS total_discount
        FROM sale_orders
        WHERE status = 'completed' AND DATE(sale_date) BETWEEN ? AND ?
        """,
        (start_date, end_date),
    ).fetchone()

    revenue = float(summary_row["revenue"])
    cogs = float(summary_row["cogs"])
    gross_profit = revenue - cogs
    order_count = int(summary_row["order_count"])
    margin_pct = (gross_profit / revenue * 100.0) if revenue > 0 else 0.0
    aov = (revenue / order_count) if order_count > 0 else 0.0

    import_row = conn.execute(
        """
        SELECT COUNT(*) AS import_count, COALESCE(SUM(total_amount), 0) AS import_value
        FROM import_orders
        WHERE DATE(import_date) BETWEEN ? AND ?
        """,
        (start_date, end_date),
    ).fetchone()

    inv_row = conn.execute(
        """
        SELECT
            COALESCE(SUM(CASE WHEN expiry_date >= ? THEN quantity_remaining ELSE 0 END), 0) AS valid_units,
            COALESCE(SUM(CASE WHEN expiry_date >= ? THEN quantity_remaining * import_price ELSE 0 END), 0) AS inventory_cost_value,
            COALESCE(SUM(CASE WHEN expiry_date >= ? THEN quantity_remaining * sale_price ELSE 0 END), 0) AS inventory_retail_value
        FROM batches
        """,
        (today_d.strftime("%Y-%m-%d"), today_d.strftime("%Y-%m-%d"), today_d.strftime("%Y-%m-%d")),
    ).fetchone()

    daily_rows = conn.execute(
        """
        SELECT
            DATE(sale_date) AS day,
            COUNT(*) AS orders,
            COALESCE(SUM(total_amount), 0) AS revenue,
            COALESCE(SUM(total_cost), 0) AS cogs,
            COALESCE(SUM(total_amount - total_cost), 0) AS profit
        FROM sale_orders
        WHERE status = 'completed' AND DATE(sale_date) BETWEEN ? AND ?
        GROUP BY DATE(sale_date)
        ORDER BY day DESC
        """,
        (start_date, end_date),
    ).fetchall()

    batches = list_batches(conn, only_available=True)
    expiry_alerts = [b for b in batches if b["days_left"] <= 90]
    meds = list_medicines_with_stock(conn)
    low_stock_alerts = [m for m in meds if m["stock_status"] in ("out", "low")]

    # Detailed Report 1A: Sales by product & batch
    prod_batch_rows = conn.execute(
        """
        SELECT m.sku, si.medicine_name, m.category, si.unit, si.batch_no,
               COALESCE(SUM(si.quantity), 0) AS qty_sold,
               COALESCE(SUM(si.subtotal), 0) AS revenue,
               COALESCE(SUM(si.cost_price * si.quantity), 0) AS cogs
        FROM sale_items si
        JOIN sale_orders so ON so.id = si.sale_order_id
        JOIN medicines m ON m.id = si.medicine_id
        WHERE so.status = 'completed' AND DATE(so.sale_date) BETWEEN ? AND ?
        GROUP BY si.medicine_id, si.batch_no
        ORDER BY revenue DESC, qty_sold DESC
        """,
        (start_date, end_date),
    ).fetchall()
    sales_by_product_batch = []
    for r in prod_batch_rows:
        qty_s = int(r["qty_sold"])
        rev = float(r["revenue"])
        cg = float(r["cogs"])
        prof = rev - cg
        sales_by_product_batch.append({
            "sku": r["sku"],
            "medicine_name": r["medicine_name"],
            "category": r["category"],
            "unit": r["unit"],
            "batch_no": r["batch_no"],
            "qty_sold": qty_s,
            "avg_price": round(rev / qty_s) if qty_s > 0 else 0,
            "revenue": rev,
            "cogs": cg,
            "profit": prof,
            "margin_pct": round(prof / rev * 100.0, 1) if rev > 0 else 0.0,
        })

    # Detailed Report 1B: Sales orders in period
    orders_detail_rows = conn.execute(
        """
        SELECT so.id, so.code, so.sale_date, COALESCE(so.customer_name, 'Khách lẻ') AS customer_name,
               so.customer_phone, so.staff_name, so.payment_method,
               so.subtotal, so.discount_amount, so.total_amount, so.total_cost,
               (so.total_amount - so.total_cost) AS profit,
               (SELECT COALESCE(SUM(si.quantity), 0) FROM sale_items si WHERE si.sale_order_id = so.id) AS total_qty
        FROM sale_orders so
        WHERE so.status = 'completed' AND DATE(so.sale_date) BETWEEN ? AND ?
        ORDER BY so.sale_date DESC, so.id DESC
        """,
        (start_date, end_date),
    ).fetchall()

    # Detailed Report 2: Import items & VAT breakdown in period
    import_detail_rows = conn.execute(
        f"""
        SELECT io.id AS import_order_id, io.import_date, io.code, io.invoice_no,
               {_SUPPLIER_LABEL_SQL} AS supplier_name,
               {_OPENING_STOCK_FLAG_SQL} AS is_opening_stock,
               m.sku, m.name AS medicine_name, m.unit,
               ii.batch_no, ii.expiry_date,
               COALESCE(ii.import_unit, m.unit) AS import_unit,
               COALESCE(ii.conversion_factor, 1) AS conversion_factor,
               COALESCE(ii.import_qty, ii.quantity) AS import_qty,
               COALESCE(ii.import_unit_price, ii.import_price) AS import_unit_price,
               ii.quantity, ii.discount_pct, ii.discount_amount, ii.vat_pct, ii.vat_amount, ii.subtotal
        FROM import_items ii
        JOIN import_orders io ON io.id = ii.import_order_id
        JOIN medicines m ON m.id = ii.medicine_id
        LEFT JOIN suppliers s ON s.id = io.supplier_id
        WHERE DATE(io.import_date) BETWEEN ? AND ?
        ORDER BY io.import_date DESC, io.id DESC, ii.id ASC
        """,
        (start_date, end_date),
    ).fetchall()

    imp_order_disc = float(
        conn.execute(
            "SELECT COALESCE(SUM(discount_amount), 0) FROM import_orders WHERE DATE(import_date) BETWEEN ? AND ?",
            (start_date, end_date),
        ).fetchone()[0]
    )
    import_items_detail = [dict(r) for r in import_detail_rows]
    imp_gross = sum(float(r["import_qty"]) * float(r["import_unit_price"]) for r in import_items_detail)
    imp_item_disc = sum(float(r["discount_amount"] or 0) for r in import_items_detail)
    imp_vat = sum(float(r["vat_amount"] or 0) for r in import_items_detail)
    import_totals = {
        "total_gross": round(imp_gross),
        "total_item_discount": round(imp_item_disc),
        "total_vat": round(imp_vat),
        "total_order_discount": round(imp_order_disc),
        "total_payable": round(float(import_row["import_value"])),
    }

    # Detailed Report 3: XNT (Xuất - Nhập - Tồn) per medicine
    imp_in = {
        r["medicine_id"]: int(r["qty"])
        for r in conn.execute(
            """
            SELECT ii.medicine_id, COALESCE(SUM(ii.quantity), 0) AS qty
            FROM import_items ii
            JOIN import_orders io ON io.id = ii.import_order_id
            WHERE DATE(io.import_date) BETWEEN ? AND ?
            GROUP BY ii.medicine_id
            """,
            (start_date, end_date),
        ).fetchall()
    }
    imp_after = {
        r["medicine_id"]: int(r["qty"])
        for r in conn.execute(
            """
            SELECT ii.medicine_id, COALESCE(SUM(ii.quantity), 0) AS qty
            FROM import_items ii
            JOIN import_orders io ON io.id = ii.import_order_id
            WHERE DATE(io.import_date) > ?
            GROUP BY ii.medicine_id
            """,
            (end_date,),
        ).fetchall()
    }
    sold_in = {
        r["medicine_id"]: int(r["qty"])
        for r in conn.execute(
            """
            SELECT si.medicine_id, COALESCE(SUM(si.quantity), 0) AS qty
            FROM sale_items si
            JOIN sale_orders so ON so.id = si.sale_order_id
            WHERE so.status = 'completed' AND DATE(so.sale_date) BETWEEN ? AND ?
            GROUP BY si.medicine_id
            """,
            (start_date, end_date),
        ).fetchall()
    }
    sold_after = {
        r["medicine_id"]: int(r["qty"])
        for r in conn.execute(
            """
            SELECT si.medicine_id, COALESCE(SUM(si.quantity), 0) AS qty
            FROM sale_items si
            JOIN sale_orders so ON so.id = si.sale_order_id
            WHERE so.status = 'completed' AND DATE(so.sale_date) > ?
            GROUP BY si.medicine_id
            """,
            (end_date,),
        ).fetchall()
    }
    st_in = {
        r["medicine_id"]: int(r["qty"])
        for r in conn.execute(
            """
            SELECT sti.medicine_id, COALESCE(SUM(sti.diff_qty), 0) AS qty
            FROM stocktake_items sti
            JOIN stocktake_orders sto ON sto.id = sti.stocktake_order_id
            WHERE sto.status = 'balanced' AND DATE(sto.stocktake_date) BETWEEN ? AND ?
            GROUP BY sti.medicine_id
            """,
            (start_date, end_date),
        ).fetchall()
    }
    st_after = {
        r["medicine_id"]: int(r["qty"])
        for r in conn.execute(
            """
            SELECT sti.medicine_id, COALESCE(SUM(sti.diff_qty), 0) AS qty
            FROM stocktake_items sti
            JOIN stocktake_orders sto ON sto.id = sti.stocktake_order_id
            WHERE sto.status = 'balanced' AND DATE(sto.stocktake_date) > ?
            GROUP BY sti.medicine_id
            """,
            (end_date,),
        ).fetchall()
    }
    cur_val_map = {
        r["medicine_id"]: float(r["val"])
        for r in conn.execute(
            "SELECT medicine_id, COALESCE(SUM(quantity_remaining * import_price), 0) AS val FROM batches GROUP BY medicine_id"
        ).fetchall()
    }

    xnt_detail = []
    for m in meds:
        mid = m["id"]
        cur_total = int(m["total_stock"])
        end_stock = max(0, cur_total - imp_after.get(mid, 0) + sold_after.get(mid, 0) - st_after.get(mid, 0))
        i_qty = imp_in.get(mid, 0)
        s_qty = sold_in.get(mid, 0)
        adj_qty = st_in.get(mid, 0)
        start_stock = max(0, end_stock - i_qty + s_qty - adj_qty)
        xnt_detail.append({
            "sku": m["sku"],
            "name": m["name"],
            "category": m["category"],
            "unit": m["unit"],
            "opening_stock": start_stock,
            "imported_qty": i_qty,
            "sold_qty": s_qty,
            "stocktake_adj": adj_qty,
            "closing_stock": end_stock,
            "closing_value": round(cur_val_map.get(mid, 0.0)),
        })

    # Detailed Report 4: Staff Performance Report
    staff_master = {r["name"]: dict(r) for r in list_staff(conn)}
    staff_sales_map = {
        r["staff_name"]: dict(r)
        for r in conn.execute(
            """
            SELECT staff_name,
                   SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS sale_orders_count,
                   SUM(CASE WHEN status = 'cancelled' THEN 1 ELSE 0 END) AS cancelled_count,
                   COALESCE(SUM(CASE WHEN status = 'completed' THEN total_amount ELSE 0 END), 0) AS revenue,
                   COALESCE(SUM(CASE WHEN status = 'completed' THEN total_cost ELSE 0 END), 0) AS cogs
            FROM sale_orders
            WHERE DATE(sale_date) BETWEEN ? AND ?
            GROUP BY staff_name
            """,
            (start_date, end_date),
        ).fetchall()
    }
    staff_imp_map = {
        r["staff_name"]: dict(r)
        for r in conn.execute(
            """
            SELECT staff_name, COUNT(*) AS import_count, COALESCE(SUM(total_amount), 0) AS import_value
            FROM import_orders
            WHERE DATE(import_date) BETWEEN ? AND ?
            GROUP BY staff_name
            """,
            (start_date, end_date),
        ).fetchall()
    }
    staff_st_map = {
        r["staff_name"]: int(r["stocktake_count"])
        for r in conn.execute(
            """
            SELECT staff_name, COUNT(*) AS stocktake_count
            FROM stocktake_orders
            WHERE DATE(stocktake_date) BETWEEN ? AND ?
            GROUP BY staff_name
            """,
            (start_date, end_date),
        ).fetchall()
    }

    all_staff_names = list(staff_master.keys())
    for k in list(staff_sales_map.keys()) + list(staff_imp_map.keys()) + list(staff_st_map.keys()):
        if k and k not in all_staff_names:
            all_staff_names.append(k)

    staff_report = []
    for s_name in all_staff_names:
        meta = staff_master.get(s_name, {})
        sr = staff_sales_map.get(s_name, {})
        ir = staff_imp_map.get(s_name, {})
        cnt = int(sr.get("sale_orders_count") or 0)
        canc = int(sr.get("cancelled_count") or 0)
        s_rev = float(sr.get("revenue") or 0.0)
        s_cogs = float(sr.get("cogs") or 0.0)
        s_prof = s_rev - s_cogs
        comm_pct = float(meta.get("commission_pct") or 0.0)
        staff_report.append({
            "staff_name": s_name,
            "role": meta.get("role") or "Nhân viên",
            "commission_pct": comm_pct,
            "sale_orders_count": cnt,
            "cancelled_count": canc,
            "revenue": s_rev,
            "cogs": s_cogs,
            "gross_profit": s_prof,
            "margin_pct": round(s_prof / s_rev * 100.0, 1) if s_rev > 0 else 0.0,
            "aov": round(s_rev / cnt) if cnt > 0 else 0,
            "revenue_share_pct": round(s_rev / revenue * 100.0, 1) if revenue > 0 else 0.0,
            "estimated_commission": round(s_rev * comm_pct / 100.0),
            "import_count": int(ir.get("import_count") or 0),
            "import_value": float(ir.get("import_value") or 0.0),
            "stocktake_count": int(staff_st_map.get(s_name) or 0),
        })
    staff_report.sort(key=lambda x: x["revenue"], reverse=True)

    other_income_rows = conn.execute(
        """
        SELECT category, COUNT(*) AS cnt, COALESCE(SUM(amount), 0) AS total
        FROM cashbook_entries
        WHERE entry_type = 'receipt'
          AND category NOT IN ('Bán hàng', 'Thu nợ khách hàng')
          AND entry_date BETWEEN ? AND ?
        GROUP BY category
        ORDER BY total DESC, category ASC
        """,
        (start_date, end_date),
    ).fetchall()
    expense_rows = conn.execute(
        """
        SELECT category, COUNT(*) AS cnt, COALESCE(SUM(amount), 0) AS total
        FROM cashbook_entries
        WHERE entry_type = 'payment'
          AND category NOT IN ('Nhập hàng', 'Trả nợ NCC')
          AND entry_date BETWEEN ? AND ?
        GROUP BY category
        ORDER BY total DESC, category ASC
        """,
        (start_date, end_date),
    ).fetchall()
    stocktake_adj_row = conn.execute(
        """
        SELECT COALESCE(SUM(total_diff_value), 0) AS adj_value, COUNT(*) AS adj_count
        FROM stocktake_orders
        WHERE status = 'balanced' AND DATE(stocktake_date) BETWEEN ? AND ?
        """,
        (start_date, end_date),
    ).fetchone()

    other_income_breakdown = [
        {"category": r["category"], "count": int(r["cnt"]), "amount": round(float(r["total"]), 2)}
        for r in other_income_rows
    ]
    expense_breakdown = [
        {"category": r["category"], "count": int(r["cnt"]), "amount": round(float(r["total"]), 2)}
        for r in expense_rows
    ]
    other_income = round(sum(x["amount"] for x in other_income_breakdown), 2)
    operating_expenses = round(sum(x["amount"] for x in expense_breakdown), 2)
    stocktake_adj_value = round(float(stocktake_adj_row["adj_value"]) if stocktake_adj_row else 0.0, 2)
    stocktake_adj_count = int(stocktake_adj_row["adj_count"]) if stocktake_adj_row else 0

    net_profit = round(gross_profit + other_income - operating_expenses + stocktake_adj_value, 2)
    total_income_base = revenue + other_income
    net_margin_pct = round((net_profit / total_income_base * 100.0) if total_income_base > 0 else 0.0, 2)
    estimated_commission = round(sum(float(r["estimated_commission"]) for r in staff_report), 2)
    net_profit_after_commission = round(net_profit - estimated_commission, 2)

    net_profit_report = {
        "revenue": round(revenue, 2),
        "cogs": round(cogs, 2),
        "gross_profit": round(gross_profit, 2),
        "other_income": other_income,
        "operating_expenses": operating_expenses,
        "stocktake_adj_value": stocktake_adj_value,
        "stocktake_adj_count": stocktake_adj_count,
        "net_profit": net_profit,
        "net_margin_pct": net_margin_pct,
        "estimated_commission": estimated_commission,
        "net_profit_after_commission": net_profit_after_commission,
        "other_income_breakdown": other_income_breakdown,
        "expense_breakdown": expense_breakdown,
    }

    return {
        "period": {"start_date": start_date, "end_date": end_date},
        "summary": {
            "order_count": order_count,
            "revenue": revenue,
            "cogs": cogs,
            "gross_profit": gross_profit,
            "margin_pct": round(margin_pct, 2),
            "aov": round(aov, 0),
            "total_discount": float(summary_row["total_discount"]),
            "import_count": int(import_row["import_count"]),
            "import_value": float(import_row["import_value"]),
            "valid_units": int(inv_row["valid_units"]),
            "inventory_cost_value": float(inv_row["inventory_cost_value"]),
            "inventory_retail_value": float(inv_row["inventory_retail_value"]),
            "operating_expenses": operating_expenses,
            "net_profit": net_profit,
        },
        "daily_sales": [dict(r) for r in daily_rows],
        "expiry_alerts": expiry_alerts,
        "low_stock_alerts": low_stock_alerts,
        "sales_by_product_batch": sales_by_product_batch,
        "sale_orders_detail": [dict(r) for r in orders_detail_rows],
        "import_items_detail": import_items_detail,
        "import_totals": import_totals,
        "xnt_detail": xnt_detail,
        "staff_report": staff_report,
        "net_profit_report": net_profit_report,
    }


def export_report_csv(conn: sqlite3.Connection, report_type: str, start_date: str | None = None, end_date: str | None = None) -> bytes:
    data = get_reports(conn, start_date, end_date)
    buf = io.StringIO()
    writer = csv.writer(buf)

    if report_type == "inventory":
        writer.writerow(["Mã SKU", "Tên thuốc", "Hoạt chất", "Nhóm thuốc", "ĐVT", "Tồn khả dụng", "Định mức tối thiểu", "Giá nhập", "Giá bán", "Trạng thái"])
        for m in list_medicines_with_stock(conn):
            status_vn = {"ok": "Đủ hàng", "low": "Sắp hết", "out": "Hết hàng"}[m["stock_status"]]
            writer.writerow([
                m["sku"], m["name"], m["active_ingredient"], m["category"], m["unit"],
                m["valid_stock"], m["min_stock"], int(m["default_import_price"]), int(m["default_sale_price"]), status_vn,
            ])
    elif report_type == "sales_detail":
        writer.writerow(["Mã SKU", "Tên thuốc", "Nhóm thuốc", "Số lô", "ĐVT", "SL đã bán", "Đơn giá TB", "Doanh thu (VNĐ)", "Giá vốn (VNĐ)", "Lợi nhuận gộp (VNĐ)", "Biên LN (%)"])
        for r in data["sales_by_product_batch"]:
            writer.writerow([
                r["sku"], r["medicine_name"], r["category"], r["batch_no"], r["unit"],
                r["qty_sold"], int(r["avg_price"]), int(r["revenue"]), int(r["cogs"]), int(r["profit"]), r["margin_pct"],
            ])
    elif report_type == "imports_detail":
        writer.writerow(["Ngày nhập", "Mã phiếu", "Số HĐ VAT", "Nhà cung cấp", "Mã SKU", "Tên thuốc", "Số lô", "HSD", "SL nhập", "ĐV nhập", "SL quy đổi", "ĐVT chuẩn", "Đơn giá nhập", "CK (%)", "Tiền CK", "VAT (%)", "Tiền VAT", "Thành tiền"])
        for r in data["import_items_detail"]:
            writer.writerow([
                r["import_date"], r["code"], r["invoice_no"] or "", r["supplier_name"],
                r["sku"], r["medicine_name"], r["batch_no"], r["expiry_date"],
                r["import_qty"], r["import_unit"], r["quantity"], r["unit"],
                int(r["import_unit_price"]), r["discount_pct"], int(r["discount_amount"]),
                r["vat_pct"], int(r["vat_amount"]), int(r["subtotal"]),
            ])
    elif report_type == "xnt":
        writer.writerow(["Mã SKU", "Tên thuốc", "Nhóm thuốc", "ĐVT", "Tồn đầu kỳ", "Nhập trong kỳ", "Xuất bán trong kỳ", "Điều chỉnh kiểm kê", "Tồn cuối kỳ", "Giá trị tồn (VNĐ)"])
        for r in data["xnt_detail"]:
            writer.writerow([
                r["sku"], r["name"], r["category"], r["unit"],
                r["opening_stock"], r["imported_qty"], r["sold_qty"], r["stocktake_adj"],
                r["closing_stock"], int(r["closing_value"]),
            ])
    elif report_type == "staff":
        writer.writerow(["Nhân viên", "Chức vụ", "Số đơn bán", "Đơn hủy", "Doanh thu (VNĐ)", "Giá vốn (VNĐ)", "Lợi nhuận gộp (VNĐ)", "Biên LN (%)", "TB/đơn (VNĐ)", "Tỷ trọng DT (%)", "Hoa hồng dự tính (VNĐ)", "Số phiếu nhập", "Số phiếu kiểm kê"])
        for r in data["staff_report"]:
            writer.writerow([
                r["staff_name"], r["role"], r["sale_orders_count"], r["cancelled_count"],
                int(r["revenue"]), int(r["cogs"]), int(r["gross_profit"]), r["margin_pct"],
                int(r["aov"]), r["revenue_share_pct"], int(r["estimated_commission"]),
                r["import_count"], r["stocktake_count"],
            ])
    elif report_type == "net_profit":
        np_rep = data["net_profit_report"]
        writer.writerow(["Chỉ tiêu Kết quả kinh doanh (P&L)", "Giá trị (VNĐ)", "Ghi chú"])
        writer.writerow(["1. Doanh thu bán hàng thuần", int(np_rep["revenue"]), f"Kỳ {start_date} -> {end_date}"])
        writer.writerow(["2. Giá vốn hàng bán (COGS FEFO)", -int(np_rep["cogs"]), "Tính theo lô xuất bán"])
        writer.writerow(["3. Lợi nhuận gộp (1 - 2)", int(np_rep["gross_profit"]), f"Biên LN gộp {data['summary']['margin_pct']}%"])
        writer.writerow(["4. Thu nhập khác (ngoài bán hàng & thu nợ)", int(np_rep["other_income"]), "Từ Sổ quỹ Phiếu thu"])
        writer.writerow(["5. Chi phí vận hành (ngoài nhập hàng & trả nợ NCC)", -int(np_rep["operating_expenses"]), "Từ Sổ quỹ Phiếu chi"])
        writer.writerow(["6. Chênh lệch kiểm kê kho đã cân bằng", int(np_rep["stocktake_adj_value"]), f"{np_rep['stocktake_adj_count']} phiếu kiểm kê"])
        writer.writerow(["7. LỢI NHUẬN RÒNG (3 + 4 - 5 + 6)", int(np_rep["net_profit"]), f"Biên LN ròng {np_rep['net_margin_pct']}%"])
        writer.writerow(["8. Hoa hồng nhân viên dự tính (tham khảo)", -int(np_rep["estimated_commission"]), "Tính theo % hoa hồng nhân viên"])
        writer.writerow(["9. Lợi nhuận ròng sau hoa hồng (tham khảo)", int(np_rep["net_profit_after_commission"]), "Chỉ tiêu tham khảo quản trị"])
        writer.writerow([])
        writer.writerow(["Loại giao dịch", "Hạng mục thu/chi", "Số phiếu", "Số tiền (VNĐ)"])
        for row in np_rep["other_income_breakdown"]:
            writer.writerow(["Thu nhập khác (+)", row["category"], row["count"], int(row["amount"])])
        for row in np_rep["expense_breakdown"]:
            writer.writerow(["Chi phí vận hành (-)", row["category"], row["count"], int(row["amount"])])
    else:
        writer.writerow(["Ngày", "Số đơn hàng", "Doanh thu (VNĐ)", "Giá vốn (VNĐ)", "Lợi nhuận gộp (VNĐ)"])
        for d in data["daily_sales"]:
            writer.writerow([d["day"], d["orders"], int(d["revenue"]), int(d["cogs"]), int(d["profit"])])

    return ("\ufeff" + buf.getvalue()).encode("utf-8")


# ==============================================================================
# 4. PHÂN TÍCH KINH DOANH (BUSINESS ANALYTICS)
# ==============================================================================

def get_analytics(conn: sqlite3.Connection, days: int = 30) -> dict[str, Any]:
    today_d = _today()
    start_date = (today_d - timedelta(days=days)).strftime("%Y-%m-%d")

    # 1. Chronological daily trend
    trend_rows = conn.execute(
        """
        SELECT DATE(sale_date) AS day,
               COALESCE(SUM(total_amount), 0) AS revenue,
               COALESCE(SUM(total_amount - total_cost), 0) AS profit,
               COUNT(*) AS orders
        FROM sale_orders
        WHERE status = 'completed' AND DATE(sale_date) >= ?
        GROUP BY DATE(sale_date)
        ORDER BY day ASC
        """,
        (start_date,),
    ).fetchall()

    # 2. Category breakdown
    cat_rows = conn.execute(
        """
        SELECT m.category,
               COALESCE(SUM(si.subtotal), 0) AS revenue,
               COALESCE(SUM(si.subtotal - si.cost_price * si.quantity), 0) AS profit,
               COALESCE(SUM(si.quantity), 0) AS units_sold
        FROM sale_items si
        JOIN sale_orders so ON so.id = si.sale_order_id
        JOIN medicines m ON m.id = si.medicine_id
        WHERE so.status = 'completed' AND DATE(so.sale_date) >= ?
        GROUP BY m.category
        ORDER BY revenue DESC
        """,
        (start_date,),
    ).fetchall()
    total_cat_rev = sum(r["revenue"] for r in cat_rows) or 1.0
    categories = [
        {
            "category": r["category"],
            "revenue": float(r["revenue"]),
            "profit": float(r["profit"]),
            "units_sold": int(r["units_sold"]),
            "share_pct": round(r["revenue"] / total_cat_rev * 100.0, 1),
        }
        for r in cat_rows
    ]

    # 3. ABC Product Performance & Top Sellers
    prod_rows = conn.execute(
        """
        SELECT m.id, m.sku, m.name, m.category, m.unit,
               COALESCE(SUM(CASE WHEN so.status = 'completed' AND DATE(so.sale_date) >= ? THEN si.quantity ELSE 0 END), 0) AS qty_sold,
               COALESCE(SUM(CASE WHEN so.status = 'completed' AND DATE(so.sale_date) >= ? THEN si.subtotal ELSE 0 END), 0) AS revenue,
               COALESCE(SUM(CASE WHEN so.status = 'completed' AND DATE(so.sale_date) >= ? THEN si.subtotal - si.cost_price * si.quantity ELSE 0 END), 0) AS profit
        FROM medicines m
        LEFT JOIN sale_items si ON si.medicine_id = m.id
        LEFT JOIN sale_orders so ON so.id = si.sale_order_id
        GROUP BY m.id
        ORDER BY revenue DESC, qty_sold DESC
        """,
        (start_date, start_date, start_date),
    ).fetchall()

    total_prod_rev = sum(r["revenue"] for r in prod_rows) or 1.0
    cum_rev = 0.0
    meds_stock = {m["id"]: m for m in list_medicines_with_stock(conn)}
    abc_products: list[dict[str, Any]] = []
    reorder_suggestions: list[dict[str, Any]] = []

    for r in prod_rows:
        rev = float(r["revenue"])
        prof = float(r["profit"])
        cum_rev += rev
        cum_pct = cum_rev / total_prod_rev * 100.0
        if rev == 0:
            abc_class = "C"
        elif cum_pct <= 80.0:
            abc_class = "A"
        elif cum_pct <= 95.0:
            abc_class = "B"
        else:
            abc_class = "C"

        stock_info = meds_stock.get(r["id"], {})
        valid_stock = int(stock_info.get("valid_stock", 0))
        min_stock = int(stock_info.get("min_stock", 10))
        daily_rate = r["qty_sold"] / max(days, 1)
        days_of_supply = round(valid_stock / daily_rate, 1) if daily_rate > 0 else 999.0

        item = {
            "id": r["id"],
            "sku": r["sku"],
            "name": r["name"],
            "category": r["category"],
            "unit": r["unit"],
            "qty_sold": int(r["qty_sold"]),
            "revenue": rev,
            "profit": prof,
            "margin_pct": round((prof / rev * 100.0), 1) if rev > 0 else 0.0,
            "abc_class": abc_class,
            "valid_stock": valid_stock,
            "days_of_supply": days_of_supply,
        }
        abc_products.append(item)

        target_qty = max(min_stock * 2, int(round(daily_rate * 30)))
        if valid_stock <= min_stock or (daily_rate > 0 and days_of_supply < 14):
            suggested_qty = max(min_stock, target_qty - valid_stock)
            reorder_suggestions.append({
                **item,
                "daily_rate": round(daily_rate, 2),
                "suggested_qty": suggested_qty,
                "reason": "Dưới định mức tồn" if valid_stock <= min_stock else f"Chỉ đủ bán {days_of_supply} ngày",
            })

    # 4. Slow movers (stock > 0 and qty_sold <= 1)
    slow_movers = [p for p in abc_products if p["valid_stock"] > 0 and p["qty_sold"] <= 2]
    slow_movers.sort(key=lambda x: x["valid_stock"], reverse=True)

    # 5. Peak hours & Payment methods
    hour_rows = conn.execute(
        """
        SELECT CAST(strftime('%H', sale_date) AS INTEGER) AS hour,
               COUNT(*) AS orders,
               COALESCE(SUM(total_amount), 0) AS revenue
        FROM sale_orders
        WHERE status = 'completed' AND DATE(sale_date) >= ?
        GROUP BY hour
        ORDER BY hour ASC
        """,
        (start_date,),
    ).fetchall()

    pay_rows = conn.execute(
        """
        SELECT payment_method, COUNT(*) AS orders, COALESCE(SUM(total_amount), 0) AS revenue
        FROM sale_orders
        WHERE status = 'completed' AND DATE(sale_date) >= ?
        GROUP BY payment_method
        ORDER BY revenue DESC
        """,
        (start_date,),
    ).fetchall()

    return {
        "days": days,
        "daily_trend": [dict(r) for r in trend_rows],
        "categories": categories,
        "top_products": abc_products[:10],
        "abc_summary": {
            "A": sum(1 for p in abc_products if p["abc_class"] == "A"),
            "B": sum(1 for p in abc_products if p["abc_class"] == "B"),
            "C": sum(1 for p in abc_products if p["abc_class"] == "C"),
        },
        "slow_movers": slow_movers[:8],
        "reorder_suggestions": reorder_suggestions[:10],
        "peak_hours": [dict(r) for r in hour_rows],
        "payment_methods": [dict(r) for r in pay_rows],
    }


# ==============================================================================
# 5. CHĂM SÓC KHÁCH HÀNG TỰ ĐỘNG (AUTOMATED CRM)
# ==============================================================================

def list_customers(conn: sqlite3.Connection, search: str = "") -> list[dict[str, Any]]:
    q = f"%{search.strip().lower()}%"
    rows = conn.execute(
        """
        SELECT * FROM customers
        WHERE (? = '%%' OR LOWER(name) LIKE ? OR LOWER(phone) LIKE ? OR LOWER(COALESCE(health_note, '')) LIKE ?)
        ORDER BY total_spent DESC, id DESC
        """,
        (q, q, q, q),
    ).fetchall()
    return [dict(r) for r in rows]


def create_customer(conn: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
    name = (data.get("name") or "").strip()
    phone = (data.get("phone") or "").strip()
    if not name or not phone:
        raise ValueError("Tên khách hàng và số điện thoại không được để trống.")
    existing = conn.execute("SELECT id FROM customers WHERE phone = ?", (phone,)).fetchone()
    if existing:
        raise ValueError(f"Số điện thoại {phone} đã tồn tại trong hệ thống.")
    cur = conn.execute(
        """INSERT INTO customers (name, phone, birthday, gender, health_note, points, tier, created_at)
           VALUES (?, ?, ?, ?, ?, 0, 'Thành viên', ?)""",
        (
            name,
            phone,
            (data.get("birthday") or "").strip() or None,
            (data.get("gender") or "Nữ").strip(),
            (data.get("health_note") or "").strip(),
            _now_str(),
        ),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM customers WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


def _render_template(template: str, customer: sqlite3.Row, med_name: str = "", days: int = 0) -> str:
    msg = template.replace("{ten_kh}", customer["name"])
    msg = msg.replace("{ten_thuoc}", med_name or "đơn thuốc của bạn")
    msg = msg.replace("{diem}", f"{customer['points']:,}".replace(",", "."))
    msg = msg.replace("{so_ngay}", str(days))
    return msg


def run_crm_automation(conn: sqlite3.Connection) -> dict[str, Any]:
    """Scan all active CRM rules and generate personalized automated care logs."""
    today_d = _today()
    today_str = today_d.strftime("%Y-%m-%d")
    now_str = _now_str()
    rules = conn.execute("SELECT * FROM crm_rules WHERE is_active = 1").fetchall()
    created_count = 0

    for rule in rules:
        t_type = rule["trigger_type"]
        delay = int(rule["delay_days"])

        if t_type == "after_purchase_rx":
            target_date = (today_d - timedelta(days=delay)).strftime("%Y-%m-%d")
            orders = conn.execute(
                """
                SELECT DISTINCT so.id AS order_id, so.code, so.customer_id, so.sale_date,
                       GROUP_CONCAT(DISTINCT si.medicine_name) AS meds
                FROM sale_orders so
                JOIN sale_items si ON si.sale_order_id = so.id
                JOIN medicines m ON m.id = si.medicine_id
                WHERE so.status = 'completed'
                  AND so.customer_id IS NOT NULL
                  AND DATE(so.sale_date) <= ?
                  AND DATE(so.sale_date) >= ?
                  AND (m.is_rx = 1 OR m.category IN ('Kháng sinh', 'Giảm đau - Hạ sốt', 'Dị ứng - Hô hấp'))
                GROUP BY so.id
                """,
                (target_date, (today_d - timedelta(days=delay + 7)).strftime("%Y-%m-%d")),
            ).fetchall()

            for o in orders:
                cust = conn.execute("SELECT * FROM customers WHERE id = ?", (o["customer_id"],)).fetchone()
                if not cust:
                    continue
                sale_d = datetime.strptime(o["sale_date"][:10], "%Y-%m-%d").date()
                days_passed = (today_d - sale_d).days
                msg = _render_template(rule["template"], cust, o["meds"], days_passed)
                cur = conn.execute(
                    """INSERT OR IGNORE INTO crm_logs (
                        customer_id, rule_id, sale_order_id, trigger_ref, channel,
                        message, status, scheduled_date, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?)""",
                    (cust["id"], rule["id"], o["order_id"], f"order-{o['order_id']}", rule["channel"], msg, today_str, now_str),
                )
                created_count += cur.rowcount

        elif t_type == "refill_due":
            chronic_orders = conn.execute(
                """
                SELECT so.id AS order_id, so.customer_id, so.sale_date,
                       m.name AS med_name, m.default_days_supply
                FROM sale_orders so
                JOIN sale_items si ON si.sale_order_id = so.id
                JOIN medicines m ON m.id = si.medicine_id
                WHERE so.status = 'completed'
                  AND so.customer_id IS NOT NULL
                  AND m.is_chronic = 1
                ORDER BY so.sale_date DESC
                """
            ).fetchall()

            seen_cust_med: set[tuple[int, str]] = set()
            for o in chronic_orders:
                key = (o["customer_id"], o["med_name"])
                if key in seen_cust_med:
                    continue
                seen_cust_med.add(key)
                sale_d = datetime.strptime(o["sale_date"][:10], "%Y-%m-%d").date()
                days_passed = (today_d - sale_d).days
                threshold = max(delay, int(o["default_days_supply"]) - 5)
                if days_passed >= threshold:
                    cust = conn.execute("SELECT * FROM customers WHERE id = ?", (o["customer_id"],)).fetchone()
                    if not cust:
                        continue
                    msg = _render_template(rule["template"], cust, o["med_name"], days_passed)
                    cur = conn.execute(
                        """INSERT OR IGNORE INTO crm_logs (
                            customer_id, rule_id, sale_order_id, trigger_ref, channel,
                            message, status, scheduled_date, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?)""",
                        (cust["id"], rule["id"], o["order_id"], f"refill-{o['order_id']}-{o['med_name']}", rule["channel"], msg, today_str, now_str),
                    )
                    created_count += cur.rowcount

        elif t_type == "birthday":
            customers = conn.execute("SELECT * FROM customers WHERE birthday IS NOT NULL AND birthday != ''").fetchall()
            for cust in customers:
                try:
                    b_parts = cust["birthday"].split("-")
                    b_this_year = date(today_d.year, int(b_parts[1]), int(b_parts[2]))
                except (ValueError, IndexError):
                    continue
                diff = (b_this_year - today_d).days
                if 0 <= diff <= 3:
                    msg = _render_template(rule["template"], cust)
                    cur = conn.execute(
                        """INSERT OR IGNORE INTO crm_logs (
                            customer_id, rule_id, sale_order_id, trigger_ref, channel,
                            message, status, scheduled_date, created_at
                        ) VALUES (?, ?, NULL, ?, ?, ?, 'pending', ?, ?)""",
                        (cust["id"], rule["id"], f"bday-{today_d.year}", rule["channel"], msg, today_str, now_str),
                    )
                    created_count += cur.rowcount

        elif t_type == "inactive_customer":
            customers = conn.execute("SELECT * FROM customers WHERE last_purchase_at IS NOT NULL").fetchall()
            for cust in customers:
                last_d = datetime.strptime(cust["last_purchase_at"][:10], "%Y-%m-%d").date()
                days_inactive = (today_d - last_d).days
                if days_inactive >= delay:
                    msg = _render_template(rule["template"], cust, days=days_inactive)
                    cycle = today_d.strftime("%Y-%m")
                    cur = conn.execute(
                        """INSERT OR IGNORE INTO crm_logs (
                            customer_id, rule_id, sale_order_id, trigger_ref, channel,
                            message, status, scheduled_date, created_at
                        ) VALUES (?, ?, NULL, ?, ?, ?, 'pending', ?, ?)""",
                        (cust["id"], rule["id"], f"inactive-{cycle}", rule["channel"], msg, today_str, now_str),
                    )
                    created_count += cur.rowcount

    conn.commit()
    return {"created_tasks": created_count, "ran_at": now_str}


def get_crm_dashboard(conn: sqlite3.Connection) -> dict[str, Any]:
    rules = [dict(r) for r in conn.execute("SELECT * FROM crm_rules WHERE trigger_type != 'manual' ORDER BY id ASC").fetchall()]
    logs = [
        dict(r)
        for r in conn.execute(
            """
            SELECT l.*, c.name AS customer_name, c.phone AS customer_phone, c.tier, c.points,
                   r.name AS rule_name, r.trigger_type
            FROM crm_logs l
            JOIN customers c ON c.id = l.customer_id
            JOIN crm_rules r ON r.id = l.rule_id
            ORDER BY CASE l.status WHEN 'pending' THEN 0 WHEN 'sent' THEN 1 ELSE 2 END, l.id DESC
            LIMIT 100
            """
        ).fetchall()
    ]
    customers = list_customers(conn)
    stats = {
        "total_customers": len(customers),
        "vip_gold_count": sum(1 for c in customers if c["tier"] in ("VIP", "Vàng")),
        "pending_tasks": sum(1 for l in logs if l["status"] == "pending"),
        "sent_tasks": sum(1 for l in logs if l["status"] in ("sent", "replied")),
        "active_rules": sum(1 for r in rules if r["is_active"] == 1),
    }
    return {"stats": stats, "rules": rules, "logs": logs, "customers": customers}


def update_crm_rule(conn: sqlite3.Connection, rule_id: int, data: dict[str, Any]) -> dict[str, Any]:
    existing = conn.execute("SELECT * FROM crm_rules WHERE id = ?", (rule_id,)).fetchone()
    if not existing:
        raise ValueError("Không tìm thấy kịch bản chăm sóc.")

    is_active = int(data.get("is_active", existing["is_active"]))
    delay_days = int(data.get("delay_days", existing["delay_days"]))
    template = (data.get("template") if data.get("template") is not None else existing["template"]).strip()
    channel = (data.get("channel") if data.get("channel") is not None else existing["channel"]).strip()

    conn.execute(
        "UPDATE crm_rules SET is_active = ?, delay_days = ?, template = ?, channel = ? WHERE id = ?",
        (is_active, delay_days, template, channel, rule_id),
    )
    conn.commit()
    return dict(conn.execute("SELECT * FROM crm_rules WHERE id = ?", (rule_id,)).fetchone())


def update_crm_log_status(conn: sqlite3.Connection, log_id: int, status: str, reply: str = "") -> dict[str, Any]:
    if status not in ("pending", "sent", "replied", "skipped"):
        raise ValueError("Trạng thái không hợp lệ.")
    sent_at = _now_str() if status in ("sent", "replied") else None
    conn.execute(
        "UPDATE crm_logs SET status = ?, sent_at = COALESCE(?, sent_at), customer_reply = ? WHERE id = ?",
        (status, sent_at, reply.strip(), log_id),
    )
    conn.commit()
    row = conn.execute(
        """
        SELECT l.*, c.name AS customer_name, c.phone AS customer_phone, c.tier, c.points,
               r.name AS rule_name, r.trigger_type
        FROM crm_logs l
        JOIN customers c ON c.id = l.customer_id
        JOIN crm_rules r ON r.id = l.rule_id
        WHERE l.id = ?
        """,
        (log_id,),
    ).fetchone()
    if not row:
        raise ValueError("Không tìm thấy nhiệm vụ chăm sóc.")
    return dict(row)


def send_all_pending_crm(conn: sqlite3.Connection) -> int:
    now_str = _now_str()
    cur = conn.execute(
        "UPDATE crm_logs SET status = 'sent', sent_at = ? WHERE status = 'pending'",
        (now_str,),
    )
    conn.commit()
    return cur.rowcount


def create_test_crm_message(
    conn: sqlite3.Connection, customer_id: int, custom_message: str = "", mark_sent: bool = False
) -> dict[str, Any]:
    cust = conn.execute("SELECT * FROM customers WHERE id = ?", (customer_id,)).fetchone()
    if not cust:
        raise ValueError("Không tìm thấy khách hàng.")

    cfg = get_store_settings(conn)
    zalo_disp = cfg["hotline"]
    ph_name = cfg["pharmacy_name"]
    conn.execute(
        """INSERT OR IGNORE INTO crm_rules (
            rule_key, name, trigger_type, delay_days, is_active, channel, template, description
        ) VALUES (
            'manual_cskh',
            'Tin nhắn CSKH / Chạy thử',
            'manual',
            0,
            0,
            ?,
            ?,
            'Gửi tin nhắn CSKH trực tiếp hoặc chạy thử cho từng khách hàng.'
        )""",
        (
            f"Zalo ({zalo_disp})",
            f"Chào anh/chị {{ten_kh}}, đây là tin nhắn chăm sóc khách hàng từ {ph_name} (Zalo CSKH: {zalo_disp}). Chúc anh/chị nhiều sức khỏe ạ!",
        ),
    )
    rule = conn.execute("SELECT * FROM crm_rules WHERE rule_key = 'manual_cskh'").fetchone()

    msg = (custom_message or "").strip()
    if not msg:
        msg = _render_template(rule["template"], cust)

    now_str = _now_str()
    today_str = _today().strftime("%Y-%m-%d")
    ref = f"test-{int(datetime.now().timestamp() * 1000)}"
    status = "sent" if mark_sent else "pending"
    sent_at = now_str if mark_sent else None

    cur = conn.execute(
        """INSERT INTO crm_logs (
            customer_id, rule_id, sale_order_id, trigger_ref, channel,
            message, status, scheduled_date, sent_at, created_at
        ) VALUES (?, ?, NULL, ?, ?, ?, ?, ?, ?, ?)""",
        (cust["id"], rule["id"], ref, rule["channel"], msg, status, today_str, sent_at, now_str),
    )
    conn.commit()
    row = conn.execute(
        """
        SELECT l.*, c.name AS customer_name, c.phone AS customer_phone, c.tier, c.points,
               r.name AS rule_name, r.trigger_type
        FROM crm_logs l
        JOIN customers c ON c.id = l.customer_id
        JOIN crm_rules r ON r.id = l.rule_id
        WHERE l.id = ?
        """,
        (cur.lastrowid,),
    ).fetchone()
    return dict(row)


# ==============================================================================
# TỔNG QUAN DASHBOARD (OVERVIEW)
# ==============================================================================

def get_overview(conn: sqlite3.Connection) -> dict[str, Any]:
    today_d = _today()
    today_str = today_d.strftime("%Y-%m-%d")
    today_sales = conn.execute(
        """
        SELECT COUNT(*) AS orders,
               COALESCE(SUM(total_amount), 0) AS revenue,
               COALESCE(SUM(total_amount - total_cost), 0) AS profit
        FROM sale_orders
        WHERE status = 'completed' AND DATE(sale_date) = ?
        """,
        (today_str,),
    ).fetchone()

    month_start = today_d.replace(day=1)
    month_start_str = month_start.strftime("%Y-%m-%d")
    prev_month_end = month_start - timedelta(days=1)
    prev_month_start = prev_month_end.replace(day=1)

    prev_rev = float(
        conn.execute(
            """
            SELECT COALESCE(SUM(total_amount), 0)
            FROM sale_orders
            WHERE status = 'completed' AND DATE(sale_date) BETWEEN ? AND ?
            """,
            (prev_month_start.strftime("%Y-%m-%d"), prev_month_end.strftime("%Y-%m-%d")),
        ).fetchone()[0]
    )

    month_rows = conn.execute(
        """
        SELECT DATE(sale_date) AS day,
               COUNT(*) AS orders,
               COALESCE(SUM(total_amount), 0) AS revenue,
               COALESCE(SUM(total_amount - total_cost), 0) AS profit
        FROM sale_orders
        WHERE status = 'completed' AND DATE(sale_date) BETWEEN ? AND ?
        GROUP BY DATE(sale_date)
        ORDER BY day ASC
        """,
        (month_start_str, today_str),
    ).fetchall()
    by_day = {r["day"]: dict(r) for r in month_rows}

    daily_series: list[dict[str, Any]] = []
    cum_rev = 0.0
    cum_prof = 0.0
    month_orders = 0
    for d_num in range(1, today_d.day + 1):
        d_str = today_d.replace(day=d_num).strftime("%Y-%m-%d")
        rec = by_day.get(d_str)
        orders = int(rec["orders"]) if rec else 0
        rev = float(rec["revenue"]) if rec else 0.0
        prof = float(rec["profit"]) if rec else 0.0
        cum_rev += rev
        cum_prof += prof
        month_orders += orders
        daily_series.append({
            "day": d_str,
            "day_num": d_num,
            "orders": orders,
            "revenue": rev,
            "profit": prof,
            "cum_revenue": cum_rev,
            "cum_profit": cum_prof,
        })

    growth_pct = round((cum_rev - prev_rev) / prev_rev * 100.0, 1) if prev_rev > 0 else None

    year_str = today_d.strftime("%Y")
    year_rows = conn.execute(
        """
        SELECT CAST(STRFTIME('%m', sale_date) AS INTEGER) AS m_num,
               COUNT(*) AS orders,
               COALESCE(SUM(total_amount), 0) AS revenue,
               COALESCE(SUM(total_amount - total_cost), 0) AS profit
        FROM sale_orders
        WHERE status = 'completed' AND STRFTIME('%Y', sale_date) = ?
        GROUP BY STRFTIME('%m', sale_date)
        ORDER BY m_num ASC
        """,
        (year_str,),
    ).fetchall()
    by_month = {int(r["m_num"]): dict(r) for r in year_rows}
    monthly_series: list[dict[str, Any]] = []
    year_rev = 0.0
    year_prof = 0.0
    year_orders = 0
    for m_idx in range(1, 13):
        rec = by_month.get(m_idx)
        orders = int(rec["orders"]) if rec else 0
        rev = float(rec["revenue"]) if rec else 0.0
        prof = float(rec["profit"]) if rec else 0.0
        year_rev += rev
        year_prof += prof
        year_orders += orders
        monthly_series.append({
            "month": f"{year_str}-{m_idx:02d}",
            "month_num": m_idx,
            "label": f"T{m_idx}",
            "orders": orders,
            "revenue": rev,
            "profit": prof,
        })

    batches = list_batches(conn, only_available=True)
    expiring_soon = [b for b in batches if b["days_left"] <= 60]
    meds = list_medicines_with_stock(conn)
    low_stock = [m for m in meds if m["stock_status"] in ("out", "low")]
    pending_crm = conn.execute("SELECT COUNT(*) FROM crm_logs WHERE status = 'pending'").fetchone()[0]
    cust_debt_orders = conn.execute("SELECT COUNT(*) FROM sale_orders WHERE status = 'completed' AND debt_amount > 0").fetchone()[0]
    sup_debt_orders = conn.execute("SELECT COUNT(*) FROM import_orders WHERE debt_amount > 0").fetchone()[0]

    return {
        "today": {
            "orders": int(today_sales["orders"]),
            "revenue": float(today_sales["revenue"]),
            "profit": float(today_sales["profit"]),
        },
        "month_growth": {
            "month_label": today_d.strftime("%m/%Y"),
            "revenue": cum_rev,
            "profit": cum_prof,
            "orders": month_orders,
            "prev_month_revenue": prev_rev,
            "growth_pct": growth_pct,
            "daily": daily_series,
        },
        "year_growth": {
            "year_label": year_str,
            "current_month_num": today_d.month,
            "revenue": year_rev,
            "profit": year_prof,
            "orders": year_orders,
            "monthly": monthly_series,
        },
        "alerts": {
            "expiring_count": len(expiring_soon),
            "low_stock_count": len(low_stock),
            "pending_crm_count": int(pending_crm),
            "open_debt_count": int(cust_debt_orders + sup_debt_orders),
            "expiring_items": expiring_soon[:5],
            "low_stock_items": low_stock[:5],
        },
        "recent_orders": list_sale_orders(conn, limit=5),
    }


# ==============================================================================
# 6. QUẢN LÝ CÔNG NỢ & SỔ QUỸ THU - CHI (FINANCE & DEBT)
# ==============================================================================

def get_finance_overview(
    conn: sqlite3.Connection,
    start_date: str | None = None,
    end_date: str | None = None,
    entry_type: str = "",
    search: str = "",
    category: str = "",
    payment_method: str = "",
    staff_name: str = "",
) -> dict[str, Any]:
    today_d = _today()
    if not end_date:
        end_date = today_d.strftime("%Y-%m-%d")
    if not start_date:
        start_date = (today_d - timedelta(days=30)).strftime("%Y-%m-%d")

    where: list[str] = ["entry_date BETWEEN ? AND ?"]
    params: list[Any] = [start_date, end_date]
    if entry_type in ("receipt", "payment"):
        where.append("entry_type = ?")
        params.append(entry_type)
    if (category or "").strip():
        where.append("category = ?")
        params.append(category.strip())
    if (payment_method or "").strip():
        pm_val = payment_method.strip()
        if pm_val == "Chuyển khoản":
            where.append("payment_method LIKE 'Chuyển khoản%'")
        else:
            where.append("payment_method = ?")
            params.append(pm_val)
    if (staff_name or "").strip():
        where.append("staff_name = ?")
        params.append(staff_name.strip())
    raw_q = (search or "").strip().lower()
    if raw_q:
        q = f"%{raw_q}%"
        where.append("(LOWER(code) LIKE ? OR LOWER(category) LIKE ? OR LOWER(COALESCE(target_name, '')) LIKE ? OR LOWER(COALESCE(note, '')) LIKE ?)")
        params.extend([q, q, q, q])

    entries = [
        dict(r)
        for r in conn.execute(
            f"SELECT * FROM cashbook_entries WHERE {' AND '.join(where)} ORDER BY entry_date DESC, id DESC LIMIT 300",
            tuple(params),
        ).fetchall()
    ]
    categories_in_db = [
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT category FROM cashbook_entries WHERE TRIM(COALESCE(category, '')) != '' ORDER BY category ASC"
        ).fetchall()
    ]

    period_sum = conn.execute(
        """
        SELECT
            COALESCE(SUM(CASE WHEN entry_type = 'receipt' THEN amount ELSE 0 END), 0) AS total_receipts,
            COALESCE(SUM(CASE WHEN entry_type = 'payment' THEN amount ELSE 0 END), 0) AS total_payments,
            COALESCE(SUM(CASE WHEN entry_type = 'receipt' AND payment_method = 'Tiền mặt' THEN amount WHEN entry_type = 'payment' AND payment_method = 'Tiền mặt' THEN -amount ELSE 0 END), 0) AS cash_balance,
            COALESCE(SUM(CASE WHEN entry_type = 'receipt' AND payment_method != 'Tiền mặt' THEN amount WHEN entry_type = 'payment' AND payment_method != 'Tiền mặt' THEN -amount ELSE 0 END), 0) AS bank_balance
        FROM cashbook_entries
        WHERE entry_date BETWEEN ? AND ?
        """,
        (start_date, end_date),
    ).fetchone()

    cust_debts = [
        dict(r)
        for r in conn.execute(
            """
            SELECT so.customer_id,
                   COALESCE(c.name, so.customer_name) AS customer_name,
                   COALESCE(c.phone, so.customer_phone) AS customer_phone,
                   COUNT(*) AS unpaid_orders_count,
                   COALESCE(SUM(so.total_amount), 0) AS total_amount,
                   COALESCE(SUM(so.paid_amount), 0) AS paid_amount,
                   COALESCE(SUM(so.debt_amount), 0) AS debt_amount,
                   MAX(so.sale_date) AS last_sale_date
            FROM sale_orders so
            LEFT JOIN customers c ON c.id = so.customer_id
            WHERE so.status = 'completed' AND so.debt_amount > 0
            GROUP BY so.customer_id, COALESCE(c.name, so.customer_name)
            ORDER BY debt_amount DESC
            """
        ).fetchall()
    ]
    unpaid_sale_orders = [
        dict(r)
        for r in conn.execute(
            """
            SELECT so.id, so.code, so.customer_id, so.customer_name, so.customer_phone,
                   so.sale_date, so.total_amount, so.paid_amount, so.debt_amount, so.staff_name
            FROM sale_orders so
            WHERE so.status = 'completed' AND so.debt_amount > 0
            ORDER BY so.id ASC
            """
        ).fetchall()
    ]

    sup_debts = [
        dict(r)
        for r in conn.execute(
            """
            SELECT io.supplier_id,
                   COALESCE(s.name, 'Nhà cung cấp lẻ') AS supplier_name,
                   COALESCE(s.rep_name, '') AS rep_name,
                   COALESCE(s.rep_phone, s.phone, '') AS rep_phone,
                   COUNT(*) AS unpaid_imports_count,
                   COALESCE(SUM(io.total_amount), 0) AS total_amount,
                   COALESCE(SUM(io.paid_amount), 0) AS paid_amount,
                   COALESCE(SUM(io.debt_amount), 0) AS debt_amount,
                   MAX(io.import_date) AS last_import_date
            FROM import_orders io
            LEFT JOIN suppliers s ON s.id = io.supplier_id
            WHERE io.debt_amount > 0
            GROUP BY io.supplier_id, COALESCE(s.name, 'Nhà cung cấp lẻ')
            ORDER BY debt_amount DESC
            """
        ).fetchall()
    ]
    unpaid_import_orders = [
        dict(r)
        for r in conn.execute(
            """
            SELECT io.id, io.code, io.supplier_id, COALESCE(s.name, 'Nhà cung cấp lẻ') AS supplier_name,
                   io.invoice_no, io.import_date, io.total_amount, io.paid_amount, io.debt_amount, io.staff_name
            FROM import_orders io
            LEFT JOIN suppliers s ON s.id = io.supplier_id
            WHERE io.debt_amount > 0
            ORDER BY io.id ASC
            """
        ).fetchall()
    ]

    total_receipts = float(period_sum["total_receipts"])
    total_payments = float(period_sum["total_payments"])
    total_cust_debt = round(sum(float(d["debt_amount"]) for d in cust_debts), 2)
    total_sup_debt = round(sum(float(d["debt_amount"]) for d in sup_debts), 2)
    filtered_receipts = round(sum(float(e["amount"]) for e in entries if e["entry_type"] == "receipt"), 2)
    filtered_payments = round(sum(float(e["amount"]) for e in entries if e["entry_type"] == "payment"), 2)

    return {
        "period": {"start_date": start_date, "end_date": end_date},
        "summary": {
            "total_receipts": total_receipts,
            "total_payments": total_payments,
            "net_cashflow": round(total_receipts - total_payments, 2),
            "cash_balance": float(period_sum["cash_balance"]),
            "bank_balance": float(period_sum["bank_balance"]),
            "total_customer_debt": total_cust_debt,
            "total_supplier_debt": total_sup_debt,
            "customer_debt_count": len(cust_debts),
            "supplier_debt_count": len(sup_debts),
        },
        "filtered_summary": {
            "count": len(entries),
            "receipts": filtered_receipts,
            "payments": filtered_payments,
            "net": round(filtered_receipts - filtered_payments, 2),
        },
        "categories": categories_in_db,
        "entries": entries,
        "customer_debts": cust_debts,
        "unpaid_sale_orders": unpaid_sale_orders,
        "supplier_debts": sup_debts,
        "unpaid_import_orders": unpaid_import_orders,
    }


def create_cashbook_entry(conn: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
    entry_type = (data.get("entry_type") or "").strip()
    if entry_type not in ("receipt", "payment"):
        raise ValueError("Loại phiếu phải là 'receipt' (Phiếu thu) hoặc 'payment' (Phiếu chi).")
    amount = float(data.get("amount") or 0)
    if amount <= 0:
        raise ValueError("Số tiền thu/chi phải lớn hơn 0.")
    category = (data.get("category") or ("Thu khác" if entry_type == "receipt" else "Chi khác")).strip()
    try:
        conn.execute("BEGIN")
        eid = _insert_cashbook_entry(
            conn,
            entry_type=entry_type,
            category=category,
            amount=amount,
            payment_method=(data.get("payment_method") or "Tiền mặt").strip(),
            entry_date=data.get("entry_date") or _today().strftime("%Y-%m-%d"),
            staff_name=(data.get("staff_name") or "Trần Thơm").strip(),
            target_type=data.get("target_type") or "other",
            target_id=int(data["target_id"]) if data.get("target_id") else None,
            target_name=(data.get("target_name") or "Quỹ nhà thuốc").strip(),
            note=(data.get("note") or "").strip(),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return dict(conn.execute("SELECT * FROM cashbook_entries WHERE id = ?", (eid,)).fetchone())


def settle_customer_debt(conn: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
    customer_id = int(data["customer_id"]) if data.get("customer_id") else None
    sale_order_id = int(data["sale_order_id"]) if data.get("sale_order_id") else None
    amount = float(data.get("amount") or 0)
    if amount <= 0:
        raise ValueError("Số tiền thu nợ phải lớn hơn 0.")
    if not customer_id and not sale_order_id:
        raise ValueError("Thiếu thông tin khách hàng hoặc hóa đơn cần thu nợ.")

    payment_method = (data.get("payment_method") or "Tiền mặt").strip()
    staff_name = (data.get("staff_name") or "Trần Thơm").strip()
    note = (data.get("note") or "").strip()
    entry_date = (data.get("entry_date") or _today().strftime("%Y-%m-%d")).strip()[:10]

    try:
        conn.execute("BEGIN")
        if sale_order_id:
            orders = conn.execute(
                "SELECT * FROM sale_orders WHERE id = ? AND status = 'completed' AND debt_amount > 0",
                (sale_order_id,),
            ).fetchall()
        else:
            orders = conn.execute(
                "SELECT * FROM sale_orders WHERE customer_id = ? AND status = 'completed' AND debt_amount > 0 ORDER BY id ASC",
                (customer_id,),
            ).fetchall()

        if not orders:
            raise ValueError("Không tìm thấy khoản nợ khả dụng của khách hàng.")

        remaining = round(amount, 2)
        paid_codes: list[str] = []
        cust_name = orders[0]["customer_name"] or "Khách hàng"
        cust_id_final = orders[0]["customer_id"]

        for o in orders:
            if remaining <= 0:
                break
            pay = round(min(float(o["debt_amount"]), remaining), 2)
            new_paid = round(float(o["paid_amount"]) + pay, 2)
            new_debt = round(max(0.0, float(o["debt_amount"]) - pay), 2)
            conn.execute(
                "UPDATE sale_orders SET paid_amount = ?, debt_amount = ? WHERE id = ?",
                (new_paid, new_debt, o["id"]),
            )
            remaining = round(remaining - pay, 2)
            paid_codes.append(o["code"])

        settled_total = round(amount - remaining, 2)
        if settled_total <= 0:
            raise ValueError("Số tiền thu không hợp lệ.")

        eid = _insert_cashbook_entry(
            conn,
            entry_type="receipt",
            category="Thu nợ khách hàng",
            amount=settled_total,
            payment_method=payment_method,
            entry_date=entry_date,
            staff_name=staff_name,
            target_type="customer",
            target_id=cust_id_final,
            target_name=cust_name,
            sale_order_id=sale_order_id or orders[0]["id"],
            note=note or f"Thu nợ khách {cust_name} ({', '.join(paid_codes)})",
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    return {
        "settled_amount": settled_total,
        "paid_orders": paid_codes,
        "cashbook_entry": dict(conn.execute("SELECT * FROM cashbook_entries WHERE id = ?", (eid,)).fetchone()),
    }


def settle_supplier_debt(conn: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
    supplier_id = int(data["supplier_id"]) if data.get("supplier_id") else None
    import_order_id = int(data["import_order_id"]) if data.get("import_order_id") else None
    amount = float(data.get("amount") or 0)
    if amount <= 0:
        raise ValueError("Số tiền trả nợ NCC phải lớn hơn 0.")
    if not supplier_id and not import_order_id:
        raise ValueError("Thiếu thông tin nhà cung cấp hoặc phiếu nhập cần trả nợ.")

    payment_method = (data.get("payment_method") or "Chuyển khoản").strip()
    staff_name = (data.get("staff_name") or "Trần Thơm").strip()
    note = (data.get("note") or "").strip()
    entry_date = (data.get("entry_date") or _today().strftime("%Y-%m-%d")).strip()[:10]

    try:
        conn.execute("BEGIN")
        if import_order_id:
            imports = conn.execute(
                "SELECT * FROM import_orders WHERE id = ? AND debt_amount > 0",
                (import_order_id,),
            ).fetchall()
        else:
            imports = conn.execute(
                "SELECT * FROM import_orders WHERE supplier_id = ? AND debt_amount > 0 ORDER BY id ASC",
                (supplier_id,),
            ).fetchall()

        if not imports:
            raise ValueError("Không tìm thấy công nợ cần trả của nhà cung cấp.")

        remaining = round(amount, 2)
        paid_codes: list[str] = []
        sup_id_final = imports[0]["supplier_id"]
        sup_name = "Nhà cung cấp"
        if sup_id_final:
            srow = conn.execute("SELECT name FROM suppliers WHERE id = ?", (sup_id_final,)).fetchone()
            if srow:
                sup_name = srow["name"]

        for imp in imports:
            if remaining <= 0:
                break
            pay = round(min(float(imp["debt_amount"]), remaining), 2)
            new_paid = round(float(imp["paid_amount"]) + pay, 2)
            new_debt = round(max(0.0, float(imp["debt_amount"]) - pay), 2)
            conn.execute(
                "UPDATE import_orders SET paid_amount = ?, debt_amount = ? WHERE id = ?",
                (new_paid, new_debt, imp["id"]),
            )
            remaining = round(remaining - pay, 2)
            paid_codes.append(imp["code"])

        settled_total = round(amount - remaining, 2)
        eid = _insert_cashbook_entry(
            conn,
            entry_type="payment",
            category="Trả nợ NCC",
            amount=settled_total,
            payment_method=payment_method,
            entry_date=entry_date,
            staff_name=staff_name,
            target_type="supplier",
            target_id=sup_id_final,
            target_name=sup_name,
            import_order_id=import_order_id or imports[0]["id"],
            note=note or f"Trả nợ {sup_name} ({', '.join(paid_codes)})",
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    return {
        "settled_amount": settled_total,
        "paid_imports": paid_codes,
        "cashbook_entry": dict(conn.execute("SELECT * FROM cashbook_entries WHERE id = ?", (eid,)).fetchone()),
    }


# ==============================================================================
# 7. TÍNH LƯƠNG NHÂN VIÊN (PAYROLL)
# ==============================================================================

def _normalize_month_str(month_str: str | None) -> str:
    m = (month_str or _today().strftime("%Y-%m")).strip()
    if not re.fullmatch(r"\d{4}-\d{2}", m):
        raise ValueError("Tháng tính lương phải theo định dạng YYYY-MM.")
    return m


def _month_calendar_days(month_str: str) -> int:
    y, m = map(int, month_str.split("-"))
    return calendar.monthrange(y, m)[1]


def _compute_payroll_amounts(
    *,
    base_salary: float,
    responsibility_allowance: float,
    standard_days: float,
    actual_days: float,
    paid_leave_days: float = 2.0,
    pay_unused_leave: bool = True,
    overtime_hours: float = 0.0,
    overtime_multiplier: float = 1.0,
    sales_revenue: float,
    commission_pct: float,
    bonus: float,
    deduction: float,
) -> dict[str, float]:
    std = max(1.0, float(standard_days or 30.0))
    act = max(0.0, float(actual_days if actual_days is not None else std))
    leave = max(0.0, float(paid_leave_days if paid_leave_days is not None else 2.0))
    ot_hrs = float(overtime_hours or 0.0)
    ot_mult = max(0.5, float(overtime_multiplier if overtime_multiplier is not None else 1.0))
    raw_eff_days = act + leave
    eff_days = raw_eff_days if pay_unused_leave else min(std, raw_eff_days)

    daily_rate = round(float(base_salary) / std, 0)
    hourly_rate = round(float(base_salary) / std / 8.0, 0)
    prorated_base = round(float(base_salary) * (eff_days / std), 0)
    overtime_amount = round((float(base_salary) / std / 8.0) * ot_hrs * ot_mult, 0)
    comm_amt = round(float(sales_revenue) * (float(commission_pct) / 100.0), 0)
    net = max(
        0.0,
        round(
            prorated_base + float(responsibility_allowance) + overtime_amount + comm_amt + float(bonus) - float(deduction),
            0,
        ),
    )
    return {
        "effective_days": round(eff_days, 2),
        "daily_rate": daily_rate,
        "hourly_rate": hourly_rate,
        "prorated_base": prorated_base,
        "overtime_amount": overtime_amount,
        "commission_amount": comm_amt,
        "net_salary": net,
    }


def get_monthly_payroll(conn: sqlite3.Connection, month_str: str | None = None) -> dict[str, Any]:
    m_str = _normalize_month_str(month_str)
    default_month_days = float(_month_calendar_days(m_str))
    staff_rows = conn.execute(
        "SELECT * FROM staff WHERE is_active = 1 ORDER BY CASE role_group WHEN 'owner' THEN 0 WHEN 'manager' THEN 1 ELSE 2 END, id ASC"
    ).fetchall()
    saved_rows = {
        int(r["staff_id"]): dict(r)
        for r in conn.execute("SELECT * FROM payroll_records WHERE month_str = ?", (m_str,)).fetchall()
    }
    sales_rows = {
        r["staff_name"]: dict(r)
        for r in conn.execute(
            """
            SELECT staff_name, COUNT(*) AS orders_count, COALESCE(SUM(total_amount), 0) AS revenue
            FROM sale_orders
            WHERE status = 'completed' AND STRFTIME('%Y-%m', sale_date) = ?
            GROUP BY staff_name
            """,
            (m_str,),
        ).fetchall()
    }
    att_map = _attendance_summary_map(conn, m_str)

    items: list[dict[str, Any]] = []
    for st in staff_rows:
        sid = int(st["id"])
        saved = saved_rows.get(sid)
        sale_info = sales_rows.get(st["name"], {})
        live_rev = float(sale_info.get("revenue") or 0.0)
        live_orders = int(sale_info.get("orders_count") or 0)
        att_info = att_map.get(sid, {"attended_days": 0.0, "leave_days": 0, "off_days": 0, "overtime_hours": 0.0, "marked_count": 0})

        if saved and saved["status"] == "paid":
            std = float(saved["standard_days"] or default_month_days)
            act = float(saved["actual_days"] if saved["actual_days"] is not None else std)
            leave = float(saved.get("paid_leave_days") if saved.get("paid_leave_days") is not None else 2.0)
            pay_unused = bool(saved.get("pay_unused_leave") if saved.get("pay_unused_leave") is not None else 1)
            ot_hrs = float(saved.get("overtime_hours") or 0.0)
            ot_mult = float(saved.get("overtime_multiplier") if saved.get("overtime_multiplier") is not None else 1.0)
            calc = _compute_payroll_amounts(
                base_salary=float(saved["base_salary"]),
                responsibility_allowance=float(saved["responsibility_allowance"]),
                standard_days=std,
                actual_days=act,
                paid_leave_days=leave,
                pay_unused_leave=pay_unused,
                overtime_hours=ot_hrs,
                overtime_multiplier=ot_mult,
                sales_revenue=float(saved["sales_revenue"] or 0.0),
                commission_pct=float(saved["commission_pct"] or 0.0),
                bonus=float(saved["bonus"] or 0.0),
                deduction=float(saved["deduction"] or 0.0),
            )
            items.append({
                **saved,
                "paid_leave_days": leave,
                "pay_unused_leave": pay_unused,
                "overtime_hours": ot_hrs,
                "overtime_multiplier": ot_mult,
                "effective_days": calc["effective_days"],
                "daily_rate": calc["daily_rate"],
                "hourly_rate": calc["hourly_rate"],
                "prorated_base": calc["prorated_base"],
                "overtime_amount": calc["overtime_amount"],
                "orders_count": live_orders,
                "role_group": st["role_group"] or "staff",
            })
            continue

        base_sal = float(saved["base_salary"]) if saved else float(st["base_salary"] if st["base_salary"] is not None else 7_000_000.0)
        resp_allow = float(saved["responsibility_allowance"]) if saved else float(st["responsibility_allowance"] if st["responsibility_allowance"] is not None else 500_000.0)
        std_days = float(saved["standard_days"]) if saved else default_month_days
        if saved:
            act_days = float(saved["actual_days"])
        elif att_info["marked_count"] > 0:
            act_days = float(att_info["attended_days"])
        else:
            act_days = default_month_days
        leave_days = float(saved["paid_leave_days"]) if saved and saved.get("paid_leave_days") is not None else 2.0
        pay_unused = bool(saved["pay_unused_leave"]) if saved and saved.get("pay_unused_leave") is not None else True
        if saved and saved.get("overtime_hours") is not None:
            ot_hrs = float(saved["overtime_hours"])
        elif att_info["marked_count"] > 0:
            ot_hrs = float(att_info["overtime_hours"])
        else:
            ot_hrs = 0.0
        ot_mult = float(saved["overtime_multiplier"]) if saved and saved.get("overtime_multiplier") is not None else 1.0
        comm_pct = float(saved["commission_pct"]) if saved else float(st["commission_pct"] or 0.0)
        bonus = float(saved["bonus"]) if saved else 0.0
        deduction = float(saved["deduction"]) if saved else 0.0
        note = saved["note"] if saved else ""

        calc = _compute_payroll_amounts(
            base_salary=base_sal,
            responsibility_allowance=resp_allow,
            standard_days=std_days,
            actual_days=act_days,
            paid_leave_days=leave_days,
            pay_unused_leave=pay_unused,
            overtime_hours=ot_hrs,
            overtime_multiplier=ot_mult,
            sales_revenue=live_rev,
            commission_pct=comm_pct,
            bonus=bonus,
            deduction=deduction,
        )
        items.append({
            "id": saved["id"] if saved else None,
            "month_str": m_str,
            "staff_id": sid,
            "staff_name": st["name"],
            "role": st["role"],
            "role_group": st["role_group"] or "staff",
            "base_salary": base_sal,
            "prorated_base": calc["prorated_base"],
            "daily_rate": calc["daily_rate"],
            "hourly_rate": calc["hourly_rate"],
            "responsibility_allowance": resp_allow,
            "standard_days": std_days,
            "actual_days": act_days,
            "paid_leave_days": leave_days,
            "pay_unused_leave": pay_unused,
            "effective_days": calc["effective_days"],
            "overtime_hours": ot_hrs,
            "overtime_multiplier": ot_mult,
            "overtime_amount": calc["overtime_amount"],
            "orders_count": live_orders,
            "sales_revenue": live_rev,
            "attendance": att_info,
            "commission_pct": comm_pct,
            "commission_amount": calc["commission_amount"],
            "bonus": bonus,
            "deduction": deduction,
            "net_salary": calc["net_salary"],
            "status": saved["status"] if saved else "draft",
            "cashbook_entry_id": None,
            "cashbook_code": None,
            "paid_at": None,
            "payment_method": None,
            "note": note or "",
        })

    total_fixed = round(sum(it["prorated_base"] + it["responsibility_allowance"] + it["overtime_amount"] for it in items), 0)
    total_comm = round(sum(it["commission_amount"] for it in items), 0)
    total_bonus = round(sum(it["bonus"] for it in items), 0)
    total_ded = round(sum(it["deduction"] for it in items), 0)
    total_net = round(sum(it["net_salary"] for it in items), 0)
    paid_total = round(sum(it["net_salary"] for it in items if it["status"] == "paid"), 0)
    unpaid_total = round(total_net - paid_total, 0)

    return {
        "month": m_str,
        "month_days": int(default_month_days),
        "items": items,
        "summary": {
            "staff_count": len(items),
            "total_fixed": total_fixed,
            "total_commission": total_comm,
            "total_bonus": total_bonus,
            "total_deduction": total_ded,
            "total_net": total_net,
            "paid_total": paid_total,
            "unpaid_total": unpaid_total,
        },
    }


def _upsert_payroll_rows(conn: sqlite3.Connection, month_str: str, raw_items: list[dict[str, Any]]) -> None:
    m_str = _normalize_month_str(month_str)
    default_month_days = float(_month_calendar_days(m_str))
    sales_map = {
        r["staff_name"]: float(r["revenue"] or 0.0)
        for r in conn.execute(
            """
            SELECT staff_name, COALESCE(SUM(total_amount), 0) AS revenue
            FROM sale_orders
            WHERE status = 'completed' AND STRFTIME('%Y-%m', sale_date) = ?
            GROUP BY staff_name
            """,
            (m_str,),
        ).fetchall()
    }
    now_str = _now_str()
    for it in raw_items:
        sid = int(it["staff_id"])
        st = conn.execute("SELECT * FROM staff WHERE id = ?", (sid,)).fetchone()
        if not st:
            continue
        existing_row = conn.execute(
            "SELECT * FROM payroll_records WHERE month_str = ? AND staff_id = ?",
            (m_str, sid),
        ).fetchone()
        existing = dict(existing_row) if existing_row else None
        if existing and existing["status"] == "paid":
            continue

        base_sal = max(0.0, float(it.get("base_salary") if it.get("base_salary") is not None else (st["base_salary"] or 7_000_000.0)))
        resp_allow = max(0.0, float(it.get("responsibility_allowance") if it.get("responsibility_allowance") is not None else (st["responsibility_allowance"] or 500_000.0)))
        std_days = max(1.0, float(it.get("standard_days") or default_month_days))
        act_days = max(0.0, float(it.get("actual_days") if it.get("actual_days") is not None else std_days))
        leave_days = max(0.0, float(it.get("paid_leave_days") if it.get("paid_leave_days") is not None else 2.0))
        pay_unused = bool(it.get("pay_unused_leave") if it.get("pay_unused_leave") is not None else True)
        ot_hrs = float(it.get("overtime_hours") or 0.0)
        ot_mult = max(0.5, float(it.get("overtime_multiplier") if it.get("overtime_multiplier") is not None else 1.0))
        comm_pct = max(0.0, float(it.get("commission_pct") if it.get("commission_pct") is not None else (st["commission_pct"] or 0.0)))
        bonus = max(0.0, float(it.get("bonus") or 0.0))
        deduction = max(0.0, float(it.get("deduction") or 0.0))
        note = str(it.get("note") or "").strip()
        rev = sales_map.get(st["name"], 0.0)
        calc = _compute_payroll_amounts(
            base_salary=base_sal,
            responsibility_allowance=resp_allow,
            standard_days=std_days,
            actual_days=act_days,
            paid_leave_days=leave_days,
            pay_unused_leave=pay_unused,
            overtime_hours=ot_hrs,
            overtime_multiplier=ot_mult,
            sales_revenue=rev,
            commission_pct=comm_pct,
            bonus=bonus,
            deduction=deduction,
        )
        conn.execute(
            """INSERT INTO payroll_records (
                month_str, staff_id, staff_name, role, base_salary, responsibility_allowance,
                standard_days, actual_days, paid_leave_days, pay_unused_leave, overtime_hours, overtime_multiplier,
                sales_revenue, commission_pct, commission_amount,
                bonus, deduction, net_salary, status, note, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?)
            ON CONFLICT(month_str, staff_id) DO UPDATE SET
                staff_name = excluded.staff_name,
                role = excluded.role,
                base_salary = excluded.base_salary,
                responsibility_allowance = excluded.responsibility_allowance,
                standard_days = excluded.standard_days,
                actual_days = excluded.actual_days,
                paid_leave_days = excluded.paid_leave_days,
                pay_unused_leave = excluded.pay_unused_leave,
                overtime_hours = excluded.overtime_hours,
                overtime_multiplier = excluded.overtime_multiplier,
                sales_revenue = excluded.sales_revenue,
                commission_pct = excluded.commission_pct,
                commission_amount = excluded.commission_amount,
                bonus = excluded.bonus,
                deduction = excluded.deduction,
                net_salary = excluded.net_salary,
                note = excluded.note""",
            (
                m_str, sid, st["name"], st["role"], base_sal, resp_allow,
                std_days, act_days, leave_days, 1 if pay_unused else 0, ot_hrs, ot_mult,
                rev, comm_pct, calc["commission_amount"],
                bonus, deduction, calc["net_salary"], note, now_str,
            ),
        )


def save_payroll_month(conn: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
    m_str = _normalize_month_str(data.get("month"))
    raw_items = data.get("items") or []
    try:
        conn.execute("BEGIN")
        _upsert_payroll_rows(conn, m_str, raw_items)
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return get_monthly_payroll(conn, m_str)


def pay_payroll_entries(conn: sqlite3.Connection, data: dict[str, Any], payer_staff_name: str = "Trần Thơm") -> dict[str, Any]:
    m_str = _normalize_month_str(data.get("month"))
    raw_items = data.get("items") or []
    target_ids = data.get("staff_ids")
    single_sid = data.get("staff_id")
    if single_sid is not None:
        target_ids = [int(single_sid)]
    elif target_ids is not None:
        target_ids = [int(x) for x in target_ids]
    payment_method = (data.get("payment_method") or "Tiền mặt").strip()
    entry_date = _today().strftime("%Y-%m-%d")
    now_str = _now_str()

    try:
        conn.execute("BEGIN")
        if raw_items:
            _upsert_payroll_rows(conn, m_str, raw_items)

        # Ensure every active staff row in target_ids (or all active) has a payroll row before paying
        if target_ids:
            q_marks = ",".join("?" for _ in target_ids)
            active_rows = conn.execute(
                f"SELECT * FROM staff WHERE is_active = 1 AND id IN ({q_marks})",
                tuple(target_ids),
            ).fetchall()
        else:
            active_rows = conn.execute("SELECT * FROM staff WHERE is_active = 1").fetchall()

        missing = []
        for st in active_rows:
            exists = conn.execute(
                "SELECT 1 FROM payroll_records WHERE month_str = ? AND staff_id = ?",
                (m_str, st["id"]),
            ).fetchone()
            if not exists:
                missing.append({"staff_id": st["id"]})
        if missing:
            _upsert_payroll_rows(conn, m_str, missing)

        if target_ids:
            q_marks = ",".join("?" for _ in target_ids)
            to_pay = conn.execute(
                f"SELECT * FROM payroll_records WHERE month_str = ? AND status != 'paid' AND staff_id IN ({q_marks})",
                (m_str, *target_ids),
            ).fetchall()
        else:
            to_pay = conn.execute(
                "SELECT * FROM payroll_records WHERE month_str = ? AND status != 'paid'",
                (m_str,),
            ).fetchall()

        if not to_pay:
            raise ValueError(f"Không có khoản lương nào chưa thanh toán trong tháng {m_str}.")

        paid_codes: list[str] = []
        for row in to_pay:
            net_sal = float(row["net_salary"] or 0.0)
            cb_id = None
            cb_code = None
            if net_sal > 0:
                cb_id = _insert_cashbook_entry(
                    conn,
                    entry_type="payment",
                    category="Lương & Hoa hồng nhân viên",
                    amount=net_sal,
                    payment_method=payment_method,
                    entry_date=entry_date,
                    staff_name=payer_staff_name,
                    target_type="staff",
                    target_id=row["staff_id"],
                    target_name=row["staff_name"],
                    note=f"Chi lương tháng {m_str} - {row['staff_name']} (CB {int(row['base_salary']):,} + TN {int(row['responsibility_allowance']):,} + HH {int(row['commission_amount']):,})",
                )
                cb_row = conn.execute("SELECT code FROM cashbook_entries WHERE id = ?", (cb_id,)).fetchone()
                cb_code = cb_row["code"] if cb_row else None
                if cb_code:
                    paid_codes.append(cb_code)

            conn.execute(
                """UPDATE payroll_records
                   SET status = 'paid', cashbook_entry_id = ?, cashbook_code = ?, paid_at = ?, payment_method = ?
                   WHERE id = ?""",
                (cb_id, cb_code, now_str, payment_method, row["id"]),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    return {
        "month": m_str,
        "paid_count": len(to_pay),
        "cashbook_codes": paid_codes,
        "payroll": get_monthly_payroll(conn, m_str),
    }


def export_payroll_csv(conn: sqlite3.Connection, month_str: str | None = None) -> bytes:
    data = get_monthly_payroll(conn, month_str)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow([
        "Tháng", "Nhân viên", "Chức vụ", "Lương cơ bản (VNĐ)", "Đơn giá/ngày", "Đơn giá/giờ (8h)",
        "Số ngày tháng", "Đi làm TT", "Nghỉ phép lương", "Tổng công hưởng", "Giờ tăng ca/thiếu", "Tiền giờ (VNĐ)",
        "Lương theo công (VNĐ)", "Tiền trách nhiệm (VNĐ)",
        "Doanh số tháng (VNĐ)", "Hoa hồng (%)", "Tiền hoa hồng (VNĐ)",
        "Thưởng thêm (VNĐ)", "Khấu trừ / Tạm ứng (VNĐ)", "Thực nhận (VNĐ)", "Trạng thái", "Mã phiếu chi",
    ])
    for it in data["items"]:
        writer.writerow([
            it["month_str"],
            it["staff_name"],
            it["role"],
            int(it["base_salary"]),
            int(it.get("daily_rate") or 0),
            int(it.get("hourly_rate") or 0),
            it["standard_days"],
            it["actual_days"],
            it.get("paid_leave_days", 2),
            it.get("effective_days", it["actual_days"]),
            it.get("overtime_hours", 0),
            int(it.get("overtime_amount") or 0),
            int(it.get("prorated_base") or 0),
            int(it["responsibility_allowance"]),
            int(it["sales_revenue"]),
            it["commission_pct"],
            int(it["commission_amount"]),
            int(it["bonus"]),
            int(it["deduction"]),
            int(it["net_salary"]),
            "Đã chi" if it["status"] == "paid" else "Chưa chi",
            it.get("cashbook_code") or "",
        ])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


# ==============================================================================
# 8. BẢNG CHẤM CÔNG NHÂN VIÊN (MONTHLY ATTENDANCE)
# ==============================================================================

def _attendance_summary_map(conn: sqlite3.Connection, month_str: str) -> dict[int, dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT staff_id,
               COUNT(*) AS marked_count,
               COALESCE(SUM(CASE WHEN status = 'present' THEN 1.0 WHEN status = 'half' THEN 0.5 ELSE 0.0 END), 0.0) AS attended_days,
               COALESCE(SUM(CASE WHEN status = 'paid_leave' THEN 1 ELSE 0 END), 0) AS leave_days,
               COALESCE(SUM(CASE WHEN status = 'off' THEN 1 ELSE 0 END), 0) AS off_days,
               COALESCE(SUM(overtime_hours), 0.0) AS overtime_hours,
               COALESCE(SUM(CASE WHEN overtime_hours != 0 THEN 1 ELSE 0 END), 0) AS overtime_days_count
        FROM staff_attendance
        WHERE SUBSTR(work_date, 1, 7) = ?
        GROUP BY staff_id
        """,
        (month_str,),
    ).fetchall()
    return {
        int(r["staff_id"]): {
            "marked_count": int(r["marked_count"]),
            "attended_days": round(float(r["attended_days"]), 2),
            "leave_days": int(r["leave_days"]),
            "off_days": int(r["off_days"]),
            "overtime_hours": round(float(r["overtime_hours"]), 2),
            "overtime_days_count": int(r["overtime_days_count"]),
        }
        for r in rows
    }


def get_monthly_attendance(conn: sqlite3.Connection, month_str: str | None = None) -> dict[str, Any]:
    m_str = _normalize_month_str(month_str)
    days_count = _month_calendar_days(m_str)
    year, month = map(int, m_str.split("-"))
    weekday_vi = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]
    days = []
    for d in range(1, days_count + 1):
        dt = date(year, month, d)
        days.append({
            "day": d,
            "date": dt.strftime("%Y-%m-%d"),
            "weekday": weekday_vi[dt.weekday()],
            "is_weekend": dt.weekday() >= 5,
        })

    staff_rows = conn.execute(
        "SELECT * FROM staff WHERE is_active = 1 ORDER BY CASE role_group WHEN 'owner' THEN 0 WHEN 'manager' THEN 1 ELSE 2 END, id ASC"
    ).fetchall()
    att_rows = conn.execute(
        "SELECT * FROM staff_attendance WHERE SUBSTR(work_date, 1, 7) = ?",
        (m_str,),
    ).fetchall()
    by_staff_date: dict[int, dict[str, dict[str, Any]]] = {}
    for r in att_rows:
        sid = int(r["staff_id"])
        by_staff_date.setdefault(sid, {})[r["work_date"]] = {
            "status": r["status"],
            "work_hours": float(r["work_hours"] or 0.0),
            "overtime_hours": float(r["overtime_hours"] or 0.0),
            "note": r["note"] or "",
        }

    sum_map = _attendance_summary_map(conn, m_str)
    staff_data = []
    for st in staff_rows:
        sid = int(st["id"])
        base_sal = float(st["base_salary"] if st["base_salary"] is not None else 7_000_000.0)
        hourly_rate = round(base_sal / float(days_count) / 8.0, 0)
        summary = sum_map.get(
            sid,
            {"marked_count": 0, "attended_days": 0.0, "leave_days": 0, "off_days": 0, "overtime_hours": 0.0, "overtime_days_count": 0},
        )
        staff_data.append({
            "staff_id": sid,
            "staff_name": st["name"],
            "role": st["role"],
            "base_salary": base_sal,
            "hourly_rate": hourly_rate,
            "records": by_staff_date.get(sid, {}),
            "summary": summary,
        })

    return {
        "month": m_str,
        "month_days": days_count,
        "today": _today().strftime("%Y-%m-%d"),
        "days": days,
        "staff_rows": staff_data,
    }


def mark_attendance(conn: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
    staff_id = int(data["staff_id"])
    work_date = (data.get("work_date") or "").strip()
    try:
        datetime.strptime(work_date, "%Y-%m-%d")
    except ValueError:
        raise ValueError("Ngày chấm công phải theo định dạng YYYY-MM-DD.")
    st = conn.execute("SELECT id FROM staff WHERE id = ?", (staff_id,)).fetchone()
    if not st:
        raise ValueError("Không tìm thấy nhân viên.")

    status = (data.get("status") or "").strip()
    if status in ("", "clear", "none"):
        conn.execute("DELETE FROM staff_attendance WHERE work_date = ? AND staff_id = ?", (work_date, staff_id))
        conn.commit()
    else:
        if status not in ("present", "half", "paid_leave", "off"):
            raise ValueError("Trạng thái chấm công không hợp lệ.")
        existing_att = conn.execute(
            "SELECT overtime_hours, note FROM staff_attendance WHERE work_date = ? AND staff_id = ?",
            (work_date, staff_id),
        ).fetchone()
        default_hrs = 8.0 if status == "present" else 4.0 if status == "half" else 0.0
        work_hours = float(data.get("work_hours") if data.get("work_hours") is not None else default_hrs)
        if "overtime_hours" in data and data.get("overtime_hours") is not None:
            overtime_hours = float(data.get("overtime_hours") or 0.0)
        else:
            overtime_hours = float(existing_att["overtime_hours"] or 0.0) if existing_att else 0.0
        if overtime_hours < -8.0 or overtime_hours > 16.0:
            raise ValueError("Số giờ tăng ca / thiếu giờ mỗi ngày phải từ -8 đến 16 giờ.")
        if "note" in data and data.get("note") is not None:
            note = str(data.get("note") or "").strip()
        else:
            note = str(existing_att["note"] or "").strip() if existing_att else ""
        conn.execute(
            """INSERT INTO staff_attendance (work_date, staff_id, status, work_hours, overtime_hours, note, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(work_date, staff_id) DO UPDATE SET
                   status = excluded.status,
                   work_hours = excluded.work_hours,
                   overtime_hours = excluded.overtime_hours,
                   note = excluded.note,
                   updated_at = excluded.updated_at""",
            (work_date, staff_id, status, work_hours, overtime_hours, note, _now_str()),
        )
        conn.commit()
    return get_monthly_attendance(conn, work_date[:7])


def mark_overtime(conn: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
    """Quickly log/toggle overtime (or short hours) for a staff date without clearing existing attendance status."""
    staff_id = int(data["staff_id"])
    work_date = (data.get("work_date") or "").strip()
    try:
        datetime.strptime(work_date, "%Y-%m-%d")
    except ValueError:
        raise ValueError("Ngày tăng ca phải theo định dạng YYYY-MM-DD.")
    st = conn.execute("SELECT id FROM staff WHERE id = ?", (staff_id,)).fetchone()
    if not st:
        raise ValueError("Không tìm thấy nhân viên.")

    existing = conn.execute(
        "SELECT status, work_hours, overtime_hours, note FROM staff_attendance WHERE work_date = ? AND staff_id = ?",
        (work_date, staff_id),
    ).fetchone()
    req_ot = float(data.get("overtime_hours") or 0.0)
    mode = (data.get("mode") or "set").strip().lower()
    if mode == "add":
        new_ot = round((float(existing["overtime_hours"] or 0.0) if existing else 0.0) + req_ot, 2)
    elif mode == "toggle":
        cur_ot = float(existing["overtime_hours"] or 0.0) if existing else 0.0
        new_ot = 0.0 if abs(cur_ot - req_ot) < 1e-6 else req_ot
    else:
        new_ot = round(req_ot, 2)

    if new_ot < -8.0 or new_ot > 16.0:
        raise ValueError("Số giờ tăng ca / thiếu giờ mỗi ngày phải từ -8 đến 16 giờ.")

    ensure_present = bool(data.get("ensure_present", True))
    if existing and existing["status"] in ("present", "half"):
        status = existing["status"]
        work_hours = float(existing["work_hours"] or (8.0 if status == "present" else 4.0))
    elif existing and not ensure_present:
        status = existing["status"]
        work_hours = float(existing["work_hours"] or 0.0)
    else:
        status = "present"
        work_hours = 8.0

    note = str(data.get("note")).strip() if data.get("note") is not None else (existing["note"] if existing else "")
    conn.execute(
        """INSERT INTO staff_attendance (work_date, staff_id, status, work_hours, overtime_hours, note, updated_at)
           VALUES (?, ?, ?, ?, ?, ?, ?)
           ON CONFLICT(work_date, staff_id) DO UPDATE SET
               status = excluded.status,
               work_hours = excluded.work_hours,
               overtime_hours = excluded.overtime_hours,
               note = excluded.note,
               updated_at = excluded.updated_at""",
        (work_date, staff_id, status, work_hours, new_ot, note or "", _now_str()),
    )
    conn.commit()
    return get_monthly_attendance(conn, work_date[:7])


def bulk_fill_attendance(conn: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
    m_str = _normalize_month_str(data.get("month"))
    days_count = _month_calendar_days(m_str)
    today_d = _today()
    up_to = (data.get("up_to") or "month_end").strip()
    max_day = days_count
    if up_to == "today" and m_str == today_d.strftime("%Y-%m"):
        max_day = min(days_count, today_d.day)
    overwrite = bool(data.get("overwrite"))
    staff_id = data.get("staff_id")
    if staff_id:
        sids = [int(staff_id)]
    else:
        sids = [int(r["id"]) for r in conn.execute("SELECT id FROM staff WHERE is_active = 1").fetchall()]

    status = (data.get("status") or "present").strip()
    if status not in ("present", "half", "paid_leave", "off"):
        status = "present"
    hrs = 8.0 if status == "present" else 4.0 if status == "half" else 0.0
    now_str = _now_str()
    sql = (
        """INSERT INTO staff_attendance (work_date, staff_id, status, work_hours, overtime_hours, note, updated_at)
           VALUES (?, ?, ?, ?, 0, '', ?)
           ON CONFLICT(work_date, staff_id) DO UPDATE SET
               status = excluded.status, work_hours = excluded.work_hours, updated_at = excluded.updated_at"""
        if overwrite
        else """INSERT OR IGNORE INTO staff_attendance (work_date, staff_id, status, work_hours, overtime_hours, note, updated_at)
                VALUES (?, ?, ?, ?, 0, '', ?)"""
    )
    for sid in sids:
        for d in range(1, max_day + 1):
            conn.execute(sql, (f"{m_str}-{d:02d}", sid, status, hrs, now_str))
    conn.commit()
    return get_monthly_attendance(conn, m_str)


def sync_attendance_to_payroll(conn: sqlite3.Connection, month_str: str | None = None) -> dict[str, Any]:
    m_str = _normalize_month_str(month_str)
    att_map = _attendance_summary_map(conn, m_str)
    default_month_days = float(_month_calendar_days(m_str))
    items_to_sync = []
    for st in conn.execute("SELECT * FROM staff WHERE is_active = 1").fetchall():
        sid = int(st["id"])
        att = att_map.get(sid)
        if not att or att["marked_count"] == 0:
            continue
        existing_row = conn.execute(
            "SELECT * FROM payroll_records WHERE month_str = ? AND staff_id = ?",
            (m_str, sid),
        ).fetchone()
        existing = dict(existing_row) if existing_row else None
        if existing and existing["status"] == "paid":
            continue
        items_to_sync.append({
            "staff_id": sid,
            "base_salary": float(existing["base_salary"]) if existing else float(st["base_salary"] or 7_000_000.0),
            "responsibility_allowance": float(existing["responsibility_allowance"]) if existing else float(st["responsibility_allowance"] or 500_000.0),
            "standard_days": default_month_days,
            "actual_days": att["attended_days"],
            "paid_leave_days": float(existing["paid_leave_days"]) if existing and existing.get("paid_leave_days") is not None else 2.0,
            "pay_unused_leave": bool(existing["pay_unused_leave"]) if existing and existing.get("pay_unused_leave") is not None else True,
            "overtime_hours": att["overtime_hours"],
            "overtime_multiplier": float(existing["overtime_multiplier"]) if existing and existing.get("overtime_multiplier") is not None else 1.0,
            "commission_pct": float(existing["commission_pct"]) if existing else float(st["commission_pct"] or 0.0),
            "bonus": float(existing["bonus"]) if existing else 0.0,
            "deduction": float(existing["deduction"]) if existing else 0.0,
            "note": existing["note"] if existing else "",
        })
    if items_to_sync:
        conn.execute("BEGIN")
        try:
            _upsert_payroll_rows(conn, m_str, items_to_sync)
            conn.commit()
        except Exception:
            conn.rollback()
            raise
    return get_monthly_payroll(conn, m_str)


def checkin_self_attendance(
    conn: sqlite3.Connection,
    staff_id: int,
    overtime_hours: Any = None,
    note: str = "",
) -> dict[str, Any]:
    today_str = _today().strftime("%Y-%m-%d")
    ot_val = float(overtime_hours) if overtime_hours is not None and str(overtime_hours).strip() != "" else None
    if ot_val is not None and (ot_val < -8.0 or ot_val > 16.0):
        raise ValueError("Số giờ tăng ca hôm nay phải từ -8 đến 16 giờ.")
    clean_note = str(note or "").strip()
    if ot_val is not None:
        conn.execute(
            """INSERT INTO staff_attendance (work_date, staff_id, status, work_hours, overtime_hours, note, updated_at)
               VALUES (?, ?, 'present', 8.0, ?, ?, ?)
               ON CONFLICT(work_date, staff_id) DO UPDATE SET
                   status = CASE WHEN status IN ('half', 'present') THEN status ELSE 'present' END,
                   work_hours = CASE WHEN status = 'half' THEN work_hours ELSE 8.0 END,
                   overtime_hours = excluded.overtime_hours,
                   note = CASE WHEN excluded.note != '' THEN excluded.note ELSE note END,
                   updated_at = excluded.updated_at""",
            (today_str, staff_id, ot_val, clean_note or f"Báo tăng ca ({ot_val:+g}h)", _now_str()),
        )
    else:
        conn.execute(
            """INSERT INTO staff_attendance (work_date, staff_id, status, work_hours, overtime_hours, note, updated_at)
               VALUES (?, ?, 'present', 8.0, 0, 'Nhân viên tự chấm công vào ca', ?)
               ON CONFLICT(work_date, staff_id) DO UPDATE SET
                   status = 'present', work_hours = 8.0, updated_at = excluded.updated_at""",
            (today_str, staff_id, _now_str()),
        )
    conn.commit()
    return {"ok": True, "work_date": today_str, "status": "present", "overtime_hours": ot_val}


# ==============================================================================
# 9. CẤU HÌNH THÔNG TIN NHÀ THUỐC (HOTLINE / ZALO / HÓA ĐƠN)
# ==============================================================================

_DEFAULT_STORE_SETTINGS = {
    "pharmacy_name": "Nhà Thuốc Nguyễn Bàng",
    "hotline": "0386 637 069",
    "address": "",
    "receipt_footer": "Cảm ơn quý khách đã tin tưởng Nhà Thuốc Nguyễn Bàng! Dùng thuốc đúng liều, đúng giờ.",
}


def get_store_settings(conn: sqlite3.Connection) -> dict[str, Any]:
    res = dict(_DEFAULT_STORE_SETTINGS)
    try:
        rows = conn.execute("SELECT key, value FROM store_settings").fetchall()
        for r in rows:
            if r["key"] in res and r["value"] is not None:
                res[r["key"]] = str(r["value"])
    except sqlite3.OperationalError:
        pass
    zalo_digits = re.sub(r"\D+", "", res["hotline"])
    res["zalo_digits"] = zalo_digits or "0386637069"
    return res


def update_store_settings(conn: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
    prev = get_store_settings(conn)
    pharmacy_name = (data.get("pharmacy_name") if data.get("pharmacy_name") is not None else prev["pharmacy_name"]).strip()
    hotline = (data.get("hotline") if data.get("hotline") is not None else prev["hotline"]).strip()
    address = (data.get("address") if data.get("address") is not None else prev["address"]).strip()
    receipt_footer = (
        data.get("receipt_footer") if data.get("receipt_footer") is not None else prev["receipt_footer"]
    ).strip()

    if not pharmacy_name:
        raise ValueError("Tên nhà thuốc không được để trống.")
    if not hotline:
        raise ValueError("Số điện thoại Zalo / Hotline nhà thuốc không được để trống.")

    new_digits = re.sub(r"\D+", "", hotline)
    if len(new_digits) < 8:
        raise ValueError("Số điện thoại Zalo / Hotline không hợp lệ (cần tối thiểu 8 chữ số).")

    now_str = _now_str()
    updates = {
        "pharmacy_name": pharmacy_name,
        "hotline": hotline,
        "address": address,
        "receipt_footer": receipt_footer or f"Cảm ơn quý khách đã tin tưởng {pharmacy_name}! Dùng thuốc đúng liều, đúng giờ.",
    }
    for k, v in updates.items():
        conn.execute(
            """INSERT INTO store_settings (key, value, updated_at) VALUES (?, ?, ?)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at""",
            (k, v, now_str),
        )

    # Keep CRM rule channels & templates synced with updated store name and hotline
    old_digits = prev["zalo_digits"]
    old_hotline = prev["hotline"]
    old_name = prev["pharmacy_name"]
    for rule in conn.execute("SELECT id, channel, template FROM crm_rules").fetchall():
        ch = str(rule["channel"] or "")
        tpl = str(rule["template"] or "")
        if old_hotline:
            ch = ch.replace(old_hotline, hotline)
            tpl = tpl.replace(old_hotline, hotline)
        if old_digits:
            ch = ch.replace(old_digits, new_digits)
            tpl = tpl.replace(old_digits, new_digits)
        if old_name and old_name != pharmacy_name:
            tpl = tpl.replace(old_name, pharmacy_name)
        conn.execute("UPDATE crm_rules SET channel = ?, template = ? WHERE id = ?", (ch, tpl, rule["id"]))

    conn.commit()
    return get_store_settings(conn)


# ==============================================================================
# 10. NHẬP TỒN ĐẦU KỲ TỪ FILE EXCEL (.XLSX / .CSV)
# ==============================================================================

_OPENING_HEADERS = [
    "Mã SKU",
    "Mã vạch",
    "Tên thuốc / Hàng hóa *",
    "Hoạt chất",
    "Nhóm thuốc",
    "Phân loại (Rx/OTC/TPCN)",
    "Đơn vị bán *",
    "Đơn vị nhập",
    "Quy đổi (1 ĐV nhập = ? ĐV bán)",
    "Số lô *",
    "Hạn sử dụng * (YYYY-MM-DD hoặc DD/MM/YYYY)",
    "Số lượng tồn (theo ĐV nhập) *",
    "Giá vốn / ĐV nhập (VNĐ) *",
    "Giá bán lẻ / ĐV bán (VNĐ) *",
    "Định mức tối thiểu",
]

_OPENING_WIDTHS = [12, 16, 32, 22, 20, 18, 12, 12, 16, 14, 18, 16, 18, 18, 14]


def export_opening_stock_xlsx(conn: sqlite3.Connection, include_existing: bool = False) -> bytes:
    rows: list[list[Any]] = [_OPENING_HEADERS]
    today_d = _today()
    sample_exp_1 = (today_d + timedelta(days=540)).strftime("%Y-%m-%d")
    sample_exp_2 = (today_d + timedelta(days=720)).strftime("%Y-%m-%d")

    if include_existing:
        meds = conn.execute("SELECT * FROM medicines ORDER BY id ASC").fetchall()
        for m in meds:
            batches = conn.execute(
                "SELECT * FROM batches WHERE medicine_id = ? AND quantity_remaining > 0 ORDER BY expiry_date ASC, id ASC",
                (m["id"],),
            ).fetchall()
            conv = max(1, int(m["conversion_factor"] or 1))
            imp_unit = m["import_unit"] or m["unit"]
            ptype = (m["product_type"] or ("rx" if m["is_rx"] else "otc")).upper()
            if not batches:
                rows.append([
                    m["sku"], m["barcode"] or "", m["name"], m["active_ingredient"] or "",
                    m["category"] or "Thuốc khác", ptype, m["unit"], imp_unit, conv,
                    f"TDK-{today_d.strftime('%y%m')}", sample_exp_1, 0,
                    round(float(m["default_import_price"] or 0) * conv),
                    round(float(m["default_sale_price"] or 0)),
                    int(m["min_stock"] or 10),
                ])
            else:
                for b in batches:
                    qty_imp = round(float(b["quantity_remaining"]) / conv, 2)
                    if isinstance(qty_imp, float) and qty_imp.is_integer():
                        qty_imp = int(qty_imp)
                    rows.append([
                        m["sku"], m["barcode"] or "", m["name"], m["active_ingredient"] or "",
                        m["category"] or "Thuốc khác", ptype, m["unit"], imp_unit, conv,
                        b["batch_no"], b["expiry_date"], qty_imp,
                        round(float(b["import_price"] or 0) * conv),
                        round(float(b["sale_price"] or m["default_sale_price"] or 0)),
                        int(m["min_stock"] or 10),
                    ])
    else:
        rows.append([
            "THU002", "8938501000025", "Augmentin 1g (Hộp 14 viên)", "Amoxicillin + Acid Clavulanic",
            "Kháng sinh", "RX", "Vỉ", "Hộp", 2,
            "AUG-TDK-01", sample_exp_1, 15, 220000, 128000, 10,
        ])
        rows.append([
            "", "", "Vitamin C 500mg DHG (Lọ 100v)", "Acid Ascorbic 500mg",
            "Vitamin & TPCN", "TPCN", "Lọ", "Lọ", 1,
            "VITC-TDK-02", sample_exp_2, 24, 38000, 55000, 8,
        ])

    guide_rows: list[list[Any]] = [
        ["HƯỚNG DẪN NHẬP TỒN ĐẦU KỲ CHUẨN & KHỚP (THƠMCARE)"],
        ["1. Cột bắt buộc có dấu (*):", "Tên thuốc / Hàng hóa, Đơn vị bán, Số lô, Hạn sử dụng, Số lượng tồn, Giá vốn, Giá bán lẻ."],
        ["2. Cách điền Đơn vị & Quy đổi:", "Đơn vị bán là đơn vị nhỏ nhất bán cho khách ở quầy (VD: Vỉ, Viên, Gói, Chai). Nếu chị đếm theo Hộp (VD: 1 Hộp = 2 Vỉ), ghi Đơn vị nhập = 'Hộp', Quy đổi = 2, Số lượng tồn = số Hộp (VD 15 hộp -> phần mềm tự đổi thành 30 Vỉ), Giá vốn = giá vốn 1 Hộp (220.000), Giá bán lẻ = giá bán 1 Vỉ (128.000). Nếu không quy đổi, để Quy đổi = 1 và nhập cùng đơn vị."],
        ["3. Mã SKU & Mã vạch:", "Nếu là thuốc mới, để trống Mã SKU & Mã vạch — phần mềm tự tạo SKU và mã vạch EAN-13 chuẩn để in tem quét POS. Nếu thuốc đã có sẵn, điền đúng Mã SKU hoặc Tên thuốc để tự ghép."],
        ["4. Nhiều lô / khác hạn dùng:", "Nếu cùng 1 thuốc có 2 lô hạn sử dụng khác nhau, tách thành 2 dòng (cùng Tên thuốc, khác Số lô và Hạn sử dụng) để bán đúng chuẩn FEFO cận hạn trước."],
        ["5. Định dạng Hạn sử dụng:", "Hỗ trợ YYYY-MM-DD (2027-12-31), DD/MM/YYYY (31/12/2027), MM/YYYY (12/2027 -> tự hiểu cuối tháng) hoặc định dạng Date sẵn của Excel."],
        ["6. Không làm lệch Sổ quỹ Thu - Chi:", "Tồn đầu kỳ là hàng có sẵn khi bắt đầu dùng phần mềm nên KHÔNG tự ghi phiếu chi tiền mặt hay công nợ nhà cung cấp, nhưng vẫn lưu đầy đủ Giá vốn để tính đúng Lợi nhuận khi bán ra."],
    ]
    return _excel.build_xlsx_workbook([
        ("Ton_Dau_Ky", rows, _OPENING_WIDTHS),
        ("Huong_Dan", guide_rows, [32, 95]),
    ])


def _map_opening_columns(header_row: list[Any]) -> dict[str, int]:
    aliases = {
        "sku": ("ma sku", "sku", "ma hang hoa", "ma hang", "ma thuoc"),
        "barcode": ("ma vach", "barcode", "ean", "ean13"),
        "name": ("ten thuoc", "ten hang hoa", "ten hang", "ten san pham", "hang hoa", "medicine_name", "ten"),
        "active_ingredient": ("hoat chat", "thanh phan"),
        "category": ("nhom thuoc", "nhom hang", "danh muc", "nhom", "category"),
        "product_type": ("phan loai", "loai thuoc", "loai sp", "loai san pham", "ke don", "rx", "product_type"),
        "base_unit": ("don vi ban", "dv ban", "dvb", "don vi tinh", "dvt", "don vi nho nhat"),
        "import_unit": ("don vi nhap", "dv nhap", "dvn", "quy cach nhap"),
        "conversion_factor": ("quy doi", "he so quy doi", "he so", "conversion"),
        "batch_no": ("so lo", "lo sx", "ma lo", "lo", "batch"),
        "expiry_date": ("han su dung", "hsd", "ngay het han", "han dung", "expiry"),
        "qty": ("so luong ton", "ton dau ky", "ton hop le", "so luong", "sl ton", "sl nhap", "ton kho", "ton", "quantity", "sl"),
        "import_price": ("gia von", "gia nhap", "don gia von", "don gia nhap", "import price"),
        "sale_price": ("gia ban le", "gia ban", "don gia ban", "sale price"),
        "min_stock": ("dinh muc toi thieu", "dinh muc", "ton toi thieu", "min stock"),
    }
    col_map: dict[str, int] = {}
    norm_headers = [_excel.strip_vi_accents(str(h or "")).strip() for h in header_row]
    for field, keys in aliases.items():
        # First pass: exact header match; second pass: substring match
        matched_idx = None
        for idx, h in enumerate(norm_headers):
            if h and any(k == h for k in keys):
                matched_idx = idx
                break
        if matched_idx is None:
            for idx, h in enumerate(norm_headers):
                if h and any(k in h for k in keys) and idx not in col_map.values():
                    matched_idx = idx
                    break
        if matched_idx is not None:
            col_map[field] = matched_idx
    return col_map


_UNIT_NORMALIZE_MAP: dict[str, str] = {
    "lo": "Lọ",
    "lọ": "Lọ",
    "tub": "Tuýp",
    "tuyp": "Tuýp",
    "túyp": "Tuýp",
    "tuýp": "Tuýp",
    "tubv": "Tuýp",
    "tuip": "Tuýp",
    "vien": "Viên",
    "viên": "Viên",
    "hop": "Hộp",
    "hộp": "Hộp",
    "vi": "Vỉ",
    "vỉ": "Vỉ",
    "goi": "Gói",
    "gói": "Gói",
    "chai": "Chai",
    "cai": "Cái",
    "cái": "Cái",
    "chiec": "Chiếc",
    "chiếc": "Chiếc",
    "bich": "Bịch",
    "bịch": "Bịch",
    "bo": "Bộ",
    "bộ": "Bộ",
    "cuon": "Cuộn",
    "cuộn": "Cuộn",
    "hu": "Hũ",
    "hũ": "Hũ",
    "mieng": "Miếng",
    "miếng": "Miếng",
    "que": "Que",
    "thoi": "Thỏi",
    "thỏi": "Thỏi",
    "binh": "Bình",
    "bình": "Bình",
    "banh": "Bánh",
    "bánh": "Bánh",
    "la": "Lá",
    "lá": "Lá",
    "lieu": "Liều",
    "liều": "Liều",
    "ong": "Ống",
    "ống": "Ống",
    "tui": "Túi",
    "túi": "Túi",
}


def normalize_unit(raw_unit: Any, default: str = "Cái") -> str:
    s = str(raw_unit or "").strip()
    if not s:
        return default
    low = _excel.strip_vi_accents(s)
    return _UNIT_NORMALIZE_MAP.get(low, s)


VALID_PRODUCT_TYPES = ("rx", "otc", "tpcn", "cosmetic", "supply")
PRODUCT_TYPE_LABELS = {
    "rx": "Thuốc kê đơn (Rx)",
    "otc": "Thuốc không kê đơn",
    "tpcn": "Thực phẩm chức năng",
    "cosmetic": "Dược mỹ phẩm",
    "supply": "Vật tư y tế",
}


def _compile_keywords(keywords: tuple[str, ...]) -> re.Pattern[str]:
    parts: list[str] = []
    for k in keywords:
        if k.startswith("raw:"):
            parts.append(f"(?:{k[4:]})")
        else:
            parts.append(rf"(?<![a-z0-9]){re.escape(k)}(?![a-z0-9])")
    return re.compile("|".join(parts))


_RE_SYRINGE = _compile_keywords((
    "bom tiem", "bom tieu duong", "kim tiem", "kim lay thuoc", "kim buom", "kim cham cuu",
    "kim trich mau", "ultra fine", "novofine",
))

_RE_RX_EXPLICIT = _compile_keywords((
    "dich truyen", "ong tiem", r"raw:\btiem\b", "cerebrolysin", "efferalgan co",
    "effer -paramax", "ultracet", "kali clorid", "kalium chloratum", "ringerlactat",
    "lidocain 10%", "fortrans", "ketosteril",
))

_RE_SUPPLY = _compile_keywords((
    "bang ca nhan", "bang dinh", "bang keo giay", "urgopore", "urgosyval", "urgosterile", "urgo",
    "bang thun", "bang chun", "bang co dinh", "dai bo dau goi", "dan co tay", "bang vo trung",
    "gac phau thuat", "gac cau", "gac ro luoi", "gac xo", "gac plaid", "gac cu au", "gac pt", "gac tt", "ugo tana",
    "bong bach tuyet", "bong tam con", "bong vien", "bong tai", "bong tam", "tam bong",
    "bong tay trang", "gang tay", "latex gloves", "mu giay y te",
    "khau trang", "3d mask", "kf94", "kf 94", "o2 mask", "green o2",
    "bao cao su", "bcs", "durex", "okamoto", "krabi", "sagami", "muteki", "playah",
    "gel boi tron", "ritex", "ky gel", "k-y",
    "que thu", "que test", "thu trung", "test ma tuy", "quick 3", "on call plus", "on call pluss", "on call advance",
    "may ha", "may huyet ap", "may do huyet ap", "may thu tieu duong", "spo2",
    "nhiet do thuy ngan", "nhiet do dien tu", "nhiet ke", "panh y te", "keo y te",
    "tui dung nuoc tieu", "day truyen dich", "song folay", "hop chia thuoc",
    "cao luoi", "hut mui", "thuoc do chieu cao", "dau rua mui", "binh rua mui",
    "que de luoi", "tui chuom", "binh xit lanh",
    "tam chi nha khoa", "chi to nha khoa", "chi nha khoa", "chi luoc", "chi okamura", "oral b", "oraltana",
    "ban chai danh rang", "ban chai sensodyne",
    "bvs", "younggirl", "uucare", "doctor care",
    "mieng dan", "dan ha sot", "cooling sheet", "cool patch", "khan ha sot", "dan giu nhiet",
    "dan say xe", "dan mun", "zilgo", "salonpas", "salonsip", "ecosip", "tiger balm plaster", "cao dan lanh",
    "con y te", "con 70", "con 90", "con xit", "con xoa bop", "oxy gia", "asirub", "clinhands",
    "nacurgo", "multidex",
    "sterimar", "xit mui ion muoi", "fysoline", "nebusal", "nebial", "humer", "xisat", "novopetie",
    "vesinh mui", "ve sinh mui", "rua mui", "nacl 0.9%", "nacl 0,9%", "nacl 10ml", "natri 0,9%",
    "natri clorid", "natriclorid", "vien muoi tinh", "muoi rua mui", "muoi cat linh", "muoi y te",
    "dksalt", "rua mat novotane", "num ve sinh mui", "clyster", "thut3g", "xit sau rang hikid",
    "soffell", "anti muoi", "phi van chuyen", "chiet khau thuong mai", "tien thue", "sakamura",
))

_RE_COSMETIC = _compile_keywords((
    "sua rua mat", "srm", "cetaphil", "cerave", "nuoc tay trang", "nivea",
    "dau goi", "dau xa", "dau nguyen goi", "goi nguyen xuan", "goi kho", "asi drybath",
    "nguyen xuan", "thai duong 7", "td3", "td7", "thorakao", "ad hair",
    "sua tam", "lactacyd", "saforelle", "intimate", "intima", "femtima", "da huong",
    "ddvs", "bot ve sinh", "dung dich ve sinh", "vesinh phu nu",
    "son duong", "lipice", "mat na han quoc", "phim tham dau", "giay tham dau",
    "kem chong nang", "chong nang", "sunplay", "hydro boost", "johnson", "johnsons", "phan rom",
    "vaselin", "vaseline", "vasline", "sap ne", "sap duong am", "got sen", "nipcare",
    "lan khu mui", "lan nach", "xit khu mui", "trapha spray", "etiaxil", "zuchi", "aquaselin",
    "kem duong", "kem danh rang", "kdr", "sensodyne", "sensosyne", "lacalut", "eucryl", "valentine kem",
    "nuoc suc mieng", "nuoc sm", "listerine", "listerin", "nsm vskin", "nsm", "smc suc mieng",
    "derma forte", "megaduo", "gelacmeigel", "sodermix", "dermatix", "hiruscar", "scarz",
    "contractubex", "tabiseo", "keloid", "scars", "fasthealz", "gel triseo", "gel giam seo",
    "gel boi da", "kem nghe", "yoosun", "kutieskin", "sudo cream", "diap an nhi", "diep an nhi",
    "trisula", "yosanob", "xa bong", "ziaja", "acovax", "acnovax",
    "shintinsof", "shitinsof", "shitisof", "xit ve sinh da", "nasanes",
    "jasunny", "selsun", "snowclear", "climpirox", "ciclo faha", "danisil", "cromix",
    "remos xit xua muoi",
))

_RE_COSMETIC_RX_OVERRIDE = _compile_keywords((
    "clindamycin", "adapalene", "klenzit", "betamethason", "methylprednisolon",
))

_RE_ANTIVIRAL_RX = _compile_keywords(("acypes", "agiclovir", "tamiflu", "flustad", "oseltamivir", "tenofovir"))
_RE_ANTIVIRAL_OTC = _compile_keywords(("mediclovir", "avircrem"))

_RE_ANTIFUNGAL_RX = _compile_keywords(("diflucan", "pyme fucan", "fluconazol", "sporal", "trifungi", "itraconazol", "griseopulvin", "griseofulvin"))
_RE_ANTIFUNGAL_OTC = _compile_keywords(("ketoconazol", "ketoconazole", "nizoral", "canesten", "clotrimazol", "terbinafin", "terbiskin", "ciclopirox", "nystatin", "nyst com", "con hac lao", "asa"))

_RE_OBGYN_RX = _compile_keywords((
    "neo tergynan", "neo penotran", "polygynax", "miko penotran", "vaginapoly", "tekynan", "valygyno",
    "vaginax", "gynoflor", "vigirmazole", "methylergo",
    "duphaston", "utrogestan", "cyclogest", "orgametril", "valiera", "progynova", "cyclo progynova",
    "diane 35", "marvelon", "mercilon", "yasmin", "regulon", "rigevidon", "drosperin",
    "newchoice", "avalo", "postinor", "estraceptin", "trifeme", "osalte", "myspa",
))
_RE_OBGYN_OTC = _compile_keywords(("canday dat", "chimitol", "gynofar", "novofemi"))

_RE_ENT_EYE_RX = _compile_keywords((
    "cravit", "tobrex", "tobradex", "maxitrol", "oflovid", "ileffexime", "tetracyclin 1% mo tra mat",
    "collydexa", "nemydexan", "mepoly", "polydexa", "metobra", "tobidex", "flumetholon",
    "hadocort d", "avamys", "elossy", "alegysal", "neomezols", "gentamycin", "tobramycin",
))

_RE_DERMA_RX = _compile_keywords((
    "fucidin", "fusidic", "axcel fucidic", "bactroban", "bactronil", "derimucin", "atimupicin", "mupirocin",
    "silver sulfadiazine", "sliver- liva", "maxxacne c", "clindamycin 1%",
    "betamethason", "fucicort", "fucidin h", "gentrisone", "gentridecme", "silkron", "silkeron",
    "tomax", "dibetalic", "asosalic", "trangala", "daivobet", "xamiol", "momate", "knevate", "demovat",
    "flucinar", "fluocinolon", "halox", "nirozan", "climvate", "tacropic", "hadocort", "bantet",
    "benzicort", "dermakul", "feramin", "gynofen", "micuten", "neutasol", "calcrem", "furmet",
    "lifedovate", "protoloc", "hydrocortisone", "klenzit", "azanex", "adapalene", "acnotin",
    "isotretinoin", "philcomozel", "pesancort", "soslac", "amcilon", "neciomex", "enoti",
    "bocinor", "topolac", "xifaleld",
))

_RE_ABX_SYSTEMIC_RX = _compile_keywords((
    "raw:(?<![a-z0-9])amox[a-z0-9]*", "augmentin", "augxicine", "augbactam", "auclatyl", "auclatinyl", "curam", "klamentin", "taromentin",
    "ampicillin", "cephalexin", "cefuroxim", "cefurovid", "zinnat", "cefixim", "cefixime", "atasic", "mactaxim",
    "illixime", "cefpodoxim", "cefaclor", "ceclor", "cefprozil", "cefprozin", "pricefil", "cefdinir", "zebacef",
    "cefpivoxil", "direntab", "ceftibuten", "cefbuten",
    "azithromycin", "zitromax", "azicine", "pyme azi", "neazi", "zaromax",
    "clarithromycin", "clarythromycin", "klacid", "clabact",
    "erythromycin", "erylink", "novomycin",
    "ciprofloxacin", "ciproflxacin", "ciprobay", "ciprom", "scanax", "savi cipro",
    "levofloxacin", "tavanic", "maclevo", "ofloxacin",
    "metronidazol", "metronidazole", "flagyl", "naphacogyl", "franrogyl", "rodogyl", "metrogyl", "gerdogyl",
    "clindamycin", "dalacin c", "zurer", "lincomycin", "cloramphenicol", "doxycycline", "doxycyclin",
    "tetracyclin", "biseptol", "trimeseptol", "penicilin", "penicillin",
))

_RE_CORTICOID_SYSTEMIC_RX = _compile_keywords((
    "methylprednisolon", "methylprednisolone", "medrol", "medlon", "solu medrol", "depo medrol",
    "prednisolon", "pred-new", "metasone", "mekocetin", "daleston d",
))

_RE_PAIN_MSK_GOUT_RX = _compile_keywords((
    "etoricoxib", "arcoxia", "magrax", "magra", "celecoxib", "celebrex", "zencox", "piroxicam",
    "meloxicam", "mobic", "meloxboston", "diclofenac", "voltarel", "dolfenal", "hasanbin",
    "alaxan", "myonal", "eperison", "waisan", "mydocalm", "mecabamol", "tolperison", "zabavnik",
    "salgad", "fosamax", "bonasol", "allopurinol", "forgout", "febustad", "uloxoric", "colchicin", "cocilone",
))

_RE_RESP_RX = _compile_keywords(("ventolin", "berodual", "bambec", "montelukast", "singulair", "montiget", "derdiyok", "leukas", "seretide", "pulmicort", "babycanyl"))

_RE_CARDIO_RX = _compile_keywords((
    "amlodipin", "amlor", "stadovas", "nifedipin", "nifephabaco", "nifehexan", "felodipin", "plendil",
    "lisinopril", "zestril", "lisonorm", "enalapril", "ednyt", "captopril",
    "coversyl", "coveram", "viacoram", "cozaar", "lostad", "raw:(?<![a-z0-9])exforge[a-z0-9]*",
    "diovan", "co diovan", "micardis", "twynsta", "telmisartan", "irbesartan", "aprovel",
    "concor", "bisoprolol", "atenolol", "betaloc", "egilok", "nebilet",
    "furosemid", "verospiron", "natrilix", "natrixam", "dopegyt", "vastarel", "procoralan", "uperio",
    "atorvastatin", "lipitor", "lipistad", "lipvar", "rosuvastatin", "crestor", "simvastatin", "lipanthyl",
    "xarelto", "xabantk", "plavix", "azenmarol", "aspirin 81", "aspirin 81mg", "aspirin 100",
    "transamin", "medisamin", "blosatin", "devodil", "fluzinstad", "ebitac",
))

_RE_ENDO_METAB_RX = _compile_keywords(("glucophage", "glucovance", "diamicron", "janumet", "jardiance", "xigduo", "metformin", "levothyrox", "berlthyrox", "thyrozol", "orlistat"))
_RE_URO_MEN_RX = _compile_keywords(("xatral", "avodart", "dutased", "viagra", "adagrin", "sildenafil", "sife", "itsup", "walenafil", "adenafil", "welgra", "tadalafil", "spciafil", "loxmen"))

_RE_GI_RX = _compile_keywords((
    "esomeprazol", "nexium", "stadnex", "jiracek", "omeprazol", "omeprazole", "ovac", "opedulox",
    "pantoloc", "lansoprazol", "lansoprazole", "gastevin", "pariet", "barole", "reprat", "cimetidin",
    "motilium", "motimilum", "mobium", "domperidon", "metoclopramid", "kanausin", "perimirane",
    "elthon", "debridat", "debutinat", "meteospasmyl", "dogastrol", "phill urso",
))

_RE_NEURO_RX = _compile_keywords((
    "lyrica", "pregabakern", "pegaset", "neurontin", "gabahasan", "neubatel", "amitriptylin",
    "mirzaten", "seroquel", "zapnex", "grandaxin", "dalekin", "zopistad", "nivalin",
    "fopesul", "piracetam", "agicetam", "pracetam", "nootryl", "kacetam", "mekotropyl", "neurocetam",
    "citi 500", "cavinton", "stugeron", "cinnarizine",
    "sibetinic", "siberizin", "betaserc", "tanganil 500/5ml",
))

_RE_TPCN = _compile_keywords((
    "tpcn", "vitamin", "vitamine", "multivitamin", "vitacap", "vitabon", "aquadetrim", "d3", "k2",
    "ceelin", "cevit", "berocca", "bequantene", "scanneuron", "neutrivit", "trineuron", "folacid",
    "canxi", "calcium", "canxinano", "canxifishel", "calcimin", "calkid", "ostelin", "nextg cal",
    "briozcal", "corbie", "corbiere", "pozocal", "bc complex", "ascorbic",
    "osteflex", "glucosamin", "glucosamine", "min flex", "viartril", "piascledin", "althax",
    "zinc", "zin c", "farzincol", "novozine", "eurozinc", "atp -znkid", "conipa", "kem biotin", "kem vpc",
    "fero", "fogyma", "ferricure", "chely ferr", "tardyferon", "hemopoly", "fe - in", "duvita",
    "magie", "magne", "magesium", "magnesi", "magnesium", "mgb6", "doppelherz", "3b", "vista-b", "enervon",
    "upsa c", "plusssz", "sui bolero", "yo vital", "c sui", "cadimin", "b complex c", "vita c",
    "keo deo", "keo c", "keo com", "keo gung", "keo trung", "keo ngam", "sensa cool",
    "omega", "dha", "dau ca", "vinaga", "alaska", "blackmores", "enat 400", "selen plus",
    "collagen", "biotin", "l-cystine", "l _ cystine", "glutathion", "enzicoba", "ubih", "ubiheal", "coenzym",
    "yen sao", "sam nhung", "alipas", "rocket", "bao xuan", "xtraman", "trueman", "true man",
    "an than", "ngu ngon", "sleep night", "sleepmax", "mimosa", "rotunda", "stilux", "trasleepy",
    "bo than kinh", "an tam ngu ngon", "de ngu",
    "hoat huyet", "bo nao", "ginkgo", "huginko", "otiv", "cebraton", "dasbrain", "olive", "nadogink",
    "nadocolin", "cholina", "double care", "tuan hoan nao", "vuong nao khang", "vuong tam an",
    "kim thinh", "ha ap ich nhan", "thang ap", "mo mau tam binh", "diabetna", "dk-betics",
    "bonidiabet", "td care", "an duong glucose", "blood sugar", "diasu bet", "boni vein", "aqua vein",
    "boni men", "boni seal", "boni smok",
    "bo gan", "giai doc gan", "boganic", "anbaliv", "silymarin", "silygamma", "silygin", "hepamax",
    "hepasyzin", "livosil", "iganin", "eganin", "fortec", "ca gai leo", "diep ha chau", "cumargold",
    "trinh nu hoang cung", "hoang cung trinh nu", "giai ruou", "ich mau", "bao khi khang",
    "vien khop", "vien gout", "vinaguut", "dai trang tam binh", "dai trang nam duoc",
    "trang phuc linh", "khuong thao dan", "cot thoai vuong", "ich than vuong", "ich tam khang",
    "ich nieu khang", "kim dom khang", "vuong nieu", "hoan nieu vuong", "khang vi tue linh",
    "binh vi", "trang vi khang", "an nhiet vuong", "hoan quy ty", "thap toan dai bo",
    "ba giang", "ha thu o", "luc vi", "loi sua", "cai sua", "koras", "an kinh bo huyet",
    "dieu kinh ich huyet", "bo huyet dieu kinh", "bonnew",
    "midu menaq7", "procare", "ova q1", "activfertil", "lady balance", "ladyformine", "wonderful women",
    "neubria", "optibac", "livecool", "livespo", "lvivesanfo", "lactomin", "bio acimin", "bio-acimin",
    "antibio", "enter probio", "enter will", "entero gran", "men vi sinh", "men tieu hoa", "men phu khoa",
    "inoprotics", "korea 7 enzyme", "bifisanfo",
    "fiberuni", "chat xo", "nippikid", "pediakid", "philatop", "philaatk", "beejoko",
    "thymozin", "thymobilin", "thymo atk", "keo ong", "tigerbee", "speckid", "d'life", "suveal",
    "sua recova", "che sam", "che thanh nhiet", "actiso", "acitso", "dong trung", "mat ong",
    "dizzo", "pharkavita", "tanakan", "homtamin", "ginseng", "gingseng", "vingseng", "prostate",
    "xmas candy", "malisa", "abu adi", "abu abi", "rutin", "timbov", "beetamin", "vita3b",
    "siro an ngon", "siro an ngu", "bo phoi", "an bao", "tottri", "cotri pro", "hemoclin", "proctolog", "proctogel",
    "vinahen", "duong glucose", "nucleo", "bonlutin", "tiducap", "long huyet", "an thao",
    "dipartate", "saffron", "caduva", "kosava", "vita queen", "xomin", "king speed", "nqv- daily",
    "pino", "eric 30v", "ginki", "pablo", "su - tm", "cqc -", "best gsv", "jointmeno", "subaba", "ares",
    "vita eyes", "bilomag", "acnacare", "central premium", "ladocare", "tobigold", "siliver plus",
    "tonigin", "vinafolin", "dan sam tam that", "tametop", "cebrium", "mezathin",
    "lasam", "bo mat", "sang mat", "cao cay gam", "kim tien thao", "thien su ho tam dan", "estromineral",
    "vuong hoat", "viganam", "protri extra", "alpha babytrim", "mach vanh", "didicera",
    "spots drink", "ion drink", "oze sports", "pocari", "bu dien giai",
))

_RE_TPCN_ACCENTED_RAW = re.compile(r"(?<![a-z0-9\u00c0-\u1ef9])(?:kẽm|sắt|trà)(?![a-z0-9\u00c0-\u1ef9])")

_RE_OTC_PAIN = _compile_keywords((
    "paracetamol", "panadol", "hapacol", "efferalgan", "paralmax", "glotadol", "phaanedol",
    "phazandol", "falgankid", "mexcold", "sara", "tiffy", "decolgen", "ameflu", "rhumenol",
    "atussin", "adkold", "coldacmin", "biviflu", "cam xuyen huong", "cam cum", "vingen",
    "ibuprofen", "brufen", "mofen", "pacemin", "aspirin ph8", "pabemin",
))

_RE_OTC_ENZYME_BALM = _compile_keywords((
    "alphachymotrypsin", "alpha choay", "alphatrypa", "bromelain", "bropazym", "katrypsin", "danzem",
    "serapid", "fastum", "voltaren emulgel", "deep heat", "tiger balm", "cao sao vang",
    "dau gio", "dau phat linh", "dau cu la", "cao bach ho", "dau gung", "dau singapo", "dau thai do", "dau khuynh diep",
))

_RE_OTC_EYE_ENT = _compile_keywords((
    "osla", "v.rohto", "vrohto", "eyelight", "sanlein", "sancoba", "systane", "refresh tears", "greelux",
    "liposic", "vismed", "efticol", "kary uni", "gilan", "hyranplus", "tearbalan", "eyegel", "eyetamin",
    "myovit", "ophtic", "otipax", "otic", "otinax", "naphazolin", "otrivin", "coldi b", "jazxylo",
    "xylogen", "otilin", "dophazolin", "sinus", "hadoxyl", "thong xoang", "an xoang", "zenko",
    "softkids", "xit mui momisee", "mucome", "denicol",
))

_RE_OTC_RESP = _compile_keywords((
    "acetylcystein", "acemuc", "exomuc", "acc", "stacytine", "ambroxol", "halixol", "repixon",
    "befabrol", "amucopect", "bromhexin", "bisolvon", "terpin", "haterpin", "theralene", "alimemazin",
    "atilen", "atilene", "loratadin", "loratadine", "lorabipha", "clarityne", "ayale", "hysdin",
    "cetirizin", "cetirizine", "zytec", "kacerin", "fexofenadin", "telfast", "telfor", "xonatrix", "agimfast",
    "desloratadin", "aerius", "rinofil", "clorpheniramin", "chlorpheniramine", "bilastin", "bilaxten",
    "rupafin", "xyzal", "strepsils", "strepsil", "dorithricin", "difflam", "tyrotab", "prostamed",
    "la han qua", "bach bo", "prospan", "bao thanh", "ich nhi", "bo phe", "ich phe khang", "bao phe nhi",
    "eugica", "euginga", "eucas", "heviho", "slaska", "methorphan", "methophan", "novocough", "babycough",
    "xit hong", "ngam ho", "ho astex", "ho ph", "thuoc ho", "coje ho", "tanacol", "siroho", "siro ho",
    "sos cough", "metro ho", "kien phe", "thien mai", "sotstop", "zecacool", "ong hit sao vang",
    "ong hit duoc lieu", "ohite", "nhiet mieng", "kamizetap", "kaminzetad", "kamistad", "oracortia",
    "aqua care nano bac", "bozypaine", "medoral", "betadin xit hong", "betadin suc hong", "mekotricin", "topralsin",
))

_RE_OTC_GI = _compile_keywords((
    "berberin", "berberine", "ber duong", "loperamid", "loperamide", "imodium", "lopran", "flamipio",
    "lopradium", "smecta", "oresol", "gaviscon", "phosphalugel", "yumangel", "forlax", "duphalac",
    "bisacodyl", "sorbitol", "espumisan", "albendazol", "mebendazol", "mebendazole", "fugacar",
    "zenitik", "azoltel", "lodegald", "hidrasec", "carbogo", "than hoat", "microclismi",
    "enterogermina", "biolac", "biolactomin", "biosuptyl", "lacteol", "bioflora", "alumimax",
    "trimafort", "gellux", "sanfolugel", "meza", "mezapulgit", "kremil", "trymo", "gastromoti",
    "koras da day", "da day ht maxx", "maltagit", "novolax", "buscopan",
    "moc hoa trang", "nabicar", "ovalax", "no spa", "no-spa", "nospa", "alverin",
    "spas-agi", "nhuan tao", "gynapax", "giun", "asigastrogit", "bacillus", "biotic clausii",
    "midasol", "mictablue", "domitazol",
))

_RE_OTC_DERMA = _compile_keywords((
    "bepanthen", "panthenol", "remos ib", "povidin", "povidon", "pvp iodine", "betadin", "dep nuoc",
    "xanh methylen", "ho nuoc", "biafine", "salicylic", "kedermfa", "dermaton", "cromix scabies",
    "su bac", "nano bac", "aladin", "kem oxyd", "hirudoid", "eskar",
))

_RE_OTC_NEURO = _compile_keywords(("tanganil", "tanponai", "maleutyl", "dimenhydrinat", "vomina", "nautamine", "say xe", "methycoban", "methylcobalamin"))


def _sku_prefix_for_type(ptype: str) -> str:
    return {"supply": "VT", "cosmetic": "MP", "tpcn": "TP"}.get(ptype, "TH")


def classify_product_by_name(name: str, existing_category: str = "") -> tuple[str, str, str]:
    """Return (product_type, category, sku_prefix) for any Vietnamese pharmacy item name.

    product_type is one of: 'rx', 'otc', 'tpcn', 'cosmetic', 'supply'.
    """
    raw = str(name or "").strip()
    cat_clean = str(existing_category or "").strip()
    s = _excel.strip_vi_accents(raw)

    def _pick(default_cat: str) -> str:
        return cat_clean if cat_clean and cat_clean != "Thuốc khác" else default_cat

    if _RE_SYRINGE.search(s):
        return "supply", _pick("Vật tư y tế"), "VT"
    if _RE_RX_EXPLICIT.search(s):
        if "tanganil" in s or "nucleo" in s:
            return "rx", _pick("Thần kinh - Tuần hoàn não"), "TH"
        if "diclofenac" in s or "ultracet" in s or "efferalgan" in s or "effer" in s or "lidocain" in s:
            return "rx", _pick("Giảm đau - Cơ xương khớp"), "TH"
        if "solu medrol" in s or "depo medrol" in s:
            return "rx", _pick("Corticoid - Kháng viêm"), "TH"
        if "vitamin" in s:
            return "rx", _pick("Vitamin & Khoáng chất (Tiêm)"), "TH"
        if "fortrans" in s:
            return "rx", _pick("Tiêu hóa"), "TH"
        if "kali clorid" in s or "kalium" in s:
            return "rx", _pick("Tim mạch"), "TH"
        return "rx", _pick("Thuốc kê đơn khác"), "TH"
    if _RE_SUPPLY.search(s):
        return "supply", _pick("Vật tư y tế"), "VT"
    if _RE_COSMETIC.search(s) and not _RE_COSMETIC_RX_OVERRIDE.search(s):
        return "cosmetic", _pick("Dược mỹ phẩm"), "MP"

    # Separate Rx & OTC pharmacology classes cleanly (Kháng virus != Kháng sinh != Kháng nấm!)
    if "acyclovir" in s or "aciclovir" in s:
        if any(k in s for k in ("5g", "2g", "cream", "tube", "boi")):
            return "otc", _pick("Kháng virus"), "TH"
        return "rx", _pick("Kháng virus"), "TH"
    if _RE_ANTIVIRAL_RX.search(s):
        return "rx", _pick("Kháng virus"), "TH"
    if _RE_ANTIVIRAL_OTC.search(s):
        return "otc", _pick("Kháng virus"), "TH"

    if _RE_OBGYN_RX.search(s):
        return "rx", _pick("Phụ khoa - Nội tiết nữ"), "TH"
    if _RE_ENT_EYE_RX.search(s):
        return "rx", _pick("Mắt - Tai - Mũi"), "TH"
    if _RE_DERMA_RX.search(s):
        return "rx", _pick("Da liễu"), "TH"
    if _RE_CORTICOID_SYSTEMIC_RX.search(s):
        return "rx", _pick("Corticoid - Kháng viêm"), "TH"
    if _RE_ANTIFUNGAL_RX.search(s):
        return "rx", _pick("Kháng nấm"), "TH"
    if _RE_ABX_SYSTEMIC_RX.search(s):
        return "rx", _pick("Kháng sinh"), "TH"
    if _RE_RESP_RX.search(s):
        return "rx", _pick("Hô hấp - Dị ứng"), "TH"
    if _RE_CARDIO_RX.search(s):
        return "rx", _pick("Tim mạch"), "TH"
    if _RE_ENDO_METAB_RX.search(s):
        return "rx", _pick("Tiểu đường - Nội tiết"), "TH"
    if _RE_URO_MEN_RX.search(s):
        return "rx", _pick("Tiết niệu - Nam khoa"), "TH"
    if _RE_PAIN_MSK_GOUT_RX.search(s):
        return "rx", _pick("Giảm đau - Cơ xương khớp"), "TH"
    if _RE_GI_RX.search(s):
        return "rx", _pick("Tiêu hóa"), "TH"
    if _RE_NEURO_RX.search(s):
        return "rx", _pick("Thần kinh - Tuần hoàn não"), "TH"

    # OTC specific classes
    if _RE_ANTIFUNGAL_OTC.search(s):
        return "otc", _pick("Kháng nấm"), "TH"
    if _RE_OBGYN_OTC.search(s):
        return "otc", _pick("Phụ khoa - Nội tiết nữ"), "TH"
    if _RE_OTC_GI.search(s):
        return "otc", _pick("Tiêu hóa"), "TH"
    if _RE_OTC_PAIN.search(s):
        return "otc", _pick("Giảm đau - Hạ sốt"), "TH"
    if _RE_OTC_ENZYME_BALM.search(s):
        return "otc", _pick("Giảm đau - Cơ xương khớp"), "TH"
    if _RE_OTC_EYE_ENT.search(s):
        return "otc", _pick("Mắt - Tai - Mũi"), "TH"
    if _RE_OTC_RESP.search(s):
        return "otc", _pick("Hô hấp - Dị ứng"), "TH"
    if _RE_OTC_DERMA.search(s):
        return "otc", _pick("Da liễu"), "TH"
    if _RE_OTC_NEURO.search(s):
        return "otc", _pick("Thần kinh - Tuần hoàn não"), "TH"
    if _RE_TPCN.search(s) or (_RE_TPCN_ACCENTED_RAW.search(raw.lower()) and "kem oxyd" not in s):
        return "tpcn", _pick("Vitamin & TPCN"), "TP"

    if cat_clean:
        clow = _excel.strip_vi_accents(cat_clean)
        if "vat tu" in clow or "tbyt" in clow:
            return "supply", cat_clean, "VT"
        if "my pham" in clow:
            return "cosmetic", cat_clean, "MP"
        if "vitamin" in clow or "tpcn" in clow or "bo sung" in clow:
            return "tpcn", cat_clean, "TP"
    return "otc", (cat_clean or "Thuốc khác"), "TH"


def infer_category_and_prefix(name: str, existing_category: str = "") -> tuple[str, str]:
    """Classify medicine/product into a readable category + memorable SKU prefix (TH/VT/TP/MP)."""
    _, category, sku_pfx = classify_product_by_name(name, existing_category)
    return category, sku_pfx


def next_readable_sku(conn: sqlite3.Connection, prefix: str, used_skus: set[str] | None = None) -> str:
    pfx = re.sub(r"[^A-Z0-9]", "", prefix.upper()) or "TH"
    rows = conn.execute("SELECT sku FROM medicines WHERE sku LIKE ?", (f"{pfx}%",)).fetchall()
    max_num = 0
    pat = re.compile(rf"^{re.escape(pfx)}(\d+)$")
    for r in rows:
        m = pat.match(str(r["sku"] or "").upper())
        if m:
            max_num = max(max_num, int(m.group(1)))
    if used_skus:
        for s in used_skus:
            m = pat.match(s.upper())
            if m:
                max_num = max(max_num, int(m.group(1)))
    cand_num = max_num + 1
    while True:
        cand = f"{pfx}{cand_num:04d}"
        if (used_skus is None or cand not in used_skus) and not conn.execute(
            "SELECT 1 FROM medicines WHERE LOWER(sku) = LOWER(?)", (cand,)
        ).fetchone():
            if used_skus is not None:
                used_skus.add(cand)
            return cand
        cand_num += 1


def _normalize_product_type_cell(raw_val: Any, name: str = "", category: str = "") -> str:
    s = _excel.strip_vi_accents(str(raw_val or ""))
    if s:
        if s in VALID_PRODUCT_TYPES:
            return s
        if "vat tu" in s or "tbyt" in s or s in ("vt", "vtyt"):
            return "supply"
        if "my pham" in s or "duoc my pham" in s or s == "mp":
            return "cosmetic"
        if "tpcn" in s or "thuc pham" in s or "bo sung" in s:
            return "tpcn"
        if s in ("rx", "ke don", "1", "true", "co") or ("ke don" in s and "khong" not in s):
            return "rx"
        if "khong ke don" in s or s == "otc":
            return "otc"
    if name:
        return classify_product_by_name(name, category)[0]
    return "otc"


def parse_opening_stock_file(conn: sqlite3.Connection, data: dict[str, Any]) -> dict[str, Any]:
    filename = str(data.get("filename") or "").strip()
    b64_raw = str(data.get("content_base64") or "").strip()
    if not b64_raw:
        raise ValueError("Chưa có dữ liệu file tải lên.")
    if "," in b64_raw and b64_raw.startswith("data:"):
        b64_raw = b64_raw.split(",", 1)[1]
    try:
        raw_bytes = base64.b64decode(b64_raw)
    except Exception as exc:
        raise ValueError("Dữ liệu file tải lên không đúng định dạng base64.") from exc

    raw_rows = _excel.read_spreadsheet_rows(filename or "ton_dau_ky.xlsx", raw_bytes)
    non_empty = [r for r in raw_rows if any(str(c or "").strip() != "" for c in r)]
    if not non_empty:
        raise ValueError("File Excel không có dòng dữ liệu nào.")

    header_idx = 0
    col_map: dict[str, int] = {}
    for i, r in enumerate(non_empty[:10]):
        candidate = _map_opening_columns(r)
        if "name" in candidate and ("qty" in candidate or "expiry_date" in candidate or "import_price" in candidate):
            header_idx = i
            col_map = candidate
            break
    if not col_map or "name" not in col_map:
        raise ValueError(
            "Không nhận diện được cột 'Tên thuốc / Hàng hóa' trong file. Chị tải File Excel mẫu của phần mềm để đúng tiêu đề cột nhé!"
        )

    meds = conn.execute("SELECT * FROM medicines").fetchall()
    by_barcode = {str(m["barcode"]).strip(): m for m in meds if m["barcode"]}
    by_sku = {str(m["sku"]).strip().lower(): m for m in meds if m["sku"]}
    by_name = {str(m["name"]).strip().lower(): m for m in meds if m["name"]}

    today_str = _today().strftime("%Y-%m-%d")
    default_expiry_str = (_today() + timedelta(days=365)).strftime("%Y-%m-%d")
    has_expiry_col = "expiry_date" in col_map
    has_sale_col = "sale_price" in col_map
    auto_batch_tag = _today().strftime("TDK%y%m")
    parsed_rows: list[dict[str, Any]] = []
    used_preview_skus: set[str] = {str(m["sku"]).strip().upper() for m in meds if m["sku"]}

    def _cell(r: list[Any], key: str) -> Any:
        ci = col_map.get(key)
        return r[ci] if ci is not None and ci < len(r) else ""

    for row_num, r in enumerate(non_empty[header_idx + 1 :], start=header_idx + 2):
        name = str(_cell(r, "name") or "").strip()
        raw_sku_cell = str(_cell(r, "sku") or "").strip()
        barcode = str(_cell(r, "barcode") or "").strip()
        if not name and not raw_sku_cell and not barcode:
            continue
        if re.fullmatch(r"\(\d+\)", name):
            continue

        sku = raw_sku_cell.upper()
        if not barcode and re.fullmatch(r"\d{8,14}", raw_sku_cell):
            barcode = raw_sku_cell
            sku = ""

        active_ingredient = str(_cell(r, "active_ingredient") or "").strip()
        raw_cat = str(_cell(r, "category") or "").strip()
        auto_ptype, category, sku_pfx = classify_product_by_name(name, raw_cat)
        raw_ptype_cell = str(_cell(r, "product_type") or "").strip()
        product_type = _normalize_product_type_cell(raw_ptype_cell, name, category) if raw_ptype_cell else auto_ptype
        raw_base_unit = str(_cell(r, "base_unit") or "").strip()
        raw_imp_unit = str(_cell(r, "import_unit") or "").strip()
        conv = max(1, int(round(_excel.parse_flexible_number(_cell(r, "conversion_factor"), 1.0))))
        batch_no = str(_cell(r, "batch_no") or "").strip() or f"{auto_batch_tag}-{len(parsed_rows) + 1:03d}"
        raw_exp_cell = str(_cell(r, "expiry_date") or "").strip()
        expiry_date = _excel.parse_flexible_expiry(_cell(r, "expiry_date"))
        qty_raw = _excel.parse_flexible_number(_cell(r, "qty"), 0.0)
        qty_imp = round(qty_raw, 4) if qty_raw > 0 else 0.0
        imp_price = max(0.0, _excel.parse_flexible_number(_cell(r, "import_price"), 0.0))
        sale_price = max(0.0, _excel.parse_flexible_number(_cell(r, "sale_price"), 0.0))
        min_stock = max(1, int(round(_excel.parse_flexible_number(_cell(r, "min_stock"), 10.0))))

        matched = None
        if barcode and barcode in by_barcode:
            matched = by_barcode[barcode]
        elif sku and sku.lower() in by_sku:
            matched = by_sku[sku.lower()]
        elif name and name.lower() in by_name:
            matched = by_name[name.lower()]

        base_unit = normalize_unit(raw_base_unit, default=(matched["unit"] if matched else (normalize_unit(raw_imp_unit, "Hộp") if raw_imp_unit else "Hộp")))
        import_unit = normalize_unit(raw_imp_unit, default=base_unit) if raw_imp_unit else base_unit

        errors: list[str] = []
        warnings: list[str] = []
        if not name:
            errors.append("Thiếu Tên thuốc")
        if not expiry_date:
            if has_expiry_col and raw_exp_cell:
                errors.append("Hạn sử dụng không hợp lệ (cần DD/MM/YYYY hoặc YYYY-MM-DD)")
            else:
                expiry_date = default_expiry_str
                warnings.append(f"Chưa có HSD -> mặc định {default_expiry_str}")
        elif expiry_date < today_str:
            warnings.append(f"Lô đã hết hạn ({expiry_date})")
        if qty_raw < 0:
            warnings.append(f"Tồn âm ({qty_raw:g}) -> đưa tồn về 0, vẫn cập nhật tên & mã")
        elif qty_imp == 0:
            warnings.append("Tồn bằng 0 -> vẫn lưu thông tin sản phẩm")
        if imp_price <= 0:
            warnings.append("Giá nhập = 0")
        if sale_price <= 0:
            if has_sale_col:
                errors.append("Chưa có Giá bán lẻ")
            else:
                warnings.append("Chưa có Giá bán lẻ — có thể sửa sau")
        elif imp_price > 0 and sale_price < (imp_price / conv):
            warnings.append("Giá bán lẻ thấp hơn giá vốn/ĐVB")

        if matched and matched["unit"].strip().lower() != base_unit.strip().lower():
            warnings.append(f"ĐV bán trên Excel ({base_unit}) khác ĐV hiện tại ({matched['unit']}) — sẽ ưu tiên đơn vị hiện tại của thuốc")
            base_unit = matched["unit"]

        assigned_sku = matched["sku"] if matched else (sku or next_readable_sku(conn, sku_pfx, used_preview_skus))
        base_qty = round(qty_imp * conv, 4)
        base_import_price = round(imp_price / conv, 2) if conv > 0 else imp_price
        line_value = round(qty_imp * imp_price, 0)

        parsed_rows.append({
            "row_num": row_num,
            "medicine_id": int(matched["id"]) if matched else None,
            "matched_existing": bool(matched),
            "sku": assigned_sku,
            "barcode": matched["barcode"] if matched and matched["barcode"] else barcode,
            "name": matched["name"] if matched else name,
            "active_ingredient": active_ingredient or (matched["active_ingredient"] if matched else ""),
            "category": category if raw_cat else (matched["category"] if matched and matched["category"] != "Thuốc khác" else category),
            "product_type": product_type if raw_ptype_cell else (matched["product_type"] if matched else auto_ptype),
            "base_unit": base_unit,
            "import_unit": import_unit,
            "conversion_factor": conv,
            "batch_no": batch_no,
            "expiry_date": expiry_date,
            "import_qty": qty_imp,
            "base_qty": base_qty,
            "import_unit_price": imp_price,
            "base_import_price": base_import_price,
            "sale_price": sale_price,
            "min_stock": min_stock,
            "line_value": line_value,
            "errors": errors,
            "warnings": warnings,
        })

    valid_rows = [x for x in parsed_rows if not x["errors"]]
    return {
        "filename": filename,
        "rows": parsed_rows,
        "summary": {
            "total_rows": len(parsed_rows),
            "valid_rows": len(valid_rows),
            "error_rows": len(parsed_rows) - len(valid_rows),
            "warning_rows": sum(1 for x in valid_rows if x["warnings"]),
            "matched_existing": sum(1 for x in valid_rows if x["matched_existing"]),
            "new_medicines": len({x["name"].lower() for x in valid_rows if not x["matched_existing"]}),
            "total_base_qty": sum(x["base_qty"] for x in valid_rows),
            "total_inventory_value": round(sum(x["line_value"] for x in valid_rows), 0),
        },
    }


def commit_opening_stock(conn: sqlite3.Connection, data: dict[str, Any], staff_name: str = "Trần Thơm") -> dict[str, Any]:
    raw_items = data.get("items") or []
    if not raw_items:
        raise ValueError("Danh sách tồn đầu kỳ đang trống.")

    mode = (data.get("mode") or "add").strip().lower()
    if mode not in ("add", "replace_matched", "reset_all"):
        mode = "add"
    opening_date = (data.get("opening_date") or _today().strftime("%Y-%m-%d")).strip()
    try:
        datetime.strptime(opening_date, "%Y-%m-%d")
    except ValueError:
        raise ValueError("Ngày chốt tồn đầu kỳ phải theo định dạng YYYY-MM-DD.")
    note = (data.get("note") or f"Nhập tồn đầu kỳ từ Excel ({mode})").strip()
    now_str = _now_str()

    # Check if at least one valid line exists before touching DB
    matched_ids_in_file: set[int] = set()
    created_medicines = 0
    matched_medicines_used: set[int] = set()
    batches_count = 0

    try:
        conn.execute("BEGIN")
        if mode == "reset_all":
            conn.execute("UPDATE batches SET quantity_remaining = 0")

        seq = int(conn.execute("SELECT COALESCE(MAX(id), 0) FROM import_orders").fetchone()[0] or 0) + 1
        date_tag = datetime.now().strftime("%Y%m%d")
        code = f"TDK-{date_tag}-{seq:03d}"
        while conn.execute("SELECT 1 FROM import_orders WHERE code = ?", (code,)).fetchone():
            seq += 1
            code = f"TDK-{date_tag}-{seq:03d}"
        cur = conn.execute(
            """INSERT INTO import_orders (
                code, supplier_id, invoice_no, import_date, subtotal_amount,
                discount_type, discount_value, discount_amount, total_amount,
                paid_amount, debt_amount, staff_name, note, created_at
            ) VALUES (?, NULL, 'TON-DAU-KY', ?, 0, 'amount', 0, 0, 0, 0, 0, ?, ?, ?)""",
            (code, opening_date, (data.get("staff_name") or staff_name or "Trần Thơm").strip(), note, now_str),
        )
        import_order_id = cur.lastrowid
        total_value = 0.0

        # Pre-resolve existing IDs if replace_matched mode is selected
        if mode == "replace_matched":
            for it in raw_items:
                mid = it.get("medicine_id")
                if mid:
                    matched_ids_in_file.add(int(mid))
                else:
                    nm = str(it.get("name") or "").strip()
                    sku = str(it.get("sku") or "").strip()
                    row_m = None
                    if sku:
                        row_m = conn.execute("SELECT id FROM medicines WHERE LOWER(sku) = LOWER(?)", (sku,)).fetchone()
                    if not row_m and nm:
                        row_m = conn.execute("SELECT id FROM medicines WHERE LOWER(TRIM(name)) = LOWER(?)", (nm,)).fetchone()
                    if row_m:
                        matched_ids_in_file.add(int(row_m["id"]))
            for mid in matched_ids_in_file:
                conn.execute("UPDATE batches SET quantity_remaining = 0 WHERE medicine_id = ?", (mid,))

        for idx, it in enumerate(raw_items, start=1):
            name = str(it.get("name") or "").strip()
            if not name:
                raise ValueError(f"Dòng {idx}: Tên thuốc không được để trống.")
            batch_no = str(it.get("batch_no") or "").strip() or f"TDK-{idx:03d}"
            expiry_date = _excel.parse_flexible_expiry(it.get("expiry_date")) or str(it.get("expiry_date") or "").strip()
            try:
                datetime.strptime(expiry_date, "%Y-%m-%d")
            except ValueError:
                raise ValueError(f"Dòng {idx} ({name}): Hạn sử dụng '{expiry_date}' không hợp lệ.")

            conv = max(1, int(it.get("conversion_factor") or 1))
            import_qty = round(max(0.0, float(it.get("import_qty") or 0)), 4)
            imp_unit_price = max(0.0, float(it.get("import_unit_price") or 0))
            sale_price = max(0.0, float(it.get("sale_price") or 0))
            base_qty = round(import_qty * conv, 4)
            base_import_price = round(imp_unit_price / conv, 2)
            line_sub = round(import_qty * imp_unit_price, 0)
            total_value += line_sub

            base_unit = normalize_unit(it.get("base_unit"), default="Hộp")
            import_unit = normalize_unit(it.get("import_unit"), default=base_unit) if it.get("import_unit") else base_unit
            auto_ptype, category, sku_pfx = classify_product_by_name(name, str(it.get("category") or "").strip())
            ptype = _normalize_product_type_cell(it.get("product_type"), name, category) if str(it.get("product_type") or "").strip() else auto_ptype
            is_rx = 1 if ptype == "rx" else 0
            min_stock = max(1, int(it.get("min_stock") or 10))
            active_ing = str(it.get("active_ingredient") or "").strip()
            req_sku = str(it.get("sku") or "").strip().upper()
            req_barcode = str(it.get("barcode") or "").strip()

            conn.execute("INSERT OR IGNORE INTO medicine_categories (name, created_at) VALUES (?, ?)", (category, now_str))

            med = None
            if it.get("medicine_id"):
                med = conn.execute("SELECT * FROM medicines WHERE id = ?", (int(it["medicine_id"]),)).fetchone()
            if not med and req_barcode:
                med = conn.execute("SELECT * FROM medicines WHERE barcode = ?", (req_barcode,)).fetchone()
            if not med and req_sku:
                med = conn.execute("SELECT * FROM medicines WHERE LOWER(sku) = LOWER(?)", (req_sku,)).fetchone()
            if not med and not req_barcode:
                med = conn.execute("SELECT * FROM medicines WHERE LOWER(TRIM(name)) = LOWER(?)", (name,)).fetchone()

            if not med:
                sku = req_sku
                if not sku or conn.execute("SELECT 1 FROM medicines WHERE LOWER(sku) = LOWER(?)", (sku,)).fetchone():
                    sku = next_readable_sku(conn, sku_pfx)
                if req_barcode and conn.execute("SELECT 1 FROM medicines WHERE barcode = ?", (req_barcode,)).fetchone():
                    req_barcode = ""
                m_cur = conn.execute(
                    """INSERT INTO medicines (
                        sku, barcode, name, active_ingredient, category, unit, import_unit, conversion_factor,
                        is_rx, product_type, is_chronic, default_days_supply, min_stock,
                        default_import_price, default_sale_price, dosage_guide, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 5, ?, ?, ?, '', ?)""",
                    (
                        sku, req_barcode or None, name, active_ing, category, base_unit, import_unit, conv,
                        is_rx, ptype, min_stock, base_import_price, sale_price, now_str,
                    ),
                )
                med_id = m_cur.lastrowid
                if not req_barcode:
                    conn.execute("UPDATE medicines SET barcode = ? WHERE id = ?", (_db.generate_ean13(med_id), med_id))
                created_medicines += 1
            else:
                med_id = int(med["id"])
                matched_medicines_used.add(med_id)
                eff_sale = sale_price if sale_price > 0 else float(med["default_sale_price"] or 0)
                conn.execute(
                    """UPDATE medicines
                       SET default_import_price = ?, default_sale_price = ?, import_unit = ?, conversion_factor = ?,
                           category = COALESCE(NULLIF(?, ''), category)
                       WHERE id = ?""",
                    (base_import_price, eff_sale, import_unit, conv, category, med_id),
                )

            b_cur = conn.execute(
                """INSERT INTO batches (
                    medicine_id, batch_no, expiry_date, quantity_initial, quantity_remaining,
                    import_price, sale_price, import_order_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (med_id, batch_no, expiry_date, base_qty, base_qty, base_import_price, sale_price, import_order_id, now_str),
            )
            batch_id = b_cur.lastrowid
            conn.execute(
                """INSERT INTO import_items (
                    import_order_id, medicine_id, batch_id, batch_no, expiry_date,
                    import_unit, conversion_factor, import_qty, import_unit_price,
                    discount_pct, discount_amount, vat_pct, vat_amount,
                    quantity, import_price, sale_price, subtotal
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 0, 0, 0, ?, ?, ?, ?)""",
                (
                    import_order_id, med_id, batch_id, batch_no, expiry_date,
                    import_unit, conv, import_qty, imp_unit_price,
                    base_qty, base_import_price, sale_price, line_sub,
                ),
            )
            batches_count += 1

        conn.execute(
            "UPDATE import_orders SET subtotal_amount = ?, total_amount = ?, paid_amount = 0, debt_amount = 0 WHERE id = ?",
            (total_value, total_value, import_order_id),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    return {
        "import_order": get_import_order_detail(conn, import_order_id),
        "mode": mode,
        "created_medicines": created_medicines,
        "matched_medicines": len(matched_medicines_used),
        "batches_count": batches_count,
    }


def _validate_image_url(raw_url: Any) -> str:
    image_url = str(raw_url or "").strip()
    if len(image_url) > 350000:
        raise ValueError("Ảnh quá lớn (vui lòng chọn ảnh nhẹ hơn ~250KB).")
    if image_url and not (
        image_url.startswith("data:image/")
        or image_url.startswith("http://")
        or image_url.startswith("https://")
        or image_url.startswith("/")
    ):
        raise ValueError("Đường dẫn ảnh phải là http/https hoặc ảnh tải lên.")
    return image_url


_VN_PHARMACY_IMG_DOMAINS = (
    "nhathuoclongchau.com.vn", "pharmacity.vn", "nhathuocankhang.com", "trungtamthuoc.com",
    "thuocbietduoc.com.vn", "medigoapp.com", "giathuoctot.com", "hasaki.vn", "guardian.com.vn",
    "watsons.vn", "nhathuocminhchau.com", "nhathuocngocanh.com", "nhathuocthanthien.com.vn",
    "nhathuocphuongchinh.com", "sieuthithuocviet.vn", "vivita.vn", "ecopharma.com.vn",
    "traphaco.com.vn", "dhgpharma.com.vn", "hellobacsi.com", "bookingcare.vn",
    "nhathuocviet.vn", "nhathuoc24h.vn", "phano.vn", "nhathuockhaihoan.com",
    "nhathuoc365.vn", "nhathuocsuckhoe.com", "chiaki.vn", "nhathuocphuongngan.com",
)
_IMG_BLOCKED_DOMAINS = (
    "shutterstock", "dreamstime", "istockphoto", "alamy", "123rf", "freepik",
    "pixabay", "unsplash", "pexels", "nhanvan.vn", "fahasa.com", "opensourceecology",
    "pinterest", "youtube.com", "tiktok.com",
)
_IMG_STOPWORDS = {
    "hop", "vi", "vien", "lo", "chai", "tuyp", "tube", "goi", "ong", "cai", "chiec", "ml", "mg",
    "gr", "g", "kg", "std", "mm", "at", "a.t", "dhg", "mkp", "hv", "vn", "hq", "tw3",
    "tw1", "tw2", "nha", "thuoc", "cua", "va", "cho", "khong", "co", "duong", "tre", "em",
    "nguoi", "lon", "loai", "new", "plus", "extra", "gold", "kids", "kid", "baby", "nho",
    "to", "re", "dat", "mau", "xanh", "do", "vang", "trang", "hong", "tim", "den", "nau",
    "sz", "size", "huong", "vi", "cam", "dau", "bac", "ha", "tao", "chiet", "khau", "dv",
}
_IMG_GENERIC_FORM_WORDS = {
    "kem", "gel", "dau", "siro", "xit", "nho", "dung", "dich", "nuoc", "bot", "thuoc", "bang",
    "gac", "bong", "khau", "gang", "que", "bom", "kim", "mieng", "cao", "con", "ngam", "dat",
    "sua", "tra", "bao", "nhiet", "may", "dai", "nep", "tam", "chi", "tui", "bo", "giai", "hoat",
    "an", "tieu", "mat", "gan", "than", "khop", "da", "phu", "nam", "nu", "em", "be", "ddvs",
    "keo", "son", "chong", "tri", "rua", "duong", "thao", "duoc", "sat", "khuan", "cam", "ho",
    "giun", "day", "hong", "xoang", "tai", "mui", "rang", "dan", "uong", "boi", "cap", "thiet",
    "te", "ve", "sinh", "ca", "nhan", "vai", "giay", "lua", "sot", "mun", "tham", "seo", "ngua",
    "viem", "chay", "nhuc", "xuong", "tang", "cuong", "khang", "khop", "mat", "tinh", "sui",
    "tay", "trang", "cream", "ointment", "spray", "drops", "drop", "syrup", "tablet", "capsules",
    "gloves", "latex", "paste", "oral", "wash", "shampoo", "for", "with", "and",
}


def _clean_image_search_query(name: str) -> str:
    s = re.sub(r"^(?:mm|cpc1|hg|dp|cp|a\.?t|sp)\s+", "", str(name or "").strip(), flags=re.I)
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"\bh/?\d+.*$", " ", s, flags=re.I)
    s = re.sub(r"\*.*$", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _extract_strength_nums(text: str) -> set[str]:
    return set(re.findall(r"\b(\d+(?:[.,]\d+)?)\s*(?:mg|ml|mcg|ug|iu|g|%)\b", text.lower()))


def find_medicine_real_image(name: str, timeout: int = 7) -> str:
    """Lookup a verified Vietnamese pharmacy packaging thumbnail URL for a product name; returns '' if uncertain."""
    raw = str(name or "").strip()
    if not raw or any(k in _excel.strip_vi_accents(raw) for k in ("chiet khau", "phi van chuyen", "tien thue")):
        return ""
    q_clean = _clean_image_search_query(raw)
    clean_ascii = _excel.strip_vi_accents(q_clean)
    m_tokens = [w for w in re.findall(r"[a-z0-9]+", clean_ascii) if len(w) >= 2 and w not in _IMG_STOPWORDS]
    if not m_tokens:
        return ""
    distinctive = [t for t in m_tokens if t not in _IMG_GENERIC_FORM_WORDS and not t.isdigit()]
    anchor_toks = distinctive if distinctive else m_tokens
    primary_tok = anchor_toks[0]
    if len(primary_tok) <= 2 and len(anchor_toks) > 1 and len(anchor_toks[1]) > len(primary_tok):
        primary_tok = anchor_toks[1]
    want_strengths = _extract_strength_nums(clean_ascii)
    is_suppository = "dat" in m_tokens
    is_effervescent = "sui" in m_tokens

    queries = (
        f'"{q_clean}" nhathuoclongchau OR pharmacity OR trungtamthuoc OR nhathuocankhang',
        f"{q_clean} nhathuoclongchau OR pharmacity OR trungtamthuoc OR nhathuocankhang",
        f"{q_clean} thuốc",
    )
    for query in queries:
        url = "https://www.bing.com/images/async?q=" + urllib.parse.quote(query) + "&first=1&count=12&cc=VN&mkt=vi-VN"
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
                    "Accept-Language": "vi-VN,vi;q=0.9",
                },
            )
            body = urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", "ignore")
        except Exception:
            continue

        blocks = re.findall(r'm="(\{[^"]*?murl[^"]*?\})"', body)
        best_url = ""
        best_score = 0.0
        for b in blocks[:12]:
            try:
                obj = json.loads(html.unescape(b))
            except Exception:
                continue
            murl = str(obj.get("murl") or "")
            turl = str(obj.get("turl") or "")
            purl = str(obj.get("purl") or "")
            title = str(obj.get("t") or "")
            cand_thumb = turl or murl
            if not cand_thumb.startswith("http"):
                continue
            low_urls = (purl + " " + murl).lower()
            if any(bad in low_urls for bad in _IMG_BLOCKED_DOMAINS):
                continue
            cand_txt = _excel.strip_vi_accents(title + " " + purl)
            cand_words = set(re.findall(r"[a-z0-9]+", cand_txt))
            if primary_tok not in cand_words and (len(primary_tok) < 4 or primary_tok not in cand_txt):
                continue
            if distinctive:
                dist_hits = sum(1 for t in distinctive if (t in cand_words or (len(t) >= 4 and t in cand_txt)))
                if dist_hits / len(distinctive) < 0.5:
                    continue
            hits = sum(1 for t in m_tokens if (t in cand_words or (len(t) >= 4 and t in cand_txt)))
            cov = hits / len(m_tokens)
            is_vn_pharm = any(d in low_urls for d in _VN_PHARMACY_IMG_DOMAINS)
            has_pharm_word = any(k in cand_txt for k in ("thuoc", "nha thuoc", "pharmacy", "duoc", "siro", "kem boi", "vien uong", "my pham", "vat tu"))
            if len(anchor_toks) == 1 and len(primary_tok) <= 3 and not is_vn_pharm:
                continue
            if cov < 0.60:
                continue
            if not is_vn_pharm and not (cov >= 0.85 and has_pharm_word):
                continue

            score = cov + (0.4 if is_vn_pharm else 0.0) + (0.1 if has_pharm_word else 0.0)
            cand_strengths = _extract_strength_nums(cand_txt)
            if want_strengths and cand_strengths:
                if want_strengths & cand_strengths:
                    score += 0.35
                else:
                    score -= 0.45
            if is_suppository and ("dat" in cand_words or "hau mon" in cand_txt):
                score += 0.25
            elif is_suppository and "sui" in cand_words:
                score -= 0.4
            if is_effervescent and "sui" in cand_words:
                score += 0.25
            elif is_effervescent and "dat" in cand_words:
                score -= 0.4

            if score > best_score and score >= 0.85:
                best_score = score
                best_url = cand_thumb
        if best_url:
            return best_url
    return ""


def auto_assign_medicine_image(conn: sqlite3.Connection, med_id: int) -> dict[str, Any]:
    med = conn.execute("SELECT * FROM medicines WHERE id = ?", (med_id,)).fetchone()
    if not med:
        raise ValueError("Không tìm thấy sản phẩm.")
    img_url = find_medicine_real_image(med["name"])
    if img_url:
        conn.execute("UPDATE medicines SET image_url = ? WHERE id = ?", (img_url, med_id))
        conn.commit()
    items = [m for m in list_medicines_with_stock(conn, med["sku"]) if m["id"] == med_id]
    if not items:
        items = [m for m in list_medicines_with_stock(conn, "") if m["id"] == med_id]
    return {"found": bool(img_url), "image_url": img_url, "medicine": items[0]}


def quick_update_medicine_pos(
    conn: sqlite3.Connection,
    med_id: int,
    data: dict[str, Any],
    allow_cost_edit: bool = True,
) -> dict[str, Any]:
    """Quickly update import price, sale price, and/or real photo right from POS without altering stock batches."""
    med = conn.execute("SELECT * FROM medicines WHERE id = ?", (med_id,)).fetchone()
    if not med:
        raise ValueError("Không tìm thấy sản phẩm.")

    raw_imp = data.get("import_price") if data.get("import_price") is not None else data.get("default_import_price")
    raw_sale = data.get("sale_price") if data.get("sale_price") is not None else data.get("default_sale_price")

    import_price = float(med["default_import_price"] or 0)
    if allow_cost_edit and raw_imp is not None:
        import_price = float(raw_imp)
        if import_price < 0:
            raise ValueError("Giá nhập không được âm.")

    sale_price = float(med["default_sale_price"] or 0)
    if raw_sale is not None:
        sale_price = float(raw_sale)
        if sale_price < 0:
            raise ValueError("Giá bán không được âm.")

    if "image_url" in data:
        image_url = _validate_image_url(data.get("image_url"))
    else:
        image_url = str(med["image_url"] or "")

    if "dosage_guide" in data:
        dosage_guide = str(data.get("dosage_guide") or "").strip()
    else:
        dosage_guide = str(med["dosage_guide"] or "")

    try:
        conn.execute("BEGIN")
        conn.execute(
            """UPDATE medicines
               SET default_import_price = ?, default_sale_price = ?, image_url = ?, dosage_guide = ?
               WHERE id = ?""",
            (import_price, sale_price, image_url, dosage_guide, med_id),
        )
        if allow_cost_edit and raw_imp is not None:
            conn.execute(
                "UPDATE batches SET import_price = ? WHERE medicine_id = ? AND quantity_remaining > 0",
                (import_price, med_id),
            )
        if raw_sale is not None:
            conn.execute(
                "UPDATE batches SET sale_price = ? WHERE medicine_id = ? AND quantity_remaining > 0",
                (sale_price, med_id),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    items = [m for m in list_medicines_with_stock(conn, med["sku"]) if m["id"] == med_id]
    if not items:
        items = [m for m in list_medicines_with_stock(conn, "") if m["id"] == med_id]
    return items[0]


def update_medicine_opening_stock(
    conn: sqlite3.Connection,
    med_id: int,
    data: dict[str, Any],
    staff_name: str = "Trần Thơm",
) -> dict[str, Any]:
    """Update medicine opening stock, import price, sale price, SKU, unit, photo without polluting cashbook."""
    med = conn.execute("SELECT * FROM medicines WHERE id = ?", (med_id,)).fetchone()
    if not med:
        raise ValueError("Không tìm thấy sản phẩm.")

    name = str(data.get("name") if data.get("name") is not None else med["name"]).strip()
    if not name:
        raise ValueError("Tên sản phẩm không được để trống.")

    sku = str(data.get("sku") if data.get("sku") is not None else med["sku"]).strip().upper()
    if not sku:
        raise ValueError("Mã hàng (SKU) không được để trống.")
    if conn.execute("SELECT 1 FROM medicines WHERE LOWER(sku) = LOWER(?) AND id != ?", (sku, med_id)).fetchone():
        raise ValueError(f"Mã hàng '{sku}' đã thuộc sản phẩm khác.")

    barcode = str(data.get("barcode") if data.get("barcode") is not None else (med["barcode"] or "")).strip()
    if barcode and conn.execute("SELECT 1 FROM medicines WHERE barcode = ? AND id != ?", (barcode, med_id)).fetchone():
        raise ValueError(f"Mã vạch '{barcode}' đã thuộc sản phẩm khác.")

    unit = normalize_unit(data.get("unit") if data.get("unit") is not None else med["unit"], default=med["unit"])
    category = str(data.get("category") if data.get("category") is not None else med["category"]).strip() or med["category"]
    raw_ptype = data.get("product_type")
    if raw_ptype is not None and str(raw_ptype).strip():
        product_type = _normalize_product_type_cell(raw_ptype, name, category)
    elif data.get("is_rx") is not None:
        product_type = "rx" if data.get("is_rx") else (med["product_type"] if med["product_type"] != "rx" else "otc")
    else:
        product_type = med["product_type"] or "otc"
    is_rx_flag = 1 if product_type == "rx" else 0
    min_stock = max(0, int(round(float(data.get("min_stock") if data.get("min_stock") is not None else med["min_stock"]))))
    image_url = _validate_image_url(data.get("image_url")) if "image_url" in data else str(med["image_url"] or "")

    raw_imp = data.get("import_price") if data.get("import_price") is not None else data.get("default_import_price")
    import_price = float(raw_imp) if raw_imp is not None else float(med["default_import_price"] or 0)
    if import_price < 0:
        raise ValueError("Giá nhập không được âm.")

    raw_sale = data.get("sale_price") if data.get("sale_price") is not None else data.get("default_sale_price")
    sale_price = float(raw_sale) if raw_sale is not None else float(med["default_sale_price"] or 0)
    if sale_price < 0:
        raise ValueError("Giá bán không được âm.")

    has_qty_update = data.get("opening_qty") is not None or data.get("valid_stock") is not None
    raw_qty = data.get("opening_qty") if data.get("opening_qty") is not None else data.get("valid_stock")
    if has_qty_update:
        opening_qty = round(float(raw_qty), 4)
        if opening_qty < 0:
            raise ValueError("Số lượng tồn không được âm.")
    else:
        today_str = _today().strftime("%Y-%m-%d")
        cur_row = conn.execute(
            "SELECT COALESCE(SUM(CASE WHEN expiry_date >= ? THEN quantity_remaining ELSE 0 END), 0) AS s FROM batches WHERE medicine_id = ?",
            (today_str, med_id),
        ).fetchone()
        opening_qty = round(float(cur_row["s"] or 0), 4)

    today_str = _today().strftime("%Y-%m-%d")
    exp_input = str(data.get("expiry_date") or "").strip()
    if exp_input:
        parsed_exp = _excel.parse_flexible_expiry(exp_input) or exp_input
        try:
            datetime.strptime(parsed_exp, "%Y-%m-%d")
        except ValueError:
            raise ValueError("Hạn sử dụng không đúng định dạng YYYY-MM-DD hoặc DD/MM/YYYY.")
    else:
        parsed_exp = ""

    batch_no_input = str(data.get("batch_no") or "").strip()
    now_str = _now_str()

    try:
        conn.execute("BEGIN")
        conn.execute("INSERT OR IGNORE INTO medicine_categories (name, created_at) VALUES (?, ?)", (category, now_str))
        conn.execute(
            """UPDATE medicines
               SET sku = ?, barcode = ?, name = ?, unit = ?, category = ?, product_type = ?, is_rx = ?,
                   min_stock = ?, default_import_price = ?, default_sale_price = ?, image_url = ?
               WHERE id = ?""",
            (sku, barcode or med["barcode"], name, unit, category, product_type, is_rx_flag, min_stock, import_price, sale_price, image_url, med_id),
        )

        # Find latest valid batch to represent adjusted opening stock
        target_batch = conn.execute(
            """SELECT * FROM batches
               WHERE medicine_id = ? AND expiry_date >= ?
               ORDER BY expiry_date DESC, id DESC LIMIT 1""",
            (med_id, today_str),
        ).fetchone()

        if has_qty_update:
            if target_batch:
                use_exp = parsed_exp or target_batch["expiry_date"]
                use_batch_no = batch_no_input or target_batch["batch_no"]
                conn.execute(
                    """UPDATE batches
                       SET batch_no = ?, expiry_date = ?, quantity_remaining = ?,
                           quantity_initial = CASE WHEN batch_no LIKE 'TDK%' THEN ? ELSE MAX(quantity_initial, ?) END,
                           import_price = ?, sale_price = ?
                       WHERE id = ?""",
                    (use_batch_no, use_exp, opening_qty, opening_qty, opening_qty, import_price, sale_price, target_batch["id"]),
                )
                conn.execute(
                    "UPDATE batches SET quantity_remaining = 0 WHERE medicine_id = ? AND id != ?",
                    (med_id, target_batch["id"]),
                )
            else:
                default_exp = parsed_exp or (_today() + timedelta(days=365)).strftime("%Y-%m-%d")
                use_batch_no = batch_no_input or f"TDK-{sku}"
                conn.execute("UPDATE batches SET quantity_remaining = 0 WHERE medicine_id = ?", (med_id,))
                conn.execute(
                    """INSERT INTO batches (
                        medicine_id, batch_no, expiry_date, quantity_initial, quantity_remaining,
                        import_price, sale_price, import_order_id, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, NULL, ?)""",
                    (med_id, use_batch_no, default_exp, opening_qty, opening_qty, import_price, sale_price, now_str),
                )
        else:
            conn.execute(
                "UPDATE batches SET import_price = ?, sale_price = ? WHERE medicine_id = ? AND quantity_remaining > 0",
                (import_price, sale_price, med_id),
            )
        conn.commit()
    except Exception:
        conn.rollback()
        raise

    items = [m for m in list_medicines_with_stock(conn, sku) if m["id"] == med_id]
    if not items:
        items = [m for m in list_medicines_with_stock(conn, "") if m["id"] == med_id]
    return items[0]


def export_data_xlsx(
    conn: sqlite3.Connection,
    *,
    scope: str = "all",
    permissions: dict[str, Any] | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
) -> bytes:
    """Export inventory, batch expiry lots, orders, cashbook, and CRM contacts to a multi-sheet .xlsx workbook."""
    perms = permissions or {}
    can_cost = bool(perms.get("view_cost_profit", True))
    can_reports = bool(perms.get("view_reports", True))
    can_import = bool(perms.get("manage_import", True))
    can_finance = bool(perms.get("view_finance", True))

    meds = list_medicines_with_stock(conn, "")
    med_headers = [
        "Mã hàng", "Mã vạch", "Tên hàng hóa", "Hoạt chất", "Loại SP", "Nhóm thuốc",
        "ĐVT", "Tồn hợp lệ", "Tổng tồn", "Định mức",
    ]
    if can_cost:
        med_headers.append("Giá nhập (VNĐ)")
    med_headers.append("Giá bán lẻ (VNĐ)")
    if can_cost:
        med_headers.append("Trị giá tồn vốn (VNĐ)")
    med_headers.extend(["Trị giá bán dự kiến (VNĐ)", "HSD gần nhất", "Trạng thái kho", "Link hình ảnh"])

    med_rows: list[list[Any]] = [med_headers]
    med_widths = [12, 16, 34, 24, 18, 22, 10, 12, 12, 12]
    if can_cost:
        med_widths.append(16)
    med_widths.append(16)
    if can_cost:
        med_widths.append(18)
    med_widths.extend([20, 14, 14, 32])

    status_vn = {"ok": "Đủ hàng", "low": "Sắp hết", "out": "Hết hàng"}
    for m in meds:
        valid_qty = float(m.get("valid_stock") or 0)
        total_qty = float(m.get("total_stock") or 0)
        imp_p = round(float(m.get("default_import_price") or 0), 2)
        sale_p = round(float(m.get("default_sale_price") or 0), 2)
        ptype_label = PRODUCT_TYPE_LABELS.get(str(m.get("product_type") or "otc"), "Không kê đơn")
        row: list[Any] = [
            m.get("sku") or "",
            m.get("barcode") or "",
            m.get("name") or "",
            m.get("active_ingredient") or "",
            ptype_label,
            m.get("category") or "",
            m.get("unit") or "",
            int(valid_qty) if valid_qty.is_integer() else round(valid_qty, 2),
            int(total_qty) if total_qty.is_integer() else round(total_qty, 2),
            int(m.get("min_stock") or 0),
        ]
        if can_cost:
            row.append(imp_p)
        row.append(sale_p)
        if can_cost:
            row.append(round(valid_qty * imp_p))
        row.extend([
            round(valid_qty * sale_p),
            m.get("nearest_expiry") or "",
            status_vn.get(str(m.get("stock_status") or ""), "—"),
            "" if str(m.get("image_url") or "").startswith("data:") else (m.get("image_url") or ""),
        ])
        med_rows.append(row)

    # Sheet 2: Batches & Expiry
    batch_headers = ["Mã hàng", "Tên hàng hóa", "ĐVT", "Số lô", "Hạn sử dụng", "SL ban đầu", "SL còn lại"]
    batch_widths = [12, 34, 10, 16, 14, 12, 12]
    if can_cost:
        batch_headers.append("Giá nhập lô (VNĐ)")
        batch_widths.append(16)
    batch_headers.extend(["Giá bán lẻ (VNĐ)", "Trạng thái HSD"])
    batch_widths.extend([16, 16])

    batch_rows: list[list[Any]] = [batch_headers]
    today_s = _today().strftime("%Y-%m-%d")
    warn_60 = (_today() + timedelta(days=60)).strftime("%Y-%m-%d")
    for b in conn.execute(
        """SELECT b.*, m.sku, m.name AS medicine_name, m.unit
           FROM batches b JOIN medicines m ON m.id = b.medicine_id
           ORDER BY m.sku ASC, b.expiry_date ASC, b.id ASC"""
    ).fetchall():
        exp = str(b["expiry_date"] or "")
        exp_state = "Hết hạn" if exp and exp < today_s else ("Cận date (<=60 ngày)" if exp and exp <= warn_60 else "Còn hạn")
        b_row: list[Any] = [
            b["sku"] or "",
            b["medicine_name"] or "",
            b["unit"] or "",
            b["batch_no"] or "",
            exp,
            b["quantity_initial"],
            b["quantity_remaining"],
        ]
        if can_cost:
            b_row.append(round(float(b["import_price"] or 0), 2))
        b_row.extend([round(float(b["sale_price"] or 0), 2), exp_state])
        batch_rows.append(b_row)

    sheets: list[tuple[str, list[list[Any]], list[int] | None]] = [
        ("Ton kho hang hoa", med_rows, med_widths),
        ("Chi tiet Lo HSD", batch_rows, batch_widths),
    ]

    if scope == "all":
        s_date = start_date.strip() if start_date and start_date.strip() else None
        e_date = end_date.strip() if end_date and end_date.strip() else None

        if can_reports or can_cost:
            sale_headers = ["Mã đơn", "Ngày bán", "Khách hàng", "SĐT", "Nhân viên", "PT thanh toán", "Tổng tiền", "Đã thu", "Còn nợ"]
            sale_widths = [18, 12, 24, 14, 18, 15, 15, 15, 15]
            if can_cost:
                sale_headers.extend(["Giá vốn", "Lợi nhuận gộp"])
                sale_widths.extend([15, 15])
            sale_headers.extend(["Trạng thái", "Ghi chú"])
            sale_widths.extend([14, 28])

            sale_rows: list[list[Any]] = [sale_headers]
            sql = "SELECT * FROM sale_orders WHERE 1=1"
            params: list[Any] = []
            if s_date:
                sql += " AND sale_date >= ?"
                params.append(s_date)
            if e_date:
                sql += " AND sale_date <= ?"
                params.append(e_date)
            sql += " ORDER BY sale_date DESC, id DESC"
            for o in conn.execute(sql, params).fetchall():
                sr: list[Any] = [
                    o["code"], o["sale_date"], o["customer_name"] or "Khách lẻ", o["customer_phone"] or "",
                    o["staff_name"] or "", o["payment_method"] or "",
                    round(float(o["total_amount"] or 0)), round(float(o["paid_amount"] or 0)), round(float(o["debt_amount"] or 0)),
                ]
                if can_cost:
                    cost_v = round(float(o["total_cost"] or 0))
                    sr.extend([cost_v, round(float(o["total_amount"] or 0) - cost_v)])
                sr.extend([o["status"] or "", o["note"] or ""])
                sale_rows.append(sr)
            sheets.append(("Don ban hang", sale_rows, sale_widths))

        if can_import:
            imp_rows: list[list[Any]] = [[
                "Mã phiếu", "Số hóa đơn", "Ngày nhập", "Nhà cung cấp", "Tổng tiền", "Đã trả", "Còn nợ", "Người lập", "Ghi chú",
            ]]
            sql = """SELECT i.*, s.name AS supplier_name FROM import_orders i
                     LEFT JOIN suppliers s ON s.id = i.supplier_id WHERE 1=1"""
            params = []
            if s_date:
                sql += " AND i.import_date >= ?"
                params.append(s_date)
            if e_date:
                sql += " AND i.import_date <= ?"
                params.append(e_date)
            sql += " ORDER BY i.import_date DESC, i.id DESC"
            for io_row in conn.execute(sql, params).fetchall():
                imp_rows.append([
                    io_row["code"], io_row["invoice_no"] or "", io_row["import_date"],
                    io_row["supplier_name"] or "Tồn đầu kỳ / Nội bộ",
                    round(float(io_row["total_amount"] or 0)), round(float(io_row["paid_amount"] or 0)),
                    round(float(io_row["debt_amount"] or 0)), io_row["staff_name"] or "", io_row["note"] or "",
                ])
            sheets.append(("Phieu nhap kho", imp_rows, [18, 16, 12, 26, 16, 15, 15, 18, 36]))

        if can_finance:
            fin_rows: list[list[Any]] = [[
                "Mã phiếu", "Ngày", "Loại", "Danh mục", "Đối tượng", "Số tiền", "PT thanh toán", "Người lập", "Ghi chú",
            ]]
            sql = "SELECT * FROM cashbook_entries WHERE 1=1"
            params = []
            if s_date:
                sql += " AND entry_date >= ?"
                params.append(s_date)
            if e_date:
                sql += " AND entry_date <= ?"
                params.append(e_date)
            sql += " ORDER BY entry_date DESC, id DESC"
            for cb in conn.execute(sql, params).fetchall():
                fin_rows.append([
                    cb["code"], cb["entry_date"], "Thu (+)" if cb["entry_type"] == "receipt" else "Chi (-)",
                    cb["category"] or "", cb["target_name"] or "", round(float(cb["amount"] or 0)),
                    cb["payment_method"] or "", cb["staff_name"] or "", cb["note"] or "",
                ])
            sheets.append(("Thu chi - So quy", fin_rows, [18, 12, 10, 22, 24, 15, 15, 18, 34]))

        contact_rows: list[list[Any]] = [["Phân loại", "Tên", "Điện thoại", "Chi tiết / Hạng", "Điểm / Công nợ / Ghi chú"]]
        for cust in conn.execute("SELECT * FROM customers ORDER BY id ASC").fetchall():
            contact_rows.append([
                "Khách hàng", cust["name"], cust["phone"] or "", cust["tier"] or "",
                f"Điểm: {int(cust['points'] or 0)} | {cust['health_note'] or ''}".strip(" |"),
            ])
        for sup in conn.execute("SELECT * FROM suppliers ORDER BY id ASC").fetchall():
            contact_rows.append([
                "Nhà cung cấp", sup["name"], sup["phone"] or "", sup["rep_name"] or "",
                sup["address"] or "",
            ])
        sheets.append(("Khach hang & NCC", contact_rows, [16, 28, 16, 20, 34]))

    return _excel.build_xlsx_workbook(sheets)
