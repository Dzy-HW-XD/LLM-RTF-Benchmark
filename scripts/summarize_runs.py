"""Build compact public summary from completed raw evaluation outputs.

Raw outputs stay on the server. This script excludes HTTP-error rows (archived
separately), validates that all expected test items are present for each
eligible model/probe, and records coverage and skips explicitly.
"""
from __future__ import annotations

import hashlib
import json
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path("/home/dzy/LLM-RTF-Benchmark")
RUNS = ROOT / "runs"
OUT = ROOT / "summary"
OUT.mkdir(exist_ok=True)
DS = ROOT / "dataset_v1.0.0"
DIRS = {"P1": "P1_Rare_Token", "P2": "P2_Binary_Decision", "P3": "P3_Long_Context_Retrieval", "P4": "P4_Repetition"}
MAX_TOKENS = {"P1": 128, "P2": 64, "P3": 128, "P4": 6144}


def mean(vals):
    vals = [v for v in vals if v is not None]
    return sum(vals) / len(vals) if vals else None


def pct(x):
    return round(100.0 * x, 2) if x is not None else None


def dataset_rows(probe):
    rows = []
    for line in (DS / DIRS[probe] / "test.jsonl").open(encoding="utf-8"):
        rows.append(json.loads(line))
    return rows


def agg_probe(rows, probe):
    rs = [r for r in rows if not r.get("error")]
    def m(key):
        return mean(r["scores"].get(key) for r in rs if r.get("scores"))
    out = {
        "n": len(rs),
        "context_lengths": sorted(set(r["context_length"] for r in rs)),
        "mean_output_tokens": round(mean((r.get("usage") or {}).get("completion_tokens") for r in rs) or 0, 1),
        "mean_latency_seconds": round(mean(r["latency_seconds"] for r in rs) or 0, 2),
        "finish_reasons": dict(sorted(Counter(str(r.get("finish_reason")) for r in rs).items())),
        "n_by_context_length": dict(sorted(Counter(r["context_length"] for r in rs).items())),
    }
    if probe == "P1":
        out.update(exact_match=pct(m("exact_match")), cer=round(m("cer") or 0, 4), valid_output_rate=pct(m("valid_output")), completion_rate=pct(m("completion")))
    elif probe == "P2":
        out.update(exact_match=pct(m("exact_match")), valid_answer_rate=pct(m("valid_answer")), invalid_output_rate=pct(m("invalid_output")), completion_rate=pct(m("completion")))
        by = defaultdict(list)
        for r in rs: by[r["context_length"]].append(r)
        out["by_length"] = [{"length": L, "n": len(v),
                             "exact_match": pct(mean(x["scores"].get("exact_match") for x in v)),
                             "valid_answer_rate": pct(mean(x["scores"].get("valid_answer") for x in v))} for L, v in sorted(by.items())]
        by_ans = defaultdict(list)
        for r in rs: by_ans[r["expected_answer"]].append(r)
        out["by_answer"] = {k: {"n": len(v), "exact_match": pct(mean(x["scores"].get("exact_match") for x in v))} for k, v in by_ans.items()}
    elif probe == "P3":
        out.update(exact_match=pct(m("exact_match")), retrieval_accuracy=pct(m("retrieval_accuracy")), multi_target_accuracy=pct(m("multi_target_accuracy")), cer=round(m("cer") or 0, 4), completion_rate=pct(m("completion")))
        by = defaultdict(list)
        for r in rs: by[r["context_length"]].append(r)
        out["by_length"] = [{"length": L, "n": len(v), "exact_match": pct(mean(x["scores"].get("exact_match") for x in v))} for L, v in sorted(by.items())]
        # per retrieval form / target type via metadata join
        md = {r["sample_id"]: r["metadata"] for r in dataset_rows("P3")}
        for field in ("retrieval_form", "target_type"):
            groups = defaultdict(list)
            for r in rs: groups[md[r["sample_id"]][field]].append(r)
            out["by_" + field] = {k: {"n": len(v), "exact_match": pct(mean(x["scores"].get("exact_match") for x in v))} for k, v in groups.items()}
    elif probe == "P4":
        out.update(exact_sequence_match=pct(m("exact_sequence_match")), repetition_count_accuracy=pct(m("repetition_count_accuracy")), format_validity=pct(m("format_validity")), completion_rate=pct(m("completion")))
        md = {r["sample_id"]: r["metadata"] for r in dataset_rows("P4")}
        for field in ("structure", "unit_type", "repetition_count"):
            groups = defaultdict(list)
            for r in rs: groups[str(md[r["sample_id"]][field])].append(r)
            out["by_" + field] = {k: {"n": len(v), "exact_sequence_match": pct(mean(x["scores"].get("exact_sequence_match") for x in v))} for k, v in groups.items()}
    return out


