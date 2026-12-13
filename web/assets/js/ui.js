// Shared UI helpers. Server data is only ever rendered through text nodes (no HTML injection).

const ICONS = {
  logo: '<path d="M12 3v18M8 7v10M4 10v4M16 7v10M20 10v4"/>',
  home: '<path d="M3 11l9-8 9 8"/><path d="M5 10v10h14V10"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  records: '<rect x="4" y="3" width="16" height="18" rx="2"/><path d="M8 8h8M8 12h8M8 16h5"/>',
  inbox: '<path d="M3 13h5l2 3h4l2-3h5"/><path d="M5 5h14l2 8v6H3v-6z"/>',
  user: '<circle cx="12" cy="8" r="4"/><path d="M4 21c1.5-4 4.5-6 8-6s6.5 2 8 6"/>',
  users: '<circle cx="9" cy="8" r="3.5"/><path d="M2 20c1-3.5 3.8-5.5 7-5.5s6 2 7 5.5"/><path d="M16 4.5a3.5 3.5 0 010 7M18 14.8c2 .8 3.4 2.6 4 5.2"/>',
  building: '<rect x="4" y="3" width="16" height="18" rx="1"/><path d="M9 7h2M13 7h2M9 11h2M13 11h2M10 21v-4h4v4"/>',
  shield: '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M9 12l2 2 4-4"/>',
  book: '<path d="M4 4h6a3 3 0 013 3v13a2 2 0 00-2-2H4zM20 4h-6a3 3 0 00-3 3v13a2 2 0 012-2h7z"/>',
  activity: '<path d="M3 12h4l3-8 4 16 3-8h4"/>',
  log: '<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
  settings: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 00.3 1.8l.1.1a2 2 0 11-2.8 2.8l-.1-.1a1.7 1.7 0 00-1.8-.3 1.7 1.7 0 00-1 1.5V21a2 2 0 11-4 0v-.1a1.7 1.7 0 00-1.1-1.5 1.7 1.7 0 00-1.8.3l-.1.1a2 2 0 11-2.8-2.8l.1-.1a1.7 1.7 0 00.3-1.8 1.7 1.7 0 00-1.5-1H3a2 2 0 110-4h.1a1.7 1.7 0 001.5-1.1 1.7 1.7 0 00-.3-1.8l-.1-.1a2 2 0 112.8-2.8l.1.1a1.7 1.7 0 001.8.3H9a1.7 1.7 0 001-1.5V3a2 2 0 114 0v.1a1.7 1.7 0 001 1.5 1.7 1.7 0 001.8-.3l.1-.1a2 2 0 112.8 2.8l-.1.1a1.7 1.7 0 00-.3 1.8V9a1.7 1.7 0 001.5 1H21a2 2 0 110 4h-.1a1.7 1.7 0 00-1.5 1z"/>',
  key: '<circle cx="8" cy="15" r="4"/><path d="M11 12l9-9M17 6l3 3"/>',
  mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0014 0M12 18v3"/>',
  wave: '<path d="M2 12h2M6 8v8M10 5v14M14 8v8M18 10v4M22 12h-2"/>',
  lock: '<rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 018 0v4"/>',
  globe: '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/>',
  alert: '<path d="M12 3l10 18H2z"/><path d="M12 10v4M12 17.5v.5"/>',
  check: '<path d="M5 12l5 5 9-10"/>',
  clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
  message: '<path d="M4 5h16v11H9l-5 4z"/>',
  file: '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/>',
  chart: '<path d="M4 20V10M10 20V4M16 20v-7M22 20H2"/>',
  menu: '<path d="M4 6h16M4 12h16M4 18h16"/>',
  logout: '<path d="M15 4h4v16h-4M10 8l-4 4 4 4M6 12h11"/>',
  search: '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/>',
  stethoscope: '<path d="M6 3v6a4 4 0 008 0V3"/><path d="M10 13v3a5 5 0 0010 0v-2"/><circle cx="20" cy="12" r="2"/>',
};

export function icon(name, size = 18) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("width", size); svg.setAttribute("height", size);
  svg.setAttribute("fill", "none"); svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "1.8"); svg.setAttribute("stroke-linecap", "round"); svg.setAttribute("stroke-linejoin", "round");
  svg.setAttribute("aria-hidden", "true");
  svg.innerHTML = ICONS[name] || ""; // static, trusted markup only
  return svg;
}

export function el(tag, attrs = {}, ...children) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === "class") n.className = v;
    else if (k === "dataset") Object.assign(n.dataset, v);
    else if (k.startsWith("on") && typeof v === "function") n.addEventListener(k.slice(2), v);
    else if (k === "value") n.value = v;
    else if (v === true) n.setAttribute(k, "");
    else n.setAttribute(k, v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    n.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return n;
}

