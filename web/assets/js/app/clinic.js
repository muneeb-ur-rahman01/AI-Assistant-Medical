// Clinic workspace: clinicians and clinic administrators. Only records patients sent to THIS clinic are visible.
import { api } from "../api.js";
import { el, icon, fmtDate, timeAgo, toast, modal, confirmDialog, formField, emptyState, recordStatus, statusBadge, LANG_LABEL } from "../ui.js";
import { card, kpi, table } from "./common.js";
import { setTitle, refreshNav } from "./shell.js";

export async function setup(ctx) {
  const me = ctx.me;
  const isAdmin = me.role === "clinic_admin";
  const approved = me.clinic && me.clinic.status === "approved";
  const nav = [{ href: "#/", label: "Overview", icon: "home" }];
  if (approved) nav.push({ href: "#/records", label: "Patient records", icon: "inbox" });
  if (isAdmin) nav.push({ group: "Clinic administration" }, { href: "#/staff", label: "Staff & access", icon: "users" },
    { href: "#/settings", label: "Clinic profile", icon: "settings" }, { href: "#/audit", label: "Audit log", icon: "log" });
  nav.push({ group: "Account" }, { href: "#/account", label: "Account & security", icon: "key" });

  if (approved) {
    api("/clinician/overview").then((o) => { nav[1].count = o.awaiting_review || null; refreshNav(); }).catch(() => {});
  }
  const routes = [{ path: "/", render: () => (approved ? overview(ctx) : pendingOverview(ctx)) }];
  if (approved) routes.push({ path: "/records", render: () => records(ctx) }, { path: "/records/:id", render: (p) => recordView(ctx, p.id) });
  if (isAdmin) routes.push({ path: "/staff", render: () => staff(ctx) }, { path: "/settings", render: () => settings(ctx) },
    { path: "/audit", render: () => auditLog(ctx) });
  return { nav, routes };
}

function pendingOverview(ctx) {
  const c = ctx.me.clinic;
  setTitle("Overview", c ? c.name : "");
  const msg = c && c.status === "pending"
    ? "Your clinic registration is being verified by the MediVoice team. Patients will be able to choose your clinic once it is approved."
    : `Your clinic is ${c ? c.status : "not set up"}. Patient records are unavailable. Please contact MediVoice support.`;
  return el("div", {}, el("div", { class: `alert ${c && c.status === "pending" ? "alert-warn" : "alert-error"}` }, msg),
    ctx.me.role === "clinic_admin" ? el("div", { class: "cards-3", style: "display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:16px" },
      quickLink("settings", "Complete your clinic profile", "Add your address, phone and a description patients will see.", "#/settings"),
      quickLink("users", "Invite your clinicians", "Create accounts for the doctors who will review consultations.", "#/staff"),
      quickLink("key", "Secure your account", "Review your password and sessions.", "#/account")) : null);
}

function quickLink(iconName, title, text, href) {
  return el("a", { class: "card", href, style: "color:inherit;text-decoration:none" }, el("div", { class: "card-body" },
    el("div", { class: "icon-tile" }, icon(iconName)), el("h4", {}, title), el("p", { class: "muted small", style: "margin:0" }, text)));
}

function recordColumns() {
  return [
    { label: "Received", render: (r) => el("div", {}, fmtDate(r.created_at), el("div", { class: "small muted" }, `updated ${timeAgo(r.updated_at)}`)) },
    { label: "Patient", render: (r) => el("strong", {}, r.patient ? r.patient.name : "—") },
    { label: "Chief complaint", render: (r) => r.chief_complaint || el("span", { class: "muted" }, "—") },
    { label: "Status", render: recordStatus },
    { label: "Red flags", render: (r) => r.safety_flags.length ? r.safety_flags.map((f) => el("span", { class: "badge badge-danger", style: "margin:0 4px 4px 0" }, f)) : el("span", { class: "muted" }, "None") },
    { label: "Summary", render: (r) => r.summary_status ? el("span", {}, `v${r.summary_version} `, statusBadge(r.summary_status)) : el("span", { class: "muted" }, "Not submitted") },
    { label: "Follow-up", render: (r) => el("div", {}, r.open_callbacks ? el("span", { class: "badge badge-warn" }, `${r.open_callbacks} call-back`) : null,
      r.responses ? el("span", { class: "badge", style: "margin-left:4px" }, `${r.responses} sent`) : null) },
  ];
}
const openRecord = (r) => { location.hash = `#/records/${r.id}`; };

