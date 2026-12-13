"""Controlled conversation turn graph (PRD §7 LangGraph orchestration, §8 workflow, FR-04).

    safety ──► extract ──┬─(escalation / safety confirmation)──────────────► respond
                         └─► educate ──► plan (bounded follow-up policy) ──► respond

The graph is pure: it reads conversation control state and returns decisions; persistence happens in
`conversation.service`. LangGraph executes it when installed; otherwise an equivalent built-in runner does.
"""
from __future__ import annotations

import re
from typing import Any, TypedDict

from ..config import get_settings
from ..extraction import extractor as rx
from ..extraction.fields import LABELS, REQUIRED_FIELDS
from ..extraction.llm_extractor import extract_llm
from ..llm import client as llm
from ..rag.service import rag_service
from ..safety import engine as safety
from . import templates as T

RESOLVED = {"captured", "unknown", "declined"}


class TurnState(TypedDict, total=False):
    # inputs
    text: str  # normalized patient utterance
    lang: str  # reply language: en | ur | ur-Latn
    region: str
    control: dict  # ephemeral control state (counters, pending question)
    field_status: dict  # field_name → status already stored
    # outputs
    safety_matches: list
    escalation: dict | None
    confirm_request: dict | None
    confirm_cleared: bool
    consumed_by_confirm: bool
    intent: str  # intake | education | medication_advice
    candidates: list
    education: Any
    next_field: str | None
    repeat: bool
    stage: str
    mark_unknown: list
    response: str


# ------------------------------------------------------------------------------------ nodes
def safety_node(s: TurnState) -> dict:
    ctrl = s["control"]
    text = s["text"]
    out: dict = {"safety_matches": [], "escalation": None, "confirm_request": None, "confirm_cleared": False,
                 "consumed_by_confirm": False}

    pending = ctrl.get("pending_confirm")
    if pending:
        rule = next(r for r in safety.load_rules()["rules"] if r["id"] == pending)
        as_match = safety.SafetyMatch(rule["id"], rule["title"], rule["severity"], rule["action"], [text], False)
        if re.search(T.YES_RE, text):
            out["consumed_by_confirm"] = True
            out["safety_matches"].append(as_match)
            out["escalation"] = safety.escalation_payload(as_match, s["lang"], s.get("region"))
            ctrl["pending_confirm"] = None
        elif re.search(T.NO_RE, text) and len(text) < 25:
            out["consumed_by_confirm"] = True
            out["confirm_cleared"] = True
            ctrl["pending_confirm"] = None
            ctrl["cleared_confirms"] = sorted(set(ctrl.get("cleared_confirms", [])) | {pending})
        else:
            ctrl["confirm_asks"] = ctrl.get("confirm_asks", 0) + 1
            if ctrl["confirm_asks"] >= 2:
                # Still unclear after asking twice → be conservative and give the escalation guidance.
                out["safety_matches"].append(as_match)
                out["escalation"] = safety.escalation_payload(as_match, s["lang"], s.get("region"))
                ctrl["pending_confirm"] = None
            else:
                out["confirm_request"] = safety.escalation_payload(
                    safety.SafetyMatch(rule["id"], rule["title"], rule["severity"], "confirm", [], True),
                    s["lang"], s.get("region"))

    # A bare yes/no reply to the confirmation is not re-evaluated together with the previous utterance.
    context = None if out["consumed_by_confirm"] else ctrl.get("last_patient_text")
    result = safety.evaluate(text, context=context)
    out["safety_matches"].extend(m for m in result.matches
                                 if not (m.action == "confirm" and m.rule_id in ctrl.get("cleared_confirms", [])))
    top = result.top
    if top and result.escalate and out["escalation"] is None:
        # Non-negated red flags always escalate, even if a negated mention was cleared earlier.
        out["escalation"] = safety.escalation_payload(top, s["lang"], s.get("region"))
    elif (top and top.action == "confirm" and out["escalation"] is None and not ctrl.get("pending_confirm")
          and top.rule_id not in ctrl.get("cleared_confirms", [])):
        ctrl["pending_confirm"] = top.rule_id
        ctrl["confirm_asks"] = 0
        out["confirm_request"] = safety.escalation_payload(top, s["lang"], s.get("region"))
    out["control"] = ctrl
    return out


def extract_node(s: TurnState) -> dict:
    text = s["text"]
    ctrl = s["control"]
    if s.get("consumed_by_confirm"):
        return {"intent": "intake", "candidates": []}
    if rx.is_medication_advice_request(text):
        intent = "medication_advice"
    elif rx.is_question(text):
        intent = "education"
    else:
        intent = "intake"
    first_turn = ctrl.get("patient_turns", 0) == 0 and s["field_status"].get("chief_complaint") not in RESOLVED
    cands = rx.extract(text, ctrl.get("pending_field"), first_turn)
    have = {(c.field_name, (c.value or "").lower()) for c in cands}
    for c in extract_llm(text, ctrl.get("pending_field")):
        if (c.field_name, c.value.lower()) not in have and not any(x.field_name == c.field_name and
                                                                   c.field_name not in ("symptoms", "medications",
                                                                                        "allergies", "history",
                                                                                        "denied_symptoms") for x in cands):
            cands.append(c)
    return {"intent": intent, "candidates": cands}


