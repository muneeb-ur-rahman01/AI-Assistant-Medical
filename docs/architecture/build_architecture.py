"""Builds docs/architecture/medivoice-architecture.svg (+ .html wrapper used to render the PNG).

Render the PNG with a headless Chromium browser, e.g.:
  chrome --headless --hide-scrollbars --force-device-scale-factor=2 --window-size=1900,1480 \
         --screenshot=medivoice-architecture.png medivoice-architecture.html
"""
from pathlib import Path
from xml.sax.saxutils import escape

W, H = 1900, 1480
OUT = Path(__file__).resolve().parent

C = {  # (stroke, fill, title text)
    "client": ("#475569", "#f8fafc", "#0f172a"),
    "app": ("#0f6b7a", "#eef9fa", "#0b3b4a"),
    "sec": ("#b42318", "#fdf1ef", "#7a1610"),
    "ai": ("#6d28d9", "#f5f0fe", "#4c1d95"),
    "safety": ("#b45309", "#fff7e6", "#78350f"),
    "data": ("#1d4ed8", "#eef3fe", "#1e3a8a"),
    "gov": ("#15803d", "#eefaf2", "#14532d"),
}
parts: list[str] = []


def t(x, y, s, size=12, weight=400, fill="#334155", anchor="start", italic=False):
    style = ' font-style="italic"' if italic else ""
    parts.append(f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" fill="{fill}" '
                 f'text-anchor="{anchor}"{style}>{escape(s)}</text>')


def group(x, y, w, h, label, kind, tag=None):
    stroke, _, title = C[kind]
    parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="16" fill="#ffffff" stroke="{stroke}" '
                 f'stroke-width="1.6" stroke-dasharray="7 5"/>')
    parts.append(f'<rect x="{x + 18}" y="{y - 13}" width="{len(label) * 8.6 + 26}" height="26" rx="13" fill="{stroke}"/>')
    t(x + 31, y + 5, label, 13, 700, "#ffffff")
    if tag:
        t(x + w - 16, y + 22, tag, 11, 400, "#64748b", "end", italic=True)
    del title


def box(x, y, w, h, title, lines, kind, size=11.5, lh=16):
    stroke, fill, tcol = C[kind]
    parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{fill}" stroke="{stroke}" stroke-width="1.4"/>')
    parts.append(f'<rect x="{x}" y="{y}" width="5" height="{h}" rx="2.5" fill="{stroke}"/>')
    t(x + 16, y + 23, title, 13.5, 700, tcol)
    for i, line in enumerate(lines):
        t(x + 16, y + 43 + i * lh, line, size, 400, "#334155")


def node(x, y, w, label, kind="ai", sub=None):
    stroke, fill, tcol = C[kind]
    h = 46 if sub else 34
    parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="17" fill="{fill}" stroke="{stroke}" stroke-width="1.6"/>')
    t(x + w / 2, y + 22, label, 13, 700, tcol, "middle")
    if sub:
        t(x + w / 2, y + 37, sub, 10.5, 400, "#64748b", "middle")
    return h


def arrow(x1, y1, x2, y2, color="#64748b", dashed=False, label=None, lx=None, ly=None, width=1.6):
    dash = ' stroke-dasharray="5 4"' if dashed else ""
    mid = {"#64748b": "ah", "#0f6b7a": "ah-app", "#6d28d9": "ah-ai", "#b45309": "ah-safety", "#1d4ed8": "ah-data",
           "#15803d": "ah-gov", "#b42318": "ah-sec"}[color]
    parts.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color}" stroke-width="{width}"{dash} '
                 f'marker-end="url(#{mid})"/>')
    if label:
        t(lx if lx is not None else (x1 + x2) / 2 + 8, ly if ly is not None else (y1 + y2) / 2 + 4, label, 11, 600, color)


