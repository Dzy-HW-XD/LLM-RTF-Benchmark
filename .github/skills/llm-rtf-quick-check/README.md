# LLM-RTF Quick Check — an Agent Skill you can hand to any model

**One real eval item per probe. Four items total. Copy, run, score.**

This folder is a self-contained [Agent Skill](https://agentskills.io/specification)
(`SKILL.md` + data + one standard-library script) built from
[LLM-RTF Benchmark v2.0.0](https://github.com/Dzy-HW-XD/LLM-RTF-Benchmark).
It is the same four items shown in the website walkthrough.

| Probe | Sample | Context | What it tests |
|---|---|---:|---|
| P1 Rare Token | `RTF-P1-00024` | 16,384 | Copy an 8-token rare-Unicode target exactly from a long prompt |
| P2 Binary Decision | `RTF-P2-00009` | 8,192 | Combine two evidence blocks to answer a Yes/No question |
| P3 Retrieval | `RTF-P3-00030` | 8,192 | Pick the archive record matching both station and batch |
| P4 Repetition | `RTF-P4-00011` | 89 | Repeat one sentence exactly 50 times, line by line |

A four-item score is **a quick check, not the benchmark**: it is not a ranking and
not statistically meaningful. The full v2.0.0 suite has 24,000 eval items.

## The short way: copy one message to your agent

Paste the whole of [`agent-quick-start.md`](agent-quick-start.md) into a coding agent
that already has its own model API configured (Copilot, Claude Code, Codex, DSH, …).
The agent reads `SKILL.md`, takes the endpoint, model name and key from its own
environment or config, runs the four items against **its own API**, and reports the
verdicts. Nothing to install, no answers to paste. `quick_eval.py` reads
`LLM_RTF_ENDPOINT` (or `OPENAI_BASE_URL`), `LLM_RTF_MODEL`, `LLM_RTF_API_KEY` (or
`OPENAI_API_KEY`) and `LLM_RTF_MAX_CONTEXT` when flags are omitted.

## Three ways to use it

### 1. Paste into a chat model (no tools needed)

Copy the whole of [`chat-self-test.md`](chat-self-test.md) into a fresh chat with the
model you want to test. The model replies with four blocks, each opened by a marker
line (`<<<RTF-P1-00024>>>` … `<<<RTF-P4-00011>>>`) and closed by `<<<END>>>`.
Save its reply verbatim, then score it locally:

```bash
python quick_eval.py --score-chat reply.txt --out quick-check-chat-results.json
```

…or paste the reply into the **Score the reply** box in the Skill section of the
[website](https://github.com/Dzy-HW-XD/LLM-RTF-Benchmark#quick-check-skill--hand-it-to-a-model)
(the live link is at the top of the repository README). The website scorer runs
entirely in your browser and uploads nothing.

A chat message cannot reproduce the original system-role boundary or the model's
served context window, so treat chat-mode numbers as indicative only.

### 2. Run it against an OpenAI-compatible endpoint (protocol-faithful)

```bash
python quick_eval.py --endpoint http://127.0.0.1:8000 --model my-model \
  --max-context 131072 --out quick-check-results.json
```

`quick_eval.py` is Python 3.10+, standard library only. It sends each item's original
`system_prompt` and `user_prompt` as two chat messages, with `temperature=0.0`,
`top_p=1.0`, `seed=20261222`, `stream=false` and the published `max_tokens`
(P1 128, P2 64, P3 128, P4 756), then applies the official deterministic scorers.
An item whose `context_length + max_tokens` exceeds `--max-context` is reported as
skipped, never truncated. `--probe P1` (repeatable) runs a subset.

**Reasoning models.** The published protocol has no reasoning field and those budgets
are answer text for non-reasoning instruct models. A reasoning model can spend the whole
128-token P1 budget on hidden thinking and return empty `content` with
`finish_reason="length"` — a protocol mismatch, not a copying failure. Add
`--reasoning-effort none` (or set `LLM_RTF_REASONING_EFFORT=none`) to send the
OpenAI-style `reasoning_effort` field on every request; it is recorded in the result JSON
and the budgets stay the same. Check that
`usage.completion_tokens_details.reasoning_tokens` is 0. A reasoning-off run is a
diagnostic and not directly comparable with the published Qwen v2 numbers.

### 3. Let an agent do it (Agent Skill)

The folder follows the [Agent Skills](https://agentskills.io/specification) layout:
`SKILL.md` carries YAML frontmatter (`name`, `description`) and the supporting files
sit next to it. GitHub Copilot, Claude Code and other Agent Skills hosts look for
project skills in `.github/skills/`, `.claude/skills/` or `.agents/skills/`; this
repository ships the skill at `.github/skills/llm-rtf-quick-check/`.

- In this repository, Copilot can pick the skill up automatically when the task is
  about testing a model's long-context, exact-copy, retrieval or repetition behaviour.
- To install it elsewhere, copy this whole folder to
  `.github/skills/llm-rtf-quick-check/` (or `.claude/skills/…`, `.agents/skills/…`)
  in your project or home directory. With a recent GitHub CLI:
  `gh skill install Dzy-HW-XD/LLM-RTF-Benchmark llm-rtf-quick-check`.
- Then ask the agent, for example: *"Run the LLM-RTF Quick Check against my model at
  http://127.0.0.1:8000 (served name `my-model`, context 131072) and report the four
  verdicts."*

## Files

| File | Purpose |
|---|---|
| `SKILL.md` | Agent Skill instructions (frontmatter + two modes + scoring rules) |
| `agent-quick-start.md` | Short Benchmark Quick Start to paste into your agent — it tests its own API |
| `items.json` | The four items: verbatim prompts, expected answers, budgets, scorers. **Contains answers — never send to the model under test.** |
| `chat-self-test.md` | One self-contained prompt to paste into a chat model; no answers |
| `answer-key.md` | Expected answers, scoring rules, optional LLM-grader prompt. **Private.** |
| `quick_eval.py` | API runner and deterministic scorer (standard library only) |

The prompts are copied verbatim from the eval dataset; `scripts/build_walkthrough.py`
shows the same four items in the website walkthrough. Whitespace, unusual Unicode,
line breaks and punctuation are part of the test — do not edit them.

## Scoring at a glance

| Probe | Scorer | Correct means |
|---|---|---|
| P1 | `p1_exact` | outer CR/LF trimmed reply equals the expected string exactly |
| P2 | `p2_yes_no` | trimmed, terminal punctuation removed, case-insensitive `Yes`/`No` equals the expected answer |
| P3 | `p3_retrieval` | outer-whitespace-trimmed reply equals the expected answer exactly |
| P4 | `p4_repetition` | full 50-line answer matches exactly (plus count accuracy, format validity) |

`completion` = 1 unless `finish_reason == "length"`; truncated replies are scored as
they stand. Full definitions: [`answer-key.md`](answer-key.md) and
[SPECIFICATION.md](https://github.com/Dzy-HW-XD/LLM-RTF-Benchmark/blob/main/SPECIFICATION.md).

## Regenerating the copy-paste files

From the repository root, after changing `items.json`:

```bash
python scripts/build_quick_check.py
```

It rewrites `chat-self-test.md` and `answer-key.md` deterministically; to refresh the
agent prompt as well run `python scripts/build_agent_quick_start.py` (it is a fixed
short text). The items themselves come from `reports/walkthrough.json` and the eval
records; see `tests/test_quick_check_skill.py`.

## License

MIT, same as the benchmark repository. Dataset prompts and derived data are released
for research use under the same terms.
