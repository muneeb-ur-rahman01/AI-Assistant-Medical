"""One voice utterance → one conversation turn. Shared by the HTTPS upload path and the WebRTC stream."""
from __future__ import annotations

import logging
import time

from sqlalchemy.orm import Session

from ..models import IntakeSession
from ..observability import metrics
from ..speech import asr, audio_store
from . import service
from . import templates as T

log = logging.getLogger(__name__)
MIN_ASR_CONFIDENCE = 0.2
REPEAT_TEXT = {
    "en": "Please say it again, or type it.",
    "ur": "براہِ کرم دوبارہ کہیں، یا لکھ دیں۔",
    "ur-Latn": "Barah-e-karam dobara kahein, ya likh dein.",
}


class ASRFailure(RuntimeError):
    pass


def process_voice_utterance(db: Session, s: IntakeSession, audio: bytes, language_hint: str | None = None) -> dict:
    """Transcribe and run the turn. Low-confidence audio is never guessed at: the user is asked to repeat
    and nothing is stored (PRD §8)."""
    t0 = time.perf_counter()
    try:
        result = asr.transcribe(audio, language_hint or s.language)
    except Exception as exc:  # noqa: BLE001 - decoding/model failure → graceful fallback
        log.exception("ASR failed for session %s", s.id)
        metrics.inc("asr.failure")
        raise ASRFailure(str(exc)) from exc
    metrics.observe_ms("asr.transcribe", (time.perf_counter() - t0) * 1000)
    if not result.text or result.confidence < MIN_ASR_CONFIDENCE:
        metrics.inc("asr.low_confidence_repeat")
        lang = s.language if s.language in REPEAT_TEXT else "en"
        return {"transcript": None, "low_asr_confidence": True, "stage": s.stage, "status": s.status,
                "reply": {"text": T.REPEAT_PREFIX[lang] + REPEAT_TEXT[lang], "language": lang}}
    ref = audio_store.save_audio(s.id, audio) if s.consent_audio_retention else None
    return service.process_patient_turn(db, s, result.text, source="voice", asr=result, audio_ref=ref)
