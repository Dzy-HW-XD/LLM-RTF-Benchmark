# LLM-RTF Benchmark — Specification v1.0.0

## 1. Purpose and scope

LLM-RTF is a reproducible prompt-probe suite for studying the behaviour of
large-language-model inference systems at four operationally important edges:

1. **P1 — Rare Token.** Exact reproduction of unusual character/token strings.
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

Version 1 deliberately excludes Reduction DAG analysis, logit/embedding
readouts, hidden-state analysis and trained classifiers. It provides the input
data and deterministic output scoring only.

## 2. Dataset at a glance

| Probe | Full name | Train | Validation | Test | Total |
|---|---|---:|---:|---:|---:|
| P1 | Rare Token | 3,500 | 750 | 750 | **5,000** |
| P2 | Long-context Binary Decision | 5,600 | 1,200 | 1,200 | **8,000** |
| P3 | Long-context Retrieval | 2,800 | 600 | 600 | **4,000** |
| P4 | Repetition | 2,100 | 450 | 450 | **3,000** |
| | **Total** | **14,000** | **3,000** | **3,000** | **20,000** |

Every row is a JSON object stored as one line of JSONL. Files are laid out as:

```
dataset_v1.0.0/
  P1_Rare_Token/{train,validation,test}.jsonl
  P2_Binary_Decision/{train,validation,test}.jsonl
  P3_Long_Context_Retrieval/{train,validation,test}.jsonl
  P4_Repetition/{train,validation,test}.jsonl
  dataset_manifest.json        per-file SHA-256 and byte counts
  dataset_metadata.json        design metadata
  tokenizer_metadata.json      tokenizer and chat-template fingerprints
  validation_report.json       integrity report
```

The heavy JSONL files (~4.2 GB uncompressed) live only on the data server
(`/home/dzy/LLM-RTF-Benchmark/dataset_v1.0.0` on `10.49.1.20`). The Git
repository, website and reports contain code, aggregate summaries and a few
examples — never the full dataset.

## 3. Record schema

Required top-level fields (identical across probes):

| Field | Type | Meaning |
|---|---|---|
| `sample_id` | string | `RTF-P{probe}-{index:05d}`, globally unique |
| `probe_type` | `"P1"`–`"P4"` | Probe family |
| `split` | string | `train` / `validation` / `test` |
| `template_id` | string | Template-family identifier (e.g. `P2-test-F3`) |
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
| `dataset_version` | string | `1.0.0` |
| `scorer` | string | `p1_exact`, `p2_yes_no`, `p3_retrieval`, `p4_repetition` |
| `metadata` | object | Probe-specific annotations described below |

### 3.1 Token counting convention

`context_length` is the number of tokens in the **complete rendered prompt**
produced by `tokenizer.apply_chat_template(messages, tokenize=False,
add_generation_prompt=True)` for Qwen2.5-7B-Instruct, encoded with
`add_special_tokens=False`. This includes the system header, user message and
the assistant generation prefix. It is not the length of the raw text and not
an estimate. The validator re-renders and re-tokenizes every record.

At evaluation time the client sends `system_prompt` and `user_prompt` as two
chat messages to the OpenAI-compatible server. The served model's chat template
must reproduce the same prompt. Prompt + `max_tokens` must fit inside the
served `max_model_len`; the client never truncates a prompt.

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
scheduled at approximately 10 %, 50 % and 90 % of the rendered prompt.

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
The answer is balanced within each context-length stratum of each split
(≤1 imbalance only where a stratum has odd cardinality).

Lengths: 2,048 (1,000), 8,192 (1,500), 16,384 (1,500), 32,768 (2,000),
65,536 (2,000).

### 3.4 P3 metadata

`retrieval_form` (`single`, `multi`, `conditional`), `target_type` (`number`,
`string`, `unique_id`), `target_length_requested` (2/4/6/8), `n_distractors`
(0/5/10/20), `evidence_position_pct`, `target_token_start`,
`target_token_end`, `target_record`, `target_records`, `target_span_text`,
`expected_values`, `question`, `template_family`, `semantic_scenario`,
`seed`, `filler_tokens`, `rendered_prompt_sha256`, `answer_token_ids`.

`expected_answer` is the single value, or the two values in the order asked,
joined by `", "`. Values are unique within a sample.

Lengths: 2,048 (800), 8,192 (800), 16,384 (800), 32,768 (800), 65,536 (800).

### 3.5 P4 metadata

`repetition_count` (10/50/100/200), `unit_type` (`word`, `phrase`, `sentence`),
`unit_token_length` (1/2/5/10/20 requested), `unit_char_length`, `separator`
(`space`/`comma`/`newline`/`pipe`), `separator_text`, `structure`
(`continuous`, `line_by_line`, `delimited`), `unit`, `expected_output_chars`,
`expected_output_tokens`, `expected_output_sha256`, `template_family`,
`semantic_scenario`, `seed`, `prompt_tokens`, `rendered_prompt_sha256`.

