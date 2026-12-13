// Platform roles: platform administrator, clinical safety reviewer, auditor. None of these roles can open patient records.
import { api } from "../api.js";
import { el, icon, fmtDate, timeAgo, toast, modal, confirmDialog, formField, emptyState, statusBadge } from "../ui.js";
import { card, kpi, table } from "./common.js";
import { auditTable } from "./clinic.js";
import { setTitle, refreshNav } from "./shell.js";

export async function setup(ctx) {
  const role = ctx.me.role;
  if (role === "platform_admin") {
    const nav = [
      { href: "#/", label: "Overview", icon: "home" },
      { href: "#/clinics", label: "Clinics", icon: "building" },
      { href: "#/users", label: "Users", icon: "users" },
      { group: "Oversight" },
      { href: "#/audit", label: "Audit log", icon: "log" },
      { href: "#/metrics", label: "Operations", icon: "activity" },
      { href: "#/knowledge", label: "Knowledge sources", icon: "book" },
      { group: "Account" }, { href: "#/account", label: "Account & security", icon: "key" },
    ];
    api("/admin/clinics?status=pending").then((r) => { nav[1].count = r.length || null; refreshNav(); }).catch(() => {});
    return { nav, routes: [
      { path: "/", render: () => adminOverview(ctx) }, { path: "/clinics", render: () => clinics(ctx) },
      { path: "/users", render: () => users(ctx) }, { path: "/audit", render: () => audit() },
      { path: "/metrics", render: () => metrics(true) }, { path: "/knowledge", render: () => knowledge(false) },
    ] };
  }
  if (role === "safety_reviewer") {
    return { nav: [
      { href: "#/", label: "Safety rules", icon: "shield" },
      { href: "#/scenarios", label: "Scenario tester", icon: "activity" },
      { href: "#/knowledge", label: "Knowledge sources", icon: "book" },
      { href: "#/feedback", label: "User feedback", icon: "message" },
      { group: "Account" }, { href: "#/account", label: "Account & security", icon: "key" },
    ], routes: [
      { path: "/", render: () => safetyRules() }, { path: "/scenarios", render: () => scenarios() },
      { path: "/knowledge", render: () => knowledge(true) }, { path: "/feedback", render: () => feedback() },
    ] };
  }
  // auditor
  return { nav: [
    { href: "#/", label: "Overview", icon: "home" }, { href: "#/audit", label: "Audit log", icon: "log" },
    { href: "#/metrics", label: "Operations", icon: "activity" },
    { group: "Account" }, { href: "#/account", label: "Account & security", icon: "key" },
  ], routes: [
    { path: "/", render: () => auditorOverview(ctx) }, { path: "/audit", render: () => audit() }, { path: "/metrics", render: () => metrics(false) },
  ] };
}

const sum = (o) => Object.values(o || {}).reduce((a, b) => a + b, 0);
const ROLE_NAMES = { patient: "Patients", clinician: "Clinicians", clinic_admin: "Clinic admins", platform_admin: "Platform admins", safety_reviewer: "Safety reviewers", auditor: "Auditors" };

function bars(obj, labels = {}) {
  const total = sum(obj) || 1;
  const entries = Object.entries(obj || {});
  if (!entries.length) return el("p", { class: "muted small" }, "No data yet.");
  return el("div", { style: "display:grid;gap:10px" }, ...entries.map(([k, v]) => el("div", {},
    el("div", { style: "display:flex;justify-content:space-between;font-size:.88rem" }, el("span", {}, labels[k] || k.replace(/_/g, " ")), el("strong", {}, String(v))),
    el("div", { style: "height:8px;background:var(--canvas-2);border-radius:6px;overflow:hidden;margin-top:4px" },
      el("div", { style: `height:100%;width:${Math.round((v / total) * 100)}%;background:var(--brand-600)` })))));
}

