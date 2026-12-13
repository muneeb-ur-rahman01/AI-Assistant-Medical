"""Deterministic red-flag safety engine (PRD FR-06, §8, §10).

Runs independently of — and before — any generative model. It never relies on LLM output.
Conservative by design: a negated critical match is not discarded; it triggers a confirmation.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

from ..config import load_yaml, region_config
from ..nlp.matching import compile_pattern, match_concepts
from ..speech.normalize import normalize_text

SEVERITY_ORDER = {"critical": 0, "high": 1}


@dataclass
class SafetyMatch:
    rule_id: str
    title: str
    severity: str
    action: str  # emergency | crisis | urgent | confirm
    indicators: list[str]
    negated: bool


@dataclass
class SafetyResult:
    ruleset_version: str
    matches: list[SafetyMatch] = field(default_factory=list)

    @property
    def escalate(self) -> bool:
        return any(m.action in ("emergency", "crisis", "urgent") for m in self.matches)

    @property
    def top(self) -> SafetyMatch | None:
        active = [m for m in self.matches if m.action != "confirm"] or self.matches
        return min(active, key=lambda m: SEVERITY_ORDER.get(m.severity, 9)) if active else None


@lru_cache
def load_rules() -> dict:
    data = load_yaml("safety_rules.yaml")
    data["_exclude"] = [compile_pattern(p) for p in data.get("exclude", [])]
    return data


def _mask_exclusions(text: str, patterns: list[re.Pattern]) -> str:
    for p in patterns:
        text = p.sub(lambda m: " " * len(m.group(0)), text)
    return text


def evaluate(text: str, context: str | None = None) -> SafetyResult:
    """Evaluate the current utterance; `context` (previous patient utterance) catches split phrases."""
    rules = load_rules()
    result = SafetyResult(ruleset_version=rules["version"])
    current = _mask_exclusions(normalize_text(text), rules["_exclude"])
    combined = _mask_exclusions(normalize_text(context + " " + text), rules["_exclude"]) if context else None
    # Rules already present in the previous utterance on its own were handled on that turn; re-firing them
    # from context on every later turn would cause repeated alarms (alarm fatigue). Their *new* mentions in the
    # current utterance are still evaluated normally.
    previous_only = set()
    if context:
        prev = _mask_exclusions(normalize_text(context), rules["_exclude"])
        previous_only = {r["id"] for r in rules["rules"] if any(match_concepts(prev, t) for t in r["triggers"])}

    for rule in rules["rules"]:
        best = None
        candidates = [current]
        if combined and rule["id"] not in previous_only:
            candidates.append(combined)
        for candidate in candidates:
            for trigger in rule["triggers"]:
                cm = match_concepts(candidate, trigger)
                if cm and (best is None or (best.negated and not cm.negated)):
                    best = cm
            if best and not best.negated:
                break
        if best is None:
            continue
        if best.negated:
            if rule["severity"] != "critical":
                continue  # negated non-critical mention: no action
            action = "confirm"
        else:
            action = rule["action"]
        result.matches.append(SafetyMatch(rule["id"], rule["title"], rule["severity"], action,
                                          best.indicators, best.negated))
    return result


# ---------------------------------------------------------------- user-facing messages
_MESSAGES = {
    "emergency": {
        "en": "Your message mentions something that can be a medical emergency ({title}). I am not able to assess "
              "emergencies. Please call emergency services now or go to the nearest emergency department. "
              "If you are with someone, ask them to help you.",
        "ur": "آپ نے جو بتایا وہ ایک طبی ایمرجنسی ہو سکتی ہے۔ میں ایمرجنسی کا جائزہ نہیں لے سکتا۔ براہِ کرم ابھی "
              "ایمرجنسی سروس کو کال کریں یا قریبی ایمرجنسی میں جائیں۔ اگر کوئی آپ کے ساتھ ہے تو اس سے مدد مانگیں۔",
        "ur-Latn": "Aap ne jo bataya woh medical emergency ho sakti hai ({title}). Main emergency ka jaiza nahi le "
                   "sakta. Barah-e-karam abhi emergency service ko call karein ya qareebi emergency mein jaayein. "
                   "Agar koi aap ke saath hai to us se madad maangein.",
    },
    "crisis": {
        "en": "I'm really sorry you're feeling this way. You deserve support right now. If you might act on these "
              "thoughts or are in danger, please call emergency services now. You can also reach out to someone "
              "you trust and stay with them.",
        "ur": "مجھے بہت افسوس ہے کہ آپ ایسا محسوس کر رہے ہیں۔ آپ کو ابھی مدد ملنی چاہیے۔ اگر آپ خطرے میں ہیں تو براہِ کرم "
              "ابھی ایمرجنسی سروس کو کال کریں، اور کسی بھروسے والے شخص کے ساتھ رہیں۔",
        "ur-Latn": "Mujhe bohat afsos hai ke aap aisa mehsoos kar rahe hain. Aap ko abhi madad milni chahiye. Agar aap "
                   "khatre mein hain to barah-e-karam abhi emergency service ko call karein, aur kisi bharosay wale "
                   "shakhs ke saath rahein.",
    },
    "urgent": {
        "en": "What you describe ({title}) should be checked by a clinician soon. {urgent_text} "
              "If things get worse, call emergency services.",
        "ur": "آپ نے جو بتایا اسے جلد کسی ڈاکٹر کو دکھانا چاہیے۔ {urgent_text} اگر حالت بگڑے تو ایمرجنسی کو کال کریں۔",
        "ur-Latn": "Aap ne jo bataya ({title}) usay jald kisi doctor ko dikhana chahiye. {urgent_text} "
                   "Agar halat bigray to emergency ko call karein.",
    },
    "confirm": {
        "en": "Just to be safe: are you having {title_lower} right now? Please answer yes or no.",
        "ur": "احتیاط کے طور پر: کیا آپ کو ابھی یہ مسئلہ ہے — {title_lower}؟ براہِ کرم ہاں یا نہیں میں جواب دیں۔",
        "ur-Latn": "Ehtiyat ke taur par: kya aap ko abhi yeh masla hai — {title_lower}? Barah-e-karam haan ya nahi "
                   "mein jawab dein.",
    },
}


def escalation_payload(match: SafetyMatch, lang: str, region: str | None = None) -> dict:
    """Build the escalation message plus the region's configured emergency contacts."""
    reg = region_config(region)
    lang = lang if lang in ("en", "ur", "ur-Latn") else "en"
    text = _MESSAGES[match.action][lang].format(
        title=match.title, title_lower=match.title.lower(),
        urgent_text=reg["urgent_care_text"].get(lang, reg["urgent_care_text"]["en"]),
    )
    contacts = list(reg["emergency_contacts"])
    if match.action == "crisis":
        contacts = [c for c in reg.get("crisis_contacts", []) if c.get("number")] + contacts
    return {
        "action": match.action,
        "severity": match.severity,
        "rule_id": match.rule_id,
        "message": text,
        "contacts": contacts if match.action != "confirm" else [],
        "contacts_verified": bool(reg.get("verified")),
        "disclaimer": "MediVoice is not an emergency service and cannot dispatch help.",
    }
