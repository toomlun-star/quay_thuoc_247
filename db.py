"""Database schema, connection management, and realistic Vietnamese pharmacy seed data."""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import sqlite3
import unicodedata
from datetime import datetime, timedelta
from typing import Any

DB_PATH = (
    os.environ.get("DB_PATH")
    or os.environ.get("PHARMACY_DB_PATH")
    or os.path.join(os.path.dirname(os.path.abspath(__file__)), "pharmacy.db")
)

ROLE_GROUP_LABELS: dict[str, str] = {
    "owner": "Chủ nhà thuốc",
    "manager": "Quản lý",
    "staff": "Nhân viên bán hàng",
}

ROLE_PERMISSION_PRESETS: dict[str, dict[str, Any]] = {
    "owner": {
        "view_cost_profit": True,
        "cancel_order": True,
        "balance_stocktake": True,
        "view_reports": True,
        "view_analytics": True,
        "view_finance": True,
        "manage_import": True,
        "manage_settings": True,
        "max_discount_pct": 100.0,
    },
    "manager": {
        "view_cost_profit": True,
        "cancel_order": True,
        "balance_stocktake": True,
        "view_reports": True,
        "view_analytics": True,
        "view_finance": True,
        "manage_import": True,
        "manage_settings": False,
        "max_discount_pct": 20.0,
    },
    "staff": {
        "view_cost_profit": False,
        "cancel_order": False,
        "balance_stocktake": False,
        "view_reports": False,
        "view_analytics": False,
        "view_finance": False,
        "manage_import": False,
        "manage_settings": False,
        "max_discount_pct": 5.0,
    },
}


def hash_pin(pin: str) -> str:
    raw = str(pin or "").strip()
    return hashlib.sha256(f"ntnb_salt::{raw}".encode("utf-8")).hexdigest()


def _require_initial_pin(env_var: str) -> str:
    val = str(os.environ.get(env_var) or "").strip()
    if not re.fullmatch(r"\d{8,}", val):
        raise ValueError(
            f"Thiếu hoặc không hợp lệ biến môi trường {env_var}: cần ít nhất 8 chữ số (0-9) khi khởi tạo database lần đầu."
        )
    return val


def _fallback_pin_from_env(env_var: str) -> str:
    val = str(os.environ.get(env_var) or "").strip()
    if re.fullmatch(r"\d{8,}", val):
        return val
    return "".join(str(secrets.randbelow(10)) for _ in range(12))


def slugify_username(name: str, fallback_idx: int = 1) -> str:
    s = unicodedata.normalize("NFD", str(name or ""))
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = s.replace("đ", "d").replace("Đ", "d").lower()
    words = [re.sub(r"[^a-z0-9]", "", w) for w in s.split()]
    words = [w for w in words if w]
    if words:
        return words[-1]
    return f"nv{fallback_idx}"


def resolve_staff_permissions(role_group: str, raw_perms: str | dict[str, Any] | None) -> dict[str, Any]:
    rg = role_group if role_group in ROLE_PERMISSION_PRESETS else "staff"
    base = dict(ROLE_PERMISSION_PRESETS[rg])
    parsed: dict[str, Any] = {}
    if isinstance(raw_perms, dict):
        parsed = raw_perms
    elif isinstance(raw_perms, str) and raw_perms.strip():
        try:
            loaded = json.loads(raw_perms)
            if isinstance(loaded, dict):
                parsed = loaded
        except Exception:
            parsed = {}
    for k, default_v in base.items():
        if k == "max_discount_pct":
            if k in parsed and parsed[k] is not None:
                try:
                    base[k] = round(min(100.0, max(0.0, float(parsed[k]))), 1)
                except (TypeError, ValueError):
                    pass
        elif k in parsed:
            base[k] = bool(parsed[k])
    if rg == "owner":
        # Owner always retains settings & full control
        base["manage_settings"] = True
        base["view_cost_profit"] = True
    return base


