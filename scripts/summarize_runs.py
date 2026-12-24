#!/usr/bin/env python3
"""Build the compact public v2.0.0 summary from completed raw evaluation outputs.

Raw outputs stay on the server.  The script validates that all expected eval items
are present for each eligible model/probe and records coverage and skips explicitly.
The evaluation is the single ``eval`` partition of dataset_v2.0.0 (6,000 items per
probe, 24,000 per model).
"""
from __future__ import annotations

import hashlib
import json
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path("/home/dzy/LLM-RTF-Benchmark")
RUNS = ROOT / "runs"
OUT = ROOT / "summary"
OUT.mkdir(exist_ok=True)
DS = ROOT / "dataset_v2.0.0"
DIRS = {"P1": "P1_Rare_Token", "P2": "P2_Binary_Decision", "P3": "P3_Long_Context_Retrieval", "P4": "P4_Repetition"}
FIXED_MAX_TOKENS = {"P1": 128, "P2": 64, "P3": 128}
MAX_CONTEXT = 131072
SERVING = {
    "engine": "vLLM 0.29.0",
    "api": "OpenAI-compatible /v1/chat/completions",
    "dtype": "bfloat16",
    "Qwen2.5-7B-Instruct": {
        "max_model_len": 131072, "tensor_parallel_size": 1,
        "gpu_memory_utilization": 0.60, "max_num_seqs": 64, "max_num_batched_tokens": 32768,
        "rope_scaling": "YaRN factor 4.0, original_max_position_embeddings 32768",
        "kv_cache_tokens": 539008,
    },
    "Qwen3-30B-A3B-Instruct-2507": {
        "max_model_len": 131072, "tensor_parallel_size": 2,
        "gpu_memory_utilization": 0.55, "max_num_seqs": 64, "max_num_batched_tokens": 32768,
        "rope_scaling": "native (no extension needed)",
        "kv_cache_tokens": 258192,
    },
}


def mean(vals):
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


def pct(x):
    return round(100.0 * x, 2) if x is not None else None


def dataset_rows(probe):
    rows = []
    for line in (DS / DIRS[probe] / "eval.jsonl").open(encoding="utf-8"):
        rows.append(json.loads(line))
    return rows


def max_tokens_for(probe, row=None):
    if probe == "P4":
        return int(row["metadata"]["expected_output_tokens"]) + 256
    return FIXED_MAX_TOKENS[probe]


def by_length_metrics(rs):
    by = defaultdict(list)
    for r in rs:
        by[r["context_length"]].append(r)
    return by


