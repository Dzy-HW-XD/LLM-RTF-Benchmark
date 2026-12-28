# Reproducing the published v2.0.0 evaluation

The published numbers come from raw responses generated on the data server
(`10.49.1.20`) against two local vLLM services. This document records what was
actually run so the numbers can be recomputed or regenerated.

## Dataset

`dataset_v2.0.0` has one partition, `eval`, with 6,000 items per probe (24,000
total). There is no train/validation split. Context lengths: P1 16,384 / 32,768;
P2 and P3 8,192 / 16,384 / 32,768. P4 spans repetition counts 50–1,000 and unit
token lengths 10–100 (70 count × unit-length cells, at least 2 items each; the
grid is deliberately skewed toward cheap cells). See
[SPECIFICATION.md](../SPECIFICATION.md) §2.2 for the full grid.

## Serving

Both models were served as BF16 with the vLLM 0.29.0 Docker image
(`vllm/vllm-openai:latest`), offline, one container per model, bound to
localhost only. The server also hosted an unrelated co-tenant process on the
GPUs; it was not modified.

| Model | GPUs | TP | `--max-model-len` | `--gpu-memory-utilization` | `--max-num-seqs` | KV cache | Port |
|---|---|---:|---:|---:|---:|---:|---:|
| Qwen2.5-7B-Instruct | 3 | 1 | 131,072 | 0.60 | 64 | 539,008 tokens | 18001 |
| Qwen3-30B-A3B-Instruct-2507 | 1,2 | 2 | 131,072 | 0.55 | 64 | 258,192 tokens | 18002 |

Both use `--max-num-batched-tokens 32768`. Qwen2.5-7B-Instruct is served with
YaRN ×4 RoPE scaling (`--hf-overrides '{"rope_scaling":{"rope_type":"yarn",
"factor":4.0,"original_max_position_embeddings":32768}}'`) so that its 32K-native
window reaches 131,072 tokens. Qwen3's native window is 262,144, so 131,072 needs
no extension. The KV cache holds ~4.1 full 131K requests for Qwen2.5 and ~2.0 for
Qwen3; longer jobs are queued by vLLM.

## Decoding

`temperature = 0.0`, `top_p = 1.0`, `seed = 20261222`, streaming disabled.
Final output budget per probe: P1 128, P2 64, P3 128, and P4 per item
`expected_output_tokens + 256` (the expected token count is measured with the
primary tokenizer; for the Qwen3 tokenizer the same expected outputs were checked
to tokenize identically for the largest cells). The budget ranges from 658
(402 + 256) to 104,148 (103,892 + 256). No P4 item is deliberately cut off.

Messages are the dataset's `system_prompt` and `user_prompt`; the server's chat
template reconstructs the same rendered prompt that defines `context_length`.

## Eligibility

An eval item is sent only if `context_length + max_tokens <= max_model_len`. Items
that do not fit are counted as skipped and never truncated. With
`max_model_len = 131,072` for both models, **all 24,000 items per model fit and
0 were skipped** (P1 6,000, P2 6,000, P3 6,000, P4 6,000 per model). The maximum
P4 prompt (199 tokens) plus its maximum budget (104,148) is far below 131,072.

## Commands used for the final results

```bash
# on the server, from /home/dzy/LLM-RTF-Benchmark
PY=~/venvs/rofp/bin/python

# Qwen2.5-7B-Instruct (all four probes; run ids qwen25_v2_p1 .. qwen25_v2_p4)
$PY scripts/run_inference.py --probe P1 --split eval --model Qwen2.5-7B-Instruct \
  --endpoint http://127.0.0.1:18001 --run-id qwen25_v2_p1 \
  --max-context 131072 --concurrency 16 --timeout 7200
$PY scripts/run_inference.py --probe P2 --split eval --model Qwen2.5-7B-Instruct \
  --endpoint http://127.0.0.1:18001 --run-id qwen25_v2_p2 \
  --max-context 131072 --concurrency 16 --timeout 7200
$PY scripts/run_inference.py --probe P3 --split eval --model Qwen2.5-7B-Instruct \
  --endpoint http://127.0.0.1:18001 --run-id qwen25_v2_p3 \
  --max-context 131072 --concurrency 16 --timeout 7200
$PY scripts/run_inference.py --probe P4 --split eval --model Qwen2.5-7B-Instruct \
  --endpoint http://127.0.0.1:18001 --run-id qwen25_v2_p4 \
  --max-context 131072 --concurrency 32 --timeout 14400

# Qwen3-30B-A3B-Instruct-2507 (all four probes; run ids qwen3_v2_p1 .. qwen3_v2_p4)
$PY scripts/run_inference.py --probe P1 --split eval --model Qwen3-30B-A3B-Instruct-2507 \
  --endpoint http://127.0.0.1:18002 --run-id qwen3_v2_p1 \
  --max-context 131072 --concurrency 16 --timeout 7200
$PY scripts/run_inference.py --probe P2 --split eval --model Qwen3-30B-A3B-Instruct-2507 \
  --endpoint http://127.0.0.1:18002 --run-id qwen3_v2_p2 \
  --max-context 131072 --concurrency 16 --timeout 7200
$PY scripts/run_inference.py --probe P3 --split eval --model Qwen3-30B-A3B-Instruct-2507 \
  --endpoint http://127.0.0.1:18002 --run-id qwen3_v2_p3 \
  --max-context 131072 --concurrency 16 --timeout 7200
$PY scripts/run_inference.py --probe P4 --split eval --model Qwen3-30B-A3B-Instruct-2507 \
  --endpoint http://127.0.0.1:18002 --run-id qwen3_v2_p4 \
  --max-context 131072 --concurrency 32 --timeout 14400

# aggregate
$PY scripts/summarize_runs.py
```

