#!/usr/bin/env python3
"""Aggregate API/local evaluation runs produced by ``llm_rtf.evaluate``.

Discovers ``*.manifest.json`` sidecars in a runs directory, groups runs by their
``run_label`` (defaults to the requested model name), and reports per-probe
metrics, coverage, response provenance and deployment metadata.  It never
modifies the published ``summary/summary.json`` unless you point ``--out`` there.

Example::

    python scripts/summarize_api_runs.py --runs-dir runs --out summary/api_summary.json
"""
from __future__ import annotations

import argparse
import json
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

FIXED_MAX_TOKENS = {"P1": 128, "P2": 64, "P3": 128}


def mean(vals: list[Any]) -> float | None:
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


def pct(x: float | None) -> float | None:
    return round(100.0 * x, 2) if x is not None else None


def _scan_rows(path: Path) -> dict[str, dict]:
    latest: dict[str, dict] = {}
    if not path.exists():
        return latest
    with path.open(encoding="utf-8") as f:
        for line in f:
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(r, dict) and "sample_id" in r:
                latest[r["sample_id"]] = r
    return latest


def _metric_pct(rows: list[dict], key: str) -> float | None:
    return pct(mean([r.get("scores", {}).get(key) for r in rows]))


def _metric_raw(rows: list[dict], key: str) -> float | None:
    v = mean([r.get("scores", {}).get(key) for r in rows])
    return round(v, 4) if v is not None else None


def agg_probe(rows: list[dict], probe: str) -> dict:
    """Per-probe aggregate over non-error latest rows (official metric names)."""
    rs = [r for r in rows if not r.get("error")]
    errs = [r for r in rows if r.get("error")]
    out: dict[str, Any] = {
        "n": len(rs),
        "errors": len(errs),
        "mean_output_tokens": round(mean([(r.get("usage") or {}).get("completion_tokens") for r in rs]) or 0, 1),
        "mean_latency_seconds": round(mean([r.get("latency_seconds") for r in rs]) or 0, 2),
        "finish_reasons": dict(sorted(Counter(str(r.get("finish_reason")) for r in rs).items())),
        "response_models": sorted({r.get("response_model") for r in rs if r.get("response_model")}),
        "system_fingerprints": sorted({r.get("system_fingerprint") for r in rs if r.get("system_fingerprint")}),
    }
    rt = [r.get("reasoning_tokens") for r in rs if r.get("reasoning_tokens") is not None]
    if rt:
        out["mean_reasoning_tokens"] = round(mean(rt) or 0, 1)
    by_len: dict[int, list[dict]] = defaultdict(list)
    for r in rs:
        by_len[int(r["context_length"])].append(r)
    if probe == "P1":
        out.update(exact_match=_metric_pct(rs, "exact_match"), cer=_metric_raw(rs, "cer"),
                   valid_output_rate=_metric_pct(rs, "valid_output"),
                   completion_rate=_metric_pct(rs, "completion"))
        out["by_length"] = [{"length": L, "n": len(v), "exact_match": _metric_pct(v, "exact_match"),
                             "completion_rate": _metric_pct(v, "completion")}
                            for L, v in sorted(by_len.items())]
    elif probe == "P2":
        out.update(exact_match=_metric_pct(rs, "exact_match"),
                   valid_answer_rate=_metric_pct(rs, "valid_answer"),
                   invalid_output_rate=_metric_pct(rs, "invalid_output"),
                   completion_rate=_metric_pct(rs, "completion"))
        out["by_length"] = [{"length": L, "n": len(v), "exact_match": _metric_pct(v, "exact_match"),
                             "completion_rate": _metric_pct(v, "completion")}
                            for L, v in sorted(by_len.items())]
    elif probe == "P3":
        out.update(exact_match=_metric_pct(rs, "exact_match"),
                   retrieval_accuracy=_metric_pct(rs, "retrieval_accuracy"),
                   multi_target_accuracy=_metric_pct(rs, "multi_target_accuracy"),
                   cer=_metric_raw(rs, "cer"),
                   completion_rate=_metric_pct(rs, "completion"))
        out["by_length"] = [{"length": L, "n": len(v), "exact_match": _metric_pct(v, "exact_match"),
                             "completion_rate": _metric_pct(v, "completion")}
                            for L, v in sorted(by_len.items())]
    elif probe == "P4":
        out.update(exact_sequence_match=_metric_pct(rs, "exact_sequence_match"),
                   repetition_count_accuracy=_metric_pct(rs, "repetition_count_accuracy"),
                   format_validity=_metric_pct(rs, "format_validity"),
                   completion_rate=_metric_pct(rs, "completion"))
        by_count: dict[int, list[dict]] = defaultdict(list)
        for r in rs:
            count = (r.get("metadata") or {}).get("repetition_count")
            if count is not None:
                by_count[int(count)].append(r)
        if by_count:
            out["by_rep_count"] = [{"count": c, "n": len(v),
                                    "exact_sequence_match": _metric_pct(v, "exact_sequence_match"),
                                    "repetition_count_accuracy": _metric_pct(v, "repetition_count_accuracy"),
                                    "completion_rate": _metric_pct(v, "completion")}
                                   for c, v in sorted(by_count.items())]
    return out


