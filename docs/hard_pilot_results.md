# P2/P3 Hard & Challenge Pilot — Model Evaluation Report

This report covers the **additive pilot** (`dataset_hard_v1`, 800 samples = 400
counterfactual pairs) evaluated on the two current API deployments:

- `qwen3.8-27b` — API alias, upstream `Qwen4-35B-A3B-FP8` (vLLM TP4-EP)
- `qwen3.8-27b-1` — separate vLLM 0.35.0 backend, underlying Qwen3.8-27B

Protocol: OpenAI-compatible API `http://10.130.15.29:9862/v1`,
`reasoning_effort=none`, `temperature=0.0`, `top_p=1.0`, `seed=20261222`,
`max_context=262144`, `max_output_tokens=262144`, concurrency 8. All 200 samples
per variant per model completed with 0 errors; 1,600 total responses. The original
v2.0.0 P2/P3 results are unchanged and are **not** mixed with these numbers.

Raw results and full metrics: `/home/dzy/rtf_quickcheck/hard_pilot_runs/`,
`reports/hard_pilot_analysis.json`, `reports/hard_evaluation.json`.

## Headline results

| Variant | Probe | qwen3.8-27b overall | qwen3.8-27b pair acc | qwen3.8-27b-1 overall | qwen3.8-27b-1 pair acc |
|---|---|---:|---:|---:|---:|
| P2-Hard-v1 | P2 | 54.00% | 21.00% | 86.00% | 72.00% |
| P2-Challenge-v1 | P2 | 49.50% | 2.00% | 50.00% | 0.00% |
| P3-Hard-v1 | P3 | 91.00% | 87.00% | 99.00% | 99.00% |
| P3-Challenge-v1 | P3 | 69.50% | 54.00% | 100.00% | 100.00% |

"pair acc" is counterfactual Pair Accuracy: a pair counts as correct only when
**both** members are strictly exact-match correct.

## P2-Hard-v1

Task types (pairs): conflicting evidence 34, multi-hop condition 33, temporal state 33.
Yes/No expected balance is 100/100.

| Model | Overall | Type-wise | Pair acc | Pair outcomes (0/1/2 correct) |
|---|---:|---|---:|---|
| qwen3.8-27b | 54.00% | conflicting 60.29%, multi-hop 42.42%, temporal 59.09% | 21.00% | 13 / 66 / 21 |
| qwen3.8-27b-1 | 86.00% | conflicting 94.12%, multi-hop 92.42%, temporal 71.21% | 72.00% | 0 / 28 / 72 |

Observations:

- Both models do worse on `temporal_state` (state changes + question date), with
  qwen3.8-27b-1 at 71.21% and qwen3.8-27b at 59.09%.
- qwen3.8-27b often predicts `No` even when the answer is `Yes`:
  predicted 25 Yes / 120 No vs expected 100 / 100; 36 of 92 wrong outputs are
  format-only (e.g. `**Yes**`), 56 are semantic errors.
- qwen3.8-27b-1 has no format-only errors; its 28 errors are all semantic,
  dominated by temporal state (19/28).
- Position sensitivity is modest: qwen3.8-27b 47.5–62.5% across 10–90% positions;
  qwen3.8-27b-1 77.5–95.0%.

## P2-Challenge-v1

Rule precedence: General Rule (failed inspection rejected), Exception (emergency
waiver bypasses inspection), Restriction (waiver cannot override security failure).
Rule order is shuffled; the counterfactual changes only `security_failure`.

| Model | Overall | Pair acc | Pair outcomes (0/1/2 correct) | Predicted Yes / No |
|---|---:|---:|---|---|
| qwen3.8-27b | 49.50% | 2.00% | 3 / 95 / 2 | 2 / 185 |
| qwen3.8-27b-1 | 50.00% | 0.00% | 0 / 100 / 0 | 0 / 200 |

Observations:

- This is the clearest counterfactual failure: both models almost always answer
  `No` regardless of whether the counterfactual removed the security failure.
  qwen3.8-27b answers Yes only 2/200 times; qwen3.8-27b-1 answers No 200/200.
- Pair Accuracy is 2.00% and 0.00%: the models fail to condition on the changed
  security-failure fact when the General Rule and Restriction are present.