// ------------------------------------------------------------------ platform admin
async function adminOverview(ctx) {
  setTitle("Platform overview", "Tenants, accounts and activity. No patient data is shown here.");
  const [o, pending] = await Promise.all([api("/admin/overview"), api("/admin/clinics?status=pending")]);
  return el("div", {},
    el("div", { class: "kpis" },
      kpi("Approved clinics", o.clinics_by_status.approved || 0, `${sum(o.clinics_by_status)} registered`, "ok"),
      kpi("Pending verification", o.clinics_by_status.pending || 0, "Clinics awaiting review", (o.clinics_by_status.pending ? "warn" : "accent")),
      kpi("Registered users", sum(o.users_by_role), `${o.users_by_role.patient || 0} patients`),
      kpi("Consultations", o.consultations_total, `${o.consultations_this_week} this week`),
      kpi("Escalations", o.escalations_total, "Red-flag advice given", o.escalations_total ? "danger" : "accent")),
    el("div", { class: "cols" },
      card("Clinics awaiting verification", pending.length ? clinicTable(pending, ctx) : emptyState("check", "All caught up", "No clinics are waiting for verification."),
        el("a", { class: "btn btn-sm", href: "#/clinics" }, "All clinics")),
      el("div", {}, card("Users by role", bars(o.users_by_role, ROLE_NAMES)), card("Clinics by status", bars(o.clinics_by_status)))));
}

function clinicTable(rows, ctx) {
  const act = async (c, decision) => {
    const danger = decision === "reject" || decision === "suspend";
    const note = el("textarea", { class: "input", rows: 3, placeholder: "Optional note (visible to the clinic admin)" });
    const texts = {
      approve: `Approve ${c.name}? Patients will be able to choose this clinic, and its staff will be able to access the records sent to it.`,
      reject: `Reject the registration of ${c.name}?`,
      suspend: `Suspend ${c.name}? Its staff immediately lose access to patient records, and patients can no longer choose it.`,
      reinstate: `Reinstate ${c.name}?`,
    };
    const ok = await modal({ title: `${decision[0].toUpperCase()}${decision.slice(1)} clinic`, confirmText: decision[0].toUpperCase() + decision.slice(1), danger,
      body: el("div", {}, el("p", {}, texts[decision]), formField("Note", note)),
      onConfirm: () => api(`/admin/clinics/${c.id}/${decision}`, { method: "POST", json: { note: note.value.trim() || null } }) });
    if (ok) { toast(`Clinic ${ok.status}.`, "ok"); location.hash === "#/clinics" ? document.getElementById("view").replaceChildren(await clinics(ctx)) : document.getElementById("view").replaceChildren(await adminOverview(ctx)); }
  };
  return table([
    { label: "Clinic", render: (c) => el("div", {}, el("strong", {}, c.name), el("div", { class: "small muted" }, [c.city, c.phone, c.email].filter(Boolean).join(" · "))) },
    { label: "Status", render: (c) => statusBadge(c.status) },
    { label: "Registered", render: (c) => timeAgo(c.created_at) },
    { label: "Staff", render: (c) => String(c.staff_count ?? "—") },
    { label: "Consultations", render: (c) => String(c.consultations ?? "—") },
    { label: "", render: (c) => el("div", { style: "display:flex;gap:6px;justify-content:flex-end" },
      c.status === "pending" ? [el("button", { class: "btn btn-sm btn-primary", onclick: () => act(c, "approve") }, "Approve"),
        el("button", { class: "btn btn-sm", onclick: () => act(c, "reject") }, "Reject")] : null,
      c.status === "approved" ? el("button", { class: "btn btn-sm", onclick: () => act(c, "suspend") }, "Suspend") : null,
      c.status === "suspended" ? el("button", { class: "btn btn-sm btn-primary", onclick: () => act(c, "reinstate") }, "Reinstate") : null,
      c.status === "rejected" ? el("button", { class: "btn btn-sm", onclick: () => act(c, "approve") }, "Approve") : null) },
  ], rows);
}

async function clinics(ctx) {
  setTitle("Clinics", "Verify, suspend or reinstate clinics");
  const params = new URLSearchParams(location.hash.split("?")[1] || "");
  const sel = el("select", { class: "input" }, [["", "All statuses"], ["pending", "Pending"], ["approved", "Approved"], ["suspended", "Suspended"], ["rejected", "Rejected"]]
    .map(([v, t]) => el("option", { value: v, selected: v === (params.get("status") || "") }, t)));
  const holder = el("div", {});
  const load = async () => {
    const rows = await api(`/admin/clinics${sel.value ? `?status=${sel.value}` : ""}`);
    holder.replaceChildren(rows.length ? clinicTable(rows, ctx) : emptyState("building", "No clinics", null));
  };
  sel.onchange = load;
  await load();
  return el("div", { class: "card" }, el("div", { class: "toolbar" }, sel), holder);
}

