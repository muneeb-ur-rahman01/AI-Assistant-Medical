"""In-process operational metrics (PRD §11 latency & reliability). No PHI — counts and timings only.

Exposed at GET /api/v1/admin/metrics. In deployment, export the same values to Prometheus/OpenTelemetry.
"""
from __future__ import annotations

import threading
import time
from collections import Counter, defaultdict, deque

from .evaluation.metrics import percentile

WINDOW = 2000  # most recent samples kept per timer


class Metrics:
    def __init__(self):
        self._lock = threading.Lock()
        self.counters: Counter = Counter()
        self.timers: dict[str, deque] = defaultdict(lambda: deque(maxlen=WINDOW))
        self.started = time.time()

    def inc(self, name: str, n: int = 1) -> None:
        with self._lock:
            self.counters[name] += n

    def observe_ms(self, name: str, ms: float) -> None:
        with self._lock:
            self.timers[name].append(ms)

    def snapshot(self) -> dict:
        with self._lock:
            timers = {k: {"count": len(v), "p50_ms": _r(percentile(list(v), 0.5)),
                          "p95_ms": _r(percentile(list(v), 0.95)), "max_ms": _r(max(v) if v else None)}
                      for k, v in self.timers.items()}
            return {"uptime_s": round(time.time() - self.started), "counters": dict(self.counters), "timers": timers}

    def reset(self) -> None:
        with self._lock:
            self.counters.clear()
            self.timers.clear()


def _r(x):
    return None if x is None else round(x, 1)


metrics = Metrics()
