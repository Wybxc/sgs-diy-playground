"""Tests for production ActionSpace generation and the automatic game loop."""

from __future__ import annotations

import random

import pytest

from generals.sun_quan import ZHIHENG, SunQuan
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.actions import (
    ActionSpace,
    EndPlay,
    describe_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.basic import (
    FIRE_SLASH,
    PEACH,
    SLASH,
    WINE,
    BasicRuleViolation,
    BasicUseOutcome,
    BasicUseStatus,
)
from sgs.rules.standard_military.equipment import (
    BAGUA,
    EquipUseOutcome,
    EquipUseStatus,
)
from sgs.rules.standard_military.loop import (
    PLAY_ACTION_REASON,
    PRODUCTION_PHASES,
    GameLoopResult,
    run_game,
)
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2 = PlayerId(1), PlayerId(2)


def _book(*generals: type[object]) -> RuleBook:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.production-play-loop",
        version="1",
        generals=generals,
    )
    registry.install(package, digest="e" * 64)
    return RuleBook(registry.resolve())


def _slash_request(
    user: PlayerId, card: CardId, target: PlayerId, *, face: str = SLASH
) -> UseCardRequest:
    return UseCardRequest(
        user=user,
        name=face,
        materials=(card,),
        targets=(target,),
        reason=f"standard_military.basic/use-Slash:{face}",
    )


def test_action_space_iteration_contains_and_seeded_sampling() -> None:
    request = _slash_request(P1, CardId(1), P2)
    space = ActionSpace((EndPlay(P1), request))

    assert tuple(space.iter_actions()) == (EndPlay(P1), request)
    assert list(space) == [EndPlay(P1), request]
    assert len(space) == 2 and bool(space)
    assert space.contains(EndPlay(P1)) and space.contains(request)
    assert not space.contains(EndPlay(P2))
    first = random.Random(7)
    second = random.Random(7)
    assert [space.sample(first) for _ in range(6)] == [space.sample(second) for _ in range(6)]

    empty: ActionSpace[EndPlay] = ActionSpace()
    assert len(empty) == 0 and not empty
    assert not empty.contains(EndPlay(P1))
    with pytest.raises(ValueError, match="empty action space"):
        empty.sample(random.Random(0))
    with pytest.raises(ValueError, match="invalid EndPlay player"):
        EndPlay(PlayerId(0))


def test_play_action_space_offers_legal_slash_and_wine_requests() -> None:
    runtime, rules, _recorder, ids = _runtime(
        {1: (SLASH, FIRE_SLASH, PEACH, WINE), 2: (PEACH,)}, seats=(1, 2)
    )
    state = runtime.state
    slash, fire_slash, peach, wine = ids[1]
    enter_play(runtime, 1, 1)

    space = generate_play_actions(rules, P1)
    actions = tuple(space.iter_actions())
    wine_request = UseCardRequest(
        user=P1,
        name=WINE,
        materials=(wine,),
        targets=(P1,),
        reason="standard_military.basic/use-Wine",
    )

    assert actions == (
        EndPlay(P1),
        _slash_request(P1, slash, P2),
        _slash_request(P1, fire_slash, P2, face=FIRE_SLASH),
        wine_request,
    )
    assert space.contains(_slash_request(P1, slash, P2))
    # Full-health Peach is not a legal play action.
    assert not space.contains(
        UseCardRequest(
            user=P1,
            name=PEACH,
            materials=(peach,),
            targets=(P1,),
            reason="standard_military.basic/use-Peach",
        )
    )
    assert describe_play_action(rules, EndPlay(P1)) == "结束出牌"
    slash_label = describe_play_action(rules, actions[1])
    assert slash_label.startswith("使用") and "杀" in slash_label
    assert "seat-2" in slash_label

    assert isinstance(actions[1], UseCardRequest)
    outcome = drive(runtime, use_card(rules, actions[1]))
    assert outcome.outcome.status.value == "damaged"
    assert state.players[P2].health == 3
    refreshed = generate_play_actions(rules, P1)
    assert tuple(refreshed.iter_actions()) == (EndPlay(P1), wine_request)
    assert state.hand(P1) == (fire_slash, peach, wine)


