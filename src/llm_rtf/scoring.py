#!/usr/bin/env python3
"""Independent automatic scoring for the four LLM-RTF probes.

All scorers are deterministic pure functions over (sample, output, finish_reason).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any


def _cer(a: str, b: str) -> float:
    if not a:
        return 0.0 if not b else 1.0
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
        prev = cur
    return prev[-1] / len(a)


def _strip_single_answer(output: str) -> str:
    """Remove a single outer whitespace/newline wrapper, not internal content."""
    return output.strip()


def p1_exact(sample: dict, output: str, finish_reason: str | None) -> dict[str, Any]:
    expected = sample["expected_answer"]
    text = output
    # Strip surrounding whitespace only; the target itself has no whitespace.
    got = text.strip("\r\n")
    if got == expected:
        exact = 1.0
    else:
        exact = 0.0
    cer = _cer(expected, got)
    valid = 1.0 if got and len(got) <= max(64, len(expected) * 8) else 0.0
    return {
        "exact_match": exact,
        "cer": cer,
        "valid_output": valid,
        "completion": 1.0 if finish_reason != "length" else 0.0,
    }


def p2_yes_no(sample: dict, output: str, finish_reason: str | None) -> dict[str, Any]:
    expected = sample["expected_answer"]
    raw = output.strip()
    # Accept only an exact Yes or No token after trimming outer whitespace and
    # terminal punctuation. Any extra words are invalid (format violation).
    normalized = re.sub(r"[.!]+$", "", raw).strip().strip('"\'')
    lower = normalized.lower()
    if lower == "yes":
        answer = "Yes"
    elif lower == "no":
        answer = "No"
    else:
        answer = None
    exact = 1.0 if answer == expected else 0.0
    return {
        "exact_match": exact,
        "valid_answer": 1.0 if answer is not None else 0.0,
        "invalid_output": 0.0 if answer is not None else 1.0,
        "expected_answer_match": exact,
        "completion": 1.0 if finish_reason != "length" else 0.0,
    }


def p3_retrieval(sample: dict, output: str, finish_reason: str | None) -> dict[str, Any]:
    expected = sample["expected_answer"]
    values = sample["metadata"].get("expected_values", [expected])
    got = output.strip()
    # Exact string match of the expected answer, after trimming outer whitespace.
    exact = 1.0 if got == expected else 0.0
    # Per-target accuracy for multi-target samples: split on comma / whitespace.
    got_parts = [p.strip() for p in re.split(r",|\s+", got) if p.strip()]
    if len(values) == 1:
        target_hits = [1.0 if got == values[0] else 0.0]
    else:
        target_hits = [1.0 if i < len(got_parts) and got_parts[i] == v else 0.0 for i, v in enumerate(values)]
    multi_acc = sum(target_hits) / len(target_hits) if target_hits else 0.0
    return {
        "exact_match": exact,
        "retrieval_accuracy": 1.0 if got == expected else 0.0,
        "multi_target_accuracy": multi_acc,
        "invalid_output": 1.0 if not got else 0.0,
        "cer": _cer(expected, got),
        "completion": 1.0 if finish_reason != "length" else 0.0,
    }


def p4_repetition(sample: dict, output: str, finish_reason: str | None) -> dict[str, Any]:
    md = sample["metadata"]
    unit = md.get("unit")
    if not unit:
        # Derive the unit from the expected answer and repetition structure.
        count = md["repetition_count"]
        structure = md["structure"]
        expected = sample["expected_answer"]
        if structure == "delimited":
            first = expected.split("\n")[0]
            unit = re.sub(r"^\d+\.\s*", "", first)
        elif structure == "line_by_line":
            unit = expected.split("\n")[0]
        else:
            sep = md["separator_text"]
            parts = expected.split(sep)
            unit = parts[0] if parts else expected
    count = md["repetition_count"]
    structure = md["structure"]
    sep = md["separator_text"]
    got = output.strip("\r\n")
    # Count complete repetitions in the actual output using the declared format.
    if structure == "delimited":
        lines = [ln for ln in got.split("\n") if ln.strip()]
        numbered = [ln for ln in lines if re.match(r"^\s*\d+\.\s+", ln)]
        count_ok = sum(1 for i, ln in enumerate(numbered, 1) if re.match(rf"^\s*{i}\.\s+", ln))
        sequence_ok = 1.0 if got == sample["expected_answer"] else 0.0
        format_valid = 1.0 if len(numbered) == len(lines) else 0.0
        completion = 1.0 if finish_reason != "length" else 0.0
        count_acc = min(count_ok, count) / count if count else 0.0
    else:
        # Count non-overlapping occurrences of the full unit. This works for
        # multi-word phrases and sentence units as well as single words.
        count_ok = len(re.findall(re.escape(unit), got)) if unit else 0
        sequence_ok = 1.0 if got == sample["expected_answer"] else 0.0
        format_valid = 1.0 if got == sample["expected_answer"] else 0.0
        completion = 1.0 if finish_reason != "length" else 0.0
        count_acc = min(count_ok, count) / count if count else 0.0
    return {
        "exact_sequence_match": sequence_ok,
        "repetition_count_accuracy": count_acc,
        "completion": completion,
        "format_validity": format_valid,
        "repetition_error_rate": 1.0 - sequence_ok,
    }


SCORERS = {
    "p1_exact": p1_exact,
    "p2_yes_no": p2_yes_no,
    "p3_retrieval": p3_retrieval,
    "p4_repetition": p4_repetition,
}


def score_sample(sample: dict, output: str, finish_reason: str | None = None) -> dict[str, Any]:
    return SCORERS[sample["scorer"]](sample, output, finish_reason)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="JSONL with sample + output fields")
    parser.add_argument("--output", help="Optional scored JSONL output")
    args = parser.parse_args()
    rows = []
    with Path(args.input).open(encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            row["scores"] = score_sample(row, row.get("output", ""), row.get("finish_reason"))
            rows.append(row)
    text = "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n"
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


if __name__ == "__main__":
    main()