def poly(points, color="#64748b", dashed=False):
    dash = ' stroke-dasharray="5 4"' if dashed else ""
    mid = {"#64748b": "ah", "#6d28d9": "ah-ai", "#b45309": "ah-safety"}[color]  # polyline markers
    pts = " ".join(f"{a},{b}" for a, b in points)
    parts.append(f'<polyline points="{pts}" fill="none" stroke="{color}" stroke-width="1.6"{dash} marker-end="url(#{mid})"/>')


def pill(x, y, label, kind):
    stroke, fill, tcol = C[kind]
    w = len(label) * 6.6 + 20
    parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="22" rx="11" fill="{fill}" stroke="{stroke}"/>')
    t(x + w / 2, y + 15, label, 11, 600, tcol, "middle")
    return w


# ------------------------------------------------------------------ header
parts.append(f'<rect width="{W}" height="{H}" fill="#f5f7fa"/>')
parts.append(f'<rect width="{W}" height="92" fill="#0b3b4a"/>')
parts.append('<rect x="40" y="22" width="48" height="48" rx="12" fill="#12808f"/>')
parts.append('<path d="M64 32v28M58 38v16M52 43v6M70 38v16M76 43v6" stroke="#fff" stroke-width="3" stroke-linecap="round"/>')
t(104, 47, "MediVoice AI — System Architecture", 26, 800, "#ffffff")
t(104, 72, "Multilingual (Urdu · English · Roman Urdu) healthcare voice-intake platform with clinic tenancy, RBAC and "
           "deterministic safety", 14, 400, "#9ddbe2")
t(W - 40, 47, "v1.0 · Dec 2026", 13, 600, "#9ddbe2", "end")
t(W - 40, 70, "Not a clinician · Not an emergency service", 12, 400, "#cfe9ec", "end")

L, R = 40, 1480  # main column
IX, IW = 60, 1400  # inner content

# ------------------------------------------------------------------ 1. clients
group(L, 120, R - L, 150, "1 · CLIENTS", "client", "Vanilla JS ES modules · no third-party scripts (CSP script-src 'self')")
cw, gap = 335, 20
clients = [
    ("Patient / caregiver (browser)", ["Public site: Home · Features · About", "Register · Sign in · Patient dashboard",
                                         "Consult: live voice · record · type"]),
    ("Clinic staff (browser)", ["Clinician: review queue, evidence,", "summary versions, accept/reject, reply",
                                "Clinic admin: staff · profile · audit"]),
    ("Platform roles (browser)", ["Platform admin: clinic approval, users", "Safety reviewer: rules, suite, knowledge",
                                  "Auditor: audit log, metrics (read-only)"]),
    ("API clients / clinic systems", ["Bearer-token sign-in (mode=bearer)", "FHIR-R4 Bundle export of", "clinician-accepted summaries"]),
]
for i, (title, lines) in enumerate(clients):
    box(IX + i * (cw + gap), 150, cw, 102, title, lines, "client")

# client → app arrows
arrow(230, 252, 230, 318, "#0f6b7a", label="HTTPS · cookie + X-CSRF-Token", lx=240, ly=302)
poly([(380, 252), (380, 262), (1470, 262), (1470, 528), (1464, 528)], "#6d28d9", dashed=True)
t(762, 282, "WebRTC audio (DTLS-SRTP) + “events” data channel", 11, 600, "#6d28d9", "middle")
arrow(585, 252, 585, 318, "#0f6b7a")
arrow(940, 252, 940, 318, "#0f6b7a")
arrow(1290, 252, 1290, 318, "#0f6b7a", label="Authorization: Bearer", lx=1180, ly=290)

# ------------------------------------------------------------------ 2. application layer
group(L, 330, R - L, 262, "2 · FASTAPI APPLICATION (medivoice/main.py)", "app", "Python 3 · FastAPI · Pydantic v2 · uvicorn")
box(IX, 360, 290, 104, "Security middleware", ["Content-Security-Policy, X-Frame-Options", "nosniff · no-referrer · no-store",
                                                  "HSTS (production) · mic-only policy"], "sec")
box(IX + 306, 360, 372, 104, "Authentication  (auth/)", ["scrypt hashing · password policy (≥10, no name/email)",
                                                          "server-side sessions: 60 min idle · 12 h max",
                                                          "lockout 5×/15 min · IP throttle · forced pw change"], "sec")
box(IX + 694, 360, 430, 104, "Authorization — RBAC  (security.py)", ["authenticated · require_roles(...)",
                                                                       "clinic_staff → clinic role AND clinic approved",
                                                                       "patient_session (owner) · clinic_session (chosen clinic) → 404"], "sec")
box(IX + 1140, 360, 260, 104, "Static web (web/)", ["/ · /about · /features", "/login · /register · /app",
                                                     "/assets (CSS, JS modules)"], "app")
routers = [
    ("api/auth", ["register patient", "register clinic", "login · logout · me", "clinic directory"]),
    ("api/patient", ["sessions · consent", "text / audio turns", "fields · complete", "callback · withdraw"]),
    ("api/clinician", ["clinic-scoped queue", "fields · versions", "accept / reject", "respond · export"]),
    ("api/clinic_admin", ["clinic profile", "retention days", "staff accounts", "clinic audit log"]),
    ("api/platform_admin", ["approve / reject", "suspend · reinstate", "users enable/disable", "platform overview"]),
    ("api/staff", ["safety rules & suite", "knowledge sources", "audit · metrics", "retention purge"]),
    ("rtc.py  (aiortc)", ["WebRTC peer per session", "VAD utterance", "segmentation", "events → client"]),
]
rw = (IW - 6 * 14) / 7
for i, (title, lines) in enumerate(routers):
    box(IX + i * (rw + 14), 478, rw, 100, title, lines, "ai" if title.startswith("rtc") else "app", size=11, lh=14)

# app → core
arrow(210, 578, 210, 646, "#0f6b7a", label="service calls (consent enforced)", lx=220, ly=616)
arrow(IX + 6 * (rw + 14) + rw / 2, 578, IX + 6 * (rw + 14) + rw / 2, 646, "#6d28d9", label="utterances", lx=1288, ly=616)

# ------------------------------------------------------------------ 3. conversation & AI core
group(L, 660, R - L, 430, "3 · CONVERSATION & AI CORE", "ai", "Every turn records versions: ruleset · extractor · lexicon · LLM · prompt · RAG index")
box(IX, 690, 300, 190, "conversation/service.py", ["Consent gate — nothing processed before", "consent; scope notice per language",
                                                     "Session state (Redis / in-memory)", "Persistence of segments, fields,",
                                                     "safety events, summaries", "Audit events (no PHI in details)",
                                                     "Retention expiry · withdraw = delete"], "app", lh=17)
# LangGraph container
gx, gy, gw, gh = IX + 318, 690, 640, 190
parts.append(f'<rect x="{gx}" y="{gy}" width="{gw}" height="{gh}" rx="12" fill="#faf7ff" stroke="#6d28d9" stroke-width="1.4"/>')
t(gx + 16, gy + 23, "conversation/graph.py — LangGraph turn graph", 13.5, 700, "#4c1d95")
t(gx + gw - 14, gy + 23, "(identical built-in fallback runner)", 11, 400, "#64748b", "end", italic=True)
node(gx + 20, gy + 50, 120, "safety", "safety", "rules first")
node(gx + 180, gy + 50, 120, "extract", "ai", "fields + evidence")
node(gx + 490, gy + 50, 130, "respond", "ai", "reply + reflect")
node(gx + 230, gy + 128, 120, "educate", "ai", "RAG + citations")
node(gx + 390, gy + 128, 120, "plan", "ai", "next open question")
arrow(gx + 140, gy + 73, gx + 178, gy + 73, "#6d28d9")
arrow(gx + 300, gy + 73, gx + 488, gy + 73, "#b45309", label="escalation / confirm", lx=gx + 318, ly=gy + 66)
poly([(gx + 240, gy + 96), (gx + 240, gy + 151), (gx + 228, gy + 151)], "#6d28d9")
arrow(gx + 350, gy + 151, gx + 388, gy + 151, "#6d28d9")
poly([(gx + 510, gy + 151), (gx + 555, gy + 151), (gx + 555, gy + 98)], "#6d28d9")
box(IX + 976, 690, 424, 190, "Speech pipeline  (speech/)", ["EnergyVAD + UtteranceSegmenter", "  percentile noise floor · onset window · pre-roll",
                                                              "faster-whisper ASR (CPU/GPU)", "  PyAV decode → 16 kHz mono PCM",
                                                              "Language ID: en · ur · ur-Latn (code-switching)",
                                                              "Normalization · low confidence → ask to repeat",
                                                              "Browser TTS for replies (optional)"], "ai", lh=17)
