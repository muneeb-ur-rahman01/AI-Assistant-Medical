"""Authentication, authorization (RBAC) and clinic tenant isolation."""
import pytest
from fastapi.testclient import TestClient

from conftest import WORLD, bearer, issue_token, make_user, new_patient, staff

API = "/api/v1"


@pytest.fixture
def browser(client):
    """A separate cookie jar, so cookie sessions never leak into other tests."""
    from medivoice.main import app

    b = TestClient(app)  # no lifespan re-run: the session-scoped client already started the app
    yield b
    b.close()


def register(c, email, password="Strong-Pass-8812", name="Nadia Hussain", **kw):
    return c.post(f"{API}/auth/register/patient", json={"full_name": name, "email": email, "password": password,
                                                        "accept_terms": True, **kw})


def login(c, email, password, mode="cookie"):
    return c.post(f"{API}/auth/login", json={"email": email, "password": password, "mode": mode})


# ------------------------------------------------------------------ registration & passwords
def test_patient_registration_enforces_password_policy_and_unique_email(client):
    assert register(client, "weak@test.local", password="short1").status_code == 400
    assert register(client, "weak@test.local", password="onlyletterslong").status_code == 400
    assert register(client, "weak@test.local", password="password123").status_code == 400  # common
    r = register(client, "Nadia@Test.local")
    assert r.status_code == 201 and r.json()["role"] == "patient" and r.json()["email"] == "nadia@test.local"
    assert register(client, "nadia@test.local").status_code == 400  # duplicate (case-insensitive)
    no_terms = client.post(f"{API}/auth/register/patient", json={"full_name": "X Y", "email": "t@test.local",
                                                                 "password": "Strong-Pass-8812", "accept_terms": False})
    assert no_terms.status_code == 400


def test_passwords_are_hashed_not_stored(client):
    from medivoice.db import SessionLocal
    from medivoice.models import User

    register(client, "hash@test.local")
    with SessionLocal() as db:
        u = db.query(User).filter_by(email="hash@test.local").one()
        assert u.password_hash.startswith("scrypt$") and "Strong-Pass-8812" not in u.password_hash


def test_login_errors_are_generic_and_lockout_applies(client):
    register(client, "lock@test.local")
    unknown = login(client, "nobody@test.local", "Strong-Pass-8812")
    wrong = login(client, "lock@test.local", "Wrong-Pass-0000")
    assert unknown.status_code == wrong.status_code == 401
    assert unknown.json()["detail"] == wrong.json()["detail"] == "Invalid email or password."
    for _ in range(4):
        login(client, "lock@test.local", "Wrong-Pass-0000")
    locked = login(client, "lock@test.local", "Strong-Pass-8812")  # correct password, but locked
    assert locked.status_code == 401 and "Too many failed attempts" in locked.json()["detail"]


def test_login_is_rate_limited_per_ip(client):
    for _ in range(30):
        login(client, "nobody@test.local", "x")
    assert login(client, "nobody@test.local", "x").status_code == 429


# ------------------------------------------------------------------ cookie sessions & CSRF
def test_cookie_session_requires_csrf_for_writes_and_logout_revokes(browser):
    register(browser, "cookie@test.local")
    r = login(browser, "cookie@test.local", "Strong-Pass-8812")
    assert r.status_code == 200 and "access_token" not in r.json()
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    me = browser.get(f"{API}/auth/me").json()
    assert me["role"] == "patient" and me["csrf_token"]

    body = {"clinic_id": WORLD["clinics"]["A"], "language": "en"}
    assert browser.post(f"{API}/sessions", json=body).status_code == 403  # no CSRF header
    assert browser.post(f"{API}/sessions", json=body, headers={"X-CSRF-Token": "forged"}).status_code == 403
    ok = browser.post(f"{API}/sessions", json=body, headers={"X-CSRF-Token": me["csrf_token"]})
    assert ok.status_code == 201

    assert browser.post(f"{API}/auth/logout", headers={"X-CSRF-Token": me["csrf_token"]}).status_code == 200
    assert browser.get(f"{API}/auth/me").status_code == 401


