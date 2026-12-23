# LLM-RTF Benchmark

**A 20,000-sample, reproducible prompt-probe suite for studying the behaviour of LLM inference systems.**

[![Website](https://img.shields.io/badge/website-Swarm-1f5c43)](https://bzz.limo/bzz/d27ace62ce3b8fb26c4142e6708979b33d3caa42aee5edf9fa8acdb7d8e81cc4/)
[![Dataset](https://img.shields.io/badge/dataset-v1.0.0-18201c)](SPECIFICATION.md)
[![License](https://img.shields.io/badge/license-MIT-d97745)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-345c8a)](pyproject.toml)

LLM-RTF probes four edges of inference behaviour — **rare-token reproduction**,
**long-context binary decision**, **long-context retrieval** and **repetition** —
with deterministic prompts, exact token-length control and automatic scoring.
It is an independent extension inspired by the probe families in
*Fingerprinting Inference Systems of Large Language Models*
([arXiv:2605.29979](https://arxiv.org/abs/2605.29979)), not a reproduction of
that paper's dataset. Version 1 contains no Reduction-DAG, logit, hidden-state or
classifier experiments.

## At a glance

| Probe | Task | Samples | Context lengths (tokens) |
|---|---|---:|---|
| **P1 Rare Token** | Reproduce an exact rare string of 1–8 tokens | 5,000 | 128 · 512 · 2,048 · 8,192 |
| **P2 Long-context Binary Decision** | Yes/No from evidence in a long archive | 8,000 | 2,048 → 65,536 |
| **P3 Long-context Retrieval** | Exact single, multi-target or conditional lookup | 4,000 | 2,048 → 65,536 |
| **P4 Repetition** | Repeat a unit 10–200 times in a declared format | 3,000 | short prompt, long output |
| **Total** | | **20,000** | |

Splits: **14,000 train / 3,000 validation / 3,000 test**. Train, validation and
test use disjoint template wording, semantic lexicons (stations, protocols,
sectors, batch ranges, repetition words) and family IDs. Every prompt is
length-exact under the primary Qwen2.5 tokenizer: `context_length` is measured
on the fully rendered chat template (system + user + assistant header), and the
validator re-tokenizes every record.

All 20,000 samples pass the integrity checks: unique IDs and prompt SHA-256
hashes, exact rendered context lengths, intact evidence, zero template-family
split leakage, zero errors. The heavy JSONL dataset (~4.2 GB) stays on the data
server; this repository carries code, small reports, the website and a few
examples.

## Website and links

- **Live website (Swarm, content-addressed):** https://bzz.limo/bzz/d27ace62ce3b8fb26c4142e6708979b33d3caa42aee5edf9fa8acdb7d8e81cc4/
  (reference `d27ace62ce3b8fb26c4142e6708979b33d3caa42aee5edf9fa8acdb7d8e81cc4`).
  The same files are in [site/index.html](site/index.html); publication details and
  mirror gateways are in [reports/publication.json](reports/publication.json).
- **Bilingual:** use the header toggle (中文 / EN) or append `?lang=zh` / `?lang=en`
  to the website URL. The choice is remembered in the browser. Dataset prompts and
  expected answers stay in their original English — only the site interface,
  labels and captions are translated. Chinese README: [README.zh-CN.md](README.zh-CN.md).
- **Source:** https://github.com/Dzy-HW-XD/LLM-RTF-Benchmark

## What is included

```
.
├── src/llm_rtf/             Python package
│   ├── config.py            frozen design constants (counts, lengths, taxonomies)
│   ├── tokenizers.py        Qwen tokenizer loading, fingerprints, token-stable filler
│   ├── generate.py          deterministic generation of P1–P4 + CLI
│   ├── validate.py          structural and token-length validator
│   ├── scoring.py           four deterministic scorers
│   └── evaluate.py          OpenAI-compatible evaluation client
├── scripts/
│   ├── generate_dataset.py  parallel full-dataset generation + SHA-256 manifest
│   ├── run_inference.py     server-side vLLM evaluation runner
│   ├── summarize_runs.py    aggregate raw outputs into a compact public summary
│   └── build_site_data.py   build website data payloads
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

# 1. Generate one probe/split preview (needs local Qwen tokenizer directories)
python -m llm_rtf.generate --probe P2 --split test --limit 10 \
  --out preview/P2_test_preview.jsonl \
  --primary-tokenizer /path/to/Qwen2.5-7B-Instruct \
  --secondary-tokenizer /path/to/Qwen3-30B-A3B-Instruct-2507

# 2. Generate the full 20,000-sample dataset on the data server
python scripts/generate_dataset.py --out dataset_v1.0.0 --workers 24

# 3. Validate (re-tokenize every rendered prompt)
python -m llm_rtf.validate --dataset dataset_v1.0.0 \
  --tokenizer-path /path/to/Qwen2.5-7B-Instruct \
  --report reports/dataset_validation_report.json --fail-on-error

# 4. Evaluate a served model (vLLM OpenAI-compatible endpoint)
python -m llm_rtf.evaluate --dataset dataset_v1.0.0 --probe P2 --split test \
  --model Qwen2.5-7B-Instruct --endpoint http://127.0.0.1:18001 \
  --run-id qwen25_p2_test --max-context 32768 --out runs

# 5. Score / aggregate
python -m llm_rtf.score --input runs/your_run.results.jsonl
python scripts/summarize_runs.py
```

The server-side helper `scripts/run_inference.py` is the runner used for the
published results (the package `evaluate` command is the cleaned-up equivalent).
Both require the dataset on the machine running the evaluation.

## Published evaluation

Results are **measured, not illustrative**: both models were served locally with
vLLM 0.29.0, prompted with the test split only, temperature 0.0, top-p 1.0, seed
20261222. Raw responses, finish reasons, usage and latency were recorded on the
server; the website and [reports/evaluation_summary.json](reports/evaluation_summary.json)
show aggregate metrics.

- **Qwen2.5-7B-Instruct** (BF16, 32,768-token window): all P1 and P4 test
  items; P2/P3 only for context lengths that fit together with the output budget
  (2,048 / 8,192 / 16,384). 32K and 64K P2/P3 items are skipped and reported as
  skipped — prompts are never truncated.
- **Qwen3-30B-A3B-Instruct-2507** (BF16, served with an 81,920-token window,
  tensor parallel 2): full P1–P4 test set, including 65,536-token prompts.

Exact numbers, per-length breakdowns and the eligibility rule are in the
evaluation summary and on the website.

### Headline results (test split, exact match %)

| Probe | Qwen2.5-7B-Instruct | n | Qwen3-30B-A3B-Instruct-2507 | n |
|---|---:|---:|---:|---:|
| P1 Rare Token | 29.47 | 750 | 77.60 | 750 |
| P2 Binary Decision | 89.67 | 600 | 92.75 | 1,200 |
| P3 Retrieval | 98.06 | 360 | 99.67 | 600 |
| P4 Repetition (exact sequence) | 37.33 | 450 | 51.33 | 450 |

Qwen2.5 P2/P3 cover 2K/8K/16K only; Qwen3 covers 2K–64K. P4's 6,144-token
output budget and the prompt-wording correction are documented in
[docs/evaluation_protocol.md](docs/evaluation_protocol.md) and
[docs/p4_prompt_correction.md](docs/p4_prompt_correction.md).

## Dataset layout

```
dataset_v1.0.0/
  P1_Rare_Token/{train,validation,test}.jsonl
  P2_Binary_Decision/{train,validation,test}.jsonl
  P3_Long_Context_Retrieval/{train,validation,test}.jsonl
  P4_Repetition/{train,validation,test}.jsonl
  dataset_manifest.json     per-file SHA-256 and byte counts
  dataset_metadata.json
  tokenizer_metadata.json
  validation_report.json
```

The dataset is intentionally not committed to Git. A small, human-readable slice
of test-set targets is in [reports/examples.json](reports/examples.json) and is
rendered by the website. Ask the data-server administrator for the full JSONL
files; their integrity is pinned by the SHA-256 manifest.

### Record fields (summary)

`sample_id`, `probe_type`, `split`, `template_id`, `family_id`, `prompt`,
`user_prompt`, `system_prompt`, `expected_answer`, `answer_type`,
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
in the raw audit logs and excluded from aggregates.

## Tests

```bash
pip install -e ".[dev]"
pytest -q
```

The unit tests cover design constants, split schedules, deterministic sample IDs,
stratified length allocation, all four scorers and the P4 reconstruction rule.
They do not require model weights.

## Citation

If you use this benchmark, please cite the repository and the paper that inspired
the probe families:

```bibtex
@misc{llmrtf2026,
  title  = {LLM-RTF Benchmark: Prompt Probes for Inference-System Behaviour},
  author = {LLM-RTF Benchmark contributors},
  year   = {2026},
  note   = {Version 1.0.0, https://github.com/Dzy-HW-XD/LLM-RTF-Benchmark}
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
