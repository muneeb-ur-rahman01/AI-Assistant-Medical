"""ASR benchmark (PRD §7 "benchmark alternatives before selection", §11 ASR quality).

Manifest: JSON Lines, one consented, reference-transcribed clip per line:
  {"audio": "clips/001.wav", "reference": "mujhe kal se bukhar hai", "language": "ur-Latn",
   "accent": "punjabi", "condition": "street_noise", "code_switched": true}

Usage:
  python -m medivoice.evaluation.asr_benchmark manifest.jsonl [--model small] [--out report.json]

Reports WER / CER pooled per language, accent, noise condition and code-switching, plus real-time
factor, and checks config/release_thresholds.yaml.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import defaultdict
from pathlib import Path

from ..config import load_yaml
from .metrics import cer_counts, percentile, wer_counts


def _audio_seconds(path: Path) -> float | None:
    try:
        import wave

        with wave.open(str(path)) as w:
            return w.getnframes() / w.getframerate()
    except Exception:  # noqa: BLE001 - non-WAV formats: duration unknown
        return None


def score(rows: list[dict]) -> dict:
    """rows: dicts with reference, hypothesis and grouping keys. Pure function (unit-tested)."""
    groups: dict[str, dict] = defaultdict(lambda: {"we": 0, "wn": 0, "ce": 0, "cn": 0, "n": 0})
    for r in rows:
        we, wn = wer_counts(r["reference"], r["hypothesis"])
        ce, cn = cer_counts(r["reference"], r["hypothesis"])
        keys = ["overall", f"language={r.get('language')}", f"condition={r.get('condition', 'unknown')}",
                f"accent={r.get('accent', 'unknown')}", f"code_switched={bool(r.get('code_switched'))}"]
        for k in keys:
            g = groups[k]
            g["we"] += we
            g["wn"] += wn
            g["ce"] += ce
            g["cn"] += cn
            g["n"] += 1
    return {k: {"clips": g["n"], "wer": round(g["we"] / g["wn"], 4) if g["wn"] else None,
                "cer": round(g["ce"] / g["cn"], 4) if g["cn"] else None} for k, g in sorted(groups.items())}


def check_gates(groups: dict) -> dict:
    th = load_yaml("release_thresholds.yaml")["asr"]
    out = {}
    for metric in ("wer", "cer"):
        for lang, limit in th[f"max_{metric}"].items():
            g = groups.get(f"language={lang}")
            if g is None:
                continue
            status = "not_set" if limit is None else ("pass" if g[metric] is not None and g[metric] <= limit else "fail")
            out[f"{metric}:{lang}"] = {"value": g[metric], "limit": limit, "status": status}
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("manifest")
    ap.add_argument("--model", default=None, help="faster-whisper model size/path (overrides ASR_MODEL)")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    if args.model:
        os.environ["ASR_MODEL"] = args.model
    from ..speech import asr

    if not asr.available():
        print("faster-whisper is not installed: pip install -r requirements-ai.txt", file=sys.stderr)
        return 2
    base = Path(args.manifest).parent
    rows, rtfs = [], []
    for line in Path(args.manifest).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        item = json.loads(line)
        path = base / item["audio"]
        t0 = time.perf_counter()
        result = asr.transcribe(path.read_bytes(), item.get("language"))
        elapsed = time.perf_counter() - t0
        dur = _audio_seconds(path)
        if dur:
            rtfs.append(elapsed / dur)
        rows.append({**item, "hypothesis": result.text, "asr_confidence": result.confidence,
                     "detected_language": result.language, "seconds": round(elapsed, 3)})
    groups = score(rows)
    report = {"model": rows[0].get("model") if rows else None, "clips": len(rows), "groups": groups,
              "real_time_factor_p50": percentile(rtfs, 0.5), "real_time_factor_p95": percentile(rtfs, 0.95),
              "gates": check_gates(groups), "rows": rows}
    text = json.dumps(report, indent=2, ensure_ascii=False)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}, indent=2, ensure_ascii=False))
    return 1 if any(g["status"] == "fail" for g in report["gates"].values()) else 0


if __name__ == "__main__":
    sys.exit(main())
