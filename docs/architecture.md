# Architecture

```
                       ┌─────────────────────────────────────────────┐
                       │           config.py (frozen design)         │
                       │  counts · eval partition · lengths · grid   │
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
       │  SHA-256-seeded RNG · exact length solver · P4 count×length schedule  │
       └───────────────┬─────────────────────────────────────┬──────────────────┘
                       │                                     │
       ┌───────────────▼──────────────┐      ┌───────────────▼──────────────────┐
       │ scripts/generate_dataset.py  │      │ scripts/run_inference.py         │
       │ multiprocessing 24 workers   │      │ vLLM /v1/chat/completions        │
       │ eval JSONL + manifest        │      │ raw outputs + finish + usage     │
       └───────────────┬──────────────┘      └───────────────┬──────────────────┘
                       │                                     │
       ┌───────────────▼──────────────┐      ┌───────────────▼──────────────────┐
       │ validate.py                  │      │ scoring.py                       │
       │ schema · counts · lengths    │      │ p1_exact · p2_yes_no             │
       │ P4 grid · hashes             │      │ p3_retrieval · p4_repetition     │
       └───────────────┬──────────────┘      └───────────────┬──────────────────┘
                       │                                     │
                       └─────────────────┬───────────────────┘
                                         │
                       ┌─────────────────▼───────────────────┐
                       │ reports/ (light, committed)         │
                       │ summary.json · validation report    │
                       │ examples.json · walkthrough.json    │
                       │ publication.json                    │
                       └─────────────────┬───────────────────┘
                                         │
                       ┌─────────────────▼───────────────────┐
                       │ site/ (static, no build step)       │
                       │ index.html · styles.css · app.js    │
                       │ data/summary.json · data/examples   │
                       │ data/walkthrough.json               │
                       └─────────────────────────────────────┘
```

## Modules

### `config.py`
Single source of truth for sample counts, the single `eval` partition, per-probe
length schedules, the P4 count × unit-length grid and taxonomy lists.
`DATASET_VERSION = "2.0.0"`. There is no split schedule. Any change to these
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

* `lengths_for(probe)` returns the single eval partition's context-length
  schedule: P1 16,384 / 32,768; P2/P3 8,192 / 16,384 / 32,768 (2,000 each).
* `p4_grid_counts()` exposes the frozen 70-cell count × unit-length allocation.
  `Generator.__init__` expands it into a fixed-seed shuffled schedule, so
  `p4(index)` reads `(count, unit_len)` from the schedule instead of modular
  arithmetic.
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
  reference guarantees distinct prompts. Unit token lengths 10–100 are searched
  with the primary tokenizer and verified.

All probes use one shared lexicon and five template families (`P{n}-F{slot}`)
because there is only one partition.

### `validate.py`
Independent re-read of the JSONL files. Checks required fields, counts, the single
`eval` partition, unique IDs/hashes, probe-specific answer invariants, the P4
grid and (optionally) re-tokenizes every prompt and every P4 unit. Returns a JSON
report; `--fail-on-error` exits non-zero on any finding.

### `scoring.py`
Four pure scorers plus a CLI. See [SPECIFICATION.md](../SPECIFICATION.md) for
exact definitions. No network access, no judge model.

### `evaluate.py`
OpenAI-compatible chat-completions client. It sends `system_prompt` and
`user_prompt` as chat messages, records raw output, finish reason, usage and
latency, applies `scoring.score_sample`, and supports resuming by `sample_id`.
Eligibility is `context_length + completion budget <= max_context`; prompts are
never truncated. P4 uses a per-item budget of `expected_output_tokens + 256`.
`scripts/run_inference.py` is the equivalent runner used for the published server
results and stores the metadata and per-request `max_tokens` with each row.

## Reproducibility contract

1. Same dataset version + same tokenizer files + same code → identical JSONL
   records (SHA-256 manifest pins the output).
2. Same prompt + same serving configuration (model, dtype, max_model_len,
   decoding) → the published scores should be reproducible within nondeterminism
   of the serving stack; greedy decoding is used.
3. Every published metric can be recomputed from raw results on the server by
   `scripts/summarize_runs.py`.

## Bilingual front-end

The static site is English by default with a complete Simplified Chinese locale:

* `site/i18n.js` holds two flat dictionaries (`en`, `zh`) of 209 keys each. They
  cover all static copy, navigation, probe cards, dataset annotations, results
  labels, P4-by-count filters and table headers, chart tooltips, example captions
  and enum values. Placeholders (`{n}`, `{value}`, `{model}` …) are identical
  across languages.
* `site/index.html` keeps English text as the fallback and marks each node with
  `data-i18n` / `data-i18n-html` / `data-i18n-aria`. `site/app.js` swaps text on
  load and on toggle, then re-renders the dynamic scorecards, charts, P4 table and
  examples from the loaded JSON (no page reload, no re-fetch).
* The header button (`中文` ↔ `EN`) is keyboard-focusable and has an accessible
  label. The chosen language is persisted in `localStorage` (`llm-rtf-lang`) and
  mirrored to `?lang=en|zh` with `history.replaceState`, so a URL can be shared
  in a specific language. First visit follows `navigator.language`.
* Dataset content — prompts, target strings, evidence, questions, expected
  answers — is **not translated**. It stays exactly as the models saw it, and
  the Examples section says so in both languages. Only the surrounding interface
  is localized.
* P4 results are shown two ways: a line chart of exact-sequence accuracy by
  repetition count (all unit lengths), and a filterable table with independent
  "repetition count" and "unit token length" selectors. The table aggregates the
  frozen 70 count × unit-length cells for both models under the chosen filter,
  showing n, exact sequence %, count accuracy %, format validity %, completion %,
  mean output tokens, mean expected tokens, mean latency and truncated count.
* Chinese typography uses a CJK serif stack for display headings and relaxed
  line-height; mobile (390 px) was checked for horizontal overflow.

Tests in `tests/test_site_i18n.py` verify dictionary key parity, placeholder
parity, that every static `data-i18n*` key exists, that the toggle and script
tag are present, that example payloads carry the P4 unit token length, and that
the P4-by-count UI hooks exist.

## Publication

The static site is uploaded to Swarm as a USTAR tar collection via
`POST https://api.gateway.ethswarm.org/bzz` with `Swarm-Collection: true` and
`Swarm-Index-Document: index.html`, then retrieved through `https://bzz.limo/bzz/<reference>/`.
The reference and upload date are recorded in `reports/publication.json`.

