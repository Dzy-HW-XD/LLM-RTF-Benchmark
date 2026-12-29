"""Metrics for the additive P2/P3 hard/challenge evaluation runs.

All metrics are deterministic functions of the result rows.  The official strict
scorers are used unchanged; this module only adds the requested slices, counterfactual
pair accuracy, position sensitivity and metadata summaries.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any


def _mean(vals: list[float | None]) -> float | None:
    vals = [float(v) for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


def _pct(v: float | None) -> float | None:
    return round(100.0 * v, 2) if v is not None else None


def _exact(row: dict) -> float:
    return float((row.get("scores") or {}).get("exact_match") or 0.0)


def _by_key(rows: list[dict], fn) -> dict[str, dict]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        groups[str(fn(r))].append(r)
    return {
        k: {"n": len(v), "accuracy": _pct(_mean([_exact(r) for r in v]))}
        for k, v in sorted(groups.items())
    }


def counterfactual_pair_metrics(rows: list[dict]) -> dict[str, Any]:
    pairs: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        md = r.get("metadata") or {}
        pid = md.get("pair_id")
        if pid:
            pairs[pid].append(r)
    complete = 0
    correct = 0
    partial = 0
    for pid, members in pairs.items():
        if len(members) != 2:
            continue
        complete += 1
        hits = sum(1 for r in members if _exact(r) == 1.0)
        if hits == 2:
            correct += 1
        elif hits == 1:
            partial += 1
    return {
        "n_pairs": len(pairs),
        "complete_pairs": complete,
        "correct_pairs": correct,
        "partial_pairs": partial,
        "pair_accuracy": _pct(correct / complete) if complete else None,
        "pair_partial_rate": _pct(partial / complete) if complete else None,
    }


def _position_sensitivity(rows: list[dict]) -> dict[str, Any]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        md = r.get("metadata") or {}
        pct = md.get("evidence_position_pct")
        if pct is not None:
            groups[str(pct)].append(r)
    by_pos = {
        k: {"n": len(v), "accuracy": _pct(_mean([_exact(r) for r in v]))}
        for k, v in sorted(groups.items(), key=lambda kv: int(kv[0]))
    }
    accs = [x["accuracy"] for x in by_pos.values() if x["accuracy"] is not None]
    return {
        "by_evidence_position_pct": by_pos,
        "range_pp": round(max(accs) - min(accs), 2) if accs else None,
    }


def _distribution(rows: list[dict], key: str) -> dict[str, int]:
    return dict(sorted(Counter(str((r.get("metadata") or {}).get(key)) for r in rows).items()))


def summarize_rows(rows: list[dict], probe: str | None = None) -> dict[str, Any]:
    latest: dict[str, dict] = {}
    for r in rows:
        if r.get("sample_id"):
            latest[r["sample_id"]] = r
    rows = list(latest.values())
    errors = [r for r in rows if r.get("error")]
    rs = [r for r in rows if not r.get("error")]
    if not rs:
        return {"n": 0, "errors": len(errors)}
    probe = probe or rs[0].get("probe_type")
    variant = (rs[0].get("metadata") or {}).get("variant")
    tier = (rs[0].get("metadata") or {}).get("tier")
    types = _by_key(rs, lambda r: (r.get("metadata") or {}).get("task_type"))
    out: dict[str, Any] = {
        "variant": variant,
        "tier": tier,
        "probe": probe,
        "n": len(rs),
        "errors": len(errors),
        "overall_accuracy": _pct(_mean([_exact(r) for r in rs])),
        "exact_match": _pct(_mean([_exact(r) for r in rs])),
        "difficulty_accuracy": _pct(_mean([_exact(r) for r in rs])),
        "type_wise_accuracy": types,
        "counterfactual_pair_accuracy": counterfactual_pair_metrics(rs),
        "evidence_position_sensitivity": _position_sensitivity(rs),
        "valid_answer_rate": _pct(_mean([(r.get("scores") or {}).get("valid_answer") for r in rs])),
        "invalid_output_rate": _pct(_mean([(r.get("scores") or {}).get("invalid_output") for r in rs])),
        "completion_rate": _pct(_mean([(r.get("scores") or {}).get("completion") for r in rs])),
        "metadata_stats": {
            "mean_context_tokens": round(_mean([r.get("context_length") for r in rs]) or 0, 1),
            "mean_prompt_tokens": round(_mean([r.get("context_length") for r in rs]) or 0, 1),
            "mean_target_position": round(_mean([r.get("target_position") for r in rs]) or 0, 4),
            "mean_evidence_count": round(_mean([(r.get("metadata") or {}).get("n_evidence_records") for r in rs]) or 0, 2),
            "mean_distractors": round(_mean([(r.get("metadata") or {}).get("n_distractors") for r in rs]) or 0, 2),
            "mean_answer_length": round(_mean([len(r.get("expected_answer") or "") for r in rs]) or 0, 2),
            "mean_join_depth": round(_mean([(r.get("metadata") or {}).get("join_depth") for r in rs if (r.get("metadata") or {}).get("join_depth") is not None]) or 0, 2) if probe == "P3" else None,
            "mean_distractors": round(_mean([(r.get("metadata") or {}).get("n_distractors") for r in rs]) or 0, 2),
            "mean_decoy_chain_records": round(_mean([(r.get("metadata") or {}).get("n_decoy_chain_records") for r in rs]) or 0, 2) if probe == "P3" else None,
            "distractor_count_distribution": _distribution(rs, "n_distractors"),
            "join_depth_distribution": _distribution(rs, "join_depth") if probe == "P3" else None,
            "answer_length_distribution": dict(sorted(Counter(str(len(r.get("expected_answer") or "")) for r in rs).items())),
            "context_length_distribution": dict(sorted(Counter(str(r.get("context_length")) for r in rs).items())),
        },
    }
    if probe == "P2":
        by_task = _by_key(rs, lambda r: (r.get("metadata") or {}).get("task_type"))
        out["difficulty_by_type"] = by_task
        expected_yes = sum(1 for r in rs if r.get("expected_answer") == "Yes")
        expected_no = sum(1 for r in rs if r.get("expected_answer") == "No")
        # Balance of the dataset's expected answers; predicted balance is also
        # recorded for format/behaviour analysis.
        pred_yes = 0
        pred_no = 0
        for r in rs:
            raw = (r.get("output") or "").strip().strip('"\'').rstrip(".!").strip().lower()
            if raw == "yes":
                pred_yes += 1
            elif raw == "no":
                pred_no += 1
        out["yes_no_balance"] = {
            "expected": {"Yes": expected_yes, "No": expected_no},
            "predicted": {"Yes": pred_yes, "No": pred_no},
        }
    else:
        out["difficulty_by_type"] = types
        by_ctx = _by_key(rs, lambda r: r.get("context_length"))
        out.update({
            "accuracy_by_context_length": by_ctx,
            "per_target_accuracy": _pct(_mean([(r.get("scores") or {}).get("multi_target_accuracy") for r in rs])),
            "cross_record_join_accuracy": types.get("cross_record_join", {}).get("accuracy"),
            "near_duplicate_accuracy": types.get("near_duplicate", {}).get("accuracy"),
            "multi_target_complete_accuracy": types.get("multi_target", {}).get("accuracy"),
            "conditional_versioned_retrieval_accuracy": types.get("conditional_versioned_retrieval", {}).get("accuracy"),
        })
        mt = [r for r in rs if (r.get("metadata") or {}).get("task_type") == "multi_target"]
        out["multi_target_per_target_accuracy"] = _pct(_mean([(r.get("scores") or {}).get("multi_target_accuracy") for r in mt]))
        out["multi_target_by_count"] = {
            k: {"n": len(v), "complete_accuracy": _pct(_mean([_exact(r) for r in v]))}
            for k, v in sorted(
                ((k, v) for k, v in _group_by_target_count(rs).items()), key=lambda kv: int(kv[0])
            )
        }
    return out


def _group_by_target_count(rows: list[dict]) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        md = r.get("metadata") or {}
        if md.get("target_count") is not None:
            groups[str(md["target_count"])].append(r)
    return groups
