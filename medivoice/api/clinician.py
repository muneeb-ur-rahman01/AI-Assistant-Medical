"""Clinic workspace API: records of the signed-in user's clinic only (PRD §5 clinician journey, FR-07/08/11).

Tenant isolation: every query is filtered by the caller's clinic, and single-record access goes through
`clinic_session`, which returns 404 for records sent to any other clinic. Clinical review actions (field edits,
summary versions, accept/reject) require the clinician role; clinic administrators can read records and respond.
"""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from ..audit import audit
from ..auth import roles as R
from ..conversation import service
from ..db import get_db
from ..models import CallbackRequest, ClinicResponse, IntakeField, IntakeSession, Summary, utcnow
from ..schemas import CallbackStatusIn, ClinicianFieldEditIn, ClinicResponseIn, SummaryEditIn, SummaryReviewIn
from ..security import Principal, clinic_session, clinic_staff
from .serializers import field_out, record_row, response_out, session_out, summary_out

router = APIRouter(prefix="/api/v1/clinician", tags=["clinic"])
any_staff = clinic_staff(R.CLINICIAN, R.CLINIC_ADMIN)
clinician_only = clinic_staff(R.CLINICIAN)


def _scoped(db: Session, p: Principal):
    return db.query(IntakeSession).filter(IntakeSession.clinic_id == p.clinic_id,
                                          IntakeSession.consent_status == "granted")


@router.get("/overview")
def overview(db: Session = Depends(get_db), p: Principal = Depends(any_staff)):
    rows = _scoped(db, p).all()
    week_ago = utcnow() - timedelta(days=7)
    from ..models import as_utc

    def latest_status(s):
        return s.summaries[-1].review_status if s.summaries else None

    awaiting = [s for s in rows if s.stage == "done" and latest_status(s) in ("draft", "edited")]
    return {
        "total_records": len(rows),
        "new_this_week": sum(1 for s in rows if as_utc(s.created_at) >= week_ago),
        "in_progress": sum(1 for s in rows if s.stage in ("intake", "review")),
        "awaiting_review": len(awaiting),
        "escalated": sum(1 for s in rows if s.status == "escalated"),
        "reviewed": sum(1 for s in rows if latest_status(s) == "accepted"),
        "open_callbacks": sum(1 for s in rows for c in s.callbacks if c.status in ("requested", "scheduled")),
        "recent": [record_row(s, include_patient=True)
                   for s in sorted(rows, key=lambda x: x.updated_at, reverse=True)[:8]],
    }


@router.get("/sessions")
def list_sessions(status_filter: str | None = Query(default=None, alias="status"), q: str | None = None,
                  db: Session = Depends(get_db), p: Principal = Depends(any_staff)):
    query = _scoped(db, p)
    if status_filter == "awaiting_review":
        rows = [s for s in query.all() if s.stage == "done" and s.summaries and
                s.summaries[-1].review_status in ("draft", "edited")]
    else:
        if status_filter:
            query = query.filter(IntakeSession.status == status_filter)
        rows = query.order_by(IntakeSession.updated_at.desc()).limit(500).all()
    out = [record_row(s, include_patient=True) for s in rows]
    if q:
        ql = q.lower()
        out = [r for r in out if ql in (r.get("patient") or {}).get("name", "").lower()
               or ql in (r["chief_complaint"] or "").lower() or ql in r["id"]]
    audit(db, p.actor, p.role, "sessions.listed", "session", None, {"count": len(out)}, commit=True,
          clinic_id=p.clinic_id)
    return out


@router.get("/sessions/{session_id}")
def get_session(s: IntakeSession = Depends(clinic_session), db: Session = Depends(get_db),
                p: Principal = Depends(any_staff)):
    audit(db, p.actor, p.role, "session.viewed", "session", s.id, commit=True, clinic_id=p.clinic_id)
    out = session_out(s, staff=True)
    out["patient"] = ({"id": s.patient.id, "name": s.patient.full_name, "email": s.patient.email,
                       "phone": s.patient.phone, "preferred_language": s.patient.preferred_language}
                      if s.patient else None)
    out["responses"] = [response_out(r) for r in s.responses]
    out["can_review"] = p.role == R.CLINICIAN
    return out


@router.patch("/sessions/{session_id}/fields/{field_id}")
def edit_field(field_id: str, body: ClinicianFieldEditIn, s: IntakeSession = Depends(clinic_session),
               db: Session = Depends(get_db), p: Principal = Depends(clinician_only)):
    f = db.get(IntakeField, field_id)
    if f is None or f.session_id != s.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Field not found")
    f.history = (f.history or []) + [{"value": f.value, "status": f.status, "replaced_at": utcnow().isoformat(),
                                      "by": p.name, "note": body.note}]
    f.value = body.value if body.status == "captured" else None
    f.status = body.status
    f.extractor = "clinician"
    f.reviewed_by_clinician = True
    f.confidence = 1.0
    audit(db, p.actor, p.role, "field.edited", "intake_field", f.id, {"field": f.field_name}, clinic_id=p.clinic_id)
    db.commit()
    return field_out(f, staff=True)


@router.post("/sessions/{session_id}/fields/{field_id}/reviewed")
def mark_field_reviewed(field_id: str, s: IntakeSession = Depends(clinic_session), db: Session = Depends(get_db),
                        p: Principal = Depends(clinician_only)):
    f = db.get(IntakeField, field_id)
    if f is None or f.session_id != s.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Field not found")
    f.reviewed_by_clinician = True
    audit(db, p.actor, p.role, "field.reviewed", "intake_field", f.id, {"field": f.field_name},
          clinic_id=p.clinic_id)
    db.commit()
    return field_out(f, staff=True)


