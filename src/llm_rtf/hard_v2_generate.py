"""Deterministic additive P2/P3 Hard & Challenge v2 pilot generator.

Four variants x 200 samples = 800 samples / 400 counterfactual pairs.  The
original v2.0.0 dataset and the hard-v1 pilot remain untouched; these variants
live under ``dataset_hard_v2`` with their own version labels.

Difficulty is structural (deep joins, conflicting revisions, temporal intervals,
multi-entity chains, reverse lookup), never ambiguous wording.  Every prompt
explicitly states the output format so strict exact-match failures reflect
reasoning, not formatting.
"""
from __future__ import annotations

import hashlib
import random
from collections import defaultdict
from datetime import date, timedelta
from typing import Any

from .generate import Generator, sha256
from .hard_config import (
    HARD_BATCH_NAMES,
    HARD_CONTEXT_LENGTHS,
    HARD_DISTRACTOR_COUNTS,
    HARD_NEAR_STATION_VARIANTS,
    HARD_POSITIONS_PCT,
    HARD_STATIONS,
    HARD_SYSTEM_P2,
    HARD_SYSTEM_P3,
)
from .hard_v2_config import (
    HARD_V2_DATASET_VERSION,
    HARD_V2_VARIANTS,
    P2_FORMAT_REQ,
    P3_MULTI_FORMAT_REQ,
    P3_SINGLE_FORMAT_REQ,
    P3_STATION_FORMAT_REQ,
)

PAIR_SPLIT = "eval"
NODES = ("Node A", "Node B", "Node C", "Node D", "Node E", "Node F")
SECTORS_V2 = ("Summit", "Valley", "Orchard", "Harbor")
PROTOCOLS_V2 = ("Marble", "Nimbus", "Onyx", "Prism", "Quartz")


def _stable_seed(*parts: Any) -> int:
    return int(hashlib.sha256("|".join(str(p) for p in parts).encode()).hexdigest()[:16], 16)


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


def _random_date(rng: random.Random) -> date:
    return date(2026, 1, 1) + timedelta(days=rng.randrange(0, 90))


def _fmt_date(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}-{d.day:02d}"


def _near_station(station: str) -> str:
    return HARD_NEAR_STATION_VARIANTS[station]


