"""Production rule-layer tests for the central equipment-loss capability hook."""

from __future__ import annotations

import pytest

from sgs.contracts.ids import PlayerId
from sgs.contracts.trace import EventRecord, StateRecord, apply_operations
from sgs.engine.events import GameEvent
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import CardTransfer, IllegalMoveError, ZoneKind, ZoneRef
from sgs.rules.domain import CapabilityCategory, DisableCapabilities, RuleContext, RuleEffect
from sgs.rules.standard_military.capabilities import (
    equipment_loss_capabilities,
    resolve_equipment_loss,
)
from sgs.rules.standard_military.equipment import (
    EquipmentCardRules,
    EquipUseStatus,
)
from sgs.rules.standard_military.observation import build_production_observation
from sgs.rules.standard_military.tricks import TrickCardRules
from tests.helpers import drive, enter_play
from tests.test_rule_effects import EventProbe
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime
from tests.test_standard_military_identity_rules import DUEL, P4, _identity_runtime

P1, P2 = PlayerId(1), PlayerId(2)
BAGUA = "八卦阵"
SILVER_LION = "白银狮子"


def test_silver_lion_loss_recovery_is_registered_as_capability() -> None:
    capabilities = equipment_loss_capabilities(SILVER_LION)

    assert [capability.name for capability in capabilities] == [SILVER_LION]
    assert equipment_loss_capabilities("八卦阵") == ()
    assert callable(resolve_equipment_loss)


def test_equipment_replacement_runs_silver_lion_capability_once() -> None:
    runtime, _basic, _recorder, ids = _basic_runtime({1: (SILVER_LION, BAGUA, "桃")}, seats=(1, 2))
    rules = EquipmentCardRules(runtime)
    lion, bagua, _peach = ids[1]
    state = runtime.state
    state.players[P1].health = 2
    enter_play(runtime, 1, 1)
    assert drive(runtime, rules.use_equip(P1, lion)).status is EquipUseStatus.EQUIPPED

    outcome = drive(runtime, rules.use_equip(P1, bagua))

    assert outcome.status is EquipUseStatus.EQUIPPED
    assert outcome.replaced == lion
    assert outcome.recovery is not None
    assert (outcome.recovery.requested, outcome.recovery.recovered) == (1, 1)
    assert state.players[P1].health == 3
    assert runtime.state.invariant_violations() == []


LION_MARK = (P1, "standard_military.equipment/白银狮子", "憩")
DISCARD = ZoneRef(ZoneKind.DISCARD)
ARMOR_ZONE = ZoneRef(ZoneKind.EQUIPMENT, P1)


@pytest.mark.parametrize("disabled_before", [False, True])
@pytest.mark.parametrize("typed_move", [False, True])
def test_loss_validity_is_bound_before_nested_armor_change(
    disabled_before: bool, typed_move: bool
) -> None:
    pending: RuleEffect | None = None
    observed = []

    def disable(context: RuleContext):
        return context.apply_rule_effect(
            source="test.loss/disable",
            subject=P1,
            modifier=DisableCapabilities(CapabilityCategory.ARMOR),
        )

    async def toggle(
        runtime: GameRuntime, event: GameEvent, player: PlayerId, instance: int | None
    ) -> None:
        context = RuleContext.wrap(runtime)
        observed.append((runtime.state.players[P1].health, runtime.state.marks.get(LION_MARK, 0)))
        if pending is not None:
            await context.revoke_rule_effect(pending)
        else:
            await disable(context)

    runtime, rules, log, ids = _basic_runtime(
        {1: (SILVER_LION,)},
        triggers=EventProbe(
            lambda event: event.timing == "cards_moved" and event.summary == "armor departure",
            toggle,
        ),
    )
    (lion,) = ids[1]
    state = runtime.state
    state.move_cards((lion,), ARMOR_ZONE)
    state.players[P1].health = 2
    if disabled_before:
        pending = drive(runtime, disable(rules.context))
    start = len(log.records)
    replay = state.snapshot()
    move = rules._move_cards if typed_move else runtime.move_cards
    result = drive(runtime, move((lion,), DISCARD, reason="armor departure"))
    assert observed == [(2, int(not disabled_before))]
    assert rules.context.capability_disabled(P1, CapabilityCategory.ARMOR) != disabled_before
    assert state.players[P1].health == (2 if disabled_before else 3)
    if typed_move:
        assert [outcome.recovered for outcome in result] == ([] if disabled_before else [1])

    marks_seen = []
    for item in log.ordered()[start:]:
        if isinstance(item, StateRecord):
            apply_operations(replay, item.operations)
            if item.reason == "set mark 憩":
                assert replay["zones"]["equipment:1"] == [lion]
                assert replay["marks"] == [[*LION_MARK, 1]]
                marks_seen.append(item.seq)
        if isinstance(item, EventRecord) and item.timing == "cards_moved":
            (leg,) = item.payload["moves"]
            if disabled_before:
                assert "loss_marks" not in leg
            else:
                assert leg["loss_marks"] == [{"namespace": LION_MARK[1], "name": "憩", "order": 2}]
    assert len(marks_seen) == int(not disabled_before)
    assert replay == state.snapshot()


