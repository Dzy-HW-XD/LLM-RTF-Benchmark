"""Tests for the LLM-RTF Quick Check Agent Skill and its website section."""
from __future__ import annotations

import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / ".github" / "skills" / "llm-rtf-quick-check"
SITE = ROOT / "site"
SITE_SKILL = SITE / "skills" / "llm-rtf-quick-check"


def _load_quick_eval():
    spec = importlib.util.spec_from_file_location("quick_eval", SKILL / "quick_eval.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _items():
    return json.loads((SKILL / "items.json").read_text(encoding="utf-8"))["items"]


def _walkthrough():
    return json.loads((ROOT / "reports" / "walkthrough.json").read_text(encoding="utf-8"))["examples"]


def test_skill_folder_has_standard_layout_and_frontmatter():
    for name in ("SKILL.md", "items.json", "quick_eval.py", "chat-self-test.md", "answer-key.md", "README.md"):
        assert (SKILL / name).is_file(), name
    text = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert text.startswith("---\n")
    front = text.split("---", 2)[1]
    fields = dict(line.split(": ", 1) for line in front.strip().splitlines() if ": " in line)
    assert fields["name"] == "llm-rtf-quick-check"
    assert re.fullmatch(r"[a-z0-9]+(-[a-z0-9]+)*", fields["name"]) and len(fields["name"]) <= 64
    assert 20 <= len(fields["description"]) <= 1024
    assert "LLM-RTF" in fields["description"]
    for word in ("quick_eval.py", "items.json", "chat-self-test.md", "answer-key.md"):
        assert word in text
    # The skill must be self-contained: no dependency on the benchmark package.
    script = (SKILL / "quick_eval.py").read_text(encoding="utf-8")
    assert "llm_rtf" not in re.sub(r'""".*?"""', "", script, flags=re.S).replace("src/llm_rtf/scoring.py", "")
    assert "import llm_rtf" not in script


def test_items_are_the_four_walkthrough_eval_items():
    items = _items()
    walk = _walkthrough()
    assert [it["probe"] for it in items] == ["P1", "P2", "P3", "P4"]
    assert [it["sample_id"] for it in items] == [e["sample_id"] for e in walk]
    assert [it["sample_id"] for it in items] == ["RTF-P1-00024", "RTF-P2-00009", "RTF-P3-00030", "RTF-P4-00011"]
    data = json.loads((SKILL / "items.json").read_text(encoding="utf-8"))
    assert data["dataset_version"] == "2.0.0" and data["partition"] == "eval"
    assert data["decoding"] == {"temperature": 0.0, "top_p": 1.0, "seed": 20261222, "stream": False}
    for it, e in zip(items, walk):
        assert it["context_length"] == e["context_length"]
        assert it["scorer"] == {"P1": "p1_exact", "P2": "p2_yes_no", "P3": "p3_retrieval", "P4": "p4_repetition"}[it["probe"]]
        assert it["system_prompt"] and it["user_prompt"]
        assert it["expected_answer"].split("\n")[: len(e["answer_preview"])] == e["answer_preview"]
        assert len(it["expected_answer"].split("\n")) == e["answer_lines"]
        # every non-ellipsis walkthrough excerpt line is literally in the full prompt
        for line in e["prompt_lines"]:
            if line["kind"] != "ellipsis":
                assert line["text"] in it["user_prompt"], (it["probe"], line["text"][:60])
    assert [it["max_tokens"] for it in items] == [128, 64, 128, 756]
    assert items[0]["expected_answer"] == "𝐊𝕟ȥĶĳҧΖ𝘛" and items[0]["context_length"] == 16384
    assert items[1]["expected_answer"] == "No" and items[1]["context_length"] == 8192
    assert items[2]["expected_answer"] == "40" and items[2]["context_length"] == 8192
    p4 = items[3]
    assert p4["context_length"] == 89 and p4["expected_answer"].count("\n") == 49
    assert p4["metadata"]["repetition_count"] == 50 and p4["metadata"]["unit_token_length"] == 10
    assert p4["metadata"]["structure"] == "line_by_line"
    assert p4["metadata"]["expected_output_tokens"] == 500
    assert set(p4["expected_answer"].split("\n")) == {"Valley orbit summit amber summit prairie orbit."}
    assert data["published_results"]["Qwen2.5-7B-Instruct"]["P4"] == 17.0
    assert data["published_results"]["Qwen3-30B-A3B-Instruct-2507"]["P4"] == 40.6


def test_chat_self_test_is_generated_from_items_and_has_no_answers():
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_quick_check as bq

    items = _items()
    chat = (SKILL / "chat-self-test.md").read_text(encoding="utf-8")
    key = (SKILL / "answer-key.md").read_text(encoding="utf-8")
    assert chat == bq.render_chat(items)
    assert key == bq.render_answer_key(items)
    for it in items:
        assert it["user_prompt"] in chat
        assert it["system_prompt"] in chat
        assert it["expected_answer"] in key
        assert f"<<<{it['sample_id']}>>>" in chat and "<<<END>>>" in chat
    # No answer key content leaks into the paste prompt.
    assert "Expected answer" not in chat
    assert "answer-key.md" not in chat
    assert "exact_sequence_match" not in chat
    assert items[3]["expected_answer"] not in chat
    # The prompt contains no code fences inside the embedded prompts.
    assert chat.count("```text") == 2 * len(items)


def test_quick_eval_scorers_match_the_official_scoring():
    qe = _load_quick_eval()
    sys.path.insert(0, str(ROOT / "src"))
    from llm_rtf import scoring as official

    items = {it["probe"]: it for it in _items()}
    cases = [
        ("P1", items["P1"]["expected_answer"], "stop"),
        ("P1", items["P1"]["expected_answer"] + "\n", "length"),
        ("P1", " wrong ", "stop"),
        ("P1", "", "stop"),
        ("P2", "No", "stop"),
        ("P2", " no. ", "stop"),
        ("P2", '"No!"', "stop"),
        ("P2", "Yes", "stop"),
        ("P2", "No, it is not.", "stop"),
        ("P2", "No", "length"),
        ("P3", "40", "stop"),
        ("P3", " 40 ", "stop"),
        ("P3", "40.", "stop"),
        ("P3", "", "stop"),
        ("P4", items["P4"]["expected_answer"], "stop"),
        ("P4", items["P4"]["expected_answer"] + "\n", "length"),
        ("P4", "\n".join(items["P4"]["expected_answer"].split("\n")[:-1]), "stop"),
        ("P4", items["P4"]["expected_answer"].replace("\n", " "), "stop"),
        ("P4", items["P4"]["expected_answer"].replace(".", ""), "stop"),
    ]
    for probe, out, finish in cases:
        it = items[probe]
        sample = dict(it, metadata=it.get("metadata") or {})
        assert qe.SCORERS[it["scorer"]](it, out, finish) == official.SCORERS[it["scorer"]](sample, out, finish), (probe, out[:40])
    # The quick scorer also flags `correct` for the summary.
    assert qe.score_item(items["P1"], items["P1"]["expected_answer"], "stop")["correct"] is True
    assert qe.score_item(items["P4"], "\n".join(["Valley orbit summit amber summit prairie orbit."] * 49), "stop")["correct"] is False


def test_chat_reply_parsing_and_scoring():
    qe = _load_quick_eval()
    items = _items()
    p1, p2, p3, p4 = items
    reply = (
        "preamble\n<<<RTF-P1-00024>>>\n" + p1["expected_answer"] + "\n<<<END>>>\n"
        "<<<RTF-P2-00009>>>\nno.\n<<<END>>>\n"
        "<<<RTF-P3-00030>>>\n40\n<<<END>>>\n"
        "<<<RTF-P4-00011>>>\n" + "\n".join(["Valley orbit summit amber summit prairie orbit."] * 49) + "\n<<<END>>>\n"
        "trailing"
    )
    rows = qe.score_chat(reply, items)
    assert [r["probe"] for r in rows] == ["P1", "P2", "P3", "P4"]
    assert [r["correct"] for r in rows] == [True, True, True, False]
    assert rows[3]["scores"]["repetition_count_accuracy"] == pytest.approx(49 / 50)
    assert rows[3]["scores"]["format_validity"] == 0.0
    assert all(r["finish_reason"] is None for r in rows)

    bad = "<<<RTF-P1-00024>>>\nabc\n<<<RTF-P2-00009>>>\nNo\n<<<END>>>\n<<<RTF-P2-00009>>>\nNo\n<<<END>>>\n<<<RTF-P3-00030>>>\n40"
    rows = qe.score_chat(bad, items)
    assert [r["parse_status"] for r in rows] == ["unclosed", "duplicate", "unclosed", "missing"]
    assert all(r["status"] == "error" and r["correct"] is None for r in rows)


def test_quick_eval_builds_the_published_request():
    qe = _load_quick_eval()
    for it in _items():
        payload = qe.build_payload(it, "my-model")
        assert payload["messages"] == [
            {"role": "system", "content": it["system_prompt"]},
            {"role": "user", "content": it["user_prompt"]},
        ]
        assert payload["temperature"] == 0.0 and payload["top_p"] == 1.0 and payload["seed"] == 20261222
        assert payload["stream"] is False and payload["max_tokens"] == it["max_tokens"]
        assert payload["model"] == "my-model"
        # The request carries only the two prompt messages — no answer-key field.
        assert set(payload) == {"model", "messages", "temperature", "top_p", "max_tokens", "seed", "stream"}
        if it["probe"] == "P4":
            # The 50-line expected sequence is never sent; only the one-sentence task is.
            assert it["expected_answer"] not in payload["messages"][1]["content"]
    assert qe.completions_url("http://127.0.0.1:8000") == "http://127.0.0.1:8000/v1/chat/completions"
    assert qe.completions_url("http://127.0.0.1:8000/v1/") == "http://127.0.0.1:8000/v1/chat/completions"


def test_quick_eval_reasoning_effort_is_opt_in_and_recorded():
    qe = _load_quick_eval()
    it = _items()[0]
    # Default payload is the published v2 request: no reasoning field.
    assert "reasoning_effort" not in qe.build_payload(it, "my-model")
    # With the switch, the field is added and nothing else changes.
    payload = qe.build_payload(it, "my-model", "none")
    assert payload["reasoning_effort"] == "none"
    assert payload["max_tokens"] == it["max_tokens"] and payload["seed"] == 20261222
    assert set(payload) == {"model", "messages", "temperature", "top_p", "max_tokens", "seed", "stream", "reasoning_effort"}
    # End-to-end through main(): env var is sent and recorded in the result JSON.
    import contextlib, io, os
    seen = []
    def fake_post(url, payload, timeout, api_key):
        seen.append(payload)
        return {"choices": [{"message": {"content": "No"}, "finish_reason": "stop"}], "usage": {"completion_tokens": 2}}
    real_post = qe.post_json
    env = {"LLM_RTF_ENDPOINT": "http://127.0.0.1:9/v1", "LLM_RTF_MODEL": "m", "LLM_RTF_REASONING_EFFORT": "none"}
    saved = {k: os.environ.get(k) for k in env}
    out = ROOT / ".tools" / "_reasoning_test_results.json"
    qe.post_json = fake_post
    try:
        os.environ.update(env)
        with contextlib.redirect_stdout(io.StringIO()):
            qe.main(["--out", str(out), "--probe", "P2"])
        assert seen[0]["reasoning_effort"] == "none" and seen[0]["max_tokens"] == 64
        result = json.loads(out.read_text(encoding="utf-8"))
        assert result["reasoning_effort"] == "none" and result["model"] == "m"
        # explicit flag wins over the environment, and is recorded
        seen.clear()
        with contextlib.redirect_stdout(io.StringIO()):
            qe.main(["--out", str(out), "--probe", "P2", "--reasoning-effort", "low"])
        assert seen[0]["reasoning_effort"] == "low"
        assert json.loads(out.read_text(encoding="utf-8"))["reasoning_effort"] == "low"
    finally:
        qe.post_json = real_post
        for k, v in saved.items():
            if v is None: os.environ.pop(k, None)
            else: os.environ[k] = v
        if out.exists(): out.unlink()


def test_skill_documents_reasoning_off_and_agent_prompt_mentions_it():
    skill = (SKILL / "SKILL.md").read_text(encoding="utf-8")
    assert "--reasoning-effort none" in skill and "LLM_RTF_REASONING_EFFORT" in skill
    assert "reasoning_tokens" in skill and "finish_reason=\"length\"" in skill
    agent = (SKILL / "agent-quick-start.md").read_text(encoding="utf-8")
    assert "--reasoning-effort none" in agent and "LLM_RTF_REASONING_EFFORT" in agent


def test_site_skill_copy_matches_and_payload_is_consistent():
    for name in ("SKILL.md", "agent-quick-start.md", "items.json", "quick_eval.py", "chat-self-test.md", "answer-key.md", "README.md"):
        assert (SITE_SKILL / name).read_bytes() == (SKILL / name).read_bytes(), name
    payload = json.loads((SITE / "data" / "skill.json").read_text(encoding="utf-8"))
    chat = (SKILL / "chat-self-test.md").read_text(encoding="utf-8")
    agent = (SKILL / "agent-quick-start.md").read_text(encoding="utf-8")
    assert payload["chat_prompt_chars"] == len(chat)
    assert chat.startswith(payload["preview"].rstrip("\n…").rstrip("…").rstrip("\n"))
    assert payload["agent_prompt_chars"] == len(agent)
    assert payload["agent_prompt_preview"] == agent
    assert payload["items"] == [{"sample_id": it["sample_id"], "probe": it["probe"]} for it in _items()]
    assert payload["name"] == "llm-rtf-quick-check" and payload["dataset_version"] == "2.0.0"
    assert set(payload["files"]) == {"SKILL.md", "agent-quick-start.md", "chat-self-test.md", "answer-key.md", "items.json", "quick_eval.py", "README.md"}
    assert not any(p.name == "__pycache__" or p.suffix == ".pyc" for p in SITE_SKILL.rglob("*"))


def test_agent_quick_start_is_short_and_points_at_the_skill():
    sys.path.insert(0, str(ROOT / "scripts"))
    import build_agent_quick_start as bq

    text = (SKILL / "agent-quick-start.md").read_text(encoding="utf-8")
    assert text == bq.render()
    assert len(text) < 2500, "the agent prompt must stay short enough to paste"
    assert "SKILL.md" in text and "items.json" in text and "quick_eval.py" in text
    assert "SKILL.md" in text and "answer-key.md" in text
    assert "quick_eval.py --endpoint" in text and "quick-check-results.json" in text
    assert "LLM_RTF_ENDPOINT" in text and "LLM_RTF_MODEL" in text and "LLM_RTF_API_KEY" in text
    assert "already configured" in text and "Never print the key" in text
    assert "Do not answer the four items yourself" in text
    assert "never" in text and "expected answer" in text
    assert "not the 24,000-item benchmark" in text
    assert "raw.githubusercontent.com" in text and "SKILL.md" in text
    # No answers leak into the agent prompt.
    for it in _items():
        assert it["expected_answer"] not in text
    assert "Valley orbit summit amber summit prairie orbit." not in text
    # It is a generator output: regenerating is idempotent.
    assert bq.render() == text


def test_quick_eval_reads_endpoint_configuration_from_environment():
    qe = _load_quick_eval()
    import contextlib
    import io

    seen = {}
    real_post = qe.post_json
    answers = {"RTF-P1-00024": "𝐊𝕟ȥĶĳҧΖ𝘛", "P4": "\n".join(["Valley orbit summit amber summit prairie orbit."] * 50)}

    # Only the config resolution is under test: stub the HTTP call.
    def fake_post(url, payload, timeout, api_key):
        user = payload["messages"][1]["content"]
        if "marked target string" in user:
            content = answers["RTF-P1-00024"]
            sid = "RTF-P1-00024"
        else:
            content = answers["P4"]
            sid = "RTF-P4-00011"
        seen.setdefault("calls", []).append((sid, url, payload["model"], api_key, payload["max_tokens"]))
        return {"choices": [{"message": {"content": content}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 2}}

    env = {"LLM_RTF_ENDPOINT": "http://127.0.0.1:9/v1", "LLM_RTF_MODEL": "env-model", "LLM_RTF_API_KEY": "sk-test-not-real",
           "LLM_RTF_MAX_CONTEXT": "10000"}
    import os
    saved = {k: os.environ.get(k) for k in env}
    qe.post_json = fake_post
    try:
        os.environ.update(env)
        out = ROOT / ".tools" / "_env_test_results.json"
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = qe.main(["--out", str(out), "--probe", "P4", "--probe", "P1"])
        assert code == 2, "P1 must be skipped under LLM_RTF_MAX_CONTEXT=10000"
        calls = seen["calls"]
        assert calls == [("RTF-P4-00011", "http://127.0.0.1:9/v1/chat/completions", "env-model", "sk-test-not-real", 756)]
        assert "sk-test-not-real" not in buf.getvalue()
        saved_result = json.loads(out.read_text(encoding="utf-8"))
        assert saved_result["endpoint"] == "http://127.0.0.1:9/v1" and saved_result["model"] == "env-model"
        assert saved_result["max_context"] == 10000
        assert saved_result["summary"]["n_skipped"] == 1 and saved_result["summary"]["n_correct"] == 1
        # explicit flags win over the environment
        seen.clear()
        with contextlib.redirect_stdout(io.StringIO()):
            qe.main(["--out", str(out), "--endpoint", "http://flag:1", "--model", "flag-model", "--probe", "P4", "--max-context", "0"])
        assert seen["calls"][0][1:] == ("http://flag:1/v1/chat/completions", "flag-model", "sk-test-not-real", 756)
    finally:
        qe.post_json = real_post
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        for name in ("_env_test_results.json",):
            p = ROOT / ".tools" / name
            if p.exists():
                p.unlink()


def test_site_has_skill_section_hooks_and_translations():
    html = (SITE / "index.html").read_text(encoding="utf-8")
    app = (SITE / "app.js").read_text(encoding="utf-8")
    css = (SITE / "styles.css").read_text(encoding="utf-8")
    assert 'id="skill"' in html and 'href="#skill"' in html
    for el in ('id="skill-copy"', 'id="skill-reply"', 'id="skill-score"', 'id="skill-clear"', 'id="skill-results"', 'id="skill-preview"',
               'id="skill-agent-copy"', 'id="skill-agent-preview"', 'id="skill-agent-status"'):
        assert el in html, el
    assert "agent-quick-start.md" in html and "Copy the agent prompt" in html
    assert "agent_prompt_preview" in app and "copyPrompt" in app and "fetchPrompt" in app
    assert 'src="skill-scorer.js" defer' in html
    assert "LLM_RTF_SKILL" in app and "scoreChat" in app and "clipboard.writeText" in app
    assert "data/skill.json" in app and "skills/llm-rtf-quick-check/items.json" in app
    assert "execCommand('copy')" in app
    assert 'href="skills/llm-rtf-quick-check/chat-self-test.md"' in html
    assert 'href="https://github.com/Dzy-HW-XD/LLM-RTF-Benchmark/tree/main/.github/skills/llm-rtf-quick-check"' in html
    # No tiny type was introduced.
    tiny = [m.group(0) for m in re.finditer(r"font-size\s*:\s*([0-9.]+)px", css) if float(m.group(1)) < 14]
    assert not tiny, tiny

    node = shutil.which("node")
    if not node:
        pytest.skip("node is not available")
    script = ("global.window={}; require(" + json.dumps(str(SITE / "i18n.js")) + ");"
              "process.stdout.write(JSON.stringify(window.LLMRTF_I18N));")
    out = subprocess.run([node, "-e", script], capture_output=True, text=True, check=True, encoding="utf-8")
    d = json.loads(out.stdout)
    used = set(re.findall(r'data-i18n(?:-html|-aria|-placeholder)?="([^"]+)"', html))
    missing = sorted(k for k in used if k not in d["en"])
    assert not missing, missing
    assert set(d["en"]) == set(d["zh"])
    skill_keys = {k for k in d["en"] if k.startswith("skill.")}
    assert len(skill_keys) > 40
    assert {k for k in d["zh"] if k.startswith("skill.")} == skill_keys
    for key in skill_keys:
        assert d["en"][key].strip() and d["zh"][key].strip(), key
    assert "nav.skill" in d["en"] and "nav.skill" in d["zh"]


def test_browser_scorer_exists_and_syntax_is_valid():
    path = SITE / "skill-scorer.js"
    assert path.is_file()
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not available")
    r = subprocess.run([node, "--check", str(path)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    # The browser scorer exposes the four scorers and the chat parser.
    r = subprocess.run([node, "-e",
                        "const s=require(process.argv[1]);"
                        "process.stdout.write(JSON.stringify(Object.keys(s).sort()));",
                        str(path)], capture_output=True, text=True, check=True)
    assert set(json.loads(r.stdout)) >= {"p1Exact", "p2YesNo", "p3Retrieval", "p4Repetition", "scoreItem", "scoreChat"}
