"""Independent source-derived evidence for 五谷丰登.

Expectations come from the selected 2018 identity-mode card entry (sn=122),
its footnotes [41]/[42] on system reveals (sn=120), the before-effect
nullification and target-list rules (sn=117), and death/terminal participation
(sn=118). GLTJK 3.0 is used only as an earlier-version cross-check.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.standard_military.tricks import HARVEST, NULLIFY
from tests.helpers import drive, enter_play
from tests.test_rule_multi_target_death import KillTargetOnEvent
from tests.test_standard_military_tricks import _responder_runtime

_HARVEST_REASON = "standard_military.tricks/harvest"
_NULLIFY_REASON = "standard_military.tricks/nullify"


def _events(recorder: Any) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def _decisions(recorder: Any) -> list[DecisionRecord]:
    return [record for record in recorder.records if isinstance(record, DecisionRecord)]


def _card_id(
    ids: dict[int, list[CardId]],
    hands: dict[int, tuple[str, ...]],
    player: int,
    name: str,
) -> CardId:
    return ids[player][hands[player].index(name)]


@dataclass(frozen=True, slots=True)
class HarvestObservation:
    user: int
    base_card: int
    targets: tuple[int, ...]
    use_targets: tuple[int, ...]
    effect_targets: tuple[int, ...]
    results: tuple[tuple[int, bool, int | None], ...]
    revealed: tuple[int, ...]
    deck_before: tuple[int, ...]
    deck_after: tuple[int, ...]
    hands_after: tuple[tuple[int, tuple[int, ...]], ...]
    discard: tuple[int, ...]
    processing: tuple[int, ...]
    harvest_decisions: tuple[int, ...]
    nullify_decisions: tuple[int, ...]
    accepted_nullifiers: tuple[tuple[int, int], ...]
    nullify_effective: tuple[tuple[int, bool], ...]
    alive: tuple[tuple[int, bool], ...]
    status: str
    pending_effects: int
    resolutions_empty: bool


@dataclass(frozen=True, slots=True)
class HarvestExpectation:
    targets: tuple[int, ...]
    effect_targets: tuple[int, ...]
    results: tuple[tuple[int, bool, int | None], ...]
    revealed: tuple[int, ...]
    deck_after: tuple[int, ...]
    hands_after: tuple[tuple[int, tuple[int, ...]], ...]
    discard: tuple[int, ...]
    harvest_decisions: tuple[int, ...]
    nullify_decisions: tuple[int, ...]
    accepted_nullifiers: tuple[tuple[int, int], ...]
    nullify_effective: tuple[tuple[int, bool], ...]
    alive: tuple[tuple[int, bool], ...]
    status: str = "harvested"


def _observe_harvest(
    *,
    seats: tuple[int, ...],
    hands: dict[int, tuple[str, ...]],
    harvest_script: tuple[tuple[int, int], ...],
    nullify_script: tuple[tuple[int, str], ...] = (),
    kill_on: str | None = None,
    kill_victim: int | None = None,
) -> tuple[HarvestObservation, dict[int, list[CardId]], GameState]:
    runtime, rules, recorder, ids, responder = _responder_runtime(hands, seats=seats)
    state = runtime.state
    base_card = _card_id(ids, hands, 1, HARVEST)
    for player, name in nullify_script:
        responder.script.append((PlayerId(player), _card_id(ids, hands, player, name)))
    for player, option_index in harvest_script:
        responder.harvest_script.append((PlayerId(player), option_index))
    if kill_on == "committed_user":
        runtime.triggers = KillTargetOnEvent(
            lambda event: event.timing == "card_committed" and event.source_card == base_card,
            PlayerId(1),
        )
    elif kill_on == "first_target_card":
        assert kill_victim is not None
        runtime.triggers = KillTargetOnEvent(
            lambda event: event.timing == "card.target" and event.targets == (PlayerId(1),),
            PlayerId(kill_victim),
        )
    else:
        assert kill_on is None and kill_victim is None
    enter_play(runtime, 1, 1)
    deck_before = tuple(int(card) for card in state.cards_in(ZoneRef(ZoneKind.DECK)))
    outcome = drive(runtime, rules.use_harvest(PlayerId(1), base_card))
    return (
        HarvestObservation(
            user=1,
            base_card=int(base_card),
            targets=tuple(int(target) for target in outcome.targets),
            use_targets=tuple(int(target) for target in outcome.use.targets),
            effect_targets=tuple(int(effect.target) for effect in outcome.effects),
            results=tuple(
                (
                    int(result.target),
                    bool(result.canceled),
                    None if result.chosen is None else int(result.chosen),
                )
                for result in outcome.results
            ),
            revealed=tuple(int(card) for card in outcome.revealed),
            deck_before=deck_before,
            deck_after=tuple(int(card) for card in state.cards_in(ZoneRef(ZoneKind.DECK))),
            hands_after=tuple(
                (seat, tuple(int(card) for card in state.hand(PlayerId(seat))))
                for seat in sorted(seats)
            ),
            discard=tuple(int(card) for card in state.cards_in(ZoneRef(ZoneKind.DISCARD))),
            processing=tuple(int(card) for card in state.cards_in(ZoneRef(ZoneKind.PROCESSING))),
            harvest_decisions=tuple(
                int(record.player)
                for record in _decisions(recorder)
                if record.context == _HARVEST_REASON
            ),
            nullify_decisions=tuple(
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
            alive=tuple(
                (seat, bool(state.players[PlayerId(seat)].alive)) for seat in sorted(seats)
            ),
            status=outcome.status.value,
            pending_effects=sum(
                1 for effect in outcome.effects if rules.context.card_uses.is_pending(effect)
            ),
            resolutions_empty=rules.context.resolutions.stack == (),
        ),
        ids,
        state,
    )


def _violations(observation: HarvestObservation, expected: HarvestExpectation) -> set[str]:
    violations: set[str] = set()
    if observation.targets != expected.targets or observation.use_targets != expected.targets:
        violations.add("H1_COMMITTED_TARGETS")
    if observation.effect_targets != expected.effect_targets:
        violations.add("H2_LIVE_EFFECT_PARTICIPATION")
    if observation.results != expected.results:
        violations.add("H3_RESULT_OR_CANCELLATION")
    if observation.revealed != expected.revealed:
        violations.add("H4_REVEALED_COUNT_AND_PREFIX")
    if observation.deck_after != expected.deck_after:
        violations.add("H5_DECK_REMAINDER")
    if observation.hands_after != expected.hands_after:
        violations.add("H6_GAINED_CARD_DESTINATION")
    if observation.discard != expected.discard or observation.processing:
        violations.add("H7_LEFTOVER_AND_BASE_DISCARD")
    if observation.harvest_decisions != expected.harvest_decisions:
        violations.add("H8_OBTAIN_DECISIONS")
    if observation.nullify_decisions != expected.nullify_decisions:
        violations.add("H9_NULLIFY_PROMPTS")
    if (
        observation.accepted_nullifiers != expected.accepted_nullifiers
        or observation.nullify_effective != expected.nullify_effective
    ):
        violations.add("H10_NULLIFY_PARITY")
    if observation.alive != expected.alive:
        violations.add("H11_LIVENESS")
    if observation.status != expected.status:
        violations.add("H12_RESULT_STATUS")
    if observation.pending_effects or not observation.resolutions_empty:
        violations.add("H13_LEDGER_CLOSURE")
    return violations


def test_harvest_production_cases_match_independent_source_oracle() -> None:
    hands: dict[int, tuple[str, ...]] = {1: (HARVEST,), 2: (), 3: ()}
    normal, ids, _state = _observe_harvest(
        seats=(1, 2, 3),
        hands=hands,
        harvest_script=((1, 0), (2, 0), (3, 0)),
    )
    base = _card_id(ids, hands, 1, HARVEST)
    top = normal.deck_before[:3]
    assert (
        _violations(
            normal,
            HarvestExpectation(
                targets=(1, 2, 3),
                effect_targets=(1, 2, 3),
                results=((1, False, top[0]), (2, False, top[1]), (3, False, top[2])),
                revealed=top,
                deck_after=normal.deck_before[3:],
                hands_after=((1, (top[0],)), (2, (top[1],)), (3, (top[2],))),
                discard=(base,),
                harvest_decisions=(1, 2, 3),
                nullify_decisions=(),
                accepted_nullifiers=(),
                nullify_effective=(),
                alive=((1, True), (2, True), (3, True)),
            ),
        )
        == set()
    ), normal

    dead_user, dead_user_ids, _state = _observe_harvest(
        seats=(1, 2, 3),
        hands=hands,
        harvest_script=((2, 0), (3, 0)),
        kill_on="committed_user",
    )
    dead_base = _card_id(dead_user_ids, hands, 1, HARVEST)
    dead_top = dead_user.deck_before[:2]
    assert (
        _violations(
            dead_user,
            HarvestExpectation(
                targets=(1, 2, 3),
                effect_targets=(2, 3),
                results=((2, False, dead_top[0]), (3, False, dead_top[1])),
                revealed=dead_top,
                deck_after=dead_user.deck_before[2:],
                hands_after=((1, ()), (2, (dead_top[0],)), (3, (dead_top[1],))),
                discard=(dead_base,),
                harvest_decisions=(2, 3),
                nullify_decisions=(),
                accepted_nullifiers=(),
                nullify_effective=(),
                alive=((1, False), (2, True), (3, True)),
            ),
        )
        == set()
    ), dead_user

    dead_target, dead_target_ids, _state = _observe_harvest(
        seats=(1, 2, 3),
        hands=hands,
        harvest_script=((1, 0), (3, 0)),
        kill_on="first_target_card",
        kill_victim=2,
    )
    target_base = _card_id(dead_target_ids, hands, 1, HARVEST)
    target_top = dead_target.deck_before[:2]
    assert (
        _violations(
            dead_target,
            HarvestExpectation(
                targets=(1, 2, 3),
                effect_targets=(1, 3),
                results=((1, False, target_top[0]), (3, False, target_top[1])),
                revealed=target_top,
                deck_after=dead_target.deck_before[2:],
                hands_after=((1, (target_top[0],)), (2, ()), (3, (target_top[1],))),
                discard=(target_base,),
                harvest_decisions=(1, 3),
                nullify_decisions=(),
                accepted_nullifiers=(),
                nullify_effective=(),
                alive=((1, True), (2, False), (3, True)),
            ),
        )
        == set()
    ), dead_target

    nullify_hands: dict[int, tuple[str, ...]] = {1: (HARVEST,), 2: (NULLIFY,)}
    nullified, nullify_ids, _state = _observe_harvest(
        seats=(1, 2),
        hands=nullify_hands,
        harvest_script=((2, 0),),
        nullify_script=((2, NULLIFY),),
    )
    nullify_base = _card_id(nullify_ids, nullify_hands, 1, HARVEST)
    nullify_card = _card_id(nullify_ids, nullify_hands, 2, NULLIFY)
    nullify_top = nullified.deck_before[:2]
    assert (
        _violations(
            nullified,
            HarvestExpectation(
                targets=(1, 2),
                effect_targets=(1, 2),
                results=((1, True, None), (2, False, nullify_top[0])),
                revealed=nullify_top,
                deck_after=nullified.deck_before[2:],
                hands_after=((1, ()), (2, (nullify_top[0],))),
                discard=(nullify_card, nullify_top[1], nullify_base),
                harvest_decisions=(2,),
                nullify_decisions=(2,),
                accepted_nullifiers=((2, nullify_card),),
                nullify_effective=((2, True),),
                alive=((1, True), (2, True)),
            ),
        )
        == set()
    ), nullified


def test_harvest_counterfactual_mutations_are_rejected_by_same_oracle() -> None:
    hands: dict[int, tuple[str, ...]] = {1: (HARVEST,), 2: (), 3: ()}
    observation, ids, _state = _observe_harvest(
        seats=(1, 2, 3),
        hands=hands,
        harvest_script=((2, 0), (3, 0)),
        kill_on="committed_user",
    )
    base = _card_id(ids, hands, 1, HARVEST)
    top = observation.deck_before[:2]
    expected = HarvestExpectation(
        targets=(1, 2, 3),
        effect_targets=(2, 3),
        results=((2, False, top[0]), (3, False, top[1])),
        revealed=top,
        deck_after=observation.deck_before[2:],
        hands_after=((1, ()), (2, (top[0],)), (3, (top[1],))),
        discard=(base,),
        harvest_decisions=(2, 3),
        nullify_decisions=(),
        accepted_nullifiers=(),
        nullify_effective=(),
        alive=((1, False), (2, True), (3, True)),
    )
    assert _violations(observation, expected) == set()
    assert "H1_COMMITTED_TARGETS" in _violations(
        replace(observation, targets=(2, 3), use_targets=(2, 3)), expected
    )
    assert "H2_LIVE_EFFECT_PARTICIPATION" in _violations(
        replace(observation, effect_targets=(1, 2, 3)), expected
    )
    assert "H3_RESULT_OR_CANCELLATION" in _violations(
        replace(observation, results=((1, False, None), *observation.results)), expected
    )
    assert "H4_REVEALED_COUNT_AND_PREFIX" in _violations(
        replace(observation, revealed=observation.deck_before[:3]), expected
    )
    assert "H5_DECK_REMAINDER" in _violations(
        replace(observation, deck_after=observation.deck_before[3:]), expected
    )
    assert "H6_GAINED_CARD_DESTINATION" in _violations(
        replace(observation, hands_after=((1, ()), (2, (top[1],)), (3, (top[0],)))),
        expected,
    )
    assert "H7_LEFTOVER_AND_BASE_DISCARD" in _violations(replace(observation, discard=()), expected)
    assert "H7_LEFTOVER_AND_BASE_DISCARD" in _violations(
        replace(observation, processing=(base,)), expected
    )
    assert "H8_OBTAIN_DECISIONS" in _violations(
        replace(observation, harvest_decisions=(2,)), expected
    )
    assert "H10_NULLIFY_PARITY" in _violations(
        replace(
            observation,
            accepted_nullifiers=((2, 999),),
            nullify_effective=((2, True),),
        ),
        expected,
    )
    assert "H11_LIVENESS" in _violations(
        replace(observation, alive=((1, True), (2, True), (3, True))), expected
    )
    assert "H12_RESULT_STATUS" in _violations(replace(observation, status="unavailable"), expected)
    assert "H13_LEDGER_CLOSURE" in _violations(
        replace(observation, resolutions_empty=False), expected
    )
