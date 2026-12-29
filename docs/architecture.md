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
OpenAI-compatible chat-completions client for both local vLLM and remote APIs.
It normalizes the endpoint, sends an optional `Authorization: Bearer` key (never
persisted), supports `--reasoning-effort`, `--extra-body` and
`--serving-metadata`, and retries transient HTTP/network errors with exponential
backoff. It sends `system_prompt` and `user_prompt` as chat messages, records raw
output, finish reason, usage, latency, response `model` and `system_fingerprint`,
applies `scoring.score_sample`, and supports resuming by `sample_id`. Each run
writes result rows plus a `{run_id}.manifest.json` sidecar (endpoint, deployment
metadata, selection counts/hash, coverage). Eligibility is
`context_length + completion budget <= max_context` and, when set, `budget <=
max_output_tokens`; prompts and budgets are never truncated. P4 uses a per-item
budget of `expected_output_tokens + 1024` by default (custom tokenizer counts via
`--p4-expected-tokens-file`, e.g. Gemma 4 in the current API run). A P4 response
that is an exact golden prefix at `finish_reason=length` is retried with an
escalated budget up to `--p4-rescue-max-retries` times (default 2); non-prefix
length failures are not retried. `scripts/rescue_p4_prefix_truncations.py` and
`scripts/retest_p4_prefix_truncations.py` support post-hoc rescue / repeated
majority retesting with full audit files. `scripts/run_inference.py` is now a
thin wrapper around the same client and remains the runner used for the published
server results. `scripts/build_api_evaluation_summary.py` builds the published
summary from manifests; `scripts/summarize_api_runs.py` aggregates arbitrary runs
by manifest `run_label`; `scripts/summarize_runs.py` still handles the earlier
hard-coded local Qwen2.5/Qwen3 baseline.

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

* `site/i18n.js` holds two flat dictionaries (`en`, `zh`) of 197 keys each. They
  cover all static copy, navigation, probe cards, dataset annotations, results
  labels, P4-by-count filters and table headers, chart tooltips, example captions,
  the Skill section and enum values. Placeholders (`{n}`, `{value}`, `{model}` …)
  are identical across languages.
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

## Quick Check skill and the Skill section

`.github/skills/llm-rtf-quick-check/` is a self-contained Agent Skill
(`SKILL.md` with `name` / `description` frontmatter, plus `agent-quick-start.md`,
`items.json`, `quick_eval.py`, `chat-self-test.md`, `answer-key.md`, `README.md`).
GitHub Copilot and other Agent Skills hosts discover project skills under
`.github/skills/`. The folder carries four real eval items — the same four as the
walkthrough (`RTF-P1-00024`, `RTF-P2-00009`, `RTF-P3-00030`, `RTF-P4-00011`) — with
their verbatim prompts, expected answers and published budgets (128 / 64 / 128 /
756). It is a four-item quick check, not the 24,000-item benchmark.

* `scripts/build_quick_check.py` renders `chat-self-test.md` (one paste-able
  message, no answers) and `answer-key.md` deterministically from `items.json`.
  `scripts/build_agent_quick_start.py` writes `agent-quick-start.md`, the short
  "Benchmark Quick Start — copy this to your agent" message: the agent reads
  `SKILL.md`, takes its own configured endpoint / model / key, runs the four items
  and reports the verdicts.
* `quick_eval.py` runs the four items against an OpenAI-compatible
  `/v1/chat/completions` endpoint with the published protocol (system + user
  messages, temperature 0, top-p 1, seed 20261222, per-item `max_tokens`;
  `context_length + max_tokens > max_context` is skipped, never truncated) or
  scores a pasted chat reply. Its scorers mirror `src/llm_rtf/scoring.py`.
  Flags fall back to `LLM_RTF_ENDPOINT` (or `OPENAI_BASE_URL`), `LLM_RTF_MODEL`,
  `LLM_RTF_API_KEY` (or `OPENAI_API_KEY`), `LLM_RTF_MAX_CONTEXT` and
  `LLM_RTF_REASONING_EFFORT`, so an agent can use the endpoint and key it already
  has configured without printing them. `--reasoning-effort none` adds the
  OpenAI-style `reasoning_effort` field to every request (opt-in; the published
  v2 protocol has no such field) and records it in the result JSON: the published
  answer budgets are for non-reasoning instruct models, and a reasoning model can
  spend P1's 128 tokens on hidden thinking and return empty `content` with
  `finish_reason="length"`.
* `scripts/build_public_site_data.py` copies the folder to
  `site/skills/llm-rtf-quick-check/` and writes `site/data/skill.json` (preview
  text, the agent prompt, sample IDs). The website's **Skill** section opens with
  the green **Benchmark Quick Start** card: one click copies
  `agent-quick-start.md` (or downloads it) and shows what the agent receives.
  Below it are the self-test prompt copy button, the file downloads, and the
  in-browser scorer for a pasted reply (`site/skill-scorer.js`, a JavaScript port
  of the same four scorers; nothing is uploaded, the answers never enter a
  request).
* `tests/test_quick_check_skill.py` checks the skill layout and frontmatter,
  that the items match the walkthrough, that the generated prompt has no
  answers, that the agent prompt stays short and points at the skill, that
  `quick_eval.py` reads its configuration from the environment, that
  `--reasoning-effort none` is opt-in and recorded, scorer parity
  with `llm_rtf.scoring`, chat parsing and the website hooks;
  `tests/test_site_i18n.py` checks the new dictionary keys and the 14 px minimum
  type size.

## Publication

The static site is uploaded to Swarm as a USTAR tar collection via
`POST https://api.gateway.ethswarm.org/bzz` with `Swarm-Collection: true` and
`Swarm-Index-Document: index.html`, then retrieved through `https://bzz.limo/bzz/<reference>/`.
The reference and upload date are recorded in `reports/publication.json`.

