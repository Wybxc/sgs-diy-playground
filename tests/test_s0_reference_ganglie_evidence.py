"""Full-duty evidence for standard/標 夏侯惇·刚烈.

The source table comes from bahamut-2018.3-16 sn=124 (standard/標 夏侯惇),
sn=118 H (once per damage event regardless of amount) and sn=112 topic 2
(step-wise execution of an event's executable effects). Every positive and
negative scenario runs through the production BasicCardRules / unified
domain interpreter paths.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from generals.xia_hou_dun import GANGLIE, XiahouDun
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import RuleContext
from sgs.rules.sdk import ContentRegistry, ExtensionPackage
from sgs.rules.standard_military.basic import SLASH, BasicCardRules, BasicUseStatus
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_s0_reference_general_evidence import _book, _grant, _runtime

P1, P2 = PlayerId(1), PlayerId(2)


class _GangliePolicy:
    def __init__(self, *, accept: bool = True, choose: str | None = None) -> None:
        self.accept = accept
        self.choose = choose

    def __call__(
        self, observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        del observation
        reason = request.context.reason
        if reason == f"{GANGLIE}/activate":
            assert view.kind == "options"
            assert [option.label for option in view.options] == ["发动【刚烈】", "不发动"]
            return pick(view.options[0 if self.accept else 1].handle)
        if reason == f"{GANGLIE}/choose_one":
            assert view.kind == "options"
            assert self.choose is not None
            return pick(
                next(option.handle for option in view.options if self.choose in option.label)
            )
        if reason == f"{GANGLIE}/discard":
            assert view.kind == "subset" and (view.minimum, view.maximum) == (2, 2)
            return Selection(
                "list",
                items=tuple(pick(option.handle) for option in view.options),
            )
        raise AssertionError(f"unexpected decision {reason}")


def _put_suit_on_top(state: GameState, *, suit: str) -> None:
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    selected = next(card for card in deck if state.cards[card].suit == suit)
    prefix = deck[: deck.index(selected)]
    if prefix:
        state.move_cards(prefix, ZoneRef(ZoneKind.DISCARD))
        state.move_cards(prefix, ZoneRef(ZoneKind.DECK))
    assert state.cards_in(ZoneRef(ZoneKind.DECK))[0] == selected


@dataclass(frozen=True, slots=True)
class GanglieObservation:
    scenario: str
    invocation_statuses: tuple[str, ...]
    decision_contexts: tuple[str, ...]
    judgment_suit: str | None
    judgment_attributed: bool
    nested_damage_count: int
    nested_damage_attributed: bool
    owner_health: int
    source_health: int
    owner_hand_count: int
    source_hand_count: int
    judgment_discarded: bool
    invariants_clean: bool


_EXPECTED_GANGLIE = {
    "source_discards_two": {
        "statuses": ("opportunity", "started", "committed", "completed"),
        "decisions": (
            f"{GANGLIE}/activate",
            f"{GANGLIE}/choose_one",
            f"{GANGLIE}/discard",
        ),
        "suit": "club",
        "nested": 0,
        "owner_hp": 3,
        "source_hp": 4,
        "owner_hand": 0,
        "source_hand": 0,
    },
    "source_takes_damage": {
        "statuses": ("opportunity", "started", "committed", "completed"),
        "decisions": (f"{GANGLIE}/activate", f"{GANGLIE}/choose_one"),
        "suit": "spade",
        "nested": 1,
        "owner_hp": 3,
        "source_hp": 3,
        "owner_hand": 0,
        "source_hand": 2,
    },
    "heart_judgment": {
        "statuses": ("opportunity", "started", "committed", "completed"),
        "decisions": (f"{GANGLIE}/activate",),
        "suit": "heart",
        "nested": 0,
        "owner_hp": 3,
        "source_hp": 4,
        "owner_hand": 0,
        "source_hand": 2,
    },
    "declined": {
        "statuses": ("opportunity", "started", "declined", "completed"),
        "decisions": (f"{GANGLIE}/activate",),
        "suit": None,
        "nested": 0,
        "owner_hp": 3,
        "source_hp": 4,
        "owner_hand": 0,
        "source_hand": 2,
    },
    "automatic_damage_without_two_cards": {
        "statuses": ("opportunity", "started", "committed", "completed"),
        "decisions": (f"{GANGLIE}/activate",),
        "suit": "club",
        "nested": 1,
        "owner_hp": 3,
        "source_hp": 3,
        "owner_hand": 0,
        "source_hand": 0,
    },
    "source_less_damage_judges_without_choice": {
        "statuses": ("opportunity", "started", "committed", "completed"),
        "decisions": (f"{GANGLIE}/activate",),
        "suit": "club",
        "nested": 0,
        "owner_hp": 3,
        "source_hp": 4,
        "owner_hand": 0,
        "source_hand": 0,
    },
    "two_damage_once": {
        "statuses": ("opportunity", "started", "committed", "completed"),
        "decisions": (f"{GANGLIE}/activate",),
        "suit": "heart",
        "nested": 0,
        "owner_hp": 2,
        "source_hp": 4,
        "owner_hand": 0,
        "source_hand": 0,
    },
}


def _ganglie_violations(observation: GanglieObservation) -> set[str]:
    violations: set[str] = set()
    expected = _EXPECTED_GANGLIE.get(observation.scenario)
    if expected is None:
        violations.add("G0_SCENARIO")
        return violations
    if observation.invocation_statuses != expected["statuses"]:
        violations.add("G1_INVOCATION")
    if observation.decision_contexts != expected["decisions"]:
        violations.add("G2_DECISIONS")
    if observation.judgment_suit != expected["suit"]:
        violations.add("G3_JUDGMENT_RESULT")
    if expected["suit"] is not None and not observation.judgment_attributed:
        violations.add("G3_JUDGMENT_ATTRIBUTION")
    if expected["suit"] is None and observation.judgment_suit is not None:
        violations.add("G3_DECLINE_NO_JUDGMENT")
    if observation.nested_damage_count != expected["nested"]:
        violations.add("G4_NESTED_DAMAGE")
    if expected["nested"] and not observation.nested_damage_attributed:
        violations.add("G4_DAMAGE_ATTRIBUTION")
    if (
        observation.owner_health != expected["owner_hp"]
        or observation.source_health != expected["source_hp"]
    ):
        violations.add("G5_HEALTH")
    if (
        observation.owner_hand_count != expected["owner_hand"]
        or observation.source_hand_count != expected["source_hand"]
    ):
        violations.add("G6_HANDS")
    if observation.judgment_suit is not None and not observation.judgment_discarded:
        violations.add("G7_JUDGMENT_DISCARD")
    if not observation.invariants_clean:
        violations.add("G8_INVARIANTS")
    return violations


def _observe_ganglie(
    *,
    scenario: str,
    state: GameState,
    recorder: Any,
) -> GanglieObservation:
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == GANGLIE
    ]
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    judgments = [event for event in events if str(event.timing) == "judgment"]
    judgment = judgments[0] if len(judgments) == 1 else None
    nested_damage = [
        event
        for event in events
        if str(event.timing) == "damage.before" and event.source_skill == GANGLIE
    ]
    judgment_card = None if judgment is None else judgment.payload.get("card")
    return GanglieObservation(
        scenario=scenario,
        invocation_statuses=tuple(record.status for record in invocations),
        decision_contexts=tuple(record.context for record in decisions),
        judgment_suit=None if judgment is None else str(judgment.payload.get("suit")),
        judgment_attributed=bool(
            judgment is not None
            and judgment.source_skill == GANGLIE
            and invocations
            and judgment.invocation_id == invocations[0].invocation_id
        ),
        nested_damage_count=len(nested_damage),
        nested_damage_attributed=all(
            event.source_skill == GANGLIE
            and invocations
            and event.invocation_id == invocations[0].invocation_id
            and event.payload.get("source") == int(P2)
            and event.payload.get("target") == int(P1)
            and event.payload.get("amount") == 1
            and event.payload.get("nature") == "normal"
            for event in nested_damage
        ),
        owner_health=state.players[P2].health,
        source_health=state.players[P1].health,
        owner_hand_count=len(state.hand(P2)),
        source_hand_count=len(state.hand(P1)),
        judgment_discarded=bool(
            judgment_card is not None and judgment_card in state.cards_in(ZoneRef(ZoneKind.DISCARD))
        ),
        invariants_clean=state.invariant_violations() == [],
    )


def _slash_ganglie(
    *,
    scenario: str,
    source_hand: tuple[str, ...],
    judgment_suit: str,
    accept: bool = True,
    choose: str | None = None,
) -> GanglieObservation:
    policy = _GangliePolicy(accept=accept, choose=choose)
    runtime, recorder, ids = _runtime(
        {1: source_hand, 2: ()},
        book=_book(XiahouDun),
        policy=ScriptedPolicy(policy),
    )
    state = runtime.state
    _grant(state, P2, GANGLIE)
    _put_suit_on_top(state, suit=judgment_suit)
    slash = ids[1][0]
    assert state.cards[slash].name == SLASH
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, BasicCardRules(runtime).use_slash(P1, slash, P2))
    assert outcome.status is BasicUseStatus.DAMAGED
    return _observe_ganglie(scenario=scenario, state=state, recorder=recorder)


def test_ganglie_full_duty_judgment_source_choice_and_source_less_paths_match_source_oracle() -> (
    None
):
    observations = [
        _slash_ganglie(
            scenario="source_discards_two",
            source_hand=(SLASH, "桃", "无中生有"),
            judgment_suit="club",
            choose="弃置两张手牌",
        ),
        _slash_ganglie(
            scenario="source_takes_damage",
            source_hand=(SLASH, "桃", "无中生有"),
            judgment_suit="spade",
            choose="受到",
        ),
        _slash_ganglie(
            scenario="heart_judgment",
            source_hand=(SLASH, "桃", "无中生有"),
            judgment_suit="heart",
        ),
        _slash_ganglie(
            scenario="declined",
            source_hand=(SLASH, "桃", "无中生有"),
            judgment_suit="club",
            accept=False,
        ),
        _slash_ganglie(
            scenario="automatic_damage_without_two_cards",
            source_hand=(SLASH,),
            judgment_suit="club",
        ),
    ]

    policy = _GangliePolicy(accept=True)
    runtime, recorder, _ids = _runtime(
        {1: (), 2: ()},
        book=_book(XiahouDun),
        policy=ScriptedPolicy(policy),
    )
    state = runtime.state
    _grant(state, P2, GANGLIE)
    _put_suit_on_top(state, suit="club")
    assert drive(runtime, RuleContext.wrap(runtime).damage(None, P2, 1)).dealt == 1
    observations.append(
        _observe_ganglie(
            scenario="source_less_damage_judges_without_choice",
            state=state,
            recorder=recorder,
        )
    )

    runtime, recorder, _ids = _runtime(
        {1: (), 2: ()},
        book=_book(XiahouDun),
        policy=ScriptedPolicy(policy),
    )
    state = runtime.state
    _grant(state, P2, GANGLIE)
    _put_suit_on_top(state, suit="heart")
    assert drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 2)).dealt == 2
    observations.append(
        _observe_ganglie(
            scenario="two_damage_once",
            state=state,
            recorder=recorder,
        )
    )
    assert len(observations) == 7
    assert all(_ganglie_violations(observation) == set() for observation in observations)


def test_ganglie_requires_owner_target_survival_and_held_grant() -> None:
    policy = _GangliePolicy(accept=True, choose="受到")
    runtime, recorder, _ids = _runtime(
        {1: (), 2: ()},
        book=_book(XiahouDun),
        policy=ScriptedPolicy(policy),
    )
    state = runtime.state
    _grant(state, P2, GANGLIE)
    drive(runtime, RuleContext.wrap(runtime).damage(P1, P1, 1))
    assert not [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == GANGLIE
    ]

    state.players[P2].health = 1
    drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1))
    assert not [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == GANGLIE
    ]
    assert state.players[P2].alive is False

    runtime2, recorder2, _ids = _runtime(
        {1: (), 2: ()},
        book=_book(XiahouDun),
        policy=ScriptedPolicy(policy),
    )
    drive(runtime2, RuleContext.wrap(runtime2).damage(P1, P2, 1))
    assert not [
        record
        for record in recorder2.records
        if isinstance(record, InvocationRecord) and record.skill == GANGLIE
    ]


def test_ganglie_oracle_rejects_counterfactual_mutations() -> None:
    valid = GanglieObservation(
        scenario="source_takes_damage",
        invocation_statuses=("opportunity", "started", "committed", "completed"),
        decision_contexts=(f"{GANGLIE}/activate", f"{GANGLIE}/choose_one"),
        judgment_suit="spade",
        judgment_attributed=True,
        nested_damage_count=1,
        nested_damage_attributed=True,
        owner_health=3,
        source_health=3,
        owner_hand_count=0,
        source_hand_count=2,
        judgment_discarded=True,
        invariants_clean=True,
    )
    assert _ganglie_violations(valid) == set()
    cases = [
        (replace(valid, scenario="unknown"), "G0_SCENARIO"),
        (replace(valid, invocation_statuses=("started", "completed")), "G1_INVOCATION"),
        (replace(valid, decision_contexts=()), "G2_DECISIONS"),
        (replace(valid, judgment_suit="heart"), "G3_JUDGMENT_RESULT"),
        (replace(valid, judgment_attributed=False), "G3_JUDGMENT_ATTRIBUTION"),
        (replace(valid, nested_damage_count=0), "G4_NESTED_DAMAGE"),
        (replace(valid, nested_damage_attributed=False), "G4_DAMAGE_ATTRIBUTION"),
        (replace(valid, source_health=4), "G5_HEALTH"),
        (replace(valid, source_hand_count=1), "G6_HANDS"),
        (replace(valid, judgment_discarded=False), "G7_JUDGMENT_DISCARD"),
        (replace(valid, invariants_clean=False), "G8_INVARIANTS"),
    ]
    for mutated, code in cases:
        assert code in _ganglie_violations(mutated)


def test_xiahou_dun_standard_definition_matches_source() -> None:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-ganglie-general",
            version="1",
            generals=(XiahouDun,),
        ),
        digest="d" * 64,
    )
    bundle = registry.resolve()
    definition = bundle.general("夏侯惇")
    assert (definition.id, definition.faction, definition.max_health) == (
        "standard.xia_hou_dun",
        "魏",
        4,
    )
    assert definition.skills == (GANGLIE,)
    skill = bundle.skill(GANGLIE)
    assert (skill.display_name, skill.tags) == ("刚烈", frozenset())


def test_xiahou_dun_definition_oracle_rejects_wrong_variant_mutations() -> None:
    @dataclass(frozen=True, slots=True)
    class DefinitionFact:
        name: str
        faction: str
        max_health: int
        skill_names: tuple[str, ...]
        tags: frozenset[object]

    def violations(fact: DefinitionFact) -> set[str]:
        errors: set[str] = set()
        if fact.name != "夏侯惇":
            errors.add("D0_NAME")
        if fact.faction != "魏":
            errors.add("D1_FACTION")
        if fact.max_health != 4:
            errors.add("D2_MAX_HEALTH")
        if fact.skill_names != ("刚烈",):
            errors.add("D3_SKILL_MEMBERSHIP")
        if fact.tags:
            errors.add("D4_LOCKED_CLASSIFICATION")
        return errors

    valid = DefinitionFact("夏侯惇", "魏", 4, ("刚烈",), frozenset())
    assert violations(valid) == set()
    for mutated, code in (
        (replace(valid, name="曹丕"), "D0_NAME"),
        (replace(valid, faction="蜀"), "D1_FACTION"),
        (replace(valid, max_health=3), "D2_MAX_HEALTH"),
        (replace(valid, skill_names=("刚烈", "清俭")), "D3_SKILL_MEMBERSHIP"),
        (replace(valid, tags=frozenset({"locked"})), "D4_LOCKED_CLASSIFICATION"),
    ):
        assert code in violations(mutated)
