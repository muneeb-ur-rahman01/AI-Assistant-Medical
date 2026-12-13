"""Metric helpers for PRD §11: WER/CER, precision/recall/F1, latency percentiles."""
from __future__ import annotations

import math
import re

from ..speech.normalize import normalize_text

_PUNCT = re.compile(r"[^\w\s']", re.UNICODE)


def _edit_distance(ref: list, hyp: list) -> int:
    prev = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        cur = [i] + [0] * len(hyp)
        for j, h in enumerate(hyp, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (r != h))
        prev = cur
    return prev[-1]


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", _PUNCT.sub(" ", normalize_text(text))).strip()


def wer_counts(reference: str, hypothesis: str) -> tuple[int, int]:
    ref, hyp = _clean(reference).split(), _clean(hypothesis).split()
    return _edit_distance(ref, hyp), len(ref)


def cer_counts(reference: str, hypothesis: str) -> tuple[int, int]:
    ref, hyp = _clean(reference).replace(" ", ""), _clean(hypothesis).replace(" ", "")
    return _edit_distance(list(ref), list(hyp)), len(ref)


def wer(reference: str, hypothesis: str) -> float:
    e, n = wer_counts(reference, hypothesis)
    return e / n if n else float(e > 0)


def cer(reference: str, hypothesis: str) -> float:
    e, n = cer_counts(reference, hypothesis)
    return e / n if n else float(e > 0)


def prf(tp: int, fp: int, fn: int) -> dict:
    p = tp / (tp + fp) if tp + fp else None
    r = tp / (tp + fn) if tp + fn else None
    f1 = 2 * p * r / (p + r) if p and r else (0.0 if p is not None and r is not None else None)
    return {"precision": _r(p), "recall": _r(r), "f1": _r(f1), "tp": tp, "fp": fp, "fn": fn}


def percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    k = (len(s) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return s[lo] if lo == hi else s[lo] + (s[hi] - s[lo]) * (k - lo)


def _r(x):
    return None if x is None else round(x, 4)