@router.post("/sessions/{session_id}/summaries", status_code=201)
def edit_summary(body: SummaryEditIn, s: IntakeSession = Depends(clinic_session), db: Session = Depends(get_db),
                 p: Principal = Depends(clinician_only)):
    """Create a new summary version (from edited fields and/or edited narrative/notes)."""
    if body.regenerate_from_fields or not s.summaries:
        new = service.generate_summary(db, s, author=p.name, change_note=body.change_note)
        base_content = dict(new.content)
    else:
        prev = s.summaries[-1]
        base_content = dict(prev.content)
        new = Summary(session_id=s.id, version=prev.version + 1, content={}, author=p.name,
                      versions=prev.versions, change_note=body.change_note)
        s.summaries.append(new)
    if body.narrative is not None:
        base_content["narrative"] = body.narrative
        base_content["narrative_origin"] = f"clinician_edited:{p.name}"
    if body.clinician_notes is not None:
        base_content["clinician_notes"] = {"text": body.clinician_notes, "author": p.name,
                                           "at": utcnow().isoformat()}
    new.content = base_content
    new.review_status = "edited"
    audit(db, p.actor, p.role, "summary.edited", "summary", None, {"version": new.version}, clinic_id=p.clinic_id)
    db.commit()
    return summary_out(new)


@router.post("/sessions/{session_id}/summaries/{version}/review")
def review_summary(version: int, body: SummaryReviewIn, s: IntakeSession = Depends(clinic_session),
                   db: Session = Depends(get_db), p: Principal = Depends(clinician_only)):
    summ = next((x for x in s.summaries if x.version == version), None)
    if summ is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Summary version not found")
    if summ.version != s.summaries[-1].version:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only the latest summary version can be reviewed")
    summ.review_status = "accepted" if body.decision == "accept" else "rejected"
    summ.reviewer = p.name
    summ.reviewed_at = utcnow()
    summ.clinical_assessment = body.clinical_assessment
    if body.decision == "accept":
        for f in s.fields:
            if f.status != "removed":
                f.reviewed_by_clinician = True
        s.status = "reviewed"
    audit(db, p.actor, p.role, f"summary.{summ.review_status}", "summary", summ.id,
          {"version": summ.version, "reason_given": bool(body.reason)}, clinic_id=p.clinic_id)
    db.commit()
    return summary_out(summ)


@router.post("/sessions/{session_id}/responses", status_code=201)
def respond(body: ClinicResponseIn, s: IntakeSession = Depends(clinic_session), db: Session = Depends(get_db),
            p: Principal = Depends(any_staff)):
    """Send a message to the patient. Only the clinic the patient chose can reach this endpoint for the record."""
    r = ClinicResponse(session_id=s.id, clinic_id=p.clinic_id, author_user_id=p.user_id, author_name=p.name,
                       kind=body.kind, message=body.message.strip(), appointment_at=body.appointment_at)
    s.responses.append(r)
    audit(db, p.actor, p.role, "response.sent", "session", s.id, {"kind": body.kind}, clinic_id=p.clinic_id)
    db.commit()
    return response_out(r)


@router.patch("/sessions/{session_id}/callbacks/{callback_id}")
def update_callback(callback_id: str, body: CallbackStatusIn, s: IntakeSession = Depends(clinic_session),
                    db: Session = Depends(get_db), p: Principal = Depends(any_staff)):
    cb = db.get(CallbackRequest, callback_id)
    if cb is None or cb.session_id != s.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Callback request not found")
    cb.status = body.status
    audit(db, p.actor, p.role, "callback.updated", "callback", cb.id, {"status": body.status},
          clinic_id=p.clinic_id)
    db.commit()
    return {"id": cb.id, "status": cb.status}


@router.get("/sessions/{session_id}/export")
def export_handoff(s: IntakeSession = Depends(clinic_session), db: Session = Depends(get_db),
                   p: Principal = Depends(any_staff)):
    """Secure export of an accepted summary (FR-11). FHIR-R4-shaped Composition for clinic-system import."""
    accepted = [x for x in s.summaries if x.review_status == "accepted"]
    if not accepted:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only clinician-accepted summaries can be exported")
    summ = accepted[-1]
    c = summ.content
    audit(db, p.actor, p.role, "summary.exported", "summary", summ.id, {"version": summ.version}, commit=True,
          clinic_id=p.clinic_id)
    return {
        "resourceType": "Bundle", "type": "document",
        "entry": [{"resource": {
            "resourceType": "Composition", "status": "final", "date": summ.reviewed_at.isoformat(),
            "title": "MediVoice patient intake summary",
            "subject": {"identifier": {"value": s.patient_ref or f"medivoice-patient:{s.patient_user_id}"}},
            "author": [{"display": summ.reviewer}, {"display": "MediVoice AI (draft generation)"}],
            "custodian": {"display": s.clinic.name if s.clinic else None},
            "section": [
                {"title": "Patient-reported summary", "text": {"status": "generated", "div": c.get("narrative")}},
                {"title": "Clinical assessment (clinician)", "text": {"status": "additional",
                                                                      "div": summ.clinical_assessment}},
                {"title": "Unknowns", "entry": c.get("unknowns", [])},
                {"title": "Unresolved questions", "entry": c.get("unresolved_questions", [])},
                {"title": "Safety events", "entry": c.get("safety_events", [])},
            ],
        }}],
        "meta": {"medivoice_summary_version": summ.version, "versions": summ.versions},
    }
