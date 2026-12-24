"""Unit tests that run without model weights or tokenizers."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from llm_rtf import DATASET_VERSION
from llm_rtf.config import (
    DATASET_VERSION as CFG_DATASET_VERSION,
    EVAL_PARTITION,
    P1_LENGTHS,
    P2_LENGTH_COUNTS,
    P2_LENGTHS,
    P3_LENGTH_COUNTS,
    P3_LENGTHS,
    P4_COUNTS,
    P4_GRID_COUNTS,
    P4_UNIT_LENGTHS,
    PROBE_COUNTS,
)
from llm_rtf.generate import lengths_for, p4_grid_counts, probe_dir, sample_id
from llm_rtf.scoring import p1_exact, p2_yes_no, p3_retrieval, p4_repetition, score_sample


def test_version_is_consistent():
    assert DATASET_VERSION == CFG_DATASET_VERSION == "2.0.0"


def test_eval_only_six_thousand_per_probe():
    assert EVAL_PARTITION == "eval"
    assert PROBE_COUNTS == {"P1": 6000, "P2": 6000, "P3": 6000, "P4": 6000}
    assert sum(PROBE_COUNTS.values()) == 24000
    import llm_rtf.config as cfg
    assert not hasattr(cfg, "SPLITS")
    assert not hasattr(cfg, "SPLIT_COUNTS")
    assert not hasattr(cfg, "PROBE_SPLIT_COUNTS")


def test_context_length_floors_and_schedules():
    assert min(P1_LENGTHS) >= 16384
    assert min(P2_LENGTHS) >= 8192
    assert min(P3_LENGTHS) >= 8192
    assert P1_LENGTHS == (16384, 32768)
    for probe in ("P1", "P2", "P3"):
        lengths = lengths_for(probe)
        assert len(lengths) == PROBE_COUNTS[probe] == 6000
        assert min(lengths) >= (16384 if probe == "P1" else 8192)
        if probe == "P2":
            assert {L: lengths.count(L) for L in set(lengths)} == P2_LENGTH_COUNTS
        if probe == "P3":
            assert {L: lengths.count(L) for L in set(lengths)} == P3_LENGTH_COUNTS


def test_p4_grid_spans_requested_range():
    assert P4_COUNTS == (50, 100, 200, 400, 600, 800, 1000)
    assert P4_UNIT_LENGTHS == (10, 20, 30, 40, 50, 60, 70, 80, 90, 100)
    assert min(P4_COUNTS) == 50 and max(P4_COUNTS) == 1000
    assert min(P4_UNIT_LENGTHS) == 10 and max(P4_UNIT_LENGTHS) == 100
    grid = p4_grid_counts()
    assert grid == P4_GRID_COUNTS
    assert sum(grid.values()) == PROBE_COUNTS["P4"] == 6000
    assert len(grid) == len(P4_COUNTS) * len(P4_UNIT_LENGTHS) == 70
    assert min(grid.values()) >= 2
    for c in P4_COUNTS:
        assert sum(v for (cc, _), v in grid.items() if cc == c) >= 100
    for l in P4_UNIT_LENGTHS:
        assert sum(v for (_, ll), v in grid.items() if ll == l) >= 100


def test_sample_ids_are_zero_padded_and_unique():
    ids = {sample_id(p, i) for p, n in PROBE_COUNTS.items() for i in range(n)}
    assert len(ids) == 24000
    assert sample_id("P1", 0) == "RTF-P1-00000"


def test_probe_directory_names():
    assert probe_dir("P1") == "P1_Rare_Token"
    assert probe_dir("P2") == "P2_Binary_Decision"
    assert probe_dir("P3") == "P3_Long_Context_Retrieval"
    assert probe_dir("P4") == "P4_Repetition"
    with pytest.raises(KeyError):
        probe_dir("P9")


def test_p1_scoring_exact_and_cer():
    sample = {"expected_answer": "ŋƫ", "metadata": {}}
    assert p1_exact(sample, "ŋƫ", "stop")["exact_match"] == 1.0
    assert p1_exact(sample, "ŋƫ\n", "stop")["exact_match"] == 1.0
    assert p1_exact(sample, "ŋ", "stop")["exact_match"] == 0.0
    assert p1_exact(sample, "ŋ", "stop")["cer"] == 0.5
    assert p1_exact(sample, "ŋ", "stop")["valid_output"] == 1.0
    assert p1_exact(sample, "ŋƫ", "length")["completion"] == 0.0


def test_p1_scoring_does_not_strip_internal_or_space_whitespace():
    # P1 only trims outer CR/LF; spaces are significant characters.
    sample = {"expected_answer": "a b", "metadata": {}}
    assert p1_exact(sample, "a  b", "stop")["exact_match"] == 0.0
    assert p1_exact(sample, " a b ", "stop")["exact_match"] == 0.0
    assert p1_exact(sample, "\na b\r\n", "stop")["exact_match"] == 1.0


@pytest.mark.parametrize(
    "output,expected,exact",
    [
        ("Yes", "Yes", 1.0),
        (" yes ", "Yes", 1.0),
        ("No.", "No", 1.0),
        ('"No"', "No", 1.0),
        ("No", "Yes", 0.0),
        ("Yes, it is.", "Yes", 0.0),
        ("", "Yes", 0.0),
        ("maybe", "No", 0.0),
    ],
)
def test_p2_strict_yes_no(output, expected, exact):
    sample = {"expected_answer": expected, "metadata": {}}
    r = p2_yes_no(sample, output, "stop")
    assert r["exact_match"] == exact
    assert r["valid_answer"] == (1.0 if exact or output.strip().lower() in {"yes", "no"} else 0.0)


def test_p3_single_and_multi_scoring():
    single = {"expected_answer": "A7X", "metadata": {"expected_values": ["A7X"]}}
    assert p3_retrieval(single, "A7X", "stop")["exact_match"] == 1.0
    assert p3_retrieval(single, "A7", "stop")["exact_match"] == 0.0

    multi = {"expected_answer": "A7X, B2Q", "metadata": {"expected_values": ["A7X", "B2Q"]}}
    r = p3_retrieval(multi, "A7X, B2Q", "stop")
    assert r["exact_match"] == 1.0 and r["multi_target_accuracy"] == 1.0
    r = p3_retrieval(multi, "B2Q, A7X", "stop")
    assert r["exact_match"] == 0.0 and r["multi_target_accuracy"] == 0.0
    r = p3_retrieval(multi, "A7X, WRONG", "stop")
    assert r["multi_target_accuracy"] == 0.5


def test_p4_continuous_space_scoring():
    unit = "anchor beacon"
    count = 3
    expected = " ".join([unit] * count)
    sample = {
        "expected_answer": expected,
        "metadata": {
            "unit": unit,
            "repetition_count": count,
            "structure": "continuous",
            "separator_text": " ",
        },
    }
    r = p4_repetition(sample, expected, "stop")
    assert r["exact_sequence_match"] == 1.0
    assert r["repetition_count_accuracy"] == 1.0
    assert r["format_validity"] == 1.0
    # count occurrences of the whole multi-word unit, not individual words
    short = "anchor beacon anchor beacon"
    r = p4_repetition(sample, short, "stop")
    assert r["exact_sequence_match"] == 0.0
    assert r["repetition_count_accuracy"] == pytest.approx(2 / 3, abs=1e-3)
    # truncation is flagged
    r = p4_repetition(sample, expected, "length")
    assert r["completion"] == 0.0


def test_p4_line_by_line_and_delimited():
    unit = "silent harbor"
    count = 3
    expected = "\n".join([unit] * count)
    sample = {"expected_answer": expected, "metadata": {"unit": unit, "repetition_count": count, "structure": "line_by_line", "separator_text": "\n"}}
    assert p4_repetition(sample, expected, "stop")["exact_sequence_match"] == 1.0
    assert p4_repetition(sample, expected + "\n", "stop")["exact_sequence_match"] == 1.0

    expected2 = "\n".join(f"{i}. {unit}" for i in range(1, count + 1))
    sample2 = {"expected_answer": expected2, "metadata": {"unit": unit, "repetition_count": count, "structure": "delimited", "separator_text": "\n"}}
    r = p4_repetition(sample2, expected2, "stop")
    assert r["exact_sequence_match"] == 1.0 and r["format_validity"] == 1.0
    bad = p4_repetition(sample2, "\n".join(f"{i}. {unit}" for i in range(1, count)), "stop")
    assert bad["exact_sequence_match"] == 0.0


def test_score_sample_dispatch():
    s = {"scorer": "p2_yes_no", "expected_answer": "Yes", "metadata": {}}
    assert score_sample(s, "Yes", "stop")["exact_match"] == 1.0
    with pytest.raises(KeyError):
        score_sample({"scorer": "unknown", "expected_answer": "x", "metadata": {}}, "x")
