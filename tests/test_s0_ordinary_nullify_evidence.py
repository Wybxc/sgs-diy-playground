"""Independent source-derived evidence for ordinary 无懈可击.

The selected 2018 ordinary entry gives it the use timing “before a trick
takes effect on a target”, target “this card”, and effect “cancel this card”
(sn=122). The nested response/use flow, response order and worked examples are
in sn=117/sn=112; the later National-war and other-mode variants are excluded.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import pytest

from sgs.contracts.choice import Selection
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.trace import DecisionRecord
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.standard_military.basic import PEACH
from sgs.rules.standard_military.tricks import (
    INSIGHT,
    NULLIFY,
    TrickCardRules,
    TrickRuleViolation,
    TrickUseStatus,
)
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from tests.helpers import drive, enter_play
from tests.test_standard_military_tricks import _responder_runtime

_NULLIFY_REASON = "standard_military.tricks/nullify"


def _decisions(recorder: Any) -> list[DecisionRecord]:
    return [record for record in recorder.records if isinstance(record, DecisionRecord)]


@dataclass(frozen=True, slots=True)
class OrdinaryNullifyObservation:
    base_card: int
    base_effect: int
    chain: tuple[tuple[int, int], ...]
    chain_effects: tuple[int, ...]
    target_effects: tuple[int | None, ...]
    effect_links_valid: bool
    effectiveness: tuple[bool, ...]
    decision_actions: tuple[tuple[int, bool], ...]
    deck_before: tuple[int, ...]
    deck_after: tuple[int, ...]
    drawn: tuple[int, ...]
    hands_after: tuple[tuple[int, tuple[int, ...]], ...]
    discard: tuple[int, ...]
    processing: tuple[int, ...]
    pending_effects: int
    resolutions_empty: bool
    status: str


@dataclass(frozen=True, slots=True)
class OrdinaryNullifyExpectation:
    base_card: int
    base_effect: int
    chain: tuple[tuple[int, int], ...]
    chain_effects: tuple[int, ...]
    target_effects: tuple[int | None, ...]
    effect_links_valid: bool
    effectiveness: tuple[bool, ...]
    decision_actions: tuple[tuple[int, bool], ...]
    deck_after: tuple[int, ...]
    drawn: tuple[int, ...]
    hands_after: tuple[tuple[int, tuple[int, ...]], ...]
    discard: tuple[int, ...]
    status: str = TrickUseStatus.DRAWN.value


def _violations(
    observation: OrdinaryNullifyObservation, expected: OrdinaryNullifyExpectation
) -> set[str]:
    violations: set[str] = set()
    if observation.decision_actions != expected.decision_actions:
        violations.add("O1_DECISION_SEQUENCE")
    if observation.chain != expected.chain or observation.chain_effects != expected.chain_effects:
        violations.add("O2_NULLIFIER_CHAIN")
    if observation.effectiveness != expected.effectiveness:
        violations.add("O3_PARITY")
    if (
        observation.target_effects != expected.target_effects
        or observation.effect_links_valid != expected.effect_links_valid
        or observation.base_effect != expected.base_effect
        or observation.base_card != expected.base_card
    ):
        violations.add("O4_EFFECT_LINKS")
    if observation.drawn != expected.drawn or observation.deck_after != expected.deck_after:
        violations.add("O5_BASE_EFFECT_RESTORATION")
    if observation.hands_after != expected.hands_after:
        violations.add("O6_HAND_RETENTION")
    if observation.discard != expected.discard or observation.processing:
        violations.add("O7_MATERIAL_SETTLEMENT")
    if observation.status != expected.status:
        violations.add("O8_RESULT_STATUS")
    if observation.pending_effects or not observation.resolutions_empty:
        violations.add("O9_LEDGER_CLOSURE")
    return violations


def _observe_nullify_chain() -> tuple[
    OrdinaryNullifyObservation, dict[int, list[CardId]], GameState
]:
    hands: dict[int, tuple[str, ...]] = {
        1: (INSIGHT,),
        2: (NULLIFY, NULLIFY, PEACH),
        3: (NULLIFY,),
    }
    runtime, rules, recorder, ids, responder = _responder_runtime(hands, seats=(1, 2, 3))
    state = runtime.state
    p2_first, p2_second, p2_peach = ids[2]
    p3_nullify = ids[3][0]
    insight = ids[1][0]
    responder.script.extend(
        [
            (PlayerId(2), None),
            (PlayerId(3), p3_nullify),
            (PlayerId(2), p2_first),
            (PlayerId(2), None),
        ]
    )
    enter_play(runtime, 1, 1)
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))
    outcome = drive(runtime, rules.use_insight(PlayerId(1), insight))
    decisions = [record for record in _decisions(recorder) if record.context == _NULLIFY_REASON]
    chain = tuple((int(item.user), int(item.card)) for item in outcome.nullifications)
    chain_effects = tuple(int(item.effect.id) for item in outcome.nullifications)
    first_target = outcome.nullifications[0].effect.target_effect
    target_effects: tuple[int | None, ...] = (
        None if first_target is None else int(first_target),
        *(
            int(item.effect.target_effect) if item.effect.target_effect is not None else None
            for item in outcome.nullifications[1:]
        ),
    )
    expected_targets = (int(outcome.effects[0].id), *chain_effects[:-1])
    links_valid = target_effects == expected_targets
    observation = OrdinaryNullifyObservation(
        base_card=int(insight),
        base_effect=int(outcome.effects[0].id),
        chain=chain,
        chain_effects=chain_effects,
        target_effects=target_effects,
        effect_links_valid=links_valid,
        effectiveness=tuple(bool(item.effective) for item in outcome.nullifications),
        decision_actions=tuple(
            (int(record.player), record.selected != Selection("none")) for record in decisions
        ),
        deck_before=tuple(int(card) for card in deck_before),
        deck_after=tuple(int(card) for card in state.cards_in(ZoneRef(ZoneKind.DECK))),
        drawn=tuple(int(card) for card in outcome.drawn),
        hands_after=tuple(
            (seat, tuple(int(card) for card in state.hand(PlayerId(seat)))) for seat in (1, 2, 3)
        ),
        discard=tuple(int(card) for card in state.cards_in(ZoneRef(ZoneKind.DISCARD))),
        processing=tuple(int(card) for card in state.cards_in(ZoneRef(ZoneKind.PROCESSING))),
        pending_effects=sum(
            1
            for effect in (outcome.effects[0], *(item.effect for item in outcome.nullifications))
            if rules.context.card_uses.is_pending(effect)
        ),
        resolutions_empty=rules.context.resolutions.stack == (),
        status=outcome.status.value,
    )
    assert (p2_first, p2_second, p2_peach) == tuple(ids[2])
    return observation, ids, state


def test_ordinary_nullify_production_matches_source_seat_order_parity_and_materials() -> None:
    observation, ids, state = _observe_nullify_chain()
    p2_first, p2_second, p2_peach = ids[2]
    p3_nullify = ids[3][0]
    insight = ids[1][0]
    deck_before = observation.deck_before
    top = deck_before[:2]
    expected = OrdinaryNullifyExpectation(
        base_card=int(insight),
        base_effect=observation.base_effect,
        chain=((3, int(p3_nullify)), (2, int(p2_first))),
        chain_effects=observation.chain_effects,
        target_effects=(observation.base_effect, observation.chain_effects[0]),
        effect_links_valid=True,
        effectiveness=(False, True),
        decision_actions=((2, False), (3, True), (2, True), (2, False)),
        deck_after=deck_before[2:],
        drawn=top,
        hands_after=(
            (1, (int(top[0]), int(top[1]))),
            (2, (int(p2_second), int(p2_peach))),
            (3, ()),
        ),
        discard=(int(p2_first), int(p3_nullify), int(insight)),
    )
    assert _violations(observation, expected) == set(), observation
    assert state.invariant_violations() == []


def test_ordinary_nullify_counterfactual_mutations_are_rejected_by_same_oracle() -> None:
    observation, ids, _state = _observe_nullify_chain()
    p2_first, p2_second, p2_peach = ids[2]
    p3_nullify = ids[3][0]
    insight = ids[1][0]
    drawn = observation.drawn
    deck_before = observation.deck_before
    expected = OrdinaryNullifyExpectation(
        base_card=int(insight),
        base_effect=observation.base_effect,
        chain=((3, int(p3_nullify)), (2, int(p2_first))),
        chain_effects=observation.chain_effects,
        target_effects=(observation.base_effect, observation.chain_effects[0]),
        effect_links_valid=True,
        effectiveness=(False, True),
        decision_actions=((2, False), (3, True), (2, True), (2, False)),
        deck_after=deck_before[2:],
        drawn=drawn,
        hands_after=(
            (1, (int(drawn[0]), int(drawn[1]))),
            (2, (int(p2_second), int(p2_peach))),
            (3, ()),
        ),
        discard=(int(p2_first), int(p3_nullify), int(insight)),
    )
    assert _violations(observation, expected) == set()
    assert "O1_DECISION_SEQUENCE" in _violations(
        replace(observation, decision_actions=((3, True), (2, True))), expected
    )
    assert "O2_NULLIFIER_CHAIN" in _violations(
        replace(observation, chain=((2, int(p2_first)), (3, int(p3_nullify)))), expected
    )
    assert "O3_PARITY" in _violations(replace(observation, effectiveness=(True, True)), expected)
    assert "O4_EFFECT_LINKS" in _violations(
        replace(observation, effect_links_valid=False), expected
    )
    assert "O5_BASE_EFFECT_RESTORATION" in _violations(
        replace(observation, drawn=(), status="nullified"), expected
    )
    assert "O6_HAND_RETENTION" in _violations(
        replace(observation, hands_after=((1, ()), (2, ()), (3, ()))), expected
    )
    assert "O7_MATERIAL_SETTLEMENT" in _violations(
        replace(observation, discard=tuple(reversed(observation.discard))), expected
    )
    assert "O7_MATERIAL_SETTLEMENT" in _violations(
        replace(observation, processing=(int(insight),)), expected
    )
    assert "O8_RESULT_STATUS" in _violations(replace(observation, status="unavailable"), expected)
    assert "O9_LEDGER_CLOSURE" in _violations(replace(observation, pending_effects=1), expected)
    assert "O9_LEDGER_CLOSURE" in _violations(
        replace(observation, resolutions_empty=False), expected
    )


def test_ordinary_nullify_cannot_be_used_proactively_or_outside_its_window() -> None:
    hands: dict[int, tuple[str, ...]] = {1: (INSIGHT, NULLIFY, PEACH)}
    runtime, _rules, recorder, ids, _responder = _responder_runtime(hands, seats=(1, 2))
    state = runtime.state
    nullify = ids[1][1]
    enter_play(runtime, 1, 1)
    before = state.snapshot()
    record_count = len(recorder.records)
    request = UseCardRequest(
        user=PlayerId(1),
        name=NULLIFY,
        materials=(nullify,),
        reason="source check: ordinary Nullify is a response-only before-effect card",
    )
    with pytest.raises(TrickRuleViolation, match="no production card-use rule"):
        drive(runtime, use_card(TrickCardRules(runtime), request))
    assert state.snapshot() == before
    assert len(recorder.records) == record_count
    assert state.hand(PlayerId(1)) == tuple(ids[1])
    assert _decisions(recorder) == []
