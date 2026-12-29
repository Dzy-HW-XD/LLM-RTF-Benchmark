"""Deterministic generation of the P2/P3 hard and challenge pilot datasets.

The generator keeps a structured ground-truth specification (stored under
``metadata.ground_truth``) and renders the natural-language prompt from it.  The
original v2.0.0 generator and dataset are untouched; these variants live in
separate directories with their own version identifiers.

Every variant has 200 samples: 100 counterfactual pairs (200 paired rows).  Each
pair changes exactly one key fact between its two members while the question,
filler and all unrelated context stay fixed; the expected answer always changes.
"""
from __future__ import annotations

import hashlib
import random
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from .generate import Generator, sha256
from .hard_config import (
    HARD_BATCH_NAMES,
    HARD_CONTEXT_LENGTHS,
    HARD_DATASET_VERSION,
    HARD_DISTRACTOR_COUNTS,
    HARD_NEAR_STATION_VARIANTS,
    HARD_NODE_NAMES,
    HARD_POSITIONS_PCT,
    HARD_STATIONS,
    HARD_SYSTEM_P2,
    HARD_SYSTEM_P3,
    HARD_VARIANTS,
)

MASTER_SEED = 20261222
# Keep the v2 single eval partition for full pipeline compatibility; pair
# membership is recorded separately in metadata.pair_id / metadata.pilot.
PAIR_SPLIT = "eval"


def _stable_seed(*parts: Any) -> int:
    return int(hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:16], 16)


def _random_date(rng: random.Random) -> date:
    return date(2026, 1, 1) + timedelta(days=rng.randrange(0, 90))


def _fmt_date(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}-{d.day:02d}"


def _code(rng: random.Random, length: int = 5) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ0123456789"
    return "".join(rng.choice(alphabet) for _ in range(length))


def _distinct_codes(rng: random.Random, n: int, forbidden: set[str] | None = None) -> list[str]:
    forbidden = set(forbidden or ())
    out: list[str] = []
    while len(out) < n:
        c = _code(rng)
        if c not in forbidden and c not in out:
            out.append(c)
    return out


def _near_station(station: str) -> str:
    return HARD_NEAR_STATION_VARIANTS[station]


