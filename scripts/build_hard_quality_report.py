#!/usr/bin/env python3
"""Build the P2/P3 hard/challenge dataset quality report.

Combines the structural/ground-truth validation report with distribution
statistics computed directly from the generated JSONL files.  No LLM judge is used.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from llm_rtf.hard_config import HARD_VARIANTS, HARD_VARIANT_ORDER  # noqa: E402


def _load(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.open(encoding="utf-8") if l.strip()]


def _variant_quality(root: Path, variant: str) -> dict:
    meta = HARD_VARIANTS[variant]
    path = root / meta["directory"] / "eval.jsonl"
    rows = _load(path)
    types = Counter(r["metadata"].get("task_type") for r in rows)
    yn = Counter(r.get("expected_answer") for r in rows) if meta["probe"] == "P2" else None
    dist = Counter(r["metadata"].get("n_distractors") for r in rows)
    contexts = Counter(r["context_length"] for r in rows)
    positions = Counter(r["metadata"].get("evidence_position_pct") for r in rows)
    answer_lens = Counter(len(r.get("expected_answer") or "") for r in rows)
    pairs = defaultdict(list)
    for r in rows:
        pairs[r["metadata"]["pair_id"]].append(r)
    pair_errors = 0
    for pid, members in pairs.items():
        if len(members) != 2:
            pair_errors += 1
            continue
        a, b = sorted(members, key=lambda r: r["metadata"]["pair_member"])
        if a["expected_answer"] == b["expected_answer"]:
            pair_errors += 1
        if a["split"] != b["split"]:
            pair_errors += 1
    join_depths = Counter(r["metadata"].get("join_depth") for r in rows if r["metadata"].get("join_depth") is not None)
    target_counts = Counter(r["metadata"].get("target_count") for r in rows if r["metadata"].get("target_count") is not None)
    return {
        "variant": variant,
        "probe": meta["probe"],
        "tier": meta["tier"],
        "n": len(rows),
        "unique_sample_ids": len({r["sample_id"] for r in rows}),
        "unique_prompt_hashes": len({hashlib.sha256(r["prompt"].encode("utf-8")).hexdigest() for r in rows}),
        "task_type_distribution": dict(sorted(types.items())),
        "yes_no_distribution": dict(sorted(yn.items())) if yn else None,
        "mean_prompt_tokens": round(sum(k * v for k, v in contexts.items()) / len(rows), 2),
        "context_length_distribution": {str(k): v for k, v in sorted(contexts.items())},
        "position_distribution": {str(k): v for k, v in sorted(positions.items())},
        "distractor_count_distribution": {str(k): v for k, v in sorted(dist.items())},
        "answer_length_distribution": {str(k): v for k, v in sorted(answer_lens.items())},
        "mean_join_depth": round(sum(k * v for k, v in join_depths.items()) / sum(join_depths.values()), 2) if join_depths else None,
        "join_depth_distribution": {str(k): v for k, v in sorted(join_depths.items())},
        "target_count_distribution": {str(k): v for k, v in sorted(target_counts.items())},
        "counterfactual_pairs": len(pairs),
        "counterfactual_pair_errors": pair_errors,
        "split_distribution": dict(sorted(Counter(r["split"] for r in rows).items())),
        "pilot": bool(meta["samples"] == 200),
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--validation", required=True, help="Path to hard_validation_report.json")
    parser.add_argument("--out", default=None)
    args = parser.parse_args(argv)
    root = Path(args.dataset)
    validation = json.loads(Path(args.validation).read_text(encoding="utf-8"))
    variants = {}
    for v in HARD_VARIANT_ORDER:
        q = _variant_quality(root, v)
        q["validation"] = validation.get("variants", {}).get(v)
        variants[v] = q
    gt_checked = sum((v.get("validation") or {}).get("ground_truth_checked", 0) for v in variants.values())
    gt_passed = sum((v.get("validation") or {}).get("ground_truth_passed", 0) for v in variants.values())
    payload = {
        "schema": "llm-rtf-hard-quality-report/v1",
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "dataset": str(root),
        "pilot": True,
        "original_v2_unchanged": True,
        "variants": variants,
        "summary": {
            "total_samples": sum(v["n"] for v in variants.values()),
            "total_pairs": sum(v["counterfactual_pairs"] for v in variants.values()),
            "total_errors": validation.get("total_errors"),
            "all_passed": validation.get("all_passed"),
            "ground_truth_checked": gt_checked,
            "ground_truth_passed": gt_passed,
            "ground_truth_pass_rate": round(gt_passed / gt_checked, 4) if gt_checked else None,
            "duplicate_prompts": sum((v.get("validation") or {}).get("duplicate_prompts", 0) for v in variants.values()),
        },
    }
    text = json.dumps(payload, indent=2, ensure_ascii=False)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(json.dumps(payload["summary"], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
