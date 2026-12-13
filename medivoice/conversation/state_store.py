"""Ephemeral conversation state: Redis when configured (PRD §7), in-memory otherwise.

Only control state is kept here (question counters, pending question). Clinical content lives in the
encrypted database, so losing this state is safe — it is rebuilt with defaults.
"""
from __future__ import annotations

import json
import threading
from functools import lru_cache

from ..config import get_settings

TTL_SECONDS = 6 * 3600


def default_state() -> dict:
    return {"asks": {}, "followups": 0, "pending_field": None, "pending_confirm": None, "confirm_asks": 0,
            "last_patient_text": None, "patient_turns": 0, "lang": None}


class MemoryStore:
    def __init__(self):
        self._data: dict[str, dict] = {}
        self._lock = threading.Lock()

    def get(self, sid: str) -> dict:
        with self._lock:
            return json.loads(json.dumps(self._data.get(sid) or default_state()))

    def set(self, sid: str, state: dict) -> None:
        with self._lock:
            self._data[sid] = state

    def delete(self, sid: str) -> None:
        with self._lock:
            self._data.pop(sid, None)


class RedisStore:  # pragma: no cover - requires redis
    def __init__(self, url: str):
        import redis

        self.r = redis.Redis.from_url(url)

    def get(self, sid: str) -> dict:
        raw = self.r.get(f"mv:state:{sid}")
        return json.loads(raw) if raw else default_state()

    def set(self, sid: str, state: dict) -> None:
        self.r.setex(f"mv:state:{sid}", TTL_SECONDS, json.dumps(state))

    def delete(self, sid: str) -> None:
        self.r.delete(f"mv:state:{sid}")


@lru_cache
def get_store():
    url = get_settings().redis_url
    return RedisStore(url) if url else MemoryStore()
