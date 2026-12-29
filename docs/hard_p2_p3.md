# P2 / P3 Hard & Challenge Pilot (additive to v2.0.0)

This document records the design and validation of the additive hard datasets.
The original `dataset_v2.0.0` P2/P3 items and the official `p2_yes_no` /
`p3_retrieval` scoring definitions are **not modified or replaced**.

## Dataset layout

Generated on the data server at `/home/dzy/LLM-RTF-Benchmark/dataset_hard_v1/`:

```
dataset_hard_v1/
  P2-Hard/eval.jsonl        200 samples = 100 counterfactual pairs
  P2-Challenge/eval.jsonl   200 samples = 100 counterfactual pairs
  P3-Hard/eval.jsonl        200 samples = 100 counterfactual pairs
  P3-Challenge/eval.jsonl   200 samples = 100 counterfactual pairs
  dataset_manifest.json     per-file SHA-256 / byte counts / variant metadata
  dataset_metadata.json     design, version labels, compatibility notes
  tokenizer_metadata.json   Qwen2.5 primary + Qwen3 secondary fingerprints
```

Version labels: `P2-Hard-v1`, `P2-Challenge-v1`, `P3-Hard-v1`, `P3-Challenge-v1`.
Dataset-level identifier: `hard-p2-p3-v1`. `split="eval"` is kept for pipeline
compatibility; `metadata.pilot=true` identifies the pilot and `metadata.pair_id`
identifies counterfactual pairs (both members always share the same split).

## P2-Hard-v1 (200 samples, 100 pairs)

Three task types, balanced across the 100 pairs:

| Task type | Count | Design |
|---|---:|---|
| `conflicting_evidence` | 68 | 6 records: earlier approval, rejection due to security violation, override rule, restoration-only-if-cleared rule, unresolved-keeps-rejection rule, current violation status; counterfactual flips the current status. |
| `multi_hop_condition` | 66 | 4 rules (production → hardware inspection → firmware approval → security audit; Rule 4 states these three conditions are the only requirements) + node records; counterfactual flips one of the four key conditions. Rule/record order is shuffled per pair. |
| `temporal_state` | 66 | 4–6 dated state changes (approved/suspended), an explicit eligibility rule (most recent status on the question date; a change takes effect on its date) + question on a specific date; counterfactual moves the question date across one state transition. |

Yes/No is exactly 100 / 100. Distractor notes: 0 / 4 / 8 / 12 (50 each).
Rules and questions were rewritten to state eligibility criteria explicitly, and
the output instruction is "Output exactly one word: Yes or No. Do not use Markdown,
bold, quotes, punctuation, code blocks, or any explanation."
Context lengths 8,192 / 16,384 / 32,768 are balanced across pairs (mean ≈ 19,087 tokens).
`changed_fact` is recorded per pair; the pair's question, distractor count and
position are identical on both sides.

## P2-Challenge-v1 (200 samples, 100 pairs)

Single task type `rule_precedence`: three priority levels — General Rule
(failed inspection rejected), Exception (emergency waiver exempts the node from
the inspection requirement), Restriction (security failure rejected; waiver
cannot override). The prompt explicitly states the priority order and the
application order: **start with General Rule, let Exception override it when
Exception applies, then let Restriction override both when Restriction applies; a
node is deployable exactly when no rule rejects it.** The question asks "Is
<node> eligible for deployment? Answer Yes exactly when no rule rejects it." The
output instruction is "Output exactly one word: Yes or No. Do not use Markdown,
bold, quotes, punctuation, code blocks, or any explanation."
Rule order is shuffled per pair. The counterfactual flips only `security_failure`
(No ↔ Yes), while failed-inspection and waiver facts stay fixed. Yes/No 100 / 100.
Earlier prompt versions were discarded; results in `docs/hard_pilot_results.md`
use this unambiguous prompt.

## P3-Hard-v1 (200 samples, 100 pairs)

Three task types:

| Task type | Count | Design |
|---|---:|---|
| `cross_record_join` | 68 | 2–5 record join chain (`station → batch → manifest → bridge(s) → code`) plus a similar-but-wrong decoy chain using a near-duplicate station name (`Orion`/`Orlon`) and different refs. Counterfactual changes only the final code. |
| `near_duplicate` | 66 | Four highly similar records: exact target, swapped batch, revised batch `-R`, near-duplicate station name with the same batch. Counterfactual changes only the target code. |
| `multi_target` | 66 | 2–8 target stations in one batch; output codes in exact requested order separated by comma+space. Counterfactual changes only the last target's code. |

Join depths 2/3/4/5 are balanced for cross-record joins; target counts 2–8 are
balanced for multi-target items. All records are checked to appear exactly once
in the rendered prompt, and the target code must not appear in the decoy chain
or in any single station record. **P3 prompts explicitly require output using
letters and digits only, with no punctuation, quotes, Markdown, or other symbols**
(multi-target allows only the comma-and-space separator); the previous P3 prompt
version and results were discarded and regenerated.

## P3-Challenge-v1 (200 samples, 100 pairs)

Single task type `conditional_versioned_retrieval`: 3 versions per station/batch
with `active` / `withdrawn` statuses; answer is the highest-revision active code.
Counterfactual changes only the revision-3 code. Distractor records use other
stations/batches and never duplicate the target station+batch. The prompt
explicitly requires letters and digits only with no symbols; the previous version
and its results were discarded and regenerated.

## Shared metadata and counterfactual pairs

Every row carries:

