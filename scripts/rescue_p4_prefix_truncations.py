#!/usr/bin/env python3
"""Rescue P4 samples that were cut at finish_reason=length as an exact golden prefix.

These are responses where the model output is still a character-exact prefix of
the golden answer — usually because the expected token count came from a
different tokenizer than the served model.  The normal ranking/scoring should
not call these "model failed to copy"; this pass re-requests only those samples
with an escalated budget (prefix-aware budget escalation) and appends the
rescued rows to the run's results JSONL.  Summary/build scripts use the latest
row per sample_id, so the rescued result replaces the truncated attempt while
the original row remains in the results file (and candidate rows are backed up).

Example::

    python scripts/rescue_p4_prefix_truncations.py \
      --runs-dir /home/dzy/rtf_quickcheck/full_qwen_api \
      --run-id qwen38_full_p4 --model qwen3.8-27b \
      --endpoint http://10.130.15.29:9862/v1 --reasoning-effort none
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from llm_rtf import evaluate as ev  # noqa: E402


def latest_rows(path: Path) -> dict[str, dict]:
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


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dataset", default="/home/dzy/LLM-RTF-Benchmark/dataset_v2.0.0")
    ap.add_argument("--runs-dir", default="/home/dzy/rtf_quickcheck/full_qwen_api")
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--endpoint", required=True)
    ap.add_argument("--api-key", default=None)
    ap.add_argument("--run-label", default=None)
    ap.add_argument("--expected-tokens-file", default=None)
    ap.add_argument("--reasoning-effort", default=None)
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--timeout", type=int, default=14400)
    ap.add_argument("--max-retries", type=int, default=2)
    ap.add_argument("--retry-backoff", type=float, default=2.0)
    ap.add_argument("--rescue-max-retries", type=int, default=2)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    runs_dir = Path(args.runs_dir)
    manifest_path = runs_dir / f"{args.run_id}.manifest.json"
    results_path = runs_dir / f"{args.run_id}.results.jsonl"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    latest = latest_rows(results_path)

    # Load dataset P4 rows in the same order as P1..P4 dataset file.
    rows_by_id: dict[str, dict] = {}
    with (Path(args.dataset) / "P4_Repetition" / "eval.jsonl").open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            rows_by_id[r["sample_id"]] = r

    candidates: list[str] = []
    for sid, r in latest.items():
        if r.get("finish_reason") != "length" or r.get("error"):
            continue
        if r.get("probe_type") != "P4" or sid not in rows_by_id:
            continue
        expected = rows_by_id[sid].get("expected_answer") or ""
        if ev._is_exact_golden_prefix(r.get("output") or "", expected):
            candidates.append(sid)
    candidates.sort()
    print(f"latest rows {len(latest)}, prefix-truncation candidates {len(candidates)}: {candidates}", flush=True)
    if args.dry_run or not candidates:
        return

    backup_path = runs_dir / f"{args.run_id}.prefix_trunc_originals.jsonl"
    with backup_path.open("w", encoding="utf-8") as f:
        for sid in candidates:
            f.write(json.dumps(latest[sid], ensure_ascii=False) + "\n")

    expected_file = args.expected_tokens_file
    if not expected_file:
        expected_file = (manifest.get("p4_expected_tokens_source") or {}).get("path")
    if expected_file and not Path(expected_file).exists():
        print(f"warning: expected-tokens file not found: {expected_file}", flush=True)
        expected_file = None

    decoding = manifest.get("decoding") or {}
    run_args = argparse.Namespace(
        temperature=float(decoding.get("temperature", 0.0)),
        top_p=float(decoding.get("top_p", 1.0)),
        seed=int(decoding.get("seed", 20261222)),
        max_tokens=0,
        max_context=int(manifest.get("max_context") or 131072),
        max_output_tokens=int(manifest.get("max_output_tokens") or 0),
        p4_budget_policy=manifest.get("p4_budget_policy") or "expected_plus_margin",
        p4_margin_tokens=int(manifest.get("p4_margin_tokens") or 1024),
        p4_prompt_reserve_tokens=int(manifest.get("p4_prompt_reserve_tokens") or 512),
        p4_expected_token_scale=float(manifest.get("p4_expected_token_scale") or 1.0),
        p4_rescue_max_retries=int(args.rescue_max_retries),
        api_key=ev.resolve_api_key(args.api_key),
        reasoning_effort=args.reasoning_effort if args.reasoning_effort is not None else manifest.get("reasoning_effort"),
        extra_body_dict=manifest.get("extra_body") or {},
        timeout=args.timeout,
        max_retries=args.max_retries,
        retry_backoff=args.retry_backoff,
        run_id=args.run_id,
        run_label=args.run_label or manifest.get("run_label") or args.model,
        save_reasoning=False,
    )
    if expected_file:
        run_args._p4_expected_tokens, run_args._p4_expected_tokens_source = ev._load_p4_expected_tokens(expected_file)
    else:
        run_args._p4_expected_tokens = None
        run_args._p4_expected_tokens_source = None

    results = []
    errors = []
    def work(sid: str) -> dict:
        return ev.run_one(rows_by_id[sid], args.endpoint, args.model, run_args)

    t0 = time.time()
    with results_path.open("a", encoding="utf-8") as f:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.concurrency) as ex:
            futs = {ex.submit(work, sid): sid for sid in candidates}
            for n, fut in enumerate(concurrent.futures.as_completed(futs), 1):
                sid = futs[fut]
                try:
                    res = fut.result()
                except Exception as exc:
                    errors.append({"sample_id": sid, "error": f"{type(exc).__name__}: {exc}"})
                    continue
                res["rescue_pass"] = "prefix_truncation"
                if res.get("error"):
                    errors.append({"sample_id": sid, "error": res["error"]})
                    continue
                f.write(json.dumps(res, ensure_ascii=False) + "\n")
                f.flush()
                results.append(res)
                if n % 5 == 0 or n == len(candidates):
                    print(f"[rescue {args.run_id}] {n}/{len(candidates)}", flush=True)

    n_exact = sum(1 for r in results if (r.get("scores") or {}).get("exact_sequence_match") == 1)
    n_resolved = sum(1 for r in results if r.get("rescue") and r["rescue"].get("resolved_budget"))
    n_still_len = sum(1 for r in results if r.get("finish_reason") == "length")
    manifest.setdefault("prefix_rescue_pass", []).append({
        "completed_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "candidates": len(candidates),
        "candidate_ids": candidates,
        "appended": len(results),
        "errors": errors,
        "resolved_budget": n_resolved,
        "exact_after_rescue": n_exact,
        "still_length": n_still_len,
        "backup_of_original_rows": backup_path.name,
        "rescue_max_retries": args.rescue_max_retries,
        "elapsed_seconds": round(time.time() - t0, 1),
    })
    tmp = manifest_path.with_suffix(manifest_path.suffix + ".tmp")
    tmp.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    ev.os.replace(tmp, manifest_path)
    print(json.dumps({
        "run_id": args.run_id, "candidates": len(candidates), "appended": len(results),
        "errors": len(errors), "resolved_budget": n_resolved, "exact_after_rescue": n_exact,
        "still_length": n_still_len, "elapsed_seconds": round(time.time() - t0, 1),
    }, indent=2))


if __name__ == "__main__":
    main()
