"""Production card use and action space for the first unified trick rule."""

from __future__ import annotations

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import CardOperation
from sgs.rules.standard_military.actions import (
    EndPlay,
    describe_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.basic import BasicRuleViolation
from sgs.rules.standard_military.loop import (
    PLAY_ACTION_REASON,
    PRODUCTION_PHASES,
    run_game,
)
from sgs.rules.standard_military.tricks import (
    DUEL,
    INSIGHT,
    TrickUseOutcome,
    TrickUseStatus,
)
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)


def test_insight_is_offered_as_action_and_settles_through_use_card() -> None:
    runtime, rules, recorder, ids = _runtime({1: (INSIGHT,), 2: ()}, seats=(1, 2))
    state = runtime.state
    insight = ids[1][0]
    initial_deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    enter_play(runtime, 1, 1)

    space = generate_play_actions(rules, P1)
    request = UseCardRequest(
        user=P1,
        name=INSIGHT,
        materials=(insight,),
        targets=(P1,),
        reason="standard_military.tricks/use-Insight",
    )
    assert tuple(space.iter_actions()) == (EndPlay(P1), request)
    assert describe_play_action(rules, request).startswith("使用「无中生有」")

    execution = drive(runtime, use_card(rules, request))
    outcome = execution.outcome
    assert isinstance(outcome, TrickUseOutcome)
    assert outcome.status is TrickUseStatus.DRAWN
    assert outcome.user == P1 and outcome.targets == (P1,)
    assert outcome.committed == execution.committed
    assert outcome.use == execution.use
    assert outcome.effects == execution.effects
    assert outcome.committed.logical.name == INSIGHT
    assert outcome.committed.logical.materials == (insight,)
    assert outcome.nullifications == ()
    assert outcome.drawn == tuple(initial_deck[:2])
    assert state.hand(P1) == tuple(initial_deck[:2])
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == initial_deck[2:]
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (insight,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    timings = [event.timing for event in events]
    assert timings[:2] == ["cards_moved", "card_committed"]
    assert timings.count("cards_drawn") == 1
    assert events[1].source_card == insight and events[1].payload["name"] == INSIGHT
    assert state.invariant_violations() == []


def test_insight_plan_rejects_wrong_target_and_short_deck_before_commit() -> None:
    runtime, rules, recorder, ids = _runtime({1: (INSIGHT,), 2: ()}, seats=(1, 2))
    state = runtime.state
    insight = ids[1][0]
    enter_play(runtime, 1, 1)
    valid_request = UseCardRequest(
        user=P1,
        name=INSIGHT,
        materials=(insight,),
        targets=(P1,),
        reason="standard_military.tricks/use-Insight",
    )
    wrong_target = UseCardRequest(
        user=P1,
        name=INSIGHT,
        materials=(insight,),
        targets=(P2,),
        reason="standard_military.tricks/use-Insight",
    )
    before_target = state.snapshot()
    records_before_target = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match="must target its user"):
        drive(runtime, use_card(rules, wrong_target))
    assert state.snapshot() == before_target
    assert len(recorder.records) == records_before_target
    assert state.hand(P1) == (insight,)

    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    state.move_cards(deck[1:], ZoneRef(ZoneKind.DISCARD))
    before = state.snapshot()
    records_before = len(recorder.records)
    space = generate_play_actions(rules, P1)
    assert tuple(space.iter_actions()) == (EndPlay(P1),)
    with pytest.raises(BasicRuleViolation, match="does not recycle a short draw pile"):
        drive(runtime, use_card(rules, valid_request))
    assert state.snapshot() == before and len(recorder.records) == records_before


