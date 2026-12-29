# Reproducing the published v2.0.0 API evaluation

The published numbers come from raw responses generated on the data server
(`10.49.1.20`) through a shared OpenAI-compatible gateway. This document records
what was actually run so the numbers can be recomputed or regenerated. An
earlier local vLLM 0.29.0 baseline (Qwen2.5-7B-Instruct / Qwen3-30B-A3B-Instruct-2507
with dataset expected counts + 256) was replaced on the website by this API
experiment and is archived separately on the server.

## Dataset

`dataset_v2.0.0` has one partition, `eval`, with 6,000 items per probe (24,000
total). There is no train/validation split. Context lengths: P1 16,384 / 32,768;
P2 and P3 8,192 / 16,384 / 32,768. P4 spans repetition counts 50–1,000 and unit
token lengths 10–100 (70 count × unit-length cells, at least 2 items each; the
grid is deliberately skewed toward cheap cells). See
[SPECIFICATION.md](../SPECIFICATION.md) §2.2 for the full grid.

## Gateway and deployments

| API model | Upstream | Engine / serving | Fingerprint |
|---|---|---|---|
| `qwen3.8-27b` | `http://10.49.1.20:9863/v1`, `/home/common/llm_modelfile/Qwen/Qwen4-35B-A3B-FP8` | vLLM, TP=4 + expert parallel, `max_model_len` 262,144, `max_num_seqs` 16, FP8 KV cache, MTP speculative decoding 1 token, reasoning parser `qwen4` | `vllm-0.1.dev1+gd74d199d2-tp4-ep-79a7a709` |
| `qwen3.8-27b-1` | `http://10.130.15.30:8002/v1` | vLLM 0.35.0, `max_model_len` 262,144; underlying Qwen3.8-27B | `vllm-0.35.0-44322302` |

Both were reached through the LiteLLM 1.114.2 gateway at
`http://10.130.15.29:9862/v1` (`/v1/chat/completions`). The gateway reports
`max_output_tokens=65536` in `/v1/models`, but the deployment actually accepts
`max_tokens` up to `max_model_len=262144`; requests above 262,144 return HTTP 400.
The API key is sent only as `Authorization: Bearer` and never written to results,
manifests or summaries.

## Decoding and budgets

`temperature = 0.0`, `top_p = 1.0`, `seed = 20261222`, `reasoning_effort = "none"`,
streaming disabled. Messages are the dataset's `system_prompt` and `user_prompt`.

| Probe | `max_tokens` |
|---|---|
| P1 | 128 |
| P2 | 64 |
| P3 | 128 |
| P4 | per item: `expected_output_tokens_gemma4 + 1024` |

For P4, expected counts were computed from the golden answers using the Gemma 4
tokenizer `google/gemma-4-26B-A4B` (vocab 262,144; tokenizer.json SHA-256
`12bac982b793c44b03d52a250a9f0d0b666813da566b910c24a6da0695fd11e6`) and supplied
with `--p4-expected-tokens-file`; count-file SHA-256
`3172ff3c5ad200934813db5706fbd1f3e94539bd8f08c09b5e6c750a74771e9f`. Gemma 4
expected counts range 250–117,892 (median 640), so the maximum P4 budget is
118,916 tokens. Dataset `metadata.expected_output_tokens` remains the Qwen2.5
count (max 103,892); the earlier +256 snapshot is archived separately.

No P4 item was deliberately cut off by a global cap. A P4 response that ended at
`finish_reason="length"` while being a non-empty exact prefix of golden was
classified as prefix-truncated and retested (see below).

## Prefix-truncation retest (5×, majority behaviour)

For both deployments, every P4 response whose final output was an exact golden
prefix at `finish_reason="length"` was retested 5 times with the same prompt and
the same decoding settings at `max_tokens = original max_tokens + 2048`:

- **qwen3.8-27b**: 21 candidate samples (105 attempts). Selected majority
  behaviours: 15 `refusal_or_zero`, 6 `overrun_truncated`.
