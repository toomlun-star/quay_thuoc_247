/* Global application state */
const state = {
  medicines: [],
  medicineCategories: [],
  batches: [],
  suppliers: [],
  staff: [],
  customers: [],
  crmLogs: [],
  stocktakeRows: [],
  barcodeItems: [],
  reorderRows: [],
  activeReorderDetail: null,
  pendingReorderImportId: null,
  pendingReorderImportCode: "",
  lastReportData: null,
  overviewMonth: null,
  overviewChartMode: "daily",
  cart: [],
  posOrders: [],
  activePosOrderIdx: 0,
  nextPosOrderNum: 1,
  posConsultMode: true,
  activeTab: "overview",
  currentUser: null,
  allStaffAdmin: [],
  openingStockPreview: null,
  storeSettings: {
    pharmacy_name: "Nhà Thuốc Nguyễn Bàng",
    hotline: "0386 637 069",
    zalo_digits: "0386637069",
    address: "",
    receipt_footer: "Cảm ơn quý khách đã tin tưởng Nhà Thuốc Nguyễn Bàng! Dùng thuốc đúng liều, đúng giờ.",
  },
};

const TAB_META = {
  overview: ["Tổng quan hoạt động", "Theo dõi doanh thu, tồn kho GPP và lịch chăm sóc khách hàng hôm nay"],
  pos: ["Bán hàng tại quầy (POS)", "Trừ kho tự động theo hạn dùng gần nhất (FEFO), tích điểm & in đơn tư vấn"],
  inventory: ["Nhập hàng & Quản lý Kho GPP", "Nhập kho theo lô - hạn sử dụng, theo dõi tồn tối thiểu & cảnh báo cận hạn"],
  reports: ["Hệ thống Báo cáo Quản trị", "Báo cáo doanh thu, giá vốn, lợi nhuận gộp, tồn kho & xuất file Excel CSV"],
  analytics: ["Phân tích Kinh doanh Thông minh", "Phân tích ABC, biên lợi nhuận, giờ cao điểm & gợi ý nhập hàng tự động"],
  crm: ["Chăm sóc Khách hàng Tự động", "Tự động nhắc tái mua thuốc, hỏi thăm sau đơn Rx, chúc mừng sinh nhật & giữ chân khách"],
  finance: ["Công nợ & Sổ quỹ Thu - Chi", "Quản lý phiếu thu chi tiền mặt/chuyển khoản, công nợ khách hàng & công nợ nhà cung cấp"],
  settings: ["Thiết lập & Phân quyền truy cập", "Quản lý tài khoản nhân viên, đổi mã PIN và cấu hình ma trận quyền hạn chi tiết"],
};

const ROLE_PERMISSION_PRESETS = {
  owner: {
    view_cost_profit: true,
    cancel_order: true,
    balance_stocktake: true,
    view_reports: true,
    view_analytics: true,
    view_finance: true,
    manage_import: true,
    manage_settings: true,
    max_discount_pct: 100,
  },
  manager: {
    view_cost_profit: true,
    cancel_order: true,
    balance_stocktake: true,
    view_reports: true,
    view_analytics: true,
    view_finance: true,
    manage_import: true,
    manage_settings: false,
    max_discount_pct: 20,
  },
  staff: {
    view_cost_profit: false,
    cancel_order: false,
    balance_stocktake: false,
    view_reports: false,
    view_analytics: false,
    view_finance: false,
    manage_import: false,
    manage_settings: false,
    max_discount_pct: 5,
  },
};

const PERM_KEYS = [
  "view_cost_profit",
  "cancel_order",
  "balance_stocktake",
  "view_reports",
  "view_analytics",
  "view_finance",
  "manage_import",
  "manage_settings",
];

const AUTH_TOKEN_KEY = "ntnb_auth_token";
function getAuthToken() {
  return localStorage.getItem(AUTH_TOKEN_KEY) || "";
}
function setAuthToken(tok) {
  if (tok) localStorage.setItem(AUTH_TOKEN_KEY, tok);
  else localStorage.removeItem(AUTH_TOKEN_KEY);
}
function hasPerm(key) {
  if (!state.currentUser) return false;
  return !!state.currentUser.permissions?.[key];
}
function maxDiscountPct() {
  if (!state.currentUser) return 0;
  const v = Number(state.currentUser.permissions?.max_discount_pct);
  return Number.isFinite(v) ? v : 100;
}
function fmtCost(v) {
  if (!hasPerm("view_cost_profit") || v === null || v === undefined) {
    return `<span class="muted">🔒 Ẩn</span>`;
  }
  return fmtMoney(v);
}

/* Helpers */
function esc(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function fmtDots(n, allowDecimals = false) {
  const num = Number(n) || 0;
  const rounded = allowDecimals ? Math.round(num * 100) / 100 : Math.round(num);
  const [intPart, decPart] = String(rounded).split(".");
  const grouped = intPart.replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  return decPart && Number(decPart) > 0 ? `${grouped},${decPart}` : grouped;
}

function fmtMoney(n) {
  return `${fmtDots(n)} ₫`;
}

function fmtNum(n) {
  return fmtDots(n, true);
}

function parseMoney(val) {
  if (typeof val === "number") return Number.isFinite(val) ? val : 0;
  const s = String(val ?? "").trim();
  if (!s) return 0;
  const normalized = s.replace(/\./g, "").replace(",", ".").replace(/[^\d.-]/g, "");
  return Number(normalized) || 0;
}

function formatMoneyInput(el) {
  const raw = el.value;
  const pos = el.selectionStart ?? raw.length;
  const digitsBefore = raw.slice(0, pos).replace(/[^\d,]/g, "").length;
  const cleaned = raw.replace(/[^\d,]/g, "");
  if (!cleaned) {
    el.value = "";
    return;
  }
  const [intRaw, decRaw] = cleaned.split(",");
  const intFormatted = (intRaw.replace(/^0+(?=\d)/, "") || "0").replace(/\B(?=(\d{3})+(?!\d))/g, ".");
  const nextVal = decRaw !== undefined ? `${intFormatted},${decRaw.slice(0, 2)}` : intFormatted;
  el.value = nextVal;

  let seen = 0;
  let newPos = nextVal.length;
  for (let i = 0; i < nextVal.length; i++) {
    if (/[\d,]/.test(nextVal[i])) seen++;
    if (seen >= digitsBefore) {
      newPos = i + 1;
      break;
    }
  }
  if (digitsBefore === 0) newPos = 0;
  try {
    el.setSelectionRange(newPos, newPos);
  } catch (_) {}
}

function toast(msg, type = "success") {
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = msg;
  document.getElementById("toast-container").appendChild(el);
  setTimeout(() => el.remove(), 3600);
}

async function api(url, options = {}) {
  const token = getAuthToken();
  const headers = { "Content-Type": "application/json", ...(options.headers || {}) };
  if (token) headers["X-Auth-Token"] = token;
  const res = await fetch(url, {
    ...options,
    headers,
  });
  const data = await res.json();
  if (res.status === 401 && !url.startsWith("/api/auth/")) {
    setAuthToken("");
    state.currentUser = null;
    openAuthGate(false);
    throw new Error(data.error || "Vui lòng đăng nhập lại.");
  }
  if (!res.ok) {
    throw new Error(data.error || "Có lỗi xảy ra khi xử lý yêu cầu.");
  }
  return data;
}

/**
 * Download a file from the API (CSV, Excel, XML). Uses fetch instead of navigating to the URL, so it
 * works both on the counter server and in the browser-only build (GitHub Pages).
 */
async function downloadFile(url) {
  try {
    const token = getAuthToken();
    const res = await fetch(url, { headers: token ? { "X-Auth-Token": token } : {} });
    if (!res.ok) {
      let msg = "Không tải được file.";
      try {
        msg = (await res.json()).error || msg;
      } catch (e) {
        /* not JSON */
      }
      throw new Error(msg);
    }
    const disposition = res.headers.get("Content-Disposition") || "";
    const match = disposition.match(/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i);
    const name = match ? decodeURIComponent(match[1]) : url.split("?")[0].split("/").pop() || "tai-ve";
    const blobUrl = URL.createObjectURL(await res.blob());
    const a = document.createElement("a");
    a.href = blobUrl;
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(blobUrl), 10000);
  } catch (err) {
    toast(err.message, "error");
  }
}

const PRINT_MODAL_IDS = ["modal-invoice", "modal-import-detail", "modal-barcode"];

function openModal(id) {
  if (PRINT_MODAL_IDS.includes(id)) {
    PRINT_MODAL_IDS.forEach((otherId) => {
      if (otherId !== id) {
        const other = document.getElementById(otherId);
        if (other) other.hidden = true;
      }
    });
  }
  document.getElementById(id).hidden = false;
}

function closeModal(id) {
  document.getElementById(id).hidden = true;
}

/* Navigation & Clock */
function switchTab(tab) {
  const tabPermMap = {
    reports: "view_reports",
    analytics: "view_analytics",
    finance: "view_finance",
    settings: "manage_settings",
  };
  if (tabPermMap[tab] && !hasPerm(tabPermMap[tab])) {
    toast("Tài khoản của bạn không có quyền truy cập mục này.", "error");
    tab = "overview";
  }
  state.activeTab = tab;
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tab);
  });
  document.querySelectorAll(".tab-panel").forEach((p) => {
    p.classList.toggle("active", p.id === `tab-${tab}`);
  });
  const [title, sub] = TAB_META[tab] || ["", ""];
  document.getElementById("page-title").textContent = title;
  document.getElementById("page-subtitle").textContent = sub;
  document.getElementById("sidebar").classList.remove("open");

  if (tab === "overview") loadOverview();
  else if (tab === "pos") loadPosData();
  else if (tab === "inventory") loadInventoryData();
  else if (tab === "reports") loadReports();
  else if (tab === "analytics") loadAnalytics();
  else if (tab === "crm") loadCrmData();
  else if (tab === "finance") loadFinanceData();
  else if (tab === "settings") loadSettingsPermissions();
}

function updateClock() {
  const now = new Date();
  const formatted = now.toLocaleString("vi-VN", {
    hour: "2-digit",
    minute: "2-digit",
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  });
  document.getElementById("live-clock").textContent = formatted;
  const posTime = document.getElementById("pos-live-time");
  if (posTime) {
    const dStr = now.toLocaleDateString("vi-VN", { day: "2-digit", month: "2-digit", year: "numeric" });
    const tStr = now.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit" });
    posTime.textContent = `✏️ ${dStr} - ${tStr}`;
  }
}

/* ============================================================================
 * TAB 0: OVERVIEW
 * ============================================================================ */
async function loadOverview() {
  try {
    const data = await api("/api/overview");
    document.getElementById("ov-revenue").textContent = fmtMoney(data.today.revenue);
    document.getElementById("ov-orders").textContent = `${data.today.orders} hóa đơn hoàn thành`;
    const ovProfitEl = document.getElementById("ov-profit");
    if (hasPerm("view_cost_profit") && data.today.profit !== null && data.today.profit !== undefined) {
      ovProfitEl.innerHTML = fmtMoney(data.today.profit);
      ovProfitEl.nextElementSibling.textContent = "Tính chính xác theo giá vốn lô FEFO";
    } else {
      ovProfitEl.innerHTML = `<span class="muted" style="font-size:18px;">🔒 Ẩn theo quyền</span>`;
      ovProfitEl.nextElementSibling.textContent = "Chỉ Chủ / Quản lý xem được lợi nhuận";
    }

    const totalAlerts = data.alerts.expiring_count + data.alerts.low_stock_count;
    document.getElementById("ov-alerts").textContent = totalAlerts;
    document.getElementById("ov-alerts-sub").textContent =
      `${data.alerts.expiring_count} lô sắp hết hạn · ${data.alerts.low_stock_count} dưới định mức`;
    document.getElementById("ov-crm").textContent = data.alerts.pending_crm_count;

    const invBadge = document.getElementById("badge-inv-alert");
    invBadge.textContent = totalAlerts;
    invBadge.hidden = totalAlerts === 0;

    const crmBadge = document.getElementById("badge-crm-pending");
    crmBadge.textContent = data.alerts.pending_crm_count;
    crmBadge.hidden = data.alerts.pending_crm_count === 0;

    const debtBadge = document.getElementById("badge-debt-alert");
    if (debtBadge) {
      const debtCnt = Number(data.alerts.open_debt_count || 0);
      debtBadge.textContent = debtCnt;
      debtBadge.hidden = debtCnt === 0;
    }

    state.overviewMonth = data.month_growth;
    state.overviewYear = data.year_growth;
    renderOverviewMonthChart();

    const expBody = document.getElementById("ov-expiring-body");
    expBody.innerHTML = data.alerts.expiring_items.length
      ? data.alerts.expiring_items
          .map(
            (b) => `<tr>
              <td><strong>${esc(b.medicine_name)}</strong></td>
              <td><code>${esc(b.batch_no)}</code></td>
              <td>${esc(b.expiry_date)}</td>
              <td class="num">${b.quantity_remaining} ${esc(b.unit)}</td>
              <td>${renderExpiryBadge(b.days_left)}</td>
            </tr>`
          )
          .join("")
      : `<tr><td colspan="5" class="empty-state">Không có lô thuốc nào sắp hết hạn.</td></tr>`;

    const lowBody = document.getElementById("ov-lowstock-body");
    lowBody.innerHTML = data.alerts.low_stock_items.length
      ? data.alerts.low_stock_items
          .map(
            (m) => `<tr>
              <td><code>${esc(m.sku)}</code></td>
              <td><strong>${esc(m.name)}</strong></td>
              <td class="num">${m.valid_stock}</td>
              <td class="num">${m.min_stock}</td>
              <td><span class="badge ${m.stock_status === "out" ? "badge-danger" : "badge-warn"}">${
              m.stock_status === "out" ? "Hết hàng" : "Sắp hết"
            }</span></td>
            </tr>`
          )
          .join("")
      : `<tr><td colspan="5" class="empty-state">Tồn kho toàn bộ mặt hàng đều an toàn.</td></tr>`;

    const recBody = document.getElementById("ov-recent-orders");
    recBody.innerHTML = data.recent_orders
      .map(
        (o) => `<tr>
          <td><button type="button" class="link-code-btn" onclick="viewSaleInvoice(${o.id})" title="Xem chi tiết đơn ${esc(o.code)}">${esc(o.code)}</button></td>
          <td>${esc(o.sale_date)}</td>
          <td>${esc(o.customer_name || "Khách lẻ")}</td>
          <td>${esc(o.payment_method)}</td>
          <td class="num">${o.total_qty}</td>
          <td class="num"><strong>${fmtMoney(o.total_amount)}</strong></td>
          <td><button class="btn btn-secondary btn-xs" onclick="viewSaleInvoice(${o.id})">Xem / In</button></td>
        </tr>`
      )
      .join("");
  } catch (err) {
    toast(err.message, "error");
  }
}

function setOverviewChartMode(mode) {
  state.overviewChartMode = mode === "monthly" ? "monthly" : "daily";
  document.getElementById("ov-mode-daily").className =
    state.overviewChartMode === "daily" ? "btn btn-primary btn-xs" : "btn btn-secondary btn-xs";
  document.getElementById("ov-mode-monthly").className =
    state.overviewChartMode === "monthly" ? "btn btn-primary btn-xs" : "btn btn-secondary btn-xs";
  renderOverviewMonthChart();
}

function _fmtAxisMoney(v) {
  if (v >= 1000000) return `${(v / 1000000).toFixed(1).replace(".0", "")}tr`;
  if (v >= 1000) return `${Math.round(v / 1000)}k`;
  return String(Math.round(v));
}

function renderOverviewMonthChart() {
  const isMonthly = state.overviewChartMode === "monthly";
  const mg = state.overviewMonth;
  const yg = state.overviewYear;
  const el = document.getElementById("ov-month-chart");

  const canProfit = hasPerm("view_cost_profit");
  if (isMonthly) {
    if (!yg || !yg.monthly || !yg.monthly.length) {
      el.innerHTML = `<div class="empty-state">Chưa có dữ liệu doanh thu năm nay.</div>`;
      return;
    }
    document.getElementById("ov-chart-title").textContent = `📊 Doanh thu từng tháng năm ${yg.year_label}`;
    document.getElementById("ov-month-summary").innerHTML =
      `Tổng doanh thu năm ${esc(yg.year_label)}: <strong>${fmtMoney(yg.revenue)}</strong> (${yg.orders} đơn)${canProfit && yg.profit !== null ? ` · Lợi nhuận gộp: <strong>${fmtMoney(yg.profit)}</strong>` : ""}`;
  } else {
    if (!mg || !mg.daily || !mg.daily.length) {
      el.innerHTML = `<div class="empty-state">Chưa có dữ liệu doanh thu tháng này.</div>`;
      return;
    }
    document.getElementById("ov-chart-title").textContent = `📈 Doanh thu từng ngày trong tháng ${mg.month_label}`;
    const growthText =
      mg.growth_pct === null || mg.growth_pct === undefined
        ? ""
        : ` · So với tháng trước: ${mg.growth_pct >= 0 ? "+" : ""}${mg.growth_pct}%`;
    document.getElementById("ov-month-summary").innerHTML =
      `Tổng doanh thu tháng: <strong>${fmtMoney(mg.revenue)}</strong> (${mg.orders} đơn)${canProfit && mg.profit !== null ? ` · Lợi nhuận gộp: <strong>${fmtMoney(mg.profit)}</strong>` : ""}${growthText}`;
  }

  const bars = isMonthly
    ? yg.monthly.map((m) => ({
        xLabel: m.label,
        showLabel: true,
        isCurrent: m.month_num === yg.current_month_num,
        orders: m.orders,
        revenue: m.revenue,
        profit: m.profit,
        tooltip: `Tháng ${m.month_num}/${yg.year_label}: ${m.orders} đơn · Doanh thu ${fmtMoney(m.revenue)} · Lợi nhuận gộp ${fmtMoney(m.profit)}`,
      }))
    : mg.daily.map((d, i) => ({
        xLabel: String(d.day_num),
        showLabel: mg.daily.length <= 16 || d.day_num === 1 || d.day_num === mg.daily.length || d.day_num % 2 === 1,
        isCurrent: i === mg.daily.length - 1,
        orders: d.orders,
        revenue: d.revenue,
        profit: d.profit,
        tooltip: `Ngày ${d.day}: ${d.orders} đơn · Doanh thu ${fmtMoney(d.revenue)} · Lợi nhuận gộp ${fmtMoney(d.profit)}`,
      }));

  const w = 920, h = 235, padL = 56, padR = 18, padT = 24, padB = 30;
  const plotW = w - padL - padR;
  const plotH = h - padT - padB;
  const maxVal = Math.max(...bars.map((b) => b.revenue), 100000);
  const toY = (v) => padT + plotH * (1 - v / maxVal);
  const slotW = plotW / bars.length;
  const barW = Math.max(8, Math.min(isMonthly ? 42 : 26, slotW * 0.62));
  const maxBarRev = Math.max(...bars.map((b) => b.revenue), 0);

  const profLine = canProfit
    ? bars.map((b, i) => `${(padL + i * slotW + slotW / 2).toFixed(1)},${toY(b.profit || 0).toFixed(1)}`).join(" ")
    : "";

  const bodySvg = `
    ${bars
      .map((b, i) => {
        const cx = padL + i * slotW + slotW / 2;
        const bx = cx - barW / 2;
        const by = toY(b.revenue);
        const bh = Math.max(b.revenue > 0 ? 3 : 2, h - padB - by);
        const isPeak = b.revenue > 0 && b.revenue === maxBarRev;
        const fill = b.revenue === 0 ? "#e2e8f0" : b.isCurrent ? "#059669" : isPeak ? "#0d9488" : "#14b8a6";
        return `
          <rect x="${bx.toFixed(1)}" y="${by.toFixed(1)}" width="${barW.toFixed(1)}" height="${bh.toFixed(1)}" rx="3" fill="${fill}">
            <title>${esc(b.tooltip)}</title>
          </rect>
          ${
            b.revenue > 0 && (isMonthly || b.revenue === maxBarRev || b.isCurrent || bars.length <= 16)
              ? `<text x="${cx.toFixed(1)}" y="${Math.max(12, by - 5).toFixed(1)}" font-size="10" font-weight="600" fill="#0f766e" text-anchor="middle">${_fmtAxisMoney(b.revenue)}</text>`
              : ""
          }
          ${
            b.showLabel
              ? `<text x="${cx.toFixed(1)}" y="${h - 8}" font-size="10.5" fill="#64748b" text-anchor="middle">${esc(b.xLabel)}</text>`
              : ""
          }
        `;
      })
      .join("")}
    ${canProfit ? `<polyline points="${profLine}" fill="none" stroke="#0f172a" stroke-width="1.8" stroke-dasharray="4,3" opacity="0.65" />` : ""}
  `;

  const legend = isMonthly
    ? `<span>🟦 Cột: Doanh thu từng tháng (xanh đậm: tháng hiện tại)</span>${canProfit ? ` · <span>⚫ Đường nét đứt: Lợi nhuận gộp tháng</span>` : ""}`
    : `<span>🟦 Cột: Doanh thu từng ngày (xanh đậm: hôm nay)</span>${canProfit ? ` · <span>⚫ Đường nét đứt: Lợi nhuận gộp ngày</span>` : ""}`;

  el.innerHTML = `
    <svg viewBox="0 0 ${w} ${h}" style="width:100%;height:auto;">
      <line x1="${padL}" y1="${padT}" x2="${w - padR}" y2="${padT}" stroke="#e2e8f0" stroke-dasharray="3,3"/>
      <line x1="${padL}" y1="${padT + plotH / 2}" x2="${w - padR}" y2="${padT + plotH / 2}" stroke="#e2e8f0" stroke-dasharray="3,3"/>
      <line x1="${padL}" y1="${h - padB}" x2="${w - padR}" y2="${h - padB}" stroke="#cbd5e1"/>
      <text x="${padL - 8}" y="${padT + 4}" font-size="10.5" fill="#64748b" text-anchor="end">${_fmtAxisMoney(maxVal)}</text>
      <text x="${padL - 8}" y="${padT + plotH / 2 + 4}" font-size="10.5" fill="#64748b" text-anchor="end">${_fmtAxisMoney(maxVal / 2)}</text>
      <text x="${padL - 8}" y="${h - padB}" font-size="10.5" fill="#64748b" text-anchor="end">0</text>
      ${bodySvg}
    </svg>
    <div class="row-gap muted" style="justify-content:center;font-size:12px;margin-top:4px;">
      ${legend}
    </div>
  `;
}

function renderExpiryBadge(daysLeft) {
  if (daysLeft < 0) return `<span class="badge badge-danger">Đã hết hạn (${Math.abs(daysLeft)}d)</span>`;
  if (daysLeft <= 30) return `<span class="badge badge-danger">Còn ${daysLeft} ngày</span>`;
  if (daysLeft <= 90) return `<span class="badge badge-warn">Còn ${daysLeft} ngày</span>`;
  return `<span class="badge badge-ok">Còn ${daysLeft} ngày</span>`;
}

/* ============================================================================
 * TAB 1: POS / BÁN HÀNG
 * ============================================================================ */
function setPosSubTab(sub) {
  document.querySelectorAll("[data-pos-sub]").forEach((b) => b.classList.toggle("active", b.dataset.posSub === sub));
  document.getElementById("pos-sub-counter").hidden = sub !== "counter";
  document.getElementById("pos-sub-history").hidden = sub !== "history";
  const tabsWrap = document.getElementById("pos-order-tabs-wrap");
  if (tabsWrap) tabsWrap.hidden = sub !== "counter";
  if (sub === "history") loadSaleHistory();
  if (sub === "counter") renderPosOrderTabs();
}

function _createEmptyPosOrder() {
  const num = state.nextPosOrderNum++;
  const staffEl = document.getElementById("pos-staff");
  return {
    id: num,
    label: `Đơn ${num}`,
    cart: [],
    customerId: "",
    customerText: "",
    discType: "amount",
    discountVal: "0",
    pointsUsed: 0,
    paymentMethod: "Tiền mặt",
    bankKey: "mb_hkd",
    cashGiven: "0",
    allowDebt: false,
    staffName: staffEl?.value || "Trần Thơm",
    rxCode: "",
    note: "",
    showNoteBox: false,
    consultMode: true,
  };
}

function _ensurePosOrdersInit() {
  if (!state.posOrders.length) {
    const first = _createEmptyPosOrder();
    first.cart = state.cart;
    state.posOrders.push(first);
    state.activePosOrderIdx = 0;
  }
}

function _saveActivePosOrderToSlot() {
  _ensurePosOrdersInit();
  const slot = state.posOrders[state.activePosOrderIdx];
  if (!slot) return;
  slot.cart = state.cart;
  slot.customerId = document.getElementById("pos-customer-select")?.value || "";
  slot.customerText = document.getElementById("pos-cust-search")?.value || "";
  slot.discType = document.getElementById("pos-disc-type")?.value || "amount";
  slot.discountVal = document.getElementById("pos-discount")?.value || "0";
  slot.pointsUsed = Number(document.getElementById("pos-points-use")?.value) || 0;
  slot.paymentMethod = document.getElementById("pos-payment")?.value || "Tiền mặt";
  slot.bankKey = document.getElementById("pos-bank-key")?.value || "mb_hkd";
  slot.cashGiven = document.getElementById("pos-cash-given")?.value || "0";
  slot.allowDebt = !!document.getElementById("pos-allow-debt")?.checked;
  slot.staffName = document.getElementById("pos-staff")?.value || "Trần Thơm";
  slot.rxCode = document.getElementById("pos-rx-code")?.value || "";
  slot.note = document.getElementById("pos-note")?.value || "";
  slot.showNoteBox = !!document.getElementById("pos-toggle-note")?.checked;
  slot.consultMode = !!state.posConsultMode;
}

function _loadPosOrderSlotToDom(slot) {
  state.cart = slot.cart;
  document.getElementById("pos-customer-select").value = slot.customerId || "";
  document.getElementById("pos-cust-search").value = slot.customerText || "";
  document.getElementById("pos-disc-type").value = slot.discType || "amount";
  document.getElementById("pos-discount").value = slot.discountVal || "0";
  document.getElementById("pos-points-use").value = String(slot.pointsUsed || 0);
  document.getElementById("pos-cash-given").value = slot.cashGiven || "0";
  const debtChk = document.getElementById("pos-allow-debt");
  if (debtChk) debtChk.checked = !!slot.allowDebt;
  const staffEl = document.getElementById("pos-staff");
  if (staffEl && slot.staffName) staffEl.value = slot.staffName;
  document.getElementById("pos-rx-code").value = slot.rxCode || "";
  document.getElementById("pos-note").value = slot.note || "";
  const noteToggle = document.getElementById("pos-toggle-note");
  const noteBox = document.getElementById("pos-extra-note-box");
  if (noteToggle && noteBox) {
    noteToggle.checked = !!slot.showNoteBox;
    noteBox.hidden = !slot.showNoteBox;
  }
  state.posConsultMode = !!slot.consultMode;
  document.getElementById("pos-consult-btn")?.classList.toggle("active", !!slot.consultMode);
  const bankKeyEl = document.getElementById("pos-bank-key");
  if (bankKeyEl) bankKeyEl.value = slot.bankKey || "mb_hkd";
  selectPosPayment(slot.paymentMethod || "Tiền mặt");
  onPosCustomerChange();
  renderCart();
  renderPosOrderTabs();
}

function renderPosOrderTabs() {
  _ensurePosOrdersInit();
  const container = document.getElementById("pos-order-tabs");
  if (!container) return;
  container.innerHTML = state.posOrders
    .map((o, idx) => {
      const isActive = idx === state.activePosOrderIdx;
      const qtySum = (isActive ? state.cart : o.cart).reduce((s, it) => s + (Number(it.quantity) || 0), 0);
      const custId = isActive ? document.getElementById("pos-customer-select")?.value : o.customerId;
      const cust = custId ? state.customers.find((c) => String(c.id) === String(custId)) : null;
      const shortCust = cust ? ` · ${cust.name.split(" ").slice(-1)[0]}` : "";
      const canClose = state.posOrders.length > 1;
      return `
        <div class="pos-order-tab ${isActive ? "active" : ""}" onclick="switchPosOrderTab(${idx})">
          <span>${esc(o.label + shortCust)}</span>
          ${qtySum > 0 ? `<span class="pos-order-tab-cnt">${qtySum}</span>` : ""}
          ${canClose ? `<button type="button" class="pos-order-tab-close" onclick="closePosOrderTab(${idx}, event)" title="Đóng ${esc(o.label)}">✕</button>` : ""}
        </div>
      `;
    })
    .join("");
}

function switchPosOrderTab(idx) {
  if (idx < 0 || idx >= state.posOrders.length) return;
  if (idx === state.activePosOrderIdx) return;
  _saveActivePosOrderToSlot();
  state.activePosOrderIdx = idx;
  _loadPosOrderSlotToDom(state.posOrders[idx]);
  renderPosOrderTabs();
}

function addPosOrderTab() {
  _saveActivePosOrderToSlot();
  const slot = _createEmptyPosOrder();
  state.posOrders.push(slot);
  state.activePosOrderIdx = state.posOrders.length - 1;
  _loadPosOrderSlotToDom(slot);
  renderPosOrderTabs();
  document.getElementById("pos-search")?.focus();
}

function closePosOrderTab(idx, event, force = false) {
  if (event) event.stopPropagation();
  if (state.posOrders.length <= 1) {
    clearCart();
    pickPosCustomer("");
    renderPosOrderTabs();
    return;
  }
  const isCurrent = idx === state.activePosOrderIdx;
  const targetCart = isCurrent ? state.cart : state.posOrders[idx].cart;
  if (!force && targetCart.length > 0) {
    if (!confirm(`Đóng ${state.posOrders[idx].label} (đang có ${targetCart.length} mặt hàng)?`)) return;
  }
  if (isCurrent) {
    state.posOrders.splice(idx, 1);
    const nextIdx = Math.min(idx, state.posOrders.length - 1);
    state.activePosOrderIdx = nextIdx;
    _loadPosOrderSlotToDom(state.posOrders[nextIdx]);
  } else {
    state.posOrders.splice(idx, 1);
    if (idx < state.activePosOrderIdx) {
      state.activePosOrderIdx -= 1;
    }
  }
  renderPosOrderTabs();
}

async function loadStaffOptions() {
  try {
    const list = await api("/api/staff");
    state.staff = list;
    const opts = list.map((s) => `<option value="${esc(s.name)}">${esc(s.name)} (${esc(s.role)})</option>`).join("");
    for (const [id, fallback] of [
      ["pos-staff", "Trần Thơm"],
      ["imp-staff", "Trần Thơm"],
      ["st-staff", "Trần Thơm"],
    ]) {
      const el = document.getElementById(id);
      if (!el) continue;
      const prev = el.value;
      el.innerHTML = opts;
      if (prev && list.some((s) => s.name === prev)) el.value = prev;
      else if (list.some((s) => s.name === fallback)) el.value = fallback;
    }
  } catch (_) {}
}

async function loadPosData() {
  try {
    const [meds, custs] = await Promise.all([api("/api/medicines"), api("/api/customers"), loadStaffOptions()]);
    state.medicines = meds;
    state.customers = custs;

    const cats = [...new Set(meds.map((m) => m.category))];
    const catSel = document.getElementById("pos-cat-filter");
    const prevCat = catSel.value;
    catSel.innerHTML = `<option value="">Tất cả nhóm (${meds.length})</option>` + cats.map((c) => `<option value="${esc(c)}">${esc(c)}</option>`).join("");
    catSel.value = prevCat;

    onPosCustomerChange();
    renderPosCatalog();
    renderCart();
  } catch (err) {
    toast(err.message, "error");
  }
}

function renderProductTypeBadge(m, short = false) {
  const pt = (m.product_type || "").toLowerCase();
  if (pt === "rx" || m.is_rx) {
    return `<span class="badge badge-rx">${short ? "Rx" : "Kê đơn Rx"}</span>`;
  }
  if (pt === "tpcn") {
    return `<span class="badge badge-tpcn">TPCN</span>`;
  }
  if (pt === "cosmetic") {
    return `<span class="badge badge-cosmetic">Mỹ phẩm</span>`;
  }
  if (pt === "supply") {
    return `<span class="badge badge-supply">${short ? "VTYT" : "Vật tư y tế"}</span>`;
  }
  return `<span class="badge badge-muted">${short ? "Không Rx" : "Không kê đơn"}</span>`;
}

function renderPosCatalog() {
  const q = (document.getElementById("pos-search").value || "").trim().toLowerCase();
  const cat = document.getElementById("pos-cat-filter").value;
  const filtered = state.medicines.filter((m) => {
    const matchCat = !cat || m.category === cat;
    const matchQ =
      !q ||
      m.name.toLowerCase().includes(q) ||
      m.sku.toLowerCase().includes(q) ||
      (m.barcode || "").toLowerCase().includes(q) ||
      (m.active_ingredient || "").toLowerCase().includes(q);
    return matchCat && matchQ;
  });

  const grid = document.getElementById("pos-product-grid");
  if (!filtered.length) {
    grid.innerHTML = `<div class="empty-state" style="grid-column:1/-1;">Không tìm thấy thuốc phù hợp.</div>`;
    return;
  }

  const limit = !q && !cat ? 120 : 250;
  const visible = filtered.slice(0, limit);
  const moreHint =
    filtered.length > visible.length
      ? `<div class="muted" style="grid-column:1/-1;text-align:center;padding:8px;font-size:12px;">Đang hiển thị ${visible.length}/${filtered.length} mặt hàng — gõ tên hoặc chọn nhóm để lọc nhanh.</div>`
      : "";

  grid.innerHTML =
    visible
      .map((m) => {
        const disabled = m.valid_stock <= 0;
        const qtyDisp = Number(m.valid_stock || 0).toLocaleString("vi-VN", { maximumFractionDigits: 2 });
        return `
        <div class="med-tile ${disabled ? "disabled" : ""}" onclick="${disabled ? "" : `addToCart(${m.id})`}">
          <div>
            <div style="display:flex;justify-content:space-between;gap:6px;margin-bottom:4px;">
              <span class="muted">${esc(m.sku)}${m.barcode ? ` · ${esc(m.barcode.slice(-6))}` : ""}</span>
              ${renderProductTypeBadge(m, false)}
            </div>
            <div class="med-tile-title">${esc(m.name)}</div>
            <div class="med-tile-ing">${esc(m.active_ingredient || m.category)}</div>
          </div>
          <div class="med-tile-foot">
            <span class="med-price">${fmtMoney(m.default_sale_price)}/${esc(m.unit)}</span>
            <span class="badge ${m.valid_stock > m.min_stock ? "badge-ok" : m.valid_stock > 0 ? "badge-warn" : "badge-danger"}">
              Tồn: ${qtyDisp}
            </span>
          </div>
        </div>
      `;
      })
      .join("") + moreHint;
}

function togglePosQuickCatalog() {
  const el = document.getElementById("pos-quick-catalog");
  const btn = document.getElementById("pos-toggle-catalog-btn");
  el.hidden = !el.hidden;
  btn.textContent = el.hidden ? "📋 Danh mục" : "▲ Thu gọn";
}

function togglePosConsultMode() {
  state.posConsultMode = !state.posConsultMode;
  document.getElementById("pos-consult-btn").classList.toggle("active", !!state.posConsultMode);
  renderCart();
  renderPosOrderTabs();
}

const MED_PLACEHOLDER_SVG = `<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#94a3b8" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2.5" fill="#e2e8f0" stroke="#cbd5e1"/><circle cx="8.5" cy="9.5" r="1.5" fill="#94a3b8" stroke="none"/><path d="M21 16l-5-4.5-4 3.5-3-2.5L3 17.5" stroke="#94a3b8"/></svg>`;

function renderMedThumb(m, cls = "pos-drop-thumb") {
  if (m && m.image_url) {
    return `<div class="${cls}"><img src="${esc(m.image_url)}" alt="" onerror="this.parentElement.innerHTML=MED_PLACEHOLDER_SVG" /></div>`;
  }
  return `<div class="${cls}" title="Chưa có ảnh sản phẩm">${MED_PLACEHOLDER_SVG}</div>`;
}

function onPosSearchInput() {
  renderPosCatalog();
  const dd = document.getElementById("pos-search-dropdown");
  const q = (document.getElementById("pos-search").value || "").trim().toLowerCase();
  const cat = document.getElementById("pos-cat-filter").value;
  if (!q && document.activeElement !== document.getElementById("pos-search")) {
    dd.hidden = true;
    return;
  }
  const matches = state.medicines
    .filter((m) => {
      const matchCat = !cat || m.category === cat;
      const matchQ =
        !q ||
        m.name.toLowerCase().includes(q) ||
        m.sku.toLowerCase().includes(q) ||
        (m.barcode || "").toLowerCase().includes(q) ||
        (m.active_ingredient || "").toLowerCase().includes(q);
      return matchCat && matchQ;
    })
    .slice(0, 10);

  if (!matches.length) {
    dd.innerHTML = `<div class="pos-drop-item disabled"><span>Không tìm thấy thuốc phù hợp.</span></div>`;
    dd.hidden = false;
    return;
  }

  const canViewCost = hasPerm("view_cost_profit");
  const canEditQuick = !!state.currentUser;

  dd.innerHTML = matches
    .map((m) => {
      const disabled = m.valid_stock <= 0;
      const costText = canViewCost && m.default_import_price != null ? `Giá nhập: <strong>${fmtCost(m.default_import_price)}</strong> · ` : "";
      const priceColor = Number(m.default_sale_price || 0) <= 0 ? ' style="color:#d97706;"' : "";
      const priceText = Number(m.default_sale_price || 0) <= 0 ? "0 đ (chưa có giá)" : fmtDots(m.default_sale_price);
      return `
        <div class="pos-drop-item ${disabled ? "disabled" : ""}" onclick="${disabled ? "" : `pickPosDropdownMed(${m.id})`}">
          <div class="pos-drop-left">
            ${renderMedThumb(m, "pos-drop-thumb")}
            <div class="pos-drop-info">
              <div class="pos-drop-title">${esc(m.name)}</div>
              <div class="pos-drop-meta">
                <span><code>${esc(m.sku)}</code>${m.barcode ? ` · ${esc(m.barcode)}` : ""}</span>
                <span>ĐVT: <strong>${esc(m.unit)}</strong></span>
                ${(m.is_rx || (m.product_type && m.product_type !== "otc")) ? renderProductTypeBadge(m, true) : ""}
              </div>
            </div>
          </div>
          <div class="pos-drop-right">
            <div style="display:flex;align-items:center;justify-content:flex-end;gap:8px;">
              <div class="pos-drop-price"${priceColor}>${priceText}</div>
              ${canEditQuick ? `<button type="button" class="pos-quick-btn" onclick="event.stopPropagation(); openPosQuickMedModal(${m.id});" title="Cập nhật giá nhập, giá bán & ảnh thật">✏️ Giá/Ảnh</button>` : ""}
            </div>
            <div class="pos-drop-stock">
              ${costText}Tồn thực tế: <strong>${fmtQty(m.total_stock ?? m.valid_stock)}</strong> &nbsp;|&nbsp; Có thể bán: <strong>${fmtQty(m.valid_stock)}</strong>
            </div>
          </div>
        </div>
      `;
    })
    .join("");
  dd.hidden = false;
}

function onPosCustSearchInput() {
  const dd = document.getElementById("pos-cust-dropdown");
  const inputEl = document.getElementById("pos-cust-search");
  const q = (inputEl.value || "").trim().toLowerCase();
  const list = state.customers
    .filter((c) => !q || c.name.toLowerCase().includes(q) || c.phone.toLowerCase().includes(q))
    .slice(0, 8);

  dd.innerHTML =
    `<div class="pos-drop-item" onclick="pickPosCustomer('')">
      <div><strong>Khách lẻ</strong><div class="muted">Không tích điểm</div></div>
    </div>` +
    list
      .map(
        (c) => `
      <div class="pos-drop-item" onclick="pickPosCustomer(${c.id})">
        <div>
          <strong>${esc(c.name)}</strong>
          <div class="muted">${esc(c.phone)} · Hạng ${esc(c.tier)}</div>
        </div>
        <span class="badge badge-info">${c.points} điểm</span>
      </div>
    `
      )
      .join("");
  dd.hidden = false;
}

function pickPosCustomer(custId) {
  document.getElementById("pos-customer-select").value = custId ? String(custId) : "";
  const c = custId ? state.customers.find((x) => x.id === custId) : null;
  document.getElementById("pos-cust-search").value = c ? `${c.name} — ${c.phone}` : "";
  document.getElementById("pos-cust-dropdown").hidden = true;
  onPosCustomerChange();
}

function focusPointsInput() {
  const ptsEl = document.getElementById("pos-points-use");
  if (!document.getElementById("pos-points-row").hidden) {
    ptsEl.focus();
    ptsEl.select();
  } else {
    document.getElementById("pos-cust-search").focus();
  }
}

function pickPosDropdownMed(medId) {
  addToCart(medId);
  document.getElementById("pos-search").value = "";
  document.getElementById("pos-search-dropdown").hidden = true;
  renderPosCatalog();
}

function onPosSearchKeyDown(e) {
  if (e.key === "Escape") {
    document.getElementById("pos-search-dropdown").hidden = true;
    return;
  }
  if (e.key !== "Enter") return;
  const raw = (document.getElementById("pos-search").value || "").trim().toLowerCase();
  if (!raw) return;
  const exact = state.medicines.find(
    (m) => (m.barcode && m.barcode.toLowerCase() === raw) || m.sku.toLowerCase() === raw
  );
  if (exact) {
    e.preventDefault();
    if (exact.valid_stock <= 0) {
      toast(`Thuốc ${exact.name} đã hết hàng còn hạn!`, "error");
      return;
    }
    addToCart(exact.id);
    document.getElementById("pos-search").value = "";
    document.getElementById("pos-search-dropdown").hidden = true;
    renderPosCatalog();
    toast(`Đã quét mã thêm: ${exact.name}`);
  }
}

const POS_UNIT_RANK = {
  Viên: 1, Gói: 1, Ống: 1, Cái: 1, Cuộn: 1, Miếng: 1, Túi: 1, Bịch: 1,
  Vỉ: 2, Lốc: 2, Chai: 2, Lọ: 2, Tuýp: 2, Hũ: 2, Bộ: 2,
  Hộp: 3,
  Thùng: 4,
};

function _parseMedPackInfo(name) {
  const s = String(name || "");
  const explicitCombo = s.match(/(\d+)\s*vỉ\s*[*x×]\s*(\d+)\s*(?:viên|v(?![a-zà-ỹ]))/i);
  const blisterMatch = s.match(/(\d+)\s*vỉ/i);
  const smallMatch = s.match(/(\d+)\s*(?:viên|v(?![a-zà-ỹ])|gói|ống|cái)/i);

  let totalSmall = smallMatch ? parseInt(smallMatch[1], 10) : 0;
  let blisters = blisterMatch ? parseInt(blisterMatch[1], 10) : 0;
  let pillsPerBlister = 0;

  if (explicitCombo) {
    blisters = parseInt(explicitCombo[1], 10);
    pillsPerBlister = parseInt(explicitCombo[2], 10);
    totalSmall = blisters * pillsPerBlister;
  } else if (totalSmall > 0) {
    if (!blisters) {
      if (totalSmall >= 20 && totalSmall % 10 === 0) blisters = totalSmall / 10;
      else if (totalSmall >= 14 && totalSmall % 7 === 0) blisters = totalSmall / 7;
      else if (totalSmall >= 24 && totalSmall % 12 === 0) blisters = totalSmall / 12;
      else if (totalSmall === 16) blisters = 2;
      else if (totalSmall === 10) blisters = 1;
    }
    pillsPerBlister = blisters > 0 ? Math.max(1, Math.round(totalSmall / blisters)) : 10;
  }
  return { totalSmall, blisters, pillsPerBlister };
}

function inferCartUnitConversion(it, newUnit) {
  if (newUnit === it.base_unit) return { factor: 1, divisor: 1 };
  if (it.import_unit && newUnit === it.import_unit && it.med_conv_factor > 1) {
    return { factor: it.med_conv_factor, divisor: 1 };
  }

  const baseRank = POS_UNIT_RANK[it.base_unit] || 2;
  const targetRank = POS_UNIT_RANK[newUnit] || 2;
  const pack = _parseMedPackInfo(it.name);

  if (targetRank < baseRank) {
    let divisor = 10;
    if (baseRank === 4 && targetRank === 3) {
      divisor = 20;
    } else if (it.base_unit === "Hộp" && newUnit === "Vỉ") {
      divisor = pack.blisters > 1 ? pack.blisters : (pack.blisters === 1 ? 1 : 2);
    } else if (it.base_unit === "Vỉ" && targetRank === 1) {
      divisor = pack.pillsPerBlister || 10;
    } else if (targetRank === 1) {
      divisor = pack.totalSmall || 10;
    } else if (newUnit === "Vỉ") {
      divisor = pack.blisters > 1 ? pack.blisters : 2;
    }
    return { factor: 1, divisor: Math.max(1, divisor) };
  }

  if (targetRank > baseRank) {
    let factor = 10;
    if (targetRank === 4) {
      factor = 20;
    } else if (it.base_unit === "Vỉ" && newUnit === "Hộp") {
      factor = pack.blisters > 1 ? pack.blisters : 10;
    } else if (baseRank === 1 && newUnit === "Vỉ") {
      factor = pack.pillsPerBlister || 10;
    } else if (baseRank === 1 && newUnit === "Hộp") {
      factor = pack.totalSmall || 10;
    } else if (pack.totalSmall > 1 && baseRank === 1) {
      factor = pack.totalSmall;
    }
    return { factor: Math.max(1, factor), divisor: 1 };
  }

  return { factor: 1, divisor: 1 };
}

function getCartItemBaseQty(it) {
  return (Number(it.quantity) * (Number(it.conversion_factor) || 1)) / (Number(it.conversion_divisor) || 1);
}

function getCartBaseQtyForMed(medId, excludeIdx = -1) {
  return state.cart.reduce(
    (s, c, idx) => (c.medicine_id === medId && idx !== excludeIdx ? s + getCartItemBaseQty(c) : s),
    0
  );
}

function buildPosUnitOptions(it) {
  const baseList = [it.base_unit];
  if (it.import_unit && !baseList.includes(it.import_unit)) baseList.push(it.import_unit);
  if (it.sale_unit && !baseList.includes(it.sale_unit)) baseList.push(it.sale_unit);
  UNIT_OPTIONS.forEach((u) => {
    if (!baseList.includes(u)) baseList.push(u);
  });
  return baseList
    .map((u) => {
      const label =
        u === it.import_unit && it.med_conv_factor > 1 && u !== it.base_unit
          ? `${u} (×${it.med_conv_factor} ${it.base_unit})`
          : u;
      return `<option value="${esc(u)}" ${u === it.sale_unit ? "selected" : ""}>${esc(label)}</option>`;
    })
    .join("");
}

function addToCart(medId) {
  const med = state.medicines.find((m) => m.id === medId);
  if (!med || med.valid_stock <= 0) return;

  const splitLine = document.getElementById("pos-split-line")?.checked;
  const existing = !splitLine
    ? state.cart.find((c) => c.medicine_id === medId && c.sale_unit === med.unit && c.conversion_factor === 1) ||
      state.cart.find((c) => c.medicine_id === medId)
    : null;
  const addBase = existing ? (existing.conversion_factor || 1) / (existing.conversion_divisor || 1) : 1;
  const totalBaseInCart = getCartBaseQtyForMed(medId);
  if (totalBaseInCart + addBase > med.valid_stock + 1e-4) {
    toast(`Chỉ còn ${fmtNum(med.valid_stock)} ${med.unit} còn hạn trong kho.`, "error");
    return;
  }

  if (existing) {
    existing.quantity += 1;
  } else {
    state.cart.push({
      medicine_id: med.id,
      sku: med.sku,
      name: med.name,
      unit: med.unit,
      base_unit: med.unit,
      image_url: med.image_url || "",
      product_type: med.product_type || "otc",
      base_sale_price: med.default_sale_price,
      import_unit: med.last_import_unit || "",
      med_conv_factor: Number(med.last_conversion_factor) || 1,
      sale_unit: med.unit,
      conversion_factor: 1,
      conversion_divisor: 1,
      unit_price: med.default_sale_price,
      quantity: 1,
      max_stock: med.valid_stock,
      dosage_instruction: med.dosage_guide || "",
    });
  }
  renderCart();
  renderPosOrderTabs();
}

function updateCartQty(idx, delta) {
  const item = state.cart[idx];
  if (!item) return;
  const next = Math.round((item.quantity + delta) * 1000) / 1000;
  if (next <= 0) {
    state.cart.splice(idx, 1);
  } else {
    const factor = item.conversion_factor || 1;
    const divisor = item.conversion_divisor || 1;
    const otherBase = getCartBaseQtyForMed(item.medicine_id, idx);
    if (otherBase + (next * factor) / divisor > item.max_stock + 1e-4) {
      const maxSaleQty = Math.floor(((item.max_stock - otherBase) * divisor) / factor);
      toast(`Tồn khả dụng chỉ còn ${fmtNum(item.max_stock)} ${item.base_unit} (tối đa ${maxSaleQty} ${item.sale_unit}).`, "error");
      return;
    }
    item.quantity = next;
  }
  renderCart();
  renderPosOrderTabs();
}

function _parseCartQtyInput(rawVal) {
  const norm = String(rawVal ?? "").trim().replace(",", ".");
  const n = Number(norm);
  return Number.isFinite(n) ? Math.round(n * 1000) / 1000 : NaN;
}

function onCartQtyInput(idx, inputEl) {
  const item = state.cart[idx];
  if (!item || !inputEl) return;
  const parsed = _parseCartQtyInput(inputEl.value);
  if (!Number.isFinite(parsed) || parsed <= 0) return;
  const factor = item.conversion_factor || 1;
  const divisor = item.conversion_divisor || 1;
  const otherBase = getCartBaseQtyForMed(item.medicine_id, idx);
  if (otherBase + (parsed * factor) / divisor <= item.max_stock + 1e-4) {
    item.quantity = parsed;
    const subEl = document.getElementById(`pos-row-sub-${idx}`);
    if (subEl) subEl.innerHTML = `<strong>${fmtDots(Math.round(item.quantity * item.unit_price))}</strong>`;
    const baseSubEl = document.getElementById(`pos-row-base-${idx}`);
    if (baseSubEl) baseSubEl.textContent = `= ${fmtNum((item.quantity * factor) / divisor)} ${item.base_unit}`;
    const totalUnits = state.cart.reduce((s, x) => s + Number(x.quantity || 0), 0);
    const cntEl = document.getElementById("pos-cart-count");
    if (cntEl) cntEl.textContent = fmtNum(totalUnits);
    updateCartTotals();
    renderPosOrderTabs();
  }
}

function setCartQty(idx, rawVal) {
  const item = state.cart[idx];
  if (!item) return;
  let next = _parseCartQtyInput(rawVal);
  if (!Number.isFinite(next) || next <= 0) {
    next = 1;
    toast("Số lượng bán phải lớn hơn 0 (bấm ✕ nếu muốn xóa thuốc).", "error");
  }
  const factor = item.conversion_factor || 1;
  const divisor = item.conversion_divisor || 1;
  const otherBase = getCartBaseQtyForMed(item.medicine_id, idx);
  if (otherBase + (next * factor) / divisor > item.max_stock + 1e-4) {
    const maxSaleQty = Math.max(0.01, Math.floor((((item.max_stock - otherBase) * divisor) / factor) * 100) / 100);
    toast(`Tồn khả dụng chỉ còn ${fmtNum(item.max_stock)} ${item.base_unit} (tối đa ${fmtNum(maxSaleQty)} ${item.sale_unit}).`, "error");
    next = maxSaleQty;
  }
  item.quantity = next;
  renderCart();
  renderPosOrderTabs();
}

function _applyCartConversion(idx, factor, divisor) {
  const it = state.cart[idx];
  if (!it) return;
  const otherBase = getCartBaseQtyForMed(it.medicine_id, idx);
  const availForRow = Math.max(0, it.max_stock - otherBase);
  const needBase = (it.quantity * factor) / divisor;
  if (availForRow > 0 && needBase > availForRow + 1e-4) {
    const maxQty = Math.max(1, Math.floor((availForRow * divisor) / factor));
    if ((maxQty * factor) / divisor <= availForRow + 1e-4) {
      it.quantity = maxQty;
    } else if (divisor === 1) {
      factor = Math.max(1, Math.floor(availForRow / it.quantity));
    }
    toast(`Đã điều chỉnh theo tồn khả dụng (${fmtNum(availForRow)} ${it.base_unit}).`, "error");
  }
  it.conversion_factor = factor;
  it.conversion_divisor = divisor;
  it.unit_price = Math.round((it.base_sale_price * factor) / divisor);
}

function onCartUnitChange(idx, newUnit) {
  const it = state.cart[idx];
  if (!it) return;
  const { factor, divisor } = inferCartUnitConversion(it, newUnit);
  it.sale_unit = newUnit;
  _applyCartConversion(idx, factor, divisor);
  renderCart();
  renderPosOrderTabs();
}

function toggleCartConvDir(idx) {
  const it = state.cart[idx];
  if (!it) return;
  const isDiv = (it.conversion_divisor || 1) > 1;
  const ratio = Math.max(1, isDiv ? it.conversion_divisor : it.conversion_factor);
  if (isDiv) {
    _applyCartConversion(idx, ratio, 1);
  } else {
    _applyCartConversion(idx, 1, ratio);
  }
  renderCart();
  renderPosOrderTabs();
}

function onCartRatioChange(idx, rawVal) {
  const it = state.cart[idx];
  if (!it) return;
  const ratio = Math.max(1, parseInt(rawVal, 10) || 1);
  const baseRank = POS_UNIT_RANK[it.base_unit] || 2;
  const targetRank = POS_UNIT_RANK[it.sale_unit] || 2;
  const isDiv = (it.conversion_divisor || 1) > 1 || (targetRank < baseRank && (it.conversion_factor || 1) === 1);
  if (isDiv) {
    _applyCartConversion(idx, 1, ratio);
  } else {
    _applyCartConversion(idx, ratio, 1);
  }
  renderCart();
  renderPosOrderTabs();
}

function onCartPriceInput(idx, el) {
  const it = state.cart[idx];
  if (!it) return;
  formatMoneyInput(el);
  it.unit_price = Math.max(0, parseMoney(el.value));
  const subCell = document.getElementById(`pos-row-sub-${idx}`);
  if (subCell) {
    subCell.innerHTML = `<strong>${fmtDots(it.quantity * it.unit_price)}</strong>`;
  }
  const saveWrap = document.getElementById(`pos-save-price-wrap-${idx}`);
  if (saveWrap && hasPerm("manage_import")) {
    const calcBase = Math.round((it.unit_price * (Number(it.conversion_divisor) || 1)) / (Number(it.conversion_factor) || 1));
    saveWrap.hidden = !(it.unit_price > 0 && calcBase !== Math.round(Number(it.base_sale_price || 0)));
  }
  updateCartTotals();
}

const DOSAGE_PRESETS = [
  "Ngày uống 2 lần, sáng 1, tối 1 sau ăn",
  "Ngày uống 1 lần, mỗi lần 1 viên sau ăn",
  "Ngày uống 3 lần, sáng - trưa - tối, mỗi lần 1 viên sau ăn",
  "Uống trước ăn 30 phút, ngày 2 lần",
  "Sốt trên 38.5°C uống 1 viên, cách nhau 4-6 giờ",
  "Pha 1 gói với 100ml nước ấm, uống sau ăn",
  "Bôi ngoài da ngày 2 lần (sáng - tối)",
  "Nhỏ mắt/mũi 1-2 giọt/lần, ngày 3 lần",
  "Ngậm 1 viên mỗi lần, tối đa 4-6 viên/ngày",
];

function updateCartDosage(idx, val) {
  if (!state.cart[idx]) return;
  state.cart[idx].dosage_instruction = val;
  const trimmed = String(val || "").trim();
  const saveWrap = document.getElementById(`pos-save-dosage-wrap-${idx}`);
  if (saveWrap) {
    const medObj = state.medicines.find((x) => x.id === state.cart[idx].medicine_id);
    const curDefault = String(medObj?.dosage_guide || "").trim();
    saveWrap.hidden = !trimmed || trimmed === curDefault;
  }
  const clearWrap = document.getElementById(`pos-clear-dosage-wrap-${idx}`);
  if (clearWrap) clearWrap.hidden = !trimmed;
}

function clearCartRowDosage(idx) {
  if (!state.cart[idx]) return;
  state.cart[idx].dosage_instruction = "";
  const inp = document.getElementById(`pos-dosage-inp-${idx}`);
  if (inp) inp.value = "";
  updateCartDosage(idx, "");
}

function pickCartDosagePreset(idx, val) {
  if (!val || !state.cart[idx]) return;
  state.cart[idx].dosage_instruction = val;
  const inp = document.getElementById(`pos-dosage-inp-${idx}`);
  if (inp) inp.value = val;
  updateCartDosage(idx, val);
}

async function saveCartRowDosageGuide(cartIdx) {
  const it = state.cart[cartIdx];
  if (!it) return;
  const dosageGuide = String(it.dosage_instruction || "").trim();
  if (!dosageGuide) return;
  try {
    const updated = await api(`/api/medicines/${it.medicine_id}/pos-quick`, {
      method: "PUT",
      body: JSON.stringify({ dosage_guide: dosageGuide }),
    });
    const mIdx = state.medicines.findIndex((m) => m.id === updated.id);
    if (mIdx >= 0) state.medicines[mIdx] = { ...state.medicines[mIdx], ...updated };
    const saveWrap = document.getElementById(`pos-save-dosage-wrap-${cartIdx}`);
    if (saveWrap) saveWrap.hidden = true;
    toast(`Đã lưu liều dùng mặc định cho ${updated.name}`);
  } catch (err) {
    toast(err.message, "error");
  }
}

function clearCart() {
  state.cart = [];
  document.getElementById("pos-discount").value = "0";
  document.getElementById("pos-points-use").value = "0";
  document.getElementById("pos-cash-given").value = "0";
  document.getElementById("pos-rx-code").value = "";
  document.getElementById("pos-note").value = "";
  const debtChk = document.getElementById("pos-allow-debt");
  if (debtChk) debtChk.checked = false;
  renderCart();
  renderPosOrderTabs();
}

const PHARMACY_BANK_ACCOUNTS = {
  mb_hkd: {
    key: "mb_hkd",
    typeLabel: "TK Hộ kinh doanh",
    bankShort: "MB",
    bankFull: "MB Bank (Ngân hàng Quân Đội)",
    vietqrBin: "MB",
    accountNo: "1230188881984",
    accountName: "NGUYEN VAN TRONG",
    qrName: "NGUYEN VAN TRONG",
    methodValue: "Chuyển khoản - MB (Hộ KD)",
  },
  vcb_personal: {
    key: "vcb_personal",
    typeLabel: "TK Cá nhân",
    bankShort: "Vietcombank",
    bankFull: "Vietcombank (VCB)",
    vietqrBin: "VCB",
    accountNo: "0691000375695",
    accountName: "Trần Thị Thơm",
    qrName: "TRAN THI THOM",
    methodValue: "Chuyển khoản - Vietcombank (Cá nhân)",
  },
};

function _getBankAccountByMethod(method) {
  return Object.values(PHARMACY_BANK_ACCOUNTS).find((b) => b.methodValue === method) || null;
}

function _resolvePosPaymentMethod() {
  const base = document.getElementById("pos-payment")?.value || "Tiền mặt";
  if (base !== "Chuyển khoản") return base;
  const key = document.getElementById("pos-bank-key")?.value || "mb_hkd";
  return (PHARMACY_BANK_ACCOUNTS[key] || PHARMACY_BANK_ACCOUNTS.mb_hkd).methodValue;
}

function selectPosBankAccount(bankKey) {
  const key = PHARMACY_BANK_ACCOUNTS[bankKey] ? bankKey : "mb_hkd";
  const keyEl = document.getElementById("pos-bank-key");
  if (keyEl) keyEl.value = key;
  document.querySelectorAll("#pos-bank-box .pos-bank-tab").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.bankKey === key);
  });
  renderPosBankPanel();
}

function copyPosBankAccount(bankKey) {
  const acc = PHARMACY_BANK_ACCOUNTS[bankKey] || PHARMACY_BANK_ACCOUNTS.mb_hkd;
  const text = `${acc.bankShort} - ${acc.accountNo} - ${acc.accountName}`;
  if (navigator.clipboard?.writeText) {
    navigator.clipboard.writeText(acc.accountNo).then(
      () => toast(`Đã sao chép STK ${acc.accountNo} (${acc.bankShort})!`),
      () => toast(`STK: ${text}`)
    );
  } else {
    toast(`STK: ${text}`);
  }
}

function _getCurrentPosQrAmount() {
  const subtotal = state.cart.reduce((s, it) => s + it.quantity * it.unit_price, 0);
  const discount = _calcPosDiscountAmount(subtotal);
  const ptsUsed = Math.max(0, Number(document.getElementById("pos-points-use")?.value) || 0);
  const total = Math.max(0, subtotal - discount - ptsUsed * 1000);
  const allowDebt = !!document.getElementById("pos-allow-debt")?.checked;
  const cashGiven = parseMoney(document.getElementById("pos-cash-given")?.value);
  return allowDebt && cashGiven > 0 && cashGiven < total ? cashGiven : total;
}

function _buildVietQrUrl(acc, amount, addInfoText = "Thanh toan Nha Thuoc Nguyen Bang") {
  const addInfo = encodeURIComponent(addInfoText);
  const accName = encodeURIComponent(acc.qrName);
  const amtParam = amount > 0 ? `amount=${Math.round(amount)}&` : "";
  return `https://img.vietqr.io/image/${acc.vietqrBin}-${acc.accountNo}-compact2.png?${amtParam}addInfo=${addInfo}&accountName=${accName}`;
}

function renderPosBankPanel() {
  const box = document.getElementById("pos-bank-detail");
  if (!box) return;
  const key = document.getElementById("pos-bank-key")?.value || "mb_hkd";
  const acc = PHARMACY_BANK_ACCOUNTS[key] || PHARMACY_BANK_ACCOUNTS.mb_hkd;
  const qrAmount = _getCurrentPosQrAmount();
  const qrUrl = _buildVietQrUrl(acc, qrAmount);

  box.innerHTML = `
    <div class="pos-bank-info">
      <div class="muted" style="font-size:11.5px;">${esc(acc.typeLabel)} · <strong>${esc(acc.bankFull)}</strong></div>
      <div class="pos-bank-stk">${esc(acc.accountNo)}</div>
      <div style="font-weight:600;color:#0f172a;">${esc(acc.accountName)}</div>
      <div class="row-gap" style="margin-top:6px;">
        <button type="button" class="btn btn-secondary btn-xs" onclick="copyPosBankAccount('${esc(acc.key)}')">📋 Copy STK</button>
        <button type="button" class="btn btn-primary btn-xs" onclick="openBankQrModal('${esc(acc.key)}')">🔍 Phóng to QR</button>
      </div>
    </div>
    <div class="pos-bank-qr-wrap" onclick="openBankQrModal('${esc(acc.key)}')" title="Bấm để phóng to mã QR cho khách quét">
      <img src="${qrUrl}" alt="QR ${esc(acc.bankShort)}" class="pos-bank-qr" onerror="this.style.display='none'" />
      <div class="muted" style="font-size:10.5px;margin-top:2px;">${qrAmount > 0 ? `${fmtMoney(qrAmount)} · Phóng to` : "Bấm phóng to QR"}</div>
    </div>
  `;
}

function openBankQrModal(customBankKey = null, customAmount = null, customAddInfo = "Thanh toan Nha Thuoc Nguyen Bang") {
  const key = customBankKey && PHARMACY_BANK_ACCOUNTS[customBankKey]
    ? customBankKey
    : document.getElementById("pos-bank-key")?.value || "mb_hkd";
  if (document.getElementById("pos-payment")?.value === "Chuyển khoản" && customAmount === null) {
    selectPosBankAccount(key);
  }
  const acc = PHARMACY_BANK_ACCOUNTS[key] || PHARMACY_BANK_ACCOUNTS.mb_hkd;
  const amount = customAmount !== null ? Number(customAmount) || 0 : _getCurrentPosQrAmount();
  const qrUrl = _buildVietQrUrl(acc, amount, customAddInfo);
  const fixedAmtArg = customAmount !== null ? amount : "null";

  document.getElementById("bank-qr-modal-body").innerHTML = `
    <div class="bank-qr-modal-card">
      <div class="pos-bank-tabs" style="margin-bottom:10px;">
        <button type="button" class="pos-bank-tab ${key === "mb_hkd" ? "active" : ""}" onclick="openBankQrModal('mb_hkd', ${fixedAmtArg}, '${esc(customAddInfo)}')">
          <strong>🏢 TK Hộ kinh doanh</strong>
          <span>MB · 1230188881984</span>
        </button>
        <button type="button" class="pos-bank-tab ${key === "vcb_personal" ? "active" : ""}" onclick="openBankQrModal('vcb_personal', ${fixedAmtArg}, '${esc(customAddInfo)}')">
          <strong>👤 TK Cá nhân</strong>
          <span>Vietcombank · 0691000375695</span>
        </button>
      </div>
      <div class="muted" style="font-size:12.5px;">${esc(getStoreCfg().pharmacy_name)} · <strong>${esc(acc.typeLabel)}</strong></div>
      <div class="bank-qr-amount-badge">Số tiền: ${amount > 0 ? fmtMoney(amount) : "Khách tự nhập"}</div>
      <img src="${qrUrl}" alt="Mã QR phóng to ${esc(acc.bankShort)}" class="bank-qr-modal-img" />
      <div style="font-size:13.5px;line-height:1.5;background:#f8fafc;border:1px solid #e2e8f0;border-radius:10px;padding:8px 12px;">
        <div>Ngân hàng: <strong>${esc(acc.bankFull)}</strong></div>
        <div>Số tài khoản: <strong style="color:#1d4ed8;font-size:15px;">${esc(acc.accountNo)}</strong>
          <button type="button" class="btn btn-secondary btn-xs" style="margin-left:6px;" onclick="copyPosBankAccount('${esc(acc.key)}')">📋 Copy</button>
        </div>
        <div>Chủ tài khoản: <strong>${esc(acc.accountName)}</strong></div>
      </div>
    </div>
  `;
  openModal("modal-bank-qr");
}

function selectPosPayment(method) {
  const matchedBank = _getBankAccountByMethod(method);
  const baseMethod = matchedBank ? "Chuyển khoản" : method || "Tiền mặt";
  document.getElementById("pos-payment").value = baseMethod;
  document.querySelectorAll("#pos-pay-pills .pos-radio-item").forEach((b) => {
    b.classList.toggle("active", b.dataset.pay === baseMethod);
  });
  const bankBox = document.getElementById("pos-bank-box");
  if (bankBox) {
    const isTransfer = baseMethod === "Chuyển khoản";
    bankBox.hidden = !isTransfer;
    if (isTransfer) {
      const activeKey = matchedBank?.key || document.getElementById("pos-bank-key")?.value || "mb_hkd";
      selectPosBankAccount(activeKey);
    }
  }
}

function onPosDiscTypeChange() {
  const type = document.getElementById("pos-disc-type").value;
  const el = document.getElementById("pos-discount");
  const v = parseMoney(el.value);
  el.value = type === "amount" ? fmtDots(v) : String(Math.min(100, v));
  updateCartTotals();
}

function onPosDiscInput(el) {
  if (document.getElementById("pos-disc-type").value === "amount") {
    formatMoneyInput(el);
  }
  updateCartTotals();
}

function onPosCustomerChange() {
  const cid = document.getElementById("pos-customer-select").value;
  const meta = document.getElementById("pos-cust-meta");
  const ptsRow = document.getElementById("pos-points-row");
  const earnRow = document.getElementById("pos-earn-row");
  if (!cid) {
    meta.hidden = true;
    ptsRow.hidden = true;
    earnRow.hidden = true;
    document.getElementById("pos-points-use").value = 0;
  } else {
    const c = state.customers.find((x) => String(x.id) === String(cid));
    if (c) {
      meta.hidden = false;
      meta.innerHTML = `Hạng <strong>${esc(c.tier)}</strong> · Điểm hiện có: <strong>${c.points}</strong>${
        c.health_note ? ` · Lưu ý: <em>${esc(c.health_note)}</em>` : ""
      } <button type="button" class="btn btn-secondary btn-xs" style="margin-left:6px;" onclick="viewCustomerOrders(${c.id})">📜 Đơn đã mua</button>`;
      ptsRow.hidden = c.points <= 0;
      earnRow.hidden = false;
      document.getElementById("pos-points-use").max = c.points;
    }
  }
  updateCartTotals();
}

function renderCart() {
  const container = document.getElementById("pos-cart-items");
  const totalUnits = state.cart.reduce((s, it) => s + it.quantity, 0);
  document.getElementById("pos-cart-count").textContent = String(totalUnits);

  if (!state.cart.length) {
    container.innerHTML = `
      <div class="pos-empty-hero">
        <svg width="96" height="96" viewBox="0 0 96 96" fill="none" aria-hidden="true">
          <ellipse cx="48" cy="82" rx="30" ry="6" fill="#e2e8f0"/>
          <path d="M22 26h10l9 38h33l8-28H35" stroke="#4f46e5" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round" fill="rgba(79, 70, 229, 0.12)"/>
          <circle cx="42" cy="72" r="5" fill="#1e293b"/>
          <circle cx="71" cy="72" r="5" fill="#1e293b"/>
          <rect x="44" y="16" width="18" height="16" rx="3" fill="#818cf8" opacity="0.85"/>
        </svg>
        <div style="font-size:14px;font-weight:500;">Ấn <strong>F3</strong> để tìm kiếm hàng hóa</div>
      </div>
    `;
    updateCartTotals();
    return;
  }

  const showConsult = !!state.posConsultMode;
  const canViewCost = hasPerm("view_cost_profit");
  const canImport = hasPerm("manage_import");
  const canEditQuick = !!state.currentUser;
  container.innerHTML = `
    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th style="width:36px;">#</th>
            <th>Tên thuốc${showConsult ? " &amp; Tư vấn liều dùng" : ""}</th>
            <th style="width:128px;">ĐVT &amp; Quy đổi</th>
            <th class="num" style="width:122px;">Đơn giá</th>
            <th style="width:115px;text-align:center;">Số lượng</th>
            <th class="num" style="width:118px;">Thành tiền</th>
            <th style="width:36px;"></th>
          </tr>
        </thead>
        <tbody>
          ${state.cart
            .map((it, idx) => {
              const medObj = state.medicines.find((x) => x.id === it.medicine_id) || {
                product_type: it.product_type,
                unit: it.base_unit,
                name: it.name,
                image_url: it.image_url,
              };
              const factor = Number(it.conversion_factor) || 1;
              const divisor = Number(it.conversion_divisor) || 1;
              const isDiv = divisor > 1 || ((POS_UNIT_RANK[it.sale_unit] || 2) < (POS_UNIT_RANK[it.base_unit] || 2) && factor === 1);
              const showConv = it.sale_unit !== it.base_unit || factor > 1 || divisor > 1;
              const baseUsed = (it.quantity * factor) / divisor;
              const costLine = canViewCost && medObj.default_import_price != null ? ` · Giá nhập: <strong>${fmtCost(medObj.default_import_price)}</strong>` : "";
              const calcBase = Math.round((Number(it.unit_price || 0) * divisor) / factor);
              const showSavePrice = canImport && Number(it.unit_price || 0) > 0 && calcBase !== Math.round(Number(it.base_sale_price || 0));
              return `
              <tr>
                <td>${idx + 1}</td>
                <td>
                  <div style="display:flex;align-items:flex-start;gap:9px;">
                    ${renderMedThumb(medObj, "pos-cart-thumb")}
                    <div style="min-width:0;flex:1;">
                      <strong>${esc(it.name)}</strong>
                      <div class="muted" style="font-size:11.5px;margin-top:2px;">
                        ${esc(it.sku || "")} · Tồn: ${fmtQty(it.max_stock)} ${esc(it.base_unit)}${costLine}
                        ${canEditQuick ? ` · <button type="button" class="pos-quick-btn" onclick="openPosQuickMedModal(${it.medicine_id})" title="Sửa giá nhập, giá bán, liều dùng & ảnh thật">✏️ Giá/Ảnh</button>` : ""}
                      </div>
                    </div>
                  </div>
                  ${
                    showConsult
                      ? (() => {
                          const curDosage = String(it.dosage_instruction || "").trim();
                          const defDosage = String(medObj.dosage_guide || "").trim();
                          const showSaveDosage = !!curDosage && curDosage !== defDosage;
                          return `<div class="pos-dosage-bar">
                                    <span style="font-size:11.5px;font-weight:700;color:#065f46;white-space:nowrap;">💊 Liều dùng:</span>
                                    <input type="text" id="pos-dosage-inp-${idx}" list="pos-dosage-datalist" class="input"
                                           style="flex:1;min-width:155px;padding:4px 8px;font-size:12px;background:#fff;"
                                           placeholder="Nhập hoặc chọn liều dùng (in lên bill)..." value="${esc(it.dosage_instruction)}"
                                           oninput="updateCartDosage(${idx}, this.value)"
                                           onchange="updateCartDosage(${idx}, this.value)" />
                                    <select class="input" style="width:118px;padding:4px 6px;font-size:11.5px;background:#fff;"
                                            onchange="pickCartDosagePreset(${idx}, this.value); this.value='';"
                                            title="Chọn nhanh liều dùng phổ biến">
                                      <option value="">⚡ Chọn nhanh</option>
                                      ${DOSAGE_PRESETS.map((p) => `<option value="${esc(p)}">${esc(p)}</option>`).join("")}
                                    </select>
                                    <span id="pos-save-dosage-wrap-${idx}" ${showSaveDosage ? "" : "hidden"}>
                                      <button type="button" class="pos-save-price-btn" onclick="saveCartRowDosageGuide(${idx})" title="Lưu thành liều dùng mặc định cho thuốc này">💾 Lưu liều</button>
                                    </span>
                                    <span id="pos-clear-dosage-wrap-${idx}" ${curDosage ? "" : "hidden"}>
                                      <button type="button" class="btn btn-danger btn-xs" onclick="clearCartRowDosage(${idx})" title="Bỏ liều dùng cho sản phẩm này trong đơn">✕ Bỏ liều</button>
                                    </span>
                                  </div>`;
                        })()
                      : ""
                  }
                </td>
                <td>
                  <select class="input pos-unit-select" onchange="onCartUnitChange(${idx}, this.value)">
                    ${buildPosUnitOptions(it)}
                  </select>
                  ${
                    showConv
                      ? `<div class="pos-conv-row">
                           <button type="button" class="pos-conv-dir" onclick="toggleCartConvDir(${idx})"
                                   title="Bấm để đổi chiều quy đổi (÷ chia nhỏ / × gộp lớn)">
                             ${isDiv ? "÷" : "×"}
                           </button>
                           <input type="number" min="1" class="input pos-conv-input"
                                  value="${isDiv ? divisor : factor}"
                                  onchange="onCartRatioChange(${idx}, this.value)"
                                  title="${isDiv ? `1 ${esc(it.base_unit)} = ${divisor} ${esc(it.sale_unit)}` : `1 ${esc(it.sale_unit)} = ${factor} ${esc(it.base_unit)}`}" />
                           <span>${isDiv ? `${esc(it.sale_unit)}/${esc(it.base_unit)}` : esc(it.base_unit)}</span>
                         </div>`
                      : ""
                  }
                </td>
                <td class="num">
                  <input type="text" class="input num pos-price-input" value="${fmtDots(it.unit_price)}"
                         oninput="onCartPriceInput(${idx}, this)" />
                  <div id="pos-save-price-wrap-${idx}" ${showSavePrice ? "" : "hidden"}>
                    <button type="button" class="pos-save-price-btn" onclick="saveCartRowDefaultPrice(${idx})" title="Lưu thành giá bán mặc định trong kho">💾 Lưu giá</button>
                  </div>
                </td>
                <td style="text-align:center;">
                  <div class="qty-stepper">
                    <button type="button" onclick="updateCartQty(${idx}, -1)">-</button>
                    <input type="text" inputmode="decimal" class="qty-input"
                           value="${fmtNum(it.quantity)}"
                           onfocus="this.select()"
                           oninput="onCartQtyInput(${idx}, this)"
                           onchange="setCartQty(${idx}, this.value)"
                           aria-label="Số lượng bán" title="Bấm để gõ trực tiếp số lượng bán" />
                    <button type="button" onclick="updateCartQty(${idx}, 1)">+</button>
                  </div>
                  ${
                    factor > 1 || divisor > 1
                      ? `<div class="muted" id="pos-row-base-${idx}" style="font-size:11px;margin-top:2px;">= ${fmtNum(baseUsed)} ${esc(it.base_unit)}</div>`
                      : ""
                  }
                </td>
                <td class="num" id="pos-row-sub-${idx}"><strong>${fmtDots(it.quantity * it.unit_price)}</strong></td>
                <td><button type="button" class="btn btn-ghost btn-xs" onclick="updateCartQty(${idx}, -${it.quantity})">✕</button></td>
              </tr>
            `;
            })
            .join("")}
        </tbody>
      </table>
    </div>
  `;
  updateCartTotals();
}

function _calcPosDiscountAmount(subtotal) {
  const type = document.getElementById("pos-disc-type").value;
  const rawVal = Math.max(0, parseMoney(document.getElementById("pos-discount").value));
  if (type === "percent") {
    return Math.round(subtotal * (Math.min(100, rawVal) / 100));
  }
  return Math.min(subtotal, rawVal);
}

function updateCartTotals() {
  const subtotal = state.cart.reduce((s, it) => s + it.quantity * it.unit_price, 0);
  const discount = _calcPosDiscountAmount(subtotal);
  const ptsUsed = Math.max(0, Number(document.getElementById("pos-points-use").value) || 0);
  const ptsDisc = ptsUsed * 1000;
  const total = Math.max(0, subtotal - discount - ptsDisc);

  document.getElementById("pos-subtotal").textContent = fmtMoney(subtotal);
  document.getElementById("pos-points-disc-txt").textContent = `-${fmtMoney(ptsDisc)}`;
  document.getElementById("pos-total").textContent = fmtMoney(total);

  const cid = document.getElementById("pos-customer-select").value;
  const ptsEarned = cid ? Math.floor(total / 100000) : 0;
  document.getElementById("pos-points-earn").textContent = `+${ptsEarned} điểm`;

  const cashGiven = parseMoney(document.getElementById("pos-cash-given").value);
  const allowDebt = !!document.getElementById("pos-allow-debt")?.checked;
  const lblEl = document.getElementById("pos-change-due-label");
  const valEl = document.getElementById("pos-change-due");
  if (allowDebt && cashGiven < total) {
    const debt = Math.max(0, total - cashGiven);
    if (lblEl) lblEl.innerHTML = `<span style="color:#b45309;font-weight:600;">Tính vào công nợ</span>`;
    valEl.innerHTML = `<span style="color:#b45309;">${fmtMoney(debt)}</span>`;
  } else {
    if (lblEl) lblEl.textContent = "Tiền thừa trả khách";
    const change = cashGiven > 0 ? Math.max(0, cashGiven - total) : 0;
    valEl.textContent = fmtMoney(change);
  }
  if (document.getElementById("pos-payment")?.value === "Chuyển khoản") {
    renderPosBankPanel();
  }
  renderPosOrderTabs();
}

async function submitSaleOrder() {
  if (!state.cart.length) {
    toast("Vui lòng chọn ít nhất 1 sản phẩm để thanh toán.", "error");
    return;
  }
  const subtotal = state.cart.reduce((s, it) => s + it.quantity * it.unit_price, 0);
  const discount = _calcPosDiscountAmount(subtotal);
  const maxPct = maxDiscountPct();
  if (maxPct < 100 && subtotal > 0) {
    const allowedDisc = Math.round(subtotal * (maxPct / 100));
    if (discount > allowedDisc + 1) {
      toast(`Tài khoản của bạn chỉ được giảm giá tối đa ${maxPct}% (${fmtMoney(allowedDisc)})!`, "error");
      document.getElementById("pos-discount")?.focus();
      return;
    }
  }
  const ptsUsed = Math.max(0, Number(document.getElementById("pos-points-use").value) || 0);
  const total = Math.max(0, subtotal - discount - ptsUsed * 1000);
  const cid = document.getElementById("pos-customer-select").value;
  const allowDebt = !!document.getElementById("pos-allow-debt")?.checked;
  const cashGiven = parseMoney(document.getElementById("pos-cash-given").value);
  const paidAmount = allowDebt ? Math.min(total, Math.max(0, cashGiven)) : total;
  if (paidAmount < total && !cid) {
    toast("Vui lòng chọn khách hàng thành viên trước khi ghi công nợ!", "error");
    document.getElementById("pos-cust-search")?.focus();
    return;
  }
  const payload = {
    customer_id: cid ? Number(cid) : null,
    discount_amount: discount,
    points_used: ptsUsed,
    paid_amount: paidAmount,
    payment_method: _resolvePosPaymentMethod(),
    staff_name: document.getElementById("pos-staff").value || "Trần Thơm",
    prescription_code: document.getElementById("pos-rx-code").value,
    note: document.getElementById("pos-note").value,
    items: state.cart.map((it) => ({
      medicine_id: it.medicine_id,
      sale_unit: it.sale_unit,
      conversion_factor: it.conversion_factor || 1,
      conversion_divisor: it.conversion_divisor || 1,
      quantity: it.quantity,
      unit_price: it.unit_price,
      dosage_instruction: it.dosage_instruction,
    })),
  };

  try {
    const order = await api("/api/sales", { method: "POST", body: JSON.stringify(payload) });
    toast(`Thanh toán thành công hóa đơn ${order.code}!`);
    if (state.posOrders.length > 1) {
      closePosOrderTab(state.activePosOrderIdx, null, true);
    } else {
      clearCart();
      pickPosCustomer("");
    }
    await loadPosData();
    loadOverview();
    if (document.getElementById("pos-auto-print")?.checked) {
      renderInvoiceModal(order);
    }
  } catch (err) {
    toast(err.message, "error");
  }
}

async function viewSaleInvoice(orderId) {
  try {
    const order = await api(`/api/sales/${orderId}`);
    renderInvoiceModal(order);
  } catch (err) {
    toast(err.message, "error");
  }
}

function _fmtDateVN(isoStr) {
  if (!isoStr) return "";
  const s = String(isoStr).trim();
  const m = s.match(/^(\d{4})-(\d{2})-(\d{2})/);
  return m ? `${m[3]}/${m[2]}/${m[1]}` : s;
}

function _getPreferredPaperSize() {
  try {
    const saved = localStorage.getItem("thomcare_inv_paper_size");
    return saved === "a4" || saved === "k80" ? saved : "k80";
  } catch (e) {
    return "k80";
  }
}

function onInvoicePaperSizeChange() {
  const sel = document.getElementById("inv-paper-size");
  const mode = sel?.value || _getPreferredPaperSize();
  try {
    localStorage.setItem("thomcare_inv_paper_size", mode);
  } catch (e) {}
  const area = document.getElementById("invoice-print-area");
  if (!area) return;
  area.classList.toggle("paper-k80", mode === "k80");
  if (state.currentPrintOrder) {
    _paintInvoiceHtml(state.currentPrintOrder, mode);
  }
}

let _printBusy = false;

function printAreaInIframe(areaId, docTitle, opts = {}) {
  const srcEl = document.getElementById(areaId);
  if (!srcEl) return;
  if (_printBusy) return;
  _printBusy = true;
  setTimeout(() => {
    _printBusy = false;
  }, 800);

  const clone = srcEl.cloneNode(true);
  clone.querySelectorAll(".no-print").forEach((el) => el.remove());

  const oldFrame = document.getElementById("thomcare-print-frame");
  if (oldFrame) oldFrame.remove();

  const iframe = document.createElement("iframe");
  iframe.id = "thomcare-print-frame";
  iframe.setAttribute("aria-hidden", "true");
  iframe.style.cssText =
    "position:fixed;right:0;bottom:0;width:1px;height:1px;opacity:0;pointer-events:none;border:0;";
  document.body.appendChild(iframe);

  const mode = opts.mode || "a4";
  const pageRule =
    mode === "k80"
      ? "@page { margin: 2mm 3mm; }"
      : mode === "barcode"
      ? "@page { size: auto; margin: 6mm; }"
      : "@page { size: auto; margin: 8mm; }";

  const printCss = `
    * { box-sizing: border-box; -webkit-print-color-adjust: exact; print-color-adjust: exact; }
    ${pageRule}
    html, body {
      margin: 0;
      padding: 0;
      height: auto !important;
      min-height: 0 !important;
      overflow: visible !important;
      background: #fff;
      color: #000 !important;
      font-family: "Segoe UI", Arial, Helvetica, sans-serif;
    }
    .invoice-paper {
      width: 100%;
      color: #000 !important;
      font-size: 12.5pt;
      line-height: 1.5;
    }
    .invoice-paper.paper-k80 {
      width: 68mm;
      max-width: 100%;
      margin: 0 auto;
      font-size: 11pt;
      font-weight: 600;
      line-height: 1.45;
      color: #000 !important;
    }
    .inv-head {
      text-align: center;
      border-bottom: 1.2pt dashed #000;
      padding-bottom: 8pt;
      margin-bottom: 10pt;
    }
    .inv-head h2 {
      margin: 0 0 3pt;
      font-size: 19pt;
      font-weight: 800;
      color: #000 !important;
      line-height: 1.25;
    }
    .paper-k80 .inv-head h2 { font-size: 13.5pt; }
    .inv-meta-line {
      font-size: 11.5pt;
      line-height: 1.45;
      color: #000 !important;
    }
    .paper-k80 .inv-meta-line { font-size: 10pt; font-weight: 600; }
    .inv-title {
      margin-top: 6pt;
      font-size: 15pt;
      font-weight: 800;
      color: #000 !important;
    }
    .paper-k80 .inv-title { font-size: 12pt; margin-top: 5pt; }
    .inv-info-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 4pt 14pt;
      margin-bottom: 10pt;
      font-size: 12pt;
      line-height: 1.5;
    }
    .paper-k80 .inv-info-grid {
      grid-template-columns: 1fr;
      gap: 2pt;
      font-size: 10.5pt;
      font-weight: 600;
    }
    .inv-info-grid > div { min-width: 0; word-break: break-word; }
    table {
      width: 100%;
      border-collapse: collapse;
      margin-top: 4pt;
      table-layout: auto;
    }
    .paper-k80 table {
      table-layout: fixed;
      width: 100%;
    }
    th {
      font-size: 11.5pt;
      font-weight: 700;
      padding: 6pt 5pt;
      text-align: left;
      color: #000;
      background: #f1f5f9;
      border-top: 1.2pt solid #000;
      border-bottom: 1.5pt solid #000;
      white-space: normal;
    }
    td {
      font-size: 12pt;
      padding: 6pt 5pt;
      line-height: 1.42;
      vertical-align: top;
      border-bottom: 0.75pt solid #94a3b8;
      word-break: break-word;
      color: #000;
    }
    .paper-k80 th {
      font-size: 10.5pt;
      font-weight: 800;
      padding: 4pt 3pt;
      background: #fff !important;
      color: #000 !important;
      border-top: 1pt solid #000;
      border-bottom: 1.2pt solid #000;
      white-space: normal;
    }
    .paper-k80 td {
      font-size: 10.5pt;
      font-weight: 600;
      padding: 4pt 3pt;
      color: #000 !important;
      border-bottom: 0.75pt solid #000;
    }
    .inv-item-top-row {
      break-after: avoid;
      page-break-after: avoid;
    }
    .inv-item-top-row td {
      border-bottom: none !important;
      padding-bottom: 1.5pt !important;
    }
    .inv-item-val-row td {
      border-top: none !important;
      padding-top: 1.5pt !important;
    }
    th.num, td.num {
      text-align: right;
      white-space: nowrap;
      font-variant-numeric: tabular-nums;
    }
    tr { break-inside: avoid; page-break-inside: avoid; }
    .inv-med-name {
      font-size: 13pt;
      font-weight: 700;
      color: #000 !important;
      line-height: 1.35;
    }
    .paper-k80 .inv-med-name { font-size: 10.5pt; font-weight: 700; }
    .inv-med-sub {
      font-size: 11pt;
      line-height: 1.35;
      color: #000 !important;
      margin-top: 2pt;
    }
    .paper-k80 .inv-med-sub { font-size: 9.2pt; font-weight: 600; }
    .inv-dosage-line {
      font-size: 11.5pt;
      line-height: 1.38;
      color: #000 !important;
      font-weight: 700;
      margin-top: 2pt;
    }
    .paper-k80 .inv-dosage-line { font-size: 9.8pt; font-weight: 700; }
    .inv-totals {
      margin-top: 10pt;
      text-align: right;
      font-size: 12.5pt;
      line-height: 1.65;
      color: #000 !important;
    }
    .paper-k80 .inv-totals { font-size: 10.5pt; font-weight: 600; }
    .inv-grand-total {
      font-size: 16pt;
      font-weight: 800;
      color: #000 !important;
      margin-top: 3pt;
    }
    .paper-k80 .inv-grand-total { font-size: 13pt; }
    .inv-footer {
      text-align: center;
      margin-top: 10pt;
      padding-top: 6pt;
      border-top: 1pt dashed #000;
      font-size: 11pt;
      line-height: 1.45;
      color: #000 !important;
      font-weight: 600;
    }
    .paper-k80 .inv-footer { font-size: 9.5pt; }
    .badge {
      display: inline-block;
      padding: 1pt 5pt;
      border: 0.75pt solid #000;
      border-radius: 3pt;
      font-size: 9.5pt;
      font-weight: 700;
    }
    code { font-family: Consolas, monospace; font-size: 10.5pt; }
    .barcode-sheet {
      display: grid;
      grid-template-columns: repeat(3, minmax(0, 1fr));
      gap: 4mm;
      width: 100%;
    }
    .barcode-sheet.cols-2 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .barcode-sticker {
      border: 1pt solid #000;
      border-radius: 3pt;
      padding: 3.5mm;
      text-align: center;
      display: flex;
      flex-direction: column;
      align-items: center;
      gap: 2pt;
      break-inside: avoid;
      page-break-inside: avoid;
      background: #fff;
    }
    .barcode-sticker .st-brand { font-size: 9.5pt; font-weight: 700; color: #000; line-height: 1.3; }
    .barcode-sticker .st-name { font-size: 11.5pt; font-weight: 700; color: #000; line-height: 1.3; word-break: break-word; }
    .barcode-sticker .st-svg-wrap { width: 100%; display: flex; justify-content: center; margin: 2pt 0; }
    .barcode-sticker .st-code { font-family: monospace; font-size: 10pt; letter-spacing: 1pt; color: #000; }
    .barcode-sticker .st-meta { font-size: 12pt; font-weight: 800; color: #000; }
    .barcode-sticker .st-lot { font-size: 9.5pt; color: #000; font-weight: 600; }
  `;

  const doc = iframe.contentWindow.document;
  doc.open();
  doc.write(
    `<!DOCTYPE html><html lang="vi"><head><meta charset="utf-8"><title>${esc(docTitle)}</title><style>${printCss}</style></head><body class="mode-${esc(mode)}"></body></html>`
  );
  doc.close();
  doc.body.appendChild(clone);

  const imgs = Array.from(doc.images || []);
  const waitImgs = imgs.map(
    (im) =>
      new Promise((resolve) => {
        if (im.complete) return resolve();
        im.addEventListener("load", resolve, { once: true });
        im.addEventListener("error", resolve, { once: true });
      })
  );
  let triggered = false;
  const trigger = () => {
    if (triggered) return;
    triggered = true;
    try {
      iframe.contentWindow.focus();
      iframe.contentWindow.print();
    } catch (e) {
      toast("Không mở được hộp thoại in, đang thử in trực tiếp...", "error");
      window.print();
    }
  };
  Promise.race([Promise.all(waitImgs), new Promise((r) => setTimeout(r, 1200))]).then(() => {
    requestAnimationFrame(() => setTimeout(trigger, 80));
  });
}

function printInvoiceModal() {
  const mode = document.getElementById("inv-paper-size")?.value === "a4" ? "a4" : "k80";
  printAreaInIframe("invoice-print-area", "Hóa đơn bán lẻ - ThơmCare", { mode });
}

function printImportDetailModal() {
  printAreaInIframe("import-detail-body", "Phiếu nhập kho - ThơmCare", { mode: "a4" });
}

function printBarcodeModal() {
  printAreaInIframe("barcode-print-area", "Tem mã vạch - ThơmCare", { mode: "barcode" });
}

function toggleInvoiceDosageEditor(saleItemId) {
  const box = document.getElementById(`inv-dosage-edit-${saleItemId}`);
  if (!box) return;
  box.hidden = !box.hidden;
  if (!box.hidden) {
    document.getElementById(`inv-dosage-inp-${saleItemId}`)?.focus();
  }
}

async function saveInvoiceItemDosage(orderId, saleItemId, overrideVal = null) {
  const inp = document.getElementById(`inv-dosage-inp-${saleItemId}`);
  const dosage = String(overrideVal !== null ? overrideVal : inp?.value || "").trim();
  try {
    const updatedOrder = await api(`/api/sales/${orderId}/dosage`, {
      method: "PUT",
      body: JSON.stringify({
        items: [{ sale_item_id: saleItemId, dosage_instruction: dosage }],
        save_default: true,
      }),
    });
    const editedItem = updatedOrder.items.find((x) => x.id === saleItemId);
    if (editedItem && dosage) {
      const mIdx = state.medicines.findIndex((m) => m.id === editedItem.medicine_id);
      if (mIdx >= 0) state.medicines[mIdx].dosage_guide = dosage;
    }
    state.currentPrintOrder = updatedOrder;
    const showDosChk = document.getElementById("inv-show-dosage-print");
    if (showDosChk && dosage) showDosChk.checked = true;
    const mode = _getPreferredPaperSize();
    _paintInvoiceHtml(updatedOrder, mode);
    toast(dosage ? "Đã lưu liều dùng lên bill & mặc định cho thuốc!" : "Đã xóa liều dùng trên dòng này.");
  } catch (err) {
    toast(err.message, "error");
  }
}

function _paintInvoiceHtml(order, mode) {
  const cfg = getStoreCfg();
  const bank = _getBankAccountByMethod(order.payment_method);
  const qrAmt = Number(order.debt_amount) > 0 && Number(order.paid_amount) === 0 ? Number(order.total_amount) : Number(order.debt_amount) > 0 ? Number(order.debt_amount) : Number(order.total_amount);
  const area = document.getElementById("invoice-print-area");
  if (!area) return;
  area.classList.toggle("paper-k80", mode === "k80");

  const showDosageOnBill = !!document.getElementById("inv-show-dosage-print")?.checked;
  const useShortMoney = mode === "k80";
  const rows = order.items
    .map(
      (it, idx) => {
        const hasDosage = Boolean(String(it.dosage_instruction || "").trim());
        const dosagePrintHtml =
          showDosageOnBill && hasDosage
            ? `<div class="inv-dosage-line">💊 <strong>Liều dùng:</strong> ${esc(it.dosage_instruction)} <button type="button" class="pos-quick-btn no-print" onclick="toggleInvoiceDosageEditor(${it.id})" title="Sửa liều dùng">✏️</button></div>`
            : "";
        return `
      <tr class="inv-item-top-row">
        <td colspan="3">
          <div class="inv-med-name">${idx + 1}. ${esc(it.medicine_name)}</div>
          <div class="inv-med-sub">Lô: ${esc(it.batch_no)}${it.batch_expiry_date ? ` · HSD: ${_fmtDateVN(it.batch_expiry_date)}` : ""}</div>
          ${dosagePrintHtml}
          <div class="inv-dosage-edit no-print" id="inv-dosage-edit-${it.id}" ${showDosageOnBill && !hasDosage ? "" : "hidden"}>
            <input type="text" id="inv-dosage-inp-${it.id}" list="pos-dosage-datalist" class="input"
                   style="flex:1;min-width:120px;padding:3px 6px;font-size:11.5px;background:#fff;"
                   placeholder="💊 Nhập liều dùng in lên bill..." value="${esc(it.dosage_instruction || "")}" />
            <select class="input" style="width:96px;padding:3px 4px;font-size:11px;background:#fff;"
                    onchange="if(this.value){ saveInvoiceItemDosage(${order.id}, ${it.id}, this.value); this.value=''; }">
              <option value="">⚡ Chọn nhanh</option>
              ${DOSAGE_PRESETS.map((p) => `<option value="${esc(p)}">${esc(p)}</option>`).join("")}
            </select>
            <button type="button" class="btn btn-primary btn-xs" onclick="saveInvoiceItemDosage(${order.id}, ${it.id})">💾 Lưu</button>
            <button type="button" class="btn btn-danger btn-xs" onclick="saveInvoiceItemDosage(${order.id}, ${it.id}, '')" title="Xóa bỏ liều dùng khỏi dòng này trên bill">✕ Bỏ liều</button>
          </div>
        </td>
      </tr>
      <tr class="inv-item-val-row">
        <td>
          <strong>${fmtNum(it.sale_qty ?? it.quantity)} ${esc(it.sale_unit || it.unit)}</strong>
          ${
            Number(it.conversion_divisor) > 1
              ? `<div class="inv-med-sub">(= ${fmtNum(it.quantity)} ${esc(it.unit)}, ÷${it.conversion_divisor})</div>`
              : Number(it.conversion_factor) > 1
              ? `<div class="inv-med-sub">(= ${fmtNum(it.quantity)} ${esc(it.unit)}, ×${it.conversion_factor})</div>`
              : ""
          }
        </td>
        <td class="num">${useShortMoney ? fmtDots(it.unit_price) : fmtMoney(it.unit_price)}</td>
        <td class="num"><strong>${useShortMoney ? fmtDots(it.subtotal) : fmtMoney(it.subtotal)}</strong></td>
      </tr>
    `;
      }
    )
    .join("");

  area.innerHTML = `
    <div class="inv-head">
      <h2>${esc(cfg.pharmacy_name.toUpperCase())}</h2>
      ${cfg.address ? `<div class="inv-meta-line">${esc(cfg.address)}</div>` : ""}
      <div class="inv-meta-line">Zalo CSKH &amp; Tư vấn Dược sĩ: <strong>${esc(cfg.hotline)}</strong></div>
      <div class="inv-title">HÓA ĐƠN BÁN LẺ &amp; TƯ VẤN SỬ DỤNG THUỐC</div>
    </div>
    <div class="inv-info-grid">
      <div>
        <div>Mã HĐ: <strong>${esc(order.code)}</strong> ${order.status === "cancelled" ? `<span class="badge badge-danger">Đã hủy</span>` : ""}</div>
        <div>Ngày giờ: <strong>${esc(order.sale_date)}</strong></div>
        <div>Dược sĩ bán: <strong>${esc(order.staff_name)}</strong></div>
      </div>
      <div>
        <div>Khách hàng: <strong>${esc(order.customer_name || "Khách lẻ")}</strong></div>
        <div>SĐT: <strong>${esc(order.customer_phone || "—")}</strong></div>
        <div>Thanh toán: <strong>${esc(order.payment_method)}</strong>${order.prescription_code ? ` · Rx: ${esc(order.prescription_code)}` : ""}</div>
      </div>
    </div>
    ${
      bank
        ? `<div style="margin-bottom:10px;padding:8px 10px;background:#f0f9ff;border:1px solid #bae6fd;border-radius:6px;font-size:13px;line-height:1.45;display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap;">
             <span>🏦 <strong>Thông tin chuyển khoản (${esc(bank.typeLabel)}):</strong>
             ${esc(bank.bankShort)} · STK <strong>${esc(bank.accountNo)}</strong> · Chủ TK: <strong>${esc(bank.accountName)}</strong></span>
             <button type="button" class="btn btn-primary btn-xs no-print" onclick="openBankQrModal('${esc(bank.key)}', ${Number(qrAmt) || 0}, '${esc("Thanh toan " + order.code)}')">🔍 Hiện mã QR</button>
           </div>`
        : ""
    }
    <table>
      <thead>
        <tr>
          <th style="width:32%;">Tên thuốc / SL</th>
          <th class="num" style="width:33%;">Đơn giá</th>
          <th class="num" style="width:35%;">Thành tiền</th>
        </tr>
      </thead>
      <tbody>${rows}</tbody>
    </table>
    <div class="inv-totals">
      <div>Tạm tính: ${fmtMoney(order.subtotal)}</div>
      ${order.discount_amount > 0 ? `<div>Giảm giá / Đổi điểm: -${fmtMoney(order.discount_amount)}</div>` : ""}
      <div class="inv-grand-total">Tổng thanh toán: ${fmtMoney(order.total_amount)}</div>
      ${Number(order.debt_amount) > 0 ? `<div style="color:#b45309;margin-top:4px;">Đã trả: ${fmtMoney(order.paid_amount)} · <strong>Còn nợ: ${fmtMoney(order.debt_amount)}</strong></div>` : ""}
      ${order.points_earned > 0 ? `<div class="muted" style="font-size:13px;">Điểm tích lũy cộng thêm: +${order.points_earned} điểm</div>` : ""}
    </div>
    ${order.note ? `<div style="margin-top:10px;padding:8px 10px;background:#f8fafc;border-radius:6px;font-size:13.5px;line-height:1.45;">📝 Ghi chú: ${esc(order.note)}</div>` : ""}
    <div class="inv-footer">
      ${esc(cfg.receipt_footer)} · Zalo tư vấn: <strong>${esc(cfg.hotline)}</strong>
    </div>
  `;
}

function renderInvoiceModal(order) {
  state.currentPrintOrder = order;
  document.getElementById("modal-print-title").textContent = "🧾 Hóa đơn bán lẻ & Hướng dẫn sử dụng thuốc";
  const showDosChk = document.getElementById("inv-show-dosage-print");
  if (showDosChk) showDosChk.checked = false;
  const mode = _getPreferredPaperSize();
  const sel = document.getElementById("inv-paper-size");
  if (sel) sel.value = mode;
  _paintInvoiceHtml(order, mode);
  openModal("modal-invoice");
}

function resetSaleHistoryFilter() {
  const qEl = document.getElementById("sale-hist-search");
  const sEl = document.getElementById("sale-hist-start");
  const eEl = document.getElementById("sale-hist-end");
  if (qEl) qEl.value = "";
  if (sEl) sEl.value = "";
  if (eEl) eEl.value = "";
  loadSaleHistory();
}

async function loadSaleHistory() {
  try {
    const q = (document.getElementById("sale-hist-search")?.value || "").trim();
    const start = document.getElementById("sale-hist-start")?.value || "";
    const end = document.getElementById("sale-hist-end")?.value || "";
    const params = new URLSearchParams();
    if (q) params.set("q", q);
    if (start) params.set("start", start);
    if (end) params.set("end", end);
    const qs = params.toString();
    const orders = await api(`/api/sales${qs ? `?${qs}` : ""}`);
    document.getElementById("sale-history-body").innerHTML = orders.length
      ? orders
          .map((o) => {
            const profit = o.total_amount - o.total_cost;
            const cancelled = o.status === "cancelled";
            return `<tr>
              <td><button type="button" class="link-code-btn" onclick="viewSaleInvoice(${o.id})" title="Xem chi tiết đơn ${esc(o.code)}">${esc(o.code)}</button></td>
              <td>${esc(o.sale_date)}</td>
              <td>
                <strong>${esc(o.customer_name || "Khách lẻ")}</strong>
                ${o.customer_phone ? `<div class="muted" style="font-size:11.5px;">${esc(o.customer_phone)}</div>` : ""}
              </td>
              <td class="muted" style="font-size:12px;max-width:240px;">${esc(o.items_summary || "—")}</td>
              <td>${esc(o.staff_name)}</td>
              <td>${esc(o.payment_method)}</td>
              <td class="num"><strong>${fmtMoney(o.total_amount)}</strong></td>
              <td class="num">${cancelled ? "—" : fmtCost(o.profit)}</td>
              <td><span class="badge ${cancelled ? "badge-danger" : "badge-ok"}">${cancelled ? "Đã hủy" : "Hoàn thành"}</span></td>
              <td class="row-gap wrap">
                <button class="btn btn-secondary btn-xs" onclick="viewSaleInvoice(${o.id})">In</button>
                ${cancelled ? "" : `<button class="btn btn-primary btn-xs" onclick="reorderToPos(${o.id})" title="Nạp lại thuốc từ đơn này vào quầy POS">🔁 Mua lại</button>`}
                ${cancelled || !hasPerm("cancel_order") ? "" : `<button class="btn btn-danger btn-xs" onclick="cancelOrder(${o.id}, '${esc(o.code)}')">Hủy</button>`}
              </td>
            </tr>`;
          })
          .join("")
      : `<tr><td colspan="10" class="empty-state">Không tìm thấy hóa đơn phù hợp điều kiện tìm kiếm.</td></tr>`;
  } catch (err) {
    toast(err.message, "error");
  }
}

async function viewCustomerOrders(custId) {
  try {
    const cust = state.customers.find((c) => Number(c.id) === Number(custId));
    const orders = await api(`/api/sales?customer_id=${encodeURIComponent(custId)}&limit=200`);
    const titleEl = document.getElementById("modal-cust-orders-title");
    titleEl.textContent = cust
      ? `📜 Đơn đã mua: ${cust.name} (${cust.phone})`
      : "📜 Lịch sử mua hàng của khách";

    const validOrders = orders.filter((o) => o.status !== "cancelled");
    const sumSpent = validOrders.reduce((s, o) => s + Number(o.total_amount || 0), 0);
    document.getElementById("cust-orders-summary").innerHTML =
      `Tổng <strong>${validOrders.length}</strong> đơn hoàn thành · Tổng chi tiêu: <strong>${fmtMoney(sumSpent)}</strong>` +
      (cust && cust.health_note ? ` · Lưu ý: <em>${esc(cust.health_note)}</em>` : "");

    document.getElementById("cust-orders-body").innerHTML = orders.length
      ? orders
          .map((o) => {
            const cancelled = o.status === "cancelled";
            return `<tr>
              <td><button type="button" class="link-code-btn" onclick="viewSaleInvoice(${o.id})">${esc(o.code)}</button></td>
              <td>${esc(o.sale_date)}</td>
              <td class="muted" style="font-size:12px;">${esc(o.items_summary || "—")}</td>
              <td class="num"><strong>${fmtMoney(o.total_amount)}</strong></td>
              <td><span class="badge ${cancelled ? "badge-danger" : "badge-ok"}">${cancelled ? "Đã hủy" : "Hoàn thành"}</span></td>
              <td class="row-gap">
                <button type="button" class="btn btn-secondary btn-xs" onclick="viewSaleInvoice(${o.id})">Xem</button>
                ${cancelled ? "" : `<button type="button" class="btn btn-primary btn-xs" onclick="reorderToPos(${o.id})">🔁 Mua lại</button>`}
              </td>
            </tr>`;
          })
          .join("")
      : `<tr><td colspan="6" class="empty-state">Khách hàng này chưa phát sinh đơn hàng nào.</td></tr>`;

    openModal("modal-cust-orders");
  } catch (err) {
    toast(err.message, "error");
  }
}

async function reorderToPos(orderId) {
  try {
    const order = await api(`/api/sales/${orderId}`);
    if (!state.medicines.length) {
      state.medicines = await api("/api/medicines");
    }
    const grouped = new Map();
    for (const it of order.items || []) {
      const factor = Number(it.conversion_factor) || 1;
      const divisor = Number(it.conversion_divisor) || 1;
      const sUnit = it.sale_unit || it.unit;
      const key = `${it.medicine_id}|${sUnit}|${factor}|${divisor}`;
      const cur = grouped.get(key);
      const q = Number(it.sale_qty ?? it.quantity) || 0;
      if (cur) {
        cur.sale_qty += q;
      } else {
        grouped.set(key, {
          medicine_id: it.medicine_id,
          sale_unit: sUnit,
          conversion_factor: factor,
          conversion_divisor: divisor,
          unit_price: Number(it.unit_price),
          sale_qty: q,
          dosage_instruction: it.dosage_instruction || "",
          medicine_name: it.medicine_name,
        });
      }
    }

    closeModal("modal-cust-orders");
    closeModal("modal-invoice");
    switchTab("pos");
    setPosSubTab("counter");
    if (state.cart.length > 0) {
      addPosOrderTab();
    }
    if (order.customer_id && !document.getElementById("pos-customer-select").value) {
      pickPosCustomer(order.customer_id);
    }

    let added = 0;
    const skipped = [];
    for (const row of grouped.values()) {
      const med = state.medicines.find((m) => m.id === row.medicine_id);
      if (!med || med.valid_stock <= 0) {
        skipped.push(row.medicine_name);
        continue;
      }
      const reqSaleQty = Math.max(1, Math.round(row.sale_qty));
      const usedBase = getCartBaseQtyForMed(med.id);
      const availBase = Math.max(0, med.valid_stock - usedBase);
      const maxSaleQty = Math.floor((availBase * row.conversion_divisor) / row.conversion_factor);
      const finalQty = Math.min(reqSaleQty, maxSaleQty);
      if (finalQty <= 0) {
        skipped.push(row.medicine_name);
        continue;
      }
      state.cart.push({
        medicine_id: med.id,
        sku: med.sku,
        name: med.name,
        unit: med.unit,
        base_unit: med.unit,
        base_sale_price: med.default_sale_price,
        import_unit: med.last_import_unit || "",
        med_conv_factor: Number(med.last_conversion_factor) || 1,
        sale_unit: row.sale_unit,
        conversion_factor: row.conversion_factor,
        conversion_divisor: row.conversion_divisor,
        unit_price: row.unit_price,
        quantity: finalQty,
        max_stock: med.valid_stock,
        dosage_instruction: row.dosage_instruction || med.dosage_guide || "",
      });
      added += 1;
    }
    renderCart();
    if (added > 0 && !skipped.length) {
      toast(`Đã nạp ${added} mặt hàng từ đơn ${order.code} vào quầy POS!`);
    } else if (added > 0 && skipped.length) {
      toast(`Đã nạp ${added} mặt hàng từ ${order.code} (hết tồn: ${skipped.join(", ")}).`, "error");
    } else {
      toast(`Các thuốc trong đơn ${order.code} hiện đã hết tồn khả dụng.`, "error");
    }
  } catch (err) {
    toast(err.message, "error");
  }
}

async function cancelOrder(id, code) {
  if (!confirm(`Xác nhận hủy hóa đơn ${code} và hoàn lại số lượng thuốc về kho?`)) return;
  try {
    await api(`/api/sales/${id}/cancel`, { method: "POST" });
    toast(`Đã hủy hóa đơn ${code} và hoàn tồn kho.`);
    loadSaleHistory();
    loadOverview();
  } catch (err) {
    toast(err.message, "error");
  }
}

/* ============================================================================
 * TAB 2: NHẬP HÀNG & KHO
 * ============================================================================ */
function setInvSubTab(sub) {
  document.querySelectorAll("[data-inv-sub]").forEach((b) => b.classList.toggle("active", b.dataset.invSub === sub));
  document.getElementById("inv-sub-stock").hidden = sub !== "stock";
  document.getElementById("inv-sub-reorder").hidden = sub !== "reorder";
  document.getElementById("inv-sub-create-import").hidden = sub !== "create-import";
  const opEl = document.getElementById("inv-sub-opening-stock");
  if (opEl) opEl.hidden = sub !== "opening-stock";
  document.getElementById("inv-sub-stocktake").hidden = sub !== "stocktake";
  document.getElementById("inv-sub-import-history").hidden = sub !== "import-history";
  if (sub === "opening-stock") {
    const dEl = document.getElementById("op-stock-date");
    if (dEl && !dEl.value) dEl.value = new Date().toISOString().slice(0, 10);
  }
  if (sub === "reorder") loadSmartReorder();
  if (sub === "import-history") loadImportHistory();
  if (sub === "create-import" && document.getElementById("imp-rows-body").children.length === 0) {
    addImportRow();
  }
  if (sub === "stocktake") {
    if (!document.getElementById("st-date").value) {
      document.getElementById("st-date").value = new Date().toISOString().slice(0, 10);
    }
    if (!state.stocktakeRows.length) initStocktakeSheet();
    loadStocktakeHistory();
  }
}

function downloadOpeningStockTemplate(includeExisting = false) {
  downloadFile(`/api/imports/opening-stock/template?existing=${includeExisting ? 1 : 0}`);
}

function clearOpeningStockPreview() {
  state.openingStockPreview = null;
  const fEl = document.getElementById("op-stock-file");
  if (fEl) fEl.value = "";
  const lbl = document.getElementById("op-stock-file-label");
  if (lbl) lbl.innerHTML = 'Chưa chọn file nào. Chị bấm <strong>Tải file Excel mẫu (.xlsx)</strong> ở góc trên để điền theo đúng cột mẫu rồi chọn file đẩy lên kiểm tra nhé!';
  const card = document.getElementById("op-stock-preview-card");
  if (card) card.hidden = true;
}

function _recalcOpeningStockPreviewSummary() {
  const rows = state.openingStockPreview?.rows || [];
  const validRows = rows.filter((x) => !x.errors?.length);
  const matchedExisting = validRows.filter((x) => x.matched_existing).length;
  const newNames = new Set(validRows.filter((x) => !x.matched_existing).map((x) => x.name.toLowerCase()));
  const totalBaseQty = validRows.reduce((acc, x) => acc + (Number(x.base_qty) || 0), 0);
  const totalVal = validRows.reduce((acc, x) => acc + (Number(x.line_value) || 0), 0);

  document.getElementById("op-kpi-total").textContent = String(rows.length);
  document.getElementById("op-kpi-matched").textContent = `${matchedExisting} khớp thuốc cũ · ${newNames.size} thuốc mới`;
  document.getElementById("op-kpi-valid").textContent = String(validRows.length);
  document.getElementById("op-kpi-errors").textContent = `${rows.length - validRows.length} dòng lỗi cần sửa`;
  document.getElementById("op-kpi-qty").textContent = fmtDots(totalBaseQty);
  document.getElementById("op-kpi-val").textContent = fmtMoney(totalVal);
  const commitBtn = document.getElementById("btn-commit-opening-stock");
  if (commitBtn) commitBtn.disabled = validRows.length === 0;
}

function renderOpeningStockPreview() {
  const rows = state.openingStockPreview?.rows || [];
  const card = document.getElementById("op-stock-preview-card");
  if (!card) return;
  card.hidden = !rows.length;
  _recalcOpeningStockPreviewSummary();
  const tbody = document.getElementById("op-stock-preview-body");
  if (!tbody) return;
  const shown = rows.slice(0, 200);
  const moreNote =
    rows.length > shown.length
      ? `<tr><td colspan="11" class="muted" style="text-align:center;padding:10px;">Đang xem trước 200 / ${rows.length} dòng đầu tiên (toàn bộ ${rows.length} dòng hợp lệ vẫn sẽ được nạp khi bấm Chốt nhập).</td></tr>`
      : "";
  tbody.innerHTML =
    shown
      .map((r, idx) => {
        const hasErr = r.errors && r.errors.length > 0;
        const hasWarn = r.warnings && r.warnings.length > 0;
        const statusBadge = hasErr
          ? `<span class="badge badge-danger">Lỗi</span>`
          : r.matched_existing
          ? `<span class="badge badge-ok">Khớp thuốc cũ</span>`
          : `<span class="badge badge-info">Tạo thuốc mới</span>`;
        const issues = [
          ...(r.errors || []).map((e) => `<div style="color:#dc2626;font-size:11px;">⛔ ${esc(e)}</div>`),
          ...(r.warnings || []).map((w) => `<div style="color:#b45309;font-size:11px;">⚠️ ${esc(w)}</div>`),
        ].join("");
        const ptypeMap = { rx: "Kê đơn (Rx)", otc: "Không kê đơn", tpcn: "TPCN", cosmetic: "Mỹ phẩm", supply: "Vật tư y tế" };
        const ptypeLbl = ptypeMap[r.product_type] || "Không kê đơn";
        return `
        <tr style="${hasErr ? "background:#fef2f2;" : hasWarn ? "background:#fffbeb;" : ""}">
          <td>#${r.row_num}</td>
          <td>${statusBadge}${issues}</td>
          <td>
            <strong>${esc(r.name || "—")}</strong>
            <div class="muted" style="font-size:11px;">${r.sku ? esc(r.sku) : "Tự sinh SKU"}${r.barcode ? ` · ${esc(r.barcode)}` : ""}</div>
          </td>
          <td>
            <div>${esc(r.category)}</div>
            <div class="muted" style="font-size:11px;">${ptypeLbl}</div>
          </td>
          <td>
            <strong>${esc(r.batch_no)}</strong>
            <div class="muted" style="font-size:11px;">HSD: ${esc(r.expiry_date || "—")}</div>
          </td>
          <td>
            <div>${esc(r.base_unit)}</div>
            <div class="muted" style="font-size:11px;">${r.conversion_factor > 1 ? `1 ${esc(r.import_unit)} = ${r.conversion_factor} ${esc(r.base_unit)}` : "Quy đổi 1"}</div>
          </td>
          <td class="num">
            <strong>${fmtQty(r.base_qty)}</strong>
            ${r.conversion_factor > 1 ? `<div class="muted" style="font-size:11px;">(${r.import_qty} ${esc(r.import_unit)})</div>` : ""}
          </td>
          <td class="num">${fmtMoney(r.base_import_price)}</td>
          <td class="num">${fmtMoney(r.sale_price)}</td>
          <td class="num"><strong>${fmtMoney(r.line_value)}</strong></td>
          <td><button type="button" class="btn btn-ghost btn-xs" onclick="removeOpeningStockPreviewRow(${idx})" title="Bỏ dòng này">✕</button></td>
        </tr>
      `;
      })
      .join("") + moreNote;
}

function removeOpeningStockPreviewRow(idx) {
  if (!state.openingStockPreview?.rows) return;
  state.openingStockPreview.rows.splice(idx, 1);
  renderOpeningStockPreview();
}

async function onOpeningStockFileSelected(event) {
  const file = event.target.files?.[0];
  if (!file) return;
  const lbl = document.getElementById("op-stock-file-label");
  if (lbl) lbl.textContent = `Đang đọc file "${file.name}"...`;

  const reader = new FileReader();
  reader.onload = async () => {
    try {
      const parsed = await api("/api/imports/opening-stock/parse", {
        method: "POST",
        body: JSON.stringify({
          filename: file.name,
          content_base64: reader.result,
        }),
      });
      state.openingStockPreview = parsed;
      if (lbl) {
        lbl.innerHTML = `✅ Đã đọc file <strong>${esc(parsed.filename)}</strong> (${parsed.summary.total_rows} dòng). Kiểm tra bảng bên dưới rồi bấm <strong>Chốt nhập Tồn đầu kỳ vào kho</strong>.`;
      }
      renderOpeningStockPreview();
    } catch (err) {
      if (lbl) lbl.textContent = `❌ ${err.message}`;
      toast(err.message, "error");
    } finally {
      event.target.value = "";
    }
  };
  reader.readAsDataURL(file);
}

async function commitOpeningStock() {
  const rows = state.openingStockPreview?.rows || [];
  if (!rows.length) {
    toast("Chưa có dữ liệu tồn đầu kỳ để nhập.", "error");
    return;
  }
  const skipErrors = !!document.getElementById("op-skip-errors")?.checked;
  const errRows = rows.filter((x) => x.errors && x.errors.length > 0);
  if (errRows.length && !skipErrors) {
    toast(`Còn ${errRows.length} dòng bị lỗi đỏ. Hãy bỏ dòng lỗi hoặc bật tùy chọn tự bỏ qua dòng lỗi!`, "error");
    return;
  }
  const validRows = rows.filter((x) => !x.errors || x.errors.length === 0);
  if (!validRows.length) {
    toast("Không có dòng hợp lệ nào để nhập kho.", "error");
    return;
  }

  const mode = document.getElementById("op-stock-mode")?.value || "add";
  if (mode === "reset_all") {
    const ok = window.confirm(
      "Xác nhận CHỐT MỚI TOÀN BỘ KHO?\nToàn bộ tồn kho cũ/mẫu hiện tại sẽ được đưa về 0 trước khi nạp lô tồn đầu kỳ từ file Excel!"
    );
    if (!ok) return;
  }

  const btn = document.getElementById("btn-commit-opening-stock");
  if (btn) btn.disabled = true;
  try {
    const res = await api("/api/imports/opening-stock/commit", {
      method: "POST",
      body: JSON.stringify({
        opening_date: document.getElementById("op-stock-date")?.value || new Date().toISOString().slice(0, 10),
        mode,
        note: document.getElementById("op-stock-note")?.value.trim() || "Nhập tồn đầu kỳ từ file Excel",
        staff_name: state.currentUser?.name || "Trần Thơm",
        items: validRows,
      }),
    });
    toast(
      `Đã lưu thành Phiếu nhập tồn đầu kỳ (${res.import_order.code}): ${res.batches_count} lô (${res.created_medicines} thuốc mới, ${res.matched_medicines} thuốc cũ)!`
    );
    clearOpeningStockPreview();
    await Promise.all([loadInventoryData(), loadPosData(), loadOverview(), loadImportHistory()]);
    setInvSubTab("import-history");
  } catch (err) {
    toast(err.message, "error");
  } finally {
    if (btn) btn.disabled = false;
  }
}

async function loadInventoryData() {
  try {
    const [meds, batches, suppliers, categories] = await Promise.all([
      api("/api/medicines"),
      api("/api/batches"),
      api("/api/suppliers"),
      api("/api/medicine-categories"),
      loadStaffOptions(),
    ]);
    state.medicines = meds;
    state.batches = batches;
    state.suppliers = suppliers;
    state.medicineCategories = categories || [];

    const supSel = document.getElementById("imp-supplier");
    supSel.innerHTML = suppliers.map((s) => `<option value="${s.id}">${esc(s.name)}</option>`).join("");
    const roSel = document.getElementById("ro-supplier");
    if (roSel) {
      const prevRo = roSel.value;
      roSel.innerHTML =
        suppliers.map((s) => `<option value="${s.id}">${esc(s.name)}</option>`).join("") +
        `<option value="">— Tất cả Nhà cung cấp —</option>`;
      if (prevRo !== "" && suppliers.some((s) => String(s.id) === String(prevRo))) {
        roSel.value = prevRo;
      } else if (suppliers.length) {
        roSel.value = String(suppliers[0].id);
      }
    }
    if (!document.getElementById("imp-date").value) {
      document.getElementById("imp-date").value = new Date().toISOString().slice(0, 10);
    }

    renderInventoryTables();
  } catch (err) {
    toast(err.message, "error");
  }
}

function fmtQty(v) {
  return Number(v || 0).toLocaleString("vi-VN", { maximumFractionDigits: 2 });
}

function toggleInvShowAll() {
  state.invShowAll = !state.invShowAll;
  renderInventoryTables();
}

function renderInventoryTables() {
  const q = (document.getElementById("inv-search").value || "").trim().toLowerCase();
  const f = document.getElementById("inv-stock-filter")?.value || "all";
  const meds = state.medicines.filter((m) => {
    const matchQ =
      !q ||
      m.name.toLowerCase().includes(q) ||
      m.sku.toLowerCase().includes(q) ||
      (m.barcode || "").toLowerCase().includes(q) ||
      (m.active_ingredient || "").toLowerCase().includes(q) ||
      (m.category || "").toLowerCase().includes(q);
    if (!matchQ) return false;
    const pt = ((m.product_type || (m.is_rx ? "rx" : "otc")) + "").toLowerCase();
    if (f === "pt_rx") return pt === "rx" || !!m.is_rx;
    if (f === "pt_otc") return pt === "otc" && !m.is_rx;
    if (f === "pt_tpcn") return pt === "tpcn";
    if (f === "pt_cosmetic") return pt === "cosmetic";
    if (f === "pt_supply") return pt === "supply";
    if (f === "in_stock") return Number(m.valid_stock || 0) > 0;
    if (f === "zero_cost") return Number(m.default_import_price || 0) <= 0;
    if (f === "zero_sale") return Number(m.default_sale_price || 0) <= 0;
    if (f === "out") return Number(m.valid_stock || 0) <= 0;
    return true;
  });

  const limit = state.invShowAll || q ? meds.length : 120;
  const shownMeds = meds.slice(0, limit);
  const canEdit = hasPerm("manage_import");
  const countLbl = document.getElementById("inv-count-label");
  if (countLbl) {
    countLbl.textContent = `Hiển thị ${shownMeds.length} / ${meds.length} mặt hàng${state.medicines.length !== meds.length ? ` (tổng kho ${state.medicines.length})` : ""}`;
  }
  const showAllBtn = document.getElementById("btn-inv-show-all");
  if (showAllBtn) {
    showAllBtn.hidden = meds.length <= 120 || !!q;
    showAllBtn.textContent = state.invShowAll ? "Thu gọn (120 dòng)" : `Xem tất cả (${meds.length})`;
  }

  document.getElementById("inv-medicines-body").innerHTML = shownMeds
    .map(
      (m) => `<tr>
        <td>
          <code>${esc(m.sku)}</code>
          <div class="muted" style="font-family:monospace;font-size:11px;">${esc(m.barcode || "")}</div>
        </td>
        <td>
          <strong>${esc(m.name)}</strong>
          <div class="muted">${esc(m.active_ingredient || "")}</div>
        </td>
        <td>${esc(m.category)}</td>
        <td>${renderProductTypeBadge(m, true)}</td>
        <td class="num"><strong>${fmtQty(m.valid_stock)}</strong> ${esc(m.unit)}</td>
        <td class="num">${m.min_stock}</td>
        <td class="num">${fmtCost(m.default_import_price)}</td>
        <td class="num">${fmtMoney(m.default_sale_price)}</td>
        <td>${m.nearest_expiry ? esc(m.nearest_expiry) : "—"}</td>
        <td><span class="badge ${m.stock_status === "ok" ? "badge-ok" : m.stock_status === "low" ? "badge-warn" : "badge-danger"}">
          ${m.stock_status === "ok" ? "Đủ hàng" : m.stock_status === "low" ? "Sắp hết" : "Hết hàng"}
        </span></td>
        <td class="row-gap">
          ${canEdit ? `<button class="btn btn-secondary btn-xs" onclick="openEditOpeningStockModal(${m.id})" title="Sửa tồn đầu & giá nhập">✏️ Sửa tồn &amp; giá</button>` : ""}
          <button class="btn btn-secondary btn-xs" onclick="openBarcodeModal(${m.id})">🏷️ Tem</button>
        </td>
      </tr>`
    )
    .join("");

  const batches = state.batches
    .filter(
      (b) =>
        b.quantity_remaining > 0 &&
        (!q ||
          b.medicine_name.toLowerCase().includes(q) ||
          b.sku.toLowerCase().includes(q) ||
          b.batch_no.toLowerCase().includes(q) ||
          (b.barcode || "").toLowerCase().includes(q))
    )
    .slice(0, limit);
  document.getElementById("inv-batches-body").innerHTML = batches
    .map(
      (b) => `<tr>
        <td><code>${esc(b.sku)}</code></td>
        <td><strong>${esc(b.medicine_name)}</strong></td>
        <td><code>${esc(b.batch_no)}</code></td>
        <td>${esc(b.expiry_date)}</td>
        <td class="num">${b.days_left}</td>
        <td class="num">${fmtQty(b.quantity_initial)}</td>
        <td class="num"><strong>${fmtQty(b.quantity_remaining)}</strong> ${esc(b.unit)}</td>
        <td class="num">${fmtCost(b.import_price)}</td>
        <td>${renderExpiryBadge(b.days_left)}</td>
        <td><button class="btn btn-secondary btn-xs" onclick="openBarcodeModal(${b.medicine_id}, ${b.id}, ${Math.min(12, Math.max(1, Math.round(b.quantity_remaining)))})">🏷️ In tem</button></td>
      </tr>`
    )
    .join("");
}

function openEditOpeningStockModal(medId) {
  const med = state.medicines.find((m) => m.id === medId);
  if (!med) return;
  document.getElementById("edit-os-id").value = String(med.id);
  document.getElementById("edit-os-name").value = med.name || "";
  document.getElementById("edit-os-sku").value = med.sku || "";
  document.getElementById("edit-os-barcode").value = med.barcode || "";
  document.getElementById("edit-os-unit").value = med.unit || "";
  const ptEl = document.getElementById("edit-os-product-type");
  if (ptEl) ptEl.value = (med.product_type || (med.is_rx ? "rx" : "otc")).toLowerCase();
  document.getElementById("edit-os-category").value = med.category || "Thuốc khác";
  document.getElementById("edit-os-min-stock").value = String(med.min_stock ?? 10);
  document.getElementById("edit-os-qty").value = String(Number(med.valid_stock || 0));
  document.getElementById("edit-os-import-price").value = fmtDots(Math.round(Number(med.default_import_price || 0)));
  document.getElementById("edit-os-sale-price").value = fmtDots(Math.round(Number(med.default_sale_price || 0)));
  document.getElementById("edit-os-expiry").value = med.nearest_expiry || "";
  const imgInput = document.getElementById("edit-os-image");
  if (imgInput) imgInput.value = med.image_url || "";
  openModal("modal-edit-opening-stock");
}

async function submitEditOpeningStock(e) {
  e.preventDefault();
  const medId = Number(document.getElementById("edit-os-id").value);
  const payload = {
    name: document.getElementById("edit-os-name").value.trim(),
    sku: document.getElementById("edit-os-sku").value.trim(),
    barcode: document.getElementById("edit-os-barcode").value.trim(),
    unit: document.getElementById("edit-os-unit").value.trim(),
    product_type: document.getElementById("edit-os-product-type")?.value || "otc",
    category: document.getElementById("edit-os-category").value.trim(),
    min_stock: Number(document.getElementById("edit-os-min-stock").value || 0),
    opening_qty: Number(document.getElementById("edit-os-qty").value || 0),
    import_price: parseMoney(document.getElementById("edit-os-import-price").value),
    sale_price: parseMoney(document.getElementById("edit-os-sale-price").value),
    expiry_date: document.getElementById("edit-os-expiry").value.trim(),
    image_url: document.getElementById("edit-os-image")?.value.trim() || "",
  };
  try {
    const updated = await api(`/api/medicines/${medId}/opening-stock`, {
      method: "PUT",
      body: JSON.stringify(payload),
    });
    toast(`Đã cập nhật ${updated.sku} — Tồn: ${fmtQty(updated.valid_stock)} ${updated.unit}, Giá nhập: ${fmtCost(updated.default_import_price)}`);
    closeModal("modal-edit-opening-stock");
    await Promise.all([loadInventoryData(), loadPosData(), loadOverview()]);
  } catch (err) {
    toast(err.message, "error");
  }
}

function previewPosQuickImg() {
  const url = (document.getElementById("pq-img-url").value || "").trim();
  const prev = document.getElementById("pq-img-preview");
  if (!prev) return;
  if (url) {
    prev.innerHTML = `<img src="${esc(url)}" alt="" onerror="this.parentElement.innerHTML=MED_PLACEHOLDER_SVG" />`;
  } else {
    prev.innerHTML = MED_PLACEHOLDER_SVG;
  }
}

function clearPosQuickImage() {
  document.getElementById("pq-img-url").value = "";
  previewPosQuickImg();
}

function openGoogleImgForQuickMed() {
  const nm = document.getElementById("pq-med-name").textContent || "";
  if (!nm || nm === "—") return;
  window.open(`https://www.google.com/search?tbm=isch&q=${encodeURIComponent(nm)}`, "_blank", "noopener");
}

async function autoFetchPosQuickImage() {
  const medId = Number(document.getElementById("pq-med-id").value);
  const btn = document.getElementById("pq-auto-img-btn");
  if (!medId || !btn) return;
  const orig = btn.textContent;
  btn.disabled = true;
  btn.textContent = "⏳ Đang tìm...";
  try {
    const res = await api(`/api/medicines/${medId}/auto-image`, { method: "POST", body: "{}" });
    if (res.found && res.image_url) {
      document.getElementById("pq-img-url").value = res.image_url;
      previewPosQuickImg();
      if (res.medicine) _applyQuickUpdatedMedToState(res.medicine);
      toast("Đã tìm thấy và cập nhật ảnh sản phẩm thực tế!");
    } else {
      toast("Chưa tìm được ảnh khớp chính xác cho mã này — chị dùng nút Tải ảnh hoặc Tìm Google nhé.", "error");
    }
  } catch (err) {
    toast(err.message, "error");
  } finally {
    btn.disabled = false;
    btn.textContent = orig;
  }
}

function onMedImageFilePick(inputEl, targetInputId, previewBoxId = "") {
  const file = inputEl.files && inputEl.files[0];
  if (!file) return;
  const reader = new FileReader();
  reader.onload = () => {
    const img = new Image();
    img.onload = () => {
      const maxDim = 220;
      const scale = Math.min(1, maxDim / Math.max(img.width || 1, img.height || 1));
      const w = Math.max(1, Math.round((img.width || maxDim) * scale));
      const h = Math.max(1, Math.round((img.height || maxDim) * scale));
      const canvas = document.createElement("canvas");
      canvas.width = w;
      canvas.height = h;
      const ctx = canvas.getContext("2d");
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, w, h);
      ctx.drawImage(img, 0, 0, w, h);
      const dataUrl = canvas.toDataURL("image/jpeg", 0.82);
      const tgt = document.getElementById(targetInputId);
      if (tgt) tgt.value = dataUrl;
      if (previewBoxId) previewPosQuickImg();
      toast("Đã nén & gắn ảnh sản phẩm. Bấm Lưu để ghi vào kho.");
    };
    img.onerror = () => toast("Không đọc được file ảnh này.", "error");
    img.src = String(reader.result || "");
  };
  reader.readAsDataURL(file);
  inputEl.value = "";
}

function openPosQuickMedModal(medId) {
  const med = state.medicines.find((m) => m.id === medId);
  if (!med) return;
  const canCost = hasPerm("view_cost_profit") && hasPerm("manage_import");
  const canSale = hasPerm("manage_import");
  document.getElementById("pq-med-id").value = String(med.id);
  document.getElementById("pq-med-name").textContent = med.name;
  document.getElementById("pq-med-meta").textContent = `${med.sku}${med.barcode ? ` · ${med.barcode}` : ""} · ĐVT: ${med.unit} · Tồn: ${fmtQty(med.valid_stock)}`;
  document.querySelectorAll(".pq-unit-lbl").forEach((el) => { el.textContent = med.unit || "ĐV"; });

  const impWrap = document.getElementById("pq-import-price-wrap");
  const saleWrap = document.getElementById("pq-sale-price-wrap");
  if (impWrap) impWrap.hidden = !canCost;
  if (saleWrap) saleWrap.hidden = !canSale;
  if (canCost) document.getElementById("pq-import-price").value = fmtDots(Math.round(Number(med.default_import_price || 0)));
  if (canSale) document.getElementById("pq-sale-price").value = fmtDots(Math.round(Number(med.default_sale_price || 0)));

  document.getElementById("pq-img-url").value = med.image_url || "";
  const pqDosage = document.getElementById("pq-dosage-guide");
  if (pqDosage) pqDosage.value = med.dosage_guide || "";
  previewPosQuickImg();
  openModal("modal-pos-quick-med");
}

function _applyQuickUpdatedMedToState(updated) {
  const idx = state.medicines.findIndex((m) => m.id === updated.id);
  const prevDosage = idx >= 0 ? String(state.medicines[idx].dosage_guide || "").trim() : "";
  if (idx >= 0) state.medicines[idx] = { ...state.medicines[idx], ...updated };
  state.cart.forEach((it) => {
    if (it.medicine_id === updated.id) {
      it.image_url = updated.image_url || "";
      it.base_sale_price = Number(updated.default_sale_price || 0);
      const factor = Number(it.conversion_factor) || 1;
      const divisor = Number(it.conversion_divisor) || 1;
      it.unit_price = Math.round((it.base_sale_price * factor) / divisor);
      const curItemDosage = String(it.dosage_instruction || "").trim();
      if (updated.dosage_guide !== undefined && (!curItemDosage || curItemDosage === prevDosage)) {
        it.dosage_instruction = updated.dosage_guide || "";
      }
    }
  });
  renderCart();
  renderPosCatalog();
  if (!document.getElementById("pos-search-dropdown")?.hidden) onPosSearchInput();
}

async function submitPosQuickMed(e) {
  e.preventDefault();
  const medId = Number(document.getElementById("pq-med-id").value);
  const canCost = hasPerm("view_cost_profit") && hasPerm("manage_import");
  const canSale = hasPerm("manage_import");
  const payload = {
    image_url: document.getElementById("pq-img-url").value.trim(),
    dosage_guide: (document.getElementById("pq-dosage-guide")?.value || "").trim(),
  };
  if (canCost) payload.import_price = parseMoney(document.getElementById("pq-import-price").value);
  if (canSale) payload.sale_price = parseMoney(document.getElementById("pq-sale-price").value);
  try {
    const updated = await api(`/api/medicines/${medId}/pos-quick`, {
      method: "PUT",
      body: JSON.stringify(payload),
    });
    _applyQuickUpdatedMedToState(updated);
    closeModal("modal-pos-quick-med");
    toast(`Đã lưu thông tin cho ${updated.name}`);
  } catch (err) {
    toast(err.message, "error");
  }
}

async function saveCartRowDefaultPrice(cartIdx) {
  const it = state.cart[cartIdx];
  if (!it) return;
  const factor = Number(it.conversion_factor) || 1;
  const divisor = Number(it.conversion_divisor) || 1;
  const basePrice = Math.round((Number(it.unit_price || 0) * divisor) / factor);
  try {
    const updated = await api(`/api/medicines/${it.medicine_id}/pos-quick`, {
      method: "PUT",
      body: JSON.stringify({ sale_price: basePrice }),
    });
    it.base_sale_price = Number(updated.default_sale_price || 0);
    const mIdx = state.medicines.findIndex((m) => m.id === updated.id);
    if (mIdx >= 0) state.medicines[mIdx] = { ...state.medicines[mIdx], ...updated };
    renderCart();
    toast(`Đã lưu giá bán mặc định: ${fmtMoney(updated.default_sale_price)}/${updated.unit}`);
  } catch (err) {
    toast(err.message, "error");
  }
}

const UNIT_OPTIONS = [
  "Hộp", "Vỉ", "Viên", "Gói", "Chai", "Lọ", "Tuýp", "Ống",
  "Thùng", "Lốc", "Hũ", "Cái", "Cuộn", "Miếng", "Bộ", "Túi",
];

function buildUnitOptions(selected, extraUnit = "") {
  const opts = [...UNIT_OPTIONS];
  if (extraUnit && !opts.includes(extraUnit)) opts.unshift(extraUnit);
  if (selected && !opts.includes(selected)) opts.unshift(selected);
  return opts
    .map((u) => `<option value="${esc(u)}" ${u === selected ? "selected" : ""}>${esc(u)}</option>`)
    .join("");
}

function addImportRow(prefill = null) {
  const tbody = document.getElementById("imp-rows-body");
  const tr = document.createElement("tr");
  const defaultExp = new Date(Date.now() + 365 * 86400000).toISOString().slice(0, 10);
  const matchedMed =
    (prefill && prefill.medicine_id && state.medicines.find((m) => m.id === prefill.medicine_id)) ||
    (prefill && prefill.medicine_name && state.medicines.find((m) => m.name.toLowerCase() === String(prefill.medicine_name).trim().toLowerCase())) ||
    null;
  const selectedMed = matchedMed || {
    id: 0,
    name: (prefill && prefill.medicine_name) || "",
    unit: (prefill && (prefill.base_unit || prefill.import_unit)) || "Hộp",
    import_unit: (prefill && prefill.import_unit) || "Hộp",
    conversion_factor: (prefill && prefill.conversion_factor) || 1,
    default_import_price: 0,
    default_sale_price: 0,
  };

  const impUnit = (prefill && prefill.import_unit) || selectedMed.import_unit || selectedMed.unit || "Hộp";
  const conv = Math.max(1, Number((prefill && prefill.conversion_factor) || selectedMed.conversion_factor) || 1);
  const impQty = (prefill && prefill.import_qty) || 10;
  const impUnitPrice =
    prefill && prefill.import_unit_price !== undefined
      ? prefill.import_unit_price
      : Math.round((Number(selectedMed.default_import_price) || 0) * conv);
  const discountPct = (prefill && prefill.discount_pct !== undefined) ? Number(prefill.discount_pct) : 0;
  const vatPct = (prefill && prefill.vat_pct !== undefined) ? Number(prefill.vat_pct) : 0;
  const salePrice =
    prefill && prefill.sale_price !== undefined ? prefill.sale_price : selectedMed.default_sale_price;
  const batchNo = (prefill && prefill.batch_no) || "";
  const expDate = (prefill && prefill.expiry_date) || defaultExp;

  const vatChoices = [0, 5, 8, 10];
  if (!vatChoices.includes(vatPct)) vatChoices.push(vatPct);
  vatChoices.sort((a, b) => a - b);
  const vatOpts = vatChoices
    .map((v) => `<option value="${v}" ${v === vatPct ? "selected" : ""}>${v}%</option>`)
    .join("");

  tr.innerHTML = `
    <td>
      <input type="hidden" class="imp-med" value="${selectedMed.id || ""}" />
      <div class="imp-med-combo">
        <input type="text" class="input imp-med-name" value="${esc(selectedMed.name || "")}"
               placeholder="Nhập hoặc chọn tên thuốc..."
               onfocus="openImportMedSuggest(this)"
               oninput="onImportMedNameInput(this)"
               autocomplete="off" />
        <button type="button" class="btn btn-ghost btn-xs" onclick="clearImportMedInput(this)" title="Xóa tên để nhập tên khác">✕</button>
        <button type="button" class="btn btn-ghost btn-xs" onclick="toggleImportMedSuggest(this)" title="Mở danh sách thuốc">▾</button>
      </div>
      <div class="muted imp-conv-hint" style="margin-top:3px;font-size:11.5px;"></div>
    </td>
    <td><input type="text" class="input imp-batch" placeholder="VD: LO-2611" value="${esc(batchNo)}" /></td>
    <td><input type="date" class="input imp-exp" value="${esc(expDate)}" /></td>
    <td>
      <div class="imp-unit-combo">
        <input type="text" class="input imp-unit" value="${esc(impUnit)}"
               placeholder="Hộp, Vỉ..."
               onfocus="openImportUnitSuggest(this, true)"
               oninput="onImportUnitChange(this); openImportUnitSuggest(this, false)"
               autocomplete="off" />
        <button type="button" class="btn btn-ghost btn-xs" onclick="clearImportUnitInput(this)" title="Xóa ĐV để nhập ĐV khác">✕</button>
        <button type="button" class="btn btn-ghost btn-xs" onclick="toggleImportUnitSuggest(this)" title="Chọn ĐV tính">▾</button>
      </div>
    </td>
    <td><input type="number" class="input imp-conv" value="${conv}" min="1" oninput="recalcImportTotals()" /></td>
    <td><input type="number" class="input imp-qty" value="${impQty}" min="1" oninput="recalcImportTotals()" /></td>
    <td><input type="text" inputmode="numeric" class="input input-num-sm imp-price" style="width:115px;" value="${fmtDots(impUnitPrice, true)}" oninput="formatMoneyInput(this); recalcImportTotals()" /></td>
    <td><input type="number" class="input imp-disc" value="${discountPct}" min="0" max="100" step="0.5" oninput="recalcImportTotals()" /></td>
    <td><select class="input imp-vat" onchange="recalcImportTotals()">${vatOpts}</select></td>
    <td><input type="text" inputmode="numeric" class="input input-num-sm imp-sale" style="width:115px;" value="${fmtDots(salePrice)}" oninput="formatMoneyInput(this)" /></td>
    <td><input type="text" inputmode="numeric" class="input input-num-sm imp-sub" style="width:125px;font-weight:700;" value="0" oninput="formatMoneyInput(this); onImportSubtotalInput(this)" /></td>
    <td><button type="button" class="btn btn-danger btn-xs" onclick="closeImportMedSuggest(); closeImportUnitSuggest(); this.closest('tr').remove(); recalcImportTotals()">✕</button></td>
  `;
  tbody.appendChild(tr);
  recalcImportTotals();
}

async function applyVatXmlContent(xmlText) {
  const includeVat = document.getElementById("imp-vat-incl").checked;
  const parsed = await api("/api/imports/parse-vat-xml", {
    method: "POST",
    body: JSON.stringify({ xml: xmlText, include_vat: false, auto_create: true }),
  });
  await loadInventoryData();

  if (parsed.matched_supplier_id) {
    document.getElementById("imp-supplier").value = String(parsed.matched_supplier_id);
  }
  document.getElementById("imp-invoice-no").value = parsed.invoice_no || "";
  if (parsed.invoice_date) {
    document.getElementById("imp-date").value = parsed.invoice_date;
  }
  document.getElementById("imp-note").value =
    `Đẩy từ hóa đơn VAT ${parsed.invoice_no || ""} (${parsed.seller?.name || "NCC"})`.trim();

  document.getElementById("imp-rows-body").innerHTML = "";
  parsed.items.forEach((it) => {
    addImportRow({
      medicine_id: it.matched_medicine_id,
      import_unit: it.import_unit,
      conversion_factor: it.conversion_factor,
      import_qty: it.import_qty,
      import_unit_price: it.unit_price_excl_vat,
      discount_pct: it.discount_pct || 0,
      vat_pct: includeVat ? it.vat_rate_pct : 0,
      sale_price: it.sale_price,
      batch_no: it.batch_no,
      expiry_date: it.expiry_date,
    });
  });

  const extra = parsed.auto_created_medicines?.length
    ? ` (đã tự tạo ${parsed.auto_created_medicines.length} thuốc mới vào danh mục)`
    : "";
  toast(`Đã đẩy ${parsed.items.length} dòng từ hóa đơn VAT ${parsed.invoice_no}${extra}!`);
}

async function onVatXmlFileSelected(event) {
  const file = event.target.files?.[0];
  if (!file) return;
  try {
    const text = await file.text();
    await applyVatXmlContent(text);
  } catch (err) {
    toast(err.message, "error");
  } finally {
    event.target.value = "";
  }
}

async function loadSampleVatXml() {
  try {
    const data = await api("/api/imports/sample-vat-xml");
    await applyVatXmlContent(data.xml);
  } catch (err) {
    toast(err.message, "error");
  }
}

async function lookupVatInvoice() {
  const invNo = (document.getElementById("imp-invoice-no").value || "").trim();
  if (!invNo) {
    toast("Vui lòng nhập số hóa đơn VAT cần tra cứu.", "error");
    return;
  }
  try {
    const d = await api(`/api/imports/lookup-invoice?invoice_no=${encodeURIComponent(invNo)}`);
    if (d.supplier_id) {
      document.getElementById("imp-supplier").value = String(d.supplier_id);
    }
    document.getElementById("imp-rows-body").innerHTML = "";
    d.items.forEach((it) => {
      addImportRow({
        medicine_id: it.medicine_id,
        import_unit: it.import_unit,
        conversion_factor: it.conversion_factor,
        import_qty: it.import_qty,
        import_unit_price: it.import_unit_price,
        discount_pct: it.discount_pct || 0,
        vat_pct: it.vat_pct || 0,
        sale_price: it.sale_price,
        batch_no: "",
      });
    });
    toast(`Đã đẩy ${d.items.length} mặt hàng từ hóa đơn ${d.invoice_no}. Vui lòng nhập Số lô & HSD mới!`);
  } catch (err) {
    toast(err.message, "error");
  }
}

let _activeImpMedInput = null;
let _activeImpUnitInput = null;

function _normViSearch(s) {
  return String(s || "")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/đ/g, "d")
    .replace(/Đ/g, "D")
    .toLowerCase()
    .trim();
}

function _positionImpPopover(pop, inputEl, minWidth = 180) {
  const rect = inputEl.getBoundingClientRect();
  const spaceBelow = window.innerHeight - rect.bottom;
  pop.style.left = `${Math.max(8, rect.left)}px`;
  pop.style.width = `${Math.max(minWidth, rect.width + 48)}px`;
  pop.hidden = false;
  if (spaceBelow < 230 && rect.top > 250) {
    pop.style.top = `${Math.max(8, rect.top - Math.min(260, pop.scrollHeight) - 4)}px`;
  } else {
    pop.style.top = `${rect.bottom + 4}px`;
  }
}

function closeImportMedSuggest() {
  const pop = document.getElementById("imp-med-suggest");
  if (pop) pop.hidden = true;
  _activeImpMedInput = null;
}

function closeImportUnitSuggest() {
  const pop = document.getElementById("imp-unit-suggest");
  if (pop) pop.hidden = true;
  _activeImpUnitInput = null;
}

function openImportMedSuggest(inputEl, showAll = false) {
  const pop = document.getElementById("imp-med-suggest");
  if (!pop || !inputEl) return;
  _activeImpMedInput = inputEl;
  const rawVal = (inputEl.value || "").trim();
  const q = showAll ? "" : _normViSearch(rawVal);
  const tr = inputEl.closest("tr");
  const curId = Number(tr?.querySelector(".imp-med")?.value) || 0;

  const matches = state.medicines
    .filter((m) => {
      if (!q) return true;
      return (
        _normViSearch(m.name).includes(q) ||
        _normViSearch(m.sku).includes(q) ||
        _normViSearch(m.barcode).includes(q) ||
        _normViSearch(m.active_ingredient).includes(q)
      );
    })
    .slice(0, 40);

  const exactMatch = state.medicines.find(
    (m) => m.name.trim().toLowerCase() === rawVal.toLowerCase() || m.sku.trim().toLowerCase() === rawVal.toLowerCase()
  );
  const customBanner =
    rawVal && !exactMatch
      ? `<div class="imp-med-opt" style="background:#f0fdf4;border:1px dashed #86efac;margin-bottom:4px;" onmousedown="event.preventDefault(); closeImportMedSuggest()">
           <span>✨ Nhập hàng mới: <strong>${esc(rawVal)}</strong></span>
           <span class="muted" style="font-size:11px;">Tự tạo khi lưu</span>
         </div>`
      : "";

  const rowsHtml = matches.length
    ? matches
        .map(
          (m) => `<div class="imp-med-opt ${m.id === curId ? "active" : ""}" onmousedown="event.preventDefault(); pickImportMedSuggestion(${m.id})">
            <div style="min-width:0;">
              <strong>${esc(m.name)}</strong>
              <div class="muted" style="font-size:11px;">${esc(m.sku)} · ĐVT: ${esc(m.unit)}</div>
            </div>
            <div class="muted" style="font-size:11.5px;white-space:nowrap;">${fmtMoney(m.default_import_price)}</div>
          </div>`
        )
        .join("")
    : `<div class="muted" style="padding:8px 10px;font-size:12px;">Không có sẵn trong danh mục — cứ gõ tên mới để tự thêm khi lưu phiếu!</div>`;

  pop.innerHTML = customBanner + rowsHtml;
  closeImportUnitSuggest();
  _positionImpPopover(pop, inputEl, 310);
}

function toggleImportMedSuggest(btn) {
  const tr = btn.closest("tr");
  const inp = tr?.querySelector(".imp-med-name");
  const pop = document.getElementById("imp-med-suggest");
  if (!inp || !pop) return;
  if (!pop.hidden && _activeImpMedInput === inp) {
    closeImportMedSuggest();
  } else {
    inp.focus();
    openImportMedSuggest(inp, true);
  }
}

function clearImportMedInput(btn) {
  const tr = btn.closest("tr");
  const idEl = tr?.querySelector(".imp-med");
  const inp = tr?.querySelector(".imp-med-name");
  if (idEl) idEl.value = "";
  if (inp) {
    inp.value = "";
    inp.focus();
    openImportMedSuggest(inp, true);
  }
  recalcImportTotals();
}

function onImportMedNameInput(inputEl) {
  const tr = inputEl.closest("tr");
  const idEl = tr?.querySelector(".imp-med");
  const val = (inputEl.value || "").trim().toLowerCase();
  const exact = val
    ? state.medicines.find((m) => m.name.trim().toLowerCase() === val || m.sku.trim().toLowerCase() === val)
    : null;
  if (idEl) idEl.value = exact ? String(exact.id) : "";
  if (exact) {
    _applyImportMedDefaults(tr, exact);
  }
  openImportMedSuggest(inputEl, false);
  recalcImportTotals();
}

function _applyImportMedDefaults(tr, med) {
  const impUnit = med.import_unit || med.unit;
  const conv = Math.max(1, Number(med.conversion_factor) || 1);
  tr.querySelector(".imp-unit").value = impUnit;
  tr.querySelector(".imp-conv").value = conv;
  tr.querySelector(".imp-price").value = fmtDots(Math.round((Number(med.default_import_price) || 0) * conv), true);
  tr.querySelector(".imp-sale").value = fmtDots(med.default_sale_price);
}

function pickImportMedSuggestion(medId) {
  const med = state.medicines.find((m) => m.id === Number(medId));
  if (!med || !_activeImpMedInput) return;
  const tr = _activeImpMedInput.closest("tr");
  if (!tr) return;
  tr.querySelector(".imp-med").value = String(med.id);
  _activeImpMedInput.value = med.name;
  _applyImportMedDefaults(tr, med);
  closeImportMedSuggest();
  recalcImportTotals();
}

function openImportUnitSuggest(inputEl, showAll = false) {
  const pop = document.getElementById("imp-unit-suggest");
  if (!pop || !inputEl) return;
  closeImportMedSuggest();
  _activeImpUnitInput = inputEl;
  const tr = inputEl.closest("tr");
  const medId = Number(tr?.querySelector(".imp-med")?.value) || 0;
  const med = state.medicines.find((m) => m.id === medId);

  const allUnits = [];
  const pushUnit = (u) => {
    const t = String(u || "").trim();
    if (t && !allUnits.some((x) => x.toLowerCase() === t.toLowerCase())) allUnits.push(t);
  };
  if (med) {
    pushUnit(med.import_unit);
    pushUnit(med.unit);
  }
  UNIT_OPTIONS.forEach(pushUnit);
  state.medicines.forEach((m) => {
    pushUnit(m.import_unit);
    pushUnit(m.unit);
  });

  const rawVal = (inputEl.value || "").trim();
  const q = showAll ? "" : _normViSearch(rawVal);
  const matches = allUnits.filter((u) => !q || _normViSearch(u).includes(q));
  const exact = allUnits.some((u) => u.toLowerCase() === rawVal.toLowerCase());

  const customBanner =
    rawVal && !exact
      ? `<div class="imp-med-opt" style="background:#f0fdf4;border:1px dashed #86efac;margin-bottom:4px;" onmousedown="event.preventDefault(); closeImportUnitSuggest()">
           <span>✨ ĐV mới: <strong>${esc(rawVal)}</strong></span>
         </div>`
      : "";
  const rowsHtml = matches
    .map(
      (u) => `<div class="imp-med-opt ${u.toLowerCase() === rawVal.toLowerCase() ? "active" : ""}" onmousedown="event.preventDefault(); pickImportUnitSuggestion('${esc(u)}')">
        <span><strong>${esc(u)}</strong></span>
        ${med && u === med.unit ? `<span class="muted" style="font-size:11px;">ĐV chuẩn</span>` : ""}
      </div>`
    )
    .join("");

  pop.innerHTML = customBanner + (rowsHtml || `<div class="muted" style="padding:6px 8px;font-size:12px;">Gõ tên ĐV mới bất kỳ.</div>`);
  _positionImpPopover(pop, inputEl, 180);
}

function toggleImportUnitSuggest(btn) {
  const tr = btn.closest("tr");
  const inp = tr?.querySelector(".imp-unit");
  const pop = document.getElementById("imp-unit-suggest");
  if (!inp || !pop) return;
  if (!pop.hidden && _activeImpUnitInput === inp) {
    closeImportUnitSuggest();
  } else {
    inp.focus();
    openImportUnitSuggest(inp, true);
  }
}

function clearImportUnitInput(btn) {
  const tr = btn.closest("tr");
  const inp = tr?.querySelector(".imp-unit");
  if (inp) {
    inp.value = "";
    inp.focus();
    openImportUnitSuggest(inp, true);
  }
  recalcImportTotals();
}

function pickImportUnitSuggestion(unitVal) {
  if (!_activeImpUnitInput) return;
  _activeImpUnitInput.value = unitVal;
  onImportUnitChange(_activeImpUnitInput);
  closeImportUnitSuggest();
}

document.addEventListener("mousedown", (e) => {
  const medPop = document.getElementById("imp-med-suggest");
  if (medPop && !medPop.hidden && !medPop.contains(e.target) && !e.target.closest(".imp-med-combo")) {
    closeImportMedSuggest();
  }
  const unitPop = document.getElementById("imp-unit-suggest");
  if (unitPop && !unitPop.hidden && !unitPop.contains(e.target) && !e.target.closest(".imp-unit-combo")) {
    closeImportUnitSuggest();
  }
});

function onImportMedSelect(sel) {
  const medId = Number(sel.value);
  const med = state.medicines.find((m) => m.id === medId);
  if (!med) return;
  const tr = sel.closest("tr");
  _applyImportMedDefaults(tr, med);
  recalcImportTotals();
}

function onImportUnitChange(el) {
  const tr = el.closest("tr");
  const medId = Number(tr.querySelector(".imp-med").value);
  const med = state.medicines.find((m) => m.id === medId);
  if (med && el.value.trim().toLowerCase() === String(med.unit || "").trim().toLowerCase()) {
    tr.querySelector(".imp-conv").value = 1;
  }
  recalcImportTotals();
}

function onOrderDiscTypeChange() {
  const type = document.getElementById("imp-order-disc-type").value;
  const el = document.getElementById("imp-order-disc-val");
  const val = parseMoney(el.value);
  el.value = type === "amount" ? fmtDots(val) : String(Math.min(100, val));
  recalcImportTotals();
}

function onOrderDiscInput(el) {
  if (document.getElementById("imp-order-disc-type").value === "amount") {
    formatMoneyInput(el);
  }
  recalcImportTotals();
}

function onImportSubtotalInput(inputEl) {
  const tr = inputEl.closest("tr");
  const sub = Math.max(0, parseMoney(inputEl.value));
  const qty = Number(tr.querySelector(".imp-qty").value) || 0;
  const discPct = Math.min(100, Math.max(0, Number(tr.querySelector(".imp-disc").value) || 0));
  const vatPct = Math.min(100, Math.max(0, Number(tr.querySelector(".imp-vat").value) || 0));
  const factor = qty * (1 - discPct / 100) * (1 + vatPct / 100);
  if (factor > 0) {
    const unitPrice = Math.round((sub / factor) * 100) / 100;
    tr.querySelector(".imp-price").value = fmtDots(unitPrice, true);
  }
  recalcImportTotals(tr);
}

function recalcImportTotals(skipSubTr = null) {
  let subtotal = 0;
  document.querySelectorAll("#imp-rows-body tr").forEach((tr) => {
    const medId = Number(tr.querySelector(".imp-med").value) || 0;
    const typedName = (tr.querySelector(".imp-med-name")?.value || "").trim();
    const impUnit = tr.querySelector(".imp-unit").value;
    const med = state.medicines.find((m) => m.id === medId) || { unit: impUnit || "ĐV", sku: "" };
    const conv = Math.max(1, Number(tr.querySelector(".imp-conv").value) || 1);
    const qty = Number(tr.querySelector(".imp-qty").value) || 0;
    const price = parseMoney(tr.querySelector(".imp-price").value);
    const discPct = Math.min(100, Math.max(0, Number(tr.querySelector(".imp-disc").value) || 0));
    const vatPct = Math.min(100, Math.max(0, Number(tr.querySelector(".imp-vat").value) || 0));

    let sub = 0;
    if (tr === skipSubTr) {
      sub = Math.max(0, parseMoney(tr.querySelector(".imp-sub").value));
    } else {
      const gross = qty * price;
      const afterDisc = gross * (1 - discPct / 100);
      sub = Math.round(afterDisc * (1 + vatPct / 100));
      tr.querySelector(".imp-sub").value = fmtDots(sub);
    }
    subtotal += sub;

    const baseQty = qty * conv;
    const baseCost = baseQty > 0 ? sub / baseQty : 0;
    const prefix = !medId && typedName ? `<span style="color:#059669;">✨ SP mới</span> · ` : med.sku ? `${esc(med.sku)} · ` : "";
    tr.querySelector(".imp-conv-hint").innerHTML =
      conv > 1 || impUnit !== med.unit || discPct > 0 || vatPct > 0
        ? `${prefix}Nhập kho: <strong>${baseQty} ${esc(med.unit)}</strong> (${fmtMoney(baseCost)}/${esc(med.unit)})`
        : `${prefix}Đơn vị chuẩn: ${esc(med.unit)}`;
  });

  const discType = document.getElementById("imp-order-disc-type").value;
  const discVal = Math.max(0, parseMoney(document.getElementById("imp-order-disc-val").value));
  const orderDiscAmt =
    discType === "percent"
      ? subtotal * (Math.min(100, discVal) / 100)
      : Math.min(subtotal, discVal);
  const grandTotal = Math.max(0, subtotal - orderDiscAmt);

  document.getElementById("imp-subtotal-amount").textContent = fmtMoney(subtotal);
  document.getElementById("imp-order-disc-preview").textContent = `-${fmtMoney(orderDiscAmt)}`;
  document.getElementById("imp-grand-total").textContent = fmtMoney(grandTotal);

  const payFull = document.getElementById("imp-pay-full");
  const paidEl = document.getElementById("imp-paid-amount");
  const debtHint = document.getElementById("imp-debt-hint");
  const debtPrev = document.getElementById("imp-debt-preview");
  if (payFull && paidEl) {
    if (payFull.checked) {
      paidEl.value = fmtDots(grandTotal);
      if (debtHint) debtHint.hidden = true;
    } else {
      const paidVal = Math.min(grandTotal, Math.max(0, parseMoney(paidEl.value)));
      const debt = Math.max(0, grandTotal - paidVal);
      if (debtHint && debtPrev) {
        debtHint.hidden = debt <= 0;
        debtPrev.textContent = fmtMoney(debt);
      }
    }
  }
}

function onImpPayFullToggle() {
  const payFull = document.getElementById("imp-pay-full");
  const paidEl = document.getElementById("imp-paid-amount");
  if (!payFull || !paidEl) return;
  paidEl.disabled = payFull.checked;
  if (!payFull.checked) {
    paidEl.value = "0";
    paidEl.focus();
  }
  recalcImportTotals();
}

async function submitImportOrder() {
  const rows = [...document.querySelectorAll("#imp-rows-body tr")];
  if (!rows.length) {
    toast("Vui lòng thêm ít nhất 1 dòng thuốc.", "error");
    return;
  }
  for (let i = 0; i < rows.length; i++) {
    const tr = rows[i];
    const medId = Number(tr.querySelector(".imp-med").value) || null;
    const medName = (tr.querySelector(".imp-med-name")?.value || "").trim();
    if (!medId && !medName) {
      toast(`Dòng ${i + 1}: Vui lòng chọn hoặc nhập tên thuốc/hàng hóa.`, "error");
      tr.querySelector(".imp-med-name")?.focus();
      return;
    }
  }
  const items = rows.map((tr) => ({
    medicine_id: Number(tr.querySelector(".imp-med").value) || null,
    medicine_name: (tr.querySelector(".imp-med-name")?.value || "").trim(),
    batch_no: tr.querySelector(".imp-batch").value.trim(),
    expiry_date: tr.querySelector(".imp-exp").value,
    import_unit: tr.querySelector(".imp-unit").value.trim() || "Hộp",
    conversion_factor: Math.max(1, Number(tr.querySelector(".imp-conv").value) || 1),
    import_qty: Number(tr.querySelector(".imp-qty").value),
    import_unit_price: parseMoney(tr.querySelector(".imp-price").value),
    discount_pct: Math.min(100, Math.max(0, Number(tr.querySelector(".imp-disc").value) || 0)),
    vat_pct: Math.min(100, Math.max(0, Number(tr.querySelector(".imp-vat").value) || 0)),
    sale_price: parseMoney(tr.querySelector(".imp-sale").value),
  }));

  const payload = {
    supplier_id: Number(document.getElementById("imp-supplier").value) || null,
    invoice_no: document.getElementById("imp-invoice-no").value,
    import_date: document.getElementById("imp-date").value,
    staff_name: document.getElementById("imp-staff").value,
    note: document.getElementById("imp-note").value,
    discount_type: document.getElementById("imp-order-disc-type").value,
    discount_value: Math.max(0, parseMoney(document.getElementById("imp-order-disc-val").value)),
    paid_amount: document.getElementById("imp-pay-full")?.checked
      ? null
      : Math.max(0, parseMoney(document.getElementById("imp-paid-amount")?.value)),
    reorder_order_id: state.pendingReorderImportId || null,
    items,
  };

  try {
    const created = await api("/api/imports", { method: "POST", body: JSON.stringify(payload) });
    toast(`Đã lưu phiếu nhập ${created.code} (${fmtMoney(created.total_amount)})!`);
    clearPendingReorderLink();
    document.getElementById("imp-rows-body").innerHTML = "";
    document.getElementById("imp-invoice-no").value = "";
    document.getElementById("imp-note").value = "";
    document.getElementById("imp-order-disc-val").value = 0;
    const payFull = document.getElementById("imp-pay-full");
    if (payFull) {
      payFull.checked = true;
      onImpPayFullToggle();
    }
    recalcImportTotals();
    await loadInventoryData();
    setInvSubTab("stock");
    loadOverview();
    openBarcodeModalForImport(created);
  } catch (err) {
    toast(err.message, "error");
  }
}

async function loadImportHistory() {
  try {
    const list = await api("/api/imports");
    document.getElementById("imp-history-body").innerHTML = list
      .map((io) => {
        const isOpening = !!io.is_opening_stock || String(io.code || "").startsWith("TDK-") || io.invoice_no === "TON-DAU-KY";
        return `<tr>
          <td>
            <strong>${esc(io.code)}</strong>
            ${isOpening ? `<div style="margin-top:3px;"><span class="badge badge-info">📊 Phiếu tồn đầu kỳ</span></div>` : ""}
          </td>
          <td>${esc(io.import_date)}</td>
          <td>
            <div>${esc(io.supplier_name)}</div>
            ${io.note ? `<div class="muted" style="font-size:11px;max-width:260px;">${esc(io.note)}</div>` : ""}
          </td>
          <td>${esc(io.invoice_no || "—")}</td>
          <td>${esc(io.staff_name)}</td>
          <td class="num">${io.item_count}</td>
          <td class="num">${fmtQty(io.total_qty)}</td>
          <td class="num"><strong>${fmtMoney(io.total_amount)}</strong></td>
          <td class="row-gap">
            <button class="btn btn-secondary btn-xs" onclick="viewImportDetail(${io.id})">Chi tiết</button>
            <button class="btn btn-primary btn-xs" onclick="printImportOrderBarcodes(${io.id})">🏷️ In tem</button>
          </td>
        </tr>`;
      })
      .join("");
  } catch (err) {
    toast(err.message, "error");
  }
}

async function viewImportDetail(id) {
  try {
    const d = await api(`/api/imports/${id}`);
    const isOpening = !!d.is_opening_stock || String(d.code || "").startsWith("TDK-") || d.invoice_no === "TON-DAU-KY";
    const items = d.items || [];
    const shownItems = items.slice(0, 250);
    const moreNotice =
      items.length > shownItems.length
        ? `<tr><td colspan="7" class="muted" style="text-align:center;padding:8px;">Đang hiển thị ${shownItems.length} / ${items.length} mặt hàng (để xem toàn bộ hãy bấm <strong>📥 Xuất Excel Tồn kho</strong> hoặc <strong>📊 Xuất Excel Toàn bộ</strong>).</td></tr>`
        : "";
    const cfg = getStoreCfg();
    document.getElementById("import-detail-body").innerHTML = `
      <div class="inv-head">
        <h2>${esc(cfg.pharmacy_name.toUpperCase())}</h2>
        <div class="inv-meta-line">Zalo CSKH: <strong>${esc(cfg.hotline)}</strong></div>
        <div class="inv-title">${isOpening ? "PHIẾU NHẬP TỒN ĐẦU KỲ" : "PHIẾU NHẬP KHO HÀNG HÓA"}</div>
      </div>
      <div class="inv-info-grid">
        <div>
          <div><strong>Mã phiếu:</strong> ${esc(d.code)} ${isOpening ? `<span class="badge badge-info">📊 Tồn đầu kỳ (không ghi chi Sổ quỹ)</span>` : ""}</div>
          <div><strong>Nguồn / NCC:</strong> ${esc(d.supplier_name)}</div>
        </div>
        <div>
          <div><strong>Ngày nhập:</strong> ${esc(d.import_date)}</div>
          <div><strong>Hóa đơn:</strong> ${esc(d.invoice_no || "—")}</div>
        </div>
      </div>
      <table>
        <thead><tr><th>Thuốc</th><th>Số lô &amp; HSD</th><th class="num">SL</th><th class="num">Giá nhập</th><th class="num">CK</th><th class="num">VAT</th><th class="num">Thành tiền</th></tr></thead>
        <tbody>
          ${shownItems
            .map(
              (it) => `<tr>
                <td><div class="inv-med-name">${esc(it.medicine_name)}</div></td>
                <td><code>${esc(it.batch_no)}</code><div class="inv-med-sub">${esc(it.expiry_date)}</div></td>
                <td class="num">
                  <strong>${fmtQty(it.import_qty)} ${esc(it.import_unit)}</strong>
                  ${it.conversion_factor > 1 ? `<div class="inv-med-sub">(= ${fmtQty(it.quantity)} ${esc(it.unit)})</div>` : ""}
                </td>
                <td class="num">${fmtMoney(it.import_unit_price)}/${esc(it.import_unit)}</td>
                <td class="num">${it.discount_pct || 0}%</td>
                <td class="num">${it.vat_pct || 0}%</td>
                <td class="num"><strong>${fmtMoney(it.subtotal)}</strong></td>
              </tr>`
            )
            .join("")}${moreNotice}
        </tbody>
      </table>
      <div class="inv-totals">
        ${d.discount_amount > 0 ? `<div>Tạm tính: ${fmtMoney(d.subtotal_amount || d.total_amount + d.discount_amount)}</div><div>Chiết khấu tổng đơn: -${fmtMoney(d.discount_amount)}</div>` : ""}
        <div class="inv-grand-total">Tổng giá trị nhập: ${fmtMoney(d.total_amount)}</div>
      </div>
      <div style="margin-top:12px;text-align:right;" class="no-print">
        <button class="btn btn-primary btn-sm" onclick="printImportOrderBarcodes(${d.id})">🏷️ In tem mã vạch phiếu nhập</button>
      </div>
    `;
    openModal("modal-import-detail");
  } catch (err) {
    toast(err.message, "error");
  }
}

/* ============================================================================
 * CODE 128B BARCODE SVG GENERATOR & LABEL PRINTING
 * ============================================================================ */
const CODE128_PATTERNS = [
  "212222","222122","222221","121223","121322","131222","122213","122312","132212","221213",
  "221312","231212","112232","122132","122231","113222","123122","123221","223211","221132",
  "221231","213212","223112","312131","311222","321122","321221","312212","322112","322211",
  "212123","212321","232121","111323","131123","131321","112313","132113","132311","211313",
  "231113","231311","112133","112331","132131","113123","113321","133121","313121","211331",
  "231131","213113","213311","213131","311123","311321","331121","312113","312311","332111",
  "314111","221411","431111","111224","111422","121124","121421","141122","141221","112214",
  "112412","122114","122411","142112","142211","241211","221114","413111","241112","134111",
  "111242","121142","121241","114212","124112","124211","411212","421112","421211","212141",
  "214121","412121","111143","111341","131141","114113","114311","411113","411311","113141",
  "114131","311141","411131","211412","211214","211232","2331112",
];

function renderBarcodeSvg(text, height = 36) {
  const clean = String(text || "000000").replace(/[^\x20-\x7e]/g, "?");
  const codes = [104]; // Start Code B
  let checksum = 104;
  for (let i = 0; i < clean.length; i++) {
    const val = clean.charCodeAt(i) - 32;
    codes.push(val);
    checksum += val * (i + 1);
  }
  codes.push(checksum % 103);
  codes.push(106); // Stop

  let x = 8; // Quiet zone
  const rects = [];
  for (const c of codes) {
    const pat = CODE128_PATTERNS[c] || CODE128_PATTERNS[0];
    for (let j = 0; j < pat.length; j++) {
      const w = Number(pat[j]);
      if (j % 2 === 0) {
        rects.push(`<rect x="${x}" y="0" width="${w}" height="${height}" fill="#0f172a"/>`);
      }
      x += w;
    }
  }
  const totalW = x + 8;
  return `<svg viewBox="0 0 ${totalW} ${height}" width="100%" height="${height}" shape-rendering="crispEdges" style="max-width:190px;display:block;">${rects.join("")}</svg>`;
}

function _populateBarcodeAddSelect() {
  const sel = document.getElementById("bc-add-med");
  sel.innerHTML = state.medicines
    .map((m) => `<option value="${m.id}">${esc(m.sku)} - ${esc(m.name)} (${fmtMoney(m.default_sale_price)})</option>`)
    .join("");
}

function openBarcodeModal(medId = null, batchId = null, qty = 6) {
  _populateBarcodeAddSelect();
  const targetMed =
    (medId && state.medicines.find((m) => m.id === medId)) || state.medicines[0];
  state.barcodeItems = [];
  if (targetMed) {
    const batch =
      (batchId && state.batches.find((b) => b.id === batchId)) ||
      state.batches.find((b) => b.medicine_id === targetMed.id && b.quantity_remaining > 0) ||
      null;
    state.barcodeItems.push({
      medicine_id: targetMed.id,
      batch_id: batch ? batch.id : null,
      sku: targetMed.sku,
      barcode: targetMed.barcode || targetMed.sku,
      name: targetMed.name,
      unit: targetMed.unit,
      import_price: batch ? batch.import_price : targetMed.default_import_price,
      sale_price: targetMed.default_sale_price,
      default_qty: qty,
      qty,
      batch_no: batch ? batch.batch_no : "",
      expiry_date: batch ? batch.expiry_date : "",
    });
  }
  document.getElementById("bc-modal-title").textContent = "🏷️ In tem mã vạch & Tùy chỉnh giá bán";
  renderBarcodeEditorTable();
  openModal("modal-barcode");
}

function openBarcodeModalForImport(d) {
  _populateBarcodeAddSelect();
  document.getElementById("bc-modal-title").textContent = `🏷️ Tùy chỉnh giá & In tem phiếu nhập ${d.code}`;
  const isLargeImport = (d.items || []).length > 30;
  const sourceItems = isLargeImport ? (d.items || []).slice(0, 60) : (d.items || []);
  state.barcodeItems = sourceItems.map((it) => ({
    medicine_id: it.medicine_id,
    batch_id: it.batch_id,
    sku: it.sku,
    barcode: it.barcode || it.sku,
    name: it.medicine_name,
    unit: it.unit,
    import_price: it.import_price,
    sale_price: it.sale_price,
    default_qty: isLargeImport ? 1 : it.quantity,
    qty: isLargeImport ? 1 : Math.min(20, Math.max(1, Number(it.quantity) || 1)),
    batch_no: it.batch_no,
    expiry_date: it.expiry_date,
  }));
  if (isLargeImport) {
    toast(`Phiếu lớn (${d.items.length} mã): đang nạp sẵn 60 mã đầu (mỗi mã 1 tem) để tránh đơ máy; chị có thể thêm mã khác ở ô trên.`);
  }
  renderBarcodeEditorTable();
  openModal("modal-barcode");
}

function addBarcodeItemFromSelect() {
  const medId = Number(document.getElementById("bc-add-med").value);
  const med = state.medicines.find((m) => m.id === medId);
  if (!med) return;
  const batch = state.batches.find((b) => b.medicine_id === med.id && b.quantity_remaining > 0) || null;
  state.barcodeItems.push({
    medicine_id: med.id,
    batch_id: batch ? batch.id : null,
    sku: med.sku,
    barcode: med.barcode || med.sku,
    name: med.name,
    unit: med.unit,
    import_price: batch ? batch.import_price : med.default_import_price,
    sale_price: med.default_sale_price,
    default_qty: 6,
    qty: 6,
    batch_no: batch ? batch.batch_no : "",
    expiry_date: batch ? batch.expiry_date : "",
  });
  renderBarcodeEditorTable();
}

function renderBarcodeEditorTable() {
  const tbody = document.getElementById("bc-rows-body");
  tbody.innerHTML = state.barcodeItems.length
    ? state.barcodeItems
        .map(
          (it, idx) => `
          <tr>
            <td>
              <strong>${esc(it.name)}</strong>
              <div class="muted">${esc(it.sku)} · ${esc(it.barcode)}${it.batch_no ? ` · Lô: ${esc(it.batch_no)}` : ""}</div>
            </td>
            <td class="num">${hasPerm("view_cost_profit") && it.import_price !== null && it.import_price !== undefined ? `${fmtMoney(it.import_price)}/${esc(it.unit)}` : `<span class="muted">🔒 Ẩn</span>`}</td>
            <td>
              <input type="text" inputmode="numeric" class="input input-num-sm" style="width:120px;"
                     value="${fmtDots(it.sale_price)}" oninput="formatMoneyInput(this); onBarcodeRowPrice(${idx}, this.value)" />
            </td>
            <td>
              <input type="number" class="input input-num-sm" style="width:90px;" min="0" max="200"
                     value="${it.qty}" oninput="onBarcodeRowQty(${idx}, this.value)" />
            </td>
            <td>
              <button type="button" class="btn btn-danger btn-xs" onclick="removeBarcodeRow(${idx})">✕</button>
            </td>
          </tr>
        `
        )
        .join("")
    : `<tr><td colspan="5" class="empty-state">Chưa có sản phẩm nào. Chọn thuốc ở trên để thêm vào danh sách in.</td></tr>`;
  renderBarcodePreview();
}

function onBarcodeRowPrice(idx, val) {
  if (!state.barcodeItems[idx]) return;
  state.barcodeItems[idx].sale_price = Math.max(0, parseMoney(val));
  renderBarcodePreview();
}

function onBarcodeRowQty(idx, val) {
  if (!state.barcodeItems[idx]) return;
  state.barcodeItems[idx].qty = Math.min(200, Math.max(0, parseInt(val, 10) || 0));
  renderBarcodePreview();
}

function removeBarcodeRow(idx) {
  state.barcodeItems.splice(idx, 1);
  renderBarcodeEditorTable();
}

function setAllBarcodeQty(n) {
  state.barcodeItems.forEach((it) => {
    it.qty = n;
  });
  renderBarcodeEditorTable();
}

function restoreAllBarcodeQty() {
  state.barcodeItems.forEach((it) => {
    it.qty = it.default_qty || 1;
  });
  renderBarcodeEditorTable();
}

function renderBarcodePreview() {
  const showPrice = document.getElementById("bc-show-price").checked;
  const showLot = document.getElementById("bc-show-lot").checked;
  const cols = document.getElementById("bc-cols").value;

  let totalStickers = 0;
  let renderedCount = 0;
  const MAX_RENDER = 180;
  const htmlParts = [];
  for (const it of state.barcodeItems) {
    const qty = Math.min(200, Math.max(0, Number(it.qty) || 0));
    if (qty <= 0) continue;
    totalStickers += qty;
    if (renderedCount >= MAX_RENDER) continue;
    const drawQty = Math.min(qty, MAX_RENDER - renderedCount);
    renderedCount += drawQty;
    const svg = renderBarcodeSvg(it.barcode || it.sku, 44);
    const sticker = `
      <div class="barcode-sticker">
        <div class="st-brand">${esc(getStoreCfg().pharmacy_name.toUpperCase())} · ${esc(it.sku)}</div>
        <div class="st-name">${esc(it.name)}</div>
        <div class="st-svg-wrap">${svg}</div>
        <div class="st-code">${esc(it.barcode || it.sku)}</div>
        ${showPrice ? `<div class="st-meta">${fmtMoney(it.sale_price)} / ${esc(it.unit)}</div>` : ""}
        ${showLot && it.batch_no ? `<div class="st-lot">Lô: ${esc(it.batch_no)} · HSD: ${esc(it.expiry_date)}</div>` : ""}
      </div>
    `;
    htmlParts.push(sticker.repeat(drawQty));
  }
  if (totalStickers > MAX_RENDER) {
    htmlParts.push(
      `<div class="muted no-print" style="grid-column:1/-1;text-align:center;padding:8px;">Đang hiển thị ${MAX_RENDER} / ${totalStickers} tem đầu để trang in mượt mà không bị chồng nét.</div>`
    );
  }

  document.getElementById("bc-total-count").textContent = totalStickers;
  const area = document.getElementById("barcode-print-area");
  area.className = `barcode-sheet ${cols === "2" ? "cols-2" : ""}`;
  area.innerHTML = htmlParts.length
    ? htmlParts.join("")
    : `<div class="empty-state" style="grid-column:1/-1;">Chưa có tem nào để in (Số lượng tem = 0).</div>`;
}

async function saveBarcodePrices() {
  if (!state.barcodeItems.length) {
    toast("Không có sản phẩm nào để cập nhật giá.", "error");
    return;
  }
  try {
    const res = await api("/api/medicines/prices", {
      method: "POST",
      body: JSON.stringify({
        items: state.barcodeItems.map((it) => ({
          medicine_id: it.medicine_id,
          batch_id: it.batch_id,
          sale_price: it.sale_price,
        })),
      }),
    });
    toast(`Đã lưu giá bán mới cho ${res.updated} sản phẩm!`);
    await loadInventoryData();
    if (state.activeTab === "pos") loadPosData();
  } catch (err) {
    toast(err.message, "error");
  }
}

async function printImportOrderBarcodes(orderId) {
  try {
    const d = await api(`/api/imports/${orderId}`);
    closeModal("modal-import-detail");
    openBarcodeModalForImport(d);
  } catch (err) {
    toast(err.message, "error");
  }
}

/* Stocktake (Kiểm kê kho) */
async function initStocktakeSheet() {
  try {
    const batches = await api("/api/batches?available=true");
    state.batches = batches;
    state.stocktakeRows = batches.map((b) => ({
      batch_id: b.id,
      sku: b.sku,
      medicine_name: b.medicine_name,
      unit: b.unit,
      batch_no: b.batch_no,
      expiry_date: b.expiry_date,
      system_qty: b.quantity_remaining,
      actual_qty: b.quantity_remaining,
      import_price: b.import_price,
      reason: "",
    }));
    renderStocktakeRows();
  } catch (err) {
    toast(err.message, "error");
  }
}

function updateStocktakeSummary() {
  let diffCount = 0;
  let diffVal = 0;
  state.stocktakeRows.forEach((r) => {
    const diff = r.actual_qty - r.system_qty;
    if (diff !== 0) {
      diffCount += 1;
      diffVal += diff * r.import_price;
    }
  });
  const sign = diffVal > 0 ? "+" : "";
  document.getElementById("st-summary-pill").textContent =
    `${state.stocktakeRows.length} lô · ${diffCount} lô lệch · ${sign}${fmtMoney(diffVal)}`;
}

function renderStocktakeRows() {
  const q = (document.getElementById("st-search").value || "").trim().toLowerCase();
  const onlyDiff = document.getElementById("st-only-diff").checked;

  const filtered = state.stocktakeRows.filter((r) => {
    const diff = r.actual_qty - r.system_qty;
    if (onlyDiff && diff === 0) return false;
    if (!q) return true;
    return (
      r.medicine_name.toLowerCase().includes(q) ||
      r.sku.toLowerCase().includes(q) ||
      r.batch_no.toLowerCase().includes(q)
    );
  });

  const tbody = document.getElementById("st-rows-body");
  const shown = filtered.slice(0, q || onlyDiff ? filtered.length : 120);
  const moreRow =
    filtered.length > shown.length
      ? `<tr><td colspan="8" class="muted" style="text-align:center;padding:8px;">Đang hiển thị ${shown.length} / ${filtered.length} lô — gõ tên hoặc mã hàng để tìm nhanh.</td></tr>`
      : "";
  tbody.innerHTML = shown.length
    ? shown
        .map((r) => {
          const diff = Number((r.actual_qty - r.system_qty).toFixed(4));
          const diffVal = diff * r.import_price;
          const diffBadge =
            diff === 0
              ? `<span class="badge badge-ok">Khớp (0)</span>`
              : diff > 0
              ? `<span class="badge badge-info">+${diff}</span>`
              : `<span class="badge badge-danger">${diff}</span>`;
          return `<tr>
            <td><code>${esc(r.sku)}</code></td>
            <td><strong>${esc(r.medicine_name)}</strong></td>
            <td><code>${esc(r.batch_no)}</code><div class="muted">HSD: ${esc(r.expiry_date)}</div></td>
            <td class="num">${fmtQty(r.system_qty)} ${esc(r.unit)}</td>
            <td>
              <input type="number" class="input input-num-sm" min="0" step="0.01" value="${r.actual_qty}"
                     onchange="onStocktakeQtyChange(${r.batch_id}, this.value)" />
            </td>
            <td class="num" id="st-diff-${r.batch_id}">${diffBadge}</td>
            <td class="num" id="st-val-${r.batch_id}">${diff === 0 ? "0 ₫" : `${diffVal > 0 ? "+" : ""}${fmtMoney(diffVal)}`}</td>
            <td>
              <input type="text" class="input" style="padding:5px 8px;font-size:12.5px;"
                     placeholder="Lý do (nếu lệch)..." value="${esc(r.reason)}"
                     onchange="onStocktakeReasonChange(${r.batch_id}, this.value)" />
            </td>
          </tr>`;
        })
        .join("") + moreRow
    : `<tr><td colspan="8" class="empty-state">Không có lô thuốc nào phù hợp bộ lọc.</td></tr>`;

  updateStocktakeSummary();
}

function onStocktakeQtyChange(batchId, val) {
  const row = state.stocktakeRows.find((r) => r.batch_id === batchId);
  if (!row) return;
  row.actual_qty = Math.max(0, Math.round((parseFloat(val) || 0) * 10000) / 10000);
  const diff = row.actual_qty - row.system_qty;
  const diffVal = diff * row.import_price;

  const diffEl = document.getElementById(`st-diff-${batchId}`);
  const valEl = document.getElementById(`st-val-${batchId}`);
  if (diffEl) {
    diffEl.innerHTML =
      diff === 0
        ? `<span class="badge badge-ok">Khớp (0)</span>`
        : diff > 0
        ? `<span class="badge badge-info">+${diff}</span>`
        : `<span class="badge badge-danger">${diff}</span>`;
  }
  if (valEl) {
    valEl.textContent = diff === 0 ? "0 ₫" : `${diffVal > 0 ? "+" : ""}${fmtMoney(diffVal)}`;
  }
  updateStocktakeSummary();
}

function onStocktakeReasonChange(batchId, val) {
  const row = state.stocktakeRows.find((r) => r.batch_id === batchId);
  if (row) row.reason = val;
}

async function submitStocktake(applyBalance) {
  if (!state.stocktakeRows.length) {
    toast("Chưa có dữ liệu lô thuốc để kiểm kê.", "error");
    return;
  }
  const msg = applyBalance
    ? "Xác nhận hoàn tất kiểm kê và cập nhật số tồn kho thực tế cho các lô có chênh lệch?"
    : "Lưu phiếu kiểm kê ở trạng thái Nháp (chưa thay đổi tồn kho)?";
  if (!confirm(msg)) return;

  try {
    const created = await api("/api/stocktakes", {
      method: "POST",
      body: JSON.stringify({
        stocktake_date: document.getElementById("st-date").value,
        staff_name: document.getElementById("st-staff").value,
        scope_note: document.getElementById("st-note").value,
        apply_balance: applyBalance,
        items: state.stocktakeRows.map((r) => ({
          batch_id: r.batch_id,
          actual_qty: r.actual_qty,
          reason: r.reason,
        })),
      }),
    });
    toast(
      applyBalance
        ? `Đã cân bằng kho theo phiếu ${created.code}!`
        : `Đã lưu phiếu kiểm kê nháp ${created.code}.`
    );
    document.getElementById("st-note").value = "";
    await loadInventoryData();
    await initStocktakeSheet();
    await loadStocktakeHistory();
    loadOverview();
  } catch (err) {
    toast(err.message, "error");
  }
}

async function loadStocktakeHistory() {
  try {
    const list = await api("/api/stocktakes");
    document.getElementById("st-history-body").innerHTML = list.length
      ? list
          .map((st) => {
            const isDraft = st.status === "draft";
            const canCost = hasPerm("view_cost_profit") && st.total_diff_value !== null && st.total_diff_value !== undefined;
            const sign = canCost && st.total_diff_value > 0 ? "+" : "";
            return `<tr>
              <td><strong>${esc(st.code)}</strong></td>
              <td>${esc(st.stocktake_date)}</td>
              <td>${esc(st.staff_name)}</td>
              <td>${esc(st.scope_note || "—")}</td>
              <td class="num">${st.total_items}</td>
              <td class="num">${st.diff_items}</td>
              <td class="num"><strong>${canCost ? `${sign}${fmtMoney(st.total_diff_value)}` : `<span class="muted">🔒 Ẩn</span>`}</strong></td>
              <td><span class="badge ${isDraft ? "badge-warn" : "badge-ok"}">${isDraft ? "Phiếu nháp" : "Đã cân bằng"}</span></td>
              <td class="row-gap">
                <button class="btn btn-secondary btn-xs" onclick="viewStocktakeDetail(${st.id})">Xem / In</button>
                ${isDraft && hasPerm("balance_stocktake") ? `<button class="btn btn-primary btn-xs" onclick="balanceStocktake(${st.id}, '${esc(st.code)}')">Cân bằng</button>` : ""}
              </td>
            </tr>`;
          })
          .join("")
      : `<tr><td colspan="9" class="empty-state">Chưa có phiếu kiểm kê nào.</td></tr>`;
  } catch (err) {
    toast(err.message, "error");
  }
}

async function balanceStocktake(id, code) {
  if (!confirm(`Xác nhận cân bằng tồn kho theo số thực tế của phiếu ${code}?`)) return;
  try {
    await api(`/api/stocktakes/${id}/balance`, { method: "POST" });
    toast(`Đã cân bằng kho cho phiếu ${code}!`);
    await loadInventoryData();
    await initStocktakeSheet();
    await loadStocktakeHistory();
    loadOverview();
  } catch (err) {
    toast(err.message, "error");
  }
}

async function viewStocktakeDetail(id) {
  try {
    const st = await api(`/api/stocktakes/${id}`);
    document.getElementById("modal-print-title").textContent = "📋 Biên bản kiểm kê kho thuốc GPP";
    const rows = st.items
      .map(
        (it, idx) => `
        <tr>
          <td>${idx + 1}</td>
          <td><strong>${esc(it.medicine_name)}</strong><div class="muted">${esc(it.sku)} · Lô: ${esc(it.batch_no)}</div></td>
          <td class="num">${it.system_qty}</td>
          <td class="num"><strong>${it.actual_qty}</strong></td>
          <td class="num">${it.diff_qty > 0 ? `+${it.diff_qty}` : it.diff_qty}</td>
          <td class="num">${it.diff_value > 0 ? "+" : ""}${fmtMoney(it.diff_value)}</td>
          <td>${esc(it.reason || "—")}</td>
        </tr>
      `
      )
      .join("");
    const sign = st.total_diff_value > 0 ? "+" : "";
    const cfg = getStoreCfg();
    document.getElementById("invoice-print-area").innerHTML = `
      <div class="inv-head">
        <h2>${esc(cfg.pharmacy_name.toUpperCase())}</h2>
        <div class="muted">Zalo CSKH: ${esc(cfg.hotline)}</div>
        <div style="margin-top:6px;"><strong>BIÊN BẢN KIỂM KÊ &amp; CÂN BẰNG TỒN KHO</strong></div>
      </div>
      <div class="grid-2-tight" style="margin-bottom:10px;font-size:13px;">
        <div>
          <div>Mã phiếu: <strong>${esc(st.code)}</strong></div>
          <div>Ngày kiểm kê: ${esc(st.stocktake_date)}</div>
        </div>
        <div>
          <div>Người kiểm: <strong>${esc(st.staff_name)}</strong></div>
          <div>Trạng thái: <strong>${st.status === "balanced" ? "Đã cân bằng kho" : "Phiếu nháp"}</strong></div>
        </div>
      </div>
      <div class="muted" style="margin-bottom:10px;">Phạm vi / Ghi chú: ${esc(st.scope_note || "—")}</div>
      <table>
        <thead>
          <tr>
            <th>#</th>
            <th>Thuốc / Số lô</th>
            <th class="num">Sổ sách</th>
            <th class="num">Thực tế</th>
            <th class="num">Lệch</th>
            <th class="num">Giá trị lệch</th>
            <th>Lý do</th>
          </tr>
        </thead>
        <tbody>${rows}</tbody>
      </table>
      <div style="margin-top:12px;text-align:right;font-size:14px;">
        <div>Tổng lô kiểm: <strong>${st.total_items}</strong> · Số lô lệch: <strong>${st.diff_items}</strong></div>
        <div style="font-size:16px;color:var(--teal-dark);margin-top:4px;">
          <strong>Tổng giá trị chênh lệch: ${sign}${fmtMoney(st.total_diff_value)}</strong>
        </div>
      </div>
      <div class="grid-2-tight" style="margin-top:24px;text-align:center;font-size:12.5px;">
        <div><strong>Người kiểm kê</strong><br/><span class="muted">(Ký, ghi rõ họ tên)</span></div>
        <div><strong>Chủ nhà thuốc / Quản lý</strong><br/><span class="muted">(Ký duyệt)</span></div>
      </div>
    `;
    openModal("modal-invoice");
  } catch (err) {
    toast(err.message, "error");
  }
}

/* Quick modals: Medicine / Supplier / Customer */
function onMedUnitChange() {
  const val = document.getElementById("med-unit").value;
  const customEl = document.getElementById("med-unit-custom");
  customEl.hidden = val !== "__custom__";
  if (val !== "__custom__") {
    document.getElementById("med-import-unit").value = val;
  }
}

const DEFAULT_MED_CATEGORIES = [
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
];

function closeMedCatSuggest() {
  const pop = document.getElementById("med-cat-suggest");
  if (pop) pop.hidden = true;
}

function openMedCatSuggest(showAll = false) {
  const inp = document.getElementById("med-category");
  const pop = document.getElementById("med-cat-suggest");
  if (!inp || !pop) return;
  const allCats = [];
  const pushCat = (c) => {
    const t = String(c || "").trim();
    if (t && !allCats.some((x) => x.toLowerCase() === t.toLowerCase())) allCats.push(t);
  };
  (state.medicineCategories || []).forEach((c) => pushCat(c.name || c));
  DEFAULT_MED_CATEGORIES.forEach(pushCat);
  state.medicines.forEach((m) => pushCat(m.category));

  const rawVal = (inp.value || "").trim();
  const q = showAll ? "" : _normViSearch(rawVal);
  const matches = allCats.filter((c) => !q || _normViSearch(c).includes(q));
  const exact = allCats.some((c) => c.toLowerCase() === rawVal.toLowerCase());

  const addNewBanner = `<div class="imp-med-opt" style="background:#eff6ff;border:1px dashed #60a5fa;margin-bottom:4px;color:#1d4ed8;" onmousedown="event.preventDefault(); closeMedCatSuggest(); toggleAddMedCategoryBox(true)">
    <span>➕ <strong>Thêm nhóm thuốc mới...</strong></span>
  </div>`;
  const customBanner =
    rawVal && !exact
      ? `<div class="imp-med-opt" style="background:#f0fdf4;border:1px dashed #86efac;margin-bottom:4px;" onmousedown="event.preventDefault(); closeMedCatSuggest()">
           <span>✨ Dùng nhóm mới: <strong>${esc(rawVal)}</strong></span>
         </div>`
      : "";
  const rowsHtml = matches
    .map(
      (c) => `<div class="imp-med-opt ${c.toLowerCase() === rawVal.toLowerCase() ? "active" : ""}" onmousedown="event.preventDefault(); pickMedCategorySuggestion('${esc(c)}')">
        <span><strong>${esc(c)}</strong></span>
      </div>`
    )
    .join("");

  pop.innerHTML = addNewBanner + customBanner + rowsHtml;
  _positionImpPopover(pop, inp, 250);
}

function toggleAddMedCategoryBox(forceOpen = null) {
  const box = document.getElementById("med-cat-add-box");
  if (!box) return;
  const shouldOpen = forceOpen !== null ? !!forceOpen : box.hidden;
  box.hidden = !shouldOpen;
  if (shouldOpen) {
    closeMedCatSuggest();
    const inp = document.getElementById("med-new-cat-name");
    if (inp) {
      inp.value = "";
      inp.focus();
    }
  }
}

async function saveNewMedCategory() {
  const inp = document.getElementById("med-new-cat-name");
  const name = (inp?.value || "").trim();
  if (!name) {
    toast("Vui lòng nhập tên nhóm thuốc mới.", "error");
    inp?.focus();
    return;
  }
  try {
    const created = await api("/api/medicine-categories", {
      method: "POST",
      body: JSON.stringify({ name }),
    });
    if (!Array.isArray(state.medicineCategories)) state.medicineCategories = [];
    if (!state.medicineCategories.some((c) => (c.name || "").toLowerCase() === created.name.toLowerCase())) {
      state.medicineCategories.push(created);
    }
    const medCatInp = document.getElementById("med-category");
    if (medCatInp) medCatInp.value = created.name;
    toggleAddMedCategoryBox(false);
    toast(`Đã lưu nhóm thuốc mới: ${created.name}`);
  } catch (err) {
    toast(err.message, "error");
  }
}

function toggleMedCatSuggest() {
  const inp = document.getElementById("med-category");
  const pop = document.getElementById("med-cat-suggest");
  if (!inp || !pop) return;
  if (!pop.hidden) {
    closeMedCatSuggest();
  } else {
    inp.focus();
    openMedCatSuggest(true);
  }
}

function clearMedCategoryInput() {
  const inp = document.getElementById("med-category");
  if (inp) {
    inp.value = "";
    inp.focus();
    openMedCatSuggest(true);
  }
}

function pickMedCategorySuggestion(catVal) {
  const inp = document.getElementById("med-category");
  if (inp) inp.value = catVal;
  closeMedCatSuggest();
}

document.addEventListener("mousedown", (e) => {
  const catPop = document.getElementById("med-cat-suggest");
  if (catPop && !catPop.hidden && !catPop.contains(e.target) && !e.target.closest(".med-cat-combo")) {
    closeMedCatSuggest();
  }
});

async function submitNewMedicine(e) {
  e.preventDefault();
  const unitSel = document.getElementById("med-unit").value;
  const unit = unitSel === "__custom__" ? document.getElementById("med-unit-custom").value.trim() : unitSel;
  if (!unit) {
    toast("Vui lòng nhập tên đơn vị tính.", "error");
    return;
  }
  const category = document.getElementById("med-category").value.trim() || "Thuốc khác";
  const productType = document.querySelector('input[name="med-product-type"]:checked')?.value || "otc";
  try {
    const med = await api("/api/medicines", {
      method: "POST",
      body: JSON.stringify({
        sku: document.getElementById("med-sku").value,
        barcode: document.getElementById("med-barcode").value,
        name: document.getElementById("med-name").value,
        active_ingredient: document.getElementById("med-ingredient").value,
        category,
        unit,
        import_unit: document.getElementById("med-import-unit").value || unit,
        conversion_factor: Math.max(1, Number(document.getElementById("med-conv-factor").value) || 1),
        min_stock: Number(document.getElementById("med-min-stock").value),
        default_import_price: parseMoney(document.getElementById("med-import-price").value),
        default_sale_price: parseMoney(document.getElementById("med-sale-price").value),
        product_type: productType,
        is_rx: productType === "rx",
        is_chronic: document.getElementById("med-is-chronic").checked,
        dosage_guide: document.getElementById("med-dosage").value,
      }),
    });
    toast(`Đã thêm thuốc mới: ${med.name}`);
    closeMedCatSuggest();
    closeModal("modal-medicine");
    e.target.reset();
    document.getElementById("med-category").value = "Giảm đau - Hạ sốt";
    document.getElementById("med-unit-custom").hidden = true;
    await loadInventoryData();
  } catch (err) {
    toast(err.message, "error");
  }
}

async function submitNewSupplier(e) {
  e.preventDefault();
  try {
    const sup = await api("/api/suppliers", {
      method: "POST",
      body: JSON.stringify({
        name: document.getElementById("sup-name").value,
        phone: document.getElementById("sup-phone").value,
        rep_name: document.getElementById("sup-rep-name")?.value || "",
        rep_phone: document.getElementById("sup-rep-phone")?.value || "",
        tax_code: document.getElementById("sup-tax").value,
        address: document.getElementById("sup-address").value,
      }),
    });
    toast(`Đã thêm NCC: ${sup.name}`);
    closeModal("modal-supplier");
    e.target.reset();
    await loadInventoryData();
    document.getElementById("imp-supplier").value = sup.id;
  } catch (err) {
    toast(err.message, "error");
  }
}

/* Smart Reorder by Supplier & Zalo TDV */
async function loadSmartReorder() {
  try {
    if (!state.suppliers.length) {
      await loadInventoryData();
    }
    const supId = document.getElementById("ro-supplier")?.value || "";
    const days = document.getElementById("ro-days")?.value || "30";
    const qs = new URLSearchParams({ days });
    if (supId) qs.set("supplier_id", supId);
    const plan = await api(`/api/inventory/reorder?${qs.toString()}`);

    const repNameEl = document.getElementById("ro-rep-name");
    const repPhoneEl = document.getElementById("ro-rep-phone");
    if (plan.supplier) {
      repNameEl.value = plan.supplier.rep_name || "";
      repPhoneEl.value = plan.supplier.rep_phone || plan.supplier.phone || "";
    } else {
      repNameEl.value = "";
      repPhoneEl.value = "";
    }

    document.getElementById("ro-stat-total").textContent = String(plan.total_products || 0);
    document.getElementById("ro-stat-need").textContent = String(plan.need_reorder_count || 0);

    state.reorderRows = (plan.items || []).map((it) => ({
      ...it,
      selected: !!it.needs_reorder,
      order_qty: it.needs_reorder ? it.suggested_qty : 0,
    }));
    renderSmartReorderTable();
    loadReorderHistory();
  } catch (err) {
    toast(err.message, "error");
  }
}

function renderSmartReorderTable() {
  const onlyNeeded = !!document.getElementById("ro-only-needed")?.checked;
  const rows = state.reorderRows
    .map((r, idx) => ({ r, idx }))
    .filter(({ r }) => !onlyNeeded || r.needs_reorder || r.selected);

  const badgeMap = {
    out: ["badge-danger", "Hết hàng"],
    low: ["badge-warn", "Sắp hết"],
    soon: ["badge-info", "Gần hết"],
    ok: ["badge-ok", "Đủ tồn"],
  };

  document.getElementById("ro-rows-body").innerHTML = rows.length
    ? rows
        .map(({ r, idx }) => {
          const [cls, label] = badgeMap[r.need_status] || ["badge-muted", r.need_status];
          const estSub = (Number(r.order_qty) || 0) * (Number(r.last_import_price) || 0);
          return `<tr>
            <td style="text-align:center;">
              <input type="checkbox" ${r.selected ? "checked" : ""} onchange="toggleReorderRow(${idx}, this.checked)" />
            </td>
            <td>
              <strong>${esc(r.name)}</strong>
              <div class="muted" style="font-size:11.5px;">${esc(r.sku)}${r.last_supplier_name ? ` · ${esc(r.last_supplier_name)}` : ""}</div>
            </td>
            <td class="num"><strong>${fmtNum(r.valid_stock)}</strong> / ${r.min_stock}</td>
            <td class="num">${fmtNum(r.sold_qty)} ${esc(r.unit)}</td>
            <td>
              <span class="badge ${cls}">${label}</span>
              <div class="muted" style="font-size:11px;">${esc(r.reason)}</div>
            </td>
            <td>
              <input type="number" min="0" class="input input-num-sm" style="width:90px;"
                     value="${r.order_qty}" onchange="onReorderQtyChange(${idx}, this.value)" />
            </td>
            <td>${esc(r.unit)}</td>
            <td class="num">${fmtDots(r.last_import_price)}</td>
            <td class="num"><strong>${fmtDots(estSub)}</strong></td>
          </tr>`;
        })
        .join("")
    : `<tr><td colspan="9" class="empty-state">${
        state.reorderRows.length
          ? "Tất cả mặt hàng của công ty này đều đang đủ tồn kho! (Bỏ tích lọc trên để xem toàn bộ)."
          : "Công ty này chưa có lịch sử nhập hàng. Hãy tạo phiếu nhập đầu tiên để hệ thống theo dõi."
      }</td></tr>`;

  updateReorderTotalsAndPreview();
}

function toggleReorderRow(idx, checked) {
  const row = state.reorderRows[idx];
  if (!row) return;
  row.selected = checked;
  if (checked && (!row.order_qty || row.order_qty <= 0)) {
    row.order_qty = Math.max(1, row.suggested_qty || row.min_stock || 10);
  }
  renderSmartReorderTable();
}

function onReorderQtyChange(idx, val) {
  const row = state.reorderRows[idx];
  if (!row) return;
  const qty = Math.max(0, parseInt(val, 10) || 0);
  row.order_qty = qty;
  row.selected = qty > 0;
  renderSmartReorderTable();
}

function toggleAllReorderRows(checked) {
  state.reorderRows.forEach((r) => {
    if (checked) {
      if (r.needs_reorder) {
        r.selected = true;
        if (!r.order_qty) r.order_qty = Math.max(1, r.suggested_qty || r.min_stock || 10);
      }
    } else {
      r.selected = false;
    }
  });
  renderSmartReorderTable();
}

function updateReorderTotalsAndPreview() {
  const selectedRows = state.reorderRows.filter((r) => r.selected && Number(r.order_qty) > 0);
  const estTotal = selectedRows.reduce((s, r) => s + Number(r.order_qty) * Number(r.last_import_price || 0), 0);
  document.getElementById("ro-stat-selected").textContent = String(selectedRows.length);
  document.getElementById("ro-stat-est").textContent = fmtMoney(estTotal);
  renderReorderZaloPreview();
}

function renderReorderZaloPreview() {
  const supSel = document.getElementById("ro-supplier");
  const supName = supSel?.selectedOptions?.[0]?.textContent || "Nhà cung cấp";
  const repName = (document.getElementById("ro-rep-name")?.value || "").trim();
  const todayStr = new Date().toLocaleDateString("vi-VN");
  const selectedRows = state.reorderRows.filter((r) => r.selected && Number(r.order_qty) > 0);
  const estTotal = selectedRows.reduce((s, r) => s + Number(r.order_qty) * Number(r.last_import_price || 0), 0);

  const box = document.getElementById("ro-zalo-preview");
  if (!box) return;
  if (!selectedRows.length) {
    box.value = "Chưa có sản phẩm nào được chọn để đặt hàng.";
    return;
  }

  const lines = selectedRows.map(
    (r, i) => `${i + 1}. ${r.name} — SL: ${r.order_qty} ${r.unit}`
  );
  const cfg = getStoreCfg();
  const repLine = repName ? ` (TDV: ${repName})` : "";
  box.value =
    `ĐƠN DỰ TRÙ ĐẶT HÀNG - ${cfg.pharmacy_name.toUpperCase()}\n` +
    `Kính gửi: ${supName}${repLine}\n` +
    `Ngày dự trù: ${todayStr}\n` +
    `Danh sách đặt hàng (${selectedRows.length} mặt hàng):\n` +
    `${lines.join("\n")}\n` +
    `Tổng giá trị tạm tính: ${fmtMoney(estTotal)}\n` +
    `Nhờ anh/chị báo giá & lên đơn giúp ${cfg.pharmacy_name} (Zalo: ${cfg.hotline}). Em cảm ơn!`;
}

async function saveReorderSupplierRep() {
  const supId = document.getElementById("ro-supplier")?.value;
  if (!supId) {
    toast("Vui lòng chọn một Công ty cụ thể để lưu thông tin Trình dược viên.", "error");
    return;
  }
  const rep_name = (document.getElementById("ro-rep-name")?.value || "").trim();
  const rep_phone = (document.getElementById("ro-rep-phone")?.value || "").trim();
  try {
    await api(`/api/suppliers/${supId}`, {
      method: "PUT",
      body: JSON.stringify({ rep_name, rep_phone }),
    });
    toast("Đã lưu thông tin & SĐT Zalo Trình dược viên!");
    await loadInventoryData();
    document.getElementById("ro-supplier").value = supId;
  } catch (err) {
    toast(err.message, "error");
  }
}

function copyReorderZalo() {
  const txt = (document.getElementById("ro-zalo-preview")?.value || "").trim();
  if (!txt || txt.startsWith("Chưa có sản phẩm")) {
    toast("Vui lòng tích chọn ít nhất 1 sản phẩm để copy đơn.", "error");
    return;
  }
  navigator.clipboard?.writeText(txt).then(
    () => toast("Đã copy đơn dự trù đặt hàng!"),
    () => toast("Không thể sao chép tự động.", "error")
  );
}

async function saveReorderOrder(status = "pending", silent = false) {
  const selectedRows = state.reorderRows.filter((r) => r.selected && Number(r.order_qty) > 0);
  if (!selectedRows.length) {
    if (!silent) toast("Vui lòng chọn ít nhất 1 sản phẩm để lưu phiếu dự trù.", "error");
    return null;
  }
  const supSel = document.getElementById("ro-supplier");
  const supId = supSel?.value ? Number(supSel.value) : null;
  const payload = {
    supplier_id: supId,
    supplier_name: supId ? supSel.selectedOptions[0].textContent : "Nhiều nhà cung cấp",
    rep_name: (document.getElementById("ro-rep-name")?.value || "").trim(),
    rep_phone: (document.getElementById("ro-rep-phone")?.value || "").trim(),
    status,
    items: selectedRows.map((r) => ({
      medicine_id: r.medicine_id,
      ordered_qty: Number(r.order_qty),
      estimated_price: Number(r.last_import_price) || 0,
    })),
  };
  try {
    const saved = await api("/api/reorders", { method: "POST", body: JSON.stringify(payload) });
    if (!silent) {
      toast(`Đã lưu phiếu dự trù ${saved.code} (${saved.total_items} mặt hàng)!`);
    }
    await loadReorderHistory();
    return saved;
  } catch (err) {
    if (!silent) toast(err.message, "error");
    return null;
  }
}

async function loadReorderHistory() {
  try {
    const list = await api("/api/reorders");
    const statusMap = {
      pending: ["badge-warn", "Chờ hàng về"],
      sent: ["badge-info", "Đã gửi TDV"],
      imported: ["badge-ok", "Đã nhập kho"],
      cancelled: ["badge-danger", "Đã hủy"],
    };
    const tbody = document.getElementById("ro-history-body");
    if (!tbody) return;
    tbody.innerHTML = list.length
      ? list
          .map((ro) => {
            const [cls, label] = statusMap[ro.status] || ["badge-muted", ro.status];
            return `<tr>
              <td><button type="button" class="link-code-btn" onclick="openReorderCheckModal(${ro.id})">${esc(ro.code)}</button></td>
              <td>${esc(ro.reorder_date)}</td>
              <td>
                <strong>${esc(ro.supplier_name || "—")}</strong>
                ${ro.rep_name || ro.rep_phone ? `<div class="muted" style="font-size:11.5px;">${esc(ro.rep_name || "TDV")}${ro.rep_phone ? ` · ${esc(ro.rep_phone)}` : ""}</div>` : ""}
              </td>
              <td class="muted" style="font-size:12px;max-width:250px;">${esc(ro.items_summary || "—")}</td>
              <td class="num">${ro.total_items}</td>
              <td class="num"><strong>${fmtMoney(ro.estimated_total)}</strong></td>
              <td>
                <span class="badge ${cls}">${label}</span>
                ${ro.import_code ? `<div class="muted" style="font-size:11px;">Phiếu: ${esc(ro.import_code)}</div>` : ""}
              </td>
              <td class="row-gap wrap">
                <button type="button" class="btn btn-primary btn-xs" onclick="openReorderCheckModal(${ro.id})">
                  ${ro.status === "imported" ? "👁️ Xem phiếu" : "🔍 Kiểm & Nhập kho"}
                </button>
              </td>
            </tr>`;
          })
          .join("")
      : `<tr><td colspan="8" class="empty-state">Chưa có phiếu dự trù nào được lưu.</td></tr>`;
  } catch (err) {
    toast(err.message, "error");
  }
}

async function openReorderCheckModal(reorderId) {
  try {
    const d = await api(`/api/reorders/${reorderId}`);
    state.activeReorderDetail = d;
    const isImported = d.status === "imported";
    document.getElementById("modal-ro-title").textContent = `📋 Phiếu dự trù ${d.code} — Kiểm tra hàng về`;
    document.getElementById("modal-ro-meta").innerHTML = `
      <div>
        <div>Nhà cung cấp: <strong>${esc(d.supplier_name || "—")}</strong></div>
        <div>Trình dược viên: ${esc(d.rep_name || "—")} ${d.rep_phone ? `· Zalo: <strong>${esc(d.rep_phone)}</strong>` : ""}</div>
      </div>
      <div>
        <div>Ngày dự trù: <strong>${esc(d.reorder_date)}</strong></div>
        <div>Trạng thái: <strong>${isImported ? `Đã nhập kho (${esc(d.import_code)})` : d.status === "sent" ? "Đã gửi TDV" : "Chờ hàng về"}</strong></div>
      </div>
    `;
    document.getElementById("modal-ro-items-body").innerHTML = d.items
      .map((it, idx) => {
        const defaultRecv = isImported ? it.received_qty : it.ordered_qty;
        const diff = defaultRecv - it.ordered_qty;
        const badge =
          diff === 0
            ? `<span class="badge badge-ok">Đủ ${it.ordered_qty}</span>`
            : diff > 0
            ? `<span class="badge badge-info">Dư +${diff}</span>`
            : `<span class="badge badge-warn">Thiếu ${Math.abs(diff)}</span>`;
        return `<tr>
          <td><strong>${esc(it.medicine_name)}</strong><div class="muted" style="font-size:11.5px;">${esc(it.sku)}</div></td>
          <td class="num">${fmtNum(it.valid_stock)} ${esc(it.unit)}</td>
          <td class="num"><strong>${it.ordered_qty}</strong></td>
          <td>
            <input type="number" min="0" class="input input-num-sm ro-recv-input" data-idx="${idx}"
                   style="width:92px;" value="${defaultRecv}" ${isImported ? "disabled" : ""}
                   oninput="onReorderRecvChange(${idx}, ${it.ordered_qty}, this.value)" />
          </td>
          <td>${esc(it.unit)}</td>
          <td class="num">${fmtDots(it.estimated_price)}</td>
          <td id="ro-recv-badge-${idx}">${badge}</td>
        </tr>`;
      })
      .join("");

    document.getElementById("modal-ro-import-btn").hidden = isImported;
    openModal("modal-reorder-detail");
  } catch (err) {
    toast(err.message, "error");
  }
}

function onReorderRecvChange(idx, orderedQty, val) {
  const recv = Math.max(0, parseInt(val, 10) || 0);
  const diff = recv - orderedQty;
  const cell = document.getElementById(`ro-recv-badge-${idx}`);
  if (!cell) return;
  if (diff === 0) {
    cell.innerHTML = `<span class="badge badge-ok">Đủ ${orderedQty}</span>`;
  } else if (diff > 0) {
    cell.innerHTML = `<span class="badge badge-info">Dư +${diff}</span>`;
  } else {
    cell.innerHTML = `<span class="badge badge-warn">Thiếu ${Math.abs(diff)}</span>`;
  }
}

function setPendingReorderLink(id, code) {
  state.pendingReorderImportId = id || null;
  state.pendingReorderImportCode = code || "";
  const banner = document.getElementById("imp-reorder-banner");
  const txt = document.getElementById("imp-reorder-banner-txt");
  if (!banner || !txt) return;
  if (id && code) {
    banner.hidden = false;
    txt.textContent = `📋 Đang nhập kho đối chiếu theo Phiếu dự trù ${code} — lưu phiếu nhập sẽ tự đánh dấu Đã nhập kho.`;
  } else {
    banner.hidden = true;
    txt.textContent = "";
  }
}

function clearPendingReorderLink() {
  setPendingReorderLink(null, "");
}

function applyReorderDetailToImport() {
  const d = state.activeReorderDetail;
  if (!d) return;
  const inputs = [...document.querySelectorAll("#modal-ro-items-body .ro-recv-input")];
  const chosen = [];
  inputs.forEach((inp) => {
    const idx = Number(inp.dataset.idx);
    const recvQty = Math.max(0, parseInt(inp.value, 10) || 0);
    const item = d.items[idx];
    if (item && recvQty > 0) {
      chosen.push({ item, recvQty });
    }
  });
  if (!chosen.length) {
    toast("Vui lòng nhập SL thực nhận > 0 cho ít nhất 1 mặt hàng.", "error");
    return;
  }
  closeModal("modal-reorder-detail");
  if (d.supplier_id) {
    document.getElementById("imp-supplier").value = String(d.supplier_id);
  }
  document.getElementById("imp-note").value = `Nhập theo phiếu dự trù ${d.code}`;
  setPendingReorderLink(d.id, d.code);
  setInvSubTab("create-import");
  document.getElementById("imp-rows-body").innerHTML = "";
  chosen.forEach(({ item, recvQty }) => {
    addImportRow({
      medicine_id: item.medicine_id,
      import_unit: item.unit,
      conversion_factor: 1,
      import_qty: recvQty,
      import_unit_price: item.estimated_price,
    });
  });
  toast(`Đã đẩy ${chosen.length} mặt hàng thực nhận từ phiếu ${d.code} sang Nhập kho!`);
}

function sendReorderZalo() {
  const txt = (document.getElementById("ro-zalo-preview")?.value || "").trim();
  const selectedRows = state.reorderRows.filter((r) => r.selected && Number(r.order_qty) > 0);
  if (!selectedRows.length || !txt) {
    toast("Vui lòng chọn ít nhất 1 mặt hàng cần đặt trước khi gửi Zalo.", "error");
    return;
  }
  const rawPhone = (document.getElementById("ro-rep-phone")?.value || "").replace(/\D/g, "");
  if (!rawPhone) {
    toast("Vui lòng nhập SĐT Zalo Trình dược viên trước khi gửi.", "error");
    document.getElementById("ro-rep-phone")?.focus();
    return;
  }
  navigator.clipboard?.writeText(txt).catch(() => {});
  saveReorderOrder("sent", true);
  toast(`Đã lưu phiếu dự trù, copy đơn & mở Zalo Trình dược viên (${rawPhone})!`);
  window.open(`https://zalo.me/${rawPhone}`, "_blank", "noopener");
}

function convertReorderToImport() {
  const selectedRows = state.reorderRows.filter((r) => r.selected && Number(r.order_qty) > 0);
  if (!selectedRows.length) {
    toast("Vui lòng chọn ít nhất 1 mặt hàng để chuyển sang phiếu nhập.", "error");
    return;
  }
  const supId = document.getElementById("ro-supplier")?.value;
  if (supId) {
    document.getElementById("imp-supplier").value = supId;
  }
  setInvSubTab("create-import");
  document.getElementById("imp-rows-body").innerHTML = "";
  selectedRows.forEach((r) => {
    addImportRow({
      medicine_id: r.medicine_id,
      import_unit: r.unit,
      conversion_factor: 1,
      import_qty: r.order_qty,
      import_unit_price: r.last_import_price,
    });
  });
  toast(`Đã chuyển ${selectedRows.length} mặt hàng từ dự trù sang Phiếu nhập kho!`);
}

function onNewStaffRoleGroupChange(rg) {
  const roleInp = document.getElementById("stf-role");
  if (!roleInp) return;
  if (rg === "owner") roleInp.value = "Chủ nhà thuốc";
  else if (rg === "manager") roleInp.value = "Quản lý kho & bán hàng";
  else roleInp.value = "Dược sĩ bán hàng";
}

async function submitNewStaff(e) {
  e.preventDefault();
  const pinVal = (document.getElementById("stf-pin")?.value || "").trim();
  if (!/^\d{4,}$/.test(pinVal)) {
    toast("Mã PIN phải gồm ít nhất 4 chữ số (0-9).", "error");
    return;
  }
  try {
    const stf = await api("/api/staff", {
      method: "POST",
      body: JSON.stringify({
        name: document.getElementById("stf-name").value,
        username: document.getElementById("stf-username")?.value || "",
        role_group: document.getElementById("stf-role-group")?.value || "staff",
        pin: pinVal,
        role: document.getElementById("stf-role").value,
        phone: document.getElementById("stf-phone").value,
        commission_pct: Number(document.getElementById("stf-comm").value) || 0,
        base_salary: parseMoney(document.getElementById("stf-base-salary")?.value || "7000000"),
        responsibility_allowance: parseMoney(document.getElementById("stf-resp-allow")?.value || "500000"),
      }),
    });
    toast(`Đã thêm nhân viên: ${stf.name} (TK: ${stf.username})`);
    closeModal("modal-staff");
    e.target.reset();
    const baseInp = document.getElementById("stf-base-salary");
    const respInp = document.getElementById("stf-resp-allow");
    if (baseInp) baseInp.value = "7.000.000";
    if (respInp) respInp.value = "500.000";
    await loadStaffOptions();
    if (state.activeTab === "reports") loadReports();
    if (state.activeTab === "settings") await loadSettingsPermissions(stf.id);
  } catch (err) {
    toast(err.message, "error");
  }
}

async function submitNewCustomer(e) {
  e.preventDefault();
  try {
    const cust = await api("/api/customers", {
      method: "POST",
      body: JSON.stringify({
        name: document.getElementById("cust-name").value,
        phone: document.getElementById("cust-phone").value,
        birthday: document.getElementById("cust-bday").value,
        gender: document.getElementById("cust-gender").value,
        health_note: document.getElementById("cust-note").value,
      }),
    });
    toast(`Đã tạo hồ sơ khách hàng: ${cust.name}`);
    closeModal("modal-customer");
    e.target.reset();
    if (state.activeTab === "pos") {
      await loadPosData();
      pickPosCustomer(cust.id);
    } else if (state.activeTab === "crm") {
      await loadCrmData();
    }
  } catch (err) {
    toast(err.message, "error");
  }
}

/* ============================================================================
 * TAB 3: BÁO CÁO
 * ============================================================================ */
function setReportSubTab(sub) {
  document.querySelectorAll("[data-rep-sub]").forEach((b) => b.classList.toggle("active", b.dataset.repSub === sub));
  document.getElementById("rep-sub-summary").hidden = sub !== "summary";
  document.getElementById("rep-sub-sales-detail").hidden = sub !== "sales-detail";
  document.getElementById("rep-sub-imports-detail").hidden = sub !== "imports-detail";
  document.getElementById("rep-sub-xnt").hidden = sub !== "xnt";
  document.getElementById("rep-sub-staff").hidden = sub !== "staff";
  document.getElementById("rep-sub-net-profit").hidden = sub !== "net-profit";
}

function setReportPreset(days) {
  const end = new Date();
  const start = new Date(Date.now() - days * 86400000);
  document.getElementById("rep-start").value = start.toISOString().slice(0, 10);
  document.getElementById("rep-end").value = end.toISOString().slice(0, 10);
  loadReports();
}

async function loadReports() {
  if (!document.getElementById("rep-end").value) {
    setReportPreset(30);
    return;
  }
  const start = document.getElementById("rep-start").value;
  const end = document.getElementById("rep-end").value;
  try {
    const data = await api(`/api/reports?start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}`);
    const s = data.summary;
    document.getElementById("rep-revenue").textContent = fmtMoney(s.revenue);
    document.getElementById("rep-orders").textContent = `${s.order_count} đơn · TB ${fmtMoney(s.aov)}/đơn`;
    document.getElementById("rep-profit").textContent = fmtMoney(s.gross_profit);
    document.getElementById("rep-margin").textContent = `Biên lợi nhuận gộp: ${s.margin_pct}%`;
    document.getElementById("rep-import-val").textContent = fmtMoney(s.import_value);
    document.getElementById("rep-import-cnt").textContent = `${s.import_count} phiếu nhập kho`;
    document.getElementById("rep-inv-cost").textContent = fmtMoney(s.inventory_cost_value);
    document.getElementById("rep-inv-retail").textContent = `Giá trị bán dự kiến: ${fmtMoney(s.inventory_retail_value)}`;

    document.getElementById("rep-daily-body").innerHTML = data.daily_sales.length
      ? data.daily_sales
          .map((d) => {
            const margin = d.revenue > 0 ? ((d.profit / d.revenue) * 100).toFixed(1) : "0.0";
            return `<tr>
              <td><strong>${esc(d.day)}</strong></td>
              <td class="num">${d.orders}</td>
              <td class="num">${fmtMoney(d.revenue)}</td>
              <td class="num">${fmtMoney(d.cogs)}</td>
              <td class="num"><strong>${fmtMoney(d.profit)}</strong></td>
              <td class="num">${margin}%</td>
            </tr>`;
          })
          .join("")
      : `<tr><td colspan="6" class="empty-state">Chưa có doanh thu trong khoảng thời gian này.</td></tr>`;

    document.getElementById("rep-expiry-body").innerHTML = data.expiry_alerts.length
      ? data.expiry_alerts
          .map(
            (b) => `<tr>
              <td><strong>${esc(b.medicine_name)}</strong></td>
              <td><code>${esc(b.batch_no)}</code></td>
              <td>${esc(b.expiry_date)}</td>
              <td class="num">${renderExpiryBadge(b.days_left)}</td>
              <td class="num">${b.quantity_remaining}</td>
              <td class="num">${fmtMoney(b.quantity_remaining * b.import_price)}</td>
            </tr>`
          )
          .join("")
      : `<tr><td colspan="6" class="empty-state">Không có lô cận hạn trong 90 ngày tới.</td></tr>`;

    document.getElementById("rep-lowstock-body").innerHTML = data.low_stock_alerts.length
      ? data.low_stock_alerts
          .map(
            (m) => `<tr>
              <td><code>${esc(m.sku)}</code></td>
              <td><strong>${esc(m.name)}</strong></td>
              <td class="num">${m.valid_stock}</td>
              <td class="num">${m.min_stock}</td>
              <td><span class="badge badge-warn">+${Math.max(1, m.min_stock * 2 - m.valid_stock)} ${esc(m.unit)}</span></td>
            </tr>`
          )
          .join("")
      : `<tr><td colspan="5" class="empty-state">Tất cả mặt hàng đều đủ tồn định mức.</td></tr>`;

    // Detailed Sales by Product & Batch
    const spb = data.sales_by_product_batch || [];
    document.getElementById("rep-sales-prod-body").innerHTML = spb.length
      ? spb
          .map(
            (r) => `<tr>
              <td><code>${esc(r.sku)}</code></td>
              <td><strong>${esc(r.medicine_name)}</strong></td>
              <td>${esc(r.category)}</td>
              <td><code>${esc(r.batch_no)}</code></td>
              <td class="num">${r.qty_sold} ${esc(r.unit)}</td>
              <td class="num">${fmtMoney(r.avg_price)}</td>
              <td class="num">${fmtMoney(r.revenue)}</td>
              <td class="num">${fmtMoney(r.cogs)}</td>
              <td class="num"><strong>${fmtMoney(r.profit)}</strong></td>
              <td class="num">${r.margin_pct}%</td>
            </tr>`
          )
          .join("")
      : `<tr><td colspan="10" class="empty-state">Chưa có giao dịch bán hàng trong kỳ.</td></tr>`;

    // Detailed Sale Orders
    const sod = data.sale_orders_detail || [];
    document.getElementById("rep-sales-orders-body").innerHTML = sod.length
      ? sod
          .map(
            (o) => `<tr>
              <td><button type="button" class="link-code-btn" onclick="viewSaleInvoice(${o.id})" title="Xem chi tiết đơn ${esc(o.code)}">${esc(o.code)}</button></td>
              <td>${esc(o.sale_date)}</td>
              <td>${esc(o.customer_name)}</td>
              <td>${esc(o.staff_name)}</td>
              <td>${esc(o.payment_method)}</td>
              <td class="num">${o.total_qty}</td>
              <td class="num">${fmtMoney(o.discount_amount)}</td>
              <td class="num">${fmtMoney(o.total_amount)}</td>
              <td class="num"><strong>${fmtMoney(o.profit)}</strong></td>
              <td><button class="btn btn-secondary btn-xs" onclick="viewSaleInvoice(${o.id})">In</button></td>
            </tr>`
          )
          .join("")
      : `<tr><td colspan="10" class="empty-state">Chưa có hóa đơn bán hàng trong kỳ.</td></tr>`;

    // Detailed Imports & VAT
    const itot = data.import_totals || {};
    document.getElementById("rep-imp-gross").textContent = fmtMoney(itot.total_gross || 0);
    document.getElementById("rep-imp-disc").textContent = fmtMoney((itot.total_item_discount || 0) + (itot.total_order_discount || 0));
    document.getElementById("rep-imp-vat").textContent = fmtMoney(itot.total_vat || 0);
    document.getElementById("rep-imp-payable").textContent = fmtMoney(itot.total_payable || 0);

    const iid = data.import_items_detail || [];
    document.getElementById("rep-imports-detail-body").innerHTML = iid.length
      ? iid
          .map(
            (r) => `<tr>
              <td>${esc(r.import_date)}</td>
              <td><strong>${esc(r.code)}</strong><div class="muted">${esc(r.invoice_no || "—")}</div></td>
              <td>${esc(r.supplier_name)}</td>
              <td><strong>${esc(r.medicine_name)}</strong><div class="muted">Lô: ${esc(r.batch_no)} · HSD: ${esc(r.expiry_date)}</div></td>
              <td class="num">${r.import_qty} ${esc(r.import_unit)}${r.conversion_factor > 1 ? `<div class="muted">(= ${r.quantity} ${esc(r.unit)})</div>` : ""}</td>
              <td class="num">${fmtMoney(r.import_unit_price)}</td>
              <td class="num">${r.discount_pct || 0}%</td>
              <td class="num">${r.vat_pct || 0}%</td>
              <td class="num"><strong>${fmtMoney(r.subtotal)}</strong></td>
            </tr>`
          )
          .join("")
      : `<tr><td colspan="9" class="empty-state">Chưa có phiếu nhập kho trong kỳ.</td></tr>`;

    // Detailed XNT
    const xnt = data.xnt_detail || [];
    document.getElementById("rep-xnt-body").innerHTML = xnt.length
      ? xnt
          .map(
            (r) => `<tr>
              <td><code>${esc(r.sku)}</code></td>
              <td><strong>${esc(r.name)}</strong></td>
              <td>${esc(r.category)}</td>
              <td>${esc(r.unit)}</td>
              <td class="num">${r.opening_stock}</td>
              <td class="num">${r.imported_qty > 0 ? `<span class="badge badge-ok">+${r.imported_qty}</span>` : "0"}</td>
              <td class="num">${r.sold_qty > 0 ? `<span class="badge badge-info">-${r.sold_qty}</span>` : "0"}</td>
              <td class="num">${r.stocktake_adj !== 0 ? (r.stocktake_adj > 0 ? `+${r.stocktake_adj}` : r.stocktake_adj) : "0"}</td>
              <td class="num"><strong>${r.closing_stock}</strong></td>
              <td class="num"><strong>${fmtMoney(r.closing_value)}</strong></td>
            </tr>`
          )
          .join("")
      : `<tr><td colspan="10" class="empty-state">Chưa có dữ liệu tồn kho.</td></tr>`;

    // Detailed Staff Report
    state.lastReportData = data;
    const staffRep = data.staff_report || [];
    document.getElementById("rep-staff-body").innerHTML = staffRep.length
      ? staffRep
          .map(
            (st) => `<tr>
              <td><strong>${esc(st.staff_name)}</strong></td>
              <td>${esc(st.role)}</td>
              <td class="num">${st.sale_orders_count}</td>
              <td class="num">${st.cancelled_count > 0 ? `<span class="badge badge-danger">${st.cancelled_count}</span>` : "0"}</td>
              <td class="num"><strong>${fmtMoney(st.revenue)}</strong></td>
              <td class="num">${fmtMoney(st.gross_profit)}</td>
              <td class="num">${st.margin_pct}%</td>
              <td class="num">${fmtMoney(st.aov)}</td>
              <td class="num"><span class="badge badge-info">${st.revenue_share_pct}%</span></td>
              <td class="num">${fmtMoney(st.estimated_commission)} <span class="muted">(${st.commission_pct}%)</span></td>
              <td class="num">${st.import_count} / ${st.stocktake_count}</td>
              <td><button class="btn btn-secondary btn-xs" onclick="filterReportByStaff('${esc(st.staff_name)}')">Xem đơn</button></td>
            </tr>`
          )
          .join("")
      : `<tr><td colspan="12" class="empty-state">Chưa có dữ liệu nhân viên trong kỳ.</td></tr>`;

    const stfFilter = document.getElementById("rep-staff-filter");
    const prevFilter = stfFilter.value;
    stfFilter.innerHTML =
      `<option value="">Tất cả nhân viên</option>` +
      staffRep.map((st) => `<option value="${esc(st.staff_name)}">${esc(st.staff_name)} (${st.sale_orders_count} đơn)</option>`).join("");
    if (prevFilter && staffRep.some((st) => st.staff_name === prevFilter)) stfFilter.value = prevFilter;
    renderReportStaffOrders();
    renderNetProfitReport(data);
  } catch (err) {
    toast(err.message, "error");
  }
}

function renderNetProfitReport(data) {
  const np = data.net_profit_report || {};
  const s = data.summary || {};
  const rev = Number(np.revenue || 0);
  const cogs = Number(np.cogs || 0);
  const gross = Number(np.gross_profit || 0);
  const otherInc = Number(np.other_income || 0);
  const opExp = Number(np.operating_expenses || 0);
  const stockAdj = Number(np.stocktake_adj_value || 0);
  const stockCnt = Number(np.stocktake_adj_count || 0);
  const net = Number(np.net_profit || 0);
  const netMargin = Number(np.net_margin_pct || 0);
  const estComm = Number(np.estimated_commission || 0);
  const netAfterComm = Number(np.net_profit_after_commission || 0);

  document.getElementById("rep-np-rev").textContent = fmtMoney(rev);
  document.getElementById("rep-np-rev-sub").textContent = `Thu nhập khác: ${fmtMoney(otherInc)}`;
  document.getElementById("rep-np-gross").textContent = fmtMoney(gross);
  document.getElementById("rep-np-gross-sub").textContent = `Giá vốn: ${fmtMoney(cogs)} · Biên gộp: ${s.margin_pct || 0}%`;
  document.getElementById("rep-np-exp").textContent = fmtMoney(opExp);
  const expItems = np.expense_breakdown || [];
  const incItems = np.other_income_breakdown || [];
  document.getElementById("rep-np-exp-sub").textContent = `${expItems.length} hạng mục chi (ngoài nhập hàng & trả nợ NCC)`;

  const netEl = document.getElementById("rep-np-net");
  netEl.textContent = fmtMoney(net);
  netEl.style.color = net < 0 ? "var(--danger, #dc2626)" : "var(--primary-dark, #047857)";
  document.getElementById("rep-np-net-sub").textContent = `Biên LN ròng: ${netMargin}% · Sau hoa hồng: ${fmtMoney(netAfterComm)}`;

  const fmtSigned = (val) => `${val > 0 ? "+" : val < 0 ? "-" : ""}${fmtMoney(Math.abs(val))}`;
  const pnlRows = [
    { label: "1. Doanh thu bán hàng thuần", desc: `${s.order_count || 0} đơn hàng hoàn thành`, val: rev, cls: "" },
    { label: "2. Giá vốn hàng bán (COGS FEFO)", desc: "Tính tự động theo lô xuất bán", val: -cogs, cls: "danger-text" },
    { label: "3. Lợi nhuận gộp (1 - 2)", desc: `Biên lợi nhuận gộp: ${s.margin_pct || 0}%`, val: gross, cls: "strong-row" },
    { label: "4. Thu nhập khác (+)", desc: "Phiếu thu ngoài bán hàng & thu nợ khách", val: otherInc, cls: "success-text" },
    { label: "5. Chi phí vận hành (-)", desc: "Phiếu chi ngoài nhập hàng & trả nợ NCC", val: -opExp, cls: "danger-text" },
    { label: "6. Chênh lệch kiểm kê kho đã cân bằng (±)", desc: `${stockCnt} phiếu kiểm kê đã cân bằng`, val: stockAdj, cls: "" },
    { label: "7. LỢI NHUẬN RÒNG (3 + 4 - 5 + 6)", desc: `Biên lợi nhuận ròng: ${netMargin}%`, val: net, cls: "total-row" },
    { label: "8. Hoa hồng nhân viên dự tính (tham khảo)", desc: "Tổng hoa hồng tạm tính từ bảng nhân viên", val: -estComm, cls: "muted" },
    { label: "9. Lợi nhuận ròng sau hoa hồng (tham khảo)", desc: "Chỉ tiêu tham khảo quản trị nội bộ", val: netAfterComm, cls: "muted" },
  ];

  document.getElementById("rep-np-pnl-body").innerHTML = pnlRows
    .map((r) => {
      const isTotal = r.cls === "total-row";
      const isStrong = r.cls === "strong-row";
      const rowStyle = isTotal
        ? "background:rgba(16, 185, 129, 0.12);font-weight:700;"
        : isStrong
          ? "background:rgba(15, 118, 110, 0.06);font-weight:600;"
          : "";
      const numStyle = r.val < 0 ? "color:#dc2626;" : isTotal ? "color:#047857;" : r.val > 0 && r.cls === "success-text" ? "color:#059669;" : "";
      return `<tr style="${rowStyle}">
        <td>${esc(r.label)}</td>
        <td class="muted">${esc(r.desc)}</td>
        <td class="num" style="${numStyle}">${fmtSigned(r.val)}</td>
      </tr>`;
    })
    .join("");

  const breakdownRows = [
    ...incItems.map((x) => ({ type: "Thu nhập khác (+)", badge: "badge-success", category: x.category, count: x.count, amount: x.amount, color: "#059669" })),
    ...expItems.map((x) => ({ type: "Chi phí vận hành (-)", badge: "badge-danger", category: x.category, count: x.count, amount: -x.amount, color: "#dc2626" })),
  ];
  document.getElementById("rep-np-exp-body").innerHTML = breakdownRows.length
    ? breakdownRows
        .map(
          (r) => `<tr>
            <td><span class="badge ${r.badge}">${esc(r.type)}</span></td>
            <td><strong>${esc(r.category)}</strong></td>
            <td class="num">${r.count}</td>
            <td class="num" style="color:${r.color};font-weight:600;">${fmtSigned(r.amount)}</td>
          </tr>`
        )
        .join("")
    : `<tr><td colspan="4" class="empty-state">Chưa phát sinh chi phí vận hành hoặc thu nhập khác trong kỳ.</td></tr>`;
}

function filterReportByStaff(staffName) {
  document.getElementById("rep-staff-filter").value = staffName;
  renderReportStaffOrders();
}

function renderReportStaffOrders() {
  const data = state.lastReportData;
  if (!data) return;
  const staffFilter = document.getElementById("rep-staff-filter").value;
  const orders = (data.sale_orders_detail || []).filter((o) => !staffFilter || o.staff_name === staffFilter);
  document.getElementById("rep-staff-orders-body").innerHTML = orders.length
    ? orders
        .map(
          (o) => `<tr>
            <td><button type="button" class="link-code-btn" onclick="viewSaleInvoice(${o.id})" title="Xem chi tiết đơn ${esc(o.code)}">${esc(o.code)}</button></td>
            <td>${esc(o.sale_date)}</td>
            <td><strong>${esc(o.staff_name)}</strong></td>
            <td>${esc(o.customer_name)}</td>
            <td>${esc(o.payment_method)}</td>
            <td class="num">${o.total_qty}</td>
            <td class="num">${fmtMoney(o.total_amount)}</td>
            <td class="num"><strong>${fmtMoney(o.profit)}</strong></td>
            <td><button class="btn btn-secondary btn-xs" onclick="viewSaleInvoice(${o.id})">In</button></td>
          </tr>`
        )
        .join("")
    : `<tr><td colspan="9" class="empty-state">Nhân viên này chưa phát sinh đơn bán nào trong kỳ.</td></tr>`;
}

function exportCsv(type) {
  const start = document.getElementById("rep-start").value;
  const end = document.getElementById("rep-end").value;
  downloadFile(`/api/reports/export?type=${type}&start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}`);
}

function exportExcelData(scope = "inventory", useReportDates = false) {
  const qs = new URLSearchParams({ scope });
  if (useReportDates) {
    const start = document.getElementById("rep-start")?.value || "";
    const end = document.getElementById("rep-end")?.value || "";
    if (start) qs.set("start", start);
    if (end) qs.set("end", end);
  }
  toast("Đang tạo file Excel (.xlsx)...");
  downloadFile(`/api/export/excel?${qs.toString()}`);
}

/* ============================================================================
 * TAB 4: PHÂN TÍCH KINH DOANH
 * ============================================================================ */
async function loadAnalytics() {
  const days = document.getElementById("ana-days").value;
  try {
    const data = await api(`/api/analytics?days=${days}`);
    renderTrendSvg(data.daily_trend);
    renderCategoryBars(data.categories);
    renderPeakHoursSvg(data.peak_hours);

    document.getElementById("ana-abc-pills").innerHTML = `
      <span class="badge badge-ok">Nhóm A: ${data.abc_summary.A} SP</span>
      <span class="badge badge-info">Nhóm B: ${data.abc_summary.B} SP</span>
      <span class="badge badge-muted">Nhóm C: ${data.abc_summary.C} SP</span>
    `;

    document.getElementById("ana-top-body").innerHTML = data.top_products
      .map(
        (p) => `<tr>
          <td><span class="badge ${p.abc_class === "A" ? "badge-ok" : p.abc_class === "B" ? "badge-info" : "badge-muted"}">${p.abc_class}</span></td>
          <td><strong>${esc(p.name)}</strong></td>
          <td class="num">${p.qty_sold} ${esc(p.unit)}</td>
          <td class="num">${fmtMoney(p.revenue)}</td>
          <td class="num"><strong>${fmtMoney(p.profit)}</strong></td>
          <td class="num">${p.margin_pct}%</td>
        </tr>`
      )
      .join("");

    document.getElementById("ana-reorder-body").innerHTML = data.reorder_suggestions.length
      ? data.reorder_suggestions
          .map(
            (r) => `<tr>
              <td><strong>${esc(r.name)}</strong></td>
              <td class="num">${r.valid_stock}</td>
              <td class="num">${r.daily_rate}/ngày</td>
              <td class="num"><span class="badge badge-info">+${r.suggested_qty} ${esc(r.unit)}</span></td>
              <td class="muted">${esc(r.reason)}</td>
            </tr>`
          )
          .join("")
      : `<tr><td colspan="5" class="empty-state">Tồn kho hiện tại cân đối với tốc độ bán.</td></tr>`;

    document.getElementById("ana-slow-body").innerHTML = data.slow_movers.length
      ? data.slow_movers
          .map(
            (s) => `<tr>
              <td><strong>${esc(s.name)}</strong></td>
              <td>${esc(s.category)}</td>
              <td class="num">${s.valid_stock} ${esc(s.unit)}</td>
              <td class="num">${s.qty_sold}</td>
            </tr>`
          )
          .join("")
      : `<tr><td colspan="4" class="empty-state">Không có hàng tồn đọng bán chậm.</td></tr>`;

    document.getElementById("ana-payments").innerHTML = data.payment_methods
      .map((pm) => `<div class="pill-box">💳 ${esc(pm.payment_method)}: <strong>${pm.orders}</strong> đơn (${fmtMoney(pm.revenue)})</div>`)
      .join("");
  } catch (err) {
    toast(err.message, "error");
  }
}

function renderTrendSvg(points) {
  const el = document.getElementById("chart-trend");
  if (!points.length) {
    el.innerHTML = `<div class="empty-state">Chưa đủ dữ liệu biểu đồ.</div>`;
    return;
  }
  const w = 560, h = 220, padL = 55, padR = 16, padT = 18, padB = 30;
  const maxY = Math.max(...points.map((p) => p.revenue), 100000);
  const stepX = points.length > 1 ? (w - padL - padR) / (points.length - 1) : 0;

  const toX = (i) => padL + i * stepX;
  const toY = (v) => padT + (h - padT - padB) * (1 - v / maxY);

  const revPts = points.map((p, i) => `${toX(i).toFixed(1)},${toY(p.revenue).toFixed(1)}`).join(" ");
  const profPts = points.map((p, i) => `${toX(i).toFixed(1)},${toY(p.profit).toFixed(1)}`).join(" ");
  const areaPts = `${padL},${h - padB} ${revPts} ${toX(points.length - 1).toFixed(1)},${h - padB}`;

  const xLabels = points
    .filter((_, i) => i === 0 || i === points.length - 1 || i % Math.max(1, Math.floor(points.length / 4)) === 0)
    .map((p) => {
      const idx = points.indexOf(p);
      return `<text x="${toX(idx)}" y="${h - 8}" font-size="10.5" fill="#64748b" text-anchor="middle">${p.day.slice(5)}</text>`;
    })
    .join("");

  el.innerHTML = `
    <svg viewBox="0 0 ${w} ${h}" style="width:100%;height:auto;">
      <line x1="${padL}" y1="${padT}" x2="${w - padR}" y2="${padT}" stroke="#e2e8f0" stroke-dasharray="3,3"/>
      <line x1="${padL}" y1="${(padT + h - padB) / 2}" x2="${w - padR}" y2="${(padT + h - padB) / 2}" stroke="#e2e8f0" stroke-dasharray="3,3"/>
      <line x1="${padL}" y1="${h - padB}" x2="${w - padR}" y2="${h - padB}" stroke="#cbd5e1"/>
      <text x="${padL - 6}" y="${padT + 4}" font-size="10.5" fill="#64748b" text-anchor="end">${Math.round(maxY / 1000)}k</text>
      <text x="${padL - 6}" y="${h - padB}" font-size="10.5" fill="#64748b" text-anchor="end">0</text>
      <polygon points="${areaPts}" fill="rgba(15, 118, 110, 0.12)" />
      <polyline points="${revPts}" fill="none" stroke="#0f766e" stroke-width="2.5" />
      <polyline points="${profPts}" fill="none" stroke="#10b981" stroke-width="2" stroke-dasharray="5,3" />
      ${points
        .map(
          (p, i) => `<circle cx="${toX(i)}" cy="${toY(p.revenue)}" r="3.5" fill="#0f766e">
            <title>${p.day}: Doanh thu ${fmtMoney(p.revenue)} | Lợi nhuận ${fmtMoney(p.profit)}</title>
          </circle>`
        )
        .join("")}
      ${xLabels}
    </svg>
    <div class="row-gap muted" style="justify-content:center;font-size:12px;">
      <span>🟢 Đường liền: Doanh thu</span> · <span>🟩 Đường nét đứt: Lợi nhuận gộp</span>
    </div>
  `;
}

function renderCategoryBars(cats) {
  const el = document.getElementById("chart-categories");
  if (!cats.length) {
    el.innerHTML = `<div class="empty-state">Chưa có dữ liệu nhóm thuốc.</div>`;
    return;
  }
  el.innerHTML = cats
    .map(
      (c) => `
      <div class="bar-row">
        <div class="bar-label">
          <span>${esc(c.category)} (${c.units_sold} SP)</span>
          <span>${fmtMoney(c.revenue)} (${c.share_pct}%)</span>
        </div>
        <div class="bar-track">
          <div class="bar-fill" style="width:${Math.max(4, c.share_pct)}%;"></div>
        </div>
      </div>
    `
    )
    .join("");
}

function renderPeakHoursSvg(hours) {
  const el = document.getElementById("chart-hours");
  if (!hours.length) {
    el.innerHTML = `<div class="empty-state">Chưa có dữ liệu khung giờ.</div>`;
    return;
  }
  const maxOrd = Math.max(...hours.map((h) => h.orders), 1);
  el.innerHTML = `
    <div style="display:flex;align-items:flex-end;gap:8px;height:150px;padding:12px 6px 0;border-bottom:1px solid var(--border);">
      ${hours
        .map((h) => {
          const pct = Math.max(10, Math.round((h.orders / maxOrd) * 100));
          return `
            <div style="flex:1;display:flex;flex-direction:column;align-items:center;gap:4px;" title="${h.hour}h: ${h.orders} đơn (${fmtMoney(h.revenue)})">
              <span style="font-size:11px;font-weight:700;color:var(--teal);">${h.orders}</span>
              <div style="width:100%;max-width:36px;height:${pct}%;background:linear-gradient(180deg,#14b8a6,#0f766e);border-radius:6px 6px 0 0;"></div>
              <span style="font-size:11px;color:var(--muted);">${h.hour}h</span>
            </div>
          `;
        })
        .join("")}
    </div>
  `;
}

/* ============================================================================
 * TAB 5: CHĂM SÓC KHÁCH HÀNG TỰ ĐỘNG (CRM)
 * ============================================================================ */
function setCrmSubTab(sub) {
  document.querySelectorAll("[data-crm-sub]").forEach((b) => b.classList.toggle("active", b.dataset.crmSub === sub));
  document.getElementById("crm-sub-queue").hidden = sub !== "queue";
  document.getElementById("crm-sub-rules").hidden = sub !== "rules";
  document.getElementById("crm-sub-customers").hidden = sub !== "customers";
}

async function loadCrmData() {
  try {
    const data = await api("/api/crm");
    state.customers = data.customers;
    state.crmLogs = data.logs;

    document.getElementById("crm-stat-total").textContent = data.stats.total_customers;
    document.getElementById("crm-stat-vip").textContent = `${data.stats.vip_gold_count} khách hạng VIP & Vàng`;
    document.getElementById("crm-stat-pending").textContent = data.stats.pending_tasks;
    document.getElementById("crm-stat-sent").textContent = data.stats.sent_tasks;
    document.getElementById("crm-stat-rules").textContent = data.stats.active_rules;

    const crmBadge = document.getElementById("badge-crm-pending");
    crmBadge.textContent = data.stats.pending_tasks;
    crmBadge.hidden = data.stats.pending_tasks === 0;

    renderCrmLogs(data.logs);
    renderCrmRules(data.rules);
    renderCustomerTable();
  } catch (err) {
    toast(err.message, "error");
  }
}

function renderCrmLogs(logs) {
  const statusMap = {
    pending: ["badge-warn", "Chờ gửi"],
    sent: ["badge-ok", "Đã gửi"],
    replied: ["badge-info", "Khách phản hồi"],
    skipped: ["badge-muted", "Bỏ qua"],
  };
  document.getElementById("crm-logs-body").innerHTML = logs.length
    ? logs
        .map((l) => {
          const [cls, label] = statusMap[l.status] || ["badge-muted", l.status];
          const zaloPhone = (l.customer_phone || "").replace(/\D/g, "");
          return `<tr>
            <td>
              <strong>${esc(l.customer_name)}</strong>
              <div class="muted">${esc(l.customer_phone)} · ${esc(l.tier)}</div>
            </td>
            <td><strong>${esc(l.rule_name)}</strong><div class="muted">${esc(l.scheduled_date)}</div></td>
            <td>
              <div style="font-size:12.5px;">${esc(l.message)}</div>
              ${l.customer_reply ? `<div class="muted" style="margin-top:4px;">💬 Phản hồi: <em>${esc(l.customer_reply)}</em></div>` : ""}
            </td>
            <td>${esc(l.channel)}</td>
            <td><span class="badge ${cls}">${label}</span></td>
            <td>
              <div class="row-gap wrap">
                <a class="btn btn-secondary btn-xs" href="https://zalo.me/${esc(zaloPhone)}" target="_blank" rel="noopener" onclick="openCrmZalo(${l.id})">💬 Zalo</a>
                <button class="btn btn-secondary btn-xs" onclick="copyCrmLog(${l.id})">Copy</button>
                ${
                  l.status === "pending"
                    ? `<button class="btn btn-primary btn-xs" onclick="setCrmLogStatus(${l.id}, 'sent')">Đã gửi</button>`
                    : `<button class="btn btn-ghost btn-xs" onclick="recordCrmReply(${l.id})">+ Ghi phản hồi</button>`
                }
              </div>
            </td>
          </tr>`;
        })
        .join("")
    : `<tr><td colspan="6" class="empty-state">Chưa có nhiệm vụ chăm sóc nào. Bấm "Quét &amp; Tạo CSKH ngay".</td></tr>`;
}

function renderCrmRules(rules) {
  document.getElementById("crm-rules-grid").innerHTML = rules
    .map(
      (r) => `
      <div class="rule-card">
        <div class="rule-card-head">
          <div>
            <strong>${esc(r.name)}</strong>
            <div class="muted">${esc(r.description || "")}</div>
          </div>
          <label class="checkbox-label">
            <input type="checkbox" id="rule-active-${r.id}" ${r.is_active ? "checked" : ""} />
            <strong>Bật tự động</strong>
          </label>
        </div>
        <div class="form-grid-2" style="margin-bottom:8px;">
          <div>
            <label class="field-label">Kích hoạt sau (ngày)</label>
            <input type="number" class="input" id="rule-delay-${r.id}" value="${r.delay_days}" min="0" />
          </div>
          <div>
            <label class="field-label">Kênh gửi</label>
            <input type="text" class="input" id="rule-channel-${r.id}" value="${esc(r.channel)}" />
          </div>
        </div>
        <div>
          <label class="field-label">Mẫu tin nhắn (biến hỗ trợ: {ten_kh}, {ten_thuoc}, {diem}, {so_ngay})</label>
          <textarea class="rule-msg-preview" id="rule-tpl-${r.id}">${esc(r.template)}</textarea>
        </div>
        <div style="text-align:right;margin-top:8px;">
          <button class="btn btn-primary btn-sm" onclick="saveCrmRule(${r.id})">Lưu kịch bản</button>
        </div>
      </div>
    `
    )
    .join("");
}

function renderCustomerTable() {
  const q = (document.getElementById("crm-cust-search").value || "").trim().toLowerCase();
  const list = state.customers.filter(
    (c) =>
      !q ||
      c.name.toLowerCase().includes(q) ||
      c.phone.toLowerCase().includes(q) ||
      (c.health_note || "").toLowerCase().includes(q)
  );
  document.getElementById("crm-customers-body").innerHTML = list
    .map(
      (c) => {
        const zp = (c.phone || "").replace(/\D/g, "");
        return `<tr>
        <td><strong>${esc(c.name)}</strong></td>
        <td>
          ${esc(c.phone)}
          ${zp ? `<a class="btn btn-secondary btn-xs" style="margin-left:6px;" href="https://zalo.me/${esc(zp)}" target="_blank" rel="noopener">Zalo</a>` : ""}
          <button type="button" class="btn btn-primary btn-xs" style="margin-left:4px;" onclick="sendTestCrmForCustomer(${c.id})">✉ Tin test</button>
          <button type="button" class="btn btn-secondary btn-xs" style="margin-left:4px;" onclick="viewCustomerOrders(${c.id})">📜 Đơn cũ</button>
        </td>
        <td>${esc(c.birthday || "—")}</td>
        <td><span class="badge ${c.tier === "VIP" ? "badge-rx" : c.tier === "Vàng" ? "badge-warn" : "badge-info"}">${esc(c.tier)}</span></td>
        <td class="num"><strong>${c.points}</strong></td>
        <td class="num">${c.visit_count}</td>
        <td class="num"><strong>${fmtMoney(c.total_spent)}</strong></td>
        <td class="muted">${esc(c.health_note || "—")}</td>
      </tr>`;
      }
    )
    .join("");
}

async function runCrmScan() {
  try {
    const res = await api("/api/crm/run", { method: "POST" });
    toast(`Đã quét kịch bản tự động: tạo mới ${res.created_tasks} tin nhắn chăm sóc!`);
    loadCrmData();
    loadOverview();
  } catch (err) {
    toast(err.message, "error");
  }
}

async function sendAllPendingCrm() {
  try {
    const res = await api("/api/crm/send-all", { method: "POST" });
    toast(`Đã gửi tự động ${res.sent_count} tin nhắn CSKH!`);
    loadCrmData();
    loadOverview();
  } catch (err) {
    toast(err.message, "error");
  }
}

async function saveCrmRule(ruleId) {
  try {
    await api(`/api/crm/rules/${ruleId}`, {
      method: "PUT",
      body: JSON.stringify({
        is_active: document.getElementById(`rule-active-${ruleId}`).checked ? 1 : 0,
        delay_days: Number(document.getElementById(`rule-delay-${ruleId}`).value),
        channel: document.getElementById(`rule-channel-${ruleId}`).value,
        template: document.getElementById(`rule-tpl-${ruleId}`).value,
      }),
    });
    toast("Đã cập nhật kịch bản chăm sóc tự động.");
    loadCrmData();
  } catch (err) {
    toast(err.message, "error");
  }
}

async function setCrmLogStatus(logId, status) {
  try {
    await api(`/api/crm/logs/${logId}`, { method: "PUT", body: JSON.stringify({ status }) });
    toast("Đã cập nhật trạng thái chăm sóc.");
    loadCrmData();
    loadOverview();
  } catch (err) {
    toast(err.message, "error");
  }
}

async function recordCrmReply(logId) {
  const reply = prompt("Nhập nội dung phản hồi của khách hàng:");
  if (reply === null) return;
  try {
    await api(`/api/crm/logs/${logId}`, {
      method: "PUT",
      body: JSON.stringify({ status: "replied", customer_reply: reply }),
    });
    toast("Đã lưu phản hồi của khách hàng.");
    loadCrmData();
  } catch (err) {
    toast(err.message, "error");
  }
}

function copyCrmLog(logId) {
  const item = state.crmLogs.find((x) => x.id === logId);
  if (!item) return;
  navigator.clipboard?.writeText(item.message).then(
    () => toast("Đã sao chép nội dung tin nhắn!"),
    () => toast("Không thể sao chép tự động.", "error")
  );
}

function openCrmZalo(logId) {
  const item = state.crmLogs.find((x) => x.id === logId);
  if (!item) return;
  navigator.clipboard?.writeText(item.message).then(
    () => toast("Đã copy sẵn tin nhắn chăm sóc — dán (Ctrl+V) vào khung chat Zalo nhé!"),
    () => {}
  );
}

async function sendTestCrmForCustomer(customerId) {
  try {
    const log = await api("/api/crm/test", {
      method: "POST",
      body: JSON.stringify({ customer_id: customerId }),
    });
    navigator.clipboard?.writeText(log.message).catch(() => {});
    toast(`Đã tạo tin nhắn CSKH test cho ${log.customer_name} (${log.customer_phone})!`);
    await loadCrmData();
    setCrmSubTab("queue");
  } catch (err) {
    toast(err.message, "error");
  }
}

/* ============================================================================
 * TAB 6: CÔNG NỢ & SỔ QUỸ THU - CHI
 * ============================================================================ */
function setFinSubTab(sub) {
  document.querySelectorAll("[data-fin-sub]").forEach((b) => b.classList.toggle("active", b.dataset.finSub === sub));
  const isCashbookArea = sub === "cashbook" || sub === "receipt" || sub === "payment";
  document.getElementById("fin-sub-cashbook").hidden = !isCashbookArea;
  document.getElementById("fin-sub-cust-debt").hidden = sub !== "cust-debt";
  document.getElementById("fin-sub-sup-debt").hidden = sub !== "sup-debt";
  const attSub = document.getElementById("fin-sub-attendance");
  if (attSub) attSub.hidden = sub !== "attendance";
  const paySub = document.getElementById("fin-sub-payroll");
  if (paySub) paySub.hidden = sub !== "payroll";
  if (isCashbookArea) {
    const typeEl = document.getElementById("fin-type");
    const targetType = sub === "receipt" ? "receipt" : sub === "payment" ? "payment" : "";
    if (typeEl) typeEl.value = targetType;
    const catEl = document.getElementById("fin-category");
    if (catEl) catEl.value = "";
    _syncFinListTitle(targetType);
    loadFinanceData();
  } else if (sub === "attendance") {
    loadAttendanceData();
  } else if (sub === "payroll") {
    loadPayrollData();
  }
}

function _syncFinListTitle(eType) {
  const titleEl = document.getElementById("fin-list-title");
  if (!titleEl) return;
  if (eType === "receipt") titleEl.textContent = "💚 Danh sách Phiếu Thu (+)";
  else if (eType === "payment") titleEl.textContent = "🧾 Danh sách Phiếu Chi (-)";
  else titleEl.textContent = "📒 Danh sách chứng từ Thu - Chi";
}

function onFinTypeChange() {
  const eType = document.getElementById("fin-type")?.value || "";
  const sub = eType === "receipt" ? "receipt" : eType === "payment" ? "payment" : "cashbook";
  document.querySelectorAll("[data-fin-sub]").forEach((b) => b.classList.toggle("active", b.dataset.finSub === sub));
  _syncFinListTitle(eType);
  const catEl = document.getElementById("fin-category");
  if (catEl) catEl.value = "";
  loadFinanceData();
}

function setFinDatePreset(days) {
  const end = new Date();
  const start = days === 1 ? new Date() : new Date(Date.now() - (days - 1) * 86400000);
  document.getElementById("fin-start").value = start.toISOString().slice(0, 10);
  document.getElementById("fin-end").value = end.toISOString().slice(0, 10);
  loadFinanceData();
}

function resetFinanceFilters() {
  document.getElementById("fin-end").value = new Date().toISOString().slice(0, 10);
  document.getElementById("fin-start").value = new Date(Date.now() - 30 * 86400000).toISOString().slice(0, 10);
  document.getElementById("fin-type").value = "";
  document.getElementById("fin-category").value = "";
  document.getElementById("fin-method").value = "";
  document.getElementById("fin-staff").value = "";
  document.getElementById("fin-search").value = "";
  document.querySelectorAll("[data-fin-sub]").forEach((b) => b.classList.toggle("active", b.dataset.finSub === "cashbook"));
  _syncFinListTitle("");
  loadFinanceData();
}

async function loadFinanceData() {
  try {
    await loadStaffOptions();
    const staffFilterSel = document.getElementById("fin-staff");
    if (staffFilterSel) {
      const prevStaff = staffFilterSel.value;
      staffFilterSel.innerHTML =
        `<option value="">Tất cả nhân viên</option>` +
        state.staff.map((s) => `<option value="${esc(s.name)}">${esc(s.name)}</option>`).join("");
      staffFilterSel.value = prevStaff;
    }

    const sEl = document.getElementById("fin-start");
    const eEl = document.getElementById("fin-end");
    if (eEl && !eEl.value) eEl.value = new Date().toISOString().slice(0, 10);
    if (sEl && !sEl.value) sEl.value = new Date(Date.now() - 30 * 86400000).toISOString().slice(0, 10);

    const params = new URLSearchParams();
    if (sEl?.value) params.set("start", sEl.value);
    if (eEl?.value) params.set("end", eEl.value);
    const eType = document.getElementById("fin-type")?.value || "";
    const cat = document.getElementById("fin-category")?.value || "";
    const method = document.getElementById("fin-method")?.value || "";
    const staff = document.getElementById("fin-staff")?.value || "";
    const q = (document.getElementById("fin-search")?.value || "").trim();
    if (eType) params.set("type", eType);
    if (cat) params.set("category", cat);
    if (method) params.set("method", method);
    if (staff) params.set("staff", staff);
    if (q) params.set("q", q);

    const data = await api(`/api/finance?${params.toString()}`);

    const catSel = document.getElementById("fin-category");
    if (catSel && Array.isArray(data.categories)) {
      const recCats = ["Bán hàng", "Thu nợ khách hàng", "Thu khác", "Thu tiền hoàn / khuyến mãi NCC", "Góp vốn bổ sung"];
      const payCats = [
        "Nhập hàng", "Trả nợ NCC", "Chi phí điện nước / Internet",
        "Thuê mặt bằng nhà thuốc", "Lương & Hoa hồng nhân viên",
        "Mua vật tư tiêu hao", "Chi khác",
      ];
      const baseCats = eType === "receipt" ? recCats : eType === "payment" ? payCats : [...recCats.slice(0, 3), ...payCats];
      const mergedCats = [...baseCats];
      if (!eType) {
        data.categories.forEach((c) => {
          if (!mergedCats.includes(c)) mergedCats.push(c);
        });
      }
      catSel.innerHTML =
        `<option value="">Tất cả hạng mục</option>` +
        mergedCats.map((c) => `<option value="${esc(c)}">${esc(c)}</option>`).join("");
      catSel.value = mergedCats.includes(cat) ? cat : "";
    }

    const sm = data.summary || {};
    const fs = data.filtered_summary || { count: 0, receipts: 0, payments: 0 };
    const sumPill = document.getElementById("fin-filter-summary");
    if (sumPill) {
      sumPill.textContent = `${fs.count} chứng từ · Thu: +${fmtMoney(fs.receipts)} · Chi: -${fmtMoney(fs.payments)}`;
    }

    document.getElementById("fin-kpi-receipt").textContent = fmtMoney(sm.total_receipts);
    document.getElementById("fin-kpi-payment").textContent = fmtMoney(sm.total_payments);
    document.getElementById("fin-kpi-net").textContent = fmtMoney(sm.net_cashflow);
    document.getElementById("fin-kpi-split").textContent = `TM: ${fmtMoney(sm.cash_balance)} · CK/Thẻ: ${fmtMoney(sm.bank_balance)}`;
    document.getElementById("fin-kpi-debt").textContent = fmtMoney((sm.total_customer_debt || 0) + (sm.total_supplier_debt || 0));
    document.getElementById("fin-kpi-debt-sub").textContent =
      `Khách nợ: ${fmtMoney(sm.total_customer_debt)} · Nợ NCC: ${fmtMoney(sm.total_supplier_debt)}`;

    document.getElementById("fin-tab-cust-cnt").textContent = String(sm.customer_debt_count || 0);
    document.getElementById("fin-tab-sup-cnt").textContent = String(sm.supplier_debt_count || 0);

    const entries = data.entries || [];
    document.getElementById("fin-cashbook-body").innerHTML = entries.length
      ? entries
          .map((e) => {
            const isRec = e.entry_type === "receipt";
            return `<tr>
              <td><code>${esc(e.code)}</code></td>
              <td>${esc(e.entry_date)}</td>
              <td><span class="badge ${isRec ? "badge-ok" : "badge-warn"}">${isRec ? "Phiếu thu (+)" : "Phiếu chi (-)"}</span></td>
              <td>${esc(e.category)}</td>
              <td><strong>${esc(e.target_name || "—")}</strong></td>
              <td>${esc(e.payment_method)}</td>
              <td class="num"><strong style="color:${isRec ? "#047857" : "#b45309"};">${isRec ? "+" : "-"}${fmtMoney(e.amount)}</strong></td>
              <td>${esc(e.staff_name)}</td>
              <td class="muted">${esc(e.note || "—")}</td>
            </tr>`;
          })
          .join("")
      : `<tr><td colspan="9" class="empty-state">Chưa có chứng từ thu chi nào trong kỳ lọc.</td></tr>`;

    const cDebts = data.customer_debts || [];
    document.getElementById("fin-cust-debt-body").innerHTML = cDebts.length
      ? cDebts
          .map(
            (d) => `<tr>
              <td><strong>${esc(d.customer_name)}</strong></td>
              <td>${esc(d.customer_phone || "—")}</td>
              <td class="num">${d.unpaid_orders_count}</td>
              <td class="num">${fmtMoney(d.total_amount)}</td>
              <td class="num">${fmtMoney(d.paid_amount)}</td>
              <td class="num"><strong style="color:#dc2626;">${fmtMoney(d.debt_amount)}</strong></td>
              <td>${esc(d.last_sale_date || "—")}</td>
              <td>
                <button type="button" class="btn btn-emerald btn-xs"
                        onclick="openSettleDebtModal('customer', ${d.customer_id || 'null'}, null, ${d.debt_amount}, '${esc(d.customer_name)}')">
                  💵 Thu nợ
                </button>
              </td>
            </tr>`
          )
          .join("")
      : `<tr><td colspan="8" class="empty-state">Hiện không có khách hàng nào còn công nợ.</td></tr>`;

    const uSales = data.unpaid_sale_orders || [];
    document.getElementById("fin-unpaid-sales-body").innerHTML = uSales.length
      ? uSales
          .map(
            (o) => `<tr>
              <td><button type="button" class="link-code-btn" onclick="viewSaleInvoice(${o.id})">${esc(o.code)}</button></td>
              <td>${esc(o.sale_date)}</td>
              <td><strong>${esc(o.customer_name || "Khách lẻ")}</strong></td>
              <td class="num">${fmtMoney(o.total_amount)}</td>
              <td class="num">${fmtMoney(o.paid_amount)}</td>
              <td class="num"><strong style="color:#dc2626;">${fmtMoney(o.debt_amount)}</strong></td>
              <td>
                <button type="button" class="btn btn-primary btn-xs"
                        onclick="openSettleDebtModal('customer', ${o.customer_id || 'null'}, ${o.id}, ${o.debt_amount}, '${esc(o.customer_name)} · ${esc(o.code)}')">
                  Thu đơn này
                </button>
              </td>
            </tr>`
          )
          .join("")
      : `<tr><td colspan="7" class="empty-state">Không có hóa đơn bán hàng nào còn nợ.</td></tr>`;

    const sDebts = data.supplier_debts || [];
    document.getElementById("fin-sup-debt-body").innerHTML = sDebts.length
      ? sDebts
          .map(
            (d) => `<tr>
              <td><strong>${esc(d.supplier_name)}</strong></td>
              <td class="muted">${esc(d.rep_name || "—")}${d.rep_phone ? ` · ${esc(d.rep_phone)}` : ""}</td>
              <td class="num">${d.unpaid_imports_count}</td>
              <td class="num">${fmtMoney(d.total_amount)}</td>
              <td class="num">${fmtMoney(d.paid_amount)}</td>
              <td class="num"><strong style="color:#b45309;">${fmtMoney(d.debt_amount)}</strong></td>
              <td>${esc(d.last_import_date || "—")}</td>
              <td>
                <button type="button" class="btn btn-primary btn-xs"
                        onclick="openSettleDebtModal('supplier', ${d.supplier_id || 'null'}, null, ${d.debt_amount}, '${esc(d.supplier_name)}')">
                  💳 Trả nợ NCC
                </button>
              </td>
            </tr>`
          )
          .join("")
      : `<tr><td colspan="8" class="empty-state">Hiện không còn công nợ phải trả Nhà cung cấp.</td></tr>`;

    const uImps = data.unpaid_import_orders || [];
    document.getElementById("fin-unpaid-imports-body").innerHTML = uImps.length
      ? uImps
          .map(
            (imp) => `<tr>
              <td><button type="button" class="link-code-btn" onclick="viewImportDetail(${imp.id})">${esc(imp.code)}</button></td>
              <td>${esc(imp.import_date)}</td>
              <td><strong>${esc(imp.supplier_name)}</strong></td>
              <td>${esc(imp.invoice_no || "—")}</td>
              <td class="num">${fmtMoney(imp.total_amount)}</td>
              <td class="num">${fmtMoney(imp.paid_amount)}</td>
              <td class="num"><strong style="color:#b45309;">${fmtMoney(imp.debt_amount)}</strong></td>
              <td>
                <button type="button" class="btn btn-primary btn-xs"
                        onclick="openSettleDebtModal('supplier', ${imp.supplier_id || 'null'}, ${imp.id}, ${imp.debt_amount}, '${esc(imp.supplier_name)} · ${esc(imp.code)}')">
                  Trả phiếu này
                </button>
              </td>
            </tr>`
          )
          .join("")
      : `<tr><td colspan="8" class="empty-state">Không có phiếu nhập nào còn công nợ.</td></tr>`;
  } catch (err) {
    toast(err.message, "error");
  }
}

function openCashbookModal(entryType) {
  const isRec = entryType === "receipt";
  document.getElementById("cb-type").value = entryType;
  document.getElementById("modal-cb-title").textContent = isRec ? "💚 Lập Phiếu Thu mới" : "🧾 Lập Phiếu Chi mới";
  document.getElementById("cb-date").value = new Date().toISOString().slice(0, 10);
  document.getElementById("cb-amount").value = "";
  document.getElementById("cb-target").value = "";
  document.getElementById("cb-note").value = "";
  const cats = isRec
    ? ["Thu khác", "Thu tiền hoàn / khuyến mãi NCC", "Góp vốn bổ sung"]
    : ["Chi phí điện nước / Internet", "Thuê mặt bằng nhà thuốc", "Lương & Hoa hồng nhân viên", "Mua vật tư tiêu hao", "Chi khác"];
  document.getElementById("cb-category").innerHTML = cats.map((c) => `<option>${esc(c)}</option>`).join("");
  const staffSel = document.getElementById("cb-staff");
  if (staffSel && state.staff.length) {
    staffSel.innerHTML = state.staff.map((s) => `<option value="${esc(s.name)}">${esc(s.name)}</option>`).join("");
  }
  openModal("modal-cashbook");
}

async function submitCashbookEntry(e) {
  e.preventDefault();
  const amount = parseMoney(document.getElementById("cb-amount").value);
  if (amount <= 0) {
    toast("Vui lòng nhập số tiền lớn hơn 0.", "error");
    return;
  }
  try {
    const created = await api("/api/finance/entries", {
      method: "POST",
      body: JSON.stringify({
        entry_type: document.getElementById("cb-type").value,
        entry_date: document.getElementById("cb-date").value,
        payment_method: document.getElementById("cb-method").value,
        category: document.getElementById("cb-category").value,
        target_name: document.getElementById("cb-target").value || "Quỹ nhà thuốc",
        amount,
        staff_name: document.getElementById("cb-staff").value || "Trần Thơm",
        note: document.getElementById("cb-note").value,
      }),
    });
    toast(`Đã lập ${created.entry_type === "receipt" ? "Phiếu thu" : "Phiếu chi"} ${created.code}!`);
    closeModal("modal-cashbook");
    await loadFinanceData();
    loadOverview();
  } catch (err) {
    toast(err.message, "error");
  }
}

function openSettleDebtModal(kind, targetId, orderId, maxAmount, label) {
  document.getElementById("sd-kind").value = kind;
  document.getElementById("sd-target-id").value = targetId ? String(targetId) : "";
  document.getElementById("sd-order-id").value = orderId ? String(orderId) : "";
  document.getElementById("modal-sd-title").textContent =
    kind === "customer" ? "💵 Thu nợ Khách hàng" : "💳 Trả nợ Nhà cung cấp";
  document.getElementById("sd-info").innerHTML = `Đối tượng: <strong>${esc(label)}</strong> · Số nợ còn: <strong>${fmtMoney(maxAmount)}</strong>`;
  document.getElementById("sd-amount").value = fmtDots(maxAmount);
  document.getElementById("sd-method").value = kind === "customer" ? "Tiền mặt" : "Chuyển khoản - MB (Hộ KD)";
  document.getElementById("sd-note").value = "";
  openModal("modal-settle-debt");
}

async function submitSettleDebt(e) {
  e.preventDefault();
  const kind = document.getElementById("sd-kind").value;
  const targetId = document.getElementById("sd-target-id").value;
  const orderId = document.getElementById("sd-order-id").value;
  const amount = parseMoney(document.getElementById("sd-amount").value);
  if (amount <= 0) {
    toast("Số tiền thanh toán phải lớn hơn 0.", "error");
    return;
  }
  const url = kind === "customer" ? "/api/finance/settle-customer" : "/api/finance/settle-supplier";
  const body = {
    amount,
    payment_method: document.getElementById("sd-method").value,
    note: document.getElementById("sd-note").value,
  };
  if (kind === "customer") {
    if (targetId) body.customer_id = Number(targetId);
    if (orderId) body.sale_order_id = Number(orderId);
  } else {
    if (targetId) body.supplier_id = Number(targetId);
    if (orderId) body.import_order_id = Number(orderId);
  }
  try {
    const res = await api(url, { method: "POST", body: JSON.stringify(body) });
    toast(`Đã thanh toán ${fmtMoney(res.settled_amount)} · Chứng từ ${res.cashbook_entry.code}!`);
    closeModal("modal-settle-debt");
    await loadFinanceData();
    loadOverview();
  } catch (err) {
    toast(err.message, "error");
  }
}

/* ============================================================================
 * TÍNH LƯƠNG NHÂN VIÊN (PAYROLL)
 * ============================================================================ */
async function loadPayrollData() {
  const mEl = document.getElementById("pay-month");
  if (mEl && !mEl.value) {
    mEl.value = new Date().toISOString().slice(0, 7);
  }
  const monthStr = mEl?.value || new Date().toISOString().slice(0, 7);
  try {
    const data = await api(`/api/payroll?month=${encodeURIComponent(monthStr)}`);
    state.payrollData = data;
    renderPayrollTable(data);
  } catch (err) {
    toast(err.message, "error");
  }
}

function renderPayrollTable(data) {
  const items = data?.items || [];
  const s = data?.summary || {};
  const lbl = document.getElementById("pay-table-month-label");
  if (lbl) lbl.textContent = data?.month || "";

  const firstMode = items.find((x) => x.status !== "paid")?.pay_unused_leave ?? items[0]?.pay_unused_leave ?? true;
  const unusedChk = document.getElementById("pay-unused-leave");
  if (unusedChk) unusedChk.checked = !!firstMode;
  const firstMult = items.find((x) => x.status !== "paid")?.overtime_multiplier ?? items[0]?.overtime_multiplier ?? 1;
  const multSel = document.getElementById("pay-ot-mult");
  if (multSel) multSel.value = String(firstMult);

  document.getElementById("pay-kpi-fixed").textContent = fmtMoney(s.total_fixed || 0);
  document.getElementById("pay-kpi-comm").textContent = fmtMoney(s.total_commission || 0);
  document.getElementById("pay-kpi-net").textContent = fmtMoney(s.total_net || 0);
  document.getElementById("pay-kpi-count").textContent = `${s.staff_count || 0} nhân viên · Tháng ${data?.month_days || 30} ngày`;
  document.getElementById("pay-kpi-unpaid").textContent = fmtMoney(s.unpaid_total || 0);
  document.getElementById("pay-kpi-paid-sub").textContent = `Đã chi: ${fmtMoney(s.paid_total || 0)}`;

  document.getElementById("pay-rows-body").innerHTML = items.length
    ? items
        .map((it) => {
          const isPaid = it.status === "paid";
          const disAttr = isPaid ? "disabled" : "";
          const otAmt = Number(it.overtime_amount || 0);
          return `
            <tr data-pay-sid="${it.staff_id}" data-pay-rev="${it.sales_revenue}" data-pay-commpct="${it.commission_pct}" data-pay-status="${esc(it.status)}" data-pay-unused="${it.pay_unused_leave ? 1 : 0}" data-pay-otmult="${it.overtime_multiplier ?? 1}">
              <td>
                <strong>${esc(it.staff_name)}</strong>
                <div class="muted" style="font-size:11.5px;">${esc(it.role)}</div>
              </td>
              <td class="num">
                <input type="text" inputmode="numeric" class="input input-num-sm pay-base" style="width:118px;" value="${fmtDots(it.base_salary)}" ${disAttr} oninput="formatMoneyInput(this); recalcPayrollRow(this)" />
                <div class="muted pay-rate-hint" style="font-size:11px;margin-top:2px;">
                  ${fmtDots(it.daily_rate)}₫/ngày · ${fmtDots(it.hourly_rate)}₫/giờ
                </div>
              </td>
              <td class="num">
                <input type="text" inputmode="numeric" class="input input-num-sm pay-resp" style="width:98px;" value="${fmtDots(it.responsibility_allowance)}" ${disAttr} oninput="formatMoneyInput(this); recalcPayrollRow(this)" />
              </td>
              <td>
                <div class="row-gap" style="gap:3px;font-size:12px;">
                  <input type="number" step="0.5" min="0" max="31" class="input input-num-sm pay-act" style="width:50px;padding:3px 5px;" value="${it.actual_days}" ${disAttr} oninput="recalcPayrollRow(this)" title="Số ngày đi làm thực tế" />
                  <span class="muted">/</span>
                  <input type="number" step="1" min="28" max="31" class="input input-num-sm pay-std" style="width:46px;padding:3px 5px;" value="${it.standard_days}" ${disAttr} oninput="recalcPayrollRow(this)" title="Tổng số ngày của tháng" />
                  <span class="muted">+</span>
                  <input type="number" step="0.5" min="0" max="10" class="input input-num-sm pay-leave" style="width:44px;padding:3px 5px;" value="${it.paid_leave_days ?? 2}" ${disAttr} oninput="recalcPayrollRow(this)" title="Ngày nghỉ phép nguyên lương/tháng" />
                </div>
                <div class="muted pay-days-hint" style="font-size:11px;margin-top:2px;">
                  Tính lương: <strong>${it.effective_days}</strong> ngày (${fmtMoney(it.prorated_base)})
                </div>
              </td>
              <td>
                <input type="number" step="0.5" min="-200" max="200" class="input input-num-sm pay-ot" style="width:76px;padding:4px 6px;" value="${it.overtime_hours ?? 0}" ${disAttr} oninput="recalcPayrollRow(this)" title="Nhập số dương nếu tăng ca, số âm nếu thiếu giờ" />
                <div class="muted pay-ot-hint" style="font-size:11px;margin-top:2px;">
                  ${otAmt >= 0 ? "+" : "-"}${fmtMoney(Math.abs(otAmt))}
                </div>
              </td>
              <td class="num">
                <div><strong>${fmtMoney(it.commission_amount)}</strong> <span class="muted">(${it.commission_pct}%)</span></div>
                <div class="muted" style="font-size:11px;">DS: ${fmtMoney(it.sales_revenue)} (${it.orders_count} đơn)</div>
              </td>
              <td>
                <div style="display:flex;flex-direction:column;gap:4px;">
                  <input type="text" inputmode="numeric" class="input input-num-sm pay-bonus" style="width:105px;padding:3px 6px;" value="${fmtDots(it.bonus)}" ${disAttr} oninput="formatMoneyInput(this); recalcPayrollRow(this)" placeholder="Thưởng +" title="Thưởng thêm (+)" />
                  <input type="text" inputmode="numeric" class="input input-num-sm pay-ded" style="width:105px;padding:3px 6px;" value="${fmtDots(it.deduction)}" ${disAttr} oninput="formatMoneyInput(this); recalcPayrollRow(this)" placeholder="Trừ −" title="Khấu trừ / Tạm ứng (−)" />
                </div>
              </td>
              <td class="num"><strong class="pay-net" style="color:#047857;font-size:14px;">${fmtMoney(it.net_salary)}</strong></td>
              <td>
                ${
                  isPaid
                    ? `<span class="badge badge-ok">Đã chi${it.cashbook_code ? ` · ${esc(it.cashbook_code)}` : ""}</span>`
                    : `<span class="badge badge-warn">Chưa chi</span>`
                }
              </td>
              <td>
                ${
                  isPaid
                    ? `<span class="muted" style="font-size:11.5px;">${esc((it.paid_at || "").slice(0, 10))}</span>`
                    : `<button type="button" class="btn btn-primary btn-xs" onclick="paySingleStaffPayroll(${it.staff_id}, '${esc(it.staff_name)}')">💵 Chi lương</button>`
                }
              </td>
            </tr>
          `;
        })
        .join("")
    : `<tr><td colspan="10" class="empty-state">Chưa có nhân viên hoạt động.</td></tr>`;
}

function _computePayrollRowMetrics(tr) {
  const base = parseMoney(tr.querySelector(".pay-base")?.value);
  const resp = parseMoney(tr.querySelector(".pay-resp")?.value);
  const act = Math.max(0, Number(tr.querySelector(".pay-act")?.value) || 0);
  const std = Math.max(1, Number(tr.querySelector(".pay-std")?.value) || 30);
  const leave = Math.max(0, Number(tr.querySelector(".pay-leave")?.value) || 0);
  const otHrs = Number(tr.querySelector(".pay-ot")?.value) || 0;
  const isPaid = tr.dataset.payStatus === "paid";
  const payUnused = isPaid
    ? tr.dataset.payUnused === "1"
    : !!document.getElementById("pay-unused-leave")?.checked;
  const otMult = isPaid
    ? Number(tr.dataset.payOtmult) || 1
    : Number(document.getElementById("pay-ot-mult")?.value) || 1;
  const rev = Number(tr.dataset.payRev) || 0;
  const commPct = Number(tr.dataset.payCommpct) || 0;
  const bonus = parseMoney(tr.querySelector(".pay-bonus")?.value);
  const ded = parseMoney(tr.querySelector(".pay-ded")?.value);

  const rawEff = act + leave;
  const effDays = payUnused ? rawEff : Math.min(std, rawEff);
  const dailyRate = Math.round(base / std);
  const hourlyRate = Math.round(base / std / 8);
  const proratedBase = Math.round(base * (effDays / std));
  const otAmt = Math.round((base / std / 8) * otHrs * otMult);
  const comm = Math.round(rev * (commPct / 100));
  const net = Math.max(0, Math.round(proratedBase + resp + otAmt + comm + bonus - ded));
  return { base, resp, act, std, leave, otHrs, otMult, payUnused, effDays, dailyRate, hourlyRate, proratedBase, otAmt, comm, net, bonus, ded };
}

function _updatePayrollRowUi(tr, m) {
  const rateHint = tr.querySelector(".pay-rate-hint");
  if (rateHint) rateHint.textContent = `${fmtDots(m.dailyRate)}₫/ngày · ${fmtDots(m.hourlyRate)}₫/giờ`;
  const daysHint = tr.querySelector(".pay-days-hint");
  if (daysHint) daysHint.innerHTML = `Tính lương: <strong>${Math.round(m.effDays * 10) / 10}</strong> ngày (${fmtMoney(m.proratedBase)})`;
  const otHint = tr.querySelector(".pay-ot-hint");
  if (otHint) otHint.textContent = `${m.otAmt >= 0 ? "+" : "-"}${fmtMoney(Math.abs(m.otAmt))}`;
  const netEl = tr.querySelector(".pay-net");
  if (netEl) netEl.textContent = fmtMoney(m.net);
}

function recalcPayrollRow(inputEl) {
  const tr = inputEl.closest("tr");
  if (!tr) return;
  _updatePayrollRowUi(tr, _computePayrollRowMetrics(tr));
  _recalcPayrollSummaryFromDom();
}

function recalcAllPayrollRows() {
  document.querySelectorAll("#pay-rows-body tr[data-pay-sid]").forEach((tr) => {
    if (tr.dataset.payStatus !== "paid") {
      _updatePayrollRowUi(tr, _computePayrollRowMetrics(tr));
    }
  });
  _recalcPayrollSummaryFromDom();
}

function _recalcPayrollSummaryFromDom() {
  let fixed = 0, comm = 0, netAll = 0, paidAll = 0;
  document.querySelectorAll("#pay-rows-body tr[data-pay-sid]").forEach((tr) => {
    const m = _computePayrollRowMetrics(tr);
    fixed += m.proratedBase + m.resp + m.otAmt;
    comm += m.comm;
    netAll += m.net;
    if (tr.dataset.payStatus === "paid") paidAll += m.net;
  });
  document.getElementById("pay-kpi-fixed").textContent = fmtMoney(fixed);
  document.getElementById("pay-kpi-comm").textContent = fmtMoney(comm);
  document.getElementById("pay-kpi-net").textContent = fmtMoney(netAll);
  document.getElementById("pay-kpi-unpaid").textContent = fmtMoney(Math.max(0, netAll - paidAll));
}

function _collectPayrollDomItems() {
  const items = [];
  const payUnused = !!document.getElementById("pay-unused-leave")?.checked;
  const otMult = Number(document.getElementById("pay-ot-mult")?.value) || 1;
  document.querySelectorAll("#pay-rows-body tr[data-pay-sid]").forEach((tr) => {
    items.push({
      staff_id: Number(tr.dataset.paySid),
      base_salary: parseMoney(tr.querySelector(".pay-base")?.value),
      responsibility_allowance: parseMoney(tr.querySelector(".pay-resp")?.value),
      actual_days: Number(tr.querySelector(".pay-act")?.value) || 0,
      standard_days: Math.max(1, Number(tr.querySelector(".pay-std")?.value) || 30),
      paid_leave_days: Math.max(0, Number(tr.querySelector(".pay-leave")?.value) || 0),
      pay_unused_leave: payUnused,
      overtime_hours: Number(tr.querySelector(".pay-ot")?.value) || 0,
      overtime_multiplier: otMult,
      commission_pct: Number(tr.dataset.payCommpct) || 0,
      bonus: parseMoney(tr.querySelector(".pay-bonus")?.value),
      deduction: parseMoney(tr.querySelector(".pay-ded")?.value),
    });
  });
  return items;
}

async function savePayrollMonth() {
  const month = document.getElementById("pay-month")?.value || new Date().toISOString().slice(0, 7);
  try {
    const res = await api("/api/payroll/save", {
      method: "POST",
      body: JSON.stringify({ month, items: _collectPayrollDomItems() }),
    });
    renderPayrollTable(res);
    toast(`Đã lưu bảng lương tháng ${month}!`);
  } catch (err) {
    toast(err.message, "error");
  }
}

async function paySingleStaffPayroll(staffId, staffName) {
  const month = document.getElementById("pay-month")?.value || new Date().toISOString().slice(0, 7);
  const method = document.getElementById("pay-method")?.value || "Tiền mặt";
  if (!confirm(`Xác nhận chi lương tháng ${month} cho ${staffName} (${method}) và tự động lập Phiếu Chi vào Sổ quỹ?`)) return;
  try {
    const res = await api("/api/payroll/pay", {
      method: "POST",
      body: JSON.stringify({ month, staff_id: staffId, payment_method: method, items: _collectPayrollDomItems() }),
    });
    renderPayrollTable(res.payroll);
    toast(`Đã chi lương ${staffName} · Lập phiếu ${res.cashbook_codes.join(", ")}!`);
    loadFinanceData();
  } catch (err) {
    toast(err.message, "error");
  }
}

async function payAllPayroll() {
  const month = document.getElementById("pay-month")?.value || new Date().toISOString().slice(0, 7);
  const method = document.getElementById("pay-method")?.value || "Tiền mặt";
  if (!confirm(`Xác nhận chi lương toàn bộ nhân viên chưa thanh toán trong tháng ${month} (${method}) và tự động ghi Sổ quỹ?`)) return;
  try {
    const res = await api("/api/payroll/pay", {
      method: "POST",
      body: JSON.stringify({ month, payment_method: method, items: _collectPayrollDomItems() }),
    });
    renderPayrollTable(res.payroll);
    toast(`Đã chi lương cho ${res.paid_count} nhân viên · Phiếu chi: ${res.cashbook_codes.join(", ")}!`);
    loadFinanceData();
  } catch (err) {
    toast(err.message, "error");
  }
}

function exportPayrollCsv() {
  const month = document.getElementById("pay-month")?.value || new Date().toISOString().slice(0, 7);
  downloadFile(`/api/payroll/export?month=${encodeURIComponent(month)}`);
}

/* ============================================================================
 * BẢNG CHẤM CÔNG NHÂN VIÊN (MONTHLY ATTENDANCE)
 * ============================================================================ */
const ATT_STATUS_META = {
  "": { symbol: "·", cls: "att-empty", title: "Chưa chấm" },
  present: { symbol: "✓", cls: "att-present", title: "Đi làm đủ ngày (8h)" },
  half: { symbol: "½", cls: "att-half", title: "Làm nửa ngày (4h)" },
  paid_leave: { symbol: "P", cls: "att-paid_leave", title: "Nghỉ phép nguyên lương" },
  off: { symbol: "✕", cls: "att-off", title: "Nghỉ không lương" },
};
const ATT_CYCLE = ["", "present", "half", "paid_leave", "off"];
let attClickMode = "status"; // "status" | "ot"
let attOtPreset = "modal";   // "modal" | number (1, 1.5, 2, 3, 4, 0)

function setAttendanceClickMode(mode) {
  attClickMode = mode === "ot" ? "ot" : "status";
  document.getElementById("att-mode-status")?.classList.toggle("active", attClickMode === "status");
  document.getElementById("att-mode-ot")?.classList.toggle("active", attClickMode === "ot");
  const quickBar = document.getElementById("att-ot-quick-bar");
  if (quickBar) quickBar.hidden = attClickMode !== "ot";
  const hint = document.getElementById("att-mode-hint");
  if (hint) {
    hint.innerHTML =
      attClickMode === "ot"
        ? `🕒 <strong>Đang bật chế độ Chấm tăng ca:</strong> chạm ô ngày bất kỳ để ${
            attOtPreset === "modal"
              ? "mở bảng nhập số giờ tăng ca & ghi chú."
              : Number(attOtPreset) === 0
              ? "<strong>xóa giờ tăng ca (0h)</strong> của ngày đó."
              : `gắn/bỏ nhanh <strong>+${attOtPreset}h tăng ca</strong> (tự chấm đủ ngày ✓ nếu chưa chấm).`
          }`
        : `💡 Bấm ô ngày để đổi trạng thái (✓/½/P/✕), <strong>nhấp đúp / chuột phải</strong> vào ô bất kỳ hoặc bấm <strong>🕒 + Chấm tăng ca</strong> để ghi giờ tăng ca.`;
  }
}

function setAttendanceOtPreset(val, btn) {
  attOtPreset = val === "modal" ? "modal" : Number(val);
  document.querySelectorAll("#att-ot-quick-bar .att-preset-chip").forEach((el) => el.classList.remove("active"));
  if (btn) btn.classList.add("active");
  setAttendanceClickMode("ot");
}

async function loadAttendanceData() {
  const mEl = document.getElementById("att-month");
  if (mEl && !mEl.value) {
    mEl.value = document.getElementById("pay-month")?.value || new Date().toISOString().slice(0, 7);
  }
  const monthStr = mEl?.value || new Date().toISOString().slice(0, 7);
  try {
    const data = await api(`/api/attendance?month=${encodeURIComponent(monthStr)}`);
    state.attendanceData = data;
    renderAttendanceTable(data);
  } catch (err) {
    toast(err.message, "error");
  }
}

function renderAttendanceTable(data) {
  const days = data?.days || [];
  const rows = data?.staff_rows || [];
  const todayStr = data?.today || "";
  const lbl = document.getElementById("att-table-month-label");
  if (lbl) lbl.textContent = data?.month || "";

  document.getElementById("att-table-head").innerHTML = `
    <tr>
      <th>Nhân viên</th>
      ${days
        .map(
          (d) => `<th class="${d.date === todayStr ? "att-today-col" : d.is_weekend ? "att-weekend-col" : ""}" title="${esc(d.date)}">
            <div>${d.day}</div>
            <div class="muted" style="font-size:10px;font-weight:500;">${esc(d.weekday)}</div>
          </th>`
        )
        .join("")}
      <th>Làm</th>
      <th>Phép P</th>
      <th>Nghỉ ✕</th>
      <th>Tăng ca</th>
      <th>Nhanh</th>
    </tr>
  `;

  document.getElementById("att-table-body").innerHTML = rows.length
    ? rows
        .map((st) => {
          const sum = st.summary || {};
          const otTotal = Number(sum.overtime_hours || 0);
          const otPayEst = Math.round(Number(st.hourly_rate || 0) * otTotal);
          return `
            <tr>
              <td>
                <strong>${esc(st.staff_name)}</strong>
                <div class="muted" style="font-size:11px;">${esc(st.role)}${st.hourly_rate ? ` · ${fmtDots(st.hourly_rate)}₫/h` : ""}</div>
              </td>
              ${days
                .map((d) => {
                  const rec = st.records?.[d.date];
                  const status = rec?.status || "";
                  const meta = ATT_STATUS_META[status] || ATT_STATUS_META[""];
                  const ot = Number(rec?.overtime_hours || 0);
                  const colCls = d.date === todayStr ? "att-today-col" : d.is_weekend ? "att-weekend-col" : "";
                  const otLabel = ot > 0 ? `+${ot}h` : ot < 0 ? `${ot}h` : "";
                  const tip = `${st.staff_name} · ${d.date}: ${meta.title}${ot ? ` (${otLabel} tăng ca)` : ""}${rec?.note ? ` · ${rec.note}` : ""}`;
                  return `<td class="${colCls}">
                    <button type="button" class="att-cell-btn ${meta.cls}"
                            title="${esc(tip)}"
                            onclick="onAttendanceCellClick(${st.staff_id}, '${esc(d.date)}', '${esc(status)}', event)"
                            ondblclick="openAttendanceCellModal(${st.staff_id}, '${esc(d.date)}', event)"
                            oncontextmenu="openAttendanceCellModal(${st.staff_id}, '${esc(d.date)}', event)">
                      <span>${meta.symbol}</span>
                      ${ot !== 0 ? `<span class="att-ot-badge ${ot < 0 ? "neg" : ""}">${esc(otLabel)}</span>` : ""}
                    </button>
                  </td>`;
                })
                .join("")}
              <td><strong style="color:#059669;">${sum.attended_days ?? 0}</strong></td>
              <td><strong style="color:#b45309;">${sum.leave_days ?? 0}</strong></td>
              <td><strong style="color:#dc2626;">${sum.off_days ?? 0}</strong></td>
              <td title="${sum.overtime_days_count ? `${sum.overtime_days_count} ngày có tăng ca` : ""}">
                <strong style="color:${otTotal > 0 ? "#d97706" : otTotal < 0 ? "#dc2626" : "#64748b"};">${otTotal > 0 ? `+${otTotal}` : otTotal}h</strong>
                ${otTotal !== 0 ? `<div class="muted" style="font-size:10px;">${otPayEst >= 0 ? "+" : ""}${fmtDots(otPayEst)}₫</div>` : ""}
              </td>
              <td>
                <div class="row-gap" style="gap:4px;justify-content:center;">
                  <button type="button" class="btn btn-secondary btn-xs" onclick="bulkFillAttendance('month_end', ${st.staff_id})" title="Chấm đủ các ngày trống của ${esc(st.staff_name)}">✔ Đủ</button>
                  <button type="button" class="btn btn-amber btn-xs" onclick="openQuickOvertimeModal(${st.staff_id})" title="Chấm tăng ca cho ${esc(st.staff_name)}">+OT</button>
                </div>
              </td>
            </tr>
          `;
        })
        .join("")
    : `<tr><td colspan="${days.length + 6}" class="empty-state">Chưa có nhân viên hoạt động.</td></tr>`;
}

async function onAttendanceCellClick(staffId, workDate, curStatus, event) {
  if (attClickMode === "ot") {
    if (attOtPreset === "modal") {
      openAttendanceCellModal(staffId, workDate, event);
      return;
    }
    const hrs = Number(attOtPreset) || 0;
    try {
      const data = await api("/api/attendance/overtime", {
        method: "POST",
        body: JSON.stringify({
          staff_id: staffId,
          work_date: workDate,
          overtime_hours: hrs,
          mode: hrs === 0 ? "set" : "toggle",
          ensure_present: true,
        }),
      });
      state.attendanceData = data;
      renderAttendanceTable(data);
    } catch (err) {
      toast(err.message, "error");
    }
    return;
  }
  cycleAttendanceCell(staffId, workDate, curStatus);
}

async function cycleAttendanceCell(staffId, workDate, curStatus) {
  const idx = ATT_CYCLE.indexOf(curStatus || "");
  const nextStatus = ATT_CYCLE[(idx + 1) % ATT_CYCLE.length] || "clear";
  try {
    const data = await api("/api/attendance", {
      method: "POST",
      body: JSON.stringify({ staff_id: staffId, work_date: workDate, status: nextStatus }),
    });
    state.attendanceData = data;
    renderAttendanceTable(data);
  } catch (err) {
    toast(err.message, "error");
  }
}

function setCellModalOt(hours) {
  const el = document.getElementById("att-cell-ot");
  if (el) el.value = String(hours);
  updateAttendanceCellOtPreview();
}

function updateAttendanceCellOtPreview() {
  const sid = Number(document.getElementById("att-cell-sid")?.value);
  const ot = Number(document.getElementById("att-cell-ot")?.value) || 0;
  const row = state.attendanceData?.staff_rows?.find((r) => r.staff_id === sid);
  const hrRate = Number(row?.hourly_rate || 0);
  const el = document.getElementById("att-cell-ot-preview");
  if (!el) return;
  if (!hrRate) {
    el.textContent = "";
    return;
  }
  const est = Math.round(hrRate * ot);
  el.textContent = `Đơn giá giờ: ${fmtDots(hrRate)}₫/h → ${ot >= 0 ? `+${ot}` : ot}h = ${est >= 0 ? "+" : "-"}${fmtDots(Math.abs(est))}₫ (hệ số 1.0x)`;
}

function openAttendanceCellModal(staffId, workDate, event) {
  if (event) event.preventDefault();
  const row = state.attendanceData?.staff_rows?.find((r) => r.staff_id === Number(staffId));
  const rec = row?.records?.[workDate];
  document.getElementById("att-cell-title").textContent = `📅 Chấm công: ${row?.staff_name || ""} (${workDate})`;
  document.getElementById("att-cell-sid").value = String(staffId);
  document.getElementById("att-cell-date").value = workDate;
  document.getElementById("att-cell-status").value = rec?.status || "present";
  document.getElementById("att-cell-ot").value = String(rec?.overtime_hours || 0);
  document.getElementById("att-cell-note").value = rec?.note || "";
  updateAttendanceCellOtPreview();
  openModal("modal-att-cell");
}

function openQuickOvertimeModal(staffId = null) {
  const rows = state.attendanceData?.staff_rows || [];
  const sel = document.getElementById("qot-staff");
  if (sel) {
    sel.innerHTML = rows.length
      ? rows.map((r) => `<option value="${r.staff_id}">${esc(r.staff_name)} (${esc(r.role)})</option>`).join("")
      : `<option value="">-- Đang tải --</option>`;
    if (staffId) sel.value = String(staffId);
  }
  const dateEl = document.getElementById("qot-date");
  if (dateEl) {
    const monthStr = document.getElementById("att-month")?.value || new Date().toISOString().slice(0, 7);
    const todayStr = state.attendanceData?.today || new Date().toISOString().slice(0, 10);
    dateEl.value = todayStr.startsWith(monthStr) ? todayStr : `${monthStr}-01`;
  }
  document.getElementById("qot-hours").value = "2";
  document.getElementById("qot-note").value = "";
  const chk = document.getElementById("qot-ensure-present");
  if (chk) chk.checked = true;
  updateQuickOtPreview();
  openModal("modal-quick-ot");
}

function setQuickOtHours(hours) {
  const el = document.getElementById("qot-hours");
  if (el) el.value = String(hours);
  updateQuickOtPreview();
}

function updateQuickOtPreview() {
  const sid = Number(document.getElementById("qot-staff")?.value);
  const hrs = Number(document.getElementById("qot-hours")?.value) || 0;
  const row = state.attendanceData?.staff_rows?.find((r) => r.staff_id === sid);
  const hrRate = Number(row?.hourly_rate || 29167);
  const est = Math.round(hrRate * hrs);
  const el = document.getElementById("qot-preview");
  if (el) {
    el.innerHTML = `Tiền tăng ca tạm tính: <strong>${fmtDots(hrRate)}₫/giờ</strong> × <strong>${hrs >= 0 ? `+${hrs}` : hrs}h</strong> = <strong>${est >= 0 ? "+" : "-"}${fmtDots(Math.abs(est))}₫</strong> (×1.0x)`;
  }
}

async function submitQuickOvertimeModal(e) {
  e.preventDefault();
  const payload = {
    staff_id: Number(document.getElementById("qot-staff").value),
    work_date: document.getElementById("qot-date").value,
    overtime_hours: Number(document.getElementById("qot-hours").value) || 0,
    mode: "set",
    ensure_present: !!document.getElementById("qot-ensure-present")?.checked,
    note: document.getElementById("qot-note").value.trim(),
  };
  try {
    const data = await api("/api/attendance/overtime", { method: "POST", body: JSON.stringify(payload) });
    state.attendanceData = data;
    const attMonth = document.getElementById("att-month");
    if (attMonth && data.month) attMonth.value = data.month;
    renderAttendanceTable(data);
    closeModal("modal-quick-ot");
    toast(`Đã lưu ${payload.overtime_hours >= 0 ? `+${payload.overtime_hours}` : payload.overtime_hours}h tăng ca ngày ${payload.work_date}!`);
  } catch (err) {
    toast(err.message, "error");
  }
}

async function submitAttendanceCellModal(e) {
  e.preventDefault();
  const payload = {
    staff_id: Number(document.getElementById("att-cell-sid").value),
    work_date: document.getElementById("att-cell-date").value,
    status: document.getElementById("att-cell-status").value,
    overtime_hours: Number(document.getElementById("att-cell-ot").value) || 0,
    note: document.getElementById("att-cell-note").value.trim(),
  };
  try {
    const data = await api("/api/attendance", { method: "POST", body: JSON.stringify(payload) });
    state.attendanceData = data;
    renderAttendanceTable(data);
    closeModal("modal-att-cell");
    toast("Đã lưu chi tiết chấm công!");
  } catch (err) {
    toast(err.message, "error");
  }
}

async function bulkFillAttendance(upTo, singleStaffId = null) {
  const month = document.getElementById("att-month")?.value || new Date().toISOString().slice(0, 7);
  try {
    const data = await api("/api/attendance/bulk", {
      method: "POST",
      body: JSON.stringify({ month, up_to: upTo, staff_id: singleStaffId, status: "present" }),
    });
    state.attendanceData = data;
    renderAttendanceTable(data);
    toast(singleStaffId ? "Đã chấm đủ các ngày còn trống cho nhân viên!" : `Đã chấm đủ công tháng ${month}!`);
  } catch (err) {
    toast(err.message, "error");
  }
}

async function syncAttendanceToPayroll() {
  const month = document.getElementById("att-month")?.value || new Date().toISOString().slice(0, 7);
  const payMonthEl = document.getElementById("pay-month");
  if (payMonthEl) payMonthEl.value = month;
  try {
    const payroll = await api("/api/attendance/sync-payroll", {
      method: "POST",
      body: JSON.stringify({ month }),
    });
    state.payrollData = payroll;
    setFinSubTab("payroll");
    renderPayrollTable(payroll);
    toast(`Đã đồng bộ số công & giờ tăng ca tháng ${month} sang Bảng tính lương!`);
  } catch (err) {
    toast(err.message, "error");
  }
}

async function checkinSelfToday() {
  try {
    const res = await api("/api/attendance/checkin", { method: "POST", body: "{}" });
    toast(`Đã chấm công vào ca hôm nay (${res.work_date}) thành công!`);
    if (state.activeTab === "finance") {
      const attSub = document.getElementById("fin-sub-attendance");
      if (attSub && !attSub.hidden) loadAttendanceData();
    }
  } catch (err) {
    toast(err.message, "error");
  }
}

async function reportSelfOvertimeToday() {
  const hrs = Number(document.getElementById("shift-ot-hours")?.value);
  if (Number.isNaN(hrs)) {
    toast("Vui lòng nhập số giờ tăng ca hợp lệ.", "error");
    return;
  }
  try {
    const res = await api("/api/attendance/checkin", {
      method: "POST",
      body: JSON.stringify({ overtime_hours: hrs }),
    });
    toast(`Đã báo ${hrs >= 0 ? `+${hrs}` : hrs}h tăng ca hôm nay (${res.work_date})!`);
    if (state.activeTab === "finance") {
      const attSub = document.getElementById("fin-sub-attendance");
      if (attSub && !attSub.hidden) loadAttendanceData();
    }
  } catch (err) {
    toast(err.message, "error");
  }
}

/* ============================================================================
 * AUTHENTICATION, SHIFT SWITCHING & RBAC PERMISSIONS
 * ============================================================================ */
function _roleBadgeHtml(rg) {
  if (rg === "owner") return `<span class="badge badge-rx">👑 Chủ nhà thuốc</span>`;
  if (rg === "manager") return `<span class="badge badge-info">🛡️ Quản lý</span>`;
  return `<span class="badge badge-muted">👩‍⚕️ Nhân viên</span>`;
}

function applyUserPermissionsToUi() {
  const u = state.currentUser;
  const topLabel = document.getElementById("topbar-user-label");
  const avatarEl = document.getElementById("sidebar-staff-avatar");
  if (!u) {
    if (topLabel) topLabel.textContent = "🔒 Chưa đăng nhập";
    if (avatarEl) avatarEl.textContent = "--";
    return;
  }
  const roleShort = u.role_group === "owner" ? "Chủ" : u.role_group === "manager" ? "Quản lý" : "NV";
  if (topLabel) topLabel.textContent = `👤 ${u.name} (${roleShort})`;
  if (avatarEl) {
    const parts = String(u.name || "").trim().split(/\s+/);
    const initials = parts.length >= 2 ? (parts[0][0] + parts[parts.length - 1][0]).toUpperCase() : String(u.name || "DS").slice(0, 2).toUpperCase();
    avatarEl.textContent = initials;
  }

  document.getElementById("nav-btn-reports").hidden = !hasPerm("view_reports");
  document.getElementById("nav-btn-analytics").hidden = !hasPerm("view_analytics");
  document.getElementById("nav-btn-finance").hidden = !hasPerm("view_finance");
  document.getElementById("nav-btn-settings").hidden = !hasPerm("manage_settings");
  const shiftSettingsBtn = document.getElementById("btn-shift-open-settings");
  if (shiftSettingsBtn) shiftSettingsBtn.hidden = !hasPerm("manage_settings");

  const canImport = hasPerm("manage_import");
  for (const sub of ["reorder", "create-import", "opening-stock", "import-history"]) {
    const btn = document.querySelector(`[data-inv-sub="${sub}"]`);
    if (btn) btn.hidden = !canImport;
  }
  const addMedBtn = document.getElementById("btn-inv-add-med");
  const goOpBtn = document.getElementById("btn-inv-go-opening");
  const goImpBtn = document.getElementById("btn-inv-go-import");
  const expAllBtn = document.getElementById("btn-inv-export-all");
  if (addMedBtn) addMedBtn.hidden = !canImport;
  if (goOpBtn) goOpBtn.hidden = !canImport;
  if (goImpBtn) goImpBtn.hidden = !canImport;
  if (expAllBtn) expAllBtn.hidden = !(canImport || hasPerm("view_reports") || hasPerm("view_finance"));
  const stBalBtn = document.getElementById("btn-st-balance");
  if (stBalBtn) stBalBtn.hidden = !hasPerm("balance_stocktake");

  // Sync POS & operation staff dropdowns to logged-in shift staff
  for (const id of ["pos-staff", "imp-staff", "st-staff"]) {
    const sel = document.getElementById(id);
    if (sel && [...sel.options].some((o) => o.value === u.name)) {
      sel.value = u.name;
    }
  }
}

async function openAuthGate(allowCancel = false) {
  const gate = document.getElementById("auth-gate");
  if (!gate) return;
  document.getElementById("auth-cancel-btn").hidden = !allowCancel;
  document.getElementById("auth-title").textContent = allowCancel
    ? "ThơmCare · Đổi ca / Chuyển nhân viên"
    : "ThơmCare · Nhà Thuốc Nguyễn Bàng";
  document.getElementById("auth-pin").value = "";
  const errEl = document.getElementById("auth-error");
  if (errEl) errEl.hidden = true;
  gate.hidden = false;

  try {
    const accounts = await api("/api/auth/accounts");
    const grid = document.getElementById("auth-accounts-grid");
    grid.innerHTML = accounts
      .map(
        (a) => `
        <button type="button" class="auth-account-tile" data-auth-user="${esc(a.username)}" data-auth-name="${esc(a.name)}" onclick="selectAuthAccountTile('${esc(a.username)}', this)">
          <div style="margin-bottom:4px;">${_roleBadgeHtml(a.role_group)}</div>
          <div style="font-weight:700;font-size:14px;color:#0f172a;">${esc(a.name)}</div>
        </button>
      `
      )
      .join("");
    const first = accounts[0];
    if (first) {
      const currentUser = document.getElementById("auth-username").value;
      const target = accounts.find((x) => x.username === currentUser) || first;
      const tile = grid.querySelector(`[data-auth-user="${CSS.escape(target.username)}"]`);
      selectAuthAccountTile(target.username, tile);
    }
  } catch (_) {}
  document.getElementById("auth-pin")?.focus();
}

function openAuthSwitchOverlay() {
  openAuthGate(!!state.currentUser);
}

function closeAuthSwitchOverlay() {
  if (!state.currentUser) return;
  document.getElementById("auth-gate").hidden = true;
}

function selectAuthAccountTile(username, el) {
  document.getElementById("auth-username").value = username;
  document.querySelectorAll("#auth-accounts-grid .auth-account-tile").forEach((b) => b.classList.remove("active"));
  if (el) el.classList.add("active");
  const pinLbl = document.getElementById("auth-pin-label");
  const displayName = el?.getAttribute("data-auth-name") || username;
  if (pinLbl) pinLbl.textContent = `Mã PIN của ${displayName} *`;
  const pinEl = document.getElementById("auth-pin");
  if (pinEl) {
    pinEl.value = "";
    pinEl.focus();
  }
}

function appendAuthPin(digit) {
  const inp = document.getElementById("auth-pin");
  if (!inp) return;
  inp.value += String(digit);
  inp.focus();
}

function clearAuthPin(clearAll) {
  const inp = document.getElementById("auth-pin");
  if (!inp) return;
  inp.value = clearAll ? "" : inp.value.slice(0, -1);
  inp.focus();
}

async function submitAuthLogin(e) {
  e.preventDefault();
  const username = document.getElementById("auth-username").value.trim();
  const pin = document.getElementById("auth-pin").value.trim();
  const errEl = document.getElementById("auth-error");
  if (errEl) errEl.hidden = true;
  try {
    const res = await api("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, pin }),
    });
    setAuthToken(res.token);
    state.currentUser = res.user;
    document.getElementById("auth-gate").hidden = true;
    applyUserPermissionsToUi();
    await Promise.all([loadStaffOptions(), loadStoreSettings()]);
    applyUserPermissionsToUi();
    toast(`Xin chào ${res.user.name} (${res.user.role_group_label})!`);
    // Reload current allowed tab cleanly
    const cur = state.activeTab || "overview";
    const tabPermMap = { reports: "view_reports", analytics: "view_analytics", finance: "view_finance", settings: "manage_settings" };
    switchTab(tabPermMap[cur] && !hasPerm(tabPermMap[cur]) ? "overview" : cur);
  } catch (err) {
    if (errEl) {
      errEl.textContent = err.message;
      errEl.hidden = false;
    } else {
      toast(err.message, "error");
    }
  }
}

function openShiftAccountModal() {
  const u = state.currentUser;
  if (!u) {
    openAuthGate(false);
    return;
  }
  const p = u.permissions || {};
  const granted = [
    p.view_cost_profit && "Giá nhập & Lợi nhuận",
    p.cancel_order && "Hủy hóa đơn",
    p.balance_stocktake && "Cân bằng kho",
    p.view_reports && "Xem Báo cáo",
    p.view_analytics && "Xem Phân tích",
    p.view_finance && "Thu chi & Công nợ",
    p.manage_import && "Nhập kho & DM thuốc",
    p.manage_settings && "Admin Phân quyền",
  ].filter(Boolean);

  document.getElementById("shift-account-summary").innerHTML = `
    <div style="display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px;">
      <div>
        <strong style="font-size:15px;">${esc(u.name)}</strong>
        <div class="muted" style="font-size:12px;">@${esc(u.username)} · ${esc(u.role)}</div>
      </div>
      ${_roleBadgeHtml(u.role_group)}
    </div>
    <div style="font-size:12px;color:#334155;">
      <strong>Chiết khấu POS tối đa:</strong> ${p.max_discount_pct ?? 100}%<br />
      <strong>Quyền được cấp:</strong> ${granted.length ? esc(granted.join(", ")) : "Bán hàng POS, Khách hàng & CSKH cơ bản"}
    </div>
  `;
  document.getElementById("own-old-pin").value = "";
  document.getElementById("own-new-pin").value = "";
  document.getElementById("btn-shift-open-settings").hidden = !hasPerm("manage_settings");
  openModal("modal-shift-account");
}

async function logoutCurrentStaff() {
  try {
    await api("/api/auth/logout", { method: "POST", body: "{}" });
  } catch (_) {}
  setAuthToken("");
  state.currentUser = null;
  closeModal("modal-shift-account");
  applyUserPermissionsToUi();
  openAuthGate(false);
}

async function submitChangeOwnPin(e) {
  e.preventDefault();
  const old_pin = document.getElementById("own-old-pin").value;
  const new_pin = document.getElementById("own-new-pin").value.trim();
  if (!/^\d{4,}$/.test(new_pin)) {
    toast("Mã PIN mới phải gồm ít nhất 4 chữ số (0-9).", "error");
    return;
  }
  try {
    await api("/api/auth/change-pin", {
      method: "POST",
      body: JSON.stringify({ old_pin, new_pin }),
    });
    toast("Đã đổi mã PIN cá nhân thành công!");
    e.target.reset();
    closeModal("modal-shift-account");
  } catch (err) {
    toast(err.message, "error");
  }
}

function getStoreCfg() {
  return (
    state.storeSettings || {
      pharmacy_name: "Nhà Thuốc Nguyễn Bàng",
      hotline: "0386 637 069",
      zalo_digits: "0386637069",
      address: "",
      receipt_footer: "Cảm ơn quý khách đã tin tưởng Nhà Thuốc Nguyễn Bàng! Dùng thuốc đúng liều, đúng giờ.",
    }
  );
}

function applyStoreSettingsToUi() {
  const cfg = getStoreCfg();
  document.title = `ThơmCare — Quản Lý ${cfg.pharmacy_name}`;
  const brandEl = document.querySelector(".brand");
  if (brandEl) brandEl.title = `ThơmCare — Phần mềm Quản lý ${cfg.pharmacy_name}`;
  const crmTitle = document.getElementById("crm-hero-title");
  if (crmTitle) crmTitle.textContent = `🤖 Chăm sóc Khách hàng Tự động · ${cfg.pharmacy_name}`;
  const zaloHref = `https://zalo.me/${cfg.zalo_digits || "0386637069"}`;
  const crmDesc = document.getElementById("crm-hero-desc");
  if (crmDesc) {
    crmDesc.innerHTML = `Zalo CSKH nhà thuốc: <a href="${esc(zaloHref)}" target="_blank" rel="noopener"><strong>${esc(cfg.hotline)}</strong></a> · Tự động quét đơn Rx sau 3 ngày, nhắc tái mua thuốc mãn tính, sinh nhật &amp; kéo khách quay lại.`;
  }
  const crmBtn = document.getElementById("crm-hero-zalo-btn");
  if (crmBtn) {
    crmBtn.href = zaloHref;
    crmBtn.textContent = `💬 Zalo ${cfg.hotline}`;
  }
  const nEl = document.getElementById("cfg-pharmacy-name");
  const hEl = document.getElementById("cfg-hotline");
  const aEl = document.getElementById("cfg-address");
  const fEl = document.getElementById("cfg-receipt-footer");
  if (nEl) nEl.value = cfg.pharmacy_name || "";
  if (hEl) hEl.value = cfg.hotline || "";
  if (aEl) aEl.value = cfg.address || "";
  if (fEl) fEl.value = cfg.receipt_footer || "";
}

async function loadStoreSettings() {
  try {
    const cfg = await api("/api/store-settings");
    state.storeSettings = cfg;
    applyStoreSettingsToUi();
  } catch (_) {}
}

async function saveStoreSettings(e) {
  e.preventDefault();
  const payload = {
    pharmacy_name: document.getElementById("cfg-pharmacy-name")?.value.trim() || "",
    hotline: document.getElementById("cfg-hotline")?.value.trim() || "",
    address: document.getElementById("cfg-address")?.value.trim() || "",
    receipt_footer: document.getElementById("cfg-receipt-footer")?.value.trim() || "",
  };
  try {
    const updated = await api("/api/store-settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    });
    state.storeSettings = updated;
    applyStoreSettingsToUi();
    toast("Đã lưu thông tin Nhà thuốc & Hotline Zalo mới!");
    if (state.activeTab === "crm") loadCrmDashboard();
  } catch (err) {
    toast(err.message, "error");
  }
}

async function loadSettingsPermissions(selectId = null) {
  if (!hasPerm("manage_settings")) return;
  loadStoreSettings();
  try {
    const list = await api("/api/staff?all=1");
    state.allStaffAdmin = list;
    document.getElementById("settings-staff-body").innerHTML = list
      .map(
        (s) => `
        <tr>
          <td>
            <strong>${esc(s.name)}</strong>
            <div class="muted" style="font-size:11.5px;">@${esc(s.username || "")} · ${esc(s.role)}</div>
          </td>
          <td>${_roleBadgeHtml(s.role_group)}</td>
          <td class="num"><strong>${s.permissions?.max_discount_pct ?? 0}%</strong></td>
          <td><span class="badge ${s.is_active ? "badge-ok" : "badge-danger"}">${s.is_active ? "Hoạt động" : "Đã khóa"}</span></td>
          <td><button type="button" class="btn btn-secondary btn-xs" onclick="selectStaffForPermEdit(${s.id})">⚙️ Sửa &amp; Quyền</button></td>
        </tr>
      `
      )
      .join("");
    const currentEditId = selectId || Number(document.getElementById("perm-staff-id").value) || list[0]?.id;
    if (currentEditId && list.some((x) => x.id === currentEditId)) {
      selectStaffForPermEdit(currentEditId);
    }
  } catch (err) {
    toast(err.message, "error");
  }
}

function selectStaffForPermEdit(staffId) {
  const s = (state.allStaffAdmin || []).find((x) => x.id === Number(staffId));
  if (!s) return;
  document.getElementById("perm-staff-id").value = String(s.id);
  document.getElementById("perm-editing-badge").textContent = `Đang chỉnh: ${s.name}`;
  document.getElementById("perm-name").value = s.name || "";
  document.getElementById("perm-username").value = s.username || "";
  document.getElementById("perm-role-group").value = s.role_group || "staff";
  document.getElementById("perm-role-title").value = s.role || "";
  document.getElementById("perm-phone").value = s.phone || "";
  document.getElementById("perm-comm").value = String(s.commission_pct ?? 1);
  const baseEl = document.getElementById("perm-base-salary");
  const respEl = document.getElementById("perm-resp-allow");
  if (baseEl) baseEl.value = fmtDots(s.base_salary ?? 7000000);
  if (respEl) respEl.value = fmtDots(s.responsibility_allowance ?? 500000);
  document.getElementById("perm-new-pin").value = "";
  document.getElementById("perm-active").checked = !!s.is_active;

  const p = s.permissions || {};
  document.getElementById("perm-max-disc").value = String(p.max_discount_pct ?? 5);
  for (const k of PERM_KEYS) {
    const chk = document.getElementById(`perm-chk-${k}`);
    if (chk) chk.checked = !!p[k];
  }
}

function applyRolePresetToForm(roleGroup) {
  const preset = ROLE_PERMISSION_PRESETS[roleGroup] || ROLE_PERMISSION_PRESETS.staff;
  for (const k of PERM_KEYS) {
    const chk = document.getElementById(`perm-chk-${k}`);
    if (chk) chk.checked = !!preset[k];
  }
  document.getElementById("perm-max-disc").value = String(preset.max_discount_pct);
  const titleEl = document.getElementById("perm-role-title");
  if (titleEl) {
    if (roleGroup === "owner") titleEl.value = "Chủ nhà thuốc";
    else if (roleGroup === "manager") titleEl.value = "Quản lý nhà thuốc";
    else titleEl.value = "Dược sĩ bán hàng";
  }
}

async function saveStaffPermissions(e) {
  e.preventDefault();
  const id = Number(document.getElementById("perm-staff-id").value);
  if (!id) {
    toast("Vui lòng chọn 1 nhân viên để lưu phân quyền.", "error");
    return;
  }
  const permissions = {
    max_discount_pct: Math.min(100, Math.max(0, Number(document.getElementById("perm-max-disc").value) || 0)),
  };
  for (const k of PERM_KEYS) {
    permissions[k] = !!document.getElementById(`perm-chk-${k}`)?.checked;
  }
  const newPin = document.getElementById("perm-new-pin").value.trim();
  if (newPin && !/^\d{4,}$/.test(newPin)) {
    toast("Mã PIN mới phải gồm ít nhất 4 chữ số (0-9).", "error");
    return;
  }
  const payload = {
    name: document.getElementById("perm-name").value.trim(),
    username: document.getElementById("perm-username").value.trim(),
    role_group: document.getElementById("perm-role-group").value,
    role: document.getElementById("perm-role-title").value.trim(),
    phone: document.getElementById("perm-phone").value.trim(),
    commission_pct: Number(document.getElementById("perm-comm").value) || 0,
    base_salary: parseMoney(document.getElementById("perm-base-salary")?.value || "7000000"),
    responsibility_allowance: parseMoney(document.getElementById("perm-resp-allow")?.value || "500000"),
    new_pin: newPin,
    is_active: document.getElementById("perm-active").checked,
    permissions,
  };
  try {
    const updated = await api(`/api/staff/${id}`, {
      method: "PUT",
      body: JSON.stringify(payload),
    });
    toast(`Đã lưu phân quyền cho ${updated.name}!`);
    if (state.currentUser && state.currentUser.id === updated.id) {
      state.currentUser = updated;
      applyUserPermissionsToUi();
    }
    await loadStaffOptions();
    await loadSettingsPermissions(updated.id);
  } catch (err) {
    toast(err.message, "error");
  }
}

async function bootstrapAuthAndApp() {
  try {
    const me = await api("/api/auth/me");
    state.currentUser = me.user;
    document.getElementById("auth-gate").hidden = true;
    applyUserPermissionsToUi();
    await Promise.all([loadStaffOptions(), loadStoreSettings()]);
    applyUserPermissionsToUi();
    loadOverview();
  } catch (_) {
    setAuthToken("");
    state.currentUser = null;
    applyUserPermissionsToUi();
    openAuthGate(false);
  }
}

/* Bootstrapping */
document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".nav-item").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });
  document.getElementById("mobile-menu-btn").addEventListener("click", () => {
    document.getElementById("sidebar").classList.toggle("open");
  });
  document.addEventListener("click", (e) => {
    const searchEl = document.getElementById("pos-search");
    const ddEl = document.getElementById("pos-search-dropdown");
    if (ddEl && searchEl && !ddEl.contains(e.target) && e.target !== searchEl) {
      ddEl.hidden = true;
    }
    const custEl = document.getElementById("pos-cust-search");
    const custDd = document.getElementById("pos-cust-dropdown");
    if (custDd && custEl && !custDd.contains(e.target) && e.target !== custEl) {
      custDd.hidden = true;
    }
  });

  document.addEventListener("keydown", (e) => {
    if (!document.getElementById("auth-gate")?.hidden) return;
    if (state.activeTab !== "pos") return;
    if (e.key === "F3") {
      e.preventDefault();
      document.getElementById("pos-search")?.focus();
    } else if (e.key === "F4") {
      e.preventDefault();
      document.getElementById("pos-cust-search")?.focus();
    } else if (e.key === "F7") {
      e.preventDefault();
      togglePosConsultMode();
    } else if (e.key === "F9") {
      e.preventDefault();
      submitSaleOrder();
    } else if (e.key === "F10") {
      e.preventDefault();
      const chk = document.getElementById("pos-auto-print");
      if (chk) chk.checked = !chk.checked;
    }
  });

  updateClock();
  setInterval(updateClock, 30000);
  bootstrapAuthAndApp();
});
