from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any, Literal

from .choice import ChoiceView, Selection
from .ids import (
    CardEffectId,
    CardId,
    CardUseId,
    DecisionId,
    EventId,
    InvocationId,
    PlayerId,
    ResolutionId,
    RuleEffectId,
    SkillId,
)

SCHEMA_VERSION = 14
Json = Any
StatePathSegment = str | int
StatePath = tuple[StatePathSegment, ...]


@dataclass(frozen=True, slots=True)
class SetValue:
    """Set a mapping key or replace an existing list element; ``None`` is a value."""

    path: StatePath
    value: Json


@dataclass(frozen=True, slots=True)
class InsertValue:
    """Insert at an existing list index (``len(list)`` appends); never deletes."""

    path: StatePath
    value: Json


@dataclass(frozen=True, slots=True)
class DeleteValue:
    """Delete one mapping key or one list index. Distinct from setting ``None``."""

    path: StatePath


StateOperation = SetValue | InsertValue | DeleteValue


@dataclass(frozen=True)
class StateRecord:
    seq: int
    reason: str
    operations: tuple[StateOperation, ...]
    invocation_id: InvocationId | None = None
    kind: Literal["state"] = "state"


EventStatus = Literal["completed", "failed", "terminated"]


@dataclass(frozen=True)
class EventRecord:
    seq: int
    id: EventId
    parent: EventId | None
    timing: str
    actor: PlayerId | None
    targets: tuple[PlayerId, ...]
    source_card: CardId | None
    source_skill: SkillId | None
    summary: str
    payload: dict[str, Json] = field(default_factory=dict)
    invocation_id: InvocationId | None = None
    status: EventStatus = "completed"
    kind: Literal["event"] = "event"


@dataclass(frozen=True)
class DecisionRecord:
    seq: int
    decision_id: DecisionId
    player: PlayerId
    view: ChoiceView
    context: str
    source_skill: SkillId | None
    selected: Selection | None
    accepted: bool
    rejection_reason: str | None = None
    event_id: EventId | None = None
    invocation_id: InvocationId | None = None
    kind: Literal["decision"] = "decision"


@dataclass(frozen=True)
class ChanceRecord:
    seq: int
    stream: str
    purpose: str
    lower: int
    upper: int
    result: int
    invocation_id: InvocationId | None = None
    kind: Literal["chance"] = "chance"


InvocationStatus = Literal[
    "opportunity", "committed", "declined", "started", "completed", "failed", "terminated"
]


@dataclass(frozen=True)
class InvocationRecord:
    """Authoritative, runtime-generated lifecycle of one skill activation.

    ``opportunity`` marks a trigger collected for resolution. Active skills
    emit ``committed`` before handler ``started``; optional parameter decline
    emits only ``declined`` without entering the handler. An entered trigger
    may explicitly record ``committed`` or ``declined`` on the same id after
    its ``started`` record through invoke/commit_skill or automatic mandatory
    commit. A trigger that never makes such a declaration has no commit record;
    plain ``confirm`` is not a commitment. ``completed`` means only that the
    handler returned, not that its effect succeeded or was beneficial;
    ``failed`` means it raised, even after an explicit commit, which is not
    rolled back; ``terminated`` means normal terminal absorption interrupted
    it. Domain operations carry this ``invocation_id`` directly, so authors do
    not publish a separate skill-use event.
    """

    seq: int
    invocation_id: InvocationId
    skill: SkillId
    owner: PlayerId
    instance: int | None
    status: InvocationStatus
    parent: InvocationId | None = None
    event_id: EventId | None = None
    kind: Literal["invocation"] = "invocation"


ResolutionAction = Literal["opened", "closed"]
ResolutionOutcome = Literal["settled", "terminated", "aborted"]


