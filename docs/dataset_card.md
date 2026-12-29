# Dataset Card — LLM-RTF Benchmark v2.0.0

## Summary

| | |
|---|---|
| Name | LLM-RTF Benchmark |
| Version | 2.0.0 |
| Size | 24,000 evaluation-only samples (4 probe families, 6,000 each) |
| Partition | one `eval` partition; **no train or validation split** |
| Format | JSONL, UTF-8, one record per line |
| Primary tokenizer | Qwen2.5-7B-Instruct (SHA-256 pinned) |
| Secondary tokenizer | Qwen3-30B-A3B-Instruct-2507 (audit only) |
| License | MIT (code, docs and benchmark prompts) |
| Storage | Heavy JSONL on the data server only; Git holds reports and examples |

## Intended use

Research on the behaviour of LLM inference systems: exact token reproduction in
long contexts, long-context decision making, retrieval fidelity and repetition
robustness. Every record is an evaluation item. The dataset is suitable for
deterministic output scoring and for analysis of probe-based inference-system
studies. It is **not** a general capability benchmark, a safety evaluation, or a
leaderboard.

## Out of scope

Reduction-DAG analysis, logit/embedding readouts, hidden-state analysis and
trained classifiers are deliberately excluded. No model is fine-tuned on this
dataset.

## Composition

| Probe | Count | Context lengths (tokens) |
|---|---:|---|
| P1 Rare Token | 6,000 | 16,384 (3,000) · 32,768 (3,000) |
| P2 Long-context Binary Decision | 6,000 | 8,192 (2,000) · 16,384 (2,000) · 32,768 (2,000) |
| P3 Long-context Retrieval | 6,000 | 8,192 (2,000) · 16,384 (2,000) · 32,768 (2,000) |
| P4 Repetition | 6,000 | short prompt (85–199 tokens); output pressure |
| **Total** | **24,000** | |

### P1 Rare Token
Targets are strings of rare Unicode letters, symbols, mixed characters or
identifier-like characters, built from context-stable single-token units. Target
lengths: 1, 2, 3, 4, 8 tokens. Context lengths: **16,384 / 32,768** (no context
below 16K). Target positions: start / middle / end (~10 %, 50 %, 90 %). Task
forms: exact reproduction, specified-string copy. Five prompt families.

### P2 Long-context Binary Decision
Six reasoning types: fact, condition, temporal, relation, multi-evidence, logic.
Evidence is placed at 10/30/50/70/90 % of the context. Distractor levels low,
medium, high add 0/4/12 neutral notes. Complexity single, cross, multi. Context
lengths: **8,192 / 16,384 / 32,768**. Answers are Yes/No and are balanced within
each context-length stratum (3,000/3,000).

### P3 Long-context Retrieval
Archive records of the form `Archive record: station=…; batch=…; code=….`
Retrieval forms single, multi (two targets, order-sensitive), conditional (select
by station and batch). Target types number, string, unique_id; requested lengths
2/4/6/8; 0/5/10/20 distractor records; positions 10/30/50/70/90 %; context lengths
**8,192 / 16,384 / 32,768**.

### P4 Repetition
Repeat a word, phrase or sentence exactly **50–1,000 times**. Repetition counts:
50, 100, 200, 400, 600, 800, 1,000. Unit token lengths: **10, 20, 30, 40, 50, 60,
70, 80, 90, 100**. Structures: continuous, line_by_line, delimited. Separators:
space, comma, newline, pipe. Expected outputs range from 402 to 103,892 tokens
(mean 2,447.8; total 14,686,947 across the 6,000 items).

The 7 × 10 grid is **deliberately non-uniform** so the full range is feasible to
evaluate: every one of the 70 count × unit-length cells has at least 2 items;
every repetition count has 200 items (50 has 4,800); every unit length has 100
items (10 has 5,100). The cheapest cell (50 × 10) has 4,008 items. Cells with
only 2 items are coverage cells, not precision measurements.

## Single evaluation partition

* v2.0.0 has **one partition, `eval`**. There is no `train.jsonl` or
  `validation.jsonl`; the `split` field is `"eval"` for every record.
* All items of a probe share one template phrase set (five families) and one
  semantic lexicon. There is no split-specific vocabulary because there are no
  splits to isolate.
* Records are not intended for supervised training. They are held-out-style
  evaluation items whose prompts and expected answers are published.

## Validation results

From the server-side validation report (full report in
[reports/dataset_validation_report.json](../reports/dataset_validation_report.json)):

* 24,000 samples, 24,000 unique `sample_id`s, 24,000 unique prompt SHA-256 hashes.
* 24,000/24,000 rendered context lengths re-verified with the primary Qwen2.5
  tokenizer; every P4 unit length re-verified too.
* 0 errors, 0 schema errors, 0 context-length errors, 0 answer errors.
* P4 grid: 70/70 count × unit-length cells match the frozen design; every count
  has 200 items (50: 4,800), every unit length has 100 (10: 5,100).
* One eval partition only.

## Files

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

Total uncompressed size is about 4.6 GB; the heavy JSONL files stay on the data
server (`/home/dzy/LLM-RTF-Benchmark/dataset_v2.0.0` on `10.49.1.20`). Git holds
code, small reports, the website and a few examples.

## Known limitations

* The P4 grid is intentionally skewed toward cheap cells (50 × 10 is 66.8 % of
  all P4 items); per-cell estimates for the 2-item cells have very wide
  uncertainty. Headline P4 scores are dominated by the 50 × 10 cell.
* Dataset `expected_output_tokens` is measured with the Qwen2.5 tokenizer (max
  103,892 at 1000 × 100). The current API experiment instead computes per-item
  P4 counts with the Gemma 4 tokenizer (`google/gemma-4-26B-A4B`, vocab 262,144;
  max 117,892) and adds a 1024-token margin (max budget 118,916), which fits the
  262,144-token window of both API deployments with 0 skipped. The earlier local
  baseline used the dataset counts + 256 under `max_model_len` 131,072.
* `finish_reason=length` is reported as non-completion; P4 outputs that run out of
  budget are scored as they stand. Exact-prefix length rows in the current API P4
  run were retested 5× at original budget + 2048 and the majority behaviour kept;
  all attempts are archived.
* Results describe the two API deployments under their recorded serving
  configurations; they are not a model-family ranking.
