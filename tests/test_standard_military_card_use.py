"""Tests for unified card-use requests, permissions and shared use_card entry."""

from __future__ import annotations

import pytest

from sgs.contracts.ids import PlayerId
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.standard_military.basic import (
    SLASH,
    WINE,
    BasicRuleViolation,
    BasicUseOutcome,
    BasicUseStatus,
)
from sgs.rules.standard_military.tricks import FIRE_ATTACK
from sgs.rules.standard_military.usage import (
    UseCardRequest,
    UsePermission,
    UseWaiver,
    use_card,
)
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _mark_value, _runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)


def _permission(*waivers: UseWaiver) -> UsePermission:
    return UsePermission(frozenset(waivers))


def test_use_card_executes_fresh_slash_request_with_shared_identities() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (SLASH,), 2: ()})
    state = runtime.state
    slash = ids[1][0]
    enter_play(runtime, 1, 1)

    execution = drive(
        runtime,
        use_card(
            rules,
            UseCardRequest(
                user=P1,
                name=SLASH,
                materials=(slash,),
                targets=(P2,),
                reason="standard_military.basic/use-Slash:测试",
            ),
        ),
    )

    assert isinstance(execution.outcome, BasicUseOutcome)
    outcome = execution.outcome
    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.committed == execution.committed
    assert outcome.use == execution.use
    assert outcome.effects == execution.effects
    assert outcome.evaded is False
    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert state.players[P2].health == 3
    assert state.hand(P1) == () and state.hand(P2) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (slash,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_use_card_rejects_unregistered_card_name_before_commit() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (FIRE_ATTACK,), 2: ()})
    state = runtime.state
    fire_attack = ids[1][0]
    enter_play(runtime, 1, 1)

    with pytest.raises(BasicRuleViolation, match="no production card-use rule"):
        drive(
            runtime,
            use_card(
                rules,
                UseCardRequest(
                    user=P1,
                    name=FIRE_ATTACK,
                    materials=(fire_attack,),
                    targets=(P2,),
                    reason="standard_military.tricks/use-Fire-Attack",
                ),
            ),
        )

    assert state.hand(P1) == (fire_attack,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_play_phase_waiver_allows_off_turn_slash_and_still_charges_use_count() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (), 2: (SLASH, SLASH)}, seats=(1, 2))
    state = runtime.state
    first, second = ids[2]
    enter_play(runtime, 1, 1)

    with pytest.raises(BasicRuleViolation, match="entered play phase"):
        drive(
            runtime,
            use_card(
                rules,
                UseCardRequest(
                    user=P2,
                    name=SLASH,
                    materials=(first,),
                    targets=(P1,),
                    reason="test/off-turn",
                ),
            ),
        )
    assert state.hand(P2) == (first, second)
    assert _mark_value(state.marks, P2, "slash_used") == 0

    execution = drive(
        runtime,
        use_card(
            rules,
            UseCardRequest(
                user=P2,
                name=SLASH,
                materials=(first,),
                targets=(P1,),
                reason="test/off-turn",
                permission=_permission(UseWaiver.PLAY_PHASE),
            ),
        ),
    )

    assert isinstance(execution.outcome, BasicUseOutcome)
    assert execution.outcome.status is BasicUseStatus.DAMAGED
    assert execution.outcome.damage is not None and execution.outcome.damage.dealt == 1
    assert state.players[P1].health == 3
    assert state.hand(P2) == (second,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (first,)
    assert _mark_value(state.marks, P2, "slash_used") == 1


def test_target_range_waiver_allows_slash_outside_base_attack_range() -> None:
    runtime, rules, _recorder, ids = _runtime(
        {1: (SLASH,), 2: (), 3: (), 4: ()}, seats=(1, 2, 3, 4)
    )
    state = runtime.state
    slash = ids[1][0]
    enter_play(runtime, 1, 1)

    with pytest.raises(BasicRuleViolation, match="outside the base attack range one"):
        drive(runtime, rules.use_slash(P1, slash, P3))
    assert state.hand(P1) == (slash,)

    execution = drive(
        runtime,
        use_card(
            rules,
            UseCardRequest(
                user=P1,
                name=SLASH,
                materials=(slash,),
                targets=(P3,),
                reason="test/waived-range",
                permission=_permission(UseWaiver.TARGET_RANGE),
            ),
        ),
    )

    assert isinstance(execution.outcome, BasicUseOutcome)
    assert execution.outcome.status is BasicUseStatus.DAMAGED
    assert execution.outcome.damage is not None and execution.outcome.damage.dealt == 1
    assert state.players[P3].health == 3
    assert state.players[P2].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (slash,)


def test_use_limit_waiver_allows_extra_slash_without_incrementing_count() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (SLASH, SLASH), 2: ()})
    state = runtime.state
    first, second = ids[1]
    enter_play(runtime, 1, 1)

    first_outcome = drive(runtime, rules.use_slash(P1, first, P2))
    assert first_outcome.status is BasicUseStatus.DAMAGED
    with pytest.raises(BasicRuleViolation, match="already used a Slash this turn"):
        drive(runtime, rules.use_slash(P1, second, P2))
    assert _mark_value(state.marks, P1, "slash_used") == 1

    execution = drive(
        runtime,
        use_card(
            rules,
            UseCardRequest(
                user=P1,
                name=SLASH,
                materials=(second,),
                targets=(P2,),
                reason="test/waived-use-limit",
                permission=_permission(UseWaiver.USE_LIMIT),
            ),
        ),
    )

    assert isinstance(execution.outcome, BasicUseOutcome)
    assert execution.outcome.status is BasicUseStatus.DAMAGED
    assert execution.outcome.damage is not None and execution.outcome.damage.dealt == 1
    assert state.players[P2].health == 2
    assert state.hand(P1) == ()
    assert _mark_value(state.marks, P1, "slash_used") == 1


def test_wine_waiver_ignores_and_preserves_pending_wine_bonus() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (WINE, SLASH, SLASH), 2: ()})
    state = runtime.state
    wine, waived_slash, normal_slash = ids[1]
    enter_play(runtime, 1, 1)

    wine_outcome = drive(runtime, rules.use_wine(P1, wine))
    assert wine_outcome.status is BasicUseStatus.WINE_ARMED
    assert _mark_value(state.marks, P1, "wine_pending") == 2

    waived_execution = drive(
        runtime,
        use_card(
            rules,
            UseCardRequest(
                user=P1,
                name=SLASH,
                materials=(waived_slash,),
                targets=(P2,),
                reason="test/waived-wine",
                permission=_permission(UseWaiver.WINE, UseWaiver.USE_LIMIT),
            ),
        ),
    )
    waived = waived_execution.outcome
    assert isinstance(waived, BasicUseOutcome)
    assert waived.status is BasicUseStatus.DAMAGED
    assert waived.wine_bonus == 0
    assert waived.damage is not None and waived.damage.dealt == 1
    assert state.players[P2].health == 3
    assert _mark_value(state.marks, P1, "wine_pending") == 2
    assert _mark_value(state.marks, P1, "slash_used") == 0

    normal = drive(runtime, rules.use_slash(P1, normal_slash, P2))
    assert normal.status is BasicUseStatus.DAMAGED
    assert normal.wine_bonus == 1
    assert normal.damage is not None and normal.damage.dealt == 2
    assert state.players[P2].health == 1
    assert _mark_value(state.marks, P1, "wine_pending") == 0
    assert _mark_value(state.marks, P1, "slash_used") == 1
