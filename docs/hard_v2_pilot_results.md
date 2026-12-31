# P2/P3 Hard & Challenge v2 Pilot — Model Evaluation Report

This report covers the additive **Hard-v2** pilot (`dataset_hard_v2`, 800 samples =
400 counterfactual pairs) evaluated on the two current API deployments:

- `qwen3.8-27b` — API alias, upstream `Qwen4-35B-A3B-FP8`
- `qwen3.8-27b-1` — separate vLLM 0.35.0 backend, underlying Qwen3.8-27B

Every prompt states its output format explicitly (P2: "Output exactly one word:
Yes or No..." ; P3: preserve codes exactly, no trailing period/quotes/Markdown/extra
text). All 200 samples per variant per model completed with 0 errors (1,600 responses).

## Headline results

| Variant | Probe | qwen3.8-27b overall | qwen3.8-27b Pair | qwen3.8-27b-1 overall | qwen3.8-27b-1 Pair |
|---|---|---:|---:|---:|---:|
| P2-Hard-v2 | P2 | 81.00% | 62.00% | 89.50% | 79.00% |
| P2-Challenge-v2 | P2 | 99.50% | 99.00% | 91.00% | 82.00% |
| P3-Hard-v2 | P3 | 78.00% | 72.00% | 98.00% | 97.00% |
| P3-Challenge-v2 | P3 | 65.00% | 43.00% | 84.50% | 70.00% |

Pair Accuracy = both members of a counterfactual pair strictly exact correct.

## P2-Hard-v2

Task types (pairs): multi-entity chain 34, conflicting revisions 33, temporal
overlap 33. Yes/No expected is 100/100.

| Model | Overall | Type-wise | Pair acc | Pair by type |
|---|---:|---|---:|---|
| qwen3.8-27b | 81.00% | multi-entity 94.12%, revisions 83.33%, temporal 65.15% | 62.00% | 88.24 / 66.67 / 30.30 |
| qwen3.8-27b-1 | 89.50% | multi-entity 100%, revisions 100%, temporal 68.18% | 79.00% | 100 / 100 / 36.36 |

Observations:

- **0 format errors** for both models; all 38 / 21 errors are semantic.
- The difficulty comes from **temporal_overlap**: both models struggle (65% /
  68%) because the question date falls between overlapping/close state changes
  and must respect the "later-listed wins on same date" rule.
- qwen3.8-27b still has a Yes/No skew on P2-Hard-v2: predicted 62 Yes / 138 No
  against 100/100 expected.

## P2-Challenge-v2

Rule precedence with an added deployment-freeze restriction. Counterfactual flips
only the security-failure fact (with freeze fixed false so the pair truly changes
one key fact).

| Model | Overall | Pair acc |
|---|---:|---:|
| qwen3.8-27b | 99.50% | 99.00% |
| qwen3.8-27b-1 | 91.00% | 82.00% |

Observations:

- qwen3.8-27b solves this near-perfectly (1 error); qwen3.8-27b-1 still has 18 Yes
  cases answered No (its known waiver-exception weakness).
- 0 format errors.

## P3-Hard-v2

Task types (pairs): deep alias join 34 (5-hop chain + decoy chain), versioned
conflict 33, multi-target deep 33 (5–8 targets).

| Model | Overall | deep_alias_join | versioned_conflict | multi_target_deep | Pair acc |
|---|---:|---:|---:|---:|---:|
| qwen3.8-27b | 78.00% | 44.12% | 90.91% | 100.00% | 72.00% |
| qwen3.8-27b-1 | 98.00% | 97.06% | 100.00% | 96.97% | 97.00% |

Observations:

- **deep_alias_join is the key difficulty for qwen3.8-27b** (44.12%, Pair
  32.35%): it followed the decoy chain or the wrong bridge, and several outputs
  were explanatory text / wrong record fields.
- qwen3.8-27b-1 remains strong (98%, Pair 97%) even at 5-hop alias joins;
  multi-target 5–8 is near-ceiling, so adding targets alone is not enough.
- Format errors: qwen3.8-27b 3, qwen3.8-27b-1 0.

## P3-Challenge-v2

Reverse versioned lookup: multiple stations share a batch; the model must find
which station holds a target code at its highest active revision. Counterfactual
adds a higher active revision for another station so the answer becomes that station.

| Model | Overall | Pair acc | Failure split |
|---|---:|---:|---|
| qwen3.8-27b | 65.00% | 43.00% | 70 wrong: 41 format-like, 29 semantic |
| qwen3.8-27b-1 | 84.50% | 70.00% | 31 wrong: 0 format-like, 31 semantic |

Observations:

- This is the hardest v2 variant for both models. qwen3.8-27b-1 drops to 84.5%
  (Pair 70%): it often returns an empty output or picks the wrong station on the
  counterfactual member (`RTF-P3-HARD2-C-000b` expected Cygnus, got empty).
- qwen3.8-27b's 70 errors include 41 format-like (empty output, explanation text,
  trailing prose) and 29 semantic; 27 responses hit `finish_reason=length`
  because the model wrote long reasoning before answering.
- Both models still understand "highest active revision" in isolation; difficulty
  comes from combining reverse lookup + version status + counterfactual override.

## Key takeaways

1. **Removing format noise worked as intended**: P2 format errors are 0 for both
   models; remaining errors are semantic.
2. **P2-Hard-v2 now separates the models** (81% vs 89.5%, Pair 62% vs 79%) and
   temporal overlap is the shared weak point (65–68%).
3. **P3-Hard-v2 is finally hard for qwen3.8-27b** (78%, Pair 72%) due to
   5-hop deep alias joins (44%), while qwen3.8-27b-1 is still strong (98%).
4. **P3-Challenge-v2 is the hardest variant** for both (65% / 84.5%; Pair 43% /
   70%), driven by reverse versioned lookup with counterfactual station swaps.
5. P2-Challenge-v2 is easy for qwen3.8-27b (99.5%) but still separates
   qwen3.8-27b-1 (91%).

## OpenCode free-model spot check

A small spot check on four Hard-v2 sample prompts (`P2-HARD2-C-000a/b`,
`P2-HARD2-H-000a/b`) via `opencode run` (opencode CLI includes its own agent
system prompt/tools, so this is not a strict bare-API benchmark):

- `opencode/muse-ember-1.1-free`: HTTP 403 (not available in this country).
- `opencode/deepseek-v4.1-flash-free`, `flint-v1.1-free`, `hy4-flash-free`,
  `iceman-free`, `nemotron-3.5-super-vl-free`: answered `No` correctly on the
  two P2-Challenge pair samples.
- Several free models timed out at 120–300s on the longer prompts, returning no
  text; the full 8-sample × 9-model matrix was not completed. Raw attempts are
  under `opencode_free_hard_v2_results/` (local temp workspace).