def get_connection(db_path: str | None = None) -> sqlite3.Connection:
    """Return a SQLite connection configured with row factory and foreign keys."""
    target = db_path or DB_PATH
    parent_dir = os.path.dirname(os.path.abspath(target))
    if parent_dir:
        os.makedirs(parent_dir, exist_ok=True)
    conn = sqlite3.connect(target, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: str | None = None, seed: bool = True) -> None:
    """Create tables if needed and optionally populate initial sample data."""
    conn = get_connection(db_path)
    try:
        cur = conn.cursor()
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS suppliers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                phone TEXT,
                rep_name TEXT,
                rep_phone TEXT,
                address TEXT,
                tax_code TEXT,
                note TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS staff (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                username TEXT UNIQUE,
                pin_hash TEXT,
                role TEXT NOT NULL DEFAULT 'Dược sĩ bán hàng',
                role_group TEXT NOT NULL DEFAULT 'staff',
                permissions_json TEXT,
                phone TEXT,
                commission_pct REAL NOT NULL DEFAULT 1.0,
                base_salary REAL NOT NULL DEFAULT 7000000,
                responsibility_allowance REAL NOT NULL DEFAULT 500000,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS payroll_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                month_str TEXT NOT NULL,
                staff_id INTEGER NOT NULL,
                staff_name TEXT NOT NULL,
                role TEXT NOT NULL,
                base_salary REAL NOT NULL DEFAULT 7000000,
                responsibility_allowance REAL NOT NULL DEFAULT 500000,
                standard_days REAL NOT NULL DEFAULT 30,
                actual_days REAL NOT NULL DEFAULT 30,
                paid_leave_days REAL NOT NULL DEFAULT 2,
                pay_unused_leave INTEGER NOT NULL DEFAULT 1,
                overtime_hours REAL NOT NULL DEFAULT 0,
                overtime_multiplier REAL NOT NULL DEFAULT 1.0,
                sales_revenue REAL NOT NULL DEFAULT 0,
                commission_pct REAL NOT NULL DEFAULT 0,
                commission_amount REAL NOT NULL DEFAULT 0,
                bonus REAL NOT NULL DEFAULT 0,
                deduction REAL NOT NULL DEFAULT 0,
                net_salary REAL NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'draft',
                cashbook_entry_id INTEGER,
                cashbook_code TEXT,
                paid_at TEXT,
                payment_method TEXT,
                note TEXT,
                created_at TEXT NOT NULL,
                UNIQUE(month_str, staff_id),
                FOREIGN KEY (staff_id) REFERENCES staff(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS staff_attendance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                work_date TEXT NOT NULL,
                staff_id INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'present',
                work_hours REAL NOT NULL DEFAULT 8.0,
                overtime_hours REAL NOT NULL DEFAULT 0.0,
                note TEXT,
                updated_at TEXT NOT NULL,
                UNIQUE(work_date, staff_id),
                FOREIGN KEY (staff_id) REFERENCES staff(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS staff_sessions (
                token TEXT PRIMARY KEY,
                staff_id INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (staff_id) REFERENCES staff(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS medicines (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sku TEXT UNIQUE NOT NULL,
                barcode TEXT,
                name TEXT NOT NULL,
                active_ingredient TEXT,
                category TEXT NOT NULL,
                unit TEXT NOT NULL,
                import_unit TEXT,
                conversion_factor INTEGER NOT NULL DEFAULT 1,
                is_rx INTEGER NOT NULL DEFAULT 0,
                product_type TEXT NOT NULL DEFAULT 'otc',
                is_chronic INTEGER NOT NULL DEFAULT 0,
                default_days_supply INTEGER NOT NULL DEFAULT 5,
                min_stock INTEGER NOT NULL DEFAULT 10,
                default_import_price REAL NOT NULL DEFAULT 0,
                default_sale_price REAL NOT NULL DEFAULT 0,
                dosage_guide TEXT,
                image_url TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS batches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                medicine_id INTEGER NOT NULL,
                batch_no TEXT NOT NULL,
                expiry_date TEXT NOT NULL,
                quantity_initial INTEGER NOT NULL,
                quantity_remaining INTEGER NOT NULL,
                import_price REAL NOT NULL,
                sale_price REAL NOT NULL,
                import_order_id INTEGER,
                created_at TEXT NOT NULL,
                FOREIGN KEY (medicine_id) REFERENCES medicines(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS import_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT UNIQUE NOT NULL,
                supplier_id INTEGER,
                invoice_no TEXT,
                import_date TEXT NOT NULL,
                subtotal_amount REAL NOT NULL DEFAULT 0,
                discount_type TEXT NOT NULL DEFAULT 'amount',
                discount_value REAL NOT NULL DEFAULT 0,
                discount_amount REAL NOT NULL DEFAULT 0,
                total_amount REAL NOT NULL DEFAULT 0,
                paid_amount REAL NOT NULL DEFAULT 0,
                debt_amount REAL NOT NULL DEFAULT 0,
                staff_name TEXT NOT NULL DEFAULT 'Dược sĩ Minh',
                note TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (supplier_id) REFERENCES suppliers(id)
            );

            CREATE TABLE IF NOT EXISTS import_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                import_order_id INTEGER NOT NULL,
                medicine_id INTEGER NOT NULL,
                batch_id INTEGER NOT NULL,
                batch_no TEXT NOT NULL,
                expiry_date TEXT NOT NULL,
                import_unit TEXT,
                conversion_factor INTEGER NOT NULL DEFAULT 1,
                import_qty INTEGER,
                import_unit_price REAL,
                discount_pct REAL NOT NULL DEFAULT 0,
                discount_amount REAL NOT NULL DEFAULT 0,
                vat_pct REAL NOT NULL DEFAULT 0,
                vat_amount REAL NOT NULL DEFAULT 0,
                quantity INTEGER NOT NULL,
                import_price REAL NOT NULL,
                sale_price REAL NOT NULL,
                subtotal REAL NOT NULL,
                FOREIGN KEY (import_order_id) REFERENCES import_orders(id) ON DELETE CASCADE,
                FOREIGN KEY (medicine_id) REFERENCES medicines(id),
                FOREIGN KEY (batch_id) REFERENCES batches(id)
            );

            CREATE TABLE IF NOT EXISTS customers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                phone TEXT UNIQUE NOT NULL,
                birthday TEXT,
                gender TEXT DEFAULT 'Nữ',
                health_note TEXT,
                points INTEGER NOT NULL DEFAULT 0,
                tier TEXT NOT NULL DEFAULT 'Thành viên',
                total_spent REAL NOT NULL DEFAULT 0,
                visit_count INTEGER NOT NULL DEFAULT 0,
                last_purchase_at TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS sale_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT UNIQUE NOT NULL,
                customer_id INTEGER,
                customer_name TEXT,
                customer_phone TEXT,
                sale_date TEXT NOT NULL,
                subtotal REAL NOT NULL,
                discount_amount REAL NOT NULL DEFAULT 0,
                points_used INTEGER NOT NULL DEFAULT 0,
                points_earned INTEGER NOT NULL DEFAULT 0,
                total_amount REAL NOT NULL,
                paid_amount REAL NOT NULL DEFAULT 0,
                debt_amount REAL NOT NULL DEFAULT 0,
                total_cost REAL NOT NULL DEFAULT 0,
                payment_method TEXT NOT NULL DEFAULT 'Tiền mặt',
                staff_name TEXT NOT NULL DEFAULT 'Trần Thơm',
                prescription_code TEXT,
                note TEXT,
                status TEXT NOT NULL DEFAULT 'completed',
                created_at TEXT NOT NULL,
                FOREIGN KEY (customer_id) REFERENCES customers(id)
            );

            CREATE TABLE IF NOT EXISTS sale_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sale_order_id INTEGER NOT NULL,
                medicine_id INTEGER NOT NULL,
                batch_id INTEGER NOT NULL,
                batch_no TEXT NOT NULL,
                medicine_name TEXT NOT NULL,
                unit TEXT NOT NULL,
                sale_unit TEXT,
                conversion_factor INTEGER NOT NULL DEFAULT 1,
                conversion_divisor INTEGER NOT NULL DEFAULT 1,
                sale_qty INTEGER,
                quantity INTEGER NOT NULL,
                unit_price REAL NOT NULL,
                cost_price REAL NOT NULL,
                subtotal REAL NOT NULL,
                dosage_instruction TEXT,
                FOREIGN KEY (sale_order_id) REFERENCES sale_orders(id) ON DELETE CASCADE,
                FOREIGN KEY (medicine_id) REFERENCES medicines(id),
                FOREIGN KEY (batch_id) REFERENCES batches(id)
            );

            CREATE TABLE IF NOT EXISTS crm_rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                rule_key TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL,
                trigger_type TEXT NOT NULL,
                delay_days INTEGER NOT NULL DEFAULT 3,
                is_active INTEGER NOT NULL DEFAULT 1,
                channel TEXT NOT NULL DEFAULT 'Zalo OA / SMS',
                template TEXT NOT NULL,
                description TEXT
            );

            CREATE TABLE IF NOT EXISTS crm_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id INTEGER NOT NULL,
                rule_id INTEGER NOT NULL,
                sale_order_id INTEGER,
                trigger_ref TEXT NOT NULL,
                channel TEXT NOT NULL,
                message TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                scheduled_date TEXT NOT NULL,
                sent_at TEXT,
                customer_reply TEXT,
                created_at TEXT NOT NULL,
                UNIQUE(customer_id, rule_id, trigger_ref),
                FOREIGN KEY (customer_id) REFERENCES customers(id) ON DELETE CASCADE,
                FOREIGN KEY (rule_id) REFERENCES crm_rules(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS stocktake_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT UNIQUE NOT NULL,
                stocktake_date TEXT NOT NULL,
                staff_name TEXT NOT NULL DEFAULT 'Trần Thơm',
                scope_note TEXT,
                total_items INTEGER NOT NULL DEFAULT 0,
                diff_items INTEGER NOT NULL DEFAULT 0,
                total_diff_value REAL NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'balanced',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS stocktake_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                stocktake_order_id INTEGER NOT NULL,
                medicine_id INTEGER NOT NULL,
                batch_id INTEGER NOT NULL,
                sku TEXT NOT NULL,
                medicine_name TEXT NOT NULL,
                unit TEXT NOT NULL,
                batch_no TEXT NOT NULL,
                expiry_date TEXT NOT NULL,
                system_qty INTEGER NOT NULL,
                actual_qty INTEGER NOT NULL,
                diff_qty INTEGER NOT NULL,
                cost_price REAL NOT NULL,
                diff_value REAL NOT NULL,
                reason TEXT,
                FOREIGN KEY (stocktake_order_id) REFERENCES stocktake_orders(id) ON DELETE CASCADE,
                FOREIGN KEY (medicine_id) REFERENCES medicines(id),
                FOREIGN KEY (batch_id) REFERENCES batches(id)
            );

            CREATE TABLE IF NOT EXISTS reorder_orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT UNIQUE NOT NULL,
                supplier_id INTEGER,
                supplier_name TEXT,
                rep_name TEXT,
                rep_phone TEXT,
                reorder_date TEXT NOT NULL,
                total_items INTEGER NOT NULL DEFAULT 0,
                estimated_total REAL NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'pending',
                import_order_id INTEGER,
                import_code TEXT,
                note TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS reorder_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                reorder_order_id INTEGER NOT NULL,
                medicine_id INTEGER NOT NULL,
                sku TEXT NOT NULL,
                medicine_name TEXT NOT NULL,
                unit TEXT NOT NULL,
                ordered_qty INTEGER NOT NULL,
                received_qty INTEGER NOT NULL DEFAULT 0,
                estimated_price REAL NOT NULL DEFAULT 0,
                estimated_subtotal REAL NOT NULL DEFAULT 0,
                FOREIGN KEY (reorder_order_id) REFERENCES reorder_orders(id) ON DELETE CASCADE,
                FOREIGN KEY (medicine_id) REFERENCES medicines(id)
            );

            CREATE TABLE IF NOT EXISTS cashbook_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT UNIQUE NOT NULL,
                entry_type TEXT NOT NULL,
                category TEXT NOT NULL,
                target_type TEXT,
                target_id INTEGER,
                target_name TEXT,
                sale_order_id INTEGER,
                import_order_id INTEGER,
                amount REAL NOT NULL,
                payment_method TEXT NOT NULL DEFAULT 'Tiền mặt',
                entry_date TEXT NOT NULL,
                staff_name TEXT NOT NULL DEFAULT 'Trần Thơm',
                note TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS medicine_categories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT UNIQUE NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS store_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            );
            """
        )
        conn.commit()
        _ensure_columns(conn)
        now_cfg = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        for k, v in (
            ("pharmacy_name", "Nhà Thuốc Nguyễn Bàng"),
            ("hotline", "0386 637 069"),
            ("address", ""),
            ("receipt_footer", "Cảm ơn quý khách đã tin tưởng Nhà Thuốc Nguyễn Bàng! Dùng thuốc đúng liều, đúng giờ."),
        ):
            conn.execute(
                "INSERT OR IGNORE INTO store_settings (key, value, updated_at) VALUES (?, ?, ?)",
                (k, v, now_cfg),
            )
        conn.commit()

        if seed:
            count = cur.execute("SELECT COUNT(*) FROM medicines").fetchone()[0]
            if count == 0:
                _seed_data(conn)
        _backfill_barcodes(conn)
    finally:
        conn.close()


def generate_ean13(med_id: int) -> str:
    """Generate a valid 13-digit Vietnamese-prefix (893) EAN-13 barcode for a medicine ID."""
    base = f"8938501{med_id:05d}"
    total = sum(int(ch) * (1 if idx % 2 == 0 else 3) for idx, ch in enumerate(base))
    check = (10 - (total % 10)) % 10
    return f"{base}{check}"


def _backfill_barcodes(conn: sqlite3.Connection) -> None:
    rows = conn.execute("SELECT id FROM medicines WHERE barcode IS NULL OR TRIM(barcode) = ''").fetchall()
    if not rows:
        return
    for r in rows:
        conn.execute("UPDATE medicines SET barcode = ? WHERE id = ?", (generate_ean13(r["id"]), r["id"]))
    conn.commit()


def _ensure_columns(conn: sqlite3.Connection) -> None:
    """Safely migrate existing SQLite databases when new columns are introduced."""
    migrations = {
        "suppliers": [
            ("rep_name", "TEXT"),
            ("rep_phone", "TEXT"),
        ],
        "staff": [
            ("username", "TEXT"),
            ("pin_hash", "TEXT"),
            ("role_group", "TEXT NOT NULL DEFAULT 'staff'"),
            ("permissions_json", "TEXT"),
            ("base_salary", "REAL NOT NULL DEFAULT 7000000"),
            ("responsibility_allowance", "REAL NOT NULL DEFAULT 500000"),
        ],
        "payroll_records": [
            ("paid_leave_days", "REAL NOT NULL DEFAULT 2"),
            ("pay_unused_leave", "INTEGER NOT NULL DEFAULT 1"),
            ("overtime_hours", "REAL NOT NULL DEFAULT 0"),
            ("overtime_multiplier", "REAL NOT NULL DEFAULT 1.0"),
        ],
        "medicines": [
            ("barcode", "TEXT"),
            ("import_unit", "TEXT"),
            ("conversion_factor", "INTEGER NOT NULL DEFAULT 1"),
            ("product_type", "TEXT NOT NULL DEFAULT 'otc'"),
            ("image_url", "TEXT NOT NULL DEFAULT ''"),
        ],
        "import_orders": [
            ("subtotal_amount", "REAL NOT NULL DEFAULT 0"),
            ("discount_type", "TEXT NOT NULL DEFAULT 'amount'"),
            ("discount_value", "REAL NOT NULL DEFAULT 0"),
            ("discount_amount", "REAL NOT NULL DEFAULT 0"),
            ("paid_amount", "REAL NOT NULL DEFAULT 0"),
            ("debt_amount", "REAL NOT NULL DEFAULT 0"),
            ("reorder_order_id", "INTEGER"),
        ],
        "sale_orders": [
            ("paid_amount", "REAL NOT NULL DEFAULT 0"),
            ("debt_amount", "REAL NOT NULL DEFAULT 0"),
        ],
        "import_items": [
            ("import_unit", "TEXT"),
            ("conversion_factor", "INTEGER NOT NULL DEFAULT 1"),
            ("import_qty", "INTEGER"),
            ("import_unit_price", "REAL"),
            ("discount_pct", "REAL NOT NULL DEFAULT 0"),
            ("discount_amount", "REAL NOT NULL DEFAULT 0"),
            ("vat_pct", "REAL NOT NULL DEFAULT 0"),
            ("vat_amount", "REAL NOT NULL DEFAULT 0"),
        ],
        "sale_items": [
            ("sale_unit", "TEXT"),
            ("conversion_factor", "INTEGER NOT NULL DEFAULT 1"),
            ("conversion_divisor", "INTEGER NOT NULL DEFAULT 1"),
            ("sale_qty", "INTEGER"),
        ],
    }
    newly_added_imp_paid = "paid_amount" not in {r[1] for r in conn.execute("PRAGMA table_info(import_orders)").fetchall()}
    newly_added_sale_paid = "paid_amount" not in {r[1] for r in conn.execute("PRAGMA table_info(sale_orders)").fetchall()}
    newly_added_med_type = "product_type" not in {r[1] for r in conn.execute("PRAGMA table_info(medicines)").fetchall()}
    for table, cols in migrations.items():
        existing = {r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        for col_name, col_def in cols:
            if col_name not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}")
    if newly_added_imp_paid:
        conn.execute("UPDATE import_orders SET paid_amount = total_amount, debt_amount = 0 WHERE paid_amount = 0 AND debt_amount = 0")
    if newly_added_sale_paid:
        conn.execute("UPDATE sale_orders SET paid_amount = total_amount, debt_amount = 0 WHERE paid_amount = 0 AND debt_amount = 0 AND status = 'completed'")
    if newly_added_med_type:
        conn.execute("UPDATE medicines SET product_type = CASE WHEN is_rx = 1 THEN 'rx' WHEN LOWER(COALESCE(category, '')) LIKE '%tpcn%' THEN 'tpcn' ELSE 'otc' END")

    staff_count = conn.execute("SELECT COUNT(*) FROM staff").fetchone()[0]
    if staff_count == 0:
        owner_pin = _require_initial_pin("OWNER_INITIAL_PIN")
        staff_pin = _require_initial_pin("STAFF_INITIAL_PIN")
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        conn.executemany(
            """INSERT INTO staff (
                name, username, pin_hash, role, role_group, permissions_json, phone, commission_pct, is_active, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)""",
            [
                ("Trần Thơm", "thom", hash_pin(owner_pin), "Chủ nhà thuốc", "owner", json.dumps(ROLE_PERMISSION_PRESETS["owner"]), "0386637069", 1.0, now_str),
                ("Thu Phương", "phuong", hash_pin(staff_pin), "Dược sĩ bán hàng", "staff", json.dumps(ROLE_PERMISSION_PRESETS["staff"]), "0912000222", 1.5, now_str),
            ],
        )
    else:
        existing_users = {
            (r["username"] or "").strip().lower()
            for r in conn.execute("SELECT username FROM staff WHERE TRIM(COALESCE(username, '')) != ''").fetchall()
        }
        has_owner = conn.execute("SELECT COUNT(*) FROM staff WHERE is_active = 1 AND role_group = 'owner'").fetchone()[0] > 0
        for r in conn.execute("SELECT * FROM staff ORDER BY id ASC").fetchall():
            updates: dict[str, Any] = {}
            rg = (r["role_group"] or "").strip().lower()
            role_low = (r["role"] or "").lower()
            name_low = (r["name"] or "").lower()
            if rg not in ROLE_PERMISSION_PRESETS or not (r["pin_hash"] or "").strip():
                if not has_owner and ("chủ" in role_low or "quản lý" in role_low or "lan" in name_low or r["id"] == 1):
                    rg = "owner"
                    has_owner = True
                    fallback_env = "OWNER_INITIAL_PIN"
                elif "quản lý" in role_low or "kho" in role_low:
                    rg = "manager"
                    fallback_env = "STAFF_INITIAL_PIN"
                else:
                    rg = "staff"
                    fallback_env = "STAFF_INITIAL_PIN"
                updates["role_group"] = rg
                if not (r["pin_hash"] or "").strip():
                    updates["pin_hash"] = hash_pin(_fallback_pin_from_env(fallback_env))
            if not (r["username"] or "").strip():
                base_u = slugify_username(r["name"], r["id"])
                cand = base_u
                suffix = 2
                while cand in existing_users:
                    cand = f"{base_u}{suffix}"
                    suffix += 1
                existing_users.add(cand)
                updates["username"] = cand
            if not (r["permissions_json"] or "").strip():
                eff_rg = updates.get("role_group") or rg or "staff"
                updates["permissions_json"] = json.dumps(ROLE_PERMISSION_PRESETS.get(eff_rg, ROLE_PERMISSION_PRESETS["staff"]))
            if updates:
                set_clause = ", ".join(f"{k} = ?" for k in updates)
                conn.execute(f"UPDATE staff SET {set_clause} WHERE id = ?", (*updates.values(), r["id"]))
        if not has_owner:
            first_row = conn.execute("SELECT id FROM staff WHERE is_active = 1 ORDER BY id ASC LIMIT 1").fetchone()
            if first_row:
                conn.execute(
                    "UPDATE staff SET role_group = 'owner', permissions_json = ? WHERE id = ?",
                    (json.dumps(ROLE_PERMISSION_PRESETS["owner"]), first_row["id"]),
                )
        old_owner = conn.execute(
            "SELECT id FROM staff WHERE LOWER(TRIM(COALESCE(username, ''))) = 'lan' AND name = 'Dược sĩ Lan'"
        ).fetchone()
        thom_exists = conn.execute(
            "SELECT id FROM staff WHERE LOWER(TRIM(COALESCE(username, ''))) = 'thom'"
        ).fetchone()
        if old_owner and not thom_exists:
            conn.execute(
                "UPDATE staff SET name = 'Trần Thơm', username = 'thom', role = 'Chủ nhà thuốc' WHERE id = ?",
                (old_owner["id"],),
            )
            for tbl in ("sale_orders", "import_orders", "stocktake_orders", "cashbook_entries", "payroll_records"):
                conn.execute(f"UPDATE {tbl} SET staff_name = 'Trần Thơm' WHERE staff_name = 'Dược sĩ Lan'")
            conn.commit()
        hoa_row = conn.execute(
            "SELECT id FROM staff WHERE LOWER(TRIM(COALESCE(username, ''))) = 'hoa' AND name = 'Dược sĩ Hoa'"
        ).fetchone()
        minh_row = conn.execute(
            "SELECT id FROM staff WHERE LOWER(TRIM(COALESCE(username, ''))) = 'minh' AND name = 'Dược sĩ Minh'"
        ).fetchone()
        phuong_exists = conn.execute(
            "SELECT id FROM staff WHERE LOWER(TRIM(COALESCE(username, ''))) = 'phuong'"
        ).fetchone()
        if not phuong_exists and (hoa_row or minh_row):
            target_id = (hoa_row or minh_row)["id"]
            existing_hash = conn.execute("SELECT pin_hash FROM staff WHERE id = ?", (target_id,)).fetchone()["pin_hash"]
            migrated_hash = (existing_hash or "").strip() or hash_pin(_fallback_pin_from_env("STAFF_INITIAL_PIN"))
            conn.execute(
                """UPDATE staff
                   SET name = 'Thu Phương', username = 'phuong', role = 'Dược sĩ bán hàng',
                       role_group = 'staff', pin_hash = ?, permissions_json = ?
                   WHERE id = ?""",
                (migrated_hash, json.dumps(ROLE_PERMISSION_PRESETS["staff"]), target_id),
            )
            if minh_row and minh_row["id"] != target_id:
                conn.execute("DELETE FROM staff WHERE id = ?", (minh_row["id"],))
            for tbl in ("sale_orders", "import_orders", "stocktake_orders", "cashbook_entries", "payroll_records"):
                conn.execute(f"UPDATE {tbl} SET staff_name = 'Thu Phương' WHERE staff_name IN ('Dược sĩ Minh', 'Dược sĩ Hoa')")
            conn.commit()

    cat_count = conn.execute("SELECT COUNT(*) FROM medicine_categories").fetchone()[0]
    if cat_count == 0:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        default_cats = [
            "Giảm đau - Hạ sốt",
            "Kháng sinh",
            "Vitamin & TPCN",
            "Tim mạch - Tiểu đường",
            "Tiêu hóa",
            "Dị ứng - Hô hấp",
            "Cơ xương khớp",
            "Da liễu - Thuốc bôi",
            "Mắt - Tai - Mũi - Họng",
            "Gan mật - Giải độc",
            "Thần kinh - Hoạt huyết",
            "Phụ khoa - Tiết niệu",
            "Mẹ & Bé - Sữa dinh dưỡng",
            "Đông y - Thảo dược",
            "Dược mỹ phẩm",
            "Vật tư y tế",
            "Thiết bị đo y tế",
            "Thuốc khác",
        ]
        for c in default_cats:
            conn.execute("INSERT OR IGNORE INTO medicine_categories (name, created_at) VALUES (?, ?)", (c, now_str))
        for r in conn.execute("SELECT DISTINCT TRIM(category) AS cat FROM medicines WHERE TRIM(COALESCE(category, '')) != ''").fetchall():
            conn.execute("INSERT OR IGNORE INTO medicine_categories (name, created_at) VALUES (?, ?)", (r["cat"], now_str))
    conn.execute(
        "UPDATE crm_rules SET template = REPLACE(template, 'Nhà Thuốc An Tâm', 'Nhà Thuốc Nguyễn Bàng') WHERE template LIKE '%Nhà Thuốc An Tâm%'"
    )
    conn.execute(
        "UPDATE crm_logs SET message = REPLACE(message, 'Nhà Thuốc An Tâm', 'Nhà Thuốc Nguyễn Bàng') WHERE message LIKE '%Nhà Thuốc An Tâm%'"
    )
    conn.execute(
        "UPDATE crm_rules SET template = REPLACE(REPLACE(template, '0918 198 495', '0386 637 069'), '0918198495', '0386637069'), channel = REPLACE(channel, '0918 198 495', '0386 637 069') WHERE template LIKE '%0918%' OR channel LIKE '%0918%'"
    )
    conn.execute(
        "UPDATE crm_logs SET message = REPLACE(REPLACE(message, '0918 198 495', '0386 637 069'), '0918198495', '0386637069'), channel = REPLACE(channel, '0918 198 495', '0386 637 069') WHERE message LIKE '%0918%' OR channel LIKE '%0918%'"
    )
    if conn.execute("SELECT COUNT(*) FROM cashbook_entries").fetchone()[0] == 0:
        for idx, s in enumerate(
            conn.execute(
                "SELECT * FROM sale_orders WHERE status = 'completed' AND paid_amount > 0 ORDER BY id ASC"
            ).fetchall(),
            start=1,
        ):
            d_str = s["sale_date"][:10]
            conn.execute(
                """INSERT INTO cashbook_entries (
                    code, entry_type, category, target_type, target_id, target_name,
                    sale_order_id, amount, payment_method, entry_date, staff_name, note, created_at
                ) VALUES (?, 'receipt', 'Bán hàng', 'customer', ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    f"PT-{d_str.replace('-', '')}-{idx:03d}",
                    s["customer_id"],
                    s["customer_name"] or "Khách lẻ",
                    s["id"],
                    s["paid_amount"],
                    s["payment_method"] or "Tiền mặt",
                    d_str,
                    s["staff_name"] or "Trần Thơm",
                    f"Thu tiền bán hàng {s['code']}",
                    s["created_at"],
                ),
            )
        for idx, imp in enumerate(
            conn.execute("SELECT * FROM import_orders WHERE paid_amount > 0 ORDER BY id ASC").fetchall(),
            start=1,
        ):
            d_str = imp["import_date"][:10]
            sup_name = "Nhà cung cấp"
            if imp["supplier_id"]:
                sr = conn.execute("SELECT name FROM suppliers WHERE id = ?", (imp["supplier_id"],)).fetchone()
                if sr:
                    sup_name = sr["name"]
            conn.execute(
                """INSERT INTO cashbook_entries (
                    code, entry_type, category, target_type, target_id, target_name,
                    import_order_id, amount, payment_method, entry_date, staff_name, note, created_at
                ) VALUES (?, 'payment', 'Nhập hàng', 'supplier', ?, ?, ?, ?, 'Chuyển khoản', ?, ?, ?, ?)""",
                (
                    f"PC-{d_str.replace('-', '')}-{idx:03d}",
                    imp["supplier_id"],
                    sup_name,
                    imp["id"],
                    imp["paid_amount"],
                    d_str,
                    imp["staff_name"] or "Dược sĩ Minh",
                    f"Thanh toán phiếu nhập {imp['code']}",
                    imp["created_at"],
                ),
            )
    conn.commit()