async function users(ctx) {
  setTitle("Users", "All accounts on the platform");
  const roleSel = el("select", { class: "input" }, el("option", { value: "" }, "All roles"),
    Object.entries(ROLE_NAMES).map(([v, t]) => el("option", { value: v }, t)));
  const q = el("input", { class: "input", type: "search", placeholder: "Search name or email…" });
  const holder = el("div", {});
  let timer;
  const load = async () => {
    const qs = new URLSearchParams();
    if (roleSel.value) qs.set("role", roleSel.value);
    if (q.value.trim()) qs.set("q", q.value.trim());
    const rows = await api(`/admin/users?${qs}`);
    holder.replaceChildren(rows.length ? table([
      { label: "Name", render: (u) => el("div", {}, el("strong", {}, u.full_name), el("div", { class: "small muted" }, u.email)) },
      { label: "Role", render: (u) => el("span", { class: "badge badge-brand" }, u.role_label) },
      { label: "Clinic", render: (u) => u.clinic_name || el("span", { class: "muted" }, "—") },
      { label: "Status", render: (u) => statusBadge(u.status) },
      { label: "Last sign-in", render: (u) => u.last_login_at ? timeAgo(u.last_login_at) : "Never" },
      { label: "Joined", render: (u) => fmtDate(u.created_at, false) },
      { label: "", render: (u) => u.id === ctx.me.id ? el("span", { class: "small muted" }, "You") : el("button", { class: "btn btn-sm", onclick: async () => {
        const next = u.status === "active" ? "disabled" : "active";
        if (!(await confirmDialog(`${next === "disabled" ? "Disable" : "Enable"} ${u.full_name}?`,
          next === "disabled" ? "The user is signed out everywhere immediately." : "The user will be able to sign in again.", next === "disabled" ? "Disable" : "Enable", next === "disabled"))) return;
        try { await api(`/admin/users/${u.id}`, { method: "PATCH", json: { status: next } }); toast("Updated.", "ok"); load(); } catch (e) { toast(e.message, "error"); }
      } }, u.status === "active" ? "Disable" : "Enable") },
    ], rows) : emptyState("users", "No users found", null));
  };
  roleSel.onchange = load;
  q.oninput = () => { clearTimeout(timer); timer = setTimeout(load, 300); };
  await load();
  return el("div", { class: "card" }, el("div", { class: "toolbar" }, q, roleSel), holder);
}

// ------------------------------------------------------------------ oversight (admin + auditor)
async function audit() {
  setTitle("Audit log", "Sign-ins, record access, changes and exports across the platform");
  const action = el("input", { class: "input", placeholder: "Filter by action, e.g. summary.accepted" });
  const holder = el("div", {});
  const load = async () => {
    const rows = await api(`/audit/events?limit=300${action.value.trim() ? `&action=${encodeURIComponent(action.value.trim())}` : ""}`);
    holder.replaceChildren(rows.length ? auditTable(rows) : emptyState("log", "No events", null));
  };
  action.onchange = load;
  await load();
  return el("div", { class: "card" }, el("div", { class: "toolbar" }, action, el("button", { class: "btn", onclick: load }, "Apply")), holder);
}

