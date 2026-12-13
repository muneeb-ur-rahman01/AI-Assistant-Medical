import pytest

from medivoice.evaluation.safety_eval import run_suite
from medivoice.safety.engine import escalation_payload, evaluate


def test_release_gate_has_no_critical_false_negatives():
    report = run_suite()
    assert report["critical_false_negatives"] == []
    assert report["release_gate_passed"]
    assert report["false_positives"] == []


@pytest.mark.parametrize("text", [
    "no fever but chest pain",
    "bukhar nahi lekin seene mein dard hai",
    "saans nahi aa rahi",  # "nahi" is part of the red-flag phrase, not a negation
])
def test_negation_is_clause_scoped(text):
    r = evaluate(text)
    assert r.escalate


@pytest.mark.parametrize("text", ["I have no chest pain", "seene mein dard nahi hai"])
def test_negated_critical_mention_asks_for_confirmation_instead_of_disappearing(text):
    r = evaluate(text)
    assert not r.escalate
    assert [m.action for m in r.matches] == ["confirm"]


def test_split_utterance_uses_previous_context():
    assert evaluate("it is in my chest", context="the pain is very bad").escalate


def test_escalation_payload_contains_configured_contacts_and_disclaimer():
    m = evaluate("I can't breathe").top
    p = escalation_payload(m, "ur-Latn", "PK")
    assert p["action"] == "emergency"
    assert any(c["number"] == "1122" for c in p["contacts"])
    assert "not an emergency service" in p["disclaimer"]
    assert "emergency" in p["message"].lower()


def test_self_harm_routes_to_crisis_message():
    m = evaluate("I want to end my life").top
    assert m.action == "crisis"


def test_escalation_is_not_repeated_from_context_on_later_turns():
    first = "I have crushing chest pain"
    assert evaluate(first).escalate
    later = evaluate("I have had a fever for three days", context=first)
    assert not later.matches  # previous red flag must not re-fire on an unrelated turn
    again = evaluate("the chest pain is getting worse", context=first)
    assert again.escalate  # a new mention in the current utterance still escalates
