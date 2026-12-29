"""Tests for API-capable evaluation, manifests and the API run summarizer.

No network or model weights are required: a local mock OpenAI-compatible HTTP
server captures requests and returns canned responses.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from llm_rtf import evaluate as ev
from llm_rtf.generate import probe_dir

REPO_ROOT = Path(__file__).resolve().parents[1]


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # silence test output
        return

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        payload = json.loads(body.decode("utf-8"))
        self.server.requests.append({  # type: ignore[attr-defined]
            "path": self.path,
            "headers": {k.lower(): v for k, v in self.headers.items()},
            "payload": payload,
        })
        n = len(self.server.requests)  # type: ignore[attr-defined]
        status, response = self.server.responder(payload, n, self.path)  # type: ignore[attr-defined]
        data = json.dumps(response).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture()
def api_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.requests = []  # type: ignore[attr-defined]
    server.responder = lambda payload, n, path: (200, {  # type: ignore[attr-defined]
        "id": f"resp-{n}",
        "model": "served-qwen",
        "system_fingerprint": "fp-test",
        "choices": [{"message": {"content": "Yes", "reasoning_content": ""}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 1, "total_tokens": 11},
    })
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server, f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _p2_row(i: int, context_length: int = 100, answer: str = "Yes") -> dict:
    return {
        "sample_id": f"RTF-P2-{i:05d}",
        "probe_type": "P2",
        "split": "eval",
        "context_length": context_length,
        "system_prompt": "Answer Yes or No.",
        "user_prompt": f"question {i}",
        "expected_answer": answer,
        "scorer": "p2_yes_no",
        "metadata": {},
    }


def _p4_row(i: int, expected_output_tokens: int) -> dict:
    unit = "word"
    count = 2
    return {
        "sample_id": f"RTF-P4-{i:05d}",
        "probe_type": "P4",
        "split": "eval",
        "context_length": 90,
        "system_prompt": "Repeat.",
        "user_prompt": "Repeat word twice.",
        "expected_answer": " ".join([unit] * count),
        "scorer": "p4_repetition",
        "metadata": {
            "unit": unit, "repetition_count": count, "structure": "continuous",
            "separator_text": " ", "unit_token_length": 10,
            "expected_output_tokens": expected_output_tokens,
        },
    }


def _write_dataset(root: Path, probe: str, rows: list[dict]) -> Path:
    d = root / "dataset_v2.0.0" / probe_dir(probe)
    d.mkdir(parents=True, exist_ok=True)
    (d / "eval.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return root / "dataset_v2.0.0"


@pytest.mark.parametrize(
    "endpoint,expected",
    [
        ("http://host:8000", "http://host:8000/v1/chat/completions"),
        ("http://host:8000/", "http://host:8000/v1/chat/completions"),
        ("http://host:8000/v1", "http://host:8000/v1/chat/completions"),
        ("http://host:8000/v1/", "http://host:8000/v1/chat/completions"),
        ("https://api.example.com/api/v1", "https://api.example.com/api/v1/chat/completions"),
        ("https://api.example.com/v1/chat/completions", "https://api.example.com/v1/chat/completions"),
    ],
)
def test_chat_completions_url(endpoint, expected):
    assert ev.chat_completions_url(endpoint) == expected


def test_resolve_api_key_env(monkeypatch):
    monkeypatch.delenv("LLM_RTF_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert ev.resolve_api_key() is None
    monkeypatch.setenv("LLM_RTF_API_KEY", "k1")
    assert ev.resolve_api_key() == "k1"
    assert ev.resolve_api_key("explicit") == "explicit"
    monkeypatch.delenv("LLM_RTF_API_KEY")
    monkeypatch.setenv("OPENAI_API_KEY", "k2")
    assert ev.resolve_api_key() == "k2"


def test_budget_never_clamped_and_eligibility_skips():
    args = argparse.Namespace(max_tokens=0, max_context=131072, max_output_tokens=0,
                              p4_budget_policy="expected_plus_margin", p4_margin_tokens=1024)
    row = _p4_row(0, 100000)
    assert ev.budget_for(row, args) == 101024
    # Fits 131072 with context 90 -> eligible; when context is small it is skipped, not trimmed.
    eligible, counts = ev.classify_rows([row], args)
    assert len(eligible) == 1 and counts["skipped_by_context"] == 0
    args_small_ctx = argparse.Namespace(max_tokens=0, max_context=50000, max_output_tokens=0,
                                        p4_budget_policy="expected_plus_margin", p4_margin_tokens=1024)
    eligible, counts = ev.classify_rows([row], args_small_ctx)
    assert eligible == [] and counts["skipped_by_context"] == 1
    # Legacy output cap skips items instead of shortening their budget.
    args_cap = argparse.Namespace(max_tokens=0, max_context=131072, max_output_tokens=65536,
                                  p4_budget_policy="expected_plus_margin", p4_margin_tokens=1024)
    rows = [_p4_row(1, 70000), _p4_row(2, 1000)]
    eligible, counts = ev.classify_rows(rows, args_cap)
    assert [r["sample_id"] for r in eligible] == ["RTF-P4-00002"]
    assert counts["skipped_by_output_cap"] == 1
    assert ev.budget_for(rows[0], args_cap) == 71024


def test_p4_prefix_truncation_rescue(api_server):
    server, base = api_server
    calls = []

    def responder(payload, n, path):
        calls.append(payload)
        if len(calls) == 1:
            return 200, {
                "id": "r-1", "model": "served-qwen", "system_fingerprint": "fp",
                "choices": [{"message": {"content": "word"}, "finish_reason": "length"}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 1000},
            }
        return 200, {
            "id": "r-2", "model": "served-qwen", "system_fingerprint": "fp",
            "choices": [{"message": {"content": "word word"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 2},
        }

    server.responder = responder
    args = argparse.Namespace(
        temperature=0.0, top_p=1.0, seed=20261222, max_tokens=0, max_context=131072,
        max_output_tokens=0, timeout=10, max_retries=0, retry_backoff=0.0,
        api_key=None, reasoning_effort=None, extra_body_dict={},
        p4_budget_policy="expected_plus_margin", p4_margin_tokens=1024,
        p4_rescue_max_retries=2, run_id="r1", run_label="qwen-api", save_reasoning=False,
    )
    res = ev.run_one(_p4_row(0, 100), base, "api-model", args)
    assert len(server.requests) == 2
    assert server.requests[0]["payload"]["max_tokens"] == 1124
    assert server.requests[1]["payload"]["max_tokens"] > 1124
    assert res["finish_reason"] == "stop"
    assert res["scores"]["exact_sequence_match"] == 1.0
    assert res["rescue"]["attempted"] is True
    assert res["rescue"]["num_retries"] == 1
    assert res["rescue"]["resolved_budget"] is True
    assert res["rescue"]["exact_after_rescue"] is True
    assert res["rescue"]["history"][0]["output"] == "word"


def test_p4_non_prefix_length_not_rescued(api_server):
    server, base = api_server
    server.responder = lambda payload, n, path: (200, {
        "id": "r-1", "model": "served-qwen", "system_fingerprint": "fp",
        "choices": [{"message": {"content": "wrong text"}, "finish_reason": "length"}],
        "usage": {"prompt_tokens": 10, "completion_tokens": 1000},
    })
    args = argparse.Namespace(
        temperature=0.0, top_p=1.0, seed=20261222, max_tokens=0, max_context=131072,
        max_output_tokens=0, timeout=10, max_retries=0, retry_backoff=0.0,
        api_key=None, reasoning_effort=None, extra_body_dict={},
        p4_budget_policy="expected_plus_margin", p4_margin_tokens=1024,
        p4_rescue_max_retries=2, run_id="r1", run_label="qwen-api", save_reasoning=False,
    )
    res = ev.run_one(_p4_row(0, 100), base, "api-model", args)
    assert len(server.requests) == 1
    assert res["rescue"] is None
    assert res["finish_reason"] == "length"


def test_p4_model_max_budget_default():
    args = argparse.Namespace(max_tokens=0, max_context=131072, max_output_tokens=0,
                              p4_budget_policy="model_max", p4_prompt_reserve_tokens=512,
                              p4_margin_tokens=256, p4_expected_token_scale=1.0)
    row = _p4_row(0, 100000)
    # Model-max policy: full context window minus prompt length and safety reserve.
    assert ev.budget_for(row, args) == 131072 - 90 - 512
    eligible, counts = ev.classify_rows([row], args)
    assert eligible == [row] and counts["skipped_by_context"] == 0 and counts["skipped_by_output_cap"] == 0
    # With model maximum output = 65,536: max_tokens is 65,536 and oversized golden samples are skipped.
    args_cap = argparse.Namespace(max_tokens=0, max_context=131072, max_output_tokens=65536,
                                  p4_budget_policy="model_max", p4_prompt_reserve_tokens=512,
                                  p4_margin_tokens=256, p4_expected_token_scale=1.0)
    big = _p4_row(0, 70000)
    small = _p4_row(1, 1000)
    assert ev.budget_for(big, args_cap) == 65536
    eligible, counts = ev.classify_rows([big, small], args_cap)
    assert [r["sample_id"] for r in eligible] == ["RTF-P4-00001"]
    assert counts["skipped_by_output_cap"] == 1 and counts["skipped_by_context"] == 0
    # The margin/scale can tighten the fit check.
    args_tight = argparse.Namespace(max_tokens=0, max_context=131072, max_output_tokens=65536,
                                    p4_budget_policy="model_max", p4_prompt_reserve_tokens=512,
                                    p4_margin_tokens=256, p4_expected_token_scale=1.10)
    eligible, counts = ev.classify_rows([_p4_row(2, 60000)], args_tight)
    assert eligible == [] and counts["skipped_by_output_cap"] == 1


def test_build_payload_reasoning_effort_and_extra_body():
    args = argparse.Namespace(
        temperature=0.0, top_p=1.0, seed=20261222,
        reasoning_effort="none",
        extra_body_dict={"chat_template_kwargs": {"enable_thinking": False}},
    )
    payload = ev.build_payload(_p2_row(0), "api-model", 64, args)
    assert payload["model"] == "api-model"
    assert payload["reasoning_effort"] == "none"
    assert payload["chat_template_kwargs"] == {"enable_thinking": False}
    args_bad = argparse.Namespace(temperature=0.0, top_p=1.0, seed=1,
                                  extra_body_dict={"max_tokens": 9999})
    with pytest.raises(SystemExit):
        ev.build_payload(_p2_row(0), "api-model", 64, args_bad)


def test_run_one_auth_retry_and_provenance(api_server):
    server, base = api_server

    def responder(payload, n, path):
        if n == 1:
            return 503, {"error": {"message": "busy"}}
        return 200, {
            "id": "resp-success",
            "model": "served-qwen-rev2",
            "system_fingerprint": "vllm-test-fp",
            "choices": [{"message": {"content": "Yes", "reasoning_content": "short"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 4,
                      "completion_tokens_details": {"reasoning_tokens": 0}},
        }

    server.responder = responder
    args = argparse.Namespace(
        temperature=0.0, top_p=1.0, seed=20261222, max_tokens=0, max_context=131072,
        max_output_tokens=0, timeout=10, max_retries=2, retry_backoff=0.0,
        api_key="secret-key", reasoning_effort="none", extra_body_dict={},
        run_id="r1", run_label="qwen-api", save_reasoning=True,
    )
    result = ev.run_one(_p2_row(0), base + "/v1", "api-model", args)
    assert result["error"] is None
    assert result["attempts"] == 2
    assert result["response_model"] == "served-qwen-rev2"
    assert result["system_fingerprint"] == "vllm-test-fp"
    assert result["response_id"] == "resp-success"
    assert result["reasoning_chars"] == len("short")
    assert result["reasoning_content"] == "short"
    assert result["scores"]["exact_match"] == 1.0
    assert len(server.requests) == 2
    req = server.requests[0]
    assert req["path"] == "/v1/chat/completions"
    assert req["headers"]["authorization"] == "Bearer secret-key"
    assert req["payload"]["reasoning_effort"] == "none"


def test_run_one_permanent_400_not_retried(api_server):
    server, base = api_server
    server.responder = lambda payload, n, path: (400, {"error": {"message": "bad model name"}})
    args = argparse.Namespace(
        temperature=0.0, top_p=1.0, seed=1, max_tokens=0, max_context=131072,
        max_output_tokens=0, timeout=10, max_retries=3, retry_backoff=0.0,
        api_key=None, extra_body_dict={},
    )
    result = ev.run_one(_p2_row(0), base, "bad-model", args)
    assert result["attempts"] == 1
    assert result["http_status"] == 400
    assert "bad model name" in (result["error_body"] or "")
    assert result["error"]
    assert len(server.requests) == 1


def test_cli_end_to_end_manifest_and_summarizer(api_server, tmp_path, capsys):
    server, base = api_server
    rows = [_p2_row(i) for i in range(4)]
    dataset = _write_dataset(tmp_path, "P2", rows)
    runs = tmp_path / "runs"
    ev.main([
        "--dataset", str(dataset), "--probe", "P2", "--model", "qwen3.8-27b",
        "--endpoint", base + "/v1", "--api-key", "top-secret-key",
        "--reasoning-effort", "none", "--max-output-tokens", "64",
        "--run-id", "qwen38_p2", "--run-label", "qwen38-api",
        "--out", str(runs), "--concurrency", "2", "--max-retries", "0",
        "--serving-metadata", '{"quantization": "bf16", "tp": 4}',
    ])
    lines = (runs / "qwen38_p2.results.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 4
    manifest = json.loads((runs / "qwen38_p2.manifest.json").read_text(encoding="utf-8"))
    summary = json.loads((runs / "qwen38_p2.summary.json").read_text(encoding="utf-8"))
    assert manifest["requested_model"] == "qwen3.8-27b"
    assert manifest["response_models"] == ["served-qwen"]
    assert manifest["system_fingerprints"] == ["fp-test"]
    assert manifest["reasoning_effort"] == "none"
    assert manifest["auth"] == "bearer"
    assert manifest["serving_metadata"] == {"quantization": "bf16", "tp": 4}
    assert manifest["selection"]["selected"] == 4
    assert manifest["selection"]["eligible"] == 4
    assert manifest["selection"]["rows_total"] == 4
    assert manifest["coverage"]["complete"] is True
    assert summary["P2"]["exact_match"] == 1.0
    assert summary["coverage"]["completed_n"] == 4
    for path in (runs / "qwen38_p2.results.jsonl", runs / "qwen38_p2.manifest.json",
                 runs / "qwen38_p2.summary.json"):
        text = path.read_text(encoding="utf-8")
        assert "top-secret-key" not in text
    assert len(server.requests) == 4
    assert all(r["payload"]["reasoning_effort"] == "none" for r in server.requests)

    # Import and run the API summarizer on the run directory.
    spec = importlib.util.spec_from_file_location(
        "summarize_api_runs", REPO_ROOT / "scripts" / "summarize_api_runs.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    agg = mod.summarize_run_dir(runs)
    group = agg["groups"]["qwen38-api"]
    assert group["probes"]["P2"]["n"] == 4
    assert group["probes"]["P2"]["exact_match"] == 100.0
    assert group["probes"]["P2"]["coverage"]["complete"] is True
    assert group["deployment"]["response_models"] == ["served-qwen"]
    assert group["deployment"]["system_fingerprints"] == ["fp-test"]
    assert group["coverage"]["all_probes_present"] is False
    assert group["coverage"]["all_selected_complete"] is True
    assert group["coverage"]["full_eval_complete"] is False
    out_json = tmp_path / "api_summary.json"
    mod.main(["--runs-dir", str(runs), "--out", str(out_json)])
    assert json.loads(out_json.read_text(encoding="utf-8"))["groups"]["qwen38-api"]["probes"]["P2"]["n"] == 4


def test_cli_output_cap_skips_p4_item(api_server, tmp_path):
    server, base = api_server

    def responder(payload, n, path):
        return 200, {
            "id": f"r-{n}", "model": "served-qwen", "system_fingerprint": "fp",
            "choices": [{"message": {"content": "word word"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 2},
        }

    server.responder = responder
    rows = [_p4_row(0, 70000), _p4_row(1, 1000)]
    dataset = _write_dataset(tmp_path, "P4", rows)
    runs = tmp_path / "runs"
    ev.main([
        "--dataset", str(dataset), "--probe", "P4", "--model", "api-model",
        "--endpoint", base, "--run-id", "p4_cap", "--out", str(runs),
        "--p4-budget-policy", "expected_plus_margin",
        "--max-output-tokens", "65536", "--concurrency", "1", "--max-retries", "0",
    ])
    manifest = json.loads((runs / "p4_cap.manifest.json").read_text(encoding="utf-8"))
    assert manifest["p4_budget_policy"] == "expected_plus_margin"
    assert manifest["selection"]["skipped_by_output_cap"] == 1
    assert manifest["selection"]["skipped_by_context"] == 0
    assert manifest["selection"]["selected"] == 1
    assert manifest["coverage"]["complete"] is True
    lines = (runs / "p4_cap.results.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    row = json.loads(lines[0])
    assert row["sample_id"] == "RTF-P4-00001"
    assert row["max_tokens"] == 2024
    assert len(server.requests) == 1


def test_cli_p4_model_max_budget(api_server, tmp_path):
    server, base = api_server

    def responder(payload, n, path):
        return 200, {
            "id": f"r-{n}", "model": "served-qwen", "system_fingerprint": "fp",
            "choices": [{"message": {"content": "word word"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 2},
        }

    server.responder = responder
    rows = [_p4_row(0, 70000), _p4_row(1, 1000)]
    dataset = _write_dataset(tmp_path, "P4", rows)
    runs = tmp_path / "runs"
    ev.main([
        "--dataset", str(dataset), "--probe", "P4", "--model", "api-model",
        "--endpoint", base, "--run-id", "p4_model_max", "--out", str(runs),
        "--max-context", "131072", "--max-output-tokens", "65536",
        "--p4-budget-policy", "model_max",
        "--concurrency", "1", "--max-retries", "0",
    ])
    manifest = json.loads((runs / "p4_model_max.manifest.json").read_text(encoding="utf-8"))
    assert manifest["p4_budget_policy"] == "model_max"
    assert manifest["max_output_tokens"] == 65536
    assert manifest["selection"]["selected"] == 1
    assert manifest["selection"]["skipped_by_context"] == 0
    assert manifest["selection"]["skipped_by_output_cap"] == 1
    lines = (runs / "p4_model_max.results.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    row = json.loads(lines[0])
    assert row["sample_id"] == "RTF-P4-00001"
    assert row["max_tokens"] == 65536
    assert "model_max_output_tokens=65536" in manifest["max_tokens"]
    summary = json.loads((runs / "p4_model_max.summary.json").read_text(encoding="utf-8"))
    assert "tested only if" in summary["eligibility_rule"]
    assert len(server.requests) == 1
    assert server.requests[0]["payload"]["max_tokens"] == 65536


def test_cli_p4_expected_tokens_override(api_server, tmp_path):
    server, base = api_server

    def responder(payload, n, path):
        return 200, {
            "id": f"r-{n}", "model": "served-qwen", "system_fingerprint": "fp",
            "choices": [{"message": {"content": "word word"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 2},
        }

    server.responder = responder
    rows = [_p4_row(0, 70000), _p4_row(1, 1000)]
    dataset = _write_dataset(tmp_path, "P4", rows)
    counts_file = tmp_path / "gemma4_counts.json"
    counts_file.write_text(json.dumps({
        "tokenizer": "google/gemma-4-26B-A4B",
        "vocab_size": 262144,
        "counts": {"RTF-P4-00000": 5000, "RTF-P4-00001": 2500},
    }), encoding="utf-8")
    runs = tmp_path / "runs"
    ev.main([
        "--dataset", str(dataset), "--probe", "P4", "--model", "api-model",
        "--endpoint", base, "--run-id", "p4_override", "--out", str(runs),
        "--p4-budget-policy", "expected_plus_margin", "--p4-margin-tokens", "1024",
        "--p4-expected-tokens-file", str(counts_file),
        "--concurrency", "1", "--max-retries", "0",
    ])
    lines = (runs / "p4_override.results.jsonl").read_text(encoding="utf-8").splitlines()
    got = {json.loads(l)["sample_id"]: json.loads(l)["max_tokens"] for l in lines}
    assert got == {"RTF-P4-00000": 6024, "RTF-P4-00001": 3524}
    manifest = json.loads((runs / "p4_override.manifest.json").read_text(encoding="utf-8"))
    src = manifest["p4_expected_tokens_source"]
    assert src["tokenizer"] == "google/gemma-4-26B-A4B"
    assert src["vocab_size"] == 262144
    assert len(src["sha256"]) == 64
    assert "[google/gemma-4-26B-A4B]" in manifest["max_tokens"]


def test_cli_resume_and_no_resume(api_server, tmp_path):
    server, base = api_server
    dataset = _write_dataset(tmp_path, "P2", [_p2_row(0), _p2_row(1)])
    runs = tmp_path / "runs"
    argv = [
        "--dataset", str(dataset), "--probe", "P2", "--model", "api-model",
        "--endpoint", base + "/v1", "--run-id", "resume_test", "--out", str(runs),
        "--concurrency", "1", "--max-retries", "0",
    ]
    ev.main(argv)
    assert len(server.requests) == 2
    assert len((runs / "resume_test.results.jsonl").read_text(encoding="utf-8").splitlines()) == 2
    ev.main(argv)  # resume: nothing left to send
    assert len(server.requests) == 2
    assert len((runs / "resume_test.results.jsonl").read_text(encoding="utf-8").splitlines()) == 2
    ev.main(argv + ["--no-resume"])  # explicit rerun truncates old results
    assert len(server.requests) == 4
    assert len((runs / "resume_test.results.jsonl").read_text(encoding="utf-8").splitlines()) == 2


def test_select_rows_deterministic_and_stratified():
    rows = [_p2_row(i, context_length=100 if i < 20 else 200) for i in range(40)]
    a = ev.select_rows(rows, sample_n=8, stratify=True, seed=7)
    b = ev.select_rows(rows, sample_n=8, stratify=True, seed=7)
    assert [r["sample_id"] for r in a] == [r["sample_id"] for r in b]
    assert len(a) == 8 and len({r["sample_id"] for r in a}) == 8
    assert {r["context_length"] for r in a} == {100, 200}
    c = ev.select_rows(rows, sample_n=8, stratify=False, seed=7)
    d = ev.select_rows(rows, sample_n=8, stratify=False, seed=7)
    assert [r["sample_id"] for r in c] == [r["sample_id"] for r in d]


def test_run_inference_script_help():
    import subprocess, sys
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "run_inference.py"), "--help"],
        capture_output=True, text=True, timeout=60,
    )
    assert proc.returncode == 0
    assert "--reasoning-effort" in proc.stdout and "--api-key" in proc.stdout