def test_mark_count_is_never_used_as_the_pending_recovery_count() -> None:
    runtime, rules, _log, ids = _basic_runtime({1: (SILVER_LION,)})
    (lion,) = ids[1]
    state = runtime.state
    state.move_cards((lion,), ARMOR_ZONE)
    state.players[P1].health = state.players[P1].max_health
    assert drive(runtime, rules._move_cards((lion,), DISCARD, reason="full")) == ()
    assert state.marks[LION_MARK] == 1
    state.players[P1].health = 1
    drive(runtime, runtime.move_cards((lion,), ARMOR_ZONE, reason="reacquire"))
    (outcome,) = drive(runtime, rules._move_cards((lion,), DISCARD, reason="wounded"))
    assert outcome.recovered == 1 and state.players[P1].health == 2
    assert state.marks[LION_MARK] == 2
    state.marks[(P1, LION_MARK[1], "internal")] = 9
    public = build_production_observation(runtime, P2).players[0].public_marks
    assert [(mark.namespace, mark.name, mark.value) for mark in public] == [(*LION_MARK[1:], 2)]
    assert not state.invariant_violations()


def test_rejected_transfer_and_dead_wearer_do_not_schedule_lion_recovery() -> None:
    runtime, _, log, ids = _basic_runtime({1: (SILVER_LION,)})
    (lion,) = ids[1]
    state = runtime.state
    state.move_cards((lion,), ARMOR_ZONE)
    before = state.snapshot()
    start = len(log.records)
    with pytest.raises(IllegalMoveError, match="twice"):
        drive(
            runtime,
            runtime.move_cards(
                (lion,),
                DISCARD,
                reason="rejected",
                simultaneous=(CardTransfer((lion,), ZoneRef(ZoneKind.HAND, P2)),),
            ),
        )
    assert state.snapshot() == before and len(log.records) == start
    state.players[P1].alive = False
    state.players[P1].health = 0
    drive(runtime, runtime.move_cards((lion,), DISCARD, reason="departed"))
    assert LION_MARK not in state.marks and state.players[P1].health == 0


def test_identity_departure_clears_existing_mark_without_starting_another_lion_delay() -> None:
    runtime, _, log, ids = _identity_runtime({1: (DUEL,), 4: (SILVER_LION,)})
    (duel,), (lion,) = ids[1], ids[4]
    state = runtime.state
    slot = ZoneRef(ZoneKind.EQUIPMENT, P4)
    key = (P4, *LION_MARK[1:])
    state.move_cards((lion,), slot)
    drive(runtime, runtime.move_cards((lion,), ZoneRef(ZoneKind.HAND, P4), reason="return"))
    assert state.marks[key] == 1
    drive(runtime, runtime.move_cards((lion,), slot, reason="reacquire"))
    runtime.change_health(P4, -3, reason="test setup")
    enter_play(runtime, 1, 1)
    drive(runtime, TrickCardRules(runtime).use_duel(P1, duel, P4))
    assert not state.players[P4].alive and state.players[P4].health == 0
    assert state.marks.get(key, 0) == 0 and state.location_of(lion) == DISCARD
    assert (
        sum(isinstance(item, StateRecord) and item.reason == "set mark 憩" for item in log.records)
        == 1
    )
    assert not state.invariant_violations()
