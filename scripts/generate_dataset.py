"""Generate the 20,000-sample dataset on the server machine with SHA-256 manifest."""
from __future__ import annotations

import argparse
import hashlib
import json
import multiprocessing as mp
import os
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from llm_rtf.config import DATASET_VERSION, P1_LENGTHS, P2_LENGTHS, P3_LENGTHS, PROBE_COUNTS, PROBE_SPLIT_COUNTS
from llm_rtf.generate import Generator, probe_dir, sample_id, split_for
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
    parser.add_argument("--out", default="/home/dzy/LLM-RTF-Benchmark/dataset_v1.0.0")
    parser.add_argument("--workers", type=int, default=24)
    parser.add_argument("--limit", type=int, default=0, help="Pilot only: cap samples per probe")
    parser.add_argument("--probe", default="")
    args = parser.parse_args()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = TokenizerSet(TOKENIZER_PATHS)
    ts.write_metadata(out_dir / "tokenizer_metadata.json", stats={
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
        # generate per probe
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
        # split into train/validation/test JSONL
        by_split = defaultdict(list)
        for r in rows:
            by_split[r["split"]].append(r)
        for split in ("train", "validation", "test"):
            path = pdir / f"{split}.jsonl"
            with path.open("w", encoding="utf-8") as f:
                for row in by_split[split]:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(f" wrote {path} ({len(by_split[split])} rows)", flush=True)
        counts = Counter((r["split"], r["context_length"]) for r in rows)
        print(f" {probe} length x split:", dict(sorted(counts.items())), flush=True)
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
            "split_counts": dict(Counter(r["split"] for r in rows)),
            "files": files,
        }
        (out_dir / "dataset_manifest.json").write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        (out_dir / "dataset_metadata.json").write_text(json.dumps({
            "dataset_version": DATASET_VERSION,
            "name": "LLM-RTF Benchmark",
            "description": "Prompt probes for inference-system numerical behaviour research.",
            "master_seed": 20261222,
            "template_family_isolation": "Split-specific template phrases, semantic lexicons and template_family IDs.",
            "context_length_definition": "Token count of the fully rendered Qwen2.5 chat prompt (system + user + assistant header), add_special_tokens=False.",
            "scorers": {"P1": "p1_exact", "P2": "p2_yes_no", "P3": "p3_retrieval", "P4": "p4_repetition"},
            "probe_counts": dict(Counter(r["probe_type"] for r in rows)),
            "split_counts": dict(Counter(r["split"] for r in rows)),
        }, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(" TOTAL", len(rows), "in", round(time.time()-t0, 1), "s", flush=True)


if __name__ == "__main__":
    main()
