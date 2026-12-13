"""Patient / caregiver API (PRD §5 patient intake journey, FR-01..FR-11)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from ..audit import audit
from ..config import region_config
from .. import rtc
from ..conversation import service, voice
from ..conversation import templates as T
from ..db import get_db
from ..auth import roles as R
from ..models import Clinic, IntakeField, IntakeSession, SafetyEvent, utcnow
from ..observability import metrics
from ..schemas import (AddFieldIn, CallbackIn, ConsentIn, CreateSessionIn, FeedbackIn, FieldActionIn,
                       RtcOfferIn, SafetyOutcomeIn, TextTurnIn)
from ..security import Principal, patient_session, require_consent, require_roles
from ..speech import asr
from .serializers import field_out, record_row, response_out, session_out, summary_out

router = APIRouter(prefix="/api/v1", tags=["patient"])
MAX_AUDIO_BYTES = 10 * 1024 * 1024


@router.get("/meta")
def meta():
    reg = region_config()
    return {
        "languages": [{"code": "en", "name": "English"}, {"code": "ur", "name": "اردو"},
                      {"code": "ur-Latn", "name": "Roman Urdu"}],
        "scope_notice": T.SCOPE_NOTICE,
        "consent": T.CONSENT_TEXT,
        "emergency_contacts": reg["emergency_contacts"],
        "emergency_contacts_verified": reg.get("verified", False),
        "voice_available": asr.available(),
        "live_voice_available": asr.available() and rtc.available(),
        "ice_servers": rtc.ice_servers() if rtc.available() else [],
    }


@router.post("/sessions", status_code=201)
def create_session(body: CreateSessionIn, p: Principal = Depends(require_roles(R.PATIENT)),
                   db: Session = Depends(get_db)):
    """Start a consultation addressed to ONE approved clinic of the patient's choice."""
    clinic = db.get(Clinic, body.clinic_id)
    if clinic is None or clinic.status != "approved":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Clinic not found or not accepting consultations")
    s = service.create_session(db, p.user_id, clinic.id, body.language)
    return {"session_id": s.id, "clinic": {"id": clinic.id, "name": clinic.name},
            "scope_notice": T.SCOPE_NOTICE[s.language],
            "consent": {"version": T.CONSENT_TEXT["version"], "text": T.CONSENT_TEXT[s.language]}}


@router.get("/me/records")
def my_records(p: Principal = Depends(require_roles(R.PATIENT)), db: Session = Depends(get_db)):
    rows = (db.query(IntakeSession).filter_by(patient_user_id=p.user_id)
            .order_by(IntakeSession.created_at.desc()).all())
    return [record_row(s) for s in rows]


@router.post("/sessions/{session_id}/consent")
def consent(body: ConsentIn, s: IntakeSession = Depends(patient_session), db: Session = Depends(get_db)):
    if body.consent_version != T.CONSENT_TEXT["version"]:
        raise HTTPException(status.HTTP_409_CONFLICT, "Consent text has changed; please review it again")
    service.record_consent(db, s, body.granted, body.audio_retention, body.consent_version)
    if not body.granted:
        return {"consent_status": s.consent_status}
    return {"consent_status": s.consent_status, "retention_expiry": s.retention_expiry.isoformat(),
            "opening": service.opening_message(db, s)}


@router.get("/sessions/{session_id}")
def get_session(s: IntakeSession = Depends(patient_session), db: Session = Depends(get_db)):
    out = session_out(s)
    out["clinic"] = {"id": s.clinic.id, "name": s.clinic.name, "city": s.clinic.city} if s.clinic else None
    out["responses"] = [response_out(r) for r in s.responses]
    out["callbacks"] = [{"id": c.id, "kind": c.kind, "preferred_time": c.preferred_time, "status": c.status,
                         "created_at": c.created_at.isoformat()} for c in s.callbacks]
    latest = next((x for x in reversed(s.summaries) if x.review_status == "accepted"), None)
    out["review"] = {"status": s.summaries[-1].review_status if s.summaries else None,
                     "reviewed_at": latest.reviewed_at.isoformat() if latest and latest.reviewed_at else None}
    unread = [r for r in s.responses if r.read_by_patient_at is None]
    if unread:
        for r in unread:
            r.read_by_patient_at = utcnow()
        db.commit()
    return out


@router.post("/sessions/{session_id}/turns/text")
def text_turn(body: TextTurnIn, s: IntakeSession = Depends(patient_session), db: Session = Depends(get_db)):
    require_consent(s)
    if s.stage == "done":
        raise HTTPException(status.HTTP_409_CONFLICT, "Session already completed")
    return service.process_patient_turn(db, s, body.text.strip(), source="text")


