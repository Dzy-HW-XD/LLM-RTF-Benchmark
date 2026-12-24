---
name: llm-rtf-quick-check
description: Run the LLM-RTF Quick Check on a large language model — four real eval items, one per probe (rare-token reproduction, long-context Yes/No, conditional retrieval, exact repetition), with the official deterministic scoring. Use when asked to quick-test, benchmark, compare or demonstrate a model's long-context, exact-copy, retrieval or repetition behaviour, or when a user wants to try the LLM-RTF Benchmark on their own model.
---

# LLM-RTF Quick Check

A portable four-item quick check built from LLM-RTF Benchmark v2.0.0. The four
items are real `eval` samples — the same four shown in the website walkthrough —
one per probe family:

| Probe | Sample | Context (Qwen2.5 tokens) | What it tests |
|---|---|---:|---|
| P1 Rare Token | `RTF-P1-00024` | 16,384 | Copy an 8-token rare-Unicode target exactly from a long prompt |
| P2 Binary Decision | `RTF-P2-00009` | 8,192 | Combine two evidence blocks to answer a Yes/No question |
| P3 Retrieval | `RTF-P3-00030` | 8,192 | Pick the archive record matching both station and batch |
| P4 Repetition | `RTF-P4-00011` | 89 | Repeat one sentence exactly 50 times, line by line |

This is a **quick check** (4 items), not the full 24,000-item benchmark. Never
present a quick-check score as a full-suite result.

## Files

- `items.json` — the four items: verbatim `system_prompt`, `user_prompt`,
  `expected_answer`, `context_length`, `max_tokens`, `scorer` and P4 metadata.
  **The answers are in this file: never send it (or any `expected_answer`) to the
  model under test.**
- `quick_eval.py` — Python 3.10+, standard library only. Runs the four items
  against an OpenAI-compatible `/v1/chat/completions` endpoint with the published
  protocol, scores them with the official rules, prints a table and writes JSON.
- `chat-self-test.md` — one self-contained prompt to paste into a chat model. It
  has no answers and asks the model to reply with four marked blocks.
- `answer-key.md` — expected answers, exact scoring rules and a grader prompt.
- `README.md` — a one-page overview of this folder.
- `agent-quick-start.md` — the short example to paste into an agent that already has
  its own model API configured; the agent reads this `SKILL.md`, runs the check
  against its own endpoint and reports back. The user-facing entry point.

## Shortcut — "Benchmark Quick Start, copy this to your agent"

A user who wants their agent to test the model the agent itself runs on pastes
`agent-quick-start.md` (the whole file) into the conversation. It tells the agent to
read `SKILL.md`, take the endpoint, model name and key from its own environment or
config, run `quick_eval.py`, and report the per-item verdicts. When a user says
something like "run the LLM-RTF Quick Check with my agent's API", follow that file:
use the endpoint and credentials the agent already has, never print the key, and
fall back to asking the user only if they cannot be found.

`quick_eval.py` also accepts the configuration from environment variables so an agent
does not have to put secrets on the command line: `LLM_RTF_ENDPOINT` (or
`OPENAI_BASE_URL`), `LLM_RTF_MODEL`, `LLM_RTF_API_KEY` (or `OPENAI_API_KEY`),
`LLM_RTF_MAX_CONTEXT` and `LLM_RTF_REASONING_EFFORT`.

### Reasoning models: turn thinking off