P1–P3 used `--concurrency 16`; P4, whose outputs are much longer, used
`--concurrency 32 --timeout 14400`.

`--max-tokens` is omitted, so the runner uses its automatic per-probe budget:
P1 128, P2 64, P3 128, P4 `expected_output_tokens + 256`. The runner stores the
per-request `max_tokens` and the dataset metadata with every result row.

## Raw results and audit trail

The server keeps the complete raw results (one JSON row per request: sample id,
probe, context length, expected answer, raw output, finish reason, token usage,
latency, scores, per-request max_tokens, metadata) under
`/home/dzy/LLM-RTF-Benchmark/runs/`. They are too large to commit. The published
summary contains aggregate metrics, counts, per-length breakdowns, P4 breakdowns by
repetition count and unit length, and per-file SHA-256 hashes of the raw result
files.

The v2 result files contain 48,000 scored eval responses (24,000 per model) with
**0 errors and 0 missing items**. If a response is truncated by the output cap, its
`finish_reason` is `"length"`; the scorers mark `completion = 0` for those rows,
and the completion rate is reported per probe, per context length, per P4 repetition
count and per P4 unit length. Truncated responses are not excluded from the
accuracy metrics — they are scored as they stand.

The v1.0.0 raw results (test split only, 4,470 responses) remain archived on the
server under the old `runs/qwen*_test.results.jsonl` names and are not part of any
v2 metric. The v1 dataset directory `dataset_v1.0.0` is also still on the server
for historical reference only; v2.0.0 has no train/validation data.

## Direct API evaluation (remote or local OpenAI-compatible endpoints)

The same runner supports remote APIs directly, which is useful because deployment
choices (engine/version, TP, quantization, chat template, reasoning mode) can
change measured behaviour. The dataset, messages, decoding defaults and scoring
are identical; only transport and provenance are added.

```bash
export LLM_RTF_API_KEY=...   # or pass --api-key; never written to disk

$PY -m llm_rtf.evaluate --dataset /home/dzy/LLM-RTF-Benchmark/dataset_v2.0.0 \
  --probe P1 --model qwen3.8-27b --endpoint http://10.130.15.29:9862/v1 \
  --reasoning-effort none --max-output-tokens 65536 \
  --run-id qwen38_api_p1 --run-label qwen38-api \
  --serving-metadata '{"engine":"vllm","quantization":"bf16"}' \
  --concurrency 16 --out runs

# repeat for P2, P3, P4. Default P4 policy: expected_output_tokens + 1024 per item
# (--p4-margin-tokens 1024); items exceeding max_context or --max-output-tokens are
# skipped_by_output_cap, never truncated.
# Optional adaptive policy: --p4-budget-policy model_max sets P4 max_tokens to the
# model maximum output (bounded by context) and tests only golden-fit samples.

# aggregate by manifest run_label (does not overwrite summary/summary.json)
$PY scripts/summarize_api_runs.py --runs-dir runs --out summary/api_summary.json
```

Each run writes `{run_id}.results.jsonl`, `{run_id}.summary.json` and
`{run_id}.manifest.json`. The manifest records endpoint, requested model,
response `model`/`system_fingerprint`, decoding, `reasoning_effort`, `extra_body`,
`serving_metadata`, `p4_budget_policy`, `p4_margin_tokens`, `max_context`,
`max_output_tokens`, selection/skip counts and coverage. Transient HTTP
408/425/429/5xx and network errors are retried with exponential backoff;
permanent 4xx errors are recorded once as error rows. API keys are only sent in
the `Authorization: Bearer` header.

Use `--max-context` and `--max-output-tokens` matching the served deployment.
With the default `expected_output_tokens + 1024` rule, the maximum P4 budget is
104,916 tokens (1,000 × 100-token worst case), which fits the 262,144-token window
of the current API deployments with 0 skipped. Models with a smaller true maximum
output (e.g. 65,536 tokens) use the optional `--p4-budget-policy model_max` policy,
which skips the 13 P4 items whose golden output exceeds 65,536 tokens and reports
metrics over the 5,987 tested P4 items (`skipped_by_output_cap = 13`,
`full_probe_selected = false`).