def agg_probe(rows, probe, md_by_id):
    rs = [r for r in rows if not r.get("error")]
    def m(key):
        return mean(r["scores"].get(key) for r in rs if r.get("scores"))
    out = {
        "n": len(rs),
        "context_lengths": sorted(set(r["context_length"] for r in rs)),
        "mean_output_tokens": round(mean((r.get("usage") or {}).get("completion_tokens") for r in rs) or 0, 1),
        "mean_latency_seconds": round(mean(r["latency_seconds"] for r in rs) or 0, 2),
        "finish_reasons": dict(sorted(Counter(str(r.get("finish_reason")) for r in rs).items())),
        "n_by_context_length": {str(k): v for k, v in sorted(Counter(r["context_length"] for r in rs).items())},
    }
    if probe == "P1":
        out.update(exact_match=pct(m("exact_match")), cer=round(m("cer") or 0, 4),
                   valid_output_rate=pct(m("valid_output")), completion_rate=pct(m("completion")))
        out["by_length"] = [{"length": L, "n": len(v),
                             "exact_match": pct(mean(x["scores"].get("exact_match") for x in v)),
                             "cer": round(mean(x["scores"].get("cer") for x in v) or 0, 4),
                             "completion_rate": pct(mean(x["scores"].get("completion") for x in v))}
                            for L, v in sorted(by_length_metrics(rs).items())]
    elif probe == "P2":
        out.update(exact_match=pct(m("exact_match")), valid_answer_rate=pct(m("valid_answer")),
                   invalid_output_rate=pct(m("invalid_output")), completion_rate=pct(m("completion")))
        out["by_length"] = [{"length": L, "n": len(v),
                             "exact_match": pct(mean(x["scores"].get("exact_match") for x in v)),
                             "valid_answer_rate": pct(mean(x["scores"].get("valid_answer") for x in v)),
                             "completion_rate": pct(mean(x["scores"].get("completion") for x in v))}
                            for L, v in sorted(by_length_metrics(rs).items())]
        by_ans = defaultdict(list)
        for r in rs: by_ans[r["expected_answer"]].append(r)
        out["by_answer"] = {k: {"n": len(v), "exact_match": pct(mean(x["scores"].get("exact_match") for x in v))}
                            for k, v in sorted(by_ans.items())}
    elif probe == "P3":
        out.update(exact_match=pct(m("exact_match")), retrieval_accuracy=pct(m("retrieval_accuracy")),
                   multi_target_accuracy=pct(m("multi_target_accuracy")), cer=round(m("cer") or 0, 4),
                   completion_rate=pct(m("completion")))
        out["by_length"] = [{"length": L, "n": len(v),
                             "exact_match": pct(mean(x["scores"].get("exact_match") for x in v)),
                             "completion_rate": pct(mean(x["scores"].get("completion") for x in v))}
                            for L, v in sorted(by_length_metrics(rs).items())]
        for field in ("retrieval_form", "target_type"):
            groups = defaultdict(list)
            for r in rs: groups[md_by_id[r["sample_id"]][field]].append(r)
            out["by_" + field] = {k: {"n": len(v), "exact_match": pct(mean(x["scores"].get("exact_match") for x in v))}
                                  for k, v in sorted(groups.items())}
    elif probe == "P4":
        out.update(exact_sequence_match=pct(m("exact_sequence_match")),
                   repetition_count_accuracy=pct(m("repetition_count_accuracy")),
                   format_validity=pct(m("format_validity")), completion_rate=pct(m("completion")))
        for field, label in (("structure", "structure"), ("unit_type", "unit_type")):
            groups = defaultdict(list)
            for r in rs: groups[md_by_id[r["sample_id"]][field]].append(r)
            out["by_" + label] = {k: {"n": len(v), "exact_sequence_match": pct(mean(x["scores"].get("exact_sequence_match") for x in v)),
                                      "repetition_count_accuracy": pct(mean(x["scores"].get("repetition_count_accuracy") for x in v)),
                                      "completion_rate": pct(mean(x["scores"].get("completion") for x in v))}
                                 for k, v in sorted(groups.items())}

        def group_metrics(v):
            return {
                "n": len(v),
                "exact_sequence_match": pct(mean(x["scores"].get("exact_sequence_match") for x in v)),
                "repetition_count_accuracy": pct(mean(x["scores"].get("repetition_count_accuracy") for x in v)),
                "format_validity": pct(mean(x["scores"].get("format_validity") for x in v)),
                "completion_rate": pct(mean(x["scores"].get("completion") for x in v)),
                "mean_output_tokens": round(mean((x.get("usage") or {}).get("completion_tokens") for x in v) or 0, 1),
                "mean_latency_seconds": round(mean(x["latency_seconds"] for x in v) or 0, 2),
                "mean_expected_tokens": round(mean(md_by_id[x["sample_id"]].get("expected_output_tokens", 0) for x in v) or 0, 1),
                "truncated_n": sum(1 for x in v if x.get("finish_reason") == "length"),
            }

        groups = defaultdict(list)
        for r in rs: groups[md_by_id[r["sample_id"]]["repetition_count"]].append(r)
        out["by_rep_count"] = [dict(count=c, **group_metrics(v)) for c, v in sorted(groups.items())]
        groups = defaultdict(list)
        for r in rs: groups[md_by_id[r["sample_id"]]["unit_token_length"]].append(r)
        out["by_unit_length"] = [dict(unit_token_length=l, **group_metrics(v)) for l, v in sorted(groups.items())]
        groups = defaultdict(list)
        for r in rs: groups[(md_by_id[r["sample_id"]]["repetition_count"], md_by_id[r["sample_id"]]["unit_token_length"])].append(r)
        out["by_count_unit_length"] = [dict(count=c, unit_token_length=l, **group_metrics(v))
                                      for (c, l), v in sorted(groups.items())]
    return out


