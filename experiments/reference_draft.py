"""One preregistered test of menu position, with no strategy fitting or rescoring.

Run both arms with --run, or supply a work directory holding the two previously
saved batches. The comparison itself only reads records.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from copy import deepcopy
from dataclasses import asdict
from hashlib import sha256
from pathlib import Path
from typing import Any

from sgs.contracts.trace import EventRecord, StateRecord, TraceDocument, apply_operations
from sgs.experiment.reference import ReferencePlan, read_reference, run_reference
from sgs.experiment.rule_evidence import digest
from sgs.simulation.experiment_design import _bootstrap_mean_ci
from sgs.simulation.trace_integrity import first_choice_difference, identity_seats
from sgs.strategy.policies.draft import DraftMode

PLAN = Path(__file__).parent / "plans" / "reference_draft.md"
STAGES = {"development": range(1228201, 1228233), "evaluation": range(1228301, 1228365)}
ARMS: tuple[DraftMode, ...] = ("first", "uniform")
BOOTSTRAP = {"seed": 1228399, "resamples": 10000}


def plan(stage: str, arm: DraftMode) -> ReferencePlan:
    return ReferencePlan(tuple(STAGES[stage]), arm, 1228299, 384, 1000, 50000)


def setup(document: TraceDocument) -> dict[str, Any]:
    """Bind roles and all 161 physical cards in order at the actual setup boundary."""
    roles, _, _ = identity_seats(document)
    state = deepcopy(document.initial_state)
    setup_record = None
    for record in document.records:
        if isinstance(record, StateRecord) and setup_record is None:
            apply_operations(state, record.operations)
        if isinstance(record, EventRecord) and record.timing == "identity.setup":
            if setup_record is not None:
                raise ValueError("duplicate setup")
            setup_record = record
    if (
        setup_record is None
        or setup_record.payload.get("general_selection") is not True
        or setup_record.payload.get("role_assignment") != "random"
        or setup_record.payload.get("lord") != 1
        or setup_record.payload.get("initial_hand_size") != 4
        or roles[1] != "lord"
        or any(state["players"][str(p)]["role"] != role for p, role in roles.items())
    ):
        raise ValueError("unverified identity draft or role assignment")
    zones = state["zones"]
    hands = [zones[f"hand:{p}"] for p in range(1, 9)]
    deck = zones["deck:"]
    cards = [*deck, *(card for hand in hands for card in hand)]
    catalog = [card["id"] for card in document.scenario["card_catalog"]]
    if (
        any(len(hand) != 4 for hand in hands)
        or len(deck) != 129
        or len(set(cards)) != 161
        or sorted(cards) != sorted(catalog)
        or sum(map(len, zones.values())) != 161
    ):
        raise ValueError("incomplete initial deal")
    return {
        "seq": setup_record.seq,
        "event_id": setup_record.id,
        "roles": [roles[p] for p in range(1, 9)],
        "ordered_hands": digest(hands),
        "remaining_deck": digest(deck),
    }


def arm_row(row: dict[str, Any], document: TraceDocument) -> dict[str, Any]:
    seed = document.seed
    telemetry = row["policy_telemetry"]
    links = telemetry["trace_decision_links"]
    if (
        row["status"] not in {"reference-terminal", "capped"}
        or row["draft"]["status"] != "observed"
        or len(document.scenario["draft_pool"]) != 25
        or any(
            links[k] != row["decisions"]
            for k in ("linked_decisions", "trace_decisions", "telemetry_decisions")
        )
        or any(
            links[k] != 0
            for k in (
                "missing_trace_records",
                "trace_decisions_without_rationale",
                "selection_mismatches",
            )
        )
        or sum(telemetry["unknown_action_kind_counts"].values())
        != telemetry["unknown_selected_decisions"]
    ):
        raise ValueError(f"unclassified run or missing evidence for {seed}")
    return {
        **{
            k: row[k] for k in ("game_id", "sha256", "trace_path", "records", "decisions", "status")
        },
        "setup": setup(document),
        "choices": row["draft"]["choices"],
        "unknown": telemetry["unknown_action_kind_counts"],
        "stop_reason": row["outcome"]["stop_reason"],
        "winner": (row["outcome"]["victory"] or {}).get("side"),
    }


def pair(
    left: TraceDocument,
    right: TraceDocument,
    before: dict[str, Any],
    after: dict[str, Any],
) -> dict[str, Any]:
    a = arm_row(before, left)
    b = arm_row(after, right)
    first_difference = first_choice_difference(left, right)
    old, new = a["choices"], b["choices"]
    if any(x["selected_index"] != 0 for x in old):
        raise ValueError("first-option baseline did not select first")
    for key in ("roles", "ordered_hands", "remaining_deck"):
        if a["setup"][key] != b["setup"][key]:
            raise ValueError(f"{key} changed in pair {left.seed}")
    divergent = next(
        ((x, y) for x, y in zip(old, new, strict=True) if x["general_id"] != y["general_id"]),
        None,
    )
    if (divergent is None and first_difference is not None) or (
        divergent is not None
        and (
            divergent[0]["seq"] != first_difference
            or divergent[1]["seq"] != first_difference
            or divergent[0]["offers"] != divergent[1]["offers"]
        )
    ):
        raise ValueError(f"uncontrolled draft divergence for {left.seed}")
    changed = [x["seat"] for x, y in zip(old, new, strict=True) if x["offers"] != y["offers"]]
    if changed and (1 in changed or old[0]["general_id"] == new[0]["general_id"]):
        raise ValueError(f"menu drift before a changed lord assignment for {left.seed}")
    return {
        "seed": left.seed,
        "first_difference": first_difference,
        "changed_menus": changed,
        "first": a,
        "uniform": b,
    }


def summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    for mode in ARMS:
        arm = [row[mode] for row in rows]
        choices = [row["choices"] for row in arm]
        unknown: Counter[str] = Counter()
        for row in arm:
            unknown.update(row["unknown"])
        summary[mode] = {
            "status": dict(Counter(row["status"] for row in arm)),
            "stops": dict(Counter(row["stop_reason"] for row in arm)),
            "censored": [row["seed"] for row in rows if row[mode]["status"] == "capped"],
            "rosters": len({tuple(c["general_id"] for c in cs) for cs in choices}),
            "unordered_rosters": len({frozenset(c["general_id"] for c in cs) for cs in choices}),
            "lords": dict(Counter(cs[0]["general_id"] for cs in choices)),
            "position_counts": [
                [
                    sum(cs[i]["selected_index"] == pos for cs in choices)
                    for pos in range(5 if i == 0 else 3)
                ]
                for i in range(8)
            ],
            "records": sum(row["records"] for row in arm),
            "decisions": sum(row["decisions"] for row in arm),
            "unknown": dict(unknown),
        }
    differences = [
        int(row["uniform"]["choices"][0]["selected_index"] >= 3)
        - int(row["first"]["choices"][0]["selected_index"] >= 3)
        for row in rows
    ]
    summary["paired"] = {
        "n": len(rows),
        "both_decisive": sum(all(row[k]["winner"] for k in ARMS) for row in rows),
        "changed_lord": sum(
            row["first"]["choices"][0]["general_id"] != row["uniform"]["choices"][0]["general_id"]
            for row in rows
        ),
        "changed_later_menus": sum(len(row["changed_menus"]) for row in rows),
        "delta_lord_position_4_or_5": sum(differences) / len(rows),
        "percentile_95": _bootstrap_mean_ci(differences, **BOOTSTRAP),
        "bootstrap": BOOTSTRAP,
    }
    return summary


def compare(stage: str, directory: Path) -> dict[str, Any]:
    indices = {}
    docs = {}
    hashes = {}
    for arm in ARMS:
        spec = plan(stage, arm)
        index_path = directory / arm / "study.json"
        hashes[arm] = sha256(index_path.read_bytes()).hexdigest()
        index, docs[arm] = read_reference(index_path.parent)
        if (
            sha256(index_path.read_bytes()).hexdigest() != hashes[arm]
            or digest(index["plan"]) != digest(asdict(spec))
            or index["policy_version"] != spec.policy_version()
            or index["reference"]["rules_admission"]["status"] != "admitted"
        ):
            raise ValueError(f"study does not match preregistration: {arm}")
        indices[arm] = index
    for key in ("reference", "content", "provenance"):
        if indices["first"][key] != indices["uniform"][key]:
            raise ValueError(f"uncontrolled {key} difference")
    rows = [
        pair(a, b, before, after)
        for a, b, before, after in zip(
            docs["first"],
            docs["uniform"],
            indices["first"]["runs"],
            indices["uniform"]["runs"],
            strict=True,
        )
    ]
    return {
        "schema": "sgs.reference-draft-comparison/1",
        "stage": stage,
        "preregistration_sha256": sha256(PLAN.read_bytes()).hexdigest(),
        "study_sha256": hashes,
        "plans": {k: indices[k]["plan"] for k in ARMS},
        "policies": {k: indices[k]["policy_version"] for k in ARMS},
        **{k: indices["first"][k] for k in ("reference", "content", "provenance")},
        "summary": summarize(rows),
        "pairs": rows,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=STAGES)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--run", action="store_true", help="create both reference batches first")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError(args.output)
    if args.run:
        args.directory.mkdir(parents=True, exist_ok=False)
        for mode in ARMS:
            run_reference(plan(args.stage, mode), args.directory / mode)
    result = compare(args.stage, args.directory)
    with args.output.open("x", encoding="utf-8") as output:
        json.dump(result, output, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        output.write("\n")
    print(json.dumps(result["summary"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
