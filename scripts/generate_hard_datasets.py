#!/usr/bin/env python3
"""Generate the additive P2/P3 hard and challenge pilot datasets.

Output layout (independent from the original dataset_v2.0.0):

    <out>/P2-Hard/eval.jsonl
    <out>/P2-Challenge/eval.jsonl
    <out>/P3-Hard/eval.jsonl
    <out>/P3-Challenge/eval.jsonl
    <out>/dataset_manifest.json
    <out>/dataset_metadata.json
    <out>/tokenizer_metadata.json

Each variant has 200 samples = 100 counterfactual pairs.  The original P2/P3
datasets are not read or modified.  ``--variants`` can regenerate a subset
without rewriting metadata for the other variants already on disk.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from llm_rtf.hard_config import (  # noqa: E402
    HARD_DATASET_VERSION,
    HARD_PILOT_SAMPLES_PER_VARIANT,
    HARD_VARIANTS,
    HARD_VARIANT_ORDER,
)
from llm_rtf.hard_generate import HardGenerator, PAIR_SPLIT  # noqa: E402
from llm_rtf.tokenizers import PRIMARY, SECONDARY, TokenizerSet  # noqa: E402

TOKENIZER_PATHS = {
    PRIMARY: "/home/dzy/apex4-sdc/models/qwen2.5-7b-instruct-bf16",
    SECONDARY: "/home/dzy/models/Qwen3-30B-A3B-Instruct-2507",
}


def _variant_stats(rows: list[dict], meta: dict) -> dict:
    pairs = {r["metadata"]["pair_id"] for r in rows}
    return {
        "variant": meta["version"],
        "directory": meta["directory"],
        "probe": meta["probe"],
        "tier": meta["tier"],
        "version": meta["version"],
        "samples": len(rows),
        "pairs": len(pairs),
        "task_types": list(meta["task_types"]),
        "task_type_counts": dict(sorted(Counter(r["metadata"]["task_type"] for r in rows).items())),
        "yes_no_counts": dict(sorted(Counter(r["expected_answer"] for r in rows).items())) if meta["probe"] == "P2" else None,
        "context_lengths": dict(sorted(Counter(str(r["context_length"]) for r in rows).items())),
        "split": PAIR_SPLIT,
        "pilot": True,
        "note": "Additive pilot; original v2.0.0 P2/P3 are untouched. 100 counterfactual pairs per variant; split field stays 'eval' for pipeline compatibility and pilot=true identifies the dataset.",
    }


def _load_jsonl(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.open(encoding="utf-8") if l.strip()]


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", default="/home/dzy/LLM-RTF-Benchmark/dataset_hard_v1")
    parser.add_argument("--primary-tokenizer", default=TOKENIZER_PATHS[PRIMARY])
    parser.add_argument("--secondary-tokenizer", default=TOKENIZER_PATHS[SECONDARY])
    parser.add_argument("--variants", default=",".join(HARD_VARIANT_ORDER),
                        help="Comma-separated subset of variants to regenerate (default: all)")
    parser.add_argument("--limit", type=int, default=0,
                        help="Optional cap per variant (for smoke tests only; even numbers preserve pairs)")
    args = parser.parse_args(argv)
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    variants_to_generate = [v.strip() for v in args.variants.split(",") if v.strip()]
    for v in variants_to_generate:
        if v not in HARD_VARIANTS:
            raise SystemExit(f"unknown variant {v}")
    ts = TokenizerSet({PRIMARY: args.primary_tokenizer, SECONDARY: args.secondary_tokenizer})
    ts.write_metadata(out_dir / "tokenizer_metadata.json", stats={
        "dataset_version": HARD_DATASET_VERSION,
        "measurement": "token counts use add_special_tokens=False on the rendered chat prompt",
        "note": "Same primary/secondary tokenizers as v2.0.0; hard datasets are additive and do not alter v2.0.0.",
    })
    gen = HardGenerator(ts)
    t0 = time.time()
    # Generate/rewrite requested variants.
    for variant in variants_to_generate:
        meta = HARD_VARIANTS[variant]
        rows = gen.generate_variant(variant)
        if args.limit:
            rows = rows[: args.limit]
            by_pair = Counter(r["metadata"]["pair_id"] for r in rows)
            rows = [r for r in rows if by_pair[r["metadata"]["pair_id"]] == 2]
        rows.sort(key=lambda r: r["sample_id"])
        pdir = out_dir / meta["directory"]
        pdir.mkdir(parents=True, exist_ok=True)
        path = pdir / "eval.jsonl"
        with path.open("w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f"wrote {path} ({len(rows)} rows)", flush=True)

    # Always rebuild metadata/manifest from all variants currently on disk, so
    # regenerating a subset does not erase the others from the manifest.
    manifest_files: dict[str, dict] = {}
    variant_meta: dict[str, dict] = {}
    for variant in HARD_VARIANT_ORDER:
        meta = HARD_VARIANTS[variant]
        path = out_dir / meta["directory"] / "eval.jsonl"
        if not path.exists():
            continue
        rows = _load_jsonl(path)
        rel = f"{meta['directory']}/eval.jsonl"
        manifest_files[rel] = {
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "bytes": path.stat().st_size,
        }
        variant_meta[variant] = _variant_stats(rows, meta)
        print(f"manifest: {variant} rows={len(rows)} pairs={variant_meta[variant]['pairs']}", flush=True)

    total_rows = sum(v["samples"] for v in variant_meta.values())
    manifest = {
        "schema": "llm-rtf-hard-dataset-manifest/v1",
        "dataset_version": HARD_DATASET_VERSION,
        "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "total_samples": total_rows,
        "variants": variant_meta,
        "partitions": [PAIR_SPLIT],
        "pilot": True,
        "files": manifest_files,
        "original_dataset": {
            "version": "2.0.0",
            "path": "/home/dzy/LLM-RTF-Benchmark/dataset_v2.0.0",
            "note": "Original v2.0.0 P2/P3 samples are preserved unchanged; these variants are additive.",
        },
    }
    (out_dir / "dataset_manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    metadata = {
        "schema": "llm-rtf-hard-dataset-metadata/v1",
        "dataset_version": HARD_DATASET_VERSION,
        "name": "LLM-RTF P2/P3 Hard & Challenge Pilot",
        "description": "Additive long-context binary-decision and retrieval datasets with conflicting evidence, multi-hop conditions, temporal state, rule precedence, cross-record joins, near duplicates, multi-target retrieval and versioned retrieval.",
        "master_seed": 20261222,
        "pilot": True,
        "pilot_samples_per_variant": HARD_PILOT_SAMPLES_PER_VARIANT,
        "counterfactual_pairs_per_variant": 100,
        "split": PAIR_SPLIT,
        "partitions": [PAIR_SPLIT],
        "evaluation_only": True,
        "context_length_definition": "Token count of the fully rendered Qwen2.5 chat prompt (system + user + assistant header), add_special_tokens=False.",
        "context_length_schedules": {v: m["context_lengths"] for v, m in variant_meta.items()},
        "variants": variant_meta,
        "scorers": {"P2": "p2_yes_no", "P3": "p3_retrieval"},
        "compatibility": {
            "original_dataset_version": "2.0.0",
            "original_dataset_unchanged": True,
            "original_scorers_unchanged": True,
            "evaluation_entry_points": [
                "python -m llm_rtf.evaluate --dataset dataset_hard_v1 --variant P2-Hard-v1 --probe P2 ...",
                "python scripts/evaluate_hard.py --dataset dataset_hard_v1 --runs-dir runs_hard",
            ],
            "note": "Hard/challenge rows reuse the v2.0.0 record schema, p2_yes_no / p3_retrieval scorers and API runner. Extra fields: pair_id / pair_member / changed_fact / ground_truth; split stays 'eval', pilot=true identifies the dataset.",
        },
        "version_labels": list(HARD_VARIANTS),
    }
    (out_dir / "dataset_metadata.json").write_text(json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("TOTAL", total_rows, "in", round(time.time() - t0, 1), "s", flush=True)


if __name__ == "__main__":
    main()
