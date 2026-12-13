// Patient workspace: overview, new consultation (choose clinic → consent → talk), my records, record detail.
import { api } from "../api.js";
import { el, icon, fmtDate, timeAgo, toast, modal, confirmDialog, formField, emptyState, recordStatus, statusBadge, LANG_LABEL } from "../ui.js";
import { card, kpi, table } from "./common.js";
import { setTitle, onLeave, refreshNav } from "./shell.js";

let meta = null;
const getMeta = async () => (meta ||= await api("/meta"));

export async function setup(ctx) {
  const nav = [
    { href: "#/", label: "Overview", icon: "home" },
    { href: "#/consult/new", label: "New consultation", icon: "plus" },
    { href: "#/records", label: "My records", icon: "records" },
    { group: "Account" },
    { href: "#/account", label: "Account & security", icon: "key" },
  ];
  const updateUnread = async () => {
    try {
      const rows = await api("/me/records");
      nav[2].count = rows.reduce((n, r) => n + r.unread_responses, 0) || null;
      refreshNav();
    } catch { /* ignore */ }
  };
  updateUnread();
  ctx.updateUnread = updateUnread;
  return {
    nav,
    routes: [
      { path: "/", render: () => overview(ctx) },
      { path: "/consult/new", render: () => newConsultation(ctx) },
      { path: "/consult/:id", render: (p) => consultation(ctx, p.id) },
      { path: "/records", render: () => records(ctx) },
      { path: "/records/:id", render: (p) => recordDetail(ctx, p.id) },
    ],
  };
}

const openRecord = (r) => { location.hash = r.stage === "done" || r.consent_status !== "granted" ? `#/records/${r.id}` : `#/consult/${r.id}`; };

function recordColumns() {
  return [
    { label: "Started", render: (r) => el("div", {}, fmtDate(r.created_at), el("div", { class: "small muted" }, timeAgo(r.updated_at))) },
    { label: "Clinic", render: (r) => r.clinic ? r.clinic.name : "—" },
    { label: "Concern", render: (r) => r.chief_complaint || el("span", { class: "muted" }, "Not described yet") },
    { label: "Status", render: (r) => el("div", {}, recordStatus(r), r.safety_flags.length ? el("div", { style: "margin-top:4px" }, el("span", { class: "badge badge-danger" }, "Urgent advice given")) : null) },
    { label: "Clinic replies", render: (r) => r.responses ? el("span", { class: `badge ${r.unread_responses ? "badge-brand" : ""}` },
      `${r.responses}${r.unread_responses ? ` · ${r.unread_responses} new` : ""}`) : el("span", { class: "muted" }, "—") },
  ];
}

// ------------------------------------------------------------------ overview
async function overview(ctx) {
  setTitle(`Welcome, ${ctx.me.full_name.split(" ")[0]}`, "Your consultations at a glance");
  const rows = await api("/me/records");
  const active = rows.filter((r) => r.consent_status === "granted" && r.stage !== "done");
  const unread = rows.reduce((n, r) => n + r.unread_responses, 0);
  const awaiting = rows.filter((r) => r.stage === "done" && r.summary_status !== "accepted" && !r.responses).length;

  const hero = el("div", { class: "card", style: "background:linear-gradient(135deg,var(--brand-800),var(--brand-600));color:#fff;border:0;margin-bottom:22px" },
    el("div", { class: "card-body", style: "display:flex;justify-content:space-between;align-items:center;gap:20px;flex-wrap:wrap;padding:26px" },
      el("div", {}, el("h2", { style: "color:#fff;margin:0 0 6px" }, "How are you feeling today?"),
        el("p", { style: "margin:0;color:#d3eef1;max-width:560px" }, "Describe your health concern by voice or text. MediVoice will prepare a summary for the clinic you choose, and a clinician will respond.")),
      el("a", { class: "btn btn-light btn-lg", href: "#/consult/new" }, icon("plus"), "Start a consultation")));

  const kpis = el("div", { class: "kpis" },
    kpi("Total consultations", rows.length, "All time"),
    kpi("In progress", active.length, "Not yet sent to a clinic", "warn"),
    kpi("Awaiting clinic", awaiting, "Sent, no reply yet", "accent"),
    kpi("New replies", unread, "Unread messages from your clinics", unread ? "ok" : "accent"));

  const recent = rows.length
    ? table(recordColumns(), rows.slice(0, 6), openRecord)
    : emptyState("records", "No consultations yet", "Start your first consultation to see it here.", el("a", { class: "btn btn-primary", href: "#/consult/new" }, "Start a consultation"));

  const safety = el("div", { class: "card" }, el("div", { class: "card-body" },
    el("div", { style: "display:flex;gap:12px" }, el("div", { class: "icon-tile", style: "background:var(--danger-bg);color:var(--danger);flex:none" }, icon("alert")),
      el("div", {}, el("h4", {}, "In an emergency, don't wait"),
        el("p", { class: "muted small", style: "margin:0" }, "MediVoice is not an emergency service. If you have severe chest pain, trouble breathing, heavy bleeding or signs of a stroke, call 1122 or 115 now.")))));

  return el("div", {}, hero, kpis,
    el("div", { class: "cols" },
      card("Recent consultations", recent, el("a", { class: "btn btn-sm", href: "#/records" }, "View all")),
      el("div", {}, safety, el("div", { class: "card" }, el("div", { class: "card-head" }, el("h3", {}, "How it works")),
        el("div", { class: "card-body" }, el("ol", { class: "timeline" },
          el("li", {}, el("strong", {}, "Choose a clinic"), el("div", { class: "small muted" }, "Only that clinic will see your consultation.")),
          el("li", {}, el("strong", {}, "Talk or type"), el("div", { class: "small muted" }, "In English, Urdu or Roman Urdu.")),
          el("li", {}, el("strong", {}, "Check the details"), el("div", { class: "small muted" }, "Correct anything before sending.")),
          el("li", {}, el("strong", {}, "Get a reply"), el("div", { class: "small muted" }, "The clinic's response appears in My records."))))))));
}