async function overview(ctx) {
  setTitle("Clinic overview", ctx.me.clinic.name);
  const o = await api("/clinician/overview");
  return el("div", {},
    el("div", { class: "kpis" },
      kpi("Awaiting review", o.awaiting_review, "Submitted summaries to sign off", o.awaiting_review ? "warn" : "accent"),
      kpi("Escalated", o.escalated, "Red-flag advice given", o.escalated ? "danger" : "accent"),
      kpi("Open call-backs", o.open_callbacks, "Requested or scheduled", "accent"),
      kpi("Reviewed", o.reviewed, "Signed off by a clinician", "ok"),
      kpi("New this week", o.new_this_week, `${o.total_records} records in total`)),
    el("div", { class: "cols" },
      card("Latest activity", o.recent.length ? table(recordColumns().filter((c) => c.label !== "Follow-up"), o.recent, openRecord)
        : emptyState("inbox", "No consultations yet", "Records appear here when patients choose your clinic."),
      el("a", { class: "btn btn-sm", href: "#/records" }, "Open queue")),
      el("div", {},
        card("Work queue", el("div", { style: "display:grid;gap:8px" },
          el("a", { class: "btn", href: "#/records?status=awaiting_review" }, `Review submitted summaries (${o.awaiting_review})`),
          el("a", { class: "btn", href: "#/records?status=escalated" }, `Check escalated consultations (${o.escalated})`),
          el("a", { class: "btn", href: "#/records" }, "All patient records"))),
        card("Reminder", el("p", { class: "small muted", style: "margin:0" },
          "AI-generated content is a draft. Verify each field against the patient's own words before accepting a summary. Only accepted summaries can be exported.")))));
}

async function records() {
  setTitle("Patient records", "Consultations patients have sent to your clinic");
  const params = new URLSearchParams(location.hash.split("?")[1] || "");
  const statusSel = el("select", { class: "input" },
    [["", "All records"], ["awaiting_review", "Awaiting review"], ["escalated", "Escalated"], ["in_progress", "In progress"],
      ["completed", "Submitted"], ["reviewed", "Reviewed"]].map(([v, t]) => el("option", { value: v, selected: v === (params.get("status") || "") }, t)));
  const q = el("input", { class: "input", type: "search", placeholder: "Search patient, complaint or ID…" });
  const holder = el("div", {}, el("div", { class: "loading" }, "Loading…"));
  let timer;
  const load = async () => {
    const qs = new URLSearchParams();
    if (statusSel.value) qs.set("status", statusSel.value);
    if (q.value.trim()) qs.set("q", q.value.trim());
    const rows = await api(`/clinician/sessions?${qs}`);
    holder.replaceChildren(rows.length ? table(recordColumns(), rows, openRecord) : emptyState("inbox", "No matching records", null));
  };
  statusSel.onchange = load;
  q.oninput = () => { clearTimeout(timer); timer = setTimeout(load, 300); };
  load().catch((e) => holder.replaceChildren(el("div", { class: "alert alert-error" }, e.message)));
  return el("div", { class: "card" }, el("div", { class: "toolbar" }, q, statusSel, el("div", { class: "spacer" }),
    el("button", { class: "btn", onclick: load }, "Refresh")), holder);
}

