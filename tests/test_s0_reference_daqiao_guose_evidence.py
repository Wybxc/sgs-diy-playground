"""Independent full-duty evidence for standard/標 大乔 国色.

Source: bahamut-2018.3-16 sn=126 standard/標 大乔's 国色 ("when declaring a use
of Indulgence, you may change the physical-card selection standard to one of
your diamond cards"), read with sn=117's conversion/use flow and sn=122's
delayed-trick text. The oracle below derives expected offers, committed logical
identity, judge-zone recognition and judgment behavior from scenario inputs.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from generals.da_qiao import GUOSE, LIULI, DaQiao
from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import RuleViolation
from sgs.rules.standard_military.actions import generate_play_actions
from sgs.rules.standard_military.basic import BasicCardRules
from sgs.rules.standard_military.delayed import (
    INDULGENCE,
)
from sgs.rules.standard_military.phases import TurnPhaseRules
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from tests.helpers import drive, enter_play
from tests.test_s0_reference_general_evidence import _book, _grant, _runtime

P1, P2 = PlayerId(1), PlayerId(2)
DECK = ZoneRef(ZoneKind.DECK)


@dataclass(frozen=True, slots=True)
class GuoseObservation:
    scenario: str
    converted_targets: tuple[int, ...]
    converted_materials: tuple[int, ...]
    committed_status: str | None
    use_logical_name: str | None
    use_source_skill: str | None
    card_judge_owner: int | None
    table_valid: bool
    duplicate_offer_suppressed: bool
    judged_name: str | None
    judged_skipped: bool
    judged_discarded: bool
    forged_rejected_without_mutation: bool
    invariants_clean: bool


_EXPECTED: dict[str, dict[str, Any]] = {
    "diamond_hand_commit_judge_heart": {
        "targets": (int(P2),),
        "status": "placed",
        "use_name": INDULGENCE,
        "use_skill": str(GUOSE),
        "judge_owner": int(P2),
        "duplicate_suppressed": True,
        "judged_name": INDULGENCE,
        "judged_skipped": False,
        "judged_discarded": True,
    },
    "diamond_equipment_offer_commit": {
        "targets": (int(P2),),
        "status": "placed",
        "use_name": INDULGENCE,
        "use_skill": str(GUOSE),
        "judge_owner": int(P2),
        "duplicate_suppressed": True,
        "judged_name": INDULGENCE,
        "judged_skipped": False,
        "judged_discarded": True,
    },
    "non_diamond_no_offer": {
        "targets": (),
        "status": None,
        "use_name": None,
        "use_skill": None,
        "judge_owner": None,
        "duplicate_suppressed": True,
        "judged_name": None,
        "judged_skipped": False,
        "judged_discarded": False,
    },
    "revoked_no_offer": {
        "targets": (),
        "status": None,
        "use_name": None,
        "use_skill": None,
        "judge_owner": None,
        "duplicate_suppressed": True,
        "judged_name": None,
        "judged_skipped": False,
        "judged_discarded": False,
    },
    "duplicate_target_no_offer": {
        "targets": (),
        "status": None,
        "use_name": None,
        "use_skill": None,
        "judge_owner": None,
        "duplicate_suppressed": True,
        "judged_name": None,
        "judged_skipped": False,
        "judged_discarded": False,
    },
    "forged_non_diamond_rejected": {
        "targets": (),
        "status": None,
        "use_name": None,
        "use_skill": None,
        "judge_owner": None,
        "duplicate_suppressed": True,
        "judged_name": None,
        "judged_skipped": False,
        "judged_discarded": False,
    },
}


def _violations(observation: GuoseObservation) -> set[str]:
    expected = _EXPECTED.get(observation.scenario)
    if expected is None:
        return {"GQ0_SCENARIO"}
    violations: set[str] = set()
    if observation.converted_targets != expected["targets"]:
        violations.add("GQ1_OFFER_TARGETS")
    if len(observation.converted_materials) != len(expected["targets"]):
        violations.add("GQ1_OFFER_MATERIALS")
    if observation.committed_status != expected["status"]:
        violations.add("GQ2_COMMIT_STATUS")
    if observation.use_logical_name != expected["use_name"]:
        violations.add("GQ3_LOGICAL_NAME")
    if observation.use_source_skill != expected["use_skill"]:
        violations.add("GQ4_SOURCE_SKILL")
    if observation.card_judge_owner != expected["judge_owner"]:
        violations.add("GQ5_JUDGE_ZONE")
    if not observation.table_valid:
        violations.add("GQ6_TABLE")
    if observation.duplicate_offer_suppressed is not expected["duplicate_suppressed"]:
        violations.add("GQ7_DUPLICATE_TARGET")
    if observation.judged_name != expected["judged_name"]:
        violations.add("GQ8_JUDGED_NAME")
    if observation.judged_skipped is not expected["judged_skipped"]:
        violations.add("GQ9_JUDGED_SKIP")
    if observation.judged_discarded is not expected["judged_discarded"]:
        violations.add("GQ10_JUDGED_DISCARD")
    if not observation.forged_rejected_without_mutation:
        violations.add("GQ11_FORGED_REJECTION")
    if not observation.invariants_clean:
        violations.add("GQ12_INVARIANTS")
    return violations


def _find_card(
    state: Any,
    *,
    suit: str | None = None,
    name: str | None = None,
    exclude: set[CardId] | None = None,
) -> CardId:
    excluded = set() if exclude is None else exclude
    for card in state.cards_in(DECK):
        if card in excluded:
            continue
        face = state.cards[card]
        if suit is not None and face.suit != suit:
            continue
        if name is not None and face.name != name:
            continue
        excluded.add(card)
        return card
    raise AssertionError("target deck has no matching card")


def _run(scenario: str) -> GuoseObservation:
    runtime, recorder, _ids = _runtime({}, seats=(1, 2), book=_book(DaQiao))
    state = runtime.state
    used: set[CardId] = set()
    if scenario in {"non_diamond_no_offer", "forged_non_diamond_rejected"}:
        heart = _find_card(state, suit="heart", name="桃", exclude=used)
        state.move_cards((heart,), ZoneRef(ZoneKind.HAND, P1))
    if scenario in {
        "diamond_hand_commit_judge_heart",
        "revoked_no_offer",
        "duplicate_target_no_offer",
    }:
        diamond = _find_card(state, suit="diamond", name="杀", exclude=used)
        state.move_cards((diamond,), ZoneRef(ZoneKind.HAND, P1))
    if scenario == "diamond_equipment_offer_commit":
        weapon = _find_card(state, suit="diamond", name="诸葛连弩", exclude=used)
        state.move_cards((weapon,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    if scenario == "duplicate_target_no_offer":
        existing = _find_card(state, name=INDULGENCE, exclude=used)
        state.move_cards((existing,), ZoneRef(ZoneKind.JUDGE, P2))
    # A non-diamond card is kept in hand for the forged-request negative in every
    # scenario; it never creates a 国色 offer.
    heart = _find_card(state, suit="heart", name="桃", exclude=used)
    state.move_cards((heart,), ZoneRef(ZoneKind.HAND, P1))
    granted = scenario != "revoked_no_offer"
    if granted:
        _grant(state, P1, GUOSE)
    enter_play(runtime, 1, 1)
    rules = BasicCardRules(runtime)
    converted = [
        action
        for action in generate_play_actions(rules, P1).iter_actions()
        if isinstance(action, UseCardRequest)
        and action.name == INDULGENCE
        and action.source_skill == GUOSE
        and action.targets == (P2,)
    ]
    converted_targets = tuple(int(request.targets[0]) for request in converted)
    converted_materials = tuple(
        int(material) for request in converted for material in request.materials
    )
    committed_status: str | None = None
    use_logical_name: str | None = None
    use_source_skill: str | None = None
    card_judge_owner: int | None = None
    table_valid = True
    duplicate_offer_suppressed = True
    judged_name: str | None = None
    judged_skipped = False
    judged_discarded = False
    placed_card: CardId | None = None
    if converted:
        request = converted[0]
        placed_card = request.materials[0]
        execution = drive(runtime, use_card(rules, request))
        outcome = execution.outcome
        committed_status = outcome.status.value
        use_logical_name = outcome.use.logical.name
        use_source_skill = (
            None
            if outcome.use.logical.source_skill is None
            else str(outcome.use.logical.source_skill)
        )
        location = state.location_of(placed_card)
        if location is not None and location.kind.value == "judge" and location.owner is not None:
            card_judge_owner = int(location.owner)
        try:
            rules.table.validate()
        except RuleViolation:
            table_valid = False
        second = [
            action
            for action in generate_play_actions(rules, P1).iter_actions()
            if isinstance(action, UseCardRequest)
            and action.name == INDULGENCE
            and action.source_skill == GUOSE
            and action.targets == (P2,)
        ]
        duplicate_offer_suppressed = not second
        heart_judgment = _find_card(state, suit="heart", exclude=used)
        if heart_judgment in state.cards_in(DECK):
            state.move_cards((heart_judgment,), ZoneRef(ZoneKind.DISCARD))
        state.move_cards((heart_judgment,), ZoneRef(ZoneKind.DECK), placement="top")
        runtime.set_phase_context(1, P2, "judge")
        judgment_rules = TurnPhaseRules(runtime)
        phase_outcome = drive(runtime, judgment_rules.resolve_judge_phase(P2))
        if phase_outcome.resolutions:
            resolution = phase_outcome.resolutions[0]
            judged_name = resolution.name
            judged_skipped = resolution.skipped
        judged_discarded = placed_card in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    else:
        try:
            rules.table.validate()
        except RuleViolation:
            table_valid = False
    before = state.snapshot()
    before_records = len(recorder.records)
    try:
        drive(
            runtime,
            use_card(
                rules,
                UseCardRequest(
                    user=P1,
                    name=INDULGENCE,
                    materials=(heart,),
                    targets=(P2,),
                    source_skill=GUOSE,
                    source_instance=1,
                    reason="测试伪造国色转化",
                ),
            ),
        )
    except RuleViolation:
        forged_rejected = state.snapshot() == before and len(recorder.records) == before_records
    else:
        forged_rejected = False
    return GuoseObservation(
        scenario=scenario,
        converted_targets=converted_targets,
        converted_materials=converted_materials,
        committed_status=committed_status,
        use_logical_name=use_logical_name,
        use_source_skill=use_source_skill,
        card_judge_owner=card_judge_owner,
        table_valid=table_valid,
        duplicate_offer_suppressed=duplicate_offer_suppressed,
        judged_name=judged_name,
        judged_skipped=judged_skipped,
        judged_discarded=judged_discarded,
        forged_rejected_without_mutation=forged_rejected,
        invariants_clean=not state.invariant_violations(),
    )


def test_guose_production_scenarios_match_source_oracle() -> None:
    for scenario in _EXPECTED:
        observation = _run(scenario)
        assert _violations(observation) == set(), (scenario, observation)


def test_guose_oracle_rejects_counterfactual_mutations() -> None:
    valid = _run("diamond_hand_commit_judge_heart")
    assert "GQ1_OFFER_TARGETS" in _violations(replace(valid, converted_targets=()))
    assert "GQ1_OFFER_MATERIALS" in _violations(replace(valid, converted_materials=()))
    assert "GQ2_COMMIT_STATUS" in _violations(replace(valid, committed_status="nullified"))
    assert "GQ3_LOGICAL_NAME" in _violations(replace(valid, use_logical_name="杀"))
    assert "GQ4_SOURCE_SKILL" in _violations(replace(valid, use_source_skill=None))
    assert "GQ5_JUDGE_ZONE" in _violations(replace(valid, card_judge_owner=None))
    assert "GQ6_TABLE" in _violations(replace(valid, table_valid=False))
    assert "GQ7_DUPLICATE_TARGET" in _violations(replace(valid, duplicate_offer_suppressed=False))
    assert "GQ8_JUDGED_NAME" in _violations(replace(valid, judged_name="杀"))
    assert "GQ9_JUDGED_SKIP" in _violations(replace(valid, judged_skipped=True))
    assert "GQ10_JUDGED_DISCARD" in _violations(replace(valid, judged_discarded=False))
    assert "GQ11_FORGED_REJECTION" in _violations(
        replace(valid, forged_rejected_without_mutation=False)
    )
    assert "GQ12_INVARIANTS" in _violations(replace(valid, invariants_clean=False))


def test_daqiao_reference_class_compiles_guose_and_liuli() -> None:
    compiled = DaQiao.compile()
    definition = compiled.definition
    assert (definition.id, definition.name, definition.faction) == (
        "standard.da_qiao",
        "大乔",
        "吴",
    )
    assert definition.gender == "female" and definition.max_health == 3
    assert definition.skills == (GUOSE, LIULI)
    assert definition.initial_skills == (GUOSE, LIULI)
    assert len(compiled.skills) == 2
    guose = compiled.skills[0]
    assert (guose.display_name, guose.tags) == ("国色", frozenset())
    assert guose.view_as is not None and len(guose.triggers) == 0
    liuli = compiled.skills[1]
    assert (liuli.display_name, liuli.tags) == ("流离", frozenset())
    assert len(liuli.triggers) == 1