@dataclass(frozen=True)
class ResolutionRecord:
    """One open or close of a rule settlement frame in trace order.

    ``frame_kind`` is the caller-supplied resolution kind (for example
    ``card_use`` or ``damage``); ``parent`` is the active enclosing frame id at
    open time. Closing records repeat the frame identity so a reader can pair
    opens and closes without consulting the runtime ledger. ``outcome`` is
    ``None`` on open and records whether the closed frame exited normally,
    was absorbed by a normal terminal, or was aborted by failure/cancellation.
    """

    seq: int
    resolution_id: ResolutionId
    frame_kind: str
    parent: ResolutionId | None
    action: ResolutionAction
    outcome: ResolutionOutcome | None = None
    kind: Literal["resolution"] = "resolution"


RuleEffectAction = Literal["applied", "revoked"]


@dataclass(frozen=True)
class RuleEffectRecord:
    """One application or revocation of a persistent rule effect in trace order.

    The record carries the effect's independent identity, originating capability
    grant label, subject, modifier kind, optional capability category and
    optional causal card-use/card-effect correlation. Revocation refers to the
    same ``rule_effect_id`` and never depends on the source capability still
    being valid.
    """

    seq: int
    rule_effect_id: RuleEffectId
    source: str
    subject: PlayerId
    modifier_kind: str
    category: str | None
    correlation_use: CardUseId | None
    correlation_effect: CardEffectId | None
    action: RuleEffectAction
    kind: Literal["rule_effect"] = "rule_effect"


TraceRecord = (
    StateRecord
    | EventRecord
    | DecisionRecord
    | ChanceRecord
    | InvocationRecord
    | ResolutionRecord
    | RuleEffectRecord
)


@dataclass(frozen=True)
class TraceDocument:
    game_id: str
    rules_version: str
    seed: int
    policies: dict[str, str]
    initial_state: dict[str, Json]
    records: tuple[TraceRecord, ...]
    final_state: dict[str, Json] | None
    outcome: dict[str, Json] | None
    schema_version: int = SCHEMA_VERSION
    scenario: dict[str, Json] = field(default_factory=dict)

    @property
    def decisions(self) -> tuple[DecisionRecord, ...]:
        return tuple(r for r in self.records if isinstance(r, DecisionRecord))

    @property
    def chances(self) -> tuple[ChanceRecord, ...]:
        return tuple(r for r in self.records if isinstance(r, ChanceRecord))

    @property
    def invocations(self) -> tuple[InvocationRecord, ...]:
        return tuple(r for r in self.records if isinstance(r, InvocationRecord))

    @property
    def resolutions(self) -> tuple[ResolutionRecord, ...]:
        return tuple(r for r in self.records if isinstance(r, ResolutionRecord))

    @property
    def rule_effects(self) -> tuple[RuleEffectRecord, ...]:
        return tuple(r for r in self.records if isinstance(r, RuleEffectRecord))


class TracePatchError(ValueError):
    """A structured state operation cannot be applied to this snapshot shape."""


def diff_snapshots(before: Json, after: Json, path: StatePath = ()) -> tuple[StateOperation, ...]:
    """Produce an ordered, lossless structured patch between JSON-like values.

    Mapping keys remain complete path segments: a key such as ``"standard.foo"``
    is never split. JSON null is an ordinary value and always uses SetValue or
    InsertValue. List shrinks emit deletes from the highest index down so they
    can be applied sequentially without index drift.
    """

    if before == after:
        return ()
    if isinstance(before, dict) and isinstance(after, dict):
        operations: list[StateOperation] = []
        for key in dict.fromkeys((*before.keys(), *after.keys())):
            child: StatePath = (*path, str(key))
            if key not in after:
                operations.append(DeleteValue(child))
            elif key not in before:
                operations.append(SetValue(child, after[key]))
            else:
                operations.extend(diff_snapshots(before[key], after[key], child))
        return tuple(operations)
    if isinstance(before, list) and isinstance(after, list):
        operations = []
        common = min(len(before), len(after))
        for index in range(common):
            operations.extend(diff_snapshots(before[index], after[index], (*path, index)))
        if len(after) > common:
            for index in range(common, len(after)):
                operations.append(InsertValue((*path, index), after[index]))
        elif len(before) > common:
            for index in range(len(before) - 1, common - 1, -1):
                operations.append(DeleteValue((*path, index)))
        return tuple(operations)
    if before != after:
        return (SetValue(path, after),)
    return ()


