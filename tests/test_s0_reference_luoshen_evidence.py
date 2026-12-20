"""Full-duty evidence for standard/標 甄姬·洛神 and the complete Zhen Ji definition."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from generals.zhen_ji import LUOSHEN, QINGGUO, ZhenJi
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.state import GameState, SkillGrant, ZoneKind, ZoneRef
from sgs.rules.authoring import BoundPlayer, General, Skill, TriggerActivation
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from tests.helpers import ScriptedPolicy
from tests.test_s0_reference_general_evidence import (
    _book,
    _grant,
    _runtime,
    _start_phase_event,
)

P1, P2 = PlayerId(1), PlayerId(2)
BLACK_NAMES = ("决斗", "八卦阵")
RED_NAMES = ("桃", "无中生有")
JUDGMENT_DEATH = SkillId("test.luoshen_evidence.judgment_death")


class _JudgmentDeath(General):
    id = "test.luoshen_evidence.judgment_death_general"
    name = "judgment-death"
    faction = "test"
    max_health = 4

    death = Skill("判定中失去体力", id=JUDGMENT_DEATH)

    @death.trigger("judgment", activation=TriggerActivation.MANDATORY)
    async def collapse(self: BoundPlayer, event: Any) -> None:
        del event
        if self.alive:
            await self.lose_health(self.hp, message="测试：判定事件中死亡")


def _book_with_judgment_death() -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-luoshen-death",
            version="1",
            generals=(ZhenJi, _JudgmentDeath),
        ),
        digest="c" * 64,
    )
    return RuleBook(registry.resolve())


class _LuoshenPolicy:
    def __init__(self, *, activate: bool = True, repeats: tuple[bool, ...] = ()) -> None:
        self.activate = activate
        self.repeats = list(repeats)
        self.views: list[tuple[PlayerId, DecisionRequest, ChoiceView]] = []

    def __call__(
        self, observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        self.views.append((observation.observer, request, view))
        reason = request.context.reason
        if reason == f"{LUOSHEN}/activate":
            assert view.kind == "options"
            assert [option.label for option in view.options] == ["发动【洛神】", "不发动"]
            return pick(view.options[0 if self.activate else 1].handle)
        if reason == f"{LUOSHEN}/repeat":
            assert view.kind == "options"
            assert [option.label for option in view.options] == ["继续判定", "结束洛神"]
            assert self.repeats
            return pick(view.options[0 if self.repeats.pop(0) else 1].handle)
        raise AssertionError(f"unexpected decision {reason}")


def _runtime_with_deck_order(
    *,
    cards: tuple[str, ...],
    policy: _LuoshenPolicy,
    book: RuleBook | None = None,
) -> tuple[Any, Any, dict[int, tuple[CardId, ...]]]:
    runtime, recorder, ids = _runtime(
        {1: cards, 2: ()},
        book=_book(ZhenJi) if book is None else book,
        policy=ScriptedPolicy(policy),
    )
    state = runtime.state
    ordered = tuple(ids[1])
    state.move_cards(ordered, ZoneRef(ZoneKind.DECK), placement="top")
    return runtime, recorder, ids


@dataclass(frozen=True, slots=True)
class LuoshenObservation:
    scenario: str
    invocation_statuses: tuple[str, ...]
    decision_contexts: tuple[str, ...]
    judgment_suits: tuple[str, ...]
    all_decisions_attributed: bool
    judgments_attributed: bool
    black_hand_cards: tuple[str, ...]
    red_discard_cards: tuple[str, ...]
    remaining_top_suit: str | None
    processing_empty: bool
    invariants_clean: bool


_EXPECTED_LUOSHEN = {
    "black_black_red": {
        "statuses": ("opportunity", "started", "committed", "completed"),
        "decisions": (
            f"{LUOSHEN}/activate",
            f"{LUOSHEN}/repeat",
            f"{LUOSHEN}/repeat",
        ),
        "suits": ("spade", "spade", "heart"),
        "black": ("决斗", "八卦阵"),
        "red": ("桃",),
        "top": "heart",
    },
    "black_then_stop": {
        "statuses": ("opportunity", "started", "committed", "completed"),
        "decisions": (f"{LUOSHEN}/activate", f"{LUOSHEN}/repeat"),
        "suits": ("spade",),
        "black": ("决斗",),
        "red": (),
        "top": "spade",
    },
    "declined": {
        "statuses": ("opportunity", "started", "declined", "completed"),
        "decisions": (f"{LUOSHEN}/activate",),
        "suits": (),
        "black": (),
        "red": (),
        "top": "spade",
    },
    "red_first": {
        "statuses": ("opportunity", "started", "committed", "completed"),
        "decisions": (f"{LUOSHEN}/activate",),
        "suits": ("heart",),
        "black": (),
        "red": ("桃",),
        "top": "heart",
    },
}


def _luoshen_violations(observation: LuoshenObservation) -> set[str]:
    violations: set[str] = set()
    expected = _EXPECTED_LUOSHEN.get(observation.scenario)
    if expected is None:
        return {"L0_SCENARIO"}
    if observation.invocation_statuses != expected["statuses"]:
        violations.add("L1_INVOCATION")
    if observation.decision_contexts != expected["decisions"]:
        violations.add("L2_DECISIONS")
    if observation.judgment_suits != expected["suits"]:
        violations.add("L3_JUDGMENTS")
    if not observation.all_decisions_attributed or not observation.judgments_attributed:
        violations.add("L4_ATTRIBUTION")
    if observation.black_hand_cards != expected["black"]:
        violations.add("L5_BLACK_OBTAIN")
    if observation.red_discard_cards != expected["red"]:
        violations.add("L6_RED_DISCARD")
    if observation.remaining_top_suit != expected["top"]:
        violations.add("L7_REPEAT_BOUNDARY")
    if not observation.processing_empty:
        violations.add("L8_PROCESSING_CLOSED")
    if not observation.invariants_clean:
        violations.add("L9_INVARIANTS")
    return violations


def _luoshen_observation(
    *,
    scenario: str,
    state: GameState,
    recorder: Any,
) -> LuoshenObservation:
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == LUOSHEN
    ]
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    judgments = [
        event
        for event in events
        if str(event.timing) == "judgment" and event.source_skill == LUOSHEN
    ]
    invocation_id = invocations[0].invocation_id if invocations else None
    all_decisions_attributed = bool(decisions) and all(
        record.source_skill == LUOSHEN
        and record.player == P1
        and invocation_id is not None
        and record.invocation_id == invocation_id
        for record in decisions
    )
    judgments_attributed = all(
        event.source_skill == LUOSHEN
        and invocation_id is not None
        and event.invocation_id == invocation_id
        for event in judgments
    )
    black_hand_cards = tuple(state.cards[card].name for card in state.hand(P1))
    red_discard_cards = tuple(
        state.cards[card].name for card in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    )
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    return LuoshenObservation(
        scenario=scenario,
        invocation_statuses=tuple(record.status for record in invocations),
        decision_contexts=tuple(record.context for record in decisions),
        judgment_suits=tuple(str(event.payload.get("suit")) for event in judgments),
        all_decisions_attributed=all_decisions_attributed,
        judgments_attributed=judgments_attributed,
        black_hand_cards=black_hand_cards,
        red_discard_cards=red_discard_cards,
        remaining_top_suit=None if not deck else state.cards[deck[0]].suit,
        processing_empty=state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (),
        invariants_clean=state.invariant_violations() == [],
    )


def _run_luoshen(
    scenario: str,
    *,
    deck_order: tuple[str, ...],
    policy: _LuoshenPolicy,
) -> LuoshenObservation:
    runtime, recorder, _ids = _runtime_with_deck_order(cards=deck_order, policy=policy)
    state = runtime.state
    _grant(state, P1, LUOSHEN)
    runtime.set_phase_context(1, P1, "prepare")
    _start_phase_event(runtime, P1, "prepare")
    return _luoshen_observation(scenario=scenario, state=state, recorder=recorder)


def test_luoshen_full_duty_black_obtain_repeat_stop_and_red_discard_match_source_oracle() -> None:
    observations = [
        _run_luoshen(
            "black_black_red",
            deck_order=(*BLACK_NAMES, *RED_NAMES),
            policy=_LuoshenPolicy(activate=True, repeats=(True, True)),
        ),
        _run_luoshen(
            "black_then_stop",
            deck_order=(*BLACK_NAMES, *RED_NAMES),
            policy=_LuoshenPolicy(activate=True, repeats=(False,)),
        ),
        _run_luoshen(
            "declined",
            deck_order=(*BLACK_NAMES, *RED_NAMES),
            policy=_LuoshenPolicy(activate=False),
        ),
        _run_luoshen(
            "red_first",
            deck_order=(*RED_NAMES, *BLACK_NAMES),
            policy=_LuoshenPolicy(activate=True),
        ),
    ]
    assert all(_luoshen_violations(observation) == set() for observation in observations)


def test_luoshen_scope_requires_owner_prepare_phase_survival_and_grant() -> None:
    for phase, actor, grant in (
        ("play", P1, True),
        ("prepare", P2, True),
        ("prepare", P1, False),
    ):
        policy = _LuoshenPolicy(activate=True, repeats=(True,))
        runtime, recorder, _ids = _runtime_with_deck_order(
            cards=(*BLACK_NAMES, *RED_NAMES),
            policy=policy,
        )
        state = runtime.state
        if grant:
            _grant(state, P1, LUOSHEN)
        runtime.set_phase_context(1, actor, phase)
        _start_phase_event(runtime, actor, phase)
        assert not [
            record
            for record in recorder.records
            if isinstance(record, InvocationRecord) and record.skill == LUOSHEN
        ]
        assert policy.views == []
        assert state.hand(P1) == ()

    policy = _LuoshenPolicy(activate=True)
    runtime, recorder, _ids = _runtime_with_deck_order(
        cards=(*BLACK_NAMES, *RED_NAMES),
        policy=policy,
    )
    state = runtime.state
    _grant(state, P1, LUOSHEN)
    state.players[P1].alive = False
    runtime.set_phase_context(1, P2, "prepare")
    _start_phase_event(runtime, P2, "prepare")
    assert not [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == LUOSHEN
    ]


def test_luoshen_nested_death_closes_judgment_card_without_obtain_or_repeat() -> None:
    policy = _LuoshenPolicy(activate=True)
    runtime, recorder, _ids = _runtime_with_deck_order(
        cards=(*BLACK_NAMES, *RED_NAMES),
        policy=policy,
        book=_book_with_judgment_death(),
    )
    state = runtime.state
    state.players[P1].skills.extend((SkillGrant(1, LUOSHEN), SkillGrant(2, JUDGMENT_DEATH)))
    runtime.set_phase_context(1, P1, "prepare")

    _start_phase_event(runtime, P1, "prepare")

    assert not state.players[P1].alive
    assert state.hand(P1) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    discard = state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert tuple(state.cards[card].name for card in discard) == (BLACK_NAMES[0],)
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert [record.context for record in decisions] == [f"{LUOSHEN}/activate"]
    assert state.invariant_violations() == []


def test_luoshen_oracle_rejects_counterfactual_mutations() -> None:
    valid = LuoshenObservation(
        scenario="black_then_stop",
        invocation_statuses=("opportunity", "started", "committed", "completed"),
        decision_contexts=(f"{LUOSHEN}/activate", f"{LUOSHEN}/repeat"),
        judgment_suits=("spade",),
        all_decisions_attributed=True,
        judgments_attributed=True,
        black_hand_cards=("决斗",),
        red_discard_cards=(),
        remaining_top_suit="spade",
        processing_empty=True,
        invariants_clean=True,
    )
    assert _luoshen_violations(valid) == set()
    cases = [
        (replace(valid, scenario="unknown"), "L0_SCENARIO"),
        (replace(valid, invocation_statuses=("started", "completed")), "L1_INVOCATION"),
        (replace(valid, decision_contexts=()), "L2_DECISIONS"),
        (replace(valid, judgment_suits=("heart",)), "L3_JUDGMENTS"),
        (replace(valid, all_decisions_attributed=False), "L4_ATTRIBUTION"),
        (replace(valid, judgments_attributed=False), "L4_ATTRIBUTION"),
        (replace(valid, black_hand_cards=()), "L5_BLACK_OBTAIN"),
        (replace(valid, red_discard_cards=("桃",)), "L6_RED_DISCARD"),
        (replace(valid, remaining_top_suit="heart"), "L7_REPEAT_BOUNDARY"),
        (replace(valid, processing_empty=False), "L8_PROCESSING_CLOSED"),
        (replace(valid, invariants_clean=False), "L9_INVARIANTS"),
    ]
    for mutated, code in cases:
        assert code in _luoshen_violations(mutated)


def _check_zhen_ji_definition(
    *,
    name: str,
    faction: str,
    max_health: int,
    skills: tuple[str, ...],
    tags: tuple[frozenset[str], ...],
) -> set[str]:
    errors: set[str] = set()
    if name != "甄姬":
        errors.add("D1_NAME")
    if faction != "魏":
        errors.add("D2_FACTION")
    if max_health != 3:
        errors.add("D3_MAX_HEALTH")
    if skills != ("倾国", "洛神"):
        errors.add("D4_SKILLS")
    if tags != (frozenset(), frozenset()):
        errors.add("D5_TAGS")
    return errors


def test_luoshen_definition_and_skill_bindings_match_source() -> None:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-zhenji-general",
            version="1",
            generals=(ZhenJi,),
        ),
        digest="d" * 64,
    )
    bundle = registry.resolve()
    definition = bundle.general("甄姬")
    assert (definition.id, definition.faction, definition.max_health) == (
        "standard.zhen_ji",
        "魏",
        3,
    )
    assert definition.skills == (QINGGUO, LUOSHEN)
    assert bundle.skill(QINGGUO).display_name == "倾国"
    assert bundle.skill(QINGGUO).tags == frozenset()
    assert bundle.skill(LUOSHEN).display_name == "洛神"
    assert bundle.skill(LUOSHEN).tags == frozenset()
    observed = (
        "甄姬",
        "魏",
        3,
        tuple(bundle.skill(skill).display_name for skill in definition.skills),
        tuple(bundle.skill(skill).tags for skill in definition.skills),
    )
    assert (
        _check_zhen_ji_definition(
            name=observed[0],
            faction=observed[1],
            max_health=observed[2],
            skills=observed[3],
            tags=observed[4],
        )
        == set()
    )
    for mutated, code in (
        (
            _check_zhen_ji_definition(
                name="甄洛", faction="魏", max_health=3, skills=observed[3], tags=observed[4]
            ),
            "D1_NAME",
        ),
        (
            _check_zhen_ji_definition(
                name="甄姬", faction="蜀", max_health=3, skills=observed[3], tags=observed[4]
            ),
            "D2_FACTION",
        ),
        (
            _check_zhen_ji_definition(
                name="甄姬", faction="魏", max_health=4, skills=observed[3], tags=observed[4]
            ),
            "D3_MAX_HEALTH",
        ),
        (
            _check_zhen_ji_definition(
                name="甄姬", faction="魏", max_health=3, skills=("洛神",), tags=(frozenset(),)
            ),
            "D4_SKILLS",
        ),
        (
            _check_zhen_ji_definition(
                name="甄姬",
                faction="魏",
                max_health=3,
                skills=observed[3],
                tags=(frozenset(), frozenset({"locked"})),
            ),
            "D5_TAGS",
        ),
    ):
        assert code in mutated


def test_zhen_ji_definition_oracle_rejects_wrong_variant_mutations() -> None:
    @dataclass(frozen=True, slots=True)
    class DefinitionFact:
        name: str
        faction: str
        max_health: int
        skill_names: tuple[str, ...]
        tags: frozenset[object]

    def violations(fact: DefinitionFact) -> set[str]:
        errors: set[str] = set()
        if fact.name != "甄姬":
            errors.add("D0_NAME")
        if fact.faction != "魏":
            errors.add("D1_FACTION")
        if fact.max_health != 3:
            errors.add("D2_MAX_HEALTH")
        if fact.skill_names != ("倾国", "洛神"):
            errors.add("D3_SKILL_MEMBERSHIP")
        if fact.tags:
            errors.add("D4_LOCKED_CLASSIFICATION")
        return errors

    valid = DefinitionFact("甄姬", "魏", 3, ("倾国", "洛神"), frozenset())
    assert violations(valid) == set()
    for mutated, code in (
        (replace(valid, name="司马懿"), "D0_NAME"),
        (replace(valid, faction="蜀"), "D1_FACTION"),
        (replace(valid, max_health=4), "D2_MAX_HEALTH"),
        (replace(valid, skill_names=("倾国",)), "D3_SKILL_MEMBERSHIP"),
        (replace(valid, tags=frozenset({"locked"})), "D4_LOCKED_CLASSIFICATION"),
    ):
        assert code in violations(mutated)
