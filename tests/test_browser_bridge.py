"""The GitHub Pages build answers /api requests with browser_bridge.handle() (in Pyodide).

These tests run the same function with normal Python on a temporary database, so the browser build
keeps working whenever app.py changes.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import browser_bridge  # noqa: E402
import db  # noqa: E402


class BrowserBridgeTest(unittest.TestCase):
    def setUp(self) -> None:
        os.environ["OWNER_INITIAL_PIN"] = "88112233"
        os.environ["STAFF_INITIAL_PIN"] = "99445566"
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.old_path = db.DB_PATH
        db.DB_PATH = os.path.join(self.tmp_dir.name, "bridge.db")
        browser_bridge.startup()

    def tearDown(self) -> None:
        db.DB_PATH = self.old_path
        self.tmp_dir.cleanup()

    def call(self, method: str, path: str, body: dict | None = None, token: str = "") -> tuple[int, dict, bytes]:
        headers = {"Content-Type": "application/json"}
        if token:
            headers["X-Auth-Token"] = token
        status, headers_json, data = browser_bridge.handle(method, path, json.dumps(headers), json.dumps(body) if body else "")
        return status, json.loads(headers_json), data

    def login(self) -> str:
        status, _, data = self.call("POST", "/api/auth/login", {"username": "thom", "pin": "88112233"})
        self.assertEqual(status, 200)
        return json.loads(data)["token"]

    def test_public_accounts_and_login(self) -> None:
        status, headers, data = self.call("GET", "/api/auth/accounts")
        self.assertEqual(status, 200)
        self.assertIn("application/json", headers["Content-Type"])
        self.assertTrue(any(a["username"] == "thom" for a in json.loads(data)))
        token = self.login()
        status, _, _ = self.call("GET", "/api/overview", token=token)
        self.assertEqual(status, 200)

    def test_requires_a_token_and_drops_cookies(self) -> None:
        status, _, _ = self.call("GET", "/api/overview")
        self.assertEqual(status, 401)
        _, headers, _ = self.call("POST", "/api/auth/login", {"username": "thom", "pin": "88112233"})
        self.assertNotIn("Set-Cookie", headers)

    def test_writes_and_downloads(self) -> None:
        token = self.login()
        status, _, _ = self.call("POST", "/api/customers", {"name": "Khách Bridge", "phone": "0900111222"}, token)
        self.assertEqual(status, 201)
        status, _, data = self.call("GET", "/api/customers", token=token)
        self.assertIn("0900111222", data.decode("utf-8"))
        status, headers, data = self.call("GET", "/api/imports/sample-vat-xml?download=1", token=token)
        self.assertEqual(status, 200)
        self.assertIn("attachment", headers.get("Content-Disposition", ""))
        self.assertTrue(data.startswith(b"<?xml") or b"<" in data[:10])

    def test_unknown_method_is_rejected(self) -> None:
        status, _, _ = self.call("DELETE", "/api/customers/1", token=self.login())
        self.assertEqual(status, 405)


class BrowserFirstStartTest(unittest.TestCase):
    """A browser has no OWNER_INITIAL_PIN / STAFF_INITIAL_PIN: the page passes the PINs the owner typed."""

    def setUp(self) -> None:
        self.saved_env = {k: os.environ.pop(k, None) for k in ("OWNER_INITIAL_PIN", "STAFF_INITIAL_PIN")}
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.old_path = db.DB_PATH
        db.DB_PATH = os.path.join(self.tmp_dir.name, "fresh.db")

    def tearDown(self) -> None:
        db.DB_PATH = self.old_path
        self.tmp_dir.cleanup()
        for k, v in self.saved_env.items():
            if v is not None:
                os.environ[k] = v

    def test_fresh_browser_needs_pins_and_starts_with_typed_pins(self) -> None:
        self.assertTrue(browser_bridge.needs_initial_pins())
        with self.assertRaises(ValueError):
            browser_bridge.startup()
        browser_bridge.startup("12345678", "87654321")
        self.assertFalse(browser_bridge.needs_initial_pins())
        self.assertNotIn("OWNER_INITIAL_PIN", os.environ)
        self.assertNotIn("STAFF_INITIAL_PIN", os.environ)
        for user, pin in (("thom", "12345678"), ("phuong", "87654321")):
            status, _, _ = browser_bridge.handle("POST", "/api/auth/login", json.dumps({"Content-Type": "application/json"}),
                                                 json.dumps({"username": user, "pin": pin}))
            self.assertEqual(status, 200, user)
        # A later start (data already saved in this browser) needs no PINs.
        browser_bridge.startup()

    def test_short_pin_is_refused(self) -> None:
        with self.assertRaises(ValueError):
            browser_bridge.startup("1234", "87654321")


if __name__ == "__main__":
    unittest.main()
