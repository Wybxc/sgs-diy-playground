"""Shared integrity checks for complete-game trace metrics.

Inspecting partial records is useful for diagnosis. Metrics that interpret a
missing payment as zero require a verified end, unlike a read-only viewer.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterator
from copy import deepcopy
from dataclasses import replace
from typing import Any

from sgs.contracts.trace import (
    DecisionRecord,
    EventRecord,
    ResolutionRecord,
    StateRecord,
    TraceDocument,
    TraceRecord,
    apply_operations,
)

from .draft_evidence import draft_evidence
from .trace_report import _player_roles


def identity_seats(
    document: TraceDocument,
) -> tuple[dict[int, str], dict[str, Any], list[str] | None]:
    """Read analyst-only labels. Never infer roles from actions or strategy estimates."""
    roles = _player_roles(document)
    generals = document.scenario.get("general_ids")
    if document.scenario.get("select_generals") is True:
        draft = draft_evidence(document)
        if draft["status"] != "observed":
            raise ValueError(f"unverified general draft: {draft['reason']}")
        generals = draft["general_ids"]
    if (
        set(roles) != set(range(1, 9))
        or Counter(roles.values()) != {"lord": 1, "loyalist": 2, "rebel": 4, "renegade": 1}
        or document.final_state is None
        or document.scenario.get("ruleset") != "standard-military"
    ):
        raise ValueError("missing seat roles or final state")
    players = document.final_state["players"]
    if (
        set(players) != {str(i) for i in roles}
        or any(players[str(i)]["role"] != role for i, role in roles.items())
        or sorted(p["seat"] for p in players.values()) != list(range(1, 9))
        or (generals is not None and (not isinstance(generals, list) or len(generals) != 8))
    ):
        raise ValueError("inconsistent recorded roster")
    explicit = document.scenario.get("roles")
    if explicit is not None and explicit != {str(p): r for p, r in roles.items()}:
        raise ValueError("assigned roles disagree with the final roster")
    return roles, players, generals


def victory_records(
    document: TraceDocument,
) -> Iterator[tuple[TraceRecord, ResolutionRecord | None]]:
    """Yield each record and the active frame on entry. Consume fully before reporting."""

    for record, frame, _ in victory_frames(document):
        yield record, frame


def victory_frames(
    document: TraceDocument,
) -> Iterator[tuple[TraceRecord, ResolutionRecord | None, dict[str, Any]]]:
    """Also expose current reconstructed state, borrowed until the next yield.

    Consumers must never mutate or retain this buffer. Exhaust the iterator to
    validate the result before emitting a metric.
    """
    outcome = document.outcome or {}
    if (
        outcome.get("status") not in {"development-terminal", "reference-terminal"}
        or not outcome.get("victory")
        or document.final_state is None
    ):
        kind = (
            "reference" if document.scenario.get("mode") == "reference-identity" else "development"
        )
        raise ValueError(f"not a classified complete {kind} victory")
    yield from outcome_frames(document)


def outcome_frames(
    document: TraceDocument,
) -> Iterator[tuple[TraceRecord, ResolutionRecord | None, dict[str, Any]]]:
    """Check classified results and censored prefixes against their recorded transitions.

    Only an effect budget may interrupt an open resolution. A capped prefix
    cannot contribute any victory or draw, even with eight accepted offers.
    """
    outcome = document.outcome or {}
    capped = outcome.get("status") == "capped"
    interrupted = capped and outcome.get("stop_reason") == "max_effects"
    if capped:
        if outcome.get("stop_reason") not in {"max_actions", "max_phases", "max_effects"}:
            raise ValueError("missing cap reason")
        expected = None
    elif outcome.get("status") in {"development-terminal", "reference-terminal"}:
        expected = {"identity_victory": "identity.victory", "draw": "game.draw"}.get(
            outcome.get("stop_reason", "")
        )
        if expected is None:
            raise ValueError("missing terminal classification")
    else:
        raise ValueError("not a classified result")
    if (
        document.final_state is None
        or (outcome.get("victory") is not None) != (expected == "identity.victory")
        or (outcome.get("draw") is not None) != (expected == "game.draw")
        or outcome.get("error") is not None
    ):
        raise ValueError("inconsistent terminal data")
    stack: list[ResolutionRecord] = []
    seen: set[int] = set()
    decisions: set[int] = set()
    reconstructed = deepcopy(document.initial_state)
    terminal = None
    for seq, record in enumerate(document.records, 1):
        if record.seq != seq:
            raise ValueError(f"record gap at {seq}")
        top = stack[-1] if stack else None
        if isinstance(record, StateRecord):
            apply_operations(reconstructed, record.operations)
        elif isinstance(record, EventRecord) and record.timing in {"identity.victory", "game.draw"}:
            key = "victory" if record.timing == "identity.victory" else "draw"
            if terminal is not None or record.timing != expected or record.payload != outcome[key]:
                raise ValueError(f"duplicate or conflicting result at {seq}")
            terminal = record.timing
        elif isinstance(record, ResolutionRecord):
            if record.action == "opened":
                if record.resolution_id in seen or record.parent != (
                    None if top is None else top.resolution_id
                ):
                    raise ValueError(f"invalid resolution ancestry at {seq}")
                stack.append(record)
                seen.add(record.resolution_id)
            elif (
                record.action != "closed"
                or top is None
                or record.resolution_id != top.resolution_id
                or record.frame_kind != top.frame_kind
                or record.parent != top.parent
                or (
                    record.outcome not in {"settled", "terminated"}
                    and not (interrupted and record.outcome == "aborted")
                )
            ):
                raise ValueError(f"invalid resolution closure at {seq}")
            else:
                stack.pop()
        elif isinstance(record, DecisionRecord):
            if not record.accepted or record.selected is None or record.decision_id in decisions:
                raise ValueError(f"rejected, empty or duplicate decision at {seq}")
            decisions.add(record.decision_id)
        yield record, top, reconstructed
    if stack and not interrupted:
        raise ValueError("unclosed resolution frames")
    if terminal != expected or reconstructed != document.final_state:
        raise ValueError("missing terminal event or inconsistent final snapshot")


def first_choice_difference(left: TraceDocument, right: TraceDocument) -> int | None:
    """Require identical setup and opportunities until a different actual choice."""

    if (
        left.seed != right.seed
        or left.scenario != right.scenario
        or left.initial_state != right.initial_state
        or left.rules_version != right.rules_version
        or left.schema_version != right.schema_version
    ):
        raise ValueError("paired game configurations or initial states differ")
    for before, after in zip(left.records, right.records, strict=False):
        if before == after:
            continue
        if (
            isinstance(before, DecisionRecord)
            and isinstance(after, DecisionRecord)
            and before.accepted
            and after.accepted
            and before.selected is not None
            and after.selected is not None
            and replace(before, selected=after.selected) == after
        ):
            return before.seq
        raise ValueError(f"uncontrolled first divergence at {before.seq}")
    if (
        len(left.records) != len(right.records)
        or left.final_state != right.final_state
        or left.outcome != right.outcome
    ):
        raise ValueError("paired traces diverge without an observed choice")
    return None