@router.post("/sessions/{session_id}/turns/audio")
async def audio_turn(audio: UploadFile = File(...), language_hint: str | None = Form(default=None),
                     s: IntakeSession = Depends(patient_session), db: Session = Depends(get_db)):
    """HTTPS upload path for recorded clips (PRD §7 fallback transport)."""
    require_consent(s)
    if not asr.available():
        metrics.inc("fallback.voice_unavailable")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Voice recognition is not available on this server — please type your message instead.")
    data = await audio.read()
    if not data or len(data) > MAX_AUDIO_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Audio clip empty or too large")
    try:
        return await run_in_threadpool(voice.process_voice_utterance, db, s, data, language_hint)
    except voice.ASRFailure:
        raise HTTPException(422,
                            "Sorry, the recording could not be processed — please try again or type your message.")


@router.post("/sessions/{session_id}/rtc/offer")
async def rtc_offer(body: RtcOfferIn, s: IntakeSession = Depends(patient_session)):
    """Live voice over WebRTC (PRD §7 audio transport). Returns the SDP answer; turn results arrive on the
    client's 'events' data channel."""
    require_consent(s)
    if s.stage == "done":
        raise HTTPException(status.HTTP_409_CONFLICT, "Session already completed")
    if not rtc.available():
        metrics.inc("fallback.rtc_unavailable")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Live voice is not available on this server.")
    if not asr.available():
        metrics.inc("fallback.voice_unavailable")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE,
                            "Voice recognition is not available on this server — please type your message instead.")
    return await rtc.manager.handle_offer(s.id, s.language, body.sdp, body.type)


@router.post("/sessions/{session_id}/rtc/close")
async def rtc_close(s: IntakeSession = Depends(patient_session)):
    await rtc.manager.close(s.id)
    return {"closed": True}


@router.post("/sessions/{session_id}/fields/{field_id}")
def update_field(field_id: str, body: FieldActionIn, s: IntakeSession = Depends(patient_session),
                 db: Session = Depends(get_db)):
    require_consent(s)
    f = db.get(IntakeField, field_id)
    if f is None or f.session_id != s.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Field not found")
    if body.action == "correct" and not (body.value or "").strip():
        raise HTTPException(422, "A corrected value is required")
    service.patient_update_field(db, s, f, body.action, (body.value or "").strip() or None)
    return field_out(f, s.language)


@router.post("/sessions/{session_id}/fields", status_code=201)
def add_field(body: AddFieldIn, s: IntakeSession = Depends(patient_session), db: Session = Depends(get_db)):
    require_consent(s)
    return field_out(service.patient_add_field(db, s, body.field_name, body.value.strip()), s.language)


@router.post("/sessions/{session_id}/complete")
def complete(s: IntakeSession = Depends(patient_session), db: Session = Depends(get_db)):
    require_consent(s)
    summ = service.complete_session(db, s)
    out = summary_out(summ)
    return {"status": s.status, "summary": {"version": out["version"], "content": out["content"]}}


@router.post("/sessions/{session_id}/safety-events/{event_id}/outcome")
def safety_outcome(event_id: str, body: SafetyOutcomeIn, s: IntakeSession = Depends(patient_session),
                   db: Session = Depends(get_db)):
    ev = db.get(SafetyEvent, event_id)
    if ev is None or ev.session_id != s.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Event not found")
    ev.escalation_outcome = body.outcome
    audit(db, f"user:{s.patient_user_id}", "patient", "safety.outcome", "safety_event", ev.id,
          {"outcome": body.outcome, "rule_id": ev.rule_id}, clinic_id=s.clinic_id)
    db.commit()
    return {"ok": True}


@router.post("/sessions/{session_id}/feedback", status_code=201)
def feedback(body: FeedbackIn, s: IntakeSession = Depends(patient_session), db: Session = Depends(get_db)):
    fb = service.add_feedback(db, s, "patient", body.category, body.message, body.target_id)
    return {"id": fb.id, "status": fb.status}


@router.post("/sessions/{session_id}/callback", status_code=201)
def callback(body: CallbackIn, s: IntakeSession = Depends(patient_session), db: Session = Depends(get_db)):
    require_consent(s)
    cb = service.request_callback(db, s, body.kind, body.preferred_time, body.contact)
    return {"id": cb.id, "status": cb.status}


@router.post("/sessions/{session_id}/withdraw")
def withdraw(s: IntakeSession = Depends(patient_session), db: Session = Depends(get_db)):
    """Withdraw consent and delete everything recorded in this session."""
    rtc.manager.close_threadsafe(s.id)
    service.delete_session(db, s, f"user:{s.patient_user_id}", "patient", "consent_withdrawn")
    return {"deleted": True}