def test_run_game_can_select_insight_action_and_finish_play_phase() -> None:
    selected = False
    play_labels: list[tuple[str, ...]] = []

    def chooser(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        nonlocal selected
        assert observation.observer == request.context.player
        assert request.context.reason == PLAY_ACTION_REASON
        labels = tuple(option.label for option in view.options)
        play_labels.append(labels)
        if not selected:
            for option in view.options:
                if option.label.startswith("使用「无中生有」"):
                    selected = True
                    return pick(option.handle)
            raise AssertionError(f"Insight action missing from {labels}")
        for option in view.options:
            if option.label == "结束出牌":
                return pick(option.handle)
        raise AssertionError(f"EndPlay missing from {labels}")

    runtime, _basic, recorder, _ids = _runtime(
        {1: (INSIGHT,), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(chooser), P2: ScriptedPolicy(chooser)},
    )
    state = runtime.state
    runtime.scheduler = TurnScheduler(
        PRODUCTION_PHASES, (P1, P2), lambda player: state.players[player].alive
    )

    result = drive(runtime, run_game(runtime, max_phases=3))

    assert result.stop_reason == "max_phases"
    assert result.phases_played == 3 and result.actions_taken == 1
    assert selected and play_labels[0][1].startswith("使用「无中生有」")
    assert play_labels[1] == ("结束出牌",)
    assert len(state.hand(P1)) == 4
    assert state.current_player == P1 and state.current_phase == "discard"
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert [(record.player, record.context) for record in decisions] == [
        (P1, PLAY_ACTION_REASON),
        (P1, PLAY_ACTION_REASON),
    ]
    assert state.invariant_violations() == []


def test_duel_action_space_offers_living_targets_and_settles_through_use_card() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (DUEL,), 2: (), 3: ()}, seats=(1, 2, 3))
    state = runtime.state
    duel = ids[1][0]
    enter_play(runtime, 1, 1)

    space = generate_play_actions(rules, P1)
    to_p2 = UseCardRequest(
        user=P1,
        name=DUEL,
        materials=(duel,),
        targets=(P2,),
        reason="standard_military.tricks/use-Duel",
    )
    to_p3 = UseCardRequest(
        user=P1,
        name=DUEL,
        materials=(duel,),
        targets=(P3,),
        reason="standard_military.tricks/use-Duel",
    )
    assert tuple(space.iter_actions()) == (EndPlay(P1), to_p2, to_p3)
    assert "seat-2" in describe_play_action(rules, to_p2)
    assert "seat-3" in describe_play_action(rules, to_p3)

    execution = drive(runtime, use_card(rules, to_p2))
    outcome = execution.outcome
    assert isinstance(outcome, TrickUseOutcome)
    assert outcome.status is TrickUseStatus.DAMAGED
    assert outcome.damage is not None
    assert outcome.damage.dealt == 1 and outcome.damage.hp_after_resolution == 3
    assert outcome.duel_slashes == () and outcome.nullifications == ()
    assert outcome.committed == execution.committed and outcome.use == execution.use
    assert outcome.committed.logical.name == DUEL
    assert state.players[P2].health == 3 and state.players[P3].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (duel,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_duel_plan_rejects_invalid_targets_and_operations_before_commit() -> None:
    runtime, rules, recorder, ids = _runtime({1: (DUEL,), 2: (), 3: ()}, seats=(1, 2, 3))
    state = runtime.state
    duel = ids[1][0]
    enter_play(runtime, 1, 1)
    state.players[P3].alive = False
    before = state.snapshot()
    records_before = len(recorder.records)

    space = generate_play_actions(rules, P1)
    assert tuple(space.iter_actions()) == (
        EndPlay(P1),
        UseCardRequest(
            user=P1,
            name=DUEL,
            materials=(duel,),
            targets=(P2,),
            reason="standard_military.tricks/use-Duel",
        ),
    )

    invalid = (
        UseCardRequest(
            user=P1,
            name=DUEL,
            materials=(duel,),
            targets=(P1,),
            reason="standard_military.tricks/use-Duel",
        ),
        UseCardRequest(
            user=P1,
            name=DUEL,
            materials=(duel,),
            targets=(P2, P3),
            reason="standard_military.tricks/use-Duel",
        ),
        UseCardRequest(
            user=P1,
            name=DUEL,
            materials=(duel,),
            targets=(P2,),
            operation=CardOperation.PLAY,
            reason="standard_military.tricks/use-Duel",
        ),
    )
    messages = (
        "another living player",
        "must target exactly one",
        "requires the USE operation",
    )
    for request, message in zip(invalid, messages, strict=True):
        with pytest.raises(BasicRuleViolation, match=message):
            drive(runtime, use_card(rules, request))
    dead_target = UseCardRequest(
        user=P1,
        name=DUEL,
        materials=(duel,),
        targets=(P3,),
        reason="standard_military.tricks/use-Duel",
    )
    with pytest.raises(BasicRuleViolation, match="another living player"):
        drive(runtime, use_card(rules, dead_target))
    assert state.snapshot() == before and len(recorder.records) == records_before
    assert state.hand(P1) == (duel,)


def test_run_game_can_select_duel_action_target_and_finish_play_phase() -> None:
    selected = False
    play_labels: list[tuple[str, ...]] = []

    def chooser(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        nonlocal selected
        assert observation.observer == request.context.player
        assert request.context.reason == PLAY_ACTION_REASON
        labels = tuple(option.label for option in view.options)
        play_labels.append(labels)
        if not selected:
            for option in view.options:
                if option.label.startswith("使用「决斗」") and "seat-2" in option.label:
                    selected = True
                    return pick(option.handle)
            raise AssertionError(f"Duel action missing from {labels}")
        for option in view.options:
            if option.label == "结束出牌":
                return pick(option.handle)
        raise AssertionError(f"EndPlay missing from {labels}")

    runtime, _basic, _recorder, _ids = _runtime(
        {1: (DUEL,), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(chooser), P2: ScriptedPolicy(chooser)},
    )
    state = runtime.state
    runtime.scheduler = TurnScheduler(
        PRODUCTION_PHASES, (P1, P2), lambda player: state.players[player].alive
    )

    result = drive(runtime, run_game(runtime, max_phases=3))

    assert result.stop_reason == "max_phases"
    assert result.phases_played == 3 and result.actions_taken == 1
    assert selected and any("seat-2" in label for label in play_labels[0])
    assert play_labels[1] == ("结束出牌",)
    assert state.players[P2].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []
