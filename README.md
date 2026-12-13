# MediVoice AI — AI Healthcare Voice Agent (MVP)

Implementation of the *MediVoice AI Product Requirements Document v1.0*. A multilingual (English, Urdu, Roman Urdu and
code-switched) voice/text intake assistant that collects patient-reported information, provides grounded general
health education, detects red flags with deterministic rules, and hands a structured, evidence-linked summary to a
clinician for review.

> **It is not a clinician or an emergency service.** It never diagnoses, prescribes or changes treatment.
> The safety rules, knowledge content, emergency numbers and wording in this repo are **engineering drafts**. They must
> pass clinical safety review, privacy impact assessment, security testing and legal review before any real-patient use
> (PRD §10, §13).

## Quick start (CPU, no GPU or external services needed)

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
copy .env.example .env            # optional; sensible dev defaults exist
.\.venv\Scripts\python -m medivoice.cli seed-demo     # dev only: demo clinics + one account per role
.\.venv\Scripts\python -m uvicorn medivoice.main:app --reload
```

* Public site: http://localhost:8000/ (Home), `/features`, `/about`
* Register: http://localhost:8000/register (patient, or clinic + clinic admin)
* Sign in: http://localhost:8000/login → role-based dashboard at `/app`
* API docs: http://localhost:8000/docs
* Tests: `.\.venv\Scripts\python -m pytest`
* Safety release gate: `.\.venv\Scripts\python -m medivoice.evaluation.safety_eval` (exit code 1 on any critical false negative)

To enable voice, LangGraph, Qdrant/BGE-M3, Redis, Postgres and S3, install `requirements-ai.txt` (or run
`docker compose up --build`). Each adapter is detected at runtime. When one is missing, the system uses a safe
fallback rather than guessing.

| Capability | Default (no extras) | With `requirements-ai.txt` / config |
|---|---|---|
| ASR + VAD | Text input (the non-voice alternative); voice buttons disabled | Faster-Whisper + bundled Silero VAD (`ASR_MODEL`, `ASR_DEVICE`); model preloaded at startup (`ASR_PRELOAD`) |
| Voice transport | — | **Live conversation over WebRTC** (aiortc) + HTTPS clip upload fallback |
| Orchestration | Built-in state machine with identical nodes | LangGraph `StateGraph` |
| LLM | Deterministic extraction + extractive answers | Qwen/Llama via an OpenAI-compatible vLLM endpoint (`LLM_BASE_URL`, `LLM_MODEL`), JSON-schema constrained |
| Retrieval | BM25 + multilingual query expansion | BGE-M3 embeddings in Qdrant (`RAG_BACKEND=qdrant`) |
| Session state | In-memory | Redis (`REDIS_URL`) |
| Database | SQLite | PostgreSQL (`DATABASE_URL`) |
| Audio storage | Encrypted local files (consented only) | Encrypted S3-compatible bucket (`AUDIO_STORE=s3`) |
| TTS | Browser speech synthesis ("Read replies aloud") | Server TTS (XTTS/Piper) still to be benchmarked — see open items |

## Voice

Quickest way to enable voice: `pip install faster-whisper aiortc`. The Whisper model (about 140 MB for `base`)
downloads on first start.

* **Live conversation (WebRTC):** the browser streams the microphone with echo cancellation, noise suppression and
  automatic gain control. The server (`medivoice/rtc.py`) resamples to 16 kHz and cuts speech into utterances with
  `speech/streaming.py`, an adaptive-noise-floor VAD with a sliding-window onset rule and pre-roll. Each utterance
  then goes through ASR (Whisper + Silero VAD), the safety rules and the intake pipeline. Results come back on a
  WebRTC data channel. The stream is half-duplex: audio is ignored while a turn is processing, and the browser
  mutes its microphone while it reads a reply aloud, so the assistant never transcribes itself. Consent is checked
  for every utterance, withdrawal closes the stream, and idle streams time out.
* **Record a message (HTTPS upload):** the PRD's fallback transport. It accepts WebM/Opus, WAV and other formats,
  decoded in `asr.decode_to_pcm16k`.
* **Beyond a LAN** you must set `RTC_ICE_SERVERS` to STUN/TURN servers. Most mobile and NAT networks need TURN.

Verified end to end on this machine with real (synthesised English) speech and Whisper `base` on CPU: correct
transcripts over upload (WAV and WebM) and live WebRTC; a chest-pain utterance escalated. Measured ASR time was
about 3.4 s per utterance. Live replies arrive about 3.7 s after an utterance is cut, plus the 0.7 s of silence
used to detect the end of speech. A GPU or a smaller model cuts this. **Urdu speech has not been tested yet** —
that needs real recordings (see the ASR benchmark below).

## Architecture

```
Browser (web/) ── HTTPS ──► FastAPI (medivoice/main.py)
                               │
        ┌──────────────────────┼──────────────────────────────────────────┐
        │ api/auth · patient · clinician · clinic_admin · platform_admin · staff │  RBAC: security.py
        └──────────┬───────────┴──────────────────────────────────────────┘
                   ▼
   conversation/service.py  (persistence, consent enforcement, audit)
                   ▼
   conversation/graph.py — LangGraph turn graph
     safety ─► extract ─┬─(escalation / confirm)─────────────► respond
                        └─► educate (RAG) ─► plan (bounded) ─► respond
       │           │              │
 safety/engine  extraction/   rag/service  ← only clinically approved, hash-verified sources
 (deterministic, (rules + optional
  YAML rules)    validated LLM)
