#!/usr/bin/env python3
"""Retest P4 prefix-truncated samples multiple times with a larger budget and
select the majority behaviour.

For samples whose latest result has finish_reason=length and whose output is an
exact prefix of golden (typically a tokenizer-budget mismatch), run N fixed
fresh attempts with budget = original_max_tokens + extra_budget_tokens.  Each
attempt is classified into a behaviour bucket (exact, prefix_truncated,
overrun_truncated, length_other, refusal_or_zero, stop_other).  The most
frequent behaviour is selected (ties: highest mean count accuracy, then exact
rate, then earliest attempt), and the representative attempt is appended to the
run's results JSONL.  All attempts are saved separately for audit.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import sys
import time
from collections import Counter, defaultdict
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


def behaviour(row: dict, expected: str) -> str:
    if row.get("error"):
        return "error"
    out = row.get("output") or ""
    got = out.strip("\r\n")
    scores = row.get("scores") or {}
    exact = scores.get("exact_sequence_match") == 1
    cnt = float(scores.get("repetition_count_accuracy") or 0.0)
    fin = row.get("finish_reason")
    if exact:
        return "exact"
    if fin == "length" and ev._is_exact_golden_prefix(out, expected):
        return "prefix_truncated"
    if fin == "length":
        return "overrun_truncated" if cnt >= 0.98 else "length_other"
    if cnt == 0:
        return "refusal_or_zero"
    return "stop_other"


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
    ap.add_argument("--attempts", type=int, default=5)
    ap.add_argument("--extra-budget-tokens", type=int, default=2048)
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--timeout", type=int, default=3600)
    ap.add_argument("--max-retries", type=int, default=2)
    ap.add_argument("--retry-backoff", type=float, default=2.0)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    runs_dir = Path(args.runs_dir)
    manifest_path = runs_dir / f"{args.run_id}.manifest.json"
    results_path = runs_dir / f"{args.run_id}.results.jsonl"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    latest = latest_rows(results_path)

    rows_by_id: dict[str, dict] = {}
    with (Path(args.dataset) / "P4_Repetition" / "eval.jsonl").open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            rows_by_id[r["sample_id"]] = r

    candidates: list[str] = []
    for sid, r in sorted(latest.items()):
        if r.get("finish_reason") != "length" or r.get("error") or r.get("probe_type") != "P4":
            continue
        if sid not in rows_by_id:
            continue
        expected = rows_by_id[sid].get("expected_answer") or ""
        if ev._is_exact_golden_prefix(r.get("output") or "", expected):
            candidates.append(sid)
    print(f"latest rows {len(latest)}, prefix-truncation candidates {len(candidates)}: {candidates}", flush=True)
    if args.dry_run or not candidates:
        return

    originals = {sid: latest[sid] for sid in candidates}
    backup_path = runs_dir / f"{args.run_id}.prefix_retest_{args.attempts}x_originals.jsonl"
    with backup_path.open("w", encoding="utf-8") as f:
        for sid in candidates:
            f.write(json.dumps(originals[sid], ensure_ascii=False) + "\n")

    expected_file = args.expected_tokens_file
    if not expected_file:
        expected_file = (manifest.get("p4_expected_tokens_source") or {}).get("path")
    if expected_file and not Path(expected_file).exists():
        print(f"warning: expected-tokens file not found: {expected_file}", flush=True)
        expected_file = None
    decoding = manifest.get("decoding") or {}
    max_context = int(manifest.get("max_context") or 131072)
    max_output = int(manifest.get("max_output_tokens") or 0)
    reserve = int(manifest.get("p4_prompt_reserve_tokens") or 512)

    def make_args(budget: int) -> argparse.Namespace:
        a = argparse.Namespace(
            temperature=float(decoding.get("temperature", 0.0)),
            top_p=float(decoding.get("top_p", 1.0)),
            seed=int(decoding.get("seed", 20261222)),
            max_tokens=int(budget),
            max_context=max_context,
            max_output_tokens=max_output,
            p4_budget_policy=manifest.get("p4_budget_policy") or "expected_plus_margin",
            p4_margin_tokens=int(manifest.get("p4_margin_tokens") or 1024),
            p4_prompt_reserve_tokens=reserve,
            p4_expected_token_scale=float(manifest.get("p4_expected_token_scale") or 1.0),
            p4_rescue_max_retries=0,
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
            a._p4_expected_tokens, a._p4_expected_tokens_source = ev._load_p4_expected_tokens(expected_file)
        else:
            a._p4_expected_tokens = None
            a._p4_expected_tokens_source = None
        return a

    all_attempts_path = runs_dir / f"{args.run_id}.prefix_retest_{args.attempts}x_attempts.jsonl"
    t0 = time.time()

    def run_candidate(sid: str) -> tuple[str, list[dict], int]:
        orig = originals[sid]
        orig_budget = int(orig.get("max_tokens") or 0)
        context_cap = max(1, max_context - int(rows_by_id[sid]["context_length"]) - reserve)
        cap = context_cap if max_output <= 0 else min(context_cap, max_output)
        budget = min(cap, orig_budget + args.extra_budget_tokens)
        attempt_rows = []
        for i in range(args.attempts):
            a = make_args(budget)
            res = ev.run_one(rows_by_id[sid], args.endpoint, args.model, a)
            res["retest_attempt_index"] = i
            res["retest_budget"] = budget
            attempt_rows.append(res)
        return sid, attempt_rows, budget

    selected_rows: list[dict] = []
    summary = []
    with all_attempts_path.open("w", encoding="utf-8") as fa:
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.concurrency) as ex:
            futs = {ex.submit(run_candidate, sid): sid for sid in candidates}
            for n, fut in enumerate(concurrent.futures.as_completed(futs), 1):
                sid = futs[fut]
                sid, attempt_rows, budget = fut.result()
                expected = rows_by_id[sid]["expected_answer"]
                labels = [behaviour(r, expected) for r in attempt_rows]
                for r, lab in zip(attempt_rows, labels):
                    r["retest_behaviour"] = lab
                    fa.write(json.dumps(r, ensure_ascii=False) + "\n")
                fa.flush()
                by_label: dict[str, list[int]] = defaultdict(list)
                for i, lab in enumerate(labels):
                    by_label[lab].append(i)

                def label_key(lab: str):
                    idxs = by_label[lab]
                    mean_cnt = sum(float(attempt_rows[i]["scores"].get("repetition_count_accuracy") or 0) for i in idxs) / len(idxs)
                    exact_rate = sum(1 for i in idxs if attempt_rows[i]["scores"].get("exact_sequence_match") == 1) / len(idxs)
                    return (-len(idxs), -round(mean_cnt, 6), -round(exact_rate, 6), min(idxs))

                chosen_label = sorted(by_label, key=label_key)[0]
                chosen_idxs = by_label[chosen_label]
                # Representative: best count accuracy, exact first, then earliest attempt.
                chosen_idx = sorted(chosen_idxs, key=lambda i: (
                    -int(attempt_rows[i]["scores"].get("exact_sequence_match") == 1),
                    -float(attempt_rows[i]["scores"].get("repetition_count_accuracy") or 0),
                    i,
                ))[0]
                chosen = dict(attempt_rows[chosen_idx])
                chosen["retest_majority"] = {
                    "attempts": args.attempts,
                    "budget": budget,
                    "extra_budget_tokens": args.extra_budget_tokens,
                    "initial_max_tokens": int(originals[sid].get("max_tokens") or 0),
                    "original_finish_reason": originals[sid].get("finish_reason"),
                    "behaviour_counts": dict(Counter(labels)),
                    "selected_behaviour": chosen_label,
                    "selected_attempt_index": chosen_idx,
                    "all_attempts_file": all_attempts_path.name,
                    "original_backup_file": backup_path.name,
                }
                selected_rows.append(chosen)
                summary.append({"sample_id": sid, "budget": budget, "behaviours": dict(Counter(labels)),
                                "selected": chosen_label, "selected_index": chosen_idx})
                print(f"[retest {args.run_id}] {n}/{len(candidates)} {sid}: {dict(Counter(labels))} -> {chosen_label} (attempt {chosen_idx})", flush=True)

    with results_path.open("a", encoding="utf-8") as f:
        for r in selected_rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    manifest.setdefault("prefix_retest_majority_pass", []).append({
        "completed_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "attempts": args.attempts,
        "extra_budget_tokens": args.extra_budget_tokens,
        "candidates": len(candidates),
        "candidate_ids": candidates,
        "all_attempts_file": all_attempts_path.name,
        "original_backup_file": backup_path.name,
        "selection_rule": "mode behaviour; ties by mean count_accuracy, exact rate, earliest attempt",
        "selected_summary": summary,
        "elapsed_seconds": round(time.time() - t0, 1),
    })
    tmp = manifest_path.with_suffix(manifest_path.suffix + ".tmp")
    tmp.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    ev.os.replace(tmp, manifest_path)
    print(json.dumps({
        "run_id": args.run_id, "candidates": len(candidates), "attempts": args.attempts,
        "selected_behaviour_counts": dict(Counter(s["selected"] for s in summary)),
        "elapsed_seconds": round(time.time() - t0, 1),
    }, indent=2))


if __name__ == "__main__":
    main()