- Accuracy is therefore ~50% only because the dataset is balanced 100 Yes / 100 No;
  it does **not** mean the model solved half the task. This is exactly the kind
  of counterfactual sensitivity the hard pilot was designed to measure.
- qwen3.8-27b has 3 format-only errors (`**No**`), 98 semantic errors;
  qwen3.8-27b-1 has 0 format errors and 100 semantic errors.

## P3-Hard-v1

Task types (pairs): cross-record join 34, near-duplicate 33, multi-target 33.

| Model | Overall | Cross-record join | Near duplicate | Multi-target complete | Pair acc |
|---|---:|---:|---:|---:|---:|
| qwen3.8-27b | 91.00% | 94.12% | 84.85% | 93.94% | 87.00% |
| qwen3.8-27b-1 | 99.00% | 100.00% | 100.00% | 96.97% | 99.00% |

Observations:

- qwen3.8-27b-1 remains at ceiling (99%): cross-record joins and near
  duplicates are all solved; only one multi-target sample with 8 targets is wrong.
- qwen3.8-27b drops to 91%: 18 wrong outputs, of which 12 are format-only
  (`**CODE**` or explanation text) and 6 semantic. The 6 semantic errors include
  answering the batch_ref instead of the final code and near-duplicate confusion.
- Multi-target accuracy is high even for 8 targets (100% / 75% for count=8), so
  adding more targets alone is not enough to create separation for these models.
- Pair Accuracy is 87% / 99%; qwen3.8-27b's pair failures are mostly near
  duplicates (pair acc 78.79%) and a few format-only mistakes.

## P3-Challenge-v1

Conditional versioned retrieval: 3 versions per station/batch, statuses active /
withdrawn, answer is the highest active revision code.

| Model | Overall | Pair acc | Failure split |
|---|---:|---:|---|
| qwen3.8-27b | 69.50% | 54.00% | 61 wrong: 58 format-only, 3 semantic |
| qwen3.8-27b-1 | 100.00% | 100.00% | 0 wrong |

Observations:

- qwen3.8-27b-1 solves versioned retrieval perfectly (200/200).
- qwen3.8-27b's strict exact is 69.5%, but almost all of its 61 failures are
  format-only: outputs such as `**4EKLJ**` contain the right code with Markdown
  bold. Only 3 are semantic. This is a strict-formatting effect, not a retrieval
  failure, and is why the report keeps both strict exact and failure-split views.
- Both models understood the active/withdrawn and highest-revision filtering;
  qwen3.8-27b-1 is clearly stronger on strict instruction format.

## Key takeaways

1. **P2-Challenge is a genuine counterfactual stress test.** Both models fail
   almost all pairs (2% / 0% pair accuracy) because they collapse to `No` even when
   the counterfactual removes the security failure. This exposes strong prior bias
   toward the "restriction" rule.
2. **P2-Hard still separates models** (54% vs 86%; pair accuracy 21% vs 72%), but
   P2-Hard is sensitive to qwen3.8-27b's `No` bias and strict Yes/No formatting.
3. **P3-Hard / P3-Challenge did not challenge qwen3.8-27b-1 enough** (99% / 100%).
   The tasks are well-formed but this deployment is strong on deterministic
   record lookup; future P3 variants should focus on more ambiguous/conflicting
   record states or multi-hop joins with multiple plausible chains, not just more
   targets or more versions.
4. **Strict exact match matters for qwen3.8-27b:** 58 of its 61 P3-Challenge
   failures are Markdown formatting (`**code**`), not wrong retrieval. The
   `failure_split` metric separates format-only from semantic errors.
5. **Counterfactual Pair Accuracy is much lower than overall accuracy** on P2
   (21% vs 54% for qwen3.8-27b; 72% vs 86% for qwen3.8-27b-1; 2% vs 49.5% on
   Challenge), showing that overall accuracy can hide systematic failure to respond
   to a changed key fact.

## Audit files

- Raw runs: `/home/dzy/rtf_quickcheck/hard_pilot_runs/` (8 run IDs, 200 rows each,
  manifests with model/fingerprint/endpoint/decoding provenance).
- Analysis: `reports/hard_pilot_analysis.json`
- Evaluation summary: `reports/hard_evaluation.json`
- Dataset quality: `reports/hard_quality_report.json`
