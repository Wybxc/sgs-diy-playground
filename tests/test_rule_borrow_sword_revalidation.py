"""Source-grounded revalidation of 借刀杀人 after its nested nullification window."""

from __future__ import annotations

from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.engine.events import GameEvent, TriggerInvocation, TriggerSource
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.standard_military.equipment import ZHUGE_CROSSBOW
from sgs.rules.standard_military.tricks import (
    BORROW_SWORD,
    NULLIFY,
    TrickCardRules,
    TrickUseStatus,
)
from tests.helpers import drive, enter_play
from tests.test_standard_military_borrow_sword import (
    BORROW_SLASH_REASON,
    P1,
    P2,
    P3,
    BorrowResponder,
    _equip,
    _runtime,
)

P4, P5 = PlayerId(4), PlayerId(5)


class MoveCardOnNullifyCommit(TriggerSource):
    """A synthetic rule trigger that moves one card at a nullification commit."""

    def __init__(
        self,
        nullify_card: CardId,
        moved_card: CardId,
        destination: ZoneRef,
        owner: PlayerId,
        *,
        reason: str,
    ) -> None:
        self.nullify_card = nullify_card
        self.moved_card = moved_card
        self.destination = destination
        self.owner = owner
        self.reason = reason
        self.applied = False

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        del timing, state
        if (
            self.applied
            or event.timing != "card_committed"
            or event.source_card != self.nullify_card
        ):
            return ()

        async def handle(
            runtime: GameRuntime, event: GameEvent, player: PlayerId, instance: int | None
        ) -> None:
            del event, player, instance
            self.applied = True
            await runtime.move_cards(
                (self.moved_card,),
                self.destination,
                reason=self.reason,
                actor=self.owner,
            )

        return (
            TriggerInvocation(
                skill=SkillId("test.rule-borrow-sword/move-card"),
                player=self.owner,
                instance=None,
                order=(0, 0, 0),
                handler=handle,
                declaration_id="test.rule-borrow-sword/move-card",
            ),
        )


def _runtime_with_nested_counter_nullification(
    *, target_has_slash: bool
) -> tuple[
    GameRuntime,
    TrickCardRules,
    dict[int, list[CardId]],
    BorrowResponder,
    CardId,
    CardId,
    CardId,
    CardId,
    MoveCardOnNullifyCommit,
]:
    target_hand = ("杀",) if target_has_slash else ()
    runtime, rules, _recorder, ids, responder = _runtime(
        {1: (BORROW_SWORD,), 2: target_hand, 3: (), 4: (NULLIFY,), 5: (NULLIFY,)},
        seats=(1, 2, 3, 4, 5),
    )
    state = runtime.state
    borrow = ids[1][0]
    first_nullify = ids[4][0]
    counter_nullify = ids[5][0]
    weapon = _equip(state, P2, ZHUGE_CROSSBOW)
    probe = MoveCardOnNullifyCommit(
        first_nullify,
        weapon,
        ZoneRef(ZoneKind.DISCARD),
        P2,
        reason="test.nested-nullification removes borrowed-sword weapon",
    )
    runtime.triggers = probe
    # P4's nullification is itself canceled by P5's nested nullification, so
    # 借刀杀人 remains effective and enters its effect-resolution branch.
    responder.nullify_script.extend(((P4, first_nullify), (P5, counter_nullify)))
    return (
        runtime,
        rules,
        ids,
        responder,
        borrow,
        first_nullify,
        counter_nullify,
        weapon,
        probe,
    )


def test_borrow_sword_revalidates_weapon_after_nested_nullification_before_target_slash() -> None:
    (
        runtime,
        rules,
        _ids,
        responder,
        borrow,
        first_nullify,
        counter_nullify,
        weapon,
        probe,
    ) = _runtime_with_nested_counter_nullification(target_has_slash=True)
    state = runtime.state
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_borrow_sword(P1, borrow, P2, P3))

    assert probe.applied
    assert outcome.status is TrickUseStatus.UNAVAILABLE
    assert outcome.slash is None and outcome.weapon is None
    assert [(item.user, item.card, item.effective) for item in outcome.nullifications] == [
        (P4, first_nullify, False),
        (P5, counter_nullify, True),
    ]
    assert responder.asked == [
        (P4, "standard_military.tricks/nullify"),
        (P5, "standard_military.tricks/nullify"),
    ]
    assert all(reason != BORROW_SLASH_REASON for _, reason in responder.asked)
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.HAND, P1)) == ()
    assert len(state.hand(P2)) == 1 and state.cards[state.hand(P2)[0]].name == "杀"
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        weapon,
        counter_nullify,
        first_nullify,
        borrow,
    )
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_borrow_sword_skips_out_of_range_slash_but_transfers_remaining_weapon() -> None:
    runtime, rules, _recorder, ids, responder = _runtime(
        {1: (BORROW_SWORD,), 2: (), 3: (), 4: (NULLIFY,), 5: (NULLIFY,)},
        seats=(1, 2, 3, 4, 5),
    )
    state = runtime.state
    borrow = ids[1][0]
    first_nullify = ids[4][0]
    counter_nullify = ids[5][0]
    weapon = _equip(state, P2, ZHUGE_CROSSBOW)
    defensive_mount = next(
        card for card in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[card].name == "的卢"
    )
    probe = MoveCardOnNullifyCommit(
        first_nullify,
        defensive_mount,
        ZoneRef(ZoneKind.EQUIPMENT, P3),
        P3,
        reason="test.nested-nullification equips defensive mount on victim",
    )
    runtime.triggers = probe
    responder.nullify_script.extend(((P4, first_nullify), (P5, counter_nullify)))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_borrow_sword(P1, borrow, P2, P3))

    assert probe.applied
    assert outcome.status is TrickUseStatus.RESOLVED
    assert outcome.slash is None and outcome.weapon == weapon
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P3)) == (defensive_mount,)
    assert state.hand(P1) == (weapon,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        counter_nullify,
        first_nullify,
        borrow,
    )
    assert [reason for _, reason in responder.asked] == [
        "standard_military.tricks/nullify",
        "standard_military.tricks/nullify",
    ]
    assert rules.context.resolutions.stack == ()
    assert state.invariant_violations() == []


def test_borrow_sword_does_not_transfer_weapon_already_discarded_during_nullification() -> None:
    (
        runtime,
        rules,
        _ids,
        responder,
        borrow,
        first_nullify,
        counter_nullify,
        weapon,
        probe,
    ) = _runtime_with_nested_counter_nullification(target_has_slash=False)
    state = runtime.state
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_borrow_sword(P1, borrow, P2, P3))

    assert probe.applied
    assert outcome.status is TrickUseStatus.UNAVAILABLE
    assert outcome.slash is None and outcome.weapon is None
    assert state.locations[weapon] == ZoneRef(ZoneKind.DISCARD)
    assert state.cards_in(ZoneRef(ZoneKind.HAND, P1)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        weapon,
        counter_nullify,
        first_nullify,
        borrow,
    )
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert [reason for _, reason in responder.asked] == [
        "standard_military.tricks/nullify",
        "standard_military.tricks/nullify",
    ]
    assert state.invariant_violations() == []
