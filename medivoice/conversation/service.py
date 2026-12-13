"""Session lifecycle and turn persistence: the bridge between the pure turn graph and the database."""
from __future__ import annotations

import time
from datetime import timedelta

from sqlalchemy.orm import Session

from ..audit import audit
from ..config import get_settings
from ..extraction.fields import MULTI_VALUED
from ..observability import metrics
from ..models import (CallbackRequest, Feedback, IntakeField, IntakeSession, SafetyEvent, Summary,
                      TranscriptSegment, utcnow)
from ..speech import audio_store
from ..speech.langid import identify_language
from ..speech.normalize import normalize_text
from ..summary.generator import GENERATOR_VERSION, build_summary
from . import graph
from .state_store import get_store


class ConsentRequired(PermissionError):
    pass


def _paudit(db: Session, s: IntakeSession, action: str, resource_type: str | None = None,
            resource_id: str | None = None, details: dict | None = None, role: str = "patient") -> None:
    """Audit a patient-side action: actor is the patient account, scoped to the chosen clinic."""
    audit(db, f"user:{s.patient_user_id}", role, action, resource_type, resource_id, details, clinic_id=s.clinic_id)


def clinic_retention_days(s: IntakeSession) -> int:
    settings = (s.clinic.settings or {}) if s.clinic else {}
    return int(settings.get("retention_days") or get_settings().retention_days)


# ----------------------------------------------------------------------------- lifecycle
def create_session(db: Session, patient_user_id: str, clinic_id: str, language: str = "en") -> IntakeSession:
    s = IntakeSession(language=language if language in ("en", "ur", "ur-Latn") else "en",
                      patient_user_id=patient_user_id, clinic_id=clinic_id, stage="consent")
    db.add(s)
    db.flush()
    metrics.inc("sessions.created")
    audit(db, f"user:{patient_user_id}", "patient", "session.created", "session", s.id, {"language": s.language},
          clinic_id=clinic_id)
    db.commit()
    return s


def record_consent(db: Session, s: IntakeSession, granted: bool, audio_retention: bool, version: str) -> None:
    now = utcnow()
    if granted:
        s.consent_status = "granted"
        s.consent_audio_retention = audio_retention
        s.consent_version = version
        s.consent_at = now
        s.stage = "intake"
        s.retention_expiry = now + timedelta(days=clinic_retention_days(s))
    else:
        s.consent_status = "declined"
    _paudit(db, s, "consent." + ("granted" if granted else "declined"), "session", s.id,
          {"audio_retention": audio_retention, "version": version})
    db.commit()


def _next_seq(s: IntakeSession) -> int:
    return (max((seg.seq for seg in s.segments), default=-1)) + 1


def opening_message(db: Session, s: IntakeSession) -> dict:
    """First assistant question after consent."""
    from . import templates as T

    store = get_store()
    ctrl = store.get(s.id)
    lang = s.language
    text = T.QUESTIONS["chief_complaint"][lang]
    ctrl["pending_field"] = "chief_complaint"
    ctrl.setdefault("asks", {})["chief_complaint"] = 1
    store.set(s.id, ctrl)
    seg = TranscriptSegment(session_id=s.id, seq=_next_seq(s), speaker="assistant", source="system",
                            original_text=text, normalized_text=text, language=lang, meta={"intent": "opening"})
    db.add(seg)
    db.commit()
    return {"text": text, "language": lang}


# ----------------------------------------------------------------------------- turns
def _field_status(s: IntakeSession) -> dict:
    st: dict[str, str] = {}
    for f in s.fields:
        if f.status == "removed":
            continue
        if f.status == "captured" and f.value:
            st[f.field_name] = "captured"
        else:
            st.setdefault(f.field_name, f.status)
    return st


def _upsert_field(db: Session, s: IntakeSession, cand, segment_id: str) -> IntakeField | None:
    span = {"segment_id": segment_id, "start": cand.start, "end": cand.end}
    existing = [f for f in s.fields if f.field_name == cand.field_name and f.status != "removed"]

    if cand.status in ("unknown", "declined"):
        if any(f.status == "captured" for f in existing):
            return None
        row = existing[0] if existing else IntakeField(session_id=s.id, field_name=cand.field_name)
        row.status, row.value, row.confidence = cand.status, None, cand.confidence
        row.transcript_span_ids, row.evidence, row.extractor = [span], cand.evidence, cand.extractor
        if not existing:
            s.fields.append(row)
        return row

    if cand.field_name in MULTI_VALUED:
        same = next((f for f in existing if (f.value or "").lower() == cand.value.lower()), None)
        if same:
            if span not in same.transcript_span_ids:
                same.transcript_span_ids = same.transcript_span_ids + [span]
            return same
        if cand.value != "none reported":
            for f in existing:  # a real value supersedes an earlier "none reported" / unknown
                if f.value == "none reported" or f.status != "captured":
                    f.status = "removed"
        elif any(f.status == "captured" and f.value != "none reported" for f in existing):
            return None
        row = IntakeField(session_id=s.id, field_name=cand.field_name, value=cand.value, status="captured",
                          confidence=cand.confidence, transcript_span_ids=[span], evidence=cand.evidence,
                          extractor=cand.extractor, history=[])
        s.fields.append(row)
        return row

    row = existing[0] if existing else None
    if row is None:
        row = IntakeField(session_id=s.id, field_name=cand.field_name, history=[])
        s.fields.append(row)
    elif row.status == "captured" and (row.confirmed_by_user or row.extractor in ("patient_correction", "clinician")
                                       or row.confidence > cand.confidence):
        return None  # never overwrite confirmed/corrected values or with a weaker guess
    if row.value:
        row.history = (row.history or []) + [{"value": row.value, "replaced_at": utcnow().isoformat(),
                                              "by": "assistant"}]
    row.value, row.status, row.confidence = cand.value, "captured", cand.confidence
    row.transcript_span_ids, row.evidence, row.extractor = [span], cand.evidence, cand.extractor
    row.confirmed_by_user = False
    return row


