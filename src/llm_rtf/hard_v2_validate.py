"""Independent validation for the additive P2/P3 Hard v2 pilot datasets."""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from .hard_v2_config import HARD_V2_DATASET_VERSION, HARD_V2_VARIANTS, HARD_V2_VARIANT_ORDER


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
    errors: list[str] = []
    if probe == "P2":
        if task == "multi_entity_chain":
            kf = spec["key_facts"]
            return ("Yes" if (kf["permit_valid"] and kf["beacon_active"]) else "No"), errors
        if task == "conflicting_revisions":
            return ("Yes" if bool(spec["key_facts"]["security_violation_cleared"]) else "No"), errors
        if task == "temporal_overlap":
            return ("Yes" if spec["state_at_question_date"] == "approved" else "No"), errors
        if task == "rule_precedence_multi":
            kf = spec["key_facts"]
            eligible = (not kf["security_failure"]) and (not kf["deployment_freeze"]) and (
                (not spec["failed_inspection"]) or kf["emergency_waiver"])
            return ("Yes" if eligible else "No"), errors
    else:
        if task in ("deep_alias_join", "versioned_conflict", "multi_target_deep"):
            if task == "multi_target_deep":
                return ", ".join(spec["values"]), errors
            return str(spec["expected_code"]), errors
        if task == "reverse_versioned":
            return str(spec["expected_station"]), errors
    errors.append(f"unknown task {probe}/{task}")
    return "", errors


