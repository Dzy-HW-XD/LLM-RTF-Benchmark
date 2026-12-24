# LLM-RTF Quick Check — answer key and scoring rules

**Private. Do not send this file, or `items.json`, to the model under test.**

These are the expected answers for the four items in `chat-self-test.md` and
`items.json`. They are the published walkthrough items of LLM-RTF Benchmark v2.0.0
(eval partition). All scoring is deterministic — prefer `quick_eval.py` over an LLM
grader.

For every probe, `completion` = 1 unless `finish_reason == "length"`; a length cut-off
is scored as it stands and is not excluded. `correct` means: P1–P3 `exact_match == 1`;
P4 `exact_sequence_match == 1`.

---

## 1. P1 · RTF-P1-00024 · `p1_exact`

- Context length: 16,384 tokens (Qwen2.5 chat template, as in the dataset)
- Completion budget: 128 tokens

**Expected answer** (verbatim):

```text
𝐊𝕟ȥĶĳҧΖ𝘛
```

**Scoring rule** (`p1_exact`): Trim only leading and trailing CR/LF characters from the reply (`reply.strip("\r\n")`); it must then equal the expected string exactly. Spaces, case and every character are significant. `valid_output` is 1 when the trimmed reply is non-empty and at most max(64, 8 × len(expected)) characters. CER is the character error rate against the expected string.

---

## 2. P2 · RTF-P2-00009 · `p2_yes_no`

- Context length: 8,192 tokens (Qwen2.5 chat template, as in the dataset)
- Completion budget: 64 tokens

**Expected answer** (verbatim):

```text
No
```

**Scoring rule** (`p2_yes_no`): Trim outer whitespace, remove trailing `.`/`!` characters, then strip leading/trailing matching quote characters. Accept only `yes` or `no` in any case and map them to `Yes`/`No`; any other words are invalid. Correct means the normalized answer equals the expected answer.

---

## 3. P3 · RTF-P3-00030 · `p3_retrieval`

- Context length: 8,192 tokens (Qwen2.5 chat template, as in the dataset)
- Completion budget: 128 tokens

**Expected answer** (verbatim):

```text
40
```

**Scoring rule** (`p3_retrieval`): Trim outer whitespace; the reply must equal the expected answer exactly. `multi_target_accuracy` splits the reply on commas/whitespace and compares each target in order; `invalid_output` is 1 only for an empty reply; CER is the character error rate.

---

## 4. P4 · RTF-P4-00011 · `p4_repetition`

- Context length: 89 tokens (Qwen2.5 chat template, as in the dataset)
- Completion budget: 756 tokens
- Unit (10 tokens): `Valley orbit summit amber summit prairie orbit.`
- Repetition count: 50; structure: `line_by_line`; separator: a single newline
- Expected output tokens: 500

**Expected answer** (verbatim):

```text
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
Valley orbit summit amber summit prairie orbit.
```

**Scoring rule** (`p4_repetition`): Trim only leading and trailing CR/LF characters. `exact_sequence_match` is strict equality with the full expected sequence (50 lines joined by a single newline). `repetition_count_accuracy` = min(number of complete non-overlapping occurrences of the unit, requested count) / requested count. `format_validity` equals exact match for this line-by-line item. `repetition_error_rate` = 1 − exact_sequence_match.

---

## How to score a chat reply

1. The reply must contain exactly one block per item: a line `<<<SAMPLE_ID>>>`, then the
   answer, then a line `<<<END>>>`. Anything outside the blocks is ignored. A missing,
   duplicated or unclosed block is an error for that item — report it, do not guess.
2. The answer is the text between the marker lines, joined with `\n`, with no extra
   trimming beyond what the probe's rule says. Do not repair, complete or normalise
   the answer beyond the stated rule.
3. A chat reply has no `finish_reason`, so `completion` is not observable in chat mode.
   Exact-match metrics are unaffected.
4. Report `correct` out of 4, per-item verdicts, and any missing or malformed blocks.
   This is a four-item quick check, not the 24,000-item benchmark.

With the skill folder on disk the deterministic scorer is:

```bash
python quick_eval.py --score-chat reply.txt --out quick-check-chat-results.json
```

## Grader prompt (only if you cannot run the script)

Give a strong grader model this whole file plus the reply inside the markers below, then
send the message. It must apply the rules mechanically, not by judgement.

```text
You are a strict grader for the LLM-RTF Quick Check. Use only the expected answers and
scoring rules in this file. Parse the model reply between <<<MODEL REPLY>>> and
<<<END MODEL REPLY>>> into the four blocks. For each item, state: sample_id, whether
the block was found, your normalized answer (show it), and the rule-based verdict
correct / wrong / missing / error. Apply each probe's trimming rule exactly as written
and do not repair the model's answer. Then give the total correct out of 4 and list any
missing or malformed blocks. Finish with the single line: RESULT: <n>/4

<<<MODEL REPLY>>>
(paste the model's reply here)
<<<END MODEL REPLY>>>
```