def process_patient_turn(db: Session, s: IntakeSession, text: str, source: str = "text", asr=None,
                         audio_ref: str | None = None) -> dict:
    if s.consent_status != "granted":
        raise ConsentRequired("Consent is required before any information is processed")
    t0 = time.perf_counter()
    store = get_store()
    ctrl = store.get(s.id)

    normalized = normalize_text(text)
    lang = identify_language(normalized, user_selected=s.language,
                             asr_language=getattr(asr, "language", None),
                             asr_confidence=getattr(asr, "language_probability", None))
    reply_lang = lang.response_language if lang.confidence >= 0.5 else (ctrl.get("lang") or s.language)
    ctrl["lang"] = reply_lang

    patient_seg = TranscriptSegment(
        session_id=s.id, seq=_next_seq(s), speaker="patient", source=source, original_text=text,
        normalized_text=normalized, language=lang.language,
        asr_confidence=getattr(asr, "confidence", None), audio_ref=audio_ref,
        start_ms=asr.segments[0].start_ms if asr and asr.segments else None,
        end_ms=asr.segments[-1].end_ms if asr and asr.segments else None,
        meta={"langid": {"language": lang.language, "confidence": round(lang.confidence, 2)},
              "asr_model": getattr(asr, "model", None)},
    )
    s.segments.append(patient_seg)
    db.flush()

    result = graph.run_turn({
        "text": normalized, "lang": reply_lang, "region": get_settings().region,
        "control": ctrl, "field_status": _field_status(s),
    })
    ctrl = result.get("control", ctrl)
    versions = graph.versions()
    graph_ms = (time.perf_counter() - t0) * 1000

    # Safety events (independent of generation; logged with rule version).
    events = []
    for m in result.get("safety_matches", []):
        ev = SafetyEvent(session_id=s.id, segment_id=patient_seg.id, rule_id=m.rule_id,
                         rule_version=versions["ruleset"], matched_indicators=m.indicators, severity=m.severity,
                         negated=m.negated, user_facing_action=m.action)
        s.safety_events.append(ev)
        events.append(ev)

    for cand in result.get("candidates", []):
        _upsert_field(db, s, cand, patient_seg.id)
    for name in result.get("mark_unknown", []):
        if not any(f.field_name == name and f.status != "removed" for f in s.fields):
            s.fields.append(IntakeField(session_id=s.id, field_name=name, status="unknown", value=None,
                                        confidence=0.0, transcript_span_ids=[], extractor="policy", history=[]))

    edu = result.get("education")
    assistant_seg = TranscriptSegment(
        session_id=s.id, seq=_next_seq(s), speaker="assistant", source="system", original_text=result["response"],
        normalized_text=result["response"], language=reply_lang,
        citations=edu.citations if edu and not edu.abstained else None,
        meta={"intent": result.get("intent"), "versions": versions,
              "education_abstained": bool(edu and edu.abstained),
              "education_generator": edu.generator if edu else None,
              "safety_rules": [m.rule_id for m in result.get("safety_matches", [])],
              "next_field": result.get("next_field"), "pipeline_ms": round(graph_ms, 1)},
    )
    s.segments.append(assistant_seg)

    if result.get("escalation"):
        s.status = "escalated"
    if result.get("stage") == "review" and s.stage == "intake":
        s.stage = "review"
    ctrl["last_patient_text"] = normalized
    ctrl["patient_turns"] = ctrl.get("patient_turns", 0) + 1
    store.set(s.id, ctrl)

    _paudit(db, s, "turn.processed", "session", s.id,
          {"source": source, "intent": result.get("intent"), "language": lang.language,
           "safety_rules": [m.rule_id for m in result.get("safety_matches", [])], "versions": versions})
    db.commit()

    total_ms = (time.perf_counter() - t0) * 1000
    metrics.inc(f"turns.{source}")
    metrics.inc(f"turns.intent.{result.get('intent') or 'none'}")
    metrics.observe_ms("turn.pipeline", graph_ms)
    metrics.observe_ms(f"turn.total.{source}", total_ms)
    if result.get("escalation"):
        metrics.inc(f"safety.escalation.{result['escalation']['action']}")
    if result.get("confirm_request"):
        metrics.inc("safety.confirm_requested")
    if edu is not None:
        metrics.inc("education.abstained" if edu.abstained else "education.answered")

    escalation = result.get("escalation")
    if escalation and events:
        escalation = {**escalation, "event_id": next((e.id for e in events if e.rule_id == escalation["rule_id"]),
                                                     events[0].id)}
    return {
        "patient_segment_id": patient_seg.id,
        "transcript": {"original": text, "normalized": normalized, "language": lang.language,
                       "asr_confidence": patient_seg.asr_confidence},
        "reply": {"text": result["response"], "language": reply_lang, "segment_id": assistant_seg.id},
        "escalation": escalation,
        "confirm_request": result.get("confirm_request"),
        "education": {"citations": edu.citations, "abstained": edu.abstained} if edu else None,
        "stage": s.stage,
        "status": s.status,
        "next_field": result.get("next_field"),
        "low_asr_confidence": bool(asr and asr.confidence < 0.45),
    }


