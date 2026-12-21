"""Independent full-duty evidence for standard/標 郭嘉 遗计 and the full general.

Source: bahamut-2018.3-16 sn=124 standard/標 郭嘉 (Wei, male, maximum health
3) lists 天妒 and 遗计. 遗计 says that after taking 1 point of damage the owner
may put the top two cards of the draw pile face-down into the processing zone
(visible to the owner), then either give one card to another character and the
other to a character, or give both cards to one character. sn=118's post-damage
note says a 2-point damage event permits two activations of a "after taking
1 damage" skill. The oracle below derives decisions, movement batches, hands
and terminal behavior from those source conditions and scenario inputs.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import pytest

from generals.guo_jia import TIANDU, YIJI, GuoJia
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import RuleContext
from sgs.rules.outcome import GameDraw
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, SkillTag
from sgs.rules.standard_military.basic import BasicCardRules
from sgs.rules.standard_military.observation import build_production_observation
from tests.helpers import ScriptedPolicy, drive
from tests.test_s0_reference_general_evidence import _book, _grant, _runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
DECK = ZoneRef(ZoneKind.DECK)
PROCESSING = ZoneRef(ZoneKind.PROCESSING)
ACTIVATE_CONTEXT = f"{YIJI}/activate"
DISTRIBUTE_CONTEXT = f"{YIJI}/distribute"
ACTIVATE_LABELS = ("发动【遗计】", "不发动")
ACCEPT = ("opportunity", "started", "committed", "completed")
DECLINE = ("opportunity", "started", "declined", "completed")


class _YijiPolicy:
    def __init__(
        self,
        *,
        accepts: tuple[bool, ...],
        plans: tuple[tuple[str, ...], ...],
    ) -> None:
        self.accepts = list(accepts)
        self.plans = list(plans)
        self.decisions: list[tuple[str, tuple[str, ...]]] = []
        self.chosen_plans: list[str] = []
        self.activation_labels: list[tuple[str, ...]] = []

    def __call__(
        self, _observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        reason = request.context.reason
        labels = tuple(option.label for option in view.options)
        self.decisions.append((reason, labels))
        if reason == ACTIVATE_CONTEXT:
            assert view.kind == "options"
            assert labels == ACTIVATE_LABELS
            self.activation_labels.append(labels)
            accept = self.accepts.pop(0)
            return pick(view.options[0 if accept else 1].handle)
        if reason == DISTRIBUTE_CONTEXT:
            assert view.kind == "subset"
            assert (view.minimum, view.maximum) == (1, 1)
            spec = self.plans.pop(0)
            match = _matching_plan_option(labels, spec)
            self.chosen_plans.append(labels[match])
            return Selection("list", items=(pick(view.options[match].handle),))
        raise AssertionError(f"unexpected decision {reason}")


def _matching_plan_option(labels: tuple[str, ...], spec: tuple[str, ...]) -> int:
    if spec[0] == "all":
        target = spec[1]
        matches = [
            index
            for index, label in enumerate(labels)
            if label.count("交给") == 1 and label.endswith(f"交给{target}")
        ]
    else:
        _, first_name, first_target, second_name, second_target = spec
        matches = []
        for index, label in enumerate(labels):
            if label.count("交给") != 2:
                continue
            first_needle = f"交给{first_target}"
            if first_needle not in label:
                continue
            first_cut = label.index(first_needle)
            if (
                first_name in label[:first_cut]
                and second_name in label[first_cut:]
                and label.endswith(f"交给{second_target}")
            ):
                matches.append(index)
    assert len(matches) == 1, (spec, labels, matches)
    return matches[0]


@dataclass(frozen=True, slots=True)
class YijiObservation:
    scenario: str
    invocation_statuses: tuple[tuple[str, ...], ...]
    decision_reasons: tuple[str, ...]
    activation_labels: tuple[tuple[str, ...], ...]
    chosen_plans: tuple[str, ...]
    hands_slots: tuple[tuple[int, ...], tuple[int, ...], tuple[int, ...]] | None
    move_shape: tuple[tuple[tuple[int, str, str, int | None], ...], ...]
    deck_prefix_slots: tuple[int, ...]
    all_attributed: bool
    processing_empty: bool
    terminal_kind: str | None
    invariants_clean: bool


_EXPECTED: dict[str, dict[str, Any]] = {
    "accept_both_p2": {
        "statuses": (ACCEPT,),
        "reasons": (ACTIVATE_CONTEXT, DISTRIBUTE_CONTEXT),
        "activation_labels": (ACTIVATE_LABELS,),
        "plan_targets": (("seat-2",),),
        "hands": ((), (0, 1), ()),
        "moves": (
            ((0, "deck", "processing", None), (1, "deck", "processing", None)),
            ((0, "processing", "hand", 2), (1, "processing", "hand", 2)),
        ),
        "deck_prefix": (2, 3, 4),
        "terminal": None,
    },
    "accept_split_p2_p3": {
        "statuses": (ACCEPT,),
        "reasons": (ACTIVATE_CONTEXT, DISTRIBUTE_CONTEXT),
        "activation_labels": (ACTIVATE_LABELS,),
        "plan_targets": (("seat-2", "seat-3"),),
        "hands": ((), (0,), (1,)),
        "moves": (
            ((0, "deck", "processing", None), (1, "deck", "processing", None)),
            ((0, "processing", "hand", 2),),
            ((1, "processing", "hand", 3),),
        ),
        "deck_prefix": (2, 3, 4),
        "terminal": None,
    },
    "accept_both_self": {
        "statuses": (ACCEPT,),
        "reasons": (ACTIVATE_CONTEXT, DISTRIBUTE_CONTEXT),
        "activation_labels": (ACTIVATE_LABELS,),
        "plan_targets": (("seat-1",),),
        "hands": ((0, 1), (), ()),
        "moves": (
            ((0, "deck", "processing", None), (1, "deck", "processing", None)),
            ((0, "processing", "hand", 1), (1, "processing", "hand", 1)),
        ),
        "deck_prefix": (2, 3, 4),
        "terminal": None,
    },
    "decline": {
        "statuses": (DECLINE,),
        "reasons": (ACTIVATE_CONTEXT,),
        "activation_labels": (ACTIVATE_LABELS,),
        "plan_targets": (),
        "hands": ((), (), ()),
        "moves": (),
        "deck_prefix": (0, 1, 2),
        "terminal": None,
    },
    "two_damage_accept_twice": {
        "statuses": (ACCEPT, ACCEPT),
        "reasons": (ACTIVATE_CONTEXT, DISTRIBUTE_CONTEXT) * 2,
        "activation_labels": (ACTIVATE_LABELS, ACTIVATE_LABELS),
        "plan_targets": (("seat-1",), ("seat-1",)),
        "hands": ((0, 1, 2, 3), (), ()),
        "moves": (
            ((0, "deck", "processing", None), (1, "deck", "processing", None)),
            ((0, "processing", "hand", 1), (1, "processing", "hand", 1)),
            ((2, "deck", "processing", None), (3, "deck", "processing", None)),
            ((2, "processing", "hand", 1), (3, "processing", "hand", 1)),
        ),
        "deck_prefix": (4, 5, 6),
        "terminal": None,
    },
    "two_damage_decline_stops": {
        "statuses": (DECLINE,),
        "reasons": (ACTIVATE_CONTEXT,),
        "activation_labels": (ACTIVATE_LABELS,),
        "plan_targets": (),
        "hands": ((), (), ()),
        "moves": (),
        "deck_prefix": (0, 1, 2),
        "terminal": None,
    },
    "not_damage_target": {
        "statuses": (),
        "reasons": (),
        "activation_labels": (),
        "plan_targets": (),
        "hands": ((), (), ()),
        "moves": (),
        "deck_prefix": (0, 1, 2),
        "terminal": None,
    },
    "no_grant": {
        "statuses": (),
        "reasons": (),
        "activation_labels": (),
        "plan_targets": (),
        "hands": ((), (), ()),
        "moves": (),
        "deck_prefix": (0, 1, 2),
        "terminal": None,
    },
    "other_owner": {
        "statuses": (),
        "reasons": (),
        "activation_labels": (),
        "plan_targets": (),
        "hands": ((), (), ()),
        "moves": (),
        "deck_prefix": (0, 1, 2),
        "terminal": None,
    },
    "short_deck_draw": {
        "statuses": (("opportunity", "started", "committed", "terminated"),),
        "reasons": (ACTIVATE_CONTEXT,),
        "activation_labels": (ACTIVATE_LABELS,),
        "plan_targets": (),
        "hands": None,
        "moves": (),
        "deck_prefix": (0,),
        "terminal": "draw",
    },
}


def _violations(observation: YijiObservation) -> set[str]:
    expected = _EXPECTED.get(observation.scenario)
    if expected is None:
        return {"Y0_SCENARIO"}
    violations: set[str] = set()
    if observation.invocation_statuses != expected["statuses"]:
        violations.add("Y1_INVOCATION")
    if observation.decision_reasons != expected["reasons"]:
        violations.add("Y2_DECISIONS")
    if observation.activation_labels != expected["activation_labels"]:
        violations.add("Y3_LABELS")
    if len(observation.chosen_plans) != len(expected["plan_targets"]):
        violations.add("Y4_PLAN_COUNT")
    else:
        for plan, targets in zip(observation.chosen_plans, expected["plan_targets"], strict=True):
            if any(plan.count(target) != 1 for target in targets):
                violations.add("Y4_PLAN_TARGETS")
    if expected["hands"] is not None and observation.hands_slots != expected["hands"]:
        violations.add("Y5_HANDS")
    if observation.move_shape != expected["moves"]:
        violations.add("Y6_MOVES")
    if observation.deck_prefix_slots != expected["deck_prefix"]:
        violations.add("Y7_DECK")
    if not observation.all_attributed:
        violations.add("Y8_ATTRIBUTION")
    if not observation.processing_empty:
        violations.add("Y9_PROCESSING")
    if observation.terminal_kind != expected["terminal"]:
        violations.add("Y10_TERMINAL")
    if not observation.invariants_clean:
        violations.add("Y11_INVARIANTS")
    return violations


@dataclass(frozen=True, slots=True)
class _Scenario:
    source: int = 2
    target: int = 1
    amount: int = 1
    grant_to: int | None = 1
    accepts: tuple[bool, ...] = (True,)
    plans: tuple[tuple[str, ...], ...] = (("all", "seat-2"),)
    short_deck: bool = False


_SCENARIOS: dict[str, _Scenario] = {
    "accept_both_p2": _Scenario(),
    "accept_split_p2_p3": _Scenario(plans=(("split", "桃园结义", "seat-2", "万箭齐发", "seat-3"),)),
    "accept_both_self": _Scenario(plans=(("all", "seat-1"),)),
    "decline": _Scenario(accepts=(False,), plans=()),
    "two_damage_accept_twice": _Scenario(
        amount=2,
        accepts=(True, True),
        plans=(("all", "seat-1"), ("all", "seat-1")),
    ),
    "two_damage_decline_stops": _Scenario(amount=2, accepts=(False,), plans=()),
    "not_damage_target": _Scenario(target=3, accepts=(), plans=()),
    "no_grant": _Scenario(grant_to=None, accepts=(), plans=()),
    "other_owner": _Scenario(grant_to=3, accepts=(), plans=()),
    "short_deck_draw": _Scenario(accepts=(True,), plans=(), short_deck=True),
}


def _run(scenario: str) -> YijiObservation:
    spec = _SCENARIOS[scenario]
    policy = _YijiPolicy(accepts=spec.accepts, plans=spec.plans)
    runtime, recorder, _ids = _runtime(
        {1: (), 2: (), 3: ()},
        seats=(1, 2, 3),
        book=_book(GuoJia),
        policy=ScriptedPolicy(policy),
    )
    state = runtime.state
    initial_order = state.cards_in(DECK)
    slot_of = {card: index for index, card in enumerate(initial_order)}
    if spec.short_deck:
        state.move_cards(initial_order[1:], ZoneRef(ZoneKind.HAND, P3))
    if spec.grant_to is not None:
        _grant(state, PlayerId(spec.grant_to), YIJI)
    BasicCardRules(runtime)
    runtime.observer = build_production_observation
    drive(
        runtime,
        RuleContext(runtime).resolve_damage(
            PlayerId(spec.source),
            PlayerId(spec.target),
            spec.amount,
        ),
    )
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == YIJI
    ]
    invocation_ids: list[Any] = []
    statuses: list[list[str]] = []
    for record in invocations:
        if record.invocation_id not in invocation_ids:
            invocation_ids.append(record.invocation_id)
            statuses.append([])
        statuses[invocation_ids.index(record.invocation_id)].append(record.status)
    decisions = [
        record
        for record in recorder.records
        if isinstance(record, DecisionRecord) and record.source_skill == YIJI
    ]
    moved_events = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord)
        and record.timing == "cards_moved"
        and record.source_skill == YIJI
    ]
    attributed_records = [*decisions, *moved_events]
    all_attributed = all(
        record.invocation_id is not None and record.invocation_id in invocation_ids
        for record in attributed_records
    )
    move_shape = tuple(
        tuple(
            (
                slot_of[CardId(int(item["card"]))],
                str(item["from_kind"]),
                str(item["to_kind"]),
                None if item["to_owner"] is None else int(item["to_owner"]),
            )
            for item in record.payload["moves"]
        )
        for record in moved_events
    )
    hands_slots: tuple[tuple[int, ...], tuple[int, ...], tuple[int, ...]] | None
    if spec.short_deck:
        hands_slots = None
    else:
        hands_slots = (
            tuple(slot_of[card] for card in state.hand(P1)),
            tuple(slot_of[card] for card in state.hand(P2)),
            tuple(slot_of[card] for card in state.hand(P3)),
        )
    deck_prefix = tuple(slot_of[card] for card in state.cards_in(DECK)[:3] if card in slot_of)
    terminal_kind = "draw" if isinstance(runtime.terminal, GameDraw) else None
    return YijiObservation(
        scenario=scenario,
        invocation_statuses=tuple(tuple(item) for item in statuses),
        decision_reasons=tuple(record.context for record in decisions),
        activation_labels=tuple(policy.activation_labels),
        chosen_plans=tuple(policy.chosen_plans),
        hands_slots=hands_slots,
        move_shape=move_shape,
        deck_prefix_slots=deck_prefix,
        all_attributed=all_attributed,
        processing_empty=state.cards_in(PROCESSING) == (),
        terminal_kind=terminal_kind,
        invariants_clean=state.invariant_violations() == [],
    )


def test_yiji_production_scenarios_match_source_oracle() -> None:
    for scenario in _EXPECTED:
        observation = _run(scenario)
        assert _violations(observation) == set(), (scenario, observation)


def test_yiji_short_deck_draw_stops_before_moving_or_distributing() -> None:
    runtime, recorder, _ids = _runtime(
        {1: (), 2: (), 3: ()},
        seats=(1, 2, 3),
        book=_book(GuoJia),
        policy=ScriptedPolicy(_YijiPolicy(accepts=(True,), plans=())),
    )
    state = runtime.state
    original = state.cards_in(DECK)
    state.move_cards(original[1:], ZoneRef(ZoneKind.HAND, P3))
    _grant(state, P1, YIJI)
    BasicCardRules(runtime)
    drive(runtime, RuleContext(runtime).resolve_damage(P2, P1, 1))
    assert isinstance(runtime.terminal, GameDraw)
    assert state.cards_in(DECK) == (original[0],)
    assert state.cards_in(PROCESSING) == ()
    assert [
        record.context
        for record in recorder.records
        if isinstance(record, DecisionRecord) and record.source_skill == YIJI
    ] == [ACTIVATE_CONTEXT]
    assert state.invariant_violations() == []


def test_yiji_oracle_rejects_counterfactual_mutations() -> None:
    valid = _run("accept_both_p2")
    assert _violations(valid) == set()
    mutations = (
        (replace(valid, scenario="unknown"), "Y0_SCENARIO"),
        (replace(valid, invocation_statuses=(ACCEPT, ACCEPT)), "Y1_INVOCATION"),
        (replace(valid, decision_reasons=(ACTIVATE_CONTEXT,)), "Y2_DECISIONS"),
        (replace(valid, activation_labels=(("是", "否"),)), "Y3_LABELS"),
        (replace(valid, chosen_plans=()), "Y4_PLAN_COUNT"),
        (replace(valid, chosen_plans=("将牌交给seat-3",)), "Y4_PLAN_TARGETS"),
        (replace(valid, hands_slots=((0, 1), (), ())), "Y5_HANDS"),
        (replace(valid, move_shape=()), "Y6_MOVES"),
        (replace(valid, deck_prefix_slots=(0, 1, 2)), "Y7_DECK"),
        (replace(valid, all_attributed=False), "Y8_ATTRIBUTION"),
        (replace(valid, processing_empty=False), "Y9_PROCESSING"),
        (replace(valid, terminal_kind="draw"), "Y10_TERMINAL"),
        (replace(valid, invariants_clean=False), "Y11_INVARIANTS"),
    )
    for mutated, code in mutations:
        assert code in _violations(mutated)


@dataclass(frozen=True, slots=True)
class GuoJiaDefinitionFact:
    name: str
    faction: str
    max_health: int
    skill_ids: tuple[str, ...]
    skill_names: tuple[str, ...]
    tags: tuple[frozenset[SkillTag], ...]


def _definition_violations(fact: GuoJiaDefinitionFact) -> set[str]:
    violations: set[str] = set()
    if fact.name != "郭嘉":
        violations.add("GD1_NAME")
    if fact.faction != "魏":
        violations.add("GD2_FACTION")
    if fact.max_health != 3:
        violations.add("GD3_HEALTH")
    if fact.skill_ids != (str(TIANDU), str(YIJI)):
        violations.add("GD4_SKILLS")
    if fact.skill_names != ("天妒", "遗计"):
        violations.add("GD5_SKILL_NAMES")
    if fact.tags != (frozenset(), frozenset()):
        violations.add("GD6_TAGS")
    return violations


def test_guo_jia_full_definition_matches_source_oracle() -> None:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-yiji-definition",
            version="1",
            generals=(GuoJia,),
        ),
        digest="e" * 64,
    )
    bundle = registry.resolve()
    definition = bundle.general("郭嘉")
    fact = GuoJiaDefinitionFact(
        definition.name,
        definition.faction,
        definition.max_health,
        tuple(str(skill) for skill in definition.skills),
        tuple(bundle.skill(skill).display_name for skill in definition.skills),
        tuple(bundle.skill(skill).tags for skill in definition.skills),
    )
    assert fact.skill_ids == (str(TIANDU), str(YIJI))
    assert definition.initial_skills == (TIANDU, YIJI)
    assert definition.gender == "male"
    assert definition.skills == (TIANDU, YIJI)
    assert _definition_violations(fact) == set()
    for mutated, code in (
        (replace(fact, name="郭奉孝"), "GD1_NAME"),
        (replace(fact, faction="蜀"), "GD2_FACTION"),
        (replace(fact, max_health=4), "GD3_HEALTH"),
        (replace(fact, skill_ids=(str(TIANDU),)), "GD4_SKILLS"),
        (replace(fact, skill_names=("遗计", "天妒")), "GD5_SKILL_NAMES"),
        (
            replace(fact, tags=(frozenset(), frozenset({SkillTag.LOCKED}))),
            "GD6_TAGS",
        ),
    ):
        assert code in _definition_violations(mutated)


def test_guo_jia_compiled_skill_membership_is_complete() -> None:
    compiled = GuoJia.compile()
    assert [skill.display_name for skill in compiled.skills] == ["天妒", "遗计"]
    assert compiled.skills[0].tags == frozenset()
    assert compiled.skills[1].tags == frozenset()
    assert len(compiled.skills[0].triggers) == 1
    assert len(compiled.skills[1].triggers) == 1
    assert compiled.skills[1].triggers[0].pattern is not None


def test_yiji_policy_oracle_matching_plan_requires_unambiguous_label() -> None:
    with pytest.raises(AssertionError):
        _matching_plan_option(("ambiguous",), ("all", "seat-1"))
