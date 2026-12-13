"""Streaming utterance segmentation for live audio (PRD §5 "voice activity detection identifies speech
segments", §7 VAD).

Consumes 16 kHz mono signed-16-bit PCM in arbitrary chunk sizes and emits complete utterances. The default
detector is an adaptive-noise-floor energy VAD (no dependencies, low latency). Final transcription still runs
faster-whisper with Silero VAD (`vad_filter=True`), which trims any residual non-speech inside an utterance.
Both stages must be benchmarked on real conversational noise before selection (PRD §7).
"""
from __future__ import annotations

import io
import math
import wave
from array import array
from collections import deque
from dataclasses import dataclass

SAMPLE_RATE = 16000
BYTES_PER_SAMPLE = 2


def pcm_to_wav(pcm: bytes, sample_rate: int = SAMPLE_RATE) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(BYTES_PER_SAMPLE)
        w.setframerate(sample_rate)
        w.writeframes(pcm)
    return buf.getvalue()


def frame_dbfs(pcm: bytes) -> float:
    samples = array("h")
    samples.frombytes(pcm[: len(pcm) - len(pcm) % 2])
    if not samples:
        return -120.0
    rms = math.sqrt(sum(s * s for s in samples) / len(samples))
    return 20 * math.log10(rms / 32768) if rms > 0 else -120.0


class EnergyVAD:
    """Speech if the frame is clearly above the noise floor and above an absolute minimum level.

    The noise floor is a low percentile of the last few seconds of frame levels. Natural speech has gaps between
    syllables and words, so the percentile follows the background even while someone talks, and steady noise
    (fans, traffic, a busy waiting room) raises the floor within ~2 s instead of being mistaken for endless speech.
    """

    def __init__(self, margin_db: float = 10.0, min_dbfs: float = -50.0, floor_init_dbfs: float = -60.0,
                 window_frames: int = 150, percentile: float = 0.1):
        self.margin_db = margin_db
        self.min_dbfs = min_dbfs
        self.floor_init = floor_init_dbfs
        self.levels: deque[float] = deque(maxlen=window_frames)
        self.percentile = percentile

    @property
    def floor(self) -> float:
        if len(self.levels) < 10:
            return self.floor_init
        ordered = sorted(self.levels)
        return ordered[int(len(ordered) * self.percentile)]

    def is_speech(self, frame: bytes) -> bool:
        level = frame_dbfs(frame)
        self.levels.append(level)
        return level > max(self.floor + self.margin_db, self.min_dbfs)


@dataclass
class Utterance:
    pcm: bytes
    start_ms: int
    end_ms: int

    @property
    def duration_ms(self) -> int:
        return self.end_ms - self.start_ms


class UtteranceSegmenter:
    """Frame-level state machine: silence → speech (after `min_speech_ms`) → utterance end (after
    `end_silence_ms` of silence, or `max_utterance_ms`). Keeps `preroll_ms` of audio before speech onset
    so word beginnings are not clipped."""

    def __init__(self, vad=None, frame_ms: int = 20, min_speech_ms: int = 250, end_silence_ms: int = 700,
                 max_utterance_ms: int = 15000, preroll_ms: int = 300):
        self.vad = vad or EnergyVAD()
        self.frame_bytes = SAMPLE_RATE * frame_ms // 1000 * BYTES_PER_SAMPLE
        self.frame_ms = frame_ms
        self.min_speech_frames = max(1, min_speech_ms // frame_ms)
        self.end_silence_frames = max(1, end_silence_ms // frame_ms)
        self.max_frames = max_utterance_ms // frame_ms
        self.preroll_frames = preroll_ms // frame_ms
        self.onset_window = 2 * self.min_speech_frames
        self._pending = b""
        self._preroll: list[tuple[bytes, bool]] = []
        self._frames: list[bytes] = []
        self._in_speech = False
        self._speech_run = 0
        self._silence_run = 0
        self._clock = 0  # frames processed
        self._start_frame = 0

    @property
    def in_speech(self) -> bool:
        return self._in_speech

    def reset(self) -> None:
        self._pending, self._preroll, self._frames = b"", [], []
        self._in_speech, self._speech_run, self._silence_run = False, 0, 0

    def flush(self) -> Utterance | None:
        """Finalize speech in progress when the stream ends (e.g. the user stops mid-sentence)."""
        if not self._in_speech or not self._frames:
            self.reset()
            return None
        keep = len(self._frames) - max(0, self._silence_run - 5)
        frames = self._frames[:keep]
        utt = Utterance(b"".join(frames), self._start_frame * self.frame_ms,
                        (self._start_frame + len(frames)) * self.frame_ms)
        self.reset()
        return utt

    def push(self, pcm: bytes) -> list[tuple]:
        """Returns events: ("speech_start", ms) and ("utterance", Utterance)."""
        events: list[tuple] = []
        data = self._pending + pcm
        n = len(data) - len(data) % self.frame_bytes
        self._pending = data[n:]
        for i in range(0, n, self.frame_bytes):
            frame = data[i:i + self.frame_bytes]
            self._clock += 1
            speech = self.vad.is_speech(frame)
            if not self._in_speech:
                # Onset = enough speech within a sliding window. Natural speech dips between words, so
                # requiring an unbroken run would declare onset late and clip short first words ("I …").
                self._preroll.append((frame, speech))
                if len(self._preroll) > self.preroll_frames + self.onset_window:
                    self._preroll.pop(0)
                window = self._preroll[-self.onset_window:]
                if sum(s for _, s in window) >= self.min_speech_frames:
                    first_speech = len(self._preroll) - len(window) + next(i for i, (_, s) in enumerate(window) if s)
                    start = max(0, first_speech - self.preroll_frames)
                    self._in_speech = True
                    self._frames = [f for f, _ in self._preroll[start:]]
                    self._preroll = []
                    self._start_frame = self._clock - len(self._frames)
                    self._silence_run = 0
                    events.append(("speech_start", self._start_frame * self.frame_ms))
                continue
            self._frames.append(frame)
            self._silence_run = 0 if speech else self._silence_run + 1
            if self._silence_run >= self.end_silence_frames or len(self._frames) >= self.max_frames:
                # Trim trailing silence (keep a little tail for natural word endings).
                keep = len(self._frames) - max(0, self._silence_run - 5)
                frames = self._frames[:keep]
                events.append(("utterance", Utterance(b"".join(frames), self._start_frame * self.frame_ms,
                                                      (self._start_frame + len(frames)) * self.frame_ms)))
                self._frames, self._in_speech, self._speech_run, self._silence_run = [], False, 0, 0
        return events