def test_bearer_login_and_token_revocation_on_logout(client):
    register(client, "bearer@test.local")
    tok = login(client, "bearer@test.local", "Strong-Pass-8812", mode="bearer").json()["access_token"]
    assert client.get(f"{API}/auth/me", headers=bearer(tok)).status_code == 200
    client.post(f"{API}/auth/logout", headers=bearer(tok))
    assert client.get(f"{API}/auth/me", headers=bearer(tok)).status_code == 401
    assert client.get(f"{API}/auth/me", headers=bearer("not-a-real-token")).status_code == 401


# ------------------------------------------------------------------ role checks
@pytest.mark.parametrize("alias", ["t-admin", "t-safety", "t-audit"])
def test_platform_roles_cannot_read_patient_records(client, new_session, alias):
    sid, _ = new_session()
    assert client.get(f"{API}/clinician/sessions", headers=staff(alias)).status_code == 403
    assert client.get(f"{API}/clinician/sessions/{sid}", headers=staff(alias)).status_code == 403
    assert client.get(f"{API}/sessions/{sid}", headers=staff(alias)).status_code == 403
    assert client.get(f"{API}/me/records", headers=staff(alias)).status_code == 403


def test_role_boundaries(client, new_session):
    _, ph = new_patient()
    assert client.get(f"{API}/clinician/sessions", headers=ph).status_code == 403
    assert client.get(f"{API}/admin/clinics", headers=ph).status_code == 403
    assert client.post(f"{API}/sessions", headers=staff("t-clin"),
                       json={"clinic_id": WORLD["clinics"]["A"]}).status_code == 403  # staff can't start intakes
    assert client.get(f"{API}/admin/users", headers=staff("t-cadmin")).status_code == 403
    assert client.get(f"{API}/clinic/staff", headers=staff("t-clin")).status_code == 403
    assert client.get(f"{API}/admin/users", headers=staff("t-audit")).status_code == 403
    assert client.post(f"{API}/admin/clinics/{WORLD['clinics']['C']}/approve", headers=staff("t-audit")).status_code == 403
    assert client.get(f"{API}/audit/events", headers=staff("t-audit")).status_code == 200
    assert client.get(f"{API}/admin/feedback", headers=staff("t-admin")).status_code == 403  # free text → safety only


# ------------------------------------------------------------------ tenant isolation: only the chosen clinic
def test_record_visible_only_to_owner_patient_and_chosen_clinic(client, new_session):
    sid, h = new_session(clinic="A")
    client.post(f"{API}/sessions/{sid}/turns/text", headers=h, json={"text": "I have had a cough for 3 days"})

    assert any(r["id"] == sid for r in client.get(f"{API}/clinician/sessions", headers=staff("t-clin")).json())
    assert all(r["id"] != sid for r in client.get(f"{API}/clinician/sessions", headers=staff("t-clin-b")).json())
    assert client.get(f"{API}/clinician/sessions/{sid}", headers=staff("t-clin-b")).status_code == 404
    assert client.post(f"{API}/clinician/sessions/{sid}/responses", headers=staff("t-clin-b"),
                       json={"message": "hello"}).status_code == 404

    _, other = new_patient()
    assert client.get(f"{API}/sessions/{sid}", headers=other).status_code == 404
    assert all(r["id"] != sid for r in client.get(f"{API}/me/records", headers=other).json())

    detail = client.get(f"{API}/clinician/sessions/{sid}", headers=staff("t-clin")).json()
    assert detail["patient"]["name"] and detail["can_review"] is True


