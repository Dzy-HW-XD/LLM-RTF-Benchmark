#!/usr/bin/env python3
"""Validation utilities for the LLM-RTF dataset.

The validator works from the on-disk JSONL records. By default it checks
structural invariants that do not need model weights (counts, unique IDs,
prompt hashes, splits, template isolation, scorer/answer consistency).
Pass ``--tokenizer-path`` to additionally re-tokenise every prompt with a local
Qwen2.5 tokenizer and verify the recorded context lengths.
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
    P1_CHAR_TYPES,
    P1_LENGTHS,
    P1_POSITIONS,
    P1_TASK_FORMS,
    P1_TOKEN_LENGTHS,
    P2_COMPLEXITIES,
    P2_DISTRACTORS,
    P2_LENGTHS,
    P2_POSITIONS,
    P2_TASK_TYPES,
    P3_DISTRACTOR_COUNTS,
    P3_LENGTHS,
    P3_POSITIONS,
    P3_RETRIEVAL_FORMS,
    P3_TARGET_LENGTHS,
    P3_TARGET_TYPES,
    P4_COUNTS,
    P4_SEPARATORS,
    P4_STRUCTURES,
    P4_UNIT_LENGTHS,
    P4_UNIT_TYPES,
    PROBE_COUNTS,
    PROBE_SPLIT_COUNTS,
    SPLIT_COUNTS,
    SPLITS,
)
from .generate import probe_dir, split_for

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
EXPECTED_PROBES = ("P1", "P2", "P3", "P4")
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
        for split in SPLITS:
            path = dataset / probe_dir(probe) / f"{split}.jsonl"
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

    counts = Counter()
    ids: set[str] = set()
    family_splits: dict[str, set[str]] = defaultdict(set)
    template_splits: dict[str, set[str]] = defaultdict(set)
    prompt_hashes: dict[str, str] = {}
    length_errors = 0
    schema_errors = 0
    answer_errors = 0
    family_ids = set()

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
            split = row["split"]
            if split not in SPLITS:
                schema_errors += 1
                errors.append(f"{sid}: invalid split {split}")
            elif split_for(probe, int(sid.rsplit("-", 1)[1])) != split:
                errors.append(f"{sid}: split_for mismatch")
            counts[(probe, split)] += 1
            if sid in ids:
                errors.append(f"duplicate sample_id {sid}")
            ids.add(sid)
            if row.get("dataset_version") != DATASET_VERSION:
                errors.append(f"{sid}: dataset_version mismatch")
            if row.get("scorer") != SCORER_BY_PROBE[probe]:
                errors.append(f"{sid}: scorer mismatch")
            family_splits[row["family_id"]].add(split)
            template_splits[row["template_id"]].add(split)
            family_ids.add(row["family_id"])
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
            elif probe == "P2":
                if row["expected_answer"] not in ("Yes", "No"):
                    errors.append(f"{sid}: P2 answer is not Yes/No")
                for block in md.get("evidence_blocks", [md.get("evidence_text", row["expected_answer"])]):
                    if block not in prompt:
                        errors.append(f"{sid}: P2 evidence block missing")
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
            elif probe == "P4":
                md = row["metadata"]
                unit = md.get("unit", "")
                cnt = md.get("repetition_count", 0)
                structure = md.get("structure")
                sep = md.get("separator_text", " ")
                if structure == "line_by_line":
                    reconstructed = "\n".join([unit] * cnt)
                elif structure == "delimited":
                    reconstructed = "\n".join(f"{i+1}. {unit}" for i in range(cnt))
                else:
                    reconstructed = sep.join([unit] * cnt)
                if reconstructed != row["expected_answer"]:
                    errors.append(f"{sid}: P4 expected output reconstruction mismatch")

    # Required counts
    for probe in EXPECTED_PROBES:
        if sum(1 for r in rows_by_probe[probe] if r.get("probe_type") == probe) != PROBE_COUNTS[probe]:
            errors.append(f"{probe}: total count != {PROBE_COUNTS[probe]}")
        for split in SPLITS:
            if counts[(probe, split)] != PROBE_SPLIT_COUNTS[probe][split]:
                errors.append(f"{probe}/{split}: count {counts[(probe, split)]} != {PROBE_SPLIT_COUNTS[probe][split]}")

    # Split isolation
    leaked = sorted(k for k, s in family_splits.items() if len(s) > 1)
    if leaked:
        errors.append(f"family leakage: {len(leaked)} families appear in multiple splits")
    template_leak = sorted(k for k, s in template_splits.items() if len(s) > 1)
    if template_leak:
        errors.append(f"template leakage: {len(template_leak)} template ids span splits")

    # Answer balance within P2 context-length strata
    p2_bal: dict[str, dict[str, int]] = {}
    for probe in ("P2", "P3"):
        for split in SPLITS:
            by_len: dict[int, Counter] = defaultdict(Counter)
            for r in rows_by_probe[probe]:
                if r.get("split") == split:
                    by_len[r["context_length"]][r.get("expected_answer")] += 1
            if probe == "P2":
                p2_bal[split] = {}
                for L, c in by_len.items():
                    yes, no = c.get("Yes", 0), c.get("No", 0)
                    p2_bal[split][str(L)] = {"yes": yes, "no": no}
                    # Strata with odd cardinality (from proportional split
                    # allocation) can be off by at most one; larger imbalances
                    # indicate a broken answer schedule.
                    if abs(yes - no) > 1:
                        errors.append(f"P2/{split}/{L}: Yes/No imbalance {yes}/{no}")

    # Taxonomy coverage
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
                keys.add((md.get("unit_type"), md.get("structure"), md.get("repetition_count"), r.get("context_length")))
        coverage[probe] = {"distinct_configurations": len(keys)}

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
            "template_family_split_leakage": len(leaked),
            "template_id_cross_split_overlap": len(template_leak),
            "schema_errors": schema_errors,
            "context_length_errors": length_errors,
            "answer_errors": answer_errors,
        },
        "counts": {f"{p}/{s}": counts[(p, s)] for p in EXPECTED_PROBES for s in SPLITS},
        "p2_answer_counts_by_context_length": p2_bal,
        "taxonomy_coverage": coverage,
        "family_ids": len(family_ids),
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
