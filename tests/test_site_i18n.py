"""Bilingual website dictionary checks (run without a browser)."""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "site"


def _load_dictionaries():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not available to evaluate site/i18n.js")
    script = (
        "global.window={}; require(" + json.dumps(str(SITE / "i18n.js")) + ");"
        "process.stdout.write(JSON.stringify(window.LLMRTF_I18N));"
    )
    out = subprocess.run([node, "-e", script], capture_output=True, text=True, check=True, encoding="utf-8")
    return json.loads(out.stdout)


def test_dictionaries_have_identical_key_sets():
    d = _load_dictionaries()
    en, zh = d["en"], d["zh"]
    assert len(en) == len(zh) > 140
    assert set(en) == set(zh)
    for key in en:
        assert en[key].strip() and zh[key].strip(), key


def test_placeholders_match_between_languages():
    import re

    d = _load_dictionaries()
    for key in d["en"]:
        a = sorted(re.findall(r"\{(\w+)\}", d["en"][key]))
        b = sorted(re.findall(r"\{(\w+)\}", d["zh"][key]))
        assert a == b, f"placeholder mismatch for {key}: {a} != {b}"


def test_static_keys_exist_in_dictionary():
    import re

    d = _load_dictionaries()
    html = (SITE / "index.html").read_text(encoding="utf-8")
    used = set(re.findall(r'data-i18n(?:-html|-aria)?="([^"]+)"', html))
    missing = sorted(k for k in used if k not in d["en"])
    assert not missing, f"missing translation keys: {missing}"


def test_site_has_language_toggle_and_i18n_script():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    assert 'id="lang-toggle"' in html
    assert '<script src="i18n.js" defer></script>' in html
    assert 'data-i18n="hero.lede"' in html
    app = (SITE / "app.js").read_text(encoding="utf-8")
    assert "LLMRTF_I18N" in app
    assert "localStorage" in app and "lang" in app


def test_examples_payload_has_p4_unit_length():
    data = json.loads((ROOT / "reports" / "examples.json").read_text(encoding="utf-8"))
    p4 = [e for e in data["examples"] if e["probe"] == "P4"]
    assert p4 and all(isinstance(e.get("unit_token_length"), int) for e in p4)


def test_walkthrough_has_one_real_item_per_probe():
    data = json.loads((ROOT / "reports" / "walkthrough.json").read_text(encoding="utf-8"))
    site_copy = json.loads((SITE / "data" / "walkthrough.json").read_text(encoding="utf-8"))
    assert data == site_copy, "site/data/walkthrough.json must be a copy of reports/walkthrough.json"
    assert data["dataset_version"] == "2.0.0" and data["partition"] == "eval"
    examples = data["examples"]
    assert [e["probe"] for e in examples] == ["P1", "P2", "P3", "P4"]
    assert len({e["sample_id"] for e in examples}) == 4
    for e in examples:
        assert e["sample_id"].startswith("RTF-" + e["probe"] + "-")
        assert e["prompt_lines"] and e["answer_preview"]
        assert isinstance(e["answer_lines"], int) and e["answer_lines"] >= 1
        assert [m["key"] for m in e["models"]] == ["qwen38", "qwen38_1"]
        for m in e["models"]:
            assert m["name"] and isinstance(m["correct"], bool)
            assert isinstance(m["output_excerpt"], str) and m["output_excerpt"]
            assert isinstance(m["completion_tokens"], int)
    # P1: an 8-token rare string buried in a 16,384-token context.
    p1 = examples[0]
    assert p1["context_length"] == 16384 and p1["target_token_length"] == 8
    assert p1["answer_preview"] == ["𝐊𝕟ȥĶĳҧΖ𝘛"] and p1["answer_lines"] == 1
    # P2: two evidence blocks say Prism only; question asks about Marble -> No.
    p2 = examples[1]
    assert p2["answer_preview"] == ["No"] and p2["evidence_position_pct"] == 30
    assert [l["kind"] for l in p2["prompt_lines"]].count("evidence") == 2
    # P3: 11 records, 4 in batch B-315, Vesper -> 40.
    p3 = examples[2]
    assert p3["record_count"] == 11 and p3["batch_record_count"] == 4
    assert p3["answer_preview"] == ["40"]
    assert [l["kind"] for l in p3["prompt_lines"]].count("record") == 10
    # P4: short 89-token prompt, 50 lines / ~500 output tokens expected.
    p4 = examples[3]
    assert p4["context_length"] == 89 and p4["repetition_count"] == 50
    assert p4["expected_output_tokens"] == 500 and p4["answer_lines"] == 50
    assert p4["answer_preview"][0] == p4["answer_preview"][1] == "Valley orbit summit amber summit prairie orbit."


def test_walkthrough_section_and_no_tiny_type():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    css = (SITE / "styles.css").read_text(encoding="utf-8")
    app = (SITE / "app.js").read_text(encoding="utf-8")
    assert 'id="walkthrough"' in html and 'id="walk-list"' in html
    assert "data/walkthrough.json" in app and "renderWalkthrough" in app
    # The old tiny-label decorations are gone from the markup.
    for cls in ("eyebrow", "kicker", "art-caption", "taxonomy-strip", "footer-meta", "legend-note"):
        assert cls not in html, cls
    # No CSS declaration may set a font below 14px.
    import re
    tiny = [m.group(0) for m in re.finditer(r"font-size\s*:\s*([0-9.]+)px", css) if float(m.group(1)) < 14]
    assert not tiny, tiny


def test_site_is_v2_eval_only_and_has_p4_by_count_ui():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    app = (SITE / "app.js").read_text(encoding="utf-8")
    assert "v2.0.0" in html
    assert "24,000" in html
    assert 'id="p4-count"' in html and 'id="p4-unit"' in html
    assert 'id="p4-table"' in html and 'id="p4-chart"' in html and 'id="p4-count-chart"' in html
    assert "by_rep_count" in app and "by_count_unit_length" in app and "repetition_count_accuracy" in app
    assert "split.train" not in html and "split.validation" not in html
    assert "train.jsonl" not in html and "validation.jsonl" not in html
    d = _load_dictionaries()
    for k in ("results.p4.title", "p4table.exactSequence", "p4table.completion", "dataset.ledger.p4grid"):
        assert k in d["en"] and k in d["zh"]


def test_site_data_is_eval_only_v2():
    summary = json.loads((ROOT / "site" / "data" / "summary.json").read_text(encoding="utf-8"))
    assert summary["dataset_version"] == "2.0.0"
    assert summary["total_samples"] == 24000
    assert summary["probe_counts"] == {"P1": 6000, "P2": 6000, "P3": 6000, "P4": 6000}
    assert summary.get("partitions") == ["eval"]
    assert "split_counts" not in summary
    assert summary["validation"]["p4_grid_cells_covered"] == 70
    assert summary["context_length_distribution"]["P1"] == {"16384": 3000, "32768": 3000}
    for probe in ("P2", "P3"):
        assert set(summary["context_length_distribution"][probe]) == {"8192", "16384", "32768"}
    ev = summary.get("evaluation", {})
    models = ev.get("models", {})
    assert len(models) == 2
    for m in models.values():
        p4 = m["probes"]["P4"]
        assert p4["n"] == 6000
        assert [d["count"] for d in p4["by_rep_count"]] == [50, 100, 200, 400, 600, 800, 1000]
        assert len(p4["by_unit_length"]) == 10
        assert len(p4["by_count_unit_length"]) == 70
        assert sum(d["n"] for d in p4["by_count_unit_length"]) == 6000
    assert ev.get("all_results_present") is True
    assert ev.get("total_responses") == 48000
