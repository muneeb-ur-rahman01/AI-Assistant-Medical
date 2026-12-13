import itertools
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Isolated data dir + copy of the knowledge base, configured before any medivoice import.
_TMP = Path(tempfile.mkdtemp(prefix="medivoice-test-"))
shutil.copytree(ROOT / "data" / "knowledge", _TMP / "knowledge")
os.environ.update({
    "MEDIVOICE_ENV": "test",
    "MEDIVOICE_DATA_DIR": str(_TMP),
    "MEDIVOICE_KNOWLEDGE_DIR": str(_TMP / "knowledge"),
    "DATABASE_URL": f"sqlite:///{(_TMP / 'test.db').as_posix()}",
    "ASR_PRELOAD": "false", "LLM_BASE_URL": "", "LLM_MODEL": "", "REDIS_URL": "", "RAG_BACKEND": "bm25",
})

PASSWORD = "Kite-Orbit-4821"
WORLD: dict = {"tokens": {}, "clinics": {}, "users": {}}
_seq = itertools.count(1)

# Short aliases used throughout the tests → (role, clinic key)
ACCOUNTS = {
    "t-clin": ("clinician", "A"),
    "t-clin-b": ("clinician", "B"),
    "t-cadmin": ("clinic_admin", "A"),
    "t-cadmin-c": ("clinic_admin", "C"),
    "t-admin": ("platform_admin", None),
    "t-safety": ("safety_reviewer", None),
    "t-audit": ("auditor", None),
}


def issue_token(user_id: str) -> str:
    """Server-side session for a user without going through the (rate-limited) login endpoint."""
    from medivoice.auth import sessions as auth_sessions
    from medivoice.db import SessionLocal
    from medivoice.models import User

    with SessionLocal() as db:
        token, _ = auth_sessions.create(db, db.get(User, user_id))
        db.commit()
    return token


def make_user(role: str, clinic_id: str | None = None, email: str | None = None, **kw) -> str:
    from medivoice.auth.accounts import create_user
    from medivoice.db import SessionLocal

    with SessionLocal() as db:
        u = create_user(db, email=email or f"user{next(_seq)}@test.local", password=PASSWORD,
                        full_name=kw.pop("full_name", f"Test {role.title()}"), role=role, clinic_id=clinic_id, **kw)
        db.commit()
        return u.id


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from medivoice.db import SessionLocal
    from medivoice.main import app
    from medivoice.models import Clinic, utcnow

    with TestClient(app) as c:
        with SessionLocal() as db:
            for key, name, status in (("A", "Alpha Clinic", "approved"), ("B", "Beta Clinic", "approved"),
                                      ("C", "Gamma Clinic", "pending")):
                clinic = Clinic(name=name, city="Lahore", status=status, settings={"retention_days": 30},
                                reviewed_at=utcnow() if status == "approved" else None)
                db.add(clinic)
                db.flush()
                WORLD["clinics"][key] = clinic.id
            db.commit()
        for alias, (role, clinic_key) in ACCOUNTS.items():
            uid = make_user(role, WORLD["clinics"][clinic_key] if clinic_key else None, email=f"{alias}@test.local",
                            full_name=f"{role.replace('_', ' ').title()} {alias}")
            WORLD["users"][alias] = uid
            WORLD["tokens"][alias] = issue_token(uid)
        yield c


@pytest.fixture(autouse=True)
def _reset_login_throttle():
    from medivoice.auth import sessions as auth_sessions

    auth_sessions.login_throttle.reset()
    yield


@pytest.fixture(scope="session")
def knowledge_dir():
    return _TMP / "knowledge"


def staff(alias):
    return {"Authorization": f"Bearer {WORLD['tokens'][alias]}"}


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def new_patient(**kw):
    """Returns (user_id, auth headers) for a freshly registered patient."""
    uid = make_user("patient", **kw)
    return uid, bearer(issue_token(uid))


@pytest.fixture
def new_session(client):
    def make(language="en", consent=True, audio_retention=False, clinic="A", patient=None):
        meta = client.get("/api/v1/meta").json()
        h = patient or new_patient()[1]
        r = client.post("/api/v1/sessions", headers=h, json={"clinic_id": WORLD["clinics"][clinic], "language": language})
        assert r.status_code == 201, r.text
        sid = r.json()["session_id"]
        if consent:
            c = client.post(f"/api/v1/sessions/{sid}/consent", headers=h,
                            json={"granted": True, "audio_retention": audio_retention,
                                  "consent_version": meta["consent"]["version"]})
            assert c.status_code == 200, c.text
        return sid, h

    return make
