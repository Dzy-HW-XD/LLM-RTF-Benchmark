#!/usr/bin/env python3
"""Validation utilities for the evaluation-only LLM-RTF v2 dataset.

The validator works from the on-disk JSONL records.  By default it checks
structural invariants that do not need model weights: counts, unique IDs, prompt
hashes, the single ``eval`` partition, scorer/answer consistency and the P4
count x unit-length grid.  Pass ``--tokenizer-path`` to additionally re-tokenise
every prompt with a local Qwen2.5 tokenizer and verify the recorded context
lengths.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .config import (
    DATASET_VERSION,
    EVAL_PARTITION,
    P1_CHAR_TYPES,
    P1_LENGTHS,
    P1_POSITIONS,
    P1_TASK_FORMS,
    P1_TOKEN_LENGTHS,
    P2_COMPLEXITIES,
    P2_DISTRACTORS,
    P2_LENGTH_COUNTS,
    P2_LENGTHS,
    P2_POSITIONS,
    P2_TASK_TYPES,
    P3_DISTRACTOR_COUNTS,
    P3_LENGTH_COUNTS,
    P3_LENGTHS,
    P3_POSITIONS,
    P3_RETRIEVAL_FORMS,
    P3_TARGET_LENGTHS,
    P3_TARGET_TYPES,
    P4_COUNTS,
    P4_GRID_COUNTS,
    P4_SEPARATORS,
    P4_STRUCTURES,
    P4_UNIT_LENGTHS,
    P4_UNIT_TYPES,
    PROBE_COUNTS,
    PROBES,
)
from .generate import probe_dir

REQUIRED_FIELDS = (
    "sample_id",
    "probe_type",
    "split",
    "template_id",
    "family_id",
    "prompt",
    "user_prompt",
    "system_prompt",
    "expected_answer",
    "answer_type",
    "context_length",
    "target_position",
    "target_token_ids",
    "difficulty",
    "generation_seed",
    "dataset_version",
    "scorer",
    "metadata",
)
EXPECTED_PROBES = PROBES
SCORER_BY_PROBE = {
    "P1": "p1_exact",
    "P2": "p2_yes_no",
    "P3": "p3_retrieval",
    "P4": "p4_repetition",
}


def _load_rows(dataset: Path) -> tuple[dict[str, list[dict]], list[str]]:
    rows: dict[str, list[dict]] = {}
    errors: list[str] = []
    for probe in EXPECTED_PROBES:
        rows[probe] = []
        path = dataset / probe_dir(probe) / "eval.jsonl"
        if not path.exists():
            errors.append(f"missing file: {path}")
            continue
        with path.open(encoding="utf-8") as f:
            for lineno, line in enumerate(f, 1):
                try:
                    row = json.loads(line)
                except json.JSONDecodeError as e:
                    errors.append(f"{path}:{lineno}: invalid JSON: {e}")
                    continue
                rows[probe].append(row)
    return rows, errors


def validate_dataset(dataset: str | Path, tokenizer_path: str | None = None) -> dict[str, Any]:
    dataset = Path(dataset)
    rows_by_probe, errors = _load_rows(dataset)
    tokenizer = None
    if tokenizer_path:
        from transformers import AutoTokenizer

        tokenizer = AutoTokenizer.from_pretrained(tokenizer_path, trust_remote_code=False, use_fast=True)

    counts: Counter = Counter()
    ids: set[str] = set()
    prompt_hashes: dict[str, str] = {}
    length_errors = 0
    schema_errors = 0
    answer_errors = 0
    p4_metadata_errors = 0
    p4_grid: Counter = Counter()
    family_ids = set()
    template_ids = set()
    context_dist: dict[str, Counter] = defaultdict(Counter)

    for probe in EXPECTED_PROBES:
        for row in rows_by_probe[probe]:
            sid = row.get("sample_id", "<no id>")
            missing = [k for k in REQUIRED_FIELDS if k not in row]
            if missing:
                schema_errors += 1
                errors.append(f"{sid}: missing fields {missing}")
                continue
            if row["probe_type"] != probe:
                schema_errors += 1
                errors.append(f"{sid}: wrong probe_type")
            if row["split"] != EVAL_PARTITION:
                schema_errors += 1
                errors.append(f"{sid}: v2 records must be in the single eval partition, got {row['split']!r}")
            counts[probe] += 1
            context_dist[probe][row["context_length"]] += 1
            if sid in ids:
                errors.append(f"duplicate sample_id {sid}")
            ids.add(sid)
            if row.get("dataset_version") != DATASET_VERSION:
                errors.append(f"{sid}: dataset_version mismatch")
            if row.get("scorer") != SCORER_BY_PROBE[probe]:
                errors.append(f"{sid}: scorer mismatch")
            family_ids.add(row["family_id"])
            template_ids.add(row["template_id"])
            prompt = row["prompt"]
            h = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
            if h in prompt_hashes:
                errors.append(f"{sid}: duplicate prompt hash of {prompt_hashes[h]}")
            prompt_hashes[h] = sid
            if row["expected_answer"] == "":
                answer_errors += 1
                errors.append(f"{sid}: empty expected_answer")
            if tokenizer is not None:
                actual = len(tokenizer.encode(prompt, add_special_tokens=False))
                if actual != row["context_length"]:
                    length_errors += 1
                    errors.append(f"{sid}: context_length {row['context_length']} != actual {actual}")
            # Probe-specific invariants
            md = row.get("metadata", {})
            if probe == "P1":
                target = row["expected_answer"]
                if target not in prompt:
                    errors.append(f"{sid}: target missing from prompt")
                if md.get("target_token_length") != len(row.get("target_token_ids", [])):
                    errors.append(f"{sid}: P1 target token length mismatch")
                if row["context_length"] < 16384:
                    errors.append(f"{sid}: P1 context below the 16K floor")
            elif probe == "P2":
                if row["expected_answer"] not in ("Yes", "No"):
                    errors.append(f"{sid}: P2 answer is not Yes/No")
                for block in md.get("evidence_blocks", [md.get("evidence_text", row["expected_answer"])]):
                    if block not in prompt:
                        errors.append(f"{sid}: P2 evidence block missing")
                if row["context_length"] < 8192:
                    errors.append(f"{sid}: P2 context below the 8K floor")
            elif probe == "P3":
                expected = row["expected_answer"]
                values = md.get("expected_values", [])
                if md.get("retrieval_form") == "multi":
                    if expected != ", ".join(values):
                        errors.append(f"{sid}: P3 multi expected answer mismatch")
                elif values and expected != values[0]:
                    errors.append(f"{sid}: P3 expected answer mismatch")
                if md.get("target_record", "") not in prompt:
                    errors.append(f"{sid}: P3 target record missing")
                if row["context_length"] < 8192:
                    errors.append(f"{sid}: P3 context below the 8K floor")
            elif probe == "P4":
                md = row["metadata"]
                unit = md.get("unit", "")
                cnt = md.get("repetition_count", 0)
                structure = md.get("structure")
                sep = md.get("separator_text", " ")
                if cnt not in P4_COUNTS:
                    p4_metadata_errors += 1
                    errors.append(f"{sid}: repetition_count {cnt} outside the 50..1000 grid")
                if md.get("unit_token_length") not in P4_UNIT_LENGTHS:
                    p4_metadata_errors += 1
                    errors.append(f"{sid}: unit_token_length {md.get('unit_token_length')} outside the 10..100 grid")
                if md.get("unit_token_length") != md.get("unit_token_length_requested"):
                    p4_metadata_errors += 1
                    errors.append(f"{sid}: P4 unit token length differs from requested length")
                if md.get("unit_type") not in P4_UNIT_TYPES:
                    errors.append(f"{sid}: invalid P4 unit_type")
                if md.get("separator") not in P4_SEPARATORS:
                    errors.append(f"{sid}: invalid P4 separator")
                if structure not in P4_STRUCTURES:
                    errors.append(f"{sid}: invalid P4 structure")
                p4_grid[(cnt, md.get("unit_token_length"))] += 1
                if tokenizer is not None:
                    unit_ids = tokenizer.encode(unit, add_special_tokens=False)
                    if len(unit_ids) != md.get("unit_token_length"):
                        p4_metadata_errors += 1
                        errors.append(f"{sid}: unit tokenizes to {len(unit_ids)} tokens, metadata says {md.get('unit_token_length')}")
                if structure == "line_by_line":
                    reconstructed = "\n".join([unit] * cnt)
                elif structure == "delimited":
                    reconstructed = "\n".join(f"{i+1}. {unit}" for i in range(cnt))
                else:
                    reconstructed = sep.join([unit] * cnt)
                if reconstructed != row["expected_answer"]:
                    errors.append(f"{sid}: P4 expected output reconstruction mismatch")
                if tokenizer is not None:
                    if md.get("expected_output_tokens") != len(tokenizer.encode(row["expected_answer"], add_special_tokens=False)):
                        errors.append(f"{sid}: P4 expected output token count mismatch")

    # Required counts and per-probe length schedules
    probe_counts = {p: counts[p] for p in EXPECTED_PROBES}
    for probe in EXPECTED_PROBES:
        if counts[probe] != PROBE_COUNTS[probe]:
            errors.append(f"{probe}: count {counts[probe]} != {PROBE_COUNTS[probe]}")
    for probe, lengths in (("P1", P1_LENGTHS), ("P2", P2_LENGTHS), ("P3", P3_LENGTHS)):
        expected_counts = {"P1": None, "P2": P2_LENGTH_COUNTS, "P3": P3_LENGTH_COUNTS}[probe]
        if expected_counts is None:
            for L in lengths:
                if context_dist[probe].get(L, 0) == 0:
                    errors.append(f"{probe}: missing context length {L}")
            if set(context_dist[probe]) - set(lengths):
                errors.append(f"{probe}: unexpected context lengths {sorted(set(context_dist[probe]) - set(lengths))}")
        else:
            for L in lengths:
                if context_dist[probe].get(L, 0) != expected_counts[L]:
                    errors.append(f"{probe}/{L}: count {context_dist[probe].get(L, 0)} != {expected_counts[L]}")
            if set(context_dist[probe]) != set(lengths):
                errors.append(f"{probe}: unexpected context lengths {sorted(set(context_dist[probe]) - set(lengths))}")

    # P2 answer balance within each context-length stratum (single eval partition)
    p2_bal: dict[str, dict[str, int]] = {}
    by_len: dict[int, Counter] = defaultdict(Counter)
    for r in rows_by_probe["P2"]:
        by_len[r.get("context_length")][r.get("expected_answer")] += 1
    for L, c in sorted(by_len.items()):
        yes, no = c.get("Yes", 0), c.get("No", 0)
        p2_bal[str(L)] = {"yes": yes, "no": no}
        if abs(yes - no) > 1:
            errors.append(f"P2/eval/{L}: Yes/No imbalance {yes}/{no}")

    # P4 grid coverage: all 70 count x unit-length cells must match the frozen design.
    grid_cells = {f"{c}x{l}": p4_grid.get((c, l), 0) for c in P4_COUNTS for l in P4_UNIT_LENGTHS}
    for c in P4_COUNTS:
        for l in P4_UNIT_LENGTHS:
            if p4_grid.get((c, l), 0) != P4_GRID_COUNTS[(c, l)]:
                errors.append(f"P4 grid {c}x{l}: {p4_grid.get((c, l), 0)} != {P4_GRID_COUNTS[(c, l)]}")
    count_marginals = {str(c): sum(v for (cc, l), v in p4_grid.items() if cc == c) for c in P4_COUNTS}
    length_marginals = {str(l): sum(v for (c, ll), v in p4_grid.items() if ll == l) for l in P4_UNIT_LENGTHS}
    for c, n in count_marginals.items():
        if n != 200 and c != "50":
            errors.append(f"P4 count {c}: {n} samples, expected 200")
    if count_marginals.get("50") != 4800:
        errors.append(f"P4 count 50: {count_marginals.get('50')} samples, expected 4800")
    for l, n in length_marginals.items():
        if n != 100 and l != "10":
            errors.append(f"P4 unit length {l}: {n} samples, expected 100")
    if length_marginals.get("10") != 5100:
        errors.append(f"P4 unit length 10: {length_marginals.get('10')} samples, expected 5100")

    # Taxonomy coverage (descriptive)
    coverage: dict[str, dict[str, int]] = {}
    for probe in EXPECTED_PROBES:
        keys = set()
        for r in rows_by_probe[probe]:
            md = r.get("metadata", {})
            if probe == "P1":
                keys.add((md.get("char_type"), md.get("target_token_length"), md.get("task_form"), r.get("context_length")))
            elif probe == "P2":
                keys.add((md.get("task_type"), md.get("complexity"), md.get("distractor_level"), r.get("context_length")))
            elif probe == "P3":
                keys.add((md.get("retrieval_form"), md.get("target_type"), md.get("n_distractors"), r.get("context_length")))
            else:
                keys.add((md.get("unit_type"), md.get("structure"), md.get("repetition_count"), md.get("unit_token_length")))
        coverage[probe] = {"distinct_configurations": len(keys)}

    # P4 expected output token budget (metadata, computed at generation time)
    p4_tokens = [r["metadata"].get("expected_output_tokens", 0) for r in rows_by_probe["P4"]]
    p4_expected = {
        "total_tokens": sum(p4_tokens),
        "mean_tokens": round(sum(p4_tokens) / len(p4_tokens), 2) if p4_tokens else 0,
        "min_tokens": min(p4_tokens) if p4_tokens else 0,
        "max_tokens": max(p4_tokens) if p4_tokens else 0,
    }

    report = {
        "dataset_version": DATASET_VERSION,
        "validated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "checks": {
            "total_samples": sum(counts.values()),
            "unique_sample_ids": len(ids),
            "unique_prompt_hashes": len(prompt_hashes),
            "context_length_verified": len(ids) if tokenizer is not None and length_errors == 0 else 0,
            "errors": len(errors),
            "error_examples": errors[:50],
            "schema_errors": schema_errors,
            "context_length_errors": length_errors,
            "answer_errors": answer_errors,
            "eval_partition_only": True,
            "p4_metadata_errors": p4_metadata_errors,
            "p4_grid_cells_covered": sum(1 for v in grid_cells.values() if v > 0),
            "p4_grid_cells_expected": len(P4_COUNTS) * len(P4_UNIT_LENGTHS),
        },
        "partitions": [EVAL_PARTITION],
        "counts": {f"{p}/{EVAL_PARTITION}": counts[p] for p in EXPECTED_PROBES},
        "probe_counts": probe_counts,
        "context_length_distribution": {p: {str(k): v for k, v in sorted(context_dist[p].items())} for p in EXPECTED_PROBES},
        "p2_answer_counts_by_eval": p2_bal,
        "p2_answer_counts_by_split": p2_bal,
        "p4_grid": {
            "counts": list(P4_COUNTS),
            "unit_lengths": list(P4_UNIT_LENGTHS),
            "cells": grid_cells,
            "count_marginals": count_marginals,
            "unit_length_marginals": length_marginals,
            "expected_output_tokens": p4_expected,
        },
        "taxonomy_coverage": coverage,
        "family_ids": len(family_ids),
        "template_ids": len(template_ids),
    }
    return report


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", required=True, help="Dataset directory containing P1_... .. P4_...")
    parser.add_argument("--tokenizer-path", help="Optional local Qwen2.5 tokenizer directory for length re-check")
    parser.add_argument("--report", help="Write JSON report to this path")
    parser.add_argument("--fail-on-error", action="store_true")
    args = parser.parse_args(argv)
    report = validate_dataset(args.dataset, args.tokenizer_path)
    text = json.dumps(report, indent=2, ensure_ascii=False)
    if args.report:
        Path(args.report).write_text(text + "\n", encoding="utf-8")
    print(text)
    if args.fail_on_error and report["checks"]["errors"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
