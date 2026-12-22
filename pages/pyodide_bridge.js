// GitHub Pages build only: runs the ThơmCare Python code in the browser with Pyodide.
// Every fetch to /api/... is answered by browser_bridge.handle() (the same request handler as the
// counter server). The SQLite database lives in this browser's IndexedDB (/data/pharmacy.db), so each
// browser / device has its own data. Loaded before app.js; app.js is unchanged apart from downloads.
(function () {
  "use strict";
  const PYODIDE_URL = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/";
  const PY_FILES = ["db.py", "excel_io.py", "services.py", "app.py", "browser_bridge.py", "samples/mau_hoa_don_vat_tt78.xml"];
  const CRM_EVERY_MS = 30 * 60 * 1000;
  const realFetch = window.fetch.bind(window);

  let pyodide = null;
  let bridge = null;
  let resolveReady;
  let rejectReady;
  const ready = new Promise((res, rej) => {
    resolveReady = res;
    rejectReady = rej;
  });
  // Python runs one request at a time; saves to IndexedDB are chained so they never overlap.
  let saveChain = Promise.resolve();

  // ---------------------------------------------------------------- loading screen
  const overlay = document.createElement("div");
  overlay.id = "pyodide-loading";
  overlay.setAttribute("role", "status");
  overlay.style.cssText =
    "position:fixed;inset:0;z-index:99999;display:flex;flex-direction:column;align-items:center;justify-content:center;" +
    "gap:12px;background:#f4f7f6;font:16px/1.5 system-ui,-apple-system,Segoe UI,sans-serif;color:#1f2d2a;text-align:center;padding:24px";
  overlay.innerHTML =
    '<div style="font-size:40px">💊</div>' +
    '<div style="font-weight:700;font-size:20px">ThơmCare đang khởi động…</div>' +
    '<div id="pyodide-loading-step" style="color:#5b6b67">Đang tải bộ chạy Python (lần đầu khoảng 10–20 giây)</div>';
  const showOverlay = () => document.body && !overlay.isConnected && document.body.appendChild(overlay);
  if (document.body) showOverlay();
  else document.addEventListener("DOMContentLoaded", showOverlay);
  const step = (text) => {
    const el = document.getElementById("pyodide-loading-step");
    if (el) el.textContent = text;
  };

  function loadScript(src) {
    return new Promise((res, rej) => {
      const s = document.createElement("script");
      s.src = src;
      s.onload = res;
      s.onerror = () => rej(new Error("Không tải được " + src));
      document.head.appendChild(s);
    });
  }

  // First start on this browser: there is no server environment to read the initial PINs from, and the
  // site is public, so the owner types them here. They are only used to create the two accounts.
  function askInitialPins() {
    return new Promise((resolve) => {
      step("Lần đầu dùng ThơmCare trên máy này: đặt mã PIN cho 2 tài khoản.");
      const box = document.createElement("form");
      box.style.cssText = "display:flex;flex-direction:column;gap:10px;width:min(360px,100%);text-align:left;margin-top:8px";
      const field = (id, label) =>
        '<label style="display:flex;flex-direction:column;gap:4px;font-weight:600">' + label +
        '<input id="' + id + '" type="password" inputmode="numeric" autocomplete="new-password" pattern="[0-9]{4,}" required ' +
        'style="font:inherit;padding:10px 12px;border:1px solid #b9c6c2;border-radius:8px" placeholder="Tối thiểu 4 chữ số"></label>';
      box.innerHTML =
        field("init-owner-pin", "PIN Chủ nhà thuốc (tài khoản thom)") +
        field("init-owner-pin2", "Nhập lại PIN Chủ nhà thuốc") +
        field("init-staff-pin", "PIN Dược sĩ bán hàng (tài khoản phuong)") +
        field("init-staff-pin2", "Nhập lại PIN Dược sĩ bán hàng") +
        '<div id="init-pin-error" role="alert" style="color:#b42318;min-height:1.5em"></div>' +
        '<button type="submit" style="font:inherit;font-weight:700;padding:12px;border:0;border-radius:8px;background:#0f766e;color:#fff">Bắt đầu dùng</button>';
      overlay.appendChild(box);
      const val = (id) => box.querySelector("#" + id).value.trim();
      box.addEventListener("submit", (ev) => {
        ev.preventDefault();
        const owner = val("init-owner-pin"), staff = val("init-staff-pin");
        const err = box.querySelector("#init-pin-error");
        if (!/^[0-9]{4,}$/.test(owner) || !/^[0-9]{4,}$/.test(staff)) return (err.textContent = "Mỗi PIN cần ít nhất 4 chữ số (0–9).");
        if (owner !== val("init-owner-pin2")) return (err.textContent = "Hai lần nhập PIN Chủ nhà thuốc không khớp.");
        if (staff !== val("init-staff-pin2")) return (err.textContent = "Hai lần nhập PIN Dược sĩ không khớp.");
        if (owner === staff) return (err.textContent = "Hai tài khoản nên dùng PIN khác nhau.");
        box.remove();
        resolve({ owner, staff });
      });
      box.querySelector("input").focus();
    });
  }

  function syncfs(populate) {
    return new Promise((res, rej) => pyodide.FS.syncfs(populate, (err) => (err ? rej(err) : res())));
  }
  function save() {
    saveChain = saveChain.then(() => syncfs(false)).catch((e) => console.error("Lưu dữ liệu thất bại", e));
    return saveChain;
  }

  async function boot() {
    await loadScript(PYODIDE_URL + "pyodide.js");
    pyodide = await window.loadPyodide({ indexURL: PYODIDE_URL });
    step("Đang tải SQLite…");
    await pyodide.loadPackage("sqlite3");
    step("Đang mở dữ liệu đã lưu trong trình duyệt…");
    pyodide.FS.mkdirTree("/data");
    pyodide.FS.mount(pyodide.FS.filesystems.IDBFS, {}, "/data");
    await syncfs(true);
    step("Đang nạp phần mềm…");
    pyodide.FS.mkdirTree("/app");
    for (const name of PY_FILES) {
      const res = await realFetch("py/" + name, { cache: "no-cache" });
      if (!res.ok) throw new Error("Không tải được py/" + name);
      const dir = ("/app/" + name).replace(/\/[^/]*$/, "");
      pyodide.FS.mkdirTree(dir);
      pyodide.FS.writeFile("/app/" + name, await res.text());
    }
    await pyodide.runPythonAsync(`
import os, sys
os.environ["DB_PATH"] = "/data/pharmacy.db"
sys.path.insert(0, "/app")
import browser_bridge
`);
    bridge = pyodide.pyimport("browser_bridge");
    if (bridge.needs_initial_pins()) {
      const pins = await askInitialPins();
      step("Đang tạo dữ liệu lần đầu…");
      bridge.startup(pins.owner, pins.staff);
    } else {
      bridge.startup();
    }
    await save();
    setInterval(() => {
      try {
        bridge.run_crm();
        save();
      } catch (e) {
        console.error(e);
      }
    }, CRM_EVERY_MS);
    // Write any pending change before the tab closes or goes to the background.
    document.addEventListener("visibilitychange", () => document.visibilityState === "hidden" && save());
  }

  boot().then(
    () => {
      overlay.remove();
      resolveReady();
    },
    (err) => {
      console.error(err);
      step("Không khởi động được: " + (err && err.message ? err.message : err) + ". Hãy kiểm tra mạng rồi tải lại trang.");
      rejectReady(err);
    },
  );

  // ---------------------------------------------------------------- API requests
  function headersToObject(h) {
    const out = {};
    if (!h) return out;
    if (h instanceof Headers) h.forEach((v, k) => (out[k] = v));
    else if (Array.isArray(h)) h.forEach(([k, v]) => (out[k] = v));
    else Object.assign(out, h);
    return out;
  }

  window.fetch = async function (input, init) {
    const req = input instanceof Request ? input : null;
    const url = new URL(req ? req.url : String(input), location.href);
    const at = url.pathname.indexOf("/api/");
    if (url.origin !== location.origin || at < 0) return realFetch(input, init);
    await ready;
    const opts = init || {};
    const method = (opts.method || (req && req.method) || "GET").toUpperCase();
    const headers = { ...headersToObject(req && req.headers), ...headersToObject(opts.headers) };
    let body = opts.body !== undefined ? opts.body : req && method !== "GET" ? await req.text() : "";
    if (body instanceof Blob) body = new Uint8Array(await body.arrayBuffer());
    else if (body instanceof ArrayBuffer) body = new Uint8Array(body);
    else if (body == null) body = "";
    const path = url.pathname.slice(at) + url.search;
    const result = bridge.handle(method, path, JSON.stringify(headers), body);
    const [status, headersJson, bytesProxy] = result.toJs();
    result.destroy();
    const bytes = bytesProxy instanceof Uint8Array ? bytesProxy : new Uint8Array(bytesProxy);
    if (method !== "GET") await save();
    return new Response(status === 204 ? null : bytes, { status, headers: JSON.parse(headersJson) });
  };
})();
