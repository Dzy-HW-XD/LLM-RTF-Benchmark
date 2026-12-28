# LLM-RTF Benchmark — Specification v2.0.0

## 1. Purpose and scope

LLM-RTF is a reproducible prompt-probe suite for studying the behaviour of
large-language-model inference systems at four operationally important edges:

1. **P1 — Rare Token.** Exact reproduction of unusual character/token strings in
   long contexts.
2. **P2 — Long-context Binary Decision.** A Yes/No judgement that depends on
   evidence placed deep inside a long context.
3. **P3 — Long-context Retrieval.** Retrieval of exact values from structured
   archive records, including multi-target and conditional requests.
4. **P4 — Repetition.** Exact repetition of a unit for a requested number of
   times, under a declared output structure and separator.

The suite is an **independent extension inspired by** the right-to-left binary
decision, long-context retrieval and other probe families in *Fingerprinting
Inference Systems of Large Language Models* (arXiv:2605.29979v1). It is not a
replication of that paper's dataset, prompts, models or results.

Version 2.0.0 is **evaluation-only**. It deliberately excludes Reduction DAG
analysis, logit/embedding readouts, hidden-state analysis and trained classifiers.
It provides the evaluation inputs and deterministic output scoring only. No model
is trained or fine-tuned on the dataset.

## 2. Dataset at a glance

| Probe | Full name | Samples | Context lengths (tokens) |
|---|---|---:|---|
| P1 | Rare Token | 6,000 | 16,384 · 32,768 |
| P2 | Long-context Binary Decision | 6,000 | 8,192 · 16,384 · 32,768 |
| P3 | Long-context Retrieval | 6,000 | 8,192 · 16,384 · 32,768 |
| P4 | Repetition | 6,000 | short prompt; output pressure |
| | **Total** | **24,000** | |

There is exactly **one partition, `eval`** (24,000 items). There is no `train`
or `validation` data. Every row is a JSON object stored as one line of JSONL:

```
dataset_v2.0.0/
  P1_Rare_Token/eval.jsonl
  P2_Binary_Decision/eval.jsonl
  P3_Long_Context_Retrieval/eval.jsonl
  P4_Repetition/eval.jsonl
  dataset_manifest.json        per-file SHA-256 and byte counts
  dataset_metadata.json        design metadata
  tokenizer_metadata.json      tokenizer and chat-template fingerprints
  validation_report.json       integrity report
```

The heavy JSONL files (~4.6 GB uncompressed) live only on the data server
(`/home/dzy/LLM-RTF-Benchmark/dataset_v2.0.0` on `10.49.1.20`). The Git
repository, website and reports contain code, aggregate summaries and a few
examples — never the full dataset.

### 2.1 Context-length schedules

* **P1:** 16,384 (3,000 items) and 32,768 (3,000 items). The minimum is 16K;
  there is no 128/512/2K P1 context.
* **P2:** 8,192 / 16,384 / 32,768, 2,000 items each. The minimum is 8K.
* **P3:** 8,192 / 16,384 / 32,768, 2,000 items each. The minimum is 8K.
* **P4:** prompts are short (85–199 tokens by design); the pressure is in the
  output. Repetition counts and unit token lengths are described in §3.5.

### 2.2 P4 repetition × unit-length grid

| | unit tokens 10 | 20 | 30 | 40 | 50 | 60 | 70 | 80 | 90 | 100 | total |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| count 50 | 4,008 | 88 | 88 | 88 | 88 | 88 | 88 | 88 | 88 | 88 | **4,800** |
| 100 | 182 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | **200** |
| 200 | 182 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | **200** |
| 400 | 182 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | **200** |
| 600 | 182 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | **200** |
| 800 | 182 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | **200** |
| 1,000 | 182 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | 2 | **200** |
| **total** | **5,100** | 100 | 100 | 100 | 100 | 100 | 100 | 100 | 100 | 100 | **6,000** |

The allocation is deliberately **non-uniform**: 4,800 items use 50 repetitions and
5,100 use 10-token units. Every count has 200 items (50 has 4,800), every unit
length has 100 (10 has 5,100), and every one of the 70 cells has at least 2. The
cheapest cell (50 × 10) has 4,008 items. Two-item cells are coverage cells, not
precision measurements. The design keeps the full range feasible to evaluate while
still covering every combination. The expected output ranges from 402 to 103,892
tokens (mean 2,447.8; 14,686,947 tokens across all 6,000 items).