def test_clinic_response_reaches_patient_and_is_marked_read(client, new_session):
    sid, h = new_session(clinic="A")
    r = client.post(f"{API}/clinician/sessions/{sid}/responses", headers=staff("t-clin"),
                    json={"kind": "appointment", "message": "Please come on Tuesday.", "appointment_at": "Tue 10:30"})
    assert r.status_code == 201
    rows = client.get(f"{API}/me/records", headers=h).json()
    row = next(x for x in rows if x["id"] == sid)
    assert row["responses"] == 1 and row["unread_responses"] == 1
    s = client.get(f"{API}/sessions/{sid}", headers=h).json()
    assert s["responses"][0]["message"] == "Please come on Tuesday." and s["clinic"]["id"] == WORLD["clinics"]["A"]
    assert next(x for x in client.get(f"{API}/me/records", headers=h).json() if x["id"] == sid)["unread_responses"] == 0


def test_callback_status_managed_by_chosen_clinic(client, new_session):
    sid, h = new_session(clinic="A")
    cb = client.post(f"{API}/sessions/{sid}/callback", headers=h, json={"kind": "callback"}).json()
    assert client.patch(f"{API}/clinician/sessions/{sid}/callbacks/{cb['id']}", headers=staff("t-clin-b"),
                        json={"status": "scheduled"}).status_code == 404
    ok = client.patch(f"{API}/clinician/sessions/{sid}/callbacks/{cb['id']}", headers=staff("t-cadmin"),
                      json={"status": "scheduled"})
    assert ok.status_code == 200 and ok.json()["status"] == "scheduled"


def test_clinic_admin_can_respond_but_not_sign_off(client, new_session):
    sid, h = new_session(clinic="A")
    client.post(f"{API}/sessions/{sid}/turns/text", headers=h, json={"text": "I have a headache since yesterday"})
    client.post(f"{API}/sessions/{sid}/complete", headers=h)
    assert client.post(f"{API}/clinician/sessions/{sid}/summaries/1/review", headers=staff("t-cadmin"),
                       json={"decision": "accept"}).status_code == 403
    assert client.post(f"{API}/clinician/sessions/{sid}/responses", headers=staff("t-cadmin"),
                       json={"message": "We will call you."}).status_code == 201
    assert client.get(f"{API}/clinician/sessions/{sid}", headers=staff("t-cadmin")).json()["can_review"] is False


def test_unconsented_session_is_not_visible_to_clinic(client, new_session):
    sid, _ = new_session(consent=False)
    assert client.get(f"{API}/clinician/sessions/{sid}", headers=staff("t-clin")).status_code == 404


# ------------------------------------------------------------------ clinic lifecycle
def test_clinic_registration_approval_and_suspension(client):
    reg = client.post(f"{API}/auth/register/clinic", json={
        "clinic": {"name": "Delta Health", "city": "Multan"},
        "admin": {"full_name": "Hamza Iqbal", "email": "owner@delta.local", "password": "Saffron-Gate-5521"},
        "accept_terms": True})
    assert reg.status_code == 201 and reg.json()["clinic_status"] == "pending"
    cid = reg.json()["clinic_id"]
    _, ph = new_patient()
    assert all(c["id"] != cid for c in client.get(f"{API}/clinics", headers=ph).json())
    assert client.post(f"{API}/sessions", headers=ph, json={"clinic_id": cid}).status_code == 404

    tok = login(client, "owner@delta.local", "Saffron-Gate-5521", mode="bearer").json()["access_token"]
    owner = bearer(tok)
    assert client.get(f"{API}/clinician/sessions", headers=owner).status_code == 403  # pending: no records
    assert client.put(f"{API}/clinic/profile", headers=owner, json={"phone": "+92 61 1234567"}).status_code == 200

    assert client.post(f"{API}/admin/clinics/{cid}/approve", headers=staff("t-admin"), json={}).json()["status"] == "approved"
    assert any(c["id"] == cid for c in client.get(f"{API}/clinics", headers=ph).json())
    assert client.post(f"{API}/sessions", headers=ph, json={"clinic_id": cid}).status_code == 201
    assert client.get(f"{API}/clinician/sessions", headers=owner).status_code == 200

    assert client.post(f"{API}/admin/clinics/{cid}/suspend", headers=staff("t-admin"), json={}).status_code == 200
    assert client.get(f"{API}/clinician/sessions", headers=owner).status_code == 403
    assert client.post(f"{API}/sessions", headers=ph, json={"clinic_id": cid}).status_code == 404
    assert client.post(f"{API}/admin/clinics/{cid}/approve", headers=staff("t-admin")).status_code == 409  # invalid transition
    assert client.post(f"{API}/admin/clinics/{cid}/reinstate", headers=staff("t-admin")).json()["status"] == "approved"


