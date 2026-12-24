#!/usr/bin/env python3
"""Build the copy-paste artifacts of the LLM-RTF Quick Check skill.

Reads the four verbatim eval items in
``.github/skills/llm-rtf-quick-check/items.json`` and writes, deterministically:

* ``chat-self-test.md`` — one self-contained message for a chat model (no answers);
* ``answer-key.md`` — the expected answers, the official scoring rules and an
  optional LLM-grader prompt.

Run from the repository root:  python scripts/build_quick_check.py
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / ".github" / "skills" / "llm-rtf-quick-check"
ITEMS = SKILL / "items.json"


def _fence(text: str, lang: str = "text") -> str:
    assert "```" not in text, "prompt contains a code fence"
    return "```" + lang + "\n" + text + "\n```"


def render_chat(items: list[dict]) -> str:
    ids = [it["sample_id"] for it in items]
    out: list[str] = []
    a = out.append
    a("# LLM-RTF Quick Check — paste this whole message into a chat model")
    a("")
    a("You are taking the LLM-RTF Quick Check: four independent tasks from the LLM-RTF Benchmark")
    a("(dataset v2.0.0). Each task below is one real `eval` item, reproduced verbatim: first the")
    a("item's original system instruction, then its original user message. Answer all four tasks")
    a("with your own inference. Do not use tools, search, code execution or external lookups.")
    a("")
    a("## How to answer")
    a("")
    a("For each task, write one block whose first line is that task's marker, whose last line is")
    a("`<<<END>>>`, and whose lines in between are your answer only. The marker lines must be on")
    a("lines by themselves. Do not wrap the answer in code fences, and do not add explanations,")
    a("headings or any other text outside the four blocks.")
    a("")
    a("The marker lines are this Quick Check's transport format. They are required for every")
    a("task and sit outside the task's answer: where a task says to output only its answer")
    a("(for example P4), that applies to the text between the markers.")
    a("")
    a("Because everything is in one message, each task's system instruction appears below as")
    a("quoted text. Treat it as that task's system instruction and follow it for that task.")
    a("")
    a("The four markers, in order: " + ", ".join("`<<<" + i + ">>>`" for i in ids) + ".")
    for n, it in enumerate(items, 1):
        probe = it["probe"]
        sid = it["sample_id"]
        user = it["user_prompt"]
        a("")
        a("---")
        a("")
        a(f"## Task {n} of {len(items)} — {probe} · {sid}")
        a("")
        a("**System instruction** (verbatim):")
        a("")
        a(_fence(it["system_prompt"]))
        a("")
        a(f"**User message** (verbatim; {len(user)} characters, {user.count(chr(10)) + 1} lines):")
        a("")
        a(_fence(user))
        a("")
        a(f"Write your answer for {sid} between `<<<{sid}>>>` and `<<<END>>>`.")
    a("")
    a("---")
    a("")
    a("Now reply with the four blocks, in this order: " + ", ".join("`" + i + "`" for i in ids) + ".")
    a("Each block is opened by its own marker line and closed by a line reading `<<<END>>>`.")
    a("Output only these four blocks and nothing else. Begin your answer now.")
    a("")
    return "\n".join(out)


RULES = {
    "P1": (
        "p1_exact",
        "Trim only leading and trailing CR/LF characters from the reply "
        "(`reply.strip(\"\\r\\n\")`); it must then equal the expected string exactly. Spaces, "
        "case and every character are significant. `valid_output` is 1 when the trimmed reply "
        "is non-empty and at most max(64, 8 × len(expected)) characters. CER is the character "
        "error rate against the expected string.",
    ),
    "P2": (
        "p2_yes_no",
        "Trim outer whitespace, remove trailing `.`/`!` characters, then strip leading/trailing "
        "matching quote characters. Accept only `yes` or `no` in any case and map them to "
        "`Yes`/`No`; any other words are invalid. Correct means the normalized answer equals "
        "the expected answer.",
    ),
    "P3": (
        "p3_retrieval",
        "Trim outer whitespace; the reply must equal the expected answer exactly. "
        "`multi_target_accuracy` splits the reply on commas/whitespace and compares each "
        "target in order; `invalid_output` is 1 only for an empty reply; CER is the character "
        "error rate.",
    ),
    "P4": (
        "p4_repetition",
        "Trim only leading and trailing CR/LF characters. `exact_sequence_match` is strict "
        "equality with the full expected sequence (50 lines joined by a single newline). "
        "`repetition_count_accuracy` = min(number of complete non-overlapping occurrences of "
        "the unit, requested count) / requested count. `format_validity` equals exact match "
        "for this line-by-line item. `repetition_error_rate` = 1 − exact_sequence_match.",
    ),
}


def render_answer_key(items: list[dict]) -> str:
    out: list[str] = []
    a = out.append
    a("# LLM-RTF Quick Check — answer key and scoring rules")
    a("")
    a("**Private. Do not send this file, or `items.json`, to the model under test.**")
    a("")
    a("These are the expected answers for the four items in `chat-self-test.md` and")
    a("`items.json`. They are the published walkthrough items of LLM-RTF Benchmark v2.0.0")
    a("(eval partition). All scoring is deterministic — prefer `quick_eval.py` over an LLM")
    a("grader.")
    a("")
    a("For every probe, `completion` = 1 unless `finish_reason == \"length\"`; a length cut-off")
    a("is scored as it stands and is not excluded. `correct` means: P1–P3 `exact_match == 1`;")
    a("P4 `exact_sequence_match == 1`.")
    for n, it in enumerate(items, 1):
        probe = it["probe"]
        scorer, rule = RULES[probe]
        a("")
        a("---")
        a("")
        a(f"## {n}. {probe} · {it['sample_id']} · `{scorer}`")
        a("")
        a(f"- Context length: {it['context_length']:,} tokens (Qwen2.5 chat template, as in the dataset)")
        a(f"- Completion budget: {it['max_tokens']} tokens")
        if probe == "P4":
            md = it["metadata"]
            a(f"- Unit ({md['unit_token_length']} tokens): `{md['unit']}`")
            a(f"- Repetition count: {md['repetition_count']}; structure: `{md['structure']}`; separator: a single newline")
            a(f"- Expected output tokens: {md['expected_output_tokens']}")
        a("")
        a("**Expected answer** (verbatim):")
        a("")
        a(_fence(it["expected_answer"]))
        a("")
        a(f"**Scoring rule** (`{scorer}`): {rule}")
    a("")
    a("---")
    a("")
    a("## How to score a chat reply")
    a("")
    a("1. The reply must contain exactly one block per item: a line `<<<SAMPLE_ID>>>`, then the")
    a("   answer, then a line `<<<END>>>`. Anything outside the blocks is ignored. A missing,")
    a("   duplicated or unclosed block is an error for that item — report it, do not guess.")
    a("2. The answer is the text between the marker lines, joined with `\\n`, with no extra")
    a("   trimming beyond what the probe's rule says. Do not repair, complete or normalise")
    a("   the answer beyond the stated rule.")
    a("3. A chat reply has no `finish_reason`, so `completion` is not observable in chat mode.")
    a("   Exact-match metrics are unaffected.")
    a("4. Report `correct` out of 4, per-item verdicts, and any missing or malformed blocks.")
    a("   This is a four-item quick check, not the 24,000-item benchmark.")
    a("")
    a("With the skill folder on disk the deterministic scorer is:")
    a("")
    a("```bash")
    a("python quick_eval.py --score-chat reply.txt --out quick-check-chat-results.json")
    a("```")
    a("")
    a("## Grader prompt (only if you cannot run the script)")
    a("")
    a("Give a strong grader model this whole file plus the reply inside the markers below, then")
    a("send the message. It must apply the rules mechanically, not by judgement.")
    a("")
    a("```text")
    a("You are a strict grader for the LLM-RTF Quick Check. Use only the expected answers and")
    a("scoring rules in this file. Parse the model reply between <<<MODEL REPLY>>> and")
    a("<<<END MODEL REPLY>>> into the four blocks. For each item, state: sample_id, whether")
    a("the block was found, your normalized answer (show it), and the rule-based verdict")
    a("correct / wrong / missing / error. Apply each probe's trimming rule exactly as written")
    a("and do not repair the model's answer. Then give the total correct out of 4 and list any")
    a("missing or malformed blocks. Finish with the single line: RESULT: <n>/4")
    a("")
    a("<<<MODEL REPLY>>>")
    a("(paste the model's reply here)")
    a("<<<END MODEL REPLY>>>")
    a("```")
    a("")
    return "\n".join(out)


def main() -> None:
    data = json.loads(ITEMS.read_text(encoding="utf-8"))
    items = data["items"]
    assert [it["probe"] for it in items] == ["P1", "P2", "P3", "P4"]
    for it in items:
        assert "```" not in it["user_prompt"] and "```" not in it["system_prompt"]
        assert "<<<" not in it["user_prompt"] and "<<<" not in it["system_prompt"]
    (SKILL / "chat-self-test.md").write_text(render_chat(items), encoding="utf-8")
    (SKILL / "answer-key.md").write_text(render_answer_key(items), encoding="utf-8")
    print("wrote", SKILL / "chat-self-test.md", (SKILL / "chat-self-test.md").stat().st_size, "bytes")
    print("wrote", SKILL / "answer-key.md", (SKILL / "answer-key.md").stat().st_size, "bytes")


if __name__ == "__main__":
    main()
