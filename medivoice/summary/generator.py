"""Clinician handoff summary (PRD FR-07, §5 clinician journey, §13).

Deterministic and evidence-linked: every statement comes from a stored intake field with transcript
span pointers. Patient-reported facts, unknowns and unresolved questions are kept in separate sections,
and every item carries an `origin` so clinicians can see which statements are AI-generated.
"""
from __future__ import annotations

from ..extraction.fields import LABELS, REQUIRED_FIELDS
from ..models import IntakeSession

DISCLAIMER = ("AI-generated draft built only from patient-reported information. It is not a diagnosis or a "
              "clinical assessment and must be reviewed by a clinician.")
GENERATOR_VERSION = "summary-2026.12.0"


def _origin(f) -> str:
    if f.extractor == "clinician":
        return "clinician_edited"
    if f.extractor == "patient_correction":
        return "patient_corrected"
    if f.confirmed_by_user:
        return "ai_extracted_patient_confirmed"
    return "ai_extracted_unconfirmed"


def _evidence(f, segments_by_id) -> list[dict]:
    out = []
    for span in f.transcript_span_ids or []:
        seg = segments_by_id.get(span.get("segment_id"))
        if seg is None:
            continue
        text = seg.normalized_text or ""
        out.append({"segment_id": seg.id, "start": span.get("start"), "end": span.get("end"),
                    "quote": text[span.get("start", 0):span.get("end", len(text))]})
    return out


def build_summary(session: IntakeSession) -> dict:
    labels = LABELS["en"]
    segments_by_id = {s.id: s for s in session.segments}
    active = [f for f in session.fields if f.status != "removed"]
    reported, negatives, unknowns = [], [], []

    for f in sorted(active, key=lambda x: (REQUIRED_FIELDS.index(x.field_name)
                                           if x.field_name in REQUIRED_FIELDS else 99, x.created_at)):
        item = {
            "field_id": f.id, "field": f.field_name, "label": labels.get(f.field_name, f.field_name),
            "value": f.value, "confidence": round(f.confidence, 2), "confirmed_by_user": f.confirmed_by_user,
            "reviewed_by_clinician": f.reviewed_by_clinician, "origin": _origin(f),
            "uncertain": (f.confidence < 0.7 and not f.confirmed_by_user and f.extractor not in
                          ("clinician", "patient_correction")),
            "evidence": _evidence(f, segments_by_id),
        }
        if f.status in ("unknown", "declined"):
            unknowns.append({"field": f.field_name, "label": item["label"],
                             "reason": "patient did not know" if f.status == "unknown" else
                             ("patient declined to answer" if f.status == "declined" else "not provided")})
        elif f.field_name == "denied_symptoms":
            negatives.append(item)
        elif f.value:
            reported.append(item)

    captured = {i["field"] for i in reported} | {u["field"] for u in unknowns}
    for name in REQUIRED_FIELDS:
        if name not in captured:
            unknowns.append({"field": name, "label": labels[name], "reason": "not collected"})

    unresolved, education = [], []
    patient_by_seq = {s.seq: s for s in session.segments if s.speaker == "patient"}
    for seg in session.segments:
        meta = seg.meta or {}
        if seg.speaker != "assistant":
            continue
        q = patient_by_seq.get(seg.seq - 1)
        q_text = q.original_text if q else None
        if meta.get("intent") == "medication_advice" or meta.get("education_abstained"):
            unresolved.append({"question": q_text, "reason": "medication question — needs clinician"
                               if meta.get("intent") == "medication_advice" else "no approved source available"})
        elif seg.citations:
            education.append({"question": q_text, "citations": seg.citations})

    safety = [{"event_id": e.id, "rule_id": e.rule_id, "rule_version": e.rule_version, "severity": e.severity,
               "action": e.user_facing_action, "negated": e.negated, "outcome": e.escalation_outcome,
               "at": e.created_at.isoformat()} for e in session.safety_events]

    by_field: dict[str, list[dict]] = {}
    for i in reported:
        by_field.setdefault(i["field"], []).append(i)

    def fmt(name: str) -> str:
        vals = by_field.get(name)
        if not vals:
            return "unknown"
        return ", ".join(v["value"] + ("" if not v["uncertain"] else " (unconfirmed)") for v in vals)

    narrative = (
        f"Patient-reported main concern: {fmt('chief_complaint')}. Symptoms: {fmt('symptoms')}. "
        f"Onset: {fmt('onset')}. Duration: {fmt('duration')}. Severity: {fmt('severity')}. "
        f"Medicines: {fmt('medications')}. Allergies: {fmt('allergies')}. Health conditions: {fmt('history')}. "
        f"Patient's goal: {fmt('patient_goal')}."
    )
    if negatives:
        narrative += " Patient denies: " + ", ".join(n["value"] for n in negatives) + "."
    if safety:
        narrative += " Safety rules were triggered during the conversation — see safety events."

    return {
        "disclaimer": DISCLAIMER,
        "generator": GENERATOR_VERSION,
        "session": {"session_id": session.id, "language": session.language,
                    "started_at": session.created_at.isoformat(), "status": session.status},
        "narrative": narrative,
        "narrative_origin": "ai_generated",
        "patient_reported": reported,
        "pertinent_negatives": negatives,
        "unknowns": unknowns,
        "unresolved_questions": unresolved,
        "safety_events": safety,
        "education_provided": education,
        "clinician_notes": None,
    }