def test_staff_onboarding_forces_password_change(client):
    r = client.post(f"{API}/clinic/staff", headers=staff("t-cadmin"), json={
        "full_name": "Dr Kamran Javed", "email": "kamran@alpha.local", "role": "clinician",
        "temporary_password": "Temp-Alpha-7781"})
    assert r.status_code == 201 and r.json()["must_change_password"] is True
    tok = bearer(login(client, "kamran@alpha.local", "Temp-Alpha-7781", mode="bearer").json()["access_token"])
    blocked = client.get(f"{API}/clinician/sessions", headers=tok)
    assert blocked.status_code == 403 and blocked.json()["detail"] == "Password change required"
    assert client.get(f"{API}/auth/me", headers=tok).json()["must_change_password"] is True
    ch = client.post(f"{API}/auth/change-password", headers=tok,
                     json={"current_password": "Temp-Alpha-7781", "new_password": "Maple-Signal-2290"})
    assert ch.status_code == 200
    assert client.get(f"{API}/clinician/sessions", headers=tok).status_code == 200


def test_clinic_admin_manages_only_own_staff_and_disabling_revokes_sessions(client):
    other_clinic_user = WORLD["users"]["t-clin-b"]
    assert client.patch(f"{API}/clinic/staff/{other_clinic_user}", headers=staff("t-cadmin"),
                        json={"status": "disabled"}).status_code == 404
    uid = make_user("clinician", WORLD["clinics"]["A"])
    tok = bearer(issue_token(uid))
    assert client.get(f"{API}/clinician/sessions", headers=tok).status_code == 200
    assert client.patch(f"{API}/clinic/staff/{uid}", headers=staff("t-cadmin"), json={"status": "disabled"}).status_code == 200
    assert client.get(f"{API}/clinician/sessions", headers=tok).status_code == 401
    staff_list = client.get(f"{API}/clinic/staff", headers=staff("t-cadmin")).json()
    assert {u["clinic_id"] for u in staff_list} == {WORLD["clinics"]["A"]}


def test_platform_admin_disables_user(client):
    uid, h = new_patient()
    assert client.get(f"{API}/me/records", headers=h).status_code == 200
    assert client.patch(f"{API}/admin/users/{uid}", headers=staff("t-admin"), json={"status": "disabled"}).status_code == 200
    assert client.get(f"{API}/me/records", headers=h).status_code == 401
    me = WORLD["users"]["t-admin"]
    assert client.patch(f"{API}/admin/users/{me}", headers=staff("t-admin"), json={"status": "disabled"}).status_code == 400


def test_clinic_audit_log_is_scoped_to_clinic(client, new_session):
    sid, _ = new_session(clinic="B")
    client.get(f"{API}/clinician/sessions/{sid}", headers=staff("t-clin-b"))
    client.get(f"{API}/clinician/sessions", headers=staff("t-clin"))
    events = client.get(f"{API}/clinic/audit?limit=1000", headers=staff("t-cadmin")).json()
    assert events and {e["clinic_id"] for e in events} == {WORLD["clinics"]["A"]}
    assert all(e["resource_id"] != sid for e in events)


def test_public_pages_and_security_headers(client):
    for path in ("/", "/about", "/features", "/login", "/register", "/app"):
        r = client.get(path)
        assert r.status_code == 200 and "text/html" in r.headers["content-type"], path
        assert "script-src 'self'" in r.headers["content-security-policy"]
        assert r.headers["x-frame-options"] == "DENY"
    assert client.get("/clinician", follow_redirects=False).headers["location"] == "/app"
    assert client.get("/assets/js/api.js").status_code == 200
