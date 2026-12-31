"""Design constants for the P2/P3 Hard & Challenge v2 pilot datasets."""
from __future__ import annotations

HARD_V2_DATASET_VERSION = "hard-p2-p3-v2"
HARD_V2_SAMPLES_PER_VARIANT = 200
HARD_V2_PAIRS_PER_VARIANT = 100

HARD_V2_VARIANTS = {
    "P2-Hard-v2": {
        "probe": "P2",
        "directory": "P2-Hard-v2",
        "tier": "hard",
        "version": "P2-Hard-v2",
        "task_types": ("multi_entity_chain", "conflicting_revisions", "temporal_overlap"),
        "samples": HARD_V2_SAMPLES_PER_VARIANT,
        "pairs": HARD_V2_PAIRS_PER_VARIANT,
    },
    "P2-Challenge-v2": {
        "probe": "P2",
        "directory": "P2-Challenge-v2",
        "tier": "challenge",
        "version": "P2-Challenge-v2",
        "task_types": ("rule_precedence_multi",),
        "samples": HARD_V2_SAMPLES_PER_VARIANT,
        "pairs": HARD_V2_PAIRS_PER_VARIANT,
    },
    "P3-Hard-v2": {
        "probe": "P3",
        "directory": "P3-Hard-v2",
        "tier": "hard",
        "version": "P3-Hard-v2",
        "task_types": ("deep_alias_join", "versioned_conflict", "multi_target_deep"),
        "samples": HARD_V2_SAMPLES_PER_VARIANT,
        "pairs": HARD_V2_PAIRS_PER_VARIANT,
    },
    "P3-Challenge-v2": {
        "probe": "P3",
        "directory": "P3-Challenge-v2",
        "tier": "challenge",
        "version": "P3-Challenge-v2",
        "task_types": ("reverse_versioned",),
        "samples": HARD_V2_SAMPLES_PER_VARIANT,
        "pairs": HARD_V2_PAIRS_PER_VARIANT,
    },
}

HARD_V2_VARIANT_ORDER = ("P2-Hard-v2", "P2-Challenge-v2", "P3-Hard-v2", "P3-Challenge-v2")

P2_FORMAT_REQ = (
    "Output exactly one word: Yes or No. Do not use Markdown, bold, quotes, punctuation, "
    "code blocks, or any explanation."
)
P3_SINGLE_FORMAT_REQ = (
    "Reply with only the code, preserving its characters exactly (including any hyphen); "
    "do not add a trailing period, quotes, Markdown, or any extra text or symbols."
)
P3_MULTI_FORMAT_REQ = (
    "Reply with only the codes in exactly this order, preserving each code exactly, "
    "separated by a comma and a space; do not add a trailing period, quotes, Markdown, "
    "or any extra text or symbols; the comma and space separator is the only added punctuation."
)
P3_STATION_FORMAT_REQ = (
    "Reply with only the station name, with no quotes, punctuation, Markdown, or extra text."
)
