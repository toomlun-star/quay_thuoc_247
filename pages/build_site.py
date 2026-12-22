"""Build the GitHub Pages site (browser-only ThơmCare) into _site/.

    python pages/build_site.py [output_dir]

Copies the frontend (static/), the Python code the page runs with Pyodide (py/), and loads
pyodide_bridge.js before app.js. No database is copied: each browser creates its own.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PY_FILES = ["app.py", "db.py", "services.py", "dosage_guides.py", "excel_io.py", "browser_bridge.py"]
SAMPLES = ["samples/mau_hoa_don_vat_tt78.xml"]


def build(out: Path) -> None:
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(ROOT / "static", out)
    for name in PY_FILES + SAMPLES:
        target = out / "py" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / name, target)
    shutil.copy2(ROOT / "pages" / "pyodide_bridge.js", out / "pyodide_bridge.js")
    index = out / "index.html"
    html = index.read_text(encoding="utf-8")
    tag = '<script src="app.js"></script>'
    if html.count(tag) != 1:
        raise SystemExit("index.html must load app.js exactly once")
    index.write_text(html.replace(tag, '<script src="pyodide_bridge.js"></script>\n  ' + tag), encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")
    leaked = [p for p in out.rglob("*") if p.suffix in {".db", ".env"} or "backups" in p.parts]
    if leaked:
        raise SystemExit(f"refusing to publish data files: {leaked}")


if __name__ == "__main__":
    build(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "_site")
    print("built")
