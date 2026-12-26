"""Analyst-only reconstruction of identity draft offers and actual assignments.

Read the accepted opaque handles and the recorded assignments. Never use display
names as identifiers, infer a rejected choice, or run a policy or a rule.
"""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from sgs.contracts.trace import DecisionRecord, StateRecord, TraceDocument, apply_operations

_CHOICE = "standard_military.identity/select-general"
_ASSIGN = "standard_military.identity/assign-general"


def _read(document: TraceDocument) -> list[dict[str, Any]]:
    scenario = document.scenario
    pool = scenario.get("draft_pool")
    if (
        scenario.get("select_generals") is not True
        or scenario.get("generals") is not None
        or scenario.get("general_ids") is not None
        or not isinstance(pool, list)
    ):
        raise ValueError("missing draft pool or conflicting fixed assignments")
    by_id = {g["id"]: g for g in pool}
    if len(by_id) != len(pool) or any(not isinstance(k, str) or not k for k in by_id):
        raise ValueError("missing or repeated general id")
    choices: list[dict[str, Any]] = []
    state = deepcopy(document.initial_state)
    assigned = 0
    seen: set[str] = set()
    for seq, record in enumerate(document.records, 1):
        if record.seq != seq:
            raise ValueError(f"record gap at {seq}")
        if isinstance(record, DecisionRecord) and record.context == _CHOICE:
            seat = len(choices) + 1
            if (
                seat > 8
                or record.player != seat
                or assigned != int(seat > 1)
                or not record.accepted
                or record.selected is None
                or record.selected.kind != "option"
                or record.view.kind != "options"
                or len(record.view.options) != (5 if seat == 1 else 3)
            ):
                raise ValueError(f"incomplete or out-of-order draft at {seq}")
            offered = []
            handles = []
            for opt in record.view.options:
                props = {p.name: p.value for p in opt.properties}
                key = props.get("general_id")
                if (
                    not isinstance(key, str)
                    or key not in by_id
                    or len(props) != len(opt.properties)
                ):
                    raise ValueError(f"invalid offer at {seq}")
                entry = by_id[key]
                if (
                    entry["name"] != opt.label
                    or entry["faction"] != props.get("faction")
                    or entry["max_health"] != props.get("max_health")
                    or type(props.get("lord_general")) is not bool
                ):
                    raise ValueError(f"inconsistent candidate at {seq}")
                offered.append(key)
                handles.append(opt.handle)
            if (
                len(set(offered)) != len(offered)
                or len(set(handles)) != len(handles)
                or seen.intersection(offered)
                or record.selected.handle not in handles
            ):
                raise ValueError(f"duplicate candidate or unlinked selection at {seq}")
            index = handles.index(record.selected.handle)
            # The lord's unused offers return to the pool.
            seen.update([offered[index]] if seat == 1 else offered)
            choices.append(
                {
                    "seat": seat,
                    "seq": seq,
                    "decision_id": record.decision_id,
                    "offers": offered,
                    "selected_index": index,
                    "general_id": offered[index],
                    "handle": record.selected.handle,
                }
            )
        elif isinstance(record, StateRecord):
            if assigned < 8:
                apply_operations(state, record.operations)
            if record.reason != _ASSIGN:
                continue
            if assigned >= 8 or len(choices) != (1 if not assigned else 8):
                raise ValueError(f"unexpected assignment at {seq}")
            row = choices[assigned]
            player = str(row["seat"])
            if not record.operations or any(
                op.path[:2] != ("players", player) for op in record.operations
            ):
                raise ValueError(f"assignment seat mismatch at {seq}")
            member = state["players"][player]
            selected = by_id[row["general_id"]]
            if (
                any(member[k] != selected[k] for k in ("name", "faction", "gender", "max_health"))
                or [skill for _, skill in member["skills"]] != selected["skills"]
            ):
                raise ValueError(f"assignment disagrees with the selected definition at {seq}")
            row["assignment_seq"] = seq
            assigned += 1
    if assigned != 8:
        raise ValueError(f"only {assigned} general assignments recorded")
    return choices


def draft_evidence(document: TraceDocument) -> dict[str, Any]:
    """An unavailable draft is not a table of eight zero-ability seats."""
    result: dict[str, Any] = {"game_id": document.game_id, "seed": document.seed}
    try:
        choices = _read(document)
    except (ValueError, TypeError, KeyError, IndexError) as exc:
        return {**result, "status": "unavailable", "reason": str(exc), "general_ids": None}
    return {
        **result,
        "status": "observed",
        "choices": choices,
        "general_ids": [c["general_id"] for c in choices],
        "first_options": sum(c["selected_index"] == 0 for c in choices),
    }
