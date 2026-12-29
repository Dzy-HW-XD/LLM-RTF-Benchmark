"""Design constants for the P2/P3 hard/challenge pilot datasets.

These datasets are additive: the original v2.0.0 dataset and its evaluation are
left untouched.  Every new variant has its own directory and version identifier.
"""
from __future__ import annotations

HARD_DATASET_VERSION = "hard-p2-p3-v1"
HARD_PILOT_SAMPLES_PER_VARIANT = 200
HARD_PILOT_PAIRS_PER_VARIANT = 100

HARD_VARIANTS = {
    "P2-Hard-v1": {
        "probe": "P2",
        "directory": "P2-Hard",
        "tier": "hard",
        "version": "P2-Hard-v1",
        "task_types": ("conflicting_evidence", "multi_hop_condition", "temporal_state"),
        "samples": HARD_PILOT_SAMPLES_PER_VARIANT,
        "pairs": HARD_PILOT_PAIRS_PER_VARIANT,
    },
    "P2-Challenge-v1": {
        "probe": "P2",
        "directory": "P2-Challenge",
        "tier": "challenge",
        "version": "P2-Challenge-v1",
        "task_types": ("rule_precedence",),
        "samples": HARD_PILOT_SAMPLES_PER_VARIANT,
        "pairs": HARD_PILOT_PAIRS_PER_VARIANT,
    },
    "P3-Hard-v1": {
        "probe": "P3",
        "directory": "P3-Hard",
        "tier": "hard",
        "version": "P3-Hard-v1",
        "task_types": ("cross_record_join", "near_duplicate", "multi_target"),
        "samples": HARD_PILOT_SAMPLES_PER_VARIANT,
        "pairs": HARD_PILOT_PAIRS_PER_VARIANT,
    },
    "P3-Challenge-v1": {
        "probe": "P3",
        "directory": "P3-Challenge",
        "tier": "challenge",
        "version": "P3-Challenge-v1",
        "task_types": ("conditional_versioned_retrieval",),
        "samples": HARD_PILOT_SAMPLES_PER_VARIANT,
        "pairs": HARD_PILOT_PAIRS_PER_VARIANT,
    },
}

HARD_VARIANT_ORDER = (
    "P2-Hard-v1",
    "P2-Challenge-v1",
    "P3-Hard-v1",
    "P3-Challenge-v1",
)

# Keep the original v2 long-context lengths for comparability; difficulty comes
# from reasoning/evidence structure, not from a new length-only schedule.
HARD_CONTEXT_LENGTHS = (8192, 16384, 32768)
HARD_POSITIONS_PCT = (10, 30, 50, 70, 90)
HARD_DISTRACTOR_COUNTS = (0, 4, 8, 12)
HARD_NODE_NAMES = ("Node A", "Node B", "Node C", "Node D", "Node E", "Node F")
HARD_BATCH_NAMES = ("Batch A", "Batch B", "Batch C", "Batch D")
HARD_STATIONS = ("Orion", "Vega", "Sirius", "Lyra", "Draco", "Cygnus", "Altair", "Rigel", "Mira", "Atlas")
HARD_NEAR_STATION_VARIANTS = {
    "Orion": "Orlon",
    "Vega": "Veqa",
    "Sirius": "Sirlus",
    "Lyra": "Lvra",
    "Draco": "Drako",
    "Cygnus": "Cyqrus",
    "Altair": "Altalr",
    "Rigel": "Riqel",
    "Mira": "Mlra",
    "Atlas": "Atias",
}
HARD_SYSTEM_P2 = "You are a precise analyst. Read the archive carefully and follow the requested output format exactly."
HARD_SYSTEM_P3 = "You are a precise retrieval assistant. Follow the output format exactly."
