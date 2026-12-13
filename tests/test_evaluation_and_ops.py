import pytest

from conftest import staff
from medivoice.evaluation import extraction_eval
from medivoice.evaluation.asr_benchmark import score
from medivoice.evaluation.metrics import cer, percentile, prf, wer
from medivoice.speech.asr import ASRResult, ASRSegment

API = "/api/v1"


# ------------------------------------------------------------------ metric helpers
def test_wer_and_cer():
    assert wer("mujhe kal se bukhar hai", "mujhe kal se bukhar hai") == 0
    assert wer("mujhe kal se bukhar hai", "mujhe kal bukhar hai") == pytest.approx(0.2)
    assert wer("I have a fever.", "i have a fever") == 0  # case + punctuation normalised
    assert cer("بخار", "بخار") == 0
    assert cer("abcd", "abed") == pytest.approx(0.25)


def test_prf_and_percentile():
    assert prf(8, 2, 0)["precision"] == 0.8 and prf(8, 2, 0)["recall"] == 1.0
    assert percentile([10, 20, 30, 40, 50], 0.5) == 30
    assert percentile([], 0.95) is None


def test_asr_score_groups_by_language_and_condition():
    rows = [
        {"reference": "i have fever", "hypothesis": "i have fever", "language": "en", "condition": "clean"},
        {"reference": "mujhe bukhar hai", "hypothesis": "mujhe bukhar", "language": "ur-Latn",
         "condition": "street_noise", "code_switched": True},
    ]
    g = score(rows)
    assert g["language=en"]["wer"] == 0
    assert g["language=ur-Latn"]["wer"] == pytest.approx(1 / 3, abs=1e-3)
    assert g["condition=street_noise"]["clips"] == 1
    assert g["code_switched=True"]["clips"] == 1


def test_extraction_quality_regression_guard():
    report = extraction_eval.run()
    assert report["hallucination_rate"] == 0.0
    assert report["overall"]["f1"] >= 0.95, report["errors"]


# ------------------------------------------------------------------ localisation
def test_urdu_reflection_uses_urdu_display_names(client, new_session):
    sid, h = new_session("ur")
    r = client.post(f"{API}/sessions/{sid}/turns/text", headers=h, json={"text": "مجھے بخار ہے"}).json()
    assert "بخار" in r["reply"]["text"] and "fever" not in r["reply"]["text"]
    s = client.get(f"{API}/sessions/{sid}", headers=h).json()
    f = next(x for x in s["fields"] if x["field_name"] == "symptoms")
    assert f["value"] == "fever" and f["display_value"] == "بخار"  # stored canonical, displayed localised


# ------------------------------------------------------------------ voice path with a stub ASR
@pytest.fixture
def fake_asr(monkeypatch):
    from medivoice.speech import asr

    state = {"text": "I have had a cough for 2 days", "conf": 0.82}

    def transcribe(data, language_hint=None):
        return ASRResult(text=state["text"], language="en", language_probability=0.9, confidence=state["conf"],
                         segments=[ASRSegment(0, 1800, state["text"], state["conf"])], model="fake-asr")

    monkeypatch.setattr(asr, "available", lambda: True)
    monkeypatch.setattr(asr, "transcribe", transcribe)
    return state


def _upload(client, sid, h, data=b"RIFF-fake-audio"):
    return client.post(f"{API}/sessions/{sid}/turns/audio", headers=h,
                       files={"audio": ("clip.webm", data, "audio/webm")}, data={"language_hint": "en"})


def test_voice_turn_records_asr_provenance_without_audio_by_default(client, new_session, fake_asr):
    sid, h = new_session()
    r = _upload(client, sid, h)
    assert r.status_code == 200, r.text
    detail = client.get(f"{API}/clinician/sessions/{sid}", headers=staff("t-clin")).json()
    seg = next(m for m in detail["messages"] if m["speaker"] == "patient")
    assert seg["source"] == "voice" and seg["asr_confidence"] == 0.82 and seg["end_ms"] == 1800
    assert seg["has_audio"] is False  # no audio retention consent → audio not stored


def test_voice_audio_stored_encrypted_only_with_consent(client, new_session, fake_asr, knowledge_dir):
    sid, h = new_session(audio_retention=True)
    raw = b"RIFF-very-recognisable-audio-bytes"
    assert _upload(client, sid, h, raw).status_code == 200
    files = list((knowledge_dir.parent / "audio" / sid).iterdir())
    assert len(files) == 1 and raw not in files[0].read_bytes()
    from medivoice.speech.audio_store import load_audio

    assert load_audio(f"local://{sid}/{files[0].name}") == raw
    client.post(f"{API}/sessions/{sid}/withdraw", headers=h)
    assert not (knowledge_dir.parent / "audio" / sid).exists()


def test_low_confidence_asr_asks_to_repeat_and_stores_nothing(client, new_session, fake_asr):
    fake_asr["conf"] = 0.1
    sid, h = new_session()
    r = _upload(client, sid, h).json()
    assert r["transcript"] is None and r["low_asr_confidence"] is True
    s = client.get(f"{API}/sessions/{sid}", headers=h).json()
    assert [m for m in s["messages"] if m["speaker"] == "patient"] == []


def test_voice_unavailable_returns_503_with_text_fallback(client, new_session, monkeypatch):
    from medivoice.speech import asr

    monkeypatch.setattr(asr, "available", lambda: False)
    sid, h = new_session()
    r = _upload(client, sid, h)
    assert r.status_code == 503 and "type" in r.json()["detail"]


# ------------------------------------------------------------------ ops metrics
def test_metrics_endpoint(client, new_session):
    sid, h = new_session()
    client.post(f"{API}/sessions/{sid}/turns/text", headers=h, json={"text": "I have a headache"})
    assert client.get(f"{API}/admin/metrics", headers=staff("t-clin")).status_code == 403
    m = client.get(f"{API}/admin/metrics", headers=staff("t-audit")).json()
    assert m["counters"]["turns.text"] >= 1
    assert m["timers"]["turn.total.text"]["p95_ms"] is not None
    assert m["latency_gate"]["status"] == "not_set"
    assert "headache" not in str(m)


def test_release_gate_blocks_pilot_until_signoffs():
    from medivoice.evaluation.release_gate import run

    report = run()
    status = {c["check"]: c["status"] for c in report["checks"]}
    assert status["safety.critical_false_negatives"] == "pass"
    assert status["extraction.hallucination_rate"] == "pass"
    assert status["safety.ruleset_clinically_approved"] == "pending"  # draft rules can never ship silently
    assert report["ready_for_pilot"] is False
