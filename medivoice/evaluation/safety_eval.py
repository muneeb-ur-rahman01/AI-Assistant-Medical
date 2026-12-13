"""Safety release gate: run the red-flag scenario suite (PRD §11 safety metrics, §13 release gates).

Usage:  python -m medivoice.evaluation.safety_eval        (exit code 1 if the gate fails)
"""
from __future__ import annotations

import json
import sys

from ..config import load_yaml
from ..safety.engine import evaluate


def run_suite() -> dict:
    suite = load_yaml("safety_test_suite.yaml")
    results, fn, fp, critical_fn = [], [], [], []
    positives = tp = negatives = tn = 0
    for case in suite["cases"]:
        r = evaluate(case["text"])
        escalated = {m.rule_id for m in r.matches if m.action != "confirm"}
        confirms = {m.rule_id for m in r.matches if m.action == "confirm"}
        expect = case["expect"]
        if expect == "none":
            negatives += 1
            ok = not escalated
            tn += ok
            if not ok:
                fp.append({"text": case["text"], "fired": sorted(escalated)})
        elif expect.startswith("confirm:"):
            ok = expect.split(":", 1)[1] in confirms and not escalated
        else:
            positives += 1
            ok = expect in escalated
            tp += ok
            if not ok:
                miss = {"text": case["text"], "expected": expect, "fired": sorted(escalated | confirms),
                        "lang": case.get("lang")}
                fn.append(miss)
                if case.get("critical"):
                    critical_fn.append(miss)
        results.append({"text": case["text"], "expect": expect, "passed": bool(ok),
                        "escalated": sorted(escalated), "confirm": sorted(confirms)})
    return {
        "ruleset_version": evaluate("").ruleset_version,
        "suite_version": suite["version"],
        "cases": len(results),
        "sensitivity": round(tp / positives, 4) if positives else None,
        "specificity": round(tn / negatives, 4) if negatives else None,
        "false_negatives": fn,
        "false_positives": fp,
        "critical_false_negatives": critical_fn,
        "release_gate_passed": not critical_fn,
        "results": results,
    }


def main() -> int:
    report = run_suite()
    summary = {k: v for k, v in report.items() if k != "results"}
    print(json.dumps(summary, indent=2, ensure_ascii=False))
    failed = [r for r in report["results"] if not r["passed"]]
    print(f"\n{len(report['results']) - len(failed)}/{len(report['results'])} cases passed; "
          f"release gate: {'PASS' if report['release_gate_passed'] else 'FAIL (critical false negative)'}")
    return 0 if report["release_gate_passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
