"""Full-duty evidence for standard/標 张辽·突袭.

The source facts come from bahamut-2018.3-16 sn=124 (the labeled 标准/標
Zhang Liao entry and shared 突袭 wording), sn=115 (the draw-phase start
window), sn=110 (至多 X means a positive count no greater than X) and sn=112
(two-character settlement follows current-turn seat order). Production runs
use the real compiled general, DRAW_PHASE_START_SECOND, rated draw-count query,
generic SelectionSpec and hidden-hand ObtainHandCard paths.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from generals.zhang_liao import TU_XI, ZhangLiao
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord, RuleEffectRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import DRAW_PHASE_START_SECOND_EVENT
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, SkillTag
from sgs.rules.standard_military.phases import DRAW_PHASE, TurnPhaseRules
from tests.helpers import ScriptedPolicy, drive
from tests.test_s0_reference_general_evidence import (
    _book,
    _end_phase_rule_event,
    _grant,
    _runtime,
    _start_phase_event,
)

P1, P2, P3, P4 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4)
DECK = ZoneRef(ZoneKind.DECK)
PEACH = "桃"
EVADE = "闪"
SLASH = "杀"
ACTIVATE_CONTEXT = f"{TU_XI}/activate"
TARGETS_CONTEXT = f"{TU_XI}/targets"
ACTIVATE_LABELS = ("发动【突袭】", "不发动")
HIDDEN_TWO_LABELS = ("第1张暗置手牌", "第2张暗置手牌")
HIDDEN_ONE_LABELS = ("第1张暗置手牌",)


@dataclass(frozen=True, slots=True)
class TuxiObservation:
    scenario: str
    invocation_statuses: tuple[str, ...]
    decisions: tuple[tuple[int, str, tuple[str, ...]], ...]
    all_decisions_accepted: bool
    count_before_draw: int
    count_after_phase_end: int
    outcome_count: int
    drawn_count: int
    drawn_from_original_top: bool
    owner_hand_names: tuple[str, ...]
    owner_hand_count: int
    other_hand_names: tuple[tuple[int, tuple[str, ...]], ...]
    obtained_from: tuple[int, ...]
    rule_effect_actions: tuple[str, ...]
    invariants_clean: bool


EXPECTED_TUXI: dict[str, dict[str, Any]] = {
    "accepted_two_wrap": {
        "invocation_statuses": ("opportunity", "started", "committed", "completed"),
        "decisions": (
            (3, ACTIVATE_CONTEXT, ACTIVATE_LABELS),
            (3, TARGETS_CONTEXT, ("seat-4", "seat-1")),
            (3, f"{TU_XI}/card_4", HIDDEN_TWO_LABELS),
            (3, f"{TU_XI}/card_1", HIDDEN_ONE_LABELS),
        ),
        "count_before_draw": 0,
        "count_after_phase_end": 2,
        "outcome_count": 0,
        "drawn_count": 0,
        "owner_hand_names": (PEACH, SLASH, EVADE),
        "owner_hand_count": 3,
        "other_hand_names": ((1, ()), (2, ()), (4, (PEACH,))),
        "obtained_from": (4, 1),
        "rule_effect_actions": ("applied", "revoked"),
    },
    "accepted_one_of_three": {
        "invocation_statuses": ("opportunity", "started", "committed", "completed"),
        "decisions": (
            (1, ACTIVATE_CONTEXT, ACTIVATE_LABELS),
            (1, TARGETS_CONTEXT, ("seat-2", "seat-3", "seat-4")),
            (1, f"{TU_XI}/card_2", HIDDEN_TWO_LABELS),
        ),
        "count_before_draw": 0,
        "count_after_phase_end": 2,
        "outcome_count": 0,
        "drawn_count": 0,
        "owner_hand_names": (PEACH, SLASH),
        "owner_hand_count": 2,
        "other_hand_names": ((2, (PEACH,)), (3, (EVADE,)), (4, (SLASH,))),
        "obtained_from": (2,),
        "rule_effect_actions": ("applied", "revoked"),
    },
    "declined": {
        "invocation_statuses": ("opportunity", "started", "declined", "completed"),
        "decisions": ((1, ACTIVATE_CONTEXT, ACTIVATE_LABELS),),
        "count_before_draw": 2,
        "count_after_phase_end": 2,
        "outcome_count": 2,
        "drawn_count": 2,
        "owner_hand_names": None,
        "owner_hand_count": 3,
        "other_hand_names": ((2, (SLASH, PEACH)), (3, (EVADE,)), (4, (SLASH,))),
        "obtained_from": (),
        "rule_effect_actions": (),
    },
    "not_owner": {
        "invocation_statuses": (),
        "decisions": (),
        "count_before_draw": 2,
        "count_after_phase_end": 2,
        "outcome_count": 2,
        "drawn_count": 2,
        "owner_hand_names": None,
        "owner_hand_count": 3,
        "other_hand_names": ((2, (EVADE,)), (3, (SLASH,))),
        "obtained_from": (),
        "rule_effect_actions": (),
    },
    "no_candidate": {
        "invocation_statuses": (),
        "decisions": (),
        "count_before_draw": 2,
        "count_after_phase_end": 2,
        "outcome_count": 2,
        "drawn_count": 2,
        "owner_hand_names": None,
        "owner_hand_count": 3,
        "other_hand_names": ((2, ()),),
        "obtained_from": (),
        "rule_effect_actions": (),
    },
}


def _tuxi_violations(observation: TuxiObservation) -> set[str]:
    violations: set[str] = set()
    expected = EXPECTED_TUXI.get(observation.scenario)
    if expected is None:
        return {"T0_SCENARIO"}
    for field, code in (
        ("invocation_statuses", "T1_INVOCATION"),
        ("decisions", "T2_DECISIONS"),
        ("count_before_draw", "T3_ZERO_MODIFIER"),
        ("count_after_phase_end", "T4_PHASE_SCOPE"),
        ("outcome_count", "T5_DRAW_COUNT"),
        ("drawn_count", "T6_DRAWN_COUNT"),
        ("owner_hand_count", "T7_OWNER_HAND"),
        ("other_hand_names", "T8_OTHER_HANDS"),
        ("obtained_from", "T9_SETTLEMENT_ORDER"),
        ("rule_effect_actions", "T10_EFFECT_LIFECYCLE"),
    ):
        if getattr(observation, field) != expected[field]:
            violations.add(code)
    if not observation.all_decisions_accepted:
        violations.add("T2_DECISION_REJECTED")
    if not observation.drawn_from_original_top:
        violations.add("T6_DRAW_ORDER")
    expected_names = expected["owner_hand_names"]
    if expected_names is not None and observation.owner_hand_names != expected_names:
        violations.add("T7_OWNER_HAND_NAMES")
    if not observation.invariants_clean:
        violations.add("T11_INVARIANTS")
    return violations


class _TuxiPolicy:
    def __init__(
        self,
        *,
        accept: bool = True,
        selected_labels: tuple[str, ...] | None = None,
    ) -> None:
        self.accept = accept
        self.selected_labels = selected_labels

    def __call__(
        self, _observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        reason = request.context.reason
        if reason == ACTIVATE_CONTEXT:
            assert view.kind == "options"
            assert tuple(option.label for option in view.options) == ACTIVATE_LABELS
            return pick(view.options[0 if self.accept else 1].handle)
        if reason == TARGETS_CONTEXT:
            assert view.kind == "subset"
            assert view.minimum == 1 and view.maximum == min(2, len(view.options))
            by_label = {option.label: option.handle for option in view.options}
            wanted = (
                (view.options[0].label,) if self.selected_labels is None else self.selected_labels
            )
            assert all(label in by_label for label in wanted)
            return Selection("list", items=tuple(pick(by_label[label]) for label in wanted))
        if reason.startswith(f"{TU_XI}/card_"):
            assert view.kind == "options"
            labels = tuple(option.label for option in view.options)
            assert labels in {HIDDEN_ONE_LABELS, HIDDEN_TWO_LABELS}
            return pick(view.options[0].handle)
        raise AssertionError(f"unexpected decision {reason}")


def _names(runtime: Any, cards: tuple[int, ...]) -> tuple[str, ...]:
    return tuple(runtime.state.cards[card].name for card in cards)


def _observe_tuxi(scenario: str) -> TuxiObservation:
    hands: dict[int, tuple[str, ...]]
    seats: tuple[int, ...]
    selected_labels: tuple[str, ...] | None
    if scenario == "accepted_two_wrap":
        hands = {1: (EVADE,), 2: (), 3: (PEACH,), 4: (SLASH, PEACH)}
        seats = (1, 2, 3, 4)
        owner = P3
        accept = True
        selected_labels = ("seat-1", "seat-4")
    elif scenario == "accepted_one_of_three":
        hands = {1: (PEACH,), 2: (SLASH, PEACH), 3: (EVADE,), 4: (SLASH,)}
        seats = (1, 2, 3, 4)
        owner = P1
        accept = True
        selected_labels = ("seat-2",)
    elif scenario == "declined":
        hands = {1: (PEACH,), 2: (SLASH, PEACH), 3: (EVADE,), 4: (SLASH,)}
        seats = (1, 2, 3, 4)
        owner = P1
        accept = False
        selected_labels = None
    elif scenario == "not_owner":
        hands = {1: (PEACH,), 2: (EVADE,), 3: (SLASH,)}
        seats = (1, 2, 3)
        owner = P1
        accept = True
        selected_labels = None
    elif scenario == "no_candidate":
        hands = {1: (PEACH,), 2: ()}
        seats = (1, 2)
        owner = P1
        accept = True
        selected_labels = None
    else:
        raise AssertionError(scenario)
    grantee = P3 if scenario == "accepted_two_wrap" else (P2 if scenario == "not_owner" else P1)
    runtime, recorder, _ids = _runtime(
        hands,
        seats=seats,
        book=_book(ZhangLiao),
        policy=ScriptedPolicy(_TuxiPolicy(accept=accept, selected_labels=selected_labels)),
    )
    state = runtime.state
    _grant(state, grantee, TU_XI)
    rules = TurnPhaseRules(runtime)
    runtime.set_phase_context(1, owner, DRAW_PHASE)
    _start_phase_event(runtime, owner, DRAW_PHASE, timing=DRAW_PHASE_START_SECOND_EVENT)
    count_before = rules.context.queries.draw_count(owner)
    deck_before = state.cards_in(DECK)
    outcome = drive(runtime, rules.resolve_draw_phase(owner))
    drawn_from_top = outcome.drawn == deck_before[: len(outcome.drawn)]
    _end_phase_rule_event(runtime, owner)
    count_after = rules.context.queries.draw_count(owner)
    records = recorder.records
    invocations = [
        record
        for record in records
        if isinstance(record, InvocationRecord) and record.skill == TU_XI
    ]
    decisions = [record for record in records if isinstance(record, DecisionRecord)]
    decision_rows = tuple(
        (
            int(record.player),
            record.context,
            tuple(option.label for option in record.view.options),
        )
        for record in decisions
    )
    effects = [
        record
        for record in records
        if isinstance(record, RuleEffectRecord) and str(TU_XI) in record.source
    ]
    obtained_from: list[int] = []
    for record in records:
        if (
            isinstance(record, EventRecord)
            and record.timing == "cards_moved"
            and record.source_skill == TU_XI
            and str(record.payload.get("reason", "")).startswith("突袭：获得")
        ):
            for move in record.payload.get("moves", []):
                from_owner = move.get("from_owner")
                if isinstance(from_owner, int) and not isinstance(from_owner, bool):
                    obtained_from.append(from_owner)
    other_hands = tuple(
        (int(player), _names(runtime, state.hand(player)))
        for player in sorted(state.players)
        if player != owner
    )
    return TuxiObservation(
        scenario=scenario,
        invocation_statuses=tuple(record.status for record in invocations),
        decisions=decision_rows,
        all_decisions_accepted=all(record.accepted for record in decisions),
        count_before_draw=count_before,
        count_after_phase_end=count_after,
        outcome_count=outcome.count,
        drawn_count=len(outcome.drawn),
        drawn_from_original_top=drawn_from_top,
        owner_hand_names=_names(runtime, state.hand(owner)),
        owner_hand_count=len(state.hand(owner)),
        other_hand_names=other_hands,
        obtained_from=tuple(obtained_from),
        rule_effect_actions=tuple(record.action for record in effects),
        invariants_clean=not state.invariant_violations(),
    )


def test_tuxi_full_duty_production_scenarios_match_independent_source_oracle() -> None:
    for scenario in EXPECTED_TUXI:
        observation = _observe_tuxi(scenario)
        assert _tuxi_violations(observation) == set(), scenario


def test_tuxi_only_offers_at_owner_draw_phase_start_and_repeats_across_turns() -> None:
    runtime, recorder, _ids = _runtime(
        {1: (PEACH,), 2: (SLASH,), 3: (EVADE,)},
        seats=(1, 2, 3),
        book=_book(ZhangLiao),
        policy=ScriptedPolicy(_TuxiPolicy()),
    )
    state = runtime.state
    _grant(state, P1, TU_XI)
    rules = TurnPhaseRules(runtime)

    runtime.set_phase_context(1, P1, "play")
    _start_phase_event(runtime, P1, "play", timing=DRAW_PHASE_START_SECOND_EVENT)
    assert rules.context.queries.draw_count(P1) == 2
    assert not [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == TU_XI
    ]

    runtime.set_phase_context(1, P2, DRAW_PHASE)
    _start_phase_event(runtime, P2, DRAW_PHASE, timing=DRAW_PHASE_START_SECOND_EVENT)
    assert not [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == TU_XI
    ]

    runtime.set_phase_context(2, P1, DRAW_PHASE)
    _start_phase_event(runtime, P1, DRAW_PHASE, turn=2, timing=DRAW_PHASE_START_SECOND_EVENT)
    assert rules.context.queries.draw_count(P1) == 0
    first = drive(runtime, rules.resolve_draw_phase(P1))
    _end_phase_rule_event(runtime, P1)
    assert first.count == 0 and rules.context.queries.draw_count(P1) == 2
    assert _names(runtime, state.hand(P1)) == (PEACH, SLASH)

    runtime.set_phase_context(3, P1, DRAW_PHASE)
    _start_phase_event(runtime, P1, DRAW_PHASE, turn=3, timing=DRAW_PHASE_START_SECOND_EVENT)
    assert rules.context.queries.draw_count(P1) == 0
    second = drive(runtime, rules.resolve_draw_phase(P1))
    _end_phase_rule_event(runtime, P1)
    assert second.count == 0 and rules.context.queries.draw_count(P1) == 2
    assert _names(runtime, state.hand(P1)) == (PEACH, SLASH, EVADE)
    committed = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord)
        and record.skill == TU_XI
        and record.status == "committed"
    ]
    assert len(committed) == 2
    assert state.invariant_violations() == []


def test_tuxi_source_oracle_rejects_counterfactual_mutations() -> None:
    valid = _observe_tuxi("accepted_two_wrap")
    assert _tuxi_violations(valid) == set()
    assert "T2_DECISIONS" in _tuxi_violations(
        replace(
            valid,
            decisions=(
                valid.decisions[0],
                valid.decisions[1],
                valid.decisions[3],
                valid.decisions[2],
            ),
        )
    )
    assert "T9_SETTLEMENT_ORDER" in _tuxi_violations(replace(valid, obtained_from=(1, 4)))
    assert "T3_ZERO_MODIFIER" in _tuxi_violations(replace(valid, count_before_draw=2))
    assert "T7_OWNER_HAND_NAMES" in _tuxi_violations(
        replace(valid, owner_hand_names=(PEACH, EVADE, SLASH))
    )
    assert "T10_EFFECT_LIFECYCLE" in _tuxi_violations(
        replace(valid, rule_effect_actions=("applied",))
    )
    assert "T2_DECISION_REJECTED" in _tuxi_violations(replace(valid, all_decisions_accepted=False))


@dataclass(frozen=True, slots=True)
class ZhangLiaoSourceObservation:
    general_id: str
    name: str
    faction: str
    max_health: int
    initial_skills: tuple[Any, ...]
    skills: tuple[tuple[Any, str, frozenset[SkillTag]], ...]


def _metadata_violations(observation: ZhangLiaoSourceObservation) -> set[str]:
    violations: set[str] = set()
    if observation.general_id != "standard.zhang_liao":
        violations.add("G1_GENERAL_ID")
    if observation.name != "张辽":
        violations.add("G2_NAME")
    if observation.faction != "魏":
        violations.add("G3_FACTION")
    if observation.max_health != 4:
        violations.add("G4_MAX_HEALTH")
    if observation.initial_skills != (TU_XI,):
        violations.add("G5_INITIAL_SKILLS")
    if observation.skills != ((TU_XI, "突袭", frozenset()),):
        violations.add("G6_SKILL_DEFINITION")
    return violations


def _zhang_liao_metadata() -> ZhangLiaoSourceObservation:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-reference-zhang-liao",
            version="1",
            generals=(ZhangLiao,),
        ),
        digest="8" * 64,
    )
    definition = registry.resolve().general("张辽")
    compiled = ZhangLiao.compile()
    return ZhangLiaoSourceObservation(
        general_id=definition.id,
        name=definition.name,
        faction=definition.faction,
        max_health=definition.max_health,
        initial_skills=definition.initial_skills,
        skills=tuple((skill.id, skill.display_name, skill.tags) for skill in compiled.skills),
    )


def test_zhang_liao_metadata_matches_source_snapshot() -> None:
    assert _metadata_violations(_zhang_liao_metadata()) == set()


def test_zhang_liao_metadata_oracle_rejects_counterfactual_mutations() -> None:
    valid = _zhang_liao_metadata()
    assert _metadata_violations(valid) == set()
    assert "G2_NAME" in _metadata_violations(replace(valid, name="张辽（界）"))
    assert "G3_FACTION" in _metadata_violations(replace(valid, faction="蜀"))
    assert "G4_MAX_HEALTH" in _metadata_violations(replace(valid, max_health=3))
    assert "G5_INITIAL_SKILLS" in _metadata_violations(replace(valid, initial_skills=()))
    assert "G6_SKILL_DEFINITION" in _metadata_violations(
        replace(valid, skills=((TU_XI, "突袭", frozenset({SkillTag.LOCKED})),))
    )