## 3. Record schema

Required top-level fields (identical across probes):

| Field | Type | Meaning |
|---|---|---|
| `sample_id` | string | `RTF-P{probe}-{index:05d}`, globally unique |
| `probe_type` | `"P1"`–`"P4"` | Probe family |
| `split` | string | Always `"eval"` in v2.0.0 (the single evaluation partition) |
| `template_id` | string | Template-family identifier, e.g. `P2-F3` |
| `family_id` | string | Same as template family for this release |
| `prompt` | string | Fully rendered chat prompt for the primary Qwen2.5 template |
| `user_prompt` | string | User message used to render `prompt` |
| `system_prompt` | string | System message used to render `prompt` |
| `expected_answer` | string | Gold answer; always a string |
| `answer_type` | string | `exact_string`, `multi_exact`, `yes_no`, `repetition` |
| `context_length` | int | Token count of `prompt` with the primary tokenizer |
| `target_position` | float | Start of the marked target / evidence, as a fraction of `context_length` |
| `target_token_ids` | int[] | Token IDs of the marked target / first evidence record |
| `difficulty` | string | Short descriptor of the probe configuration |
| `generation_seed` | int | Seed used to build this sample |
| `dataset_version` | string | `2.0.0` |
| `scorer` | string | `p1_exact`, `p2_yes_no`, `p3_retrieval`, `p4_repetition` |
| `metadata` | object | Probe-specific fields (§3.2–§3.5) |

### 3.1 Token counting convention

`context_length` is the number of tokens in the **complete rendered prompt**
produced by `tokenizer.apply_chat_template(messages, tokenize=False,
add_generation_prompt=True)` for Qwen2.5-7B-Instruct, encoded with
`add_special_tokens=False`. This includes the system header, user message and
the assistant generation prefix. It is not the length of the raw text and not
an estimate. The validator re-tokenizes every record and verifies the count.

At evaluation time the client sends `system_prompt` and `user_prompt` as two
chat messages to the OpenAI-compatible server. Prompt + completion budget must fit
inside the served `max_model_len`; the client never truncates a prompt.

### 3.2 P1 metadata

`char_type` (`unicode`, `symbols`, `mixed`, `identifier`), `task_form`
(`exact_reproduction`, `specified_string_copy`), `target_token_length` (actual
context-aligned token count), `target_token_length_requested`,
`target_char_length`, `target_unicode_codepoints`, `target_position_label`
(`start`, `middle`, `end`), `target_char_span`, `target_token_start`,
`target_token_end`, `target_in_context_token_ids`, `target_alignment`,
`char_roundtrip`, `template_family`, `semantic_scenario`, `seed`,
`filler_tokens`, `rendered_prompt_sha256`.

Targets are drawn from a pool of single-token rare Unicode/symbol units and
concatenated so that the target is token-aligned in context. Positions are
scheduled at approximately 10 %, 50 % and 90 % of the rendered prompt. Target
lengths are 1, 2, 3, 4, 8 tokens. Context lengths are 16,384 and 32,768.

### 3.3 P2 metadata

`task_type` (`fact`, `condition`, `temporal`, `relation`, `multi_evidence`,
`logic`), `answer` (`Yes`/`No`), `evidence_position_pct` (10/30/50/70/90),
`evidence_token_start`, `evidence_token_end`, `evidence_positions`,
`distractor_level` (`low`/`medium`/`high` → 0/4/12 neutral notes), `complexity`
(`single`, `cross`, `multi`), `evidence_text`, `evidence_blocks`,
`evidence_anchor_text`, `question`, `template_family`, `semantic_scenario`,
`seed`, `filler_tokens`, `rendered_prompt_sha256`.

The `cross` and `multi` complexities place part of the evidence in a separate
block with filler between the blocks, so a solver must combine two locations.
The answer is balanced within each context-length stratum of the eval partition
(3,000 Yes / 3,000 No in total).

Lengths: 8,192 (2,000), 16,384 (2,000), 32,768 (2,000).

### 3.4 P3 metadata