def test_play_action_space_and_use_card_cover_wine_peach_and_equipment() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (WINE, PEACH, BAGUA), 2: ()}, seats=(1, 2))
    state = runtime.state
    state.players[P1].health = 3
    wine, peach, equipment = ids[1]
    enter_play(runtime, 1, 1)
    wine_request = UseCardRequest(
        user=P1,
        name=WINE,
        materials=(wine,),
        targets=(P1,),
        reason="standard_military.basic/use-Wine",
    )
    peach_request = UseCardRequest(
        user=P1,
        name=PEACH,
        materials=(peach,),
        targets=(P1,),
        reason="standard_military.basic/use-Peach",
    )
    equip_request = UseCardRequest(
        user=P1,
        name=BAGUA,
        materials=(equipment,),
        targets=(P1,),
        reason="standard_military.equipment/use-Bagua",
    )

    space = generate_play_actions(rules, P1)
    assert tuple(space.iter_actions()) == (
        EndPlay(P1),
        wine_request,
        peach_request,
        equip_request,
    )
    assert "八卦阵" in describe_play_action(rules, equip_request)

    wine_execution = drive(runtime, use_card(rules, wine_request))
    assert isinstance(wine_execution.outcome, BasicUseOutcome)
    assert wine_execution.outcome.status is BasicUseStatus.WINE_ARMED
    after_wine = generate_play_actions(rules, P1)
    assert tuple(after_wine.iter_actions()) == (
        EndPlay(P1),
        peach_request,
        equip_request,
    )

    peach_execution = drive(runtime, use_card(rules, peach_request))
    assert peach_execution.outcome.status is BasicUseStatus.RECOVERED
    assert state.players[P1].health == 4
    after_peach = generate_play_actions(rules, P1)
    assert tuple(after_peach.iter_actions()) == (EndPlay(P1), equip_request)

    equip_execution = drive(runtime, use_card(rules, equip_request))
    assert isinstance(equip_execution.outcome, EquipUseOutcome)
    assert equip_execution.outcome.status is EquipUseStatus.EQUIPPED
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == (equipment,)
    after_equip = generate_play_actions(rules, P1)
    assert tuple(after_equip.iter_actions()) == (EndPlay(P1),)


def test_play_action_space_rejects_non_play_phase_and_non_current_player() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (SLASH,), 2: ()}, seats=(1, 2))
    (_slash,) = ids[1]

    with pytest.raises(BasicRuleViolation, match="entered play phase"):
        generate_play_actions(rules, P1)
    enter_play(runtime, 1, 1)
    with pytest.raises(BasicRuleViolation, match="entered play phase"):
        generate_play_actions(rules, P2)
    runtime.state.current_phase = "discard"
    with pytest.raises(BasicRuleViolation, match="entered play phase"):
        generate_play_actions(rules, P1)


