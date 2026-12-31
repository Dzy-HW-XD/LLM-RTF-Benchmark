# P2 / P3 Hard & Challenge v2 Pilot (additive to v2.0.0)

This is a second additive hard pilot (`dataset_hard_v2`), separate from the
original `dataset_v2.0.0` and from `dataset_hard_v1`. It exists because after
making v2.0.0 P2/P3 output formats explicit, both API models still scored
99.5%–99.95%; difficulty had to come from **structure**, not formatting or
ambiguity.

Every prompt states the output format explicitly:

- P2: `Output exactly one word: Yes or No. Do not use Markdown, bold, quotes, punctuation, code blocks, or any explanation.`
- P3 single code: `Reply with only the code, preserving its characters exactly (including any hyphen); do not add a trailing period, quotes, Markdown, or any extra text or symbols.`
- P3 multi code: `Reply with only the codes in exactly this order, preserving each code exactly, separated by a comma and a space; do not add a trailing period, quotes, Markdown, or any extra text or symbols; the comma and space separator is the only added punctuation.`
- P3 reverse station: `Reply with only the station name, with no quotes, punctuation, Markdown, or extra text.`

## Dataset layout

Generated on the data server at `/home/dzy/LLM-RTF-Benchmark/dataset_hard_v2/`:

```
dataset_hard_v2/
  P2-Hard-v2/eval.jsonl        200 samples = 100 counterfactual pairs
  P2-Challenge-v2/eval.jsonl   200 samples = 100 counterfactual pairs
  P3-Hard-v2/eval.jsonl        200 samples = 100 counterfactual pairs
  P3-Challenge-v2/eval.jsonl   200 samples = 100 counterfactual pairs
  dataset_manifest.json
  dataset_metadata.json
  tokenizer_metadata.json
```

Dataset-level identifier: `hard-p2-p3-v2`. Each variant keeps `split="eval"` and
`metadata.pilot=true`; `pair_id` identifies counterfactual pairs.

## P2-Hard-v2 (200 samples, 100 pairs)

Three task types (balanced across pairs):

| Task type | Count | Design |
|---|---:|---|
| `multi_entity_chain` | 68 | 3 rules + sector certification + node records (permit/beacon/waiver); counterfactual flips permit validity. |
| `conflicting_revisions` | 66 | Revision 1 approval, Revision 2 rejection, rule that restoration requires clearing security violation, Revision 3 current status; counterfactual flips Revision 3 status. |
| `temporal_overlap` | 66 | 5–7 dated approved/suspended events, including adjacent/near dates; rule states most recent status on the question date and later-listed wins on a tie; counterfactual moves question date across a transition. |

Yes/No expected 100/100; distractors 0/4/8/12 balanced.

## P2-Challenge-v2 (200 samples, 100 pairs)

`rule_precedence_multi`: General Rule (failed inspection rejected), Exception
(emergency waiver exempts inspection), two Restrictions (security failure
rejected; deployment freeze rejected; waiver cannot override either). Explicit
priority: Restriction > Exception > General Rule, applied in order; deployable
iff no rule rejects. Counterfactual flips only `security_failure`.

## P3-Hard-v2 (200 samples, 100 pairs)

| Task type | Count | Design |
|---|---:|---|
| `deep_alias_join` | 68 | 5-hop chain `station → batch_ref → manifest_ref → bridge → bridge2 → code`, plus a near-duplicate station decoy chain sharing the same bridge names but a different code; counterfactual changes only final code. |
| `versioned_conflict` | 66 | Same station+batch with revisions 1–4 and mixed active/withdrawn/deprecated statuses, plus other batches and near-duplicate station records; answer highest active revision code; counterfactual changes revision 3 code. |
| `multi_target_deep` | 66 | 5–8 target stations in one batch; each target has a near-duplicate station distractor; strict ordered comma+space output; counterfactual changes last target's code. |

## P3-Challenge-v2 (200 samples, 100 pairs)

`reverse_versioned`: 4 stations share a batch with multiple revisions/statuses;
the model must return the station that holds a target code at its highest active
revision. Counterfactual adds a higher active revision of that code for a
different station, changing the answer.

## Validation and quality

All 800 rows pass independent ground-truth recomputation, 400/400 pairs pass
single-key-fact-change checks, 0 duplicate prompts, 0 context-length errors,
0 validation errors. Full reports:
`reports/hard_v2_validation_report.json`, `reports/hard_v2_quality_report.json`,
`reports/hard_v2_dataset_manifest.json`, `reports/hard_v2_dataset_metadata.json`.

## Model results

Full 200-sample evaluation on both API deployments (1,600 responses, 0 errors):
see [docs/hard_v2_pilot_results.md](hard_v2_pilot_results.md) and
`reports/hard_v2_pilot_analysis.json`.

## Compatibility

Same schema/scorers as v2.0.0; `--variant <label>` selects the directory
(`P2-Hard-v2`, `P2-Challenge-v2`, `P3-Hard-v2`, `P3-Challenge-v2`). Existing
hard-v1 and v2.0.0 datasets are untouched. `scripts/evaluate_hard_v2.py` emits
the same metrics as `evaluate_hard.py`.
