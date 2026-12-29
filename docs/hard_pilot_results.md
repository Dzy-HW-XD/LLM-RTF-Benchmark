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
| P2-Hard-v1 | P2 | 56.00% | 25.00% | 88.00% | 77.00% |
| P2-Challenge-v1 | P2 | 90.00% | 80.00% | 90.50% | 81.00% |
| P3-Hard-v1 | P3 | 94.00% | 92.00% | 99.00% | 99.00% |
| P3-Challenge-v1 | P3 | 92.00% | 84.00% | 99.50% | 99.00% |

"pair acc" is counterfactual Pair Accuracy: a pair counts as correct only when
**both** members are strictly exact-match correct.

## P2-Hard-v1

Task types (pairs): conflicting evidence 34, multi-hop condition 33, temporal state 33.
Yes/No expected balance is 100/100. Rules now explicitly state the decision
criteria: the security-violation status rule includes "if unresolved, rejection
remains in effect"; the multi-hop rules state the three conditions are the only
requirements; the temporal rule states eligibility is the most recent status on
the question date.

| Model | Overall | Type-wise | Pair acc | Pair outcomes (0/1/2 correct) |
|---|---:|---|---:|---|
| qwen3.8-27b | 56.00% | conflicting 63.24%, multi-hop 43.94%, temporal 60.61% | 25.00% | 12 / 63 / 25 |
| qwen3.8-27b-1 | 88.00% | conflicting 94.12%, multi-hop 100.00%, temporal 69.70% | 77.00% | 0 / 23 / 77 |

Observations:

- qwen3.8-27b-1 improves to 88% (Pair 77%) after the rule clarifications;
  multi-hop condition reaches 100%, while temporal state remains the weak point
  (69.70%, pair 42.42%).
- qwen3.8-27b stays at 56% (Pair 25%); errors are still dominated by Yes-expected
  samples (predicted 26 Yes / 118 No; 38 format-only, 50 semantic).
- Both models' remaining P2-Hard errors are concentrated in temporal state.

## P2-Challenge-v1

Rule precedence: General Rule (failed inspection rejected), Exception (emergency
waiver exempts the node from the inspection requirement), Restriction (security
failure rejected; waiver cannot override). The prompt explicitly states the
priority order and "A node is deployable exactly when no rule rejects it." The
previous implicit-priority prompt and its results were discarded.

| Model | Overall | Pair acc | Pair outcomes (0/1/2 correct) | Predicted Yes / No |
|---|---:|---:|---|---|
| qwen3.8-27b | 90.00% | 80.00% | 8 / 12 / 80 | 81 / 118 |
| qwen3.8-27b-1 | 90.50% | 81.00% | 0 / 19 / 81 | 81 / 119 |

Observations:

- After the rules were made unambiguous, both models moved from ~50% (all `No`)
  to ~90% (Pair 80–81%), showing the earlier collapse was largely caused by
  ambiguous rule scope and wording, not inability to reason.
- The remaining 19–20 errors are almost all Yes-expected (19/20 and 19/19):
  the models still tend to reject the emergency-waiver exception in a minority of
  samples.
- qwen3.8-27b has 1 format-only error; qwen3.8-27b-1 has 0.

## P3-Hard-v1

Task types (pairs): cross-record join 34, near-duplicate 33, multi-target 33.
The prompt explicitly requires output with letters and digits only, no
punctuation, quotes, Markdown, or other symbols (multi-target allows only the
comma+space separator).

| Model | Overall | Cross-record join | Near duplicate | Multi-target complete | Pair acc |
|---|---:|---:|---:|---:|---:|
| qwen3.8-27b | 94.00% | 85.29% | 100.00% | 96.97% | 92.00% |
| qwen3.8-27b-1 | 99.00% | 100.00% | 100.00% | 96.97% | 99.00% |

Observations:

- qwen3.8-27b: 12 wrong, only 1 format-only and 11 semantic, mostly
  cross-record join (85.29%).
- qwen3.8-27b-1 remains at ceiling (99%); only one 8-target multi-target sample
  is wrong.

## P3-Challenge-v1

Conditional versioned retrieval with 3 versions per station/batch, statuses
active/withdrawn, answer = highest active revision code; the prompt explicitly
requires letters and digits only with no symbols.

| Model | Overall | Pair acc | Failure split |
|---|---:|---:|---|
| qwen3.8-27b | 92.00% | 84.00% | 16 wrong: 12 format-only, 4 semantic |
| qwen3.8-27b-1 | 99.50% | 99.00% | 1 wrong (semantic) |

Observations:

- With explicit no-symbol instructions, qwen3.8-27b rises from 69.5% to 92.0%
  (Pair 54% → 84%); qwen3.8-27b-1 is 99.5% (Pair 99%).
- The remaining gap is mostly strict formatting (12 format-only errors for
  qwen3.8-27b).

## Key takeaways

1. **P2 question/rule clarity materially changes results.** After making the rules
   and questions explicit, P2-Challenge moved from ~50% / Pair 0–7% to ~90% / Pair
   80–81% for both models; P2-Hard moved to 56% / 88% (Pair 25% / 77%). The
   earlier "always No" collapse was mainly ambiguous wording/rule scope.
2. **Remaining P2 failures are concentrated in Yes-expected cases** (temporal state
   for both; multi-hop for qwen3.8-27b; emergency-waiver exceptions for the
   Challenge task).
3. **P3-Hard/P3-Challenge still do not separate qwen3.8-27b-1** (99% / 99.5%).
   qwen3.8-27b reaches 94% / 92%; remaining failures are mostly cross-record join
   and formatting, not versioning logic.
4. **Explicit no-symbol output requirements remove most formatting noise**
   (qwen3.8-27b P3-Challenge format-only errors dropped from 58 to 12).

## Audit files

- Raw runs: `/home/dzy/rtf_quickcheck/hard_pilot_runs/` (8 run IDs, 200 rows each,
  manifests with model/fingerprint/endpoint/decoding provenance).
- Analysis: `reports/hard_pilot_analysis.json`
- Evaluation summary: `reports/hard_evaluation.json`
- Dataset quality: `reports/hard_quality_report.json`
