from __future__ import annotations

from sgs.contracts.choice import ChoiceView, Selection
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import (
    ChanceRecord,
    DecisionRecord,
    TraceDocument,
)


class ReplayMismatch(Exception):
    """The rerun asked for something other than what the log recorded."""


class Playback:
    """From-start replay oracle backed by a trace document.

    The game still executes its real rule code and allocates real IDs. Only the
    answers to decision and chance requests come from the log, after checking
    that the request is exactly the recorded one.
    """

    def __init__(self, document: TraceDocument) -> None:
        self._document = document
        self._decisions: tuple[DecisionRecord, ...] = document.decisions
        self._chances: tuple[ChanceRecord, ...] = document.chances
        self._decision_cursor = 0
        self._chance_cursor = 0

    @property
    def consumed_decisions(self) -> int:
        return self._decision_cursor

    @property
    def consumed_chances(self) -> int:
        return self._chance_cursor

    def answer(
        self, request: DecisionRequest, observation: Observation, view: ChoiceView
    ) -> Selection:
        del observation
        if self._decision_cursor >= len(self._decisions):
            msg = f"replay requested unexpected decision {request.context.decision_id}"
            raise ReplayMismatch(msg)
        record = self._decisions[self._decision_cursor]
        actual_id = request.context.decision_id
        expected_id = int(record.decision_id)
        if actual_id != expected_id:
            msg = f"decision mismatch: log has {expected_id}, replay asked for {actual_id}"
            raise ReplayMismatch(msg)
        if request.context.player != record.player:
            msg = f"decision {actual_id} belongs to different player"
            raise ReplayMismatch(msg)
        if request.context.reason != record.context:
            msg = (
                f"decision {actual_id} context changed: "
                f"{record.context!r} -> {request.context.reason!r}"
            )
            raise ReplayMismatch(msg)
        if request.context.source_skill != record.source_skill:
            msg = f"decision {actual_id} source skill changed"
            raise ReplayMismatch(msg)
        if request.context.event_id != record.event_id:
            msg = f"decision {actual_id} event parent changed"
            raise ReplayMismatch(msg)
        if view != record.view:
            msg = f"decision {actual_id} offered a different choice view"
            raise ReplayMismatch(msg)
        if not record.accepted or record.selected is None:
            msg = f"decision {actual_id} was rejected in the original run"
            raise ReplayMismatch(msg)
        self._decision_cursor += 1
        return record.selected

    def answer_chance(self, stream: str, lower: int, upper: int, purpose: str) -> int:
        if self._chance_cursor >= len(self._chances):
            msg = f"replay requested unexpected randomness from {stream!r}"
            raise ReplayMismatch(msg)
        record = self._chances[self._chance_cursor]
        if (stream, lower, upper, purpose) != (
            record.stream,
            record.lower,
            record.upper,
            record.purpose,
        ):
            msg = (
                f"chance request {record.stream!r}/{record.purpose!r}"
                f"[{record.lower}, {record.upper}] changed to {stream!r}/{purpose!r}"
                f"[{lower}, {upper}]"
            )
            raise ReplayMismatch(msg)
        self._chance_cursor += 1
        return record.result

    def verify_consumed(self) -> None:
        if self._decision_cursor != len(self._decisions):
            remaining = len(self._decisions) - self._decision_cursor
            msg = f"{remaining} recorded decisions were not replayed"
            raise ReplayMismatch(msg)
        if self._chance_cursor != len(self._chances):
            remaining = len(self._chances) - self._chance_cursor
            msg = f"{remaining} recorded chance results were not replayed"
            raise ReplayMismatch(msg)


class PlaybackChanceOracle:
    """Adapter exposing logged chance answers through the engine's protocol."""

    def __init__(self, playback: Playback) -> None:
        self._playback = playback

    def answer(self, stream: str, lower: int, upper: int, purpose: str) -> int:
        return self._playback.answer_chance(stream, lower, upper, purpose)
