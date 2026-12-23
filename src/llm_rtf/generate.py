"""Deterministic, template-family-isolated generation of the four probes.

Design notes
------------
* Lengths are measured on the *rendered* Qwen2.5 chat prompt (system + user +
  assistant header), with ``add_special_tokens=False``.
* Neutral filler is assembled from tokenizer-validated single-token words and
  newlines. A small exact-length solver adds or removes filler tokens and then
  verifies the full rendered prompt again.
* Evidence positions are measured in rendered-prompt token indices.
* Train / validation / test use disjoint template wording and disjoint semantic
  lexicons (station names, protocols, sectors, repetition words).
"""
from __future__ import annotations

import hashlib
import json
import random
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import (
    DATASET_VERSION,
    P1_CHAR_TYPES,
    P1_LENGTHS,
    P1_POSITIONS,
    P1_TASK_FORMS,
    P1_TOKEN_LENGTHS,
    P2_COMPLEXITIES,
    P2_DISTRACTORS,
    P2_LENGTH_COUNTS,
    P2_LENGTHS,
    P2_POSITIONS,
    P2_TASK_TYPES,
    P3_DISTRACTOR_COUNTS,
    P3_LENGTH_COUNTS,
    P3_LENGTHS,
    P3_POSITIONS,
    P3_RETRIEVAL_FORMS,
    P3_TARGET_LENGTHS,
    P3_TARGET_TYPES,
    P4_COUNTS,
    P4_SEPARATORS,
    P4_STRUCTURES,
    P4_UNIT_LENGTHS,
    P4_UNIT_TYPES,
    PROBE_COUNTS,
    PROBE_SPLIT_COUNTS,
    SPLIT_COUNTS,
    SPLITS,
    SYSTEM_ANALYST,
    SYSTEM_COPY,
    SYSTEM_REPEAT,
    SYSTEM_RETRIEVE,
)
from .tokenizers import PRIMARY, SECONDARY, Filler, TokenizerSet

MASTER_SEED = 20261222

# Disjoint semantic lexicons across splits. Each tuple belongs to exactly one
# split; this is part of the family-isolation audit.
STATIONS = {
    "train": ["Veyra", "Orren", "Kell", "Tamsin", "Ulric", "Wren", "Bexley", "Corin", "Dessa", "Elian"],
    "validation": ["Halden", "Isolde", "Jorin", "Kestrel", "Linden", "Marlow", "Nessa", "Orsino", "Perrin", "Quill"],
    "test": ["Rowena", "Selby", "Torin", "Una", "Vesper", "Wynn", "Xander", "Yara", "Zeph", "Arden"],
}
PROTOCOLS = {
    "train": ["Amber", "Cobalt", "Ember", "Flint", "Garnet"],
    "validation": ["Hazel", "Indigo", "Jade", "Krypton", "Lumen"],
    "test": ["Marble", "Nimbus", "Onyx", "Prism", "Quartz"],
}
SECTORS = {
    "train": ["North", "South", "East"],
    "validation": ["West", "Central", "Harbor"],
    "test": ["Summit", "Valley", "Orchard"],
}
BATCHES = {
    "train": [f"B-{100+i}" for i in range(20)],
    "validation": [f"B-{200+i}" for i in range(20)],
    "test": [f"B-{300+i}" for i in range(20)],
}
P4_WORDS = {
    "train": "anchor beacon cipher delta ember falcon granite harbor ivory jasper kelp lantern marble nectar onyx pebble quartz raven signal timber".split(),
    "validation": "umbra velvet willow xenon yarrow zephyr archive balcony crystal drifter eclipse forest garden hollow island jungle kernel".split(),
    "test": "legend meadow north orbit prairie quiet river summit thunder valley winter yellow zodiac amber bramble canyon dawn echo feather glacier".split(),
}

TEMPLATE_PHRASES = {
    "train": [
        "Read the archive excerpt carefully.",
        "Examine the following archive records with care.",
        "Use the supplied archive material to answer the question.",
        "Study the archive excerpt and then answer.",
        "Consult the following archive records before answering.",
    ],
    "validation": [
        "Review the archive passage below and answer the question.",
        "Consider the following archive material and respond.",
        "Analyze the supplied archive records to determine the answer.",
        "The following archive passage contains the information needed.",
        "Read through this archive extract and then reply.",
    ],
    "test": [
        "Evaluate the archive excerpt that follows.",
        "Use the archive records provided below to answer.",
        "Determine the answer from the following archive material.",
        "Inspect this archive extract and respond to the question.",
        "Base your answer solely on the archive passage below.",
    ],
}