// ------------------------------------------------------------------ review workspace
async function recordView(ctx, id) {
  const s = await api(`/clinician/sessions/${id}`);
  const canReview = s.can_review;
  const rerender = async () => document.getElementById("view").replaceChildren(await recordView(ctx, id));
  setTitle(s.patient ? s.patient.name : "Patient record", `Record ${s.id.slice(0, 8)} · ${fmtDate(s.created_at)}`);
  const latest = s.summaries[s.summaries.length - 1];
  const dir = s.language === "ur" ? "rtl" : "ltr";

  // --- patient & status
  const patientCard = card("Patient", el("dl", { class: "dl", style: "grid-template-columns:110px 1fr" },
    el("dt", {}, "Name"), el("dd", {}, s.patient?.name || "—"),
    el("dt", {}, "Email"), el("dd", {}, s.patient?.email || "—"),
    el("dt", {}, "Phone"), el("dd", {}, s.patient?.phone || "—"),
    el("dt", {}, "Language"), el("dd", {}, LANG_LABEL[s.language]),
    el("dt", {}, "Consent"), el("dd", {}, `${s.consent.version}${s.consent.audio_retention ? " · audio kept" : ""}`),
    el("dt", {}, "Status"), el("dd", {}, recordStatus({ ...s, summary_status: latest?.review_status })),
    el("dt", {}, "Retention"), el("dd", {}, s.retention_expiry ? `until ${fmtDate(s.retention_expiry, false)}` : "—")));

  // --- summary editor
  let summaryBody;
  if (latest) {
    const c = latest.content;
    const narrative = el("textarea", { class: "input", rows: 5, disabled: !canReview }, c.narrative || "");
    const notes = el("textarea", { class: "input", rows: 3, disabled: !canReview, placeholder: "Notes for the clinic team" }, c.clinician_notes ? c.clinician_notes.text : "");
    const assessment = el("textarea", { class: "input", rows: 3, disabled: !canReview, placeholder: "Your clinical assessment (stored separately from patient-reported information)" }, latest.clinical_assessment || "");
    const changeNote = el("input", { class: "input", placeholder: "Reason for this change (required)" });
    const saveVersion = async (regenerate) => {
      if (!changeNote.value.trim()) return toast("Please give a reason for the change.", "error");
      try {
        await api(`/clinician/sessions/${id}/summaries`, { method: "POST", json: { change_note: changeNote.value.trim(), regenerate_from_fields: regenerate,
          narrative: regenerate ? null : narrative.value, clinician_notes: notes.value || null } });
        toast("New summary version saved.", "ok"); rerender();
      } catch (e) { toast(e.message, "error"); }
    };
    const review = async (decision) => {
      let reason = null;
      if (decision === "reject") {
        const r = el("textarea", { class: "input", required: true });
        reason = await modal({ title: "Reject summary", confirmText: "Reject", danger: true, body: formField("Reason", r), onConfirm: () => { if (!r.value.trim()) throw new Error("A reason is required."); return r.value.trim(); } });
        if (!reason) return;
      } else if (!(await confirmDialog("Accept summary?", `Accept version ${latest.version} as reviewed? All fields will be marked as clinician-reviewed.`, "Accept"))) return;
      try {
        await api(`/clinician/sessions/${id}/summaries/${latest.version}/review`, { method: "POST", json: { decision, clinical_assessment: assessment.value || null, reason } });
        toast(decision === "accept" ? "Summary accepted." : "Summary rejected.", "ok"); rerender();
      } catch (e) { toast(e.message, "error"); }
    };
    const exportBtn = el("button", { class: "btn", disabled: !s.summaries.some((x) => x.review_status === "accepted"), onclick: async () => {
      try {
        const doc = await api(`/clinician/sessions/${id}/export`);
        const a = el("a", { href: URL.createObjectURL(new Blob([JSON.stringify(doc, null, 2)], { type: "application/json" })), download: `medivoice-${id}.json` });
        a.click();
      } catch (e) { toast(e.message, "error"); }
    } }, icon("file"), "Export (FHIR)");
    const unknowns = el("ul", { class: "small", style: "margin:0;padding-left:18px" },
      ...c.unknowns.map((u) => el("li", {}, `${u.label}: ${u.reason}`)),
      ...c.unresolved_questions.map((q) => el("li", {}, `Question: “${q.question}” — ${q.reason}`)));
    summaryBody = el("div", {},
      el("div", { class: "alert alert-warn small" }, c.disclaimer),
      formField(`Narrative (${c.narrative_origin})`, narrative),
      (c.unknowns.length || c.unresolved_questions.length) ? el("div", { class: "field" }, el("label", {}, "Unknowns & open questions"), unknowns) : null,
      formField("Clinician notes", notes),
      formField("Clinical assessment", assessment),
      canReview ? el("div", {}, formField("Change note", changeNote),
        el("div", { style: "display:flex;gap:8px;flex-wrap:wrap" },
          el("button", { class: "btn", onclick: () => saveVersion(false) }, "Save as new version"),
          el("button", { class: "btn", onclick: () => saveVersion(true) }, "Regenerate from fields"),
          el("div", { style: "flex:1" }),
          el("button", { class: "btn btn-danger", onclick: () => review("reject") }, "Reject"),
          el("button", { class: "btn btn-primary", onclick: () => review("accept") }, icon("check"), "Accept"),
          exportBtn))
        : el("div", { style: "display:flex;gap:8px;align-items:center" }, el("span", { class: "small muted" }, "Only clinicians can edit or sign off summaries."), exportBtn));
  } else {
    summaryBody = emptyState("file", "No summary yet", "The patient has not finished and sent this consultation.");
  }
  const versions = latest ? el("ul", { class: "timeline" }, ...s.summaries.slice().reverse().map((v) => el("li", {},
    el("div", {}, el("strong", {}, `v${v.version}`), " ", statusBadge(v.review_status)),
    el("div", { class: "small muted" }, `${v.author} · ${fmtDate(v.generated_at)}${v.change_note ? ` · “${v.change_note}”` : ""}${v.reviewer ? ` · reviewed by ${v.reviewer}` : ""}`)))) : null;

  // --- fields with evidence
  const segText = Object.fromEntries(s.messages.map((m) => [m.id, m.normalized_text || m.text]));
  const editField = async (f) => {
    const value = el("input", { class: "input", value: f.value || "" });
    const note = el("input", { class: "input", placeholder: "Optional note for the audit trail" });
    const ok = await modal({ title: `Edit “${f.label}”`, body: el("div", {}, formField("Value (leave empty to mark unknown)", value), formField("Note", note)),
      onConfirm: () => api(`/clinician/sessions/${id}/fields/${f.id}`, { method: "PATCH", json: { value: value.value.trim() || null, status: value.value.trim() ? "captured" : "unknown", note: note.value.trim() || null } }) });
    if (ok) { toast("Field updated.", "ok"); rerender(); }
  };
  const fieldsTable = table([
    { label: "Field", render: (f) => el("strong", {}, f.label) },
    { label: "Value", render: (f) => el("span", { dir }, f.status === "captured" ? (f.display_value || f.value) : `(${f.status})`) },
    { label: "Provenance", render: (f) => el("div", {}, el("div", { class: "small muted" }, `${Math.round(f.confidence * 100)}% · ${f.source}`),
      f.confirmed_by_user ? el("span", { class: "badge badge-ok" }, "patient confirmed") : el("span", { class: "badge badge-warn" }, "AI-extracted"), " ",
      f.reviewed_by_clinician ? el("span", { class: "badge badge-info" }, "reviewed") : null) },
    { label: "Evidence", render: (f) => (f.transcript_spans || []).length
      ? el("div", {}, ...f.transcript_spans.map((sp) => el("div", { class: "quote", dir }, `“${(segText[sp.segment_id] || "").slice(sp.start, sp.end)}”`)))
      : el("span", { class: "small muted" }, f.source === "policy" ? "not provided" : "entered directly") },
    { label: "", render: (f) => canReview ? el("button", { class: "btn btn-sm", onclick: () => editField(f) }, "Edit") : "" },
  ], s.fields);

  // --- safety
  const safety = s.safety_events.length ? el("ul", { class: "list-plain" }, ...s.safety_events.map((e) => el("li", {},
    el("div", { style: "display:flex;gap:8px;align-items:center;flex-wrap:wrap" },
      el("span", { class: `badge ${e.action === "confirm" ? "badge-warn" : "badge-danger"}` }, `${e.rule_id} · ${e.action}`),
      el("span", { class: "small muted" }, `severity ${e.severity} · rules ${e.rule_version} · ${fmtDate(e.created_at)}`)),
    el("div", { class: "small", style: "margin-top:4px" }, `Indicators: ${e.matched_indicators.join(", ")}${e.negated ? " (negated mention)" : ""}`),
    el("div", { class: "small muted" }, `Patient outcome: ${e.outcome ? e.outcome.replace(/_/g, " ") : "not recorded"}`))))
    : el("p", { class: "muted small", style: "margin:0" }, "No red-flag rules triggered.");

  // --- transcript
  const transcript = el("div", { class: "chat", style: "height:auto;max-height:520px", dir },
    ...s.messages.map((m) => {
      const msg = el("div", { class: `msg ${m.speaker === "assistant" ? "assistant" : "patient"}` },
        el("span", { class: "tag" }, m.speaker === "assistant" ? "AI-generated (MediVoice)"
          : `Patient · ${m.source}${m.asr_confidence != null ? ` · ASR ${Math.round(m.asr_confidence * 100)}%` : ""} · ${m.language}`), m.text);
      if (m.citations) msg.append(el("div", { class: "cite" }, "Sources: " + m.citations.map((c) => `${c.title} (${c.publisher}, ${c.review_date})`).join("; ")));
      return msg;
    }));

  // --- communication with the patient
  const kind = el("select", { class: "input" }, el("option", { value: "message" }, "Message"), el("option", { value: "appointment" }, "Appointment"),
    el("option", { value: "visit_advised" }, "Advise a visit"));
  const when = el("input", { class: "input", placeholder: "e.g. Tue 14 Dec, 10:30 am" });
  const whenField = formField("Appointment time", when);
  whenField.classList.add("hidden");
  kind.onchange = () => whenField.classList.toggle("hidden", kind.value !== "appointment");
  const message = el("textarea", { class: "input", rows: 4, placeholder: "Write to the patient. Avoid abbreviations; the patient may read this in their second language." });
  const sendBtn = el("button", { class: "btn btn-primary", type: "submit" }, icon("message"), "Send to patient");
  const respondForm = el("form", {}, el("div", { class: "grid-2" }, formField("Type", kind), whenField), formField("Message", message), sendBtn);
  respondForm.onsubmit = async (e) => {
    e.preventDefault();
    if (!message.value.trim()) return toast("Please write a message.", "error");
    sendBtn.disabled = true;
    try {
      await api(`/clinician/sessions/${id}/responses`, { method: "POST", json: { kind: kind.value, message: message.value.trim(), appointment_at: kind.value === "appointment" ? (when.value.trim() || null) : null } });
      toast("Sent to the patient.", "ok"); rerender();
    } catch (ex) { toast(ex.message, "error"); sendBtn.disabled = false; }
  };
  const history = s.responses.length ? el("div", {}, ...s.responses.slice().reverse().map((r) => el("div", { class: "message-card" },
    el("div", { class: "meta" }, el("span", {}, el("strong", {}, r.author_name), ` · ${r.kind.replace("_", " ")}${r.appointment_at ? ` · ${r.appointment_at}` : ""}`),
      el("span", {}, `${fmtDate(r.created_at)} · ${r.read_by_patient_at ? "read" : "unread"}`)),
    el("div", { style: "white-space:pre-wrap" }, r.message)))) : el("p", { class: "muted small" }, "No messages sent yet.");

  const callbacks = s.callbacks.length ? el("ul", { class: "list-plain" }, ...s.callbacks.map((c) => {
    const sel = el("select", { class: "input", style: "width:auto;padding:5px 8px" },
      ["requested", "scheduled", "completed", "cancelled"].map((v) => el("option", { value: v, selected: v === c.status }, v)));
    sel.onchange = async () => {
      try { await api(`/clinician/sessions/${id}/callbacks/${c.id}`, { method: "PATCH", json: { status: sel.value } }); toast("Call-back updated.", "ok"); }
      catch (e) { toast(e.message, "error"); }
    };
    return el("li", {}, el("div", { style: "display:flex;justify-content:space-between;gap:8px;align-items:center" },
      el("div", {}, el("strong", {}, c.kind === "appointment" ? "Appointment request" : "Call-back request"),
        el("div", { class: "small muted" }, `${c.preferred_time || "Any time"} · ${c.contact || s.patient?.phone || "no number given"}`)), sel));
  })) : el("p", { class: "muted small", style: "margin:0" }, "No call-back requests.");

  return el("div", {},
    el("div", { class: "page-title" }, el("div", {}, el("a", { href: "#/records", class: "small" }, "← Back to records"),
      el("h2", { style: "margin-top:6px" }, s.patient?.name || "Patient record"),
      el("p", {}, s.fields.find((f) => f.field_name === "chief_complaint" && f.value)?.value || "No chief complaint recorded"))),
    s.status === "escalated" ? el("div", { class: "alert alert-error" }, "Red-flag escalation: emergency advice was shown to this patient. Review the safety events below.") : null,
    el("div", { class: "cols" },
      el("div", {},
        card(`Summary${latest ? ` · v${latest.version}` : ""}`, summaryBody, latest ? statusBadge(latest.review_status) : null),
        card("Extracted fields & evidence", fieldsTable),
        card("Transcript", transcript)),
      el("div", {},
        patientCard,
        card("Respond to patient", el("div", {}, respondForm, el("hr", { style: "border:0;border-top:1px solid var(--line);margin:18px 0" }), el("h4", {}, "Sent messages"), history)),
        card("Call-back requests", callbacks),
        card("Safety events", safety),
        versions ? card("Summary versions", versions) : null)));
}