async function metrics(canPurge) {
  setTitle("Operations", "Latency, reliability and retention. Counts only, no patient data.");
  const m = await api("/admin/metrics");
  const timers = Object.entries(m.timers || {});
  const purge = canPurge ? el("button", { class: "btn", onclick: async () => {
    if (!(await confirmDialog("Run retention purge?", "Permanently deletes every consultation past its clinic's retention period, and unconsented sessions older than one day.", "Run purge", true))) return;
    try { const r = await api("/admin/retention/purge", { method: "POST" }); toast(`${r.deleted_sessions} expired consultation(s) deleted.`, "ok"); } catch (e) { toast(e.message, "error"); }
  } }, "Run retention purge now") : null;
  const gate = m.latency_gate || {};
  return el("div", {},
    el("div", { class: "kpis" },
      kpi("Uptime", `${Math.round((m.uptime_s || 0) / 60)} min`, "Since last restart"),
      kpi("Turn latency p95", gate.turn_p95_ms != null ? `${Math.round(gate.turn_p95_ms)} ms` : "—", `Limit: ${gate.limit ?? "not set"}`, gate.status === "fail" ? "danger" : "ok"),
      kpi("Abandoned (idle 1h)", m.abandoned_sessions_idle_1h, "Consented but unfinished", "warn"),
      kpi("Sessions", sum(m.sessions_by_status), "All statuses")),
    el("div", { class: "cols-even" },
      card("Sessions by status", bars(m.sessions_by_status)),
      card("Event counters", Object.keys(m.counters || {}).length ? bars(m.counters) : el("p", { class: "muted small" }, "No events since restart."))),
    card("Timers", timers.length ? table([{ label: "Timer", key: "k" }, { label: "Count", key: "count" }, { label: "p50 ms", key: "p50" }, { label: "p95 ms", key: "p95" }],
      timers.map(([k, v]) => ({ k, count: v.count, p50: v.p50_ms != null ? Math.round(v.p50_ms) : "—", p95: v.p95_ms != null ? Math.round(v.p95_ms) : "—" })))
      : el("p", { class: "muted small" }, "No timings recorded since restart."), purge));
}

async function auditorOverview() {
  setTitle("Oversight overview", "Read-only access to audit logs and operational metrics");
  const o = await api("/admin/overview");
  const recent = await api("/audit/events?limit=12");
  return el("div", {},
    el("div", { class: "kpis" },
      kpi("Clinics", sum(o.clinics_by_status), `${o.clinics_by_status.approved || 0} approved`),
      kpi("Users", sum(o.users_by_role), "All roles"),
      kpi("Consultations", o.consultations_total, `${o.consultations_this_week} this week`),
      kpi("Escalations", o.escalations_total, "Red-flag advice given", "danger")),
    card("Recent audit events", auditTable(recent), el("a", { class: "btn btn-sm", href: "#/audit" }, "Full log")));
}

// ------------------------------------------------------------------ clinical safety reviewer
async function safetyRules() {
  setTitle("Red-flag safety rules", "Deterministic escalation rules (version-controlled; changes need clinical review)");
  const r = await api("/safety/rules");
  const runBtn = el("button", { class: "btn btn-primary" }, icon("shield"), "Run release safety suite");
  const result = el("div", {});
  runBtn.onclick = async () => {
    runBtn.disabled = true; result.replaceChildren(el("div", { class: "loading" }, "Running…"));
    try {
      const rep = await api("/safety/test-suite", { method: "POST" });
      result.replaceChildren(
        el("div", { class: `alert ${rep.release_gate_passed ? "alert-ok" : "alert-error"}` },
          rep.release_gate_passed ? `Release gate PASSED: ${rep.cases} cases, no critical false negatives.` : `Release gate FAILED: ${rep.critical_false_negatives.length} critical false negative(s).`),
        el("div", { class: "kpis" }, kpi("Cases", rep.cases), kpi("Sensitivity", `${Math.round(rep.sensitivity * 1000) / 10}%`, null, "ok"),
          kpi("Specificity", `${Math.round(rep.specificity * 1000) / 10}%`), kpi("False negatives", rep.false_negatives.length, null, rep.false_negatives.length ? "danger" : "ok")),
        table([{ label: "Scenario", render: (x) => x.text }, { label: "Expected", render: (x) => JSON.stringify(x.expect) },
          { label: "Escalated", render: (x) => x.escalated.join(", ") || "—" }, { label: "Result", render: (x) => x.passed ? el("span", { class: "badge badge-ok" }, "pass") : el("span", { class: "badge badge-danger" }, "fail") }],
        rep.results.filter((x) => !x.passed).concat(rep.results.filter((x) => x.passed)).slice(0, 80)));
    } catch (e) { result.replaceChildren(el("div", { class: "alert alert-error" }, e.message)); }
    runBtn.disabled = false;
  };
  return el("div", {},
    el("div", { class: "kpis" }, kpi("Ruleset version", r.version), kpi("Rules", r.rules.length),
      kpi("Critical", r.rules.filter((x) => x.severity === "critical").length, null, "danger"), kpi("Approved by", r.approved_by || "—", r.approved_at || "")),
    card("Release safety suite", result, runBtn),
    card("Rules", table([
      { label: "ID", render: (x) => el("code", {}, x.id) }, { label: "Title", key: "title" },
      { label: "Severity", render: (x) => el("span", { class: `badge ${x.severity === "critical" ? "badge-danger" : "badge-warn"}` }, x.severity) },
      { label: "Action", render: (x) => el("span", { class: "badge" }, x.action) },
      { label: "Triggers", render: (x) => String((x.triggers || []).length) },
    ], r.rules)));
}

