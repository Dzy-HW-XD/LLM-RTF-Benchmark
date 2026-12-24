"""Legacy v1.0.0 builder (kept for the historical train/validation/test layout).

v2.0.0 uses ``build_public_site_data.py``; this script is not part of the v2
pipeline and will not run against a v2 dataset (there are no split counts).
"""
from __future__ import annotations
import argparse, json, hashlib, sys, time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from llm_rtf.config import PROBE_NAMES, PROBE_COUNTS, P1_LENGTHS, P2_LENGTHS, P3_LENGTHS, P1_TOKEN_LENGTHS, P4_COUNTS


def pct(x):
    return round(100.0 * x, 2) if x is not None else None


def summarize_run(path: Path) -> dict:
    rows = [json.loads(l) for l in path.open(encoding="utf-8")]
    rows = [r for r in rows if not r.get("error")]
    by = defaultdict(list)
    for r in rows:
        by[r["probe_type"]].append(r)
    out = {"n": len(rows), "probes": {}, "model": rows[0]["model"] if rows else path.stem}
    for probe, rs in by.items():
        n = len(rs)
        def mean(key):
            vals = [r["scores"].get(key) for r in rs if r["scores"].get(key) is not None]
            return sum(vals) / len(vals) if vals else None
        p = {"n": n, "context_lengths": sorted(set(r["context_length"] for r in rs))}
        if probe == "P1":
            p["exact_match"] = pct(mean("exact_match"))
            p["cer"] = round(mean("cer") or 0, 4)
            p["valid_output_rate"] = pct(mean("valid_output"))
        elif probe == "P2":
            p["exact_match"] = pct(mean("exact_match"))
            p["valid_answer_rate"] = pct(mean("valid_answer"))
            p["invalid_output_rate"] = pct(mean("invalid_output"))
            by_len = defaultdict(list)
            for r in rs:
                by_len[r["context_length"]].append(r)
            p["by_length"] = [{"length": L, "n": len(v), "exact_match": pct(mean("exact_match")), "valid_answer_rate": pct(mean("valid_answer"))} for L, v in sorted(by_len.items())]
        elif probe == "P3":
            p["exact_match"] = pct(mean("exact_match"))
            p["retrieval_accuracy"] = pct(mean("retrieval_accuracy"))
            p["multi_target_accuracy"] = pct(mean("multi_target_accuracy"))
            p["cer"] = round(mean("cer") or 0, 4)
        elif probe == "P4":
            p["exact_sequence_match"] = pct(mean("exact_sequence_match"))
            p["repetition_count_accuracy"] = pct(mean("repetition_count_accuracy"))
            p["completion_rate"] = pct(mean("completion"))
            p["format_validity"] = pct(mean("format_validity"))
        out["probes"][probe] = p
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dataset", default="/home/dzy/LLM-RTF-Benchmark/dataset_v1.0.0")
    p.add_argument("--runs", default="/home/dzy/LLM-RTF-Benchmark/runs")
    p.add_argument("--out", default="/home/dzy/LLM-RTF-Benchmark/site_data.json")
    args = p.parse_args()
    dataset = Path(args.dataset)
    runs = Path(args.runs)
    validation = json.loads((dataset / "validation_report.json").read_text(encoding="utf-8"))
    manifest = json.loads((dataset / "dataset_manifest.json").read_text(encoding="utf-8"))
    tokenizer_meta = json.loads((dataset / "tokenizer_metadata.json").read_text(encoding="utf-8"))
    payload = {
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "dataset_version": manifest["dataset_version"],
        "total_samples": manifest["total_samples"],
        "probe_counts": manifest["probe_counts"],
        "split_counts": manifest["split_counts"],
        "validation": validation["checks"],
        "context_length_distribution": validation["context_length_distribution"],
        "p2_answer_counts_by_split": validation["p2_answer_counts_by_split"],
        "p2_length_answer_counts": validation["p2_length_answer_counts"],
        "p1_char_type_counts": validation["p1_char_type_counts"],
        "tokenizer": {
            name: {k: v for k, v in meta.items() if k in ("model_name", "tokenizer_name", "tokenizer_revision", "vocab_size", "role", "tokenizer_json_sha256")}
            for name, meta in tokenizer_meta["tokenizers"].items()
        },
        "runs": {},
        "run_meta": {},
    }
    # Collect all result files, including multiple probes per run id
    grouped = defaultdict(list)
    for f in sorted(runs.glob("*.results.jsonl")):
        rid = f.name.replace(".results.jsonl", "")
        grouped[rid].append(f)
    for rid, files in grouped.items():
        rows = []
        for f in files:
            rows += [json.loads(l) for l in f.open(encoding="utf-8")]
        rows = [r for r in rows if not r.get("error")]
        if not rows:
            continue
        payload["runs"][rid] = {
            "n": len(rows),
            "model": rows[0]["model"],
            "probe_types": sorted(set(r["probe_type"] for r in rows)),
            "files": [f.name for f in files],
        }
    # aggregated metrics per run id
    for rid, files in grouped.items():
        rows = []
        for f in files:
            rows += [json.loads(l) for l in f.open(encoding="utf-8")]
        rows = [r for r in rows if not r.get("error")]
        if not rows:
            continue
        metrics = {}
        for probe in ("P1", "P2", "P3", "P4"):
            rs = [r for r in rows if r["probe_type"] == probe]
            if not rs:
                continue
            def mean(key):
                vals = [r["scores"].get(key) for r in rs if r["scores"].get(key) is not None]
                return sum(vals) / len(vals) if vals else None
            m = {"n": len(rs), "context_lengths": sorted(set(r["context_length"] for r in rs))}
            if probe == "P1":
                m.update(exact_match=pct(mean("exact_match")), cer=round(mean("cer") or 0, 4), valid_output_rate=pct(mean("valid_output")))
            elif probe == "P2":
                m.update(exact_match=pct(mean("exact_match")), valid_answer_rate=pct(mean("valid_answer")), invalid_output_rate=pct(mean("invalid_output")))
                by_len = defaultdict(list)
                for r in rs: by_len[r["context_length"]].append(r)
                m["by_length"] = [{"length": L, "n": len(v), "exact_match": pct(mean("exact_match")), "valid_answer_rate": pct(mean("valid_answer"))} for L, v in sorted(by_len.items())]
            elif probe == "P3":
                m.update(exact_match=pct(mean("exact_match")), retrieval_accuracy=pct(mean("retrieval_accuracy")), multi_target_accuracy=pct(mean("multi_target_accuracy")), cer=round(mean("cer") or 0, 4))
            elif probe == "P4":
                m.update(exact_sequence_match=pct(mean("exact_sequence_match")), repetition_count_accuracy=pct(mean("repetition_count_accuracy")), completion_rate=pct(mean("completion")), format_validity=pct(mean("format_validity")))
            metrics[probe] = m
        payload["runs"][rid]["metrics"] = metrics
    Path(args.out).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("wrote", args.out, "runs:", list(payload["runs"]))


if __name__ == "__main__":
    main()
