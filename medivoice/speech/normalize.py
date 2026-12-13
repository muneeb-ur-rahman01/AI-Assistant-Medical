"""Text normalization. The original transcript is always preserved separately (PRD FR-02)."""
from __future__ import annotations

import re
import unicodedata

# Arabic-script variants commonly mixed into Urdu text → canonical Urdu letters.
_URDU_CHAR_MAP = str.maketrans(
    {
        "ي": "ی",  # Arabic yeh → Farsi/Urdu yeh
        "ى": "ی",
        "ك": "ک",  # Arabic kaf → keheh
        "ۀ": "ۂ",
        # Extended Arabic-Indic (Urdu) and Arabic-Indic digits → ASCII
        **{chr(0x06F0 + i): str(i) for i in range(10)},
        **{chr(0x0660 + i): str(i) for i in range(10)},
    }
)
_DIACRITICS = re.compile(r"[ً-ٰٟ]")  # harakat — optional in Urdu writing


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "")
    text = text.translate(_URDU_CHAR_MAP)
    text = _DIACRITICS.sub("", text)
    text = text.replace("’", "'").replace("‘", "'")
    text = re.sub(r"\s+", " ", text).strip()
    return text.lower()