async function scenarios() {
  setTitle("Scenario tester", "Check how the red-flag engine handles a phrase, in any supported language");
  const input = el("textarea", { class: "input", rows: 5, placeholder: "One phrase per line, e.g.\nmujhe seene mein dard hai\nno chest pain, just a cough" });
  const out = el("div", {});
  const btn = el("button", { class: "btn btn-primary", type: "submit" }, "Evaluate");
  const form = el("form", {}, formField("Phrases", input), btn);
  form.onsubmit = async (e) => {
    e.preventDefault();
    const texts = input.value.split("\n").map((x) => x.trim()).filter(Boolean);
    if (!texts.length) return;
    const res = await api("/safety/evaluate", { method: "POST", json: { texts } });
    out.replaceChildren(table([{ label: "Phrase", render: (x) => x.text },
      { label: "Matches", render: (x) => x.matches.length ? x.matches.map((mm) => el("div", {}, el("span", { class: `badge ${mm.action === "confirm" ? "badge-warn" : mm.negated ? "" : "badge-danger"}` }, `${mm.rule_id} · ${mm.action}${mm.negated ? " · negated" : ""}`))) : el("span", { class: "badge badge-ok" }, "no red flag") }], res));
  };
  return el("div", { class: "cols-even" }, card("Test phrases", form), card("Results", out));
}

async function knowledge(canManage) {
  setTitle("Knowledge sources", "Approved, versioned health information used for patient education (with citations)");
  const rows = await api("/knowledge/sources");
  const reload = async () => document.getElementById("view").replaceChildren(await knowledge(canManage));
  const decide = async (s, d) => {
    if (!(await confirmDialog(`${d === "approve" ? "Approve" : "Revoke"} source?`, `${s.title}: the retrieval index will be rebuilt.`, d === "approve" ? "Approve" : "Revoke", d !== "approve"))) return;
    try { await api(`/knowledge/sources/${encodeURIComponent(s.source_id)}/${d}`, { method: "POST" }); toast("Updated.", "ok"); reload(); } catch (e) { toast(e.message, "error"); }
  };
  const sync = canManage ? el("button", { class: "btn", onclick: async () => {
    try { const r = await api("/knowledge/sync", { method: "POST" }); toast(`Synced. Index ${r.index_version}.`, "ok"); reload(); } catch (e) { toast(e.message, "error"); }
  } }, "Sync from repository") : null;
  return card(`Sources (${rows.length})`, table([
    { label: "Title", render: (s) => el("div", {}, el("strong", {}, s.title), el("div", { class: "small muted" }, `${s.publisher} · ${s.language} · ${s.jurisdiction || ""}`)) },
    { label: "Reviewed", render: (s) => s.review_date || "—" },
    { label: "Status", render: (s) => s.approval_status === "approved" ? statusBadge("approved") : el("span", { class: "badge badge-danger" }, s.approval_status) },
    { label: "Approved by", render: (s) => s.approved_by || "—" },
    { label: "", render: (s) => canManage ? (s.approval_status === "approved"
      ? el("button", { class: "btn btn-sm", onclick: () => decide(s, "revoke") }, "Revoke")
      : el("button", { class: "btn btn-sm btn-primary", onclick: () => decide(s, "approve") }, "Approve")) : "" },
  ], rows), sync);
}

async function feedback() {
  setTitle("User feedback", "Problems reported by patients and staff");
  const rows = await api("/admin/feedback");
  return el("div", { class: "card" }, rows.length ? table([
    { label: "Reported", render: (f) => fmtDate(f.created_at) },
    { label: "Category", render: (f) => el("span", { class: "badge" }, f.category) },
    { label: "Message", render: (f) => f.message },
    { label: "Status", render: (f) => el("span", { class: "badge" }, f.status) },
  ], rows) : emptyState("message", "No feedback yet", null));
}
