"""Run the ThơmCare API inside the browser (Pyodide) for the GitHub Pages build.

The page's JavaScript intercepts every request to /api/... and calls `handle()` here. It reuses
`app.PharmacyRequestHandler` unchanged: only the socket I/O is replaced by in-memory buffers, so the
routes, permissions and business rules are exactly the ones the counter server runs.

Not used by the normal server (`python app.py`).
"""

from __future__ import annotations

import io
import json
from email.message import Message
from http import HTTPStatus
from typing import Any

import app
import db
import services


class _Server:
    """Stands in for the HTTP server object; the handler only reads `db_path` from it."""

    db_path: str | None = None


class BridgeHandler(app.PharmacyRequestHandler):
    def __init__(self, method: str, path: str, headers: dict[str, str], body: bytes) -> None:
        # BaseHTTPRequestHandler.__init__ would read from a socket: set its fields by hand instead.
        self.command = method
        self.path = path
        self.request_version = "HTTP/1.1"
        self.requestline = f"{method} {path} HTTP/1.1"
        self.client_address = ("127.0.0.1", 0)
        self.close_connection = True
        self.server = _Server()  # type: ignore[assignment]
        msg = Message()
        for key, value in headers.items():
            msg[key] = value
        if body and "Content-Length" not in msg:
            msg["Content-Length"] = str(len(body))
        self.headers = msg  # type: ignore[assignment]
        self.rfile = io.BytesIO(body)
        self.wfile = io.BytesIO()
        self.status = int(HTTPStatus.OK)
        self.out_headers: list[tuple[str, str]] = []

    # Capture the response instead of writing HTTP to a socket.
    def send_response(self, code: int, message: str | None = None) -> None:  # noqa: ARG002
        self.status = int(code)

    def send_header(self, keyword: str, value: str) -> None:
        self.out_headers.append((keyword, value))

    def end_headers(self) -> None:
        pass

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:  # noqa: ARG002
        self.status = int(code)
        self.out_headers = [("Content-Type", "application/json; charset=utf-8")]
        self.wfile.write(json.dumps({"error": message or "Lỗi"}, ensure_ascii=False).encode("utf-8"))


def handle(method: str, path: str, headers_json: str, body: Any) -> tuple[int, str, bytes]:
    """Run one API request. Returns (status, headers as JSON, body bytes)."""
    headers = json.loads(headers_json or "{}")
    if hasattr(body, "to_py"):  # a JavaScript Uint8Array passed in by Pyodide
        body = body.to_py()
    raw = body.encode("utf-8") if isinstance(body, str) else bytes(body or b"")
    h = BridgeHandler(method.upper(), path, headers, raw)
    runner = {"GET": h.do_GET, "POST": h.do_POST, "PUT": h.do_PUT}.get(h.command)
    if runner is None:
        h._send_json({"error": "Phương thức không được hỗ trợ."}, HTTPStatus.METHOD_NOT_ALLOWED)
    else:
        runner()
    # Cookies cannot be set from a script-made response; the page sends the token in X-Auth-Token.
    out = {k: v for k, v in h.out_headers if k.lower() != "set-cookie"}
    return h.status, json.dumps(out, ensure_ascii=False), h.wfile.getvalue()


def startup() -> None:
    """Create the database on first use (with the sample data) and run the CRM scan, like create_server."""
    db.init_db(seed=True)
    run_crm()


def run_crm() -> None:
    """The counter server runs this every 30 minutes in a thread; the page calls it on a timer."""
    conn = db.get_connection()
    try:
        services.run_crm_automation(conn)
    finally:
        conn.close()
