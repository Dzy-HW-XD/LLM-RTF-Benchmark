# Reproducing the published evaluation

The published numbers come from raw responses generated on the data server
(`10.49.1.20`) against two local vLLM services. This document records what was
actually run so the numbers can be recomputed or regenerated.

## Serving

Both models were served as BF16 with the vLLM 0.29.0 Docker image
(`vllm/vllm-openai:latest`), offline, one container per model, bound to
localhost only. Other workloads on the shared GPUs were not modified.

| Model | GPUs | `--max-model-len` | `--gpu-memory-utilization` | `--max-num-seqs` | Port |
|---|---|---:|---:|---:|---:|
| Qwen2.5-7B-Instruct | 0 | 32768 | 0.50 | 4 | 18001 |
| Qwen3-30B-A3B-Instruct-2507 (TP2) | 1,2 | 81920 | 0.48 | 4 | 18002 |

Qwen3 was served with an 81,920-token window (its native limit is 262,144) so
that 65,536-token prompts plus the output budget fit in one request. The KV cache
holds ~198,816 tokens, i.e. about 2.4 concurrent 80K requests; longer jobs are
queued by vLLM.

## Decoding

`temperature = 0.0`, `top_p = 1.0`, `seed = 20261222`, streaming disabled.
Final output budget per probe: P1 128, P2 64, P3 128, P4 6,144.

Messages are the dataset's `system_prompt` and `user_prompt`; the server's chat
template reconstructs the same rendered prompt that defines `context_length`.

## Eligibility

A test item is sent only if `context_length + max_tokens <= max_model_len`.
Items that do not fit are counted as skipped and never truncated. This means:

* Qwen2.5-7B-Instruct: all P1 (750) and all P4 (450); P2 600 of 1,200 (2K, 8K,
  16K strata); P3 360 of 600 (2K, 8K, 16K strata). 600 P2 and 240 P3 test items
  at 32K and 64K are skipped for this model. A first pass produced HTTP 400
  responses for the 32K prompt-plus-output overflow; those rows were archived
  under `runs/errors/` and excluded from all aggregates. The final runs for
  P2/P3 were re-executed on the 2K/8K/16K strata only.
* Qwen3-30B-A3B-Instruct-2507: all 750 P1, 1,200 P2, 600 P3 and 450 P4 items.

## P4 prompt correction and output budget

Two protocol corrections were made during development; both are documented
because they affect the published P4 numbers.

1. **Prompt wording (all P4 items).** The first P4 prompt wrapped the unit in
   `<<< ... >>>` markers. Qwen2.5 copied the markers verbatim in its answers, so
   the first pass had a strict-match score of zero caused by prompt ambiguity.
   The prompt was corrected to present the unit as a bare standalone line. P4
   (train/validation/test) was regenerated from the same deterministic design;
   only the prompt wording changed (and therefore prompt hash and the small
   prompt token count). P1/P2/P3 are unchanged. The pre-fix raw results are
   archived under `runs/archive_pre_p4_wording_fix/` and are not part of any
   published metric. See [p4_prompt_correction.md](p4_prompt_correction.md).
2. **Output budget (all P4 items).** Ten P4 test items have an expected output
   longer than 4,096 tokens (4,199–4,692 tokens). The preliminary run used
   `max_tokens=4096`, which made those items impossible to answer exactly. The
   final P4 runs for both models used `max_tokens=6144`, so the maximum expected
   output fits with room to spare. The superseded rows are archived under
   `runs/archive_pre_p4_wording_fix/`.

Because of (1), P4 was evaluated from scratch on both models after the wording
fix; because of (2), the fresh runs used the 6,144-token budget for every P4
item. The "extended-budget" post-processing script
(`scripts/rerun_extended_outputs.py`) is kept only as a record of the earlier
approach and was not used for the final numbers.

## Commands used for the final results

```bash
# on the server, from /home/dzy/LLM-RTF-Benchmark
PY=~/venvs/rofp/bin/python

# Qwen2.5-7B-Instruct (final runs)
$PY scripts/run_inference.py --probe P1 --split test --model Qwen2.5-7B-Instruct \
  --endpoint http://127.0.0.1:18001 --run-id qwen25_p1_test \
  --max-context 32768 --max-tokens 128 --concurrency 2
$PY scripts/run_inference.py --probe P2 --split test --model Qwen2.5-7B-Instruct \
  --endpoint http://127.0.0.1:18001 --run-id qwen25_p2_test \
  --max-context 32768 --max-tokens 64 --concurrency 2
$PY scripts/run_inference.py --probe P3 --split test --model Qwen2.5-7B-Instruct \
  --endpoint http://127.0.0.1:18001 --run-id qwen25_p3_test \
  --max-context 32768 --max-tokens 128 --concurrency 2
$PY scripts/run_inference.py --probe P4 --split test --model Qwen2.5-7B-Instruct \
  --endpoint http://127.0.0.1:18001 --run-id qwen25_p4_test \
  --max-context 32768 --max-tokens 6144 --concurrency 4

# Qwen3-30B-A3B-Instruct-2507 (final runs)
$PY scripts/run_inference.py --probe P1 --split test --model Qwen3-30B-A3B-Instruct-2507 \
  --endpoint http://127.0.0.1:18002 --run-id qwen3_p1_test \
  --max-context 81920 --max-tokens 128 --concurrency 2
$PY scripts/run_inference.py --probe P2 --split test --model Qwen3-30B-A3B-Instruct-2507 \
  --endpoint http://127.0.0.1:18002 --run-id qwen3_p2_test \
  --max-context 81920 --max-tokens 64 --concurrency 4
$PY scripts/run_inference.py --probe P3 --split test --model Qwen3-30B-A3B-Instruct-2507 \
  --endpoint http://127.0.0.1:18002 --run-id qwen3_p3_test \
  --max-context 81920 --max-tokens 128 --concurrency 4
$PY scripts/run_inference.py --probe P4 --split test --model Qwen3-30B-A3B-Instruct-2507 \
  --endpoint http://127.0.0.1:18002 --run-id qwen3_p4_test \
  --max-context 81920 --max-tokens 6144 --concurrency 4

# aggregate
$PY scripts/summarize_runs.py
```

## Raw results and audit trail

The server keeps the complete raw results (one JSON row per request: sample id,
expected answer, raw output, finish reason, token usage, latency, scores) under
`/home/dzy/LLM-RTF-Benchmark/runs/`. They are too large to commit. The published
summary contains aggregate metrics, counts, per-length breakdowns and per-file
SHA-256 hashes of the raw result files.

Final result files contain 4,470 scored test responses with **0 errors and 0
missing items** across the two models. If a response is truncated by the output
cap, its `finish_reason` is `"length"`; the scorers mark `completion = 0` for
those rows. HTTP errors are kept under `runs/errors/` and never scored as wrong
answers.
