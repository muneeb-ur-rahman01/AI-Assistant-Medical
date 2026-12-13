"""Lightweight language identification for English, Urdu (Arabic script) and Roman Urdu.

PRD §7: "Compact language-ID model plus ASR confidence and user-selected language fallback."
This heuristic identifier is the baseline; a trained compact model (e.g. fastText lid) can
replace `script_and_lexicon_scores` without changing callers.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

LANGS = ("en", "ur", "ur-Latn")

_ARABIC_SCRIPT = re.compile(r"[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")
_LATIN = re.compile(r"[A-Za-z]")
_WORD = re.compile(r"[a-z']+")

# High-frequency Roman Urdu function words / medical words that are not English words.
ROMAN_URDU = {
    "hai", "hain", "hay", "ho", "hoon", "hun", "mujhe", "mujhay", "mera", "meri", "mere", "aap", "ap",
    "kya", "kia", "nahi", "nahin", "nai", "se", "mein", "main", "ka", "ki", "ke", "ko", "aur", "lekin",
    "magar", "bohat", "bahut", "bohot", "zyada", "ziada", "thora", "thoda", "din", "raat", "subah",
    "kal", "aaj", "bukhar", "dard", "sar", "sir", "pait", "pet", "khansi", "saans", "sans", "seene",
    "seenay", "dawai", "dawa", "goli", "rahi", "raha", "rahe", "tha", "thi", "kab", "kitne", "kaise",
    "jab", "abhi", "chakkar", "ulti", "kamzori", "thakan", "gala", "nazla", "zukam", "sugar", "hafte",
    "mahine", "ghante", "pata", "maloom", "acha", "theek", "jee", "ji", "han", "haan", "bhi", "wala",
    "wali", "hua", "hui", "gaya", "gayi", "lag", "raha", "chahta", "chahti", "doctor", "sahab",
}
ENGLISH = {
    "i", "have", "has", "had", "the", "a", "an", "is", "am", "are", "was", "my", "me", "and", "but",
    "for", "since", "with", "pain", "fever", "cough", "days", "day", "week", "weeks", "it", "of",
    "to", "in", "on", "not", "no", "yes", "what", "how", "when", "headache", "taking", "allergic",
    "this", "that", "very", "feel", "feeling", "started", "yesterday", "morning", "night", "do",
    "can", "should", "about", "medicine", "hurts", "chest", "breath", "breathing",
}


@dataclass
class LangResult:
    language: str  # en | ur | ur-Latn | mixed
    confidence: float
    response_language: str  # one of LANGS — which template set to reply with
    scores: dict


def script_and_lexicon_scores(text: str) -> dict:
    arabic = len(_ARABIC_SCRIPT.findall(text))
    latin = len(_LATIN.findall(text))
    words = _WORD.findall(text.lower())
    ru = sum(1 for w in words if w in ROMAN_URDU)
    en = sum(1 for w in words if w in ENGLISH)
    return {"arabic_chars": arabic, "latin_chars": latin, "roman_urdu_words": ru, "english_words": en,
            "latin_words": len(words)}


def identify_language(text: str, user_selected: str | None = None, asr_language: str | None = None,
                      asr_confidence: float | None = None) -> LangResult:
    s = script_and_lexicon_scores(text)
    letters = s["arabic_chars"] + s["latin_chars"]
    fallback = user_selected if user_selected in LANGS else "en"
    if letters == 0:
        return LangResult(fallback, 0.0, fallback, s)

    arabic_ratio = s["arabic_chars"] / letters
    if arabic_ratio > 0.8:
        return LangResult("ur", min(1.0, 0.6 + arabic_ratio * 0.4), "ur", s)
    if 0.2 <= arabic_ratio <= 0.8:
        # Urdu script mixed with English loanwords (common code-switching).
        return LangResult("mixed", 0.6, "ur", s)

    ru, en = s["roman_urdu_words"], s["english_words"]
    if ru == 0 and en == 0:
        # Unknown vocabulary — trust ASR language if confident, else the user's selection.
        if asr_language == "ur" and (asr_confidence or 0) > 0.6:
            return LangResult("ur-Latn", 0.4, "ur-Latn", s)
        return LangResult(fallback, 0.3, fallback, s)
    total = ru + en
    if ru / total >= 0.7:
        return LangResult("ur-Latn", min(1.0, 0.5 + ru / max(s["latin_words"], 1)), "ur-Latn", s)
    if en / total >= 0.7:
        return LangResult("en", min(1.0, 0.5 + en / max(s["latin_words"], 1)), "en", s)
    # Code-switched Roman Urdu + English → reply in Roman Urdu unless the user chose otherwise.
    reply = user_selected if user_selected in LANGS else "ur-Latn"
    return LangResult("mixed", 0.5, reply, s)
