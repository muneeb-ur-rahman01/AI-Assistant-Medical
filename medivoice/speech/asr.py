"""Speech recognition adapter: Faster-Whisper with Silero VAD (PRD §7, FR-02).

faster-whisper ships the Silero VAD model; `vad_filter=True` performs VAD segmentation before
transcription. If faster-whisper is not installed, `available()` is False and the API asks the
client to use the text (non-voice) alternative instead of guessing.
"""
from __future__ import annotations

import io
import logging
import math
from dataclasses import dataclass, field
from functools import lru_cache

from ..config import get_settings

log = logging.getLogger(__name__)


@dataclass
class ASRSegment:
    start_ms: int
    end_ms: int
    text: str
    confidence: float


@dataclass
class ASRResult:
    text: str
    language: str | None
    language_probability: float | None
    confidence: float
    segments: list[ASRSegment] = field(default_factory=list)
    model: str = ""


def available() -> bool:
    try:
        import faster_whisper  # noqa: F401

        return True
    except ImportError:
        return False


_ready = False


def ready() -> bool:
    return _ready


def warm_up() -> None:
    """Load (and on first run download) the model at startup so the first patient does not wait.
    In deployment, bake the model into the image or a mounted volume."""
    global _ready
    try:
        _model()
        _ready = True
        log.info("ASR model ready")
    except Exception:  # noqa: BLE001 - surfaced via /health; requests will retry the load
        log.exception("ASR warm-up failed")


@lru_cache
def _model():
    from faster_whisper import WhisperModel

    s = get_settings()
    compute = "float16" if s.asr_device == "cuda" else "int8"
    log.info("Loading faster-whisper model %s on %s", s.asr_model, s.asr_device)
    return WhisperModel(s.asr_model, device=s.asr_device, compute_type=compute)


def decode_to_pcm16k(audio: bytes) -> bytes:
    """Decode any supported container (WAV, WebM/Opus, OGG, MP4…) to 16 kHz mono s16 PCM.

    Done here rather than inside faster-whisper so the decoder does not depend on a specific PyAV version
    (aiortc and faster-whisper pin PyAV differently)."""
    import wave

    try:  # fast path: our own WAV utterances from the live stream
        with wave.open(io.BytesIO(audio)) as w:
            if w.getframerate() == 16000 and w.getnchannels() == 1 and w.getsampwidth() == 2:
                return w.readframes(w.getnframes())
    except (wave.Error, EOFError):
        pass
    import av

    out = bytearray()
    resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
    with av.open(io.BytesIO(audio), mode="r") as container:
        for frame in container.decode(audio=0):
            for f in resampler.resample(frame):
                out += bytes(f.planes[0])[: f.samples * 2]
        for f in resampler.resample(None):  # flush
            out += bytes(f.planes[0])[: f.samples * 2]
    return bytes(out)


def transcribe(audio: bytes, language_hint: str | None = None) -> ASRResult:
    if not available():
        raise RuntimeError("ASR backend not installed (pip install faster-whisper)")
    import numpy as np  # installed with faster-whisper

    samples = np.frombuffer(decode_to_pcm16k(audio), dtype=np.int16).astype(np.float32) / 32768.0
    if samples.size == 0:
        return ASRResult(text="", language=None, language_probability=None, confidence=0.0, model="")
    whisper_lang = {"ur": "ur", "ur-Latn": "ur", "en": "en"}.get(language_hint or "", None)
    segments_iter, info = _model().transcribe(
        samples,
        language=whisper_lang,  # None → Whisper's own language ID
        vad_filter=True,  # Silero VAD segmentation
        vad_parameters={"min_silence_duration_ms": 500},
        beam_size=5,
    )
    segments: list[ASRSegment] = []
    for seg in segments_iter:
        # avg_logprob → rough per-segment probability; penalise likely non-speech.
        conf = math.exp(seg.avg_logprob) * (1.0 - seg.no_speech_prob)
        segments.append(ASRSegment(int(seg.start * 1000), int(seg.end * 1000), seg.text.strip(), round(conf, 3)))
    text = " ".join(s.text for s in segments).strip()
    conf = (sum(s.confidence * (s.end_ms - s.start_ms) for s in segments)
            / max(1, sum(s.end_ms - s.start_ms for s in segments))) if segments else 0.0
    return ASRResult(text=text, language=info.language, language_probability=info.language_probability,
                     confidence=round(conf, 3), segments=segments, model=f"faster-whisper:{get_settings().asr_model}")