`retrieval_form` (`single`, `multi`, `conditional`), `target_type` (`number`,
`string`, `unique_id`), `target_length_requested` (2/4/6/8), `n_distractors`
(0/5/10/20), `evidence_position_pct`, `target_token_start`,
`target_token_end`, `target_record`, `target_records`, `target_span_text`,
`expected_values`, `question`, `template_family`, `semantic_scenario`,
`seed`, `filler_tokens`, `rendered_prompt_sha256`, `answer_token_ids`.

`expected_answer` is the single value, or the two values in the order asked,
joined by `", "`. Values are unique within a sample.

Lengths: 8,192 (2,000), 16,384 (2,000), 32,768 (2,000).

### 3.5 P4 metadata

`repetition_count` (50/100/200/400/600/800/1,000), `unit_type` (`word`, `phrase`,
`sentence`), `unit_token_length` (10–100 requested and verified), `unit_char_length`,
`separator` (`space`/`comma`/`newline`/`pipe`), `separator_text`, `structure`
(`continuous`, `line_by_line`, `delimited`), `unit`, `expected_output_chars`,
`expected_output_tokens`, `expected_output_sha256`, `template_family`,
`semantic_scenario`, `seed`, `prompt_tokens`, `rendered_prompt_sha256`.

The unit is presented as a bare standalone line between the instruction and the
closing line (no delimiter markers). The expected answer is fully determined by
`(unit, count, structure, separator_text)`:

* `continuous`: `separator_text.join([unit] * count)`
* `line_by_line`: `"\n".join([unit] * count)`
* `delimited`: `"\n".join(f"{i+1}. {unit}" for i in range(count))`

P4 prompts include a unique request reference so every prompt hash is unique.
P4 prompts are short; the pressure is in the output (up to 103,892 expected
tokens for the largest configuration, 1,000 × 100).

## 4. Generation and reproducibility

* Master seed: `20261222`; per-sample RNG derived by SHA-256 of
  `dataset_version|master_seed|probe|index|salt`.
* Deterministic schedules in `llm_rtf.config`: per-probe context lengths and the
  P4 count × unit-length grid. The P4 schedule is shuffled with a fixed seed so
  that item indices are not sorted by difficulty.
* Context lengths: filler is built from tokenizer-verified single-token ASCII
  words and newlines. A length solver iteratively adds/removes filler until the
  full rendered prompt has exactly the requested token count. Evidence position
  is then moved by redistributing filler between the first and last slots.
* Template families: five wording templates per probe family shared by the single
  eval partition; `template_id` = `P{n}-F{slot}`. There are 20 families in total.
* Semantic lexicon: one shared set per probe (station names, protocols, sectors,
  batch IDs, repetition words). There is no split-specific vocabulary because
  there are no splits.
* Tokenizer metadata (name, class, SHA-256 of `tokenizer.json`, chat-template
  hash, vocab size, special-token IDs, transformers version) is written to
  `tokenizer_metadata.json`.

The full dataset can be regenerated from the code and the two tokenizer
directories. Because tokenizer versions and chat templates affect the rendered
prompt, the tokenizer fingerprints are part of the dataset definition.

## 5. Validation

The released dataset passes the following checks (24,000/24,000):

| Check | Result |
|---|---:|
| Samples | 24,000 |
| Unique sample IDs | 24,000 |
| Unique prompt SHA-256 hashes | 24,000 |
| Rendered context lengths re-verified | 24,000 |
| Errors (schema / answer / evidence) | 0 |
| P4 unit token lengths re-verified | 6,000 |
| P4 count × unit-length cells matching the frozen design | 70 / 70 |
| Partitions | 1 (`eval`) |
| P1 contexts below 16K / P2-P3 contexts below 8K | 0 / 0 |

The validator (`python -m llm_rtf.validate`) checks required fields, counts, the
single `eval` partition, unique IDs/hashes, probe-specific answer invariants, the
P4 grid and, with `--tokenizer-path`, re-tokenizes every prompt and every P4
unit. The full report is [reports/dataset_validation_report.json](reports/dataset_validation_report.json).

## 6. Scoring

All scorers are deterministic functions of `(sample, output, finish_reason)`.
No judge model is used. Scoring code lives in `src/llm_rtf/scoring.py`.

### P1 — `p1_exact`
Trim outer CR/LF only (spaces are significant). `exact_match = 1` iff the
remaining string equals `expected_answer`; otherwise 0. Report character error
rate (CER), `valid_output` (non-empty and at most `max(64, 8×len(expected))`
characters) and `completion` (0 if `finish_reason == "length"`).