class HardGenerator:
    """P2/P3 hard/challenge generator on top of the existing exact-length engine."""

    def __init__(self, tokset):
        self.gen = Generator(tokset)
        self.ts = tokset
        self.tok = tokset.primary

    # ------------------------------------------------------------------ helpers
    def _task_for(self, variant: str, pair_id: int) -> str:
        types = HARD_VARIANTS[variant]["task_types"]
        return types[pair_id % len(types)]

    def _context_len(self, variant: str, pair_id: int) -> int:
        return HARD_CONTEXT_LENGTHS[(pair_id + len(variant)) % len(HARD_CONTEXT_LENGTHS)]

    def _position(self, variant: str, pair_id: int) -> int:
        return HARD_POSITIONS_PCT[(pair_id * 2 + len(variant)) % len(HARD_POSITIONS_PCT)]

    def _distractor_count(self, variant: str, pair_id: int) -> int:
        return HARD_DISTRACTOR_COUNTS[(pair_id + len(variant)) % len(HARD_DISTRACTOR_COUNTS)]

    def _pair_id(self, variant: str, pair_id: int) -> str:
        return f"{variant}-pair-{pair_id:03d}"

    def _neutral_distractors(
        self,
        rng: random.Random,
        n: int,
        *,
        kind: str,
        forbidden_values: set[str] | None = None,
        avoid_stations: set[str] | None = None,
        avoid_batches: set[str] | None = None,
    ) -> list[str]:
        out: list[str] = []
        forbidden = set(forbidden_values or ())
        if kind == "p2":
            for i in range(n):
                node = rng.choice(HARD_NODE_NAMES)
                d = _fmt_date(_random_date(rng))
                out.append(
                    f"Unrelated archive note {i+1}: {node} completed a routine maintenance check on {d}; "
                    "no rule or eligibility decision is attached to this note."
                )
            return out
        stations = [s for s in HARD_STATIONS if s not in (avoid_stations or set())]
        if len(stations) < 3:
            stations = list(HARD_STATIONS)
        batches = [b for b in HARD_BATCH_NAMES if b not in (avoid_batches or set())]
        if len(batches) < 2:
            batches = list(HARD_BATCH_NAMES)
        for _ in range(n):
            st = rng.choice(stations)
            batch = rng.choice(batches)
            code = _code(rng)
            while code in forbidden:
                code = _code(rng)
            forbidden.add(code)
            out.append(
                f"Archive record: station={st}; batch={batch}; code={code}; note=routine unrelated record."
            )
        return out

    def _render_exact(
        self,
        *,
        system: str,
        lead: str,
        blocks: list[str],
        tail: str,
        context_len: int,
        position_pct: int,
        seed: int,
    ) -> tuple[str, str, int, int]:
        if len(blocks) == 1:
            return self.gen._build_with_blocks(system, [lead, blocks[0], tail], context_len,
                                               position_pct / 100.0, seed)
        try:
            return self._build_with_target_slot(system, lead, blocks, tail, context_len,
                                                position_pct / 100.0, seed)
        except Exception:
            return self.gen._build_with_blocks(system, [lead] + blocks + [tail], context_len,
                                               position_pct / 100.0, seed)

    def _build_with_target_slot(
        self,
        system: str,
        lead: str,
        blocks: list[str],
        tail: str,
        total_len: int,
        desired_frac: float,
        seed: int,
    ) -> tuple[str, str, int, int]:
        """Place blocks[0] (target evidence) in slot 1 with exact length."""
        counts = [1] * (len(blocks) + 2)

        def make_text(ns: list[int]) -> str:
            pieces = [lead]
            for i, n in enumerate(ns):
                pieces.append(self.gen.filler.text(n, seed + i * 7919))
                if i < len(blocks):
                    pieces.append(blocks[i])
            pieces.append(tail)
            return "\n".join(pieces)

        rendered = self.gen._render(system, make_text(counts))
        extra = total_len - self.gen._count(rendered)
        if extra < 0:
            raise RuntimeError("base prompt too long")
        counts[-1] += extra
        for _ in range(8):
            user = make_text(counts)
            rendered = self.gen._render(system, user)
            actual = self.gen._count(rendered)
            if actual != total_len:
                counts[-1] += total_len - actual
                if counts[-1] < 1:
                    raise RuntimeError("filler underflow")
                continue
            anchor_char = rendered.index(blocks[0])
            before = self.gen._count(rendered[:anchor_char])
            delta = int(round(desired_frac * total_len)) - before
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
        rendered = self.gen._render(system, user)
        actual = self.gen._count(rendered)
        if actual != total_len:
            counts[-1] += total_len - actual
            if counts[-1] < 1:
                raise RuntimeError("filler underflow")
            user = make_text(counts)
            rendered = self.gen._render(system, user)
        if self.gen._count(rendered) != total_len:
            raise RuntimeError("hard prompt length solve failed")
        anchor_char = rendered.index(blocks[0])
        before = self.gen._count(rendered[:anchor_char])
        return rendered, user, before, sum(counts)

    # ---------------------------------------------------------------- P2 builders
    def _p2_conflicting(self, member: int, pair_spec: dict) -> tuple[list[str], str, str, dict]:
        node = pair_spec["node"]
        cleared = pair_spec["cleared"] if member == 0 else (not pair_spec["cleared"])
        status = "cleared" if cleared else "unresolved"
        records = [
            f"Record 001: {node} was approved for deployment in an earlier review.",
            f"Record 002: {node} was rejected due to a security violation.",
            "Record 003: The rejection overrides all previous approval records.",
            "Record 004: Eligibility is restored if and only if the security violation has been cleared.",
            "Record 005: If the security violation is unresolved, the rejection remains in effect.",
            f"Record 006: Security violation status: {status}.",
        ]
        q = f"Is {node} currently eligible for deployment?"
        answer = "Yes" if cleared else "No"
        return records, q, answer, {
            "entity": node,
            "security_violation_status": status,
            "changed_fact": "security_violation_status",
            "key_facts": {"security_violation_cleared": cleared},
        }

    def _p2_multihop(self, member: int, pair_spec: dict, order_rng: random.Random) -> tuple[list[str], str, str, dict]:
        node = pair_spec["node"]
        facts = dict(pair_spec["base_facts"])
        if member == 1:
            facts[pair_spec["flip_factor"]] = not facts[pair_spec["flip_factor"]]
        fw = pair_spec["firmware"]
        lines = [
            "Rule 1: Production requires completed hardware inspection.",
            "Rule 2: Hardware inspection is valid only if firmware is approved.",
            "Rule 3: Firmware approval requires a successful security audit.",
            "Rule 4: These three conditions are the only requirements; a node that satisfies all three may enter production.",
            f"Record: {node} {'completed' if facts['hardware_inspection_completed'] else 'did not complete'} hardware inspection.",
            f"Record: {node} uses firmware {fw}.",
            f"Record: Firmware {fw} {'passed' if facts['firmware_approved'] else 'failed'} firmware approval.",
            f"Record: {node} {'passed' if facts['security_audit_passed'] else 'failed'} the security audit.",
        ]
        order = list(range(len(lines)))
        order_rng.shuffle(order)
        records = [lines[i] for i in order]
        answer = "Yes" if all(facts.values()) else "No"
        q = f"Can {node} enter production?"
        return records, q, answer, {
            "entity": node,
            "firmware": fw,
            "facts": facts,
            "flip_factor": pair_spec["flip_factor"],
            "changed_fact": pair_spec["flip_factor"],
            "key_facts": facts,
        }

    def _p2_temporal(self, member: int, pair_spec: dict) -> tuple[list[str], str, str, dict]:
        batch = pair_spec["batch"]
        events = pair_spec["events"]
        qday = pair_spec["question_day"] if member == 0 else pair_spec["question_day_alt"]
        records = [f"{_fmt_date(day)}: {batch} was {state}." for day, state in events]
        records.append(
            "Rule: A batch is eligible exactly when its most recent status on the question date is approved; "
            "a status change takes effect on its listed date."
        )
        current = None
        for day, state in events:
            if day <= qday:
                current = state
        answer = "Yes" if current == "approved" else "No"
        q = f"Was {batch} eligible on {_fmt_date(qday)}?"
        return records, q, answer, {
            "entity": batch,
            "question_date": _fmt_date(qday),
            "state_at_question_date": current,
            "events": [[_fmt_date(d), s] for d, s in events],
            "changed_fact": "question_date",
            "key_facts": {"question_date": _fmt_date(qday)},
        }

    def _p2_rule_precedence(self, member: int, pair_spec: dict, order_rng: random.Random) -> tuple[list[str], str, str, dict]:
        node = pair_spec["node"]
        inspection = pair_spec["inspection_failed"]
        waiver = pair_spec["emergency_waiver"]
        security = pair_spec["security_failure"] if member == 0 else (not pair_spec["security_failure"])
        rules = [
            ("general", "General Rule: A node with a failed inspection is rejected for deployment."),
            ("exception", "Exception: A node with an emergency waiver is exempt from the inspection requirement, so a failed inspection does not reject it."),
            ("restriction", "Restriction: A node with a security failure is rejected for deployment; an emergency waiver cannot override a security failure."),
        ]
        order = list(range(3))
        order_rng.shuffle(order)
        ordered_rules = [rules[i][1] for i in order]
        facts = [
            f"Record: {node} {'has' if inspection else 'does not have'} a failed inspection.",
            f"Record: {node} {'has' if waiver else 'does not have'} an emergency waiver.",
            f"Record: {node} {'has' if security else 'does not have'} a security failure.",
        ]
        records = ordered_rules + facts
        eligible = (not security) and (not inspection or waiver)
        answer = "Yes" if eligible else "No"
        q = f"Is {node} eligible for deployment? Answer Yes exactly when no rule rejects it."
        return records, q, answer, {
            "entity": node,
            "failed_inspection": inspection,
            "emergency_waiver": waiver,
            "security_failure": security,
            "rule_order": [rules[i][0] for i in order],
            "changed_fact": "security_failure",
            "key_facts": {"emergency_waiver": waiver, "security_failure": security},
        }

    # ---------------------------------------------------------------- P3 builders
    def _p3_cross_join(self, member: int, pair_spec: dict) -> tuple[list[str], str, str, dict]:
        station = pair_spec["station"]
        depth = pair_spec["depth"]
        code = pair_spec["code"] if member == 0 else pair_spec["code_alt"]
        batch_ref = pair_spec["batch_ref"]
        manifest_ref = pair_spec["manifest_ref"]
        bridges = pair_spec["bridges"]
        records = [f"Record A: station={station}; batch_ref={batch_ref}."]
        if depth == 2:
            records.append(f"Record B: batch={batch_ref}; code={code}.")
        elif depth == 3:
            records.append(f"Record B: batch={batch_ref}; manifest_ref={manifest_ref}.")
            records.append(f"Record C: manifest={manifest_ref}; code={code}.")
        elif depth == 4:
            b1 = bridges[0]
            records.append(f"Record B: batch={batch_ref}; manifest_ref={manifest_ref}.")
            records.append(f"Record C: manifest={manifest_ref}; bridge={b1}.")
            records.append(f"Record D: bridge={b1}; code={code}.")
        else:
            b1, b2 = bridges[0], bridges[1]
            records.append(f"Record B: batch={batch_ref}; manifest_ref={manifest_ref}.")
            records.append(f"Record C: manifest={manifest_ref}; bridge={b1}.")
            records.append(f"Record D: bridge={b1}; bridge2={b2}.")
            records.append(f"Record E: bridge={b2}; code={code}.")
        # A similar but wrong association chain (different station and refs).
        near = _near_station(station)
        decoy_batch = pair_spec["decoy_batch_ref"]
        decoy_manifest = pair_spec["decoy_manifest_ref"]
        decoy_code = pair_spec["decoy_code"]
        decoy_records = [
            f"Record A2: station={near}; batch_ref={decoy_batch}.",
            f"Record B2: batch={decoy_batch}; manifest_ref={decoy_manifest}.",
            f"Record C2: manifest={decoy_manifest}; code={decoy_code}.",
        ]
        records = records + decoy_records
        q = (f"What is the code associated with station {station}? Reply with only the code, "
             "using letters and digits only, with no punctuation, quotes, Markdown, or other symbols.")
        return records, q, code, {
            "station": station,
            "join_depth": depth,
            "batch_ref": batch_ref,
            "manifest_ref": manifest_ref,
            "expected_code": code,
            "decoy_chain_records": decoy_records,
            "changed_fact": "code",
            "key_facts": {"code": code},
        }

    def _p3_near_duplicate(self, member: int, pair_spec: dict) -> tuple[list[str], str, str, dict]:
        station = pair_spec["station"]
        batch = pair_spec["batch"]
        code = pair_spec["code"] if member == 0 else pair_spec["code_alt"]
        near_station = _near_station(station)
        records = [
            f"Archive record: station={station}; batch={batch}; code={code}.",
            f"Archive record: station={station}; batch={pair_spec['batch_swapped']}; code={pair_spec['code_swap1']}.",
            f"Archive record: station={station}; batch={pair_spec['batch_revised']}; code={pair_spec['code_rev']}.",
            f"Archive record: station={near_station}; batch={batch}; code={pair_spec['code_near']}.",
        ]
        q = (f"Retrieve the code for station {station}, batch {batch}, excluding revised batches. "
             "Reply with only the code, using letters and digits only, with no punctuation, quotes, "
             "Markdown, or other symbols.")
        return records, q, code, {
            "station": station,
            "batch": batch,
            "expected_code": code,
            "join_depth": 1,
            "constraints": {"station": station, "batch": batch, "exclude_revised": True},
            "changed_fact": "code",
            "key_facts": {"code": code},
        }

    def _p3_multi_target(self, member: int, pair_spec: dict) -> tuple[list[str], str, str, dict]:
        targets = pair_spec["targets"]
        values = list(pair_spec["values"]) if member == 0 else list(pair_spec["values_alt"])
        records = [f"Archive record: station={st}; batch={pair_spec['batch']}; code={val}."
                    for st, val in zip(targets, values)]
        q = (f"Retrieve the codes for stations {', '.join(targets[:-1])} and {targets[-1]}. "
             "Return them in exactly this order, separated by a comma and a space. "
             "Output only the codes using letters and digits, with no quotes, Markdown, or any other "
             "symbols or extra text; the comma and space separator is the only allowed punctuation.")
        expected = ", ".join(values)
        return records, q, expected, {
            "targets": targets,
            "values": values,
            "target_count": len(targets),
            "join_depth": 1,
            "changed_fact": "last_target_code",
            "key_facts": {"values": values},
        }

    def _p3_versioned(self, member: int, pair_spec: dict) -> tuple[list[str], str, str, dict]:
        station = pair_spec["station"]
        batch = pair_spec["batch"]
        versions = list(pair_spec["versions"]) if member == 0 else list(pair_spec["versions_alt"])
        records = [f"Archive record: station={station}; batch={batch}; revision={rev}; status={status}; code={code}."
                    for rev, status, code in versions]
        active = [(rev, code) for rev, status, code in versions if status == "active"]
        selected_rev, answer = max(active, key=lambda x: x[0])
        q = (f"Retrieve the code for the highest revision that is currently active for station {station} "
             f"in batch {batch}. Reply with only the code, using letters and digits only, with no "
             "punctuation, quotes, Markdown, or other symbols.")
        return records, q, answer, {
            "station": station,
            "batch": batch,
            "versions": [{"revision": r, "status": s, "code": c} for r, s, c in versions],
            "selected_revision": selected_rev,
            "expected_code": answer,
            "join_depth": 2,
            "changed_fact": "revision3_code",
            "key_facts": {"selected_revision": selected_rev, "expected_code": answer},
        }

    # ---------------------------------------------------------------- pair specs
    def _pair_spec(self, variant: str, task: str, rng: random.Random, pair_id: int) -> dict:
        if variant == "P2-Hard-v1":
            if task == "conflicting_evidence":
                return {"node": rng.choice(HARD_NODE_NAMES), "cleared": bool(pair_id % 2 == 0)}
            if task == "multi_hop_condition":
                factor = ("hardware_inspection_completed", "firmware_approved", "security_audit_passed")[pair_id % 3]
                return {"node": rng.choice(HARD_NODE_NAMES), "firmware": f"F{10 + pair_id % 20}",
                        "base_facts": {"hardware_inspection_completed": True, "firmware_approved": True,
                                       "security_audit_passed": True},
                        "flip_factor": factor}
            batch = rng.choice(HARD_BATCH_NAMES)
            start = _random_date(rng)
            n_events = rng.randint(4, 6)
            events = []
            state = "approved"
            for k in range(n_events):
                state = "approved" if k % 2 == 0 else "suspended"
                events.append((start + timedelta(days=3 * k), state))
            t = 1 + (pair_id % (len(events) - 1))
            qday = events[t][0] - timedelta(days=1)
            qday_alt = events[t][0]
            return {"batch": batch, "events": events, "question_day": qday, "question_day_alt": qday_alt}
        if variant == "P2-Challenge-v1":
            return {"node": rng.choice(HARD_NODE_NAMES), "inspection_failed": True,
                    "emergency_waiver": True, "security_failure": True}
        if variant == "P3-Hard-v1":
            station = rng.choice(HARD_STATIONS)
            if task == "cross_record_join":
                depth = 2 + (pair_id % 4)
                code, code_alt, decoy_code = _distinct_codes(rng, 3)
                bridges = _distinct_codes(rng, 2, {code, code_alt, decoy_code})
                return {"station": station, "depth": depth, "code": code, "code_alt": code_alt,
                        "decoy_code": decoy_code,
                        "batch_ref": f"BX-{10 + pair_id % 20}",
                        "decoy_batch_ref": f"BX-{40 + pair_id % 20}",
                        "manifest_ref": f"MF-{100 + pair_id % 90}",
                        "decoy_manifest_ref": f"MF-{300 + pair_id % 90}",
                        "bridges": bridges}
            if task == "near_duplicate":
                batch = rng.choice(HARD_BATCH_NAMES)
                codes = _distinct_codes(rng, 5)
                return {"station": station, "batch": batch, "code": codes[0], "code_alt": codes[1],
                        "batch_swapped": f"BX-{10 + pair_id % 20}",
                        "batch_revised": f"{batch}-R",
                        "code_swap1": codes[2], "code_rev": codes[3], "code_near": codes[4]}
            n_targets = 2 + (pair_id % 7)  # 2..8 targets: medium/hard/challenge levels
            targets = rng.sample(HARD_STATIONS, n_targets)
            values = _distinct_codes(rng, n_targets)
            values_alt = list(values)
            values_alt[-1] = _distinct_codes(rng, 1, set(values))[0]
            return {"targets": targets, "values": values, "values_alt": values_alt,
                    "batch": rng.choice(HARD_BATCH_NAMES)}
        if variant == "P3-Challenge-v1":
            station = rng.choice(HARD_STATIONS)
            batch = rng.choice(HARD_BATCH_NAMES)
            c1, c2, c3, c3_alt = _distinct_codes(rng, 4)
            versions = [(1, "active", c1), (2, "withdrawn", c2), (3, "active", c3)]
            versions_alt = [(1, "active", c1), (2, "withdrawn", c2), (3, "active", c3_alt)]
            return {"station": station, "batch": batch, "versions": versions, "versions_alt": versions_alt}
        raise ValueError(variant)

    # ---------------------------------------------------------------- sample
    def build(self, variant: str, index: int) -> dict[str, Any]:
        meta = HARD_VARIANTS[variant]
        probe = meta["probe"]
        pair_id = index // 2
        member = index % 2
        task = self._task_for(variant, pair_id)
        pair_rng = random.Random(_stable_seed(HARD_DATASET_VERSION, variant, "pair", pair_id))
        pair_spec = self._pair_spec(variant, task, pair_rng, pair_id)
        content_rng = random.Random(_stable_seed(HARD_DATASET_VERSION, variant, "content", pair_id))
        order_rng = random.Random(_stable_seed(HARD_DATASET_VERSION, variant, "order", pair_id))
        if probe == "P2":
            if task == "conflicting_evidence":
                records, question, answer, gt = self._p2_conflicting(member, pair_spec)
            elif task == "multi_hop_condition":
                records, question, answer, gt = self._p2_multihop(member, pair_spec, order_rng)
            elif task == "temporal_state":
                records, question, answer, gt = self._p2_temporal(member, pair_spec)
            else:
                records, question, answer, gt = self._p2_rule_precedence(member, pair_spec, order_rng)
            system = HARD_SYSTEM_P2
            scorer = "p2_yes_no"
            answer_type = "yes_no"
            lead = ("Read the archive material carefully. Apply only the stated rules and records; "
                    "do not assume facts that are not present.\n\nArchive records:")
            if variant == "P2-Challenge-v1":
                lead = (
                    "Read the archive material carefully. Apply only the stated rules and records; "
                    "do not assume facts that are not present. The rules have explicit priority: "
                    "Restriction overrides Exception, and Exception overrides General Rule. "
                    "Apply them in this order: start with the General Rule, let the Exception override it "
                    "when the Exception applies, then let the Restriction override both when the Restriction applies. "
                    "A node is deployable exactly when no rule rejects it.\n\n"
                    "Archive records:"
                )
            tail = (
                "Question: " + question
                + "\nOutput exactly one word: Yes or No. Do not use Markdown, bold, quotes, "
                  "punctuation, code blocks, or any explanation."
            )
            avoid_stations: set[str] = set()
            avoid_batches: set[str] = set()
            forbidden_values: set[str] = set()
        else:
            if task == "cross_record_join":
                records, question, answer, gt = self._p3_cross_join(member, pair_spec)
                avoid_stations = {pair_spec["station"], _near_station(pair_spec["station"])}
                avoid_batches = {pair_spec["batch_ref"], pair_spec["decoy_batch_ref"]}
                forbidden_values = {pair_spec["code"], pair_spec["code_alt"], pair_spec["decoy_code"],
                                    *pair_spec["bridges"]}
            elif task == "near_duplicate":
                records, question, answer, gt = self._p3_near_duplicate(member, pair_spec)
                avoid_stations = {pair_spec["station"], _near_station(pair_spec["station"])}
                avoid_batches = {pair_spec["batch"], pair_spec["batch_swapped"], pair_spec["batch_revised"]}
                forbidden_values = {pair_spec[k] for k in ("code", "code_alt", "code_swap1", "code_rev", "code_near")}
            elif task == "multi_target":
                records, question, answer, gt = self._p3_multi_target(member, pair_spec)
                avoid_stations = set(pair_spec["targets"])
                avoid_batches = {pair_spec["batch"]}
                forbidden_values = set(pair_spec["values"])
            else:
                records, question, answer, gt = self._p3_versioned(member, pair_spec)
                avoid_stations = {pair_spec["station"]}
                avoid_batches = {pair_spec["batch"]}
                forbidden_values = {c for _, _, c in pair_spec["versions"] + pair_spec["versions_alt"]}
            system = HARD_SYSTEM_P3
            scorer = "p3_retrieval"
            answer_type = "multi_exact" if task == "multi_target" else "exact_string"
            lead = "Use the archive records below to answer the question."
            tail = "Question: " + question
        n_dist = self._distractor_count(variant, pair_id)
        distractors = self._neutral_distractors(
            content_rng, n_dist, kind=("p2" if probe == "P2" else "p3"),
            forbidden_values=forbidden_values, avoid_stations=avoid_stations, avoid_batches=avoid_batches,
        )
        blocks = list(records)
        if distractors:
            blocks.append("\n".join(distractors))
        context_len = self._context_len(variant, pair_id)
        position_pct = self._position(variant, pair_id)
        # Same filler seed for both pair members so only the key fact differs.
        seed_render = _stable_seed(HARD_DATASET_VERSION, variant, "render", pair_id)
        rendered, user, anchor, filler_total = self._render_exact(
            system=system, lead=lead, blocks=blocks, tail=tail,
            context_len=context_len, position_pct=position_pct, seed=seed_render,
        )
        target_text = records[0]
        if rendered.count(target_text) != 1:
            raise RuntimeError(f"{variant} {index}: target record not unique in prompt")
        # Every evidence record must be present exactly once.
        for rec in records:
            if rendered.count(rec) != 1:
                raise RuntimeError(f"{variant} {index}: evidence record missing/duplicated: {rec[:60]}")
        target_char = rendered.index(target_text)
        target_before = self.gen._count(rendered[:target_char])
        target_ids = self.gen._tokens(target_text)
        pair_suffix = "a" if member == 0 else "b"
        sample_id = f"RTF-{probe}-HARD-{meta['tier'][0].upper()}-{pair_id:03d}{pair_suffix}"
        split = PAIR_SPLIT
        difficulty_axes = {
            "task_type": task,
            "join_depth": gt.get("join_depth"),
            "target_count": gt.get("target_count"),
            "n_distractors": n_dist,
            "evidence_count": len(records),
            "context_length": context_len,
            "position_pct": position_pct,
        }
        metadata = {
            "probe": probe,
            "variant": meta["version"],
            "tier": meta["tier"],
            "task_type": task,
            "difficulty": f"{meta['tier']}-{task}",
            "difficulty_axes": difficulty_axes,
            "evidence_text": records[0],
            "evidence_blocks": records,
            "evidence_anchor_text": target_text,
            "question": question,
            "ground_truth": {
                "answer": answer,
                "spec": gt,
                "key_facts": gt.get("key_facts", {}),
            },
            "pair_id": self._pair_id(variant, pair_id),
            "pair_member": pair_suffix,
            "pair_role": "original" if member == 0 else "counterfactual",
            "pilot": True,
            "changed_fact": gt["changed_fact"],
            "original_answer": "",
            "counterfactual_answer": "",
            "context_length": context_len,
            "evidence_position_pct": position_pct,
            "target_position_actual_pct": round(100.0 * target_before / context_len, 2),
            "n_distractors": n_dist,
            "n_evidence_records": len(records),
            "n_true_chain_records": (len(records) - len(gt.get("decoy_chain_records", []))) if gt.get("decoy_chain_records") else len(records),
            "n_decoy_chain_records": len(gt.get("decoy_chain_records", [])),
            "decoy_chain_records": gt.get("decoy_chain_records", []),
            "join_depth": gt.get("join_depth"),
            "target_count": gt.get("target_count"),
            "answer_length": len(answer),
            "target_token_start": target_before,
            "target_token_end": target_before + len(target_ids),
            "filler_tokens": filler_total,
            "seed": seed_render,
            "rendered_prompt_sha256": sha256(rendered),
            "records": records,
            "split": split,
        }
        if probe == "P3":
            if task == "multi_target":
                metadata["expected_values"] = gt["values"]
                metadata["target_count"] = gt["target_count"]
            else:
                metadata["expected_values"] = [answer]
                metadata["target_record"] = records[0]
        else:
            metadata["answer"] = answer
            metadata["distractor_level"] = {0: "low", 4: "medium", 8: "medium", 12: "high"}.get(n_dist, "high")
            metadata["complexity"] = task
        return {
            "sample_id": sample_id,
            "probe_type": probe,
            "split": split,
            "template_id": f"{meta['version']}-{task}-pair{pair_id:03d}",
            "family_id": f"{meta['version']}-F{task}",
            "prompt": rendered,
            "user_prompt": user,
            "system_prompt": system,
            "expected_answer": answer,
            "answer_type": answer_type,
            "context_length": context_len,
            "target_position": round(target_before / context_len, 4),
            "target_token_ids": target_ids,
            "difficulty": f"{meta['tier']}-{task}",
            "generation_seed": seed_render,
            "dataset_version": meta["version"],
            "scorer": scorer,
            "metadata": metadata,
        }

    def sample(self, variant: str, index: int) -> dict[str, Any]:
        return self.build(variant, index)

    def generate_variant(self, variant: str) -> list[dict[str, Any]]:
        meta = HARD_VARIANTS[variant]
        rows = [self.sample(variant, i) for i in range(meta["samples"])]
        by_pair: dict[str, list[dict]] = defaultdict(list)
        for r in rows:
            by_pair[r["metadata"]["pair_id"]].append(r)
        for pair_id, members in by_pair.items():
            members.sort(key=lambda r: r["metadata"]["pair_member"])
            assert len(members) == 2, pair_id
            a, b = members
            assert a["metadata"]["pair_member"] == "a" and b["metadata"]["pair_member"] == "b"
            a["metadata"]["original_answer"] = a["expected_answer"]
            a["metadata"]["counterfactual_answer"] = b["expected_answer"]
            b["metadata"]["original_answer"] = a["expected_answer"]
            b["metadata"]["counterfactual_answer"] = b["expected_answer"]
            assert a["expected_answer"] != b["expected_answer"], pair_id
        return rows