arrow(IX + 976, 850, IX + 318 + gw + 2, 850, "#6d28d9")
arrow(IX + 300, 785, IX + 316, 785, "#6d28d9")

cw5 = (IW - 4 * 16) / 5
core = [
    ("Safety engine  (safety/)", ["Deterministic YAML red-flag rules", "clause-scoped negation", "confirm negated critical mentions",
                                   "emergency → local numbers now", "versioned · approved_by"], "safety"),
    ("Extraction  (extraction/)", ["Rule-based extractor + lexicon", "every field has evidence spans", "unknown/declined, never guessed",
                                    "optional schema-constrained", "LLM extractor"], "ai"),
    ("RAG education  (rag/)", ["Approved, versioned sources only", "BM25 (dev) · BGE-M3 + Qdrant", "citations on every answer",
                               "abstains when unsupported", "no medication/dose advice"], "ai"),
    ("LLM client  (llm/)", ["OpenAI-compatible endpoint", "(vLLM) · Qwen / Llama", "JSON-schema constrained", "optional — deterministic",
                            "fallback when absent"], "ai"),
    ("Summary generator  (summary/)", ["Patient-reported facts, pertinent", "negatives, unknowns, open questions",
                                        "origin label per item", "versioned · clinician sign-off", "FHIR-R4 export (accepted only)"], "ai"),
]
for i, (title, lines, kind) in enumerate(core):
    box(IX + i * (cw5 + 16), 900, cw5, 174, title, lines, kind, lh=17)
# graph nodes → components
arrow(gx + 80, gy + 98, IX + cw5 / 2, 898, "#b45309", dashed=True)
arrow(gx + 230, gy + 98, IX + (cw5 + 16) + cw5 / 2, 898, "#6d28d9", dashed=True)
arrow(gx + 290, gy + 176, IX + 2 * (cw5 + 16) + cw5 / 2, 898, "#6d28d9", dashed=True)
arrow(IX + (cw5 + 16) + cw5, 1062, IX + 3 * (cw5 + 16) - 2, 1062, "#6d28d9", dashed=True)

# core → data
arrow(210, 1074, 210, 1128, "#1d4ed8", label="SQLAlchemy 2 · Fernet-encrypted PHI columns", lx=220, ly=1106)
arrow(1150, 880, 1150, 896, "#6d28d9")

# ------------------------------------------------------------------ 4. data
group(L, 1140, R - L, 168, "4 · DATA & STORAGE", "data", "Encryption at rest · tenant key: clinic_id on records and audit events")
box(IX, 1168, 450, 124, "PostgreSQL  (SQLite in development)", ["users · clinics · auth_sessions (token hashes)",
                                                                  "sessions(patient_user_id, clinic_id) · segments · fields",
                                                                  "summaries(versions) · clinic_responses · callbacks",
                                                                  "safety_events · feedback · audit_events"], "data", lh=17)
box(IX + 466, 1168, 230, 124, "Encrypted audio store", ["Local disk / S3", "only with audio-retention", "consent · deleted with record"], "data", lh=17)
box(IX + 712, 1168, 210, 124, "Redis (optional)", ["Conversation state", "in-memory fallback", "for single-node dev"], "data", lh=17)
box(IX + 938, 1168, 230, 124, "Knowledge base", ["data/knowledge/*.md", "approval status · content", "hash → re-approve on change"], "data", lh=17)
box(IX + 1184, 1168, 216, 124, "Configuration", ["config/*.yaml: safety rules,", "lexicon, regions & emergency", "numbers, thresholds"], "data", lh=17)