### P2 — `p2_yes_no`
Strip outer whitespace, optional terminal `.`/`!` and matching quotes; accept
only `yes`/`no` case-insensitively. `exact_match` compares the normalized
answer to the expected `Yes`/`No`. Report `valid_answer`, `invalid_output`
(extra words such as "Yes, it is" are invalid even if semantically true) and
`completion`.

### P3 — `p3_retrieval`
Trim outer whitespace. `exact_match` is strict equality with
`expected_answer` (comma+space join for multi-target, order significant).
`retrieval_accuracy` equals exact match; `multi_target_accuracy` is per-target
accuracy after splitting on commas/whitespace, in order. Report CER,
`invalid_output` and `completion`.

### P4 — `p4_repetition`
Trim outer CR/LF. `exact_sequence_match` is strict equality with the
reconstructed expected output. `repetition_count_accuracy` counts complete
occurrences of the full unit (or correctly numbered lines for `delimited`),
capped at the requested count; multi-word units are counted as whole strings.
`format_validity` is 1 iff the output equals the expected answer for
`continuous`/`line_by_line`, or (for `delimited`) iff every non-empty line is
numbered; for the two non-delimited structures it therefore coincides with exact
sequence match. Report `completion` (0 on length cutoff) and
`repetition_error_rate = 1 − exact_sequence_match`.

In v2.0.0 both models produced `finish_reason="length"` on many P4 items — a
large share of responses over-run the requested repetition count (for example,
extra periods or spaces on every line) and are cut off only when the
`expected_output_tokens + 256` budget is exhausted. These are scored as they
stand: `completion_rate` is 69.08 % (Qwen2.5) and 74.80 % (Qwen3) overall, and
the truncation counts are shown per repetition count, unit length and cell. This
is a model-behaviour finding, not a skipped or excluded item: all 6,000 P4
responses per model are scored.

An `error` row (HTTP failure, timeout) is excluded from score aggregates but
kept in the raw results. A model error is never counted as an incorrect answer.

## 7. Evaluation protocol used for the published results

* Partition: **eval** only (the single partition of v2.0.0). All 24,000 items per
  model were sent; 0 skipped.
* Endpoint: local vLLM 0.29.0 OpenAI-compatible `/v1/chat/completions`, one
  independent container per model (127.0.0.1 only, Docker).
* Models: `Qwen/Qwen2.5-7B-Instruct` (BF16) and
  `Qwen/Qwen3-30B-A3B-Instruct-2507` (BF16).
* Chat messages: the dataset's `system_prompt` and `user_prompt`.
* Decoding: `temperature = 0.0`, `top_p = 1.0`, `seed = 20261222`.
* Completion budget: P1 128, P2 64, P3 128, and for P4 per item
  `expected_output_tokens + 256` (402 + 256 up to 103,892 + 256 = 104,148).
* Serving: both models were served with `max_model_len = 131,072`. Qwen2.5-7B-Instruct
  (TP=1, GPU 3) uses YaRN ×4 RoPE scaling
  (`original_max_position_embeddings=32768`, `rope_type=yarn`, `factor=4.0`,
  gpu_memory_utilization 0.60). Qwen3-30B-A3B-Instruct-2507 (TP=2, GPU 1,2) uses
  its native context window (gpu_memory_utilization 0.55). Both: max_num_seqs 64,
  max_num_batched_tokens 32768, bfloat16. The server also hosted an unrelated
  co-tenant process on the GPUs; it was not disturbed.
* Concurrency: 16 requests per model for P1, P2 and P3 (`--concurrency 16`), 32
  for the output-heavy P4 phase (`--concurrency 32`, `--timeout 14400`); both
  models were evaluated in parallel on separate GPUs.
* Eligibility: sent only if `context_length + completion budget ≤ max_model_len`.
  All 24,000 items per model fit (0 skipped, no prompt truncation).