def educate_node(s: TurnState) -> dict:
    if s.get("intent") != "education":
        return {"education": None}
    return {"education": rag_service.answer(s["text"], s["lang"])}


def plan_node(s: TurnState) -> dict:
    settings = get_settings()
    ctrl = s["control"]
    statuses = dict(s["field_status"])
    for c in s.get("candidates", []):
        if c.status in ("unknown", "declined"):
            statuses.setdefault(c.field_name, c.status)
        elif c.value:
            statuses[c.field_name] = "captured"

    asks = ctrl.setdefault("asks", {})
    mark_unknown = []
    next_field = None
    for f in REQUIRED_FIELDS:
        if statuses.get(f) in RESOLVED:
            continue
        if asks.get(f, 0) >= settings.max_asks_per_field:
            mark_unknown.append(f)  # asked enough — record as unknown rather than guess
            continue
        next_field = f
        break
    if ctrl.get("followups", 0) >= settings.max_followups:
        mark_unknown += [f for f in REQUIRED_FIELDS if statuses.get(f) not in RESOLVED and f not in mark_unknown]
        next_field = None

    repeat = next_field is not None and next_field == ctrl.get("pending_field")
    if next_field:
        asks[next_field] = asks.get(next_field, 0) + 1
        ctrl["followups"] = ctrl.get("followups", 0) + 1
    ctrl["pending_field"] = next_field
    return {"control": ctrl, "next_field": next_field, "repeat": repeat, "mark_unknown": mark_unknown,
            "stage": "intake" if next_field else "review"}


def display_value(value: str, lang: str) -> str:
    """Patient-facing translation of canonical lexicon terms; free text is echoed unchanged."""
    if lang == "en":
        return value
    return rx.lexicon().get("display", {}).get(value, {}).get(lang, value)


def respond_node(s: TurnState) -> dict:
    lang = s["lang"]
    parts: list[str] = []
    if s.get("confirm_cleared"):
        parts.append(T.CONFIRM_CLEARED[lang])
    if s.get("escalation"):
        return {"response": " ".join(parts + [s["escalation"]["message"]])}
    if s.get("confirm_request"):
        return {"response": " ".join(parts + [s["confirm_request"]["message"]])}

    if s.get("intent") == "medication_advice":
        parts.append(T.MED_ADVICE_REFUSAL[lang])
    elif s.get("education") is not None:
        parts.append(s["education"].text)

    noted = []
    for c in s.get("candidates", []):
        if c.value and c.status == "captured" and c.field_name not in ("chief_complaint",):
            label = LABELS[lang].get(c.field_name, c.field_name)
            noted.append(f"{label}: {display_value(c.value, lang)}")
    if noted:
        parts.append(T.NOTED[lang].format(items="; ".join(noted[:4])))

    nf = s.get("next_field")
    if nf:
        q = T.QUESTIONS[nf][lang]
        parts.append((T.REPEAT_PREFIX[lang] + q) if s.get("repeat") and not noted else q)
    elif s.get("stage") == "review":
        parts.append(T.REVIEW[lang])
    return {"response": " ".join(parts)}


def _route_after_extract(s: TurnState) -> str:
    return "respond" if (s.get("escalation") or s.get("confirm_request")) else "educate"


# ------------------------------------------------------------------------------------ runners
def _build_langgraph():
    try:
        from langgraph.graph import END, StateGraph
    except ImportError:
        return None
    g = StateGraph(TurnState)
    for name, fn in (("safety", safety_node), ("extract", extract_node), ("educate", educate_node),
                     ("plan", plan_node), ("respond", respond_node)):
        g.add_node(name, fn)
    g.set_entry_point("safety")
    g.add_edge("safety", "extract")
    g.add_conditional_edges("extract", _route_after_extract, {"respond": "respond", "educate": "educate"})
    g.add_edge("educate", "plan")
    g.add_edge("plan", "respond")
    g.add_edge("respond", END)
    return g.compile()


_GRAPH = _build_langgraph()
ORCHESTRATOR = "langgraph" if _GRAPH is not None else "builtin-state-machine"


def run_turn(state: TurnState) -> TurnState:
    if _GRAPH is not None:
        return _GRAPH.invoke(state)
    s: TurnState = dict(state)  # type: ignore[assignment]
    s.update(safety_node(s))
    s.update(extract_node(s))
    if _route_after_extract(s) == "educate":
        s.update(educate_node(s))
        s.update(plan_node(s))
    s.update(respond_node(s))
    return s


def versions() -> dict:
    return {
        "orchestrator": ORCHESTRATOR,
        "ruleset": safety.load_rules()["version"],
        "extractor": rx.EXTRACTOR_VERSION,
        "lexicon": rx.lexicon()["version"],
        "llm": llm.model_version(),
        "prompt": llm.PROMPT_VERSION,
        "rag_index": rag_service.index_version,
    }