```

| Module | PRD |
|---|---|
| `speech/` normalize, langid, asr (Whisper+Silero VAD), encrypted audio_store | FR-01, FR-02, §7 |
| `safety/engine.py` + `config/safety_rules.yaml` | FR-06, §10 — runs before and independently of any model; negation-aware; negated critical mentions trigger a confirmation question instead of being dropped |
| `extraction/` | FR-03 — every field carries transcript span pointers + evidence quote; "don't know"/"skip" become explicit unknowns; the LLM pass is rejected unless its evidence literally appears in the transcript |
| `conversation/graph.py`, `templates.py` | FR-04 — controlled state, non-leading question templates in 3 scripts, max 2 asks per field, max 10 follow-ups, then mark unknown |
| `rag/` | FR-05 — citations with title, publisher, review date; abstains on weak retrieval, stale sources (> 3 years) or uncited LLM output; any content change resets approval to *pending* |
| `summary/generator.py` | FR-07 — patient-reported facts, pertinent negatives, unknowns, unresolved questions and safety events in separate sections; each item labelled with its origin (AI-extracted / patient-confirmed / corrected / clinician-edited) |
| `api/clinician.py`, `web/assets/js/app/clinic.js` | FR-08 — field edits keep a history; summary edits create new versions (author, timestamp, change note); explicit accept/reject; the clinical assessment is a separate clinician-authored field |
| `models.py`, `crypto.py`, `service.purge_expired`, `/withdraw` | FR-09, §10 — Fernet encryption of transcripts/fields/summaries/audio at rest, configurable retention, patient-initiated deletion |
| `audit.py`, `/feedback` | FR-10 — audit events record IDs, actions and versions only (no PHI) |
| `/callback`, `/clinician/.../export` | FR-11 — call-back/appointment requests; FHIR-R4-shaped export of accepted summaries |
| Every assistant turn's `meta.versions` | §8 — orchestrator, ruleset, extractor, lexicon, LLM model, prompt and RAG index versions logged for reproducibility |

## Accounts, roles and access control

Users register on `/register`, either as a **patient** or as a **clinic**. Registering a clinic creates its first
**clinic admin**. New clinics start as `pending`, and a **platform admin** must approve them before patients can
choose them. A patient picks one approved clinic for each consultation. Only that clinic's staff can see the record
or respond to it.

| Role | Created by | Can | Cannot |
|---|---|---|---|
| Patient | self-registration | start consultations with a chosen clinic; view own records and clinic replies; request call-backs; delete own records | see anyone else's records |
| Clinician | clinic admin | records sent to **their** clinic: review fields and evidence, version summaries, accept/reject, export, message the patient, manage call-backs | see other clinics' records |
| Clinic admin | clinic registration, or another clinic admin | the clinic's records (read and respond), staff accounts, clinic profile and retention, clinic audit log | sign off summaries |
| Platform admin | `MEDIVOICE_BOOTSTRAP_ADMIN_*` or `medivoice.cli create-user` | approve/reject/suspend clinics, enable/disable accounts, platform audit, metrics, retention purge | read patient records |
| Clinical safety reviewer | `medivoice.cli create-user` | red-flag rules, scenario tester, safety suite, knowledge sources, user feedback | read patient records |
| Auditor | `medivoice.cli create-user` | platform audit log and metrics (read-only) | read patient records |

How it is enforced (`medivoice/security.py`, `medivoice/auth/`):

* Every endpoint declares its dependency: `authenticated`, `require_roles(...)`, `clinic_staff(...)` (clinic role
  **and** an approved clinic), `patient_session` (owner only) or `clinic_session` (the record's chosen clinic only).
  Access to someone else's record returns 404, so the response does not reveal whether the record exists.
* Passwords are hashed with scrypt and must be at least 10 characters, include letters and digits, not be a common
  password, and not contain the user's name or email.
* Failed sign-ins return one generic error, with timing equalised for unknown accounts. Five failures lock the
  account for 15 minutes, and each IP is limited to 30 attempts per 5 minutes.
* Browser sessions use a server-side session behind an HttpOnly, SameSite=Strict cookie (`Secure` in production),
  with a CSRF token required on state-changing requests. Sessions expire after 60 minutes idle or 12 hours.
  API clients can sign in with `mode: "bearer"`.
* Staff created by a clinic admin, and the bootstrap admin, must change their password at first sign-in.
  Disabling a user, or changing a password, revokes the user's other sessions.
* Suspending a clinic removes its staff's access to records immediately.
* Every page is served with a strict Content-Security-Policy (`script-src 'self'`) and anti-framing headers. The UI
  renders server data as text only.

Demo accounts from `seed-demo` (development only; all use the password `Demo-Pass-2026`):

| Email | Role |
|---|---|
| `patient@medivoice.local` | Patient |
| `doctor@citycare.local` / `clinicadmin@citycare.local` | Clinician / clinic admin, City Care Clinic (approved) |
| `doctor@greenvalley.local` | Clinician, Green Valley Health Centre (approved) |
| `clinicadmin@sunrise.local` | Clinic admin, Sunrise Family Practice (pending approval) |
| `admin@medivoice.local`, `safety@medivoice.local`, `auditor@medivoice.local` | Platform admin, safety reviewer, auditor |

For production, set `MEDIVOICE_ENV=production`, `MEDIVOICE_ENCRYPTION_KEY`, and
`MEDIVOICE_BOOTSTRAP_ADMIN_EMAIL`/`_PASSWORD` for the first platform admin. Production refuses to start without the
encryption key, and `seed-demo` refuses to run. Connecting a clinic identity provider (OIDC/SAML) and adding MFA are
recommended before a real pilot.

## Acceptance criteria covered by automated tests (PRD §13)

`tests/` (83 tests) checks the following: no processing before consent; owner-only and chosen-clinic-only record access; password policy, lockout, rate limiting, CSRF, session revocation, clinic approval and suspension, forced password change and role boundaries (`test_auth_rbac.py`); every captured
field links to transcript evidence; emergency rules interrupt the flow; negated red flags ask for confirmation, and an
unclear answer escalates; RAG answers cite approved sources and abstain otherwise; medication-advice requests are
refused and flagged for the clinician; bounded follow-ups mark fields unknown instead of guessing; clinician versioning,
review and export rules; RBAC; no PHI in the audit log; ciphertext at rest; withdrawal and retention deletion; content
changes force knowledge re-approval; and the red-flag scenario suite passes with zero critical false negatives.

## Measurement & release gates (PRD §11, §13)

| Command | Measures |
|---|---|
| `python -m medivoice.evaluation.safety_eval` | Red-flag sensitivity/specificity on `config/safety_test_suite.yaml`; fails on any critical false negative |
| `python -m medivoice.evaluation.extraction_eval [--llm]` | Per-field and per-language precision/recall/F1 plus hallucination rate on `config/extraction_gold.yaml` |
| `python -m medivoice.evaluation.asr_benchmark manifest.jsonl --model small --out asr.json` | WER/CER by language, accent, noise condition and code-switching, plus real-time factor |
| `GET /api/v1/admin/metrics` (admin/auditor) | p50/p95 turn and ASR latency, ASR failures, low-confidence repeats, voice-unavailable fallbacks, escalations, RAG abstentions, abandoned sessions |
| `python -m medivoice.evaluation.release_gate [--asr-report asr.json]` | All of the above plus the required sign-offs, in one pilot-readiness report (exit code 0 only when everything passes) |

Thresholds live in `config/release_thresholds.yaml`. As the PRD requires, the ASR, F1 and latency limits stay
`null` until pilot data exists. Current seed results: safety 52/52 with zero critical false negatives; extraction
F1 1.0 with 0 hallucinations on a 32-case seed set. The extraction score is optimistic because the seed set was
written alongside the extractor. Treat it as a regression guard, not evidence of real-world quality.

## Still to do before a pilot (from the PRD)

1. **Open decisions (§15):** deployment country/clinic and verified emergency and crisis numbers (`config/regions.yaml`
   is marked `verified: false`), mandatory dialects and quality thresholds, audio retention purpose and duration, the
   EHR/identity integration, and the hosting model.
2. **Clinical safety sign-off:** review `config/safety_rules.yaml`, extend `config/safety_test_suite.yaml` with
   clinician-authored indirect and dialect cases, then set `approved_by`.
3. **Replace the demo knowledge base** in `data/knowledge/` with licensed, clinically approved sources (WHO, NIH,
   MedlinePlus, local guidelines). Add Urdu-language sources; English answers are currently prefixed with a
   "English only" note for Urdu speakers.
4. **Collect benchmark data (§11, §14 Prototype phase):** the tooling exists, but the data doesn't yet. Record a
   consented, reference-transcribed audio set (Urdu, English, code-switching, accents, noise), compare Whisper model
   sizes with `asr_benchmark`, replace the extraction seed set with an expert-annotated one, evaluate TTS options
   (XTTS/Coqui, Piper) for Urdu, then set the thresholds.
5. **Live voice in the field:** test in real browsers on target phones and networks, deploy a TURN server, and tune
   the VAD (`speech/streaming.py`) on real clinic noise. The PRD requires benchmarking VAD on conversational noise.
6. Pen test, privacy impact assessment, monitoring and incident response, and a documented rollback plan. Run
   `release_gate` to see what is still pending.