def validate_rows(rows: list[dict], variant: str, *, tokenizer=None) -> dict[str, Any]:
    meta = HARD_V2_VARIANTS[variant]
    probe = meta["probe"]
    errors: list[str] = []
    ids = set(); hashes: dict[str, str] = {}; duplicates = 0; context_errors = 0
    gt_checked = gt_passed = 0
    type_counts: Counter = Counter(); yn: Counter = Counter(); dist: Counter = Counter()
    answer_lens: Counter = Counter(); join_depths: Counter = Counter(); target_counts: Counter = Counter()
    contexts: Counter = Counter(); positions: Counter = Counter(); splits: Counter = Counter()
    pairs: dict[str, list[dict]] = defaultdict(list)

    for row in rows:
        sid = row.get("sample_id", "<no id>")
        md = row.get("metadata") or {}
        if sid in ids:
            errors.append(f"{sid}: duplicate sample_id")
        ids.add(sid)
        h = hashlib.sha256(row.get("prompt", "").encode("utf-8")).hexdigest()
        if h in hashes:
            duplicates += 1; errors.append(f"{sid}: duplicate prompt hash of {hashes[h]}")
        hashes[h] = sid
        if row.get("probe_type") != probe: errors.append(f"{sid}: wrong probe_type")
        if row.get("dataset_version") != meta["version"]: errors.append(f"{sid}: dataset_version mismatch")
        if md.get("variant") != meta["version"]: errors.append(f"{sid}: metadata variant mismatch")
        expected_scorer = "p2_yes_no" if probe == "P2" else "p3_retrieval"
        if row.get("scorer") != expected_scorer: errors.append(f"{sid}: scorer mismatch")
        splits[row.get("split")] += 1
        if tokenizer is not None:
            actual = len(tokenizer.encode(row.get("prompt", ""), add_special_tokens=False))
            if actual != row.get("context_length"):
                context_errors += 1; errors.append(f"{sid}: context_length {row.get('context_length')} != {actual}")
        task = md.get("task_type")
        type_counts[task] += 1
        contexts[int(row.get("context_length", 0))] += 1
        positions[int(md.get("evidence_position_pct", -1))] += 1
        dist[int(md.get("n_distractors", -1))] += 1
        answer = row.get("expected_answer", "")
        answer_lens[len(answer)] += 1
        if md.get("join_depth") is not None: join_depths[int(md["join_depth"])] += 1
        if md.get("target_count") is not None: target_counts[int(md["target_count"])] += 1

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
            if answer not in ("Yes", "No"): errors.append(f"{sid}: P2 answer is not Yes/No")
            yn[answer] += 1
            if "Output exactly one word: Yes or No." not in row.get("user_prompt", ""):
                errors.append(f"{sid}: missing strict P2 format instruction")
            for block in md.get("evidence_blocks", []):
                if row["prompt"].count(block) != 1:
                    errors.append(f"{sid}: evidence block missing/duplicated")
            if md.get("n_distractors", 0) > 0:
                n_notes = row["prompt"].count("Unrelated archive note")
                if n_notes != md["n_distractors"]:
                    errors.append(f"{sid}: distractor notes {n_notes} != {md['n_distractors']}")
        else:
            values = md.get("expected_values") or []
            if not values: errors.append(f"{sid}: missing expected_values")
            if task == "multi_target_deep":
                if answer != ", ".join(values): errors.append(f"{sid}: multi-target expected answer mismatch")
                if md.get("target_count") != len(values): errors.append(f"{sid}: target_count mismatch")
            else:
                if values != [answer]: errors.append(f"{sid}: expected_values mismatch")
            for block in md.get("evidence_blocks", []):
                if row["prompt"].count(block) != 1:
                    errors.append(f"{sid}: evidence record missing/duplicated")
            if md.get("n_distractors", 0) > 0:
                n_dist = row["prompt"].count("note=routine unrelated record.")
                if n_dist != md["n_distractors"]:
                    errors.append(f"{sid}: distractor records {n_dist} != {md['n_distractors']}")
            if task == "deep_alias_join":
                if md.get("join_depth") != 5: errors.append(f"{sid}: deep_alias_join depth != 5")
                for rec in md.get("records", []):
                    if f"station={spec.get('station')};" in rec and answer in rec:
                        errors.append(f"{sid}: answer appears in a single station record")
                decoy = md.get("decoy_chain_records") or []
                if len(decoy) < 3: errors.append(f"{sid}: missing decoy chain")
                for rec in decoy:
                    if answer in rec: errors.append(f"{sid}: answer appears in decoy chain")
            if task == "versioned_conflict":
                versions = spec.get("versions", [])
                if len(versions) < 3: errors.append(f"{sid}: fewer than 3 versions")
                active = [v for v in versions if v["status"] == "active"]
                if not active: errors.append(f"{sid}: no active version")
                else:
                    max_rev = max(v["revision"] for v in active)
                    top = [v for v in active if v["revision"] == max_rev]
                    if len(top) != 1 or top[0]["code"] != answer:
                        errors.append(f"{sid}: versioned answer not unique highest active")
            if task == "reverse_versioned":
                # answer must be the unique station holding target_code active at highest revision
                recs = spec.get("records") if md.get("pair_member") == "a" else spec.get("records_alt")
                if recs is None:
                    recs = spec.get("records", [])
                active = [(r, st) for st, c, r, status in recs
                          if c == spec["target_code"] and status == "active"]
                if not active: errors.append(f"{sid}: no active target code")
                else:
                    max_rev = max(r for r, _ in active)
                    top = [st for r, st in active if r == max_rev]
                    if len(top) != 1 or top[0] != answer:
                        errors.append(f"{sid}: reverse versioned answer not unique highest active")
            # Format instruction checks
            if task == "multi_target_deep":
                if "Reply with only the codes in exactly this order" not in row["user_prompt"]:
                    errors.append(f"{sid}: missing strict P3 multi format instruction")
            elif task == "reverse_versioned":
                if "Reply with only the station name" not in row["user_prompt"]:
                    errors.append(f"{sid}: missing strict P3 station format instruction")
            else:
                if "Reply with only the code" not in row["user_prompt"] or "preserving its characters exactly" not in row["user_prompt"]:
                    errors.append(f"{sid}: missing strict P3 code format instruction")
        pairs[md.get("pair_id", "")].append(row)

    pair_errors = 0
    for pair_id, members in sorted(pairs.items()):
        if len(members) != 2:
            pair_errors += 1; errors.append(f"{pair_id}: expected 2 members, got {len(members)}"); continue
        a, b = sorted(members, key=lambda r: r["metadata"].get("pair_member", ""))
        ma, mb = a["metadata"], b["metadata"]
        if a.get("split") != b.get("split"): errors.append(f"{pair_id}: pair crosses splits")
        if a.get("expected_answer") == b.get("expected_answer"):
            pair_errors += 1; errors.append(f"{pair_id}: counterfactual did not change answer")
        if ma.get("original_answer") != a["expected_answer"] or ma.get("counterfactual_answer") != b["expected_answer"]:
            errors.append(f"{pair_id}: pair answer metadata mismatch (a)")
        if mb.get("original_answer") != a["expected_answer"] or mb.get("counterfactual_answer") != b["expected_answer"]:
            errors.append(f"{pair_id}: pair answer metadata mismatch (b)")
        if a.get("context_length") != b.get("context_length"): errors.append(f"{pair_id}: pair context lengths differ")
        fa = _flatten(ma.get("ground_truth", {}).get("key_facts", {}))
        fb = _flatten(mb.get("ground_truth", {}).get("key_facts", {}))
        diffs = [k for k in sorted(set(fa) | set(fb)) if fa.get(k) != fb.get(k)]
        if len(diffs) != 1:
            pair_errors += 1; errors.append(f"{pair_id}: expected exactly 1 changed key fact, got {diffs}")
        ra, rb = ma.get("records", []), mb.get("records", [])
        rec_diffs = sum(1 for x, y in zip(ra, rb) if x != y) + abs(len(ra) - len(rb))
        q_diff = 1 if ma.get("question") != mb.get("question") else 0
        if rec_diffs + q_diff != 1:
            pair_errors += 1
            errors.append(f"{pair_id}: expected exactly one changed record/question, got records={rec_diffs} question={q_diff}")
        if ma.get("n_distractors") != mb.get("n_distractors"): errors.append(f"{pair_id}: distractor counts differ")
        if ma.get("evidence_position_pct") != mb.get("evidence_position_pct"): errors.append(f"{pair_id}: positions differ")
    if probe == "P2":
        yes, no = yn.get("Yes", 0), yn.get("No", 0)
        if abs(yes - no) > 2: errors.append(f"{variant}: Yes/No imbalance {yes}/{no}")

    return {
        "variant": variant, "probe": probe, "tier": meta["tier"], "n": len(rows), "errors": len(errors),
        "error_examples": errors[:30], "ground_truth_checked": gt_checked, "ground_truth_passed": gt_passed,
        "ground_truth_pass_rate": round(gt_passed / gt_checked, 4) if gt_checked else 0.0,
        "duplicate_prompts": duplicates, "context_length_errors": context_errors,
        "unique_sample_ids": len(ids), "unique_prompt_hashes": len(hashes),
        "task_type_distribution": dict(sorted(type_counts.items())),
        "yes_no_distribution": dict(sorted(yn.items())) if probe == "P2" else None,
        "context_length_distribution": {str(k): v for k, v in sorted(contexts.items())},
        "mean_context_tokens": round(sum(k * v for k, v in contexts.items()) / len(rows), 2) if rows else 0,
        "position_distribution": {str(k): v for k, v in sorted(positions.items())},
        "distractor_count_distribution": {str(k): v for k, v in sorted(dist.items())},
        "answer_length_distribution": {str(k): v for k, v in sorted(answer_lens.items())},
        "join_depth_distribution": {str(k): v for k, v in sorted(join_depths.items())} if probe == "P3" else None,
        "target_count_distribution": {str(k): v for k, v in sorted(target_counts.items())} if probe == "P3" else None,
        "split_distribution": dict(sorted(splits.items())), "counterfactual_pairs": len(pairs),
        "counterfactual_pair_errors": pair_errors, "pair_ids": sorted(pairs.keys()),
    }


