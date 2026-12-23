# Dataset Card — LLM-RTF Benchmark v1.0.0

## Summary

| | |
|---|---|
| Name | LLM-RTF Benchmark |
| Version | 1.0.0 |
| Size | 20,000 samples (4 probe families) |
| Splits | 14,000 train · 3,000 validation · 3,000 test |
| Format | JSONL, UTF-8, one record per line |
| Primary tokenizer | Qwen2.5-7B-Instruct (SHA-256 pinned) |
| Secondary tokenizer | Qwen3-30B-A3B-Instruct-2507 (audit only) |
| License | MIT (code, docs and benchmark prompts) |
| Storage | Heavy JSONL on the data server only; Git holds reports and examples |

## Intended use

Research on the behaviour of LLM inference systems: exact token reproduction,
long-context decision making, retrieval fidelity and repetition robustness. The
dataset is suitable for deterministic output scoring and for training/analysis of
probe-based inference-system studies. It is **not** a general capability
benchmark, a safety evaluation, or a leaderboard.

## Out of scope for v1

Reduction-DAG analysis, logit/embedding readouts, hidden-state analysis and
trained classifiers are deliberately excluded.

## Composition

| Probe | Count | Train | Validation | Test |
|---|---:|---:|---:|---:|
| P1 Rare Token | 5,000 | 3,500 | 750 | 750 |
| P2 Long-context Binary Decision | 8,000 | 5,600 | 1,200 | 1,200 |
| P3 Long-context Retrieval | 4,000 | 2,800 | 600 | 600 |
| P4 Repetition | 3,000 | 2,100 | 450 | 450 |
| **Total** | **20,000** | **14,000** | **3,000** | **3,000** |

### P1 Rare Token
Targets are strings of rare Unicode letters, symbols, mixed characters or
identifier-like characters, built from context-stable single-token units. Target
lengths: 1, 2, 3, 4, 8 tokens. Context lengths: 128, 512, 2,048, 8,192. Target
positions: start / middle / end (~10 %, 50 %, 90 %). Task forms: exact
reproduction, specified-string copy. Two prompt families.

### P2 Long-context Binary Decision
Six reasoning types: fact, condition, temporal, relation, multi-evidence, logic.
Evidence is placed at 10/30/50/70/90 % of the context. Distractor levels low,
medium, high add 0/4/12 neutral notes. Complexity single, cross, multi. Context
lengths: 2,048 / 8,192 / 16,384 / 32,768 / 65,536. Answers are Yes/No and are
balanced within each context-length stratum of each split (≤1 imbalance where a
stratum has odd size).

### P3 Long-context Retrieval
Archive records of the form
`Archive record: station=…; batch=…; code=….` Retrieval forms single, multi
(two targets, order-sensitive), conditional (select by station and batch).
Target types number, string, unique_id; requested lengths 2/4/6/8; 0/5/10/20
distractor records; positions 10/30/50/70/90 %; context lengths 2,048–65,536.

### P4 Repetition
Repeat a word, phrase or sentence exactly 10, 50, 100 or 200 times. Unit lengths
requested 1/2/5/10/20 tokens. Structures: continuous, line_by_line, delimited.
Separators: space, comma, newline, pipe. Expected outputs range from 10 to 4,692
tokens. P4 prompts are short by design; pressure is in output fidelity.

## Splits and leakage control

* Split assignment is deterministic by probe index block (see `config.py`).
* Five lead-in wording templates per split for each probe; `template_id` encodes
  the split (`P{n}-{split}-F{slot}`), and no template id appears in two splits.
* Semantic lexicons are disjoint per split: station names, protocols, sectors,
  batch ranges (`B-100..119` train, `B-200..219` validation, `B-300..319` test)
  and P4 repetition words.
* `family_id` is unique to a split and used for family-isolation auditing.

## Validation results

From the server-side validation report:

* 20,000 samples, 20,000 unique `sample_id`s, 20,000 unique prompt SHA-256 hashes.
* 20,000/20,000 rendered context lengths re-verified with the primary tokenizer.
* 0 schema errors, 0 answer errors, 0 missing evidence blocks.
* 0 template families or template ids spanning splits.
* P2 answer balance: train 2,800/2,800; validation 601/599; test 601/599
  (imbalance occurs only in strata with odd cardinality).

## Provenance

Generated on 2026-12-22 from deterministic seeds (master seed 20261222) with the
two local Qwen tokenizers on the data server. File-level SHA-256 hashes and byte
counts are in `dataset_manifest.json`; tokenizer fingerprints and chat-template
hashes are in `tokenizer_metadata.json`.

## Known limitations

* Synthetic and controlled: filler is neutral, statements are short, record
  structure is regular.
* P1 targets are restricted to context-stable single-token units.
* P3 conditional questions state both station and batch; this is a filtering
  condition, not an inference over multiple candidate records.
* P4 expected outputs for the largest configurations are long (up to 4,692 tokens)
  and therefore sensitive to the output-token budget.
* Qwen2.5-7B-Instruct results do not cover 32K/64K P2/P3 prompts because its
  model window is 32,768 tokens and the output budget must fit too.

## Ethical and legal notes

All prompts are synthetic and contain no personal data. Models are public Qwen
checkpoints under Apache-2.0; their weights are not redistributed. The benchmark is
inspired by, but independent of, arXiv:2605.29979v1.