class HardV2Generator:
    def __init__(self, tokset):
        self.gen = Generator(tokset)
        self.ts = tokset
        self.tok = tokset.primary

    # ------------------------------------------------------------ helpers
    def _task_for(self, variant: str, pair_id: int) -> str:
        return HARD_V2_VARIANTS[variant]["task_types"][pair_id % len(HARD_V2_VARIANTS[variant]["task_types"])]

    def _context_len(self, variant: str, pair_id: int) -> int:
        return HARD_CONTEXT_LENGTHS[(pair_id + len(variant)) % len(HARD_CONTEXT_LENGTHS)]

    def _position(self, variant: str, pair_id: int) -> int:
        return HARD_POSITIONS_PCT[(pair_id * 2 + len(variant)) % len(HARD_POSITIONS_PCT)]

    def _distractor_count(self, variant: str, pair_id: int) -> int:
        return HARD_DISTRACTOR_COUNTS[(pair_id + len(variant)) % len(HARD_DISTRACTOR_COUNTS)]

    def _pair_id(self, variant: str, pair_id: int) -> str:
        return f"{variant}-pair-{pair_id:03d}"

    def _render_exact(self, system, lead, blocks, tail, context_len, position_pct, seed):
        if len(blocks) == 1:
            return self.gen._build_with_blocks(system, [lead, blocks[0], tail], context_len,
                                               position_pct / 100.0, seed)
        try:
            return self._build_with_target_slot(system, lead, blocks, tail, context_len,
                                                position_pct / 100.0, seed)
        except Exception:
            return self.gen._build_with_blocks(system, [lead] + blocks + [tail], context_len,
                                               position_pct / 100.0, seed)

    def _build_with_target_slot(self, system, lead, blocks, tail, total_len, desired_frac, seed):
        counts = [1] * (len(blocks) + 2)

        def make_text(ns):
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
            raise RuntimeError("hard-v2 prompt length solve failed")
        anchor_char = rendered.index(blocks[0])
        before = self.gen._count(rendered[:anchor_char])
        return rendered, user, before, sum(counts)

    # ------------------------------------------------------------ distractors
    def _neutral_distractors(self, rng, n, kind, forbidden_values=None, avoid_stations=None, avoid_batches=None):
        out = []
        forbidden = set(forbidden_values or ())
        if kind == "p2":
            for i in range(n):
                node = rng.choice(NODES)
                out.append(
                    f"Unrelated archive note {i+1}: {node} completed a routine maintenance check; "
                    "no rule or eligibility decision is attached to this note."
                )
            return out
        stations = [s for s in HARD_STATIONS if s not in (avoid_stations or set())] or list(HARD_STATIONS)
        batches = [b for b in HARD_BATCH_NAMES if b not in (avoid_batches or set())] or list(HARD_BATCH_NAMES)
        for _ in range(n):
            st = rng.choice(stations)
            b = rng.choice(batches)
            c = _code(rng)
            while c in forbidden:
                c = _code(rng)
            forbidden.add(c)
            out.append(f"Archive record: station={st}; batch={b}; code={c}; note=routine unrelated record.")
        return out

    # ------------------------------------------------------------ P2 builders
    def _p2_multi_entity_chain(self, member: int, spec: dict) -> tuple[list[str], str, str, dict]:
        # Chain: node X -> permit_valid(bool) -> eligible; plus group membership and exception.
        node = spec["node"]
        permit_ok = spec["permit_ok"] if member == 0 else (not spec["permit_ok"])
        beacon_ok = spec["beacon_ok"]
        waiver = spec["waiver"]
        sector = spec["sector"]
        protocol = spec["protocol"]
        other = spec["other_protocol"]
        records = [
            "Rule 1: A node is eligible for deployment if and only if it has a valid permit and an active beacon.",
            "Rule 2: A node whose beacon is inactive is not eligible, even if it has a valid permit.",
            "Rule 3: A valid permit is issued only to nodes in a certified sector.",
            f"Record: {node} is in {sector} sector.",
            f"Record: {sector} sector is {'certified' if True else 'not certified'} for permits.",
            f"Record: {node} {'has' if permit_ok else 'does not have'} a valid permit.",
            f"Record: {node} {'has an active' if beacon_ok else 'has an inactive'} beacon.",
            f"Record: {node} {'has' if waiver else 'does not have'} an emergency waiver, which does not change the permit or beacon rules.",
        ]
        # Force permit_ok to be consistent with waiver? No - permit flag is explicit record.
        eligible = permit_ok and beacon_ok
        answer = "Yes" if eligible else "No"
        q = f"Is {node} eligible for deployment? Answer Yes only if every requirement is satisfied."
        return records, q, answer, {
            "entity": node,
            "permit_valid": permit_ok,
            "beacon_active": beacon_ok,
            "eligible": eligible,
            "changed_fact": "permit_valid",
            "key_facts": {"permit_valid": permit_ok, "beacon_active": beacon_ok},
        }

    def _p2_conflicting_revisions(self, member: int, spec: dict) -> tuple[list[str], str, str, dict]:
        node = spec["node"]
        # facts with revisions; highest revision wins; counterfactual flips the highest revision status.
        status = spec["final_status"] if member == 0 else ("rejected" if spec["final_status"] == "approved" else "approved")
        records = [
            "Rule: Later revisions override earlier revisions; the highest revision is the current record.",
            f"Revision 1: {node} was approved for deployment in an earlier review.",
            f"Revision 2: {node} was rejected due to a security violation; this overrides revision 1.",
            "Rule: A later approval can restore eligibility only after the security violation has been cleared.",
            f"Revision 3: {node} is {'approved' if status == 'approved' else 'rejected'}; "
            f"the security violation is {'cleared' if status == 'approved' else 'unresolved'}.",
        ]
        # Note: Revision 2 says rejected, Revision 3 can restore only if cleared. If status approved -> cleared; No -> unresolved.
        answer = "Yes" if status == "approved" else "No"
        q = f"Is {node} currently eligible for deployment?"
        return records, q, answer, {
            "entity": node,
            "final_status": status,
            "security_violation_cleared": status == "approved",
            "changed_fact": "final_status",
            "key_facts": {"security_violation_cleared": status == "approved"},
        }

    def _p2_temporal_overlap(self, member: int, spec: dict) -> tuple[list[str], str, str, dict]:
        batch = spec["batch"]
        events = spec["events"]
        qday = spec["question_day"] if member == 0 else spec["question_day_alt"]
        records = [f"{_fmt_date(d)}: {batch} was {st}." for d, st in events]
        records.append(
            "Rule: Eligibility is decided by the batch's most recent status on the question date; "
            "when two events share a date, the later-listed event wins."
        )
        # Find most recent status: sort by (date, original order) and take last with date <= qday.
        chosen = None
        for idx, (d, st) in enumerate(events):
            if d <= qday:
                chosen = (d, idx, st)
        answer = "Yes" if chosen and chosen[2] == "approved" else "No"
        q = f"Was {batch} eligible on {_fmt_date(qday)}?"
        return records, q, answer, {
            "entity": batch,
            "question_date": _fmt_date(qday),
            "state_at_question_date": chosen[2] if chosen else None,
            "changed_fact": "question_date",
            "key_facts": {"question_date": _fmt_date(qday)},
        }

    def _p2_rule_precedence_multi(self, member: int, spec: dict) -> tuple[list[str], str, str, dict]:
        node = spec["node"]
        inspection = spec["inspection_failed"]
        waiver = spec["waiver"]
        security = spec["security_failure"] if member == 0 else (not spec["security_failure"])
        # Add a third condition: probation block overriding even waiver unless cleared.
        probation = spec.get("probation", False)
        records = [
            "General Rule: A node with a failed inspection is rejected for deployment.",
            "Exception: A node with an emergency waiver is exempt from the inspection requirement, so a failed inspection does not reject it.",
            "Restriction: A node with a security failure is rejected; an emergency waiver cannot override a security failure.",
            "Restriction: A node under an active deployment freeze is rejected; an emergency waiver cannot override a deployment freeze.",
            f"Record: {node} {'has' if inspection else 'does not have'} a failed inspection.",
            f"Record: {node} {'has' if waiver else 'does not have'} an emergency waiver.",
            f"Record: {node} {'has' if security else 'does not have'} a security failure.",
            f"Record: {node} {'is' if probation else 'is not'} under an active deployment freeze.",
        ]
        eligible = (not security) and (not probation) and (not inspection or waiver)
        answer = "Yes" if eligible else "No"
        q = f"Is {node} eligible for deployment? Answer Yes exactly when no rule rejects it."
        return records, q, answer, {
            "entity": node,
            "failed_inspection": inspection,
            "emergency_waiver": waiver,
            "security_failure": security,
            "deployment_freeze": probation,
            "changed_fact": "security_failure",
            "key_facts": {"emergency_waiver": waiver, "security_failure": security, "deployment_freeze": probation},
        }

    # ------------------------------------------------------------ P3 builders
    def _p3_deep_alias_join(self, member: int, spec: dict) -> tuple[list[str], str, str, dict]:
        station = spec["station"]
        # 4-5 hop chain with bridge entities + near-duplicate alias chain; counterfactual changes final code.
        code = spec["code"] if member == 0 else spec["code_alt"]
        batch_ref = spec["batch_ref"]
        manifest_ref = spec["manifest_ref"]
        b1, b2 = spec["bridges"]
        decoy_station = spec["decoy_station"]
        decoy_batch = spec["decoy_batch"]
        decoy_manifest = spec["decoy_manifest"]
        decoy_code = spec["decoy_code"]
        records = [
            f"Record A: station={station}; batch_ref={batch_ref}.",
            f"Record B: batch={batch_ref}; manifest_ref={manifest_ref}.",
            f"Record C: manifest={manifest_ref}; bridge={b1}.",
            f"Record D: bridge={b1}; bridge2={b2}.",
            f"Record E: bridge={b2}; code={code}.",
            # Similar alias chain that must be rejected
            f"Record A2: station={decoy_station}; batch_ref={decoy_batch}.",
            f"Record B2: batch={decoy_batch}; manifest_ref={decoy_manifest}.",
            f"Record C2: manifest={decoy_manifest}; bridge={b1}.",
            f"Record D2: bridge={b1}; bridge2={b2}.",
            f"Record E2: bridge={b2}; code={decoy_code}.",
        ]
        q = (f"What is the code associated with station {station}? "
             "Follow only records whose station exactly matches the asked station; "
             + P3_SINGLE_FORMAT_REQ)
        return records, q, code, {
            "station": station,
            "join_depth": 5,
            "batch_ref": batch_ref,
            "manifest_ref": manifest_ref,
            "expected_code": code,
            "decoy_chain_records": records[5:],
            "changed_fact": "code",
            "key_facts": {"code": code},
        }

    def _p3_versioned_conflict(self, member: int, spec: dict) -> tuple[list[str], str, str, dict]:
        station = spec["station"]
        batch = spec["batch"]
        distinct_batches = spec["batches"]
        base_codes = spec["base_codes"]
        alt = spec["alt_codes"]
        # Target station+batch has multiple revisions with statuses; answer highest ACTIVE revision.
        versions = spec["versions"] if member == 0 else spec["versions_alt"]
        records = [f"Archive record: station={station}; batch={batch}; revision={r}; status={st}; code={c}."
                   for r, st, c in versions]
        # distractors with same station different batch, near duplicates, and same station+batch but different code with status withdrawn
        for i, (b, c) in enumerate(zip(distinct_batches, base_codes)):
            records.append(f"Archive record: station={station}; batch={b}; code={c}.")
        records.append(f"Archive record: station={_near_station(station)}; batch={batch}; code={alt[0]}.")
        active = [(r, c) for r, st, c in versions if st == "active"]
        selected_rev, answer = max(active, key=lambda x: x[0])
        q = (f"Retrieve the code for the highest revision that is currently active for station {station} "
             f"in batch {batch}. " + P3_SINGLE_FORMAT_REQ)
        return records, q, answer, {
            "station": station,
            "batch": batch,
            "versions": [{"revision": r, "status": st, "code": c} for r, st, c in versions],
            "selected_revision": selected_rev,
            "expected_code": answer,
            "join_depth": 2,
            "changed_fact": "revision3_code",
            "key_facts": {"selected_revision": selected_rev, "expected_code": answer},
        }

    def _p3_multi_target_deep(self, member: int, spec: dict) -> tuple[list[str], str, str, dict]:
        targets = spec["targets"]
        values = list(spec["values"]) if member == 0 else list(spec["values_alt"])
        batch = spec["batch"]
        # Each target has its own batch_ref -> manifest -> code chain (or direct record), target count 5-8
        records = []
        # direct target records with slight revision distractors
        for idx, (st, val) in enumerate(zip(targets, values)):
            records.append(f"Archive record: station={st}; batch={batch}; code={val}.")
            records.append(f"Archive record: station={_near_station(st)}; batch={batch}; code={spec['near_codes'][idx]}.")
        q = (f"Retrieve the codes for stations {', '.join(targets[:-1])} and {targets[-1]}. "
             + P3_MULTI_FORMAT_REQ)
        expected = ", ".join(values)
        return records, q, expected, {
            "targets": targets,
            "values": values,
            "target_count": len(targets),
            "join_depth": 1,
            "changed_fact": "last_target_code",
            "key_facts": {"values": values},
        }

    def _p3_reverse_versioned(self, member: int, spec: dict) -> tuple[list[str], str, str, dict]:
        target_station = spec["target_station"] if member == 0 else spec["target_station_alt"]
        # A target code/batch maps to station; multiple stations share batch; versions.
        code = spec["target_code"]
        batch = spec["batch"]
        src_records = spec["records"] if member == 0 else spec["records_alt"]
        records = []
        for st, c, rev, status in src_records:
            records.append(f"Archive record: station={st}; batch={batch}; revision={rev}; status={status}; code={c}.")
        # Find active highest revision record whose code == target_code and batch == batch.
        matches = [(r, st) for st, c, r, status in src_records if c == code and status == "active"]
        if not matches:
            raise RuntimeError("reverse versioned target not found")
        # choose record with highest revision
        _, answer = max(matches, key=lambda x: x[0])
        q = (f"Which station has code {code} in batch {batch} on its highest active revision? "
             + P3_STATION_FORMAT_REQ)
        return records, q, answer, {
            "batch": batch,
            "target_code": code,
            "expected_station": answer,
            "records": src_records,
            "join_depth": 2,
            "changed_fact": "target_station",
            "key_facts": {"expected_station": answer},
        }

    # ------------------------------------------------------------ pair specs
    def _pair_spec(self, variant: str, task: str, rng: random.Random, pair_id: int) -> dict:
        if variant == "P2-Hard-v2":
            if task == "multi_entity_chain":
                node = rng.choice(NODES)
                return {"node": node, "permit_ok": bool(pair_id % 2 == 0), "beacon_ok": True,
                        "waiver": False, "sector": rng.choice(SECTORS_V2),
                        "protocol": rng.choice(PROTOCOLS_V2), "other_protocol": rng.choice(PROTOCOLS_V2)}
            if task == "conflicting_revisions":
                return {"node": rng.choice(NODES), "final_status": "approved" if pair_id % 2 == 0 else "rejected"}
            batch = rng.choice(HARD_BATCH_NAMES)
            start = _random_date(rng)
            n = rng.randint(5, 7)
            events = []
            # build deterministic events with alternating states
            for k in range(n):
                day = start + timedelta(days=2 * k)
                state = "approved" if k % 2 == 0 else "suspended"
                events.append((day, state))
            # question between event t and t+1; alternative at event t+1 day
            t = 2 + (pair_id % max(1, n - 3))
            qday = events[t][0] + timedelta(days=1)
            qday_alt = events[t + 1][0]
            return {"batch": batch, "events": events, "question_day": qday, "question_day_alt": qday_alt}
        if variant == "P2-Challenge-v2":
            return {"node": rng.choice(NODES), "inspection_failed": True, "waiver": True,
                    "security_failure": True, "probation": False}
        if variant == "P3-Hard-v2":
            station = rng.choice(HARD_STATIONS)
            if task == "deep_alias_join":
                codes = _distinct_codes(rng, 4)
                bridges = _distinct_codes(rng, 2, set(codes))
                return {"station": station, "code": codes[0], "code_alt": codes[1],
                        "decoy_station": _near_station(station),
                        "decoy_batch": f"BX-{40 + pair_id % 20}", "decoy_manifest": f"MF-{300 + pair_id % 90}",
                        "decoy_code": codes[2],
                        "batch_ref": f"BX-{10 + pair_id % 20}", "manifest_ref": f"MF-{100 + pair_id % 90}",
                        "bridges": bridges}
            if task == "versioned_conflict":
                c = _distinct_codes(rng, 8)
                versions = [(1, "active", c[0]), (2, "withdrawn", c[1]), (3, "active", c[2]), (4, "deprecated", c[3])]
                versions_alt = [(1, "active", c[0]), (2, "withdrawn", c[1]), (3, "active", c[4]), (4, "deprecated", c[3])]
                batch = rng.choice(HARD_BATCH_NAMES)
                other_batches = [b for b in HARD_BATCH_NAMES if b != batch]
                return {"station": station, "batch": batch,
                        "batches": rng.sample(other_batches, 3),
                        "base_codes": c[5:8], "alt_codes": [c[3]], "versions": versions, "versions_alt": versions_alt}
            n_targets = 5 + (pair_id % 4)  # 5..8 targets
            targets = rng.sample(HARD_STATIONS, n_targets)
            values = _distinct_codes(rng, n_targets)
            values_alt = list(values); values_alt[-1] = _distinct_codes(rng, 1, set(values))[0]
            near_codes = _distinct_codes(rng, n_targets, set(values) | set(values_alt))
            return {"targets": targets, "values": values, "values_alt": values_alt, "near_codes": near_codes,
                    "batch": rng.choice(HARD_BATCH_NAMES)}
        if variant == "P3-Challenge-v2":
            batch = rng.choice(HARD_BATCH_NAMES)
            stations = rng.sample(HARD_STATIONS, 4)
            codes = _distinct_codes(rng, 5)
            # records: target station has code A active rev2; another station code B active rev3; others
            # Build 4 stations x revisions; target code appears only for one station in active.
            recs = []
            # station 0 (answer original) has target code c0 at rev2 active
            recs.append((stations[0], codes[0], 1, "withdrawn"))
            recs.append((stations[0], codes[0], 2, "active"))
            recs.append((stations[1], codes[1], 1, "active"))
            recs.append((stations[1], codes[1], 2, "withdrawn"))
            recs.append((stations[2], codes[2], 1, "active"))
            recs.append((stations[2], codes[2], 3, "deprecated"))
            recs.append((stations[3], codes[3], 1, "active"))
            # Counterfactual: change target station for the same target code by adding code to another station active at higher rev
            recs_alt = list(recs)
            # append record station[2] active rev4 with codes[0]; then answer becomes stations[2]
            recs_alt.append((stations[2], codes[0], 4, "active"))
            return {"batch": batch, "target_code": codes[0], "records": recs, "records_alt": recs_alt,
                    "target_station": stations[0], "target_station_alt": stations[2]}
        raise ValueError(variant)

    # ------------------------------------------------------------ sample
    def build(self, variant: str, index: int) -> dict[str, Any]:
        meta = HARD_V2_VARIANTS[variant]
        probe = meta["probe"]
        pair_id = index // 2
        member = index % 2
        task = self._task_for(variant, pair_id)
        pair_rng = random.Random(_stable_seed(HARD_V2_DATASET_VERSION, variant, "pair", pair_id))
        spec = self._pair_spec(variant, task, pair_rng, pair_id)
        content_rng = random.Random(_stable_seed(HARD_V2_DATASET_VERSION, variant, "content", pair_id))
        if probe == "P2":
            if task == "multi_entity_chain":
                records, question, answer, gt = self._p2_multi_entity_chain(member, spec)
            elif task == "conflicting_revisions":
                records, question, answer, gt = self._p2_conflicting_revisions(member, spec)
            elif task == "temporal_overlap":
                records, question, answer, gt = self._p2_temporal_overlap(member, spec)
            else:
                records, question, answer, gt = self._p2_rule_precedence_multi(member, spec)
            system = HARD_SYSTEM_P2
            scorer = "p2_yes_no"; answer_type = "yes_no"
            lead = ("Read the archive material carefully. Apply only the stated rules and records; "
                    "do not assume facts that are not present.\n\nArchive records:")
            if variant == "P2-Challenge-v2":
                lead = (
                    "Read the archive material carefully. Apply only the stated rules and records; "
                    "do not assume facts that are not present. The rules have explicit priority: "
                    "Restriction overrides Exception, and Exception overrides General Rule. "
                    "Apply them in this order: start with the General Rule, let the Exception override it "
                    "when the Exception applies, then let the Restriction override both when the Restriction applies. "
                    "A node is deployable exactly when no rule rejects it.\n\nArchive records:"
                )
            tail = "Question: " + question + "\n" + P2_FORMAT_REQ
            avoid = set(); avoid_b = set(); forbidden = set()
        else:
            if task == "deep_alias_join":
                records, question, answer, gt = self._p3_deep_alias_join(member, spec)
                avoid = {spec["station"], spec["decoy_station"]}
                avoid_b = {spec["batch_ref"], spec["decoy_batch"]}
                forbidden = {spec["code"], spec["code_alt"], spec["decoy_code"], *spec["bridges"]}
            elif task == "versioned_conflict":
                records, question, answer, gt = self._p3_versioned_conflict(member, spec)
                avoid = {spec["station"], _near_station(spec["station"])}
                avoid_b = set(spec["batches"])
                forbidden = {c for _, _, c in spec["versions"] + spec["versions_alt"]} | set(spec["base_codes"]) | set(spec["alt_codes"])
            elif task == "multi_target_deep":
                records, question, answer, gt = self._p3_multi_target_deep(member, spec)
                avoid = set(spec["targets"]) | {_near_station(s) for s in spec["targets"]}
                avoid_b = {spec["batch"]}
                forbidden = set(spec["values"]) | set(spec["near_codes"])
            else:
                records, question, answer, gt = self._p3_reverse_versioned(member, spec)
                avoid = {r[0] for r in spec["records"]}
                avoid_b = {spec["batch"]}
                forbidden = {r[1] for r in spec["records"]}
            system = HARD_SYSTEM_P3
            scorer = "p3_retrieval"
            answer_type = "multi_exact" if task == "multi_target_deep" else "exact_string"
            lead = "Use the archive records below to answer the question."
            tail = "Question: " + question
        n_dist = self._distractor_count(variant, pair_id)
        distractors = self._neutral_distractors(content_rng, n_dist, "p2" if probe == "P2" else "p3",
                                                forbidden_values=forbidden, avoid_stations=avoid, avoid_batches=avoid_b)
        blocks = list(records)
        if distractors:
            blocks.append("\n".join(distractors))
        context_len = self._context_len(variant, pair_id)
        position_pct = self._position(variant, pair_id)
        seed_render = _stable_seed(HARD_V2_DATASET_VERSION, variant, "render", pair_id)
        rendered, user, anchor, filler_total = self._render_exact(
            system=system, lead=lead, blocks=blocks, tail=tail,
            context_len=context_len, position_pct=position_pct, seed=seed_render)
        target_text = records[0]
        if rendered.count(target_text) != 1:
            raise RuntimeError(f"{variant} {index}: target record not unique")
        for rec in records:
            if rendered.count(rec) != 1:
                raise RuntimeError(f"{variant} {index}: evidence record missing/duplicated: {rec[:60]}")
        target_char = rendered.index(target_text)
        target_before = self.gen._count(rendered[:target_char])
        target_ids = self.gen._tokens(target_text)
        pair_suffix = "a" if member == 0 else "b"
        sample_id = f"RTF-{probe}-HARD2-{meta['tier'][0].upper()}-{pair_id:03d}{pair_suffix}"
        metadata = {
            "probe": probe, "variant": meta["version"], "tier": meta["tier"], "task_type": task,
            "difficulty": f"{meta['tier']}-{task}",
            "difficulty_axes": {"task_type": task, "join_depth": gt.get("join_depth"),
                                "n_distractors": n_dist, "evidence_count": len(records),
                                "context_length": context_len, "position_pct": position_pct},
            "evidence_text": records[0], "evidence_blocks": records,
            "evidence_anchor_text": target_text, "question": question,
            "ground_truth": {"answer": answer, "spec": gt, "key_facts": gt.get("key_facts", {})},
            "pair_id": self._pair_id(variant, pair_id), "pair_member": pair_suffix,
            "pair_role": "original" if member == 0 else "counterfactual", "pilot": True,
            "changed_fact": gt["changed_fact"], "original_answer": "", "counterfactual_answer": "",
            "context_length": context_len, "evidence_position_pct": position_pct,
            "target_position_actual_pct": round(100.0 * target_before / context_len, 2),
            "n_distractors": n_dist, "n_evidence_records": len(records),
            "n_true_chain_records": (len(records) - len(gt.get("decoy_chain_records", []))) if gt.get("decoy_chain_records") else len(records),
            "n_decoy_chain_records": len(gt.get("decoy_chain_records", [])),
            "decoy_chain_records": gt.get("decoy_chain_records", []),
            "join_depth": gt.get("join_depth"), "target_count": gt.get("target_count"),
            "answer_length": len(answer), "target_token_start": target_before,
            "target_token_end": target_before + len(target_ids), "filler_tokens": filler_total,
            "seed": seed_render, "rendered_prompt_sha256": sha256(rendered),
            "records": records, "split": PAIR_SPLIT,
        }
        if probe == "P3":
            if task == "multi_target_deep":
                metadata["expected_values"] = gt["values"]; metadata["target_count"] = gt["target_count"]
            else:
                metadata["expected_values"] = [answer]; metadata["target_record"] = records[0]
        else:
            metadata["answer"] = answer
            metadata["distractor_level"] = {0: "low", 4: "medium", 8: "medium", 12: "high"}.get(n_dist, "high")
            metadata["complexity"] = task
        return {
            "sample_id": sample_id, "probe_type": probe, "split": PAIR_SPLIT,
            "template_id": f"{meta['version']}-{task}-pair{pair_id:03d}",
            "family_id": f"{meta['version']}-F{task}", "prompt": rendered, "user_prompt": user,
            "system_prompt": system, "expected_answer": answer, "answer_type": answer_type,
            "context_length": context_len, "target_position": round(target_before / context_len, 4),
            "target_token_ids": target_ids, "difficulty": f"{meta['tier']}-{task}",
            "generation_seed": seed_render, "dataset_version": meta["version"], "scorer": scorer,
            "metadata": metadata,
        }

    def sample(self, variant: str, index: int) -> dict[str, Any]:
        return self.build(variant, index)

    def generate_variant(self, variant: str) -> list[dict[str, Any]]:
        meta = HARD_V2_VARIANTS[variant]
        rows = [self.sample(variant, i) for i in range(meta["samples"])]
        by_pair = defaultdict(list)
        for r in rows:
            by_pair[r["metadata"]["pair_id"]].append(r)
        for pid, members in by_pair.items():
            members.sort(key=lambda r: r["metadata"]["pair_member"])
            assert len(members) == 2, pid
            a, b = members
            a["metadata"]["original_answer"] = a["expected_answer"]
            a["metadata"]["counterfactual_answer"] = b["expected_answer"]
            b["metadata"]["original_answer"] = a["expected_answer"]
            b["metadata"]["counterfactual_answer"] = b["expected_answer"]
            assert a["expected_answer"] != b["expected_answer"], pid
        return rows
