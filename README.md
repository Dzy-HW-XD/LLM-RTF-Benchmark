# LLM-RTF Benchmark

**A 24,000-sample, evaluation-only prompt-probe suite for studying the behaviour of LLM inference systems.**

[![Website](https://img.shields.io/badge/website-Swarm-1f5c43)](https://bzz.limo/bzz/1fb2ec2e447256775446c7b234dfc4ab3910a88b37eca53a821278f08c3ef67c/)
[![Dataset](https://img.shields.io/badge/dataset-v2.0.0-18201c)](SPECIFICATION.md)
[![License](https://img.shields.io/badge/license-MIT-d97745)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-345c8a)](pyproject.toml)

LLM-RTF probes four edges of inference behaviour — **rare-token reproduction**,
**long-context binary decision**, **long-context retrieval** and **repetition** —
with deterministic prompts, exact token-length control and automatic scoring.
It is an independent extension inspired by the probe families in
*Fingerprinting Inference Systems of Large Language Models*
([arXiv:2605.29979](https://arxiv.org/abs/2605.29979)), not a reproduction of
that paper's dataset. Version 2.0.0 contains no Reduction-DAG, logit, hidden-state
or classifier experiments.

**v2.0.0 is evaluation-only: there is no train or validation split.** Every one of
the 24,000 samples belongs to a single `eval` partition (6,000 per probe). The
former split-isolation machinery is gone; all items of a probe share one template
family set and one semantic lexicon.

## At a glance

| Probe | Task | Samples | Context lengths (tokens) |
|---|---|---:|---|
| **P1 Rare Token** | Reproduce an exact rare string of 1–8 tokens | 6,000 | 16,384 · 32,768 |
| **P2 Long-context Binary Decision** | Yes/No from evidence in a long archive | 6,000 | 8,192 · 16,384 · 32,768 |
| **P3 Long-context Retrieval** | Exact single, multi-target or conditional lookup | 6,000 | 8,192 · 16,384 · 32,768 |
| **P4 Repetition** | Repeat a unit 50–1,000 times, unit length 10–100 tokens | 6,000 | short prompt, long output |
| **Total** | | **24,000** | |

Minimum context lengths: **P1 16K**, **P2 and P3 8K**. P4 prompts are short by
design (85–199 tokens); its pressure is in the output: repetition counts 50, 100,
200, 400, 600, 800, 1,000 and unit token lengths 10–100 in steps of 10, with all
70 count × unit-length cells populated (at least 2 items each). The grid is
deliberately non-uniform — 4,800 items use 50 repetitions and 5,100 use 10-token
units — so the full range is feasible to evaluate. Full table:
[SPECIFICATION.md §2.2](SPECIFICATION.md).

Every prompt is length-exact under the primary Qwen2.5 tokenizer: `context_length`
is measured on the fully rendered chat template (system + user + assistant header),
and the validator re-tokenizes every record and every P4 unit.

All 24,000 samples pass the integrity checks: unique IDs and prompt SHA-256 hashes,
exact rendered context lengths, intact evidence, 70/70 P4 grid cells, zero errors.
The heavy JSONL dataset (~4.6 GB) stays on the data server; this repository carries
code, small reports, the website and a few examples.

## Website and links

- **Live website (Swarm, content-addressed):** https://bzz.limo/bzz/1fb2ec2e447256775446c7b234dfc4ab3910a88b37eca53a821278f08c3ef67c/
  (reference `1fb2ec2e447256775446c7b234dfc4ab3910a88b37eca53a821278f08c3ef67c`).
  The same files are in [site/index.html](site/index.html); publication details and
  mirror gateways are in [reports/publication.json](reports/publication.json).
- **Bilingual:** use the header toggle (中文 / EN) or append `?lang=zh` / `?lang=en`
  to the website URL. The choice is remembered in the browser. Dataset prompts and
  expected answers stay in their original English — only the site interface,
  labels and captions are translated. Chinese README: [README.zh-CN.md](README.zh-CN.md).
- **Source:** https://github.com/Dzy-HW-XD/LLM-RTF-Benchmark

## Quick Check skill — hand it to a model

[`.github/skills/llm-rtf-quick-check/`](.github/skills/llm-rtf-quick-check/README.md) is a
self-contained **Agent Skill** built from the same four real eval items as the walkthrough
(P1 `RTF-P1-00024`, P2 `RTF-P2-00009`, P3 `RTF-P3-00030`, P4 `RTF-P4-00011`), with their
verbatim prompts, expected answers and published budgets.

### Benchmark Quick Start — copy this to your agent

**Paste [`agent-quick-start.md`](.github/skills/llm-rtf-quick-check/agent-quick-start.md)
into your coding agent.** It is one short message: the agent reads `SKILL.md`, takes the
OpenAI-compatible endpoint, model name and key **it already has configured**, runs the four
items through its own API, scores them with `quick_eval.py` and reports the verdicts. No
install step and no answers to paste. The same prompt is on the website with a one-click
**Copy the agent prompt** button:

> Test the model API you are already configured with using the LLM-RTF Quick Check.
> Load the skill at `.github/skills/llm-rtf-quick-check/SKILL.md` (download it and
> `items.json`, `quick_eval.py`, `answer-key.md` if it is not installed). Use your own
> OpenAI-compatible endpoint, model name and API key from your environment or config —
> never print the key. Run `python quick_eval.py --endpoint <base-url> --model <model>
> --out quick-check-results.json` (or set `LLM_RTF_ENDPOINT`, `LLM_RTF_MODEL`,
> `LLM_RTF_API_KEY`). For a reasoning model add `--reasoning-effort none` so hidden
> thinking does not consume the answer budget. Report the endpoint and model, a per-item
> table with `finish_reason`, the total N of 4 correct, and any errors. Do not answer the
> items yourself and never send the answers to the model under test. Not the 24,000-item
> benchmark, not a ranking.

`quick_eval.py` also reads the configuration from `LLM_RTF_ENDPOINT` (or
`OPENAI_BASE_URL`), `LLM_RTF_MODEL`, `LLM_RTF_API_KEY` (or `OPENAI_API_KEY`),
`LLM_RTF_MAX_CONTEXT` and `LLM_RTF_REASONING_EFFORT` when the flags are omitted, so an
agent does not have to put a key on the command line. If its API is not chat-completions
compatible, the prompt tells the agent to call it with its own client and score the
replies with `--score-chat`.

**Reasoning models.** The published v2 protocol has no reasoning field: the per-item
`max_tokens` (128 / 64 / 128 / 756) is answer budget for non-reasoning instruct models.
A reasoning model can spend all of P1's 128 tokens on hidden thinking and return empty
`content` with `finish_reason="length"` — a protocol mismatch, not a copying failure.
`quick_eval.py --reasoning-effort none` (or `LLM_RTF_REASONING_EFFORT=none`) sends the
OpenAI-style `reasoning_effort` field with every request and records it in the result
JSON; the published budgets are unchanged. Check `usage.completion_tokens_details.reasoning_tokens == 0`.
A reasoning-off run is a diagnostic and not directly comparable with the published Qwen
v2 numbers.

Other ways to use it:

- **Copy-paste into any chat model (no tools).** Copy
  [`chat-self-test.md`](.github/skills/llm-rtf-quick-check/chat-self-test.md) — one
  self-contained message, four items, **no answers** — into a fresh conversation with the
  model under test. It replies with four blocks opened by `<<<RTF-P1-00024>>>` … and
  closed by `<<<END>>>`. Paste that reply into the **Skill** section of the
  [website](https://bzz.limo/bzz/1fb2ec2e447256775446c7b234dfc4ab3910a88b37eca53a821278f08c3ef67c/#skill)
  to score it in the browser (nothing is uploaded), or run
  `python quick_eval.py --score-chat reply.txt --out quick-check-chat-results.json`.
- **Run against an OpenAI-compatible endpoint (protocol-faithful).**
  `python quick_eval.py --endpoint http://127.0.0.1:8000 --model my-model --max-context 131072`
  sends each item's original `system_prompt` and `user_prompt` as two chat messages with
  `temperature=0.0`, `top_p=1.0`, `seed=20261222` and the published `max_tokens` (128 / 64 /
  128 / 756), then applies the official deterministic scorers. Python 3.10+, standard
  library only; an item whose `context_length + max_tokens` exceeds `--max-context` is
  reported as skipped, never truncated.
- **Let an agent do it.** The folder follows the
  [Agent Skills](https://agentskills.io/specification) layout: `SKILL.md` with YAML
  frontmatter (`name`, `description`), data and a script beside it. GitHub Copilot, Claude
  Code and other hosts discover project skills in `.github/skills/`, `.claude/skills/` or
  `.agents/skills/`; this repository ships it at `.github/skills/llm-rtf-quick-check/`. Copy
  the folder into your project to reuse it, or install it with
  `gh skill install Dzy-HW-XD/LLM-RTF-Benchmark llm-rtf-quick-check` (recent GitHub CLI).

| File | Purpose |
|---|---|
| [`SKILL.md`](.github/skills/llm-rtf-quick-check/SKILL.md) | Agent Skill instructions: two modes, scoring rules, limits |
| [`agent-quick-start.md`](.github/skills/llm-rtf-quick-check/agent-quick-start.md) | Short Benchmark Quick Start to paste into your agent — it tests its own API |
| [`chat-self-test.md`](.github/skills/llm-rtf-quick-check/chat-self-test.md) | One paste-able message for a chat model — no answers |
| [`answer-key.md`](.github/skills/llm-rtf-quick-check/answer-key.md) | Expected answers, scoring rules, optional grader prompt — **private** |
| [`items.json`](.github/skills/llm-rtf-quick-check/items.json) | The four items: verbatim prompts, answers, budgets, scorers |
| [`quick_eval.py`](.github/skills/llm-rtf-quick-check/quick_eval.py) | API runner and deterministic scorer (standard library only) |

The website's **Skill** section opens with that agent prompt — one-click copy — and also has
a copy button for the chat self-test prompt, download links for every file, and a local
scorer for a pasted reply; see [docs/preview-skill.png](docs/preview-skill.png). A four-item
score is a quick check — not the 24,000-item benchmark, not a ranking, and not statistically
meaningful.

## What is included

```
.
├── src/llm_rtf/             Python package
│   ├── config.py            frozen design constants (counts, eval partition, lengths, P4 grid)
│   ├── tokenizers.py        Qwen tokenizer loading, fingerprints, token-stable filler
│   ├── generate.py          deterministic generation of P1–P4 + CLI
│   ├── validate.py          structural, P4-grid and token-length validator
│   ├── scoring.py           four deterministic scorers
│   ├── hard_config.py       additive P2/P3 hard/challenge constants
│   ├── hard_generate.py     P2/P3 hard/challenge generator + counterfactual pairs
│   ├── hard_validate.py     independent hard-dataset ground-truth validator
│   ├── hard_metrics.py      hard-run metrics (pair / type / position slices)
│   └── evaluate.py          OpenAI-compatible evaluation client
├── scripts/
│   ├── generate_dataset.py  parallel full-dataset generation + SHA-256 manifest
│   ├── run_inference.py     evaluation runner (local vLLM or remote OpenAI-compatible API)
│   ├── summarize_runs.py    aggregate the earlier local baseline runs
│   ├── summarize_api_runs.py aggregate API/vLLM runs using manifests (deployment provenance)
│   ├── build_api_evaluation_summary.py  build the published API summary from manifests/results
│   ├── rescue_p4_prefix_truncations.py  post-hoc exact-prefix budget rescue
│   ├── retest_p4_prefix_truncations.py  5× majority retest of prefix-truncated P4 rows
│   ├── build_walkthrough.py one real eval item per probe (prompt, answer, two API deployments' outputs)
│   ├── build_quick_check.py render the skill's copy-paste prompt and answer key
│   ├── build_agent_quick_start.py  write the short agent prompt (agent-quick-start.md)
│   ├── generate_hard_datasets.py   additive P2/P3 hard/challenge pilot generator
│   ├── evaluate_hard.py            hard-run metrics (type / pair / position slices)
│   ├── build_hard_quality_report.py  hard-dataset quality report
│   └── build_public_site_data.py  build website data payloads from reports
├── .github/skills/llm-rtf-quick-check/  portable Quick Check Agent Skill (four real eval items)
├── templates/template_library.json
├── site/                    static website (HTML/CSS/JS, no external CDN)
├── reports/                 lightweight dataset reports and evaluation summary
├── tests/                   pytest unit tests (no model weights required)
├── SPECIFICATION.md         full dataset and evaluation specification
├── LICENSE                  MIT
└── pyproject.toml
```

## Reproduce

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
pip install -e ".[tokenizers,dev]"

# 1. Generate one probe preview (needs local Qwen tokenizer directories)
python -m llm_rtf.generate --probe P2 --limit 10 \
  --out preview/P2_eval_preview.jsonl \
  --primary-tokenizer /path/to/Qwen2.5-7B-Instruct \
  --secondary-tokenizer /path/to/Qwen3-30B-A3B-Instruct-2507

# 2. Generate the full 24,000-sample eval dataset on the data server
python scripts/generate_dataset.py --out dataset_v2.0.0 --workers 24

# 3. Validate (re-tokenize every rendered prompt and every P4 unit)
python -m llm_rtf.validate --dataset dataset_v2.0.0 \
  --tokenizer-path /path/to/Qwen2.5-7B-Instruct \
  --report reports/dataset_validation_report.json --fail-on-error

# 4a. Evaluate a local vLLM model (max_model_len 131072)
python -m llm_rtf.evaluate --dataset dataset_v2.0.0 --probe P2 --split eval \
  --model my-model --endpoint http://127.0.0.1:18001 \
  --run-id local_p2 --max-context 131072 --concurrency 16 --out runs

# 4b. Evaluate ANY OpenAI-compatible API directly (deployment-aware)
export LLM_RTF_API_KEY=...   # or pass --api-key; the key is never written to disk
python -m llm_rtf.evaluate --dataset dataset_v2.0.0 --probe P1 \
  --model qwen3.8-27b --endpoint https://api.example.com/v1 \
  --reasoning-effort none --max-output-tokens 65536 \
  --run-id qwen38_api_p1 --run-label qwen38-api \
  --serving-metadata '{"quantization":"bf16","tp":4,"engine":"vllm"}' \
  --concurrency 16 --out runs

# 4c. P4 with tokenizer-specific expected counts (current API experiment pattern)
python -m llm_rtf.evaluate --dataset dataset_v2.0.0 --probe P4 --split eval \
  --model qwen3.8-27b --endpoint https://api.example.com/v1 \
  --reasoning-effort none --max-context 262144 --max-output-tokens 262144 \
  --p4-budget-policy expected_plus_margin --p4-margin-tokens 1024 \
  --p4-expected-tokens-file p4_expected_tokens_gemma4.json \
  --p4-rescue-max-retries 2 --run-id qwen38_full_p4 --out runs

# 5a. Build the published API summary from run manifests/results
python scripts/build_api_evaluation_summary.py \
  --runs-dir runs --deployments reports/api_deployments.json \
  --out reports/evaluation_summary.json

# 5b. Aggregate arbitrary API/vLLM runs from their manifests
python scripts/summarize_api_runs.py --runs-dir runs --out summary/api_summary.json
```

Both `python -m llm_rtf.evaluate` and `scripts/run_inference.py` (the runner used
for the published results) share the same API-capable client and store the
per-request `max_tokens`, dataset metadata, response `model` and
`system_fingerprint` with every result row. P4 uses an automatic per-item budget of
`expected_output_tokens + 1024` by default; `--p4-expected-tokens-file` replaces
the dataset expected counts with a tokenizer-specific file (Gemma 4 in the current
run). If a P4 response is an exact golden prefix at `finish_reason=length`, the
runner retries with an escalated budget up to `--p4-rescue-max-retries` times
(default 2). Both require the dataset on the machine running the evaluation.

### Direct API evaluation (deployment-aware)

Because deployment choices (engine/version, TP, quantization, chat template,
reasoning mode) can change model behaviour, every API run records a
`{run_id}.manifest.json` sidecar alongside `{run_id}.results.jsonl`: endpoint,
requested model, response model(s), `system_fingerprint`, decoding settings,
`--reasoning-effort`, `--extra-body`, `--serving-metadata`, eligibility/skip counts,
selected-item hash and coverage. The API key is only sent in the `Authorization:
Bearer` header and is never written to results, manifests or summaries.

- **Endpoint:** pass a base URL (`https://host/v1`, `https://host/api/v1`, or
  `http://host:8000`); the client normalizes it to `.../chat/completions`.
- **Auth:** `--api-key` or environment `LLM_RTF_API_KEY` / `OPENAI_API_KEY`
  (`Authorization: Bearer`). Omit both for an unauthenticated local server.
- **Reasoning models:** `--reasoning-effort none` sends the OpenAI-style field and
  records it; `--extra-body '{"chat_template_kwargs":{"enable_thinking":false}}'`
  supports vLLM-specific switches. A reasoning-on run can spend the answer budget
  on hidden thinking; compare it only with runs using the same setting.
- **P4 budget and served limits:** by default (`--p4-budget-policy expected_plus_margin`),
  P4 `max_tokens = expected_output_tokens + 1024` per item (the earlier baseline used
  256). `--p4-expected-tokens-file` overrides the dataset Qwen2.5 expected counts with
  per-sample counts and tokenizer metadata (the current API run uses Gemma 4
  `google/gemma-4-26B-A4B`, vocab 262,144, counts 250–117,892, max budget 118,916).
  P1-P3 keep fixed budgets (128/64/128). `--max-context` is the prompt + completion limit
  and `--max-output-tokens` is the model's maximum output. Items whose budget exceeds
  `max_context` or `max_output_tokens` are **skipped and counted** (`skipped_by_context`,
  `skipped_by_output_cap`), never silently truncated; reports present metrics only over
  the samples actually tested (`n`).
  Optional adaptive policy: `--p4-budget-policy model_max` sets P4 `max_tokens` to the
  model maximum (bounded by context) and tests only samples with
  `ceil(expected_output_tokens * scale) + margin <= max_tokens`
  (`--p4-expected-token-scale`, `--p4-margin-tokens`, `--p4-prompt-reserve-tokens`).
- **Prefix-aware rescue and majority retest:** if a P4 response stops at
  `finish_reason=length` and its output is a non-empty exact prefix of the golden answer,
  the runner retries with an escalated budget derived from token progress
  (`--p4-rescue-max-retries`, default 2; 0 disables); non-prefix length failures are not
  retried. For completed runs, `scripts/rescue_p4_prefix_truncations.py` performs a
  post-hoc rescue and `scripts/retest_p4_prefix_truncations.py` retests candidates 5× at
  original budget + 2048 and selects the most frequent behaviour category (ties: mean
  count accuracy, exact rate, earliest attempt). All attempts and original rows are
  archived; the current API P4 results use this 5× majority pass.
- **Retries:** transient HTTP 408/425/429/5xx and network/timeout errors are retried
  with exponential backoff (`--max-retries 2` by default); permanent 4xx errors are
  recorded once as `error` rows with status and body and excluded from scores.
- **Provenance:** `--serving-metadata` accepts a JSON object describing the
  deployment under test (engine, TP, quantization, prefix caching, etc.) and is
  stored in the manifest. `scripts/summarize_api_runs.py` groups runs by
  `--run-label` / model and emits per-probe metrics, coverage, response models and
  fingerprints without overwriting the published `summary/summary.json`.
- **`scripts/run_inference.py`** accepts the same flags and remains backwards
  compatible with the published local-vLLM commands.

## P2/P3 Hard & Challenge pilot (additive)

To address ceiling effects on P2/P3 without changing the original v2.0.0 dataset,
an additive pilot dataset lives at `/home/dzy/LLM-RTF-Benchmark/dataset_hard_v1/`:

| Variant | Samples | Pairs | Task types |
|---|---:|---:|---|
| `P2-Hard-v1` | 200 | 100 | conflicting evidence, multi-hop conditions, temporal state |
| `P2-Challenge-v1` | 200 | 100 | rule precedence (general rule / exception / restriction) |
| `P3-Hard-v1` | 200 | 100 | cross-record join (2–5 hops + decoy chain), near duplicates, multi-target (2–8) |
| `P3-Challenge-v1` | 200 | 100 | conditional versioned retrieval (highest active revision) |

- The original P2/P3 data and scoring definitions are **untouched**; these
  variants use their own directories and version labels.
- Every variant has 100 counterfactual pairs (200 rows): one key fact changes
  between the pair members, the expected answer always changes, and both members
  stay in the same split (`eval`; `metadata.pilot=true`).
- `llm_rtf.evaluate` / `scripts/run_inference.py` accept `--variant
  <label>` (e.g. `--dataset dataset_hard_v1 --variant P2-Hard-v1 --probe P2`).
  `scripts/evaluate_hard.py` reports strict exact match plus difficulty/type-wise
  accuracy, Yes/No balance, counterfactual Pair Accuracy and evidence-position
  sensitivity.
- Quality report: [reports/hard_quality_report.json](reports/hard_quality_report.json)
  and validation: [reports/hard_validation_report.json](reports/hard_validation_report.json).
  All 800 pilot rows pass independent ground-truth recomputation (100%), 0
  duplicate prompts, 0 context-length errors, 400/400 pairs pass single-fact
  checks. Design and smoke diagnostics: [docs/hard_p2_p3.md](docs/hard_p2_p3.md).
- The full 200-sample pilot was evaluated on `qwen3.8-27b` and `qwen3.8-27b-1`
  (1,600 responses, 0 errors). Results and analysis are in
  [docs/hard_pilot_results.md](docs/hard_pilot_results.md) and
  [reports/hard_pilot_analysis.json](reports/hard_pilot_analysis.json). Headline
  exact / counterfactual Pair Accuracy:
  `P2-Hard-v1` 54.0% / 21.0% (qwen3.8-27b) vs 86.0% / 72.0% (qwen3.8-27b-1);
  `P2-Challenge-v1` 52.0% / 7.0% vs 50.0% / 0.0% (explicit rule-priority prompt);
  `P3-Hard-v1` 94.0% / 92.0% vs 99.0% / 99.0%;
  `P3-Challenge-v1` 92.0% / 84.0% vs 99.5% / 99.0% (explicit no-symbol output requirement).

## Current API evaluation

Results are **measured, not illustrative**: two API deployments were evaluated
directly through an OpenAI-compatible API (LiteLLM gateway → upstream vLLM) with
`reasoning_effort=none`, the single eval partition (24,000 items per model),
temperature 0.0, top-p 1.0 and seed 20261222. Raw responses, finish reasons, usage,
latency, response model, `system_fingerprint` and deployment metadata were recorded;
the website and [reports/evaluation_summary.json](reports/evaluation_summary.json)
show aggregate metrics and [reports/api_deployments.json](reports/api_deployments.json)
records the deployment provenance.

- **qwen3.8-27b**: API alias served upstream by **Qwen4-35B-A3B-FP8** on the 20
  machine (vLLM, TP=4, expert parallel, max_model_len 262,144, FP8 KV cache,
  MTP speculative decoding 1 token,
  `system_fingerprint=vllm-0.1.dev1+gd74d199d2-tp4-ep-79a7a709`): all 24,000 eval items.
- **qwen3.8-27b-1**: separate backend at `10.130.15.30:8002` (vLLM
  `vllm-0.35.0-44322302`): all 24,000 eval items.

Both deployments: 0 errors, 0 skipped, and no prompt was ever truncated. P4 uses
per-item expected counts computed with the **Gemma 4 tokenizer**
(`google/gemma-4-26B-A4B`, vocab 262,144) plus 1024 tokens
(`--p4-expected-tokens-file`); counts range 250–117,892 and the maximum budget is
118,916 tokens, fitting the 262,144-token model window for all 6,000 P4 items.
`max_output_tokens = 262,144` is used only as the eligibility/safety ceiling. The
dataset metadata counts remain the Qwen2.5 counts; the earlier +256 P4 snapshot is
archived separately.

**Prefix-truncation retest.** P4 rows whose output hit `finish_reason=length` while
being a non-empty exact golden prefix were retested 5 times at original
`max_tokens + 2048`; the most frequent behaviour category was kept (ties: mean count
accuracy, exact rate, earliest attempt). This affected 21 candidates for
`qwen3.8-27b` (selected: 15 refusal/zero, 6 overrun) and 126 for `qwen3.8-27b-1`
(selected: 39 exact, 69 overrun, 6 other stop, 12 still prefix-truncated). All
attempts and originals are archived with the run manifests; the selected rows are
included in every metric below. Exact numbers, per-length breakdowns, P4 results by
repetition count and unit length, and the eligibility rule are in the evaluation
summary and on the website.

### Headline results (eval partition, exact match %)

<!-- RESULTS_TABLE_START -->
| Probe | qwen3.8-27b | n | qwen3.8-27b-1 | n |
|---|---:|---:|---:|---:|
| P1 Rare Token | 78.42 | 6,000 | 92.87 | 6,000 |
| P2 Binary Decision | 90.93 | 6,000 | 98.98 | 6,000 |
| P3 Retrieval | 98.23 | 6,000 | 99.95 | 6,000 |
| P4 Repetition (exact sequence) | 31.23 | 6,000 | 42.47 | 6,000 |

Both deployments: 48,000 scored responses, all results present. `n` is the number of
scored responses per probe; P4 shows exact-sequence match.

**P4 refusals and truncation.** P4 scores are sensitive to instruction-following
behaviour. On `qwen3.8-27b`, roughly 42.9% of P4 outputs (2,575 / 6,000 by
refusal-opening/short-zero classification) are refusal-style replies triggered by
the archive/reference prompt framing, so its P4 numbers mix instruction compliance
with repetition fidelity. On `qwen3.8-27b-1` only 7 / 6,000 are refusal-style, but
the model often over-repeats past the requested count and then hits the output
budget. Completion is 96.55% for `qwen3.8-27b` and 88.37% for `qwen3.8-27b-1`;
`finish_reason=length` rows number 207 / 6,000 and 698 / 6,000 after the majority
selection. Truncated responses are still scored as they stand and are included in
every P4 number; the website's P4 table reports the truncated count per repetition
count, unit length and cell. These are model behaviours, not skipped items
(0 items were skipped).

## Dataset layout

```
dataset_v2.0.0/
  P1_Rare_Token/eval.jsonl
  P2_Binary_Decision/eval.jsonl
  P3_Long_Context_Retrieval/eval.jsonl
  P4_Repetition/eval.jsonl
  dataset_manifest.json     per-file SHA-256 and byte counts
  dataset_metadata.json
  tokenizer_metadata.json
  validation_report.json
```

The dataset is intentionally not committed to Git. A small, human-readable slice
of eval-set targets is in [reports/examples.json](reports/examples.json) and is
available to the website. The site's **Walkthrough** section uses
[reports/walkthrough.json](reports/walkthrough.json): one real eval item per probe
(P1 `RTF-P1-00024`, P2 `RTF-P2-00009`, P3 `RTF-P3-00030`, P4 `RTF-P4-00011`) with the
prompt excerpt the model saw, the expected answer, the two API deployments' actual outputs, their
verdicts and the probe-wide exact-match rates. Every excerpt is copied from the eval
records and run results by `scripts/build_walkthrough.py`; see the rendered section at
[docs/preview-walkthrough.png](docs/preview-walkthrough.png). Ask the data-server
administrator for the full JSONL files; their integrity is pinned by the SHA-256 manifest.

### Record fields (summary)

`sample_id`, `probe_type`, `split` (always `"eval"`), `template_id`, `family_id`,
`prompt`, `user_prompt`, `system_prompt`, `expected_answer`, `answer_type`,
`context_length`, `target_position`, `target_token_ids`, `difficulty`,
`generation_seed`, `dataset_version`, `scorer`, `metadata`.

`context_length` = number of tokens in the fully rendered Qwen2.5 chat prompt,
encoded with `add_special_tokens=False`. See [SPECIFICATION.md](SPECIFICATION.md)
for the full schema, per-probe metadata, scoring definitions, evaluation protocol
and limitations.

## Scoring

All scoring is deterministic and automatic — no judge model:

| Probe | Scorer | Metric |
|---|---|---|
| P1 | `p1_exact` | exact string match (outer CR/LF trimmed; spaces significant), CER, valid output |
| P2 | `p2_yes_no` | strict normalized `Yes`/`No`; extra words are invalid |
| P3 | `p3_retrieval` | exact string match; per-target accuracy for multi-target; CER |
| P4 | `p4_repetition` | exact sequence match, repetition-count accuracy, format validity, completion |

An HTTP/timeout error is never scored as an incorrect answer; such rows are kept
in the raw audit logs and excluded from aggregates. A response cut off by the output
budget (`finish_reason="length"`) is scored as it stands and is reported as
non-completion. In the current API P4 run, exact-prefix length rows were retested
5× at original budget + 2048 and the majority behaviour kept; all attempts are
archived and the selected rows are included.

## P4 results by repetition count

The website's P4 panel lets you filter both deployments' results by repetition count
(50, 100, 200, 400, 600, 800, 1,000) and by unit token length (10–100), and shows
a chart of exact-sequence accuracy by repetition count. The same data is in
`reports/evaluation_summary.json` under
`evaluation.models[model].probes.P4.by_rep_count`, `by_unit_length` and
`by_count_unit_length`.


| Repetition count | n | qwen3.8-27b exact sequence % | qwen3.8-27b completion % | qwen3.8-27b-1 exact sequence % | qwen3.8-27b-1 completion % |
|---:|---:|---:|---:|---:|---:|
| 50 | 4,800 | 38.21 | 98.92 | 44.81 | 99.06 |
| 100 | 200 | 13.0 | 93.5 | 40.0 | 82.0 |
| 200 | 200 | 4.0 | 68.0 | 32.5 | 34.0 |
| 400 | 200 | 2.0 | 83.0 | 32.5 | 35.5 |
| 600 | 200 | 1.0 | 91.0 | 30.0 | 36.0 |
| 800 | 200 | 0.0 | 96.5 | 32.0 | 37.0 |
| 1,000 | 200 | 0.0 | 90.5 | 31.5 | 49.0 |

The full 70-cell grid (repetition count × unit token length, with n, exact-sequence match, repetition-count accuracy, format validity, completion, mean output tokens, mean expected tokens, mean latency and truncated count) is in [reports/evaluation_summary.json](reports/evaluation_summary.json) under `evaluation.models[model].probes.P4`.

## Tests

```bash
pip install -e ".[dev]"
pytest -q
```

The unit tests cover design constants, the eval-only counts and length floors, the P4
grid, deterministic sample IDs, all four scorers, the P4 reconstruction rule and the
bilingual site data. They do not require model weights.

## Citation

If you use this benchmark, please cite the repository and the paper that inspired
the probe families:

```bibtex
@misc{llmrtf2026,
  title  = {LLM-RTF Benchmark: Prompt Probes for Inference-System Behaviour},
  author = {LLM-RTF Benchmark contributors},
  year   = {2026},
  note   = {Version 2.0.0, https://github.com/Dzy-HW-XD/LLM-RTF-Benchmark}
}

@article{fingerprinting2026,
  title = {Fingerprinting Inference Systems of Large Language Models},
  journal = {arXiv preprint arXiv:2605.29979},
  year  = {2026}
}
```

## License

Code and documentation: [MIT](LICENSE). The benchmark prompts and derived
summary data are released for research use under the same terms. Third-party model
weights remain under their own licenses (Qwen2.5 / Qwen3 are Apache-2.0).
