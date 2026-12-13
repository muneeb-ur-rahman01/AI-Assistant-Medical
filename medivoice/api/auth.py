"""Registration, login/logout, current user, password change, clinic directory."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from ..audit import audit
from ..auth import roles as R
from ..auth import sessions as auth_sessions
from ..auth.accounts import AccountError, change_password, login, register_clinic, register_patient
from ..config import get_settings
from ..db import get_db
from ..models import AuthSession, Clinic, User
from ..schemas import ChangePasswordIn, LoginIn, RegisterClinicIn, RegisterPatientIn
from ..security import COOKIE_NAME, Principal, authenticated, optional_principal

router = APIRouter(prefix="/api/v1", tags=["auth"])


def clinic_public(c: Clinic) -> dict:
    return {"id": c.id, "name": c.name, "city": c.city, "address": c.address, "phone": c.phone,
            "description": c.description, "languages": c.languages}


def me_payload(user: User, csrf: str | None) -> dict:
    clinic = user.clinic
    return {
        "id": user.id, "email": user.email, "full_name": user.full_name, "role": user.role,
        "role_label": R.LABELS.get(user.role, user.role), "permissions": sorted(R.permissions(user.role)),
        "preferred_language": user.preferred_language, "must_change_password": user.must_change_password,
        "clinic": {"id": clinic.id, "name": clinic.name, "status": clinic.status} if clinic else None,
        "csrf_token": csrf,
    }


def _bad(exc: AccountError, code: int = status.HTTP_400_BAD_REQUEST):
    return HTTPException(code, str(exc))


@router.post("/auth/register/patient", status_code=201)
def register_patient_ep(body: RegisterPatientIn, db: Session = Depends(get_db)):
    if not body.accept_terms:
        raise HTTPException(400, "Please accept the terms and privacy notice.")
    try:
        user = register_patient(db, email=body.email, password=body.password, full_name=body.full_name,
                                phone=body.phone, preferred_language=body.preferred_language)
    except AccountError as exc:
        db.rollback()
        raise _bad(exc)
    return {"id": user.id, "email": user.email, "role": user.role}


@router.post("/auth/register/clinic", status_code=201)
def register_clinic_ep(body: RegisterClinicIn, db: Session = Depends(get_db)):
    if not body.accept_terms:
        raise HTTPException(400, "Please accept the terms and data-processing agreement.")
    try:
        clinic, user = register_clinic(db, clinic=body.clinic.model_dump(), admin=body.admin.model_dump())
    except AccountError as exc:
        db.rollback()
        raise _bad(exc)
    return {"clinic_id": clinic.id, "clinic_status": clinic.status, "admin_email": user.email,
            "message": "Your clinic has been registered and is awaiting verification by the MediVoice team. "
                       "You can sign in now; patients will be able to choose your clinic once it is approved."}


@router.post("/auth/login")
def login_ep(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    client = request.client.host if request.client else "unknown"
    if not auth_sessions.login_throttle.allow(client):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many sign-in attempts. Please wait a few minutes.")
    try:
        user, token, csrf = login(db, body.email, body.password)
    except AccountError as exc:
        raise _bad(exc, status.HTTP_401_UNAUTHORIZED)
    payload = me_payload(user, csrf)
    if body.mode == "bearer":
        payload["access_token"] = token
        payload["token_type"] = "bearer"
    else:
        response.set_cookie(COOKIE_NAME, token, httponly=True, samesite="strict", path="/",
                            secure=get_settings().is_production,
                            max_age=int(auth_sessions.ABSOLUTE_TTL.total_seconds()))
    return payload


@router.post("/auth/logout")
def logout_ep(response: Response, p: Principal | None = Depends(optional_principal), db: Session = Depends(get_db)):
    if p is not None:
        row = db.get(AuthSession, p.auth_session_id)
        auth_sessions.revoke(db, row)
        audit(db, p.actor, p.role, "auth.logout", "user", p.user_id, {}, clinic_id=p.clinic_id)
        db.commit()
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"signed_out": True}


@router.get("/auth/me")
def me_ep(p: Principal = Depends(authenticated), db: Session = Depends(get_db)):
    return me_payload(db.get(User, p.user_id), p.csrf_token if p.via_cookie else None)


@router.post("/auth/change-password")
def change_password_ep(body: ChangePasswordIn, p: Principal = Depends(authenticated), db: Session = Depends(get_db)):
    try:
        change_password(db, db.get(User, p.user_id), body.current_password, body.new_password, p.auth_session_id)
    except AccountError as exc:
        raise _bad(exc)
    return {"changed": True}


@router.get("/clinics")
def clinic_directory(q: str | None = None, p: Principal = Depends(authenticated), db: Session = Depends(get_db)):
    """Approved clinics a patient can send a consultation to."""
    rows = db.query(Clinic).filter_by(status="approved").order_by(Clinic.name).all()
    if q:
        ql = q.lower()
        rows = [c for c in rows if ql in c.name.lower() or ql in c.city.lower()]
    return [clinic_public(c) for c in rows]
