#!/usr/bin/env python3
"""Run Qwen models through an OpenAI-compatible vLLM endpoint and score real outputs.

v2.0.0 evaluates the single ``eval`` partition.  Output budget is chosen per
request: P1/P2/P3 use small fixed budgets, while P4 gets enough room for the full
expected repetition (plus a small margin) so that high repetition counts are not
artificially truncated.
"""
from __future__ import annotations
import argparse, concurrent.futures, json, sys, time
from pathlib import Path
from typing import Any
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from llm_rtf.scoring import score_sample
from llm_rtf.config import EVAL_PARTITION, PROBE_COUNTS
from llm_rtf.generate import probe_dir

PROBE_MAX_TOKENS = {"P1": 128, "P2": 64, "P3": 128}


def post_json(url: str, payload: dict, timeout: int = 600) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def load_rows(dataset: Path, probe: str, split: str = EVAL_PARTITION) -> list[dict]:
    if split != EVAL_PARTITION:
        raise SystemExit(f"v2.0.0 only contains the {EVAL_PARTITION!r} partition")
    path = dataset / probe_dir(probe) / f"{split}.jsonl"
    return [json.loads(line) for line in path.open(encoding="utf-8")]


def select_rows(rows: list[dict], *, max_context: int, sample_n: int | None, stratify: bool) -> list[dict]:
    rows = [r for r in rows if r["context_length"] <= max_context]
    if not sample_n or sample_n >= len(rows):
        return rows
    # Deterministic stratified sample by (context_length, answer) when possible.
    if stratify:
        groups: dict[Any, list[dict]] = {}
        for r in rows:
            key = (r["context_length"], r["expected_answer"] if r["probe_type"] == "P2" else None)
            groups.setdefault(key, []).append(r)
        out = []
        for key in sorted(groups, key=str):
            g = groups[key]
            take = max(1, round(sample_n * len(g) / len(rows)))
            out.extend(g[:take])
        return out[:sample_n]
    return rows[:sample_n]


def budget_for(row: dict, args: argparse.Namespace) -> int:
    """Completion budget for one request (never exceeds the served context)."""
    if args.max_tokens > 0:
        return args.max_tokens
    if row["probe_type"] == "P4":
        # Expected repetition plus a small margin.  The expected output token count
        # is exact (measured by the primary tokenizer); 256 extra tokens leave
        # room for harmless outer whitespace.
        want = max(512, int(row["metadata"].get("expected_output_tokens", 0)) + 256)
        return min(want, args.max_context - row["context_length"])
    return PROBE_MAX_TOKENS[row["probe_type"]]


def evaluate(rows: list[dict], args: argparse.Namespace, endpoint: str, model: str, out_dir: Path, run_id: str) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    results_path = out_dir / f"{run_id}.results.jsonl"
    done: dict[str, dict] = {}
    if results_path.exists() and args.resume:
        for line in results_path.open(encoding="utf-8"):
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not r.get("error"):
                done[r["sample_id"]] = r
    pending = [r for r in rows if r["sample_id"] not in done]

    def run_one(row: dict) -> dict:
        max_tokens = budget_for(row, args)
        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": row["system_prompt"]},
                {"role": "user", "content": row["user_prompt"]},
            ],
            "temperature": args.temperature,
            "top_p": args.top_p,
            "max_tokens": max_tokens,
            "seed": args.seed,
            "stream": False,
        }
        t0 = time.time()
        try:
            resp = post_json(endpoint + "/chat/completions", payload, timeout=args.timeout)
            choice = resp["choices"][0]
            output = choice["message"].get("content") or ""
            finish = choice.get("finish_reason")
            usage = resp.get("usage", {})
            err = None
        except Exception as e:  # keep a row with error for audit
            output = ""
            finish = None
            usage = {}
            err = f"{type(e).__name__}: {e}"
        scores = score_sample(row, output, finish) if err is None else {}
        return {
            "sample_id": row["sample_id"],
            "probe_type": row["probe_type"],
            "split": row["split"],
            "context_length": row["context_length"],
            "expected_answer": row["expected_answer"],
            "output": output,
            "finish_reason": finish,
            "usage": usage,
            "latency_seconds": round(time.time() - t0, 3),
            "error": err,
            "scores": scores,
            "model": model,
            "run_id": run_id,
            "max_tokens": max_tokens,
            "metadata": row.get("metadata", {}),
        }

    with results_path.open("a", encoding="utf-8") as f:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.concurrency) as ex:
            futures = {ex.submit(run_one, r): r for r in pending}
            for n, fut in enumerate(concurrent.futures.as_completed(futures), 1):
                res = fut.result()
                f.write(json.dumps(res, ensure_ascii=False) + "\n")
                f.flush()
                done[res["sample_id"]] = res
                if n % 10 == 0 or n == len(pending):
                    print(f"[{model}] {n}/{len(pending)}", flush=True)
    print(f"completed {len(done)} rows -> {results_path}", flush=True)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--dataset", default="/home/dzy/LLM-RTF-Benchmark/dataset_v2.0.0")
    p.add_argument("--probe", required=True, choices=["P1", "P2", "P3", "P4"])
    p.add_argument("--split", default=EVAL_PARTITION, choices=[EVAL_PARTITION])
    p.add_argument("--model", required=True)
    p.add_argument("--endpoint", required=True)
    p.add_argument("--out", default="/home/dzy/LLM-RTF-Benchmark/runs")
    p.add_argument("--run-id", required=True)
    p.add_argument("--max-context", type=int, default=131072)
    p.add_argument("--sample-n", type=int, default=0)
    p.add_argument("--stratify", action="store_true")
    p.add_argument("--temperature", type=float, default=0.0)
    p.add_argument("--top-p", type=float, default=1.0)
    p.add_argument("--max-tokens", type=int, default=0, help="0 = automatic per probe (P4 uses expected output + 256)")
    p.add_argument("--seed", type=int, default=20261222)
    p.add_argument("--concurrency", type=int, default=2)
    p.add_argument("--timeout", type=int, default=3600)
    p.add_argument("--no-resume", dest="resume", action="store_false")
    args = p.parse_args()
    rows = load_rows(Path(args.dataset), args.probe, args.split)
    # Require prompt + completion budget to fit inside the served context.
    eligible = [r for r in rows if r["context_length"] + budget_for(r, args) <= args.max_context]
    skipped = len(rows) - len(eligible)
    print(f"{args.probe}/{args.split}: {len(eligible)} eligible, {skipped} skipped by context+budget rule", flush=True)
    selected = select_rows(eligible, max_context=args.max_context, sample_n=args.sample_n or None, stratify=args.stratify)
    out_dir = Path(args.out)
    evaluate(selected, args, args.endpoint.rstrip("/") + "/v1", args.model, out_dir, args.run_id)


if __name__ == "__main__":
    main()
