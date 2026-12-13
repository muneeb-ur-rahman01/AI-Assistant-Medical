import asyncio
import fractions
import json
import math
from array import array

import pytest

from conftest import staff
from medivoice.speech.asr import ASRResult, ASRSegment
from medivoice.speech.streaming import SAMPLE_RATE, UtteranceSegmenter, frame_dbfs, pcm_to_wav

API = "/api/v1"


def tone(ms: int, amplitude: int, rate: int = SAMPLE_RATE, freq: float = 220.0) -> bytes:
    n = rate * ms // 1000
    return array("h", (int(amplitude * math.sin(2 * math.pi * freq * i / rate)) for i in range(n))).tobytes()


def noise_floor(ms: int, rate: int = SAMPLE_RATE) -> bytes:
    return tone(ms, 30, rate, freq=50.0)  # very quiet hum ≈ -60 dBFS


# ------------------------------------------------------------------ segmenter (transport-agnostic)
def test_dbfs_levels():
    assert frame_dbfs(tone(20, 16000)) > -12
    assert frame_dbfs(noise_floor(20)) < -55
    assert frame_dbfs(b"\x00\x00" * 320) == -120.0


def test_segmenter_emits_one_utterance_with_preroll_and_trimmed_tail():
    seg = UtteranceSegmenter()
    audio = noise_floor(1000) + tone(1200, 8000) + noise_floor(1500)
    events = []
    for i in range(0, len(audio), 640 * 3):  # irregular chunk sizes, like a network stream
        events += seg.push(audio[i:i + 640 * 3])
    kinds = [e[0] for e in events]
    assert kinds == ["speech_start", "utterance"]
    utt = events[1][1]
    assert 1200 <= utt.duration_ms <= 1200 + 300 + 200  # speech + preroll + short tail
    assert utt.start_ms <= 1000  # pre-roll keeps the word onset


def test_segmenter_ignores_short_clicks_and_caps_long_speech():
    seg = UtteranceSegmenter(max_utterance_ms=3000)
    assert seg.push(noise_floor(500) + tone(100, 8000) + noise_floor(1500)) == []  # 100 ms click < min speech
    events = seg.push(tone(5000, 8000))
    utts = [e[1] for e in events if e[0] == "utterance"]
    assert utts and utts[0].duration_ms <= 3000


def test_segmenter_adapts_to_steady_background_noise():
    seg = UtteranceSegmenter()
    events = seg.push(tone(3000, 300, freq=90.0))  # steady fan noise ≈ -40 dBFS, no speech
    assert not any(e[0] == "utterance" for e in events)
    events = seg.push(tone(1000, 12000) + tone(1500, 300, freq=90.0))
    assert [e[0] for e in events] == ["speech_start", "utterance"]


def test_pcm_to_wav_header():
    wav = pcm_to_wav(tone(100, 1000))
    assert wav[:4] == b"RIFF" and wav[8:12] == b"WAVE"


# ------------------------------------------------------------------ end-to-end WebRTC
aiortc = pytest.importorskip("aiortc")


@pytest.fixture
def fake_asr(monkeypatch):
    from medivoice.speech import asr

    seen = []

    def transcribe(data, language_hint=None):
        seen.append(data)
        text = "I have had a cough for 2 days"
        return ASRResult(text=text, language="en", language_probability=0.9, confidence=0.85,
                         segments=[ASRSegment(0, 1200, text, 0.85)], model="fake-asr")

    monkeypatch.setattr(asr, "available", lambda: True)
    monkeypatch.setattr(asr, "transcribe", transcribe)
    return seen


