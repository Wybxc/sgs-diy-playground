"""Independent source-derived evidence for physical Slash faces and area tricks.

The expected behavior comes from ``bahamut-2018.3-16`` sn=121 (the three
printed Slash faces and their typed damage natures), sn=122 (过河拆桥 and
顺手牵羊), sn=115 (concrete play-phase limits), sn=117 (use/response windows
and areas), sn=118, and sn=112 (stepwise settlement). Production is exercised
through the generated play-action space, ``use_card``, shared nullification,
opaque target-area selection and physical moves on the target deck.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import CardOperation, DamageNature
from sgs.rules.standard_military.actions import generate_play_actions
from sgs.rules.standard_military.basic import (
    FIRE_SLASH,
    PEACH,
    SLASH,
    THUNDER_SLASH,
    BasicRuleViolation,
    BasicUseStatus,
)
from sgs.rules.standard_military.tricks import (
    DISMANTLE,
    NULLIFY,
    SNATCH,
    TrickCardArea,
    TrickRuleViolation,
    TrickUseStatus,
)
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime
from tests.test_standard_military_tricks import _responder_runtime
from tests.test_standard_military_tricks import _runtime as _trick_runtime

P1, P2, P3, P4 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4)
DISCARD = ZoneRef(ZoneKind.DISCARD)
EQUIPMENT_P2 = ZoneRef(ZoneKind.EQUIPMENT, P2)
JUDGE_P2 = ZoneRef(ZoneKind.JUDGE, P2)
PROCESSING = ZoneRef(ZoneKind.PROCESSING)

# Printed face information and shared abstract family from sn=121. The
# project's candidate labels keep each printed face as its own card name while
# production maps all three to the same Slash use-limit key and typed nature.
SLASH_NATURE = {
    SLASH: DamageNature.NORMAL,
    FIRE_SLASH: DamageNature.FIRE,
    THUNDER_SLASH: DamageNature.THUNDER,
}
DISMANTLE_REASON = "standard_military.tricks/dismantle_choice"
SNATCH_REASON = "standard_military.tricks/snatch_choice"
NULLIFY_REASON = "standard_military.tricks/nullify"


def _pick_first(
    _observation: Observation, _request: DecisionRequest, view: ChoiceView
) -> Selection:
    if view.kind == "optional":
        return Selection("some", items=(pick(view.children[0].options[0].handle),))
    return pick(view.options[0].handle)


@dataclass(frozen=True, slots=True)
class SlashObservation:
    scenario: str
    offered: tuple[tuple[str, tuple[int, ...], tuple[int, ...], str | None], ...]
    status: str
    user: int
    targets: tuple[int, ...]
    logical_name: str
    logical_operation: str
    materials: tuple[int, ...]
    virtual: bool
    source_skill: str | None
    nature: str | None
    requested: int | None
    dealt: int | None
    health_before: int | None
    health_after: int
    material_in_discard: bool
    processing_empty: bool
    pending_effects: int
    open_resolutions: bool
    invariants_clean: bool


def _slash_violations(observation: SlashObservation, slash: CardId) -> set[str]:
    face = observation.scenario
    if face not in SLASH_NATURE:
        return {"S0_SCENARIO"}
    expected = SlashObservation(
        scenario=face,
        offered=((face, (int(slash),), (int(P2),), None),),
        status=BasicUseStatus.DAMAGED.value,
        user=int(P1),
        targets=(int(P2),),
        logical_name=face,
        logical_operation=CardOperation.USE.value,
        materials=(int(slash),),
        virtual=False,
        source_skill=None,
        nature=SLASH_NATURE[face].value,
        requested=1,
        dealt=1,
        health_before=4,
        health_after=3,
        material_in_discard=True,
        processing_empty=True,
        pending_effects=0,
        open_resolutions=False,
        invariants_clean=True,
    )
    codes = (
        ("offered", "S1_ACTION_SPACE"),
        ("status", "S2_OUTCOME"),
        ("user", "S2_OUTCOME"),
        ("targets", "S2_OUTCOME"),
        ("logical_name", "S3_COMMITTED_USE"),
        ("logical_operation", "S3_COMMITTED_USE"),
        ("materials", "S3_COMMITTED_USE"),
        ("virtual", "S3_COMMITTED_USE"),
        ("source_skill", "S3_COMMITTED_USE"),
        ("nature", "S4_TYPED_DAMAGE"),
        ("requested", "S4_TYPED_DAMAGE"),
        ("dealt", "S4_TYPED_DAMAGE"),
        ("health_before", "S4_TYPED_DAMAGE"),
        ("health_after", "S4_TYPED_DAMAGE"),
        ("material_in_discard", "S5_MATERIAL_SETTLEMENT"),
        ("processing_empty", "S5_MATERIAL_SETTLEMENT"),
        ("pending_effects", "S6_CLOSURE"),
        ("open_resolutions", "S6_CLOSURE"),
        ("invariants_clean", "S7_INVARIANTS"),
    )
    violations: set[str] = set()
    for field, code in codes:
        if getattr(observation, field) != getattr(expected, field):
            violations.add(code)
    return violations


def _observe_slash(face: str) -> tuple[SlashObservation, CardId]:
    runtime, rules, _recorder, ids = _basic_runtime(
        {1: (face,), 2: ()},
        seats=(1, 2),
    )
    state = runtime.state
    slash = ids[1][0]
    enter_play(runtime, int(P1), 1)
    offered = tuple(
        (
            action.name,
            tuple(int(card) for card in action.materials),
            tuple(int(target) for target in action.targets),
            None if action.source_skill is None else str(action.source_skill),
        )
        for action in generate_play_actions(rules, P1).iter_actions()
        if isinstance(action, UseCardRequest)
    )
    request = next(
        action
        for action in generate_play_actions(rules, P1).iter_actions()
        if isinstance(action, UseCardRequest)
    )
    execution = drive(runtime, use_card(rules, request))
    outcome = execution.outcome
    damage = outcome.damage
    pending = sum(int(rules.context.card_uses.is_pending(effect)) for effect in execution.effects)
    return (
        SlashObservation(
            scenario=face,
            offered=offered,
            status=outcome.status.value,
            user=int(outcome.user),
            targets=tuple(int(target) for target in outcome.targets),
            logical_name=execution.use.logical.name,
            logical_operation=execution.use.logical.operation.value,
            materials=tuple(int(card) for card in execution.use.logical.materials),
            virtual=execution.use.logical.virtual,
            source_skill=(
                None
                if execution.use.logical.source_skill is None
                else str(execution.use.logical.source_skill)
            ),
            nature=None if damage is None else damage.nature.value,
            requested=None if damage is None else damage.requested,
            dealt=None if damage is None else damage.dealt,
            health_before=None if damage is None else damage.hp_before,
            health_after=state.players[P2].health,
            material_in_discard=slash in state.cards_in(DISCARD),
            processing_empty=state.cards_in(PROCESSING) == (),
            pending_effects=pending,
            open_resolutions=bool(rules.context.resolutions.stack),
            invariants_clean=state.invariant_violations() == [],
        ),
        slash,
    )


def test_slash_three_printed_faces_full_duty_production_matches_source_oracle() -> None:
    for face in (SLASH, FIRE_SLASH, THUNDER_SLASH):
        observation, slash = _observe_slash(face)
        assert _slash_violations(observation, slash) == set(), observation


def test_slash_oracle_rejects_counterfactual_mutations() -> None:
    valid, slash = _observe_slash(FIRE_SLASH)
    assert _slash_violations(valid, slash) == set()
    cases = (
        (
            replace(valid, offered=((FIRE_SLASH, (int(slash),), (2,), "forged"),)),
            "S1_ACTION_SPACE",
        ),
        (replace(valid, status=BasicUseStatus.EVADED.value), "S2_OUTCOME"),
        (replace(valid, targets=(int(P1),)), "S2_OUTCOME"),
        (replace(valid, materials=(int(slash) + 1,)), "S3_COMMITTED_USE"),
        (replace(valid, virtual=True), "S3_COMMITTED_USE"),
        (replace(valid, nature=DamageNature.NORMAL.value), "S4_TYPED_DAMAGE"),
        (replace(valid, dealt=2), "S4_TYPED_DAMAGE"),
        (replace(valid, health_after=4), "S4_TYPED_DAMAGE"),
        (replace(valid, material_in_discard=False), "S5_MATERIAL_SETTLEMENT"),
        (replace(valid, processing_empty=False), "S5_MATERIAL_SETTLEMENT"),
        (replace(valid, pending_effects=1), "S6_CLOSURE"),
        (replace(valid, open_resolutions=True), "S6_CLOSURE"),
        (replace(valid, invariants_clean=False), "S7_INVARIANTS"),
    )
    for mutated, code in cases:
        assert code in _slash_violations(mutated, slash)


def test_slash_phase_scope_and_invalid_requests_fail_without_mutation() -> None:
    runtime, rules, recorder, ids = _basic_runtime(
        {1: (SLASH, FIRE_SLASH, THUNDER_SLASH, PEACH), 2: ()},
        seats=(1, 2, 3, 4),
    )
    state = runtime.state
    normal, fire, thunder, peach = ids[1]
    enter_play(runtime, 1, 1)

    first = drive(runtime, rules.use_slash(P1, normal, P2))
    assert first.status is BasicUseStatus.DAMAGED
    before = state.snapshot()
    records = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match="already used a Slash in this play phase"):
        drive(runtime, rules.use_slash(P1, fire, P2))
    assert state.snapshot() == before and len(recorder.records) == records

    # A second concrete play phase under the same turn id has a fresh quota;
    # P3 is at living distance two in four seats and is outside base range.
    enter_play(runtime, 1, 1)
    before_range = state.snapshot()
    records_range = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match="outside the base attack range"):
        drive(runtime, rules.use_slash(P1, fire, P3))
    assert state.snapshot() == before_range and len(recorder.records) == records_range
    second = drive(runtime, rules.use_slash(P1, fire, P2))
    assert second.status is BasicUseStatus.DAMAGED
    assert second.damage is not None and second.damage.nature is DamageNature.FIRE

    before_self = state.snapshot()
    records_self = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match="another living player"):
        drive(runtime, rules.use_slash(P1, thunder, P1))
    assert state.snapshot() == before_self and len(recorder.records) == records_self

    state.players[P2].alive = False
    before_dead = state.snapshot()
    records_dead = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match="another living player"):
        drive(runtime, rules.use_slash(P1, thunder, P2))
    assert state.snapshot() == before_dead and len(recorder.records) == records_dead

    state.players[P2].alive = True
    before_face = state.snapshot()
    records_face = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match="physical card face"):
        drive(runtime, rules.use_slash(P1, peach, P2))
    assert state.snapshot() == before_face and len(recorder.records) == records_face


@dataclass(frozen=True, slots=True)
class AreaTrickObservation:
    scenario: str
    status: str
    user: int
    targets: tuple[int, ...]
    logical_name: str
    logical_operation: str
    materials: tuple[int, ...]
    chosen: int | None
    chosen_area: str | None
    hidden_decision_contexts: tuple[str, ...]
    nullification_users: tuple[int, ...]
    nullification_effective: tuple[bool, ...]
    user_has_chosen: bool
    target_keeps_other: bool
    chosen_in_discard: bool
    trick_in_discard: bool
    processing_empty: bool
    pending_effects: int
    open_resolutions: bool
    invariants_clean: bool


def _area_violations(observation: AreaTrickObservation, expected: dict[str, Any]) -> set[str]:
    violations: set[str] = set()
    for field, code in (
        ("status", "A1_STATUS"),
        ("user", "A2_COMMITMENT"),
        ("targets", "A2_COMMITMENT"),
        ("logical_name", "A2_COMMITMENT"),
        ("logical_operation", "A2_COMMITMENT"),
        ("materials", "A2_COMMITMENT"),
        ("chosen", "A3_CHOSEN_CARD"),
        ("chosen_area", "A3_CHOSEN_CARD"),
        ("hidden_decision_contexts", "A4_DECISIONS"),
        ("nullification_users", "A5_NULLIFICATION_CHAIN"),
        ("nullification_effective", "A5_NULLIFICATION_CHAIN"),
        ("user_has_chosen", "A6_MOVEMENT"),
        ("target_keeps_other", "A6_MOVEMENT"),
        ("chosen_in_discard", "A6_MOVEMENT"),
        ("trick_in_discard", "A7_MATERIAL_SETTLEMENT"),
        ("processing_empty", "A7_MATERIAL_SETTLEMENT"),
        ("pending_effects", "A8_CLOSURE"),
        ("open_resolutions", "A8_CLOSURE"),
        ("invariants_clean", "A9_INVARIANTS"),
    ):
        if getattr(observation, field) != expected[field]:
            violations.add(code)
    return violations


def _area_observation(
    scenario: str,
) -> tuple[AreaTrickObservation, dict[str, Any], Any, Any]:
    kept: CardId
    if scenario in {"dismantle_hand", "snatch_hand", "dismantle_nullified", "dismantle_nested"}:
        hands: dict[int, tuple[str, ...]]
        if scenario == "dismantle_hand":
            hands = {1: (DISMANTLE, PEACH), 2: (SLASH, PEACH)}
        elif scenario == "snatch_hand":
            hands = {1: (SNATCH, PEACH), 2: (SLASH, PEACH)}
        elif scenario == "dismantle_nullified":
            hands = {1: (DISMANTLE,), 2: (NULLIFY, PEACH), 3: (PEACH,)}
        else:
            hands = {1: (DISMANTLE,), 2: (NULLIFY, PEACH), 3: (NULLIFY,)}
        runtime, rules, _recorder, ids, responder = _responder_runtime(hands)
        state = runtime.state
        trick = ids[1][0]
        if scenario == "dismantle_hand":
            responder.hidden_script.append((P1, 1))
            chosen = ids[2][1]
            kept = ids[2][0]
        elif scenario == "snatch_hand":
            responder.hidden_script.append((P1, 0))
            chosen = ids[2][0]
            kept = ids[2][1]
        elif scenario == "dismantle_nullified":
            responder.script.append((P2, ids[2][0]))
            chosen = None
            kept = ids[2][1]
        else:
            responder.script.extend(((P2, ids[2][0]), (P3, ids[3][0])))
            responder.hidden_script.append((P1, 0))
            chosen = ids[2][1]
            kept = ids[2][1]
        target = P2
        enter_play(runtime, 1, 1)
        outcome = drive(
            runtime,
            rules.use_dismantle(P1, trick, target)
            if scenario != "snatch_hand"
            else rules.use_snatch(P1, trick, target),
        )
        extra = None
    elif scenario in {
        "dismantle_equipment",
        "snatch_judge",
    }:
        kind: str = DISMANTLE if scenario == "dismantle_equipment" else SNATCH
        runtime, rules, _recorder, ids, responder = _responder_runtime({1: (kind, PEACH), 2: ()})
        state = runtime.state
        trick = ids[1][0]
        wanted = "八卦阵" if scenario == "dismantle_equipment" else "乐不思蜀"
        extra = next(
            card
            for card in state.cards_in(ZoneRef(ZoneKind.DECK))
            if state.cards[card].name == wanted
        )
        destination = EQUIPMENT_P2 if scenario == "dismantle_equipment" else JUDGE_P2
        state.move_cards((extra,), destination)
        responder.hidden_script.append((P1, 0))
        chosen = extra
        kept = extra
        enter_play(runtime, 1, 1)
        outcome = drive(
            runtime,
            rules.use_dismantle(P1, trick, P2)
            if scenario == "dismantle_equipment"
            else rules.use_snatch(P1, trick, P2),
        )
    else:  # dismantle_empty_after_nullify
        runtime, rules, _recorder, ids, responder = _responder_runtime(
            {1: (DISMANTLE,), 2: (NULLIFY,), 3: (NULLIFY,)}
        )
        state = runtime.state
        trick = ids[1][0]
        responder.script.extend(((P2, ids[2][0]), (P3, ids[3][0])))
        chosen = None
        kept = ids[2][0]
        extra = None
        enter_play(runtime, 1, 1)
        outcome = drive(runtime, rules.use_dismantle(P1, trick, P2))

    decisions = [
        record
        for record in _recorder.records
        if isinstance(record, DecisionRecord)
        and record.context in {DISMANTLE_REASON, SNATCH_REASON}
    ]
    pending = sum(int(rules.context.card_uses.is_pending(effect)) for effect in outcome.effects)
    observation = AreaTrickObservation(
        scenario=scenario,
        status=outcome.status.value,
        user=int(outcome.user),
        targets=tuple(int(target) for target in outcome.targets),
        logical_name=outcome.committed.logical.name,
        logical_operation=outcome.committed.logical.operation.value,
        materials=tuple(int(card) for card in outcome.committed.logical.materials),
        chosen=None if outcome.chosen is None else int(outcome.chosen),
        chosen_area=None if outcome.chosen_area is None else outcome.chosen_area.value,
        hidden_decision_contexts=tuple(record.context for record in decisions),
        nullification_users=tuple(int(item.user) for item in outcome.nullifications),
        nullification_effective=tuple(item.effective for item in outcome.nullifications),
        user_has_chosen=chosen is not None and chosen in state.hand(P1),
        target_keeps_other=(
            kept in state.hand(P2) if scenario != "dismantle_empty_after_nullify" else False
        ),
        chosen_in_discard=chosen is not None and chosen in state.cards_in(DISCARD),
        trick_in_discard=trick in state.cards_in(DISCARD),
        processing_empty=state.cards_in(PROCESSING) == (),
        pending_effects=pending,
        open_resolutions=bool(rules.context.resolutions.stack),
        invariants_clean=state.invariant_violations() == [],
    )
    if scenario in {"dismantle_hand", "dismantle_equipment"}:
        expected_hidden = (DISMANTLE_REASON,)
    elif scenario in {"snatch_hand", "snatch_judge"}:
        expected_hidden = (SNATCH_REASON,)
    else:
        expected_hidden = (
            ()
            if scenario
            in {
                "dismantle_nullified",
                "dismantle_empty_after_nullify",
            }
            else (DISMANTLE_REASON,)
        )
    expected = {
        "status": TrickUseStatus.DISCARDED.value
        if scenario in {"dismantle_hand", "dismantle_equipment", "dismantle_nested"}
        else (
            TrickUseStatus.GAINED.value
            if scenario in {"snatch_hand", "snatch_judge"}
            else (
                TrickUseStatus.NULLIFIED.value
                if scenario == "dismantle_nullified"
                else TrickUseStatus.NO_CARD.value
            )
        ),
        "user": int(P1),
        "targets": (int(P2),),
        "logical_name": SNATCH if scenario.startswith("snatch") else DISMANTLE,
        "logical_operation": CardOperation.USE.value,
        "materials": (int(trick),),
        "chosen": None if chosen is None else int(chosen),
        "chosen_area": (
            None
            if chosen is None
            else (
                TrickCardArea.EQUIPMENT.value
                if scenario == "dismantle_equipment"
                else (
                    TrickCardArea.JUDGE.value
                    if scenario == "snatch_judge"
                    else TrickCardArea.HAND.value
                )
            )
        ),
        "hidden_decision_contexts": expected_hidden,
        "nullification_users": (
            ()
            if scenario
            not in {
                "dismantle_nullified",
                "dismantle_nested",
                "dismantle_empty_after_nullify",
            }
            else ((int(P2),) if scenario == "dismantle_nullified" else (int(P2), int(P3)))
        ),
        "nullification_effective": (
            ()
            if scenario
            not in {
                "dismantle_nullified",
                "dismantle_nested",
                "dismantle_empty_after_nullify",
            }
            else ((True,) if scenario == "dismantle_nullified" else (False, True))
        ),
        "user_has_chosen": scenario in {"snatch_hand", "snatch_judge"},
        "target_keeps_other": scenario
        in {
            "dismantle_hand",
            "snatch_hand",
            "dismantle_nullified",
        },
        "chosen_in_discard": scenario
        in {"dismantle_hand", "dismantle_equipment", "dismantle_nested"},
        "trick_in_discard": True,
        "processing_empty": True,
        "pending_effects": 0,
        "open_resolutions": False,
        "invariants_clean": True,
    }
    return observation, expected, state, extra


AREA_SCENARIOS = (
    "dismantle_hand",
    "snatch_hand",
    "dismantle_equipment",
    "snatch_judge",
    "dismantle_nullified",
    "dismantle_nested",
    "dismantle_empty_after_nullify",
)


def test_area_tricks_full_duty_production_matches_source_oracle() -> None:
    for scenario in AREA_SCENARIOS:
        observation, expected, _state, _extra = _area_observation(scenario)
        assert _area_violations(observation, expected) == set(), observation


def test_area_tricks_oracle_rejects_counterfactual_mutations() -> None:
    observation, expected, _state, _extra = _area_observation("snatch_hand")
    assert _area_violations(observation, expected) == set()
    cases = (
        (replace(observation, status=TrickUseStatus.DISCARDED.value), "A1_STATUS"),
        (replace(observation, user=int(P2)), "A2_COMMITMENT"),
        (replace(observation, logical_name=DISMANTLE), "A2_COMMITMENT"),
        (replace(observation, chosen=None), "A3_CHOSEN_CARD"),
        (replace(observation, chosen_area=TrickCardArea.EQUIPMENT.value), "A3_CHOSEN_CARD"),
        (replace(observation, hidden_decision_contexts=()), "A4_DECISIONS"),
        (replace(observation, nullification_effective=(True,)), "A5_NULLIFICATION_CHAIN"),
        (replace(observation, user_has_chosen=False), "A6_MOVEMENT"),
        (replace(observation, target_keeps_other=False), "A6_MOVEMENT"),
        (replace(observation, chosen_in_discard=True), "A6_MOVEMENT"),
        (replace(observation, trick_in_discard=False), "A7_MATERIAL_SETTLEMENT"),
        (replace(observation, pending_effects=1), "A8_CLOSURE"),
        (replace(observation, invariants_clean=False), "A9_INVARIANTS"),
    )
    for mutated, code in cases:
        assert code in _area_violations(mutated, expected)


def test_area_tricks_enforce_living_distance_and_reject_invalid_without_mutation() -> None:
    runtime, rules, recorder, ids = _trick_runtime(
        {1: (DISMANTLE, SNATCH, PEACH), 2: (PEACH,), 3: (PEACH,), 4: (PEACH,)},
        policy=ScriptedPolicy(_pick_first),
        seats=(1, 2, 3, 4),
    )
    state = runtime.state
    dismantle, snatch, peach = ids[1]
    enter_play(runtime, 1, 1)

    # P3 is at living distance two: Snatch fails before commit, while
    # Dismantle has no distance restriction and resolves against P3.
    before = state.snapshot()
    records = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match="distance one"):
        drive(runtime, rules.use_snatch(P1, snatch, P3))
    assert state.snapshot() == before and len(recorder.records) == records
    dismantled = drive(runtime, rules.use_dismantle(P1, dismantle, P3))
    assert dismantled.status is TrickUseStatus.DISCARDED
    assert dismantled.chosen == ids[3][0]
    assert state.hand(P3) == ()

    # Empty targets, self-targets and wrong physical faces fail without
    # creating a use or moving the held trick.
    empty_state = runtime.state.snapshot()
    records_empty = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match="must have a card"):
        drive(runtime, rules.use_snatch(P1, snatch, P3))
    assert runtime.state.snapshot() == empty_state and len(recorder.records) == records_empty
    with pytest.raises(TrickRuleViolation, match="another living player"):
        drive(runtime, rules.use_snatch(P1, snatch, P1))
    with pytest.raises(TrickRuleViolation, match="does not accept the physical card face"):
        drive(runtime, rules.use_snatch(P1, peach, P2))
    assert runtime.state.snapshot() == empty_state and len(recorder.records) == records_empty

    # P4 is adjacent to P1, so the same retained Snatch can gain one card.
    gained = drive(runtime, rules.use_snatch(P1, snatch, P4))
    assert gained.status is TrickUseStatus.GAINED
    assert gained.chosen == ids[4][0]
    assert state.hand(P4) == () and gained.chosen in state.hand(P1)
