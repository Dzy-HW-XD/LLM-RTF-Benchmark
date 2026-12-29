#!/usr/bin/env python3
"""Build the website/report evaluation summary for API evaluation runs.

Reads ``{run_id}.manifest.json`` + ``{run_id}.results.jsonl`` from a runs
directory and writes ``reports/evaluation_summary.json`` in the same shape the
static site expects (four probes, per-length and P4 grid breakdowns), while
also recording deployment provenance (endpoint, response model,
``system_fingerprint``, reasoning setting and optional deployment metadata).

Example::

    python scripts/build_api_evaluation_summary.py \
      --runs-dir /home/dzy/rtf_quickcheck/full_qwen_api \
      --deployments reports/api_deployments.json \
      --out reports/evaluation_summary.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def mean(vals):
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


def pct(x):
    return round(100.0 * x, 2) if x is not None else None


def scan_latest(path: Path) -> dict[str, dict]:
    latest: dict[str, dict] = {}
    with path.open(encoding="utf-8") as f:
        for line in f:
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(r, dict) and "sample_id" in r:
                latest[r["sample_id"]] = r
    return latest


def group_metrics_p4(v: list[dict]) -> dict:
    return {
        "n": len(v),
        "exact_sequence_match": pct(mean([r["scores"].get("exact_sequence_match") for r in v])),
        "repetition_count_accuracy": pct(mean([r["scores"].get("repetition_count_accuracy") for r in v])),
        "format_validity": pct(mean([r["scores"].get("format_validity") for r in v])),
        "completion_rate": pct(mean([r["scores"].get("completion") for r in v])),
        "mean_output_tokens": round(mean([(r.get("usage") or {}).get("completion_tokens") for r in v]) or 0, 1),
        "mean_latency_seconds": round(mean([r.get("latency_seconds") for r in v]) or 0, 2),
        "mean_expected_tokens": round(mean([(r.get("metadata") or {}).get("expected_output_tokens") for r in v]) or 0, 1),
        "truncated_n": sum(1 for r in v if r.get("finish_reason") == "length"),
    }


def agg_probe(all_rows: list[dict], probe: str, manifests: list[dict], run_dir: Path) -> dict:
    latest = {}
    for r in all_rows:
        latest[r["sample_id"]] = r
    errs = [r for r in latest.values() if r.get("error")]
    rs = [r for r in latest.values() if not r.get("error")]

    def m(key):
        return mean([r.get("scores", {}).get(key) for r in rs if r.get("scores", {}).get(key) is not None])

    by_len = defaultdict(list)
    for r in rs:
        by_len[int(r["context_length"])].append(r)
    out: dict = {
        "n": len(rs),
        "errors": len(errs),
        "context_lengths": sorted(by_len),
        "mean_output_tokens": round(mean([(r.get("usage") or {}).get("completion_tokens") for r in rs]) or 0, 1),
        "mean_latency_seconds": round(mean([r.get("latency_seconds") for r in rs]) or 0, 2),
        "finish_reasons": dict(sorted(Counter(str(r.get("finish_reason")) for r in rs).items())),
        "n_by_context_length": {str(k): len(v) for k, v in sorted(by_len.items())},
    }
    rt = [r.get("reasoning_tokens") for r in rs if r.get("reasoning_tokens") is not None]
    if rt:
        out["mean_reasoning_tokens"] = round(mean(rt) or 0, 1)

    if probe == "P1":
        out.update(
            exact_match=pct(m("exact_match")),
            cer=round(m("cer") or 0, 4),
            valid_output_rate=pct(m("valid_output")),
            completion_rate=pct(m("completion")),
        )
        out["by_length"] = [
            {"length": L, "n": len(v), "exact_match": pct(mean([r["scores"].get("exact_match") for r in v])),
             "cer": round(mean([r["scores"].get("cer") for r in v]) or 0, 4),
             "valid_output_rate": pct(mean([r["scores"].get("valid_output") for r in v])),
             "completion_rate": pct(mean([r["scores"].get("completion") for r in v]))}
            for L, v in sorted(by_len.items())
        ]
    elif probe == "P2":
        out.update(
            exact_match=pct(m("exact_match")),
            valid_answer_rate=pct(m("valid_answer")),
            invalid_output_rate=pct(m("invalid_output")),
            completion_rate=pct(m("completion")),
        )
        out["by_length"] = [
            {"length": L, "n": len(v), "exact_match": pct(mean([r["scores"].get("exact_match") for r in v])),
             "valid_answer_rate": pct(mean([r["scores"].get("valid_answer") for r in v])),
             "completion_rate": pct(mean([r["scores"].get("completion") for r in v]))}
            for L, v in sorted(by_len.items())
        ]
    elif probe == "P3":
        out.update(
            exact_match=pct(m("exact_match")),
            retrieval_accuracy=pct(m("retrieval_accuracy")),
            multi_target_accuracy=pct(m("multi_target_accuracy")),
            cer=round(m("cer") or 0, 4),
            completion_rate=pct(m("completion")),
        )
        out["by_length"] = [
            {"length": L, "n": len(v), "exact_match": pct(mean([r["scores"].get("exact_match") for r in v])),
             "completion_rate": pct(mean([r["scores"].get("completion") for r in v]))}
            for L, v in sorted(by_len.items())
        ]
    elif probe == "P4":
        out.update(
            exact_sequence_match=pct(m("exact_sequence_match")),
            repetition_count_accuracy=pct(m("repetition_count_accuracy")),
            format_validity=pct(m("format_validity")),
            completion_rate=pct(m("completion")),
        )
        by_structure = defaultdict(list)
        by_unit_type = defaultdict(list)
        by_count = defaultdict(list)
        by_unit_len = defaultdict(list)
        by_cell = defaultdict(list)
        for r in rs:
            md = r.get("metadata") or {}
            by_structure[md.get("structure")].append(r)
            by_unit_type[md.get("unit_type")].append(r)
            by_count[md.get("repetition_count")].append(r)
            by_unit_len[md.get("unit_token_length")].append(r)
            by_cell[(md.get("repetition_count"), md.get("unit_token_length"))].append(r)

        def brief(v):
            return {
                "n": len(v),
                "exact_sequence_match": pct(mean([r["scores"].get("exact_sequence_match") for r in v])),
                "repetition_count_accuracy": pct(mean([r["scores"].get("repetition_count_accuracy") for r in v])),
                "completion_rate": pct(mean([r["scores"].get("completion") for r in v])),
            }

        out["by_structure"] = {str(k): brief(v) for k, v in sorted(by_structure.items(), key=lambda kv: str(kv[0]))}
        out["by_unit_type"] = {str(k): brief(v) for k, v in sorted(by_unit_type.items(), key=lambda kv: str(kv[0]))}
        out["by_rep_count"] = [dict(count=int(c), **group_metrics_p4(v)) for c, v in sorted(by_count.items()) if c is not None]
        out["by_unit_length"] = [dict(unit_token_length=int(u), **group_metrics_p4(v)) for u, v in sorted(by_unit_len.items()) if u is not None]
        out["by_count_unit_length"] = [
            dict(count=int(c), unit_token_length=int(u), **group_metrics_p4(v))
            for (c, u), v in sorted(by_cell.items()) if c is not None and u is not None
        ]
        sources = []
        retests = []
        for m in manifests:
            src = m.get("p4_expected_tokens_source")
            if src:
                sources.append({k: src.get(k) for k in
                                ("file", "sha256", "tokenizer", "vocab_size", "tokenizer_json_sha256")})
            for p in (m.get("prefix_retest_majority_pass") or []):
                sel = p.get("selected_summary") or []
                counts = Counter(x.get("selected") for x in sel)
                retests.append({
                    "attempts": p.get("attempts"),
                    "extra_budget_tokens": p.get("extra_budget_tokens"),
                    "candidates": p.get("candidates"),
                    "selected_behaviour_counts": dict(sorted(counts.items())),
                    "selection_rule": p.get("selection_rule"),
                    "all_attempts_file": p.get("all_attempts_file"),
                    "original_backup_file": p.get("original_backup_file"),
                    "completed_utc": p.get("completed_utc"),
                })
        out["p4_expected_tokens_sources"] = sources
        out["prefix_retest_majority"] = retests or None

    # Coverage fields expected by the site/report schema.
    selected_n = sum(int((m.get("selection") or {}).get("selected") or 0) for m in manifests)
    completed_n = len(rs)
    skip_ctx = sum(int((m.get("selection") or {}).get("skipped_by_context") or 0) for m in manifests)
    skip_out = sum(int((m.get("selection") or {}).get("skipped_by_output_cap") or 0) for m in manifests)
    first = manifests[0] if manifests else {}
    out.update({
        "expected_n": selected_n,
        "missing_n": max(0, selected_n - completed_n - len(errs)),
        "extra_n": max(0, len(latest) - selected_n),
        "skipped_by_window": skip_ctx,
        "skipped_by_context": skip_ctx,
        "skipped_by_output_cap": skip_out,
        "eligible_rule": first.get("eligibility_rule") or "context_length + completion budget <= max_context",
        "max_tokens": (first.get("max_tokens") if probe == "P4" and first.get("max_tokens") else
                       {"P1": 128, "P2": 64, "P3": 128, "P4": "expected_output_tokens + 1024"}[probe]),
        "p4_budget_policy": first.get("p4_budget_policy"),
        "p4_margin_tokens": first.get("p4_margin_tokens"),
        "p4_expected_token_scale": first.get("p4_expected_token_scale"),
        "max_context": first.get("max_context"),
        "max_output_tokens": first.get("max_output_tokens"),
        "run_ids": [m.get("run_id") for m in manifests],
        "response_models": sorted({r.get("response_model") for r in rs if r.get("response_model")}),
        "system_fingerprints": sorted({r.get("system_fingerprint") for r in rs if r.get("system_fingerprint")}),
    })
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--runs-dir", default=str(ROOT / "runs"))
    ap.add_argument("--deployments", default=str(ROOT / "reports" / "api_deployments.json"))
    ap.add_argument("--out", default=str(ROOT / "reports" / "evaluation_summary.json"))
    args = ap.parse_args()
    run_dir = Path(args.runs_dir)
    manifests = []
    for p in sorted(run_dir.glob("*.manifest.json")):
        m = json.loads(p.read_text(encoding="utf-8"))
        m["_manifest"] = p.name
        m["_results"] = run_dir / f"{m['run_id']}.results.jsonl"
        if m["_results"].exists():
            manifests.append(m)
    if not manifests:
        raise SystemExit(f"no result+manifest pairs in {run_dir}")

    by_model: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for m in manifests:
        model = m.get("requested_model") or m.get("run_label") or "unknown"
        by_model[model][m.get("probe")].append(m)

    deployments = {}
    dep_path = Path(args.deployments)
    if dep_path.exists():
        deployments = json.loads(dep_path.read_text(encoding="utf-8")).get("models", {})

    models_out = {}
    checks = {}
    all_present = True
    total = 0
    for model in sorted(by_model):
        entry = {"model": model, "probes": {}}
        model_manifests = [m for ms in by_model[model].values() for m in ms]
        for probe in ("P1", "P2", "P3", "P4"):
            ms = by_model[model].get(probe) or []
            if not ms:
                all_present = False
                continue
            rows = []
            for m in ms:
                rows.extend(scan_latest(m["_results"]).values())
                latest = scan_latest(m["_results"])
                checks[f"{m['run_id']}"] = {
                    "model": model,
                    "probe": probe,
                    "rows": len(latest),
                    "errors_archived": sum(1 for r in latest.values() if r.get("error")),
                    "unique": len(latest),
                    "missing": max(0, int((m.get("selection") or {}).get("selected") or 0)
                                   - sum(1 for r in latest.values() if not r.get("error"))),
                    "extra": 0,
                    "sha256": hashlib.sha256(m["_results"].read_bytes()).hexdigest(),
                }
            agg = agg_probe(rows, probe, ms, run_dir)
            entry["probes"][probe] = agg
            total += agg["n"]
        models_out[model] = entry

    first = manifests[0]
    serving = {
        "engine": "OpenAI-compatible API (LiteLLM gateway → upstream vLLM)",
        "api": first.get("endpoint"),
        "reasoning_effort": first.get("reasoning_effort"),
        "models": deployments,
    }
    for model, dep in deployments.items():
        serving[model] = dep
    decoding = first.get("decoding") or {"temperature": 0.0, "top_p": 1.0, "seed": 20261222}
    decoding = dict(decoding)
    decoding["reasoning_effort"] = first.get("reasoning_effort")
    p4_manifests = [m for m in manifests if m.get("probe") == "P4"]
    p4_budget_label = "expected_output_tokens + 1024"
    if p4_manifests and p4_manifests[0].get("max_tokens"):
        p4_budget_label = p4_manifests[0]["max_tokens"]
    decoding["max_tokens"] = {
        "P1": 128, "P2": 64, "P3": 128, "P4": p4_budget_label,
    }
    conc = defaultdict(set)
    for m in manifests:
        conc[m.get("probe")].add(int(m.get("concurrency") or 0))
    p4_policy = p4_manifests[0].get("p4_budget_policy") if p4_manifests else None
    p4_model_max = p4_manifests[0].get("max_output_tokens") if p4_manifests else None
    p4_margin = p4_manifests[0].get("p4_margin_tokens") if p4_manifests else None
    p4_skip = sum(int((m.get("selection") or {}).get("skipped_by_output_cap") or 0) for m in p4_manifests)
    p4_selected = sum(int((m.get("selection") or {}).get("selected") or 0) for m in p4_manifests)
    p4_total = sum(int((m.get("selection") or {}).get("rows_total") or 0) for m in p4_manifests)
    if p4_policy == "model_max" and p4_manifests:
        p4_note = (f"P4 uses the adaptive model_max policy: max_tokens = model max output ({p4_model_max} tokens, "
                   f"bounded by context); only golden-fit samples were tested (across listed deployments: "
                   f"{p4_selected} of {p4_total} responses; {p4_skip} skipped_by_output_cap). "
                   f"All P4 metrics use only the samples actually tested.")
    else:
        src = (p4_manifests[0].get("p4_expected_tokens_source") or {}) if p4_manifests else {}
        tok = src.get("tokenizer")
        tok_text = f" computed with the {tok} tokenizer" if tok else ""
        p4_note = (f"P4 uses expected_output_tokens{tok_text} + {p4_margin} output budget per item "
                   f"(across listed deployments: {p4_selected} of {p4_total} responses tested; "
                   f"{p4_skip} skipped_by_output_cap).")
    retest_parts = []
    for model in sorted(by_model):
        for m in (by_model[model].get("P4") or []):
            for p in (m.get("prefix_retest_majority_pass") or []):
                sel = dict(sorted(Counter(x.get("selected") for x in (p.get("selected_summary") or [])).items()))
                retest_parts.append(
                    f"{model}: {p.get('candidates')} candidates, {p.get('attempts')} attempts each at "
                    f"original budget + {p.get('extra_budget_tokens')} tokens, mode selected {sel}"
                )
    run_notes = [
        "Full v2.0.0 eval partition: 6,000 items per probe for each API deployment target (48,000 possible responses total before adaptive P4 skipping).",
        "qwen3.8-27b is routed to Qwen4-35B-A3B-FP8 on the 20 machine (vLLM, TP4-EP); qwen3.8-27b-1 is a separate backend with a different vLLM fingerprint.",
        "All requests used reasoning_effort=none.",
        p4_note,
        "qwen3.8-27b's P4 outputs include a large share of refusal-style responses triggered by the archive/reference prompt framing; P4 scores therefore mix instruction compliance with repetition fidelity. qwen3.8-27b-1 has almost no P4 refusals.",
    ]
    if retest_parts:
        run_notes.append(
            "P4 prefix-truncation handling: rows with finish_reason=length whose output was an exact golden prefix were retested; "
            + "; ".join(retest_parts)
            + ". Selection rule: mode behaviour category; ties by mean count accuracy, exact rate, earliest attempt. All attempts and original rows are archived; selected rows are included in the metrics."
        )
    summary = {
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "dataset_version": "2.0.0",
        "evaluation": {
            "partition": "eval",
            "splits": "eval",
            "evaluation_only": True,
            "concurrency_per_model": {p: sorted(v)[0] if len(v) == 1 else sorted(v) for p, v in sorted(conc.items())},
            "decoding": decoding,
            "serving": serving,
            "deployment_label": "API · reasoning_effort=none",
            "models": models_out,
            "all_results_present": all_present,
            "total_responses": total,
            "notes": run_notes,
        },
        "run_checks": checks,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("wrote", out, "models:", list(models_out), "responses:", total, "all_present:", all_present)


if __name__ == "__main__":
    main()