// ------------------------------------------------------------------ new consultation
function stepper(active) {
  const steps = ["Choose clinic", "Consent", "Consultation"];
  const out = el("div", { class: "stepper" });
  steps.forEach((s, i) => {
    if (i) out.append(el("i"));
    out.append(el("span", { class: i < active ? "done" : i === active ? "on" : "" }, el("b", {}, i < active ? "✓" : String(i + 1)), s));
  });
  return out;
}

async function newConsultation(ctx) {
  setTitle("New consultation", "Choose the clinic that should receive your information");
  const [clinics, m] = await Promise.all([api("/clinics"), getMeta()]);
  const state = { clinic: null, lang: ctx.me.preferred_language || "en" };
  const root = el("div", {});

  const renderPick = (filter = "") => {
    const grid = el("div", { class: "clinic-grid" });
    const list = clinics.filter((c) => !filter || `${c.name} ${c.city}`.toLowerCase().includes(filter.toLowerCase()));
    for (const c of list) {
      const b = el("button", { class: "clinic-option", type: "button", "aria-pressed": String(state.clinic?.id === c.id), onclick: () => {
        state.clinic = c; grid.querySelectorAll(".clinic-option").forEach((x) => x.setAttribute("aria-pressed", "false"));
        b.setAttribute("aria-pressed", "true"); next.disabled = false;
      } },
      el("div", { style: "display:flex;justify-content:space-between;gap:8px" }, el("h4", {}, c.name), el("span", { class: "badge badge-ok" }, "Verified")),
      el("div", { class: "small muted" }, [c.city, c.address].filter(Boolean).join(" · ")),
      c.description ? el("p", {}, c.description) : null,
      el("div", { style: "margin-top:8px" }, (c.languages || []).map((l) => el("span", { class: "badge", style: "margin-right:4px" }, LANG_LABEL[l] || l))));
      grid.append(b);
    }
    if (!list.length) grid.append(emptyState("building", "No clinics found", filter ? "Try a different search." : "No verified clinics are accepting consultations yet."));
    return grid;
  };

  const search = el("input", { class: "input", type: "search", placeholder: "Search by clinic name or city…", "aria-label": "Search clinics" });
  const lang = el("select", { class: "input", style: "width:auto" }, Object.entries(LANG_LABEL).map(([v, t]) => el("option", { value: v, selected: v === state.lang }, t)));
  lang.onchange = () => { state.lang = lang.value; };
  let grid = renderPick();
  const next = el("button", { class: "btn btn-primary", disabled: true, onclick: () => renderConsent() }, "Continue");

  const renderConsent = () => {
    const c = state.clinic;
    const rtl = state.lang === "ur" ? "rtl" : "ltr";
    const audio = el("input", { type: "checkbox" });
    const agree = el("button", { class: "btn btn-primary btn-lg" }, "I agree — start consultation");
    agree.onclick = async () => {
      agree.disabled = true;
      try {
        const s = await api("/sessions", { method: "POST", json: { clinic_id: c.id, language: state.lang } });
        await api(`/sessions/${s.session_id}/consent`, { method: "POST", json: { granted: true, audio_retention: audio.checked, consent_version: m.consent.version } });
        location.hash = `#/consult/${s.session_id}`;
      } catch (e) { toast(e.message, "error"); agree.disabled = false; }
    };
    root.replaceChildren(stepper(1), el("div", { class: "card" },
      el("div", { class: "card-head" }, el("h3", {}, "Before we start"), el("span", { class: "badge badge-brand" }, `Sending to: ${c.name}`)),
      el("div", { class: "card-body", style: "max-width:820px" },
        el("p", { class: "notice", dir: rtl }, m.scope_notice[state.lang]),
        el("h4", { style: "margin-top:18px" }, "Consent"),
        el("p", { dir: rtl }, m.consent[state.lang]),
        el("label", { class: "check field" }, audio, el("span", {}, "Optional: keep my audio recordings for the clinic. Otherwise only the text transcript is stored.")),
        el("div", { style: "display:flex;gap:10px;flex-wrap:wrap" }, agree,
          el("button", { class: "btn btn-lg", onclick: () => { root.replaceChildren(stepper(0), pickCard); } }, "Back"),
          el("a", { class: "btn btn-ghost btn-lg", href: "#/" }, "I do not agree")),
        el("p", { class: "small muted", style: "margin-top:16px" }, "If you do not agree, nothing is recorded. You can contact the clinic directly instead."))));
  };

  const pickCard = el("div", { class: "card" },
    el("div", { class: "toolbar" }, search, el("label", { style: "margin:0" }, "Language"), lang, el("div", { class: "spacer" }), next),
    el("div", { class: "card-body" }, grid));
  search.oninput = () => { grid = renderPick(search.value); pickCard.querySelector(".card-body").replaceChildren(grid); };
  root.append(stepper(0), el("p", { class: "muted" }, "Your consultation will be shared only with the clinic you select. Only verified clinics are listed."), pickCard);
  return root;
}

