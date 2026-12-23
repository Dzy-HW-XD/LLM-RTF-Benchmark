# Architecture

```
                       ┌─────────────────────────────────────────────┐
                       │           config.py (frozen design)         │
                       │  counts · splits · lengths · taxonomies     │
                       └────────────────────┬────────────────────────┘
                                            │
       ┌────────────────────────────────────▼────────────────────────────────────┐
       │                         tokenizers.py                                  │
       │  TokenizerSet: Qwen2.5 (primary) + Qwen3 (secondary audit)            │
       │  Filler: token-stable single-token words + newlines                   │
       └────────────────────────────────────┬────────────────────────────────────┘
                                            │
       ┌────────────────────────────────────▼────────────────────────────────────┐
       │                         generate.py                                    │
       │  Generator.p1/p2/p3/p4 → Built → sample() → JSON row                   │
       │  SHA-256-seeded RNG · exact length solver · evidence positioning       │
       └───────────────┬─────────────────────────────────────┬──────────────────┘
                       │                                     │
       ┌───────────────▼──────────────┐      ┌───────────────▼──────────────────┐
       │ scripts/generate_dataset.py  │      │ scripts/run_inference.py         │
       │ multiprocessing 24 workers   │      │ vLLM /v1/chat/completions        │
       │ split JSONL + manifest       │      │ raw outputs + finish + usage     │
       └───────────────┬──────────────┘      └───────────────┬──────────────────┘
                       │                                     │
       ┌───────────────▼──────────────┐      ┌───────────────▼──────────────────┐
       │ validate.py                  │      │ scoring.py                       │
       │ schema · counts · lengths    │      │ p1_exact · p2_yes_no             │
       │ isolation · hashes           │      │ p3_retrieval · p4_repetition     │
       └───────────────┬──────────────┘      └───────────────┬──────────────────┘
                       │                                     │
                       └─────────────────┬───────────────────┘
                                         │
                       ┌─────────────────▼───────────────────┐
                       │ reports/ (light, committed)         │
                       │ summary.json · validation report    │
                       │ examples.json · publication.json    │
                       └─────────────────┬───────────────────┘
                                         │
                       ┌─────────────────▼───────────────────┐
                       │ site/ (static, no build step)       │
                       │ index.html · styles.css · app.js    │
                       │ data/summary.json · data/examples   │
                       └─────────────────────────────────────┘
```

## Modules

### `config.py`
Single source of truth for sample counts, split sizes, per-probe length
schedules and taxonomy lists. `DATASET_VERSION = "1.0.0"`. Any change to these
constants requires a new dataset version.

### `tokenizers.py`
* `TokenizerSet(paths)` loads both local Qwen tokenizers with
  `trust_remote_code=False, use_fast=True`, records vocab size, tokenizer class,
  SHA-256 of `tokenizer.json`, chat-template hash and special-token IDs.
* `render(name, system, user)` returns the chat-template string; `count()` uses
  `add_special_tokens=False`.
* `Filler(tokset)` validates a 131,072-token base sequence of one-token ASCII
  words and newlines. `tokens(n, seed)` returns a slice that never begins or ends
  with a newline, so blocks can be joined without token merges.

### `generate.py`
`Generator` is pure deterministic: `sample(probe, index)` depends only on
`(dataset_version, master_seed, probe, index)`. Helpers:

* `_build_with_blocks(system, segments, total_len, desired_frac, seed, anchor)`
  builds `system + lead + filler + block0 + filler + ... + tail`, solves for the
  exact rendered token count, then moves filler between the first and last slots
  until the anchor starts at the desired fraction of the prompt.
* `_exact_span_tokens` finds whole tokens decoding to an evidence block (often
  including a trailing newline merged into the final punctuation token).
* P1 uses a pool of single-token rare Unicode/symbol units to build targets of
  exactly 1/2/3/4/8 tokens that are token-aligned in context.
* P2 builds six reasoning templates with Yes/No balanced within each
  context-length stratum; `cross` and `multi` place evidence in two blocks.
* P3 builds archive records with single/multi/conditional retrieval and
  0/5/10/20 distractors.
* P4 builds the unit and expected output by concatenation; a unique request
  reference guarantees distinct prompts.

### `validate.py`
Independent re-read of the JSONL files. Checks required fields, counts, split
schedule, unique IDs/hashes, template and family isolation, probe-specific answer
invariants and (optionally) re-tokenizes every prompt. Returns a JSON report;
`--fail-on-error` exits non-zero on any finding.

### `scoring.py`
Four pure scorers plus a CLI. See [SPECIFICATION.md](../SPECIFICATION.md) for
exact definitions. No network access, no judge model.

### `evaluate.py`
OpenAI-compatible chat-completions client. It sends `system_prompt` and
`user_prompt` as chat messages, records raw output, finish reason, usage and
latency, applies `scoring.score_sample`, and supports resuming by `sample_id`.
Eligibility is `context_length + max_tokens <= max_context`; prompts are never
truncated. `scripts/run_inference.py` is the equivalent runner used for the
published server results.

## Reproducibility contract

1. Same dataset version + same tokenizer files + same code → identical JSONL
   records (SHA-256 manifest pins the output).
2. Same prompt + same serving configuration (model, dtype, max_model_len,
   decoding) → the published scores should be reproducible within nondeterminism
   of the serving stack; greedy decoding is used.
3. Every published metric can be recomputed from raw results on the server by
   `scripts/summarize_runs.py`.

## Publication

The static site is uploaded to Swarm as a USTAR tar collection via
`POST https://api.gateway.ethswarm.org/bzz` with `Swarm-Collection: true` and
`Swarm-Index-Document: index.html`, then retrieved through `https://bzz.limo/bzz/<reference>/`.
The reference and upload date are recorded in `reports/publication.json`.
