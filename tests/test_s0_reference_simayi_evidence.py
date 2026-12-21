"""Full-duty evidence for standard/標 司马懿·反馈 and 鬼才.

The independent expectations come from ``bahamut-2018.3-16`` sn=124
(standard/標 Sima Yi), sn=118 G (pre-result judgment replacement) and
sn=110/sn=115/sn=117/sn=118 (phase, material, card-use and dying contexts).
All scenarios use the real compiled general, production BasicCardRules and
unified interpreter; the test-local oracles do not call production helpers.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, replace
from typing import Any

from generals.si_ma_yi import FANKUI, GUICAI, SiMaYi
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import RuleContext
from sgs.rules.fixture.package import fixture_bundle
from sgs.rules.standard_military.basic import (
    BasicCardRules,
    BasicUseStatus,
)
from sgs.rules.standard_military.capabilities import BAGUA_REASON
from sgs.trace.serde import view_to_dict
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_s0_reference_general_evidence import _book, _runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
DECK = ZoneRef(ZoneKind.DECK)
DISCARD = ZoneRef(ZoneKind.DISCARD)
PROCESSING = ZoneRef(ZoneKind.PROCESSING)
BAGUA = "八卦阵"
SLASH = "杀"


class _SimaPolicy:
    """Deterministic policy with explicit per-decision choices used by oracles."""

    def __init__(
        self,
        *,
        feedback: bool = True,
        feedback_choice: str = "hand",
        guicai: bool = True,
        guicai_choice: str = "first",
        bagua: bool = True,
    ) -> None:
        self.feedback = feedback
        self.feedback_choice = feedback_choice
        self.guicai = guicai
        self.guicai_choice = guicai_choice
        self.bagua = bagua
        self.views: dict[str, ChoiceView] = {}

    def __call__(
        self, observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        del observation
        reason = request.context.reason
        self.views[reason] = view
        if reason in {
            f"{FANKUI}/activate",
            f"{GUICAI}/activate",
        }:
            enabled = self.feedback if reason.startswith(str(FANKUI)) else self.guicai
            return pick(view.options[0 if enabled else 1].handle)
        if reason == BAGUA_REASON:
            return pick(view.options[0 if self.bagua else 1].handle)
        if reason == f"{FANKUI}/card":
            assert view.kind == "subset"
            label = (
                "装备区"
                if self.feedback_choice == "equipment"
                else "判定区"
                if self.feedback_choice == "judge"
                else "暗置手牌"
            )
            option = next(option for option in view.options if label in option.label)
            return Selection("list", items=(pick(option.handle),))
        if reason == f"{GUICAI}/replace":
            assert view.kind == "subset"
            selected = view.options[-1] if self.guicai_choice == "last" else view.options[0]
            return Selection("list", items=(pick(selected.handle),))
        raise AssertionError(f"unexpected decision {reason}")


def _card(
    state: Any,
    *,
    name: str | None = None,
    suit: str | None = None,
    red: bool | None = None,
    exclude: set[CardId] | None = None,
) -> CardId:
    excluded = set() if exclude is None else exclude
    for card in state.cards_in(DECK):
        if card in excluded:
            continue
        face = state.cards[card]
        if name is not None and face.name != name:
            continue
        if suit is not None and face.suit != suit:
            continue
        if red is not None and (face.suit in {"heart", "diamond"}) != red:
            continue
        return card
    raise AssertionError("target deck has no matching card")


def _put_hand(state: Any, player: PlayerId, card: CardId) -> None:
    state.move_cards((card,), ZoneRef(ZoneKind.HAND, player))


def _put_equipment(state: Any, player: PlayerId, card: CardId) -> None:
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))


def _put_top(state: Any, card: CardId) -> None:
    if card in state.cards_in(DECK):
        state.move_cards((card,), DISCARD)
    state.move_cards((card,), DECK, placement="top")


def _simayi_runtime(
    policy: _SimaPolicy, *, seats: tuple[int, ...] = (1, 2)
) -> tuple[Any, BasicCardRules, Any, Any]:
    runtime, recorder, _ids = _runtime(
        {},
        seats=seats,
        book=_book(SiMaYi),
        policy=ScriptedPolicy(policy),
    )
    state = runtime.state
    state.players[P2].health = 3
    state.players[P2].max_health = 3
    state.players[P2].skills.extend((SkillGrant(1, FANKUI), SkillGrant(2, GUICAI)))
    rules = BasicCardRules(runtime)
    return runtime, rules, recorder, state


@dataclass(frozen=True, slots=True)
class FeedbackObservation:
    scenario: str
    invocation_statuses: tuple[str, ...]
    decisions: tuple[str, ...]
    decision_attributed: bool
    health_after: int
    target_gained: int
    source_hand_before: int
    source_hand_after: int
    source_equipment_before: int
    source_equipment_after: int
    hidden_choice_only: bool
    damage_source: PlayerId | None
    damage_target: PlayerId | None
    damage_amount: int | None
    invariants_clean: bool


_EXPECTED_FEEDBACK = {
    "hand": {
        "statuses": ("opportunity", "started", "committed", "completed"),
        "decisions": (f"{FANKUI}/activate", f"{FANKUI}/card"),
        "health": 2,
        "gained": 1,
        "source_hand_after": 0,
        "source_equipment_after": 0,
        "hidden": True,
    },
    "equipment": {
        "statuses": ("opportunity", "started", "committed", "completed"),
        "decisions": (f"{FANKUI}/activate", f"{FANKUI}/card"),
        "health": 2,
        "gained": 1,
        "source_hand_after": 1,
        "source_equipment_after": 0,
        "hidden": False,
    },
    "declined": {
        "statuses": ("opportunity", "started", "declined", "completed"),
        "decisions": (f"{FANKUI}/activate",),
        "health": 2,
        "gained": 0,
        "source_hand_after": 1,
        "source_equipment_after": 0,
        "hidden": False,
    },
    "two_damage_once": {
        "statuses": ("opportunity", "started", "committed", "completed"),
        "decisions": (f"{FANKUI}/activate", f"{FANKUI}/card"),
        "health": 1,
        "gained": 1,
        "source_hand_after": 0,
        "source_equipment_after": 0,
        "hidden": True,
    },
    "no_source_cards": {
        "statuses": (),
        "decisions": (),
        "health": 2,
        "gained": 0,
        "source_hand_after": 0,
        "source_equipment_after": 0,
        "hidden": False,
    },
    "source_less": {
        "statuses": (),
        "decisions": (),
        "health": 2,
        "gained": 0,
        "source_hand_after": 1,
        "source_equipment_after": 0,
        "hidden": False,
    },
    "other_target": {
        "statuses": (),
        "decisions": (),
        "health": 3,
        "gained": 0,
        "source_hand_after": 1,
        "source_equipment_after": 0,
        "hidden": False,
    },
}


def _feedback_violations(observation: FeedbackObservation) -> set[str]:
    violations: set[str] = set()
    expected = _EXPECTED_FEEDBACK.get(observation.scenario)
    if expected is None:
        return {"F0_SCENARIO"}
    if observation.invocation_statuses != expected["statuses"]:
        violations.add("F1_INVOCATION")
    if observation.decisions != expected["decisions"]:
        violations.add("F2_DECISIONS")
    if observation.decisions and not observation.decision_attributed:
        violations.add("F2_ATTRIBUTION")
    if observation.health_after != expected["health"]:
        violations.add("F3_HEALTH")
    if observation.target_gained != expected["gained"]:
        violations.add("F4_MATERIAL_TRANSFER")
    if observation.source_hand_after != expected["source_hand_after"]:
        violations.add("F4_MATERIAL_TRANSFER")
    if observation.source_equipment_after != expected["source_equipment_after"]:
        violations.add("F4_MATERIAL_TRANSFER")
    if observation.hidden_choice_only != expected["hidden"]:
        violations.add("F5_HIDDEN_INFO")
    if observation.scenario in {"hand", "equipment", "declined", "two_damage_once"} and (
        observation.damage_source != P1
        or observation.damage_target != P2
        or observation.damage_amount not in {1, 2}
    ):
        violations.add("F6_DAMAGE")
    if not observation.invariants_clean:
        violations.add("F7_INVARIANTS")
    return violations


def _feedback_observation(
    *,
    scenario: str,
    state: Any,
    recorder: Any,
    policy: _SimaPolicy,
    damage_source: PlayerId | None,
    damage_target: PlayerId | None,
    damage_amount: int | None,
    source_hand_before: int,
    source_equipment_before: int,
) -> FeedbackObservation:
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == FANKUI
    ]
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    invocation_id = invocations[0].invocation_id if invocations else None
    attributed = all(
        record.source_skill == FANKUI
        and record.player == P2
        and invocation_id is not None
        and record.invocation_id == invocation_id
        for record in decisions
    )
    hand_view = policy.views.get(f"{FANKUI}/card")
    hidden = False
    if hand_view is not None:
        labels = [option.label for option in hand_view.options]
        serialized = json.dumps(view_to_dict(hand_view), ensure_ascii=False, sort_keys=True)
        hidden = bool(labels) and all("暗置手牌" in label for label in labels)
        hidden = hidden and all(
            word not in serialized for word in ("杀", "桃", "闪", "无中生有", "装备区：")
        )
        hidden = hidden and all(option.action is None for option in hand_view.options)
    return FeedbackObservation(
        scenario=scenario,
        invocation_statuses=tuple(record.status for record in invocations),
        decisions=tuple(record.context for record in decisions),
        decision_attributed=attributed,
        health_after=state.players[P2].health,
        target_gained=len(state.hand(P2)),
        source_hand_before=source_hand_before,
        source_hand_after=len(state.hand(P1)),
        source_equipment_before=source_equipment_before,
        source_equipment_after=len(state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1))),
        hidden_choice_only=hidden,
        damage_source=damage_source,
        damage_target=damage_target,
        damage_amount=damage_amount,
        invariants_clean=state.invariant_violations() == [],
    )


def _run_feedback_slash(
    scenario: str,
    *,
    policy: _SimaPolicy,
    with_equipment: bool = False,
    extra_hand: bool = True,
) -> tuple[FeedbackObservation, Any]:
    runtime, rules, recorder, state = _simayi_runtime(policy)
    slash = _card(state, name=SLASH)
    _put_hand(state, P1, slash)
    if extra_hand:
        _put_hand(state, P1, _card(state, name="桃", exclude={slash}))
    if with_equipment:
        _put_equipment(state, P1, _card(state, name=BAGUA, exclude={slash}))
    hand_before = len(state.hand(P1))
    equipment_before = len(state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)))
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, rules.use_slash(P1, slash, P2))
    damage = outcome.damage
    observation = _feedback_observation(
        scenario=scenario,
        state=state,
        recorder=recorder,
        policy=policy,
        damage_source=P1 if damage is not None else None,
        damage_target=P2 if damage is not None else None,
        damage_amount=None if damage is None else damage.dealt,
        source_hand_before=hand_before,
        source_equipment_before=equipment_before,
    )
    return observation, outcome


def _run_feedback_direct(
    scenario: str,
    *,
    policy: _SimaPolicy,
    source: PlayerId | None,
    target: PlayerId,
    amount: int,
    source_cards: tuple[str, ...] = (),
    seats: tuple[int, ...] = (1, 2),
) -> FeedbackObservation:
    runtime, rules, recorder, state = _simayi_runtime(policy, seats=seats)
    for name in source_cards:
        _put_hand(state, P1, _card(state, name=name, exclude=set(state.hand(P1))))
    hand_before = len(state.hand(P1))
    equipment_before = len(state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)))
    outcome = drive(runtime, rules.context.resolve_damage(source, target, amount))
    return _feedback_observation(
        scenario=scenario,
        state=state,
        recorder=recorder,
        policy=policy,
        damage_source=source,
        damage_target=target,
        damage_amount=outcome.dealt,
        source_hand_before=hand_before,
        source_equipment_before=equipment_before,
    )


def test_simayi_reference_metadata_matches_independent_source_table() -> None:
    bundle = fixture_bundle()
    definition = bundle.general("司马懿")
    assert (
        definition.id,
        definition.name,
        definition.faction,
        definition.gender,
        definition.max_health,
    ) == ("standard.si_ma_yi", "司马懿", "魏", "male", 3)
    assert definition.skills == (FANKUI, GUICAI)
    assert definition.initial_skills == (FANKUI, GUICAI)
    compiled = SiMaYi.compile()
    assert compiled.definition == definition
    assert {skill.id for skill in compiled.skills} == {FANKUI, GUICAI}
    assert all(not skill.tags for skill in compiled.skills)

    mutated = replace(definition, faction="蜀")
    assert mutated != definition
    assert replace(definition, skills=(GUICAI,)) != definition
    assert replace(definition, initial_skills=(GUICAI,)) != definition
    assert replace(definition, max_health=4) != definition


def test_fankui_production_scenarios_match_independent_source_oracle() -> None:
    observations: list[FeedbackObservation] = []
    accepted, accepted_outcome = _run_feedback_slash(
        "hand", policy=_SimaPolicy(feedback_choice="hand")
    )
    assert accepted_outcome.status is BasicUseStatus.DAMAGED
    observations.append(accepted)

    equipment, equipment_outcome = _run_feedback_slash(
        "equipment",
        policy=_SimaPolicy(feedback_choice="equipment"),
        with_equipment=True,
    )
    assert equipment_outcome.status is BasicUseStatus.DAMAGED
    observations.append(equipment)

    declined, _ = _run_feedback_slash("declined", policy=_SimaPolicy(feedback=False))
    observations.append(declined)

    no_cards, _ = _run_feedback_slash("no_source_cards", policy=_SimaPolicy(), extra_hand=False)
    observations.append(no_cards)

    direct = _run_feedback_direct(
        "two_damage_once",
        policy=_SimaPolicy(feedback_choice="hand"),
        source=P1,
        target=P2,
        amount=2,
        source_cards=("桃",),
    )
    observations.append(direct)

    source_less = _run_feedback_direct(
        "source_less",
        policy=_SimaPolicy(),
        source=None,
        target=P2,
        amount=1,
        source_cards=("桃",),
    )
    observations.append(source_less)

    other_target = _run_feedback_direct(
        "other_target",
        policy=_SimaPolicy(),
        source=P1,
        target=P3,
        amount=1,
        source_cards=("桃",),
        seats=(1, 2, 3),
    )
    observations.append(other_target)

    for observation in observations:
        assert _feedback_violations(observation) == set(), observation

    valid = observations[0]
    assert "F1_INVOCATION" in _feedback_violations(
        replace(valid, invocation_statuses=("opportunity",))
    )
    assert "F4_MATERIAL_TRANSFER" in _feedback_violations(replace(valid, target_gained=0))
    assert "F5_HIDDEN_INFO" in _feedback_violations(replace(valid, hidden_choice_only=False))
    assert "F6_DAMAGE" in _feedback_violations(replace(valid, damage_amount=None))
    assert "F7_INVARIANTS" in _feedback_violations(replace(valid, invariants_clean=False))


def test_fankui_judge_area_and_repeated_damage_events() -> None:
    judge_policy = _SimaPolicy(feedback_choice="judge")
    runtime, rules, _recorder, state = _simayi_runtime(judge_policy)
    judgment_card = _card(state, name="乐不思蜀")
    state.move_cards((judgment_card,), ZoneRef(ZoneKind.JUDGE, P1))
    outcome = drive(runtime, rules.context.resolve_damage(P1, P2, 1))
    assert outcome.dealt == 1
    assert state.hand(P2) == (judgment_card,)
    assert not state.cards_in(ZoneRef(ZoneKind.JUDGE, P1))
    assert state.invariant_violations() == []

    policy = _SimaPolicy(feedback_choice="hand")
    repeated, repeated_rules, repeated_recorder, repeated_state = _simayi_runtime(policy)
    cards = (_card(repeated_state, name="桃"),)
    second = _card(repeated_state, name="闪", exclude=set(cards))
    _put_hand(repeated_state, P1, cards[0])
    _put_hand(repeated_state, P1, second)
    for _ in range(2):
        drive(repeated, repeated_rules.context.resolve_damage(P1, P2, 1))
    assert repeated_state.players[P2].health == 1
    assert len(repeated_state.hand(P2)) == 2
    assert repeated_state.hand(P1) == ()
    invocations = [
        record
        for record in repeated_recorder.records
        if isinstance(record, InvocationRecord) and record.skill == FANKUI
    ]
    assert [record.status for record in invocations] == [
        "opportunity",
        "started",
        "committed",
        "completed",
        "opportunity",
        "started",
        "committed",
        "completed",
    ]
    decisions = [
        record.context for record in repeated_recorder.records if isinstance(record, DecisionRecord)
    ]
    assert decisions == [
        f"{FANKUI}/activate",
        f"{FANKUI}/card",
        f"{FANKUI}/activate",
        f"{FANKUI}/card",
    ]
    assert repeated_state.invariant_violations() == []


@dataclass(frozen=True, slots=True)
class GuicaiObservation:
    scenario: str
    invocation_statuses: tuple[str, ...]
    decisions: tuple[str, ...]
    decision_attributed: bool
    final_card: CardId
    original_card: CardId
    replacement_chain: tuple[int, ...]
    final_suit: str | None
    original_suit: str | None
    evaded: bool | None
    health_after: int
    original_in_discard: bool
    final_in_discard: bool
    hand_matching_card_retained: bool
    equipment_matching_card_retained: bool
    invariants_clean: bool


@dataclass(frozen=True, slots=True)
class GuicaiExpected:
    statuses: tuple[str, ...]
    decisions: tuple[str, ...]
    final_suit: str
    original_suit: str
    chain_len: int
    evaded: bool | None
    health: int
    original_discard: bool
    final_discard: bool
    hand_retained: bool
    equipment_retained: bool


_EXPECTED_GUICAI: dict[str, GuicaiExpected] = {
    "bagua_replaced": GuicaiExpected(
        ("opportunity", "started", "committed", "completed"),
        (BAGUA_REASON, f"{GUICAI}/activate", f"{GUICAI}/replace"),
        "heart",
        "spade",
        1,
        True,
        3,
        True,
        True,
        False,
        False,
    ),
    "bagua_declined": GuicaiExpected(
        ("opportunity", "started", "declined", "completed"),
        (BAGUA_REASON, f"{GUICAI}/activate"),
        "spade",
        "spade",
        0,
        False,
        2,
        True,
        True,
        True,
        False,
    ),
    "wrong_name": GuicaiExpected(
        (),
        (BAGUA_REASON,),
        "spade",
        "spade",
        0,
        False,
        2,
        True,
        True,
        True,
        False,
    ),
    "equipment_only": GuicaiExpected(
        (),
        (),
        "spade",
        "spade",
        0,
        None,
        3,
        True,
        True,
        False,
        True,
    ),
}


def _guicai_violations(observation: GuicaiObservation) -> set[str]:
    expected = _EXPECTED_GUICAI.get(observation.scenario)
    if expected is None:
        return {"G0_SCENARIO"}
    violations: set[str] = set()
    if observation.invocation_statuses != expected.statuses:
        violations.add("G1_INVOCATION")
    if observation.decisions != expected.decisions:
        violations.add("G2_DECISIONS")
    if (
        any(item.startswith(str(GUICAI)) for item in observation.decisions)
        and not observation.decision_attributed
    ):
        violations.add("G2_ATTRIBUTION")
    if (
        observation.final_suit != expected.final_suit
        or observation.original_suit != expected.original_suit
    ):
        violations.add("G3_RESULT")
    if len(observation.replacement_chain) != expected.chain_len:
        violations.add("G4_REPLACEMENT_CHAIN")
    if expected.chain_len == 0:
        if observation.final_card != observation.original_card:
            violations.add("G4_REPLACEMENT_CHAIN")
    elif not observation.replacement_chain or (
        observation.final_card == observation.original_card
        or observation.replacement_chain[-1] != int(observation.final_card)
    ):
        violations.add("G4_REPLACEMENT_CHAIN")
    if observation.evaded != expected.evaded:
        violations.add("G5_EVASE")
    if observation.health_after != expected.health:
        violations.add("G6_HEALTH")
    if observation.original_in_discard != expected.original_discard:
        violations.add("G7_CARD_ZONES")
    if observation.final_in_discard != expected.final_discard:
        violations.add("G7_CARD_ZONES")
    if observation.hand_matching_card_retained != expected.hand_retained:
        violations.add("G7_CARD_ZONES")
    if observation.equipment_matching_card_retained != expected.equipment_retained:
        violations.add("G7_CARD_ZONES")
    if not observation.invariants_clean:
        violations.add("G8_INVARIANTS")
    return violations


def _run_guicai(
    scenario: str,
    *,
    initial: str,
    replacement: str | None,
    replacement_zone: str,
    replacement_suit: str | None = None,
    policy: _SimaPolicy,
    use_bagua: bool = True,
) -> tuple[GuicaiObservation, Any]:
    runtime, rules, recorder, state = _simayi_runtime(policy)
    initial_card = _card(state, name=initial, suit="spade")
    if replacement is not None:
        selected_suit = "diamond" if replacement_suit is None else replacement_suit
        replacement_card = _card(
            state,
            name=replacement,
            suit=selected_suit,
            exclude={initial_card},
        )
    else:
        replacement_card = None
    used = {initial_card}
    if replacement_card is not None:
        used.add(replacement_card)
    slash = _card(state, name=SLASH, exclude=used)
    used.add(slash)
    bagua = _card(state, name=BAGUA, exclude=used)
    _put_top(state, initial_card)
    if replacement_card is not None:
        if replacement_zone == "hand":
            _put_hand(state, P2, replacement_card)
        elif replacement_zone == "equipment":
            _put_equipment(state, P2, replacement_card)
        else:
            raise AssertionError(replacement_zone)
    outcome: Any = None
    if use_bagua:
        _put_equipment(state, P2, bagua)
        _put_hand(state, P1, slash)
        enter_play(runtime, 1, 1)
        outcome = drive(runtime, rules.use_slash(P1, slash, P2))
        judgment_events = [
            event
            for event in recorder.records
            if isinstance(event, EventRecord) and event.timing == "judgment"
        ]
        assert len(judgment_events) == 1
        final_event = judgment_events[0]
        final_card = CardId(int(final_event.payload["card"]))
        original_card = CardId(int(final_event.payload.get("original_card", final_card)))
        chain = tuple(int(item["card"]) for item in final_event.payload.get("replacements", ()))
        evaded = outcome.status is BasicUseStatus.EVADED
    else:
        drive(runtime, RuleContext(runtime).judge(P2, reason="司马懿判定"))
        judgment_events = [
            event
            for event in recorder.records
            if isinstance(event, EventRecord) and event.timing == "judgment"
        ]
        final_event = judgment_events[-1]
        final_card = CardId(int(final_event.payload["card"]))
        original_card = CardId(int(final_event.payload.get("original_card", final_card)))
        chain = tuple(int(item["card"]) for item in final_event.payload.get("replacements", ()))
        evaded = None
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == GUICAI
    ]
    invocation_id = invocations[0].invocation_id if invocations else None
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    attributed = all(
        record.source_skill == GUICAI
        and record.player == P2
        and invocation_id is not None
        and record.invocation_id == invocation_id
        for record in decisions
        if record.context.startswith(str(GUICAI))
    )
    discard = state.cards_in(DISCARD)
    hand_cards = state.hand(P2)
    equipment_cards = state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2))
    return (
        GuicaiObservation(
            scenario=scenario,
            invocation_statuses=tuple(record.status for record in invocations),
            decisions=tuple(record.context for record in decisions),
            decision_attributed=attributed,
            final_card=final_card,
            original_card=original_card,
            replacement_chain=chain,
            final_suit=state.cards[final_card].suit,
            original_suit=state.cards[original_card].suit,
            evaded=evaded,
            health_after=state.players[P2].health,
            original_in_discard=original_card in discard,
            final_in_discard=final_card in discard,
            hand_matching_card_retained=(
                replacement_card is not None and replacement_card in hand_cards
            ),
            equipment_matching_card_retained=(
                replacement_card is not None and replacement_card in equipment_cards
            ),
            invariants_clean=state.invariant_violations() == [],
        ),
        outcome,
    )


def test_guicai_production_scenarios_match_independent_source_oracle() -> None:
    red_replaced, replaced_outcome = _run_guicai(
        "bagua_replaced",
        initial=SLASH,
        replacement=SLASH,
        replacement_zone="hand",
        replacement_suit="heart",
        policy=_SimaPolicy(),
    )
    assert replaced_outcome.status is BasicUseStatus.EVADED
    assert replaced_outcome.bagua is not None
    assert replaced_outcome.bagua.produced_evade is True
    assert replaced_outcome.bagua.judgment_card == red_replaced.final_card
    observations = [red_replaced]

    black_declined, declined_outcome = _run_guicai(
        "bagua_declined",
        initial=SLASH,
        replacement=SLASH,
        replacement_zone="hand",
        policy=_SimaPolicy(guicai=False),
    )
    assert declined_outcome.status is BasicUseStatus.DAMAGED
    assert declined_outcome.bagua is not None
    assert declined_outcome.bagua.produced_evade is False
    observations.append(black_declined)

    wrong_name, wrong_outcome = _run_guicai(
        "wrong_name",
        initial="决斗",
        replacement=SLASH,
        replacement_zone="hand",
        policy=_SimaPolicy(),
    )
    assert wrong_outcome.status is BasicUseStatus.DAMAGED
    observations.append(wrong_name)

    equipment_only, _ = _run_guicai(
        "equipment_only",
        initial=SLASH,
        replacement=SLASH,
        replacement_zone="equipment",
        replacement_suit="heart",
        policy=_SimaPolicy(),
        use_bagua=False,
    )
    observations.append(equipment_only)

    for observation in observations:
        assert _guicai_violations(observation) == set(), observation

    valid = observations[0]
    assert valid.original_card != valid.final_card
    assert "G1_INVOCATION" in _guicai_violations(
        replace(valid, invocation_statuses=("opportunity",))
    )
    assert "G2_DECISIONS" in _guicai_violations(replace(valid, decisions=(BAGUA_REASON,)))
    assert "G2_ATTRIBUTION" in _guicai_violations(replace(valid, decision_attributed=False))
    assert "G3_RESULT" in _guicai_violations(
        replace(valid, final_suit="spade", original_suit="heart")
    )
    assert "G4_REPLACEMENT_CHAIN" in _guicai_violations(replace(valid, replacement_chain=()))
    assert "G5_EVASE" in _guicai_violations(replace(valid, evaded=False))
    assert "G6_HEALTH" in _guicai_violations(replace(valid, health_after=2))
    assert "G7_CARD_ZONES" in _guicai_violations(replace(valid, original_in_discard=False))
    assert "G8_INVARIANTS" in _guicai_violations(replace(valid, invariants_clean=False))


def test_simayi_absent_or_revoked_grants_do_not_execute() -> None:
    policy = _SimaPolicy()
    runtime, _recorder, _ids = _runtime(
        {},
        seats=(1, 2),
        book=_book(SiMaYi),
        policy=ScriptedPolicy(policy),
    )
    state = runtime.state
    state.players[P2].health = 3
    state.players[P2].max_health = 3
    slash = _card(state, name=SLASH)
    _put_hand(state, P1, slash)
    _put_hand(state, P1, _card(state, name="桃", exclude={slash}))
    enter_play(runtime, 1, 1)
    rules = BasicCardRules(runtime)
    drive(runtime, rules.use_slash(P1, slash, P2))
    assert state.players[P2].health == 2
    assert state.hand(P2) == ()

    revoked, revoked_recorder, _revoked_ids = _runtime(
        {},
        seats=(1, 2),
        book=_book(SiMaYi),
        policy=ScriptedPolicy(policy),
    )
    revoked_state = revoked.state
    revoked_state.players[P2].skills.extend((SkillGrant(1, FANKUI), SkillGrant(2, GUICAI)))
    revoked.revoke_skill(P2, 2, reason="证据：撤销鬼才")
    initial = _card(revoked_state, name=SLASH, suit="spade")
    replacement = _card(revoked_state, name=SLASH, suit="heart", exclude={initial})
    _put_top(revoked_state, initial)
    _put_hand(revoked_state, P2, replacement)
    BasicCardRules(revoked)
    result = drive(revoked, RuleContext(revoked).judge(P2, reason="撤销后判定"))
    assert result.id == initial
    assert replacement in revoked_state.hand(P2)
    assert initial in revoked_state.cards_in(DISCARD)
    assert not any(
        isinstance(record, InvocationRecord) and record.skill == GUICAI
        for record in revoked_recorder.records
    )


def test_guicai_replaces_another_characters_judgment_and_attributes_source() -> None:
    policy = _SimaPolicy()
    runtime, rules, recorder, state = _simayi_runtime(policy)
    initial = _card(state, name=SLASH, suit="spade")
    replacement = _card(state, name=SLASH, suit="heart", exclude={initial})
    _put_top(state, initial)
    _put_hand(state, P2, replacement)

    result = drive(runtime, rules.context.judge(P1, reason="他人判定"))

    assert result.id == replacement
    final_event = next(
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "judgment"
    )
    assert final_event.actor == P1 and final_event.targets == (P1,)
    assert final_event.payload["player"] == int(P1)
    assert final_event.payload["original_card"] == int(initial)
    assert final_event.payload["card"] == int(replacement)
    assert final_event.payload["replacements"] == [
        {
            "previous": int(initial),
            "card": int(replacement),
            "actor": int(P2),
            "source_skill": str(GUICAI),
        }
    ]
    assert state.hand(P2) == ()
    assert initial in state.cards_in(DISCARD)
    assert replacement in state.cards_in(DISCARD)
    assert not state.cards_in(PROCESSING)
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == GUICAI
    ]
    assert [record.status for record in invocations] == [
        "opportunity",
        "started",
        "committed",
        "completed",
    ]
    assert all(record.owner == P2 for record in invocations)
    assert state.invariant_violations() == []
