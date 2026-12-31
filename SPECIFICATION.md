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

In the current API evaluation both deployments produced `finish_reason="length"`
on P4 items — most often because the model keeps repeating past the requested
count (for example, extra periods or spaces on every line) and hits the output
budget. After the prefix-truncation retest policy described in §7, 207 of 6,000
responses for qwen3.8-27b and 698 of 6,000 for qwen3.8-27b-1 end with
`finish_reason="length"`; completion rates are 96.55 % and 88.37 %. All 6,000 P4
responses per model are scored as they stand, and truncation counts are shown per
repetition count, unit length and cell. This is a model-behaviour finding, not a
skipped or excluded item: 0 items were skipped.

An `error` row (HTTP failure, timeout) is excluded from score aggregates but
kept in the raw results. A model error is never counted as an incorrect answer.

## 7. Evaluation protocol used for the published results

The numbers on the website, in `reports/evaluation_summary.json` and in the
READMEs are the current API evaluation. An earlier local vLLM 0.29.0 baseline
(Qwen2.5-7B-Instruct and Qwen3-30B-A3B-Instruct-2507, dataset Qwen2.5 counts +
256) was replaced on the website and is archived separately.

* Partition: **eval** only (the single partition of v2.0.0). All 24,000 items per
  deployment were sent; 0 skipped, 0 errors, 0 missing.
* Endpoint: LiteLLM 1.114.2 gateway `http://10.130.15.29:9862/v1`
  (OpenAI-compatible `/v1/chat/completions`) forwarding to upstream vLLM. The API
  key is sent only in the `Authorization: Bearer` header and never stored.
* Deployments:
  * `qwen3.8-27b`: upstream `Qwen4-35B-A3B-FP8` at `http://10.49.1.20:9863/v1`
    (vLLM, TP=4 with expert parallel, `max_model_len` 262,144,
    `max_num_seqs` 16, FP8 KV cache, MTP speculative decoding with 1 token,
    reasoning parser `qwen4`);
    `system_fingerprint=vllm-0.1.dev1+gd74d199d2-tp4-ep-79a7a709`.
  * `qwen3.8-27b-1`: separate backend `http://10.130.15.30:8002/v1`, vLLM
    0.35.0, `max_model_len` 262,144;
    `system_fingerprint=vllm-0.35.0-44322302`; underlying Qwen3.8-27B.
* Chat messages: the dataset's `system_prompt` and `user_prompt`.
* Decoding: `temperature = 0.0`, `top_p = 1.0`, `seed = 20261222`,
  `reasoning_effort = "none"`, `stream = false`.
* Completion budget: P1 128, P2 64, P3 128. P4 uses per item
  `expected_output_tokens + 1024`, where the expected counts are computed with
  the Gemma 4 tokenizer `google/gemma-4-26B-A4B` (vocab 262,144) and supplied via
  `--p4-expected-tokens-file` (min/median/max 250/640/117,892; maximum budget
  118,916). Dataset `metadata.expected_output_tokens` remains the Qwen2.5 count
  (max 103,892). The earlier `+256` P4 snapshot is archived separately.
* Serving limits: `--max-context 262144` and `--max-output-tokens 262144`; the
  model maximum is the eligibility/safety ceiling. Every P4 item fits
  (max budget 118,916 ≤ 262,144); all 6,000 P4 items per deployment were tested.
* Prefix-truncation policy: P4 rows whose output ends at `finish_reason="length"`
  while being a non-empty exact prefix of the golden answer were retested 5 times
  at the same prompt with `max_tokens = original max_tokens + 2048`
  (`scripts/retest_p4_prefix_truncations.py`). Each attempt is classified
  (`exact`, `prefix_truncated`, `overrun_truncated`, `length_other`,
  `refusal_or_zero`, `stop_other`, `error`); the most frequent behaviour category
  is selected (ties: mean count accuracy, exact rate, earliest attempt), and the
  representative attempt is included in the metrics. All 5 attempts and the
  original rows are archived. Candidates and selected categories:
  `qwen3.8-27b` 21 candidates → 15 `refusal_or_zero`, 6 `overrun_truncated`;
  `qwen3.8-27b-1` 126 candidates → 39 `exact`, 69 `overrun_truncated`,
  6 `stop_other`, 12 `prefix_truncated`.
* Runner-side prefix rescue: online evaluation also supports automatic
  prefix-aware budget escalation (`--p4-rescue-max-retries`, default 2) and a
  standalone `scripts/rescue_p4_prefix_truncations.py`; non-prefix length
  failures are not retried.
