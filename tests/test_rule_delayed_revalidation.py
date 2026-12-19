"""Delayed-trick placement revalidates its target after commitment."""

from __future__ import annotations

from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.trace import EventRecord
from sgs.engine.events import GameEvent, TriggerInvocation, TriggerSource
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import RuleViolation
from sgs.rules.standard_military.delayed import (
    INDULGENCE,
    DelayedTrickUseStatus,
)
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
COMMIT_REASON = "standard_military.delayed/use-Indulgence"


class AddDuplicateDelayedTrickOnCommit(TriggerSource):
    """Place a second same-name delayed trick in the target zone at commit time."""

    def __init__(self, *, committed_card: CardId, added_card: CardId, target: PlayerId) -> None:
        self.committed_card = committed_card
        self.added_card = added_card
        self.target = target
        self.applied = False

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        del state
        if self.applied or timing != "card_committed" or event.source_card != self.committed_card:
            return ()

        async def handle(
            runtime: GameRuntime, event: GameEvent, player: PlayerId, instance: int | None
        ) -> None:
            del event, player, instance
            self.applied = True
            await runtime.move_cards(
                (self.added_card,),
                ZoneRef(ZoneKind.JUDGE, self.target),
                reason="test add duplicate delayed trick",
                actor=PlayerId(1),
            )

        return (
            TriggerInvocation(
                skill=SkillId("test.delayed/revalidate"),
                player=P1,
                instance=None,
                order=(0, 0, 0),
                handler=handle,
                declaration_id="test.delayed/revalidate",
            ),
        )


def _events(recorder: MemoryRecorder) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def test_indulgence_occupied_during_commit_settles_to_discard_instead_of_duplicating() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (INDULGENCE,), 2: (), 3: ()},
        seats=(1, 2, 3),
    )
    state = runtime.state
    first = ids[1][0]
    second = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == INDULGENCE
    )
    trigger = AddDuplicateDelayedTrickOnCommit(
        committed_card=first,
        added_card=second,
        target=P2,
    )
    runtime.triggers = trigger
    enter_play(runtime, P1, 1)

    execution = drive(
        runtime,
        use_card(
            rules,
            UseCardRequest(
                user=P1,
                name=INDULGENCE,
                materials=(first,),
                targets=(P2,),
                reason=COMMIT_REASON,
            ),
        ),
    )
    outcome = execution.outcome

    assert trigger.applied
    assert outcome.status is DelayedTrickUseStatus.UNAVAILABLE
    assert outcome.destination is None
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P2)) == (second,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (first,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []
    timings = [event.timing for event in _events(recorder)]
    assert timings.count("cards_moved") == 3
    assert "judgment" not in timings


def test_delayed_trick_duplicate_in_target_judge_zone_rejected_before_commit() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (INDULGENCE,), 2: (), 3: ()},
        seats=(1, 2, 3),
    )
    state = runtime.state
    first = ids[1][0]
    second = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == INDULGENCE
    )
    state.move_cards((second,), ZoneRef(ZoneKind.JUDGE, P2))
    enter_play(runtime, P1, 1)
    before = state.snapshot()
    records_before = len(recorder.records)

    try:
        drive(
            runtime,
            use_card(
                rules,
                UseCardRequest(
                    user=P1,
                    name=INDULGENCE,
                    materials=(first,),
                    targets=(P2,),
                    reason=COMMIT_REASON,
                ),
            ),
        )
    except RuleViolation as error:
        assert "already has" in str(error)
    else:
        raise AssertionError("duplicate delayed trick should be rejected before commit")

    assert state.snapshot() == before
    assert len(recorder.records) == records_before
