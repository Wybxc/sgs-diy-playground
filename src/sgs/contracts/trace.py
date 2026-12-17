from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

from .choice import ChoiceView, Selection
from .ids import CardId, DecisionId, EventId, PlayerId, SkillId

SCHEMA_VERSION = 1
Json = Any


@dataclass(frozen=True)
class FieldChange:
    path: str
    before: Json
    after: Json


@dataclass(frozen=True)
class StateRecord:
    seq: int
    reason: str
    changes: tuple[FieldChange, ...]
    kind: Literal["state"] = "state"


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
    kind: Literal["decision"] = "decision"


@dataclass(frozen=True)
class ChanceRecord:
    seq: int
    stream: str
    purpose: str
    lower: int
    upper: int
    result: int
    kind: Literal["chance"] = "chance"


TraceRecord = StateRecord | EventRecord | DecisionRecord | ChanceRecord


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


def diff_snapshots(before: Json, after: Json, path: str = "") -> tuple[FieldChange, ...]:
    """Produce ordered leaf diffs between two JSON-like snapshots."""

    if isinstance(before, dict) and isinstance(after, dict):
        changes: list[FieldChange] = []
        for key in dict.fromkeys((*before.keys(), *after.keys())):
            child = f"{path}.{key}" if path else str(key)
            changes.extend(diff_snapshots(before.get(key), after.get(key), child))
        return tuple(changes)
    if isinstance(before, list) and isinstance(after, list):
        changes = []
        for index in range(max(len(before), len(after))):
            child = f"{path}.{index}"
            old = before[index] if index < len(before) else None
            new = after[index] if index < len(after) else None
            changes.extend(diff_snapshots(old, new, child))
        return tuple(changes)
    if before != after:
        return (FieldChange(path, before, after),)
    return ()


def apply_changes(snapshot: dict[str, Json], changes: tuple[FieldChange, ...]) -> None:
    """Apply a leaf diff to a copy of a snapshot.

    The function is used by trace tests and analysis helpers, not by the engine.
    """

    for change in changes:
        parts = change.path.split(".")
        cursor: Any = snapshot
        for part in parts[:-1]:
            cursor = cursor[int(part)] if isinstance(cursor, list) else cursor[part]
        last = parts[-1]
        if isinstance(cursor, list):
            index = int(last)
            if change.after is None and change.before is not None and index < len(cursor):
                # Ordered state diffs mark each removed tail element as before->None.
                # Snapshot lists contain values (IDs, counters), never JSON null, so
                # the first such change is the truncation boundary.
                del cursor[index:]
            elif index < len(cursor):
                cursor[index] = change.after
            elif change.after is None:
                continue
            else:
                cursor.extend([None] * (index - len(cursor)))
                cursor.append(change.after)
        else:
            cursor[last] = change.after