def _load_manifest(path: Path) -> dict:
    m = json.loads(path.read_text(encoding="utf-8"))
    rid = m.get("run_id")
    if not rid:
        raise ValueError(f"manifest without run_id: {path}")
    results = path.parent / f"{rid}.results.jsonl"
    m["_manifest_path"] = path.name
    m["_results_path"] = results
    return m


def coverage_for(manifest: dict, rows: dict[str, dict]) -> dict:
    sel = manifest.get("selection") or {}
    selected_n = int(sel.get("selected") or 0)
    completed = [r for r in rows.values() if not r.get("error")]
    errors = [r for r in rows.values() if r.get("error")]
    return {
        "selected_n": selected_n,
        "completed_n": len(completed),
        "error_n": len(errors),
        "missing_n": max(0, selected_n - len(completed) - len(errors)),
        "complete": len(completed) == selected_n and len(errors) == 0,
    }


def summarize_run_dir(run_dir: Path) -> dict:
    manifests = [_load_manifest(p) for p in sorted(run_dir.glob("*.manifest.json"))]
    if not manifests:
        raise SystemExit(f"no *.manifest.json found in {run_dir} (run llm_rtf.evaluate first)")
    grouped: dict[str, list[dict]] = defaultdict(list)
    for m in manifests:
        label = m.get("run_label") or m.get("requested_model") or m.get("run_id")
        grouped[str(label)].append(m)

    groups: dict[str, dict] = {}
    for label, ms in sorted(grouped.items()):
        per_probe_rows: dict[str, dict[str, dict]] = defaultdict(dict)
        per_probe_meta: dict[str, list[dict]] = defaultdict(list)
        for m in ms:
            probe = m.get("probe")
            if probe not in ("P1", "P2", "P3", "P4"):
                continue
            rows = _scan_rows(m["_results_path"])
            per_probe_rows[probe].update(rows)
            per_probe_meta[probe].append(m)
        probes: dict[str, dict] = {}
        for probe in ("P1", "P2", "P3", "P4"):
            if probe not in per_probe_rows:
                continue
            ms_p = per_probe_meta[probe]
            rows = per_probe_rows[probe]
            agg = agg_probe(list(rows.values()), probe)
            cov = coverage_for(ms_p[0], rows)
            if len(ms_p) > 1:
                selected_total = sum(int((m.get("selection") or {}).get("selected") or 0) for m in ms_p)
                completed_n = sum(1 for r in rows.values() if not r.get("error"))
                error_n = sum(1 for r in rows.values() if r.get("error"))
                cov = {
                    "selected_n": selected_total,
                    "completed_n": completed_n,
                    "error_n": error_n,
                    "missing_n": max(0, selected_total - len(rows)),
                    "complete": completed_n >= selected_total - error_n and completed_n + error_n >= selected_total and error_n == 0,
                }
            selection = dict(ms_p[0].get("selection") or {})
            selection.update({
                "full_probe_selected": bool(
                    selection.get("selected") == selection.get("eligible") == selection.get("rows_total")
                ),
                "skipped_by_context": selection.get("skipped_by_context"),
                "skipped_by_output_cap": selection.get("skipped_by_output_cap"),
            })
            agg.update({
                "coverage": cov,
                "selection": selection,
                "max_context": ms_p[0].get("max_context"),
                "max_output_tokens": ms_p[0].get("max_output_tokens"),
                "run_ids": [m.get("run_id") for m in ms_p],
                "manifests": [m.get("_manifest_path") for m in ms_p],
            })
            probes[probe] = agg
        groups[label] = {
            "deployment": {
                "requested_models": sorted({m.get("requested_model") for m in ms if m.get("requested_model")}),
                "endpoints": sorted({m.get("endpoint") for m in ms if m.get("endpoint")}),
                "response_models": sorted({
                    r.get("response_model") for rows in per_probe_rows.values()
                    for r in rows.values() if r.get("response_model")
                }),
                "system_fingerprints": sorted({
                    r.get("system_fingerprint") for rows in per_probe_rows.values()
                    for r in rows.values() if r.get("system_fingerprint")
                }),
                "reasoning_effort": sorted({str(m.get("reasoning_effort")) for m in ms}),
                "serving_metadata": [m.get("serving_metadata") or {} for m in ms],
                "extra_body": [m.get("extra_body") or {} for m in ms],
                "decoding": ms[0].get("decoding") if ms else None,
                "auth": sorted({m.get("auth") for m in ms if m.get("auth")}),
            },
            "probes": probes,
            "coverage": {
                "probes_present": [p for p in ("P1", "P2", "P3", "P4") if p in probes],
                "all_probes_present": all(p in probes for p in ("P1", "P2", "P3", "P4")),
                "all_selected_complete": all(p["coverage"]["complete"] for p in probes.values()),
                "full_eval_complete": (
                    all(p in probes for p in ("P1", "P2", "P3", "P4"))
                    and all(p["coverage"]["complete"] and p["selection"].get("full_probe_selected")
                            for p in probes.values())
                ),
            },
        }
    return {
        "schema": "llm-rtf-api-summary/v1",
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "dataset_version": "2.0.0",
        "note": "Deployment provenance is recorded per run; metrics use the official deterministic scorers.",
        "groups": groups,
    }