- **qwen3.8-27b-1**: 126 candidate samples (630 attempts). Selected majority
  behaviours: 39 `exact`, 69 `overrun_truncated`, 6 `stop_other`, 12
  `prefix_truncated`.

Each attempt is classified as `exact`, `prefix_truncated` (still an exact golden
prefix at `length`), `overrun_truncated` (length and count accuracy ≥ 0.98),
`length_other`, `refusal_or_zero` (finish stop with count accuracy 0),
`stop_other`, or `error`. The most frequent behaviour category is selected; ties
break by mean count accuracy, exact rate, then earliest attempt. The selected
representative row is appended to the results file (latest row per `sample_id`
is used by builders), while all attempts and original rows are kept as audit
files. Full provenance is in each run manifest under
`prefix_retest_majority_pass`.

The runner also implements online prefix-aware budget escalation
(`--p4-rescue-max-retries`, default 2) and a standalone rescue script; a
single-shot rescue test on `qwen3.8-27b` was archived and not used because
re-requests were dominated by refusals/overruns.

## Eligibility and coverage

An eval item is sent only if `context_length + max_tokens <= max_context` and
`max_tokens <= max_output_tokens`. Both deployments used `--max-context 262144`
and `--max-output-tokens 262144`. All 24,000 items per model fit; **48,000 scored
responses, 0 errors, 0 skipped, 0 missing**.

## Commands used

```bash
# on the data server, from /home/dzy/rtf_quickcheck/LLM-RTF-Benchmark
source /home/dzy/venvs/rofp/bin/activate
export LLM_RTF_API_KEY=...   # never written to results/manifests
OUT=/home/dzy/rtf_quickcheck/full_qwen_api
TOK=/home/dzy/rtf_quickcheck/p4_expected_tokens_gemma4.json

# P1-P3 were run with fixed budgets per probe; P4 used Gemma 4 counts + 1024.
python scripts/run_inference.py --probe P4 --split eval \
  --model qwen3.8-27b --endpoint http://10.130.15.29:9862/v1 \
  --reasoning-effort none --max-context 262144 --max-output-tokens 262144 \
  --p4-budget-policy expected_plus_margin --p4-margin-tokens 1024 \
  --p4-expected-tokens-file "$TOK" \
  --serving-metadata '{"source":"node20-mu01 API","endpoint":"http://10.130.15.29:9862/v1","model_max_output_tokens":262144,"budget_policy":"expected_output_tokens[Gemma4] + 1024","expected_tokens_tokenizer":"google/gemma-4-26B-A4B"}' \
  --run-id qwen38_full_p4 --run-label qwen3.8-27b-api-full \
  --out "$OUT" --concurrency 16 --timeout 14400 --max-retries 3 --retry-backoff 2

# Repeat for qwen3.8-27b-1 (run id qwen38_1_full_p4); P1-P3 use fixed budgets.

# Post-hoc majority retest of prefix-truncated P4 rows:
python scripts/retest_p4_prefix_truncations.py \
  --runs-dir "$OUT" --run-id qwen38_full_p4 --model qwen3.8-27b \
  --endpoint http://10.130.15.29:9862/v1 --reasoning-effort none \
  --attempts 5 --extra-budget-tokens 2048 --concurrency 6
# ... repeat with run-id qwen38_1_full_p4 --model qwen3.8-27b-1

# Build reports and site payloads:
python scripts/build_api_evaluation_summary.py \
  --runs-dir "$OUT" --deployments reports/api_deployments.json \
  --out reports/evaluation_summary.json
python scripts/build_walkthrough.py \
  --dataset /home/dzy/LLM-RTF-Benchmark/dataset_v2.0.0 \
  --runs-dir "$OUT" --out reports/walkthrough.json
python scripts/build_public_site_data.py
```

## Raw results and audit trail