def main():
    models = {
        "Qwen2.5-7B-Instruct": {"P1": "qwen25_p1_test", "P2": "qwen25_p2_test", "P3": "qwen25_p3_test", "P4": "qwen25_p4_test"},
        "Qwen3-30B-A3B-Instruct-2507": {"P1": "qwen3_p1_test", "P2": "qwen3_p2_test", "P3": "qwen3_p3_test", "P4": "qwen3_p4_test"},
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
            expected_n = sum(1 for r in allrows if r["context_length"] + MAX_TOKENS[probe] <= (32768 if model.startswith("Qwen2.5") else 81920))
            got_ids = {r["sample_id"] for r in rows}
            expected_ids = {r["sample_id"] for r in allrows if r["context_length"] + MAX_TOKENS[probe] <= (32768 if model.startswith("Qwen2.5") else 81920)}
            entry["probes"][probe] = agg_probe(rows, probe)
            entry["probes"][probe].update({
                "expected_n": expected_n,
                "missing_n": len(expected_ids - got_ids),
                "skipped_by_window": len(allrows) - expected_n,
                "eligible_rule": f"context_length + {MAX_TOKENS[probe]} <= {'32768' if model.startswith('Qwen2.5') else '81920'}",
            })
            checks[rid] = {"rows": len(rows), "errors_archived": len(errs), "unique": len(got_ids), "missing": len(expected_ids - got_ids),
                           "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
            print(rid, "rows", len(rows), "expected", expected_n, "errors", len(errs), "missing", len(expected_ids - got_ids))
        runs[model] = entry
    summary = {
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "dataset_version": "1.0.0",
        "evaluation": {
            "splits": "test",
            "decoding": {"temperature": 0.0, "top_p": 1.0, "seed": 20261222, "max_tokens": MAX_TOKENS},
            "serving": {"engine": "vLLM 0.29.0", "api": "OpenAI-compatible /v1/chat/completions", "dtype": "bfloat16",
                        "Qwen2.5-7B-Instruct": {"max_model_len": 32768, "tensor_parallel_size": 1},
                        "Qwen3-30B-A3B-Instruct-2507": {"max_model_len": 81920, "tensor_parallel_size": 2}},
            "models": runs,
            "all_results_present": all(c["missing"] == 0 for c in checks.values()),
        },
        "run_checks": checks,
    }
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # public examples: a few per probe from the test split
    examples = []
    want = {"P1": [0, 24, 300], "P2": [0, 5, 20], "P3": [0, 13, 20], "P4": [0, 20, 40]}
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
            else:
                ex.update(kind="unit", unit=m["unit"], count=m["repetition_count"], structure=m["structure"],
                          unit_type=m["unit_type"], unit_token_length=m["unit_token_length"],
                          separator_text=m["separator_text"],
                          expected_preview=r["expected_answer"][:180])
            examples.append(ex)
    (OUT / "examples.json").write_text(json.dumps({"examples": examples}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("wrote", OUT / "summary.json")


if __name__ == "__main__":
    main()
