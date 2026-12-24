"""Generate the evaluation-only 24,000-sample v2 dataset with SHA-256 manifest."""
from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing as mp
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from llm_rtf.config import DATASET_VERSION, EVAL_PARTITION, P4_GRID_COUNTS, PROBE_COUNTS
from llm_rtf.generate import Generator, probe_dir
from llm_rtf.tokenizers import PRIMARY, SECONDARY, TokenizerSet

TOKENIZER_PATHS = {
    PRIMARY: "/home/dzy/apex4-sdc/models/qwen2.5-7b-instruct-bf16",
    SECONDARY: "/home/dzy/models/Qwen3-30B-A3B-Instruct-2507",
}

_G = None


def init_worker():
    global _G
    ts = TokenizerSet(TOKENIZER_PATHS)
    _G = Generator(ts)


def gen_chunk(args):
    probe, start, end = args
    out = []
    for i in range(start, end):
        out.append(_G.sample(probe, i))
    return probe, start, end, out


def chunk_plan(probe, total, chunk_size=200):
    return [(probe, s, min(total, s + chunk_size)) for s in range(0, total, chunk_size)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="/home/dzy/LLM-RTF-Benchmark/dataset_v2.0.0")
    parser.add_argument("--workers", type=int, default=24)
    parser.add_argument("--limit", type=int, default=0, help="Pilot only: cap samples per probe")
    parser.add_argument("--probe", default="")
    args = parser.parse_args()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = TokenizerSet(TOKENIZER_PATHS)
    ts.write_metadata(out_dir / "tokenizer_metadata.json", stats={
        "dataset_version": DATASET_VERSION,
        "measurement": "token counts use add_special_tokens=False on the rendered chat prompt",
        "note": "Qwen2.5-7B-Instruct is the primary length controller; Qwen3-30B-A3B-Instruct-2507 is the secondary audit tokenizer.",
    })
    probes = [args.probe] if args.probe else ["P1", "P2", "P3", "P4"]
    t0 = time.time()
    all_rows: dict[str, list[dict]] = {}
    for probe in probes:
        total = min(PROBE_COUNTS[probe], args.limit) if args.limit else PROBE_COUNTS[probe]
        plan = chunk_plan(probe, total)
        tasks = []
        with mp.Pool(args.workers, initializer=init_worker) as pool:
            rows = []
            for n, (pr, s, e, chunk) in enumerate(pool.imap_unordered(gen_chunk, plan)):
                rows.extend(chunk)
                if n % 5 == 0:
                    print(f"{probe}: {n+1}/{len(plan)} chunks, {len(rows)} rows, {time.time()-t0:.1f}s", flush=True)
        rows.sort(key=lambda r: r["sample_id"])
        all_rows[probe] = rows
        pdir = out_dir / probe_dir(probe)
        pdir.mkdir(parents=True, exist_ok=True)
        path = pdir / "eval.jsonl"
        with path.open("w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        print(f" wrote {path} ({len(rows)} rows)", flush=True)
        counts = Counter(r["context_length"] for r in rows)
        print(f" {probe} context lengths:", dict(sorted(counts.items())), flush=True)
        if probe == "P4":
            grid = Counter((r["metadata"]["repetition_count"], r["metadata"]["unit_token_length"]) for r in rows)
            print(f" P4 grid cells={len(grid)} min={min(grid.values())} max={max(grid.values())}", flush=True)
    # manifest + metadata (all probes only)
    if not args.probe and not args.limit:
        rows = [r for p in probes for r in all_rows[p]]
        files = {}
        for rel in sorted(str(p.relative_to(out_dir)).replace("\\", "/") for p in out_dir.rglob("*.jsonl")):
            h = hashlib.sha256((out_dir / rel).read_bytes()).hexdigest()
            files[rel] = {"sha256": h, "bytes": (out_dir / rel).stat().st_size}
        manifest = {
            "dataset_version": DATASET_VERSION,
            "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "total_samples": len(rows),
            "probe_counts": dict(Counter(r["probe_type"] for r in rows)),
            "partitions": [EVAL_PARTITION],
            "partition_counts": {EVAL_PARTITION: len(rows)},
            "files": files,
        }
        (out_dir / "dataset_manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        p4_tokens = [r["metadata"]["expected_output_tokens"] for r in all_rows["P4"]]
        (out_dir / "dataset_metadata.json").write_text(json.dumps({
            "dataset_version": DATASET_VERSION,
            "name": "LLM-RTF Benchmark",
            "description": "Evaluation-only prompt-probe benchmark for inference-system behaviour research.",
            "master_seed": 20261222,
            "partitions": [EVAL_PARTITION],
            "evaluation_only": True,
            "context_length_definition": "Token count of the fully rendered Qwen2.5 chat prompt (system + user + assistant header), add_special_tokens=False.",
            "context_length_schedules": {
                "P1": {"16384": 3000, "32768": 3000},
                "P2": {"8192": 2000, "16384": 2000, "32768": 2000},
                "P3": {"8192": 2000, "16384": 2000, "32768": 2000},
            },
            "p4_design": {
                "repetition_counts": [50, 100, 200, 400, 600, 800, 1000],
                "unit_token_lengths": list(range(10, 101, 10)),
                "grid_counts": {f"{c}x{l}": n for (c, l), n in P4_GRID_COUNTS.items()},
                "expected_output_tokens": {
                    "total": sum(p4_tokens),
                    "mean": round(sum(p4_tokens) / len(p4_tokens), 2),
                    "min": min(p4_tokens),
                    "max": max(p4_tokens),
                },
                "note": "Deliberately non-uniform: most items are in the cheapest cells so the full range is feasible to evaluate. Every count has 200 items, every unit length has 100, every cell has at least 2.",
            },
            "scorers": {"P1": "p1_exact", "P2": "p2_yes_no", "P3": "p3_retrieval", "P4": "p4_repetition"},
            "probe_counts": dict(Counter(r["probe_type"] for r in rows)),
            "partition_counts": {EVAL_PARTITION: len(rows)},
        }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(" TOTAL", len(rows), "in", round(time.time()-t0, 1), "s", flush=True)


if __name__ == "__main__":
    main()
