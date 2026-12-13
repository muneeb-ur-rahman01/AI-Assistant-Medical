"""Account lifecycle: registration, login, staff provisioning, bootstrap."""
from __future__ import annotations

import logging

from sqlalchemy.orm import Session

from ..audit import audit
from ..config import get_settings
from ..models import Clinic, User, utcnow
from . import roles as R
from . import sessions as auth_sessions
from .passwords import DUMMY_HASH, hash_password, password_problems, verify_password

log = logging.getLogger(__name__)


class AccountError(ValueError):
    """User-correctable problem (shown to the user)."""


def normalize_email(email: str) -> str:
    return email.strip().lower()


def create_user(db: Session, *, email: str, password: str, full_name: str, role: str, clinic_id: str | None = None,
                phone: str | None = None, preferred_language: str = "en", must_change_password: bool = False,
                created_by: str | None = None) -> User:
    if role not in R.ALL_ROLES:
        raise AccountError("Unknown role")
    if (role in R.CLINIC_ROLES) != bool(clinic_id):
        raise AccountError("Clinic roles must belong to exactly one clinic; other roles must not")
    email = normalize_email(email)
    problems = password_problems(password, email, full_name)
    if problems:
        raise AccountError(" ".join(problems))
    if db.query(User).filter_by(email=email).first():
        raise AccountError("An account with this email already exists.")
    user = User(email=email, password_hash=hash_password(password), full_name=full_name.strip(), phone=phone,
                role=role, clinic_id=clinic_id, preferred_language=preferred_language,
                must_change_password=must_change_password, created_by=created_by)
    db.add(user)
    db.flush()
    return user


def register_patient(db: Session, *, email: str, password: str, full_name: str, phone: str | None,
                     preferred_language: str) -> User:
    user = create_user(db, email=email, password=password, full_name=full_name, role=R.PATIENT, phone=phone,
                       preferred_language=preferred_language)
    audit(db, f"user:{user.id}", R.PATIENT, "account.registered", "user", user.id, {"role": R.PATIENT})
    db.commit()
    return user


def register_clinic(db: Session, *, clinic: dict, admin: dict) -> tuple[Clinic, User]:
    c = Clinic(name=clinic["name"].strip(), city=clinic["city"].strip(), address=clinic.get("address"),
               phone=clinic.get("phone"), email=clinic.get("email"), description=clinic.get("description"),
               languages=clinic.get("languages") or ["en", "ur", "ur-Latn"], status="pending",
               settings={"retention_days": get_settings().retention_days})
    db.add(c)
    db.flush()
    user = create_user(db, email=admin["email"], password=admin["password"], full_name=admin["full_name"],
                       role=R.CLINIC_ADMIN, clinic_id=c.id, phone=admin.get("phone"))
    audit(db, f"user:{user.id}", R.CLINIC_ADMIN, "clinic.registered", "clinic", c.id, {}, clinic_id=c.id)
    db.commit()
    return c, user


def login(db: Session, email: str, password: str) -> tuple[User, str, str]:
    """Returns (user, token, csrf). Raises AccountError with a deliberately generic message."""
    generic = AccountError("Invalid email or password.")
    user = db.query(User).filter_by(email=normalize_email(email)).first()
    if user is None:
        verify_password(password, DUMMY_HASH)  # constant-time-ish: no account enumeration via timing
        raise generic
    if auth_sessions.is_locked(user):
        raise AccountError("Too many failed attempts. Try again in 15 minutes.")
    if not verify_password(password, user.password_hash):
        auth_sessions.register_failure(user)
        audit(db, f"user:{user.id}", user.role, "auth.login_failed", "user", user.id, {}, clinic_id=user.clinic_id)
        db.commit()
        raise generic
    if user.status != "active":
        raise generic
    user.failed_logins = 0
    user.locked_until = None
    user.last_login_at = utcnow()
    token, row = auth_sessions.create(db, user)
    audit(db, f"user:{user.id}", user.role, "auth.login", "user", user.id, {}, clinic_id=user.clinic_id)
    db.commit()
    return user, token, row.csrf_token


def change_password(db: Session, user: User, current: str, new: str, keep_session_id: str) -> None:
    if not verify_password(current, user.password_hash):
        raise AccountError("Your current password is incorrect.")
    if current == new:
        raise AccountError("Choose a password you have not just used.")
    problems = password_problems(new, user.email, user.full_name)
    if problems:
        raise AccountError(" ".join(problems))
    user.password_hash = hash_password(new)
    user.must_change_password = False
    revoked = auth_sessions.revoke_all(db, user.id, except_id=keep_session_id)
    audit(db, f"user:{user.id}", user.role, "auth.password_changed", "user", user.id,
          {"other_sessions_revoked": revoked}, clinic_id=user.clinic_id)
    db.commit()


def bootstrap_platform_admin(db: Session) -> None:
    s = get_settings()
    if not (s.bootstrap_admin_email and s.bootstrap_admin_password):
        return
    if db.query(User).filter_by(role=R.PLATFORM_ADMIN).first():
        return
    user = create_user(db, email=s.bootstrap_admin_email, password=s.bootstrap_admin_password,
                       full_name="Platform Administrator", role=R.PLATFORM_ADMIN, must_change_password=True)
    audit(db, "system:bootstrap", "system", "account.bootstrap_admin", "user", user.id, {})
    db.commit()
    log.warning("Bootstrap platform admin created (%s) — password change is required at first login", user.email)
