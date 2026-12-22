"""Minimal pure-stdlib Excel (.xlsx) & CSV reader/writer for opening stock imports."""

from __future__ import annotations

import csv
import io
import re
import xml.etree.ElementTree as ET
import zipfile
from datetime import date, datetime, timedelta
from html import escape as xml_escape
from typing import Any

_EXCEL_EPOCH = date(1899, 12, 30)


def _col_idx_to_letters(idx: int) -> str:
    """Convert 0-based column index to Excel letters (0 -> A, 25 -> Z, 26 -> AA)."""
    out = ""
    n = idx + 1
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out = chr(65 + rem) + out
    return out


def _col_ref_to_idx(ref: str) -> int:
    """Extract 0-based column index from cell coordinate like 'C12'."""
    letters = "".join(ch for ch in ref if ch.isalpha()).upper()
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - 64)
    return max(0, idx - 1)


def excel_serial_to_date(serial: float) -> date:
    """Convert Excel date serial number to Python date."""
    return _EXCEL_EPOCH + timedelta(days=int(round(serial)))


_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_SHEET_INVALID_RE = re.compile(r'[\\/?*\[\]:]')


def _clean_xml_text(text: Any) -> str:
    return _CONTROL_CHARS_RE.sub("", str(text or ""))


def _clean_sheet_name(name: str, idx: int) -> str:
    cleaned = _SHEET_INVALID_RE.sub("-", _clean_xml_text(name).strip())[:31].strip()
    return cleaned or f"Sheet{idx}"


def build_xlsx_workbook(sheets: list[tuple[str, list[list[Any]], list[int] | None]]) -> bytes:
    """Create a valid multi-sheet .xlsx binary workbook using Python stdlib only.

    Each sheet tuple is (sheet_name, rows, optional_col_widths). Style index 1 is applied
    to row 0 (header row: bold white text on teal background).
    """
    shared_strings: list[str] = []
    shared_idx: dict[str, int] = {}

    def _intern(text: str) -> int:
        clean = _clean_xml_text(text)
        if clean not in shared_idx:
            shared_idx[clean] = len(shared_strings)
            shared_strings.append(clean)
        return shared_idx[clean]

    sheet_xmls: list[bytes] = []
    for _, rows, col_widths in sheets:
        parts = [
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">',
            '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>',
        ]
        if col_widths:
            parts.append("<cols>")
            for ci, w in enumerate(col_widths, start=1):
                parts.append(f'<col min="{ci}" max="{ci}" width="{w}" customWidth="1"/>')
            parts.append("</cols>")
        parts.append("<sheetData>")
        for r_idx, row in enumerate(rows, start=1):
            style_attr = ' s="1"' if r_idx == 1 else ""
            ht_attr = ' ht="24" customHeight="1"' if r_idx == 1 else ""
            parts.append(f'<row r="{r_idx}"{ht_attr}>')
            for c_idx, val in enumerate(row):
                if val is None or val == "":
                    if r_idx == 1:
                        val = ""
                    else:
                        continue
                coord = f"{_col_idx_to_letters(c_idx)}{r_idx}"
                if isinstance(val, (int, float)) and not isinstance(val, bool) and r_idx > 1:
                    num_s = str(int(val)) if isinstance(val, int) or float(val).is_integer() else str(val)
                    parts.append(f'<c r="{coord}"><v>{num_s}</v></c>')
                else:
                    s_id = _intern(str(val))
                    parts.append(f'<c r="{coord}" t="s"{style_attr}><v>{s_id}</v></c>')
            parts.append("</row>")
        parts.append("</sheetData></worksheet>")
        sheet_xmls.append("".join(parts).encode("utf-8"))

    ss_parts = [
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
        f'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="{len(shared_strings)}" uniqueCount="{len(shared_strings)}">',
    ]
    for s in shared_strings:
        preserve = ' xml:space="preserve"' if (s.startswith(" ") or s.endswith(" ")) else ""
        ss_parts.append(f"<si><t{preserve}>{xml_escape(s)}</t></si>")
    ss_parts.append("</sst>")
    shared_strings_xml = "".join(ss_parts).encode("utf-8")

    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="2">'
        '<font><sz val="11"/><name val="Calibri"/></font>'
        '<font><b/><sz val="11"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>'
        '</fonts>'
        '<fills count="3">'
        '<fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill>'
        '<fill><patternFill patternType="solid"><fgColor rgb="FF0F766E"/><bgColor indexed="64"/></patternFill></fill>'
        '</fills>'
        '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
        '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        '<cellXfs count="2">'
        '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
        '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1">'
        '<alignment vertical="center" wrapText="1"/></xf>'
        '</cellXfs>'
        '</styleSheet>'
    ).encode("utf-8")

    wb_sheets = "".join(
        f'<sheet name="{xml_escape(_clean_sheet_name(name, idx))}" sheetId="{idx}" r:id="rId{idx}"/>'
        for idx, (name, _, _) in enumerate(sheets, start=1)
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets>{wb_sheets}</sheets></workbook>'
    ).encode("utf-8")

    wb_rels_items = "".join(
        f'<Relationship Id="rId{idx}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{idx}.xml"/>'
        for idx in range(1, len(sheets) + 1)
    )
    n_sheets = len(sheets)
    wb_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        f'{wb_rels_items}'
        f'<Relationship Id="rId{n_sheets + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
        f'<Relationship Id="rId{n_sheets + 2}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/>'
        '</Relationships>'
    ).encode("utf-8")

    root_rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        '</Relationships>'
    ).encode("utf-8")

    ct_overrides = "".join(
        f'<Override PartName="/xl/worksheets/sheet{idx}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        for idx in range(1, len(sheets) + 1)
    )
    content_types_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/>'
        f'{ct_overrides}'
        '</Types>'
    ).encode("utf-8")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types_xml)
        zf.writestr("_rels/.rels", root_rels_xml)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels_xml)
        zf.writestr("xl/styles.xml", styles_xml)
        zf.writestr("xl/sharedStrings.xml", shared_strings_xml)
        for idx, sxml in enumerate(sheet_xmls, start=1):
            zf.writestr(f"xl/worksheets/sheet{idx}.xml", sxml)
    return buf.getvalue()


