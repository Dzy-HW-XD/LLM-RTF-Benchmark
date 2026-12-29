#!/usr/bin/env python3
"""Run LLM-RTF v2 through an OpenAI-compatible endpoint and score real outputs.

This is the server-side entry point used for the published runs.  It is a thin
wrapper around :mod:`llm_rtf.evaluate`, so it supports both local vLLM servers
and remote OpenAI-compatible APIs (Bearer key, reasoning_effort, output caps,
retries, run manifests).  Output budgets follow the protocol: P1/P2/P3 use fixed
small budgets, P4 uses ``expected_output_tokens + 1024`` per item by default
(custom tokenizer counts via ``--p4-expected-tokens-file``; exact-prefix length
rows can be retried with escalated budgets via ``--p4-rescue-max-retries``).

Examples
--------
Local vLLM::

    python scripts/run_inference.py --probe P2 --model Qwen2.5-7B-Instruct \
        --endpoint http://127.0.0.1:18001 --run-id qwen25_v2_p2 --concurrency 16

Remote API::

    python scripts/run_inference.py --dataset dataset_v2.0.0 --probe P1 \
        --model qwen3.8-27b --endpoint https://api.example.com/v1 \
        --api-key "$LLM_RTF_API_KEY" --reasoning-effort none \
        --max-output-tokens 65536 --run-id qwen38_api_p1 --concurrency 16
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from llm_rtf.evaluate import build_parser, run_cli  # noqa: E402


def main() -> None:
    p = build_parser(default_dataset=str(ROOT / "dataset_v2.0.0"), default_out=str(ROOT / "runs"))
    args = p.parse_args()
    run_cli(args)


if __name__ == "__main__":
    main()