def print_table(summary: dict) -> None:
    cols = {
        "P1": [("exact_match", "P1_EM"), ("cer", "P1_CER"), ("valid_output_rate", "P1_valid"), ("completion_rate", "P1_comp")],
        "P2": [("exact_match", "P2_EM"), ("valid_answer_rate", "P2_valid"), ("completion_rate", "P2_comp")],
        "P3": [("exact_match", "P3_EM"), ("multi_target_accuracy", "P3_multi"), ("retrieval_accuracy", "P3_retr"), ("completion_rate", "P3_comp")],
        "P4": [("exact_sequence_match", "P4_seq"), ("repetition_count_accuracy", "P4_cnt"),
               ("format_validity", "P4_fmt"), ("completion_rate", "P4_comp")],
    }
    for label, group in summary["groups"].items():
        dep = group["deployment"]
        print(f"== {label}")
        print(f"   models={dep['requested_models']} response_models={dep['response_models']} "
              f"fingerprints={dep['system_fingerprints']} reasoning_effort={dep['reasoning_effort']} "
              f"endpoints={dep['endpoints']}")
        cov = group["coverage"]
        print(f"   probes={cov['probes_present']} all_selected_complete={cov['all_selected_complete']} "
              f"full_eval_complete={cov['full_eval_complete']}")
        for probe, agg in group["probes"].items():
            parts = [f"{name}={agg.get(key)}" for key, name in cols[probe]]
            c = agg["coverage"]
            sel = agg["selection"]
            print(f"   {probe} n={agg['n']} err={agg['errors']} cov={c['completed_n']}/{c['selected_n']} "
                  f"skip_ctx={sel.get('skipped_by_context')} skip_out={sel.get('skipped_by_output_cap')} "
                  + " ".join(parts)
                  + f" mean_lat={agg.get('mean_latency_seconds')}s finish={agg.get('finish_reasons')}")


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--runs-dir", default="runs")
    ap.add_argument("--out", default="summary/api_summary.json")
    args = ap.parse_args(argv)
    summary = summarize_run_dir(Path(args.runs_dir))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print_table(summary)
    print("wrote", out)


if __name__ == "__main__":
    main()
