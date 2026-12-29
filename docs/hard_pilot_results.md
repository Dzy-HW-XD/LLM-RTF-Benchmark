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
| P2-Hard-v1 | P2 | 67.50% | 35.00% | 85.50% | 72.00% |
| P2-Challenge-v1 | P2 | 98.50% | 97.00% | 90.00% | 80.00% |
| P3-Hard-v1 | P3 | 94.00% | 92.00% | 99.00% | 99.00% |
| P3-Challenge-v1 | P3 | 92.00% | 84.00% | 99.50% | 99.00% |

"pair acc" is counterfactual Pair Accuracy: a pair counts as correct only when
**both** members are strictly exact-match correct.

## P2-Hard-v1

Task types (pairs): conflicting evidence 34, multi-hop condition 33, temporal state 33.
Yes/No expected balance is 100/100. Rules state the decision criteria explicitly;
the answer instruction is **"Output exactly one word: Yes or No. Do not use
Markdown, bold, quotes, punctuation, code blocks, or any explanation."**

| Model | Overall | Type-wise | Pair acc | Pair outcomes (0/1/2 correct) |
|---|---:|---|---:|---|
| qwen3.8-27b | 67.50% | conflicting 69.12%, multi-hop 63.64%, temporal 69.70% | 35.00% | 11 / 43 / 35 |
| qwen3.8-27b-1 | 85.50% | conflicting 95.59%, multi-hop 100.00%, temporal 60.61% | 72.00% | 0 / 28 / 72 |

Observations:

- The stricter output format eliminated all format-only errors for both models:
  qwen3.8-27b's score rises from 56.0% to 67.5% (Pair 25% → 35%) purely by removing
  Markdown/explanation failures; predicted Yes/No is 35/165 (still No-biased).
- qwen3.8-27b-1 is 85.5% (Pair 72%); multi-hop is 100%, conflicting evidence 95.59%,
  but temporal state drops to 60.61% (Pair 24.24%), the clear weak point.
- All remaining errors are semantic; 0 format-only errors.

## P2-Challenge-v1

Rule precedence: General Rule (failed inspection rejected), Exception (emergency
waiver exempts the node from inspection), Restriction (security failure rejected;
waiver cannot override). The prompt states the priority/application order, the
eligibility criterion ("a node is deployable exactly when no rule rejects it"), and
the same one-word output constraint.

| Model | Overall | Pair acc | Pair outcomes (0/1/2 correct) | Predicted Yes / No |
|---|---:|---:|---|---|
| qwen3.8-27b | 98.50% | 97.00% | 97 / 3 / 0 | 97 / 103 |
| qwen3.8-27b-1 | 90.00% | 80.00% | 80 / 20 / 0 | 80 / 120 |

Observations:

- qwen3.8-27b reaches 98.5% (Pair 97%), with only 3 semantic errors and 0 format
  errors; qwen3.8-27b-1 is 90.0% (Pair 80%), 20 semantic errors, all on
  Yes-expected samples (still tends to answer No when the emergency waiver should
  make the node eligible).
- Combined with the earlier runs, this confirms P2-Challenge was previously hard
  mainly due to ambiguous wording; with explicit rules and format, qwen3.8-27b is
  near ceiling and qwen3.8-27b-1 retains a real waiver-exception failure mode.

## P3-Hard-v1

Task types (pairs): cross-record join 34, near-duplicate 33, multi-target 33.
The prompt explicitly requires letters and digits only, no punctuation, quotes,
Markdown or other symbols (multi-target allows only the comma+space separator).

| Model | Overall | Cross-record join | Near duplicate | Multi-target complete | Pair acc |
|---|---:|---:|---:|---:|---:|
| qwen3.8-27b | 94.00% | 85.29% | 100.00% | 96.97% | 92.00% |
| qwen3.8-27b-1 | 99.00% | 100.00% | 100.00% | 96.97% | 99.00% |

Observations:

- qwen3.8-27b: 12 wrong, 1 format-only and 11 semantic, mostly cross-record join.
- qwen3.8-27b-1 remains at ceiling (99%); only one 8-target multi-target sample
  is wrong.

## P3-Challenge-v1

Conditional versioned retrieval with 3 versions per station/batch, statuses
active/withdrawn, answer = highest active revision code; the prompt requires
letters and digits only with no symbols.

| Model | Overall | Pair acc | Failure split |
|---|---:|---:|---|
| qwen3.8-27b | 92.00% | 84.00% | 16 wrong: 12 format-only, 4 semantic |
| qwen3.8-27b-1 | 99.50% | 99.00% | 1 wrong (semantic) |

Observations:

- qwen3.8-27b: 16 errors, 12 still format-only (Markdown `**code**` style) and 4
  semantic; qwen3.8-27b-1 is 99.5% (Pair 99%).

## Key takeaways

1. **Explicit one-word P2 output constraint removes format noise completely:**
   qwen3.8-27b P2-Hard 56.0% → 67.5% (Pair 25% → 35%), P2-Challenge 90.0% →
   98.5% (Pair 80% → 97%); both models have 0 format-only errors on P2.
2. **P2 question/rule clarity was the key factor** for P2-Challenge: it moved from
   ~50% (all No) to 98.5% / 90.0% after explicit rule precedence and eligibility.
3. **Remaining P2 errors are semantic and Yes-biased:** qwen3.8-27b still answers
   No too often (35 Yes / 165 No on P2-Hard); qwen3.8-27b-1's weak point is
   temporal state (60.61%, Pair 24.24%) and waiver-exception cases on Challenge.
4. **P3-Hard/P3-Challenge still do not separate qwen3.8-27b-1** (99% / 99.5%);
   qwen3.8-27b reaches 94% / 92%, with the remaining gap mostly cross-record join
   and some Markdown formatting on P3-Challenge.

## Audit files

- Raw runs: `/home/dzy/rtf_quickcheck/hard_pilot_runs/` (8 run IDs, 200 rows each,
  manifests with model/fingerprint/endpoint/decoding provenance).
- Analysis: `reports/hard_pilot_analysis.json`
- Evaluation summary: `reports/hard_evaluation.json`
- Dataset quality: `reports/hard_quality_report.json`