class ScriptedAudioTrack(aiortc.MediaStreamTrack):
    """48 kHz mono s16 track: quiet → tone (speech stand-in) → quiet, paced in real time."""

    kind = "audio"

    def __init__(self):
        super().__init__()
        rate = 48000
        self.rate = rate
        self.pcm = noise_floor(800, rate) + tone(1200, 9000, rate) + noise_floor(4000, rate)
        self.pos = 0
        self.pts = 0

    async def recv(self):
        import av

        await asyncio.sleep(0.02)
        n = self.rate // 50
        chunk = self.pcm[self.pos:self.pos + n * 2]
        self.pos += n * 2
        if len(chunk) < n * 2:
            chunk = noise_floor(20, self.rate)
        frame = av.AudioFrame(format="s16", layout="mono", samples=n)
        frame.planes[0].update(chunk)
        frame.sample_rate = self.rate
        frame.pts = self.pts
        frame.time_base = fractions.Fraction(1, self.rate)
        self.pts += n
        return frame


def test_live_voice_over_webrtc_end_to_end(client, new_session, fake_asr):
    sid, h = new_session()

    async def run():
        from aiortc import RTCPeerConnection, RTCSessionDescription

        pc = RTCPeerConnection()
        events: list[dict] = []
        got_turn = asyncio.Event()
        channel = pc.createDataChannel("events")

        @channel.on("message")
        def on_message(msg):
            data = json.loads(msg)
            events.append(data)
            if data["type"] in ("turn", "error"):
                got_turn.set()

        pc.addTrack(ScriptedAudioTrack())
        await pc.setLocalDescription(await pc.createOffer())
        r = await asyncio.to_thread(client.post, f"{API}/sessions/{sid}/rtc/offer", headers=h,
                                    json={"sdp": pc.localDescription.sdp, "type": "offer"})
        assert r.status_code == 200, r.text
        await pc.setRemoteDescription(RTCSessionDescription(**r.json()))
        try:
            await asyncio.wait_for(got_turn.wait(), timeout=20)
        finally:
            await pc.close()
        return events

    events = asyncio.run(run())
    types = [e["type"] for e in events]
    assert "vad" in types and "processing" in types, types
    turn = next(e for e in events if e["type"] == "turn")["data"]
    assert turn["transcript"]["original"] == "I have had a cough for 2 days"
    assert turn["next_field"] == "onset"
    assert fake_asr and fake_asr[0][:4] == b"RIFF"  # utterance delivered to ASR as WAV

    detail = client.get(f"{API}/clinician/sessions/{sid}", headers=staff("t-clin")).json()
    seg = next(m for m in detail["messages"] if m["speaker"] == "patient")
    assert seg["source"] == "voice" and seg["asr_confidence"] == 0.85
    client.post(f"{API}/sessions/{sid}/rtc/close", headers=h)


def test_rtc_offer_requires_consent_and_asr(client, new_session, monkeypatch):
    from medivoice.speech import asr

    monkeypatch.setattr(asr, "available", lambda: False)
    sid, h = new_session(consent=False)
    offer = {"sdp": "v=0 dummy offer", "type": "offer"}
    assert client.post(f"{API}/sessions/{sid}/rtc/offer", headers=h, json=offer).status_code == 403
    sid, h = new_session()
    r = client.post(f"{API}/sessions/{sid}/rtc/offer", headers=h, json=offer)
    assert r.status_code == 503  # ASR unavailable → text fallback


def test_segmenter_flush_keeps_speech_in_progress():
    seg = UtteranceSegmenter()
    events = seg.push(noise_floor(500) + tone(900, 8000))  # stream stops mid-sentence
    assert [e[0] for e in events] == ["speech_start"]
    utt = seg.flush()
    assert utt is not None and utt.duration_ms >= 900
    assert seg.flush() is None


def test_short_first_word_before_a_dip_is_not_clipped():
    # "I" (140 ms) – brief dip between words (40 ms) – "take paracetamol…" (1 s): real speech pattern that an
    # unbroken-run onset rule clipped in the live WebRTC test.
    seg = UtteranceSegmenter()
    lead = 1000
    audio = noise_floor(lead) + tone(140, 9000) + noise_floor(40) + tone(1000, 9000) + noise_floor(1500)
    utt = [e[1] for e in seg.push(audio) if e[0] == "utterance"][0]
    assert utt.start_ms <= lead  # utterance begins at or before the first word
