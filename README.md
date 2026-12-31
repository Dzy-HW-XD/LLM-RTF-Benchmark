# LLM-RTF Benchmark

**A 24,000-sample, evaluation-only prompt-probe suite for studying the behaviour of LLM inference systems.**

[![Website](https://img.shields.io/badge/website-Swarm-1f5c43)](https://bzz.limo/bzz/ddfd806889129cc37a8923a3c5f2c297bddc958ecb6168cf919f3128b9a4823d/)
[![Dataset](https://img.shields.io/badge/dataset-v2.0.0-18201c)](SPECIFICATION.md)
[![P2/P3 Hard](https://img.shields.io/badge/P2%2FP3%20Hard-pilot-6b4fbb)](docs/hard_p2_p3.md)
[![License](https://img.shields.io/badge/license-MIT-d97745)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-345c8a)](pyproject.toml)

LLM-RTF probes four edges of inference behaviour — **rare-token reproduction**,
**long-context binary decision**, **long-context retrieval** and **repetition** —
with deterministic prompts, exact token-length control and automatic scoring.
It is an independent extension inspired by the probe families in
*Fingerprinting Inference Systems of Large Language Models*
([arXiv:2605.29979](https://arxiv.org/abs/2605.29979)), not a reproduction of
that paper's dataset. Version 2.0.0 is evaluation-only: there is no train or
validation split.

**Quick links:** [Website](https://bzz.limo/bzz/ddfd806889129cc37a8923a3c5f2c297bddc958ecb6168cf919f3128b9a4823d/) ·
[Dataset spec](SPECIFICATION.md) · [Evaluation protocol](docs/evaluation_protocol.md) ·
[P2/P3 Hard pilot](docs/hard_p2_p3.md) · [Hard results](docs/hard_pilot_results.md) ·
[Quick Check skill](.github/skills/llm-rtf-quick-check/README.md) ·
[中文 README](README.zh-CN.md)

## What is in this repository

| Category | What it contains |
|---|---|
| **Dataset v2.0.0** | 24,000 evaluation-only prompts: P1 Rare Token, P2 Binary Decision, P3 Retrieval, P4 Repetition (6,000 each; single `eval` partition). |
| **Additive P2/P3 Hard pilot** | `dataset_hard_v1`: 800 samples = 400 counterfactual pairs (P2-Hard-v1, P2-Challenge-v1, P3-Hard-v1, P3-Challenge-v1). Original P2/P3 unchanged. |
| **Generator and validator** | Deterministic prompt generators, exact-length/token validator, independent hard-dataset ground-truth validator. |
| **Evaluation** | OpenAI-compatible API runner (`llm_rtf.evaluate` / `scripts/run_inference.py`), official scorers, API manifest/provenance, hard-run metrics and reports. |
| **Results and reports** | Current API evaluation summary, walkthrough examples, P4 breakdowns, hard-pilot analysis, dataset quality/validation reports. |
| **Website** | Static bilingual (EN / 中文) site in `site/`; content-addressed snapshot on Swarm. |
| **Quick Check skill** | Four real eval items and a portable Agent Skill in `.github/skills/llm-rtf-quick-check/`. |
| **Docs and tests** | Specification, evaluation protocol, dataset card, architecture notes, and pytest suite (no model weights required). |

## At a glance

| Probe | Task | Samples | Context lengths (tokens) |
|---|---|---:|---|
| **P1 Rare Token** | Reproduce an exact rare string of 1–8 tokens | 6,000 | 16,384 · 32,768 |
| **P2 Long-context Binary Decision** | Yes/No from evidence in a long archive | 6,000 | 8,192 · 16,384 · 32,768 |
| **P3 Long-context Retrieval** | Exact single, multi-target or conditional lookup | 6,000 | 8,192 · 16,384 · 32,768 |
| **P4 Repetition** | Repeat a unit 50–1,000 times, unit length 10–100 tokens | 6,000 | short prompt, long output |
| **Total** | | **24,000** | |

Every prompt is length-exact under the primary Qwen2.5 tokenizer;
`context_length` is measured on the fully rendered chat template (system + user +
assistant header). All 24,000 samples pass the integrity checks: unique IDs and
prompt SHA-256 hashes, exact rendered context lengths, intact evidence, 70/70 P4
grid cells, zero errors. The heavy JSONL dataset (~4.6 GB) stays on the data
server; this repository carries code, small reports, the website and a few
examples.

## Current API evaluation

Results are **measured, not illustrative**: two API deployments were evaluated
through an OpenAI-compatible API (LiteLLM gateway → upstream vLLM) with
`reasoning_effort=none`, the single eval partition (24,000 items per model),
temperature 0.0, top-p 1.0 and seed 20261222. Raw responses, finish reasons,
usage, latency, response model, `system_fingerprint` and deployment metadata were
recorded.

- **qwen3.8-27b**: upstream **Qwen4-35B-A3B-FP8** (vLLM, TP=4 + expert parallel,
  max_model_len 262,144, FP8 KV cache, MTP speculative decoding 1 token,
  `system_fingerprint=vllm-0.1.dev1+gd74d199d2-tp4-ep-79a7a709`).
- **qwen3.8-27b-1**: separate backend (vLLM 0.35.0,
  `system_fingerprint=vllm-0.35.0-44322302`), underlying Qwen3.8-27B.

Both deployments: 0 errors, 0 skipped, 0 missing; 48,000 scored responses.
P4 uses per-item expected counts computed with the **Gemma 4 tokenizer**
(`google/gemma-4-26B-A4B`, vocab 262,144) + 1024 (max budget 118,916, all 6,000
items fit). Exact-golden-prefix `finish_reason=length` P4 rows were retested 5×
at original budget + 2048 and the majority behaviour kept. The earlier +256
snapshot is archived separately.

### Headline results (eval partition, exact match %)

| Probe | qwen3.8-27b | n | qwen3.8-27b-1 | n |
|---|---:|---:|---:|---:|
| P1 Rare Token | 78.42 | 6,000 | 92.87 | 6,000 |
| P2 Binary Decision | 99.52 | 6,000 | 99.83 | 6,000 |
| P3 Retrieval | 99.70 | 6,000 | 99.95 | 6,000 |
| P4 Repetition (exact sequence) | 31.23 | 6,000 | 42.47 | 6,000 |

P4 exact is sensitive to instruction-following: on `qwen3.8-27b` roughly 42.9% of
P4 outputs are refusal-style replies triggered by the archive/reference prompt
framing, so its P4 numbers mix instruction compliance with repetition fidelity.
On `qwen3.8-27b-1` only 7/6,000 are refusal-style; failures are dominated by
over-repetition and output-budget truncation. See
[reports/evaluation_summary.json](reports/evaluation_summary.json) for full
per-length and P4 breakdowns.

## P2/P3 Hard & Challenge pilot (additive)

To address ceiling effects on P2/P3 without changing the original v2.0.0 dataset,
an additive pilot lives at `/home/dzy/LLM-RTF-Benchmark/dataset_hard_v1/`
(800 samples = 400 counterfactual pairs):

| Variant | Samples | Pairs | Task types |
|---|---:|---:|---|
| `P2-Hard-v1` | 200 | 100 | conflicting evidence, multi-hop condition, temporal state |
| `P2-Challenge-v1` | 200 | 100 | rule precedence (general rule / exception / restriction) |
| `P3-Hard-v1` | 200 | 100 | cross-record join (2–5 hops + decoy chain), near duplicates, multi-target (2–8) |
| `P3-Challenge-v1` | 200 | 100 | conditional versioned retrieval (highest active revision) |

- Original P2/P3 data and scoring definitions are **untouched**; these variants use
  their own directories and version labels.
- Every variant has 100 counterfactual pairs: one key fact changes between members,
  the expected answer always changes, and both members stay in the same split.
- Evaluate a variant with the existing runner:
  `--dataset dataset_hard_v1 --variant P2-Hard-v1 --probe P2`; aggregate with
  `scripts/evaluate_hard.py`.
- Quality: 800/800 rows pass independent ground-truth recomputation (100%), 0
  duplicate prompts, 0 context-length errors, 400/400 pairs pass single-fact checks.
- Full pilot results on both deployments (1,600 responses, 0 errors) and analysis:
  [docs/hard_pilot_results.md](docs/hard_pilot_results.md),
  [reports/hard_pilot_analysis.json](reports/hard_pilot_analysis.json).
  Headline exact / counterfactual Pair Accuracy:
  - `P2-Hard-v1`: 67.5% / 35.0% (qwen3.8-27b) vs 85.5% / 72.0% (qwen3.8-27b-1)
  - `P2-Challenge-v1`: 98.5% / 97.0% vs 90.0% / 80.0%
  - `P3-Hard-v1`: 94.0% / 92.0% vs 99.0% / 99.0%
  - `P3-Challenge-v1`: 92.0% / 84.0% vs 99.5% / 99.0%

## P2/P3 Hard & Challenge v2 pilot (additive, harder)

A second additive pilot at `/home/dzy/LLM-RTF-Benchmark/dataset_hard_v2/`
(800 samples = 400 counterfactual pairs) raises **structural** difficulty while
keeping explicit output-format instructions in every prompt:

| Variant | Samples | Pairs | Task types |
|---|---:|---:|---|
| `P2-Hard-v2` | 200 | 100 | multi-entity chain, conflicting revisions, temporal overlap |
| `P2-Challenge-v2` | 200 | 100 | rule precedence with security failure + deployment freeze |
| `P3-Hard-v2` | 200 | 100 | 5-hop deep alias join + decoy chain, versioned conflict, multi-target 5–8 |
| `P3-Challenge-v2` | 200 | 100 | reverse versioned lookup (which station holds a code at its highest active revision) |

Validation: 800/800 ground-truth recomputation pass, 400/400 pairs pass
single-fact checks, 0 duplicate prompts, 0 context-length errors. Full pilot
results on `qwen3.8-27b` and `qwen3.8-27b-1` (1,600 responses, 0 errors):
[docs/hard_v2_pilot_results.md](docs/hard_v2_pilot_results.md) and
[reports/hard_v2_pilot_analysis.json](reports/hard_v2_pilot_analysis.json).
Headline exact / Pair Accuracy:

- `P2-Hard-v2`: 81.0% / 62.0% (qwen3.8-27b) vs 89.5% / 79.0% (qwen3.8-27b-1)
- `P2-Challenge-v2`: 99.5% / 99.0% vs 91.0% / 82.0%
- `P3-Hard-v2`: 78.0% / 72.0% vs 98.0% / 97.0%
- `P3-Challenge-v2`: 65.0% / 43.0% vs 84.5% / 70.0%

## Quick Check skill

[`.github/skills/llm-rtf-quick-check/`](.github/skills/llm-rtf-quick-check/README.md)
is a self-contained **Agent Skill** built from the same four real eval items as the
walkthrough (P1 `RTF-P1-00024`, P2 `RTF-P2-00009`, P3 `RTF-P3-00030`, P4
`RTF-P4-00011`), with their verbatim prompts, expected answers and published
budgets. Paste
[`agent-quick-start.md`](.github/skills/llm-rtf-quick-check/agent-quick-start.md)
into your coding agent, or run `python quick_eval.py --endpoint <base-url> --model
<model> --out quick-check-results.json`. A four-item score is a quick check — not
the 24,000-item benchmark, not a ranking. The website's **Skill** section has a
one-click copy button and a local scorer.

## Repository layout

```
src/llm_rtf/             Python package
  config.py               frozen v2 design constants
  generate.py             deterministic P1–P4 generation + CLI
  validate.py             structural, P4-grid and token-length validator
  scoring.py              four deterministic scorers
  evaluate.py             OpenAI-compatible API runner
  tokenizers.py           Qwen tokenizer loading, fingerprints, token-stable filler
  hard_config.py          additive P2/P3 hard/challenge constants
  hard_generate.py        P2/P3 hard/challenge generator + counterfactual pairs
  hard_validate.py        independent hard-dataset ground-truth validator
  hard_metrics.py         hard-run metrics (pair / type / position slices)
scripts/                   dataset generation, API evaluation, summaries and report builders
  generate_dataset.py       full v2.0.0 dataset generation
  generate_hard_datasets.py  additive hard pilot generation
  run_inference.py          API/vLLM runner
  evaluate_hard.py          hard-run metrics
  build_api_evaluation_summary.py  API evaluation summary
  build_hard_quality_report.py     hard-dataset quality report
  build_walkthrough.py      four real eval examples
  build_public_site_data.py website data payloads
docs/                      specification, protocol, dataset card, hard pilot notes/results
site/                      static bilingual website (HTML/CSS/JS, no external CDN)
reports/                   lightweight reports and evaluation summaries
tests/                     pytest unit tests (no model weights required)
templates/                 prompt template library
```

## Reproduce

```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
pip install -e ".[tokenizers,dev]"

# Generate and validate v2.0.0 (needs local Qwen tokenizer directories)
python scripts/generate_dataset.py --out dataset_v2.0.0 --workers 24
python -m llm_rtf.validate --dataset dataset_v2.0.0 \
  --tokenizer-path /path/to/Qwen2.5-7B-Instruct \
  --report reports/dataset_validation_report.json --fail-on-error

# Evaluate any OpenAI-compatible API directly (deployment-aware)
export LLM_RTF_API_KEY=...   # or --api-key; the key is never written to disk
python -m llm_rtf.evaluate --dataset dataset_v2.0.0 --probe P1 \
  --model qwen3.8-27b --endpoint https://api.example.com/v1 \
  --reasoning-effort none --max-output-tokens 65536 \
  --run-id qwen38_api_p1 --run-label qwen38-api \
  --serving-metadata '{"quantization":"bf16","tp":4,"engine":"vllm"}' \
  --concurrency 16 --out runs

# Aggregate API runs from manifests
python scripts/summarize_api_runs.py --runs-dir runs --out summary/api_summary.json
```

`python -m llm_rtf.evaluate` and `scripts/run_inference.py` share the same
API-capable client and store per-request `max_tokens`, dataset metadata, response
`model` and `system_fingerprint` with every result row. P1–P3 use fixed budgets
(128/64/128). P4 uses `expected_output_tokens + 1024` by default;
`--p4-expected-tokens-file` supplies tokenizer-specific counts (Gemma 4 in the
current run), and exact-prefix `finish_reason=length` rows can be retried with an
escalated budget via `--p4-rescue-max-retries` (default 2). Items whose budget
exceeds `max_context` or `max_output_tokens` are skipped and counted, never silently
truncated; reports use only the samples actually tested.

### Direct API evaluation details

Every API run writes a `{run_id}.manifest.json` sidecar: endpoint, requested model,
response model(s), `system_fingerprint`, decoding settings, `--reasoning-effort`,
`--extra-body`, `--serving-metadata`, eligibility/skip counts, selected-item hash and
coverage. The API key is only sent in `Authorization: Bearer` and is never written to
results, manifests or summaries.

- **Endpoint:** pass a base URL (`https://host/v1`, `https://host/api/v1`, or
  `http://host:8000`); normalized to `.../chat/completions`.
- **Auth:** `--api-key` or environment `LLM_RTF_API_KEY` / `OPENAI_API_KEY`.
- **Reasoning models:** `--reasoning-effort none` sends the OpenAI-style field and
  records it; `--extra-body` supports vLLM-specific switches.
- **Retries:** transient HTTP 408/425/429/5xx and network/timeout errors are retried
  with exponential backoff; permanent 4xx errors are recorded once as `error` rows and
  excluded from scores.

## Dataset layout

```
dataset_v2.0.0/
  P1_Rare_Token/eval.jsonl
  P2_Binary_Decision/eval.jsonl
  P3_Long_Context_Retrieval/eval.jsonl
  P4_Repetition/eval.jsonl
  dataset_manifest.json
  dataset_metadata.json
  tokenizer_metadata.json
  validation_report.json

dataset_hard_v1/            # additive P2/P3 pilot (not in Git; generated on server)
  P2-Hard/eval.jsonl
  P2-Challenge/eval.jsonl
  P3-Hard/eval.jsonl
  P3-Challenge/eval.jsonl
  dataset_manifest.json
  dataset_metadata.json
  tokenizer_metadata.json
```

The heavy datasets are not committed to Git; integrity is pinned by SHA-256
manifests. Small human-readable examples and the website walkthrough are in
[reports/examples.json](reports/examples.json) and
[reports/walkthrough.json](reports/walkthrough.json).

### Record fields

`sample_id`, `probe_type`, `split` (`"eval"`), `template_id`, `family_id`, `prompt`,
`user_prompt`, `system_prompt`, `expected_answer`, `answer_type`, `context_length`,
`target_position`, `target_token_ids`, `difficulty`, `generation_seed`,
`dataset_version`, `scorer`, `metadata`.

Hard-pilot rows add `metadata.variant`, `task_type`, `difficulty_axes`,
`ground_truth`, `pair_id`, `pair_member`, `pair_role`, `changed_fact`,
`original_answer`, `counterfactual_answer`, `pilot`.

## Scoring

All scoring is deterministic and automatic — no judge model:

| Probe | Scorer | Metric |
|---|---|---|
| P1 | `p1_exact` | exact string match (outer CR/LF trimmed; spaces significant), CER, valid output |
| P2 | `p2_yes_no` | strict normalized `Yes`/`No`; extra words are invalid |
| P3 | `p3_retrieval` | exact string match; per-target accuracy for multi-target; CER |
| P4 | `p4_repetition` | exact sequence match, repetition-count accuracy, format validity, completion |

An HTTP/timeout error is never scored as an incorrect answer; such rows stay in
the raw audit logs and are excluded from aggregates. A response cut off by the output
budget (`finish_reason="length"`) is scored as it stands and reported as
non-completion. In the current API P4 run, exact-prefix length rows were retested 5×
at original budget + 2048 and the majority behaviour kept; all attempts are archived.

## P4 results by repetition count

| Repetition count | n | qwen3.8-27b exact sequence % | qwen3.8-27b completion % | qwen3.8-27b-1 exact sequence % | qwen3.8-27b-1 completion % |
|---:|---:|---:|---:|---:|
| 50 | 4,800 | 38.21 | 98.92 | 44.81 | 99.06 |
| 100 | 200 | 13.0 | 93.5 | 40.0 | 82.0 |
| 200 | 200 | 4.0 | 68.0 | 32.5 | 34.0 |
| 400 | 200 | 2.0 | 83.0 | 32.5 | 35.5 |
| 600 | 200 | 1.0 | 91.0 | 30.0 | 36.0 |
| 800 | 200 | 0.0 | 96.5 | 32.0 | 37.0 |
| 1,000 | 200 | 0.0 | 90.5 | 31.5 | 49.0 |

The full 70-cell grid (repetition count × unit token length, with n, exact-sequence
match, repetition-count accuracy, format validity, completion, mean output tokens, mean
expected tokens, mean latency and truncated count) is in
[reports/evaluation_summary.json](reports/evaluation_summary.json) under
`evaluation.models[model].probes.P4`.

## Tests

```bash
pip install -e ".[dev]"
pytest -q
```

The unit tests cover design constants, eval-only counts and length floors, the P4
grid, deterministic sample IDs, all four scorers, the P4 reconstruction rule,
API evaluation, hard-dataset validation/metrics and the bilingual site data. They do
not require model weights.

## Citation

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
  year = {2026}
}
```

## License

Code and documentation: [MIT](LICENSE). Benchmark prompts and derived summary
data are released for research use under the same terms. Third-party model weights
remain under their own licenses (Qwen2.5 / Qwen3 are Apache-2.0).
