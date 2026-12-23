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
    assert len(en) == len(zh) > 150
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
