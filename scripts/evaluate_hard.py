#!/usr/bin/env python3
"""Evaluate P2/P3 hard/challenge runs and print the requested metrics.

This script only reads existing result JSONL files produced by
``llm_rtf.evaluate``; it never modifies raw rows.  It emits strict exact-match
metrics plus type-wise, pair-accuracy, position-sensitivity and metadata summaries.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from llm_rtf.hard_metrics import summarize_rows  # noqa: E402


def _scan_latest(path: Path) -> list[dict]:
    latest: dict[str, dict] = {}
    with path.open(encoding="utf-8") as f:
        for line in f:
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(r, dict) and r.get("sample_id"):
                latest[r["sample_id"]] = r
    return list(latest.values())


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs-dir", required=True)
    parser.add_argument("--out", default=None)
    parser.add_argument("--run-id", default=None, help="Optional specific run id; default: all manifests in runs-dir")
    args = parser.parse_args(argv)
    runs_dir = Path(args.runs_dir)
    manifests = []
    for p in sorted(runs_dir.glob("*.manifest.json")):
        m = json.loads(p.read_text(encoding="utf-8"))
        if args.run_id and m.get("run_id") != args.run_id:
            continue
        results = runs_dir / f"{m['run_id']}.results.jsonl"
        if results.exists():
            manifests.append((m, results))
    if not manifests:
        raise SystemExit(f"no result+manifest pairs found in {runs_dir}")
    by_variant: dict[str, list[dict]] = defaultdict(list)
    for m, results in manifests:
        rows = _scan_latest(results)
        variant = (m.get("serving_metadata") or {}).get("variant") or m.get("variant") or m.get("run_id")
        by_variant[str(variant)].extend(rows)
    out = {}
    for variant, rows in sorted(by_variant.items()):
        # If multiple deployments are combined under one label, keep rows distinct
        # by their own variant metadata where present.
        out[variant] = summarize_rows(rows)
    payload = {"schema": "llm-rtf-hard-evaluation/v1", "runs_dir": str(runs_dir), "variants": out}
    text = json.dumps(payload, indent=2, ensure_ascii=False)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