export const $ = (sel, root = document) => root.querySelector(sel);

export function fmtDate(iso, withTime = true) {
  if (!iso) return "—";
  const d = new Date(iso);
  return withTime ? d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })
    : d.toLocaleDateString(undefined, { dateStyle: "medium" });
}

export function timeAgo(iso) {
  if (!iso) return "—";
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 86400 * 7) return `${Math.floor(s / 86400)} d ago`;
  return fmtDate(iso, false);
}

export function initials(name) {
  return (name || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");
}

let toastBox;
export function toast(message, kind = "") {
  if (!toastBox) { toastBox = el("div", { class: "toasts", role: "status", "aria-live": "polite" }); document.body.append(toastBox); }
  const t = el("div", { class: `toast ${kind}` }, message);
  toastBox.append(t);
  setTimeout(() => t.remove(), 4500);
}

/** Modal dialog. `body` is a node; resolves with the value returned by onConfirm, or null if cancelled. */
export function modal({ title, body, confirmText = "Save", cancelText = "Cancel", danger = false, onConfirm }) {
  return new Promise((resolve) => {
    const err = el("div", { class: "alert alert-error hidden" });
    const ok = el("button", { class: `btn ${danger ? "btn-danger" : "btn-primary"}`, type: "submit" }, confirmText);
    const close = (v) => { backdrop.remove(); document.removeEventListener("keydown", esc); resolve(v); };
    const esc = (e) => { if (e.key === "Escape") close(null); };
    const form = el("form", { class: "modal", role: "dialog", "aria-modal": "true", "aria-label": title },
      el("div", { class: "card-head" }, el("h3", {}, title)),
      el("div", { class: "card-body" }, err, body),
      el("div", { class: "modal-foot" },
        cancelText ? el("button", { class: "btn", type: "button", onclick: () => close(null) }, cancelText) : null, ok));
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      ok.disabled = true; err.classList.add("hidden");
      try { close(onConfirm ? await onConfirm(form) : true); }
      catch (ex) { err.textContent = ex.message; err.classList.remove("hidden"); ok.disabled = false; }
    });
    const backdrop = el("div", { class: "modal-backdrop", onclick: (e) => { if (e.target === backdrop) close(null); } }, form);
    document.body.append(backdrop);
    document.addEventListener("keydown", esc);
    const first = form.querySelector("input, textarea, select"); (first || ok).focus();
  });
}

export const confirmDialog = (title, text, confirmText = "Confirm", danger = false) =>
  modal({ title, body: el("p", {}, text), confirmText, danger });

export function formField(labelText, input, hint) {
  const id = input.id || `f-${Math.random().toString(36).slice(2, 9)}`;
  input.id = id;
  return el("div", { class: "field" }, el("label", { for: id }, labelText), input, hint ? el("div", { class: "hint" }, hint) : null);
}

export function emptyState(iconName, title, text, action) {
  return el("div", { class: "empty" }, el("div", { class: "icon-tile" }, icon(iconName, 22)), el("h4", {}, title),
    text ? el("p", { class: "muted" }, text) : null, action || null);
}

const STATUS_BADGE = {
  in_progress: ["badge-info", "In progress"], completed: ["badge-brand", "Submitted"], escalated: ["badge-danger", "Escalated"],
  reviewed: ["badge-ok", "Reviewed"], withdrawn: ["", "Withdrawn"], pending_consent: ["", "Awaiting consent"],
  draft: ["badge-warn", "Awaiting review"], edited: ["badge-warn", "Edited – awaiting sign-off"], accepted: ["badge-ok", "Accepted"],
  rejected: ["badge-danger", "Rejected"], approved: ["badge-ok", "Approved"], pending: ["badge-warn", "Pending approval"],
  suspended: ["badge-danger", "Suspended"], active: ["badge-ok", "Active"], disabled: ["badge-danger", "Disabled"],
  requested: ["badge-warn", "Requested"], scheduled: ["badge-info", "Scheduled"], cancelled: ["", "Cancelled"],
};
export function statusBadge(status) {
  const [cls, label] = STATUS_BADGE[status] || ["", (status || "—").replace(/_/g, " ")];
  return el("span", { class: `badge ${cls}` }, label);
}

export function recordStatus(r) {
  if (r.status === "escalated") return statusBadge("escalated");
  if (r.summary_status === "accepted") return statusBadge("reviewed");
  if (r.stage === "done") return statusBadge("completed");
  if (r.consent_status !== "granted") return statusBadge("pending_consent");
  return statusBadge("in_progress");
}

export const LANG_LABEL = { en: "English", ur: "اردو", "ur-Latn": "Roman Urdu" };
