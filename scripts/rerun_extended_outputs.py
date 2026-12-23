"""Re-run P4 test items whose expected output exceeds the original max_tokens cap.

The initial P4 evaluation used max_tokens=4096, but 10 of the 450 test items
have an expected output of 4,199-4,692 tokens. Those items were impossible to
answer within the cap. This script re-runs exactly those items with
max_tokens=6144, scores them with the same deterministic scorer, and replaces
the affected rows in the main results file (the old rows are preserved under
runs/errors/pre_extended_cap/).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path("/home/dzy/LLM-RTF-Benchmark")
sys.path.insert(0, str(ROOT / "src"))
from llm_rtf.scoring import score_sample
from llm_rtf.evaluate import _post  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--model", required=True)
    ap.add_argument("--endpoint", required=True)
    ap.add_argument("--old-max-tokens", type=int, default=4096)
    ap.add_argument("--new-max-tokens", type=int, default=6144)
    args = ap.parse_args()
    ds_path = ROOT / "dataset_v1.0.0" / "P4_Repetition" / "test.jsonl"
    rows = {r["sample_id"]: r for r in (json.loads(l) for l in ds_path.open(encoding="utf-8"))}
    path = ROOT / "runs" / f"{args.run_id}.results.jsonl"
    results = [json.loads(l) for l in path.open(encoding="utf-8")]
    target_ids = [r["sample_id"] for r in results
                  if rows[r["sample_id"]]["metadata"]["expected_output_tokens"] > args.old_max_tokens]
    print("extended-budget items:", len(target_ids), target_ids, flush=True)
    backup = ROOT / "runs" / "errors" / "pre_extended_cap"
    backup.mkdir(parents=True, exist_ok=True)
    old_by_id = {r["sample_id"]: r for r in results}
    new_by_id = {}
    for sid in target_ids:
        row = rows[sid]
        payload = {
            "model": args.model,
            "messages": [
                {"role": "system", "content": row["system_prompt"]},
                {"role": "user", "content": row["user_prompt"]},
            ],
            "temperature": 0.0, "top_p": 1.0, "seed": 20261222,
            "max_tokens": args.new_max_tokens, "stream": False,
        }
        t0 = time.time()
        resp = _post(args.endpoint.rstrip("/") + "/v1/chat/completions", payload, 1200)
        choice = resp["choices"][0]
        output = choice["message"].get("content") or ""
        finish = choice.get("finish_reason")
        new = dict(old_by_id[sid])
        new.update(output=output, finish_reason=finish, usage=resp.get("usage", {}),
                   latency_seconds=round(time.time() - t0, 3), error=None,
                   scores=score_sample(row, output, finish), max_tokens=args.new_max_tokens)
        new_by_id[sid] = new
        print(sid, "expected_tokens", row["metadata"]["expected_output_tokens"], "got_tokens", resp.get("usage", {}).get("completion_tokens"),
              "finish", finish, "exact", new["scores"]["exact_sequence_match"], flush=True)
    archived = backup / f"{args.run_id}.old_rows.jsonl"
    archived.write_text("".join(json.dumps(old_by_id[s], ensure_ascii=False) + "\n" for s in target_ids), encoding="utf-8")
    for i, r in enumerate(results):
        if r["sample_id"] in new_by_id:
            results[i] = new_by_id[r["sample_id"]]
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in results), encoding="utf-8")
    print("replaced", len(new_by_id), "rows in", path)


if __name__ == "__main__":
    main()