* Concurrency: 16 per probe/deployment; per-request timeout 14,400 s; transient
  HTTP 408/425/429/5xx and network errors retried up to 3 times with exponential
  backoff; permanent 4xx errors recorded once. All 48,000 scored responses are
  present.
* P4 prompt wording: the unit is shown as a bare standalone line (v1 delimiter
  wording was corrected before release); no P4 item is deliberately cut off by a
  global output cap.
* Raw outputs, finish reasons, token usage, latency, response model/fingerprint,
  manifests and retest audit files are stored on the data server; score summaries
  and representative examples are public.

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
* **P4 budget and limits without truncation:** `--max-context` bounds the prompt +
  generation window; `--max-output-tokens` is the model's maximum output tokens.
  Under the default `--p4-budget-policy expected_plus_margin`, P4 uses
  `max_tokens = expected_output_tokens + 1024` per item (`--p4-margin-tokens`,
  default 1024; the earlier local baseline used 256). `--p4-expected-tokens-file`
  supplies per-sample expected counts and tokenizer metadata (for current runs,
  Gemma 4 counts replacing dataset Qwen2.5 metadata). P1-P3 keep their fixed
  budgets (128/64/128). Items whose budget exceeds context or output limits are
  skipped and counted (`skipped_by_context`, `skipped_by_output_cap`), never
  silently truncated; reported metrics use only the samples actually tested
  (`n`). An optional adaptive policy, `--p4-budget-policy model_max`, sets P4
  `max_tokens` to the model maximum (bounded by
  `max_context - context_length - reserve`) and tests only samples with
  `ceil(expected_output_tokens * p4_expected_token_scale) + p4_margin_tokens <= max_tokens`
  (reserve default 512). Skipping is reported per probe and makes
  `full_probe_selected` false in the API summary.
* **Prefix-aware rescue:** if a P4 response stops at `finish_reason="length"` and
  its output is a non-empty exact prefix of the golden answer, the runner retries
  with an escalated budget derived from tokens-per-character progress
  (`--p4-rescue-max-retries`, default 2; 0 disables). Original attempt output,
  usage and scores are kept under `rescue.history`; non-prefix length failures are
  never auto-retried. Post-hoc scripts `rescue_p4_prefix_truncations.py` and
  `retest_p4_prefix_truncations.py` provide single-shot rescue and 5× majority
  retesting with all attempts archived.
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

## 7.2 Additive P2/P3 Hard & Challenge pilot (v2.0.0-compatible)

The original v2.0.0 P2/P3 items, `p2_yes_no` / `p3_retrieval` scorers and the
v2.0.0 evaluation results remain unchanged. A separate additive pilot lives
under `dataset_hard_v1/` with its own version labels:

| Variant | Probe | Samples | Counterfactual pairs | Task types |
|---|---|---:|---:|---|
| `P2-Hard-v1` | P2 | 200 | 100 | conflicting evidence, multi-hop condition, temporal state |
| `P2-Challenge-v1` | P2 | 200 | 100 | rule precedence (general rule / exception / restriction) |
| `P3-Hard-v1` | P3 | 200 | 100 | cross-record join (2–5 hops + decoy chain), near duplicates, multi-target (2–8) |
| `P3-Challenge-v1` | P3 | 200 | 100 | conditional versioned retrieval (highest active revision) |

* **Schema:** same top-level fields as v2.0.0; `probe_type` is P2/P3, scorer is
  `p2_yes_no` / `p3_retrieval`, answers keep the strict Yes/No and exact-string
  format. `dataset_version` is the variant label; `split="eval"` is retained for
  pipeline compatibility; `metadata.pilot=true` identifies the pilot.
* **Structured ground truth:** each row stores `metadata.ground_truth =
  {answer, spec, key_facts}` from the structured data used to render the prompt;
  `metadata.records`, `metadata.question`, `metadata.evidence_blocks` preserve
  the rendered evidence for independent verification.
* **Counterfactual pairs:** every variant has 100 pairs. Both members share
  `pair_id` and split; exactly one key fact in `key_facts` and one record (or
  the question) differ, and `original_answer` / `counterfactual_answer` differ.
  Pair Accuracy = number of pairs where both members are strictly correct /
  total complete pairs.
* **P2-Hard-v1:** Yes/No 100/100; distractor notes 0/4/8/12 (50 each); contexts
  8,192/16,384/32,768; 5-record conflicting evidence, 3-rule multi-hop chain
  with shuffled order, or 4–6 dated state transitions.
