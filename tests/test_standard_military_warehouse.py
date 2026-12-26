"""Warehouse ownership, activation, exchange and the loss windows on real moves."""

from __future__ import annotations

from dataclasses import replace

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, StateRecord, apply_operations
from sgs.engine.events import GameEvent
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import CardTransfer, IllegalMoveError, ZoneKind, ZoneRef
from sgs.rules.domain import CapabilityCategory, DisableCapabilities, RuleViolation
from sgs.rules.standard_military.actions import (
    describe_play_action_view,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.capabilities import WOODEN_OX
from sgs.rules.standard_military.equipment import EquipmentCardRules, EquipUseStatus
from sgs.rules.standard_military.observation import build_production_observation
from sgs.rules.standard_military.play import ClosedPlayRules
from sgs.rules.standard_military.tricks import TrickCardRules
from sgs.rules.standard_military.warehouse import (
    STORAGE,
    STORE_REASON,
    TRANSFER_REASON,
    StoreCard,
    stored_cards,
)
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_rule_effects import EventProbe
from tests.test_standard_military_basic_rules import _runtime
from tests.test_standard_military_identity_rules import DUEL, P1, P2, P4, _identity_runtime

OX = WOODEN_OX
SLOT = ZoneRef(ZoneKind.EQUIPMENT, P1)
OTHER = ZoneRef(ZoneKind.EQUIPMENT, P2)
DISCARD = ZoneRef(ZoneKind.DISCARD)
PROCESSING = ZoneRef(ZoneKind.PROCESSING)
OX_MARK = (P1, "standard_military.equipment/木牛流马", "覆")


def _offers(rules: ClosedPlayRules, player: PlayerId = P1) -> tuple[StoreCard, ...]:
    return tuple(
        action
        for action in generate_play_actions(rules, player).actions
        if isinstance(action, StoreCard)
    )


def _store(rules: ClosedPlayRules, payment: CardId, player: PlayerId = P1) -> None:
    (offer,) = (action for action in _offers(rules, player) if action.material == payment)
    drive(rules.runtime, execute_play_action(rules, player, offer))


def test_payment_consumes_one_equipment_entry_in_one_concrete_phase() -> None:
    runtime, rules, log, ids = _runtime({1: (OX, "杀", "闪", "桃")})
    ox, slash, evade, peach = ids[1]
    state = runtime.state
    runtime.observer = build_production_observation
    enter_play(runtime)
    before = state.snapshot()
    assert not _offers(rules)
    result = drive(runtime, EquipmentCardRules(runtime).use_equip(P1, ox))
    assert result.status is EquipUseStatus.EQUIPPED and result.equipped == ox
    a, b, c = _offers(rules)
    assert [action.material for action in (a, b, c)] == [slash, evade, peach]
    view = describe_play_action_view(rules, a)
    assert view.kind == "store_card" and view.get("equipment") == ox
    assert view.get("phase_instance") == runtime.phase_instance
    assert view.get("instance") == state.equipment_instances[ox]
    drive(runtime, execute_play_action(rules, P1, a))
    assert _offers(rules) == ()
    assert state.equipment_charges == {a.charge}
    assert state.hand(P1) == (evade, peach) and state.stored_under(ox) == (slash,)
    assert state.location_of(slash) == STORAGE and STORAGE.owner is None
    assert stored_cards(runtime, P1) == (slash,) and stored_cards(runtime, P2) == ()
    own = build_production_observation(runtime, P1).players[0]
    other = build_production_observation(runtime, P2).players[0]
    assert own.hand_count == other.hand_count == 2
    assert own.storage[0].cards and own.storage[0].cards[0].id == slash
    assert other.storage[0].count == 1 and other.storage[0].cards is None
    phase = runtime.phase_instance
    enter_play(runtime)
    assert runtime.phase_instance != phase and not state.equipment_charges
    assert [o.material for o in _offers(rules)] == [evade, peach]
    snapshot = state.snapshot()
    for stale in (b, replace(_offers(rules)[0], material=slash)):
        with pytest.raises(RuleViolation, match="storage"):
            drive(runtime, execute_play_action(rules, P1, stale))
        assert state.snapshot() == snapshot
    _store(rules, evade)
    assert state.stored_under(ox) == (slash, evade)
    assert not state.invariant_violations()
    seen = 0
    for record in log.ordered():
        if isinstance(record, StateRecord):
            apply_operations(before, record.operations)
            if record.reason == STORE_REASON:
                seen += 1
                assert len(before["containers"]) == seen
                assert len(before["equipment_charges"]) == 1
        if isinstance(record, DecisionRecord) and record.context == TRANSFER_REASON:
            assert [
                option.action.get("targets") for option in record.view.options if option.action
            ] == [[], [2]]
    assert seen == 2 and before == state.snapshot()


def _pass_ox(o: Observation, request: DecisionRequest, choice: ChoiceView) -> Selection:
    assert request.context.reason == TRANSFER_REASON
    assert o.players[0].storage[0].count == 1
    return pick(choice.options[1].handle)


@pytest.mark.parametrize("second_equipment", [False, True])
def test_transfer_then_exchange_through_processing_renews_quota_and_seals_storage(
    second_equipment: bool,
) -> None:
    runtime, rules, log, ids = _runtime(
        {1: (OX, "闪", "杀", *(("藤甲",) if second_equipment else ()))},
        policies={P1: ScriptedPolicy(_pass_ox)},
    )
    state = runtime.state
    runtime.observer = build_production_observation
    ox, evade, slash, *armor = ids[1]
    state.move_cards((ox, *armor), SLOT)
    enter_play(runtime)
    a, b = _offers(rules)
    drive(runtime, execute_play_action(rules, P1, a))
    assert state.location_of(ox) == OTHER and not state.equipment_charges
    assert not stored_cards(runtime, P1) and stored_cards(runtime, P2) == (evade,)
    assert build_production_observation(runtime, P1).players[1].storage[0].cards is None
    assert build_production_observation(runtime, P2).players[1].storage[0].cards
    assert not _offers(rules)
    observed = []

    async def probe(
        runtime: GameRuntime, event: GameEvent, player: PlayerId, instance: int | None
    ) -> None:
        assert state.location_of(ox) == PROCESSING
        for who in (P1, P2):
            assert not stored_cards(runtime, who)
            assert all(
                not member.storage for member in build_production_observation(runtime, who).players
            )
        observed.append(state.stored_under(ox))

    runtime.triggers = EventProbe(
        lambda event: event.summary == "equipment exchange staging", probe
    )
    drive(runtime, EquipmentCardRules(runtime).exchange_equipment(P1, P2))
    assert observed == [(evade,)]
    movements = [
        record
        for record in log.ordered()
        if isinstance(record, EventRecord) and record.summary.startswith("equipment exchange")
    ]
    assert len(movements) == 2
    assert all(len(event.payload["moves"]) == 1 + len(armor) for event in movements)
    assert all(move["exchange"] for event in movements for move in event.payload["moves"])
    assert state.cards_in(OTHER) == tuple(armor) and state.cards_in(SLOT) == (ox,)
    assert stored_cards(runtime, P1) == (evade,) and stored_cards(runtime, P2) == ()
    assert OX_MARK not in state.marks
    (fresh,) = _offers(rules)
    assert fresh.material == slash and fresh.charge.phase == b.charge.phase
    assert fresh.charge.instance != b.charge.instance
    with pytest.raises(RuleViolation, match="storage"):
        drive(runtime, execute_play_action(rules, P1, b))
    assert not state.invariant_violations()


def test_empty_hand_and_disabled_equipment_cannot_supply_a_storage_cost() -> None:
    runtime, rules, _, ids = _runtime({1: (OX, "杀")})
    ox, slash = ids[1]
    state = runtime.state
    state.move_cards((ox,), SLOT)
    enter_play(runtime)
    disabled = drive(
        runtime,
        rules.context.apply_rule_effect(
            subject=P1,
            source="test.storage",
            modifier=DisableCapabilities(CapabilityCategory.TREASURE),
        ),
    )
    assert not _offers(rules)
    drive(runtime, rules.context.revoke_rule_effect(disabled))
    _store(rules, slash)
    enter_play(runtime)
    assert not state.hand(P1) and not _offers(rules)
    assert state.location_of(ox) == SLOT
    disabled = drive(
        runtime,
        rules.context.apply_rule_effect(
            subject=P1,
            source="test.storage",
            modifier=DisableCapabilities(CapabilityCategory.TREASURE),
        ),
    )
    assert not stored_cards(runtime, P1)
    assert build_production_observation(runtime, P1).players[0].storage[0].cards is None
    drive(runtime, rules.context.revoke_rule_effect(disabled))
    assert stored_cards(runtime, P1) == (slash,)


@pytest.mark.parametrize("typed_move", [False, True])
def test_early_storage_loss_discards_only_remaining_cards_before_regular_loss(
    typed_move: bool,
) -> None:
    runtime, rules, log, ids = _runtime({1: (OX, "白银狮子", "杀", "闪", "桃")})
    state = runtime.state
    ox, lion, slash, evade, peach = ids[1]
    state.move_cards((ox, lion), SLOT)
    state.players[P1].health = 2
    enter_play(runtime)
    _store(rules, slash)
    enter_play(runtime)
    _store(rules, evade)
    enter_play(runtime)
    _store(rules, peach)
    assert state.stored_under(ox) == (slash, evade, peach)
    before = state.snapshot()
    start = len(log.records)
    observations = []

    async def probe(
        runtime: GameRuntime, event: GameEvent, player: PlayerId, instance: int | None
    ) -> None:
        observations.append(
            (state.players[P1].health, state.stored_under(ox), state.cards_in(DISCARD))
        )

    runtime.triggers = EventProbe(lambda event: event.summary == "nested cost", probe)
    movement = rules._move_cards if typed_move else runtime.move_cards
    outcomes = drive(
        runtime, movement((lion, ox, evade), PROCESSING, reason="nested cost", actor=P1)
    )
    if typed_move:
        assert len(outcomes) == 1 and outcomes[0].recovered == 1
    assert observations == [(2, (), (slash, peach))]
    assert state.cards_in(PROCESSING) == (lion, ox, evade)
    assert state.players[P1].health == 3 and state.marks[OX_MARK] == 1
    assert not state.containers and not state.equipment_charges
    events = []
    reasons = []
    for item in log.ordered()[start:]:
        if isinstance(item, StateRecord):
            reasons.append(item.reason)
            apply_operations(before, item.operations)
        elif isinstance(item, EventRecord) and item.timing == "cards_moved":
            events.append(item)
    assert reasons[:3] == ["set mark 覆", "set mark 憩", "nested cost"]
    parent, child = events
    assert child.parent == parent.id and parent.seq < child.seq
    assert parent.payload["moves"][2]["from_container"] == ox
    assert [m["card"] for m in child.payload["moves"]] == [slash, peach]
    assert all(
        m["from_owner"] is None and m["from_container"] == ox for m in child.payload["moves"]
    )
    assert before == state.snapshot() and state.invariant_violations() == []


def test_nonterminal_death_clears_holder_and_discards_contents_in_early_window() -> None:
    runtime, rules, log, ids = _identity_runtime(
        {
            1: (DUEL,),
            4: (
                OX,
                "闪",
            ),
        }
    )
    ox, evade = ids[4]
    state = runtime.state
    state.move_cards((ox,), ZoneRef(ZoneKind.EQUIPMENT, P4))
    enter_play(runtime, 4)
    _store(rules, evade, P4)
    runtime.change_health(P4, -3, reason="test setup")
    enter_play(runtime)
    drive(runtime, TrickCardRules(runtime).use_duel(P1, ids[1][0], P4))
    assert not state.players[P4].alive
    assert state.cards_in(DISCARD) == (ox, evade, ids[1][0])
    assert not any(key[0] == P4 and value for key, value in state.marks.items())
    assert not state.containers and not state.equipment_charges
    events = [event for event in log.ordered() if isinstance(event, EventRecord)]
    leave = next(event for event in events if event.summary == "离场时同时处理角色的牌和标记")
    discard = next(
        event for event in events if event.summary == "standard_military.capability/木牛流马 lost"
    )
    reward = next(event for event in events if event.timing == "cards_drawn")
    assert discard.parent == leave.id and leave.seq < discard.seq < reward.seq
    assert leave.payload["moves"][0]["loss_marks"][0]["name"] == "覆"
    assert state.invariant_violations() == []


def test_terminal_victory_stops_before_departure_and_keeps_storage_on_table() -> None:
    runtime, rules, log, ids = _identity_runtime(
        {
            1: (
                OX,
                "闪",
            ),
            4: (DUEL,),
        }
    )
    ox, evade = ids[1]
    state = runtime.state
    state.move_cards((ox,), SLOT)
    enter_play(runtime)
    _store(rules, evade)
    runtime.change_health(P1, -4, reason="test setup")
    enter_play(runtime, 4)
    drive(runtime, TrickCardRules(runtime).use_duel(P4, ids[4][0], P1))
    assert runtime.terminal is not None and not state.players[P1].alive
    assert state.location_of(ox) == SLOT and state.stored_under(ox) == (evade,)
    assert OX_MARK not in state.marks and not stored_cards(runtime, P1)
    assert not any(isinstance(r, StateRecord) and r.reason == "set mark 覆" for r in log.records)
    assert state.invariant_violations() == []


def test_storage_metadata_rejects_unbound_or_departing_containers_before_mutation() -> None:
    runtime, rules, log, ids = _runtime({1: (OX, "杀", "闪")})
    ox, slash, evade = ids[1]
    state = runtime.state
    state.move_cards((ox,), SLOT)
    enter_play(runtime)
    offer = _offers(rules)[0]
    baseline = state.snapshot()
    start = len(log.records)
    with pytest.raises(ValueError, match="does not take an owner"):
        ZoneRef(ZoneKind.WAREHOUSE, P1)
    with pytest.raises(IllegalMoveError, match="container"):
        state.place_new_cards((slash,), STORAGE)
    for movement in (
        runtime.move_cards((slash,), STORAGE, reason="no container"),
        runtime.move_cards((slash,), STORAGE, reason="hand card", container=evade),
        runtime.move_cards((slash,), DISCARD, reason="not storage", container=ox),
        runtime.move_cards(
            (slash,),
            STORAGE,
            reason="departing",
            charge=offer.charge,
            container=ox,
            simultaneous=(CardTransfer((ox,), DISCARD),),
        ),
        runtime.move_cards((ox,), DISCARD, reason="false exchange", exchange=True),
    ):
        with pytest.raises(IllegalMoveError):
            drive(runtime, movement)
        assert state.snapshot() == baseline
    assert len(log.records) == start
    with pytest.raises(ValueError, match="equipment charge"):
        drive(
            runtime,
            runtime.move_cards(
                (slash,),
                STORAGE,
                reason="stale",
                charge=replace(offer.charge, phase=offer.charge.phase + 1),
                container=ox,
            ),
        )
    assert state.snapshot() == baseline
    assert not state.invariant_violations()
    state.containers[slash] = ox
    assert "warehouse placements disagree with card locations" in state.invariant_violations()


def test_no_transfer_to_occupied_slot_or_after_nested_loss_of_paid_equipment() -> None:
    runtime, rules, log, ids = _runtime({1: (OX, "杀", "闪")})
    state = runtime.state
    ox, slash, evade = ids[1]
    state.move_cards((ox,), SLOT)
    # The selected deck has just one treasure. An independent second copy
    # tests the occupied-slot constraint without modifying a target manifest.
    duplicate = CardId(900)
    state.cards[duplicate] = replace(state.cards[ox], id=duplicate)
    state.place_new_cards((duplicate,), OTHER)
    enter_play(runtime)
    _store(rules, slash)
    assert not any(isinstance(item, DecisionRecord) for item in log.records)
    drive(runtime, runtime.move_cards((duplicate,), DISCARD, reason="vacate slot"))
    enter_play(runtime)

    async def take(
        runtime: GameRuntime, event: GameEvent, player: PlayerId, instance: int | None
    ) -> None:
        assert state.equipment_charges and state.stored_under(ox) == (slash, evade)
        await runtime.move_cards((ox,), ZoneRef(ZoneKind.HAND, P2), reason="nested gain")

    runtime.triggers = EventProbe(lambda event: event.summary == STORE_REASON, take)
    _store(rules, evade)
    assert state.hand(P2) == (ox,) and state.cards_in(DISCARD) == (duplicate, slash, evade)
    assert not state.equipment_charges and not state.containers
    assert not any(isinstance(item, DecisionRecord) for item in log.records)
    assert state.invariant_violations() == []