// ------------------------------------------------------------------ live consultation (chat + voice)
async function consultation(ctx, id) {
  const [s, m] = await Promise.all([api(`/sessions/${id}`), getMeta()]);
  if (s.stage === "done" || s.consent_status !== "granted") { location.replace(`#/records/${id}`); return null; }
  setTitle("Consultation", s.clinic ? `Sending to ${s.clinic.name}` : "");
  const lang = s.language;
  const dir = lang === "ur" ? "rtl" : "ltr";
  const st = { live: null, recorder: null, lastEvent: null };

  const chat = el("div", { class: "chat", "aria-live": "polite", dir });
  const fieldsBox = el("div", {});
  const recStatus = el("span", { class: "rec-status", role: "status" }, "Microphone off");
  const speak = el("input", { type: "checkbox" });
  const confirmBar = el("div", { class: "hidden", style: "display:flex;gap:8px" },
    el("button", { class: "btn btn-danger", onclick: () => sendText("yes") }, "Yes"),
    el("button", { class: "btn", onclick: () => sendText("no") }, "No"));
  const emergency = el("div", { class: "emergency hidden", role: "alert", "aria-live": "assertive" });

  function addMessage(speaker, text, citations, extra) {
    const msg = el("div", { class: `msg ${speaker}` },
      el("span", { class: "tag" }, speaker === "assistant" ? "MediVoice (automated)" : "You"), text);
    if (citations && citations.length) msg.append(el("div", { class: "cite" }, "Sources: " + citations.map((c) => `${c.title} — ${c.publisher} (reviewed ${c.review_date})`).join("; ")));
    if (extra) msg.append(el("div", { class: "cite" }, extra));
    chat.append(msg); chat.scrollTop = chat.scrollHeight;
    if (speaker === "assistant" && speak.checked && "speechSynthesis" in window) {
      const u = new SpeechSynthesisUtterance(text);
      u.lang = lang === "en" ? "en-US" : "ur-PK";
      const track = st.live && st.live.stream.getAudioTracks()[0];
      if (track) { track.enabled = false; u.onend = u.onerror = () => { if (st.live) track.enabled = true; }; }
      speechSynthesis.cancel(); speechSynthesis.speak(u);
    }
  }

  function showEscalation(esc) {
    if (!esc) return;
    st.lastEvent = esc.event_id;
    const contacts = el("div", { style: "margin:10px 0" });
    for (const c of esc.contacts) {
      if (c.number) contacts.append(el("div", {}, el("a", { class: "tel", href: `tel:${c.number}` }, c.number), " ", c.label));
      else contacts.append(el("div", {}, c.label));
    }
    const outcome = (o) => async () => {
      try { if (st.lastEvent) await api(`/sessions/${id}/safety-events/${st.lastEvent}/outcome`, { method: "POST", json: { outcome: o } }); } catch { /* ignore */ }
      if (o === "not_an_emergency_continue") emergency.classList.add("hidden");
      else toast("Thank you. Please get help now.", "ok");
    };
    emergency.replaceChildren(el("h3", {}, "⚠ This may be an emergency"), el("p", { dir }, esc.message), contacts,
      el("p", { class: "small muted" }, esc.disclaimer + (esc.contacts_verified ? "" : " (Emergency numbers pending local verification.)")),
      el("div", { style: "display:flex;gap:8px;flex-wrap:wrap" },
        el("button", { class: "btn btn-danger", onclick: outcome("contacting_emergency_services") }, "I am calling for help now"),
        el("button", { class: "btn", onclick: outcome("going_to_emergency_department") }, "I am going to the emergency department"),
        el("button", { class: "btn", onclick: outcome("not_an_emergency_continue") }, "This is not an emergency — continue")));
    emergency.classList.remove("hidden");
    emergency.scrollIntoView({ behavior: "smooth" });
  }

  async function fieldAction(fid, action, value) {
    try { await api(`/sessions/${id}/fields/${fid}`, { method: "POST", json: { action, value } }); await refreshFields(); }
    catch (e) { toast(e.message, "error"); }
  }
  async function editField(f) {
    const input = el("input", { class: "input", value: f.value || "" });
    const v = await modal({ title: `Correct “${f.label}”`, body: formField("Value", input), onConfirm: () => input.value.trim() });
    if (v) fieldAction(f.id, "correct", v);
  }
  async function refreshFields() {
    const cur = await api(`/sessions/${id}`);
    fieldsBox.replaceChildren();
    if (!cur.fields.length) fieldsBox.append(el("p", { class: "muted small" }, "Nothing noted yet. Details will appear here as you talk."));
    for (const f of cur.fields) {
      const value = f.status === "captured" ? (f.display_value || f.value) : (f.status === "declined" ? "(skipped)" : "(not known)");
      fieldsBox.append(el("div", { class: "fieldrow" },
        el("div", { class: "lbl" }, f.label),
        el("div", { class: "val" }, el("div", { dir }, value, " ",
          f.confirmed_by_user ? el("span", { class: "badge badge-ok" }, "confirmed") : f.uncertain ? el("span", { class: "badge badge-warn" }, "please check") : null),
        el("div", { class: "icon-btns" },
          el("button", { class: "icon-btn", title: "Correct", "aria-label": `Confirm ${f.label}`, onclick: () => fieldAction(f.id, "confirm") }, "✓"),
          el("button", { class: "icon-btn", title: "Edit", "aria-label": `Edit ${f.label}`, onclick: () => editField(f) }, "✎"),
          el("button", { class: "icon-btn", title: "Remove", "aria-label": `Remove ${f.label}`, onclick: () => fieldAction(f.id, "remove") }, "✕")))));
    }
  }

  function handleTurn(r) {
    if (r.transcript) addMessage("patient", r.transcript.original, null,
      r.transcript.asr_confidence != null ? `Heard via voice (confidence ${Math.round(r.transcript.asr_confidence * 100)}%) — you can correct details on the right.` : null);
    addMessage("assistant", r.reply.text, r.education && r.education.citations);
    showEscalation(r.escalation);
    confirmBar.classList.toggle("hidden", !r.confirm_request);
    refreshFields();
  }

  async function sendText(text) {
    if (!text.trim()) return;
    try { handleTurn(await api(`/sessions/${id}/turns/text`, { method: "POST", json: { text } })); }
    catch (e) { addMessage("assistant", `Error: ${e.message}`); }
  }

  const setStatus = (t, on) => { recStatus.textContent = t; recStatus.className = `rec-status${on ? " on" : ""}`; };
  const liveBtn = el("button", { class: "btn btn-primary", "aria-pressed": "false" }, icon("wave"), "Start live conversation");
  const micBtn = el("button", { class: "btn", "aria-pressed": "false" }, icon("mic"), "Record a message");
  const voiceNote = el("p", { class: "small muted", style: "margin:0" });

  async function toggleMic() {
    if (st.recorder && st.recorder.state === "recording") { st.recorder.stop(); return; }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const chunks = [];
      st.recorder = new MediaRecorder(stream);
      st.recorder.ondataavailable = (e) => e.data.size && chunks.push(e.data);
      st.recorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        micBtn.lastChild.textContent = "Record a message"; micBtn.setAttribute("aria-pressed", "false");
        setStatus("Processing…", false);
        const fd = new FormData();
        fd.append("audio", new Blob(chunks, { type: st.recorder.mimeType }), "clip.webm");
        fd.append("language_hint", lang);
        try {
          const r = await api(`/sessions/${id}/turns/audio`, { method: "POST", form: fd });
          if (r.transcript === null) addMessage("assistant", r.reply.text); else handleTurn(r);
        } catch (e) { addMessage("assistant", e.message); }
        setStatus("Microphone off", false);
      };
      st.recorder.start();
      micBtn.lastChild.textContent = "Stop recording"; micBtn.setAttribute("aria-pressed", "true");
      setStatus("Recording — press Stop when done", true);
    } catch (e) { toast(`Microphone unavailable: ${e.message}. You can type instead.`, "error"); }
  }

  const waitForIce = (pc) => (pc.iceGatheringState === "complete" ? Promise.resolve() : new Promise((resolve) => {
    const done = () => { if (pc.iceGatheringState === "complete") { pc.removeEventListener("icegatheringstatechange", done); resolve(); } };
    pc.addEventListener("icegatheringstatechange", done);
    setTimeout(resolve, 3000);
  }));

  function onLiveEvent(ev) {
    if (ev.type === "vad" && ev.state === "speech") setStatus("Hearing you…", true);
    else if (ev.type === "vad" && ev.state === "listening") setStatus("Listening — speak any time", true);
    else if (ev.type === "processing") setStatus("Thinking…", false);
    else if (ev.type === "turn") { const r = ev.data; if (r.transcript === null) addMessage("assistant", r.reply.text); else handleTurn(r); }
    else if (ev.type === "error") addMessage("assistant", ev.message);
    else if (ev.type === "closed") stopLive(false);
  }

  async function startLive() {
    try {
      setStatus("Connecting…", false);
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 } });
      const pc = new RTCPeerConnection({ iceServers: m.ice_servers || [] });
      stream.getTracks().forEach((t) => pc.addTrack(t, stream));
      const channel = pc.createDataChannel("events");
      channel.onmessage = (e) => onLiveEvent(JSON.parse(e.data));
      st.live = { pc, stream, channel };
      pc.onconnectionstatechange = () => {
        if (pc.connectionState === "connected") setStatus("Listening — speak any time", true);
        if (pc.connectionState === "failed") { stopLive(true); addMessage("assistant", "The live connection failed. Please use “Record a message” or type instead."); }
      };
      await pc.setLocalDescription(await pc.createOffer());
      await waitForIce(pc);
      const answer = await api(`/sessions/${id}/rtc/offer`, { method: "POST", json: { sdp: pc.localDescription.sdp, type: "offer" } });
      await pc.setRemoteDescription(answer);
      liveBtn.lastChild.textContent = "End live conversation"; liveBtn.setAttribute("aria-pressed", "true");
      micBtn.disabled = true;
    } catch (e) {
      stopLive(false);
      addMessage("assistant", `Live conversation unavailable (${e.message}). You can record a message or type instead.`);
    }
  }

  async function stopLive(notify = true) {
    const live = st.live; st.live = null;
    if (live) {
      live.stream.getTracks().forEach((t) => t.stop());
      live.pc.close();
      if (notify) api(`/sessions/${id}/rtc/close`, { method: "POST" }).catch(() => {});
    }
    liveBtn.lastChild.textContent = "Start live conversation"; liveBtn.setAttribute("aria-pressed", "false");
    micBtn.disabled = !m.voice_available;
    setStatus("Microphone off", false);
  }

  onLeave(async () => {
    if (st.recorder && st.recorder.state === "recording") { st.recorder.onstop = null; st.recorder.stop(); st.recorder.stream.getTracks().forEach((t) => t.stop()); }
    await stopLive(true);
    if ("speechSynthesis" in window) speechSynthesis.cancel();
  });

  liveBtn.onclick = () => (st.live ? stopLive(true) : startLive());
  micBtn.onclick = toggleMic;
  if (!m.voice_available) { micBtn.disabled = true; voiceNote.textContent = "Voice recognition is not enabled on this server — please type your messages."; }
  if (!m.live_voice_available) {
    liveBtn.disabled = true;
    if (m.voice_available) voiceNote.textContent = "Live conversation is not enabled here — use “Record a message” or type.";
  }

  const input = el("input", { class: "input", autocomplete: "off", placeholder: "Type your message…", "aria-label": "Type your message", dir: "auto" });
  const form = el("form", {}, input, el("button", { class: "btn btn-primary", type: "submit" }, "Send"));
  form.onsubmit = (e) => { e.preventDefault(); const t = input.value; input.value = ""; sendText(t); };

  const finish = el("button", { class: "btn btn-primary btn-block" }, icon("check"), "Confirm & send to clinic");
  finish.onclick = async () => {
    if (!(await confirmDialog("Send to clinic?", `Your details will be sent to ${s.clinic ? s.clinic.name : "the clinic"} for a clinician to review. You can still view them afterwards.`, "Send"))) return;
    await stopLive(true);
    try { await api(`/sessions/${id}/complete`, { method: "POST" }); toast("Sent to the clinic.", "ok"); location.hash = `#/records/${id}`; }
    catch (e) { toast(e.message, "error"); }
  };

  const more = el("div", { style: "display:grid;gap:8px" },
    el("button", { class: "btn", onclick: () => requestCallback(id) }, "Request a call back"),
    el("button", { class: "btn", onclick: () => reportProblem(id) }, "Report a problem"),
    el("button", { class: "btn btn-ghost", style: "color:var(--danger)", onclick: async () => {
      if (!(await confirmDialog("Stop and delete?", "This permanently deletes everything recorded in this consultation.", "Delete", true))) return;
      await stopLive(false);
      await api(`/sessions/${id}/withdraw`, { method: "POST" });
      toast("Consultation deleted.", "ok"); location.hash = "#/records";
    } }, "Stop and delete my information"));

  // replay the conversation so far (resume)
  for (const msg of s.messages) addMessage(msg.speaker === "assistant" ? "assistant" : "patient", msg.text, msg.citations);
  const pendingConfirm = s.safety_events.some((e) => e.action === "confirm" && !e.outcome);
  confirmBar.classList.toggle("hidden", !pendingConfirm);
  refreshFields();

  return el("div", {}, stepper(2), emergency,
    el("div", { class: "consult" },
      el("div", { class: "card" },
        el("div", { class: "card-head" }, el("h3", {}, "Conversation"),
          el("div", { style: "display:flex;gap:8px;align-items:center" }, el("span", { class: "badge" }, LANG_LABEL[lang]),
            s.clinic ? el("span", { class: "badge badge-brand" }, s.clinic.name) : null)),
        chat,
        el("div", { class: "composer" }, confirmBar,
          el("div", { class: "voice-row" }, liveBtn, micBtn, recStatus,
            el("label", { class: "check", style: "margin:0 0 0 auto;font-size:.85rem" }, speak, el("span", {}, "Read replies aloud"))),
          form, voiceNote)),
      el("div", {},
        el("div", { class: "card" }, el("div", { class: "card-head" }, el("h3", {}, "Details noted")),
          el("div", { class: "card-body" }, el("p", { class: "small muted" }, "Please check these. ✓ correct · ✎ fix · ✕ remove."), fieldsBox,
            el("div", { style: "margin-top:16px" }, finish))),
        el("div", { class: "card" }, el("div", { class: "card-head" }, el("h3", {}, "More options")), el("div", { class: "card-body" }, more)))));
}

