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
| P2-Challenge-v1 | P2 | 52.00% | 7.00% | 50.00% | 0.00% |
| P3-Hard-v1 | P3 | 94.00% | 92.00% | 99.00% | 99.00% |
| P3-Challenge-v1 | P3 | 92.00% | 84.00% | 99.50% | 99.00% |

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
**The prompt explicitly states the priority order:** Restriction overrides
Exception, and Exception overrides General Rule; when the Exception applies and
no Restriction applies, it overrides the General Rule. Rule order is shuffled;
the counterfactual changes only `security_failure`. The previous implicit-priority
prompt and its results were discarded and the variant was regenerated.

| Model | Overall | Pair acc | Pair outcomes (0/1/2 correct) | Predicted Yes / No |
|---|---:|---:|---|---|
| qwen3.8-27b | 52.00% | 7.00% | 7 / 86 / 7 | 7 / 181 |
| qwen3.8-27b-1 | 50.00% | 0.00% | 0 / 100 / 0 | 0 / 200 |

Observations:

- Even with explicit priority wording, both models still overwhelmingly answer
  `No`; qwen3.8-27b answers Yes only 7/200 times and qwen3.8-27b-1 answers
  No 200/200. The failure is therefore not only a prompt-scope ambiguity.
- Pair Accuracy is 7.00% and 0.00%; qwen3.8-27b has 96 wrong (5 format-only,
  91 semantic), qwen3.8-27b-1 has 100 semantic wrong. Overall accuracy stays
  near 50% only because the dataset is balanced 100 Yes / 100 No.
- Compared with the discarded implicit-priority version (49.5% / 2.0% for
  qwen3.8-27b), explicit priority raises accuracy slightly (52.0% / 7.0%) but
  does not resolve the strong `No` bias or counterfactual failure.

## P3-Hard-v1

Task types (pairs): cross-record join 34, near-duplicate 33, multi-target 33.
The prompt now explicitly requires output with letters and digits only, no
punctuation, quotes, Markdown, or other symbols (multi-target allows only the
comma+space separator). The previous P3 prompts and results were discarded and
regenerated.

| Model | Overall | Cross-record join | Near duplicate | Multi-target complete | Pair acc |
|---|---:|---:|---:|---:|---:|
| qwen3.8-27b | 94.00% | 85.29% | 100.00% | 96.97% | 92.00% |
| qwen3.8-27b-1 | 99.00% | 100.00% | 100.00% | 96.97% | 99.00% |

Observations:

- qwen3.8-27b rises to 94% (Pair 92%) once the no-symbol instruction is explicit:
  12 wrong, only 1 format-only, 11 semantic, mostly cross-record join (85.29%).
- qwen3.8-27b-1 remains 99% (Pair 99%): cross-record join and near duplicates
  are 100%; only one multi-target sample with 8 targets is wrong.
- The explicit no-symbol instruction largely fixed the previous `**CODE**`
  formatting failures, so the remaining gap reflects semantic retrieval difficulty.

## P3-Challenge-v1

Conditional versioned retrieval: 3 versions per station/batch, statuses active /
withdrawn, answer is the highest active revision code. The prompt now explicitly
forbids symbols/quotes/Markdown (letters and digits only). The previous P3 prompts
and results were discarded and regenerated.

| Model | Overall | Pair acc | Failure split |
|---|---:|---:|---|
| qwen3.8-27b | 92.00% | 84.00% | 16 wrong: 12 format-only, 4 semantic |
| qwen3.8-27b-1 | 99.50% | 99.00% | 1 wrong (semantic) |

Observations:

- With the explicit no-symbol instruction, qwen3.8-27b jumps from 69.5% to 92.0%
  and Pair Accuracy from 54% to 84%; its 16 remaining errors are 12 format-only
  and 4 semantic.
- qwen3.8-27b-1 is 99.5% (Pair 99%), with only 1 semantic error.
- The earlier large P3-Challenge gap was mostly strict formatting; once formatting
  is explicitly constrained, versioned retrieval is near-ceiling for both models.

## Key takeaways

1. **P2-Challenge is a genuine counterfactual stress test.** Even after the prompt
   explicitly states Restriction > Exception > General Rule, both models fail almost
   all pairs (7% / 0% pair accuracy) and collapse to `No` even when the
   counterfactual removes the security failure. This exposes a strong prior bias
   toward the "restriction" rule, not merely prompt ambiguity.
2. **P2-Hard still separates models** (54% vs 86%; pair accuracy 21% vs 72%), but
   P2-Hard is sensitive to qwen3.8-27b's `No` bias and strict Yes/No formatting.
3. **P3-Hard / P3-Challenge still do not challenge qwen3.8-27b-1 enough**
   (99% / 99.5%), even with the explicit no-symbol instruction. qwen3.8-27b is
   at 94% / 92%, with the remaining gap mainly in cross-record join and strict
   formatting. Future P3 variants need more ambiguous/conflicting record states or
   multiple plausible chains, not just more targets or versions.
4. **Explicit no-symbol output requirements remove most formatting noise:**
   qwen3.8-27b's P3-Challenge score rises from 69.5% to 92.0% and its
   format-only errors drop from 58 to 12; P3-Hard rises from 91% to 94%. The
   `failure_split` metric still separates format-only from semantic errors.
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
