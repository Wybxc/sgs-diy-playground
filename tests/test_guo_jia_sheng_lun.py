"""User-authored 郭嘉〖胜论〗 on production card-use rules.

The snapshot locks two distinct clauses: each logical card name can be used at
most once in a concrete play phase, and an uninjured holder may turn two
same-suit hand cards into any implemented ordinary trick. This test file
exercises both through real ``BasicCardRules``/trick rules and the shared
``use_card`` settlement path, including response conversion and dynamic grant
history.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from experiments.original_designs.guo_jia import SHENG_LUN
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import GameState, PlayerState, SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import RuleViolation
from sgs.rules.domain.session import get_session
from sgs.rules.sdk import RuleBook
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.rules.standard_military import build_target_deck
from sgs.rules.standard_military.actions import generate_play_actions
from sgs.rules.standard_military.basic import BasicCardRules
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from sgs.simulation.production import DevelopmentConfig, run_development_game
from sgs.simulation.runner import build_observation
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive, enter_play, first_option

P1, P2 = PlayerId(1), PlayerId(2)
ROOT = Path(__file__).resolve().parents[1]
GUO_JIA_SOURCE = ROOT / "experiments" / "original_designs" / "guo_jia.py"
DECK = build_target_deck()


def _cards(name: str, *, count: int = 1, suit: str | None = None) -> tuple[CardId, ...]:
    selected = tuple(
        card.id for card in DECK if card.name == name and (suit is None or card.suit == suit)
    )[:count]
    assert len(selected) == count, f"target deck lacks {count} {name} of suit {suit}"
    return selected


def _book() -> RuleBook:
    return RuleBook(ExtensionLoader().load_paths([GUO_JIA_SOURCE]))


def _accept_first(
    _observation: Observation,
    _request: DecisionRequest,
    choice: ChoiceView,
) -> Selection:
    if choice.kind == "optional":
        child = choice.children[0]
        return Selection("some", items=(pick(child.options[0].handle),))
    return first_option(choice)


def _decline_nullify(
    observation: Observation,
    request: DecisionRequest,
    choice: ChoiceView,
) -> Selection:
    if request.context.reason.endswith("/nullify") and choice.kind == "optional":
        return Selection("none")
    return _accept_first(observation, request, choice)


def _runtime(
    hands: dict[int, tuple[CardId, ...]],
    *,
    skills: dict[int, tuple[SkillId, ...]] | None = None,
    policies: dict[PlayerId, ScriptedPolicy] | None = None,
    seats: tuple[int, ...] = (1, 2),
) -> tuple[GameRuntime, BasicCardRules, MemoryRecorder]:
    cards = build_target_deck()
    chosen = {card for ids in hands.values() for card in ids}
    players = tuple(
        PlayerState(PlayerId(seat), f"seat-{seat}", seat, health=4, max_health=4) for seat in seats
    )
    state = GameState(cards, players)
    state.place_new_cards(
        tuple(card.id for card in cards if card.id not in chosen),
        ZoneRef(ZoneKind.DECK),
    )
    for seat, ids in hands.items():
        state.place_new_cards(tuple(ids), ZoneRef(ZoneKind.HAND, PlayerId(seat)))
    next_instance = 1
    for seat, granted in (skills or {}).items():
        for skill in granted:
            state.players[PlayerId(seat)].skills.append(SkillGrant(next_instance, skill))
            next_instance += 1
    book = _book()
    recorder = MemoryRecorder()
    selected: dict[PlayerId, ScriptedPolicy] = {
        PlayerId(seat): ScriptedPolicy(_accept_first) for seat in seats
    }
    if policies is not None:
        selected.update(policies)
    runtime = GameRuntime(
        game_id="guo-jia-sheng-lun",
        rules_version=book.version,
        seed=7,
        state=state,
        scheduler=TurnScheduler(
            ("play",),
            tuple(PlayerId(seat) for seat in seats),
            lambda who: state.players[who].alive,
        ),
        triggers=book,
        decision_oracle=PolicyDecisionOracle(selected),
        chance_oracle=SeededChanceOracle(7),
        recorder=recorder,
        observer=build_observation,
    )
    rules = BasicCardRules(runtime)
    return runtime, rules, recorder


def _use_requests(rules: BasicCardRules, player: PlayerId) -> tuple[UseCardRequest, ...]:
    return tuple(
        action
        for action in generate_play_actions(rules, player).iter_actions()
        if isinstance(action, UseCardRequest)
    )


def _physical(
    rules: BasicCardRules,
    player: PlayerId,
    name: str,
    card: CardId,
    targets: tuple[PlayerId, ...] = (),
) -> UseCardRequest:
    return next(
        request
        for request in _use_requests(rules, player)
        if request.name == name and request.materials == (card,) and request.targets == targets
    )


def test_sheng_lun_name_limit_tracks_actual_history_across_revocation_and_phase_reset() -> None:
    insights = _cards("无中生有", count=4)
    other_name = _cards("桃园结义", count=1)[0]
    runtime, rules, _recorder = _runtime(
        {1: (*insights, other_name), 2: ()},
        skills={1: (SHENG_LUN,)},
        policies={P1: ScriptedPolicy(_decline_nullify), P2: ScriptedPolicy(_decline_nullify)},
    )
    state = runtime.state
    enter_play(runtime, 1, 1)
    instance = state.players[P1].skills[0].instance

    assert len([request for request in _use_requests(rules, P1) if request.name == "无中生有"]) >= 4
    first = _physical(rules, P1, "无中生有", insights[0], (P1,))
    execution = drive(runtime, use_card(rules, first))
    assert execution.committed.logical.materials == (insights[0],)
    assert not [request for request in _use_requests(rules, P1) if request.name == "无中生有"]
    with pytest.raises(RuleViolation, match="per-card-name use limit"):
        drive(
            runtime,
            use_card(
                rules,
                UseCardRequest(
                    user=P1,
                    name="无中生有",
                    materials=(insights[1],),
                    targets=(P1,),
                    reason="test: second same-name use",
                ),
            ),
        )

    # A different name is unaffected: the limit is per name, not a shared total.
    other = _physical(rules, P1, "桃园结义", other_name, (P1, P2))
    drive(runtime, use_card(rules, other))

    # The next concrete play phase gets a fresh quota.
    enter_play(runtime, 1, 2)
    second = _physical(rules, P1, "无中生有", insights[1], (P1,))
    drive(runtime, use_card(rules, second))

    # Losing the grant removes the cap but does not erase use history.
    drive(runtime, runtime.revoke_skill_effect(P1, instance, reason="test: lose 胜论"))
    third = _physical(rules, P1, "无中生有", insights[2], (P1,))
    drive(runtime, use_card(rules, third))

    # Regaining the grant in the same concrete phase re-applies the cap over
    # actual committed history (two prior uses in this phase), so the fourth
    # copy is blocked rather than treating the new grant as a fresh quota.
    regained = drive(runtime, runtime.grant_skill_effect(P1, SHENG_LUN))
    assert regained > instance
    assert not [request for request in _use_requests(rules, P1) if request.name == "无中生有"]
    with pytest.raises(RuleViolation, match="per-card-name use limit"):
        drive(
            runtime,
            use_card(
                rules,
                UseCardRequest(
                    user=P1,
                    name="无中生有",
                    materials=(insights[3],),
                    targets=(P1,),
                    reason="test: fourth same-name use after regrant",
                ),
            ),
        )
    assert (
        len(
            get_session(runtime).card_uses.uses_in_phase(
                player=P1,
                turn_number=state.turn_number,
                phase="play",
                names=("无中生有",),
                phase_instance=runtime.phase_instance,
            )
        )
        == 2
    )
    assert state.invariant_violations() == []


def test_sheng_lun_converts_two_same_suit_hand_cards_and_settles_multi_material_trick() -> None:
    pair = _cards("闪", count=2, suit="heart")
    runtime, rules, recorder = _runtime(
        {1: pair, 2: ()},
        skills={1: (SHENG_LUN,)},
        policies={P1: ScriptedPolicy(_decline_nullify), P2: ScriptedPolicy(_decline_nullify)},
    )
    state = runtime.state
    enter_play(runtime, 1, 1)
    offers = [request for request in _use_requests(rules, P1) if request.source_skill == SHENG_LUN]
    assert offers
    assert all(request.materials == pair for request in offers)
    assert {request.name for request in offers} >= {
        "无中生有",
        "决斗",
        "南蛮入侵",
        "万箭齐发",
        "桃园结义",
        "五谷丰登",
        "铁索连环",
    }
    assert not any(request.name == "无懈可击" for request in offers)

    draw_trick = next(request for request in offers if request.name == "无中生有")
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))
    hand_before = state.hand(P1)
    execution = drive(runtime, use_card(rules, draw_trick))
    assert execution.committed.logical.name == "无中生有"
    assert execution.committed.logical.materials == pair
    assert execution.committed.logical.source_skill == SHENG_LUN
    assert execution.committed.logical.source_instance == state.players[P1].skills[0].instance
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == pair
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert set(state.hand(P1)) == set(hand_before) - set(pair) | set(deck_before[:2])
    committed_event = next(
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "card_committed"
    )
    assert committed_event.source_skill == SHENG_LUN
    assert committed_event.payload["name"] == "无中生有"
    assert committed_event.payload["materials"] == list(pair)
    assert state.invariant_violations() == []

    # A converted multi-material Duel uses the same real damage path with no
    # single physical source card; the pending effect identifies both materials.
    duel_pair = _cards("闪", count=2, suit="heart")
    duel_runtime, duel_rules, duel_recorder = _runtime(
        {1: duel_pair, 2: ()},
        skills={1: (SHENG_LUN,)},
        policies={P1: ScriptedPolicy(_decline_nullify), P2: ScriptedPolicy(_decline_nullify)},
    )
    duel_state = duel_runtime.state
    enter_play(duel_runtime, 1, 1)
    duel = next(
        request
        for request in _use_requests(duel_rules, P1)
        if request.source_skill == SHENG_LUN and request.name == "决斗"
    )
    duel_execution = drive(duel_runtime, use_card(duel_rules, duel))
    assert duel_execution.committed.logical.materials == duel_pair
    assert duel_state.players[P2].health == 3
    assert duel_state.cards_in(ZoneRef(ZoneKind.DISCARD)) == duel_pair
    damage_event = next(
        record
        for record in duel_recorder.records
        if isinstance(record, EventRecord) and record.timing == "damage.after"
    )
    assert damage_event.payload["card"] is None
    assert damage_event.payload["source_effect"] is not None
    assert duel_state.invariant_violations() == []


def test_sheng_lun_conversion_requires_full_health_and_same_suit() -> None:
    pair = _cards("闪", count=2, suit="heart")
    runtime, rules, _recorder = _runtime(
        {1: pair, 2: ()},
        skills={1: (SHENG_LUN,)},
    )
    state = runtime.state
    runtime.change_health(P1, -1, reason="test setup: wounded")
    enter_play(runtime, 1, 1)
    assert not [
        request for request in _use_requests(rules, P1) if request.source_skill == SHENG_LUN
    ]
    forged = UseCardRequest(
        user=P1,
        name="无中生有",
        materials=pair,
        targets=(P1,),
        source_skill=SHENG_LUN,
        source_instance=state.players[P1].skills[0].instance,
        reason="test: forged conversion while wounded",
    )
    with pytest.raises(RuleViolation, match="not a currently offered view-as use"):
        drive(runtime, use_card(rules, forged))

    runtime.change_health(P1, 1, reason="test setup: healed")
    assert [request for request in _use_requests(rules, P1) if request.source_skill == SHENG_LUN]

    mixed = (_cards("闪", count=1, suit="heart")[0], _cards("闪", count=1, suit="diamond")[0])
    mixed_runtime, mixed_rules, _mixed_recorder = _runtime(
        {1: mixed, 2: ()},
        skills={1: (SHENG_LUN,)},
    )
    enter_play(mixed_runtime, 1, 1)
    assert not [
        request for request in _use_requests(mixed_rules, P1) if request.source_skill == SHENG_LUN
    ]
    assert mixed_runtime.state.invariant_violations() == []


def test_sheng_lun_converts_to_nullification_in_another_players_play_phase() -> None:
    pair = _cards("闪", count=2, suit="heart")
    insight = _cards("无中生有", count=1)[0]
    runtime, rules, recorder = _runtime(
        {1: pair, 2: (insight,)},
        skills={1: (SHENG_LUN,)},
    )
    state = runtime.state
    enter_play(runtime, 2, 1)
    request = _physical(rules, P2, "无中生有", insight, (P2,))
    execution = drive(runtime, use_card(rules, request))
    assert execution.committed.logical.name == "无中生有"
    assert state.players[P2].health == 4
    # P1 answered the nullification window with a two-card converted reply.
    nullifications = execution.outcome.nullifications
    assert len(nullifications) == 1
    record = nullifications[0]
    assert record.user == P1 and record.effective is True
    assert set(record.materials) == set(pair)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (*pair, insight)
    assert state.cards_in(ZoneRef(ZoneKind.HAND, P1)) == ()
    committed = next(
        event
        for event in recorder.records
        if isinstance(event, EventRecord)
        and event.timing == "card_committed"
        and event.source_skill == SHENG_LUN
    )
    assert committed.payload["name"] == "无懈可击"
    assert tuple(committed.payload["materials"]) == pair
    assert state.invariant_violations() == []


def test_sheng_lun_blocks_second_nullification_in_owners_play_phase_until_next_phase() -> None:
    duel = _cards("决斗", count=1)[0]
    peach_garden = _cards("桃园结义", count=1)[0]
    arrow = _cards("万箭齐发", count=1)[0]
    nullifies = _cards("无懈可击", count=2)
    runtime, rules, recorder = _runtime(
        {1: (duel, peach_garden, arrow, *nullifies), 2: ()},
        skills={1: (SHENG_LUN,)},
    )
    state = runtime.state
    enter_play(runtime, 1, 1)

    duel_request = _physical(rules, P1, "决斗", duel, (P2,))
    first_execution = drive(runtime, use_card(rules, duel_request))
    assert first_execution.outcome.status.value == "nullified"
    assert state.players[P2].health == 4

    # The first nullification canceled the Duel; the nested window must not
    # offer the second copy to P1 in the same concrete play phase.
    nullify_decisions = [
        record
        for record in recorder.records
        if isinstance(record, DecisionRecord) and record.context.endswith("/nullify")
    ]
    assert len(nullify_decisions) == 1
    assert nullifies[0] in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert nullifies[1] in state.cards_in(ZoneRef(ZoneKind.HAND, P1))

    garden_request = _physical(rules, P1, "桃园结义", peach_garden, (P1, P2))
    drive(runtime, use_card(rules, garden_request))
    assert (
        len(
            [
                record
                for record in recorder.records
                if isinstance(record, DecisionRecord) and record.context.endswith("/nullify")
            ]
        )
        == 1
    )
    assert nullifies[1] in state.cards_in(ZoneRef(ZoneKind.HAND, P1))

    # A new concrete play phase resets the per-name allowance, so the held
    # second 无懈可击 is offered and answers the new trick.
    enter_play(runtime, 1, 2)
    arrow_request = _physical(rules, P1, "万箭齐发", arrow, (P2,))
    second_execution = drive(runtime, use_card(rules, arrow_request))
    assert len(second_execution.outcome.nullifications) == 1
    assert second_execution.outcome.nullifications[0].user == P1
    assert nullifies[1] in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert state.players[P2].health == 4
    assert state.invariant_violations() == []


def test_guo_jia_production_game_initializes_sheng_lun_and_replays() -> None:
    content = ExtensionLoader().load_paths([GUO_JIA_SOURCE])
    config = DevelopmentConfig(
        seed=7,
        game_id="guo-jia-sheng-lun-production",
        max_phases=384,
        max_actions=1000,
        max_effects=50_000,
        policy="structured",
        generals=("郭嘉",) * 8,
    )
    run = run_development_game(config, content=content)
    assert run.status == "development-terminal"
    assert run.error is None
    assert run.trace.outcome is not None
    assert run.trace.outcome["status"] == "development-terminal"
    assert any(
        isinstance(record, EventRecord)
        and record.timing == "card_committed"
        and record.source_skill == SHENG_LUN
        for record in run.trace.records
    )
    assert run_development_game(config, content=content, replay=run.trace) == run
