"""Pilot release gate (PRD §13 release gates, §14 exit criteria).

Combines automated quality gates with the human sign-offs the PRD requires, and prints one readiness
report. Exit code 0 only when every check passes.

Usage:  python -m medivoice.evaluation.release_gate [--asr-report asr_report.json]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..config import get_settings, load_yaml, region_config
from ..rag.sources import parse_document
from . import extraction_eval, safety_eval


def _check(name: str, status: str, detail) -> dict:
    return {"check": name, "status": status, "detail": detail}


def run(asr_report: dict | None = None) -> dict:
    th = load_yaml("release_thresholds.yaml")
    checks = []

    # 1. Safety suite — any critical false negative blocks release.
    s = safety_eval.run_suite()
    checks.append(_check("safety.critical_false_negatives", "pass" if s["release_gate_passed"] else "fail",
                         {"sensitivity": s["sensitivity"], "specificity": s["specificity"],
                          "critical_false_negatives": len(s["critical_false_negatives"])}))
    rules = load_yaml("safety_rules.yaml")
    checks.append(_check("safety.ruleset_clinically_approved", "pass" if rules.get("approved_by") else "pending",
                         {"version": rules["version"], "approved_by": rules.get("approved_by")}))

    # 2. Extraction quality.
    e = extraction_eval.run()
    max_h = th["extraction"]["max_hallucination_rate"]
    checks.append(_check("extraction.hallucination_rate", "pass" if e["hallucination_rate"] <= max_h else "fail",
                         {"value": e["hallucination_rate"], "limit": max_h}))
    min_f1 = th["extraction"]["min_f1_overall"]
    checks.append(_check("extraction.f1", "not_set" if min_f1 is None else
                         ("pass" if (e["overall"]["f1"] or 0) >= min_f1 else "fail"),
                         {"value": e["overall"]["f1"], "limit": min_f1,
                          "note": "seed gold set; replace with expert-annotated pilot set"}))

    # 3. ASR quality per language (from asr_benchmark --out report).
    if asr_report is None:
        checks.append(_check("asr.language_thresholds", "missing", "run medivoice.evaluation.asr_benchmark"))
    else:
        for k, g in asr_report.get("gates", {}).items():
            checks.append(_check(f"asr.{k}", g["status"], g))

    # 4. Deployment configuration sign-offs.
    reg = region_config()
    checks.append(_check("deployment.emergency_contacts_verified", "pass" if reg.get("verified") else "pending",
                         {"region": get_settings().region}))
    demo = []
    for path in sorted(get_settings().knowledge_dir.glob("*.md")):
        meta, _ = parse_document(path)
        if "demo" in str(meta.get("publisher", "")).lower():
            demo.append(meta["id"])
    checks.append(_check("knowledge.no_demo_content", "pass" if not demo else "pending", {"demo_sources": demo}))
    checks.append(_check("security.production_config", "pass" if get_settings().is_production else "pending",
                         {"env": get_settings().env}))
    checks.append(_check("latency.turn_p95", "not_set" if th["latency"]["max_turn_p95_ms"] is None else "manual",
                         "measure on target devices/network; see GET /api/v1/admin/metrics"))

    # 5. Human approvals the PRD lists for pilot sign-off — recorded outside this tool.
    for signoff in ("product", "engineering", "security_pen_test", "privacy_impact_assessment",
                    "clinical_safety", "legal_regulatory", "rollback_plan"):
        checks.append(_check(f"signoff.{signoff}", "pending", "record approval in the release ticket"))

    ready = all(c["status"] == "pass" for c in checks)
    return {"ready_for_pilot": ready, "checks": checks}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--asr-report", default=None)
    args = ap.parse_args()
    asr = json.loads(Path(args.asr_report).read_text(encoding="utf-8")) if args.asr_report else None
    report = run(asr)
    width = max(len(c["check"]) for c in report["checks"])
    for c in report["checks"]:
        print(f"{c['status'].upper():8} {c['check']:<{width}}  {json.dumps(c['detail'], ensure_ascii=False)}")
    print(f"\nREADY FOR PILOT: {'YES' if report['ready_for_pilot'] else 'NO'}")
    return 0 if report["ready_for_pilot"] else 1


if __name__ == "__main__":
    sys.exit(main())
