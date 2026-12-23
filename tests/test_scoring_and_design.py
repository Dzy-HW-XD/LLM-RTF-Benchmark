"""Unit tests that run without model weights or tokenizers."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from llm_rtf import DATASET_VERSION
from llm_rtf.config import (
    DATASET_VERSION as CFG_DATASET_VERSION,
    P1_LENGTHS,
    P2_LENGTH_COUNTS,
    P2_LENGTHS,
    P3_LENGTH_COUNTS,
    P3_LENGTHS,
    PROBE_COUNTS,
    PROBE_SPLIT_COUNTS,
    SPLIT_COUNTS,
    SPLITS,
)
from llm_rtf.generate import probe_dir, sample_id, split_for, stratified_lengths
from llm_rtf.scoring import p1_exact, p2_yes_no, p3_retrieval, p4_repetition, score_sample


def test_version_is_consistent():
    assert DATASET_VERSION == CFG_DATASET_VERSION == "1.0.0"


def test_probe_counts_sum_to_twenty_thousand():
    assert sum(PROBE_COUNTS.values()) == 20000
    assert PROBE_COUNTS == {"P1": 5000, "P2": 8000, "P3": 4000, "P4": 3000}
    assert sum(SPLIT_COUNTS.values()) == 20000
    for probe, counts in PROBE_SPLIT_COUNTS.items():
        assert sum(counts.values()) == PROBE_COUNTS[probe]
        assert counts == {"train": counts["train"], "validation": counts["validation"], "test": counts["test"]}


def test_split_counts_total_per_split():
    for split in SPLITS:
        assert sum(PROBE_SPLIT_COUNTS[p][split] for p in PROBE_COUNTS) == SPLIT_COUNTS[split]


def test_split_schedule_is_disjoint_and_ordered():
    for probe in PROBE_COUNTS:
        seen = {}
        for i in range(PROBE_COUNTS[probe]):
            s = split_for(probe, i)
            assert s in SPLITS
            assert s not in seen or seen[s] == s
            seen[s] = s
        for s in SPLITS:
            assert sum(1 for i in range(PROBE_COUNTS[probe]) if split_for(probe, i) == s) == PROBE_SPLIT_COUNTS[probe][s]


def test_sample_ids_are_zero_padded_and_unique():
    ids = {sample_id(p, i) for p, n in PROBE_COUNTS.items() for i in range(n)}
    assert len(ids) == 20000
    assert sample_id("P1", 0) == "RTF-P1-00000"


def test_probe_directory_names():
    assert probe_dir("P1") == "P1_Rare_Token"
    assert probe_dir("P2") == "P2_Binary_Decision"
    assert probe_dir("P3") == "P3_Long_Context_Retrieval"
    assert probe_dir("P4") == "P4_Repetition"
    with pytest.raises(KeyError):
        probe_dir("P9")


def test_stratified_lengths_preserve_global_distribution():
    for probe in ("P2", "P3"):
        total = {}
        for split in SPLITS:
            lengths = stratified_lengths(probe, split)
            assert len(lengths) == PROBE_SPLIT_COUNTS[probe][split]
            for L in lengths:
                total[L] = total.get(L, 0) + 1
        expected = P2_LENGTH_COUNTS if probe == "P2" else P3_LENGTH_COUNTS
        assert total == expected


def test_stratified_lengths_cover_all_lengths_in_each_split():
    for probe, lengths in (("P2", P2_LENGTHS), ("P3", P3_LENGTHS)):
        for split in SPLITS:
            assert set(stratified_lengths(probe, split)) == set(lengths)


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