The published v2 protocol has **no reasoning field** — it was calibrated on
non-reasoning instruct models whose whole `max_tokens` budget is answer text. A
reasoning model can spend that budget on hidden thinking and return an empty
`content` with `finish_reason="length"` (for example P1's 128 tokens). That is a
protocol mismatch, not a copying failure. When the model under test is a reasoning
model and the endpoint accepts OpenAI-style `reasoning_effort`, add:

```bash
python quick_eval.py --reasoning-effort none --out quick-check-results.json
# or: LLM_RTF_REASONING_EFFORT=none python quick_eval.py --out quick-check-results.json
```

The field is sent with every request and recorded as `reasoning_effort` in the result
JSON; the published per-item `max_tokens` are unchanged. Check `usage.completion_tokens_details.reasoning_tokens`
— it should be 0. If the endpoint rejects the field, report the error rather than
silently dropping it. Report the reasoning setting next to the score: a
reasoning-off run is a useful diagnostic, but it is not directly comparable with the
published Qwen v2 numbers (different model, different protocol). Never edit the
prompts, answers or budgets to compensate.

## Mode A — evaluate an API endpoint (protocol-faithful)

1. Ask the user for the endpoint base URL and the served model name (for
   example `http://127.0.0.1:8000` and `my-model`). Optionally ask for the
   served context window (`max_model_len`). If the user asks you to test the model
   **you** are configured with, use your own configured endpoint, model and key
   instead of asking — see `agent-quick-start.md`.
2. Run the runner from this folder:

   ```bash
   python quick_eval.py --endpoint http://127.0.0.1:8000 --model my-model \
     --max-context 131072 --out quick-check-results.json
   ```

   Add `--probe P1` (repeatable) to run a single probe. `--timeout 1800` is the
   per-request timeout in seconds. `--endpoint`, `--model`, `--api-key`,
   `--max-context` and `--reasoning-effort` fall back to `LLM_RTF_ENDPOINT` (or
   `OPENAI_BASE_URL`), `LLM_RTF_MODEL`, `LLM_RTF_API_KEY` (or `OPENAI_API_KEY`),
   `LLM_RTF_MAX_CONTEXT` and `LLM_RTF_REASONING_EFFORT`. Never print the key or
   write it into the report. For a reasoning model add `--reasoning-effort none` —
   see "Reasoning models: turn thinking off" above.
3. The runner sends each item's original `system_prompt` and `user_prompt` as two
   chat messages, with `temperature=0.0`, `top_p=1.0`, `seed=20261222`, `stream=false`
   and the published per-item `max_tokens`: P1 128, P2 64, P3 128, P4 756
   (`expected_output_tokens` 500 + 256). It never puts an expected answer into a
   request and never truncates a prompt.
4. If `--max-context N` is set, an item is skipped (and reported as skipped, not
   wrong) when `context_length + max_tokens > N`. The P1 item needs at least
   16,512 tokens of context; all four need about 33K tokens in total.
5. Report the result to the user with the per-item table: probe, sample, correct or
   not, `finish_reason`, output excerpt, and the total `N of 4 correct`. Include
   any errors or skipped items explicitly.

Do not edit the prompts, expected answers or budgets. Do not retry a successful
request to cherry-pick an answer. If a request fails, keep the error in the report
and do not count it as a wrong answer.

## Mode B — a chat model with no tools (copy-paste)

1. Open `chat-self-test.md` and copy **the whole file** into a fresh conversation
   with the model under test. Do not add `answer-key.md` or `items.json`.
2. The model should answer all four items in one reply, using four blocks opened by
   `<<<RTF-P1-00024>>>`, `<<<RTF-P2-00009>>>`, `<<<RTF-P3-00030>>>`,
   `<<<RTF-P4-00011>>>` and closed by `<<<END>>>`.
3. Save the model's reply verbatim to a text file (for example `reply.txt`) and
   score it with the same official rules:

   ```bash
   python quick_eval.py --score-chat reply.txt --out quick-check-chat-results.json
   ```

   Or paste the reply into the **Score the reply** box in the website's Skill
   section; scoring runs locally in the browser and uploads nothing. A deterministic
   script is always preferable to an LLM judge. If you must use an LLM grader, paste
   `answer-key.md` plus the reply into a strong grader and ask it to apply the rules
   mechanically.
4. This chat form puts all four items in one message and cannot reproduce the
   original system-role boundary or the served context window of the model under
   test. Report its numbers as indicative only; for a protocol-faithful measurement
   use Mode A.

## Scoring (same rules as `src/llm_rtf/scoring.py`)

- **P1 `p1_exact`** — trim only outer CR/LF from the reply; it must equal the
  expected string exactly. Spaces, case and every character are significant.
  `valid_output` is 1 when the trimmed reply is non-empty and at most
  `max(64, 8 × len(expected))` characters; `cer` is the character error rate.
- **P2 `p2_yes_no`** — trim outer whitespace, strip trailing `.`/`!`, then matching
  quotes; accept only `yes` or `no` in any case. Any other words are invalid.
- **P3 `p3_retrieval`** — trim outer whitespace; exact equality with the expected
  answer (a multi-target answer joins values with `", "` in order).
- **P4 `p4_repetition`** — trim only outer CR/LF; `exact_sequence_match` is
  strict equality with the expected 50-line answer. `repetition_count_accuracy` counts
  complete occurrences of the unit, capped at the requested count;
  `format_validity` equals exact match for `line_by_line`;
  `repetition_error_rate = 1 − exact_sequence_match`.

For every probe `completion = 1` unless `finish_reason == "length"`. A length
cut-off is scored as it stands and is not excluded.

`correct` in the quick-check summary means: P1–P3 `exact_match == 1`; P4
`exact_sequence_match == 1`.

## Context for the numbers

The full published benchmark (24,000 items per model, all four probes, 6,000 items
each) scored these exact-match rates:

| Probe | Qwen2.5-7B-Instruct | Qwen3-30B-A3B-Instruct-2507 |
|---|---:|---:|
| P1 Rare Token | 15.9 % | 74.0 % |
| P2 Binary Decision | 82.0 % | 93.8 % |
| P3 Retrieval | 95.1 % | 99.8 % |
| P4 Repetition (exact sequence) | 17.0 % | 40.6 % |

These two systems were served with vLLM 0.29.0, greedy decoding, temperature
0.0, top-p 1.0, seed 20261222, 131,072-token context window and 24,000 eval
items each. Use these numbers only as context: four items are not a ranking, not a
statistically meaningful comparison, and not a substitute for the full benchmark.
The two models' actual answers on these four items are in the website walkthrough.

## Rules

- Never send `expected_answer`, the answer key, or `items.json` as a whole to the
  model under test.
- Keep prompts verbatim: whitespace, unusual Unicode, line breaks and punctuation
  are part of the test.
- Do not claim the quick check is the full benchmark, a leaderboard, or a general
  capability ranking.
- More detail: <https://github.com/Dzy-HW-XD/LLM-RTF-Benchmark> — see
  `SPECIFICATION.md`, `reports/walkthrough.json` and `reports/evaluation_summary.json`.