- `metadata.variant`, `metadata.tier` (`hard` / `challenge`), `metadata.task_type`
- `metadata.difficulty_axes`: task_type, join_depth, target_count, n_distractors,
  evidence_count, context_length, position_pct
- `metadata.ground_truth`: `{answer, spec, key_facts}` from the structured
  underlying data used to render the prompt
- `metadata.pair_id`, `pair_member` (`a`/`b`), `pair_role` (`original` /
  `counterfactual`), `changed_fact`, `original_answer`, `counterfactual_answer`
- `metadata.n_distractors`, `n_evidence_records`, `join_depth`, `target_count`,
  `answer_length`, `split`, `pilot`

Each pair changes exactly one key fact in the structured spec and exactly one
record (or the question) in the rendered prompt; the expected answer always
changes. `original_answer` / `counterfactual_answer` are filled on both members.

## Compatibility with the existing pipeline

- Record schema is the v2.0.0 schema; `probe_type` is `P2`/`P3`, scorer names
  stay `p2_yes_no` / `p3_retrieval`, answer format stays strict `Yes`/`No` and
  exact retrieval strings.
- `llm_rtf.evaluate` / `scripts/run_inference.py` accept `--variant <label>`
  (e.g. `--dataset dataset_hard_v1 --variant P2-Hard-v1 --probe P2`).
- `--sample-n` selection is pair-safe for paired datasets: both members of a
  selected pair are always kept together.
- `scripts/evaluate_hard.py` reads run manifests/results and reports strict
  overall / difficulty / type-wise accuracy, Yes/No balance, counterfactual Pair
  Accuracy, evidence-position sensitivity, P3 per-target / join / near-duplicate
  / multi-target / versioned accuracy, and metadata means/distributions.
- Existing v2.0.0 evaluation, manifests and site data are untouched; original
  P1/P4 code and data are untouched.

## Generation and validation commands

```bash
export PYTHONPATH=src
python scripts/generate_hard_datasets.py \
  --out /home/dzy/LLM-RTF-Benchmark/dataset_hard_v1
python -m llm_rtf.hard_validate \
  --dataset /home/dzy/LLM-RTF-Benchmark/dataset_hard_v1 \
  --tokenizer-path /home/dzy/apex4-sdc/models/qwen2.5-7b-instruct-bf16 \
  --out reports/hard_validation_report.json
python scripts/build_hard_quality_report.py \
  --dataset /home/dzy/LLM-RTF-Benchmark/dataset_hard_v1 \
  --validation reports/hard_validation_report.json \
  --out reports/hard_quality_report.json

# Evaluate a variant (same API runner; pair-safe selection):
LLM_RTF_API_KEY=... python scripts/run_inference.py \
  --dataset /home/dzy/LLM-RTF-Benchmark/dataset_hard_v1 \
  --variant P2-Hard-v1 --probe P2 --split eval \
  --model qwen3.8-27b --endpoint http://10.130.15.29:9862/v1 \
  --reasoning-effort none --max-context 262144 \
  --run-id hard_p2 --run-label qwen38-hard-p2 --out runs_hard --concurrency 16

# Aggregate metrics (strict exact match + type / pair / position slices):
python scripts/evaluate_hard.py --runs-dir runs_hard --out reports/hard_evaluation_p2.json
```

## Pilot results — quality report

Validation and quality summaries are in
[reports/hard_validation_report.json](../reports/hard_validation_report.json) and
[reports/hard_quality_report.json](../reports/hard_quality_report.json).

| Variant | Samples | Pairs | Mean prompt tokens | Mean join depth | Yes/No | Distractors 0/4/8/12 | Ground-truth pass | Errors |
|---|---:|---:|---:|---:|---|---|---:|---:|
| P2-Hard-v1 | 200 | 100 | 19,087.36 | — | 100 / 100 | 50 / 50 / 50 / 50 | 100% (200/200) | 0 |
| P2-Challenge-v1 | 200 | 100 | 19,005.44 | — | 100 / 100 | 50 / 50 / 50 / 50 | 100% (200/200) | 0 |
| P3-Hard-v1 | 200 | 100 | 19,087.36 | 1.85 (cross-join 2–5) | — | 50 / 50 / 50 / 50 | 100% (200/200) | 0 |
| P3-Challenge-v1 | 200 | 100 | 19,005.44 | 2.0 | — | 50 / 50 / 50 / 50 | 100% (200/200) | 0 |

All 800 rows passed independent ground-truth recomputation; 0 duplicate prompts;
0 context-length errors; 400/400 pairs pass single-fact-change checks and answer
change checks. The full pytest regression suite passes with the new code
(71 tests including the new hard-dataset tests).

### Diagnostics from the first API smoke runs

- 2-item paired smoke run of P2-Hard-v1 (qwen3.8-27b): 2/2 exact, pair accuracy
  100% (small sample; only an API-path check).
- 4-item paired smoke run of P3-Hard-v1 (qwen3.8-27b): showed real difficulty
  from the near-duplicate decoy chain — the model answered the exact-station
  chain correctly in one member but followed the `Lyra`→`Lvra` decoy chain in
  the counterfactual member (`7EQNF` instead of `4GG30`). That is the intended
  behaviour for the difficulty pilot.

The full 200-sample pilot has now been evaluated on both API deployments. Results
and analysis are in [docs/hard_pilot_results.md](hard_pilot_results.md),
[reports/hard_pilot_analysis.json](../reports/hard_pilot_analysis.json) and
[reports/hard_evaluation.json](../reports/hard_evaluation.json).
