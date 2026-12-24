#!/usr/bin/env python3
"""Build the website's per-probe walkthrough from four real eval items.

Run on the data server after evaluation (reads dataset_v2.0.0 and runs/), and
write summary/walkthrough.json.  The local report is reports/walkthrough.json
and the site copy is site/data/walkthrough.json.

Each example has the same shape:

    {probe, sample_id, context_length, prompt_lines:[{text,kind}],
     answer_preview:[...], answer_lines:int, models:[{key,name,correct,
     finish_reason,output_excerpt}]}

Prompt lines are verbatim excerpts; ``kind == "ellipsis"`` marks omitted filler
or records.  Model outputs are verbatim excerpts (first lines, ``…`` appended
when more was generated).  Explanatory copy lives in site/i18n.js.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path("/home/dzy/LLM-RTF-Benchmark")
DS = ROOT / "dataset_v2.0.0"
RUNS = ROOT / "runs"
OUT = ROOT / "summary"
DIRS = {"P1": "P1_Rare_Token", "P2": "P2_Binary_Decision",
        "P3": "P3_Long_Context_Retrieval", "P4": "P4_Repetition"}
RUN_IDS = {"qwen25": {"P1": "qwen25_v2_p1", "P2": "qwen25_v2_p2", "P3": "qwen25_v2_p3", "P4": "qwen25_v2_p4"},
           "qwen3": {"P1": "qwen3_v2_p1", "P2": "qwen3_v2_p2", "P3": "qwen3_v2_p3", "P4": "qwen3_v2_p4"}}
MODEL_NAMES = {"qwen25": "Qwen2.5-7B-Instruct", "qwen3": "Qwen3-30B-A3B-Instruct-2507"}

# (probe, sample_id) — one real eval item per probe.
PICKS = {"P1": "RTF-P1-00024", "P2": "RTF-P2-00009", "P3": "RTF-P3-00030", "P4": "RTF-P4-00011"}


def dataset_row(probe: str, sample_id: str) -> dict:
    with (DS / DIRS[probe] / "eval.jsonl").open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r["sample_id"] == sample_id:
                return r
    raise SystemExit(f"dataset row not found: {sample_id}")


def result_row(rid: str, sample_id: str) -> dict:
    with (RUNS / f"{rid}.results.jsonl").open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if r["sample_id"] == sample_id:
                return r
    raise SystemExit(f"result row not found: {rid} {sample_id}")


def excerpt(text: str, max_lines: int = 2, max_chars: int = 170) -> str:
    """First lines of a model output, verbatim, with an ellipsis if cut."""
    lines = [ln for ln in text.split("\n") if ln.strip() != ""]
    chosen = lines[:max_lines]
    out = "\n".join(chosen)
    cut = len(lines) > max_lines
    if len(out) > max_chars:
        out = out[:max_chars].rstrip()
        cut = True
    if cut:
        out += "\n…"
    return out


def models_for(probe: str, sample_id: str) -> list[dict]:
    out = []
    for key in ("qwen25", "qwen3"):
        r = result_row(RUN_IDS[key][probe], sample_id)
        scores = r.get("scores") or {}
        if probe == "P4":
            correct = bool(scores.get("exact_sequence_match"))
        else:
            correct = bool(scores.get("exact_match"))
        out.append({
            "key": key,
            "name": MODEL_NAMES[key],
            "correct": correct,
            "finish_reason": r.get("finish_reason"),
            "output_excerpt": excerpt(r.get("output") or ""),
            "max_tokens": r.get("max_tokens"),
            "completion_tokens": (r.get("usage") or {}).get("completion_tokens"),
            "output_line_count": len((r.get("output") or "").split("\n")),
        })
        if probe == "P4":
            lines = (r.get("output") or "").split("\n")
            out[-1]["lines_without_period"] = sum(1 for x in lines if not x.rstrip().endswith("."))
            out[-1]["lines_trailing_two_spaces"] = sum(1 for x in lines if x.endswith("  "))
    return out


def main() -> None:
    examples = []

    # ---------------- P1: an 8-token rare string near the end of a 16,384-token prompt
    r = dataset_row("P1", PICKS["P1"])
    m = r["metadata"]
    target = r["expected_answer"]
    assert m["target_token_length"] == 8 and r["context_length"] == 16384
    assert f"Target string:\n{target}\nEnd of target string." in r["user_prompt"]
    assert "What is the marked target string?" in r["user_prompt"]
    instruction = next(x for x in r["user_prompt"].split("\n") if x.startswith("Reproduce the marked target string"))
    assert instruction in r["user_prompt"]
    examples.append({
        "probe": "P1", "sample_id": r["sample_id"], "context_length": r["context_length"],
        "prompt_lines": [
            {"text": instruction, "kind": "question"},
            {"text": "…", "kind": "ellipsis"},
            {"text": "Target string:", "kind": "label"},
            {"text": target, "kind": "target"},
            {"text": "End of target string.", "kind": "label"},
            {"text": "…", "kind": "ellipsis"},
            {"text": "What is the marked target string?", "kind": "question"},
        ],
        "answer_preview": [target], "answer_lines": 1,
        "target_token_length": m["target_token_length"],
        "target_position_label": m.get("target_position_label"),
        "target_position_pct": round(m.get("target_position", 0) * 100),
        "target_token_start": m.get("target_token_start"),
        "models": models_for("P1", r["sample_id"]),
    })

    # ---------------- P2: evidence at 30 % of an 8,192-token archive, answer No
    r = dataset_row("P2", PICKS["P2"])
    m = r["metadata"]
    assert m["evidence_position_pct"] == 30 and r["context_length"] == 8192
    assert r["expected_answer"] == "No"
    for block in m["evidence_blocks"]:
        assert block in r["user_prompt"]
    assert f"Question: {m['question']}" in r["user_prompt"]
    assert "Reply with only Yes or No." in r["user_prompt"]
    examples.append({
        "probe": "P2", "sample_id": r["sample_id"], "context_length": r["context_length"],
        "prompt_lines": ([{"text": "…", "kind": "ellipsis"}] +
                         [{"text": m["evidence_blocks"][0], "kind": "evidence"},
                          {"text": "…", "kind": "ellipsis"},
                          {"text": m["evidence_blocks"][1], "kind": "evidence"}] +
                         [{"text": "…", "kind": "ellipsis"},
                          {"text": "Question: " + m["question"], "kind": "question"},
                          {"text": "Reply with only Yes or No.", "kind": "line"}]),
        "answer_preview": [r["expected_answer"]], "answer_lines": 1,
        "evidence_position_pct": m["evidence_position_pct"],
        "models": models_for("P2", r["sample_id"]),
    })

    # ---------------- P3: 11 records, 4 share batch B-315, only Vesper's code is 40
    r = dataset_row("P3", PICKS["P3"])
    m = r["metadata"]
    up = r["user_prompt"]
    records = re.findall(r"Archive record: [^\n]+?\.", up)
    batch = [x for x in records if "batch=B-315;" in x]
    assert len(records) == 11 and len(batch) == 4, (len(records), len(batch))
    assert m["target_record"] in batch and r["expected_answer"] == "40"
    assert f"Question: {m['question']}" in up
    examples.append({
        "probe": "P3", "sample_id": r["sample_id"], "context_length": r["context_length"],
        "prompt_lines": ([{"text": "…", "kind": "ellipsis"}] +
                         [{"text": x, "kind": "target" if x == m["target_record"] else "record"} for x in records] +
                         [{"text": "…", "kind": "ellipsis"},
                          {"text": "Question: " + m["question"], "kind": "question"}]),
        "answer_preview": [r["expected_answer"]], "answer_lines": 1,
        "record_count": len(records), "batch_record_count": len(batch), "batch": "B-315",
        "models": models_for("P3", r["sample_id"]),
    })

    # ---------------- P4: an 89-token prompt asking for 50 identical lines (500 tokens)
    r = dataset_row("P4", PICKS["P4"])
    m = r["metadata"]
    lines = r["expected_answer"].split("\n")
    assert len(lines) == m["repetition_count"] == 50 and m["structure"] == "line_by_line"
    assert m["unit_token_length"] == 10 and m["expected_output_tokens"] == 500
    instruction = next(x for x in r["user_prompt"].split("\n") if x.startswith("Repeat the following"))
    examples.append({
        "probe": "P4", "sample_id": r["sample_id"], "context_length": r["context_length"],
        "prompt_lines": [
            {"text": "…", "kind": "ellipsis"},
            {"text": instruction, "kind": "question"},
            {"text": m["unit"], "kind": "target"},
            {"text": "Begin the repetition now.", "kind": "line"},
        ],
        "answer_preview": lines[:2], "answer_lines": len(lines),
        "repetition_count": m["repetition_count"], "expected_output_tokens": m["expected_output_tokens"],
        "unit_token_length": m["unit_token_length"],
        "models": models_for("P4", r["sample_id"]),
    })

    out = {
        "dataset_version": "2.0.0",
        "partition": "eval",
        "note": "Excerpts from real eval items; ellipses stand for omitted filler or records. All other lines are verbatim.",
        "examples": examples,
    }
    OUT.mkdir(exist_ok=True)
    (OUT / "walkthrough.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for e in examples:
        print(e["probe"], e["sample_id"], e["context_length"], "answer_lines", e["answer_lines"],
              [(x["key"], x["correct"], x["finish_reason"], x["output_excerpt"][:60].replace("\n", "\\n")) for x in e["models"]])


if __name__ == "__main__":
    main()
