"""Live voice over WebRTC (PRD §7: "WebRTC for low-latency audio streaming").

Browser ──(Opus audio track, DTLS-SRTP)──► aiortc peer ──► resample 16 kHz mono ──► UtteranceSegmenter (VAD)
       ◄──────────(data channel "events": vad / processing / turn / error JSON)──────────┘      │
                                                     utterance ──► ASR ──► safety/intake turn ┘

* One live stream per session; a new offer replaces the old one.
* Half-duplex: audio received while a turn is processing is ignored, and the client mutes its microphone while
  replies are spoken, so the assistant never transcribes its own voice.
* Consent is enforced at offer time and re-checked for every utterance (withdrawal closes the stream).
* NAT traversal: set RTC_ICE_SERVERS (STUN/TURN) for deployments beyond a LAN.
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time

from fastapi import HTTPException, status

from .conversation import voice
from .db import SessionLocal
from .models import IntakeSession
from .observability import metrics
from .speech.streaming import UtteranceSegmenter, pcm_to_wav

log = logging.getLogger(__name__)
MIN_UTTERANCE_MS = 400  # shorter bursts are treated as noise (coughs, clicks)
IDLE_TIMEOUT_S = int(os.environ.get("RTC_IDLE_TIMEOUT_S", "900"))
MAX_PEERS = int(os.environ.get("RTC_MAX_PEERS", "50"))


def available() -> bool:
    try:
        import aiortc  # noqa: F401
        import av  # noqa: F401

        return True
    except ImportError:
        return False


def ice_servers() -> list[dict]:
    raw = os.environ.get("RTC_ICE_SERVERS", "").strip()
    return json.loads(raw) if raw else []


class SessionGone(RuntimeError):
    pass


class Peer:
    def __init__(self, session_id: str, language: str, pc):
        self.session_id = session_id
        self.language = language
        self.pc = pc
        self.channel = None
        self.segmenter = UtteranceSegmenter()
        self.busy = False
        self.tasks: set[asyncio.Task] = set()
        self.last_activity = time.monotonic()
        self._outbox: list[dict] = []

    def attach_channel(self, channel) -> None:
        self.channel = channel
        for msg in self._outbox:
            self.send(msg)
        self._outbox.clear()

    def send(self, msg: dict) -> None:
        if self.channel is not None and self.channel.readyState == "open":
            self.channel.send(json.dumps(msg, ensure_ascii=False))
        else:
            self._outbox.append(msg)

    def spawn(self, coro) -> None:
        task = asyncio.get_running_loop().create_task(coro)
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)


def _run_turn(session_id: str, wav: bytes) -> dict:
    with SessionLocal() as db:
        s = db.get(IntakeSession, session_id)
        if s is None or s.consent_status != "granted" or s.stage == "done":
            raise SessionGone(session_id)
        return voice.process_voice_utterance(db, s, wav, None)


class RtcManager:
    def __init__(self):
        self.peers: dict[str, Peer] = {}
        self.loop: asyncio.AbstractEventLoop | None = None

    async def handle_offer(self, session_id: str, language: str, sdp: str, sdp_type: str) -> dict:
        from aiortc import RTCConfiguration, RTCIceServer, RTCPeerConnection, RTCSessionDescription

        self.loop = asyncio.get_running_loop()
        await self.close(session_id)
        if len(self.peers) >= MAX_PEERS:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Live voice is at capacity — please type or "
                                                                      "use the record button.")
        pc = RTCPeerConnection(RTCConfiguration(iceServers=[RTCIceServer(**s) for s in ice_servers()]))
        peer = Peer(session_id, language, pc)
        self.peers[session_id] = peer

        @pc.on("datachannel")
        def on_datachannel(channel):
            peer.attach_channel(channel)

            @channel.on("message")
            def on_message(message):
                try:
                    msg = json.loads(message)
                except (TypeError, ValueError):
                    return
                if msg.get("type") == "ping":
                    peer.send({"type": "pong"})

        @pc.on("track")
        def on_track(track):
            if track.kind == "audio":
                peer.spawn(self._consume(peer, track))

        @pc.on("connectionstatechange")
        async def on_state():
            metrics.inc(f"rtc.state.{pc.connectionState}")
            if pc.connectionState in ("failed", "closed"):
                if self.peers.get(session_id) is peer:
                    await self.close(session_id)

        await pc.setRemoteDescription(RTCSessionDescription(sdp=sdp, type=sdp_type))
        await pc.setLocalDescription(await pc.createAnswer())  # aiortc gathers ICE before returning
        metrics.inc("rtc.sessions_started")
        return {"sdp": pc.localDescription.sdp, "type": pc.localDescription.type}

    async def _consume(self, peer: Peer, track) -> None:
        import av
        from aiortc.mediastreams import MediaStreamError

        resampler = av.AudioResampler(format="s16", layout="mono", rate=16000)
        try:
            while True:
                frame = await track.recv()
                if time.monotonic() - peer.last_activity > IDLE_TIMEOUT_S:
                    peer.send({"type": "closed", "reason": "idle"})
                    peer.spawn(self.close(peer.session_id))
                    return
                for f in resampler.resample(frame):
                    if peer.busy:
                        continue  # half-duplex: ignore audio while a turn is in progress
                    pcm = bytes(f.planes[0])[: f.samples * 2]
                    for event in peer.segmenter.push(pcm):
                        if event[0] == "speech_start":
                            peer.send({"type": "vad", "state": "speech"})
                        elif event[0] == "utterance":
                            peer.busy = True
                            peer.spawn(self._turn(peer, event[1]))
                            break
        except MediaStreamError:
            utt = peer.segmenter.flush()
            if utt is not None and not peer.busy:
                await self._turn(peer, utt)  # don't lose the last sentence when the stream stops

    async def _turn(self, peer: Peer, utt) -> None:
        peer.last_activity = time.monotonic()
        try:
            if utt.duration_ms < MIN_UTTERANCE_MS:
                peer.send({"type": "vad", "state": "ignored"})
                return
            peer.send({"type": "processing", "duration_ms": utt.duration_ms})
            t0 = time.perf_counter()
            result = await asyncio.to_thread(_run_turn, peer.session_id, pcm_to_wav(utt.pcm))
            metrics.observe_ms("voice.utterance_to_reply", (time.perf_counter() - t0) * 1000)
            metrics.inc("turns.voice_live")
            peer.send({"type": "turn", "data": result})
        except voice.ASRFailure:
            peer.send({"type": "error", "message": "Sorry, I couldn't process that audio. Please try again or type."})
        except SessionGone:
            peer.send({"type": "closed", "reason": "session_ended"})
            asyncio.get_running_loop().create_task(self.close(peer.session_id))
        except Exception:  # noqa: BLE001 - never kill the stream on one bad turn
            log.exception("live voice turn failed")
            metrics.inc("rtc.turn_error")
            peer.send({"type": "error", "message": "Something went wrong. Please try again or type your message."})
        finally:
            peer.segmenter.reset()
            peer.busy = False
            peer.send({"type": "vad", "state": "listening"})

    async def close(self, session_id: str) -> None:
        peer = self.peers.pop(session_id, None)
        if peer is None:
            return
        current = asyncio.current_task()
        for task in list(peer.tasks):
            if task is not current:
                task.cancel()
        await peer.pc.close()
        metrics.inc("rtc.sessions_closed")

    def close_threadsafe(self, session_id: str) -> None:
        """For sync endpoints running in the threadpool (e.g. consent withdrawal)."""
        if self.loop is not None and session_id in self.peers:
            asyncio.run_coroutine_threadsafe(self.close(session_id), self.loop).result(timeout=10)

    async def close_all(self) -> None:
        for sid in list(self.peers):
            await self.close(sid)


manager = RtcManager()
