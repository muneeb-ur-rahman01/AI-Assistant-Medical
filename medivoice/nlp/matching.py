"""Deterministic multilingual pattern matching with clause-scoped negation detection.

Shared by the safety engine and the rule-based extractor. Handles English, Urdu script and
Roman Urdu. Urdu negation usually follows the predicate ("dard nahi hai"), English negation
precedes it ("no pain"), so both directions are checked within the same clause.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

# Clause boundaries limit negation scope: "no fever but chest pain" → chest pain is NOT negated.
_BREAKER = re.compile(
    r"[,.;!?،۔\n]|(?<![a-z])(but|however|although|though|lekin|magar|and|aur|except|phir bhi|while)(?![a-z])"
    r"|لیکن|مگر|اور"
)
_PRE_NEG = re.compile(
    r"(?<![a-z])(no|not|never|denies|deny|denied|without|don'?t|doesn'?t|didn'?t|isn'?t|haven'?t|hasn'?t"
    r"|free of|negative for|none)(?![a-z])"
)
_POST_NEG = re.compile(r"(?<![a-z])(nahi|nahin|nai|nahee|na|nhi)(?![a-z])|نہیں|(?<!\S)نہ(?!\S)")
_PRE_WINDOW = 40
_POST_WINDOW = 25


@dataclass(frozen=True)
class Hit:
    start: int
    end: int
    text: str


def compile_pattern(p: str) -> re.Pattern:
    """ASCII patterns get a leading word boundary (suffixes allowed: 'swell' matches 'swelling')."""
    if re.match(r"^[a-z0-9(\\]", p):
        return re.compile(r"(?<![a-z])" + p)
    return re.compile(p)


@lru_cache(maxsize=4096)
def _compiled(p: str) -> re.Pattern:
    return compile_pattern(p)


def find_all(text: str, patterns: list[str] | tuple[str, ...]) -> list[Hit]:
    hits = []
    for p in patterns:
        for m in _compiled(p).finditer(text):
            hits.append(Hit(m.start(), m.end(), m.group(0)))
    hits.sort(key=lambda h: (h.start, -h.end))
    return hits


def _pre_scope(text: str, start: int) -> str:
    window_start = max(0, start - _PRE_WINDOW)
    segment = text[window_start:start]
    last = None
    for last in _BREAKER.finditer(segment):
        pass
    return segment[last.end():] if last else segment


def _post_scope(text: str, end: int) -> str:
    segment = text[end:end + _POST_WINDOW]
    m = _BREAKER.search(segment)
    return segment[: m.start()] if m else segment


def is_negated(text: str, start: int, end: int) -> bool:
    return bool(_PRE_NEG.search(_pre_scope(text, start)) or _POST_NEG.search(_post_scope(text, end)))


@dataclass
class ConceptMatch:
    hits: list[Hit]
    start: int
    end: int
    negated: bool

    @property
    def indicators(self) -> list[str]:
        return [h.text for h in self.hits]


def match_concepts(text: str, concepts: list[list[str]], max_gap: int = 80) -> ConceptMatch | None:
    """All concepts must match. Returns a non-negated combination if one exists, otherwise a negated one.

    Each occurrence of the first concept is tried as an anchor; the nearest occurrence of every
    other concept (within `max_gap` characters) completes the combination.
    """
    hits_per_concept = [find_all(text, c) for c in concepts]
    if any(not h for h in hits_per_concept):
        return None
    best_negated: ConceptMatch | None = None
    for anchor in hits_per_concept[0]:
        chosen = [anchor]
        ok = True
        for other in hits_per_concept[1:]:
            nearest = min(other, key=lambda h: abs(h.start - anchor.start))
            if abs(nearest.start - anchor.start) > max_gap:
                ok = False
                break
            chosen.append(nearest)
        if not ok:
            continue
        start = min(h.start for h in chosen)
        end = max(h.end for h in chosen)
        cm = ConceptMatch(chosen, start, end, is_negated(text, start, end))
        if not cm.negated:
            return cm
        best_negated = best_negated or cm
    return best_negated