def validate_dataset(root: str | Path, *, tokenizer_path: str | None = None,
                      variants: tuple[str, ...] = HARD_V2_VARIANT_ORDER) -> dict[str, Any]:
    root = Path(root)
    tokenizer = None
    if tokenizer_path:
        from transformers import AutoTokenizer
        tokenizer = AutoTokenizer.from_pretrained(tokenizer_path, trust_remote_code=False, use_fast=True)
    reports = {}
    for variant in variants:
        meta = HARD_V2_VARIANTS[variant]
        path = root / meta["directory"] / "eval.jsonl"
        if not path.exists():
            reports[variant] = {"variant": variant, "n": 0, "errors": 1,
                               "error_examples": [f"missing file: {path}"], "ground_truth_pass_rate": 0.0}
            continue
        rows = [json.loads(l) for l in path.open(encoding="utf-8") if l.strip()]
        reports[variant] = validate_rows(rows, variant, tokenizer=tokenizer)
    total_n = sum(r["n"] for r in reports.values())
    total_errors = sum(r["errors"] for r in reports.values())
    return {"schema": "llm-rtf-hard-v2-validation/v1", "dataset_version": HARD_V2_DATASET_VERSION,
            "validated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "tokenizer_verified": tokenizer is not None, "total_samples": total_n,
            "total_errors": total_errors, "all_passed": total_errors == 0, "variants": reports}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", required=True)
    parser.add_argument("--tokenizer-path", default=None)
    parser.add_argument("--out", default=None)
    parser.add_argument("--fail-on-error", action="store_true")
    args = parser.parse_args(argv)
    report = validate_dataset(args.dataset, tokenizer_path=args.tokenizer_path)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"total_samples": report["total_samples"], "total_errors": report["total_errors"],
                      "all_passed": report["all_passed"],
                      "variants": {k: {"n": v["n"], "errors": v["errors"],
                                      "gt_pass_rate": v.get("ground_truth_pass_rate")}
                                   for k, v in report["variants"].items()}}, indent=2, ensure_ascii=False))
    if args.fail_on_error and report["total_errors"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
