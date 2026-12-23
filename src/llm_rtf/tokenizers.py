"""Tokenizer-backed measurement and deterministic token-stable filler."""
from __future__ import annotations

import hashlib
import json
import random
import unicodedata
from pathlib import Path
from typing import Any

from .config import DATASET_VERSION

TOKENIZER_SPECS = {
    "qwen2.5-7b-instruct": {
        "model_name": "Qwen/Qwen2.5-7B-Instruct",
        "local_name": "qwen2.5-7b-instruct-bf16",
        "role": "primary_length_control",
    },
    "qwen3-30b-a3b-instruct-2507": {
        "model_name": "Qwen/Qwen3-30B-A3B-Instruct-2507",
        "local_name": "Qwen3-30B-A3B-Instruct-2507",
        "role": "secondary_audit",
    },
}
PRIMARY = "qwen2.5-7b-instruct"
SECONDARY = "qwen3-30b-a3b-instruct-2507"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


class TokenizerSet:
    """Loads both Qwen tokenizers and records reproducible metadata."""

    def __init__(self, paths: dict[str, str]):
        from transformers import AutoTokenizer, __version__ as transformers_version

        self.paths = paths
        self.transformers_version = transformers_version
        self.toks = {}
        self.meta: dict[str, Any] = {
            "dataset_version": DATASET_VERSION,
            "primary_tokenizer": PRIMARY,
            "transformers_version": transformers_version,
            "tokenizers": {},
        }
        for name, spec in TOKENIZER_SPECS.items():
            if name not in paths:
                raise ValueError(f"missing tokenizer path for {name}")
            path = Path(paths[name])
            tok = AutoTokenizer.from_pretrained(str(path), trust_remote_code=False, use_fast=True)
            self.toks[name] = tok
            tokenizer_json = path / "tokenizer.json"
            self.meta["tokenizers"][name] = {
                "model_name": spec["model_name"],
                "tokenizer_name": tok.__class__.__name__,
                "tokenizer_revision": sha256_file(tokenizer_json),
                "tokenizer_version": f"transformers-{transformers_version}",
                "tokenizer_json_sha256": sha256_file(tokenizer_json),
                "vocab_size": len(tok),
                "model_local_path": str(path),
                "role": spec["role"],
                "chat_template_sha256": hashlib.sha256(
                    str(tok.chat_template).encode("utf-8")
                ).hexdigest(),
                "special_token_ids": {
                    "bos": tok.bos_token_id,
                    "eos": tok.eos_token_id,
                    "pad": tok.pad_token_id,
                    "im_start": tok.convert_tokens_to_ids("<|im_start|>"),
                    "im_end": tok.convert_tokens_to_ids("<|im_end|>"),
                },
            }
        self.primary = self.toks[PRIMARY]
        self.secondary = self.toks[SECONDARY]

    def encode(self, name: str, text: str) -> list[int]:
        return self.toks[name].encode(text, add_special_tokens=False)

    def count(self, name: str, text: str) -> int:
        return len(self.encode(name, text))

    def decode(self, name: str, ids: list[int]) -> str:
        return self.toks[name].decode(ids, skip_special_tokens=False)

    def render(self, name: str, system: str, user: str) -> str:
        return self.toks[name].apply_chat_template(
            [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            tokenize=False,
            add_generation_prompt=True,
        )

    def primary_render(self, system: str, user: str) -> str:
        return self.render(PRIMARY, system, user)

    def write_metadata(self, path: str | Path, *, stats: dict | None = None) -> None:
        data = dict(self.meta)
        if stats:
            data.update(stats)
        Path(path).write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )


class Filler:
    """Token-stable neutral archive filler.

    Each filler token is either a one-token ASCII word (with a leading space)
    or a newline. The base sequence is validated once against the primary
    tokenizer; slices are adjusted at their edges so they never start/end in a
    newline and never create double newlines.
    """

    WORDS = """
    the crew checked valve pressure noted stable reading routine inspection log
    shift panel signal status safe clear normal door gate pump line north south
    east west unit bay zone store record review report update test pass fail
    open closed dry wet warm cool low high main back front left right early
    late daily weekly river valley garden harbor lantern marble pebble quartz
    raven timber willow winter summer spring autumn meadow forest summit
    island prairie thunder beacon cipher falcon granite ivory jasper kelp
    nectar onyx orbit orchard parcel pillar prism ribbon saddle shelter
    silver simple solid spark stone stream sunset table temple ticket tower
    trail valley velvet vessel village violet water weather window winter
    """.split()

    def __init__(self, tokset: TokenizerSet):
        self.ts = tokset
        self.tok = tokset.primary
        self.nl = self.ts.encode(PRIMARY, "\n")[0]
        word_ids: list[int] = []
        for word in self.WORDS:
            ids = self.ts.encode(PRIMARY, " " + word)
            if len(ids) == 1 and ids[0] != self.nl:
                word_ids.append(ids[0])
        # Keep a stable, deterministic word pool.
        self.word_ids = sorted(set(word_ids))
        if len(self.word_ids) < 20:
            raise RuntimeError("could not find enough one-token filler words")
        rng = random.Random(20261222)
        base: list[int] = []
        while len(base) < 131072:
            line_len = rng.randint(7, 13)
            for _ in range(line_len):
                base.append(rng.choice(self.word_ids))
            if len(base) < 131072 - 2:
                base.append(self.nl)
        self.base = base[:131072]
        text = self.tok.decode(self.base, skip_special_tokens=False)
        encoded = self.ts.encode(PRIMARY, text)
        self.stable = encoded == self.base
        if not self.stable:
            # Conservative fallback: words separated by single spaces.
            base = []
            while len(base) < 131072:
                base.append(rng.choice(self.word_ids))
            self.base = base
            self.stable = self.ts.encode(
                PRIMARY, self.tok.decode(self.base, skip_special_tokens=False)
            ) == self.base
            if not self.stable:
                raise RuntimeError("filler sequence is not tokenizer-stable")

    def tokens(self, n: int, seed: int) -> list[int]:
        """Return exactly n token ids, starting and ending with a word token."""
        if n <= 0:
            raise ValueError("filler length must be positive")
        if n == 1:
            return [self.word_ids[seed % len(self.word_ids)]]
        start = (seed * 2654435761 + 1013904223) % (len(self.base) - n - 1)
        if start < 0:
            start = 0
        out = list(self.base[start : start + n])
        # Never let a block start/end with a newline. Replacing a newline by a
        # word keeps the token count and avoids double-newline merges.
        if out[0] == self.nl:
            out[0] = self.word_ids[seed % len(self.word_ids)]
        if out[-1] == self.nl:
            out[-1] = self.word_ids[(seed + 7) % len(self.word_ids)]
        return out

    def text(self, n: int, seed: int) -> str:
        return self.tok.decode(self.tokens(n, seed), skip_special_tokens=False)