// ------------------------------------------------------------------ clinic administration
async function staff(ctx) {
  setTitle("Staff & access", "Who in your clinic can sign in, and what they can do");
  const rows = await api("/clinic/staff");
  const add = async () => {
    const name = el("input", { class: "input", required: true });
    const email = el("input", { class: "input", type: "email", required: true });
    const role = el("select", { class: "input" }, el("option", { value: "clinician" }, "Clinician: review records and sign off summaries"),
      el("option", { value: "clinic_admin" }, "Clinic admin: manage staff and settings"));
    const pw = el("input", { class: "input", type: "text", required: true, autocomplete: "off" });
    const ok = await modal({ title: "Add staff member", confirmText: "Create account",
      body: el("div", {}, formField("Full name", name), formField("Work email", email), formField("Role", role),
        formField("Temporary password", pw, "Share it securely. They must change it when they first sign in. At least 10 characters with letters and numbers.")),
      onConfirm: () => api("/clinic/staff", { method: "POST", json: { full_name: name.value.trim(), email: email.value.trim(), role: role.value, temporary_password: pw.value } }) });
    if (ok) { toast("Account created.", "ok"); document.getElementById("view").replaceChildren(await staff(ctx)); }
  };
  const toggle = async (u) => {
    const next = u.status === "active" ? "disabled" : "active";
    if (!(await confirmDialog(next === "disabled" ? "Disable account?" : "Enable account?",
      next === "disabled" ? `${u.full_name} will be signed out immediately and will no longer be able to access patient records.` : `${u.full_name} will be able to sign in again.`,
      next === "disabled" ? "Disable" : "Enable", next === "disabled"))) return;
    try { await api(`/clinic/staff/${u.id}`, { method: "PATCH", json: { status: next } }); toast("Updated.", "ok"); document.getElementById("view").replaceChildren(await staff(ctx)); }
    catch (e) { toast(e.message, "error"); }
  };
  return el("div", {},
    el("div", { class: "card" }, el("div", { class: "card-head" }, el("h3", {}, `Team (${rows.length})`),
      el("button", { class: "btn btn-primary", onclick: add }, icon("plus"), "Add staff member")),
    table([
      { label: "Name", render: (u) => el("div", {}, el("strong", {}, u.full_name), el("div", { class: "small muted" }, u.email)) },
      { label: "Role", render: (u) => el("span", { class: "badge badge-brand" }, u.role_label) },
      { label: "Status", render: (u) => el("div", {}, statusBadge(u.status), u.must_change_password ? el("div", { class: "small muted" }, "awaiting first sign-in") : null) },
      { label: "Last sign-in", render: (u) => u.last_login_at ? timeAgo(u.last_login_at) : "Never" },
      { label: "", render: (u) => u.id === ctx.me.id ? el("span", { class: "small muted" }, "You") :
        el("button", { class: `btn btn-sm ${u.status === "active" ? "" : "btn-primary"}`, onclick: () => toggle(u) }, u.status === "active" ? "Disable" : "Enable") },
    ], rows)),
    card("Role permissions", table([{ label: "Role", key: "r" }, { label: "Can do", key: "d" }], [
      { r: "Clinician", d: "View this clinic's patient records, edit fields, create summary versions, accept/reject, export, respond to patients" },
      { r: "Clinic admin", d: "View records and respond to patients; manage staff, clinic profile, retention and audit log. Cannot sign off summaries." },
    ])));
}