def main():
    models = {
        "Qwen2.5-7B-Instruct": {"P1": "qwen25_v2_p1", "P2": "qwen25_v2_p2", "P3": "qwen25_v2_p3", "P4": "qwen25_v2_p4"},
        "Qwen3-30B-A3B-Instruct-2507": {"P1": "qwen3_v2_p1", "P2": "qwen3_v2_p2", "P3": "qwen3_v2_p3", "P4": "qwen3_v2_p4"},
    }
    runs = {}
    checks = {}
    for model, mapping in models.items():
        entry = {"model": model, "probes": {}}
        for probe, rid in mapping.items():
            path = RUNS / f"{rid}.results.jsonl"
            if not path.exists():
                print("MISSING", rid); continue
            rows = [json.loads(l) for l in path.open(encoding="utf-8")]
            errs = [r for r in rows if r.get("error")]
            rows = [r for r in rows if not r.get("error")]
            allrows = dataset_rows(probe)
            md_by_id = {r["sample_id"]: r["metadata"] for r in allrows}
            eligible = [r for r in allrows if r["context_length"] + max_tokens_for(probe, r) <= MAX_CONTEXT]
            expected_ids = {r["sample_id"] for r in eligible}
            got_ids = {r["sample_id"] for r in rows}
            entry["probes"][probe] = agg_probe(rows, probe, md_by_id)
            entry["probes"][probe].update({
                "expected_n": len(expected_ids),
                "missing_n": len(expected_ids - got_ids),
                "extra_n": len(got_ids - expected_ids),
                "skipped_by_window": len(allrows) - len(eligible),
                "eligible_rule": "context_length + completion budget <= 131072",
                "max_tokens": "expected_output_tokens + 256" if probe == "P4" else FIXED_MAX_TOKENS[probe],
            })
            checks[rid] = {"rows": len(rows), "errors_archived": len(errs), "unique": len(got_ids),
                           "missing": len(expected_ids - got_ids), "extra": len(got_ids - expected_ids),
                           "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
            print(rid, "rows", len(rows), "expected", len(expected_ids), "errors", len(errs), "missing", len(expected_ids - got_ids))
        runs[model] = entry
    summary = {
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "dataset_version": "2.0.0",
        "evaluation": {
            "partition": "eval",
            "splits": "eval",
            "evaluation_only": True,
            "concurrency_per_model": {"P1": 16, "P2": 16, "P3": 16, "P4": 32},
            "decoding": {"temperature": 0.0, "top_p": 1.0, "seed": 20261222,
                         "max_tokens": {"P1": 128, "P2": 64, "P3": 128, "P4": "expected_output_tokens + 256"}},
            "serving": SERVING,
            "models": runs,
            "all_results_present": all(c["missing"] == 0 for c in checks.values()),
            "total_responses": sum(p["n"] for m in runs.values() for p in m["probes"].values()),
        },
        "run_checks": checks,
    }
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # public examples from the single eval partition
    examples = []
    want = {"P1": [0, 3000], "P2": [0, 2000, 4000], "P3": [0, 2000, 4000]}
    for probe, idxs in want.items():
        rows = dataset_rows(probe)
        for i in idxs:
            r = rows[i]; m = r["metadata"]
            ex = {"sample_id": r["sample_id"], "probe": probe, "context_length": r["context_length"],
                  "expected_answer": r["expected_answer"], "target_position": r["target_position"]}
            if probe == "P1":
                ex.update(kind="char", target=r["expected_answer"], char_type=m["char_type"],
                           target_token_length=m["target_token_length"], task_form=m["task_form"],
                           position_label=m["target_position_label"])
            elif probe == "P2":
                ex.update(kind="evidence", evidence=m["evidence_text"], question=m["question"],
                           task_type=m["task_type"], answer=r["expected_answer"], complexity=m["complexity"],
                           distractor_level=m["distractor_level"])
            elif probe == "P3":
                ex.update(kind="record", record=m["target_record"], question=m["question"],
                           expected_values=m["expected_values"], retrieval_form=m["retrieval_form"])
            examples.append(ex)
    rows = dataset_rows("P4")
    seen = set()
    picks = []
    for i, r in enumerate(rows):
        m = r["metadata"]
        key = (m["repetition_count"], m["unit_token_length"])
        if key in seen:
            continue
        if key in ((50, 10), (100, 50), (400, 100), (1000, 10)):
            seen.add(key); picks.append(r)
    for r in picks:
        m = r["metadata"]
        examples.append({"sample_id": r["sample_id"], "probe": "P4", "context_length": r["context_length"],
                         "expected_answer": r["expected_answer"], "target_position": r["target_position"],
                         "kind": "unit", "unit": m["unit"], "count": m["repetition_count"], "structure": m["structure"],
                         "unit_type": m["unit_type"], "unit_token_length": m["unit_token_length"],
                         "separator_text": m["separator_text"],
                         "expected_output_tokens": m["expected_output_tokens"],
                         "expected_preview": r["expected_answer"][:180]})
    (OUT / "examples.json").write_text(json.dumps({"examples": examples}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("wrote", OUT / "summary.json")


if __name__ == "__main__":
    main()
