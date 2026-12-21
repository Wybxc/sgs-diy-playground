"""Independent source-derived evidence for standard/標 甘宁·奇袭."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import pytest

from generals.gan_ning import QIXI, GanNing
from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import RuleViolation, is_black
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.actions import (
    generate_play_actions,
)
from sgs.rules.standard_military.play import PRODUCTION_EQUIPMENT_KINDS
from sgs.rules.standard_military.tricks import AreaTrickUseOutcome, TrickUseStatus
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
DECK = ZoneRef(ZoneKind.DECK)
HAND = ZoneRef(ZoneKind.HAND, P1)
EQUIPMENT = ZoneRef(ZoneKind.EQUIPMENT, P1)
DISCARD = ZoneRef(ZoneKind.DISCARD)
PROCESSING = ZoneRef(ZoneKind.PROCESSING)


@dataclass(frozen=True, slots=True)
class GanNingDefinitionObservation:
    general_id: str
    name: str
    faction: str
    gender: str | None
    max_health: int
    skills: tuple[tuple[str, str, frozenset[str]], ...]
    initial_skills: tuple[str, ...]


def _observe_definition() -> GanNingDefinitionObservation:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-reference-gan-ning",
            version="1",
            generals=(GanNing,),
        ),
        digest="b" * 64,
    )
    definition = registry.resolve().general("甘宁")
    compiled = GanNing.compile()
    return GanNingDefinitionObservation(
        general_id=definition.id,
        name=definition.name,
        faction=definition.faction,
        gender=definition.gender,
        max_health=definition.max_health,
        skills=tuple((str(skill.id), skill.display_name, skill.tags) for skill in compiled.skills),
        initial_skills=tuple(str(skill) for skill in definition.initial_skills),
    )


def _definition_violations(observation: GanNingDefinitionObservation) -> set[str]:
    violations: set[str] = set()
    if (
        observation.general_id != "standard.gan_ning"
        or observation.name != "甘宁"
        or observation.faction != "吴"
        or observation.gender != "male"
        or observation.max_health != 4
    ):
        violations.add("G1_GENERAL_METADATA")
    if observation.skills != ((str(QIXI), "奇袭", frozenset()),):
        violations.add("G2_SKILL_DEFINITION")
    if observation.initial_skills != (str(QIXI),):
        violations.add("G3_INITIAL_SKILLS")
    return violations


def test_gan_ning_definition_matches_source_oracle() -> None:
    observation = _observe_definition()
    assert _definition_violations(observation) == set(), observation


def test_gan_ning_definition_oracle_rejects_wrong_variant_mutations() -> None:
    valid = _observe_definition()
    assert _definition_violations(valid) == set()
    assert "G1_GENERAL_METADATA" in _definition_violations(replace(valid, faction="蜀"))
    assert "G1_GENERAL_METADATA" in _definition_violations(replace(valid, max_health=3))
    assert "G2_SKILL_DEFINITION" in _definition_violations(
        replace(valid, skills=((str(QIXI), "奇袭", frozenset({"locked"})),))
    )
    assert "G3_INITIAL_SKILLS" in _definition_violations(replace(valid, initial_skills=()))


def _book() -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-gan-ning-qixi",
            version="1",
            generals=(GanNing,),
        ),
        digest="c" * 64,
    )
    return RuleBook(registry.resolve())


def _setup() -> tuple[Any, Any, Any, dict[str, CardId]]:
    runtime, rules, recorder, _ids = _basic_runtime(
        {},
        seats=(1, 2, 3),
        triggers=_book(),
    )
    state = runtime.state
    remaining = list(state.cards_in(DECK))

    def take(predicate: Any) -> CardId:
        for card in tuple(remaining):
            if predicate(state.cards[card]):
                remaining.remove(card)
                return card
        raise AssertionError("target deck lacks required card")

    physical_dismantle = take(lambda face: face.name == "过河拆桥")
    black_hand = take(lambda face: is_black(face) and face.name not in {"过河拆桥", "顺手牵羊"})
    black_equipment = take(
        lambda face: (
            is_black(face)
            and face.name in PRODUCTION_EQUIPMENT_KINDS
            and face.id not in {black_hand}
        )
    )
    red_hand = take(lambda face: not is_black(face) and face.name not in {"过河拆桥"})
    target_p2 = take(lambda face: not is_black(face))
    target_p3 = take(lambda face: face.name != "无懈可击")
    state.move_cards(
        (physical_dismantle, black_hand, red_hand),
        HAND,
    )
    state.move_cards((black_equipment,), EQUIPMENT)
    state.move_cards((target_p2,), ZoneRef(ZoneKind.HAND, P2))
    state.move_cards((target_p3,), ZoneRef(ZoneKind.HAND, P3))
    state.players[P1].skills.append(SkillGrant(1, QIXI))
    enter_play(runtime, P1, 1)
    return (
        runtime,
        rules,
        recorder,
        {
            "physical_dismantle": physical_dismantle,
            "black_hand": black_hand,
            "black_equipment": black_equipment,
            "red_hand": red_hand,
            "target_p2": target_p2,
            "target_p3": target_p3,
        },
    )


@dataclass(frozen=True, slots=True)
class QixiObservation:
    source_skill: str | None
    logical_name: str
    user: int
    target: int
    materials: tuple[int, ...]
    black: bool
    outcome_status: str
    physical_material_used: int
    black_equipment_kept: bool
    red_kept: bool
    physical_dismantle_kept: bool
    target_card_discarded: bool
    pending_effects: int
    open_resolutions: bool
    invariants_clean: bool


def _qixi_violations(observation: QixiObservation, expected: QixiObservation) -> set[str]:
    violations: set[str] = set()
    for field, code in (
        ("source_skill", "Q1_LOGICAL_USE_ATTRIBUTION"),
        ("logical_name", "Q1_LOGICAL_USE_ATTRIBUTION"),
        ("user", "Q1_LOGICAL_USE_ATTRIBUTION"),
        ("target", "Q1_LOGICAL_USE_ATTRIBUTION"),
        ("materials", "Q2_MATERIAL_AND_COLOR"),
        ("black", "Q2_MATERIAL_AND_COLOR"),
        ("outcome_status", "Q3_DISMANTLE_EFFECT"),
        ("physical_material_used", "Q3_DISMANTLE_EFFECT"),
        ("black_equipment_kept", "Q4_OTHER_CARDS_UNTOUCHED"),
        ("red_kept", "Q4_OTHER_CARDS_UNTOUCHED"),
        ("physical_dismantle_kept", "Q4_OTHER_CARDS_UNTOUCHED"),
        ("target_card_discarded", "Q3_DISMANTLE_EFFECT"),
        ("pending_effects", "Q5_CLOSURE"),
        ("open_resolutions", "Q5_CLOSURE"),
        ("invariants_clean", "Q5_CLOSURE"),
    ):
        if getattr(observation, field) != getattr(expected, field):
            violations.add(code)
    return violations


def _observe_qixi(material_key: str, target: PlayerId) -> tuple[QixiObservation, Any, Any]:
    runtime, rules, _recorder, ids = _setup()
    state = runtime.state
    material = ids[material_key]
    actions = tuple(generate_play_actions(rules, P1).iter_actions())
    requests = tuple(
        action
        for action in actions
        if isinstance(action, UseCardRequest) and action.name == "过河拆桥"
    )
    converted = tuple(request for request in requests if request.source_skill == QIXI)
    assert converted
    assert {request.materials for request in converted} == {
        (ids["black_hand"],),
        (ids["black_equipment"],),
    }
    assert {request.source_instance for request in converted} == {1}
    assert all(request.targets in {(P2,), (P3,)} for request in converted)
    physical = tuple(request for request in requests if request.source_skill is None)
    assert {request.materials for request in physical} == {(ids["physical_dismantle"],)}
    assert all(ids["red_hand"] not in request.materials for request in requests)

    selected = next(
        request
        for request in converted
        if request.materials == (material,) and request.targets == (target,)
    )
    execution = drive(runtime, use_card(rules, selected))
    outcome = execution.outcome
    assert isinstance(outcome, AreaTrickUseOutcome)
    assert state.invariant_violations() == []
    pending = sum(int(rules.context.card_uses.is_pending(effect)) for effect in outcome.effects)
    observation = QixiObservation(
        source_skill=None
        if execution.use.logical.source_skill is None
        else str(execution.use.logical.source_skill),
        logical_name=execution.use.logical.name,
        user=int(execution.use.user),
        target=int(outcome.targets[0]),
        materials=tuple(int(card) for card in execution.use.logical.materials),
        black=is_black(execution.committed.logical.face),
        outcome_status=outcome.status.value,
        physical_material_used=int(material in state.cards_in(DISCARD)),
        black_equipment_kept=ids["black_equipment"] in state.cards_in(EQUIPMENT),
        red_kept=ids["red_hand"] in state.cards_in(HAND),
        physical_dismantle_kept=ids["physical_dismantle"] in state.cards_in(HAND),
        target_card_discarded=(ids["target_p2"] if target == P2 else ids["target_p3"])
        in state.cards_in(DISCARD),
        pending_effects=pending,
        open_resolutions=bool(rules.context.resolutions.stack),
        invariants_clean=state.invariant_violations() == [],
    )
    return observation, ids, state


def test_qixi_converted_dismantle_matches_source_oracle() -> None:
    hand_observation, ids, state = _observe_qixi("black_hand", P2)
    hand_expected = QixiObservation(
        source_skill=str(QIXI),
        logical_name="过河拆桥",
        user=int(P1),
        target=int(P2),
        materials=(int(ids["black_hand"]),),
        black=True,
        outcome_status=TrickUseStatus.DISCARDED.value,
        physical_material_used=1,
        black_equipment_kept=True,
        red_kept=True,
        physical_dismantle_kept=True,
        target_card_discarded=True,
        pending_effects=0,
        open_resolutions=False,
        invariants_clean=True,
    )
    assert _qixi_violations(hand_observation, hand_expected) == set(), hand_observation
    assert state.cards_in(PROCESSING) == ()

    equipment_observation, equipment_ids, equipment_state = _observe_qixi("black_equipment", P3)
    equipment_expected = QixiObservation(
        source_skill=str(QIXI),
        logical_name="过河拆桥",
        user=int(P1),
        target=int(P3),
        materials=(int(equipment_ids["black_equipment"]),),
        black=True,
        outcome_status=TrickUseStatus.DISCARDED.value,
        physical_material_used=1,
        black_equipment_kept=False,
        red_kept=True,
        physical_dismantle_kept=True,
        target_card_discarded=True,
        pending_effects=0,
        open_resolutions=False,
        invariants_clean=True,
    )
    assert _qixi_violations(equipment_observation, equipment_expected) == set(), (
        equipment_observation
    )
    assert equipment_ids["black_equipment"] not in equipment_state.cards_in(EQUIPMENT)
    assert equipment_state.cards_in(PROCESSING) == ()


def test_qixi_oracle_rejects_counterfactual_mutations() -> None:
    observation, ids, _state = _observe_qixi("black_hand", P2)
    expected = QixiObservation(
        source_skill=str(QIXI),
        logical_name="过河拆桥",
        user=int(P1),
        target=int(P2),
        materials=(int(ids["black_hand"]),),
        black=True,
        outcome_status=TrickUseStatus.DISCARDED.value,
        physical_material_used=1,
        black_equipment_kept=True,
        red_kept=True,
        physical_dismantle_kept=True,
        target_card_discarded=True,
        pending_effects=0,
        open_resolutions=False,
        invariants_clean=True,
    )
    assert _qixi_violations(observation, expected) == set()
    assert "Q1_LOGICAL_USE_ATTRIBUTION" in _qixi_violations(
        replace(observation, source_skill=None), expected
    )
    assert "Q2_MATERIAL_AND_COLOR" in _qixi_violations(
        replace(observation, materials=(int(ids["red_hand"]),), black=False), expected
    )
    assert "Q3_DISMANTLE_EFFECT" in _qixi_violations(
        replace(observation, target_card_discarded=False), expected
    )
    assert "Q4_OTHER_CARDS_UNTOUCHED" in _qixi_violations(
        replace(observation, physical_dismantle_kept=False), expected
    )
    assert "Q5_CLOSURE" in _qixi_violations(replace(observation, pending_effects=1), expected)


def test_qixi_rejects_red_or_unoffered_material_without_mutation() -> None:
    runtime, rules, recorder, ids = _setup()
    state = runtime.state
    before = state.snapshot()
    records_before = len(recorder.records)
    with pytest.raises(RuleViolation, match="not a currently offered view-as use"):
        drive(
            runtime,
            use_card(
                rules,
                UseCardRequest(
                    user=P1,
                    name="过河拆桥",
                    materials=(ids["red_hand"],),
                    targets=(P2,),
                    source_skill=QIXI,
                    source_instance=1,
                    reason="test/qixi-red-material",
                ),
            ),
        )
    assert state.snapshot() == before
    assert len(recorder.records) == records_before

    state.players[P1].skills.clear()
    before_revoked = state.snapshot()
    records_revoked = len(recorder.records)
    with pytest.raises(RuleViolation, match="not a currently offered view-as use"):
        drive(
            runtime,
            use_card(
                rules,
                UseCardRequest(
                    user=P1,
                    name="过河拆桥",
                    materials=(ids["black_hand"],),
                    targets=(P2,),
                    source_skill=QIXI,
                    source_instance=1,
                    reason="test/qixi-revoked-skill",
                ),
            ),
        )
    assert state.snapshot() == before_revoked
    assert len(recorder.records) == records_revoked