def _strip_ns(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _read_xlsx_first_sheet(raw_bytes: bytes) -> list[list[Any]]:
    with zipfile.ZipFile(io.BytesIO(raw_bytes), "r") as zf:
        names = set(zf.namelist())
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in names:
            sst_root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
            for si in sst_root:
                if _strip_ns(si.tag) != "si":
                    continue
                txt_parts: list[str] = []
                for node in si.iter():
                    if _strip_ns(node.tag) == "t" and node.text is not None:
                        txt_parts.append(node.text)
                shared_strings.append("".join(txt_parts))

        target_sheet = "xl/worksheets/sheet1.xml"
        if "xl/workbook.xml" in names and "xl/_rels/workbook.xml.rels" in names:
            wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
            rel_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
            rel_map = {
                el.attrib.get("Id", ""): el.attrib.get("Target", "")
                for el in rel_root
                if _strip_ns(el.tag) == "Relationship"
            }
            for el in wb_root.iter():
                if _strip_ns(el.tag) == "sheet":
                    rid = next((v for k, v in el.attrib.items() if k.endswith("}id") or k == "id"), "")
                    tgt = rel_map.get(rid, "")
                    if tgt:
                        norm = tgt.lstrip("/")
                        if not norm.startswith("xl/"):
                            norm = f"xl/{norm}"
                        if norm in names:
                            target_sheet = norm
                    break

        if target_sheet not in names:
            candidates = sorted(n for n in names if n.startswith("xl/worksheets/") and n.endswith(".xml"))
            if not candidates:
                raise ValueError("File Excel không chứa trang tính (worksheet) hợp lệ.")
            target_sheet = candidates[0]

        ws_root = ET.fromstring(zf.read(target_sheet))
        rows_out: list[list[Any]] = []
        sheet_data = next((c for c in ws_root if _strip_ns(c.tag) == "sheetData"), None)
        if sheet_data is None:
            return []

        for row_el in sheet_data:
            if _strip_ns(row_el.tag) != "row":
                continue
            row_vals: dict[int, Any] = {}
            max_col = -1
            for c_el in row_el:
                if _strip_ns(c_el.tag) != "c":
                    continue
                ref = c_el.attrib.get("r", "")
                c_idx = _col_ref_to_idx(ref) if ref else (max_col + 1)
                max_col = max(max_col, c_idx)
                ctype = c_el.attrib.get("t", "n")
                val: Any = ""
                if ctype == "inlineStr":
                    val = "".join(n.text or "" for n in c_el.iter() if _strip_ns(n.tag) == "t")
                else:
                    v_el = next((ch for ch in c_el if _strip_ns(ch.tag) == "v"), None)
                    raw_v = v_el.text if v_el is not None and v_el.text is not None else ""
                    if ctype == "s":
                        if raw_v.isdigit() and int(raw_v) < len(shared_strings):
                            val = shared_strings[int(raw_v)]
                    elif ctype in ("str", "e"):
                        val = raw_v
                    elif ctype == "b":
                        val = raw_v == "1"
                    else:
                        if raw_v != "":
                            try:
                                num = float(raw_v)
                                val = int(num) if num.is_integer() else num
                            except ValueError:
                                val = raw_v
                row_vals[c_idx] = val
            if max_col >= 0:
                rows_out.append([row_vals.get(i, "") for i in range(max_col + 1)])
        return rows_out


def _read_csv_rows(raw_bytes: bytes) -> list[list[Any]]:
    text = ""
    for enc in ("utf-8-sig", "utf-8", "cp1258", "cp1252", "latin1"):
        try:
            text = raw_bytes.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if not text:
        raise ValueError("Không đọc được bảng mã file CSV (nên lưu UTF-8 hoặc .xlsx).")

    sample = "\n".join(text.splitlines()[:5])
    delimiter = ","
    if sample.count(";") > sample.count(","):
        delimiter = ";"
    elif sample.count("\t") > sample.count(","):
        delimiter = "\t"
    return [row for row in csv.reader(io.StringIO(text), delimiter=delimiter)]


def read_spreadsheet_rows(filename: str, raw_bytes: bytes) -> list[list[Any]]:
    """Read rows from .xlsx or .csv raw bytes using stdlib only."""
    low = (filename or "").strip().lower()
    if low.endswith(".xls") and not low.endswith(".xlsx"):
        raise ValueError("Định dạng Excel cũ (.xls) chưa được hỗ trợ trực tiếp. Chị mở file bằng Excel → Save As chọn 'Excel Workbook (*.xlsx)' rồi tải lên nhé!")
    if low.endswith(".xlsx") or raw_bytes[:2] == b"PK":
        try:
            return _read_xlsx_first_sheet(raw_bytes)
        except zipfile.BadZipFile as exc:
            raise ValueError("File .xlsx bị hỏng hoặc đặt mật khẩu bảo vệ. Chị kiểm tra lại file giúp em nhé.") from exc
    if low.endswith(".csv") or low.endswith(".txt"):
        return _read_csv_rows(raw_bytes)
    raise ValueError("Vui lòng chọn file Excel (.xlsx) hoặc CSV (.csv).")


def strip_vi_accents(text: str) -> str:
    repls = (
        ("àáạảãâầấậẩẫăằắặẳẵ", "a"),
        ("èéẹẻẽêềếệểễ", "e"),
        ("ìíịỉĩ", "i"),
        ("òóọỏõôồốộổỗơờớợởỡ", "o"),
        ("ùúụủũưừứựửữ", "u"),
        ("ỳýỵỷỹ", "y"),
        ("đ", "d"),
    )
    out = (text or "").lower()
    for chars, rep in repls:
        out = re.sub(f"[{chars}]", rep, out)
    return re.sub(r"\s+", " ", out).strip()


def parse_flexible_number(val: Any, default: float = 0.0) -> float:
    if val is None or val == "":
        return default
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        fval = float(val)
        return default if (fval != fval or fval in (float("inf"), float("-inf"))) else fval
    s = str(val).strip()
    if not s or s.upper() in ("NAN", "INF", "-INF", "NONE", "NULL", "#DIV/0!", "#N/A", "#VALUE!", "#REF!", "#NAME?"):
        return default
    s = re.sub(r"[^\d,.\-]", "", s)
    if not s:
        return default
    # Handle Vietnamese thousands dots like "235.000" or "1.500.000"
    if "." in s and "," not in s:
        parts = s.split(".")
        if len(parts) > 2 or (len(parts) == 2 and len(parts[1]) == 3 and len(parts[0].lstrip("-")) >= 1):
            s = s.replace(".", "")
    elif "," in s and "." not in s:
        parts = s.split(",")
        if len(parts) > 2 or (len(parts) == 2 and len(parts[1]) == 3 and len(parts[0].lstrip("-")) >= 1):
            s = s.replace(",", "")
        else:
            s = s.replace(",", ".")
    else:
        # Both comma and dot present -> strip commas
        if "," in s and "." in s:
            if s.rfind(",") > s.rfind("."):
                s = s.replace(".", "").replace(",", ".")
            else:
                s = s.replace(",", "")
    try:
        return float(s)
    except ValueError:
        return default


def parse_flexible_expiry(val: Any) -> str:
    """Parse YYYY-MM-DD, DD/MM/YYYY, MM/YYYY (last day of month), or Excel serial date."""
    if val is None or val == "":
        return ""
    if isinstance(val, (int, float)) and not isinstance(val, bool) and 30000 <= float(val) <= 80000:
        return excel_serial_to_date(float(val)).strftime("%Y-%m-%d")
    s = str(val).strip()
    if not s:
        return ""
    if re.fullmatch(r"\d{5}(?:\.0+)?", s):
        num = float(s)
        if 30000 <= num <= 80000:
            return excel_serial_to_date(num).strftime("%Y-%m-%d")
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s[:10], fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    # MM/YYYY or MM-YYYY -> last day of that month
    m = re.fullmatch(r"(\d{1,2})[/\-](\d{4})", s)
    if m:
        mo, yr = int(m.group(1)), int(m.group(2))
        if 1 <= mo <= 12 and 2000 <= yr <= 2100:
            import calendar
            last_day = calendar.monthrange(yr, mo)[1]
            return f"{yr:04d}-{mo:02d}-{last_day:02d}"
    return ""
