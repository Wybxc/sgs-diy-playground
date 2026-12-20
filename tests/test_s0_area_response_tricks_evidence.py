"""Independent source-derived evidence for 万箭齐发 and 南蛮入侵.

Expected target order, response names, per-target nullification, armor
invalidation order, death participation and material settlement are derived
from the selected 2018 identity-mode entries (sn=122), the shared Slash-name
clause (sn=121), use/nullification flow (sn=117), insertion order (sn=112),
death participation (sn=118) and 藤甲/仁王盾 entries (sn=123). GLTJK 3.0 is
used only as an earlier-version cross-check. Production observations never
supply expected values.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.standard_military.basic import EVADE, FIRE_SLASH, PEACH, SLASH, THUNDER_SLASH
from sgs.rules.standard_military.tricks import ARCHERY, NULLIFY, SAVAGE, TrickCardRules
from tests.helpers import drive, enter_play
from tests.test_rule_multi_target_death import KillTargetOnEvent
from tests.test_standard_military_tricks import _responder_runtime

_NULLIFY_REASON = "standard_military.tricks/nullify"
_SAVAGE_REASON = "standard_military.tricks/savage_slash"
_ARCHERY_REASON = "standard_military.tricks/archery_evade"


def _events(recorder: Any) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def _decisions(recorder: Any) -> list[DecisionRecord]:
    return [record for record in recorder.records if isinstance(record, DecisionRecord)]


def _equip_from_deck(state: GameState, player: PlayerId, name: str) -> CardId:
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def _card_id(
    ids: dict[int, list[CardId]],
    hands: dict[int, tuple[str, ...]],
    player: int,
    name: str,
) -> CardId:
    return ids[player][hands[player].index(name)]


@dataclass(frozen=True, slots=True)
class AreaResponseObservation:
    trick: str
    user: int
    base_card: int
    targets: tuple[int, ...]
    use_targets: tuple[int, ...]
    effect_targets: tuple[int, ...]
    result_targets: tuple[int, ...]
    canceled_targets: tuple[int, ...]
    invalidated_targets: tuple[tuple[int, str], ...]
    responses: tuple[tuple[int, int], ...]
    response_prompts: tuple[int, ...]
    nullify_prompts: tuple[int, ...]
    accepted_nullifiers: tuple[tuple[int, int], ...]
    nullify_effective: tuple[tuple[int, bool], ...]
    damage_targets: tuple[int, ...]
    damage_events: tuple[tuple[int, int | None, int, str, int], ...]
    health_before: tuple[tuple[int, int], ...]
    health_after: tuple[tuple[int, int], ...]
    committed_use_cards: tuple[int, ...]
    committed_play_cards: tuple[int, ...]
    discard: tuple[int, ...]
    processing: tuple[int, ...]
    status: str


@dataclass(frozen=True, slots=True)
class AreaResponseExpectation:
    targets: tuple[int, ...]
    effect_targets: tuple[int, ...]
    result_targets: tuple[int, ...]
    canceled_targets: tuple[int, ...]
    invalidated_targets: tuple[tuple[int, str], ...]
    responses: tuple[tuple[int, int], ...]
    response_prompts: tuple[int, ...]
    nullify_prompts: tuple[int, ...]
    accepted_nullifiers: tuple[tuple[int, int], ...]
    nullify_effective: tuple[tuple[int, bool], ...]
    damage_targets: tuple[int, ...]
    health_after: tuple[tuple[int, int], ...]
    committed_use_cards: tuple[int, ...]
    committed_play_cards: tuple[int, ...]
    discard: tuple[int, ...]
    status: str = "resolved"


def _observe_area_response(
    trick: str,
    *,
    seats: tuple[int, ...] = (1, 2, 3),
    user: int = 1,
    hands: dict[int, tuple[str, ...]],
    dead_before: tuple[int, ...] = (),
    armor: dict[int, str] | None = None,
    nullify_script: tuple[tuple[int, str | None], ...] = (),
    response_script: tuple[tuple[int, str | None], ...] = (),
    kill_after_target: int | None = None,
    kill_victim: int | None = None,
) -> tuple[AreaResponseObservation, dict[int, list[CardId]], GameState]:
    runtime, _rules, recorder, ids, responder = _responder_runtime(hands, seats=seats)
    state = runtime.state
    for seat in dead_before:
        runtime.set_alive(PlayerId(seat), False, reason="source evidence: already dead")
    for seat, name in ({} if armor is None else armor).items():
        _equip_from_deck(state, PlayerId(seat), name)
    for player, name in nullify_script:
        card: CardId | None = None if name is None else _card_id(ids, hands, player, name)
        responder.script.append((PlayerId(player), card))
    response_attr = "savage_script" if trick == SAVAGE else "archery_script"
    response_queue = getattr(responder, response_attr)
    for player, name in response_script:
        card = None if name is None else _card_id(ids, hands, player, name)
        response_queue.append((PlayerId(player), card))
    if kill_victim is not None:
        assert kill_after_target is not None
        runtime.triggers = KillTargetOnEvent(
            lambda event: (
                event.timing == "damage.after" and event.targets == (PlayerId(kill_after_target),)
            ),
            PlayerId(kill_victim),
        )
    else:
        assert kill_after_target is None
    enter_play(runtime, user, 1)
    health_before = tuple(
        (seat, int(state.players[PlayerId(seat)].health)) for seat in sorted(seats)
    )
    base_card = ids[user][0]
    method = "use_savage" if trick == SAVAGE else "use_archery"
    outcome = drive(runtime, getattr(TrickCardRules(runtime), method)(PlayerId(user), base_card))
    events = _events(recorder)
    response_reason = _SAVAGE_REASON if trick == SAVAGE else _ARCHERY_REASON
    response_card_name = "slash" if trick == SAVAGE else "evade"
    responses = tuple(
        (int(result.target), int(card))
        for result in outcome.results
        if (card := getattr(result, response_card_name)) is not None
    )
    observation = AreaResponseObservation(
        trick=trick,
        user=user,
        base_card=int(base_card),
        targets=tuple(int(target) for target in outcome.targets),
        use_targets=tuple(int(target) for target in outcome.use.targets),
        effect_targets=tuple(int(effect.target) for effect in outcome.effects),
        result_targets=tuple(int(result.target) for result in outcome.results),
        canceled_targets=tuple(int(result.target) for result in outcome.results if result.canceled),
        invalidated_targets=tuple(
            (int(result.target), str(result.invalidated_by))
            for result in outcome.results
            if result.invalidated_by is not None
        ),
        responses=responses,
        response_prompts=tuple(
            int(record.player)
            for record in _decisions(recorder)
            if record.context == response_reason
        ),
        nullify_prompts=tuple(
            int(record.player)
            for record in _decisions(recorder)
            if record.context == _NULLIFY_REASON
        ),
        accepted_nullifiers=tuple(
            (int(item.user), int(item.card)) for item in outcome.nullifications
        ),
        nullify_effective=tuple(
            (int(item.user), bool(item.effective)) for item in outcome.nullifications
        ),
        damage_targets=tuple(
            int(result.target) for result in outcome.results if result.damage is not None
        ),
        damage_events=tuple(
            (
                int(event.targets[0]),
                None if event.payload["source"] is None else int(event.payload["source"]),
                int(event.payload["amount"]),
                str(event.payload["nature"]),
                int(event.payload["card"]),
            )
            for event in events
            if event.timing == "damage.before" and event.payload.get("card") is not None
        ),
        health_before=health_before,
        health_after=tuple(
            (seat, int(state.players[PlayerId(seat)].health)) for seat in sorted(seats)
        ),
        committed_use_cards=tuple(
            int(event.source_card)
            for event in events
            if event.timing == "card_committed"
            and event.source_card is not None
            and event.payload.get("operation") == "use"
        ),
        committed_play_cards=tuple(
            int(event.source_card)
            for event in events
            if event.timing == "card_committed"
            and event.source_card is not None
            and event.payload.get("operation") == "play"
        ),
        discard=tuple(int(card) for card in state.cards_in(ZoneRef(ZoneKind.DISCARD))),
        processing=tuple(int(card) for card in state.cards_in(ZoneRef(ZoneKind.PROCESSING))),
        status=outcome.status.value,
    )
    return observation, ids, state


def _violations(
    observation: AreaResponseObservation, expected: AreaResponseExpectation
) -> set[str]:
    violations: set[str] = set()
    if observation.targets != expected.targets or observation.use_targets != expected.targets:
        violations.add("A1_TARGET_ORDER")
    if observation.effect_targets != expected.effect_targets:
        violations.add("A2_EFFECT_PARTICIPATION")
    if observation.result_targets != expected.result_targets:
        violations.add("A3_RESULT_PARTICIPATION")
    if observation.canceled_targets != expected.canceled_targets:
        violations.add("A4_CANCELLATION")
    if observation.invalidated_targets != expected.invalidated_targets:
        violations.add("A5_ARMOR_INVALIDATION")
    if observation.responses != expected.responses:
        violations.add("A6_RESPONSE_FACTS")
    if observation.response_prompts != expected.response_prompts:
        violations.add("A7_RESPONSE_PROMPTS")
    if observation.nullify_prompts != expected.nullify_prompts:
        violations.add("A8_NULLIFY_PROMPTS")
    if (
        observation.accepted_nullifiers != expected.accepted_nullifiers
        or observation.nullify_effective != expected.nullify_effective
    ):
        violations.add("A9_NULLIFY_PARITY")
    expected_damage_events = tuple(
        (target, observation.user, 1, "normal", observation.base_card)
        for target in expected.damage_targets
    )
    if (
        observation.damage_targets != expected.damage_targets
        or observation.damage_events != expected_damage_events
    ):
        violations.add("A10_DAMAGE_FACTS")
    if observation.health_after != expected.health_after:
        violations.add("A11_HEALTH_RESULT")
    if (
        observation.committed_use_cards != expected.committed_use_cards
        or observation.committed_play_cards != expected.committed_play_cards
    ):
        violations.add("A12_COMMIT_ATTRIBUTION")
    if observation.discard != expected.discard or observation.processing:
        violations.add("A13_MATERIAL_SETTLEMENT")
    if observation.status != expected.status:
        violations.add("A14_RESULT_STATUS")
    return violations


def _scenario_expectation(
    *,
    trick: str,
    scenario: str,
    ids: dict[int, list[CardId]],
    hands: dict[int, tuple[str, ...]],
    response_face: str,
) -> AreaResponseExpectation:
    if scenario == "plain_wrap_skip_dead":
        base = _card_id(ids, hands, 3, trick)
        return AreaResponseExpectation(
            targets=(4, 1),
            effect_targets=(4, 1),
            result_targets=(4, 1),
            canceled_targets=(),
            invalidated_targets=(),
            responses=(),
            response_prompts=(),
            nullify_prompts=(),
            accepted_nullifiers=(),
            nullify_effective=(),
            damage_targets=(4, 1),
            health_after=((1, 3), (2, 4), (3, 4), (4, 3)),
            committed_use_cards=(base,),
            committed_play_cards=(),
            discard=(base,),
        )
    base = _card_id(ids, hands, 1, trick)
    if scenario == "response_and_decline":
        response = _card_id(ids, hands, 2, response_face)
        return AreaResponseExpectation(
            targets=(2, 3),
            effect_targets=(2, 3),
            result_targets=(2, 3),
            canceled_targets=(),
            invalidated_targets=(),
            responses=((2, response),),
            response_prompts=(2, 3),
            nullify_prompts=(),
            accepted_nullifiers=(),
            nullify_effective=(),
            damage_targets=(3,),
            health_after=((1, 4), (2, 4), (3, 3)),
            committed_use_cards=(base,),
            committed_play_cards=(response,),
            discard=(response, base),
        )
    if scenario == "single_effective_nullify_cancels_first_target_only":
        nullify = _card_id(ids, hands, 3, NULLIFY)
        return AreaResponseExpectation(
            targets=(2, 3),
            effect_targets=(2, 3),
            result_targets=(2, 3),
            canceled_targets=(2,),
            invalidated_targets=(),
            responses=(),
            response_prompts=(),
            nullify_prompts=(3,),
            accepted_nullifiers=((3, nullify),),
            nullify_effective=((3, True),),
            damage_targets=(3,),
            health_after=((1, 4), (2, 4), (3, 3)),
            committed_use_cards=(base, nullify),
            committed_play_cards=(),
            discard=(nullify, base),
        )
    if scenario == "nested_counter_restores_first_target":
        response = _card_id(ids, hands, 2, response_face)
        outer = _card_id(ids, hands, 3, NULLIFY)
        inner = _card_id(ids, hands, 4, NULLIFY)
        return AreaResponseExpectation(
            targets=(2, 3, 4),
            effect_targets=(2, 3, 4),
            result_targets=(2, 3, 4),
            canceled_targets=(),
            invalidated_targets=(),
            responses=((2, response),),
            response_prompts=(2,),
            nullify_prompts=(3, 4),
            accepted_nullifiers=((3, outer), (4, inner)),
            nullify_effective=((3, False), (4, True)),
            damage_targets=(3, 4),
            health_after=((1, 4), (2, 4), (3, 3), (4, 3)),
            committed_use_cards=(base, outer, inner),
            committed_play_cards=(response,),
            discard=(inner, outer, response, base),
        )
    if scenario == "later_target_killed_in_nested_settlement_is_skipped":
        response = _card_id(ids, hands, 4, response_face)
        dead_target_card = _card_id(ids, hands, 3, response_face)
        return AreaResponseExpectation(
            targets=(2, 3, 4),
            effect_targets=(2, 4),
            result_targets=(2, 4),
            canceled_targets=(),
            invalidated_targets=(),
            responses=((4, response),),
            response_prompts=(4,),
            nullify_prompts=(),
            accepted_nullifiers=(),
            nullify_effective=(),
            damage_targets=(2,),
            health_after=((1, 4), (2, 3), (3, 0), (4, 4)),
            committed_use_cards=(base,),
            committed_play_cards=(response,),
            discard=(dead_target_card, response, base),
        )
    raise AssertionError(f"unknown scenario {scenario}")


def _scenario_args(
    *,
    trick: str,
    scenario: str,
    response_face: str,
) -> tuple[dict[str, Any], dict[int, tuple[str, ...]]]:
    if scenario == "plain_wrap_skip_dead":
        hands: dict[int, tuple[str, ...]] = {
            1: (),
            2: (),
            3: (trick,),
            4: (),
        }
        return {"seats": (1, 2, 3, 4), "user": 3, "dead_before": (2,)}, hands
    if scenario == "response_and_decline":
        hands = {
            1: (trick,),
            2: (response_face, PEACH),
            3: (response_face, PEACH),
        }
        return {"response_script": ((2, response_face), (3, None))}, hands
    if scenario == "single_effective_nullify_cancels_first_target_only":
        hands = {1: (trick,), 2: (), 3: (NULLIFY,)}
        return {"nullify_script": ((3, NULLIFY),)}, hands
    if scenario == "nested_counter_restores_first_target":
        hands = {
            1: (trick,),
            2: (response_face, PEACH),
            3: (NULLIFY,),
            4: (NULLIFY,),
        }
        return {
            "seats": (1, 2, 3, 4),
            "nullify_script": ((3, NULLIFY), (4, NULLIFY)),
            "response_script": ((2, response_face),),
        }, hands
    if scenario == "later_target_killed_in_nested_settlement_is_skipped":
        hands = {1: (trick,), 2: (), 3: (response_face,), 4: (response_face,)}
        return {
            "seats": (1, 2, 3, 4),
            "response_script": ((4, response_face),),
            "kill_after_target": 2,
            "kill_victim": 3,
        }, hands
    raise AssertionError(f"unknown scenario {scenario}")


def test_area_response_production_cases_match_independent_source_oracle() -> None:
    face_cases = ((ARCHERY, EVADE), (SAVAGE, SLASH), (SAVAGE, FIRE_SLASH), (SAVAGE, THUNDER_SLASH))
    scenarios = (
        "plain_wrap_skip_dead",
        "response_and_decline",
        "single_effective_nullify_cancels_first_target_only",
        "nested_counter_restores_first_target",
        "later_target_killed_in_nested_settlement_is_skipped",
    )
    for trick, response_face in face_cases:
        for scenario in scenarios:
            args, hands = _scenario_args(
                trick=trick,
                scenario=scenario,
                response_face=response_face,
            )
            observation, ids, _state = _observe_area_response(
                trick,
                hands=hands,
                **args,
            )
            expected = _scenario_expectation(
                trick=trick,
                scenario=scenario,
                ids=ids,
                hands=hands,
                response_face=response_face,
            )
            assert _violations(observation, expected) == set(), (
                trick,
                response_face,
                scenario,
                observation,
            )


def test_vine_invalidation_precedes_nullify_window_while_renwang_does_not() -> None:
    for trick, response_face in ((ARCHERY, EVADE), (SAVAGE, SLASH)):
        hands = {1: (trick,), 2: (NULLIFY, response_face)}
        vine_observation, ids, vine_state = _observe_area_response(
            trick,
            seats=(1, 2),
            hands=hands,
            armor={2: "藤甲"},
        )
        base = _card_id(ids, hands, 1, trick)
        vine_expected = AreaResponseExpectation(
            targets=(2,),
            effect_targets=(2,),
            result_targets=(2,),
            canceled_targets=(),
            invalidated_targets=((2, "藤甲"),),
            responses=(),
            response_prompts=(),
            nullify_prompts=(),
            accepted_nullifiers=(),
            nullify_effective=(),
            damage_targets=(),
            health_after=((1, 4), (2, 4)),
            committed_use_cards=(base,),
            committed_play_cards=(),
            discard=(base,),
        )
        assert _violations(vine_observation, vine_expected) == set(), (trick, vine_observation)
        assert vine_state.hand(PlayerId(2)) == (
            _card_id(ids, hands, 2, NULLIFY),
            _card_id(ids, hands, 2, response_face),
        )

        renwang_observation, renwang_ids, _state = _observe_area_response(
            trick,
            seats=(1, 2),
            hands=hands,
            armor={2: "仁王盾"},
            nullify_script=((2, NULLIFY),),
        )
        renwang_base = _card_id(renwang_ids, hands, 1, trick)
        nullify = _card_id(renwang_ids, hands, 2, NULLIFY)
        renwang_expected = AreaResponseExpectation(
            targets=(2,),
            effect_targets=(2,),
            result_targets=(2,),
            canceled_targets=(2,),
            invalidated_targets=(),
            responses=(),
            response_prompts=(),
            nullify_prompts=(2,),
            accepted_nullifiers=((2, nullify),),
            nullify_effective=((2, True),),
            damage_targets=(),
            health_after=((1, 4), (2, 4)),
            committed_use_cards=(renwang_base, nullify),
            committed_play_cards=(),
            discard=(nullify, renwang_base),
        )
        assert _violations(renwang_observation, renwang_expected) == set(), (
            trick,
            renwang_observation,
        )


def test_area_response_counterfactual_mutations_are_rejected_by_same_oracle() -> None:
    scenario = "nested_counter_restores_first_target"
    for trick, response_face in ((ARCHERY, EVADE), (SAVAGE, FIRE_SLASH)):
        args, hands = _scenario_args(
            trick=trick,
            scenario=scenario,
            response_face=response_face,
        )
        observation, ids, _state = _observe_area_response(trick, hands=hands, **args)
        expected = _scenario_expectation(
            trick=trick,
            scenario=scenario,
            ids=ids,
            hands=hands,
            response_face=response_face,
        )
        assert _violations(observation, expected) == set()
        assert "A1_TARGET_ORDER" in _violations(
            replace(observation, targets=(3, 2, 4), use_targets=(3, 2, 4)), expected
        )
        assert "A2_EFFECT_PARTICIPATION" in _violations(
            replace(observation, effect_targets=(2, 3)), expected
        )
        assert "A3_RESULT_PARTICIPATION" in _violations(
            replace(observation, result_targets=(2, 3)), expected
        )
        assert "A4_CANCELLATION" in _violations(
            replace(observation, canceled_targets=(2,)), expected
        )
        assert "A5_ARMOR_INVALIDATION" in _violations(
            replace(observation, invalidated_targets=((3, "藤甲"),)), expected
        )
        assert "A6_RESPONSE_FACTS" in _violations(replace(observation, responses=()), expected)
        assert "A7_RESPONSE_PROMPTS" in _violations(
            replace(observation, response_prompts=(2, 3)), expected
        )
        assert "A8_NULLIFY_PROMPTS" in _violations(
            replace(observation, nullify_prompts=(3,)), expected
        )
        assert "A9_NULLIFY_PARITY" in _violations(
            replace(observation, nullify_effective=((3, True), (4, True))), expected
        )
        assert "A10_DAMAGE_FACTS" in _violations(
            replace(
                observation,
                damage_events=(
                    (*observation.damage_events[0][:3], "fire", observation.base_card),
                    observation.damage_events[1],
                ),
            ),
            expected,
        )
        assert "A11_HEALTH_RESULT" in _violations(
            replace(observation, health_after=((1, 4), (2, 4), (3, 4), (4, 4))), expected
        )
        assert "A12_COMMIT_ATTRIBUTION" in _violations(
            replace(observation, committed_play_cards=()), expected
        )
        assert "A13_MATERIAL_SETTLEMENT" in _violations(
            replace(observation, processing=(observation.base_card,)), expected
        )
        assert "A13_MATERIAL_SETTLEMENT" in _violations(
            replace(observation, discard=(observation.base_card,)), expected
        )
        assert "A14_RESULT_STATUS" in _violations(
            replace(observation, status="unavailable"), expected
        )
