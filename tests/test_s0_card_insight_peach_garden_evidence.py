"""Independent source-derived evidence for 无中生有 and 桃园结义.

Expected target shapes, effect results, nullification parity, discard order and
health changes are derived from the distilled 2018 identity-mode card text and
the general use/nullification clauses. Production outcomes are observations,
never the source of expected values.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, replace
from typing import Any

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import CardOperation
from sgs.rules.standard_military.tricks import TrickCardRules, TrickRuleViolation
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_rule_multi_target_death import KillTargetOnEvent
from tests.test_standard_military_basic_rules import _runtime

P1, P2, P3, P4, P5 = (PlayerId(index) for index in range(1, 6))
_INSIGHT = "无中生有"
_PEACH_GARDEN = "桃园结义"
_NULLIFY = "无懈可击"
_NULLIFY_REASON = "standard_military.tricks/nullify"


def _events(recorder: Any) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def _decisions(recorder: Any) -> list[DecisionRecord]:
    return [record for record in recorder.records if isinstance(record, DecisionRecord)]


class _NullifierScript:
    """Answer only requested nullify decisions for scripted holders."""

    def __init__(self) -> None:
        self.steps: deque[tuple[PlayerId, bool]] = deque()
        self.asked: list[tuple[PlayerId, bool]] = []

    def __call__(
        self, observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert request.context.reason == _NULLIFY_REASON
        assert self.steps, "nullification policy was asked more often than scripted"
        expected, accept = self.steps.popleft()
        assert observation.observer == expected
        self.asked.append((observation.observer, accept))
        if not accept:
            return Selection("none")
        assert view.kind == "optional"
        inner = view.children[0]
        assert len(inner.options) == 1
        return Selection("some", items=(pick(inner.options[0].handle),))


@dataclass(frozen=True, slots=True)
class InsightObservation:
    user: int
    base_card: int
    kept_hand: tuple[int, ...]
    hand_after: tuple[int, ...]
    deck_before: tuple[int, ...]
    deck_after: tuple[int, ...]
    discard: tuple[int, ...]
    processing: tuple[int, ...]
    draw_events: tuple[tuple[int, int], ...]
    use_targets: tuple[int, ...]
    outcome_targets: tuple[int, ...]
    effect_targets: tuple[int, ...]
    target_event_targets: tuple[int, ...]
    committed_names: tuple[str, ...]
    committed_cards: tuple[int, ...]
    accepted_nullifiers: tuple[int, ...]
    nullifier_effective: tuple[tuple[int, bool], ...]
    user_alive: bool
    status: str


def _observe_insight(
    nullifier_players: tuple[int, ...] = (),
    *,
    kill_user: bool = False,
) -> InsightObservation:
    seats = (1, 2, 3, 4)
    hands: dict[int, tuple[str, ...]] = {
        1: (_INSIGHT,),
        2: (_NULLIFY,) if 2 in nullifier_players else (),
        3: (_NULLIFY,) if 3 in nullifier_players else (),
        4: (),
    }
    responder = _NullifierScript()
    policies = {PlayerId(seat): ScriptedPolicy(responder) for seat in seats}
    runtime, _basic, recorder, ids = _runtime(hands, seats=seats, policies=policies)
    responder.steps.extend((PlayerId(player), True) for player in nullifier_players)
    state = runtime.state
    base_card = ids[1][0]
    nullify_cards = tuple(ids[player][0] for player in nullifier_players)
    if kill_user:
        assert nullify_cards
        runtime.triggers = KillTargetOnEvent(
            lambda event: (
                event.timing == "card_committed" and event.source_card == nullify_cards[0]
            ),
            P1,
        )
    enter_play(runtime, 1, 1)
    initial_hand = state.hand(P1)
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))

    outcome = drive(runtime, TrickCardRules(runtime).use_insight(P1, base_card))

    events = _events(recorder)
    accepted = tuple(
        int(record.player)
        for record in _decisions(recorder)
        if record.context == _NULLIFY_REASON and record.accepted
    )
    return InsightObservation(
        user=int(P1),
        base_card=int(base_card),
        kept_hand=tuple(int(card) for card in initial_hand if card != base_card),
        hand_after=tuple(int(card) for card in state.hand(P1)),
        deck_before=tuple(int(card) for card in deck_before),
        deck_after=tuple(int(card) for card in state.cards_in(ZoneRef(ZoneKind.DECK))),
        discard=tuple(int(card) for card in state.cards_in(ZoneRef(ZoneKind.DISCARD))),
        processing=tuple(int(card) for card in state.cards_in(ZoneRef(ZoneKind.PROCESSING))),
        draw_events=tuple(
            (int(event.targets[0]), int(event.payload["count"]))
            for event in events
            if event.timing == "cards_drawn"
        ),
        use_targets=tuple(int(target) for target in outcome.use.targets),
        outcome_targets=tuple(int(target) for target in outcome.targets),
        effect_targets=tuple(int(effect.target) for effect in outcome.effects),
        target_event_targets=tuple(
            int(event.targets[0]) for event in events if event.timing == "card.target"
        ),
        committed_names=tuple(
            str(event.payload["name"]) for event in events if event.timing == "card_committed"
        ),
        committed_cards=tuple(
            int(event.source_card)
            for event in events
            if event.timing == "card_committed" and event.source_card is not None
        ),
        accepted_nullifiers=accepted,
        nullifier_effective=tuple(
            (int(item.user), bool(item.effective)) for item in outcome.nullifications
        ),
        user_alive=bool(state.players[P1].alive),
        status=outcome.status.value,
    )


def _insight_violations(
    observation: InsightObservation,
    *,
    expected_nullifiers: tuple[int, ...],
    user_survives: bool,
) -> set[str]:
    """Check the selected 2018 self-target text and nested cancellation parity."""

    violations: set[str] = set()
    count = len(expected_nullifiers)
    self_target = (observation.user,)
    if (
        observation.use_targets != self_target
        or observation.outcome_targets != self_target
        or observation.effect_targets != self_target
        or observation.target_event_targets != self_target
    ):
        violations.add("I1_SELF_TARGET_ONLY")
    if observation.accepted_nullifiers != expected_nullifiers:
        violations.add("I2_NULLIFY_ORDER")
    expected_effective = tuple(
        (player, (count - 1 - index) % 2 == 0) for index, player in enumerate(expected_nullifiers)
    )
    if observation.nullifier_effective != expected_effective:
        violations.add("I3_NESTED_PARITY")
    expected_names = (_INSIGHT,) + (_NULLIFY,) * count
    if (
        observation.committed_names != expected_names
        or len(observation.committed_cards) != count + 1
        or observation.committed_cards[:1] != (observation.base_card,)
    ):
        violations.add("I4_COMMIT_SEQUENCE")

    effect_applies = count % 2 == 0 and user_survives
    expected_draws = ((observation.user, 2),) if effect_applies else ()
    if observation.draw_events != expected_draws:
        violations.add("I5_DRAW_ON_APPLICATION")
    expected_deck = observation.deck_before[2:] if effect_applies else observation.deck_before
    if not user_survives:
        expected_hand: tuple[int, ...] = ()
    elif effect_applies:
        expected_hand = (*observation.kept_hand, *observation.deck_before[:2])
    else:
        expected_hand = observation.kept_hand
    if observation.deck_after != expected_deck or observation.hand_after != expected_hand:
        violations.add("I6_DRAW_MATERIALS")

    expected_discard = (*reversed(observation.committed_cards[1:]), observation.base_card)
    if observation.discard != expected_discard or observation.processing:
        violations.add("I7_MATERIAL_SETTLEMENT")
    if count % 2 == 1:
        expected_status = "nullified"
    elif effect_applies:
        expected_status = "drawn"
    else:
        expected_status = "unavailable"
    if observation.status != expected_status:
        violations.add("I8_RESULT_STATUS")
    if observation.user_alive != user_survives:
        violations.add("I9_USER_SURVIVAL")
    return violations


def test_insight_production_cases_match_independent_source_oracle() -> None:
    cases = (
        ("plain", (), True),
        ("one_nullify", (2,), True),
        ("counter_nullified", (2, 3), True),
        ("counter_chain_but_user_died", (2, 3), False),
    )
    for name, nullifiers, user_survives in cases:
        observation = _observe_insight(nullifiers, kill_user=not user_survives)
        assert (
            _insight_violations(
                observation,
                expected_nullifiers=nullifiers,
                user_survives=user_survives,
            )
            == set()
        ), (name, observation)


def test_insight_self_target_and_counterfactual_mutations_are_rejected() -> None:
    runtime, _basic, recorder, ids = _runtime(
        {1: (_INSIGHT,), 2: ()},
        seats=(1, 2, 3),
    )
    state = runtime.state
    insight = ids[1][0]
    enter_play(runtime, 1, 1)
    request = UseCardRequest(
        user=P1,
        name=_INSIGHT,
        targets=(P2,),
        materials=(insight,),
        operation=CardOperation.USE,
        reason="source-check: older 2014 target is excluded by selected 2018 baseline",
    )
    before = state.snapshot()
    records_before = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match="must target its user"):
        drive(runtime, use_card(TrickCardRules(runtime), request))
    assert state.snapshot() == before and len(recorder.records) == records_before
    assert state.hand(P1) == (insight,)

    valid = _observe_insight((2, 3))
    assert _insight_violations(valid, expected_nullifiers=(2, 3), user_survives=True) == set()
    assert "I1_SELF_TARGET_ONLY" in _insight_violations(
        replace(valid, use_targets=(2,), outcome_targets=(2,)),
        expected_nullifiers=(2, 3),
        user_survives=True,
    )
    assert "I2_NULLIFY_ORDER" in _insight_violations(
        replace(valid, accepted_nullifiers=(3, 2)),
        expected_nullifiers=(2, 3),
        user_survives=True,
    )
    assert "I3_NESTED_PARITY" in _insight_violations(
        replace(valid, nullifier_effective=((2, True), (3, True))),
        expected_nullifiers=(2, 3),
        user_survives=True,
    )
    assert "I4_COMMIT_SEQUENCE" in _insight_violations(
        replace(valid, committed_names=(_INSIGHT, _NULLIFY)),
        expected_nullifiers=(2, 3),
        user_survives=True,
    )
    assert "I5_DRAW_ON_APPLICATION" in _insight_violations(
        replace(valid, draw_events=((2, 2),)),
        expected_nullifiers=(2, 3),
        user_survives=True,
    )
    assert "I6_DRAW_MATERIALS" in _insight_violations(
        replace(valid, hand_after=valid.hand_after[:-1]),
        expected_nullifiers=(2, 3),
        user_survives=True,
    )
    assert "I6_DRAW_MATERIALS" in _insight_violations(
        replace(valid, deck_after=valid.deck_before),
        expected_nullifiers=(2, 3),
        user_survives=True,
    )
    assert "I7_MATERIAL_SETTLEMENT" in _insight_violations(
        replace(valid, processing=(valid.base_card,)),
        expected_nullifiers=(2, 3),
        user_survives=True,
    )
    assert "I8_RESULT_STATUS" in _insight_violations(
        replace(valid, status="nullified"),
        expected_nullifiers=(2, 3),
        user_survives=True,
    )

    canceled = _observe_insight((2,))
    assert _insight_violations(canceled, expected_nullifiers=(2,), user_survives=True) == set()
    assert "I5_DRAW_ON_APPLICATION" in _insight_violations(
        replace(canceled, draw_events=((1, 2),)),
        expected_nullifiers=(2,),
        user_survives=True,
    )
    dead = _observe_insight((2, 3), kill_user=True)
    assert _insight_violations(dead, expected_nullifiers=(2, 3), user_survives=False) == set()
    assert "I5_DRAW_ON_APPLICATION" in _insight_violations(
        replace(dead, draw_events=((1, 2),)),
        expected_nullifiers=(2, 3),
        user_survives=False,
    )


@dataclass(frozen=True, slots=True)
class PeachGardenObservation:
    user: int
    base_card: int
    targets: tuple[int, ...]
    use_targets: tuple[int, ...]
    effect_targets: tuple[int, ...]
    result_targets: tuple[int, ...]
    canceled_targets: tuple[int, ...]
    invalidated_targets: tuple[int, ...]
    recoveries: tuple[tuple[int, int], ...]
    heal_events: tuple[tuple[int, int, int], ...]
    health_before: tuple[tuple[int, int], ...]
    health_after: tuple[tuple[int, int], ...]
    committed_names: tuple[str, ...]
    committed_cards: tuple[int, ...]
    discard: tuple[int, ...]
    processing: tuple[int, ...]
    nullifier_decisions: tuple[int, ...]
    nullifier_effective: tuple[tuple[int, bool], ...]
    status: str


@dataclass(frozen=True, slots=True)
class PeachGardenExpectation:
    targets: tuple[int, ...]
    effect_targets: tuple[int, ...]
    result_targets: tuple[int, ...]
    canceled_targets: tuple[int, ...]
    recoveries: tuple[tuple[int, int], ...]
    health_after: tuple[tuple[int, int], ...]
    nullifier_effective: tuple[tuple[int, bool], ...]
    discard: tuple[int, ...]
    invalidated_targets: tuple[int, ...] = ()
    nullifier_decisions: tuple[int, ...] | None = None


def _observe_peach_garden(
    *,
    seats: tuple[int, ...],
    user: int,
    health: dict[int, int],
    hands: dict[int, tuple[str, ...]],
    dead_before: tuple[int, ...] = (),
    nullify_plan: tuple[tuple[int, bool], ...] = (),
    kill_mode: str | None = None,
    kill_victim: int | None = None,
) -> tuple[PeachGardenObservation, dict[int, list[Any]]]:
    responder = _NullifierScript()
    policies = {PlayerId(seat): ScriptedPolicy(responder) for seat in seats}
    runtime, _basic, recorder, ids = _runtime(hands, seats=seats, policies=policies)
    responder.steps.extend((PlayerId(player), accept) for player, accept in nullify_plan)
    state = runtime.state
    for seat, hp in health.items():
        state.players[PlayerId(seat)].health = hp
    for seat in dead_before:
        runtime.set_alive(PlayerId(seat), False, reason="source evidence: already dead")
    base_card = ids[user][0]
    nullify_cards = tuple(ids[player][0] for player, accept in nullify_plan if accept)
    if kill_mode == "kill_during_earlier_heal":
        assert kill_victim is not None
        runtime.triggers = KillTargetOnEvent(
            lambda event: event.timing == "healed" and event.targets == (PlayerId(user),),
            PlayerId(kill_victim),
        )
    elif kill_mode == "kill_during_own_nullification":
        assert kill_victim is not None and nullify_cards
        first_nullify = nullify_cards[0]
        runtime.triggers = KillTargetOnEvent(
            lambda event: event.timing == "card_committed" and event.source_card == first_nullify,
            PlayerId(kill_victim),
        )
    else:
        assert kill_mode is None and kill_victim is None
    enter_play(runtime, user, 1)
    health_before = tuple(
        (seat, int(state.players[PlayerId(seat)].health)) for seat in sorted(seats)
    )

    outcome = drive(runtime, TrickCardRules(runtime).use_peach_garden(PlayerId(user), base_card))

    events = _events(recorder)
    decision_players = tuple(
        int(record.player) for record in _decisions(recorder) if record.context == _NULLIFY_REASON
    )
    observation = PeachGardenObservation(
        user=user,
        base_card=int(base_card),
        targets=tuple(int(target) for target in outcome.targets),
        use_targets=tuple(int(target) for target in outcome.use.targets),
        effect_targets=tuple(int(effect.target) for effect in outcome.effects),
        result_targets=tuple(int(result.target) for result in outcome.results),
        canceled_targets=tuple(int(result.target) for result in outcome.results if result.canceled),
        invalidated_targets=tuple(
            int(result.target) for result in outcome.results if result.invalidated_by is not None
        ),
        recoveries=tuple(
            (int(result.target), int(result.recovery.recovered))
            for result in outcome.results
            if result.recovery is not None
        ),
        heal_events=tuple(
            (
                -1 if event.actor is None else int(event.actor),
                int(event.targets[0]),
                int(event.payload["recovered"]),
            )
            for event in events
            if event.timing == "healed"
        ),
        health_before=health_before,
        health_after=tuple(
            (seat, int(state.players[PlayerId(seat)].health)) for seat in sorted(seats)
        ),
        committed_names=tuple(
            str(event.payload["name"]) for event in events if event.timing == "card_committed"
        ),
        committed_cards=tuple(
            int(event.source_card)
            for event in events
            if event.timing == "card_committed" and event.source_card is not None
        ),
        discard=tuple(int(card) for card in state.cards_in(ZoneRef(ZoneKind.DISCARD))),
        processing=tuple(int(card) for card in state.cards_in(ZoneRef(ZoneKind.PROCESSING))),
        nullifier_decisions=decision_players,
        nullifier_effective=tuple(
            (int(item.user), bool(item.effective)) for item in outcome.nullifications
        ),
        status=outcome.status.value,
    )
    return observation, ids


def _peach_garden_violations(
    observation: PeachGardenObservation, expected: PeachGardenExpectation
) -> set[str]:
    violations: set[str] = set()
    if observation.targets != expected.targets or observation.use_targets != expected.targets:
        violations.add("P1_ALL_TARGET_ORDER")
    if observation.effect_targets != expected.effect_targets:
        violations.add("P2_EFFECT_PARTICIPATION")
    if observation.result_targets != expected.result_targets:
        violations.add("P3_RESULT_PARTICIPATION")
    if observation.canceled_targets != expected.canceled_targets:
        violations.add("P4_PER_TARGET_CANCELLATION")
    if observation.invalidated_targets != expected.invalidated_targets:
        violations.add("P11_INVALIDATION_DISTINCTION")
    if (
        expected.nullifier_decisions is not None
        and observation.nullifier_decisions != expected.nullifier_decisions
    ):
        violations.add("P12_NULLIFY_WINDOW")
    if observation.recoveries != expected.recoveries:
        violations.add("P5_RECOVERY_AMOUNT_AND_TARGET")
    if observation.health_after != expected.health_after:
        violations.add("P6_BOUNDED_HEALTH_RESULT")
    expected_heals = tuple(
        (observation.user, target, amount) for target, amount in expected.recoveries
    )
    if observation.heal_events != expected_heals:
        violations.add("P7_HEAL_EVENT_FACTS")
    if observation.nullifier_effective != expected.nullifier_effective:
        violations.add("P8_NULLIFICATION_PARITY")
    expected_names = (_PEACH_GARDEN,) + (_NULLIFY,) * len(expected.nullifier_effective)
    if (
        observation.committed_names != expected_names
        or len(observation.committed_cards) != len(expected_names)
        or observation.committed_cards[:1] != (observation.base_card,)
    ):
        violations.add("P9_COMMIT_SETTLEMENT")
    if observation.discard != expected.discard or observation.processing:
        violations.add("P9_COMMIT_SETTLEMENT")
    if observation.status != "resolved":
        violations.add("P10_RESOLVED_STATUS")
    return violations


def test_peach_garden_production_cases_match_independent_source_oracle() -> None:
    cases: tuple[tuple[str, dict[str, Any], PeachGardenExpectation], ...] = (
        (
            "heals_wounded_and_skips_full_health",
            {
                "seats": (1, 2, 3),
                "user": 1,
                "health": {1: 3, 2: 4, 3: 2},
                "hands": {1: (_PEACH_GARDEN,), 2: (), 3: ()},
            },
            PeachGardenExpectation(
                targets=(1, 2, 3),
                effect_targets=(1, 2, 3),
                result_targets=(1, 2, 3),
                canceled_targets=(),
                invalidated_targets=(2,),
                recoveries=((1, 1), (3, 1)),
                health_after=((1, 4), (2, 4), (3, 3)),
                nullifier_effective=(),
                discard=(),
            ),
        ),
        (
            "invalid_full_health_target_skips_nullify_window",
            {
                "seats": (1, 2),
                "user": 1,
                "health": {1: 3, 2: 4},
                "hands": {1: (_PEACH_GARDEN,), 2: (_NULLIFY,)},
                "nullify_plan": ((2, False),),
            },
            PeachGardenExpectation(
                targets=(1, 2),
                effect_targets=(1, 2),
                result_targets=(1, 2),
                canceled_targets=(),
                invalidated_targets=(2,),
                recoveries=((1, 1),),
                health_after=((1, 4), (2, 4)),
                nullifier_effective=(),
                discard=(),
                nullifier_decisions=(2,),
            ),
        ),
        (
            "wraps_from_user_and_skips_dead",
            {
                "seats": (1, 2, 3, 4),
                "user": 3,
                "health": {1: 2, 2: 4, 3: 3, 4: 1},
                "hands": {1: (), 2: (), 3: (_PEACH_GARDEN,), 4: ()},
                "dead_before": (2,),
            },
            PeachGardenExpectation(
                targets=(3, 4, 1),
                effect_targets=(3, 4, 1),
                result_targets=(3, 4, 1),
                canceled_targets=(),
                recoveries=((3, 1), (4, 1), (1, 1)),
                health_after=((1, 3), (2, 4), (3, 4), (4, 2)),
                nullifier_effective=(),
                discard=(),
            ),
        ),
        (
            "one_nullify_cancels_only_first_target",
            {
                "seats": (1, 2, 3),
                "user": 1,
                "health": {1: 2, 2: 3, 3: 1},
                "hands": {1: (_PEACH_GARDEN,), 2: (_NULLIFY,), 3: ()},
                "nullify_plan": ((2, True),),
            },
            PeachGardenExpectation(
                targets=(1, 2, 3),
                effect_targets=(1, 2, 3),
                result_targets=(1, 2, 3),
                canceled_targets=(1,),
                recoveries=((2, 1), (3, 1)),
                health_after=((1, 2), (2, 4), (3, 2)),
                nullifier_effective=((2, True),),
                discard=(),
            ),
        ),
        (
            "nested_counter_restores_first_target",
            {
                "seats": (1, 2, 3, 4, 5),
                "user": 1,
                "health": {seat: 2 for seat in range(1, 6)},
                "hands": {1: (_PEACH_GARDEN,), 4: (_NULLIFY,), 5: (_NULLIFY,)},
                "nullify_plan": ((4, True), (5, True)),
            },
            PeachGardenExpectation(
                targets=(1, 2, 3, 4, 5),
                effect_targets=(1, 2, 3, 4, 5),
                result_targets=(1, 2, 3, 4, 5),
                canceled_targets=(),
                recoveries=((1, 1), (2, 1), (3, 1), (4, 1), (5, 1)),
                health_after=tuple((seat, 3) for seat in range(1, 6)),
                nullifier_effective=((4, False), (5, True)),
                discard=(),
            ),
        ),
        (
            "declined_nullify_is_not_a_cancellation",
            {
                "seats": (1, 2, 3),
                "user": 1,
                "health": {1: 3, 2: 3, 3: 3},
                "hands": {1: (_PEACH_GARDEN,), 2: (_NULLIFY,), 3: ()},
                # P2 keeps the declined card, so the same holder is consulted
                # again for each later target's before-effect window.
                "nullify_plan": ((2, False), (2, False), (2, False)),
            },
            PeachGardenExpectation(
                targets=(1, 2, 3),
                effect_targets=(1, 2, 3),
                result_targets=(1, 2, 3),
                canceled_targets=(),
                recoveries=((1, 1), (2, 1), (3, 1)),
                health_after=((1, 4), (2, 4), (3, 4)),
                nullifier_effective=(),
                discard=(),
                nullifier_decisions=(2, 2, 2),
            ),
        ),
        (
            "target_killed_after_earlier_recovery_is_skipped",
            {
                "seats": (1, 2, 3),
                "user": 1,
                "health": {1: 3, 2: 3, 3: 3},
                "hands": {1: (_PEACH_GARDEN,), 2: (), 3: ()},
                "kill_mode": "kill_during_earlier_heal",
                "kill_victim": 3,
            },
            PeachGardenExpectation(
                targets=(1, 2, 3),
                effect_targets=(1, 2),
                result_targets=(1, 2),
                canceled_targets=(),
                recoveries=((1, 1), (2, 1)),
                health_after=((1, 4), (2, 4), (3, 0)),
                nullifier_effective=(),
                discard=(),
            ),
        ),
        (
            "target_killed_in_own_nullification_window_is_not_healed",
            {
                "seats": (1, 2, 3, 4, 5),
                "user": 1,
                "health": {seat: 2 for seat in range(1, 6)},
                "hands": {1: (_PEACH_GARDEN,), 4: (_NULLIFY,), 5: (_NULLIFY,)},
                # Both holders decline on P1, then use their cards in P2's window.
                "nullify_plan": ((4, False), (5, False), (4, True), (5, True)),
                "kill_mode": "kill_during_own_nullification",
                "kill_victim": 2,
            },
            PeachGardenExpectation(
                targets=(1, 2, 3, 4, 5),
                effect_targets=(1, 2, 3, 4, 5),
                result_targets=(1, 3, 4, 5),
                canceled_targets=(),
                recoveries=((1, 1), (3, 1), (4, 1), (5, 1)),
                health_after=((1, 3), (2, 0), (3, 3), (4, 3), (5, 3)),
                nullifier_effective=((4, False), (5, True)),
                discard=(),
            ),
        ),
    )
    for name, kwargs, expectation in cases:
        observation, ids = _observe_peach_garden(**kwargs)
        user = kwargs["user"]
        nullifier_plan = kwargs.get("nullify_plan", ())
        committed_nullifiers = tuple(ids[player][0] for player, accept in nullifier_plan if accept)
        expected_discard = tuple(
            int(card) for card in (*reversed(committed_nullifiers), ids[user][0])
        )
        concrete = replace(expectation, discard=expected_discard)
        assert _peach_garden_violations(observation, concrete) == set(), (name, observation)


def test_peach_garden_invalid_target_skips_nullification_window() -> None:
    observation, ids = _observe_peach_garden(
        seats=(1, 2),
        user=1,
        health={1: 3, 2: 4},
        hands={1: (_PEACH_GARDEN,), 2: (_NULLIFY,)},
        nullify_plan=((2, False),),
    )
    expected = PeachGardenExpectation(
        targets=(1, 2),
        effect_targets=(1, 2),
        result_targets=(1, 2),
        canceled_targets=(),
        invalidated_targets=(2,),
        recoveries=((1, 1),),
        health_after=((1, 4), (2, 4)),
        nullifier_effective=(),
        discard=(ids[1][0],),
        nullifier_decisions=(2,),
    )

    assert _peach_garden_violations(observation, expected) == set()
    assert observation.nullifier_decisions == (2,)
    assert observation.invalidated_targets == (2,)
    assert observation.canceled_targets == ()
    assert "P12_NULLIFY_WINDOW" in _peach_garden_violations(
        replace(observation, nullifier_decisions=(2, 2)), expected
    )


def test_peach_garden_counterfactual_mutations_are_rejected_by_same_oracle() -> None:
    basic, ids = _observe_peach_garden(
        seats=(1, 2, 3),
        user=1,
        health={1: 3, 2: 4, 3: 2},
        hands={1: (_PEACH_GARDEN,), 2: (), 3: ()},
    )
    valid = PeachGardenExpectation(
        targets=(1, 2, 3),
        effect_targets=(1, 2, 3),
        result_targets=(1, 2, 3),
        canceled_targets=(),
        invalidated_targets=(2,),
        recoveries=((1, 1), (3, 1)),
        health_after=((1, 4), (2, 4), (3, 3)),
        nullifier_effective=(),
        discard=(ids[1][0],),
    )
    assert _peach_garden_violations(basic, valid) == set()
    assert "P1_ALL_TARGET_ORDER" in _peach_garden_violations(
        replace(basic, targets=(2, 1, 3), use_targets=(2, 1, 3)), valid
    )
    assert "P2_EFFECT_PARTICIPATION" in _peach_garden_violations(
        replace(basic, effect_targets=(1, 2)), valid
    )
    assert "P3_RESULT_PARTICIPATION" in _peach_garden_violations(
        replace(basic, result_targets=(1, 2)), valid
    )
    assert "P4_PER_TARGET_CANCELLATION" in _peach_garden_violations(
        replace(basic, canceled_targets=(2,)), valid
    )
    assert "P11_INVALIDATION_DISTINCTION" in _peach_garden_violations(
        replace(basic, invalidated_targets=()), valid
    )
    assert "P5_RECOVERY_AMOUNT_AND_TARGET" in _peach_garden_violations(
        replace(basic, recoveries=((1, 1), (2, 1), (3, 1))), valid
    )
    assert "P6_BOUNDED_HEALTH_RESULT" in _peach_garden_violations(
        replace(basic, health_after=((1, 5), (2, 4), (3, 3))), valid
    )
    assert "P7_HEAL_EVENT_FACTS" in _peach_garden_violations(replace(basic, heal_events=()), valid)
    assert "P9_COMMIT_SETTLEMENT" in _peach_garden_violations(replace(basic, discard=()), valid)
    assert "P9_COMMIT_SETTLEMENT" in _peach_garden_violations(
        replace(basic, processing=(basic.base_card,)), valid
    )
    assert "P10_RESOLVED_STATUS" in _peach_garden_violations(
        replace(basic, status="damaged"), valid
    )

    window, _window_ids = _observe_peach_garden(
        seats=(1, 2),
        user=1,
        health={1: 3, 2: 4},
        hands={1: (_PEACH_GARDEN,), 2: (_NULLIFY,)},
        nullify_plan=((2, False),),
    )
    window_expected = PeachGardenExpectation(
        targets=(1, 2),
        effect_targets=(1, 2),
        result_targets=(1, 2),
        canceled_targets=(),
        invalidated_targets=(2,),
        recoveries=((1, 1),),
        health_after=((1, 4), (2, 4)),
        nullifier_effective=(),
        discard=(_window_ids[1][0],),
        nullifier_decisions=(2,),
    )
    assert _peach_garden_violations(window, window_expected) == set()
    assert "P12_NULLIFY_WINDOW" in _peach_garden_violations(
        replace(window, nullifier_decisions=(2, 2)), window_expected
    )

    chained, chained_ids = _observe_peach_garden(
        seats=(1, 2, 3, 4, 5),
        user=1,
        health={seat: 2 for seat in range(1, 6)},
        hands={1: (_PEACH_GARDEN,), 4: (_NULLIFY,), 5: (_NULLIFY,)},
        nullify_plan=((4, True), (5, True)),
    )
    chained_expected = PeachGardenExpectation(
        targets=(1, 2, 3, 4, 5),
        effect_targets=(1, 2, 3, 4, 5),
        result_targets=(1, 2, 3, 4, 5),
        canceled_targets=(),
        recoveries=((1, 1), (2, 1), (3, 1), (4, 1), (5, 1)),
        health_after=tuple((seat, 3) for seat in range(1, 6)),
        nullifier_effective=((4, False), (5, True)),
        discard=(chained_ids[5][0], chained_ids[4][0], chained_ids[1][0]),
    )
    assert _peach_garden_violations(chained, chained_expected) == set()
    assert "P8_NULLIFICATION_PARITY" in _peach_garden_violations(
        replace(chained, nullifier_effective=((4, True), (5, True))), chained_expected
    )
    assert "P9_COMMIT_SETTLEMENT" in _peach_garden_violations(
        replace(chained, discard=(chained_ids[1][0],)), chained_expected
    )

    killed, killed_ids = _observe_peach_garden(
        seats=(1, 2, 3, 4, 5),
        user=1,
        health={seat: 2 for seat in range(1, 6)},
        hands={1: (_PEACH_GARDEN,), 4: (_NULLIFY,), 5: (_NULLIFY,)},
        nullify_plan=((4, False), (5, False), (4, True), (5, True)),
        kill_mode="kill_during_own_nullification",
        kill_victim=2,
    )
    killed_expected = PeachGardenExpectation(
        targets=(1, 2, 3, 4, 5),
        effect_targets=(1, 2, 3, 4, 5),
        result_targets=(1, 2, 3, 4, 5),
        canceled_targets=(),
        recoveries=((1, 1), (3, 1), (4, 1), (5, 1)),
        health_after=((1, 3), (2, 0), (3, 3), (4, 3), (5, 3)),
        nullifier_effective=((4, False), (5, True)),
        discard=(killed_ids[5][0], killed_ids[4][0], killed_ids[1][0]),
    )
    assert "P3_RESULT_PARTICIPATION" in _peach_garden_violations(killed, killed_expected)
    assert "P5_RECOVERY_AMOUNT_AND_TARGET" in _peach_garden_violations(
        replace(killed, recoveries=((1, 1), (2, 1), (3, 1), (4, 1), (5, 1))),
        killed_expected,
    )
