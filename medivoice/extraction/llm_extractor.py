"""Optional LLM extraction pass. Strictly validated: each value must quote evidence that
literally exists in the utterance, otherwise it is discarded (hallucination guard, PRD §8, §13)."""
from __future__ import annotations

from ..llm import client
from ..speech.normalize import normalize_text
from .extractor import FieldCandidate
from .fields import ALL_FIELDS

SYSTEM = (
    "You extract patient-reported facts from one utterance of a medical intake conversation. "
    "Only extract what the patient explicitly said. Never diagnose, never infer, never add facts. "
    "For every item, 'evidence' must be an exact substring copied from the utterance. "
    "If unsure, omit the item. Allowed fields: " + ", ".join(ALL_FIELDS) + "."
)
SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["items"],
    "properties": {
        "items": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["field", "value", "evidence", "confidence"],
                "properties": {
                    "field": {"type": "string", "enum": ALL_FIELDS},
                    "value": {"type": "string"},
                    "evidence": {"type": "string"},
                    "confidence": {"type": "number"},
                },
            },
        }
    },
}


def extract_llm(normalized_text: str, pending_field: str | None) -> list[FieldCandidate]:
    if not client.enabled():
        return []
    user = f"Question just asked about: {pending_field or 'none'}\nUtterance: {normalized_text}"
    try:
        out = client.chat_json(SYSTEM, user, SCHEMA)
    except client.LLMUnavailable:
        return []
    result = []
    for item in out.get("items", []):
        evidence = normalize_text(item.get("evidence", ""))
        idx = normalized_text.find(evidence) if evidence else -1
        if idx < 0 or item.get("field") not in ALL_FIELDS or not item.get("value", "").strip():
            continue  # unsupported by transcript → rejected
        conf = max(0.0, min(float(item.get("confidence", 0.5)), 0.7))  # LLM never outranks a confirmed rule
        result.append(FieldCandidate(item["field"], item["value"].strip()[:200], conf, idx, idx + len(evidence),
                                     evidence, extractor="llm"))
    return result
