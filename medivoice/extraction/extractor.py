"""Rule-based structured extraction with evidence spans (PRD FR-03, §13).

Every candidate carries the exact span of normalized transcript text it came from. Nothing is
inferred beyond what the patient said: unmatched answers are kept verbatim with low confidence
so the patient can confirm or correct them, and "don't know" answers become explicit unknowns.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

from ..config import load_yaml
from ..nlp.matching import compile_pattern, find_all, is_negated

EXTRACTOR_VERSION = "rules-2026.12.0"


@dataclass
class FieldCandidate:
    field_name: str
    value: str | None
    confidence: float
    start: int
    end: int
    evidence: str
    status: str = "captured"  # captured | unknown | declined | negated
    extractor: str = "rules"


# ----------------------------------------------------------------- vocabularies
_NUM = (r"(\d+(?:\.\d+)?|an?|one|two|three|four|five|six|seven|eight|nine|ten|few|a few|couple of|several"
        r"|ek|aik|do|teen|char|chaar|paa?nch|chay|chhe|saat|aath|nau|das|kuch|ایک|دو|تین|چار|پانچ|چھ|سات|آٹھ|نو|دس|کچھ)")
_UNIT = (r"(minutes?|hours?|hrs?|days?|weeks?|months?|years?|ghant[eay]|din|haft[ae]y?|hafton|mahin[ae]y?|saal|baras"
         r"|منٹ|گھنٹ[ےہ]|دن|ہفت[ےہ]|مہین[ےہ]|سال)")
DURATION_RE = re.compile(rf"(?<![a-z]){_NUM}\s*{_UNIT}(?![a-z])(\s*(se|say|سے|ago|pehle|پہلے))?")
ONSET_PATTERNS = [
    r"(since|from) (yesterday|last night|this morning|today|last week|last month|monday|tuesday|wednesday|thursday|friday|saturday|sunday)",
    r"(day before yesterday|yesterday|last night|this morning|this evening|earlier today|last week)",
    r"(suddenly|all of a sudden|gradually|slowly)",
    r"(started|began) (\w+ ){0,3}(ago|yesterday|today|morning|night)",
    r"(parso[nm]?|kal|aaj) ?(raat|subah|shaam|dopehar)? ?(se|say)",
    r"(pichl[ae]y? (hafte|mahine|haftay))",
    r"(achanak|ahista ahista|aahista)",
    r"(کل|آج|پرسوں) ?(رات|صبح|شام)? ?سے",
    r"(اچانک|آہستہ آہستہ)",
]
_SEVERITY_SCALE = re.compile(r"(?<![\d.])(10|[0-9])\s*(/|out of|mein se|me se|میں سے)\s*10")
_SEVERITY_WORDS = [
    ("severe", r"(severe|very bad|unbearable|terrible|worst|excruciating|really bad|bohat (zyada|ziada|tez|shadeed)"
               r"|shadeed|bardasht (nahi|nahin)|شدید|بہت زیادہ|برداشت نہیں)"),
    ("moderate", r"(moderate|medium|darmiyan[ae]|thora zyada|درمیانہ)"),
    ("mild", r"(mild|slight|a little|a bit|halk[ae]|thora|thoda|ہلکا|تھوڑا)"),
]
_ALLERGY_RE = [
    re.compile(r"allergic to ([a-z][a-z \-]{1,40}?)(?=$|[,.;]| and | but | aur )"),
    re.compile(r"allergy (to|from|with) ([a-z][a-z \-]{1,40}?)(?=$|[,.;]| and | but | aur )"),
    re.compile(r"([a-z][a-z\-]{2,30}) (se|say) allergy"),
    re.compile(r"(\S{2,30}) سے الرجی"),
]
_NONE_PATTERNS = {
    "allergies": r"(no (known )?allerg|not allergic|don'?t have any allerg|koi allergy (nahi|nahin)|allergy (nahi|nahin)|کوئی الرجی نہیں)",
    "medications": r"(no (medicine|medication|meds|tablets)|not (taking|on) any|don'?t take any|koi (dawai|dawa|goli) (nahi|nahin)|dawai (nahi|nahin) le|کوئی دوا نہیں)",
    "history": r"(no (medical|health|long.?term|chronic) (problem|condition|issue|illness)|no other (problem|illness)|koi (purani )?bimari (nahi|nahin)|کوئی (پرانی )?بیماری نہیں)",
}
_BARE_NO = re.compile(r"^(no|nope|none|nothing|nahi|nahin|nai|koi nahi|koi nahin|jee nahi|ji nahi|نہیں|کوئی نہیں)[.! ]*$")
_DONT_KNOW = re.compile(r"(i )?(don'?t|do not) know|not sure|no idea|can'?t remember|(pata|maloom|yaad) (nahi|nahin)"
                        r"|nahi pata|معلوم نہیں|پتہ نہیں|پتا نہیں|یاد نہیں")
_SKIP = re.compile(r"^(skip|pass|next|rather not say|prefer not|rehne do|chhoro|chodo|chhod do|اگلا|چھوڑیں)\b")
_GOAL_RE = [
    re.compile(r"(i (want|would like|need)|i'd like|i'm hoping) (to )?(?P<g>[^.?!]{3,80})"),
    re.compile(r"(?P<g>[^.?!]{3,60}) (chahta|chahti|chahte) (hoon|hun|hain|hai)"),
    re.compile(r"(?P<g>(an? )?(appointment|call ?back|second opinion|advice|information|prescription refill))"),
    re.compile(r"(?P<g>doctor (se|say) (milna|baat|mashwara)[^.?!]{0,30})"),
]
_QUESTION_RE = re.compile(
    r"^(what|how|why|which|is it|are there|can|could|should|does|do i|tell me|explain)\b|\?\s*$"
    r"|(kya hota|kya hai|kya hain|kaise|kyun|kyon|ke baare (mein|me)|bata(e|i|ai)?n|bataiye|bata sakt)"
    r"|کیا ہے|کیا ہوتا|کیسے|کیوں|کے بارے میں|بتائیں"
)
_MED_ADVICE_RE = re.compile(
    r"(should i take|can i take|which (medicine|tablet|drug|antibiotic)|what (medicine|tablet|drug|antibiotic)"
    r"|(dose|dosage)|how (much|many) .{0,20}(take|tablets|pills)|prescri|stop (taking|my (medicine|tablets|meds))"
    r"|increase my (dose|medicine)|kaun ?si (dawai|dawa|goli)|kitni (goli|goliyan)|dawai (bata|likh)"
    r"|کون سی دوا|کتنی گولی|دوا بتائیں|دوا لکھ)"
)


@lru_cache
def lexicon() -> dict:
    return load_yaml("clinical_lexicon.yaml")


def is_question(text: str) -> bool:
    return bool(_QUESTION_RE.search(text))


def is_medication_advice_request(text: str) -> bool:
    return bool(_MED_ADVICE_RE.search(text))


def _sym_candidates(text: str, group: str) -> list[FieldCandidate]:
    out: list[FieldCandidate] = []
    for canonical, patterns in lexicon()[group].items():
        hits = find_all(text, patterns)
        if not hits:
            continue
        # Prefer a non-negated occurrence; fall back to the first (negated) one.
        chosen = next((h for h in hits if not is_negated(text, h.start, h.end)), None)
        if chosen is not None:
            out.append(FieldCandidate(group, canonical, 0.85, chosen.start, chosen.end, chosen.text))
        elif group == "symptoms":
            h = hits[0]
            out.append(FieldCandidate("denied_symptoms", canonical, 0.8, h.start, h.end, h.text, status="captured"))
    return out


def _span_candidate(field: str, text: str, m: re.Match, value: str, conf: float) -> FieldCandidate:
    return FieldCandidate(field, value, conf, m.start(), m.end(), m.group(0))


def extract(text: str, pending_field: str | None = None, is_first_patient_turn: bool = False) -> list[FieldCandidate]:
    """Extract candidates from one normalized patient utterance."""
    text = text.strip()
    cands: list[FieldCandidate] = []
    if not text:
        return cands

    # 0. Explicit unknown / skip answers for the field we just asked about.
    if pending_field:
        if _SKIP.search(text):
            return [FieldCandidate(pending_field, None, 1.0, 0, len(text), text, status="declined")]
        if _DONT_KNOW.search(text) and len(text) < 60:
            return [FieldCandidate(pending_field, None, 1.0, 0, len(text), text, status="unknown")]

    # 1. Symptoms (+ pertinent negatives) and history from the lexicon.
    symptoms = _sym_candidates(text, "symptoms")
    cands += symptoms
    cands += [c for c in _sym_candidates(text, "history") if c.field_name == "history"]

    # 2. Duration / onset / severity.
    for m in DURATION_RE.finditer(text):
        is_ago = bool(m.group(3)) and m.group(4) in ("ago", "pehle", "پہلے")
        value = m.group(0).strip()
        cands.append(_span_candidate("onset" if is_ago else "duration", text, m, value, 0.85))
        if is_ago:  # "3 days ago" also tells us the duration
            cands.append(FieldCandidate("duration", f"{m.group(1)} {m.group(2)}", 0.7, m.start(), m.end(), m.group(0)))
    for p in ONSET_PATTERNS:
        for m in compile_pattern(p).finditer(text):
            cands.append(_span_candidate("onset", text, m, m.group(0).strip(), 0.8))
            break
    m = _SEVERITY_SCALE.search(text)
    if m:
        cands.append(_span_candidate("severity", text, m, f"{m.group(1)}/10", 0.9))
    elif pending_field == "severity" and re.fullmatch(r"\s*(10|[0-9])\s*[.!]?\s*", text):
        n = re.search(r"10|[0-9]", text).group(0)
        cands.append(FieldCandidate("severity", f"{n}/10", 0.85, 0, len(text), text))
    else:
        for level, pattern in _SEVERITY_WORDS:
            sm = compile_pattern(pattern).search(text)
            if sm and (pending_field == "severity" or symptoms):
                cands.append(_span_candidate("severity", text, sm, f"{level} (patient's words: \"{sm.group(0)}\")", 0.7))
                break

    # 3. Medications, allergies, history "none" answers.
    for field_name, pattern in _NONE_PATTERNS.items():
        nm = compile_pattern(pattern).search(text)
        if nm:
            cands.append(_span_candidate(field_name, text, nm, "none reported", 0.85))
    if not any(c.field_name == "medications" for c in cands):
        for h in find_all(text, lexicon()["medications"]):
            if not is_negated(text, h.start, h.end):
                cands.append(FieldCandidate("medications", h.text, 0.85, h.start, h.end, h.text))
    if not any(c.field_name == "allergies" for c in cands):
        for rx in _ALLERGY_RE:
            for am in rx.finditer(text):
                value = am.group(am.lastindex).strip()
                cands.append(FieldCandidate("allergies", value, 0.85, am.start(), am.end(), am.group(0)))

    # 4. Patient goal.
    for rx in _GOAL_RE:
        gm = rx.search(text)
        if gm:
            cands.append(FieldCandidate("patient_goal", gm.group("g").strip(), 0.75, gm.start(), gm.end(), gm.group(0)))
            break

    # 5. Chief complaint: the patient's own words, never a diagnosis.
    if pending_field == "chief_complaint" or is_first_patient_turn:
        positive = [c.value for c in symptoms if c.field_name == "symptoms"]
        if positive:
            first = min((c for c in symptoms if c.field_name == "symptoms"), key=lambda c: c.start)
            cands.append(FieldCandidate("chief_complaint", ", ".join(positive), 0.8, first.start,
                                        max(c.end for c in symptoms), text))
        elif not is_question(text) and len(text) > 3 and not any(c.value for c in cands):
            # Nothing structured recognised → keep the patient's own words (low confidence, for review).
            # If they told us other things (medicines, history…) the policy still asks for the main concern.
            cands.append(FieldCandidate("chief_complaint", text[:200], 0.5, 0, min(len(text), 200), text[:200]))

    # 6. Direct answer to the pending question that no rule understood → keep verbatim, low confidence.
    if pending_field and not any(c.field_name == pending_field for c in cands):
        if pending_field in ("medications", "allergies", "history") and _BARE_NO.match(text):
            cands.append(FieldCandidate(pending_field, "none reported", 0.8, 0, len(text), text))
        elif pending_field in ("medications", "allergies", "history", "patient_goal") and len(text) > 2 \
                and not is_question(text) and not _BARE_NO.match(text):
            cands.append(FieldCandidate(pending_field, text[:200], 0.5, 0, min(len(text), 200), text[:200]))

    return _dedupe(cands)


def _dedupe(cands: list[FieldCandidate]) -> list[FieldCandidate]:
    seen: dict[tuple, FieldCandidate] = {}
    for c in cands:
        key = (c.field_name, (c.value or "").lower())
        if key not in seen or c.confidence > seen[key].confidence:
            seen[key] = c
    # Single-valued fields: keep the highest-confidence candidate only.
    from .fields import MULTI_VALUED

    best: dict[str, FieldCandidate] = {}
    multi: list[FieldCandidate] = []
    for c in seen.values():
        if c.field_name in MULTI_VALUED:
            multi.append(c)
        elif c.field_name not in best or c.confidence > best[c.field_name].confidence:
            best[c.field_name] = c
    return multi + list(best.values())
