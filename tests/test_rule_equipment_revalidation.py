"""Equipment use revalidates its live slot and stops at terminal closure."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.trace import EventRecord
from sgs.engine.events import GameEvent, TriggerInvocation, TriggerSource
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.identity import Victory, VictoryReason, WinningSide
from sgs.rules.standard_military.equipment import (
    BAGUA,
    EquipmentCardRules,
    EquipmentRuleViolation,
    EquipUseStatus,
)
from sgs.rules.standard_military.identity import identity_victory
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import drive, enter_play
from tests.test_rule_multi_target_death import KillTargetOnEvent
from tests.test_standard_military_identity_rules import (
    P1,
    P2,
    P4,
    REBELS,
    SILVER_LION,
    _identity_runtime,
)


class MoveCardOnCommit(TriggerSource):
    """Move one physical card away when a chosen card commitment is observed."""

    def __init__(
        self,
        *,
        source_card: CardId,
        card: CardId,
        destination: ZoneRef,
        predicate: Callable[[GameEvent], bool] | None = None,
    ) -> None:
        self.source_card = source_card
        self.card = card
        self.destination = destination
        self.predicate = predicate
        self.applied = False

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        del state
        if self.applied or timing != "card_committed":
            return ()
        if event.source_card != self.source_card:
            return ()
        if self.predicate is not None and not self.predicate(event):
            return ()

        async def handle(
            runtime: GameRuntime, event: GameEvent, player: PlayerId, instance: int | None
        ) -> None:
            del event, player, instance
            self.applied = True
            await runtime.move_cards(
                (self.card,),
                self.destination,
                reason="test equip mutation",
                actor=P1,
            )

        return (
            TriggerInvocation(
                skill=SkillId("test.equipment/revalidate"),
                player=P1,
                instance=None,
                order=(0, 0, 0),
                handler=handle,
                declaration_id="test.equipment/revalidate",
            ),
        )


def _events(recorder: MemoryRecorder) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def _silver_lion(state: GameState) -> CardId:
    return next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == SILVER_LION
    )


def _assert_no_event_after_victory(recorder: MemoryRecorder) -> None:
    events = _events(recorder)
    victory = next(event for event in events if event.timing == "identity.victory")
    assert not [event for event in events if event.seq > victory.seq]


def test_terminal_victory_during_replaced_armor_move_reports_aborted() -> None:
    runtime, _rules, recorder, ids = _identity_runtime({1: (BAGUA,)})
    state = runtime.state
    bagua = ids[1][0]
    silver = _silver_lion(state)
    state.move_cards((silver,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    runtime.change_health(P1, -4, reason="test setup")
    runtime.triggers = KillTargetOnEvent(
        lambda event: (
            event.timing == "cards_moved"
            and event.payload.get("reason") == "standard_military.equipment/replaced-armor"
        ),
        P1,
    )
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, EquipmentCardRules(runtime).use_equip(P1, bagua))

    assert outcome == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (bagua,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (silver,)
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    _assert_no_event_after_victory(recorder)
    assert state.invariant_violations() == []


def test_departure_during_replacement_move_discards_committed_equipment_without_equipping() -> None:
    runtime, _rules, _recorder, ids = _identity_runtime({4: (BAGUA,)})
    state = runtime.state
    bagua = ids[4][0]
    silver = _silver_lion(state)
    state.move_cards((silver,), ZoneRef(ZoneKind.EQUIPMENT, P4))
    runtime.triggers = KillTargetOnEvent(
        lambda event: (
            event.timing == "cards_moved"
            and event.payload.get("reason") == "standard_military.equipment/replaced-armor"
        ),
        P4,
    )
    enter_play(runtime, P4, 1)

    outcome = drive(runtime, EquipmentCardRules(runtime).use_equip(P4, bagua))

    assert outcome.status is EquipUseStatus.ABORTED_BY_DEPARTURE
    assert outcome.equipped is None and outcome.replaced == silver
    assert not state.players[P4].alive
    assert identity_victory(runtime) is None
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P4)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert bagua in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert silver in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert state.invariant_violations() == []


def test_departure_during_final_equip_move_reports_departure_not_missing_placement() -> None:
    runtime, _rules, _recorder, ids = _identity_runtime({4: (BAGUA,)})
    state = runtime.state
    bagua = ids[4][0]
    runtime.triggers = KillTargetOnEvent(
        lambda event: (
            event.timing == "cards_moved"
            and event.payload.get("reason") == "standard_military.equipment/Bagua equipped"
        ),
        P4,
    )
    enter_play(runtime, P4, 1)

    outcome = drive(runtime, EquipmentCardRules(runtime).use_equip(P4, bagua))

    assert outcome.status is EquipUseStatus.ABORTED_BY_DEPARTURE
    assert outcome.equipped is None and outcome.replaced is None
    assert not state.players[P4].alive
    assert identity_victory(runtime) is None
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P4)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (bagua,)
    assert state.invariant_violations() == []


def test_equip_revalidates_replacement_after_commit_event() -> None:
    runtime, _rules, _recorder, ids = _identity_runtime({1: (BAGUA,)})
    state = runtime.state
    bagua = ids[1][0]
    silver = _silver_lion(state)
    state.move_cards((silver,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    trigger = MoveCardOnCommit(
        source_card=bagua,
        card=silver,
        destination=ZoneRef(ZoneKind.HAND, P2),
    )
    runtime.triggers = trigger
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, EquipmentCardRules(runtime).use_equip(P1, bagua))

    assert trigger.applied
    assert outcome.status is EquipUseStatus.EQUIPPED
    assert outcome.equipped == bagua
    assert outcome.replaced is None and outcome.recovery is None
    assert state.hand(P2) == (silver,)
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == (bagua,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.invariant_violations() == []


def test_equip_rejects_card_removed_from_processing_during_commit() -> None:
    runtime, _rules, _recorder, ids = _identity_runtime({1: (BAGUA,)})
    state = runtime.state
    bagua = ids[1][0]
    trigger = MoveCardOnCommit(
        source_card=bagua,
        card=bagua,
        destination=ZoneRef(ZoneKind.HAND, P2),
    )
    runtime.triggers = trigger
    enter_play(runtime, P1, 1)

    with pytest.raises(EquipmentRuleViolation, match="no longer in processing"):
        drive(runtime, EquipmentCardRules(runtime).use_equip(P1, bagua))

    assert trigger.applied
    assert state.hand(P2) == (bagua,)
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.invariant_violations() == []


def test_terminal_victory_on_equip_commit_does_not_open_effect_or_claim_equipped() -> None:
    runtime, _rules, recorder, ids = _identity_runtime({1: (BAGUA,)})
    state = runtime.state
    bagua = ids[1][0]
    runtime.change_health(P1, -4, reason="test setup")
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "card_committed" and event.source_card == bagua,
        P1,
    )
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, EquipmentCardRules(runtime).use_equip(P1, bagua))

    assert outcome == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (bagua,)
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == ()
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    _assert_no_event_after_victory(recorder)
    assert state.invariant_violations() == []
