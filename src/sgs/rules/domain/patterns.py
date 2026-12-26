"""Typed, read-only trigger patterns over engine windows.

An ``EventPattern`` turns one engine timing plus an optional owner-relative
predicate into trigger *eligibility*. ``RuleBook.collect`` evaluates it while
opening a window, before any opportunity or started record is written. A false
predicate therefore removes the opportunity itself; checking the same condition
inside a handler can only return after that opportunity has been recorded.

The first catalog covers the two typed damage windows. The after predicate sees
the immutable ``Damage`` fact; the before predicate sees the initial immutable
``DamageProposal`` snapshot. It never receives the mutable ``DamageEditor``.
Predicates are synchronous trusted rule code and run against a grant-bound
``ReadOnlySkillContext``: they can read current state through ``BoundPlayer``
but cannot decide, mutate, or call an Action.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace

from sgs.contracts.ids import PlayerId, SkillId
from sgs.engine.events import GameEvent
from sgs.engine.state import GameState

from .carduse import CARD_USE_OPENED_EVENT, CardUseOpened
from .damage import Damage, DamageProposal, DamageTiming, live_damage_snapshot
from .deduction import DeductionTiming, DeductionWindow
from .dying import (
    DEATH_AFTER_EVENT,
    DEATH_BEFORE_LEAVE_EVENT,
    DEATH_TIME_EVENT,
    DYING_AFTER_ENTER_EVENT,
    DYING_ENTER_EVENT,
    DYING_RESPONSE_EVENT,
    DYING_SETTLED_EVENT,
)
from .judgment import (
    JUDGMENT_BEFORE_RESULT_EVENT,
    JUDGMENT_EVENT,
    Judgment,
    JudgmentProposal,
)
from .player import BoundPlayer, PlayerRef
from .skill import ReadOnlySkillContext
from .vitality import HEALTH_CHANGED_EVENT, HealthChange


@dataclass(frozen=True, slots=True)
class EventPattern[T]:
    """Engine timing plus a pure read-only qualification predicate for its owner.

    Construct reusable patterns from the typed catalog (``DAMAGE_BEFORE`` or
    ``DAMAGE_AFTER``) and narrow them with :meth:`where`. Predicates compose by
    logical AND into a new value; the base pattern is not modified.
    """

    timing: str
    _decode: Callable[[GameEvent], T] = field(repr=False, compare=False)
    _predicate: Callable[[BoundPlayer, T], bool] | None = field(
        default=None, repr=False, compare=False
    )
    _activation_limit: Callable[[BoundPlayer, T], int] | None = field(
        default=None, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        if not isinstance(self.timing, str) or not self.timing.strip():
            raise ValueError("EventPattern timing must be a non-empty string")
        if not callable(self._decode):
            raise ValueError("EventPattern needs an event decoder")
        if self._predicate is not None and not callable(self._predicate):
            raise ValueError("EventPattern predicate must be callable")
        if self._activation_limit is not None and not callable(self._activation_limit):
            raise ValueError("EventPattern activation limit must be callable")

    def decode(self, event: GameEvent) -> T:
        """Read the same domain fact for predicates and bound handlers."""

        if event.timing != self.timing:
            msg = f"pattern for {self.timing!r} cannot inspect {event.timing!r}"
            raise ValueError(msg)
        return self._decode(event)

    def where(self, predicate: Callable[[BoundPlayer, T], bool]) -> EventPattern[T]:
        """Return a narrowed pattern without changing this value or its timing."""

        if not callable(predicate):
            msg = "EventPattern.where needs a callable predicate"
            raise ValueError(msg)
        previous = self._predicate
        if previous is None:
            return replace(self, _predicate=predicate)

        def both(owner: BoundPlayer, event: T) -> bool:
            return bool(previous(owner, event)) and bool(predicate(owner, event))

        return replace(self, _predicate=both)

    def up_to(self, count: Callable[[BoundPlayer, T], int]) -> EventPattern[T]:
        """Allow up to ``count(owner, event)`` opportunities for this event.

        The count is evaluated from the same read-only owner binding and typed
        event as :meth:`where`. Zero suppresses the opportunity entirely. If
        multiple limits are composed, the smallest upper bound applies.
        """

        if not callable(count):
            msg = "up_to needs a callable activation limit"
            raise ValueError(msg)
        previous = self._activation_limit
        if previous is None:
            return replace(self, _activation_limit=count)

        def minimum(owner: BoundPlayer, event: T) -> int:
            return min(int(previous(owner, event)), int(count(owner, event)))

        return replace(self, _activation_limit=minimum)

    def activation_count(
        self,
        state: GameState,
        *,
        owner: PlayerId,
        skill: SkillId,
        instance: int,
        event: GameEvent,
        runtime: object | None = None,
    ) -> int:
        """Evaluate eligibility and the positive per-event opportunity cap."""

        if event.timing != self.timing:
            msg = f"pattern for {self.timing!r} cannot inspect {event.timing!r}"
            raise ValueError(msg)
        binding = ReadOnlySkillContext(
            state,
            owner=owner,
            skill=skill,
            instance=instance,
            runtime=runtime,
        )
        if not binding.open:
            return 0
        typed = self.decode(event)
        if isinstance(typed, (Damage, DamageProposal)):
            typed = live_damage_snapshot(state, typed)
        owner_view = BoundPlayer(PlayerRef(owner), binding)
        if self._predicate is not None and not bool(self._predicate(owner_view, typed)):
            return 0
        if self._activation_limit is None:
            return 1
        value = self._activation_limit(owner_view, typed)
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            msg = f"activation limit for {self.timing!r} must be a non-negative integer"
            raise ValueError(msg)
        return value

    def matches(
        self,
        state: GameState,
        *,
        owner: PlayerId,
        skill: SkillId,
        instance: int,
        event: GameEvent,
        runtime: object | None = None,
    ) -> bool:
        """Evaluate eligibility for one granted skill before allocating a chance.

        No predicate means every event at this timing matches. A predicate that
        raises is not treated as ``False``: the error propagates to the event's
        failed-dispatch path. Revoked grants never match and their read binding
        is closed.
        """

        return (
            self.activation_count(
                state,
                owner=owner,
                skill=skill,
                instance=instance,
                event=event,
                runtime=runtime,
            )
            > 0
        )


def _decode_before(event: GameEvent) -> DamageProposal:
    return DamageProposal.from_payload(event.payload)


def _decode_after(event: GameEvent) -> Damage:
    return Damage.from_event(event)


def _decode_event(event: GameEvent) -> GameEvent:
    return event


def deduction_window(timing: DeductionTiming) -> EventPattern[DeductionWindow]:
    """A typed observation of direct loss or of a shared HP deduction stage."""
    if not isinstance(timing, DeductionTiming):
        raise TypeError("deduction_window requires a DeductionTiming")
    return EventPattern(timing.value, DeductionWindow.from_event)


def _decode_health_change(event: GameEvent) -> HealthChange:
    return HealthChange.from_event(event)


def _decode_judgment_proposal(event: GameEvent) -> JudgmentProposal:
    return JudgmentProposal.from_payload(event.payload)


def _decode_judgment(event: GameEvent) -> Judgment:
    return Judgment.from_event(event)


def _decode_card_use_opened(event: GameEvent) -> CardUseOpened:
    return CardUseOpened.from_payload(event.payload)


# Qualify the opening damage.before window from its initial immutable proposal.
DAMAGE_BEFORE: EventPattern[DamageProposal] = EventPattern(
    DamageTiming.BEFORE.value, _decode_before
)
# The numbered damage-event windows: settlement-before (slots 1-2),
# settlement-start (1-3), caused (1-2) and received (1-3). Their payloads
# carry the current immutable proposal plus ``stage`` and ``slot``.
DAMAGE_SETTLEMENT_BEFORE: EventPattern[DamageProposal] = EventPattern(
    DamageTiming.SETTLEMENT_BEFORE.value, _decode_before
)
DAMAGE_SETTLEMENT_START: EventPattern[DamageProposal] = EventPattern(
    DamageTiming.SETTLEMENT_START.value, _decode_before
)
DAMAGE_CAUSED: EventPattern[DamageProposal] = EventPattern(
    DamageTiming.CAUSED.value, _decode_before
)
DAMAGE_RECEIVED: EventPattern[DamageProposal] = EventPattern(
    DamageTiming.RECEIVED.value, _decode_before
)
# Qualify the final damage.after window from its immutable damage fact.
DAMAGE_AFTER: EventPattern[Damage] = EventPattern(DamageTiming.AFTER.value, _decode_after)
# Source-side after window and post-settlement chain-trigger timing.
DAMAGE_CAUSED_AFTER: EventPattern[Damage] = EventPattern(
    DamageTiming.CAUSED_AFTER.value, _decode_after
)
DAMAGE_SETTLED: EventPattern[Damage] = EventPattern(DamageTiming.SETTLED.value, _decode_after)
GENERAL_TURNED_OVER_EVENT = "general.turned_over"
GENERAL_TURNED_OVER: EventPattern[GameEvent] = EventPattern(
    GENERAL_TURNED_OVER_EVENT, _decode_event
)
# Phase lifecycle windows carry the public phase event itself for predicates.
PHASE_BEFORE_START: EventPattern[GameEvent] = EventPattern("phase.before_start", _decode_event)
PHASE_START: EventPattern[GameEvent] = EventPattern("phase.start", _decode_event)
PHASE_END: EventPattern[GameEvent] = EventPattern("phase.end", _decode_event)
# Draw-phase sub-timings: 摸牌阶段开始时❷ and the 摸牌阶段 body before drawing.
DRAW_PHASE_START_SECOND_EVENT = "phase.draw_start.secondary"
DRAW_PHASE_START_SECOND: EventPattern[GameEvent] = EventPattern(
    DRAW_PHASE_START_SECOND_EVENT, _decode_event
)
DRAW_PHASE_BODY_EVENT = "phase.draw_body"
DRAW_PHASE_BODY: EventPattern[GameEvent] = EventPattern(DRAW_PHASE_BODY_EVENT, _decode_event)
# Identity-mode turn boundary sub-windows. The payload carries ``slot`` 1..9
# for ``turn.after_start`` and 1..7 for ``turn.before_end``.
TURN_AFTER_START_EVENT = "turn.after_start"
TURN_AFTER_START: EventPattern[GameEvent] = EventPattern(TURN_AFTER_START_EVENT, _decode_event)
TURN_AFTER_START_SLOTS = tuple(range(1, 10))
TURN_BEFORE_END_EVENT = "turn.before_end"
TURN_BEFORE_END: EventPattern[GameEvent] = EventPattern(TURN_BEFORE_END_EVENT, _decode_event)
TURN_BEFORE_END_SLOTS = tuple(range(1, 8))
# The final public boundary after a character's turn has finished (including a
# nonterminal departed current character's turn-end window).
TURN_END: EventPattern[GameEvent] = EventPattern("turn.end", _decode_event)
# The deceased character's own skills and living triggers may participate in
# the two death-process windows before leave-field cleanup.
DEATH_TIME: EventPattern[GameEvent] = EventPattern(DEATH_TIME_EVENT, _decode_event)
DEATH_BEFORE_LEAVE: EventPattern[GameEvent] = EventPattern(DEATH_BEFORE_LEAVE_EVENT, _decode_event)
# ``death`` is the established public timing string for the post-cleanup
# death-after window; retained for trace compatibility.
DEATH_AFTER: EventPattern[GameEvent] = EventPattern(DEATH_AFTER_EVENT, _decode_event)
# Dying-flow windows: enter, after-enter, each still-dying response window and
# the post-settlement timing after any rescue or completed death flow.
DYING_ENTER: EventPattern[GameEvent] = EventPattern(DYING_ENTER_EVENT, _decode_event)
DYING_AFTER_ENTER: EventPattern[GameEvent] = EventPattern(DYING_AFTER_ENTER_EVENT, _decode_event)
DYING_RESPONSE: EventPattern[GameEvent] = EventPattern(DYING_RESPONSE_EVENT, _decode_event)
DYING_SETTLED: EventPattern[GameEvent] = EventPattern(DYING_SETTLED_EVENT, _decode_event)
# One committed atomic change to current health and/or maximum health.
HEALTH_CHANGED: EventPattern[HealthChange] = EventPattern(
    HEALTH_CHANGED_EVENT, _decode_health_change
)
CARD_TARGET_SPECIFIED_EVENT = "card.target_specified"
# The user has specified one final entry, after transfers and before any target-after windows.
CARD_TARGET_SPECIFIED: EventPattern[GameEvent] = EventPattern(
    CARD_TARGET_SPECIFIED_EVENT, _decode_event
)
CARD_TARGET_EVENT = "card.target"
# The recipient has become a target (成为目标后).
CARD_TARGET: EventPattern[GameEvent] = EventPattern(CARD_TARGET_EVENT, _decode_event)
CARD_TARGET_BECOMING_EVENT = "card.target_becoming"
# One target entry has just become a target, before target-after windows.
CARD_TARGET_BECOMING: EventPattern[GameEvent] = EventPattern(
    CARD_TARGET_BECOMING_EVENT, _decode_event
)
CARD_TARGET_TRANSFERRED_EVENT = "card.target_transferred"
# Declaration is complete. History and payment are fixed, but the effective
# face can still change before the opened-use and target windows.
CARD_USE_DECLARED_EVENT = "card_use.declared"
CARD_USE_DECLARED: EventPattern[CardUseOpened] = EventPattern(
    CARD_USE_DECLARED_EVENT, _decode_card_use_opened
)
# One committed formal card use opened its settlement frame before its effects.
CARD_USE_OPENED: EventPattern[CardUseOpened] = EventPattern(
    CARD_USE_OPENED_EVENT, _decode_card_use_opened
)
# One revealed judgment card is open to lawful replacement before result determination.
JUDGMENT_BEFORE_RESULT: EventPattern[JudgmentProposal] = EventPattern(
    JUDGMENT_BEFORE_RESULT_EVENT, _decode_judgment_proposal
)
# The determined judgment result, after any replacement and before final disposal.
JUDGMENT_RESULT: EventPattern[Judgment] = EventPattern(JUDGMENT_EVENT, _decode_judgment)
# One completed atomic card move fact, with all physical moves in its payload.
CARDS_MOVED: EventPattern[GameEvent] = EventPattern("cards_moved", _decode_event)
# The per-target settlement of one committed Slash use has reached a terminal
# outcome (including armor invalidation and ordinary settlement).
SLASH_TARGET_EFFECT_SETTLED = "slash.target_effect_settled"

__all__ = [
    "CARDS_MOVED",
    "CARD_TARGET",
    "CARD_TARGET_BECOMING",
    "CARD_TARGET_BECOMING_EVENT",
    "CARD_TARGET_EVENT",
    "CARD_TARGET_SPECIFIED",
    "CARD_TARGET_SPECIFIED_EVENT",
    "CARD_TARGET_TRANSFERRED_EVENT",
    "CARD_USE_DECLARED",
    "CARD_USE_DECLARED_EVENT",
    "CARD_USE_OPENED",
    "DAMAGE_AFTER",
    "DAMAGE_BEFORE",
    "DAMAGE_CAUSED",
    "DAMAGE_CAUSED_AFTER",
    "DAMAGE_RECEIVED",
    "DAMAGE_SETTLED",
    "DAMAGE_SETTLEMENT_BEFORE",
    "DAMAGE_SETTLEMENT_START",
    "DEATH_AFTER",
    "DEATH_BEFORE_LEAVE",
    "DEATH_TIME",
    "DRAW_PHASE_BODY",
    "DRAW_PHASE_BODY_EVENT",
    "DRAW_PHASE_START_SECOND",
    "DRAW_PHASE_START_SECOND_EVENT",
    "DYING_AFTER_ENTER",
    "DYING_AFTER_ENTER_EVENT",
    "DYING_ENTER",
    "DYING_ENTER_EVENT",
    "DYING_RESPONSE",
    "DYING_RESPONSE_EVENT",
    "DYING_SETTLED",
    "DYING_SETTLED_EVENT",
    "GENERAL_TURNED_OVER",
    "GENERAL_TURNED_OVER_EVENT",
    "HEALTH_CHANGED",
    "JUDGMENT_BEFORE_RESULT",
    "JUDGMENT_RESULT",
    "PHASE_BEFORE_START",
    "PHASE_END",
    "PHASE_START",
    "SLASH_TARGET_EFFECT_SETTLED",
    "TURN_AFTER_START",
    "TURN_AFTER_START_EVENT",
    "TURN_AFTER_START_SLOTS",
    "TURN_BEFORE_END",
    "TURN_BEFORE_END_EVENT",
    "TURN_BEFORE_END_SLOTS",
    "TURN_END",
    "EventPattern",
    "deduction_window",
]
