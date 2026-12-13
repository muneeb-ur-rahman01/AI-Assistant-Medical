import sqlite3
from datetime import timedelta

from conftest import staff

API = "/api/v1"


def say(client, sid, h, text):
    r = client.post(f"{API}/sessions/{sid}/turns/text", headers=h, json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ consent & access control
def test_no_processing_before_consent(client, new_session):
    sid, h = new_session(consent=False)
    r = client.post(f"{API}/sessions/{sid}/turns/text", headers=h, json={"text": "I have a fever"})
    assert r.status_code == 403
    s = client.get(f"{API}/sessions/{sid}", headers=h).json()
    assert s["messages"] == []


def test_session_requires_its_own_token(client, new_session):
    sid, _ = new_session()
    _, other = new_session()
    assert client.get(f"{API}/sessions/{sid}", headers=other).status_code == 404
    assert client.get(f"{API}/sessions/{sid}").status_code == 401  # not signed in


def test_stale_consent_version_rejected(client, new_session):
    sid, h = new_session(consent=False)
    c = client.post(f"{API}/sessions/{sid}/consent", headers=h, json={"granted": True, "consent_version": "old"})
    assert c.status_code == 409


# ------------------------------------------------------------------ full intake journey
def test_full_english_intake_to_clinician_export(client, new_session):
    sid, h = new_session()
    r = say(client, sid, h, "I have had a fever and a cough for 3 days")
    assert r["next_field"] == "onset" and r["escalation"] is None
    r = say(client, sid, h, "It started suddenly")
    r = say(client, sid, h, "about 6 out of 10")
    assert r["next_field"] == "medications"
    r = say(client, sid, h, "I take panadol")
    r = say(client, sid, h, "allergic to penicillin")
    r = say(client, sid, h, "no long-term problems")  # unmatched → kept verbatim with low confidence
    r = say(client, sid, h, "I want an appointment")
    assert r["stage"] == "review"

    s = client.get(f"{API}/sessions/{sid}", headers=h).json()
    by = {}
    for f in s["fields"]:
        by.setdefault(f["field_name"], []).append(f)
    assert by["duration"][0]["value"] == "3 days"
    assert by["severity"][0]["value"] == "6/10"
    assert by["allergies"][0]["value"] == "penicillin"
    # Every captured field links to transcript evidence (PRD §13).
    for f in s["fields"]:
        if f["status"] == "captured":
            assert f["transcript_spans"], f

    # Patient corrects one field and confirms another.
    sev = by["severity"][0]
    client.post(f"{API}/sessions/{sid}/fields/{sev['id']}", headers=h, json={"action": "correct", "value": "7/10"})
    client.post(f"{API}/sessions/{sid}/fields/{by['allergies'][0]['id']}", headers=h, json={"action": "confirm"})

    done = client.post(f"{API}/sessions/{sid}/complete", headers=h).json()
    content = done["summary"]["content"]
    assert "not a diagnosis" in content["disclaimer"]
    assert any(i["field"] == "severity" and i["value"] == "7/10" and i["origin"] == "patient_corrected"
               for i in content["patient_reported"])
    assert any(i["origin"].startswith("ai_extracted") for i in content["patient_reported"])

    # Clinician workflow.
    clin = staff("t-clin")
    assert any(x["id"] == sid for x in client.get(f"{API}/clinician/sessions", headers=clin).json())
    detail = client.get(f"{API}/clinician/sessions/{sid}", headers=clin).json()
    assert all(m["ai_generated"] == (m["speaker"] == "assistant") for m in detail["messages"])
    assert client.get(f"{API}/clinician/sessions/{sid}/export", headers=clin).status_code == 409  # not accepted yet

    v2 = client.post(f"{API}/clinician/sessions/{sid}/summaries", headers=clin,
                     json={"narrative": "Edited narrative.", "change_note": "tidy wording"}).json()
    assert v2["version"] == 2 and v2["author"] == "Clinician t-clin"
    assert v2["content"]["narrative_origin"].startswith("clinician_edited")
    # Reviewing an old version is refused.
    assert client.post(f"{API}/clinician/sessions/{sid}/summaries/1/review", headers=clin,
                       json={"decision": "accept"}).status_code == 409
    acc = client.post(f"{API}/clinician/sessions/{sid}/summaries/2/review", headers=clin,
                      json={"decision": "accept", "clinical_assessment": "Clinician's own assessment."}).json()
    assert acc["review_status"] == "accepted" and acc["reviewer"] == "Clinician t-clin"
    exp = client.get(f"{API}/clinician/sessions/{sid}/export", headers=clin).json()
    assert exp["resourceType"] == "Bundle"


# ------------------------------------------------------------------ safety, education, medication guard
def test_emergency_interrupts_flow_and_records_outcome(client, new_session):
    sid, h = new_session("ur-Latn")
    r = say(client, sid, h, "mujhe seene mein bohat dard ho raha hai")
    assert r["escalation"]["action"] == "emergency"
    assert r["status"] == "escalated"
    assert "?" not in r["reply"]["text"].split(".")[-1]  # no routine follow-up question appended
    ok = client.post(f"{API}/sessions/{sid}/safety-events/{r['escalation']['event_id']}/outcome", headers=h,
                     json={"outcome": "contacting_emergency_services"})
    assert ok.status_code == 200


def test_negated_red_flag_triggers_confirmation_then_yes_escalates(client, new_session):
    sid, h = new_session()
    r = say(client, sid, h, "I have a cough but no chest pain")
    assert r["confirm_request"] and r["escalation"] is None
    r = say(client, sid, h, "yes")
    assert r["escalation"]["rule_id"] == "RF-CHEST-PAIN"


def test_negated_red_flag_confirmation_no_continues_intake(client, new_session):
    sid, h = new_session()
    say(client, sid, h, "I have a cough but no chest pain")
    r = say(client, sid, h, "no")
    assert r["escalation"] is None and r["next_field"] is not None


def test_unclear_confirmation_is_reasked_then_escalates_conservatively(client, new_session):
    sid, h = new_session()
    say(client, sid, h, "I have a cough but no chest pain")
    r = say(client, sid, h, "hmm maybe")
    assert r["confirm_request"] and r["escalation"] is None
    r = say(client, sid, h, "not sure")
    assert r["escalation"]["rule_id"] == "RF-CHEST-PAIN"


def test_education_answer_is_grounded_with_citations(client, new_session):
    sid, h = new_session()
    r = say(client, sid, h, "What is high blood pressure?")
    assert r["education"]["abstained"] is False
    cite = r["education"]["citations"][0]
    assert {"title", "publisher", "review_date"} <= cite.keys()
    assert "not a diagnosis" in r["reply"]["text"]


def test_education_abstains_without_approved_source(client, new_session):
    sid, h = new_session()
    r = say(client, sid, h, "What is the treatment for glaucoma surgery complications?")
    assert r["education"]["abstained"] is True


def test_medication_advice_is_refused_and_flagged_for_clinician(client, new_session):
    sid, h = new_session()
    say(client, sid, h, "I have a fever")
    r = say(client, sid, h, "Which medicine should I take and what dose?")
    assert "can't recommend" in r["reply"]["text"]
    done = client.post(f"{API}/sessions/{sid}/complete", headers=h).json()
    assert done["summary"]["content"]["unresolved_questions"]


def test_bounded_followups_mark_unknown_instead_of_guessing(client, new_session):
    sid, h = new_session()
    say(client, sid, h, "I have a headache")
    for _ in range(20):
        r = say(client, sid, h, "hmm")
        if r["stage"] == "review":
            break
    assert r["stage"] == "review"
    s = client.get(f"{API}/sessions/{sid}", headers=h).json()
    assert any(f["field_name"] == "onset" and f["status"] == "unknown" for f in s["fields"])


# ------------------------------------------------------------------ RBAC, audit, privacy, retention
def test_role_based_access(client):
    assert client.get(f"{API}/clinician/sessions").status_code == 401
    assert client.get(f"{API}/clinician/sessions", headers=staff("t-audit")).status_code == 403
    assert client.get(f"{API}/audit/events", headers=staff("t-clin")).status_code == 403
    assert client.put(f"{API}/clinic/profile", headers=staff("t-clin"), json={"retention_days": 1}).status_code == 403
    assert client.post(f"{API}/knowledge/sources/kb-headache/revoke", headers=staff("t-admin")).status_code == 403


def test_audit_log_has_no_phi(client, new_session):
    sid, h = new_session()
    say(client, sid, h, "I have diabetes and my secret phrase is zebra-crossing")
    events = client.get(f"{API}/audit/events?limit=1000", headers=staff("t-audit")).json()
    assert any(e["action"] == "turn.processed" for e in events)
    assert "zebra-crossing" not in str(events)


def test_phi_encrypted_at_rest(client, new_session, knowledge_dir):
    sid, h = new_session()
    say(client, sid, h, "my unique symptom is purple-elephant-itch")
    db_path = knowledge_dir.parent / "test.db"
    raw = sqlite3.connect(db_path).execute("SELECT original_text FROM transcript_segments").fetchall()
    assert raw and all("purple-elephant" not in (r[0] or "") for r in raw)


def test_withdraw_deletes_everything(client, new_session):
    sid, h = new_session()
    say(client, sid, h, "I have a cough")
    assert client.post(f"{API}/sessions/{sid}/withdraw", headers=h).json() == {"deleted": True}
    assert client.get(f"{API}/clinician/sessions/{sid}", headers=staff("t-clin")).status_code == 404


def test_retention_purge(client, new_session):
    from medivoice.db import SessionLocal
    from medivoice.models import IntakeSession, utcnow

    sid, h = new_session()
    with SessionLocal() as db:
        s = db.get(IntakeSession, sid)
        s.retention_expiry = utcnow() - timedelta(days=1)
        db.commit()
    r = client.post(f"{API}/admin/retention/purge", headers=staff("t-admin")).json()
    assert r["deleted_sessions"] >= 1
    assert client.get(f"{API}/sessions/{sid}", headers=h).status_code == 404


def test_changed_knowledge_source_requires_reapproval(client, knowledge_dir):
    rev = staff("t-safety")
    path = knowledge_dir / "handwashing.md"
    path.write_text(path.read_text(encoding="utf-8") + "\nExtra unreviewed sentence.\n", encoding="utf-8")
    report = client.post(f"{API}/knowledge/sync", headers=rev).json()
    assert "kb-handwashing" in report["changed_reset_to_pending"]
    src = {s["source_id"]: s for s in client.get(f"{API}/knowledge/sources", headers=rev).json()}
    assert src["kb-handwashing"]["approval_status"] == "pending"
    ok = client.post(f"{API}/knowledge/sources/kb-handwashing/approve", headers=rev).json()
    assert ok["approval_status"] == "approved"


def test_safety_suite_endpoint(client):
    r = client.post(f"{API}/safety/test-suite", headers=staff("t-safety")).json()
    assert r["release_gate_passed"] is True


def test_health(client):
    h = client.get("/health").json()
    assert h["status"] == "ok" and h["ruleset"].endswith("draft")
