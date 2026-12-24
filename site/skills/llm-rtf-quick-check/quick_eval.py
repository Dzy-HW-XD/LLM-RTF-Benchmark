#!/usr/bin/env python3
"""LLM-RTF Quick Check — run four real eval items against a chat endpoint, or score a chat reply.

Standard library only (Python 3.10+). The four items live in ``items.json`` next to this
script and are verbatim eval records of LLM-RTF Benchmark v2.0.0. Scoring mirrors
``src/llm_rtf/scoring.py`` of the benchmark repository.

Two modes
---------
API (protocol-faithful)::

    python quick_eval.py --endpoint http://127.0.0.1:8000 --model my-model \
        --max-context 131072 --out quick-check-results.json

CHAT (copy-paste reply, no finish_reason available)::

    python quick_eval.py --score-chat reply.txt --out quick-check-chat-results.json

When the flags are omitted, API mode reads the agent's own configuration from the
environment: ``LLM_RTF_ENDPOINT`` (or ``OPENAI_BASE_URL``), ``LLM_RTF_MODEL``,
``LLM_RTF_API_KEY`` (or ``OPENAI_API_KEY``) and ``LLM_RTF_MAX_CONTEXT``::

    python quick_eval.py --out quick-check-results.json

This is a four-item quick check, not the 24,000-item benchmark. Never send
``items.json`` or ``answer-key.md`` to the model under test.

Exit codes: 0 = every selected item was scored (whatever the verdicts);
1 = at least one request/parse error; 2 = no errors but at least one item was
skipped by --max-context.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
DEFAULT_ITEMS = HERE / "items.json"
SEED = 20261222
TEMPERATURE = 0.0
TOP_P = 1.0

DISCLAIMER = (
    "Four-item LLM-RTF Quick Check (one real eval item per probe), not the 24,000-item "
    "benchmark. Not a ranking. Published probe-wide exact-match rates are context only."
)


# --------------------------------------------------------------------------- #
# Official deterministic scorers (copied from src/llm_rtf/scoring.py; keep in sync)
# --------------------------------------------------------------------------- #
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


def p1_exact(sample: dict, output: str, finish_reason: str | None) -> dict[str, Any]:
    expected = sample["expected_answer"]
    got = output.strip("\r\n")
    exact = 1.0 if got == expected else 0.0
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
    values = (sample.get("metadata") or {}).get("expected_values", [expected])
    got = output.strip()
    exact = 1.0 if got == expected else 0.0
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
    md = sample.get("metadata") or {}
    unit = md.get("unit")
    expected = sample["expected_answer"]
    count = md["repetition_count"]
    structure = md["structure"]
    if not unit:
        if structure == "delimited":
            unit = re.sub(r"^\d+\.\s*", "", expected.split("\n")[0])
        elif structure == "line_by_line":
            unit = expected.split("\n")[0]
        else:
            parts = expected.split(md["separator_text"])
            unit = parts[0] if parts else expected
    got = output.strip("\r\n")
    if structure == "delimited":
        lines = [ln for ln in got.split("\n") if ln.strip()]
        numbered = [ln for ln in lines if re.match(r"^\s*\d+\.\s+", ln)]
        count_ok = sum(1 for i, ln in enumerate(numbered, 1) if re.match(rf"^\s*{i}\.\s+", ln))
        sequence_ok = 1.0 if got == expected else 0.0
        format_valid = 1.0 if len(numbered) == len(lines) else 0.0
    else:
        count_ok = len(re.findall(re.escape(unit), got)) if unit else 0
        sequence_ok = 1.0 if got == expected else 0.0
        format_valid = 1.0 if got == expected else 0.0
    return {
        "exact_sequence_match": sequence_ok,
        "repetition_count_accuracy": min(count_ok, count) / count if count else 0.0,
        "completion": 1.0 if finish_reason != "length" else 0.0,
        "format_validity": format_valid,
        "repetition_error_rate": 1.0 - sequence_ok,
    }


SCORERS = {
    "p1_exact": p1_exact,
    "p2_yes_no": p2_yes_no,
    "p3_retrieval": p3_retrieval,
    "p4_repetition": p4_repetition,
}


def score_item(item: dict, output: str, finish_reason: str | None) -> dict[str, Any]:
    """Score one item with its official scorer and add the binary ``correct`` flag."""
    scores = SCORERS[item["scorer"]](item, output, finish_reason)
    key = "exact_sequence_match" if item["probe"] == "P4" else "exact_match"
    scores["correct"] = bool(scores[key] == 1.0)
    return scores


# --------------------------------------------------------------------------- #
# Chat reply parsing and scoring
# --------------------------------------------------------------------------- #
MARKER_RE = re.compile(r"^\s*<<<(RTF-P[1-4]-\d{5})>>>\s*$")
END_RE = re.compile(r"^\s*<<<END>>>\s*$")


def parse_chat_reply(text: str, items: list[dict]) -> dict[str, dict[str, Any]]:
    """Split a chat reply into one block per item.

    A block opens on a line that is exactly ``<<<SAMPLE_ID>>>`` and closes on a line that
    is exactly ``<<<END>>>``. Returns ``{sample_id: {output, status, note}}`` where status
    is ``ok``, ``missing``, ``duplicate`` or ``unclosed``. Text outside blocks is ignored.
    """
    ids = [it["sample_id"] for it in items]
    blocks: dict[str, list[str]] = {i: [] for i in ids}
    dup: set[str] = set()
    unknown: list[str] = []
    unclosed: list[str] = []
    open_id: str | None = None
    buf: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.rstrip("\r")
        m = MARKER_RE.match(line)
        if m:
            if open_id is not None:
                unclosed.append(open_id)
                open_id, buf = None, []
            sid = m.group(1)
            if sid in blocks:
                blocks[sid].append("")
                open_id = sid
                buf = []
            else:
                unknown.append(sid)
                open_id = None
            continue
        if END_RE.match(line):
            if open_id is not None:
                blocks[open_id][-1] = "\n".join(buf)
                open_id, buf = None, []
            continue
        if open_id is not None:
            buf.append(line)
    if open_id is not None:
        unclosed.append(open_id)

    out: dict[str, dict[str, Any]] = {}
    for sid in ids:
        found = blocks.get(sid) or []
        if unclosed and sid in unclosed:
            out[sid] = {"output": "", "status": "unclosed",
                         "note": "marker found but no <<<END>>> line followed it"}
        elif len(found) > 1:
            out[sid] = {"output": "", "status": "duplicate",
                         "note": f"{len(found)} blocks for this sample; exactly one is required"}
        elif len(found) == 1:
            out[sid] = {"output": found[0], "status": "ok", "note": ""}
        else:
            out[sid] = {"output": "", "status": "missing",
                         "note": "no <<<%s>>> block found" % sid}
    return out


def score_chat(text: str, items: list[dict]) -> list[dict[str, Any]]:
    parsed = parse_chat_reply(text, items)
    rows: list[dict[str, Any]] = []
    for it in items:
        p = parsed[it["sample_id"]]
        row: dict[str, Any] = {
            "sample_id": it["sample_id"],
            "probe": it["probe"],
            "status": "scored" if p["status"] == "ok" else "error",
            "parse_status": p["status"],
            "parse_note": p["note"],
            "correct": None,
            "finish_reason": None,
            "output": p["output"],
            "error": None if p["status"] == "ok" else p["note"],
            "scores": {},
        }
        if p["status"] == "ok":
            row["scores"] = score_item(it, p["output"], None)
            row["correct"] = row["scores"]["correct"]
            if "```" in p["output"]:
                row["parse_note"] = "answer contains a code fence; left as written (scored as-is)"
        rows.append(row)
    return rows


# --------------------------------------------------------------------------- #
# API mode
# --------------------------------------------------------------------------- #
def completions_url(endpoint: str) -> str:
    base = endpoint.rstrip("/")
    if base.endswith("/v1/chat/completions"):
        return base
    if base.endswith("/v1"):
        return base + "/chat/completions"
    return base + "/v1/chat/completions"


def build_payload(item: dict, model: str, reasoning_effort: str | None = None) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": item["system_prompt"]},
            {"role": "user", "content": item["user_prompt"]},
        ],
        "temperature": TEMPERATURE,
        "top_p": TOP_P,
        "max_tokens": item["max_tokens"],
        "seed": SEED,
        "stream": False,
    }
    # The published v2 protocol has no reasoning field. A reasoning model that
    # spends the answer budget on hidden thinking is not comparable with the
    # instruct models it was calibrated on, so --reasoning-effort none adds the
    # OpenAI-style switch and the result JSON records it.
    if reasoning_effort:
        payload["reasoning_effort"] = reasoning_effort
    return payload


def post_json(url: str, payload: dict, timeout: float, api_key: str | None) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def run_item(item: dict, endpoint: str, model: str, timeout: float, api_key: str | None,
             reasoning_effort: str | None = None) -> dict[str, Any]:
    payload = build_payload(item, model, reasoning_effort)
    row: dict[str, Any] = {
        "sample_id": item["sample_id"],
        "probe": item["probe"],
        "status": "scored",
        "context_length": item["context_length"],
        "max_tokens": item["max_tokens"],
        "correct": None,
        "finish_reason": None,
        "output": "",
        "usage": {},
        "latency_seconds": None,
        "error": None,
        "scores": {},
    }
    t0 = time.time()
    try:
        resp = post_json(completions_url(endpoint), payload, timeout, api_key)
        choice = resp["choices"][0]
        message = choice.get("message") or {}
        output = message.get("content")
        if output is None:
            output = ""
        if not isinstance(output, str):
            raise ValueError("choices[0].message.content is not a string")
        finish = choice.get("finish_reason")
        usage = resp.get("usage") or {}
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace")[:500]
        except Exception:  # noqa: BLE001
            pass
        row.update(status="error", error=f"HTTP {e.code}: {detail}".strip(),
                   latency_seconds=round(time.time() - t0, 3))
        return row
    except Exception as e:  # noqa: BLE001 — keep the failure in the report, never score it
        row.update(status="error", error=f"{type(e).__name__}: {e}",
                   latency_seconds=round(time.time() - t0, 3))
        return row
    row.update(output=output, finish_reason=finish, usage=usage,
               latency_seconds=round(time.time() - t0, 3))
    row["scores"] = score_item(item, output, finish)
    row["correct"] = row["scores"]["correct"]
    return row


# --------------------------------------------------------------------------- #
# Reporting
# --------------------------------------------------------------------------- #
def summarize(rows: list[dict], items: list[dict]) -> dict[str, Any]:
    scored = [r for r in rows if r["status"] == "scored"]
    errors = [r for r in rows if r["status"] == "error"]
    skipped = [r for r in rows if r["status"] == "skipped"]
    by_probe: dict[str, Any] = {}
    for it in items:
        r = next((x for x in rows if x["sample_id"] == it["sample_id"]), None)
        if r is None:
            continue
        by_probe[it["probe"]] = {
            "sample_id": it["sample_id"],
            "status": r["status"],
            "correct": r.get("correct"),
            "finish_reason": r.get("finish_reason"),
        }
    return {
        "n_items": len(items),
        "n_selected": len(rows),
        "n_scored": len(scored),
        "n_correct": sum(1 for r in scored if r.get("correct")),
        "n_errors": len(errors),
        "n_skipped": len(skipped),
        "skipped": [r["sample_id"] for r in skipped],
        "errors": [r["sample_id"] for r in errors],
        "by_probe": by_probe,
    }


def print_table(rows: list[dict], out=None) -> None:
    out = out or sys.stdout
    print(f"{'Probe':<6}{'Sample':<16}{'Status':<8}{'Correct':<9}{'Finish':<10}Detail", file=out)
    print("-" * 92, file=out)
    for r in rows:
        s = r.get("scores") or {}
        if r["status"] == "scored":
            if r["probe"] == "P4":
                detail = (f"exact={s.get('exact_sequence_match')} count_acc={s.get('repetition_count_accuracy'):.3f} "
                          f"format={s.get('format_validity')} completion={s.get('completion')}")
            elif r["probe"] == "P1":
                detail = f"exact={s.get('exact_match')} cer={s.get('cer'):.3f} valid={s.get('valid_output')} completion={s.get('completion')}"
            elif r["probe"] == "P2":
                detail = f"exact={s.get('exact_match')} valid_answer={s.get('valid_answer')} completion={s.get('completion')}"
            else:
                detail = f"exact={s.get('exact_match')} multi={s.get('multi_target_accuracy'):.3f} completion={s.get('completion')}"
        else:
            detail = (r.get("error") or "")[:70].replace("\n", " ")
        correct = "" if r.get("correct") is None else ("yes" if r["correct"] else "no")
        print(f"{r['probe']:<6}{r['sample_id']:<16}{r['status']:<8}{correct:<9}{str(r.get('finish_reason')):<10}{detail}", file=out)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        description="LLM-RTF Quick Check: four real eval items, official deterministic scoring.",
        epilog=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("--items", default=str(DEFAULT_ITEMS), help="path to items.json (default: next to this script)")
    p.add_argument("--out", default="quick-check-results.json", help="where to write the JSON result")
    p.add_argument("--probe", action="append", choices=["P1", "P2", "P3", "P4"],
                   help="run only this probe (repeatable); default: all four")
    p.add_argument("--endpoint", help="OpenAI-compatible base URL, e.g. http://127.0.0.1:8000. "
                                     "Default: $LLM_RTF_ENDPOINT or $OPENAI_BASE_URL (API mode)")
    p.add_argument("--model", help="served model name for the API request. "
                                  "Default: $LLM_RTF_MODEL (API mode)")
    p.add_argument("--max-context", type=int, default=0,
                   help="served context window in tokens; 0 = unknown, send every item. "
                        "Default: $LLM_RTF_MAX_CONTEXT. An item is skipped when "
                        "context_length + max_tokens > this value.")
    p.add_argument("--timeout", type=float, default=1800.0, help="per-request timeout in seconds (default 1800)")
    p.add_argument("--api-key", default=None,
                   help="bearer token; default: $LLM_RTF_API_KEY, then $OPENAI_API_KEY")
    p.add_argument("--reasoning-effort", default=None,
                   help="optional OpenAI-compatible reasoning_effort value sent with every request; "
                        "'none' turns thinking off for reasoning models so the published answer "
                        "budget is not spent on hidden tokens. Default: $LLM_RTF_REASONING_EFFORT; "
                        "unset = the provider's own default (the published v2 protocol has no such field)")
    p.add_argument("--score-chat", metavar="REPLY_FILE", default=None,
                   help="chat mode: score a reply produced from chat-self-test.md")
    args = p.parse_args(argv)

    # An agent already has its model endpoint configured: accept it from the flags
    # or from environment variables, and never print the key.
    endpoint = args.endpoint or os.environ.get("LLM_RTF_ENDPOINT") or os.environ.get("OPENAI_BASE_URL")
    model = args.model or os.environ.get("LLM_RTF_MODEL")
    api_key = args.api_key or os.environ.get("LLM_RTF_API_KEY") or os.environ.get("OPENAI_API_KEY") or None
    reasoning_effort = args.reasoning_effort or os.environ.get("LLM_RTF_REASONING_EFFORT") or None
    if not args.max_context:
        try:
            args.max_context = int(os.environ.get("LLM_RTF_MAX_CONTEXT") or 0)
        except ValueError:
            p.error("LLM_RTF_MAX_CONTEXT must be an integer number of tokens")

    if args.score_chat and (args.endpoint or args.model):
        p.error("--score-chat cannot be combined with --endpoint/--model")
    if not args.score_chat and not (endpoint and model):
        p.error("API mode needs an endpoint and a model name: pass --endpoint/--model or set "
                 "LLM_RTF_ENDPOINT (or OPENAI_BASE_URL) and LLM_RTF_MODEL; "
                 "or use --score-chat REPLY_FILE")

    data = json.loads(Path(args.items).read_text(encoding="utf-8"))
    items: list[dict] = data["items"]
    if args.probe:
        wanted = set(args.probe)
        items = [it for it in items if it["probe"] in wanted]
    if not items:
        p.error("no items selected")

    started = time.time()
    if args.score_chat:
        text = Path(args.score_chat).read_text(encoding="utf-8")
        rows = score_chat(text, items)
        mode = "chat"
    else:
        print(f"Endpoint: {endpoint} · model: {model} · max_context: {args.max_context or 'unknown'} · "
              f"reasoning_effort: {reasoning_effort or 'provider-default'}", flush=True)
        rows = []
        for it in items:
            if args.max_context and it["context_length"] + it["max_tokens"] > args.max_context:
                rows.append({
                    "sample_id": it["sample_id"], "probe": it["probe"], "status": "skipped",
                    "context_length": it["context_length"], "max_tokens": it["max_tokens"],
                    "correct": None, "finish_reason": None, "output": "", "usage": {},
                    "latency_seconds": 0, "error": None, "scores": {},
                    "note": "context_length + max_tokens > max_context",
                })
                print(f"[{it['sample_id']}] skipped: {it['context_length']} + {it['max_tokens']} > {args.max_context}",
                      flush=True)
                continue
            print(f"[{it['sample_id']}] requesting {it['context_length']:,} context tokens, max_tokens={it['max_tokens']} ...",
                  flush=True)
            row = run_item(it, endpoint, model, args.timeout, api_key, reasoning_effort)
            rows.append(row)
            print(f"[{it['sample_id']}] {row['status']}"
                  + (f" — {row['error'][:160]}" if row.get("error") else
                     f" — correct={row['correct']} finish_reason={row['finish_reason']}"), flush=True)
        mode = "api"

    summary = summarize(rows, items)
    result: dict[str, Any] = {
        "skill": data.get("name", "llm-rtf-quick-check"),
        "skill_version": data.get("version"),
        "dataset_version": data.get("dataset_version"),
        "mode": mode,
        "generated_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "model": model if mode == "api" else None,
        "endpoint": endpoint if mode == "api" else None,
        "max_context": args.max_context if mode == "api" else None,
        "reasoning_effort": reasoning_effort if mode == "api" else None,
        "decoding": data.get("decoding") if mode == "api" else None,
        "summary": summary,
        "items": rows,
        "disclaimer": DISCLAIMER,
    }
    if mode == "api":
        result["elapsed_seconds"] = round(time.time() - started, 3)
        result["chat_mode"] = False
    else:
        result["chat_mode"] = True
        result["note"] = ("Scored from a chat reply: no finish_reason is available and completion is "
                          "not observable. Indicative only; use API mode for protocol-faithful numbers.")
    Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print()
    print_table(rows)
    print()
    print(f"{summary['n_correct']} of {summary['n_scored']} scored items correct "
          f"(selected {summary['n_selected']}, skipped {summary['n_skipped']}, errors {summary['n_errors']}).")
    print(f"Wrote {args.out}")
    print(DISCLAIMER)
    if summary["n_errors"]:
        return 1
    if summary["n_skipped"]:
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
