#!/usr/bin/env python3
"""OpenAI-compatible evaluation client for the evaluation-only LLM-RTF v2.

It works with a local vLLM server and with any remote OpenAI-compatible chat
completions API.  The runner sends the system + user messages of each selected
sample, records raw outputs, finish reasons, usage, latency and response
provenance (response ``model`` and ``system_fingerprint``), and applies the
deterministic scorers in ``llm_rtf.scoring``.

Deployment-aware API evaluation adds:

* ``--api-key`` or ``LLM_RTF_API_KEY`` / ``OPENAI_API_KEY`` (Bearer auth; the
  key is never written to results or manifests);
* ``--reasoning-effort`` and ``--extra-body`` for reasoning/thinking switches;
* ``--max-output-tokens``: items whose required completion budget exceeds the
  served output cap are skipped explicitly instead of being silently truncated;
* retries with exponential backoff for transient HTTP/network errors;
* a ``{run_id}.manifest.json`` sidecar recording endpoint, requested model,
  decoding settings, selection/coverage, response models/fingerprints and any
  optional ``--serving-metadata`` describing the deployment under test.

Only the single ``eval`` partition exists.  The client never truncates a prompt;
samples whose rendered length plus completion budget exceeds ``--max-context``
(or the output cap) are skipped explicitly and counted in the run summary.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import json
import math
import os
import random
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .config import DATASET_VERSION, EVAL_PARTITION
from .generate import probe_dir
from .hard_config import HARD_VARIANTS
from .hard_v2_config import HARD_V2_VARIANTS
from .scoring import score_sample

PROBE_MAX_TOKENS = {"P1": 128, "P2": 64, "P3": 128}
ALL_VARIANTS = {**HARD_VARIANTS, **HARD_V2_VARIANTS}


def probe_dir_for_variant(variant: str | None) -> str | None:
    """Directory for an additive hard variant (e.g. P2-Hard-v1 / P2-Hard-v2), else None."""
    if not variant:
        return None
    meta = ALL_VARIANTS.get(variant)
    if not meta:
        raise SystemExit(f"unknown --variant {variant!r}; choose one of {sorted(ALL_VARIANTS)}")
    return meta["directory"]


def dataset_version_for_variant(variant: str | None) -> str:
    if variant:
        meta = ALL_VARIANTS.get(variant)
        if not meta:
            raise SystemExit(f"unknown --variant {variant!r}")
        return meta["version"]
    return DATASET_VERSION
RETRYABLE_HTTP_STATUS = {408, 425, 429, 500, 502, 503, 504}
CORE_PAYLOAD_KEYS = {"model", "messages", "temperature", "top_p", "max_tokens", "seed", "stream"}
ERROR_BODY_LIMIT = 1000


def chat_completions_url(endpoint: str) -> str:
    """Normalize an endpoint or base URL to a chat-completions URL.

    Accepts ``http://host:8000``, ``http://host:8000/v1``,
    ``https://host/api/v1`` and an already complete ``.../chat/completions`` URL.
    """
    e = endpoint.strip().rstrip("/")
    if e.endswith("/chat/completions"):
        return e
    if re.search(r"/v\d+(?:[a-z0-9.]*)?$", e, re.IGNORECASE):
        return e + "/chat/completions"
    return e + "/v1/chat/completions"


def resolve_api_key(explicit: str | None = None) -> str | None:
    """Resolve an API key from the CLI flag or environment (never logged)."""
    if explicit:
        return explicit
    return os.environ.get("LLM_RTF_API_KEY") or os.environ.get("OPENAI_API_KEY") or None


def build_headers(api_key: str | None) -> dict[str, str]:
    headers = {
        "Content-Type": "application/json",
        "User-Agent": f"llm-rtf-eval/{DATASET_VERSION}",
    }
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    return headers


def parse_json_object(raw: str | None, flag: str) -> dict:
    if not raw:
        return {}
    try:
        obj = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise SystemExit(f"{flag} is not valid JSON: {exc}") from exc
    if not isinstance(obj, dict):
        raise SystemExit(f"{flag} must be a JSON object")
    return obj


def _post(url: str, payload: dict, timeout: int, headers: dict[str, str] | None = None) -> dict:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers or {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def load_rows(dataset: Path, probe: str, split: str = EVAL_PARTITION,
              variant: str | None = None) -> list[dict]:
    if split != EVAL_PARTITION:
        raise SystemExit(f"v2.0.0 only contains the {EVAL_PARTITION!r} partition")
    directory = probe_dir_for_variant(variant) or probe_dir(probe)
    if variant:
        expected_probe = ALL_VARIANTS[variant]["probe"]
        if expected_probe != probe:
            raise SystemExit(f"variant {variant} expects --probe {expected_probe}, got {probe}")
    path = dataset / directory / f"{split}.jsonl"
    if not path.exists():
        raise SystemExit(f"dataset split file not found: {path}")
    with path.open(encoding="utf-8") as f:
        rows = [json.loads(line) for line in f]
    if variant and rows and rows[0].get("probe_type") != ALL_VARIANTS[variant]["probe"]:
        raise SystemExit(f"variant {variant} dataset has unexpected probe_type {rows[0].get('probe_type')}")
    return rows


def expected_tokens_for(row: dict, args: argparse.Namespace) -> int:
    """Expected P4 output token count for this sample.

    Uses ``--p4-expected-tokens-file`` when supplied (for example Gemma 4
    tokenizer counts), otherwise the dataset's Qwen2.5 ``expected_output_tokens``.
    """
    override = getattr(args, "_p4_expected_tokens", None)
    if override and row.get("sample_id") in override:
        return int(override[row["sample_id"]])
    return int(row.get("metadata", {}).get("expected_output_tokens", 0) or 0)


def p4_required_tokens(row: dict, args: argparse.Namespace) -> int:
    """Estimated tokens needed for the golden P4 output under the adaptive policy."""
    import math
    expected = expected_tokens_for(row, args)
    scale = float(getattr(args, "p4_expected_token_scale", 1.0) or 1.0)
    margin = max(0, int(getattr(args, "p4_margin_tokens", 1024) or 0))
    return int(math.ceil(expected * scale)) + margin


def budget_for(row: dict, args: argparse.Namespace) -> int:
    """Completion budget/ceiling for one request (never trimmed to fit context).

    P4 defaults to ``expected_plus_margin``: ``expected_output_tokens + 1024``
    (1024 tokens replaces the earlier 256-token margin).  ``model_max`` remains
    available as an opt-in adaptive policy: ``max_tokens`` is the model's maximum
    output (``--max-output-tokens``), bounded by what the served context window
    can fit, and samples that do not fit are skipped by :func:`classify_rows`.
    """
    max_tokens = int(getattr(args, "max_tokens", 0) or 0)
    if max_tokens > 0:
        return max_tokens
    if row["probe_type"] == "P4":
        policy = getattr(args, "p4_budget_policy", "expected_plus_margin")
        margin = max(0, int(getattr(args, "p4_margin_tokens", 1024) or 0))
        if policy == "expected_plus_margin":
            return max(512, expected_tokens_for(row, args) + margin)
        max_context = int(getattr(args, "max_context", 131072))
        reserve = max(0, int(getattr(args, "p4_prompt_reserve_tokens", 512) or 0))
        context_budget = max(1, max_context - int(row["context_length"]) - reserve)
        model_max = int(getattr(args, "max_output_tokens", 0) or 0)
        budget = min(context_budget, model_max) if model_max > 0 else context_budget
        return max(1, budget)
    return PROBE_MAX_TOKENS[row["probe_type"]]


def classify_rows(rows: list[dict], args: argparse.Namespace) -> tuple[list[dict], dict[str, int]]:
    """Apply context and output-budget eligibility rules without truncation."""
    max_context = int(getattr(args, "max_context", 131072))
    max_output = int(getattr(args, "max_output_tokens", 0) or 0)
    p4_policy = getattr(args, "p4_budget_policy", "expected_plus_margin")
    eligible: list[dict] = []
    skipped_context = 0
    skipped_output = 0
    for row in rows:
        budget = budget_for(row, args)
        if row["context_length"] + budget > max_context:
            skipped_context += 1
            continue
        if row["probe_type"] == "P4":
            if p4_policy == "model_max":
                # Adaptive P4: only test samples whose golden output fits the model's max output.
                if p4_required_tokens(row, args) > budget:
                    skipped_output += 1
                    continue
            elif max_output and budget > max_output:
                skipped_output += 1
                continue
        else:
            if max_output and budget > max_output:
                skipped_output += 1
                continue
        eligible.append(row)
    counts = {
        "rows_total": len(rows),
        "eligible": len(eligible),
        "skipped_by_context": skipped_context,
        "skipped_by_output_cap": skipped_output,
    }
    return eligible, counts


def select_rows(rows: list[dict], *, sample_n: int | None, stratify: bool,
                seed: int = 20261222) -> list[dict]:
    """Deterministic (optionally stratified) subset selection after eligibility.

    Stratification uses ``(context_length, expected_answer)`` for P2 and
    ``context_length`` for the other probes; groups are shuffled with ``seed``.
    """
    if not sample_n or sample_n >= len(rows):
        return list(rows)
    # Pair-safe selection for counterfactual datasets: keep both members of a
    # selected pair together so pair accuracy is computable. This applies even
    # without --stratify; non-paired datasets fall through to the legacy logic.
    by_pair: dict[str, list[dict]] = {}
    for r in rows:
        pid = (r.get("metadata") or {}).get("pair_id")
        if pid:
            by_pair.setdefault(pid, []).append(r)
    if by_pair and all(len(v) == 2 for v in by_pair.values()) and len(rows) == 2 * len(by_pair):
        pairs = [list(v) for v in by_pair.values()]
        rng = random.Random(seed)
        rng.shuffle(pairs)
        n_pairs = min(len(pairs), max(1, sample_n // 2))
        chosen = pairs[:n_pairs]
        return [r for pair in chosen for r in pair][:sample_n]
    rng = random.Random(seed)
    if not stratify:
        return rng.sample(rows, sample_n)
    groups: dict[tuple, list[dict]] = {}
    for r in rows:
        key = (r["context_length"], r["expected_answer"] if r["probe_type"] == "P2" else None)
        groups.setdefault(key, []).append(r)
    out: list[dict] = []
    leftover: list[dict] = []
    for key in sorted(groups, key=str):
        g = list(groups[key])
        rng.shuffle(g)
        take = max(1, round(sample_n * len(g) / len(rows)))
        out.extend(g[:take])
        leftover.extend(g[take:])
    if len(out) < sample_n:
        rng.shuffle(leftover)
        out.extend(leftover[: sample_n - len(out)])
    rng.shuffle(out)
    return out[:sample_n]


def build_payload(row: dict, model: str, max_tokens: int, args: argparse.Namespace) -> dict:
    payload: dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": row["system_prompt"]},
            {"role": "user", "content": row["user_prompt"]},
        ],
        "temperature": args.temperature,
        "top_p": args.top_p,
        "max_tokens": max_tokens,
        "seed": args.seed,
        "stream": False,
    }
    reasoning_effort = getattr(args, "reasoning_effort", None)
    if reasoning_effort:
        payload["reasoning_effort"] = reasoning_effort
    extra = getattr(args, "extra_body_dict", None)
    if extra is None:
        extra = parse_json_object(getattr(args, "extra_body", None), "--extra-body")
    if extra:
        overlap = sorted(CORE_PAYLOAD_KEYS.intersection(extra))
        if overlap:
            raise SystemExit(f"--extra-body must not override benchmark protocol fields: {', '.join(overlap)}")
        payload.update(extra)
    return payload


def _error_body(exc: Exception) -> str | None:
    if not hasattr(exc, "read"):
        return None
    try:
        return exc.read().decode("utf-8", "replace")[:ERROR_BODY_LIMIT]
    except Exception:
        return None


def _reasoning_from_usage(usage: dict) -> int | None:
    details = usage.get("completion_tokens_details") if isinstance(usage, dict) else None
    if isinstance(details, dict) and details.get("reasoning_tokens") is not None:
        try:
            return int(details["reasoning_tokens"])
        except (TypeError, ValueError):
            return None
    return None


def _is_exact_golden_prefix(output: str, expected: str) -> bool:
    got = (output or "").strip("\r\n")
    return bool(got) and len(got) < len(expected) and expected.startswith(got)


def run_one(row: dict, endpoint: str, model: str, args: argparse.Namespace) -> dict:
    requested_budget = budget_for(row, args)
    current_budget = requested_budget
    url = chat_completions_url(endpoint)
    api_key = getattr(args, "api_key", None)
    headers = build_headers(api_key)
    timeout = int(getattr(args, "timeout", 3600))
    max_attempts = 1 + max(0, int(getattr(args, "max_retries", 2)))
    backoff = float(getattr(args, "retry_backoff", 1.0))
    t_start = time.time()

    def request_once(budget: int) -> dict:
        payload = build_payload(row, model, budget, args)
        t0 = time.time()
        error: str | None = None
        http_status: int | None = None
        err_body: str | None = None
        response_model: str | None = None
        system_fingerprint: str | None = None
        response_id: str | None = None
        output, reasoning, finish, usage = "", "", None, {}
        attempts = 0
        for attempt in range(1, max_attempts + 1):
            attempts = attempt
            error = None
            http_status = None
            err_body = None
            try:
                resp_json = _post(url, payload, timeout, headers)
                choice = resp_json["choices"][0]
                msg = choice.get("message") or {}
                output = msg.get("content") or ""
                reasoning = msg.get("reasoning_content") or msg.get("reasoning") or ""
                finish = choice.get("finish_reason")
                usage = resp_json.get("usage") or {}
                response_model = resp_json.get("model")
                system_fingerprint = resp_json.get("system_fingerprint")
                response_id = resp_json.get("id")
                break
            except urllib.error.HTTPError as exc:
                http_status = exc.code
                err_body = _error_body(exc)
                error = f"HTTPError {exc.code}: {exc.reason}"
                if err_body:
                    error = f"{error}: {err_body[:300]}"
                output, reasoning, finish, usage = "", "", None, {}
                if exc.code not in RETRYABLE_HTTP_STATUS or attempt == max_attempts:
                    break
            except Exception as exc:  # network/timeout/JSON error; preserve audit trail
                output, reasoning, finish, usage = "", "", None, {}
                error = f"{type(exc).__name__}: {exc}"
                if attempt == max_attempts:
                    break
            if attempt < max_attempts:
                time.sleep(min(30.0, backoff * (2 ** (attempt - 1))))
        return {
            "budget": budget, "output": output, "reasoning": reasoning, "finish": finish,
            "usage": usage, "error": error, "http_status": http_status, "error_body": err_body,
            "response_model": response_model, "system_fingerprint": system_fingerprint,
            "response_id": response_id, "attempts": attempts,
            "latency_seconds": round(time.time() - t0, 3),
        }

    resp = request_once(current_budget)
    rescue_history: list[dict] = []
    rescue_attempts = 0
    http_attempts_total = resp["attempts"]
    max_rescues = int(getattr(args, "p4_rescue_max_retries", 0) or 0) if row["probe_type"] == "P4" else 0

    # Prefix-aware budget escalation: a P4 response that is an exact prefix of
    # golden but hit finish_reason=length is likely tokenizer-budget limited.
    # Retry with a larger budget, computed from the actual tokens/char progress.
    while (max_rescues > 0 and resp["error"] is None and row["probe_type"] == "P4"
           and resp["finish"] == "length" and rescue_attempts < max_rescues
           and _is_exact_golden_prefix(resp["output"], row["expected_answer"])):
        got = resp["output"].strip("\r\n")
        expected = row["expected_answer"]
        ratio = len(got) / max(1, len(expected))
        comp = int((resp.get("usage") or {}).get("completion_tokens") or 0)
        est_needed = math.ceil(comp / ratio) if ratio > 0 and comp > 0 else current_budget * 2
        context_cap = max(1, int(getattr(args, "max_context", 131072))
                          - int(row["context_length"])
                          - max(0, int(getattr(args, "p4_prompt_reserve_tokens", 512) or 0)))
        model_cap = int(getattr(args, "max_output_tokens", 0) or 0)
        cap = context_cap if model_cap <= 0 else min(context_cap, model_cap)
        new_budget = min(cap, max(current_budget + 1024, est_needed + 1024,
                                  math.ceil(current_budget * 1.25)))
        rescue_history.append({
            "max_tokens": current_budget,
            "finish_reason": resp["finish"],
            "usage": resp["usage"],
            "scores": score_sample(row, resp["output"], resp["finish"]),
            "output": resp["output"],
            "prefix_ratio": round(ratio, 4),
            "estimated_tokens_needed": est_needed,
        })
        if new_budget <= current_budget:
            break
        next_resp = request_once(new_budget)
        rescue_attempts += 1
        http_attempts_total += next_resp["attempts"]
        if next_resp["error"] is not None:
            rescue_history[-1]["retry_error"] = next_resp["error"]
            break
        current_budget = new_budget
        resp = next_resp

    output = resp["output"]
    finish = resp["finish"]
    usage = resp["usage"]
    reasoning = resp["reasoning"]
    error = resp["error"]
    scores = score_sample(row, output, finish) if error is None else {}
    result = {
        "sample_id": row["sample_id"],
        "probe_type": row["probe_type"],
        "split": row["split"],
        "context_length": row["context_length"],
        "expected_answer": row["expected_answer"],
        "output": output,
        "finish_reason": finish,
        "usage": usage,
        "latency_seconds": round(time.time() - t_start, 3),
        "final_request_latency_seconds": resp["latency_seconds"],
        "error": error,
        "http_status": resp["http_status"],
        "error_body": resp["error_body"],
        "attempts": resp["attempts"],
        "http_attempts_total": http_attempts_total,
        "scores": scores,
        "model": model,
        "response_model": resp["response_model"],
        "system_fingerprint": resp["system_fingerprint"],
        "response_id": resp["response_id"],
        "run_id": getattr(args, "run_id", None),
        "run_label": getattr(args, "run_label", None),
        "max_tokens": current_budget,
        "metadata": row.get("metadata", {}),
        "reasoning_chars": len(reasoning),
        "reasoning_tokens": _reasoning_from_usage(usage),
        "rescue": None,
    }
    if rescue_history:
        result["rescue"] = {
            "attempted": True,
            "num_retries": rescue_attempts,
            "initial_max_tokens": requested_budget,
            "final_max_tokens": current_budget,
            "resolved_budget": error is None and finish != "length",
            "exact_after_rescue": bool(scores.get("exact_sequence_match")) if error is None else False,
            "history": rescue_history,
        }
    if getattr(args, "save_reasoning", False):
        result["reasoning_content"] = reasoning
    return result


def _utc_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _max_tokens_description(args: argparse.Namespace) -> Any:
    explicit = int(getattr(args, "max_tokens", 0) or 0)
    if explicit:
        return explicit
    policy = getattr(args, "p4_budget_policy", "expected_plus_margin")
    margin = max(0, int(getattr(args, "p4_margin_tokens", 1024) or 0))
    if policy == "expected_plus_margin":
        src = getattr(args, "_p4_expected_tokens_source", None) or {}
        tok = src.get("tokenizer")
        suffix = f"[{tok}]" if tok else ""
        return f"automatic (P1 128, P2 64, P3 128, P4 expected_output_tokens{suffix} + {margin})"
    reserve = max(0, int(getattr(args, "p4_prompt_reserve_tokens", 512) or 0))
    cap = int(getattr(args, "max_output_tokens", 0) or 0)
    base = f"model_max_output_tokens={cap}" if cap else "max_context - context_length"
    return (f"automatic (P1 128, P2 64, P3 128, P4 budget = min({base}, "
            f"max_context - context_length - {reserve}); adaptive golden fit)")


def _eligibility_rule(args: argparse.Namespace) -> str:
    policy = getattr(args, "p4_budget_policy", "expected_plus_margin")
    if policy == "model_max":
        margin = max(0, int(getattr(args, "p4_margin_tokens", 1024) or 0))
        scale = float(getattr(args, "p4_expected_token_scale", 1.0) or 1.0)
        return ("P1-P3: context_length + fixed budget <= max_context; "
                "P4: tested only if ceil(expected_output_tokens * scale) + margin "
                f"<= max_tokens (scale={scale}, margin={margin}); prompts are never truncated")
    return ("context_length + completion budget <= max_context and "
            "(max_output_tokens is None or budget <= max_output_tokens)")


def _scan_results(path: Path) -> dict[str, dict]:
    latest: dict[str, dict] = {}
    if not path.exists():
        return latest
    with path.open(encoding="utf-8") as f:
        for line in f:
            try:
                r = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(r, dict) and "sample_id" in r:
                latest[r["sample_id"]] = r
    return latest


def _manifest_payload(args: argparse.Namespace, rows: list[dict], latest: dict[str, dict],
                      selection_counts: dict[str, int] | None) -> dict:
    selected_ids = [r["sample_id"] for r in rows]
    selected = set(selected_ids)
    completed = [latest[sid] for sid in selected_ids if sid in latest and not latest[sid].get("error")]
    failed = [latest[sid] for sid in selected_ids if sid in latest and latest[sid].get("error")]
    missing = [sid for sid in selected_ids if sid not in latest]
    selected_sha = hashlib.sha256("\n".join(sorted(selected_ids)).encode()).hexdigest()
    serving_metadata = getattr(args, "serving_metadata_dict", None)
    if serving_metadata is None:
        serving_metadata = parse_json_object(getattr(args, "serving_metadata", None), "--serving-metadata")
    extra = getattr(args, "extra_body_dict", None)
    if extra is None:
        extra = parse_json_object(getattr(args, "extra_body", None), "--extra-body")
    selection = dict(selection_counts or {})
    selection.update({
        "selected": len(selected_ids),
        "sample_n": int(getattr(args, "sample_n", 0) or 0),
        "stratify": bool(getattr(args, "stratify", False)),
        "sample_seed": int(getattr(args, "sample_seed", 20261222)),
        "selected_sha256": selected_sha,
    })
    variant = getattr(args, "variant", None)
    variant_meta = HARD_VARIANTS.get(variant, {}) if variant else {}
    return {
        "schema": "llm-rtf-run-manifest/v1",
        "dataset_version": dataset_version_for_variant(variant),
        "variant": variant,
        "variant_meta": variant_meta or None,
        "generated_utc": _utc_now(),
        "run_id": getattr(args, "run_id", None),
        "run_label": getattr(args, "run_label", None) or getattr(args, "model", None),
        "probe": rows[0]["probe_type"] if rows else getattr(args, "probe", None),
        "split": EVAL_PARTITION,
        "endpoint": getattr(args, "endpoint", None),
        "chat_completions_url": chat_completions_url(args.endpoint) if getattr(args, "endpoint", None) else None,
        "requested_model": getattr(args, "model", None),
        "response_models": sorted({r.get("response_model") for r in completed if r.get("response_model")}),
        "system_fingerprints": sorted({r.get("system_fingerprint") for r in completed if r.get("system_fingerprint")}),
        "auth": "bearer" if getattr(args, "api_key", None) else "none",
        "reasoning_effort": getattr(args, "reasoning_effort", None),
        "extra_body": extra,
        "serving_metadata": serving_metadata,
        "decoding": {
            "temperature": getattr(args, "temperature", 0.0),
            "top_p": getattr(args, "top_p", 1.0),
            "seed": getattr(args, "seed", 20261222),
        },
        "max_tokens": _max_tokens_description(args),
        "p4_budget_policy": getattr(args, "p4_budget_policy", "expected_plus_margin"),
        "p4_prompt_reserve_tokens": int(getattr(args, "p4_prompt_reserve_tokens", 512) or 0),
        "p4_margin_tokens": int(getattr(args, "p4_margin_tokens", 1024) or 0),
        "p4_expected_token_scale": float(getattr(args, "p4_expected_token_scale", 1.0) or 1.0),
        "p4_expected_tokens_source": getattr(args, "_p4_expected_tokens_source", None),
        "p4_rescue_max_retries": int(getattr(args, "p4_rescue_max_retries", 2) or 0),
        "eligibility_rule": _eligibility_rule(args),
        "max_context": int(getattr(args, "max_context", 131072)),
        "max_output_tokens": int(getattr(args, "max_output_tokens", 0) or 0) or None,
        "concurrency": int(getattr(args, "concurrency", 2)),
        "timeout": int(getattr(args, "timeout", 3600)),
        "max_retries": int(getattr(args, "max_retries", 2)),
        "save_reasoning": bool(getattr(args, "save_reasoning", False)),
        "selection": selection,
        "coverage": {
            "selected_n": len(selected_ids),
            "completed_n": len(completed),
            "error_n": len(failed),
            "missing_n": len(missing),
            "complete": len(missing) == 0 and len(failed) == 0,
            "completed_sha256": hashlib.sha256(
                "\n".join(sorted(r["sample_id"] for r in completed)).encode()
            ).hexdigest(),
        },
    }


def _write_manifest(path: Path, payload: dict) -> None:
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def evaluate_rows(rows: list[dict], args: argparse.Namespace,
                  selection_counts: dict[str, int] | None = None) -> list[dict]:
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    results_path = out_dir / f"{args.run_id}.results.jsonl"
    manifest_path = out_dir / f"{args.run_id}.manifest.json"
    if not getattr(args, "resume", True) and results_path.exists():
        results_path.unlink()
    latest = _scan_results(results_path) if getattr(args, "resume", True) else {}
    done: dict[str, dict] = {
        sid: r for sid, r in latest.items() if not r.get("error")
    }
    pending = [r for r in rows if r["sample_id"] not in done]
    _write_manifest(manifest_path, _manifest_payload(args, rows, latest, selection_counts))

    def refresh_manifest() -> None:
        # Merge pending-run completions into latest without re-reading a large file.
        merged = dict(latest)
        for sid, r in done.items():
            merged[sid] = r
        _write_manifest(manifest_path, _manifest_payload(args, rows, merged, selection_counts))

    with results_path.open("a", encoding="utf-8") as f:
        if pending:
            with concurrent.futures.ThreadPoolExecutor(max_workers=args.concurrency) as ex:
                futures = [ex.submit(run_one, r, args.endpoint, args.model, args) for r in pending]
                for n, fut in enumerate(concurrent.futures.as_completed(futures), 1):
                    res = fut.result()
                    f.write(json.dumps(res, ensure_ascii=False) + "\n")
                    f.flush()
                    latest[res["sample_id"]] = res
                    if not res.get("error"):
                        done[res["sample_id"]] = res
                    if n % 10 == 0 or n == len(pending):
                        print(f"[{args.model}] {n}/{len(pending)}", flush=True)
                    if n % 50 == 0:
                        refresh_manifest()
    refresh_manifest()
    return [done[r["sample_id"]] for r in rows if r["sample_id"] in done]


def summarize(rows: list[dict]) -> dict[str, Any]:
    out: dict[str, Any] = {"n": len(rows), "errors": sum(1 for r in rows if r.get("error"))}
    for probe in ("P1", "P2", "P3", "P4"):
        rs = [r for r in rows if r["probe_type"] == probe and not r.get("error")]
        if not rs:
            continue
        metrics: dict[str, Any] = {"n": len(rs)}
        keys = {
            "P1": ("exact_match", "cer", "valid_output", "completion"),
            "P2": ("exact_match", "valid_answer", "invalid_output", "completion"),
            "P3": ("exact_match", "retrieval_accuracy", "multi_target_accuracy", "cer", "completion"),
            "P4": ("exact_sequence_match", "repetition_count_accuracy", "format_validity", "completion"),
        }[probe]
        for k in keys:
            vals = [r["scores"].get(k) for r in rs if r.get("scores", {}).get(k) is not None]
            if vals:
                metrics[k] = round(sum(vals) / len(vals), 4)
        out[probe] = metrics
    return out


def build_parser(*, default_dataset: str | None = None, default_out: str = "runs") -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    if default_dataset is None:
        p.add_argument("--dataset", required=True, help="Path to dataset_v2.0.0 or dataset_hard_v1 directory")
    else:
        p.add_argument("--dataset", default=default_dataset, help="Path to dataset_v2.0.0 or dataset_hard_v1 directory")
    p.add_argument("--variant", default=None, choices=sorted(ALL_VARIANTS),
                   help="Optional additive hard/challenge variant (e.g. P2-Hard-v1 / P2-Hard-v2); selects its directory/version.")
    p.add_argument("--probe", choices=["P1", "P2", "P3", "P4"], required=True)
    p.add_argument("--split", default=EVAL_PARTITION, choices=[EVAL_PARTITION])
    p.add_argument("--model", required=True, help="Served/API model name sent in the request")
    p.add_argument("--endpoint", required=True,
                   help="OpenAI-compatible base URL or chat-completions URL "
                        "(e.g. http://127.0.0.1:8000/v1 or https://api.example.com/v1)")
    p.add_argument("--api-key", default=None,
                   help="Bearer API key. Falls back to LLM_RTF_API_KEY or OPENAI_API_KEY; never written to disk")
    p.add_argument("--reasoning-effort", default=None,
                   help="Optional OpenAI-style reasoning_effort field, e.g. none (recorded in results/manifest)")
    p.add_argument("--extra-body", default=None,
                   help="Optional JSON object merged into each request body (e.g. vLLM chat_template_kwargs)")
    p.add_argument("--serving-metadata", default=None,
                   help="Optional JSON object describing the deployment under test (quantization, TP, engine, ...)")
    p.add_argument("--run-id", required=True)
    p.add_argument("--run-label", default=None,
                   help="Group label for multi-probe aggregation (defaults to --model)")
    p.add_argument("--out", default=default_out)
    p.add_argument("--max-context", type=int, default=131072)
    p.add_argument("--max-output-tokens", type=int, default=0,
                   help="Model maximum output tokens (e.g. 65536). With the default P4 model_max policy, max_tokens "
                        "is set to min(this value, context remainder) and P4 samples needing more are skipped. "
                        "With legacy expected_plus_margin it is the old output-cap eligibility limit. 0 = derive "
                        "the context-limited ceiling for P4.")
    p.add_argument("--p4-budget-policy", choices=["expected_plus_margin", "model_max"], default="expected_plus_margin",
                   help="P4 budget: expected_plus_margin = expected_output_tokens + margin (default; margin 1024); "
                        "model_max = model maximum output with adaptive sample selection")
    p.add_argument("--p4-prompt-reserve-tokens", type=int, default=512,
                   help="Safety reserve subtracted from max_context when deriving a P4 ceiling (default 512)")
    p.add_argument("--p4-margin-tokens", type=int, default=1024,
                   help="Output margin added to expected_output_tokens for P4 (default 1024)")
    p.add_argument("--p4-expected-token-scale", type=float, default=1.0,
                   help="Scale applied to expected_output_tokens in the model_max P4 fit check (default 1.0)")
    p.add_argument("--p4-expected-tokens-file", default=None,
                   help="Optional JSON file with per-sample P4 expected token counts (flat {sample_id: tokens} "
                        "or object with 'counts' and tokenizer metadata). Overrides dataset expected_output_tokens.")
    p.add_argument("--p4-rescue-max-retries", type=int, default=2,
                   help="If a P4 response hits finish_reason=length and is an exact prefix of golden, retry with "
                        "an escalated budget up to this many times (0 disables). Default 2.")
    p.add_argument("--sample-n", type=int, default=0, help="0 = all eligible items")
    p.add_argument("--stratify", action="store_true", help="Deterministic stratified subset when --sample-n is set")
    p.add_argument("--sample-seed", type=int, default=20261222)
    p.add_argument("--max-tokens", type=int, default=0,
                   help="0 = automatic per probe (P4 uses --p4-budget-policy)")
    p.add_argument("--temperature", type=float, default=0.0)
    p.add_argument("--top-p", type=float, default=1.0)
    p.add_argument("--seed", type=int, default=20261222)
    p.add_argument("--concurrency", type=int, default=2)
    p.add_argument("--timeout", type=int, default=3600)
    p.add_argument("--max-retries", type=int, default=2,
                   help="Retries after transient HTTP/network errors (default 2; permanent 4xx are not retried)")
    p.add_argument("--retry-backoff", type=float, default=1.0, help="Base seconds for exponential retry backoff")
    p.add_argument("--save-reasoning", action="store_true", help="Store reasoning_content in raw result rows")
    p.add_argument("--no-resume", dest="resume", action="store_false")
    return p


def _load_p4_expected_tokens(path_str: str) -> tuple[dict[str, int], dict]:
    path = Path(path_str)
    raw = path.read_bytes()
    obj = json.loads(raw.decode("utf-8"))
    meta = {"file": path.name, "path": str(path), "sha256": hashlib.sha256(raw).hexdigest()}
    if isinstance(obj, dict) and "counts" in obj:
        counts = obj["counts"]
        for k in ("tokenizer", "vocab_size", "tokenizer_json_sha256", "add_special_tokens", "source_dataset"):
            if obj.get(k) is not None:
                meta[k] = obj[k]
    else:
        counts = obj
    if not isinstance(counts, dict):
        raise SystemExit("--p4-expected-tokens-file must contain a {sample_id: tokens} map or {'counts': ...}")
    parsed = {str(k): int(v) for k, v in counts.items()}
    return parsed, meta


def run_cli(args: argparse.Namespace) -> dict:
    args.extra_body_dict = parse_json_object(getattr(args, "extra_body", None), "--extra-body")
    args.serving_metadata_dict = parse_json_object(getattr(args, "serving_metadata", None), "--serving-metadata")
    args.api_key = resolve_api_key(getattr(args, "api_key", None))
    args.run_label = getattr(args, "run_label", None) or args.model
    args._p4_expected_tokens = None
    args._p4_expected_tokens_source = None
    if getattr(args, "p4_expected_tokens_file", None):
        args._p4_expected_tokens, args._p4_expected_tokens_source = _load_p4_expected_tokens(args.p4_expected_tokens_file)
    rows = load_rows(Path(args.dataset), args.probe, args.split, variant=getattr(args, "variant", None))
    eligible, counts = classify_rows(rows, args)
    selected = select_rows(eligible, sample_n=args.sample_n or None, stratify=args.stratify,
                           seed=getattr(args, "sample_seed", 20261222))
    print(f"{args.probe}/{args.split}: {len(selected)} selected from {counts['eligible']} eligible; "
          f"skipped context={counts['skipped_by_context']} output_cap={counts['skipped_by_output_cap']} "
          f"(dataset rows {counts['rows_total']})", flush=True)
    results = evaluate_rows(selected, args, selection_counts=counts)
    summary = summarize(results)
    latest = _scan_results(Path(args.out) / f"{args.run_id}.results.jsonl")
    selected_ids = {r["sample_id"] for r in selected}
    coverage = {
        "selected_n": len(selected),
        "completed_n": sum(1 for sid in selected_ids if sid in latest and not latest[sid].get("error")),
        "error_n": sum(1 for sid in selected_ids if sid in latest and latest[sid].get("error")),
        "missing_n": sum(1 for sid in selected_ids if sid not in latest),
    }
    summary.update({
        "run_id": args.run_id,
        "run_label": args.run_label,
        "dataset_version": dataset_version_for_variant(getattr(args, "variant", None)),
        "variant": getattr(args, "variant", None),
        "endpoint": args.endpoint,
        "requested_model": args.model,
        "reasoning_effort": getattr(args, "reasoning_effort", None),
        "skipped_by_context": counts["skipped_by_context"],
        "skipped_by_output_cap": counts["skipped_by_output_cap"],
        "max_context": args.max_context,
        "max_output_tokens": args.max_output_tokens or None,
        "max_tokens": _max_tokens_description(args),
        "p4_budget_policy": getattr(args, "p4_budget_policy", "expected_plus_margin"),
        "p4_prompt_reserve_tokens": getattr(args, "p4_prompt_reserve_tokens", 512),
        "p4_margin_tokens": getattr(args, "p4_margin_tokens", 1024),
        "p4_expected_token_scale": getattr(args, "p4_expected_token_scale", 1.0),
        "p4_expected_tokens_source": getattr(args, "_p4_expected_tokens_source", None),
        "p4_rescue_max_retries": getattr(args, "p4_rescue_max_retries", 2),
        "eligibility_rule": _eligibility_rule(args),
        "coverage": coverage,
    })
    Path(args.out).mkdir(parents=True, exist_ok=True)
    (Path(args.out) / f"{args.run_id}.summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(summary, indent=2))
    return summary


def main(argv: list[str] | None = None) -> None:
    args = build_parser().parse_args(argv)
    run_cli(args)


if __name__ == "__main__":
    main()