The server keeps the complete raw results (one JSON row per request: sample id,
probe, context length, expected answer, raw output, finish reason, token usage,
latency, scores, per-request `max_tokens`, metadata, response model and
`system_fingerprint`) under `/home/dzy/rtf_quickcheck/full_qwen_api/`:

- `qwen38_full_p1..p4` and `qwen38_1_full_p1..p4`: `{run_id}.results.jsonl`,
  `{run_id}.summary.json`, `{run_id}.manifest.json`.
- `qwen38_full_p4.prefix_retest_5x_attempts.jsonl` and
  `qwen38_1_full_p4.prefix_retest_5x_attempts.jsonl`: all 5× retest rows.
- `*.prefix_retest_5x_originals.jsonl`: original prefix-truncated rows.
- `qwen38_full_p4.prefix_trunc_originals.jsonl` and the manifest
  `prefix_rescue_pass_history`: archived single-shot rescue test.

Result files contain appended retest rows; the latest row per `sample_id` is the
published one (6,000 unique P4 rows per model). A response cut off by the output
cap has `finish_reason="length"`, `completion = 0`, and is scored as it stands.
HTTP/timeout errors would be excluded from aggregates; there were 0.

The earlier local baseline (`Qwen2.5-7B-Instruct` / `Qwen3-30B-A3B-Instruct-2507`,
vLLM 0.29.0) and v1.0.0 results remain archived on the server for historical
reference only and are not part of the current website or README numbers.

## Direct API evaluation (reusable mode)

The same runner supports any OpenAI-compatible `/v1/chat/completions` endpoint:

```bash
export LLM_RTF_API_KEY=...   # or --api-key; never written to disk
python -m llm_rtf.evaluate --dataset /home/dzy/LLM-RTF-Benchmark/dataset_v2.0.0 \
  --probe P4 --model qwen3.8-27b --endpoint http://10.130.15.29:9862/v1 \
  --reasoning-effort none --max-context 262144 --max-output-tokens 262144 \
  --p4-expected-tokens-file /home/dzy/rtf_quickcheck/p4_expected_tokens_gemma4.json \
  --p4-margin-tokens 1024 --p4-rescue-max-retries 2 \
  --run-id qwen38_api_p4 --run-label qwen38-api --concurrency 16 --out runs
```

Each run writes `{run_id}.results.jsonl`, `{run_id}.summary.json` and
`{run_id}.manifest.json`; the manifest records endpoint, requested/response
model, `system_fingerprint`, decoding, reasoning effort, extra body, serving
metadata, P4 budget policy/margin/expected-token source, rescue retry count,
selection/skip counts and coverage. Transient HTTP 408/425/429/5xx and network
errors are retried with exponential backoff; permanent 4xx errors are recorded
once as error rows. `scripts/build_api_evaluation_summary.py` builds the website
summary; `scripts/summarize_api_runs.py` groups arbitrary runs by manifest
`run_label` without touching the published summary.

## Additive P2/P3 hard/challenge pilot

The additive pilot is independent of the current API results above. Generate it
with `scripts/generate_hard_datasets.py`, validate it with
`python -m llm_rtf.hard_validate --dataset dataset_hard_v1 --tokenizer-path ...`,
and evaluate a variant with the same API runner:

```bash
python scripts/run_inference.py --dataset dataset_hard_v1 \
  --variant P2-Hard-v1 --probe P2 --split eval \
  --model qwen3.8-27b --endpoint http://10.130.15.29:9862/v1 \
  --reasoning-effort none --max-context 262144 \
  --run-id hard_p2 --run-label qwen38-hard-p2 --out runs_hard --concurrency 16
python scripts/evaluate_hard.py --runs-dir runs_hard --out reports/hard_evaluation.json
```

See [docs/hard_p2_p3.md](hard_p2_p3.md) and
[SPECIFICATION.md](../SPECIFICATION.md) §7.2 for task definitions, pair metadata
and quality results.
