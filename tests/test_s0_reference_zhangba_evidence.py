"""Independent source-derived evidence for the 丈八蛇矛 two-hand Slash view-as.

The normalized target manifest and the selected historical baseline
``bahamut-2018.3-16`` sn=123 define 丈八蛇矛 as an optional weapon effect: the
equipped owner may change the physical material selection for declaring a
normal 【杀】 use or play to two hand cards. It creates no new card name or
elemental Slash, consumes exactly two physical hand cards, keeps the weapon,
does not bypass ordinary Slash use limits or response rules, and must be
revalidated against live state before commitment. Production observations all
come from the real target deck, real equipment use, action space, response,
forced-use and shared settlement paths.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from itertools import combinations
from typing import Any

import pytest

from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.effects import StopExecution
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import (
    CardColor,
    CardOperation,
    CardRequest,
    DamageNature,
    RuleContext,
    RuleViolation,
    request_card,
)
from sgs.rules.standard_military.actions import (
    describe_play_action,
    describe_play_action_view,
    generate_play_actions,
)
from sgs.rules.standard_military.basic import (
    EVADE,
    FIRE_SLASH,
    PEACH,
    SLASH,
    WINE,
    BasicRuleViolation,
    BasicUseStatus,
)
from sgs.rules.standard_military.equipment import EquipmentCardRules, EquipUseStatus
from sgs.rules.standard_military.tricks import (
    BORROW_SWORD,
    DUEL,
    TrickCardRules,
    TrickUseStatus,
)
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime
from tests.test_standard_military_tricks import _runtime as _trick_runtime

P1, P2, P3, P4, P5 = (
    PlayerId(1),
    PlayerId(2),
    PlayerId(3),
    PlayerId(4),
    PlayerId(5),
)
ZHANGBA = "丈八蛇矛"
RENWANG = "仁王盾"
BAGUA = "八卦阵"
DISCARD = ZoneRef(ZoneKind.DISCARD)
PROCESSING = ZoneRef(ZoneKind.PROCESSING)
EQUIPMENT = ZoneKind.EQUIPMENT


def _events(recorder: Any) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def _decisions(recorder: Any) -> list[DecisionRecord]:
    return [record for record in recorder.records if isinstance(record, DecisionRecord)]


def _pending(rules: Any, effects: tuple[Any, ...]) -> int:
    return sum(int(rules.context.card_uses.is_pending(effect)) for effect in effects)


@dataclass(frozen=True, slots=True)
class ZhangbaActiveObservation:
    attack_range: int
    candidate_pairs: tuple[tuple[CardId, ...], ...]
    all_offers_cite_weapon: bool
    all_offers_are_two_hand_cards: bool
    action_label_exposes_weapon: bool
    action_view_exposes_weapon: bool
    committed_name: str
    committed_operation: str
    committed_materials: tuple[CardId, ...]
    committed_source_equipment: CardId | None
    committed_virtual: bool
    face_color: str | None
    face_suit_none: bool
    face_rank_none: bool
    use_opened_count: int
    use_opened_source_equipment: int | None
    commit_virtual: bool | None
    commit_source_equipment: int | None
    commit_source_skill_none: bool
    decision_count: int
    outcome_status: str
    damage_nature: str
    damage_requested: int
    damage_dealt: int
    target_health: int
    owner_hand_after: tuple[CardId, ...]
    weapon_retained: bool
    materials_discarded: bool
    processing_empty: bool
    second_slash_offered: bool
    pending_effects: int
    invariants_clean: bool


def _zhangba_active_violations(observation: ZhangbaActiveObservation) -> set[str]:
    violations: set[str] = set()
    if observation.attack_range != 3:
        violations.add("Z1_RANGE")
    if len(observation.candidate_pairs) != 6:
        violations.add("Z2_CANDIDATE_PAIRS")
    if not observation.all_offers_cite_weapon:
        violations.add("Z3_WEAPON_ATTRIBUTION")
    if not observation.all_offers_are_two_hand_cards:
        violations.add("Z4_TWO_HAND_MATERIALS")
    if not observation.action_label_exposes_weapon:
        violations.add("Z5_PUBLIC_LABEL")
    if not observation.action_view_exposes_weapon:
        violations.add("Z6_TYPED_VIEW")
    if (
        observation.committed_name != SLASH
        or observation.committed_operation != "use"
        or len(observation.committed_materials) != 2
    ):
        violations.add("Z7_LOGICAL_USE")
    if observation.committed_source_equipment is None or not observation.committed_virtual:
        violations.add("Z8_EQUIPMENT_SOURCE")
    if (
        observation.face_color != CardColor.RED.value
        or not observation.face_suit_none
        or not observation.face_rank_none
    ):
        violations.add("Z9_LOGICAL_FACE")
    if observation.use_opened_count != 1 or observation.use_opened_source_equipment is None:
        violations.add("Z10_USE_OPENED_FACT")
    if (
        observation.commit_virtual is not True
        or observation.commit_source_equipment is None
        or not observation.commit_source_skill_none
    ):
        violations.add("Z11_COMMIT_FACT")
    if observation.decision_count != 0:
        violations.add("Z12_NO_EXTRA_DECISION")
    if (
        observation.outcome_status != BasicUseStatus.DAMAGED.value
        or observation.damage_nature != DamageNature.NORMAL.value
        or observation.damage_requested != 1
        or observation.damage_dealt != 1
        or observation.target_health != 3
    ):
        violations.add("Z13_DAMAGE")
    if len(observation.owner_hand_after) != 2:
        violations.add("Z14_HAND_CONSERVATION")
    if not observation.weapon_retained or not observation.materials_discarded:
        violations.add("Z15_MATERIAL_CONSERVATION")
    if not observation.processing_empty:
        violations.add("Z16_PROCESSING_EMPTY")
    if observation.second_slash_offered:
        violations.add("Z17_SLASH_LIMIT")
    if observation.pending_effects:
        violations.add("Z18_CLOSURE")
    if not observation.invariants_clean:
        violations.add("Z19_INVARIANTS")
    return violations


def _observe_zhangba_active() -> ZhangbaActiveObservation:
    runtime, rules, recorder, ids = _basic_runtime(
        {1: (ZHANGBA, PEACH, EVADE, WINE, EVADE), 2: ()},
        seats=(1, 2, 3, 4),
    )
    state = runtime.state
    zhangba, first, second, third, fourth = ids[1]
    enter_play(runtime, 1, 1)
    equip_outcome = drive(runtime, EquipmentCardRules(runtime).use_equip(P1, zhangba))
    assert equip_outcome.status is EquipUseStatus.EQUIPPED
    initial_hand = (first, second, third, fourth)
    action_space = tuple(generate_play_actions(rules, P1).iter_actions())
    converted = [
        action
        for action in action_space
        if isinstance(action, UseCardRequest)
        and action.source_equipment == zhangba
        and action.targets == (P2,)
    ]
    pair_order: dict[tuple[CardId, ...], int] = {
        tuple(pair): index for index, pair in enumerate(combinations(initial_hand, 2))
    }
    unique_pairs = tuple(
        sorted({action.materials for action in converted}, key=lambda pair: pair_order[pair])
    )
    chosen = next(action for action in converted if action.materials == (first, second))
    chosen_view = describe_play_action_view(rules, chosen).typed()
    chosen_label = describe_play_action(rules, chosen)
    execution = drive(runtime, use_card(rules, chosen))
    outcome = execution.outcome
    logical = execution.committed.logical
    face = logical.face
    events = _events(recorder)
    opened = [
        event
        for event in events
        if event.timing == "card_use.opened" and event.payload.get("name") == SLASH
    ]
    commits = [
        event
        for event in events
        if event.timing == "card_committed" and event.payload.get("name") == SLASH
    ]
    assert len(commits) == 1
    after_space = tuple(generate_play_actions(rules, P1).iter_actions())
    second_offered = any(
        isinstance(action, UseCardRequest) and action.source_equipment == zhangba
        for action in after_space
    )
    return ZhangbaActiveObservation(
        attack_range=rules.context.queries.attack_range(P1),
        candidate_pairs=unique_pairs,
        all_offers_cite_weapon=bool(converted)
        and all(
            action.source_equipment == zhangba
            and action.source_skill is None
            and action.source_instance is None
            for action in action_space
            if isinstance(action, UseCardRequest) and action.source_equipment is not None
        ),
        all_offers_are_two_hand_cards=all(
            len(action.materials) == 2
            and all(material in initial_hand for material in action.materials)
            for action in converted
        ),
        action_label_exposes_weapon=ZHANGBA in chosen_label and "当【杀】使用" in chosen_label,
        action_view_exposes_weapon=getattr(chosen_view, "source_equipment", None) == int(zhangba),
        committed_name=logical.name,
        committed_operation=logical.operation.value,
        committed_materials=logical.materials,
        committed_source_equipment=logical.source_equipment,
        committed_virtual=logical.virtual,
        face_color=None if face.color is None else face.color.value,
        face_suit_none=face.suit is None,
        face_rank_none=face.rank is None,
        use_opened_count=len(opened),
        use_opened_source_equipment=(
            None if not opened else opened[0].payload.get("source_equipment")
        ),
        commit_virtual=commits[0].payload.get("virtual"),
        commit_source_equipment=commits[0].payload.get("source_equipment"),
        commit_source_skill_none=commits[0].source_skill is None,
        decision_count=len(_decisions(recorder)),
        outcome_status=outcome.status.value,
        damage_nature=outcome.damage.nature.value if outcome.damage is not None else "none",
        damage_requested=outcome.damage.requested if outcome.damage is not None else -1,
        damage_dealt=outcome.damage.dealt if outcome.damage is not None else -1,
        target_health=state.players[P2].health,
        owner_hand_after=state.hand(P1),
        weapon_retained=zhangba in state.cards_in(ZoneRef(EQUIPMENT, P1)),
        materials_discarded=all(card in state.cards_in(DISCARD) for card in (first, second)),
        processing_empty=state.cards_in(PROCESSING) == (),
        second_slash_offered=second_offered,
        pending_effects=_pending(rules, outcome.effects),
        invariants_clean=state.invariant_violations() == [],
    )


def test_zhangba_active_two_hand_slash_matches_independent_source_oracle() -> None:
    observation = _observe_zhangba_active()
    assert _zhangba_active_violations(observation) == set(), observation


def test_zhangba_oracle_rejects_counterfactual_mutations() -> None:
    valid = _observe_zhangba_active()
    assert _zhangba_active_violations(valid) == set()
    cases = (
        (replace(valid, attack_range=1), "Z1_RANGE"),
        (replace(valid, candidate_pairs=valid.candidate_pairs[:5]), "Z2_CANDIDATE_PAIRS"),
        (replace(valid, all_offers_cite_weapon=False), "Z3_WEAPON_ATTRIBUTION"),
        (replace(valid, all_offers_are_two_hand_cards=False), "Z4_TWO_HAND_MATERIALS"),
        (replace(valid, action_label_exposes_weapon=False), "Z5_PUBLIC_LABEL"),
        (replace(valid, action_view_exposes_weapon=False), "Z6_TYPED_VIEW"),
        (replace(valid, committed_name=FIRE_SLASH), "Z7_LOGICAL_USE"),
        (replace(valid, committed_operation="play"), "Z7_LOGICAL_USE"),
        (replace(valid, committed_source_equipment=None), "Z8_EQUIPMENT_SOURCE"),
        (replace(valid, committed_virtual=False), "Z8_EQUIPMENT_SOURCE"),
        (replace(valid, face_color=CardColor.BLACK.value), "Z9_LOGICAL_FACE"),
        (replace(valid, use_opened_count=0), "Z10_USE_OPENED_FACT"),
        (replace(valid, commit_virtual=False), "Z11_COMMIT_FACT"),
        (replace(valid, decision_count=1), "Z12_NO_EXTRA_DECISION"),
        (replace(valid, outcome_status=BasicUseStatus.INVALIDATED.value), "Z13_DAMAGE"),
        (replace(valid, damage_nature=DamageNature.FIRE.value), "Z13_DAMAGE"),
        (replace(valid, damage_dealt=2), "Z13_DAMAGE"),
        (replace(valid, target_health=4), "Z13_DAMAGE"),
        (replace(valid, owner_hand_after=()), "Z14_HAND_CONSERVATION"),
        (replace(valid, weapon_retained=False), "Z15_MATERIAL_CONSERVATION"),
        (replace(valid, materials_discarded=False), "Z15_MATERIAL_CONSERVATION"),
        (replace(valid, processing_empty=False), "Z16_PROCESSING_EMPTY"),
        (replace(valid, second_slash_offered=True), "Z17_SLASH_LIMIT"),
        (replace(valid, pending_effects=1), "Z18_CLOSURE"),
        (replace(valid, invariants_clean=False), "Z19_INVARIANTS"),
    )
    for mutated, code in cases:
        assert code in _zhangba_active_violations(mutated), code


def test_zhangba_attack_range_three_and_live_commit_revalidation() -> None:
    runtime, rules, recorder, ids = _basic_runtime(
        {1: (ZHANGBA, PEACH, EVADE), 2: ()},
        seats=(1, 2, 3, 4, 5, 6, 7, 8),
    )
    state = runtime.state
    zhangba, first, second = ids[1]
    enter_play(runtime, 1, 1)
    drive(runtime, EquipmentCardRules(runtime).use_equip(P1, zhangba))

    assert rules.context.queries.attack_range(P1) == 3
    distance_three = next(
        action
        for action in generate_play_actions(rules, P1).iter_actions()
        if isinstance(action, UseCardRequest)
        and action.source_equipment == zhangba
        and action.targets == (P4,)
    )
    assert distance_three.materials == (first, second)
    with pytest.raises(BasicRuleViolation, match="outside the attack range 3"):
        drive(
            runtime,
            use_card(
                rules,
                replace(distance_three, targets=(P5,)),
            ),
        )

    # A valid offer becomes stale when the weapon leaves before commitment.
    state.move_cards((zhangba,), DISCARD)
    before = state.snapshot()
    records_before = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match="currently offered"):
        drive(runtime, use_card(rules, distance_three))
    assert state.snapshot() == before and len(recorder.records) == records_before
    assert state.hand(P1) == (first, second)

    # Moving a material or killing the target after planning also fails closed.
    second_runtime, second_rules, second_recorder, second_ids = _basic_runtime(
        {1: (ZHANGBA, PEACH, EVADE), 2: ()}, seats=(1, 2, 3)
    )
    second_state = second_runtime.state
    second_weapon, card_one, _card_two = second_ids[1]
    enter_play(second_runtime, 1, 1)
    drive(second_runtime, EquipmentCardRules(second_runtime).use_equip(P1, second_weapon))
    request = next(
        action
        for action in generate_play_actions(second_rules, P1).iter_actions()
        if isinstance(action, UseCardRequest)
        and action.source_equipment == second_weapon
        and action.targets == (P2,)
    )
    second_state.move_cards((card_one,), DISCARD)
    before_move = second_state.snapshot()
    records_before_move = len(second_recorder.records)
    with pytest.raises(BasicRuleViolation, match="currently offered"):
        drive(second_runtime, use_card(second_rules, request))
    assert (
        second_state.snapshot() == before_move
        and len(second_recorder.records) == records_before_move
    )

    third_runtime, third_rules, third_recorder, third_ids = _basic_runtime(
        {1: (ZHANGBA, PEACH, EVADE), 2: ()}, seats=(1, 2, 3)
    )
    third_state = third_runtime.state
    third_weapon, card_a, card_b = third_ids[1]
    enter_play(third_runtime, 1, 1)
    drive(third_runtime, EquipmentCardRules(third_runtime).use_equip(P1, third_weapon))
    target_request = next(
        action
        for action in generate_play_actions(third_rules, P1).iter_actions()
        if isinstance(action, UseCardRequest)
        and action.source_equipment == third_weapon
        and action.targets == (P2,)
    )
    third_state.players[P2].alive = False
    before_death = third_state.snapshot()
    records_before_death = len(third_recorder.records)
    with pytest.raises(BasicRuleViolation, match="living player"):
        drive(third_runtime, use_card(third_rules, target_request))
    assert (
        third_state.snapshot() == before_death
        and len(third_recorder.records) == records_before_death
    )
    assert third_state.hand(P1) == (card_a, card_b)


def test_zhangba_rejects_forged_sources_counts_zones_and_terminal_use() -> None:
    runtime, rules, recorder, ids = _basic_runtime(
        {1: (ZHANGBA, PEACH, EVADE), 2: ()}, seats=(1, 2, 3)
    )
    state = runtime.state
    zhangba, first, second = ids[1]
    enter_play(runtime, 1, 1)
    drive(runtime, EquipmentCardRules(runtime).use_equip(P1, zhangba))
    valid = next(
        action
        for action in generate_play_actions(rules, P1).iter_actions()
        if isinstance(action, UseCardRequest)
        and action.source_equipment == zhangba
        and action.targets == (P2,)
    )
    assert valid.materials == (first, second)
    before = state.snapshot()
    records_before = len(recorder.records)

    invalid_requests = (
        UseCardRequest(
            user=P1,
            name=SLASH,
            materials=(first,),
            targets=(P2,),
            source_equipment=zhangba,
            reason="test/forged-one-material",
        ),
        UseCardRequest(
            user=P1,
            name=FIRE_SLASH,
            materials=(first, second),
            targets=(P2,),
            source_equipment=zhangba,
            reason="test/forged-fire-slash",
        ),
        UseCardRequest(
            user=P1,
            name=SLASH,
            materials=(first, second),
            targets=(P2,),
            source_equipment=first,
            reason="test/forged-source-material",
        ),
    )
    for request in invalid_requests:
        with pytest.raises(RuleViolation):
            drive(runtime, use_card(rules, request))
        assert state.snapshot() == before and len(recorder.records) == records_before

    # One material from equipment cannot be passed as a two-hand conversion.
    armor_runtime, armor_rules, armor_recorder, armor_ids = _basic_runtime(
        {1: (ZHANGBA, BAGUA, PEACH, EVADE)}, seats=(1, 2)
    )
    armor_state = armor_runtime.state
    armor_weapon, armor, hand_card, _extra_hand = armor_ids[1]
    enter_play(armor_runtime, 1, 1)
    drive(armor_runtime, EquipmentCardRules(armor_runtime).use_equip(P1, armor_weapon))
    drive(armor_runtime, EquipmentCardRules(armor_runtime).use_equip(P1, armor))
    before_armor = armor_state.snapshot()
    records_before_armor = len(armor_recorder.records)
    with pytest.raises(RuleViolation):
        drive(
            armor_runtime,
            use_card(
                armor_rules,
                UseCardRequest(
                    user=P1,
                    name=SLASH,
                    materials=(armor, hand_card),
                    targets=(P2,),
                    source_equipment=armor_weapon,
                    reason="test/forged-equipment-material",
                ),
            ),
        )
    assert (
        armor_state.snapshot() == before_armor
        and len(armor_recorder.records) == records_before_armor
    )

    # Terminal closure after planning prevents the otherwise valid offer.
    terminal_runtime, terminal_rules, terminal_recorder, terminal_ids = _basic_runtime(
        {1: (ZHANGBA, PEACH, EVADE), 2: ()}, seats=(1, 2)
    )
    terminal_state = terminal_runtime.state
    terminal_weapon, terminal_one, terminal_two = terminal_ids[1]
    enter_play(terminal_runtime, 1, 1)
    drive(
        terminal_runtime,
        EquipmentCardRules(terminal_runtime).use_equip(P1, terminal_weapon),
    )
    pending = next(
        action
        for action in generate_play_actions(terminal_rules, P1).iter_actions()
        if isinstance(action, UseCardRequest)
        and action.source_equipment == terminal_weapon
        and action.targets == (P2,)
    )
    with pytest.raises(StopExecution):
        terminal_runtime.terminate("test-terminal")
    before_terminal = terminal_state.snapshot()
    records_before_terminal = len(terminal_recorder.records)
    with pytest.raises(RuleViolation, match="game has ended"):
        drive(terminal_runtime, use_card(terminal_rules, pending))
    assert (
        terminal_state.snapshot() == before_terminal
        and len(terminal_recorder.records) == records_before_terminal
        and terminal_state.hand(P1) == (terminal_one, terminal_two)
    )


def test_zhangba_duel_response_records_full_materials_and_does_not_consume_slash_use() -> None:
    runtime, _rules, recorder, ids = _trick_runtime(
        {1: (DUEL,), 2: (ZHANGBA, PEACH, EVADE)}, seats=(1, 2)
    )
    state = runtime.state
    duel = ids[1][0]
    zhangba, first, second = ids[2]
    state.move_cards((zhangba,), ZoneRef(EQUIPMENT, P2))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, TrickCardRules(runtime).use_duel(P1, duel, P2))

    assert outcome.status is TrickUseStatus.DAMAGED
    assert len(outcome.duel_slashes) == 1
    slashed = outcome.duel_slashes[0]
    assert (slashed.player, slashed.materials) == (P2, (first, second))
    assert slashed.use.logical.name == SLASH
    assert slashed.use.logical.operation is CardOperation.PLAY
    assert slashed.use.logical.source_equipment == zhangba
    assert slashed.use.logical.source_skill is None
    assert outcome.damage is not None
    assert (outcome.damage.dealt, outcome.damage.health_after) == (1, 3)
    assert (state.players[P1].health, state.players[P2].health) == (3, 4)
    assert state.hand(P2) == ()
    assert state.cards_in(ZoneRef(EQUIPMENT, P2)) == (zhangba,)
    assert all(card in state.cards_in(DISCARD) for card in (first, second, duel))
    assert state.cards_in(PROCESSING) == ()
    assert not any("slash_used" in key for (_player, _ns, key) in state.marks)
    assert state.invariant_violations() == []
    slashes = [
        event
        for event in _events(recorder)
        if event.timing == "card_committed"
        and event.payload.get("name") == SLASH
        and event.payload.get("operation") == "play"
    ]
    assert len(slashes) == 1
    assert slashes[0].payload["materials"] == [int(first), int(second)]
    assert slashes[0].payload["source_equipment"] == int(zhangba)


def test_zhangba_borrow_sword_forced_use_revalidates_committed_conversion() -> None:
    runtime, _rules, recorder, ids = _trick_runtime(
        {1: (BORROW_SWORD,), 2: (ZHANGBA, PEACH, EVADE), 3: ()},
        seats=(1, 2, 3),
    )
    state = runtime.state
    borrow = ids[1][0]
    zhangba, first, second = ids[2]
    state.move_cards((zhangba,), ZoneRef(EQUIPMENT, P2))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, TrickCardRules(runtime).use_borrow_sword(P1, borrow, P2, P3))

    assert outcome.status is TrickUseStatus.RESOLVED
    assert outcome.slash is not None
    forced = outcome.slash
    assert (forced.attacker, forced.victim) == (P2, P3)
    assert forced.committed.logical.operation is CardOperation.USE
    assert forced.committed.logical.name == SLASH
    assert forced.committed.logical.materials == (first, second)
    assert forced.committed.logical.source_equipment == zhangba
    assert forced.damage is not None and forced.damage.dealt == 1
    assert state.players[P3].health == 3
    assert state.hand(P2) == ()
    assert state.cards_in(ZoneRef(EQUIPMENT, P2)) == (zhangba,)
    assert all(card in state.cards_in(DISCARD) for card in (first, second, borrow))
    assert state.cards_in(PROCESSING) == ()
    assert state.invariant_violations() == []
    assert any(
        event.timing == "card_committed"
        and event.payload.get("name") == SLASH
        and event.payload.get("source_equipment") == int(zhangba)
        for event in _events(recorder)
    )


def test_zhangba_direct_response_offers_only_normal_slash_and_uses_hand_cards() -> None:
    runtime, _rules, recorder, ids = _trick_runtime(
        {1: (), 2: (ZHANGBA, PEACH, WINE)}, seats=(1, 2)
    )
    state = runtime.state
    zhangba, first, second = ids[2]
    state.move_cards((zhangba,), ZoneRef(EQUIPMENT, P2))
    ctx = RuleContext.wrap(runtime)
    before = state.snapshot()
    records_before = len(recorder.records)

    fire_only = drive(
        runtime,
        request_card(
            ctx,
            CardRequest(
                player=P2,
                names=frozenset((FIRE_SLASH,)),
                operation=CardOperation.PLAY,
                prompt="是否打出一张【火杀】？",
                options_prompt="请选择要打出的【火杀】",
                label_prefix="打出",
                reason="test/zhangba-fire-only",
            ),
        ),
    )
    evade_only = drive(
        runtime,
        request_card(
            ctx,
            CardRequest(
                player=P2,
                names=frozenset((EVADE,)),
                operation=CardOperation.PLAY,
                prompt="是否打出一张【闪】？",
                options_prompt="请选择要打出的【闪】",
                label_prefix="打出",
                reason="test/zhangba-evade-only",
            ),
        ),
    )
    assert fire_only is None and evade_only is None
    assert state.snapshot() == before and len(recorder.records) == records_before

    committed = drive(
        runtime,
        request_card(
            ctx,
            CardRequest(
                player=P2,
                names=frozenset((SLASH,)),
                operation=CardOperation.PLAY,
                prompt="是否打出一张【杀】？",
                options_prompt="请选择要打出的【杀】",
                label_prefix="打出",
                reason="test/zhangba-normal-slash",
            ),
        ),
    )
    assert committed is not None
    assert committed.logical.name == SLASH
    assert committed.logical.operation is CardOperation.PLAY
    assert committed.logical.materials == (first, second)
    assert committed.logical.source_equipment == zhangba
    assert state.cards_in(ZoneRef(EQUIPMENT, P2)) == (zhangba,)
    assert state.cards_in(PROCESSING) == (first, second)
    assert state.invariant_violations() == []


def test_zhangba_two_black_cards_use_shared_face_for_renwang() -> None:
    runtime, rules, _recorder, _ids = _basic_runtime({1: (), 2: ()}, seats=(1, 2))
    state = runtime.state
    zhangba = next(
        card.id
        for card in state.cards.values()
        if card.name == ZHANGBA and state.locations.get(card.id) == ZoneRef(ZoneKind.DECK)
    )
    black_cards = tuple(
        card.id
        for card in state.cards.values()
        if card.suit in {"spade", "club"}
        and card.name not in {ZHANGBA, RENWANG}
        and state.locations.get(card.id) == ZoneRef(ZoneKind.DECK)
    )[:2]
    renwang = next(
        card.id
        for card in state.cards.values()
        if card.name == RENWANG and state.locations.get(card.id) == ZoneRef(ZoneKind.DECK)
    )
    state.move_cards((zhangba, *black_cards), ZoneRef(ZoneKind.HAND, P1))
    state.move_cards((renwang,), ZoneRef(EQUIPMENT, P2))
    enter_play(runtime, 1, 1)
    drive(runtime, EquipmentCardRules(runtime).use_equip(P1, zhangba))
    request = UseCardRequest(
        user=P1,
        name=SLASH,
        materials=black_cards,
        targets=(P2,),
        source_equipment=zhangba,
        reason="test/zhangba-black-pair",
    )
    execution = drive(runtime, use_card(rules, request))
    assert execution.outcome.status is BasicUseStatus.INVALIDATED
    assert execution.committed.logical.face.color is CardColor.BLACK
    assert state.players[P2].health == 4
    assert all(card in state.cards_in(DISCARD) for card in black_cards)
    assert state.invariant_violations() == []
