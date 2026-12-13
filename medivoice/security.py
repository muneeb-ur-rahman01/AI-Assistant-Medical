"""Authentication and authorization (PRD §4 roles, §10 least privilege).

Every protected endpoint declares what it needs through one of these dependencies:

* `authenticated`          – any signed-in, active user
* `require_roles(*roles)`  – role check
* `clinic_staff(*roles)`   – clinic role AND the user's clinic is approved (pending/suspended → no data access)
* `patient_session`        – the record belongs to the signed-in patient (otherwise 404, never revealing existence)
* `clinic_session`         – the record was sent to the signed-in staff member's clinic (otherwise 404)

Browser requests authenticate with an HttpOnly, SameSite=Strict cookie and must echo the per-session CSRF token
in `X-CSRF-Token` for state-changing methods. API clients may use `Authorization: Bearer <token>` (no ambient
credentials, so no CSRF exposure).
"""
from __future__ import annotations

import hmac
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Path, Request, status
from sqlalchemy.orm import Session

from .auth import roles as R
from .auth import sessions as auth_sessions
from .db import get_db
from .models import Clinic, IntakeSession, User

COOKIE_NAME = "mv_session"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
# Endpoints a user who must change their password can still reach.
PASSWORD_CHANGE_ALLOWED = {"/api/v1/auth/me", "/api/v1/auth/change-password", "/api/v1/auth/logout"}


@dataclass
class Principal:
    user_id: str
    role: str
    clinic_id: str | None
    name: str
    email: str
    auth_session_id: str
    csrf_token: str
    via_cookie: bool
    must_change_password: bool

    @property
    def actor(self) -> str:
        return f"user:{self.user_id}"  # audit identity — no names/emails in logs

    @property
    def permissions(self) -> set[str]:
        return R.permissions(self.role)


def _token_from(request: Request) -> tuple[str | None, bool]:
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header.split(" ", 1)[1].strip(), False
    return request.cookies.get(COOKIE_NAME), True


def optional_principal(request: Request, db: Session = Depends(get_db)) -> Principal | None:
    token, via_cookie = _token_from(request)
    if not token:
        return None
    row = auth_sessions.resolve(db, token)
    if row is None:
        return None
    user: User = row.user
    if user.status != "active":
        return None
    if via_cookie and request.method not in SAFE_METHODS:
        sent = request.headers.get("x-csrf-token", "")
        if not sent or not hmac.compare_digest(sent, row.csrf_token):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Missing or invalid CSRF token")
    return Principal(user.id, user.role, user.clinic_id, user.full_name, user.email, row.id, row.csrf_token,
                     via_cookie, user.must_change_password)


def authenticated(request: Request, principal: Principal | None = Depends(optional_principal)) -> Principal:
    if principal is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Please sign in")
    if principal.must_change_password and request.url.path not in PASSWORD_CHANGE_ALLOWED:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Password change required")
    return principal


def require_roles(*allowed: str):
    def dependency(p: Principal = Depends(authenticated)) -> Principal:
        if p.role not in allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have permission for this action")
        return p

    return dependency


def clinic_staff(*allowed: str):
    """Clinic role + approved clinic. Use for anything that touches patient data."""
    allowed = allowed or tuple(R.CLINIC_ROLES)

    def dependency(p: Principal = Depends(require_roles(*allowed)), db: Session = Depends(get_db)) -> Principal:
        clinic = db.get(Clinic, p.clinic_id) if p.clinic_id else None
        if clinic is None or clinic.status != "approved":
            raise HTTPException(status.HTTP_403_FORBIDDEN,
                                "Your clinic is not approved — patient records are not available")
        return p

    return dependency


def patient_session(session_id: str = Path(...), p: Principal = Depends(require_roles(R.PATIENT)),
                    db: Session = Depends(get_db)) -> IntakeSession:
    s = db.get(IntakeSession, session_id)
    if s is None or s.patient_user_id != p.user_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Record not found")
    return s


def clinic_session(session_id: str = Path(...), p: Principal = Depends(clinic_staff()),
                   db: Session = Depends(get_db)) -> IntakeSession:
    s = db.get(IntakeSession, session_id)
    if s is None or s.clinic_id != p.clinic_id or s.consent_status != "granted":
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Record not found")
    return s


def require_consent(s: IntakeSession) -> None:
    if s.consent_status != "granted":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Consent is required before processing")