# ------------------------------------------------------------------ 5. governance
group(L, 1340, R - L, 118, "5 · GOVERNANCE, QUALITY & OPERATIONS", "gov")
gov = [
    ("Release gate", ["safety suite 52/52 · zero critical FN", "extraction eval · ASR benchmark"]),
    ("Observability", ["p50/p95 turn & ASR latency", "counters · /health · abandonment"]),
    ("Audit trail", ["sign-ins, views, edits, exports", "actor IDs only, no PHI"]),
    ("Retention", ["per-clinic retention days", "purge expired + unconsented"]),
    ("Operator CLI", ["create-user · bootstrap admin", "seed-demo (dev only)"]),
]
for i, (title, lines) in enumerate(gov):
    box(IX + i * (cw5 + 16), 1364, cw5, 80, title, lines, "gov")

# ------------------------------------------------------------------ right column: tenancy, flow, legend
PX, PW = 1510, 350
parts.append(f'<rect x="{PX}" y="120" width="{PW}" height="470" rx="16" fill="#ffffff" stroke="#cbd5e1"/>')
t(PX + 20, 150, "Tenancy & access rule", 16, 800, "#0f172a")
t(PX + 20, 172, "A record is visible only to its patient and the", 12)
t(PX + 20, 188, "one approved clinic the patient chose.", 12)
# mini diagram
parts.append(f'<circle cx="{PX + 70}" cy="250" r="30" fill="#f8fafc" stroke="#475569" stroke-width="1.5"/>')
t(PX + 70, 247, "Patient", 12, 700, "#0f172a", "middle")
t(PX + 70, 262, "owner", 10.5, 400, "#64748b", "middle")
for i, (name, ok) in enumerate((("Clinic A · approved", True), ("Clinic B", False), ("Platform roles", False))):
    y = 214 + i * 40
    stroke = "#15803d" if ok else "#b42318"
    parts.append(f'<rect x="{PX + 175}" y="{y}" width="155" height="30" rx="8" fill="{"#eefaf2" if ok else "#fdf1ef"}" stroke="{stroke}"/>')
    t(PX + 252, y + 20, name, 11.5, 700, stroke, "middle")
    parts.append(f'<line x1="{PX + 100}" y1="250" x2="{PX + 173}" y2="{y + 15}" stroke="{stroke}" stroke-width="1.5"'
                 f'{"" if ok else " stroke-dasharray=\"4 4\""}/>')
    t(PX + 138, y + (14 if i == 0 else 22) + (0 if i else -2), "chooses" if ok else "✕ 404", 10.5, 700, stroke, "middle")
roles = [("Patient", "own records + clinic replies"), ("Clinician", "chosen-clinic records, sign-off"),
         ("Clinic admin", "records, staff, settings, audit"), ("Platform admin", "clinics, users — no PHI"),
         ("Safety reviewer", "rules, suite, knowledge — no PHI"), ("Auditor", "audit log, metrics — read-only")]
t(PX + 20, 338, "Roles", 13, 800, "#0f172a")
for i, (r, d) in enumerate(roles):
    y = 360 + i * 22
    t(PX + 20, y, r, 11.5, 700, "#0b3b4a")
    t(PX + 128, y, d, 11.5)
t(PX + 20, 502, "Clinic lifecycle", 13, 800, "#0f172a")
x = PX + 20
for lab, kind in (("pending", "safety"), ("approved", "gov"), ("suspended", "sec")):
    x += pill(x, 514, lab, kind) + 18
    if lab != "suspended":
        arrow(x - 16, 525, x - 2, 525, "#64748b")
t(PX + 20, 562, "Suspended / pending clinics: staff get 403,", 11)
t(PX + 20, 577, "patients cannot choose them.", 11)