# ----------------------------------------------------------------------------- patient review
def patient_update_field(db: Session, s: IntakeSession, field: IntakeField, action: str, value: str | None) -> None:
    if action == "confirm":
        field.confirmed_by_user = True
    elif action == "correct":
        field.history = (field.history or []) + [{"value": field.value, "replaced_at": utcnow().isoformat(),
                                                  "by": "patient"}]
        field.value, field.status, field.extractor = value, "captured", "patient_correction"
        field.confidence, field.confirmed_by_user = 1.0, True
    elif action == "remove":
        field.status = "removed"
    _paudit(db, s, f"field.{action}", "intake_field", field.id, {"field": field.field_name})
    db.commit()


def patient_add_field(db: Session, s: IntakeSession, name: str, value: str) -> IntakeField:
    f = IntakeField(session_id=s.id, field_name=name, value=value, status="captured", confidence=1.0,
                    transcript_span_ids=[], extractor="patient_correction", confirmed_by_user=True, history=[])
    s.fields.append(f)
    _paudit(db, s, "field.added", "intake_field", None, {"field": name})
    db.commit()
    return f


def generate_summary(db: Session, s: IntakeSession, author: str = "ai", change_note: str | None = None) -> Summary:
    version = (max((x.version for x in s.summaries), default=0)) + 1
    summ = Summary(session_id=s.id, version=version, content=build_summary(s), author=author,
                   versions={**graph.versions(), "summary_generator": GENERATOR_VERSION},
                   review_status="draft", change_note=change_note)
    s.summaries.append(summ)
    db.flush()
    return summ


def complete_session(db: Session, s: IntakeSession) -> Summary:
    s.stage = "done"
    if s.status != "escalated":
        s.status = "completed"
    summ = generate_summary(db, s)
    metrics.inc("sessions.completed")
    _paudit(db, s, "session.completed", "summary", summ.id, {"version": summ.version})
    db.commit()
    return summ


def add_feedback(db: Session, s: IntakeSession, role: str, category: str, message: str, target_id: str | None):
    fb = Feedback(session_id=s.id, reporter_role=role, category=category, message=message, target_id=target_id)
    s.feedback.append(fb)
    _paudit(db, s, "feedback.reported", "feedback", None, {"category": category}, role=role)
    db.commit()
    return fb


def request_callback(db: Session, s: IntakeSession, kind: str, preferred_time: str | None, contact: str | None):
    cb = CallbackRequest(session_id=s.id, kind=kind, preferred_time=preferred_time, contact=contact)
    s.callbacks.append(cb)
    _paudit(db, s, f"{kind}.requested", "callback", None, {})
    db.commit()
    return cb


# ----------------------------------------------------------------------------- deletion / retention
def delete_session(db: Session, s: IntakeSession, actor: str, role: str, reason: str) -> None:
    sid, clinic_id = s.id, s.clinic_id
    removed_audio = audio_store.delete_session_audio(sid)
    get_store().delete(sid)
    db.delete(s)
    audit(db, actor, role, "session.deleted", "session", sid, {"reason": reason, "audio_files": removed_audio},
          clinic_id=clinic_id)
    db.commit()


def purge_expired(db: Session, actor: str = "system:retention", role: str = "system") -> int:
    now = utcnow()
    expired = db.query(IntakeSession).filter(IntakeSession.retention_expiry.is_not(None),
                                             IntakeSession.retention_expiry < now).all()
    # Sessions that never obtained consent are removed after 1 day.
    stale = db.query(IntakeSession).filter(IntakeSession.consent_status != "granted",
                                           IntakeSession.created_at < now - timedelta(days=1)).all()
    count = 0
    for s in {x.id: x for x in expired + stale}.values():
        delete_session(db, s, actor, role, "retention_expired")
        count += 1
    return count