The unit is presented as a bare standalone line between the instruction and the
closing line (no delimiter markers). The expected answer is fully determined by
`(unit, count, structure, separator_text)`: the bare unit repeated according to
the declared structure.

* `continuous`: `separator_text.join([unit] * count)`
* `line_by_line`: `"\n".join([unit] * count)`
* `delimited`: `"\n".join(f"{i+1}. {unit}" for i in range(count))`

P4 prompts include a unique request reference so every prompt hash is unique.
P4 prompts are short; the pressure is in the output (up to 4,692 expected
tokens for the largest configuration).

## 4. Generation and reproducibility

* Master seed: `20261222`; per-sample RNG derived by SHA-256 of
  `dataset_version|master_seed|probe|index|salt`.
* Deterministic split assignment: indices are assigned train, validation and
  test blocks per probe; the counts are in `llm_rtf.config`.
* Context lengths: filler is built from tokenizer-verified single-token ASCII
  words and newlines. A length solver iteratively adds/removes filler until the
  full rendered prompt has exactly the requested token count. Evidence position
  is then moved by redistributing filler between the first and last slots.
* Template families: five wording templates per split for each probe family;
  `template_id` = `P{n}-{split}-F{slot}`. Template IDs never occur in another
  split.
* Semantic lexicons: station names, protocols, sectors, batch IDs and
  repetition words are disjoint across splits. `family_id` covers the
  split-specific template + semantic scenario namespace.
* Tokenizer metadata (name, class, SHA-256 of `tokenizer.json`, chat-template
  hash, vocab size, special-token IDs, transformers version) is written to
  `tokenizer_metadata.json`.

The full dataset can be regenerated from the code and the two tokenizer
directories. Because tokenizer versions and chat templates affect the rendered
prompt, the tokenizer fingerprints are part of the dataset definition.

## 5. Validation

The released dataset passes the following checks (20,000/20,000):

| Check | Result |
|---|---:|
| Samples | 20,000 |
| Unique sample IDs | 20,000 |
| Unique prompt SHA-256 hashes | 20,000 |
| Rendered context lengths re-verified | 20,000 |
| Schema/answer/evidence errors | 0 |
| Template families spanning splits | 0 |
| Template IDs spanning splits | 0 |
| P2 answer imbalance within length strata | 0 (≤1) |

The validator (`python -m llm_rtf.validate`) checks required fields, counts,
split schedule, unique IDs/hashes, family/template isolation, probe-specific
answer invariants and, with `--tokenizer-path`, re-tokenizes every prompt.
The server-side report additionally checks P3 target values, P4 reconstruction,
and P1 target-token decoding.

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
Report `format_validity`, `completion` (0 on length cutoff) and
`repetition_error_rate = 1 − exact_sequence_match`.

An `error` row (HTTP failure, timeout) is excluded from score aggregates but
kept in the raw results. A model error is never counted as an incorrect answer.

## 7. Evaluation protocol used for the published results

* Split: **test** only. No training or validation sample is sent to a model.
* Endpoint: local vLLM 0.29.0 OpenAI-compatible `/v1/chat/completions`, one
  independent container per model (127.0.0.1 only, Docker).
* Models: `Qwen/Qwen2.5-7B-Instruct` (BF16) and
  `Qwen/Qwen3-30B-A3B-Instruct-2507` (BF16).
* Chat messages: the dataset's `system_prompt` and `user_prompt`.
* Decoding: `temperature = 0.0`, `top_p = 1.0`, `seed = 20261222`,
  `max_tokens`: P1 128, P2 64, P3 128, P4 6,144.
* Eligibility: sent only if `context_length + max_tokens ≤ max_model_len`.
  Otherwise the sample is reported as skipped; prompts are never truncated.
  Qwen2.5-7B-Instruct has a 32,768-token model window and was evaluated on
  2K/8K/16K P2 and P3 strata plus all P1/P4 items; 32K and 64K P2/P3 items were
  skipped for that model. Qwen3-30B-A3B-Instruct-2507 was served with a
  81,920-token window, so all 65,536-token prompts plus output budget fit and
  the complete P2/P3/P4/P1 test sets were evaluated.
* P4 prompt wording and output budget: the unit is shown as a bare standalone
  line (the first pilot wording wrapped it in `<<< ... >>>`, which models copied
  verbatim; that pilot pass was discarded). The final P4 runs used
  `max_tokens=6144`, enough for the longest expected output (4,692 tokens).
  See `docs/evaluation_protocol.md` for the full audit trail.
* Raw outputs, finish reasons, token usage and latency are stored on the data
  server; score summaries and representative examples are public.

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
* Qwen2.5 results deliberately vary in coverage by probe/length because of its
  native window; comparisons across models must account for the reported `n`
  and context lengths.
* No hidden state, logit, classifier or Reduction-DAG signal is released in
  v1.0.0.
* The published site is a static snapshot on Swarm's public content-addressed
  storage (gateway-paid); availability depends on the public gateway and its
  retention policy. A Git copy carries the same aggregate data.
