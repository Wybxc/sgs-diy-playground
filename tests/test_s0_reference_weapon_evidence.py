"""Independent source-derived evidence for identity-mode weapon cards.

Expectations are derived from ``bahamut-2018.3-16`` sn=123 (古锭刀、寒冰剑、
贯石斧、青釭剑、青龙偃月刀、麒麟弓、朱雀羽扇), sn=118 H/J (damage, HP floor,
dying/death ordering), sn=110 (using an equipment card's range/skill cannot
also operate that same card), and sn=117 (weapon timing in the use flow).
Production is exercised through real card use, Evade, damage, equipment-loss
and shared choice paths on the physical target deck.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from generals.guan_yu import WUSHENG, GuanYu
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.state import GameState, SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import DamageNature
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.basic import (
    EVADE,
    FIRE_SLASH,
    PEACH,
    SLASH,
    THUNDER_SLASH,
    WINE,
    BasicUseStatus,
)
from sgs.rules.standard_military.tricks import (
    BORROW_SWORD,
    DUEL,
    TrickCardRules,
    TrickUseStatus,
)
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime
from tests.test_standard_military_borrow_sword import _runtime as _borrow_runtime
from tests.test_standard_military_tricks import _runtime as _trick_runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
DECK = ZoneRef(ZoneKind.DECK)
DISCARD = ZoneRef(ZoneKind.DISCARD)
PROCESSING = ZoneRef(ZoneKind.PROCESSING)
RED_SUITS = {"heart", "diamond"}

GUDING = "古锭刀"
HANBING = "寒冰剑"
AXE = "贯石斧"
QINGGANG = "青釭剑"
QINGLONG = "青龙偃月刀"
QILIN = "麒麟弓"
ZHUQUE = "朱雀羽扇"
RENWANG = "仁王盾"
VINE = "藤甲"
SILVER_LION = "白银狮子"
BAGUA = "八卦阵"
OFFENSIVE_MOUNT = "赤兔"
DEFENSIVE_MOUNT = "的卢"


class _Answers:
    """Script optional accepts/declines and option indexes, recording views."""

    def __init__(
        self,
        answers: tuple[bool | int | tuple[int, ...] | None, ...] = (),
    ) -> None:
        self.answers = list(answers)
        self.asked: list[int] = []
        self.views: list[ChoiceView] = []

    def __call__(
        self, observation: Observation, _request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        self.asked.append(int(observation.observer))
        self.views.append(view)
        answer = self.answers.pop(0)
        if answer is None:
            if view.kind == "options":
                return pick(view.options[-1].handle)
            return Selection("none")
        if isinstance(answer, bool):
            if not answer:
                if view.kind == "options":
                    return pick(view.options[-1].handle)
                return Selection("none")
            if view.kind == "optional":
                child = view.children[0]
                return Selection("some", items=(pick(child.options[0].handle),))
            return pick(view.options[0].handle)
        if isinstance(answer, tuple):
            assert view.kind == "subset"
            return Selection(
                "list",
                items=tuple(pick(view.options[index].handle) for index in answer),
            )
        return pick(view.options[answer].handle)


def _equip(state: GameState, player: PlayerId, name: str) -> CardId:
    card = next(item for item in state.cards_in(DECK) if state.cards[item].name == name)
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def _give(state: GameState, player: PlayerId, name: str, *, red: bool | None = None) -> CardId:
    card = next(
        item
        for item in state.cards_in(DECK)
        if state.cards[item].name == name
        and (red is None or (state.cards[item].suit in RED_SUITS) is red)
    )
    state.move_cards((card,), ZoneRef(ZoneKind.HAND, player))
    return card


def _decisions(recorder: Any) -> list[DecisionRecord]:
    return [record for record in recorder.records if isinstance(record, DecisionRecord)]


def _pending(rules: Any, effects: tuple[Any, ...]) -> int:
    return sum(int(rules.context.card_uses.is_pending(effect)) for effect in effects)


@dataclass(frozen=True, slots=True)
class GudingObservation:
    scenario: str
    status: str
    nature: str | None
    requested: int | None
    dealt: int | None
    weapon_bonus: int
    health: int
    target_hand_count: int
    weapon_retained: bool
    slash_discarded: bool
    decision_count: int
    pending_effects: int
    open_resolutions: bool
    invariants_clean: bool


_EXPECTED_GUDING = {
    "normal_handless": {
        "status": BasicUseStatus.DAMAGED.value,
        "nature": DamageNature.NORMAL.value,
        "requested": 2,
        "dealt": 2,
        "weapon_bonus": 1,
        "health": 2,
        "target_hand_count": 0,
    },
    "fire_handless": {
        "status": BasicUseStatus.DAMAGED.value,
        "nature": DamageNature.FIRE.value,
        "requested": 2,
        "dealt": 2,
        "weapon_bonus": 1,
        "health": 2,
        "target_hand_count": 0,
    },
    "target_has_hand": {
        "status": BasicUseStatus.DAMAGED.value,
        "nature": DamageNature.NORMAL.value,
        "requested": 1,
        "dealt": 1,
        "weapon_bonus": 0,
        "health": 3,
        "target_hand_count": 1,
    },
}


def _guding_violations(observation: GudingObservation) -> set[str]:
    expected = _EXPECTED_GUDING.get(observation.scenario)
    if expected is None:
        return {"G0_SCENARIO"}
    violations: set[str] = set()
    for field in expected:
        if getattr(observation, field) != expected[field]:
            violations.add("G1_SLASH_BONUS")
    if not observation.weapon_retained or not observation.slash_discarded:
        violations.add("G2_MATERIALS")
    if observation.decision_count != 0:
        violations.add("G3_NO_DECISION")
    if observation.pending_effects or observation.open_resolutions:
        violations.add("G4_CLOSURE")
    if not observation.invariants_clean:
        violations.add("G5_INVARIANTS")
    return violations


def _observe_guding(scenario: str) -> GudingObservation:
    face = FIRE_SLASH if scenario == "fire_handless" else SLASH
    runtime, rules, recorder, _ids = _basic_runtime({1: (), 2: ()})
    state = runtime.state
    slash = _give(state, P1, face)
    weapon = _equip(state, P1, GUDING)
    if scenario == "target_has_hand":
        _give(state, P2, PEACH)
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, rules.use_slash(P1, slash, P2))
    damage = outcome.damage
    return GudingObservation(
        scenario=scenario,
        status=outcome.status.value,
        nature=None if damage is None else damage.nature.value,
        requested=None if damage is None else damage.requested,
        dealt=None if damage is None else damage.dealt,
        weapon_bonus=outcome.weapon_bonus,
        health=state.players[P2].health,
        target_hand_count=len(state.hand(P2)),
        weapon_retained=weapon in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)),
        slash_discarded=slash in state.cards_in(DISCARD),
        decision_count=len(_decisions(recorder)),
        pending_effects=_pending(rules, outcome.effects),
        open_resolutions=bool(rules.context.resolutions.stack),
        invariants_clean=state.invariant_violations() == [],
    )


def test_gudingdao_slash_only_handless_bonus_matches_source_oracle() -> None:
    for scenario in _EXPECTED_GUDING:
        observation = _observe_guding(scenario)
        assert _guding_violations(observation) == set(), observation


def test_gudingdao_oracle_rejects_counterfactual_mutations() -> None:
    valid = _observe_guding("normal_handless")
    assert _guding_violations(valid) == set()
    cases = (
        (replace(valid, status=BasicUseStatus.INVALIDATED.value), "G1_SLASH_BONUS"),
        (replace(valid, nature=DamageNature.FIRE.value), "G1_SLASH_BONUS"),
        (replace(valid, requested=1), "G1_SLASH_BONUS"),
        (replace(valid, dealt=1, health=3), "G1_SLASH_BONUS"),
        (replace(valid, weapon_bonus=0), "G1_SLASH_BONUS"),
        (replace(valid, target_hand_count=1), "G1_SLASH_BONUS"),
        (replace(valid, weapon_retained=False), "G2_MATERIALS"),
        (replace(valid, slash_discarded=False), "G2_MATERIALS"),
        (replace(valid, decision_count=1), "G3_NO_DECISION"),
        (replace(valid, pending_effects=1), "G4_CLOSURE"),
        (replace(valid, invariants_clean=False), "G5_INVARIANTS"),
    )
    for mutated, code in cases:
        assert code in _guding_violations(mutated)


def test_gudingdao_does_not_boost_duel_or_chain_follow_up_damage() -> None:
    runtime, rules, _recorder, ids = _trick_runtime({1: (DUEL,), 2: ()})
    state = runtime.state
    duel = ids[1][0]
    _equip(state, P1, GUDING)
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, rules.use_duel(P1, duel, P2))
    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert state.players[P2].health == 3

    runtime2, rules2, _recorder2, _ids2 = _basic_runtime(
        {1: (FIRE_SLASH,), 2: (), 3: ()}, seats=(1, 2, 3)
    )
    state2 = runtime2.state
    slash = state2.hand(P1)[0]
    _equip(state2, P1, GUDING)
    runtime2.set_mark(P2, "standard_military.chain", "chained", 1)
    runtime2.set_mark(P3, "standard_military.chain", "chained", 1)
    enter_play(runtime2, 1, 1)
    outcome2 = drive(runtime2, rules2.use_slash(P1, slash, P2))
    damage = outcome2.damage
    assert damage is not None and damage.dealt == 2
    # Chain propagation uses the actual two HP reduced; it is not another
    # Slash-effect damage instance, so no second Guding bonus is added.
    [follow_up] = damage.follow_up
    assert (follow_up.dealt, follow_up.nature) == (2, DamageNature.FIRE)


@dataclass(frozen=True, slots=True)
class HanbingObservation:
    scenario: str
    status: str
    health: int
    prevented_by: str | None
    target_hand_count: int
    discarded_count: int
    discarded_cards: tuple[CardId, ...]
    decision_actors: tuple[int, ...]
    pending_effects: int
    open_resolutions: bool
    invariants_clean: bool


_EXPECTED_HANBING = {
    "accept_two": {
        "status": BasicUseStatus.PREVENTED.value,
        "health": 4,
        "prevented_by": HANBING,
        "target_hand_count": 0,
        "discarded_count": 2,
        "decision_actors": (int(P1), int(P1), int(P1)),
    },
    "decline": {
        "status": BasicUseStatus.DAMAGED.value,
        "health": 3,
        "prevented_by": None,
        "target_hand_count": 2,
        "discarded_count": 0,
        "decision_actors": (int(P1),),
    },
    "one_card": {
        "status": BasicUseStatus.PREVENTED.value,
        "health": 4,
        "prevented_by": HANBING,
        "target_hand_count": 0,
        "discarded_count": 1,
        "decision_actors": (int(P1), int(P1)),
    },
    "no_cards": {
        "status": BasicUseStatus.DAMAGED.value,
        "health": 3,
        "prevented_by": None,
        "target_hand_count": 0,
        "discarded_count": 0,
        "decision_actors": (),
    },
    "evaded": {
        "status": BasicUseStatus.EVADED.value,
        "health": 4,
        "prevented_by": None,
        "target_hand_count": 0,
        "discarded_count": 0,
        "decision_actors": (int(P2),),
    },
}


def _hanbing_violations(
    observation: HanbingObservation,
    expected_discard: tuple[CardId, ...],
) -> set[str]:
    expected = _EXPECTED_HANBING.get(observation.scenario)
    if expected is None:
        return {"H0_SCENARIO"}
    violations: set[str] = set()
    for field, code in (
        ("status", "H1_PREVENTION_CHOICE"),
        ("health", "H1_PREVENTION_CHOICE"),
        ("prevented_by", "H1_PREVENTION_CHOICE"),
        ("target_hand_count", "H2_CARD_CONSERVATION"),
        ("discarded_count", "H3_SEQUENTIAL_DISCARDS"),
        ("discarded_cards", "H3_SEQUENTIAL_DISCARDS"),
        ("decision_actors", "H4_DECISION_SCOPE"),
    ):
        actual = getattr(observation, field)
        expected_value = expected_discard if field == "discarded_cards" else expected[field]
        if actual != expected_value:
            violations.add(code)
    if observation.pending_effects or observation.open_resolutions:
        violations.add("H5_CLOSURE")
    if not observation.invariants_clean:
        violations.add("H6_INVARIANTS")
    return violations


def _observe_hanbing(scenario: str) -> tuple[HanbingObservation, tuple[CardId, ...]]:
    answers: tuple[bool | int | None, ...] = ()
    hand_names: dict[int, tuple[str, ...]]
    if scenario == "accept_two":
        answers = (True, 1, 0)
        hand_names = {1: (SLASH,), 2: (PEACH, WINE)}
    elif scenario == "decline":
        answers = (False,)
        hand_names = {1: (SLASH,), 2: (PEACH, WINE)}
    elif scenario == "one_card":
        answers = (True, 0)
        hand_names = {1: (SLASH,), 2: (PEACH,)}
    elif scenario == "no_cards":
        hand_names = {1: (SLASH,), 2: ()}
    else:
        hand_names = {1: (SLASH,), 2: (EVADE,)}
    policies: dict[PlayerId, ScriptedPolicy] = {}
    if scenario == "evaded":
        policies[P2] = ScriptedPolicy(_Answers((True,)))
    elif answers:
        policies[P1] = ScriptedPolicy(_Answers(answers))
    runtime, rules, recorder, ids = _basic_runtime(hand_names, policies=policies)
    state = runtime.state
    slash = ids[1][0]
    before = tuple(ids.get(2, ()))
    _equip(state, P1, HANBING)
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, rules.use_slash(P1, slash, P2))
    if scenario == "accept_two":
        expected_discard = tuple(reversed(before))
    elif scenario == "one_card":
        expected_discard = before
    else:
        expected_discard = ()
    return (
        HanbingObservation(
            scenario=scenario,
            status=outcome.status.value,
            health=state.players[P2].health,
            prevented_by=outcome.prevented_by,
            target_hand_count=len(state.hand(P2)),
            discarded_count=len(outcome.discarded_cards),
            discarded_cards=outcome.discarded_cards,
            decision_actors=tuple(record.player for record in _decisions(recorder)),
            pending_effects=_pending(rules, outcome.effects),
            open_resolutions=bool(rules.context.resolutions.stack),
            invariants_clean=state.invariant_violations() == [],
        ),
        expected_discard,
    )


def test_hanbing_sword_prevention_and_sequential_discards_match_source_oracle() -> None:
    for scenario in _EXPECTED_HANBING:
        observation, expected_discard = _observe_hanbing(scenario)
        assert _hanbing_violations(observation, expected_discard) == set(), observation


def test_hanbing_sword_oracle_rejects_counterfactual_mutations() -> None:
    valid, expected_discard = _observe_hanbing("accept_two")
    assert _hanbing_violations(valid, expected_discard) == set()
    cases = (
        (replace(valid, status=BasicUseStatus.DAMAGED.value), "H1_PREVENTION_CHOICE"),
        (replace(valid, health=3), "H1_PREVENTION_CHOICE"),
        (replace(valid, prevented_by=None), "H1_PREVENTION_CHOICE"),
        (replace(valid, target_hand_count=1), "H2_CARD_CONSERVATION"),
        (replace(valid, discarded_count=1), "H3_SEQUENTIAL_DISCARDS"),
        (
            replace(valid, discarded_cards=tuple(reversed(valid.discarded_cards))),
            "H3_SEQUENTIAL_DISCARDS",
        ),
        (replace(valid, decision_actors=(int(P1),)), "H4_DECISION_SCOPE"),
        (replace(valid, pending_effects=1), "H5_CLOSURE"),
        (replace(valid, invariants_clean=False), "H6_INVARIANTS"),
    )
    for mutated, code in cases:
        assert code in _hanbing_violations(mutated, expected_discard)


def test_hanbing_sword_does_not_offer_on_duel_damage() -> None:
    runtime, _basic, recorder, ids = _trick_runtime({1: (DUEL,), 2: (PEACH,)})
    state = runtime.state
    duel = ids[1][0]
    _equip(state, P1, HANBING)
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, TrickCardRules(runtime).use_duel(P1, duel, P2))
    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert state.players[P2].health == 3
    assert _decisions(recorder) == []


def test_hanbing_sword_counts_only_target_hand_and_equipment_cards() -> None:
    # sn=113 defines a character's qualified cards independently of a zone as
    # their hand and equipment cards, and its 寒冰剑 example explicitly excludes
    # cards in the target's judgment area.
    runtime, rules, recorder, ids = _basic_runtime({1: (SLASH,), 2: ()})
    state = runtime.state
    slash = ids[1][0]
    _equip(state, P1, HANBING)
    judge_card = next(card for card in state.cards_in(DECK) if state.cards[card].name == "闪电")
    state.move_cards((judge_card,), ZoneRef(ZoneKind.JUDGE, P2))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.prevented_by is None and outcome.discarded_cards == ()
    assert state.players[P2].health == 3
    assert judge_card in state.cards_in(ZoneRef(ZoneKind.JUDGE, P2))
    assert _decisions(recorder) == []

    responder = _Answers((True, 0))
    runtime2, rules2, recorder2, ids2 = _basic_runtime(
        {1: (SLASH,), 2: (PEACH,)},
        policies={P1: ScriptedPolicy(responder)},
    )
    state2 = runtime2.state
    slash2 = ids2[1][0]
    hand_card = ids2[2][0]
    _equip(state2, P1, HANBING)
    judge_card2 = next(card for card in state2.cards_in(DECK) if state2.cards[card].name == "闪电")
    state2.move_cards((judge_card2,), ZoneRef(ZoneKind.JUDGE, P2))
    enter_play(runtime2, 1, 1)

    outcome2 = drive(runtime2, rules2.use_slash(P1, slash2, P2))

    assert outcome2.status is BasicUseStatus.PREVENTED
    assert outcome2.discarded_cards == (hand_card,)
    assert state2.players[P2].health == 4
    assert judge_card2 in state2.cards_in(ZoneRef(ZoneKind.JUDGE, P2))
    assert [record.player for record in _decisions(recorder2)] == [int(P1), int(P1)]
    assert len(responder.asked) == 2


def test_hanbing_sword_sequential_discards_are_two_separate_moves() -> None:
    runtime, rules, recorder, ids = _basic_runtime(
        {1: (SLASH,), 2: (PEACH, WINE)},
        policies={P1: ScriptedPolicy(_Answers((True, 1, 0)))},
    )
    state = runtime.state
    slash = ids[1][0]
    peach, wine = ids[2]
    _equip(state, P1, HANBING)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.discarded_cards == (wine, peach)
    events = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord)
        and record.timing == "cards_moved"
        and record.payload.get("reason")
        == "standard_military.weapon/Ice Sword discards target card"
    ]
    assert len(events) == 2
    assert [[move["card"] for move in event.payload["moves"]] for event in events] == [
        [int(wine)],
        [int(peach)],
    ]


@dataclass(frozen=True, slots=True)
class AxeObservation:
    scenario: str
    status: str
    health: int
    forced_by: str | None
    discarded_count: int
    attacker_remaining_cards: int
    response_present: bool
    damage_dealt: int | None
    decision_count: int
    pending_effects: int
    open_resolutions: bool
    invariants_clean: bool


_EXPECTED_AXE = {
    "accept": {
        "status": BasicUseStatus.DAMAGED.value,
        "health": 3,
        "forced_by": AXE,
        "discarded_count": 2,
        "attacker_remaining_cards": 1,
        "response_present": True,
        "damage_dealt": 1,
        "decision_count": 3,
    },
    "decline": {
        "status": BasicUseStatus.EVADED.value,
        "health": 4,
        "forced_by": None,
        "discarded_count": 0,
        "attacker_remaining_cards": 3,
        "response_present": True,
        "damage_dealt": None,
        "decision_count": 2,
    },
    "fewer_than_two_discardable": {
        "status": BasicUseStatus.EVADED.value,
        "health": 4,
        "forced_by": None,
        "discarded_count": 0,
        "attacker_remaining_cards": 1,
        "response_present": True,
        "damage_dealt": None,
        "decision_count": 1,
    },
}


def _axe_violations(observation: AxeObservation) -> set[str]:
    expected = _EXPECTED_AXE.get(observation.scenario)
    if expected is None:
        return {"X0_SCENARIO"}
    violations: set[str] = set()
    for field, code in (
        ("status", "X1_FORCED_DAMAGE"),
        ("health", "X1_FORCED_DAMAGE"),
        ("forced_by", "X1_FORCED_DAMAGE"),
        ("discarded_count", "X2_COST"),
        ("attacker_remaining_cards", "X2_COST"),
        ("response_present", "X3_EVADE_PRESERVED"),
        ("damage_dealt", "X1_FORCED_DAMAGE"),
        ("decision_count", "X4_COST_GATE"),
    ):
        if getattr(observation, field) != expected[field]:
            violations.add(code)
    if observation.pending_effects or observation.open_resolutions:
        violations.add("X5_CLOSURE")
    if not observation.invariants_clean:
        violations.add("X6_INVARIANTS")
    return violations


def _observe_axe(scenario: str) -> AxeObservation:
    hands: dict[int, tuple[str, ...]]
    if scenario == "accept":
        hands = {1: (SLASH, PEACH, WINE), 2: (EVADE,)}
        answers: tuple[bool | int | tuple[int, ...] | None, ...] = (True, (0, 1))
    elif scenario == "decline":
        hands = {1: (SLASH, PEACH, WINE), 2: (EVADE,)}
        answers = (False,)
    else:
        hands = {1: (SLASH,), 2: (EVADE,)}
        answers = ()
    responder = _Answers(answers)
    runtime, rules, recorder, ids = _basic_runtime(hands, policies={P1: ScriptedPolicy(responder)})
    state = runtime.state
    slash = ids[1][0]
    _equip(state, P1, AXE)
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, rules.use_slash(P1, slash, P2))
    damage = outcome.damage
    return AxeObservation(
        scenario=scenario,
        status=outcome.status.value,
        health=state.players[P2].health,
        forced_by=outcome.forced_by,
        discarded_count=len(outcome.discarded_cards),
        attacker_remaining_cards=len(state.hand(P1))
        + len(state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1))),
        response_present=outcome.response is not None,
        damage_dealt=None if damage is None else damage.dealt,
        decision_count=len(_decisions(recorder)),
        pending_effects=_pending(rules, outcome.effects),
        open_resolutions=bool(rules.context.resolutions.stack),
        invariants_clean=state.invariant_violations() == [],
    )


def test_guan_shi_axe_forced_damage_and_cost_match_source_oracle() -> None:
    for scenario in _EXPECTED_AXE:
        observation = _observe_axe(scenario)
        assert _axe_violations(observation) == set(), observation


def test_guan_shi_axe_oracle_rejects_counterfactual_mutations() -> None:
    valid = _observe_axe("accept")
    assert _axe_violations(valid) == set()
    cases = (
        (replace(valid, status=BasicUseStatus.EVADED.value), "X1_FORCED_DAMAGE"),
        (replace(valid, health=4), "X1_FORCED_DAMAGE"),
        (replace(valid, forced_by=None), "X1_FORCED_DAMAGE"),
        (replace(valid, discarded_count=1), "X2_COST"),
        (replace(valid, attacker_remaining_cards=2), "X2_COST"),
        (replace(valid, response_present=False), "X3_EVADE_PRESERVED"),
        (replace(valid, damage_dealt=None), "X1_FORCED_DAMAGE"),
        (replace(valid, decision_count=1), "X4_COST_GATE"),
        (replace(valid, pending_effects=1), "X5_CLOSURE"),
        (replace(valid, invariants_clean=False), "X6_INVARIANTS"),
    )
    for mutated, code in cases:
        assert code in _axe_violations(mutated)


def test_guan_shi_axe_cannot_discard_itself_as_its_own_cost() -> None:
    # sn=110 explicitly forbids operating the equipment card whose skill is
    # being used. With only one discardable hand card plus the Axe itself,
    # the two-card cost is unavailable and no prompt is produced.
    responder = _Answers(())
    runtime, rules, recorder, ids = _basic_runtime(
        {1: (SLASH, PEACH), 2: (EVADE,)},
        policies={P1: ScriptedPolicy(responder)},
    )
    state = runtime.state
    slash = ids[1][0]
    axe = _equip(state, P1, AXE)
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, rules.use_slash(P1, slash, P2))
    assert outcome.status is BasicUseStatus.EVADED
    assert outcome.forced_by is None
    assert state.players[P2].health == 4
    assert axe in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1))
    assert state.hand(P1) == (ids[1][1],)
    assert responder.views == []
    assert len(_decisions(recorder)) == 1  # only P2's Evade response

    responder2 = _Answers((True, (2, 0)))
    runtime2, rules2, _recorder2, ids2 = _basic_runtime(
        {1: (SLASH, PEACH, WINE), 2: (EVADE,)},
        policies={P1: ScriptedPolicy(responder2)},
    )
    state2 = runtime2.state
    slash2 = ids2[1][0]
    _equip(state2, P1, AXE)
    lion = _equip(state2, P1, SILVER_LION)
    runtime2.change_health(P1, -2, reason="test setup")
    enter_play(runtime2, 1, 1)
    outcome2 = drive(runtime2, rules2.use_slash(P1, slash2, P2))
    assert outcome2.status is BasicUseStatus.DAMAGED
    option_labels = [option.label for option in responder2.views[1].options]
    assert len(option_labels) == 3  # two hand cards plus Silver Lion, never Axe
    assert all("贯石斧" not in label for label in option_labels)
    assert any(SILVER_LION in label for label in option_labels)
    assert lion in state2.cards_in(DISCARD)
    assert state2.players[P1].health == 3


def test_guan_shi_axe_cost_is_one_simultaneous_two_card_move() -> None:
    # sn=113: an operation without “依次” is one simultaneous batch; its
    # worked example specifically contrasts 连营 with a two-card Axe discard.
    responder = _Answers((True, (0, 1)))
    runtime, rules, recorder, ids = _basic_runtime(
        {1: (SLASH, PEACH, WINE), 2: (EVADE,)},
        policies={P1: ScriptedPolicy(responder)},
    )
    state = runtime.state
    slash, peach, wine = ids[1]
    _equip(state, P1, AXE)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.discarded_cards == (peach, wine)
    assert responder.views[-1].kind == "subset"
    events = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord)
        and record.timing == "cards_moved"
        and record.payload.get("reason")
        == "standard_military.weapon/Guan Shi Axe discards cost card"
    ]
    assert len(events) == 1
    assert [move["card"] for move in events[0].payload["moves"]] == [
        int(peach),
        int(wine),
    ]


def test_guan_shi_axe_cost_event_death_stops_forced_damage() -> None:
    from tests.test_rule_multi_target_death import KillTargetOnEvent
    from tests.test_standard_military_identity_rules import _identity_runtime

    responder = _Answers((True, (0, 1)))
    runtime, rules, _recorder, ids = _identity_runtime(
        {1: (SLASH, PEACH, WINE, SLASH), 2: (EVADE,)},
        policies={P1: ScriptedPolicy(responder)},
    )
    state = runtime.state
    slash, peach, wine, _spare = ids[1]
    _equip(state, P1, AXE)
    runtime.triggers = KillTargetOnEvent(
        lambda event: (
            event.timing == "cards_moved"
            and event.payload.get("reason")
            == "standard_military.weapon/Guan Shi Axe discards cost card"
        ),
        P2,
    )
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert not state.players[P2].alive
    assert outcome.status is BasicUseStatus.EVADED
    assert outcome.forced_by == AXE
    assert outcome.discarded_cards == (peach, wine)
    assert outcome.damage is None
    assert outcome.response is not None and outcome.response.logical.name == EVADE
    assert state.invariant_violations() == []


@dataclass(frozen=True, slots=True)
class QinggangObservation:
    scenario: str
    status: str
    health: int
    nature: str | None
    dealt: int | None
    armor_retained: bool
    decision_count: int
    pending_effects: int
    open_resolutions: bool
    invariants_clean: bool


_EXPECTED_QINGGANG = {
    "black_vs_renwang": {
        "status": BasicUseStatus.DAMAGED.value,
        "health": 3,
        "nature": DamageNature.NORMAL.value,
        "dealt": 1,
        "armor_retained": True,
        "decision_count": 0,
    },
    "normal_vs_vine": {
        "status": BasicUseStatus.DAMAGED.value,
        "health": 3,
        "nature": DamageNature.NORMAL.value,
        "dealt": 1,
        "armor_retained": True,
        "decision_count": 0,
    },
    "fire_vs_vine": {
        "status": BasicUseStatus.DAMAGED.value,
        "health": 3,
        "nature": DamageNature.FIRE.value,
        "dealt": 1,
        "armor_retained": True,
        "decision_count": 0,
    },
    "vs_bagua": {
        "status": BasicUseStatus.DAMAGED.value,
        "health": 3,
        "nature": DamageNature.NORMAL.value,
        "dealt": 1,
        "armor_retained": True,
        "decision_count": 0,
    },
}


def _qinggang_violations(observation: QinggangObservation) -> set[str]:
    expected = _EXPECTED_QINGGANG.get(observation.scenario)
    if expected is None:
        return {"Q0_SCENARIO"}
    violations: set[str] = set()
    for field, code in (
        ("status", "Q1_ARMOR_DISABLED"),
        ("health", "Q1_ARMOR_DISABLED"),
        ("nature", "Q1_ARMOR_DISABLED"),
        ("dealt", "Q1_ARMOR_DISABLED"),
        ("armor_retained", "Q2_ARMOR_NOT_DESTROYED"),
        ("decision_count", "Q3_NO_ARMOR_OFFER"),
    ):
        if getattr(observation, field) != expected[field]:
            violations.add(code)
    if observation.pending_effects or observation.open_resolutions:
        violations.add("Q4_CLOSURE")
    if not observation.invariants_clean:
        violations.add("Q5_INVARIANTS")
    return violations


def _observe_qinggang(scenario: str) -> QinggangObservation:
    if scenario == "black_vs_renwang":
        face, armor_name = SLASH, RENWANG
        slash_red = False
    elif scenario == "normal_vs_vine":
        face, armor_name = SLASH, VINE
        slash_red = False
    elif scenario == "fire_vs_vine":
        face, armor_name = FIRE_SLASH, VINE
        slash_red = None
    else:
        face, armor_name = SLASH, BAGUA
        slash_red = False
    runtime, rules, recorder, _ids = _basic_runtime({1: (), 2: ()})
    state = runtime.state
    slash = _give(state, P1, face, red=slash_red)
    _equip(state, P1, QINGGANG)
    armor = _equip(state, P2, armor_name)
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, rules.use_slash(P1, slash, P2))
    damage = outcome.damage
    return QinggangObservation(
        scenario=scenario,
        status=outcome.status.value,
        health=state.players[P2].health,
        nature=None if damage is None else damage.nature.value,
        dealt=None if damage is None else damage.dealt,
        armor_retained=armor in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)),
        decision_count=len(_decisions(recorder)),
        pending_effects=_pending(rules, outcome.effects),
        open_resolutions=bool(rules.context.resolutions.stack),
        invariants_clean=state.invariant_violations() == [],
    )


def test_qinggang_sword_armor_disable_matches_source_oracle() -> None:
    for scenario in _EXPECTED_QINGGANG:
        observation = _observe_qinggang(scenario)
        assert _qinggang_violations(observation) == set(), observation


def test_qinggang_sword_oracle_rejects_counterfactual_mutations() -> None:
    valid = _observe_qinggang("fire_vs_vine")
    assert _qinggang_violations(valid) == set()
    cases = (
        (replace(valid, status=BasicUseStatus.INVALIDATED.value), "Q1_ARMOR_DISABLED"),
        (replace(valid, health=2), "Q1_ARMOR_DISABLED"),
        (replace(valid, nature=DamageNature.NORMAL.value), "Q1_ARMOR_DISABLED"),
        (replace(valid, dealt=2), "Q1_ARMOR_DISABLED"),
        (replace(valid, armor_retained=False), "Q2_ARMOR_NOT_DESTROYED"),
        (replace(valid, decision_count=1), "Q3_NO_ARMOR_OFFER"),
        (replace(valid, pending_effects=1), "Q4_CLOSURE"),
        (replace(valid, invariants_clean=False), "Q5_INVARIANTS"),
    )
    for mutated, code in cases:
        assert code in _qinggang_violations(mutated)


def test_qinggang_armor_disable_ends_when_slash_is_evaded() -> None:
    responder = _Answers((True, True))
    runtime, rules, recorder, _ids = _basic_runtime(
        {1: (), 2: ()}, policies={P2: ScriptedPolicy(responder)}
    )
    state = runtime.state
    first_slash = _give(state, P1, SLASH, red=False)
    second_slash = _give(state, P1, SLASH, red=False)
    weapon = _equip(state, P1, QINGGANG)
    shield = _equip(state, P2, RENWANG)
    _give(state, P2, EVADE)
    enter_play(runtime, 1, 1)
    first = drive(runtime, rules.use_slash(P1, first_slash, P2))
    assert first.status is BasicUseStatus.EVADED
    state.move_cards((weapon,), DISCARD)

    enter_play(runtime, 1, 1)
    second = drive(runtime, rules.use_slash(P1, second_slash, P2))
    assert second.status is BasicUseStatus.INVALIDATED
    assert state.players[P2].health == 4
    assert shield in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2))
    assert len(_decisions(recorder)) == 1
    assert state.invariant_violations() == []


@dataclass(frozen=True, slots=True)
class QinglongObservation:
    scenario: str
    chain_statuses: tuple[str, ...]
    final_damage_nature: str | None
    final_damage_dealt: int | None
    health: int
    p1_hand_count: int
    p2_hand_count: int
    weapon_retained: bool
    decision_actors: tuple[int, ...]
    pending_effects: int
    open_resolutions: bool
    invariants_clean: bool


_EXPECTED_QINGLONG = {
    "accept": {
        "chain_statuses": (BasicUseStatus.EVADED.value, BasicUseStatus.DAMAGED.value),
        "final_damage_nature": DamageNature.NORMAL.value,
        "final_damage_dealt": 1,
        "health": 3,
        "p1_hand_count": 0,
        "p2_hand_count": 0,
        "decision_actors": (int(P2), int(P1)),
    },
    "decline": {
        "chain_statuses": (BasicUseStatus.EVADED.value,),
        "final_damage_nature": None,
        "final_damage_dealt": None,
        "health": 4,
        "p1_hand_count": 1,
        "p2_hand_count": 0,
        "decision_actors": (int(P2), int(P1)),
    },
    "no_second_slash": {
        "chain_statuses": (BasicUseStatus.EVADED.value,),
        "final_damage_nature": None,
        "final_damage_dealt": None,
        "health": 4,
        "p1_hand_count": 0,
        "p2_hand_count": 0,
        "decision_actors": (int(P2),),
    },
    "not_evaded": {
        "chain_statuses": (BasicUseStatus.DAMAGED.value,),
        "final_damage_nature": DamageNature.NORMAL.value,
        "final_damage_dealt": 1,
        "health": 3,
        "p1_hand_count": 1,
        "p2_hand_count": 0,
        "decision_actors": (),
    },
    "recursive": {
        "chain_statuses": (
            BasicUseStatus.EVADED.value,
            BasicUseStatus.EVADED.value,
            BasicUseStatus.DAMAGED.value,
        ),
        "final_damage_nature": DamageNature.NORMAL.value,
        "final_damage_dealt": 1,
        "health": 3,
        "p1_hand_count": 0,
        "p2_hand_count": 0,
        "decision_actors": (int(P2), int(P1), int(P2), int(P1)),
    },
}


def _qinglong_violations(observation: QinglongObservation) -> set[str]:
    expected = _EXPECTED_QINGLONG.get(observation.scenario)
    if expected is None:
        return {"QL0_SCENARIO"}
    violations: set[str] = set()
    for field, code in (
        ("chain_statuses", "QL1_FOLLOW_UP_CHAIN"),
        ("final_damage_nature", "QL2_FOLLOW_UP_SETTLEMENT"),
        ("final_damage_dealt", "QL2_FOLLOW_UP_SETTLEMENT"),
        ("health", "QL2_FOLLOW_UP_SETTLEMENT"),
        ("p1_hand_count", "QL3_MATERIALS"),
        ("p2_hand_count", "QL3_MATERIALS"),
        ("decision_actors", "QL4_DECISION_SCOPE"),
    ):
        if getattr(observation, field) != expected[field]:
            violations.add(code)
    if not observation.weapon_retained:
        violations.add("QL5_WEAPON_REMAINS")
    if observation.pending_effects or observation.open_resolutions:
        violations.add("QL6_CLOSURE")
    if not observation.invariants_clean:
        violations.add("QL7_INVARIANTS")
    return violations


def _observe_qinglong(scenario: str) -> QinglongObservation:
    p1_answers: tuple[bool | int | None, ...] = ()
    p2_answers: tuple[bool | int | None, ...] = ()
    hands: dict[int, tuple[str, ...]]
    if scenario == "accept":
        hands = {1: (SLASH, SLASH), 2: (EVADE,)}
        p1_answers, p2_answers = (True,), (True,)
    elif scenario == "decline":
        hands = {1: (SLASH, SLASH), 2: (EVADE,)}
        p1_answers, p2_answers = (False,), (True,)
    elif scenario == "no_second_slash":
        hands = {1: (SLASH,), 2: (EVADE,)}
        p2_answers = (True,)
    elif scenario == "not_evaded":
        hands = {1: (SLASH, SLASH), 2: ()}
    else:
        hands = {1: (SLASH, SLASH, SLASH), 2: (EVADE, EVADE)}
        p1_answers, p2_answers = (True, True), (True, True)
    policies: dict[PlayerId, ScriptedPolicy] = {P2: ScriptedPolicy(_Answers(p2_answers))}
    if p1_answers:
        policies[P1] = ScriptedPolicy(_Answers(p1_answers))
    runtime, rules, recorder, ids = _basic_runtime(hands, policies=policies)
    state = runtime.state
    slash = ids[1][0]
    weapon = _equip(state, P1, QINGLONG)
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, rules.use_slash(P1, slash, P2))
    chain: list[Any] = []
    node: Any = outcome
    while node is not None:
        chain.append(node)
        node = node.follow_up_slash
    final = chain[-1]
    final_damage = final.damage
    return QinglongObservation(
        scenario=scenario,
        chain_statuses=tuple(item.status.value for item in chain),
        final_damage_nature=None if final_damage is None else final_damage.nature.value,
        final_damage_dealt=None if final_damage is None else final_damage.dealt,
        health=state.players[P2].health,
        p1_hand_count=len(state.hand(P1)),
        p2_hand_count=len(state.hand(P2)),
        weapon_retained=weapon in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)),
        decision_actors=tuple(record.player for record in _decisions(recorder)),
        pending_effects=_pending(rules, outcome.effects),
        open_resolutions=bool(rules.context.resolutions.stack),
        invariants_clean=state.invariant_violations() == [],
    )


def test_qinglong_blade_follow_up_matches_source_oracle() -> None:
    for scenario in _EXPECTED_QINGLONG:
        observation = _observe_qinglong(scenario)
        assert _qinglong_violations(observation) == set(), observation


def test_qinglong_blade_oracle_rejects_counterfactual_mutations() -> None:
    valid = _observe_qinglong("accept")
    assert _qinglong_violations(valid) == set()
    cases = (
        (replace(valid, chain_statuses=(BasicUseStatus.EVADED.value,)), "QL1_FOLLOW_UP_CHAIN"),
        (replace(valid, chain_statuses=(BasicUseStatus.DAMAGED.value,)), "QL1_FOLLOW_UP_CHAIN"),
        (replace(valid, final_damage_nature=None), "QL2_FOLLOW_UP_SETTLEMENT"),
        (replace(valid, final_damage_dealt=2), "QL2_FOLLOW_UP_SETTLEMENT"),
        (replace(valid, health=4), "QL2_FOLLOW_UP_SETTLEMENT"),
        (replace(valid, p1_hand_count=1), "QL3_MATERIALS"),
        (replace(valid, p2_hand_count=1), "QL3_MATERIALS"),
        (replace(valid, decision_actors=(int(P2),)), "QL4_DECISION_SCOPE"),
        (replace(valid, weapon_retained=False), "QL5_WEAPON_REMAINS"),
        (replace(valid, pending_effects=1), "QL6_CLOSURE"),
        (replace(valid, invariants_clean=False), "QL7_INVARIANTS"),
    )
    for mutated, code in cases:
        assert code in _qinglong_violations(mutated)


@dataclass(frozen=True, slots=True)
class QilinObservation:
    scenario: str
    status: str
    health: int
    alive: bool
    damage_dealt: int | None
    mounts_remaining: tuple[str, ...]
    shown_mount_names: tuple[str, ...]
    chosen_mount_in_discard: bool
    decision_count: int
    decision_before_damage_after: bool
    pending_effects: int
    open_resolutions: bool
    invariants_clean: bool


_EXPECTED_QILIN = {
    "accept_single": {
        "status": BasicUseStatus.DAMAGED.value,
        "health": 3,
        "alive": True,
        "damage_dealt": 1,
        "mounts_remaining": (),
        "chosen_mount_in_discard": True,
        "decision_count": 1,
        "decision_before_damage_after": True,
    },
    "decline_single": {
        "status": BasicUseStatus.DAMAGED.value,
        "health": 3,
        "alive": True,
        "damage_dealt": 1,
        "mounts_remaining": (OFFENSIVE_MOUNT,),
        "chosen_mount_in_discard": False,
        "decision_count": 1,
        "decision_before_damage_after": True,
    },
    "choose_two": {
        "status": BasicUseStatus.DAMAGED.value,
        "health": 3,
        "alive": True,
        "damage_dealt": 1,
        "mounts_remaining": (OFFENSIVE_MOUNT,),
        "chosen_mount_in_discard": True,
        "decision_count": 2,
        "decision_before_damage_after": True,
    },
    "no_mount": {
        "status": BasicUseStatus.DAMAGED.value,
        "health": 3,
        "alive": True,
        "damage_dealt": 1,
        "mounts_remaining": (),
        "chosen_mount_in_discard": False,
        "decision_count": 0,
        "decision_before_damage_after": False,
    },
    "lethal": {
        "status": BasicUseStatus.DAMAGED.value,
        "health": 0,
        "alive": False,
        "damage_dealt": 1,
        "mounts_remaining": (),
        "chosen_mount_in_discard": True,
        "decision_count": 1,
        "decision_before_damage_after": True,
    },
}


def _qilin_violations(observation: QilinObservation) -> set[str]:
    expected = _EXPECTED_QILIN.get(observation.scenario)
    if expected is None:
        return {"QLN0_SCENARIO"}
    violations: set[str] = set()
    for field, code in (
        ("status", "QLN1_SETTLEMENT"),
        ("health", "QLN1_SETTLEMENT"),
        ("alive", "QLN1_SETTLEMENT"),
        ("damage_dealt", "QLN1_SETTLEMENT"),
        ("mounts_remaining", "QLN2_MOUNT_DISCARD"),
        ("chosen_mount_in_discard", "QLN2_MOUNT_DISCARD"),
        ("decision_count", "QLN3_OPTIONAL_TRIGGER"),
        ("decision_before_damage_after", "QLN4_PRE_HP_TIMING"),
    ):
        if getattr(observation, field) != expected[field]:
            violations.add(code)
    if observation.pending_effects or observation.open_resolutions:
        violations.add("QLN5_CLOSURE")
    if not observation.invariants_clean:
        violations.add("QLN6_INVARIANTS")
    return violations


def _observe_qilin(scenario: str) -> QilinObservation:
    if scenario == "accept_single":
        answers: tuple[bool | int | None, ...] = (True,)
    elif scenario == "decline_single":
        answers = (False,)
    elif scenario == "choose_two":
        answers = (True, 1)
    elif scenario == "lethal":
        answers = (True,)
    else:
        answers = ()
    responder = _Answers(answers)
    runtime, rules, recorder, _ids = _basic_runtime(
        {1: (), 2: ()}, policies={P1: ScriptedPolicy(responder)}
    )
    state = runtime.state
    slash = _give(state, P1, SLASH)
    _equip(state, P1, QILIN)
    if scenario == "choose_two":
        _equip(state, P2, OFFENSIVE_MOUNT)
        _equip(state, P2, DEFENSIVE_MOUNT)
    elif scenario != "no_mount":
        _equip(state, P2, OFFENSIVE_MOUNT)
    if scenario == "lethal":
        state.players[P2].health = 1
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, rules.use_slash(P1, slash, P2))
    damage = outcome.damage
    decisions = _decisions(recorder)
    damage_after = next(
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "damage.after"
    )
    decision_before_after = bool(decisions) and decisions[0].seq < damage_after.seq
    shown_names: tuple[str, ...] = ()
    if len(responder.views) > 1:
        shown_names = tuple(
            option.label.removeprefix("坐骑：") for option in responder.views[1].options
        )
    return QilinObservation(
        scenario=scenario,
        status=outcome.status.value,
        health=state.players[P2].health,
        alive=state.players[P2].alive,
        damage_dealt=None if damage is None else damage.dealt,
        mounts_remaining=tuple(
            state.cards[card].name for card in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2))
        ),
        shown_mount_names=shown_names,
        chosen_mount_in_discard=outcome.discarded_mount in state.cards_in(DISCARD),
        decision_count=len(decisions),
        decision_before_damage_after=decision_before_after,
        pending_effects=_pending(rules, outcome.effects),
        open_resolutions=bool(rules.context.resolutions.stack),
        invariants_clean=state.invariant_violations() == [],
    )


def test_qilin_bow_optional_mount_discard_matches_source_oracle() -> None:
    for scenario in _EXPECTED_QILIN:
        observation = _observe_qilin(scenario)
        assert _qilin_violations(observation) == set(), observation


def test_qilin_bow_oracle_rejects_counterfactual_mutations() -> None:
    valid = _observe_qilin("accept_single")
    assert _qilin_violations(valid) == set()
    cases = (
        (replace(valid, status=BasicUseStatus.EVADED.value), "QLN1_SETTLEMENT"),
        (replace(valid, health=4), "QLN1_SETTLEMENT"),
        (replace(valid, alive=False), "QLN1_SETTLEMENT"),
        (replace(valid, damage_dealt=None), "QLN1_SETTLEMENT"),
        (replace(valid, mounts_remaining=(OFFENSIVE_MOUNT,)), "QLN2_MOUNT_DISCARD"),
        (replace(valid, chosen_mount_in_discard=False), "QLN2_MOUNT_DISCARD"),
        (replace(valid, decision_count=0), "QLN3_OPTIONAL_TRIGGER"),
        (replace(valid, decision_before_damage_after=False), "QLN4_PRE_HP_TIMING"),
        (replace(valid, pending_effects=1), "QLN5_CLOSURE"),
        (replace(valid, invariants_clean=False), "QLN6_INVARIANTS"),
    )
    for mutated, code in cases:
        assert code in _qilin_violations(mutated)


def test_qilin_bow_does_not_trigger_on_duel_or_chain_damage() -> None:
    runtime, rules, recorder, _ids = _trick_runtime({1: (), 2: ()})
    state = runtime.state
    duel = _give(state, P1, DUEL)
    _equip(state, P1, QILIN)
    mount = _equip(state, P2, OFFENSIVE_MOUNT)
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, rules.use_duel(P1, duel, P2))
    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == (mount,)
    assert _decisions(recorder) == []

    runtime2, rules2, recorder2, _ids2 = _basic_runtime(
        {1: (FIRE_SLASH,), 2: (), 3: ()}, seats=(1, 2, 3)
    )
    state2 = runtime2.state
    slash = state2.hand(P1)[0]
    _equip(state2, P1, QILIN)
    other_mount = _equip(state2, P3, OFFENSIVE_MOUNT)
    runtime2.set_mark(P2, "standard_military.chain", "chained", 1)
    runtime2.set_mark(P3, "standard_military.chain", "chained", 1)
    enter_play(runtime2, 1, 1)
    outcome2 = drive(runtime2, rules2.use_slash(P1, slash, P2))
    assert outcome2.damage is not None and len(outcome2.damage.follow_up) == 1
    assert state2.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P3)) == (other_mount,)
    assert _decisions(recorder2) == []


@dataclass(frozen=True, slots=True)
class ZhuqueObservation:
    scenario: str
    status: str
    nature: str | None
    dealt: int | None
    health: int
    changed_by: str | None
    armor_retained: bool
    decision_actors: tuple[int, ...]
    pending_effects: int
    open_resolutions: bool
    invariants_clean: bool


_EXPECTED_ZHUQUE = {
    "accept_normal": {
        "status": BasicUseStatus.DAMAGED.value,
        "nature": DamageNature.FIRE.value,
        "dealt": 1,
        "health": 3,
        "changed_by": ZHUQUE,
        "armor_retained": False,
        "decision_actors": (int(P1),),
    },
    "decline_normal": {
        "status": BasicUseStatus.DAMAGED.value,
        "nature": DamageNature.NORMAL.value,
        "dealt": 1,
        "health": 3,
        "changed_by": None,
        "armor_retained": False,
        "decision_actors": (int(P1),),
    },
    "accept_vs_vine": {
        "status": BasicUseStatus.DAMAGED.value,
        "nature": DamageNature.FIRE.value,
        "dealt": 2,
        "health": 2,
        "changed_by": ZHUQUE,
        "armor_retained": True,
        "decision_actors": (int(P1),),
    },
    "decline_vs_vine": {
        "status": BasicUseStatus.INVALIDATED.value,
        "nature": None,
        "dealt": None,
        "health": 4,
        "changed_by": None,
        "armor_retained": True,
        "decision_actors": (int(P1),),
    },
    "fire_no_prompt": {
        "status": BasicUseStatus.DAMAGED.value,
        "nature": DamageNature.FIRE.value,
        "dealt": 1,
        "health": 3,
        "changed_by": None,
        "armor_retained": False,
        "decision_actors": (),
    },
    "thunder_no_prompt": {
        "status": BasicUseStatus.DAMAGED.value,
        "nature": DamageNature.THUNDER.value,
        "dealt": 1,
        "health": 3,
        "changed_by": None,
        "armor_retained": False,
        "decision_actors": (),
    },
}


def _zhuque_violations(observation: ZhuqueObservation) -> set[str]:
    expected = _EXPECTED_ZHUQUE.get(observation.scenario)
    if expected is None:
        return {"Z0_SCENARIO"}
    violations: set[str] = set()
    for field, code in (
        ("status", "Z1_FIRE_CONVERSION"),
        ("nature", "Z1_FIRE_CONVERSION"),
        ("dealt", "Z1_FIRE_CONVERSION"),
        ("health", "Z1_FIRE_CONVERSION"),
        ("changed_by", "Z2_ATTRIBUTION"),
        ("armor_retained", "Z3_ARMOR_LIFECYCLE"),
        ("decision_actors", "Z4_CONFIRM_SCOPE"),
    ):
        if getattr(observation, field) != expected[field]:
            violations.add(code)
    if observation.pending_effects or observation.open_resolutions:
        violations.add("Z5_CLOSURE")
    if not observation.invariants_clean:
        violations.add("Z6_INVARIANTS")
    return violations


def _observe_zhuque(scenario: str) -> ZhuqueObservation:
    answers: tuple[bool | int | None, ...]
    if scenario.startswith("accept"):
        answers = (True,)
    elif scenario.startswith("decline"):
        answers = (False,)
    else:
        answers = ()
    policy = _Answers(answers)
    runtime, rules, recorder, _ids = _basic_runtime(
        {1: (), 2: ()}, policies={P1: ScriptedPolicy(policy)}
    )
    state = runtime.state
    face = {
        "fire_no_prompt": FIRE_SLASH,
        "thunder_no_prompt": THUNDER_SLASH,
    }.get(scenario, SLASH)
    slash = _give(state, P1, face)
    _equip(state, P1, ZHUQUE)
    armor: CardId | None = None
    if scenario.endswith("vs_vine"):
        armor = _equip(state, P2, VINE)
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, rules.use_slash(P1, slash, P2))
    damage = outcome.damage
    return ZhuqueObservation(
        scenario=scenario,
        status=outcome.status.value,
        nature=None if damage is None else damage.nature.value,
        dealt=None if damage is None else damage.dealt,
        health=state.players[P2].health,
        changed_by=outcome.nature_changed_by,
        armor_retained=(
            armor is not None and armor in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2))
        ),
        decision_actors=tuple(record.player for record in _decisions(recorder)),
        pending_effects=_pending(rules, outcome.effects),
        open_resolutions=bool(rules.context.resolutions.stack),
        invariants_clean=state.invariant_violations() == [],
    )


def test_zhuque_fan_nature_change_matches_source_oracle() -> None:
    for scenario in _EXPECTED_ZHUQUE:
        observation = _observe_zhuque(scenario)
        assert _zhuque_violations(observation) == set(), observation


def test_zhuque_fan_oracle_rejects_counterfactual_mutations() -> None:
    valid = _observe_zhuque("accept_normal")
    assert _zhuque_violations(valid) == set()
    cases = (
        (replace(valid, status=BasicUseStatus.INVALIDATED.value), "Z1_FIRE_CONVERSION"),
        (replace(valid, nature=DamageNature.NORMAL.value), "Z1_FIRE_CONVERSION"),
        (replace(valid, dealt=2), "Z1_FIRE_CONVERSION"),
        (replace(valid, health=2), "Z1_FIRE_CONVERSION"),
        (replace(valid, changed_by=None), "Z2_ATTRIBUTION"),
        (replace(valid, armor_retained=True), "Z3_ARMOR_LIFECYCLE"),
        (replace(valid, decision_actors=()), "Z4_CONFIRM_SCOPE"),
        (replace(valid, pending_effects=1), "Z5_CLOSURE"),
        (replace(valid, invariants_clean=False), "Z6_INVARIANTS"),
    )
    for mutated, code in cases:
        assert code in _zhuque_violations(mutated)


def test_zhuque_fan_applies_after_wusheng_conversion() -> None:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-zhuque-wusheng",
            version="1",
            generals=(GuanYu,),
        ),
        digest="a" * 64,
    )
    responder = _Answers((True,))
    runtime, rules, recorder, _ids = _basic_runtime(
        {1: (), 2: ()},
        policies={P1: ScriptedPolicy(responder)},
        triggers=RuleBook(registry.resolve()),
    )
    state = runtime.state
    material = _give(state, P1, PEACH, red=True)
    _equip(state, P1, ZHUQUE)
    state.players[P1].skills.append(SkillGrant(1, WUSHENG))
    enter_play(runtime, 1, 1)
    request = UseCardRequest(
        user=P1,
        name=SLASH,
        materials=(material,),
        targets=(P2,),
        source_skill=WUSHENG,
        source_instance=1,
        reason="test/zhuque-after-wusheng",
    )
    execution = drive(runtime, use_card(rules, request))
    outcome = execution.outcome
    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.nature_changed_by == ZHUQUE
    assert outcome.damage is not None
    assert (outcome.damage.nature, outcome.damage.dealt) == (
        DamageNature.FIRE,
        1,
    )
    assert execution.use.logical.source_skill == WUSHENG
    assert execution.use.logical.virtual
    assert execution.use.logical.name == FIRE_SLASH
    assert execution.use.logical.materials == (material,)
    assert execution.use.history_name == execution.committed.logical.name == SLASH
    assert state.players[P2].health == 3
    assert len(_decisions(recorder)) == 1
    assert state.invariant_violations() == []


def test_borrow_sword_forced_slash_uses_owner_weapon_effects_independently() -> None:
    # A weapon belongs to the actor who actually uses the Slash, not to the
    # Borrow Sword user. Production routes the forced use through the same
    # card-use entry, where the acting player's equipped weapon is read.
    runtime, _trick, _recorder, ids, responder = _borrow_runtime({1: (BORROW_SWORD,), 2: (), 3: ()})
    state = runtime.state
    borrow = ids[1][0]
    slash = _give(state, P2, SLASH, red=False)
    _equip(state, P2, QINGGANG)
    shield = _equip(state, P3, RENWANG)
    responder.slash_script.append((P2, slash))
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, TrickCardRules(runtime).use_borrow_sword(P1, borrow, P2, P3))
    forced = outcome.slash
    assert outcome.status is TrickUseStatus.RESOLVED
    assert forced is not None
    assert not forced.evaded and forced.invalidated_by is None
    assert forced.damage is not None and forced.damage.dealt == 1
    assert state.players[P3].health == 3
    assert shield in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P3))
    assert state.invariant_violations() == []
