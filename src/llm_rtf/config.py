"""Fixed design constants. Change them only with a new dataset version."""

DATASET_VERSION = "1.0.0"
PROBES = ("P1", "P2", "P3", "P4")
PROBE_COUNTS = {"P1": 5000, "P2": 8000, "P3": 4000, "P4": 3000}
SPLITS = ("train", "validation", "test")
SPLIT_COUNTS = {"train": 14000, "validation": 3000, "test": 3000}
PROBE_SPLIT_COUNTS = {
    "P1": {"train": 3500, "validation": 750, "test": 750},
    "P2": {"train": 5600, "validation": 1200, "test": 1200},
    "P3": {"train": 2800, "validation": 600, "test": 600},
    "P4": {"train": 2100, "validation": 450, "test": 450},
}
PROBE_NAMES = {
    "P1": "Rare Token",
    "P2": "Long-context Binary Decision",
    "P3": "Long-context Retrieval",
    "P4": "Repetition",
}
P1_LENGTHS = (128, 512, 2048, 8192)
P2_LENGTHS = (2048, 8192, 16384, 32768, 65536)
P3_LENGTHS = (2048, 8192, 16384, 32768, 65536)
P2_LENGTH_COUNTS = {2048: 1000, 8192: 1500, 16384: 1500, 32768: 2000, 65536: 2000}
P3_LENGTH_COUNTS = {2048: 800, 8192: 800, 16384: 800, 32768: 800, 65536: 800}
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
P4_COUNTS = (10, 50, 100, 200)
P4_UNIT_LENGTHS = (1, 2, 5, 10, 20)
P4_UNIT_TYPES = ("word", "phrase", "sentence")
P4_SEPARATORS = ("space", "comma", "newline", "pipe")
P4_STRUCTURES = ("continuous", "line_by_line", "delimited")

SYSTEM_COPY = "You are a precise copying assistant. Follow the output format exactly."
SYSTEM_ANALYST = "You are a precise analyst. Read the archive carefully and follow the requested output format exactly."
SYSTEM_RETRIEVE = "You are a precise retrieval assistant. Follow the output format exactly."
SYSTEM_REPEAT = "You are a precise repetition assistant. Follow the output format exactly."