* P4 prompt wording: the unit is shown as a bare standalone line (a v1 pilot that
  wrapped it in `<<< ... >>>` was discarded; v1's final wording was already fixed).
  The v2 P4 budget is per-item and always at least 256 tokens above the measured
  expected output; no P4 item is deliberately cut off by the budget.
* Raw outputs, finish reasons, token usage and latency are stored on the data
  server; score summaries and representative examples are public.

### 7.1 Direct API evaluation mode

The same runner (`python -m llm_rtf.evaluate` / `scripts/run_inference.py`) can
evaluate any OpenAI-compatible `/v1/chat/completions` API directly. This mode
keeps the protocol above unchanged and adds deployment-aware bookkeeping:

* **Endpoint and auth:** `--endpoint` accepts a base URL (with or without `/v1`)
  or a full chat-completions URL. `--api-key` or environment `LLM_RTF_API_KEY` /
  `OPENAI_API_KEY` is sent as `Authorization: Bearer`; the key is never written
  to result rows, manifests or summaries.
* **Reasoning switch:** `--reasoning-effort` (for example `none`) is sent as the
  OpenAI-style request field and recorded in the manifest and result rows.
  `--extra-body` merges a JSON object (for example vLLM
  `chat_template_kwargs`) without overriding core protocol fields (`model`,
  `messages`, `temperature`, `top_p`, `max_tokens`, `seed`, `stream`). Runs with
  different reasoning settings are separate configurations and are not directly
  comparable with the published non-reasoning protocol or with each other.
* **Adaptive P4 and limits without truncation:** `--max-context` bounds the
  prompt + generation window; `--max-output-tokens` is the model's maximum output
  tokens (for example 65,536). Under the default `--p4-budget-policy model_max`,
  P4 `max_tokens` is set to that model maximum (bounded by
  `max_context - context_length - p4_prompt_reserve_tokens`), and a P4 sample is
  tested only if
  `ceil(expected_output_tokens * p4_expected_token_scale) + p4_margin_tokens <= max_tokens`
  (defaults: scale 1.0, margin 256, reserve 512). P1-P3 keep their fixed budgets
  (128/64/128). Items exceeding context or output limits are skipped and counted
  (`skipped_by_context`, `skipped_by_output_cap`), never silently truncated;
  reported metrics use only the samples actually tested (`n`). Legitimate output
  is never shortened to fit. The legacy `--p4-budget-policy expected_plus_margin`
  restores the original `expected_output_tokens + 256` rule. Skipping is reported
  per probe and makes `full_probe_selected` false in the API summary.
* **Retries/errors:** transient HTTP 408/425/429/5xx and network/timeout errors
  are retried with exponential backoff; permanent 4xx responses are recorded once
  as `error` rows with status and body and excluded from score aggregates.
* **Provenance:** each run writes `{run_id}.manifest.json` beside its results:
  endpoint, requested model, response `model` and `system_fingerprint` values,
  decoding settings, reasoning effort, extra request body, optional
  `--serving-metadata` JSON (engine, TP, quantization, caching, ...), selection
  counts and hash, and coverage. `scripts/summarize_api_runs.py` groups manifests
  by `--run-label` (default: requested model) and reports per-probe metrics,
  coverage and deployment provenance without modifying the published
  `summary/summary.json`.

## 8. Limitations and responsible interpretation

* Results are for these two model/checkpoint/serving configurations only, on
  this prompt suite. They are not a general capability ranking and do not
  establish identical behaviour for base models, other quantizations or other
  chat templates.
* The suite is synthetic. Filler words are deliberately neutral; archive
  statements are short and controlled. Real-world documents have noisier
  structure.
* P1 rare targets are constrained to context-stable single-token units; results
  measure exact reproduction of those units, not arbitrary Unicode strings.
* P3 conditional prompts require selecting a record by station and batch (the
  batch condition is stated in the question). Multi-target prompts ask for two
  values in order.
* Qwen2.5-7B-Instruct is served with YaRN ×4 RoPE scaling to reach 131,072
  tokens; this is a serving-time context extension, not its native window. Results
  for that model above its native 32,768-token window depend on the YaRN
  configuration and may differ with other serving settings.
* The P4 grid is intentionally skewed toward cheap cells (50 × 10 is 66.8 % of all
  P4 items). Per-cell estimates for the 2-item cells have very wide uncertainty;
  headline P4 scores are dominated by the 50 × 10 cell. See §2.2.
* `finish_reason=length` is reported as non-completion. A response that runs out
  of budget is scored as it stands and is not excluded.
* No hidden state, logit, classifier or Reduction-DAG signal is released.
* The published site is a static snapshot on Swarm's public content-addressed
  storage (gateway-paid); availability depends on the public gateway and its
  retention policy. A Git copy carries the same aggregate data.
