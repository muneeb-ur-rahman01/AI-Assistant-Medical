import pytest

from medivoice.extraction.extractor import extract, is_medication_advice_request, is_question
from medivoice.speech.langid import identify_language
from medivoice.speech.normalize import normalize_text


def fields(text, pending=None, first=False):
    return {(c.field_name, c.value, c.status) for c in extract(normalize_text(text), pending, first)}


def test_english_intake_with_pertinent_negative():
    f = fields("I have had a fever and cough for 3 days, no vomiting", first=True)
    assert ("symptoms", "fever", "captured") in f
    assert ("symptoms", "cough", "captured") in f
    assert ("denied_symptoms", "vomiting", "captured") in f
    assert ("duration", "3 days", "captured") in f


def test_roman_urdu_code_switched():
    f = fields("mujhe kal se bukhar hai aur sar dard bhi, 7/10", first=True)
    assert {("onset", "kal se", "captured"), ("severity", "7/10", "captured"),
            ("symptoms", "headache", "captured")} <= f


def test_urdu_script():
    f = fields("پیٹ میں درد ہے تین دن سے", first=True)
    assert ("symptoms", "abdominal pain", "captured") in f
    assert any(n == "duration" for n, _, _ in f)


def test_unknown_and_skip_are_explicit_not_guessed():
    assert fields("pata nahi", pending="onset") == {("onset", None, "unknown")}
    assert fields("skip", pending="allergies") == {("allergies", None, "declined")}


def test_none_reported_answers():
    assert ("allergies", "none reported", "captured") in fields("no", pending="allergies")
    assert ("medications", "none reported", "captured") in fields("koi dawai nahi", pending="medications")


def test_every_candidate_has_an_evidence_span():
    text = normalize_text("I take panadol, allergic to penicillin and I have diabetes")
    for c in extract(text, None, False):
        assert text[c.start:c.end] == c.evidence or c.evidence in text


def test_no_fabricated_fields_from_unrelated_text():
    assert fields("hello there") == set()


@pytest.mark.parametrize("text,expected", [
    ("I have a headache since yesterday", "en"),
    ("mujhe bukhar hai aur khansi bhi", "ur-Latn"),
    ("مجھے بخار ہے", "ur"),
])
def test_language_identification(text, expected):
    assert identify_language(normalize_text(text)).language == expected


def test_intent_detection():
    assert is_question(normalize_text("What is high blood pressure?"))
    assert is_question(normalize_text("bukhar kya hota hai"))
    assert is_medication_advice_request(normalize_text("Which medicine should I take for fever?"))
    assert is_medication_advice_request(normalize_text("kitni goli leni chahiye"))


def test_first_turn_without_symptoms_does_not_copy_text_into_chief_complaint():
    f = fields("I take paracetamol and I am allergic to penicillin", first=True)
    assert ("medications", "paracetamol", "captured") in f
    assert not any(name == "chief_complaint" for name, _, _ in f)
    f = fields("my knee hurts after I fell", first=True)  # nothing recognised → patient's own words kept
    assert any(name == "chief_complaint" for name, _, _ in f)