async function requestCallback(id, after) {
  const when = el("input", { class: "input", placeholder: "e.g. weekdays after 5 pm" });
  const contact = el("input", { class: "input", type: "tel", placeholder: "+92 3xx xxxxxxx" });
  const kind = el("select", { class: "input" }, el("option", { value: "callback" }, "Phone call back"), el("option", { value: "appointment" }, "Appointment"));
  const ok = await modal({ title: "Request a call back or appointment", confirmText: "Send request",
    body: el("div", {}, formField("Type", kind), formField("Preferred time (optional)", when), formField("Phone number (optional)", contact, "Leave empty to use the number on your account.")),
    onConfirm: () => api(`/sessions/${id}/callback`, { method: "POST", json: { kind: kind.value, preferred_time: when.value.trim() || null, contact: contact.value.trim() || null } }) });
  if (ok) { toast("Your request has been sent to the clinic.", "ok"); if (after) after(); }
}

async function reportProblem(id) {
  const cat = el("select", { class: "input" }, ["transcription", "extraction", "answer", "safety", "other"].map((c) => el("option", { value: c }, c[0].toUpperCase() + c.slice(1))));
  const msg = el("textarea", { class: "input", required: true, placeholder: "e.g. it misheard me, a detail is wrong" });
  const ok = await modal({ title: "Report a problem", confirmText: "Send report", body: el("div", {}, formField("Category", cat), formField("What went wrong?", msg, "Read by the MediVoice clinical safety team to improve the service. Please do not include personal details.")),
    onConfirm: () => { if (!msg.value.trim()) throw new Error("Please describe the problem."); return api(`/sessions/${id}/feedback`, { method: "POST", json: { category: cat.value, message: msg.value.trim() } }); } });
  if (ok) toast("Thank you — reported.", "ok");
}