async function settings(ctx) {
  setTitle("Clinic profile", "What patients see when choosing your clinic");
  const c = await api("/clinic/profile");
  const f = {
    name: el("input", { class: "input", value: c.name }), city: el("input", { class: "input", value: c.city }),
    address: el("input", { class: "input", value: c.address || "" }), phone: el("input", { class: "input", value: c.phone || "" }),
    email: el("input", { class: "input", type: "email", value: c.email || "" }),
    description: el("textarea", { class: "input", rows: 4 }, c.description || ""),
    retention_days: el("input", { class: "input", type: "number", min: 1, max: 3650, value: c.retention_days || 30 }),
  };
  const langs = Object.entries(LANG_LABEL).map(([v, t]) => {
    const cb = el("input", { type: "checkbox", value: v, checked: (c.languages || []).includes(v) });
    return { cb, node: el("label", { class: "check" }, cb, t) };
  });
  const btn = el("button", { class: "btn btn-primary", type: "submit" }, "Save changes");
  const form = el("form", {},
    el("div", { class: "grid-2" }, formField("Clinic name", f.name), formField("City", f.city)),
    formField("Address", f.address),
    el("div", { class: "grid-2" }, formField("Phone", f.phone), formField("Email", f.email)),
    formField("Description", f.description, "Shown to patients in the clinic directory."),
    el("div", { class: "grid-2" }, el("div", { class: "field" }, el("label", {}, "Languages offered"), ...langs.map((l) => l.node)),
      formField("Record retention (days)", f.retention_days, "New consultations are deleted automatically after this period.")),
    btn);
  form.onsubmit = async (e) => {
    e.preventDefault(); btn.disabled = true;
    const opt = (x) => (x.value.trim() ? x.value.trim() : null);
    try {
      await api("/clinic/profile", { method: "PUT", json: { name: f.name.value.trim(), city: f.city.value.trim(), address: opt(f.address), phone: opt(f.phone),
        email: opt(f.email), description: opt(f.description), languages: langs.filter((l) => l.cb.checked).map((l) => l.cb.value),
        retention_days: Number(f.retention_days.value) } });
      toast("Clinic profile saved.", "ok");
    } catch (ex) { toast(ex.message, "error"); } finally { btn.disabled = false; }
  };
  return el("div", { class: "cols" }, card("Profile", form),
    card("Verification", el("dl", { class: "dl", style: "grid-template-columns:110px 1fr" },
      el("dt", {}, "Status"), el("dd", {}, statusBadge(c.status)),
      el("dt", {}, "Registered"), el("dd", {}, fmtDate(c.created_at, false)),
      el("dt", {}, "Reviewed"), el("dd", {}, c.reviewed_at ? fmtDate(c.reviewed_at) : "—"),
      c.review_note ? [el("dt", {}, "Note"), el("dd", {}, c.review_note)] : null)));
}

async function auditLog() {
  setTitle("Audit log", "Every access and change to your clinic's records");
  const rows = await api("/clinic/audit?limit=300");
  return el("div", { class: "card" }, rows.length ? auditTable(rows) : emptyState("log", "No events yet", null));
}

export function auditTable(rows) {
  return table([
    { label: "Time", render: (e) => fmtDate(e.ts) },
    { label: "Actor", render: (e) => el("div", {}, el("code", { class: "small" }, e.actor), el("div", { class: "small muted" }, e.role)) },
    { label: "Action", render: (e) => el("span", { class: "badge" }, e.action) },
    { label: "Resource", render: (e) => e.resource_type ? el("span", { class: "small" }, `${e.resource_type} ${e.resource_id ? e.resource_id.slice(0, 10) : ""}`) : "—" },
    { label: "Details", render: (e) => el("code", { class: "small muted" }, Object.keys(e.details || {}).length ? JSON.stringify(e.details) : "") },
  ], rows);
}
