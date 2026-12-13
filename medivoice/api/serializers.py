"""Response shaping. Patients see only their own session; staff views include provenance."""
from __future__ import annotations

from ..conversation.graph import display_value
from ..extraction.fields import LABELS
from ..models import ClinicResponse, IntakeField, IntakeSession, SafetyEvent, Summary, TranscriptSegment


def field_out(f: IntakeField, lang: str = "en", staff: bool = False) -> dict:
    d = {
        "id": f.id, "field_name": f.field_name, "label": LABELS.get(lang, LABELS["en"]).get(f.field_name, f.field_name),
        "value": f.value, "display_value": display_value(f.value, lang) if f.value else None, "status": f.status, "confidence": round(f.confidence, 2),
        "uncertain": f.confidence < 0.7 and not f.confirmed_by_user, "confirmed_by_user": f.confirmed_by_user,
        "reviewed_by_clinician": f.reviewed_by_clinician, "patient_reported": f.patient_reported,
        "source": f.extractor, "transcript_spans": f.transcript_span_ids,
    }
    if staff:
        d["evidence"] = f.evidence
        d["history"] = f.history
        d["updated_at"] = f.updated_at.isoformat() if f.updated_at else None
    return d


def segment_out(seg: TranscriptSegment, staff: bool = False) -> dict:
    d = {"id": seg.id, "seq": seg.seq, "speaker": seg.speaker, "text": seg.original_text, "language": seg.language,
         "source": seg.source, "citations": seg.citations, "created_at": seg.created_at.isoformat()}
    if staff:
        d.update({"normalized_text": seg.normalized_text, "asr_confidence": seg.asr_confidence,
                  "start_ms": seg.start_ms, "end_ms": seg.end_ms, "has_audio": bool(seg.audio_ref),
                  "meta": seg.meta, "ai_generated": seg.speaker == "assistant"})
    return d


def safety_out(e: SafetyEvent) -> dict:
    return {"id": e.id, "rule_id": e.rule_id, "rule_version": e.rule_version, "severity": e.severity,
            "action": e.user_facing_action, "negated": e.negated, "matched_indicators": e.matched_indicators,
            "outcome": e.escalation_outcome, "segment_id": e.segment_id, "created_at": e.created_at.isoformat()}


def summary_out(s: Summary) -> dict:
    return {"id": s.id, "version": s.version, "author": s.author, "generated_at": s.generated_at.isoformat(),
            "review_status": s.review_status, "reviewer": s.reviewer,
            "reviewed_at": s.reviewed_at.isoformat() if s.reviewed_at else None,
            "clinical_assessment": s.clinical_assessment, "change_note": s.change_note, "versions": s.versions,
            "content": s.content}


def session_out(s: IntakeSession, staff: bool = False) -> dict:
    lang = s.language
    d = {
        "id": s.id, "language": s.language, "status": s.status, "stage": s.stage,
        "consent_status": s.consent_status, "created_at": s.created_at.isoformat(),
        "retention_expiry": s.retention_expiry.isoformat() if s.retention_expiry else None,
        "messages": [segment_out(x, staff) for x in s.segments],
        "fields": [field_out(f, lang, staff) for f in s.fields if f.status != "removed"],
        "safety_events": [safety_out(e) for e in s.safety_events],
    }
    if staff:
        d["patient_ref"] = s.patient_ref
        d["consent"] = {"version": s.consent_version, "audio_retention": s.consent_audio_retention,
                        "at": s.consent_at.isoformat() if s.consent_at else None}
        d["summaries"] = [summary_out(x) for x in s.summaries]
        d["callbacks"] = [{"id": c.id, "kind": c.kind, "preferred_time": c.preferred_time, "contact": c.contact,
                           "status": c.status} for c in s.callbacks]
        d["feedback"] = [{"id": f.id, "category": f.category, "message": f.message, "role": f.reporter_role,
                          "status": f.status} for f in s.feedback]
    return d


def response_out(r: ClinicResponse) -> dict:
    return {"id": r.id, "kind": r.kind, "message": r.message, "appointment_at": r.appointment_at,
            "author_name": r.author_name, "created_at": r.created_at.isoformat(),
            "read_by_patient_at": r.read_by_patient_at.isoformat() if r.read_by_patient_at else None}


def record_row(s: IntakeSession, include_patient: bool = False) -> dict:
    """One line in a records table (patient or clinic view)."""
    latest = s.summaries[-1] if s.summaries else None
    cc = next((f.value for f in s.fields if f.field_name == "chief_complaint" and f.status == "captured"), None)
    row = {
        "id": s.id, "status": s.status, "stage": s.stage, "language": s.language,
        "consent_status": s.consent_status,
        "created_at": s.created_at.isoformat(), "updated_at": s.updated_at.isoformat(),
        "clinic": {"id": s.clinic.id, "name": s.clinic.name} if s.clinic else None,
        "chief_complaint": cc,
        "safety_flags": sorted({e.rule_id for e in s.safety_events if e.user_facing_action != "confirm"}),
        "summary_status": latest.review_status if latest else None,
        "summary_version": latest.version if latest else None,
        "responses": len(s.responses),
        "unread_responses": sum(1 for r in s.responses if r.read_by_patient_at is None),
        "open_callbacks": sum(1 for c in s.callbacks if c.status in ("requested", "scheduled")),
    }
    if include_patient and s.patient is not None:
        row["patient"] = {"id": s.patient.id, "name": s.patient.full_name}
    return row
