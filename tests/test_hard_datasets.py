"""Unit tests for the additive P2/P3 hard/challenge datasets.

These tests do not require model weights or tokenizers: they build lightweight
synthetic rows in the new schema and test scoring/metrics/validation logic.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from llm_rtf import evaluate as ev
from llm_rtf.hard_config import HARD_DATASET_VERSION, HARD_VARIANTS, HARD_VARIANT_ORDER
from llm_rtf.hard_generate import HardGenerator, _distinct_codes, _stable_seed
from llm_rtf.hard_metrics import counterfactual_pair_metrics, summarize_rows
from llm_rtf.hard_validate import validate_rows
from llm_rtf.scoring import p2_yes_no, p3_retrieval

ROOT = Path(__file__).resolve().parents[1]


def _pair_row(sample_id: str, pair_id: str, member: str, answer: str, **md) -> dict:
    meta = {
        "probe": "P2",
        "variant": "P2-Hard-v1",
        "tier": "hard",
        "task_type": "conflicting_evidence",
        "difficulty": "hard-conflicting_evidence",
        "pair_id": pair_id,
        "pair_member": member,
        "pair_role": "original" if member == "a" else "counterfactual",
        "changed_fact": "security_violation_status",
        "original_answer": "Yes",
        "counterfactual_answer": "No",
        "context_length": 8192,
        "evidence_position_pct": 50,
        "n_distractors": 0,
        "n_evidence_records": 5,
        "split": "eval",
        "ground_truth": {"answer": answer, "spec": {}, "key_facts": {"security_violation_cleared": answer == "Yes"}},
        "expected_values": None,
        "answer": answer,
    }
    meta.update(md)
    return {
        "sample_id": sample_id,
        "probe_type": "P2",
        "split": "eval",
        "expected_answer": answer,
        "scorer": "p2_yes_no",
        "context_length": 8192,
        "prompt": f"prompt {sample_id}",
        "metadata": meta,
    }


def test_hard_variant_registry_and_versions():
    assert HARD_VARIANT_ORDER == ("P2-Hard-v1", "P2-Challenge-v1", "P3-Hard-v1", "P3-Challenge-v1")
    for v, meta in HARD_VARIANTS.items():
        assert meta["version"] == v
        assert meta["samples"] == 200 and meta["pairs"] == 100
        assert meta["probe"] in ("P2", "P3")
    assert HARD_DATASET_VERSION.startswith("hard-")


def test_hard_p2_scoring_keeps_strict_semantics():
    s = {"expected_answer": "Yes", "metadata": {}}
    assert p2_yes_no(s, "Yes", "stop")["exact_match"] == 1.0
    assert p2_yes_no(s, "**Yes**", "stop")["exact_match"] == 0.0
    assert p2_yes_no(s, "No", "stop")["exact_match"] == 0.0


def test_hard_p3_multi_target_metric():
    s = {"expected_answer": "A, B, C", "metadata": {"expected_values": ["A", "B", "C"]}}
    r = p3_retrieval(s, "A, B, X", "stop")
    assert r["exact_match"] == 0.0
    assert r["multi_target_accuracy"] == pytest.approx(2 / 3)
    assert p3_retrieval(s, "A, B, C", "stop")["exact_match"] == 1.0


def test_pair_metric_and_summary_with_synthetic_rows():
    rows = []
    for pid in range(2):
        a = _pair_row(f"S{pid}a", f"pair-{pid}", "a", "Yes")
        b = _pair_row(f"S{pid}b", f"pair-{pid}", "b", "No")
        for r in (a, b):
            r["scores"] = p2_yes_no(r, r["expected_answer"], "stop")
            r["target_position"] = 0.5
        rows.extend([a, b])
    # One pair fully correct, one pair only half correct (give the wrong answer).
    rows[2]["scores"] = p2_yes_no(rows[2], "No", "stop")  # expected Yes, answered No -> wrong
    m = counterfactual_pair_metrics(rows)
    assert m["n_pairs"] == 2 and m["complete_pairs"] == 2
    assert m["correct_pairs"] == 1 and m["partial_pairs"] == 1
    assert m["pair_accuracy"] == 50.0
    summary = summarize_rows(rows)
    assert summary["n"] == 4
    assert summary["counterfactual_pair_accuracy"]["pair_accuracy"] == 50.0
    assert summary["yes_no_balance"]["expected"] == {"Yes": 2, "No": 2}
    assert summary["evidence_position_sensitivity"]["range_pp"] == 0.0


def test_validate_rows_recomputes_ground_truth_and_pair_change():
    spec = {
        "changed_fact": "security_violation_status",
        "key_facts": {"security_violation_cleared": True},
    }
    a = _pair_row("A", "p", "a", "Yes", ground_truth={"answer": "Yes", "spec": spec, "key_facts": spec["key_facts"]})
    b = _pair_row("B", "p", "b", "No", ground_truth={"answer": "No", "spec": {"changed_fact": "security_violation_status",
                                                                    "key_facts": {"security_violation_cleared": False}},
                                                          "key_facts": {"security_violation_cleared": False}})
    for r in (a, b):
        r["metadata"]["ground_truth"]["spec"]["key_facts"] = r["metadata"]["ground_truth"]["key_facts"]
    a["metadata"]["records"] = ["fact A"]
    a["metadata"]["question"] = "Is it eligible?"
    b["metadata"]["records"] = ["fact B"]
    b["metadata"]["question"] = "Is it eligible?"
    rep = validate_rows([a, b], "P2-Hard-v1")
    # No tokenizer, minimal prompt; expect pair checks to pass while missing prompt
    # evidence is reported because these synthetic rows have no rendered evidence.
    assert rep["counterfactual_pairs"] == 1
    assert rep["ground_truth_checked"] == 2
    assert rep["ground_truth_passed"] == 2
    assert rep["counterfactual_pair_errors"] == 0


def test_hard_metrics_p3_slices():
    def row(task, expected, output, values, depth=None, count=None):
        md = {
            "probe": "P3", "variant": "P3-Hard-v1", "tier": "hard", "task_type": task,
            "join_depth": depth, "target_count": count, "expected_values": values,
            "evidence_position_pct": 50, "n_distractors": 4, "n_evidence_records": 2,
            "pair_id": "p", "pair_member": "a", "pair_role": "original",
            "original_answer": expected, "counterfactual_answer": "OTHER",
            "changed_fact": "expected_code",
            "context_length": 8192, "split": "eval",
        }
        r = {"sample_id": f"S-{task}-{expected}", "probe_type": "P3", "expected_answer": expected,
             "output": output, "finish_reason": "stop", "context_length": 8192,
             "target_position": 0.5, "metadata": md, "scores": p3_retrieval({"expected_answer": expected, "metadata": md}, output, "stop")}
        return r
    rows = [
        row("cross_record_join", "K7P92", "K7P92", ["K7P92"], depth=3),
        row("near_duplicate", "K7P92", "K7P92", ["K7P92"], depth=1),
        row("multi_target", "A, B", "A, B", ["A", "B"], depth=1, count=2),
        row("conditional_versioned_retrieval", "C3", "C3", ["C3"], depth=2),
    ]
    s = summarize_rows(rows)
    assert s["cross_record_join_accuracy"] == 100.0
    assert s["near_duplicate_accuracy"] == 100.0
    assert s["multi_target_complete_accuracy"] == 100.0
    assert s["conditional_versioned_retrieval_accuracy"] == 100.0
    assert s["per_target_accuracy"] == 100.0
    assert s["metadata_stats"]["mean_join_depth"] == pytest.approx(1.75)


def test_evaluate_cli_variant_loads_hard_directory(tmp_path):
    # Build a tiny dataset directory using the same variant directory convention.
    d = tmp_path / "dataset_hard_v1" / "P2-Hard" / "eval.jsonl"
    d.parent.mkdir(parents=True, exist_ok=True)
    row = _pair_row("RTF-P2-HARD-H-000a", "pair-0", "a", "Yes")
    d.write_text(json.dumps(row) + "\n", encoding="utf-8")
    rows = ev.load_rows(tmp_path / "dataset_hard_v1", "P2", variant="P2-Hard-v1")
    assert len(rows) == 1 and rows[0]["sample_id"] == "RTF-P2-HARD-H-000a"
    assert ev.dataset_version_for_variant("P2-Hard-v1") == "P2-Hard-v1"
    with pytest.raises(SystemExit):
        ev.load_rows(tmp_path / "dataset_hard_v1", "P2", variant="P3-Hard-v1")
    with pytest.raises(SystemExit):
        ev.load_rows(tmp_path / "dataset_hard_v1", "P3", variant="P3-Hard-v1")


def test_hard_config_and_helpers():
    codes = _distinct_codes(__import__("random").Random(1), 4)
    assert len(set(codes)) == 4 and all(len(c) == 5 for c in codes)
    assert _stable_seed("a", "b") == _stable_seed("a", "b")
    assert "P3-Challenge-v1" in HARD_VARIANTS


def test_select_rows_pair_safe_stratified():
    rows = []
    for pid in range(5):
        a = _pair_row(f"P{pid}a", f"pair-{pid}", "a", "Yes")
        b = _pair_row(f"P{pid}b", f"pair-{pid}", "b", "No")
        rows.extend([a, b])
    picked = ev.select_rows(rows, sample_n=6, stratify=True, seed=7)
    assert len(picked) == 6
    pairs = {}
    for r in picked:
        pairs.setdefault(r["metadata"]["pair_id"], []).append(r["metadata"]["pair_member"])
    assert len(pairs) == 3
    assert all(sorted(v) == ["a", "b"] for v in pairs.values())
    # Non-stratified selection must also keep complete pairs.
    picked2 = ev.select_rows(rows, sample_n=4, stratify=False, seed=7)
    assert len(picked2) == 4
    pairs2 = {}
    for r in picked2:
        pairs2.setdefault(r["metadata"]["pair_id"], []).append(r["metadata"]["pair_member"])
    assert len(pairs2) == 2 and all(sorted(v) == ["a", "b"] for v in pairs2.values())
