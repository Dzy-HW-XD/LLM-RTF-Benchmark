"""Automatic validation for the additive P2/P3 hard/challenge datasets.

The validator recomputes the ground truth independently from the structured
specification stored in each row's metadata, checks counterfactual pair integrity,
evidence completeness, distractor presence, answer format, duplicates and (with
``--tokenizer-path``) exact rendered context lengths.  It never calls an LLM judge.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .hard_config import (
    HARD_DATASET_VERSION,
    HARD_VARIANTS,
    HARD_VARIANT_ORDER,
)


def _flatten(obj: Any, prefix: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            out.update(_flatten(v, f"{prefix}.{k}" if prefix else str(k)))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out.update(_flatten(v, f"{prefix}[{i}]"))
    else:
        out[prefix] = obj
    return out


def _recompute_answer(probe: str, task: str, spec: dict) -> tuple[str, list[str]]:
    """Recompute expected answer from the structured spec; return (answer, errors)."""
    errors: list[str] = []
    if probe == "P2":
        if task == "conflicting_evidence":
            return ("Yes" if bool(spec["key_facts"]["security_violation_cleared"]) else "No"), errors
        if task == "multi_hop_condition":
            facts = spec["facts"]
            ok = all(bool(facts[k]) for k in ("hardware_inspection_completed", "firmware_approved", "security_audit_passed"))
            return ("Yes" if ok else "No"), errors
        if task == "temporal_state":
            qday = spec["key_facts"]["question_date"]
            events = spec["events"]
            state = None
            for day, st in events:
                if day <= qday:
                    state = st
            return ("Yes" if state == "approved" else "No"), errors
        if task == "rule_precedence":
            kf = spec["key_facts"]
            eligible = (not kf["security_failure"]) and ((not spec["failed_inspection"]) or kf["emergency_waiver"])
            return ("Yes" if eligible else "No"), errors
    else:
        if task in ("cross_record_join", "near_duplicate"):
            return str(spec["expected_code"]), errors
        if task == "multi_target":
            return ", ".join(spec["values"]), errors
        if task == "conditional_versioned_retrieval":
            active = [(v["revision"], v["code"]) for v in spec["versions"] if v["status"] == "active"]
            if not active:
                errors.append("no active version")
                return "", errors
            max_rev = max(r for r, _ in active)
            top = [c for r, c in active if r == max_rev]
            if len(top) != 1:
                errors.append("multiple active codes at highest revision")
            return top[0], errors
    errors.append(f"unknown task {probe}/{task}")
    return "", errors


def validate_rows(rows: list[dict], variant: str, *, tokenizer=None) -> dict[str, Any]:
    meta = HARD_VARIANTS[variant]
    probe = meta["probe"]
    errors: list[str] = []
    sample_ids = set()
    prompt_hashes: dict[str, str] = {}
    duplicates = 0
    context_errors = 0
    gt_checked = 0
    gt_passed = 0
    type_counts: Counter = Counter()
    yes_no: Counter = Counter()
    distractor_dist: Counter = Counter()
    answer_len_dist: Counter = Counter()
    join_depths: Counter = Counter()
    target_counts: Counter = Counter()
    context_dist: Counter = Counter()
    position_dist: Counter = Counter()
    split_dist: Counter = Counter()
    pairs: dict[str, list[dict]] = defaultdict(list)

    for row in rows:
        sid = row.get("sample_id", "<no id>")
        md = row.get("metadata") or {}
        if sid in sample_ids:
            errors.append(f"{sid}: duplicate sample_id")
        sample_ids.add(sid)
        prompt = row.get("prompt", "")
        h = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
        if h in prompt_hashes:
            duplicates += 1
            errors.append(f"{sid}: duplicate prompt hash of {prompt_hashes[h]}")
        prompt_hashes[h] = sid
        if row.get("probe_type") != probe:
            errors.append(f"{sid}: wrong probe_type")
        if row.get("dataset_version") != meta["version"]:
            errors.append(f"{sid}: dataset_version mismatch")
        if md.get("variant") != meta["version"]:
            errors.append(f"{sid}: metadata variant mismatch")
        expected_scorer = "p2_yes_no" if probe == "P2" else "p3_retrieval"
        if row.get("scorer") != expected_scorer:
            errors.append(f"{sid}: scorer mismatch")
        if md.get("split") != row.get("split"):
            errors.append(f"{sid}: split metadata mismatch")
        split_dist[row.get("split")] += 1
        if tokenizer is not None:
            actual = len(tokenizer.encode(prompt, add_special_tokens=False))
            if actual != row.get("context_length"):
                context_errors += 1
                errors.append(f"{sid}: context_length {row.get('context_length')} != tokenized {actual}")

        task = md.get("task_type")
        type_counts[task] += 1
        context_dist[int(row.get("context_length", 0))] += 1
        position_dist[int(md.get("evidence_position_pct", -1))] += 1
        distractor_dist[int(md.get("n_distractors", -1))] += 1
        answer = row.get("expected_answer", "")
        answer_len_dist[len(answer)] += 1
        if md.get("join_depth") is not None:
            join_depths[int(md["join_depth"])] += 1
        if md.get("target_count") is not None:
            target_counts[int(md["target_count"])] += 1

        # Ground-truth independent recomputation.
        gt = md.get("ground_truth") or {}
        spec = gt.get("spec") or {}
        recomputed, gt_errs = _recompute_answer(probe, task, spec)
        gt_checked += 1
        if gt_errs:
            errors.extend(f"{sid}: ground-truth {e}" for e in gt_errs)
        elif recomputed != answer:
            errors.append(f"{sid}: ground truth mismatch: expected {answer!r}, recomputed {recomputed!r}")
        elif gt.get("answer") != answer:
            errors.append(f"{sid}: metadata.ground_truth.answer mismatch")
        else:
            gt_passed += 1

        if probe == "P2":
            if answer not in ("Yes", "No"):
                errors.append(f"{sid}: P2 answer is not Yes/No")
            yes_no[answer] += 1
            if "Reply with only Yes or No." not in prompt and "Output exactly one word: Yes or No." not in prompt:
                errors.append(f"{sid}: missing Yes/No instruction")
            for block in md.get("evidence_blocks", []):
                if prompt.count(block) != 1:
                    errors.append(f"{sid}: evidence block missing or duplicated: {block[:60]}")
            if md.get("n_distractors", 0) > 0:
                n_notes = prompt.count("Unrelated archive note")
                if n_notes != md["n_distractors"]:
                    errors.append(f"{sid}: distractor notes {n_notes} != {md['n_distractors']}")
        else:
            values = md.get("expected_values") or []
            if not values:
                errors.append(f"{sid}: missing expected_values")
            if task == "multi_target":
                if answer != ", ".join(values):
                    errors.append(f"{sid}: multi-target expected answer mismatch")
                if md.get("target_count") != len(values):
                    errors.append(f"{sid}: target_count mismatch")
            else:
                if values != [answer]:
                    errors.append(f"{sid}: expected_values mismatch")
            for block in md.get("evidence_blocks", []):
                if prompt.count(block) != 1:
                    errors.append(f"{sid}: evidence record missing or duplicated: {block[:60]}")
            if md.get("n_distractors", 0) > 0:
                n_dist = prompt.count("note=routine unrelated record.")
                if n_dist != md["n_distractors"]:
                    errors.append(f"{sid}: distractor records {n_dist} != {md['n_distractors']}")
            if task == "cross_record_join":
                depth = int(md.get("join_depth", 0))
                if not (2 <= depth <= 5):
                    errors.append(f"{sid}: cross-record join depth {depth} outside 2..5")
                # Final answer must not be directly present in a record that also
                # names the query station.
                for rec in md.get("records", []):
                    if f"station={spec.get('station')}" in rec and answer in rec:
                        errors.append(f"{sid}: cross-record answer appears in a single station record")
                # Must contain a similar-but-wrong association chain and the true
                # answer must not appear in that decoy chain.
                decoy_chain = md.get("decoy_chain_records") or []
                if len(decoy_chain) < 3:
                    errors.append(f"{sid}: missing similar-wrong association chain")
                for rec in decoy_chain:
                    if answer in rec:
                        errors.append(f"{sid}: expected code appears in decoy chain")
                    if f"station={spec.get('station')};" in rec:
                        errors.append(f"{sid}: decoy chain contains query station exactly")
            if task == "near_duplicate":
                constraints = spec.get("constraints") or {}
                # The target record must be the unique record matching all constraints.
                matching = []
                for rec in md.get("records", []):
                    if (f"station={constraints.get('station')};" in rec and
                            f"batch={constraints.get('batch')};" in rec and
                            "-R;" not in rec):
                        matching.append(rec)
                if len(matching) != 1 or answer not in matching[0]:
                    errors.append(f"{sid}: near-duplicate target record not unique")
            if task == "conditional_versioned_retrieval":
                versions = spec.get("versions", [])
                if len(versions) < 3:
                    errors.append(f"{sid}: fewer than 3 versions")
                active = [v for v in versions if v["status"] == "active"]
                if not active:
                    errors.append(f"{sid}: no active version")
                else:
                    max_rev = max(v["revision"] for v in active)
                    top = [v for v in active if v["revision"] == max_rev]
                    if len(top) != 1 or top[0]["code"] != answer:
                        errors.append(f"{sid}: versioned answer not unique highest active")
        pairs[md.get("pair_id", "")].append(row)

    # Counterfactual pair checks.
    pair_errors = 0
    for pair_id, members in sorted(pairs.items()):
        if len(members) != 2:
            pair_errors += 1
            errors.append(f"{pair_id}: expected 2 members, got {len(members)}")
            continue
        a, b = sorted(members, key=lambda r: r["metadata"].get("pair_member", ""))
        ma, mb = a["metadata"], b["metadata"]
        if ma.get("pair_member") != "a" or mb.get("pair_member") != "b":
            errors.append(f"{pair_id}: pair members must be a/b")
        if a.get("split") != b.get("split"):
            errors.append(f"{pair_id}: pair crosses splits")
        if a.get("expected_answer") == b.get("expected_answer"):
            pair_errors += 1
            errors.append(f"{pair_id}: counterfactual did not change the answer")
        if ma.get("original_answer") != a.get("expected_answer") or ma.get("counterfactual_answer") != b.get("expected_answer"):
            errors.append(f"{pair_id}: pair answer metadata mismatch (a)")
        if mb.get("original_answer") != a.get("expected_answer") or mb.get("counterfactual_answer") != b.get("expected_answer"):
            errors.append(f"{pair_id}: pair answer metadata mismatch (b)")
        if a.get("context_length") != b.get("context_length"):
            errors.append(f"{pair_id}: pair context lengths differ")
        # Key facts: exactly one leaf changed.
        fa = _flatten(ma.get("ground_truth", {}).get("key_facts", {}))
        fb = _flatten(mb.get("ground_truth", {}).get("key_facts", {}))
        keys = sorted(set(fa) | set(fb))
        diffs = [k for k in keys if fa.get(k) != fb.get(k)]
        if len(diffs) != 1:
            pair_errors += 1
            errors.append(f"{pair_id}: expected exactly 1 changed key fact, got {diffs}")
        # Records/question: at most one changed component.
        ra, rb = ma.get("records", []), mb.get("records", [])
        rec_diffs = sum(1 for x, y in zip(ra, rb) if x != y) + abs(len(ra) - len(rb))
        q_diff = 1 if ma.get("question") != mb.get("question") else 0
        if rec_diffs + q_diff != 1:
            pair_errors += 1
            errors.append(f"{pair_id}: expected exactly one changed record or question, got records={rec_diffs} question={q_diff}")
        # Unrelated context must stay identical: distractors count and position.
        if ma.get("n_distractors") != mb.get("n_distractors"):
            errors.append(f"{pair_id}: distractor counts differ")
        if ma.get("evidence_position_pct") != mb.get("evidence_position_pct"):
            errors.append(f"{pair_id}: evidence positions differ")

    # Balance checks (P2 Yes/No).
    if probe == "P2":
        yes, no = yes_no.get("Yes", 0), yes_no.get("No", 0)
        if abs(yes - no) > 2:
            errors.append(f"{variant}: Yes/No imbalance {yes}/{no}")

    return {
        "variant": variant,
        "probe": probe,
        "tier": meta["tier"],
        "n": len(rows),
        "errors": len(errors),
        "error_examples": errors[:30],
        "ground_truth_checked": gt_checked,
        "ground_truth_passed": gt_passed,
        "ground_truth_pass_rate": round(gt_passed / gt_checked, 4) if gt_checked else 0.0,
        "duplicate_prompts": duplicates,
        "context_length_errors": context_errors,
        "unique_sample_ids": len(sample_ids),
        "unique_prompt_hashes": len(prompt_hashes),
        "task_type_distribution": dict(sorted(type_counts.items())),
        "yes_no_distribution": dict(sorted(yes_no.items())) if probe == "P2" else None,
        "context_length_distribution": {str(k): v for k, v in sorted(context_dist.items())},
        "mean_context_tokens": round(sum(k * v for k, v in context_dist.items()) / len(rows), 2) if rows else 0,
        "position_distribution": {str(k): v for k, v in sorted(position_dist.items())},
        "distractor_count_distribution": {str(k): v for k, v in sorted(distractor_dist.items())},
        "answer_length_distribution": {str(k): v for k, v in sorted(answer_len_dist.items())},
        "join_depth_distribution": {str(k): v for k, v in sorted(join_depths.items())} if probe == "P3" else None,
        "target_count_distribution": {str(k): v for k, v in sorted(target_counts.items())} if probe == "P3" else None,
        "split_distribution": dict(sorted(split_dist.items())),
        "counterfactual_pairs": len(pairs),
        "counterfactual_pair_errors": pair_errors,
        "pair_ids": sorted(pairs.keys()),
    }


def validate_dataset(root: str | Path, *, tokenizer_path: str | None = None,
                      variants: tuple[str, ...] = HARD_VARIANT_ORDER) -> dict[str, Any]:
    root = Path(root)
    tokenizer = None
    if tokenizer_path:
        from transformers import AutoTokenizer
        tokenizer = AutoTokenizer.from_pretrained(tokenizer_path, trust_remote_code=False, use_fast=True)
    reports: dict[str, Any] = {}
    for variant in variants:
        meta = HARD_VARIANTS[variant]
        path = root / meta["directory"] / "eval.jsonl"
        if not path.exists():
            reports[variant] = {"variant": variant, "n": 0, "errors": 1,
                               "error_examples": [f"missing file: {path}"], "ground_truth_pass_rate": 0.0}
            continue
        rows = []
        with path.open(encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    rows.append(json.loads(line))
        reports[variant] = validate_rows(rows, variant, tokenizer=tokenizer)
    total_n = sum(r["n"] for r in reports.values())
    total_errors = sum(r["errors"] for r in reports.values())
    return {
        "schema": "llm-rtf-hard-validation/v1",
        "dataset_version": HARD_DATASET_VERSION,
        "validated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "tokenizer_verified": tokenizer is not None,
        "total_samples": total_n,
        "total_errors": total_errors,
        "all_passed": total_errors == 0,
        "variants": reports,
    }


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", required=True, help="Hard dataset root directory")
    parser.add_argument("--tokenizer-path", default=None, help="Optional local Qwen2.5 tokenizer directory")
    parser.add_argument("--out", default=None, help="Optional JSON report path")
    parser.add_argument("--fail-on-error", action="store_true")
    args = parser.parse_args(argv)
    report = validate_dataset(args.dataset, tokenizer_path=args.tokenizer_path)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({
        "total_samples": report["total_samples"],
        "total_errors": report["total_errors"],
        "all_passed": report["all_passed"],
        "variants": {k: {"n": v["n"], "errors": v["errors"], "gt_pass_rate": v.get("ground_truth_pass_rate")}
                     for k, v in report["variants"].items()},
    }, indent=2, ensure_ascii=False))
    if args.fail_on_error and report["total_errors"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
