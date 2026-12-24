"""Fixed design constants for the evaluation-only v2 benchmark.

Change them only with a new dataset version.
"""

DATASET_VERSION = "2.0.0"
EVAL_PARTITION = "eval"
PROBES = ("P1", "P2", "P3", "P4")
PROBE_COUNTS = {"P1": 6000, "P2": 6000, "P3": 6000, "P4": 6000}
PROBE_NAMES = {
    "P1": "Rare Token",
    "P2": "Long-context Binary Decision",
    "P3": "Long-context Retrieval",
    "P4": "Repetition",
}

# P1 is strictly >= 16K tokens; P2/P3 are strictly >= 8K tokens.  No short
# context strata (128/512/2K) remain from v1.
P1_LENGTHS = (16384, 32768)
P1_LENGTH_COUNTS = {16384: 3000, 32768: 3000}
P2_LENGTHS = (8192, 16384, 32768)
P3_LENGTHS = (8192, 16384, 32768)
P2_LENGTH_COUNTS = {8192: 2000, 16384: 2000, 32768: 2000}
P3_LENGTH_COUNTS = {8192: 2000, 16384: 2000, 32768: 2000}

P1_TOKEN_LENGTHS = (1, 2, 3, 4, 8)
P1_CHAR_TYPES = ("unicode", "symbols", "mixed", "identifier")
P1_TASK_FORMS = ("exact_reproduction", "specified_string_copy")
P1_POSITIONS = ("start", "middle", "end")
P2_TASK_TYPES = ("fact", "condition", "temporal", "relation", "multi_evidence", "logic")
P2_POSITIONS = (10, 30, 50, 70, 90)
P2_DISTRACTORS = ("low", "medium", "high")
P2_COMPLEXITIES = ("single", "cross", "multi")
P3_TARGET_TYPES = ("number", "string", "unique_id")
P3_RETRIEVAL_FORMS = ("single", "multi", "conditional")
P3_POSITIONS = (10, 30, 50, 70, 90)
P3_TARGET_LENGTHS = (2, 4, 6, 8)
P3_DISTRACTOR_COUNTS = (0, 5, 10, 20)

# P4 grid: every repetition count in 50..1000 and every unit length in 10..100
# is represented.  The allocation is deliberately non-uniform: 6,000 samples
# are spent mostly on the cheapest cells so that the full range stays feasible
# to evaluate.  Every count has 200 samples and every unit length has 100.
# Every one of the 70 count x unit-length cells contains at least 2 samples.
P4_COUNTS = (50, 100, 200, 400, 600, 800, 1000)
P4_UNIT_LENGTHS = (10, 20, 30, 40, 50, 60, 70, 80, 90, 100)
P4_GRID_COUNTS = {
    (50, 10): 4008, (50, 20): 88, (50, 30): 88, (50, 40): 88, (50, 50): 88, (50, 60): 88, (50, 70): 88, (50, 80): 88, (50, 90): 88, (50, 100): 88,
    (100, 10): 182, (100, 20): 2, (100, 30): 2, (100, 40): 2, (100, 50): 2, (100, 60): 2, (100, 70): 2, (100, 80): 2, (100, 90): 2, (100, 100): 2,
    (200, 10): 182, (200, 20): 2, (200, 30): 2, (200, 40): 2, (200, 50): 2, (200, 60): 2, (200, 70): 2, (200, 80): 2, (200, 90): 2, (200, 100): 2,
    (400, 10): 182, (400, 20): 2, (400, 30): 2, (400, 40): 2, (400, 50): 2, (400, 60): 2, (400, 70): 2, (400, 80): 2, (400, 90): 2, (400, 100): 2,
    (600, 10): 182, (600, 20): 2, (600, 30): 2, (600, 40): 2, (600, 50): 2, (600, 60): 2, (600, 70): 2, (600, 80): 2, (600, 90): 2, (600, 100): 2,
    (800, 10): 182, (800, 20): 2, (800, 30): 2, (800, 40): 2, (800, 50): 2, (800, 60): 2, (800, 70): 2, (800, 80): 2, (800, 90): 2, (800, 100): 2,
    (1000, 10): 182, (1000, 20): 2, (1000, 30): 2, (1000, 40): 2, (1000, 50): 2, (1000, 60): 2, (1000, 70): 2, (1000, 80): 2, (1000, 90): 2, (1000, 100): 2,
}
P4_UNIT_TYPES = ("word", "phrase", "sentence")
P4_SEPARATORS = ("space", "comma", "newline", "pipe")
P4_STRUCTURES = ("continuous", "line_by_line", "delimited")

SYSTEM_COPY = "You are a precise copying assistant. Follow the output format exactly."
SYSTEM_ANALYST = "You are a precise analyst. Read the archive carefully and follow the requested output format exactly."
SYSTEM_RETRIEVE = "You are a precise retrieval assistant. Follow the output format exactly."
SYSTEM_REPEAT = "You are a precise repetition assistant. Follow the output format exactly."
