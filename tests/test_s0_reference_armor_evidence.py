"""Independent source-derived evidence for identity-mode armor cards.

The local expectations are distilled from ``bahamut-2018.3-16`` sn=123
(八卦阵、仁王盾、藤甲、白银狮子), sn=114 (invalid/ineffective and movement),
sn=117 (use/response and area-trick windows), and sn=118 (damage/HP windows).
Production is exercised through the shared card-use, Evade, damage, area-trick
and equipment-loss paths on the real target deck.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import DamageNature
from sgs.rules.standard_military.basic import (
    EVADE,
    FIRE_SLASH,
    SLASH,
    THUNDER_SLASH,
    WINE,
    BasicUseStatus,
)
from sgs.rules.standard_military.tricks import (
    ARCHERY,
    DISMANTLE,
    SAVAGE,
    TrickCardArea,
    TrickUseStatus,
)
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime
from tests.test_standard_military_tricks import _responder_runtime
from tests.test_standard_military_tricks import _runtime as _trick_runtime

P1, P2 = PlayerId(1), PlayerId(2)
DECK = ZoneRef(ZoneKind.DECK)
DISCARD = ZoneRef(ZoneKind.DISCARD)
RED_SUITS = {"heart", "diamond"}

BAGUA = "八卦阵"
RENWANG = "仁王盾"
VINE = "藤甲"
SILVER_LION = "白银狮子"
GUDINGDAO = "古锭刀"
ZHUQUE = "朱雀羽扇"


class _Answers:
    """Return scripted optional accepts/declines and public option indexes."""

    def __init__(self, answers: tuple[bool | int | None, ...]) -> None:
        self.answers = list(answers)
        self.asked: list[int] = []

    def __call__(
        self, observation: Observation, _request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        self.asked.append(int(observation.observer))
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
        return pick(view.options[answer].handle)


def _equip(state: GameState, player: PlayerId, name: str) -> CardId:
    card = next(item for item in state.cards_in(DECK) if state.cards[item].name == name)
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def _give_where(
    state: GameState,
    player: PlayerId,
    predicate: Any,
) -> CardId:
    card = next(item for item in state.cards_in(DECK) if predicate(state.cards[item]))
    state.move_cards((card,), ZoneRef(ZoneKind.HAND, player))
    return card


def _write_top(state: GameState, card: CardId) -> None:
    deck = state.cards_in(DECK)
    prefix = deck[: deck.index(card)]
    if prefix:
        state.move_cards(prefix, DISCARD)
        state.move_cards(prefix, DECK)
    assert state.cards_in(DECK)[0] == card


def _decisions(recorder: Any) -> list[DecisionRecord]:
    return [record for record in recorder.records if isinstance(record, DecisionRecord)]


@dataclass(frozen=True, slots=True)
class BaguaObservation:
    scenario: str
    decision_actors: tuple[int, ...]
    judgment_count: int
    judgment_red: bool
    judgment_produced_evade: bool
    judgment_card_discarded: bool
    armor_retained: bool
    virtual_use: bool
    virtual_name: str | None
    virtual_generated_by: str | None
    virtual_material_count: int
    physical_response: bool
    status: str
    target_health: int
    target_hand_count: int
    pending_effects: int
    open_resolutions: bool
    invariants_clean: bool


_EXPECTED_BAGUA = {
    "red": {
        "decision_actors": (int(P2),),
        "judgment_count": 1,
        "judgment_red": True,
        "judgment_produced_evade": True,
        "judgment_card_discarded": True,
        "armor_retained": True,
        "virtual_use": True,
        "virtual_name": EVADE,
        "virtual_generated_by": BAGUA,
        "virtual_material_count": 0,
        "physical_response": False,
        "status": BasicUseStatus.EVADED.value,
        "target_health": 4,
        "target_hand_count": 1,
    },
    "black_then_decline": {
        "decision_actors": (int(P2), int(P2)),
        "judgment_count": 1,
        "judgment_red": False,
        "judgment_produced_evade": False,
        "judgment_card_discarded": True,
        "armor_retained": True,
        "virtual_use": False,
        "virtual_name": None,
        "virtual_generated_by": None,
        "virtual_material_count": 0,
        "physical_response": False,
        "status": BasicUseStatus.DAMAGED.value,
        "target_health": 3,
        "target_hand_count": 1,
    },
    "decline_then_physical": {
        "decision_actors": (int(P2), int(P2)),
        "judgment_count": 0,
        "judgment_red": False,
        "judgment_produced_evade": False,
        "judgment_card_discarded": False,
        "armor_retained": True,
        "virtual_use": False,
        "virtual_name": None,
        "virtual_generated_by": None,
        "virtual_material_count": 0,
        "physical_response": True,
        "status": BasicUseStatus.EVADED.value,
        "target_health": 4,
        "target_hand_count": 0,
    },
}


def _bagua_violations(observation: BaguaObservation) -> set[str]:
    expected = _EXPECTED_BAGUA.get(observation.scenario)
    if expected is None:
        return {"B0_SCENARIO"}
    violations: set[str] = set()
    for field, code in (
        ("decision_actors", "B1_ATTEMPT_ORDER"),
        ("judgment_count", "B2_JUDGMENT"),
        ("judgment_red", "B2_JUDGMENT"),
        ("judgment_produced_evade", "B2_JUDGMENT"),
        ("judgment_card_discarded", "B2_JUDGMENT"),
        ("armor_retained", "B3_ARMOR_STAYS"),
        ("virtual_use", "B4_VIRTUAL_EVADE"),
        ("virtual_name", "B4_VIRTUAL_EVADE"),
        ("virtual_generated_by", "B4_VIRTUAL_EVADE"),
        ("virtual_material_count", "B4_VIRTUAL_EVADE"),
        ("physical_response", "B5_ORDINARY_FALLBACK"),
        ("status", "B6_OUTCOME"),
        ("target_health", "B6_OUTCOME"),
        ("target_hand_count", "B7_CARD_CONSERVATION"),
    ):
        if getattr(observation, field) != expected[field]:
            violations.add(code)
    if observation.pending_effects or observation.open_resolutions:
        violations.add("B8_CLOSURE")
    if not observation.invariants_clean:
        violations.add("B9_INVARIANTS")
    return violations


def _observe_bagua(scenario: str) -> BaguaObservation:
    answers: tuple[bool | int | None, ...]
    if scenario == "red":
        answers = (True,)
        red = True
    elif scenario == "black_then_decline":
        answers = (True, None)
        red = False
    else:
        answers = (None, True)
        red = False
    policy = _Answers(answers)
    runtime, rules, recorder, _ids = _basic_runtime(
        {1: (SLASH,), 2: (EVADE,)},
        policies={P2: ScriptedPolicy(policy)},
    )
    state = runtime.state
    slash = state.hand(P1)[0]
    armor = _equip(state, P2, BAGUA)
    if scenario != "decline_then_physical":
        top = next(
            card for card in state.cards_in(DECK) if (state.cards[card].suit in RED_SUITS) is red
        )
        _write_top(state, top)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    bagua = outcome.bagua
    virtual_use = outcome.response_use is not None and outcome.response is None
    pending = sum(int(rules.context.card_uses.is_pending(effect)) for effect in outcome.effects)
    return BaguaObservation(
        scenario=scenario,
        decision_actors=tuple(record.player for record in _decisions(recorder)),
        judgment_count=len(outcome.bagua_judgments),
        judgment_red=bool(bagua is not None and bagua.red),
        judgment_produced_evade=bool(bagua is not None and bagua.produced_evade),
        judgment_card_discarded=bool(
            bagua is not None and bagua.judgment_card in state.cards_in(DISCARD)
        ),
        armor_retained=armor in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)),
        virtual_use=virtual_use,
        virtual_name=(
            outcome.response_use.logical.name
            if virtual_use and outcome.response_use is not None
            else None
        ),
        virtual_generated_by=(
            outcome.response_use.logical.generated_by
            if virtual_use and outcome.response_use is not None
            else None
        ),
        virtual_material_count=(
            len(outcome.response_use.logical.materials)
            if virtual_use and outcome.response_use is not None
            else 0
        ),
        physical_response=outcome.response is not None,
        status=outcome.status.value,
        target_health=state.players[P2].health,
        target_hand_count=len(state.hand(P2)),
        pending_effects=pending,
        open_resolutions=bool(rules.context.resolutions.stack),
        invariants_clean=state.invariant_violations() == [],
    )


def test_bagua_judgment_and_fallback_match_source_oracle() -> None:
    for scenario in _EXPECTED_BAGUA:
        observation = _observe_bagua(scenario)
        assert _bagua_violations(observation) == set(), observation


def test_bagua_oracle_rejects_counterfactual_mutations() -> None:
    valid = _observe_bagua("red")
    assert _bagua_violations(valid) == set()
    cases = (
        (replace(valid, decision_actors=()), "B1_ATTEMPT_ORDER"),
        (replace(valid, judgment_count=0), "B2_JUDGMENT"),
        (replace(valid, judgment_red=False), "B2_JUDGMENT"),
        (replace(valid, judgment_produced_evade=False), "B2_JUDGMENT"),
        (replace(valid, judgment_card_discarded=False), "B2_JUDGMENT"),
        (replace(valid, armor_retained=False), "B3_ARMOR_STAYS"),
        (replace(valid, virtual_use=False), "B4_VIRTUAL_EVADE"),
        (replace(valid, virtual_generated_by=None), "B4_VIRTUAL_EVADE"),
        (replace(valid, virtual_material_count=1), "B4_VIRTUAL_EVADE"),
        (replace(valid, physical_response=True), "B5_ORDINARY_FALLBACK"),
        (replace(valid, status=BasicUseStatus.DAMAGED.value, target_health=3), "B6_OUTCOME"),
        (replace(valid, target_hand_count=0), "B7_CARD_CONSERVATION"),
        (replace(valid, pending_effects=1), "B8_CLOSURE"),
        (replace(valid, invariants_clean=False), "B9_INVARIANTS"),
    )
    for mutated, code in cases:
        assert code in _bagua_violations(mutated)


@dataclass(frozen=True, slots=True)
class RenwangObservation:
    scenario: str
    status: str
    target_health: int
    shield_retained: bool
    slash_discarded: bool
    decision_count: int
    target_hand_count: int
    pending_effects: int
    open_resolutions: bool
    invariants_clean: bool


_EXPECTED_RENWANG = {
    "black_normal": {
        "status": BasicUseStatus.INVALIDATED.value,
        "target_health": 4,
        "shield_retained": True,
        "slash_discarded": True,
        "decision_count": 0,
        "target_hand_count": 1,
    },
    "red_normal": {
        "status": BasicUseStatus.DAMAGED.value,
        "target_health": 3,
        "shield_retained": True,
        "slash_discarded": True,
        "decision_count": 1,
        "target_hand_count": 1,
    },
    "black_thunder": {
        "status": BasicUseStatus.INVALIDATED.value,
        "target_health": 4,
        "shield_retained": True,
        "slash_discarded": True,
        "decision_count": 0,
        "target_hand_count": 0,
    },
}


def _renwang_violations(observation: RenwangObservation) -> set[str]:
    expected = _EXPECTED_RENWANG.get(observation.scenario)
    if expected is None:
        return {"R0_SCENARIO"}
    violations: set[str] = set()
    for field, code in (
        ("status", "R1_BLACK_SLASH_INVALID"),
        ("target_health", "R1_BLACK_SLASH_INVALID"),
        ("shield_retained", "R2_ARMOR_PRESERVED"),
        ("slash_discarded", "R3_SLASH_SETTLED"),
        ("decision_count", "R4_NO_EVADE_WINDOW"),
        ("target_hand_count", "R5_CARDS_CONSERVED"),
    ):
        if getattr(observation, field) != expected[field]:
            violations.add(code)
    if observation.pending_effects or observation.open_resolutions:
        violations.add("R6_CLOSURE")
    if not observation.invariants_clean:
        violations.add("R7_INVARIANTS")
    return violations


def _observe_renwang(scenario: str) -> RenwangObservation:
    policy = _Answers((None,)) if scenario == "red_normal" else _Answers(())
    runtime, rules, recorder, _ids = _basic_runtime(
        {1: (), 2: ()},
        policies={P2: ScriptedPolicy(policy)},
    )
    state = runtime.state
    face = {
        "black_thunder": THUNDER_SLASH,
    }.get(scenario, SLASH)
    want_red = scenario == "red_normal"
    slash = _give_where(
        state,
        P1,
        lambda card: card.name == face and (card.suit in RED_SUITS) is want_red,
    )
    shield = _equip(state, P2, RENWANG)
    if scenario in ("black_normal", "red_normal"):
        _give_where(state, P2, lambda card: card.name == EVADE)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    pending = sum(int(rules.context.card_uses.is_pending(effect)) for effect in outcome.effects)
    return RenwangObservation(
        scenario=scenario,
        status=outcome.status.value,
        target_health=state.players[P2].health,
        shield_retained=shield in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)),
        slash_discarded=slash in state.cards_in(DISCARD),
        decision_count=len(_decisions(recorder)),
        target_hand_count=len(state.hand(P2)),
        pending_effects=pending,
        open_resolutions=bool(rules.context.resolutions.stack),
        invariants_clean=state.invariant_violations() == [],
    )


def test_renwang_black_slash_protection_matches_source_oracle() -> None:
    for scenario in _EXPECTED_RENWANG:
        observation = _observe_renwang(scenario)
        assert _renwang_violations(observation) == set(), observation


def test_renwang_oracle_rejects_counterfactual_mutations() -> None:
    valid = _observe_renwang("black_normal")
    assert _renwang_violations(valid) == set()
    cases = (
        (replace(valid, status=BasicUseStatus.DAMAGED.value), "R1_BLACK_SLASH_INVALID"),
        (replace(valid, target_health=3), "R1_BLACK_SLASH_INVALID"),
        (replace(valid, shield_retained=False), "R2_ARMOR_PRESERVED"),
        (replace(valid, slash_discarded=False), "R3_SLASH_SETTLED"),
        (replace(valid, decision_count=1), "R4_NO_EVADE_WINDOW"),
        (replace(valid, target_hand_count=0), "R5_CARDS_CONSERVED"),
        (replace(valid, pending_effects=1), "R6_CLOSURE"),
        (replace(valid, invariants_clean=False), "R7_INVARIANTS"),
    )
    for mutated, code in cases:
        assert code in _renwang_violations(mutated)


def test_renwang_invalidates_zhuque_converted_black_fire_slash() -> None:
    # A black normal Slash changed to fire by 朱雀羽扇 keeps its physical
    # black color; 仁王盾 invalidates black Slash faces before any Evade.
    responder = _Answers((True,))
    runtime, rules, recorder, _ids = _basic_runtime(
        {1: (), 2: ()},
        policies={P1: ScriptedPolicy(responder)},
    )
    state = runtime.state
    slash = _give_where(
        state,
        P1,
        lambda card: card.name == SLASH and card.suit not in RED_SUITS,
    )
    _equip(state, P1, ZHUQUE)
    shield = _equip(state, P2, RENWANG)
    _give_where(state, P2, lambda card: card.name == EVADE)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.INVALIDATED
    assert outcome.nature_changed_by == ZHUQUE
    assert outcome.invalidated_by == RENWANG
    assert outcome.damage is None
    assert state.players[P2].health == 4
    assert shield in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2))
    assert len(state.hand(P2)) == 1
    assert [record.player for record in _decisions(recorder)] == [int(P1)]


@dataclass(frozen=True, slots=True)
class VineSlashObservation:
    scenario: str
    status: str
    health: int
    armor_retained: bool
    slash_discarded: bool
    damage_nature: str | None
    requested: int | None
    dealt: int | None
    decision_count: int
    pending_effects: int
    open_resolutions: bool
    invariants_clean: bool


_EXPECTED_VINE_SLASH = {
    "normal": {
        "status": BasicUseStatus.INVALIDATED.value,
        "health": 4,
        "armor_retained": True,
        "slash_discarded": True,
        "damage_nature": None,
        "requested": None,
        "dealt": None,
        "decision_count": 0,
    },
    "fire": {
        "status": BasicUseStatus.DAMAGED.value,
        "health": 2,
        "armor_retained": True,
        "slash_discarded": True,
        "damage_nature": DamageNature.FIRE.value,
        "requested": 1,
        "dealt": 2,
        "decision_count": 0,
    },
    "thunder": {
        "status": BasicUseStatus.DAMAGED.value,
        "health": 3,
        "armor_retained": True,
        "slash_discarded": True,
        "damage_nature": DamageNature.THUNDER.value,
        "requested": 1,
        "dealt": 1,
        "decision_count": 0,
    },
}


def _vine_slash_violations(observation: VineSlashObservation) -> set[str]:
    expected = _EXPECTED_VINE_SLASH.get(observation.scenario)
    if expected is None:
        return {"V0_SCENARIO"}
    violations: set[str] = set()
    for field, code in (
        ("status", "V1_SLASH_INVALIDATION"),
        ("health", "V1_SLASH_INVALIDATION"),
        ("armor_retained", "V2_ARMOR_STAYS"),
        ("slash_discarded", "V3_SLASH_SETTLED"),
        ("damage_nature", "V4_FIRE_BONUS"),
        ("requested", "V4_FIRE_BONUS"),
        ("dealt", "V4_FIRE_BONUS"),
        ("decision_count", "V5_NO_ACCEPT_TRIGGER"),
    ):
        if getattr(observation, field) != expected[field]:
            violations.add(code)
    if observation.pending_effects or observation.open_resolutions:
        violations.add("V6_CLOSURE")
    if not observation.invariants_clean:
        violations.add("V7_INVARIANTS")
    return violations


def _observe_vine_slash(scenario: str) -> VineSlashObservation:
    face = {
        "normal": SLASH,
        "fire": FIRE_SLASH,
        "thunder": THUNDER_SLASH,
    }[scenario]
    runtime, rules, recorder, _ids = _basic_runtime({1: (face,), 2: ()})
    state = runtime.state
    slash = state.hand(P1)[0]
    armor = _equip(state, P2, VINE)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    damage = outcome.damage
    pending = sum(int(rules.context.card_uses.is_pending(effect)) for effect in outcome.effects)
    return VineSlashObservation(
        scenario=scenario,
        status=outcome.status.value,
        health=state.players[P2].health,
        armor_retained=armor in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)),
        slash_discarded=slash in state.cards_in(DISCARD),
        damage_nature=None if damage is None else damage.nature.value,
        requested=None if damage is None else damage.requested,
        dealt=None if damage is None else damage.dealt,
        decision_count=len(_decisions(recorder)),
        pending_effects=pending,
        open_resolutions=bool(rules.context.resolutions.stack),
        invariants_clean=state.invariant_violations() == [],
    )


def test_vine_armor_slash_and_fire_effect_match_source_oracle() -> None:
    for scenario in _EXPECTED_VINE_SLASH:
        observation = _observe_vine_slash(scenario)
        assert _vine_slash_violations(observation) == set(), observation


def test_vine_oracle_rejects_counterfactual_mutations() -> None:
    valid = _observe_vine_slash("fire")
    assert _vine_slash_violations(valid) == set()
    cases = (
        (replace(valid, status=BasicUseStatus.INVALIDATED.value), "V1_SLASH_INVALIDATION"),
        (replace(valid, health=3), "V1_SLASH_INVALIDATION"),
        (replace(valid, armor_retained=False), "V2_ARMOR_STAYS"),
        (replace(valid, slash_discarded=False), "V3_SLASH_SETTLED"),
        (replace(valid, damage_nature=DamageNature.NORMAL.value), "V4_FIRE_BONUS"),
        (replace(valid, dealt=1), "V4_FIRE_BONUS"),
        (replace(valid, decision_count=1), "V5_NO_ACCEPT_TRIGGER"),
        (replace(valid, pending_effects=1), "V6_CLOSURE"),
        (replace(valid, invariants_clean=False), "V7_INVARIANTS"),
    )
    for mutated, code in cases:
        assert code in _vine_slash_violations(mutated)


@dataclass(frozen=True, slots=True)
class VineAreaObservation:
    trick: str
    status: str
    canceled: bool
    invalidated_by: str | None
    damage: bool
    decision_count: int
    health: int
    armor_retained: bool
    trick_discarded: bool
    pending_effects: int
    open_resolutions: bool
    invariants_clean: bool


def _vine_area_violations(observation: VineAreaObservation) -> set[str]:
    expected = VineAreaObservation(
        trick=observation.trick,
        status=TrickUseStatus.RESOLVED.value,
        canceled=False,
        invalidated_by=VINE,
        damage=False,
        decision_count=0,
        health=4,
        armor_retained=True,
        trick_discarded=True,
        pending_effects=0,
        open_resolutions=False,
        invariants_clean=True,
    )
    violations: set[str] = set()
    for field, code in (
        ("status", "VA1_SETTLEMENT"),
        ("canceled", "VA2_INVALID_NOT_CANCELED"),
        ("invalidated_by", "VA2_INVALID_NOT_CANCELED"),
        ("damage", "VA2_INVALID_NOT_CANCELED"),
        ("decision_count", "VA3_NO_RESPONSE"),
        ("health", "VA4_TARGET_UNHARMED"),
        ("armor_retained", "VA4_TARGET_UNHARMED"),
        ("trick_discarded", "VA5_MATERIAL"),
        ("pending_effects", "VA6_CLOSURE"),
        ("open_resolutions", "VA6_CLOSURE"),
        ("invariants_clean", "VA7_INVARIANTS"),
    ):
        if getattr(observation, field) != getattr(expected, field):
            violations.add(code)
    return violations


def test_vine_armor_invalidates_area_tricks_before_responses_without_generic_effect() -> None:
    for trick_name, trick in (("savage", SAVAGE), ("archery", ARCHERY)):
        runtime, rules, recorder, _ids = _trick_runtime({1: (trick,), 2: ()})
        state = runtime.state
        card = state.hand(P1)[0]
        armor = _equip(state, P2, VINE)
        enter_play(runtime, 1, 1)
        outcome = drive(
            runtime,
            rules.use_savage(P1, card) if trick == SAVAGE else rules.use_archery(P1, card),
        )
        result = outcome.results[0]
        pending = sum(int(rules.context.card_uses.is_pending(effect)) for effect in outcome.effects)
        observation = VineAreaObservation(
            trick=trick_name,
            status=outcome.status.value,
            canceled=result.canceled,
            invalidated_by=result.invalidated_by,
            damage=result.damage is not None,
            decision_count=len(_decisions(recorder)),
            health=state.players[P2].health,
            armor_retained=armor in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)),
            trick_discarded=card in state.cards_in(DISCARD),
            pending_effects=pending,
            open_resolutions=bool(rules.context.resolutions.stack),
            invariants_clean=state.invariant_violations() == [],
        )
        assert _vine_area_violations(observation) == set(), observation


def test_vine_area_oracle_rejects_counterfactual_mutations() -> None:
    runtime, rules, _recorder, _ids = _trick_runtime({1: (SAVAGE,), 2: ()})
    state = runtime.state
    card = state.hand(P1)[0]
    armor = _equip(state, P2, VINE)
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, rules.use_savage(P1, card))
    result = outcome.results[0]
    valid = VineAreaObservation(
        trick="savage",
        status=outcome.status.value,
        canceled=result.canceled,
        invalidated_by=result.invalidated_by,
        damage=result.damage is not None,
        decision_count=0,
        health=state.players[P2].health,
        armor_retained=armor in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)),
        trick_discarded=card in state.cards_in(DISCARD),
        pending_effects=0,
        open_resolutions=bool(rules.context.resolutions.stack),
        invariants_clean=state.invariant_violations() == [],
    )
    assert _vine_area_violations(valid) == set()
    cases = (
        (
            replace(valid, status=TrickUseStatus.RESOLVED.value, canceled=True),
            "VA2_INVALID_NOT_CANCELED",
        ),
        (replace(valid, invalidated_by=None), "VA2_INVALID_NOT_CANCELED"),
        (replace(valid, damage=True), "VA2_INVALID_NOT_CANCELED"),
        (replace(valid, decision_count=1), "VA3_NO_RESPONSE"),
        (replace(valid, health=3), "VA4_TARGET_UNHARMED"),
        (replace(valid, armor_retained=False), "VA4_TARGET_UNHARMED"),
        (replace(valid, trick_discarded=False), "VA5_MATERIAL"),
        (replace(valid, pending_effects=1), "VA6_CLOSURE"),
        (replace(valid, invariants_clean=False), "VA7_INVARIANTS"),
    )
    for mutated, code in cases:
        assert code in _vine_area_violations(mutated)


def test_vine_fire_bonus_applies_to_direct_fire_damage() -> None:
    runtime, rules, _recorder, _ids = _basic_runtime({1: (), 2: ()})
    state = runtime.state
    _equip(state, P2, VINE)
    enter_play(runtime, 1, 1)
    outcome = drive(
        runtime,
        rules.context.resolve_damage(P1, P2, 1, nature=DamageNature.FIRE),
    )
    assert (outcome.requested, outcome.dealt, outcome.nature) == (
        1,
        2,
        DamageNature.FIRE,
    )
    assert state.players[P2].health == 2
    assert state.invariant_violations() == []


@dataclass(frozen=True, slots=True)
class SilverLionObservation:
    scenario: str
    status: str
    requested: int | None
    dealt: int | None
    health_after: int
    armor_retained: bool
    recovery_recovered: int
    armor_in_discard: bool
    chosen_armor_area: bool
    pending_effects: int
    open_resolutions: bool
    invariants_clean: bool


_EXPECTED_LION = {
    "cap_after_bonuses": {
        "status": BasicUseStatus.DAMAGED.value,
        "requested": 3,
        "dealt": 1,
        "health_after": 3,
        "armor_retained": True,
        "recovery_recovered": 0,
        "armor_in_discard": False,
        "chosen_armor_area": False,
    },
    "dismantle_wounded": {
        "status": TrickUseStatus.DISCARDED.value,
        "requested": None,
        "dealt": None,
        "health_after": 3,
        "armor_retained": False,
        "recovery_recovered": 1,
        "armor_in_discard": True,
        "chosen_armor_area": True,
    },
    "dismantle_full": {
        "status": TrickUseStatus.DISCARDED.value,
        "requested": None,
        "dealt": None,
        "health_after": 4,
        "armor_retained": False,
        "recovery_recovered": 0,
        "armor_in_discard": True,
        "chosen_armor_area": True,
    },
}


def _silver_lion_violations(observation: SilverLionObservation) -> set[str]:
    expected = _EXPECTED_LION.get(observation.scenario)
    if expected is None:
        return {"L0_SCENARIO"}
    violations: set[str] = set()
    for field, code in (
        ("status", "L1_DAMAGE_CAP_OR_LOSS"),
        ("requested", "L2_DAMAGE_FINALIZATION"),
        ("dealt", "L2_DAMAGE_FINALIZATION"),
        ("health_after", "L3_RECOVERY_BOUNDED"),
        ("armor_retained", "L4_EQUIPMENT_LIFECYCLE"),
        ("recovery_recovered", "L3_RECOVERY_BOUNDED"),
        ("armor_in_discard", "L4_EQUIPMENT_LIFECYCLE"),
        ("chosen_armor_area", "L5_CHOSEN_CARD"),
    ):
        actual = getattr(observation, field)
        if field == "recovery_recovered":
            actual = 0 if actual is None else actual
        if actual != expected[field]:
            violations.add(code)
    if observation.pending_effects or observation.open_resolutions:
        violations.add("L6_CLOSURE")
    if not observation.invariants_clean:
        violations.add("L7_INVARIANTS")
    return violations


def _observe_silver_lion(scenario: str) -> SilverLionObservation:
    if scenario == "cap_after_bonuses":
        runtime, rules, _recorder, _ids = _basic_runtime({1: (WINE, SLASH), 2: ()})
        state = runtime.state
        wine, slash = state.hand(P1)
        _equip(state, P1, GUDINGDAO)
        armor = _equip(state, P2, SILVER_LION)
        enter_play(runtime, 1, 1)
        drive(runtime, rules.use_wine(P1, wine))
        outcome = drive(runtime, rules.use_slash(P1, slash, P2))
        damage = outcome.damage
        pending = sum(int(rules.context.card_uses.is_pending(effect)) for effect in outcome.effects)
        return SilverLionObservation(
            scenario=scenario,
            status=outcome.status.value,
            requested=None if damage is None else damage.requested,
            dealt=None if damage is None else damage.dealt,
            health_after=state.players[P2].health,
            armor_retained=armor in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)),
            recovery_recovered=0,
            armor_in_discard=armor in state.cards_in(DISCARD),
            chosen_armor_area=False,
            pending_effects=pending,
            open_resolutions=bool(rules.context.resolutions.stack),
            invariants_clean=state.invariant_violations() == [],
        )

    runtime, rules, _recorder, ids, responder = _responder_runtime({1: (DISMANTLE,), 2: ()})
    state = runtime.state
    trick = ids[1][0]
    armor = _equip(state, P2, SILVER_LION)
    if scenario == "dismantle_wounded":
        state.players[P2].health = 2
    responder.hidden_script.append((P1, 0))
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, rules.use_dismantle(P1, trick, P2))
    pending = sum(int(rules.context.card_uses.is_pending(effect)) for effect in outcome.effects)
    return SilverLionObservation(
        scenario=scenario,
        status=outcome.status.value,
        requested=None,
        dealt=None,
        health_after=state.players[P2].health,
        armor_retained=armor in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)),
        recovery_recovered=0 if outcome.recovery is None else outcome.recovery.recovered,
        armor_in_discard=armor in state.cards_in(DISCARD),
        chosen_armor_area=(
            outcome.chosen == armor and outcome.chosen_area is TrickCardArea.EQUIPMENT
        ),
        pending_effects=pending,
        open_resolutions=bool(rules.context.resolutions.stack),
        invariants_clean=state.invariant_violations() == [],
    )


def test_silver_lion_cap_and_loss_recovery_match_source_oracle() -> None:
    for scenario in _EXPECTED_LION:
        observation = _observe_silver_lion(scenario)
        assert _silver_lion_violations(observation) == set(), observation


def test_silver_lion_oracle_rejects_counterfactual_mutations() -> None:
    valid = _observe_silver_lion("dismantle_wounded")
    assert _silver_lion_violations(valid) == set()
    cases = (
        (replace(valid, status=TrickUseStatus.NULLIFIED.value), "L1_DAMAGE_CAP_OR_LOSS"),
        (replace(valid, health_after=2), "L3_RECOVERY_BOUNDED"),
        (replace(valid, recovery_recovered=0), "L3_RECOVERY_BOUNDED"),
        (replace(valid, armor_retained=True), "L4_EQUIPMENT_LIFECYCLE"),
        (replace(valid, armor_in_discard=False), "L4_EQUIPMENT_LIFECYCLE"),
        (replace(valid, chosen_armor_area=False), "L5_CHOSEN_CARD"),
        (replace(valid, pending_effects=1), "L6_CLOSURE"),
        (replace(valid, invariants_clean=False), "L7_INVARIANTS"),
    )
    for mutated, code in cases:
        assert code in _silver_lion_violations(mutated)