def _seed_data(conn: sqlite3.Connection) -> None:
    """Populate realistic Vietnamese pharmacy inventory, orders, and CRM rules."""
    now = datetime.now()
    now_str = now.strftime("%Y-%m-%d %H:%M:%S")
    today = now.date()

    suppliers = [
        ("Công ty CP Dược Hậu Giang (DHG)", "02923891433", "288 Bis Nguyễn Văn Cừ, Cần Thơ", "1800156801", "Nhà phân phối chính hãng"),
        ("Công ty Dược phẩm Traphaco", "18006612", "75 Yên Ninh, Ba Đình, Hà Nội", "0100108656", "Đông dược & TPCN"),
        ("Zuellig Pharma Việt Nam", "02839102650", "Quận 7, TP.HCM", "0301451234", "Thuốc nhập khẩu & kê đơn"),
        ("Công ty CP Dược phẩm Pharmacity Supply", "02873001234", "KCN Tân Bình, TP.HCM", "0312890123", "Vật tư y tế & OTC"),
    ]
    conn.executemany(
        "INSERT INTO suppliers (name, phone, address, tax_code, note, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        [(s[0], s[1], s[2], s[3], s[4], now_str) for s in suppliers],
    )

    # (sku, name, active_ingredient, category, unit, is_rx, is_chronic, days_supply, min_stock, import_price, sale_price, dosage)
    medicines = [
        ("THU001", "Panadol Extra Đỏ (Hộp 180v)", "Paracetamol 500mg + Caffeine 65mg", "Giảm đau - Hạ sốt", "Vỉ", 0, 0, 3, 20, 22000, 30000, "Uống 1-2 viên/lần khi đau đầu/sốt, cách nhau 4-6h"),
        ("THU002", "Augmentin 1g (Hộp 14v)", "Amoxicillin 875mg + Clavulanic 125mg", "Kháng sinh", "Hộp", 1, 0, 7, 10, 185000, 235000, "Ngày uống 2 lần, mỗi lần 1 viên ngay trước bữa ăn"),
        ("THU003", "Enervon-C (Lọ 100v)", "Vitamin C 500mg + Vitamin B Complex", "Vitamin & TPCN", "Vỉ", 0, 1, 15, 25, 28000, 40000, "Uống 1 viên/ngày vào buổi sáng sau ăn"),
        ("THU004", "Glucophage XR 750mg", "Metformin HCl 750mg", "Tim mạch - Tiểu đường", "Hộp", 1, 1, 30, 12, 135000, 175000, "Uống 1 viên/ngày vào bữa tối theo đơn bác sĩ"),
        ("THU005", "Coversyl 5mg (Hộp 30v)", "Perindopril 5mg", "Tim mạch - Tiểu đường", "Hộp", 1, 1, 30, 12, 195000, 245000, "Uống 1 viên/ngày vào buổi sáng trước ăn"),
        ("THU006", "Gaviscon Dual Action (Hộp 24 gói)", "Natri alginat + Natri bicarbonat", "Tiêu hóa", "Hộp", 0, 0, 7, 15, 118000, 155000, "Uống 1-2 gói sau bữa ăn và trước khi đi ngủ"),
        ("THU007", "Enterogermina 2 tỷ (Hộp 20 ống)", "Bacillus clausii 2 tỷ bào tử", "Tiêu hóa", "Hộp", 0, 0, 10, 15, 132000, 170000, "Lắc đều, uống 1-2 ống/ngày cách kháng sinh 2 giờ"),
        ("THU008", "Oresol 245 (Hộp 20 gói)", "Glucose + Natri clorid + Kali clorid", "Tiêu hóa", "Gói", 0, 0, 3, 40, 3500, 6000, "Pha 1 gói với 200ml nước đun sôi để nguội"),
        ("THU009", "Efferalgan 500mg (Hộp 16v sủi)", "Paracetamol 500mg", "Giảm đau - Hạ sốt", "Tuýp", 0, 0, 4, 15, 42000, 58000, "Hòa tan 1 viên vào 200ml nước, uống khi sốt >38.5°C"),
        ("THU010", "Telfast HD 180mg (Hộp 10v)", "Fexofenadine 180mg", "Dị ứng - Hô hấp", "Hộp", 0, 0, 7, 15, 68000, 92000, "Uống 1 viên/ngày, không dùng chung nước trái cây"),
        ("THU011", "Siro Ho Bảo Thanh (Chai 125ml)", "Xuyên bối mẫu, Tỳ bà diệp, Mật ong", "Dị ứng - Hô hấp", "Chai", 0, 0, 5, 18, 46000, 62000, "Người lớn 15ml/lần x 3 lần/ngày"),
        ("THU012", "Nước muối sinh lý Natri Clorid 0.9%", "Natri Clorid 0.9%", "Vật tư y tế", "Chai", 0, 0, 10, 50, 5500, 10000, "Dùng rửa mũi, súc họng hằng ngày"),
        ("THU013", "Kem chống nắng La Roche-Posay Anthelios", "Mexoryl 400 SPF50+", "Dược mỹ phẩm", "Tuýp", 0, 1, 45, 6, 360000, 485000, "Thoa trước khi ra nắng 20 phút, thoa lại sau 2-3 giờ"),
        ("THU014", "Omega-3 Fish Oil 1000mg (Lọ 100v)", "EPA 180mg + DHA 120mg", "Vitamin & TPCN", "Lọ", 0, 1, 30, 10, 210000, 295000, "Uống 1-2 viên/ngày trong hoặc ngay sau bữa ăn"),
        ("THU015", "Khẩu trang y tế 4 lớp (Hộp 50 cái)", "Vải không dệt kháng khuẩn", "Vật tư y tế", "Hộp", 0, 0, 20, 30, 22000, 35000, "Đeo che kín mũi miệng, thay mới mỗi ngày"),
        ("THU016", "Berberin BM (Lọ 100v)", "Berberin clorid 50mg", "Tiêu hóa", "Lọ", 0, 0, 5, 15, 18000, 28000, "Uống 2-4 viên/lần x 2 lần/ngày"),
    ]
    conn.executemany(
        """INSERT INTO medicines (
            sku, name, active_ingredient, category, unit, is_rx, is_chronic,
            default_days_supply, min_stock, default_import_price, default_sale_price, dosage_guide, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        [(*m, now_str) for m in medicines],
    )

    # Create initial import orders and batches (including near-expiry and low-stock scenarios)
    imp1_date = (today - timedelta(days=40)).strftime("%Y-%m-%d")
    imp2_date = (today - timedelta(days=15)).strftime("%Y-%m-%d")

    conn.execute(
        "INSERT INTO import_orders (code, supplier_id, invoice_no, import_date, total_amount, staff_name, note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        ("PN-202610-001", 1, "HD-DHG-8821", imp1_date, 0, "Thu Phương", "Nhập hàng định kỳ đầu tháng", now_str),
    )
    conn.execute(
        "INSERT INTO import_orders (code, supplier_id, invoice_no, import_date, total_amount, staff_name, note, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        ("PN-202611-002", 3, "HD-ZUE-1190", imp2_date, 0, "Trần Thơm", "Bổ sung thuốc kê đơn & TPCN", now_str),
    )

    med_rows = conn.execute("SELECT id, sku, default_import_price, default_sale_price FROM medicines").fetchall()
    med_by_sku = {r["sku"]: r for r in med_rows}

    batch_specs = [
        # (sku, batch_no, expiry_days_from_today, qty_init, qty_rem, import_order_id)
        ("THU001", "PAN-2409A", 28, 30, 12, 1),     # Sắp hết hạn (<30 ngày)
        ("THU001", "PAN-2510B", 420, 80, 65, 2),
        ("THU002", "AUG-2501", 290, 25, 18, 2),
        ("THU003", "ENV-2411", 48, 40, 22, 1),      # Sắp hết hạn (<60 ngày)
        ("THU003", "ENV-2508", 380, 60, 50, 2),
        ("THU004", "GLU-2506", 310, 30, 20, 2),
        ("THU005", "COV-2504", 240, 24, 9, 2),      # Dưới ngưỡng min_stock (12)
        ("THU006", "GAV-2509", 365, 35, 24, 1),
        ("THU007", "ENT-2511", 410, 30, 21, 2),
        ("THU008", "ORE-2502", 210, 100, 72, 1),
        ("THU009", "EFF-2412", 18, 20, 6, 1),       # Sắp hết hạn khẩn cấp + tồn thấp
        ("THU010", "TEL-2507", 340, 30, 19, 1),
        ("THU011", "BTH-2505", 290, 40, 26, 1),
        ("THU012", "NCL-2510", 500, 120, 85, 1),
        ("THU013", "LRP-2503", 450, 15, 4, 2),      # Dưới min_stock (6)
        ("THU014", "OMG-2508", 520, 25, 16, 2),
        ("THU015", "KTY-2512", 720, 80, 58, 1),
        ("THU016", "BER-2408", -5, 15, 5, 1),       # Đã hết hạn để test cảnh báo & FEFO bỏ qua
        ("THU016", "BER-2509", 390, 40, 34, 2),
    ]

    imp_totals = {1: 0.0, 2: 0.0}
    for sku, bno, exp_days, q_init, q_rem, imp_id in batch_specs:
        m = med_by_sku[sku]
        exp_str = (today + timedelta(days=exp_days)).strftime("%Y-%m-%d")
        ip = m["default_import_price"]
        sp = m["default_sale_price"]
        cur = conn.execute(
            """INSERT INTO batches (
                medicine_id, batch_no, expiry_date, quantity_initial, quantity_remaining,
                import_price, sale_price, import_order_id, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (m["id"], bno, exp_str, q_init, q_rem, ip, sp, imp_id, now_str),
        )
        batch_id = cur.lastrowid
        sub = q_init * ip
        imp_totals[imp_id] += sub
        conn.execute(
            """INSERT INTO import_items (
                import_order_id, medicine_id, batch_id, batch_no, expiry_date,
                quantity, import_price, sale_price, subtotal
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (imp_id, m["id"], batch_id, bno, exp_str, q_init, ip, sp, sub),
        )

    for imp_id, tot in imp_totals.items():
        conn.execute("UPDATE import_orders SET total_amount = ?, paid_amount = ?, debt_amount = 0 WHERE id = ?", (tot, tot, imp_id))

    # Customers (including birthday this week/today, chronic patients, inactive customers)
    bday_today = today.strftime("1985-%m-%d")
    bday_soon = (today + timedelta(days=2)).strftime("1992-%m-%d")
    customers = [
        ("Nguyễn Thị Hồng Nhung", "0912345678", bday_today, "Nữ", "Tiền sử đau dạ dày, thích tư vấn Zalo", 240, "Vàng"),
        ("Trần Văn Hùng", "0987654321", "1964-05-18", "Nam", "Tiểu đường tuýp 2, cao huyết áp", 580, "VIP"),
        ("Lê Minh Phương", "0903456789", bday_soon, "Nữ", "Da nhạy cảm, hay mua dược mỹ phẩm", 165, "Bạc"),
        ("Phạm Quốc Tuấn", "0938112233", "1978-08-22", "Nam", "Dị ứng thời tiết", 90, "Thành viên"),
        ("Hoàng Thị Mai Anh", "0979223344", "1995-03-14", "Nữ", "Có con nhỏ 4 tuổi", 310, "Vàng"),
        ("Đỗ Đức Thắng", "0918556677", "1959-12-01", "Nam", "Cao huyết áp định kỳ", 420, "VIP"),
        ("Vũ Thu Hà", "0966778899", "1989-07-09", "Nữ", "Hay mua Vitamin & TPCN", 120, "Bạc"),
        ("Bùi Thanh Tâm", "0945112299", "1990-01-25", "Nữ", "Không ghi chú đặc biệt", 45, "Thành viên"),
    ]
    conn.executemany(
        """INSERT INTO customers (
            name, phone, birthday, gender, health_note, points, tier, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        [(*c, now_str) for c in customers],
    )

    # Create historical sale orders across last 35 days so Reports / Analytics / Auto-CRM work richly
    cust_rows = conn.execute("SELECT id, name, phone FROM customers").fetchall()
    all_meds = conn.execute("SELECT id, sku, name, unit, default_import_price, default_sale_price, dosage_guide FROM medicines").fetchall()
    med_map = {m["sku"]: m for m in all_meds}
    batch_map = {}
    for b in conn.execute("SELECT id, medicine_id, batch_no, expiry_date FROM batches ORDER BY expiry_date ASC").fetchall():
        batch_map.setdefault(b["medicine_id"], b)

    historical_orders = [
        # (days_ago, hour, cust_idx, payment_method, items: [(sku, qty)])
        (34, 9, 1, "Tiền mặt", [("THU004", 1), ("THU005", 1)]),      # Chronic refill due (>30 days)
        (28, 17, 5, "Chuyển khoản", [("THU005", 1), ("THU014", 1)]),  # Chronic refill due (~28 days)
        (25, 10, 6, "Chuyển khoản", [("THU003", 2), ("THU014", 1)]),  # Vitamin refill
        (20, 19, 3, "Tiền mặt", [("THU010", 1), ("THU012", 2)]),
        (18, 8, 4, "Tiền mặt", [("THU011", 2), ("THU008", 5)]),
        (14, 18, 0, "Chuyển khoản", [("THU006", 1), ("THU007", 1)]),
        (11, 16, 2, "Chuyển khoản", [("THU013", 1), ("THU003", 2)]),
        (8, 9, 1, "Tiền mặt", [("THU004", 1), ("THU014", 1)]),
        (6, 20, 4, "Tiền mặt", [("THU001", 2), ("THU011", 1), ("THU015", 1)]),
        (4, 11, 7, "Tiền mặt", [("THU002", 1), ("THU007", 1)]),       # Rx antibiotic 4 days ago -> trigger follow-up!
        (3, 18, 3, "Chuyển khoản", [("THU002", 1), ("THU009", 1)]),   # 3 days ago -> trigger follow-up!
        (2, 10, 0, "Chuyển khoản", [("THU001", 2), ("THU006", 1)]),
        (1, 17, 5, "Tiền mặt", [("THU005", 1), ("THU012", 3)]),
        (1, 19, 6, "Chuyển khoản", [("THU003", 3), ("THU015", 2)]),
        (0, 8, 4, "Tiền mặt", [("THU011", 1), ("THU008", 4), ("THU012", 2)]),
        (0, 9, 2, "Chuyển khoản", [("THU013", 1), ("THU001", 2)]),
    ]

    cust_totals: dict[int, float] = {}
    cust_visits: dict[int, int] = {}
    cust_last: dict[int, str] = {}

    for idx, (d_ago, hr, c_idx, p_method, items) in enumerate(historical_orders, start=1):
        c = cust_rows[c_idx]
        sale_dt = (now - timedelta(days=d_ago)).replace(hour=hr, minute=(idx * 7) % 59, second=0)
        sale_str = sale_dt.strftime("%Y-%m-%d %H:%M:%S")
        code = f"HD-{sale_dt.strftime('%Y%m%d')}-{idx:03d}"

        subtotal = 0.0
        total_cost = 0.0
        prepared_items: list[tuple[Any, ...]] = []
        for sku, qty in items:
            m = med_map[sku]
            b = batch_map[m["id"]]
            up = m["default_sale_price"]
            cp = m["default_import_price"]
            sub = up * qty
            subtotal += sub
            total_cost += cp * qty
            prepared_items.append((m["id"], b["id"], b["batch_no"], m["name"], m["unit"], qty, up, cp, sub, m["dosage_guide"]))

        discount = 10000.0 if subtotal >= 400000 else 0.0
        total_amount = max(0.0, subtotal - discount)
        earned = int(total_amount // 100000)

        staff_cycle = ["Trần Thơm", "Thu Phương"]
        assigned_staff = staff_cycle[idx % 2]
        cur = conn.execute(
            """INSERT INTO sale_orders (
                code, customer_id, customer_name, customer_phone, sale_date,
                subtotal, discount_amount, points_used, points_earned,
                total_amount, paid_amount, debt_amount, total_cost, payment_method, staff_name, note, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?, ?, 'completed', ?)""",
            (code, c["id"], c["name"], c["phone"], sale_str, subtotal, discount, 0, earned, total_amount, total_amount, total_cost, p_method, assigned_staff, "Đơn tư vấn tại quầy", sale_str),
        )
        order_id = cur.lastrowid
        for it in prepared_items:
            conn.execute(
                """INSERT INTO sale_items (
                    sale_order_id, medicine_id, batch_id, batch_no, medicine_name,
                    unit, quantity, unit_price, cost_price, subtotal, dosage_instruction
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (order_id, *it),
            )

        cust_totals[c["id"]] = cust_totals.get(c["id"], 0.0) + total_amount
        cust_visits[c["id"]] = cust_visits.get(c["id"], 0) + 1
        if c["id"] not in cust_last or sale_str > cust_last[c["id"]]:
            cust_last[c["id"]] = sale_str

    for cid, tot in cust_totals.items():
        conn.execute(
            "UPDATE customers SET total_spent = ?, visit_count = ?, last_purchase_at = ? WHERE id = ?",
            (tot, cust_visits[cid], cust_last[cid], cid),
        )

    # Automated CRM rules
    rules = [
        (
            "post_rx_followup",
            "Hỏi thăm sau uống thuốc 3 ngày",
            "after_purchase_rx",
            3,
            1,
            "Zalo OA / SMS",
            "Chào anh/chị {ten_kh}, Nhà Thuốc Nguyễn Bàng hỏi thăm tình hình sức khỏe sau {so_ngay} ngày dùng đơn {ten_thuoc} ạ. Nếu có dấu hiệu bất thường hãy nhắn Zalo 0386637069 cho dược sĩ nhé!",
            "Tự động nhắc hỏi thăm khách mua thuốc kê đơn hoặc kháng sinh sau 3 ngày.",
        ),
        (
            "chronic_refill",
            "Nhắc tái mua thuốc mãn tính / định kỳ",
            "refill_due",
            25,
            1,
            "Zalo OA / SMS",
            "Chào {ten_kh}, liệu trình {ten_thuoc} của anh/chị sắp hết. Nhà Thuốc Nguyễn Bàng xin phép nhắc lịch tái mua (tặng ưu đãi điểm tích lũy {diem}đ khi đặt trước hôm nay qua Zalo 0386637069 ạ).",
            "Tự động quét khách mua thuốc mãn tính/TPCN dài ngày sắp đến kỳ mua lại.",
        ),
        (
            "birthday_wish",
            "Chúc mừng sinh nhật & Tặng ưu đãi",
            "birthday",
            0,
            1,
            "Zalo OA",
            "Chúc mừng sinh nhật anh/chị {ten_kh}! Nhà Thuốc Nguyễn Bàng gửi tặng anh/chị mã giảm 10% (tối đa 50.000đ) cùng 50 điểm thưởng khi ghé nhà thuốc trong tuần sinh nhật.",
            "Tự động tạo lời chúc và voucher cho khách có sinh nhật trong 3 ngày tới.",
        ),
        (
            "winback_inactive",
            "Chăm sóc khách lâu chưa quay lại",
            "inactive_customer",
            20,
            1,
            "Zalo OA / SMS",
            "Nhà Thuốc Nguyễn Bàng nhớ anh/chị {ten_kh}! Đã {so_ngay} ngày chưa thấy anh/chị ghé quầy. Hiện anh/chị đang có {diem} điểm tích lũy, ghé kiểm tra huyết áp & nhận tư vấn miễn phí nhé!",
            "Tự động kích hoạt khi khách đã mua hàng nhưng quá số ngày cấu hình chưa quay lại.",
        ),
    ]
    conn.executemany(
        """INSERT INTO crm_rules (
            rule_key, name, trigger_type, delay_days, is_active, channel, template, description
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        rules,
    )
    conn.commit()
