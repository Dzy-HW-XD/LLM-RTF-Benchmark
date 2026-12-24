#!/usr/bin/env python3
"""OpenAI-compatible evaluation client for the evaluation-only LLM-RTF v2.

Sends the system + user messages of each selected sample to a chat completions
endpoint (vLLM, OpenAI, etc.), records raw outputs, finish reasons, usage and
latency, and applies the deterministic scorers in ``llm_rtf.scoring``.

Only the single ``eval`` partition exists.  The script never truncates a prompt;
samples whose rendered length plus completion budget exceeds ``--max-context`` are
skipped explicitly and counted in the run summary.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import time
import urllib.request
from pathlib import Path
from typing import Any

from .config import EVAL_PARTITION
from .generate import probe_dir
from .scoring import score_sample

PROBE_MAX_TOKENS = {"P1": 128, "P2": 64, "P3": 128}


def _post(url: str, payload: dict, timeout: int) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def load_rows(dataset: Path, probe: str, split: str = EVAL_PARTITION) -> list[dict]:
    if split != EVAL_PARTITION:
        raise SystemExit(f"v2.0.0 only contains the {EVAL_PARTITION!r} partition")
    path = dataset / probe_dir(probe) / f"{split}.jsonl"
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def budget_for(row: dict, args: argparse.Namespace) -> int:
    if args.max_tokens:
        return args.max_tokens
    if row["probe_type"] == "P4":
        want = max(512, int(row["metadata"].get("expected_output_tokens", 0)) + 256)
        return min(want, args.max_context - row["context_length"])
    return PROBE_MAX_TOKENS[row["probe_type"]]


def run_one(row: dict, endpoint: str, model: str, args: argparse.Namespace) -> dict:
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
    error = None
    try:
        resp = _post(endpoint.rstrip("/") + "/v1/chat/completions", payload, args.timeout)
        choice = resp["choices"][0]
        output = choice["message"].get("content") or ""
        finish = choice.get("finish_reason")
        usage = resp.get("usage", {})
    except Exception as e:  # preserve audit trail instead of crashing the batch
        output, finish, usage, error = "", None, {}, f"{type(e).__name__}: {e}"
    scores = score_sample(row, output, finish) if error is None else {}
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
        "error": error,
        "scores": scores,
        "model": model,
        "max_tokens": max_tokens,
        "metadata": row.get("metadata", {}),
    }


def evaluate_rows(rows: list[dict], args: argparse.Namespace) -> list[dict]:
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    results_path = out_dir / f"{args.run_id}.results.jsonl"
    done: dict[str, dict] = {}
    if results_path.exists() and args.resume:
        with results_path.open(encoding="utf-8") as f:
            for line in f:
                try:
                    r = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not r.get("error"):
                    done[r["sample_id"]] = r
    pending = [r for r in rows if r["sample_id"] not in done]
    with results_path.open("a", encoding="utf-8") as f:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.concurrency) as ex:
            futures = [ex.submit(run_one, r, args.endpoint, args.model, args) for r in pending]
            for n, fut in enumerate(concurrent.futures.as_completed(futures), 1):
                res = fut.result()
                f.write(json.dumps(res, ensure_ascii=False) + "\n")
                f.flush()
                done[res["sample_id"]] = res
                if n % 10 == 0 or n == len(pending):
                    print(f"[{args.model}] {n}/{len(pending)}", flush=True)
    return [done[r["sample_id"]] for r in rows if r["sample_id"] in done]


def summarize(rows: list[dict]) -> dict[str, Any]:
    out: dict[str, Any] = {"n": len(rows), "errors": sum(1 for r in rows if r.get("error"))}
    for probe in ("P1", "P2", "P3", "P4"):
        rs = [r for r in rows if r["probe_type"] == probe and not r.get("error")]
        if not rs:
            continue
        metrics: dict[str, Any] = {"n": len(rs)}
        keys = {
            "P1": ("exact_match", "cer", "valid_output"),
            "P2": ("exact_match", "valid_answer", "invalid_output"),
            "P3": ("exact_match", "retrieval_accuracy", "multi_target_accuracy", "cer"),
            "P4": ("exact_sequence_match", "repetition_count_accuracy", "format_validity", "completion"),
        }[probe]
        for k in keys:
            vals = [r["scores"].get(k) for r in rs if r["scores"].get(k) is not None]
            if vals:
                metrics[k] = round(sum(vals) / len(vals), 4)
        out[probe] = metrics
    return out


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dataset", required=True)
    p.add_argument("--probe", choices=["P1", "P2", "P3", "P4"], required=True)
    p.add_argument("--split", default=EVAL_PARTITION, choices=[EVAL_PARTITION])
    p.add_argument("--model", required=True, help="Served model name")
    p.add_argument("--endpoint", required=True, help="Base URL, e.g. http://127.0.0.1:8000")
    p.add_argument("--run-id", required=True)
    p.add_argument("--out", default="runs")
    p.add_argument("--max-context", type=int, default=131072)
    p.add_argument("--sample-n", type=int, default=0)
    p.add_argument("--max-tokens", type=int, default=0, help="0 = automatic per probe (P4 expected output + 256)")
    p.add_argument("--temperature", type=float, default=0.0)
    p.add_argument("--top-p", type=float, default=1.0)
    p.add_argument("--seed", type=int, default=20261222)
    p.add_argument("--concurrency", type=int, default=2)
    p.add_argument("--timeout", type=int, default=3600)
    p.add_argument("--no-resume", dest="resume", action="store_false")
    args = p.parse_args(argv)
    rows = load_rows(Path(args.dataset), args.probe, args.split)
    eligible = [r for r in rows if r["context_length"] + budget_for(r, args) <= args.max_context]
    skipped = len(rows) - len(eligible)
    if args.sample_n:
        eligible = eligible[: args.sample_n]
    print(f"{args.probe}/{args.split}: {len(eligible)} selected, {skipped} skipped by context+budget rule", flush=True)
    results = evaluate_rows(eligible, args)
    summary = summarize(results)
    summary.update({
        "skipped_by_max_context": skipped,
        "max_context": args.max_context,
        "max_tokens": args.max_tokens or "automatic (P1 128, P2 64, P3 128, P4 expected_output_tokens + 256)",
        "eligibility_rule": "context_length + completion budget <= max_context",
    })
    Path(args.out).mkdir(parents=True, exist_ok=True)
    (Path(args.out) / f"{args.run_id}.summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
