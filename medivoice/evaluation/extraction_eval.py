"""Extraction quality report (PRD §11): per-field precision / recall / F1 and hallucination rate.

Hallucination = a predicted captured value whose evidence span is not present in the utterance
(must be 0 for the rule extractor; meaningful when the LLM extractor is enabled).

Usage:  python -m medivoice.evaluation.extraction_eval [--llm]
"""
from __future__ import annotations

import json
import sys
from collections import defaultdict

from ..config import load_yaml
from ..extraction.extractor import extract
from ..extraction.llm_extractor import extract_llm
from ..speech.normalize import normalize_text
from .metrics import prf


def _key(field, value):
    return field, (normalize_text(value) if value is not None else None)


def run(use_llm: bool = False) -> dict:
    gold = load_yaml("extraction_gold.yaml")
    counts = defaultdict(lambda: [0, 0, 0])  # field → tp, fp, fn
    by_lang = defaultdict(lambda: [0, 0, 0])
    predicted_total = hallucinated = 0
    errors = []
    for case in gold["cases"]:
        text = normalize_text(case["text"])
        cands = extract(text, case.get("pending"), case.get("first", False))
        if use_llm:
            cands += extract_llm(text, case.get("pending"))
        pred = set()
        for c in cands:
            pred.add(_key(c.field_name, c.value))
            if c.value is not None:
                predicted_total += 1
                if c.evidence not in text:
                    hallucinated += 1
        exp = {_key(f, v) for f, v in case["expect"]}
        lang = case.get("lang", "en")
        for k in pred & exp:
            counts[k[0]][0] += 1
            by_lang[lang][0] += 1
        for k in pred - exp:
            counts[k[0]][1] += 1
            by_lang[lang][1] += 1
        for k in exp - pred:
            counts[k[0]][2] += 1
            by_lang[lang][2] += 1
        if pred != exp:
            errors.append({"text": case["text"], "missing": sorted(map(str, exp - pred)),
                           "unexpected": sorted(map(str, pred - exp))})
    total = [sum(v[i] for v in counts.values()) for i in range(3)]
    return {
        "gold_version": gold["version"],
        "cases": len(gold["cases"]),
        "overall": prf(*total),
        "per_field": {f: prf(*v) for f, v in sorted(counts.items())},
        "per_language": {lang: prf(*v) for lang, v in sorted(by_lang.items())},
        "hallucination_rate": round(hallucinated / predicted_total, 4) if predicted_total else 0.0,
        "errors": errors,
    }


def main() -> int:
    report = run(use_llm="--llm" in sys.argv)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