def _parent(snapshot: dict[str, Json], path: StatePath) -> Any:
    if not path:
        msg = "a state operation path cannot be empty"
        raise TracePatchError(msg)
    cursor: Any = snapshot
    for segment in path[:-1]:
        if isinstance(cursor, list):
            if not isinstance(segment, int) or isinstance(segment, bool):
                msg = f"list path segment must be an int, got {segment!r}"
                raise TracePatchError(msg)
            if not 0 <= segment < len(cursor):
                msg = f"list index {segment} outside length {len(cursor)}"
                raise TracePatchError(msg)
            cursor = cursor[segment]
        elif isinstance(cursor, dict):
            if not isinstance(segment, str) or segment not in cursor:
                msg = f"missing mapping key {segment!r} on patch path {path!r}"
                raise TracePatchError(msg)
            cursor = cursor[segment]
        else:
            msg = f"cannot traverse scalar at {segment!r} on patch path {path!r}"
            raise TracePatchError(msg)
    return cursor


def apply_operations(snapshot: dict[str, Json], operations: tuple[StateOperation, ...]) -> None:
    """Apply structured operations in order; invalid shapes fail instead of guessing."""

    for operation in operations:
        path = operation.path
        parent = _parent(snapshot, path)
        last = path[-1]
        if isinstance(operation, SetValue):
            if isinstance(parent, list):
                if not isinstance(last, int) or isinstance(last, bool):
                    msg = f"list path segment must be an int, got {last!r}"
                    raise TracePatchError(msg)
                if not 0 <= last < len(parent):
                    msg = f"SetValue list index {last} outside length {len(parent)}"
                    raise TracePatchError(msg)
                # The reconstructed snapshot owns its values: later operations
                # may mutate inserted containers and must never mutate the log.
                parent[last] = deepcopy(operation.value)
            elif isinstance(parent, dict):
                if not isinstance(last, str):
                    msg = f"mapping path segment must be a str, got {last!r}"
                    raise TracePatchError(msg)
                parent[last] = deepcopy(operation.value)
            else:
                msg = f"cannot SetValue a child of a scalar on path {path!r}"
                raise TracePatchError(msg)
        elif isinstance(operation, InsertValue):
            if not isinstance(parent, list):
                msg = f"InsertValue parent must be a list on path {path!r}"
                raise TracePatchError(msg)
            if not isinstance(last, int) or isinstance(last, bool):
                msg = f"list path segment must be an int, got {last!r}"
                raise TracePatchError(msg)
            if not 0 <= last <= len(parent):
                msg = f"InsertValue index {last} outside length {len(parent)}"
                raise TracePatchError(msg)
            parent.insert(last, deepcopy(operation.value))
        else:
            if isinstance(parent, list):
                if not isinstance(last, int) or isinstance(last, bool):
                    msg = f"list path segment must be an int, got {last!r}"
                    raise TracePatchError(msg)
                if not 0 <= last < len(parent):
                    msg = f"DeleteValue list index {last} outside length {len(parent)}"
                    raise TracePatchError(msg)
                del parent[last]
            elif isinstance(parent, dict):
                if not isinstance(last, str) or last not in parent:
                    msg = f"DeleteValue mapping key {last!r} is absent on path {path!r}"
                    raise TracePatchError(msg)
                del parent[last]
            else:
                msg = f"cannot DeleteValue a child of a scalar on path {path!r}"
                raise TracePatchError(msg)


def apply_changes(snapshot: dict[str, Json], changes: tuple[StateOperation, ...]) -> None:
    """Backward-compatible function name for :func:`apply_operations`."""

    apply_operations(snapshot, changes)