* **P2-Challenge-v1:** three-level rule precedence with shuffled rule order; the
  prompt explicitly states Restriction > Exception > General Rule, the application
  order, and that a node is deployable exactly when no rule rejects it;
  counterfactual flips only the security-failure fact.
* **P3-Hard-v1:** cross-record join chains of depth 2–5 with a similar-but-wrong
  decoy chain (near-duplicate station name and different refs); near-duplicate
  records differing only in station/batch/revision/code; multi-target retrieval
  for 2–8 stations in fixed output order. Prompts explicitly require output with
  letters and digits only, no punctuation, quotes, Markdown or other symbols
  (multi-target permits only the comma-and-space separator).
* **P3-Challenge-v1:** 3 versions per station/batch with `active` / `withdrawn`
  statuses; answer is the highest-revision active code; counterfactual changes
  only that code; the prompt explicitly requires letters/digits only with no
  punctuation, quotes, Markdown or other symbols.
* **Evaluation:** `llm_rtf.evaluate` / `scripts/run_inference.py` accept
  `--variant <label>` to select the variant directory/version. `--sample-n`
  selection is pair-safe for paired datasets. `scripts/evaluate_hard.py` reports
  strict exact match plus difficulty/type-wise accuracy, Yes/No balance,
  counterfactual Pair Accuracy, evidence-position sensitivity, P3 per-target /
  join / near-duplicate / multi-target / versioned accuracy and metadata
  summaries. `llm_rtf.hard_validate` performs independent programmatic
  ground-truth recomputation and pair checks; `reports/hard_validation_report.json`
  and `reports/hard_quality_report.json` record the pilot quality results.
* **Pilot model results (full 200 samples/variant/model, 0 errors):** strict exact /
  counterfactual Pair Accuracy: `P2-Hard-v1` qwen3.8-27b 67.5% / 35.0%,
  qwen3.8-27b-1 85.5% / 72.0%; `P2-Challenge-v1` 98.5% / 97.0% vs 90.0% / 80.0% (unambiguous rules, eligibility, and one-word output format in prompt);
  `P3-Hard-v1` 94.0% / 92.0% vs 99.0% / 99.0%; `P3-Challenge-v1` 92.0% / 84.0%
  vs 99.5% / 99.0% (explicit no-symbol output requirement). Full analysis in
  `docs/hard_pilot_results.md` and `reports/hard_pilot_analysis.json`.

## 7.3 Additive P2/P3 Hard & Challenge v2 pilot

A second additive pilot lives under `dataset_hard_v2/` (800 samples = 400
counterfactual pairs), separate from `dataset_v2.0.0` and `dataset_hard_v1`.
It was created after the v2.0.0 P2/P3 format clarification showed near-ceiling
scores; difficulty is structural and every prompt states its output format
explicitly.

| Variant | Probe | Samples | Pairs | Task types |
|---|---|---:|---:|---|
| `P2-Hard-v2` | P2 | 200 | 100 | multi-entity chain, conflicting revisions, temporal overlap |
| `P2-Challenge-v2` | P2 | 200 | 100 | rule precedence with security failure and deployment freeze |
| `P3-Hard-v2` | P3 | 200 | 100 | deep alias join (5 hops + decoy chain), versioned conflict, multi-target 5–8 |
| `P3-Challenge-v2` | P3 | 200 | 100 | reverse versioned lookup (station holding a code at its highest active revision) |

* Same schema and strict scorers as v2.0.0; `split="eval"`, `metadata.pilot=true`.
* Explicit format instructions in every prompt: P2 single-word Yes/No; P3
  exact code with no trailing period/quotes/Markdown/extra text; multi-target
  comma+space only; reverse station name only.
* Every pair changes exactly one key fact and the expected answer; 800/800
  independent ground-truth recomputation passes, 400/400 pair checks pass.
* Model results (200 samples/variant/model, 0 errors): strict exact / Pair
  Accuracy — `P2-Hard-v2` qwen3.8-27b 81.0% / 62.0%, qwen3.8-27b-1 89.5% / 79.0%;
  `P2-Challenge-v2` 99.5% / 99.0% vs 91.0% / 82.0%; `P3-Hard-v2` 78.0% / 72.0%
  vs 98.0% / 97.0%; `P3-Challenge-v2` 65.0% / 43.0% vs 84.5% / 70.0%. See
  `docs/hard_v2_p2_p3.md`, `docs/hard_v2_pilot_results.md` and
  `reports/hard_v2_pilot_analysis.json`.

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
