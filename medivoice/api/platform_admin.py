"""Platform administration: clinic verification and account management (platform_admin role).

Platform administrators manage tenants and accounts but cannot read patient records.
"""
from __future__ import annotations

from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..audit import audit
from ..auth import roles as R
from ..auth import sessions as auth_sessions
from ..db import get_db
from ..models import Clinic, IntakeSession, User, utcnow
from ..schemas import ClinicDecisionIn, UserStatusIn
from ..security import Principal, require_roles
from .clinic_admin import clinic_out, user_out

router = APIRouter(prefix="/api/v1/admin", tags=["platform-admin"])
platform_admin = require_roles(R.PLATFORM_ADMIN)

# decision -> (allowed current statuses, new status)
TRANSITIONS = {
    "approve": ({"pending", "rejected"}, "approved"),
    "reject": ({"pending"}, "rejected"),
    "suspend": ({"approved"}, "suspended"),
    "reinstate": ({"suspended"}, "approved"),
}


@router.get("/overview")
def overview(db: Session = Depends(get_db), p: Principal = Depends(require_roles(R.PLATFORM_ADMIN, R.AUDITOR))):
    clinics = dict(db.query(Clinic.status, func.count()).group_by(Clinic.status).all())
    users = dict(db.query(User.role, func.count()).group_by(User.role).all())
    week_ago = utcnow() - timedelta(days=7)
    return {
        "clinics_by_status": clinics,
        "users_by_role": users,
        "consultations_total": db.query(IntakeSession).count(),
        "consultations_this_week": db.query(IntakeSession).filter(IntakeSession.created_at >= week_ago).count(),
        "escalations_total": db.query(IntakeSession).filter(IntakeSession.status == "escalated").count(),
    }


@router.get("/clinics")
def list_clinics(status_filter: str | None = Query(default=None, alias="status"), db: Session = Depends(get_db),
                 p: Principal = Depends(platform_admin)):
    q = db.query(Clinic)
    if status_filter:
        q = q.filter(Clinic.status == status_filter)
    rows = q.order_by(Clinic.created_at.desc()).all()
    counts = dict(db.query(IntakeSession.clinic_id, func.count()).group_by(IntakeSession.clinic_id).all())
    staff = dict(db.query(User.clinic_id, func.count()).filter(User.clinic_id.is_not(None))
                 .group_by(User.clinic_id).all())
    return [{**clinic_out(c), "consultations": counts.get(c.id, 0), "staff_count": staff.get(c.id, 0)}
            for c in rows]


@router.post("/clinics/{clinic_id}/{decision}")
def decide_clinic(clinic_id: str, decision: str, body: ClinicDecisionIn | None = None,
                  db: Session = Depends(get_db), p: Principal = Depends(platform_admin)):
    if decision not in TRANSITIONS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown action")
    c = db.get(Clinic, clinic_id)
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Clinic not found")
    allowed, new_status = TRANSITIONS[decision]
    if c.status not in allowed:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Cannot {decision} a clinic that is {c.status}")
    c.status = new_status
    c.reviewed_at = utcnow()
    c.reviewed_by = p.user_id
    c.review_note = body.note if body else None
    audit(db, p.actor, p.role, f"clinic.{new_status}", "clinic", c.id, {"decision": decision}, clinic_id=c.id)
    db.commit()
    return clinic_out(c)


@router.get("/users")
def list_users(role: str | None = None, q: str | None = None, db: Session = Depends(get_db),
               p: Principal = Depends(platform_admin)):
    query = db.query(User)
    if role:
        query = query.filter(User.role == role)
    rows = query.order_by(User.created_at.desc()).limit(1000).all()
    out = [user_out(u) for u in rows]
    if q:
        ql = q.lower()
        out = [u for u in out if ql in u["email"] or ql in (u["full_name"] or "").lower()]
    return out


@router.patch("/users/{user_id}")
def set_user_status(user_id: str, body: UserStatusIn, db: Session = Depends(get_db),
                    p: Principal = Depends(platform_admin)):
    u = db.get(User, user_id)
    if u is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if u.id == p.user_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot change your own account status")
    u.status = body.status
    revoked = auth_sessions.revoke_all(db, u.id) if body.status == "disabled" else 0
    audit(db, p.actor, p.role, f"user.{'disabled' if body.status == 'disabled' else 'enabled'}", "user", u.id,
          {"sessions_revoked": revoked}, clinic_id=u.clinic_id)
    db.commit()
    return user_out(u)
