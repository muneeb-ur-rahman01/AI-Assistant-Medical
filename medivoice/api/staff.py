"""Platform-level APIs: clinical safety reviewer, auditor and platform operations (PRD §4 roles).

None of these endpoints return patient records: platform roles have no PHI access.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..audit import audit
from ..auth import roles as R
from ..conversation import service
from ..db import get_db
from ..models import AuditEvent, Feedback, KnowledgeSource, utcnow
from ..rag.service import rag_service
from ..rag.sources import sync_sources
from ..safety import engine as safety
from ..schemas import SafetyEvalIn
from ..security import Principal, require_roles

router = APIRouter(prefix="/api/v1", tags=["staff"])
admin = require_roles(R.PLATFORM_ADMIN)
reviewer = require_roles(R.SAFETY_REVIEWER)
auditor = require_roles(R.AUDITOR, R.PLATFORM_ADMIN)


# ------------------------------------------------------------------------- platform operations
@router.post("/admin/retention/purge")
def purge(db: Session = Depends(get_db), who: Principal = Depends(admin)):
    return {"deleted_sessions": service.purge_expired(db, who.actor, who.role)}


@router.get("/admin/feedback")
def list_feedback(db: Session = Depends(get_db), who: Principal = Depends(reviewer)):
    rows = db.query(Feedback).order_by(Feedback.created_at.desc()).limit(200).all()
    audit(db, who.actor, who.role, "feedback.listed", commit=True)
    return [{"id": f.id, "session_id": f.session_id, "category": f.category, "message": f.message,
             "status": f.status, "created_at": f.created_at.isoformat()} for f in rows]


@router.get("/admin/metrics")
def ops_metrics(db: Session = Depends(get_db), who: Principal = Depends(auditor)):
    """Latency / reliability snapshot (PRD §11). Counts and timings only — no PHI."""
    from datetime import timedelta

    from ..config import load_yaml
    from ..models import IntakeSession
    from ..observability import metrics

    idle_cutoff = utcnow() - timedelta(hours=1)
    by_status = dict(db.query(IntakeSession.status, func.count()).group_by(IntakeSession.status).all())
    abandoned = db.query(IntakeSession).filter(IntakeSession.consent_status == "granted",
                                               IntakeSession.stage.in_(["intake", "review"]),
                                               IntakeSession.updated_at < idle_cutoff).count()
    snap = metrics.snapshot()
    p95 = (snap["timers"].get("turn.total.text") or {}).get("p95_ms")
    limit = load_yaml("release_thresholds.yaml")["latency"]["max_turn_p95_ms"]
    return {**snap, "sessions_by_status": by_status, "abandoned_sessions_idle_1h": abandoned,
            "latency_gate": {"turn_p95_ms": p95, "limit": limit,
                             "status": "not_set" if limit is None else ("pass" if p95 is not None and p95 <= limit
                                                                        else "fail")}}


# ------------------------------------------------------------------------- clinical safety reviewer
@router.get("/safety/rules")
def get_rules(who: Principal = Depends(require_roles(R.SAFETY_REVIEWER, R.CLINICIAN, R.PLATFORM_ADMIN))):
    r = safety.load_rules()
    return {k: v for k, v in r.items() if not k.startswith("_")}


@router.post("/safety/evaluate")
def evaluate_texts(body: SafetyEvalIn, who: Principal = Depends(reviewer)):
    """Run the deterministic engine against reviewer-supplied phrases (scenario testing)."""
    out = []
    for t in body.texts or []:
        r = safety.evaluate(t)
        out.append({"text": t, "ruleset_version": r.ruleset_version,
                    "matches": [m.__dict__ for m in r.matches]})
    return out


@router.post("/safety/test-suite")
def run_test_suite(db: Session = Depends(get_db), who: Principal = Depends(reviewer)):
    from ..evaluation.safety_eval import run_suite

    report = run_suite()
    audit(db, who.actor, who.role, "safety.test_suite_run", None, None,
          {"ruleset": report["ruleset_version"], "passed": report["release_gate_passed"]}, commit=True)
    return report


@router.get("/knowledge/sources")
def list_sources(db: Session = Depends(get_db), who: Principal = Depends(
        require_roles(R.SAFETY_REVIEWER, R.PLATFORM_ADMIN, R.CLINICIAN))):
    return [{"source_id": s.id, "title": s.title, "publisher": s.publisher, "url": s.url,
             "review_date": s.review_date, "jurisdiction": s.jurisdiction, "license": s.license,
             "language": s.language, "approval_status": s.approval_status, "approved_by": s.approved_by,
             "approved_at": s.approved_at.isoformat() if s.approved_at else None, "content_hash": s.content_hash}
            for s in db.query(KnowledgeSource).order_by(KnowledgeSource.id).all()]


@router.post("/knowledge/sync")
def sync(db: Session = Depends(get_db), who: Principal = Depends(reviewer)):
    report = sync_sources(db)
    version = rag_service.rebuild(db)
    audit(db, who.actor, who.role, "knowledge.synced", None, None, {**report, "index_version": version}, commit=True)
    return {**report, "index_version": version}


@router.post("/knowledge/sources/{source_id}/{decision}")
def decide_source(source_id: str, decision: str, db: Session = Depends(get_db), who: Principal = Depends(reviewer)):
    if decision not in ("approve", "revoke"):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown action")
    src = db.get(KnowledgeSource, source_id)
    if src is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Source not found")
    src.approval_status = "approved" if decision == "approve" else "revoked"
    src.approved_by = who.name if decision == "approve" else None
    src.approved_at = utcnow() if decision == "approve" else None
    db.commit()
    version = rag_service.rebuild(db)
    audit(db, who.actor, who.role, f"knowledge.{decision}d", "knowledge_source", source_id,
          {"content_hash": src.content_hash, "index_version": version}, commit=True)
    return {"source_id": source_id, "approval_status": src.approval_status, "index_version": version}


# ------------------------------------------------------------------------- auditor
@router.get("/audit/events")
def audit_events(limit: int = Query(default=200, le=1000), action: str | None = None,
                 db: Session = Depends(get_db), who: Principal = Depends(auditor)):
    q = db.query(AuditEvent)
    if action:
        q = q.filter(AuditEvent.action == action)
    rows = q.order_by(AuditEvent.id.desc()).limit(limit).all()
    audit(db, who.actor, who.role, "audit.viewed", None, None, {"count": len(rows)}, commit=True)
    return [audit_row(e) for e in rows]


def audit_row(e: AuditEvent) -> dict:
    return {"id": e.id, "ts": e.ts.isoformat(), "actor": e.actor, "role": e.role, "action": e.action,
            "resource_type": e.resource_type, "resource_id": e.resource_id, "clinic_id": e.clinic_id,
            "details": e.details}