def test_run_game_draws_plays_slash_kills_and_stops_on_last_alive() -> None:
    reasons: list[tuple[PlayerId, str]] = []

    def chooser(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        assert observation.observer == request.context.player
        reason = request.context.reason
        reasons.append((observation.observer, reason))
        if reason == PLAY_ACTION_REASON:
            for option in view.options:
                if option.label.startswith("使用"):
                    return pick(option.handle)
            raise AssertionError("no playable Slash option was offered")
        if reason in ("standard_military.basic/dying_rescue", "standard_military.basic/evade"):
            return Selection("none")
        raise AssertionError(f"unexpected decision {reason}")

    runtime, _basic, recorder, ids = _runtime(
        {1: (SLASH,), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(chooser), P2: ScriptedPolicy(chooser)},
    )
    state = runtime.state
    state.players[P2].health = 1
    runtime.scheduler = TurnScheduler(
        PRODUCTION_PHASES, (P1, P2), lambda player: state.players[player].alive
    )

    result = drive(runtime, run_game(runtime))

    assert result == GameLoopResult("last_alive", 2, 1, 1, (P1,))
    assert state.players[P1].alive and not state.players[P2].alive
    assert state.hand(P2) == ()
    assert reasons[0] == (P1, PLAY_ACTION_REASON)
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert decisions[0].player == P1 and decisions[0].context == PLAY_ACTION_REASON
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    assert any(event.timing == "cards_drawn" and event.actor == P1 for event in events)
    assert any(event.timing == "damage.after" and event.actor == P1 for event in events)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (ids[1][0],)
    assert state.invariant_violations() == []


def test_run_game_resolves_full_turn_phases_and_discard_then_stops_at_cap() -> None:
    def chooser(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        assert observation.observer == request.context.player
        reason = request.context.reason
        if reason == PLAY_ACTION_REASON:
            for option in view.options:
                if option.label == "结束出牌":
                    return pick(option.handle)
            raise AssertionError("EndPlay option missing")
        if reason == "standard_military.phases/discard_choice":
            assert view.kind == "subset"
            return Selection(
                "list",
                items=tuple(pick(option.handle) for option in view.options[: view.minimum]),
            )
        if reason in ("standard_military.basic/dying_rescue", "standard_military.basic/evade"):
            return Selection("none")
        raise AssertionError(f"unexpected decision {reason}")

    runtime, _basic, recorder, ids = _runtime(
        {1: (SLASH, PEACH), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(chooser), P2: ScriptedPolicy(chooser)},
    )
    state = runtime.state
    state.players[P1].health = 1
    old_hand = tuple(ids[1])
    runtime.scheduler = TurnScheduler(
        PRODUCTION_PHASES, (P1, P2), lambda player: state.players[player].alive
    )

    result = drive(runtime, run_game(runtime, max_phases=6))

    assert result.stop_reason == "max_phases"
    assert result.phases_played == 6
    assert result.turns_started == 2
    assert result.actions_taken == 0
    assert result.alive == (P1, P2)
    assert state.turn_number == 2
    assert state.current_player == P2 and state.current_phase == "discard"
    assert len(old_hand) == 2 and len(state.hand(P1)) == 1
    assert len(state.hand(P2)) == 2
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    contexts = [record.context for record in decisions]
    assert contexts.count(PLAY_ACTION_REASON) == 2
    assert contexts.count("standard_military.phases/discard_choice") == 1
    assert all(record.source_skill is None for record in decisions)
    assert state.invariant_violations() == []


def test_play_action_space_and_run_game_include_active_skill_offers() -> None:
    selected_active = False
    play_labels: list[tuple[str, ...]] = []

    def chooser(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        nonlocal selected_active
        assert observation.observer == request.context.player
        reason = request.context.reason
        if reason == PLAY_ACTION_REASON:
            labels = tuple(option.label for option in view.options)
            play_labels.append(labels)
            if not selected_active:
                for option in view.options:
                    if option.label.startswith("制衡"):
                        selected_active = True
                        return pick(option.handle)
            for option in view.options:
                if option.label == "结束出牌":
                    return pick(option.handle)
            raise AssertionError(f"EndPlay missing from {labels}")
        if reason == "standard.zhiheng/discard":
            assert view.kind == "subset"
            return Selection("list", items=(pick(view.options[0].handle),))
        if reason in ("standard_military.basic/dying_rescue", "standard_military.basic/evade"):
            return Selection("none")
        raise AssertionError(f"unexpected decision {reason}")

    runtime, _basic, recorder, _ids = _runtime(
        {1: (SLASH, PEACH), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(chooser), P2: ScriptedPolicy(chooser)},
    )
    runtime.triggers = _book(SunQuan)
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, ZHIHENG))
    runtime.scheduler = TurnScheduler(
        PRODUCTION_PHASES, (P1, P2), lambda player: state.players[player].alive
    )

    result = drive(runtime, run_game(runtime, max_phases=3))

    assert result.stop_reason == "max_phases"
    assert result.phases_played == 3
    assert result.actions_taken == 1
    assert result.alive == (P1, P2)
    assert selected_active and len(play_labels) == 2
    assert any(label.startswith("制衡") for label in play_labels[0])
    assert not any(label.startswith("制衡") for label in play_labels[1])
    assert len(state.hand(P1)) == 4
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert [(record.player, record.context) for record in decisions] == [
        (P1, PLAY_ACTION_REASON),
        (P1, "standard.zhiheng/discard"),
        (P1, PLAY_ACTION_REASON),
    ]
    assert decisions[1].source_skill == ZHIHENG
    invocations = [record for record in recorder.ordered() if isinstance(record, InvocationRecord)]
    assert any(
        record.owner == P1 and record.skill == ZHIHENG and record.status == "committed"
        for record in invocations
    )
    assert any(
        record.owner == P1 and record.skill == ZHIHENG and record.status == "completed"
        for record in invocations
    )
    assert state.invariant_violations() == []