// ------------------------------------------------------------------ records
async function records() {
  setTitle("My records", "Every consultation you have started");
  const rows = await api("/me/records");
  const filter = el("select", { class: "input" },
    el("option", { value: "" }, "All consultations"), el("option", { value: "active" }, "In progress"),
    el("option", { value: "sent" }, "Sent to clinic"), el("option", { value: "replied" }, "With clinic replies"));
  const q = el("input", { class: "input", type: "search", placeholder: "Search by clinic or concern…" });
  const holder = el("div", {});
  const render = () => {
    const f = filter.value, s = q.value.toLowerCase();
    const list = rows.filter((r) => (!f || (f === "active" && r.consent_status === "granted" && r.stage !== "done") ||
      (f === "sent" && r.stage === "done") || (f === "replied" && r.responses > 0)) &&
      (!s || `${r.clinic?.name || ""} ${r.chief_complaint || ""}`.toLowerCase().includes(s)));
    holder.replaceChildren(list.length ? table(recordColumns(), list, openRecord) : emptyState("records", "No matching records", null));
  };
  filter.onchange = render; q.oninput = render; render();
  return el("div", { class: "card" }, el("div", { class: "toolbar" }, q, filter, el("div", { class: "spacer" }),
    el("a", { class: "btn btn-primary", href: "#/consult/new" }, icon("plus"), "New consultation")), holder);
}