parts.append(f'<rect x="{PX}" y="610" width="{PW}" height="560" rx="16" fill="#ffffff" stroke="#cbd5e1"/>')
t(PX + 20, 640, "One consultation, end to end", 16, 800, "#0f172a")
steps = [
    ("Sign in, choose an approved clinic", "patient dashboard → POST /sessions"),
    ("Scope notice + consent (versioned)", "optional audio retention"),
    ("Speak (WebRTC), record or type", "VAD → ASR → language ID"),
    ("Safety rules run first", "emergency interrupts with local numbers"),
    ("Extract fields with evidence", "patient confirms / corrects on screen"),
    ("Educate (cited) or abstain; plan", "bounded, open, non-leading questions"),
    ("Confirm & send to clinic", "draft summary v1 (AI-labelled)"),
    ("Clinician reviews & signs off", "edit → new version · accept / reject"),
    ("Clinic responds to the patient", "message · appointment · call-back"),
    ("Retention expiry → purge", "or patient deletes at any time"),
]
for i, (a, b) in enumerate(steps):
    y = 672 + i * 49
    parts.append(f'<circle cx="{PX + 33}" cy="{y + 6}" r="12" fill="#0f6b7a"/>')
    t(PX + 33, y + 10.5, str(i + 1), 11.5, 700, "#ffffff", "middle")
    t(PX + 56, y + 6, a, 12.5, 700, "#0f172a")
    t(PX + 56, y + 23, b, 11.5, 400, "#64748b")

parts.append(f'<rect x="{PX}" y="1190" width="{PW}" height="268" rx="16" fill="#ffffff" stroke="#cbd5e1"/>')
t(PX + 20, 1220, "Legend", 16, 800, "#0f172a")
legend = [("client", "Clients"), ("app", "Application / API"), ("sec", "Security & RBAC"), ("ai", "Conversation & AI"),
          ("safety", "Clinical safety"), ("data", "Data & storage"), ("gov", "Governance & ops")]
for i, (k, lab) in enumerate(legend):
    y = 1238 + i * 24
    stroke, fill, _ = C[k]
    parts.append(f'<rect x="{PX + 20}" y="{y}" width="28" height="16" rx="4" fill="{fill}" stroke="{stroke}" stroke-width="1.4"/>')
    t(PX + 58, y + 13, lab, 12)
parts.append(f'<line x1="{PX + 200}" y1="1246" x2="{PX + 250}" y2="1246" stroke="#64748b" stroke-width="1.6" marker-end="url(#ah)"/>')
t(PX + 258, 1250, "call / data", 11.5)
parts.append(f'<line x1="{PX + 200}" y1="1272" x2="{PX + 250}" y2="1272" stroke="#64748b" stroke-width="1.6" stroke-dasharray="5 4" marker-end="url(#ah)"/>')
t(PX + 258, 1276, "uses / optional", 11.5)
for i, line in enumerate(("Optional adapters are", "detected at runtime;", "a safe fallback is used", "when one is absent.")):
    t(PX + 200, 1312 + i * 15, line, 11, 400, "#64748b")

markers = "".join(
    f'<marker id="{mid}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">'
    f'<path d="M0,0 L10,5 L0,10 z" fill="{col}"/></marker>'
    for mid, col in (("ah", "#64748b"), ("ah-app", "#0f6b7a"), ("ah-ai", "#6d28d9"), ("ah-safety", "#b45309"),
                     ("ah-data", "#1d4ed8"), ("ah-gov", "#15803d"), ("ah-sec", "#b42318")))
svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}" '
       f'font-family="Segoe UI, system-ui, Arial, sans-serif"><defs>{markers}</defs>{"".join(parts)}</svg>')
(OUT / "medivoice-architecture.svg").write_text(svg, encoding="utf-8")
(OUT / "medivoice-architecture.html").write_text(
    f'<!DOCTYPE html><html><head><meta charset="utf-8"><style>html,body{{margin:0;background:#f5f7fa}}</style></head>'
    f'<body>{svg}</body></html>', encoding="utf-8")
print("wrote", OUT / "medivoice-architecture.svg")