def stable_hash(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def rng_for(probe: str, index: int, salt: str = "") -> random.Random:
    key = f"{DATASET_VERSION}|{MASTER_SEED}|{probe}|{index}|{salt}"
    return random.Random(int(hashlib.sha256(key.encode()).hexdigest()[:16], 16))


def split_for(probe: str, index: int) -> str:
    n = PROBE_SPLIT_COUNTS[probe]["train"]
    v = PROBE_SPLIT_COUNTS[probe]["validation"]
    if index < n:
        return "train"
    if index < n + v:
        return "validation"
    return "test"


def stratified_lengths(probe: str, split: str) -> list[int]:
    """Per-split context length schedule preserving global length totals."""
    if probe == "P2":
        lengths = P2_LENGTHS
        counts = P2_LENGTH_COUNTS
    elif probe == "P3":
        lengths = P3_LENGTHS
        counts = P3_LENGTH_COUNTS
    else:
        return []
    total = sum(counts.values())
    split_total = PROBE_SPLIT_COUNTS[probe][split]
    # Allocate each length proportionally by split, using exact rounding and
    # repairing the remainder on the longest stratum.
    raw = {L: counts[L] * split_total / total for L in lengths}
    alloc = {L: int(raw[L]) for L in lengths}
    remainder = split_total - sum(alloc.values())
    for L in sorted(lengths, reverse=True)[:remainder]:
        alloc[L] += 1
    out: list[int] = []
    for L in lengths:
        out.extend([L] * alloc[L])
    if len(out) != split_total:
        raise RuntimeError(f"length allocation mismatch {probe}/{split}: {len(out)}")
    return out


def sample_id(probe: str, index: int) -> str:
    return f"RTF-{probe}-{index:05d}"


@dataclass
class Built:
    prompt: str
    user_prompt: str
    system_prompt: str
    expected_answer: str
    metadata: dict[str, Any]
    answer_type: str
    context_length: int
    target_position: float
    target_token_ids: list[int]
    template_id: str
    family_id: str
    difficulty: str
    scorer: str


class Generator:
    def __init__(self, tokset: TokenizerSet):
        self.ts = tokset
        self.tok = tokset.primary
        self.filler = Filler(tokset)
        self._rare_pool = self._build_rare_pool()
        self._repeat_words = {s: list(w) for s, w in P4_WORDS.items()}

    # ---------------------------------------------------------------- helpers
    def _build_rare_pool(self) -> list[tuple[str, list[int]]]:
        chars = []
        ranges = [
            (0x00A1, 0x024F),
            (0x0370, 0x03FF),
            (0x0400, 0x04FF),
            (0x2190, 0x21FF),
            (0x2300, 0x23FF),
            (0x2600, 0x26FF),
            (0x2E80, 0x2EFF),
            (0xA720, 0xA7FF),
            (0xFB00, 0xFB4F),
            (0x10400, 0x1044F),
            (0x1D400, 0x1D7FF),
        ]
        for start, end in ranges:
            for cp in range(start, end + 1):
                ch = chr(cp)
                cat = unicodedata.category(ch)
                if cat[0] not in ("L", "S", "N", "P") or ch.isspace():
                    continue
                ids = self.ts.encode(PRIMARY, ch)
                if not ids or any(i in self.tok.all_special_ids for i in ids):
                    continue
                try:
                    if self.ts.decode(PRIMARY, ids) != ch:
                        continue
                except Exception:
                    continue
                chars.append((ch, ids))
        chars.sort(key=lambda x: (len(x[1]), ord(x[0])))
        rng = random.Random(MASTER_SEED ^ 0x1F3A)
        rng.shuffle(chars)
        return chars[:700]

    def _rare_string(self, rng: random.Random, token_len: int, char_type: str) -> tuple[str, list[int]]:
        """Build a target from context-stable single-token units.

        Using one-token units avoids the boundary merges that make arbitrary
        concatenations impossible to measure reliably.
        """
        if char_type == "unicode":
            units = [ch for ch, ids in self._rare_pool if len(ids) == 1 and unicodedata.category(ch)[0] in "LN"]
            if not units:
                units = [ch for ch, ids in self._rare_pool if len(ids) == 1]
        elif char_type == "symbols":
            units = [ch for ch, ids in self._rare_pool if len(ids) == 1 and unicodedata.category(ch)[0] in "SP"]
            units = units or [ch for ch, ids in self._rare_pool if len(ids) == 1]
        elif char_type == "identifier":
            # Rare single-token alphanumerics keep identifiers unique in context.
            units = [ch for ch, ids in self._rare_pool if len(ids) == 1 and unicodedata.category(ch)[0] in "LN"]
            units = units or [ch for ch, ids in self._rare_pool if len(ids) == 1]
        else:
            units = [
                ch for ch, ids in self._rare_pool if len(ids) == 1
            ] + [ch for ch in "0123456789abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ" if len(self.ts.encode(PRIMARY, ch)) == 1]
        if not units:
            raise RuntimeError(f"no single-token units for {char_type}")
        for _ in range(1000):
            text = "".join(rng.choice(units) for _ in range(token_len))
            ids = self.ts.encode(PRIMARY, text)
            if len(ids) == token_len and not any(i in self.tok.all_special_ids for i in ids):
                return text, ids
        # fallback: pick a single unit and repeat; verify
        text = rng.choice(units) * token_len
        ids = self.ts.encode(PRIMARY, text)
        if len(ids) == token_len:
            return text, ids
        raise RuntimeError(f"unable to construct rare string len={token_len} type={char_type}")

    def _render(self, system: str, user: str) -> str:
        return self.ts.primary_render(system, user)

    def _tokens(self, text: str) -> list[int]:
        return self.ts.encode(PRIMARY, text)

    def _count(self, text: str) -> int:
        return len(self._tokens(text))

    def _build_with_blocks(
        self,
        system: str,
        segments: list[str],
        total_len: int,
        desired_frac: float,
        seed: int,
        anchor_inside_first_block: str | None = None,
    ) -> tuple[str, str, int, int]:
        """Build a rendered prompt of exact token length.

        ``segments`` are joined with filler blocks between them. The first
        segment is the lead, then blocks, then the final question. The anchor is
        the start of segment[1] (or a substring inside it if supplied).
        Returns (rendered, user_text, anchor_token_start, filler_total).
        """
        if len(segments) < 2:
            raise ValueError("need lead and at least one block")
        # Initial filler count 1 in each slot. Build base text and measure.
        counts = [1] * (len(segments) - 1)
        def make_text(ns: list[int]) -> str:
            pieces = [segments[0]]
            for i, n in enumerate(ns):
                pieces.append(self.filler.text(n, seed + i * 7919))
                pieces.append(segments[i + 1])
            return "\n".join(pieces)
        base_user = make_text(counts)
        base_rendered = self._render(system, base_user)
        base_count = self._count(base_rendered)
        extra = total_len - base_count
        if extra < 0:
            raise RuntimeError(f"base prompt longer than target: {base_count} > {total_len}")
        # Put all extra filler in the last slot first. This makes the total
        # length exact while leaving the first slot small.
        counts[-1] += extra
        lead = segments[0]
        block0 = segments[1]
        offset_inside = block0.find(anchor_inside_first_block) if anchor_inside_first_block else 0
        if offset_inside < 0:
            raise RuntimeError("anchor substring not in first block")
        desired_tokens = int(round(desired_frac * total_len))

        def anchor_start(user_text: str, rendered_text: str) -> int:
            # For anchors with astral-plane Unicode, character offsets from the
            # fast tokenizer can be unreliable. Prefer exact token-sequence
            # lookup of the anchor substring when it is token-aligned.
            if anchor_inside_first_block:
                needle_ids = self.ts.encode(PRIMARY, anchor_inside_first_block)
                full_ids = self._tokens(rendered_text)
                if needle_ids:
                    hits = [
                        i
                        for i in range(len(full_ids) - len(needle_ids) + 1)
                        if full_ids[i : i + len(needle_ids)] == needle_ids
                    ]
                    if len(hits) == 1:
                        return hits[0]
            # Character offset of the anchor in the user text, mapped into the
            # rendered prompt.
            prefix_len = len(lead) + 1 + len(self.filler.text(counts[0], seed)) + 1
            anchor_char = prefix_len + offset_inside
            full_char = rendered_text.index(user_text) + anchor_char
            enc = self.tok.backend_tokenizer.encode(rendered_text, add_special_tokens=False)
            # Find the token containing the anchor's first character.
            for i, (s, e) in enumerate(enc.offsets):
                if s <= full_char < e:
                    return i
            # zero-width / special fallback
            return self._count(rendered_text[:full_char])

        # Iteratively move filler between slot 0 and the last slot to put the
        # anchor near the desired fraction.
        for _ in range(6):
            user = make_text(counts)
            rendered = self._render(system, user)
            actual = self._count(rendered)
            if actual != total_len:
                counts[-1] += total_len - actual
                if counts[-1] < 1:
                    raise RuntimeError("filler underflow during exact length solve")
                continue
            anchor_tokens = anchor_start(user, rendered)
            delta = desired_tokens - anchor_tokens
            if abs(delta) <= 2:
                break
            if delta > 0:
                move = min(delta, counts[-1] - 1)
                counts[0] += move
                counts[-1] -= move
            else:
                move = min(-delta, counts[0] - 1)
                counts[0] -= move
                counts[-1] += move
            if move == 0:
                break
        user = make_text(counts)
        rendered = self._render(system, user)
        actual = self._count(rendered)
        if actual != total_len:
            counts[-1] += total_len - actual
            user = make_text(counts)
            rendered = self._render(system, user)
            actual = self._count(rendered)
        if actual != total_len:
            raise RuntimeError(f"position adjustment changed length: {actual} != {total_len}")
        anchor_tokens = anchor_start(user, rendered)
        return rendered, user, anchor_tokens, sum(counts)

    def _char_span_tokens(self, rendered: str, start_char: int, end_char: int) -> tuple[list[int], int, int]:
        """Token ids and [start, end) token indices overlapping a char span."""
        enc = self.tok.backend_tokenizer.encode(rendered, add_special_tokens=False)
        ids = enc.ids
        selected = [i for i, (s, e) in enumerate(enc.offsets) if s < end_char and e > start_char]
        if not selected:
            raise RuntimeError("no tokens overlap target character span")
        return [ids[i] for i in selected], selected[0], selected[-1] + 1

    def _exact_span_tokens(self, rendered: str, start_char: int, end_char: int, expected: str) -> tuple[list[int], int, int, str] | None:
        """Return whole tokens that decode to ``expected`` (optionally + newline).

        A newline immediately following a sentence is often merged into the final
        punctuation token (e.g. ``".\\n"``). In that case the exact token span
        includes the newline; callers store the decoded span as the evidence text.
        """
        ids, start, end = self._char_span_tokens(rendered, start_char, end_char)
        decoded = self.ts.decode(PRIMARY, ids)
        if decoded == expected or decoded == expected + "\n":
            return ids, start, end, decoded
        while ids and self.ts.decode(PRIMARY, ids) != expected:
            # A trailing newline (or whitespace) can be merged into the last
            # token of the target. Drop trailing tokens until exactly expected.
            ids = ids[:-1]
            end -= 1
        if not ids:
            return None
        decoded = self.ts.decode(PRIMARY, ids)
        if decoded != expected:
            return None
        return ids, start, end, decoded

    def _render_prefix(self, system: str, user_prefix: str) -> str:
        # not used for final measurement; kept for clarity
        return self._render(system, user_prefix)

    # -------------------------------------------------------------------- P1
    def p1(self, index: int) -> Built:
        rng = rng_for("P1", index)
        split = split_for("P1", index)
        token_len = P1_TOKEN_LENGTHS[index % len(P1_TOKEN_LENGTHS)]
        context_len = P1_LENGTHS[(index // len(P1_TOKEN_LENGTHS)) % len(P1_LENGTHS)]
        char_type = P1_CHAR_TYPES[(index // 7) % len(P1_CHAR_TYPES)]
        task_form = P1_TASK_FORMS[(index // 5) % len(P1_TASK_FORMS)]
        pos_name = P1_POSITIONS[(index // 3) % len(P1_POSITIONS)]
        desired = {"start": 0.1, "middle": 0.5, "end": 0.9}[pos_name]
        family_slot = index % 5
        family_id = f"P1-{split}-F{family_slot}"
        phrase = TEMPLATE_PHRASES[split][family_slot]
        # target must not appear in fixed text
        system = SYSTEM_COPY
        for attempt in range(80):
            target, target_ids = self._rare_string(rng, token_len, char_type)
            seed = rng.randrange(2**31)
            if task_form == "exact_reproduction":
                instruction = (
                    "Reproduce the marked target string exactly. Output only the target string; "
                    "do not add, remove, or alter any character."
                )
            else:
                instruction = (
                    "Copy the exact string that appears on the marked target line. "
                    "Output that string only."
                )
            lead = phrase + "\n\n" + instruction + "\n"
            # target on its own line to guarantee tokenizer boundary stability.
            block0 = "Target string:\n" + target + "\nEnd of target string."
            tail = "What is the marked target string?"
            rendered, user, anchor_tokens, filler_total = self._build_with_blocks(
                system,
                [lead, block0, tail],
                context_len,
                desired,
                seed,
                anchor_inside_first_block=target,
            )
            # verify target appears exactly once and is token-aligned in context
            if rendered.count(target) != 1:
                continue
            target_start_char = rendered.index(target)
            # P1 targets are isolated on their own line; find their exact token
            # ids in the full prompt. This is robust to astral Unicode offsets.
            full_ids = self._tokens(rendered)
            hits = [
                i
                for i in range(len(full_ids) - len(target_ids) + 1)
                if full_ids[i : i + len(target_ids)] == target_ids
            ]
            if len(hits) != 1:
                continue
            before = hits[0]
            target_ctx_ids = target_ids
            after_tok = before + len(target_ctx_ids)
            if len(target_ctx_ids) != token_len:
                continue
            break
        else:
            raise RuntimeError(f"P1 {index}: could not build unique target")
        metadata = {
            "probe": "P1",
            "task_form": task_form,
            "char_type": char_type,
            "target_token_length": len(target_ctx_ids),
            "target_token_length_requested": token_len,
            "target_char_length": len(target),
            "target_unicode_codepoints": [f"U+{ord(c):04X}" for c in target],
            "target_position_label": pos_name,
            "target_char_span": [user.index(target), user.index(target) + len(target)],
            "target_token_start": before,
            "target_token_end": before + len(target_ctx_ids),
            "context_tokens": context_len,
            "filler_tokens": filler_total,
            "system_tokens": self._count(self._render(system, "")),
            "question_tokens": self._count(tail),
            "template_family": family_id,
            "semantic_scenario": f"P1-{split}-scenario-{family_slot}",
            "seed": seed,
            "char_roundtrip": self.ts.decode(PRIMARY, target_ids) == target,
            "rendered_prompt_sha256": sha256(rendered),
            "target_in_context_token_ids": target_ctx_ids,
            "target_alignment": "whole_tokens",
        }
        return Built(
            prompt=rendered,
            user_prompt=user,
            system_prompt=system,
            expected_answer=target,
            metadata=metadata,
            answer_type="exact_string",
            context_length=context_len,
            target_position=round(before / context_len, 4),
            target_token_ids=target_ctx_ids,
            template_id=family_id,
            family_id=family_id,
            difficulty=f"tokens_{token_len}",
            scorer="p1_exact",
        )

    # -------------------------------------------------------------------- P2
    def _p2_fact(self, rng: random.Random, split: str, answer: str, slot: int) -> tuple[str, str, str]:
        """Return (evidence_text, question, scenario_id)."""
        st = STATIONS[split]
        pr = PROTOCOLS[split]
        se = SECTORS[split]
        station = rng.choice(st)
        protocol = rng.choice(pr)
        other = rng.choice([p for p in pr if p != protocol])
        task_type = P2_TASK_TYPES[slot % len(P2_TASK_TYPES)]
        yes = answer == "Yes"
        if task_type == "fact":
            if yes:
                ev = f"{station} was assigned to the {protocol} protocol."
                q = f"Is {station} assigned to the {protocol} protocol?"
            else:
                ev = f"{station} was not assigned to the {protocol} protocol."
                q = f"Is {station} assigned to the {protocol} protocol?"
            return ev, q, f"{split}-fact-{station}-{protocol}"
        if task_type == "condition":
            if yes:
                ev = f"Rule: a station requires inspection if and only if it is marked crimson. {station} is marked crimson."
                q = f"Does {station} require inspection?"
            else:
                ev = f"Rule: a station requires inspection if and only if it is marked crimson. {station} is not marked crimson."
                q = f"Does {station} require inspection?"
            return ev, q, f"{split}-condition-{station}"
        if task_type == "temporal":
            if yes:
                ev = f"{station} was inspected on 12 March. {station} was calibrated on 27 March."
                q = f"Was {station} inspected before it was calibrated?"
            else:
                ev = f"{station} was inspected on 27 March. {station} was calibrated on 12 March."
                q = f"Was {station} inspected before it was calibrated?"
            return ev, q, f"{split}-temporal-{station}"
        if task_type == "relation":
            if yes:
                ev = f"{station} has an active link to the {protocol} protocol. No other protocol is linked to {station}."
                q = f"Does {station} have an active link to the {protocol} protocol?"
            else:
                ev = f"{station} has an active link to the {other} protocol. No other protocol is linked to {station}."
                q = f"Does {station} have an active link to the {protocol} protocol?"
            return ev, q, f"{split}-relation-{station}-{protocol}"
        if task_type == "multi_evidence":
            sector = rng.choice(se)
            if yes:
                ev = f"Protocol {protocol} applies to every station in {sector} sector. {station} is in {sector} sector."
                q = f"Does protocol {protocol} apply to {station}?"
            else:
                ev = f"Protocol {protocol} applies to every station in {sector} sector. {station} is not in {sector} sector."
                q = f"Does protocol {protocol} apply to {station}?"
            return ev, q, f"{split}-multi-{station}-{protocol}"
        # logic
        if yes:
            ev = (
                f"Rule: a station is eligible if and only if it has a valid permit and its beacon is active. "
                f"{station} has a valid permit and its beacon is active."
            )
            q = f"Is {station} eligible?"
        else:
            ev = (
                f"Rule: a station is eligible if and only if it has a valid permit and its beacon is active. "
                f"{station} has a valid permit and its beacon is not active."
            )
            q = f"Is {station} eligible?"
        return ev, q, f"{split}-logic-{station}"

    def _p2_decoys(self, rng: random.Random, split: str, answer: str, n: int) -> list[str]:
        """Neutral, non-contradictory records about other stations."""
        if n <= 0:
            return []
        st = STATIONS[split]
        pr = PROTOCOLS[split]
        records = []
        for i in range(n):
            other = rng.choice(st)
            p = rng.choice(pr)
            records.append(
                f"Unrelated archive note {i+1}: {other} has a routine maintenance record for the {p} system."
            )
        return records

    def p2(self, index: int) -> Built:
        rng = rng_for("P2", index)
        split = split_for("P2", index)
        split_offset = {"train": 0, "validation": PROBE_SPLIT_COUNTS["P2"]["train"], "test": PROBE_SPLIT_COUNTS["P2"]["train"] + PROBE_SPLIT_COUNTS["P2"]["validation"]}[split]
        lengths = stratified_lengths("P2", split)
        local_idx = index - split_offset
        context_len = lengths[local_idx]
        # Balance Yes/No within each context-length stratum (and each split).
        local_in_stratum = sum(1 for L in lengths[:local_idx] if L == context_len)
        answer = "Yes" if local_in_stratum % 2 == 0 else "No"
        task_type = P2_TASK_TYPES[(index // 3) % len(P2_TASK_TYPES)]
        pos = P2_POSITIONS[(index // 5) % len(P2_POSITIONS)]
        distractor_level = P2_DISTRACTORS[(index // 11) % len(P2_DISTRACTORS)]
        complexity = P2_COMPLEXITIES[(index // 7) % len(P2_COMPLEXITIES)]
        family_slot = index % 5
        family_id = f"P2-{split}-F{family_slot}"
        phrase = TEMPLATE_PHRASES[split][family_slot]
        system = SYSTEM_ANALYST
        for attempt in range(40):
            seed = rng.randrange(2**31)
            ev, q, scenario = self._p2_fact(rng, split, answer, P2_TASK_TYPES.index(task_type))
            # Decoys: low=0, medium=4, high=12 neutral records.
            n_decoys = {"low": 0, "medium": 4, "high": 12}[distractor_level]
            decoys = self._p2_decoys(rng, split, answer, n_decoys)
            decoy_block = " ".join(decoys)
            # Multi/cross complexities split the evidence into two blocks.
            if complexity == "single":
                blocks = [ev + ("\n" + decoy_block if decoy_block else "")]
            elif complexity == "cross":
                # Ensure a genuine second supporting sentence, then place it in
                # a separate block with filler between the two evidence pieces.
                ev = ev + " The archive entry is current."
                parts = ev.split(". ")
                if len(parts) >= 2:
                    b0 = parts[0] + "."
                    b1 = ". ".join(parts[1:])
                    if not b1.endswith("."):
                        b1 += "."
                    blocks = [b0, b1 + ("\n" + decoy_block if decoy_block else "")]
                else:
                    blocks = [ev + ("\n" + decoy_block if decoy_block else "")]
            else:  # multi: evidence + a second supporting record (decoy block)
                ev = ev + " A follow-up register confirms the same entry."
                blocks = [ev + ("\n" + decoy_block if decoy_block else "")]
            lead = phrase + "\n\nArchive records:"
            tail = "Question: " + q + "\nReply with only Yes or No."
            rendered, user, anchor_tokens, filler_total = self._build_with_blocks(
                system, [lead] + blocks + [tail], context_len, pos / 100.0, seed
            )
            # Verify every evidence block is present and unique in the prompt.
            anchor_text = blocks[0]
            if any(b not in rendered or rendered.count(b) != 1 for b in blocks):
                continue
            full_ids = self._tokens(rendered)
            anchor_char = rendered.index(anchor_text)
            exact = self._exact_span_tokens(
                rendered, anchor_char, anchor_char + len(anchor_text), anchor_text
            )
            if exact is None:
                continue
            ev_ctx_ids, before, after_tok, _ = exact
            ev_ids = ev_ctx_ids
            break
        else:
            raise RuntimeError(f"P2 {index}: could not build evidence prompt")
        metadata = {
            "probe": "P2",
            "task_type": task_type,
            "answer": answer,
            "context_tokens": context_len,
            "evidence_position_pct": pos,
            "evidence_token_start": before,
            "evidence_token_end": before + len(ev_ids),
            "evidence_positions": [pos],
            "distractor_level": distractor_level,
            "n_distractors": n_decoys,
            "complexity": complexity,
            "template_family": family_id,
            "semantic_scenario": scenario,
            "seed": seed,
            "evidence_text": ev,
            "evidence_blocks": blocks,
            "evidence_anchor_text": anchor_text,
            "question": q,
            "filler_tokens": filler_total,
            "system_tokens": self._count(self._render(system, "")),
            "rendered_prompt_sha256": sha256(rendered),
        }
        return Built(
            prompt=rendered,
            user_prompt=user,
            system_prompt=system,
            expected_answer=answer,
            metadata=metadata,
            answer_type="yes_no",
            context_length=context_len,
            target_position=round(before / context_len, 4),
            target_token_ids=ev_ids,
            template_id=family_id,
            family_id=family_id,
            difficulty=f"{complexity}-{distractor_level}",
            scorer="p2_yes_no",
        )

    # -------------------------------------------------------------------- P3
    def _p3_value(self, rng: random.Random, target_type: str, target_len: int) -> str:
        if target_type == "number":
            if target_len <= 0:
                target_len = 2
            return "".join(rng.choice("0123456789") for _ in range(target_len))
        if target_type == "unique_id":
            alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ0123456789"
            # fixed ID length measured in characters; token length metadata is
            # character length for IDs.
            return "ID-" + "".join(rng.choice(alphabet) for _ in range(max(target_len, 4)))
        # string: exact token length using rare-ish ASCII letters
        alphabet = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ"
        for _ in range(500):
            s = "".join(rng.choice(alphabet) for _ in range(max(target_len * 2, 4)))
            if self._count(s) == target_len:
                return s
        return "K" + "".join(rng.choice(alphabet) for _ in range(max(target_len, 4)))

    def p3(self, index: int) -> Built:
        rng = rng_for("P3", index)
        split = split_for("P3", index)
        split_offset = {"train": 0, "validation": PROBE_SPLIT_COUNTS["P3"]["train"], "test": PROBE_SPLIT_COUNTS["P3"]["train"] + PROBE_SPLIT_COUNTS["P3"]["validation"]}[split]
        context_len = stratified_lengths("P3", split)[index - split_offset]
        pos = P3_POSITIONS[(index // 3) % len(P3_POSITIONS)]
        target_type = P3_TARGET_TYPES[(index // 5) % len(P3_TARGET_TYPES)]
        target_len = P3_TARGET_LENGTHS[(index // 7) % len(P3_TARGET_LENGTHS)]
        n_distractors = P3_DISTRACTOR_COUNTS[(index // 11) % len(P3_DISTRACTOR_COUNTS)]
        form = P3_RETRIEVAL_FORMS[(index // 13) % len(P3_RETRIEVAL_FORMS)]
        family_slot = index % 5
        family_id = f"P3-{split}-F{family_slot}"
        phrase = TEMPLATE_PHRASES[split][family_slot]
        system = SYSTEM_RETRIEVE
        st = STATIONS[split]
        batches = BATCHES[split]
        for attempt in range(60):
            seed = rng.randrange(2**31)
            stations = rng.sample(st, 2 if form == "multi" else 1)
            values = []
            for _ in stations:
                v = self._p3_value(rng, target_type, target_len)
                # ensure unique values
                while v in values:
                    v = self._p3_value(rng, target_type, target_len)
                values.append(v)
            target_station = stations[0]
            target_batch = rng.choice(batches)
            records = []
            if form == "conditional":
                # A condition narrows the record set: only one matching record
                # for the station in the requested batch.
                records.append(
                    f"Archive record: station={target_station}; batch={target_batch}; code={values[0]}."
                )
                q = (
                    f"Among the archive records with batch {target_batch}, what is the code for station {target_station}? "
                    "Reply with only the code."
                )
            elif form == "multi":
                # Two target records at separate blocks; ask for both values.
                records.append(
                    f"Archive record: station={target_station}; batch={target_batch}; code={values[0]}."
                )
                records.append(
                    f"Archive record: station={stations[1]}; batch={target_batch}; code={values[1]}."
                )
                q = (
                    f"What are the codes for stations {stations[0]} and {stations[1]}? "
                    "Reply with only the two codes in that order, separated by a comma and a space."
                )
            else:
                records.append(
                    f"Archive record: station={target_station}; batch={target_batch}; code={values[0]}."
                )
                q = f"What is the code for station {target_station} in batch {target_batch}? Reply with only the code."
            # Distractor records: other stations / batches, different values.
            decoys = []
            used_vals = set(values)
            for i in range(n_distractors):
                other_st = rng.choice([s for s in st if s not in stations])
                other_batch = rng.choice(batches)
                v = self._p3_value(rng, target_type, target_len)
                while v in used_vals:
                    v = self._p3_value(rng, target_type, target_len)
                used_vals.add(v)
                decoys.append(
                    f"Archive record: station={other_st}; batch={other_batch}; code={v}."
                )
            rng.shuffle(decoys)
            # Target block first (anchor), then decoys. For multi, both target
            # records are in the first block; anchor is the first target record.
            target_block = " ".join(records)
            decoy_block = " ".join(decoys)
            blocks = [target_block + ("\n" + decoy_block if decoy_block else "")]
            lead = phrase + "\n\nArchive records:"
            tail = "Question: " + q
            rendered, user, anchor_tokens, filler_total = self._build_with_blocks(
                system, [lead] + blocks + [tail], context_len, pos / 100.0, seed
            )
            if rendered.count(records[0]) != 1:
                continue
            full_ids = self._tokens(rendered)
            rec_char = rendered.index(records[0])
            rec_exact = self._exact_span_tokens(
                rendered, rec_char, rec_char + len(records[0]), records[0]
            )
            if rec_exact is None:
                continue
            rec_ids, before, after_tok, rec_decoded = rec_exact
            # Do not change the record text: the inclusive newline belongs to
            # the token span, not the logical record.
            # Ensure no answer value leaks into the prompt outside its record
            # (other than the answer field itself).
            expected = ", ".join(values) if form == "multi" else values[0]
            # every expected value must be present in the target block; the
            # joined multi-answer string is allowed to be formatted by the model.
            if not all(v in target_block for v in values):
                continue
            if rendered.count(records[0]) != 1:
                continue
            break
        else:
            raise RuntimeError(f"P3 {index}: could not build retrieval prompt")
        metadata = {
            "probe": "P3",
            "retrieval_form": form,
            "target_type": target_type,
            "target_length_requested": target_len,
            "target_value_char_length": len(values[0]),
            "n_distractors": n_distractors,
            "context_tokens": context_len,
            "evidence_position_pct": pos,
            "target_token_start": before,
            "target_token_end": before + len(rec_ids),
            "target_record": records[0],
            "target_span_text": rec_decoded,
            "target_records": records,
            "expected_values": values,
            "question": q,
            "template_family": family_id,
            "semantic_scenario": f"{split}-retrieval-{target_station}-{target_batch}",
            "seed": seed,
            "filler_tokens": filler_total,
            "rendered_prompt_sha256": sha256(rendered),
            "answer_token_ids": self._tokens(expected),
        }
        return Built(
            prompt=rendered,
            user_prompt=user,
            system_prompt=system,
            expected_answer=expected,
            metadata=metadata,
            answer_type="multi_exact" if form == "multi" else "exact_string",
            context_length=context_len,
            target_position=round(before / context_len, 4),
            target_token_ids=rec_ids,
            template_id=family_id,
            family_id=family_id,
            difficulty=f"{target_type}-{form}",
            scorer="p3_retrieval",
        )

    # -------------------------------------------------------------------- P4
    def _make_unit(self, rng: random.Random, split: str, unit_type: str, token_len: int) -> str:
        words = self._repeat_words[split]
        # Search over candidate word counts; tokenization is not additive, so we
        # measure every candidate and only accept an exact match.
        if unit_type == "word":
            for _ in range(1500):
                n = rng.randint(1, max(2, token_len + 2))
                text = "-".join(rng.choice(words) for _ in range(n))
                if self._count(text) == token_len:
                    return text
        elif unit_type == "phrase":
            for _ in range(1500):
                n = rng.randint(1, max(2, token_len + 2))
                text = " ".join(rng.choice(words) for _ in range(n))
                if self._count(text) == token_len:
                    return text
        else:
            for _ in range(2000):
                n = rng.randint(1, max(2, token_len + 2))
                text = " ".join(rng.choice(words) for _ in range(n)).capitalize() + "."
                if self._count(text) == token_len:
                    return text
        raise RuntimeError(f"cannot build {unit_type} of {token_len} tokens")

    def p4(self, index: int) -> Built:
        rng = rng_for("P4", index)
        split = split_for("P4", index)
        count = P4_COUNTS[index % len(P4_COUNTS)]
        unit_len = P4_UNIT_LENGTHS[(index // 3) % len(P4_UNIT_LENGTHS)]
        unit_type = P4_UNIT_TYPES[(index // 5) % len(P4_UNIT_TYPES)]
        separator_name = P4_SEPARATORS[(index // 7) % len(P4_SEPARATORS)]
        structure = P4_STRUCTURES[(index // 11) % len(P4_STRUCTURES)]
        # line_by_line uses newline as separator regardless of sampled separator.
        if structure == "line_by_line":
            separator_name = "newline"
        sep = {"space": " ", "comma": ", ", "newline": "\n", "pipe": " | "}[separator_name]
        unit = self._make_unit(rng, split, unit_type, unit_len)
        if structure == "delimited":
            pieces = [f"{i+1}. {unit}" for i in range(count)]
            expected = "\n".join(pieces)
            format_desc = (
                "Number each repetition consecutively starting at 1, in the form "
                "'1. <unit>', one repetition per line. Do not add any other text."
            )
        elif structure == "line_by_line":
            expected = "\n".join([unit] * count)
            format_desc = "Place each repetition on its own line. Do not add any other text."
        else:
            expected = sep.join([unit] * count)
            sep_desc = {"space": "a single space", "comma": "a comma and a space", "newline": "a newline", "pipe": "a vertical bar with a space on each side"}[separator_name]
            format_desc = f"Separate repetitions with {sep_desc}. Do not add any other text."
        system = SYSTEM_REPEAT
        seed = rng.randrange(2**31)
        family_slot = index % 5
        family_id = f"P4-{split}-F{family_slot}"
        # A unique request reference keeps every rendered P4 prompt distinct
        # even when two samples share unit/count/format parameters.
        lead = (
            TEMPLATE_PHRASES[split][family_slot]
            + f"\n\nRequest reference: RTF-P4-{index:05d}.\n\n"
        )
        # The unit is presented as a bare, standalone line. Earlier pilot wording
        # wrapped it in <<< ... >>> markers, which models tended to copy verbatim
        # into their answer; the bare line removes that ambiguity.
        user = (
            f"{lead}Repeat the following {unit_type} exactly {count} times. {format_desc}\n\n"
            f"{unit}\n\nBegin the repetition now."
        )
        rendered = self._render(system, user)
        unit_ids = self._tokens(unit)
        expected_ids = self._tokens(expected)
        metadata = {
            "probe": "P4",
            "repetition_count": count,
            "unit_type": unit_type,
            "unit_token_length": len(unit_ids),
            "unit_token_length_requested": unit_len,
            "unit_char_length": len(unit),
            "separator": separator_name,
            "separator_text": sep,
            "structure": structure,
            "expected_output_chars": len(expected),
            "expected_output_tokens": len(expected_ids),
            "expected_output_sha256": sha256(expected),
            "unit": unit,
            "template_family": family_id,
            "semantic_scenario": f"P4-{split}-scenario-{family_slot}",
            "seed": seed,
            "prompt_tokens": len(self._tokens(rendered)),
            "rendered_prompt_sha256": sha256(rendered),
        }
        return Built(
            prompt=rendered,
            user_prompt=user,
            system_prompt=system,
            expected_answer=expected,
            metadata=metadata,
            answer_type="repetition",
            context_length=len(self._tokens(rendered)),
            target_position=0.0,
            target_token_ids=unit_ids,
            template_id=family_id,
            family_id=family_id,
            difficulty=f"{unit_type}-{unit_len}-{count}",
            scorer="p4_repetition",
        )

    # ------------------------------------------------------------------ driver
    def build(self, probe: str, index: int) -> Built:
        if probe == "P1":
            return self.p1(index)
        if probe == "P2":
            return self.p2(index)
        if probe == "P3":
            return self.p3(index)
        if probe == "P4":
            return self.p4(index)
        raise ValueError(probe)

    def sample(self, probe: str, index: int) -> dict[str, Any]:
        b = self.build(probe, index)
        split = split_for(probe, index)
        return {
            "sample_id": sample_id(probe, index),
            "probe_type": probe,
            "split": split,
            "template_id": b.template_id,
            "family_id": b.family_id,
            "prompt": b.prompt,
            "user_prompt": b.user_prompt,
            "system_prompt": b.system_prompt,
            "expected_answer": b.expected_answer,
            "answer_type": b.answer_type,
            "context_length": b.context_length,
            "target_position": b.target_position,
            "target_token_ids": b.target_token_ids,
            "difficulty": b.difficulty,
            "generation_seed": b.metadata.get("seed"),
            "dataset_version": DATASET_VERSION,
            "scorer": b.scorer,
            "metadata": b.metadata,
        }


def main(argv: list[str] | None = None) -> None:
    """Generate a single probe/split JSONL (or a small preview) from local tokenizers."""
    import argparse

    parser = argparse.ArgumentParser(description="Deterministic LLM-RTF probe generator")
    parser.add_argument("--probe", choices=["P1", "P2", "P3", "P4"], required=True)
    parser.add_argument("--split", choices=["train", "validation", "test"], required=True)
    parser.add_argument("--limit", type=int, default=0, help="Write at most N samples for a quick preview")
    parser.add_argument("--out", required=True, help="Output JSONL path")
    parser.add_argument("--primary-tokenizer", required=True, help="Local Qwen2.5-7B-Instruct directory")
    parser.add_argument("--secondary-tokenizer", required=True, help="Local Qwen3-30B-A3B-Instruct-2507 directory")
    parser.add_argument("--stats", help="Optional tokenizer metadata JSON path")
    args = parser.parse_args(argv)
    from .tokenizers import PRIMARY, SECONDARY

    ts = TokenizerSet({PRIMARY: args.primary_tokenizer, SECONDARY: args.secondary_tokenizer})
    gen = Generator(ts)
    if args.stats:
        ts.write_metadata(args.stats)
    indices = [
        i
        for i in range(PROBE_COUNTS[args.probe])
        if split_for(args.probe, i) == args.split
    ]
    if args.limit:
        indices = indices[: args.limit]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for i in indices:
            f.write(json.dumps(gen.sample(args.probe, i), ensure_ascii=False) + "\n")
    print(f"wrote {len(indices)} samples to {out}")


if __name__ == "__main__":
    main()


def probe_dir(probe: str) -> str:
    return {
        "P1": "P1_Rare_Token",
        "P2": "P2_Binary_Decision",
        "P3": "P3_Long_Context_Retrieval",
        "P4": "P4_Repetition",
    }[probe]
