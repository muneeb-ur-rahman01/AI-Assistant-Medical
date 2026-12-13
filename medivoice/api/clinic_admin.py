"""Clinic administration: profile, staff accounts and clinic-scoped audit log (clinic_admin role).

Profile and staff management are available while the clinic is pending so it can get ready; patient records are
not (see `clinic_staff`). Every query is filtered by the administrator's own clinic.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from ..audit import audit
from ..auth import roles as R
from ..auth import sessions as auth_sessions
from ..auth.accounts import AccountError, create_user
from ..db import get_db
from ..models import AuditEvent, Clinic, User
from ..schemas import ClinicProfileIn, StaffCreateIn, UserStatusIn
from ..security import Principal, require_roles
from .staff import audit_row

router = APIRouter(prefix="/api/v1/clinic", tags=["clinic-admin"])
clinic_admin = require_roles(R.CLINIC_ADMIN)


def clinic_out(c: Clinic) -> dict:
    return {"id": c.id, "name": c.name, "city": c.city, "address": c.address, "phone": c.phone, "email": c.email,
            "description": c.description, "languages": c.languages, "status": c.status,
            "retention_days": (c.settings or {}).get("retention_days"),
            "created_at": c.created_at.isoformat(), "reviewed_at": c.reviewed_at.isoformat() if c.reviewed_at else None,
            "review_note": c.review_note}


def user_out(u: User) -> dict:
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "role": u.role,
            "role_label": R.LABELS.get(u.role, u.role), "status": u.status, "clinic_id": u.clinic_id,
            "clinic_name": u.clinic.name if u.clinic else None, "must_change_password": u.must_change_password,
            "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None,
            "created_at": u.created_at.isoformat()}


def _clinic(db: Session, p: Principal) -> Clinic:
    c = db.get(Clinic, p.clinic_id)
    if c is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Clinic not found")
    return c


@router.get("/profile")
def get_profile(db: Session = Depends(get_db), p: Principal = Depends(clinic_admin)):
    return clinic_out(_clinic(db, p))


@router.put("/profile")
def put_profile(body: ClinicProfileIn, db: Session = Depends(get_db), p: Principal = Depends(clinic_admin)):
    c = _clinic(db, p)
    data = body.model_dump(exclude_none=True)
    retention = data.pop("retention_days", None)
    for k, v in data.items():
        setattr(c, k, v.strip() if isinstance(v, str) else v)
    if retention is not None:
        c.settings = {**(c.settings or {}), "retention_days": retention}
    audit(db, p.actor, p.role, "clinic.profile_updated", "clinic", c.id,
          {"keys": sorted(data) + (["retention_days"] if retention is not None else [])}, clinic_id=c.id)
    db.commit()
    return clinic_out(c)


@router.get("/staff")
def list_staff(db: Session = Depends(get_db), p: Principal = Depends(clinic_admin)):
    rows = db.query(User).filter(User.clinic_id == p.clinic_id).order_by(User.created_at).all()
    return [user_out(u) for u in rows]


@router.post("/staff", status_code=201)
def add_staff(body: StaffCreateIn, db: Session = Depends(get_db), p: Principal = Depends(clinic_admin)):
    try:
        u = create_user(db, email=body.email, password=body.temporary_password, full_name=body.full_name,
                        role=body.role, clinic_id=p.clinic_id, must_change_password=True, created_by=p.user_id)
    except AccountError as exc:
        db.rollback()
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc))
    audit(db, p.actor, p.role, "staff.created", "user", u.id, {"role": u.role}, clinic_id=p.clinic_id)
    db.commit()
    return user_out(u)


@router.patch("/staff/{user_id}")
def set_staff_status(user_id: str, body: UserStatusIn, db: Session = Depends(get_db),
                     p: Principal = Depends(clinic_admin)):
    u = db.get(User, user_id)
    if u is None or u.clinic_id != p.clinic_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    if u.id == p.user_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "You cannot change your own account status")
    u.status = body.status
    revoked = auth_sessions.revoke_all(db, u.id) if body.status == "disabled" else 0
    audit(db, p.actor, p.role, f"staff.{'disabled' if body.status == 'disabled' else 'enabled'}", "user", u.id,
          {"sessions_revoked": revoked}, clinic_id=p.clinic_id)
    db.commit()
    return user_out(u)


@router.get("/audit")
def clinic_audit(limit: int = Query(default=200, le=1000), db: Session = Depends(get_db),
                 p: Principal = Depends(require_roles(R.CLINIC_ADMIN))):
    rows = (db.query(AuditEvent).filter(AuditEvent.clinic_id == p.clinic_id)
            .order_by(AuditEvent.id.desc()).limit(limit).all())
    return [audit_row(e) for e in rows]