async function recordDetail(ctx, id) {
  const s = await api(`/sessions/${id}`);
  setTitle("Consultation record", `${s.clinic ? s.clinic.name : ""} · started ${fmtDate(s.created_at)}`);
  if (ctx.updateUnread) ctx.updateUnread();
  const dir = s.language === "ur" ? "rtl" : "ltr";

  const statusText = s.consent_status !== "granted" ? "Consent was not given — nothing was recorded."
    : s.stage !== "done" ? "This consultation has not been sent to the clinic yet."
    : s.review.status === "accepted" ? `Reviewed by a clinician${s.review.reviewed_at ? ` on ${fmtDate(s.review.reviewed_at)}` : ""}.`
    : "Sent to the clinic and waiting for a clinician to review.";

  const timeline = el("ol", { class: "timeline" },
    el("li", {}, el("strong", {}, "Consultation started"), el("div", { class: "small muted" }, fmtDate(s.created_at))),
    s.stage === "done" ? el("li", {}, el("strong", {}, "Sent to clinic")) : null,
    s.review.status === "accepted" ? el("li", {}, el("strong", {}, "Reviewed by clinician"), el("div", { class: "small muted" }, fmtDate(s.review.reviewed_at))) : null,
    ...s.responses.map((r) => el("li", {}, el("strong", {}, r.kind === "appointment" ? "Appointment proposed" : r.kind === "visit_advised" ? "Visit advised" : "Clinic replied"),
      el("div", { class: "small muted" }, fmtDate(r.created_at)))));

  const responses = s.responses.length ? el("div", {}, ...s.responses.slice().reverse().map((r) => el("div", { class: `message-card${r.read_by_patient_at ? "" : " unread"}` },
    el("div", { class: "meta" }, el("span", {}, el("strong", {}, r.author_name || "Clinic"), ` · ${s.clinic ? s.clinic.name : ""}`), el("span", {}, fmtDate(r.created_at))),
    r.kind !== "message" ? el("div", { style: "margin-bottom:6px" }, el("span", { class: "badge badge-info" }, r.kind === "appointment" ? "Appointment" : "Visit advised"),
      r.appointment_at ? el("strong", { style: "margin-left:8px" }, r.appointment_at) : null) : null,
    el("div", { style: "white-space:pre-wrap" }, r.message))))
    : emptyState("message", "No replies yet", s.stage === "done" ? "The clinic's reply will appear here." : "Send the consultation to the clinic to receive a reply.");

  const fields = s.fields.length ? el("dl", { class: "dl" }, ...s.fields.flatMap((f) => [el("dt", {}, f.label),
    el("dd", { dir }, f.status === "captured" ? (f.display_value || f.value) : el("span", { class: "muted" }, f.status === "declined" ? "skipped" : "not known"))]))
    : el("p", { class: "muted" }, "No details recorded.");

  const transcript = el("div", { class: "chat", style: "height:auto;max-height:420px", dir },
    ...s.messages.map((m) => el("div", { class: `msg ${m.speaker === "assistant" ? "assistant" : "patient"}` },
      el("span", { class: "tag" }, m.speaker === "assistant" ? "MediVoice (automated)" : "You"), m.text)));

  const callbacks = s.callbacks.length ? el("ul", { class: "list-plain" }, ...s.callbacks.map((c) => el("li", {},
    el("div", { style: "display:flex;justify-content:space-between" }, el("strong", {}, c.kind === "appointment" ? "Appointment request" : "Call-back request"), statusBadge(c.status)),
    el("div", { class: "small muted" }, `${c.preferred_time || "Any time"} · ${fmtDate(c.created_at)}`)))) : el("p", { class: "muted small" }, "No requests.");

  const actions = el("div", { style: "display:flex;gap:8px;flex-wrap:wrap" },
    s.consent_status === "granted" && s.stage !== "done" ? el("a", { class: "btn btn-primary", href: `#/consult/${id}` }, "Continue consultation") : null,
    s.consent_status === "granted" ? el("button", { class: "btn", onclick: () => requestCallback(id, () => recordDetail(ctx, id).then((n) => document.getElementById("view").replaceChildren(n))) }, "Request call back") : null,
    el("button", { class: "btn btn-ghost", style: "color:var(--danger)", onclick: async () => {
      if (!(await confirmDialog("Delete this record?", "This permanently deletes the consultation, its transcript and summary — including the copy at the clinic.", "Delete permanently", true))) return;
      await api(`/sessions/${id}/withdraw`, { method: "POST" }); toast("Record deleted.", "ok"); location.hash = "#/records";
    } }, "Delete record"));

  return el("div", {},
    el("div", { class: "page-title" }, el("div", {}, el("h2", {}, s.clinic ? s.clinic.name : "Consultation"),
      el("p", {}, statusText)), actions),
    s.safety_events.some((e) => e.action !== "confirm") ? el("div", { class: "alert alert-error" },
      "Urgent advice was given during this consultation. If you have not already, please contact emergency services or your clinic.") : null,
    el("div", { class: "cols" },
      el("div", {}, card("Replies from your clinic", responses), card("What you told us", fields), card("Conversation transcript", transcript)),
      el("div", {}, card("Progress", timeline), card("Call-back requests", callbacks),
        card("Record details", el("dl", { class: "dl", style: "grid-template-columns:120px 1fr" },
          el("dt", {}, "Clinic"), el("dd", {}, s.clinic ? `${s.clinic.name}, ${s.clinic.city}` : "—"),
          el("dt", {}, "Language"), el("dd", {}, LANG_LABEL[s.language]),
          el("dt", {}, "Record ID"), el("dd", { class: "small" }, s.id),
          el("dt", {}, "Deleted after"), el("dd", {}, s.retention_expiry ? fmtDate(s.retention_expiry, false) : "—"))))));
}
