"""Production card use and action space for the first unified trick rule."""

from __future__ import annotations

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import CardOperation, DamageNature
from sgs.rules.outcome import GameDraw
from sgs.rules.standard_military.actions import (
    EndPlay,
    describe_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.basic import EVADE, PEACH, SLASH, BasicRuleViolation
from sgs.rules.standard_military.loop import (
    PLAY_ACTION_REASON,
    PRODUCTION_PHASES,
    run_game,
)
from sgs.rules.standard_military.play import is_chained
from sgs.rules.standard_military.tricks import (
    ARCHERY,
    BORROW_SWORD,
    DISMANTLE,
    DUEL,
    FIRE_ATTACK,
    HARVEST,
    INSIGHT,
    IRON_CHAIN,
    PEACH_GARDEN,
    SAVAGE,
    SNATCH,
    ArcheryUseOutcome,
    AreaTrickUseOutcome,
    BorrowSwordUseOutcome,
    FireAttackUseOutcome,
    HarvestUseOutcome,
    IronChainUseOutcome,
    PeachGardenUseOutcome,
    RecastOutcome,
    SavageUseOutcome,
    TrickCardArea,
    TrickUseOutcome,
    TrickUseStatus,
)
from sgs.rules.standard_military.usage import RecastRequest, UseCardRequest, recast_card, use_card
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2, P3, P4 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4)


def _equip(state: object, player: PlayerId, name: str) -> int:
    from sgs.engine.state import GameState

    assert isinstance(state, GameState)
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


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


def test_insight_plan_rejects_wrong_target_and_draw_terminates_on_short_deck() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (INSIGHT,), 2: ()},
        seats=(1, 2),
        policies={P2: ScriptedPolicy(lambda *_args: Selection("none"))},
    )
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
    state.move_cards(deck[1:], ZoneRef(ZoneKind.HAND, P2))
    space = generate_play_actions(rules, P1)
    assert tuple(space.iter_actions()) == (EndPlay(P1), valid_request)
    remaining_deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    outcome = drive(runtime, use_card(rules, valid_request))
    assert outcome == GameDraw(
        reason="draw_piles_insufficient",
        requested_cards=2,
        available_cards=1,
        purpose="standard_military.tricks/Insight draws two",
    )
    assert runtime.terminal == outcome
    assert state.hand(P1) == () and state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (insight,)
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == remaining_deck
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()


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
    assert play_labels[1][0] == "结束出牌"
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
    assert play_labels[1][0] == "结束出牌"
    assert state.players[P2].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_peach_garden_action_heals_all_living_targets_through_use_card() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (PEACH_GARDEN,), 2: (), 3: ()}, seats=(1, 2, 3))
    state = runtime.state
    garden = ids[1][0]
    state.players[P2].health = 3
    state.players[P3].health = 2
    enter_play(runtime, 1, 1)

    request = UseCardRequest(
        user=P1,
        name=PEACH_GARDEN,
        materials=(garden,),
        targets=(P1, P2, P3),
        reason="standard_military.tricks/use-Peach-Garden",
    )
    space = generate_play_actions(rules, P1)
    assert tuple(space.iter_actions()) == (EndPlay(P1), request)
    label = describe_play_action(rules, request)
    assert label.startswith("使用「桃园结义」") and "seat-1" in label and "seat-2" in label

    execution = drive(runtime, use_card(rules, request))
    outcome = execution.outcome
    assert isinstance(outcome, PeachGardenUseOutcome)
    assert outcome.status is TrickUseStatus.RESOLVED
    assert outcome.targets == (P1, P2, P3)
    assert outcome.committed == execution.committed and outcome.use == execution.use
    assert [result.target for result in outcome.results] == [P1, P2, P3]
    assert outcome.results[0].recovery is None
    assert outcome.results[1].recovery is not None
    assert outcome.results[1].recovery.recovered == 1
    assert outcome.results[2].recovery is not None
    assert state.players[P1].health == 4
    assert state.players[P2].health == 4 and state.players[P3].health == 3
    assert len(outcome.effects) == 3 and outcome.nullifications == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (garden,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_peach_garden_plan_rejects_wrong_targets_and_operation_before_commit() -> None:
    runtime, rules, recorder, ids = _runtime({1: (PEACH_GARDEN,), 2: ()}, seats=(1, 2))
    state = runtime.state
    garden = ids[1][0]
    state.players[P2].health = 3
    enter_play(runtime, 1, 1)
    before = state.snapshot()
    records_before = len(recorder.records)

    wrong_targets = UseCardRequest(
        user=P1,
        name=PEACH_GARDEN,
        materials=(garden,),
        targets=(P1,),
        reason="standard_military.tricks/use-Peach-Garden",
    )
    with pytest.raises(BasicRuleViolation, match="targets must be every living player"):
        drive(runtime, use_card(rules, wrong_targets))
    wrong_order = UseCardRequest(
        user=P1,
        name=PEACH_GARDEN,
        materials=(garden,),
        targets=(P2, P1),
        reason="standard_military.tricks/use-Peach-Garden",
    )
    with pytest.raises(BasicRuleViolation, match="targets must be every living player"):
        drive(runtime, use_card(rules, wrong_order))
    wrong_operation = UseCardRequest(
        user=P1,
        name=PEACH_GARDEN,
        materials=(garden,),
        targets=(P1, P2),
        operation=CardOperation.PLAY,
        reason="standard_military.tricks/use-Peach-Garden",
    )
    with pytest.raises(BasicRuleViolation, match="requires the USE operation"):
        drive(runtime, use_card(rules, wrong_operation))
    assert state.snapshot() == before and len(recorder.records) == records_before
    assert state.hand(P1) == (garden,)
    assert state.players[P2].health == 3


def test_run_game_can_select_peach_garden_action_and_finish_play_phase() -> None:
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
                if option.label.startswith("使用「桃园结义」") and "seat-2" in option.label:
                    selected = True
                    return pick(option.handle)
            raise AssertionError(f"Peach Garden action missing from {labels}")
        for option in view.options:
            if option.label == "结束出牌":
                return pick(option.handle)
        raise AssertionError(f"EndPlay missing from {labels}")

    runtime, _basic, _recorder, _ids = _runtime(
        {1: (PEACH_GARDEN,), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(chooser), P2: ScriptedPolicy(chooser)},
    )
    state = runtime.state
    state.players[P2].health = 2
    runtime.scheduler = TurnScheduler(
        PRODUCTION_PHASES, (P1, P2), lambda player: state.players[player].alive
    )

    result = drive(runtime, run_game(runtime, max_phases=3))

    assert result.stop_reason == "max_phases"
    assert result.phases_played == 3 and result.actions_taken == 1
    assert selected and play_labels[1][0] == "结束出牌"
    assert state.players[P2].health == 3
    assert state.invariant_violations() == []


def test_savage_and_archery_actions_offer_all_other_living_targets_in_order() -> None:
    runtime, rules, _recorder, ids = _runtime(
        {1: (SAVAGE, ARCHERY), 2: (EVADE,), 3: ()}, seats=(1, 2, 3)
    )
    state = runtime.state
    savage, archery = ids[1]
    enter_play(runtime, 1, 1)

    space = generate_play_actions(rules, P1)
    actions = tuple(space.iter_actions())
    assert actions == (
        EndPlay(P1),
        UseCardRequest(
            user=P1,
            name=SAVAGE,
            materials=(savage,),
            targets=(P2, P3),
            reason="standard_military.tricks/use-Savage",
        ),
        UseCardRequest(
            user=P1,
            name=ARCHERY,
            materials=(archery,),
            targets=(P2, P3),
            reason="standard_military.tricks/use-Archery",
        ),
    )
    savage_request = actions[1]
    assert isinstance(savage_request, UseCardRequest)
    assert "seat-2" in describe_play_action(rules, savage_request)

    savage_execution = drive(runtime, use_card(rules, savage_request))
    savage_outcome = savage_execution.outcome
    assert isinstance(savage_outcome, SavageUseOutcome)
    assert savage_outcome.status is TrickUseStatus.RESOLVED
    assert savage_outcome.committed == savage_execution.committed
    assert savage_outcome.use == savage_execution.use
    assert [result.target for result in savage_outcome.results] == [P2, P3]
    assert state.players[P2].health == 3 and state.players[P3].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (savage,)

    archery_request = actions[2]
    assert isinstance(archery_request, UseCardRequest)
    archery_execution = drive(runtime, use_card(rules, archery_request))
    archery_outcome = archery_execution.outcome
    assert isinstance(archery_outcome, ArcheryUseOutcome)
    assert archery_outcome.status is TrickUseStatus.RESOLVED
    assert [result.target for result in archery_outcome.results] == [P2, P3]
    assert archery_outcome.results[0].evade == ids[2][0]
    assert archery_outcome.results[0].damage is None
    assert archery_outcome.results[1].evade is None
    assert archery_outcome.results[1].damage is not None
    assert state.players[P2].health == 3 and state.players[P3].health == 2
    assert state.hand(P2) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (savage, ids[2][0], archery)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_area_response_plan_rejects_wrong_targets_and_operation_before_commit() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SAVAGE, ARCHERY), 2: ()}, seats=(1, 2))
    state = runtime.state
    savage, archery = ids[1]
    enter_play(runtime, 1, 1)
    before = state.snapshot()
    records_before = len(recorder.records)

    cases = (
        (
            UseCardRequest(
                user=P1,
                name=SAVAGE,
                materials=(savage,),
                targets=(P1,),
                reason="standard_military.tricks/use-Savage",
            ),
            "targets must be every other living player",
        ),
        (
            UseCardRequest(
                user=P1,
                name=ARCHERY,
                materials=(archery,),
                targets=(P2, P1),
                reason="standard_military.tricks/use-Archery",
            ),
            "targets must be every other living player",
        ),
        (
            UseCardRequest(
                user=P1,
                name=SAVAGE,
                materials=(savage,),
                targets=(P2,),
                operation=CardOperation.PLAY,
                reason="standard_military.tricks/use-Savage",
            ),
            "requires the USE operation",
        ),
    )
    for request, message in cases:
        with pytest.raises(BasicRuleViolation, match=message):
            drive(runtime, use_card(rules, request))
    assert state.snapshot() == before and len(recorder.records) == records_before
    assert state.hand(P1) == (savage, archery)


def test_run_game_can_select_savage_action_and_finish_play_phase() -> None:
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
                if option.label.startswith("使用「南蛮入侵」") and "seat-2" in option.label:
                    selected = True
                    return pick(option.handle)
            raise AssertionError(f"Savage action missing from {labels}")
        for option in view.options:
            if option.label == "结束出牌":
                return pick(option.handle)
        raise AssertionError(f"EndPlay missing from {labels}")

    runtime, _basic, _recorder, _ids = _runtime(
        {1: (SAVAGE,), 2: ()},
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
    assert selected and play_labels[1][0] == "结束出牌"
    assert state.players[P2].health == 3
    assert state.invariant_violations() == []


def test_dismantle_and_snatch_actions_offer_legal_targets_and_settle_through_use_card() -> None:
    runtime, rules, _recorder, ids = _runtime(
        {
            1: (DISMANTLE, SNATCH),
            2: (PEACH,),
            3: (PEACH,),
            4: (PEACH,),
        },
        seats=(1, 2, 3, 4),
    )
    state = runtime.state
    dismantle, snatch = ids[1]
    p2_peach, p3_peach, p4_peach = ids[2][0], ids[3][0], ids[4][0]
    enter_play(runtime, 1, 1)

    actions = tuple(generate_play_actions(rules, P1).iter_actions())
    assert actions == (
        EndPlay(P1),
        UseCardRequest(
            user=P1,
            name=DISMANTLE,
            materials=(dismantle,),
            targets=(P2,),
            reason="standard_military.tricks/Dismantle-use",
        ),
        UseCardRequest(
            user=P1,
            name=DISMANTLE,
            materials=(dismantle,),
            targets=(P3,),
            reason="standard_military.tricks/Dismantle-use",
        ),
        UseCardRequest(
            user=P1,
            name=DISMANTLE,
            materials=(dismantle,),
            targets=(P4,),
            reason="standard_military.tricks/Dismantle-use",
        ),
        UseCardRequest(
            user=P1,
            name=SNATCH,
            materials=(snatch,),
            targets=(P2,),
            reason="standard_military.tricks/Snatch-use",
        ),
        UseCardRequest(
            user=P1,
            name=SNATCH,
            materials=(snatch,),
            targets=(P4,),
            reason="standard_military.tricks/Snatch-use",
        ),
    )

    dismantle_request = actions[1]
    assert isinstance(dismantle_request, UseCardRequest)
    dismantle_execution = drive(runtime, use_card(rules, dismantle_request))
    dismantle_outcome = dismantle_execution.outcome
    assert isinstance(dismantle_outcome, AreaTrickUseOutcome)
    assert dismantle_outcome.status is TrickUseStatus.DISCARDED
    assert dismantle_outcome.chosen == p2_peach
    assert dismantle_outcome.chosen_area is TrickCardArea.HAND
    assert dismantle_outcome.committed == dismantle_execution.committed
    assert dismantle_outcome.use == dismantle_execution.use
    assert state.players[P2].health == 4  # red Peach still discarded, not used

    snatch_request = actions[5]
    assert isinstance(snatch_request, UseCardRequest)
    snatch_execution = drive(runtime, use_card(rules, snatch_request))
    snatch_outcome = snatch_execution.outcome
    assert isinstance(snatch_outcome, AreaTrickUseOutcome)
    assert snatch_outcome.status is TrickUseStatus.GAINED
    assert snatch_outcome.chosen == p4_peach
    assert snatch_outcome.chosen_area is TrickCardArea.HAND
    assert state.hand(P4) == ()
    assert state.hand(P1) == (p4_peach,)
    assert state.hand(P3) == (p3_peach,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (p2_peach, dismantle, snatch)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_area_target_plan_rejects_invalid_targets_and_operations_before_commit() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (DISMANTLE, SNATCH), 2: (PEACH,), 3: (PEACH,), 4: ()},
        seats=(1, 2, 3, 4),
    )
    state = runtime.state
    dismantle, snatch = ids[1]
    enter_play(runtime, 1, 1)
    before = state.snapshot()
    records_before = len(recorder.records)

    cases = (
        (
            UseCardRequest(
                user=P1,
                name=DISMANTLE,
                materials=(dismantle,),
                targets=(P1,),
                reason="standard_military.tricks/Dismantle-use",
            ),
            "another living player",
        ),
        (
            UseCardRequest(
                user=P1,
                name=DISMANTLE,
                materials=(dismantle,),
                targets=(P4,),
                reason="standard_military.tricks/Dismantle-use",
            ),
            "must have a card",
        ),
        (
            UseCardRequest(
                user=P1,
                name=SNATCH,
                materials=(snatch,),
                targets=(P3,),
                reason="standard_military.tricks/Snatch-use",
            ),
            "distance one",
        ),
        (
            UseCardRequest(
                user=P1,
                name=DISMANTLE,
                materials=(dismantle,),
                targets=(P2,),
                operation=CardOperation.PLAY,
                reason="standard_military.tricks/Dismantle-use",
            ),
            "requires the USE operation",
        ),
    )
    for request, message in cases:
        with pytest.raises(BasicRuleViolation, match=message):
            drive(runtime, use_card(rules, request))
    assert state.snapshot() == before and len(recorder.records) == records_before
    assert state.hand(P1) == (dismantle, snatch)


def test_run_game_can_select_dismantle_action_and_finish_play_phase() -> None:
    selected = False
    play_labels: list[tuple[str, ...]] = []

    def chooser(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        nonlocal selected
        assert observation.observer == request.context.player
        if request.context.reason == "standard_military.tricks/dismantle_choice":
            return pick(view.options[0].handle)
        assert request.context.reason == PLAY_ACTION_REASON
        labels = tuple(option.label for option in view.options)
        play_labels.append(labels)
        if not selected:
            for option in view.options:
                if option.label.startswith("使用「过河拆桥」") and "seat-2" in option.label:
                    selected = True
                    return pick(option.handle)
            raise AssertionError(f"Dismantle action missing from {labels}")
        for option in view.options:
            if option.label == "结束出牌":
                return pick(option.handle)
        raise AssertionError(f"EndPlay missing from {labels}")

    runtime, _basic, _recorder, ids = _runtime(
        {1: (DISMANTLE,), 2: (PEACH,)},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(chooser), P2: ScriptedPolicy(chooser)},
    )
    state = runtime.state
    target_card = ids[2][0]
    runtime.scheduler = TurnScheduler(
        PRODUCTION_PHASES, (P1, P2), lambda player: state.players[player].alive
    )

    result = drive(runtime, run_game(runtime, max_phases=3))

    assert result.stop_reason == "max_phases"
    assert result.phases_played == 3 and result.actions_taken == 1
    assert selected and play_labels[1][0] == "结束出牌"
    assert state.hand(P2) == ()
    assert target_card in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert state.invariant_violations() == []


def test_fire_attack_action_proposes_hand_holders_and_settles_through_use_card() -> None:
    runtime, rules, _recorder, ids = _runtime(
        {1: (FIRE_ATTACK, PEACH), 2: (PEACH,), 3: ()}, seats=(1, 2, 3)
    )
    state = runtime.state
    fire, _own_peach = ids[1]
    target_card = ids[2][0]
    matching = next(
        card.id
        for card in (state.cards[item] for item in state.cards_in(ZoneRef(ZoneKind.DECK)))
        if card.suit == state.cards[target_card].suit
    )
    state.move_cards((matching,), ZoneRef(ZoneKind.HAND, P1))
    enter_play(runtime, 1, 1)

    actions = tuple(generate_play_actions(rules, P1).iter_actions())
    fire_requests = [
        action
        for action in actions
        if isinstance(action, UseCardRequest) and action.name == FIRE_ATTACK
    ]
    assert [request.targets for request in fire_requests] == [(P1,), (P2,)]
    assert all(request.materials == (fire,) for request in fire_requests)
    target_request = fire_requests[1]
    assert "seat-2" in describe_play_action(rules, target_request)

    execution = drive(runtime, use_card(rules, target_request))
    outcome = execution.outcome
    assert isinstance(outcome, FireAttackUseOutcome)
    assert outcome.status is TrickUseStatus.DAMAGED
    assert outcome.revealed == target_card
    assert outcome.discarded is not None
    assert outcome.damage is not None and outcome.damage.nature is DamageNature.FIRE
    assert outcome.committed == execution.committed and outcome.use == execution.use
    assert state.players[P2].health == 3
    assert fire in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert outcome.discarded in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_fire_attack_plan_rejects_invalid_targets_and_operations_before_commit() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (FIRE_ATTACK,), 2: (PEACH,), 3: ()}, seats=(1, 2, 3)
    )
    state = runtime.state
    fire = ids[1][0]
    enter_play(runtime, 1, 1)
    before = state.snapshot()
    records_before = len(recorder.records)

    cases = (
        (
            UseCardRequest(
                user=P1,
                name=FIRE_ATTACK,
                materials=(fire,),
                targets=(P3,),
                reason="standard_military.tricks/use-Fire-Attack",
            ),
            "must have a hand card",
        ),
        (
            UseCardRequest(
                user=P1,
                name=FIRE_ATTACK,
                materials=(fire,),
                targets=(P2, P3),
                reason="standard_military.tricks/use-Fire-Attack",
            ),
            "must target exactly one",
        ),
        (
            UseCardRequest(
                user=P1,
                name=FIRE_ATTACK,
                materials=(fire,),
                targets=(P2,),
                operation=CardOperation.PLAY,
                reason="standard_military.tricks/use-Fire-Attack",
            ),
            "requires the USE operation",
        ),
    )
    for request, message in cases:
        with pytest.raises(BasicRuleViolation, match=message):
            drive(runtime, use_card(rules, request))
    assert state.snapshot() == before and len(recorder.records) == records_before
    assert state.hand(P1) == (fire,)


def test_run_game_can_select_fire_attack_action_and_finish_play_phase() -> None:
    selected = False
    play_labels: list[tuple[str, ...]] = []

    def chooser(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        nonlocal selected
        assert observation.observer == request.context.player
        reason = request.context.reason
        if reason == "standard_military.tricks/fire_attack_reveal":
            return pick(view.options[0].handle)
        if reason == "standard_military.tricks/fire_attack_discard":
            return Selection("some", items=(pick(view.children[0].options[0].handle),))
        assert reason == PLAY_ACTION_REASON
        labels = tuple(option.label for option in view.options)
        play_labels.append(labels)
        if not selected:
            for option in view.options:
                if option.label.startswith("使用「火攻」") and "seat-2" in option.label:
                    selected = True
                    return pick(option.handle)
            raise AssertionError(f"Fire Attack action missing from {labels}")
        for option in view.options:
            if option.label == "结束出牌":
                return pick(option.handle)
        raise AssertionError(f"EndPlay missing from {labels}")

    runtime, _basic, _recorder, ids = _runtime(
        {1: (FIRE_ATTACK, PEACH), 2: (PEACH,)},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(chooser), P2: ScriptedPolicy(chooser)},
    )
    state = runtime.state
    target_card = ids[2][0]
    matching = next(
        card.id
        for card in (state.cards[item] for item in state.cards_in(ZoneRef(ZoneKind.DECK)))
        if card.suit == state.cards[target_card].suit
    )
    state.move_cards((matching,), ZoneRef(ZoneKind.HAND, P1))
    runtime.scheduler = TurnScheduler(
        PRODUCTION_PHASES, (P1, P2), lambda player: state.players[player].alive
    )

    result = drive(runtime, run_game(runtime, max_phases=3))

    assert result.stop_reason == "max_phases"
    assert result.phases_played == 3 and result.actions_taken == 1
    assert selected and play_labels[1][0] == "结束出牌"
    assert state.players[P2].health == 3
    assert state.invariant_violations() == []


def test_harvest_action_proposes_all_living_targets_and_settles_through_use_card() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (HARVEST,), 2: (PEACH,)}, seats=(1, 2))
    state = runtime.state
    harvest = ids[1][0]
    peach = ids[2][0]
    initial_deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    enter_play(runtime, 1, 1)

    actions = tuple(generate_play_actions(rules, P1).iter_actions())
    request = UseCardRequest(
        user=P1,
        name=HARVEST,
        materials=(harvest,),
        targets=(P1, P2),
        reason="standard_military.tricks/use-Harvest",
    )
    assert actions == (EndPlay(P1), request)
    label = describe_play_action(rules, request)
    assert label.startswith("使用「五谷丰登」") and "seat-1" in label and "seat-2" in label

    execution = drive(runtime, use_card(rules, request))
    outcome = execution.outcome
    assert isinstance(outcome, HarvestUseOutcome)
    assert outcome.status is TrickUseStatus.HARVESTED
    assert outcome.targets == (P1, P2)
    assert outcome.revealed == initial_deck[:2]
    assert [result.chosen for result in outcome.results] == list(initial_deck[:2])
    assert outcome.committed == execution.committed and outcome.use == execution.use
    assert state.hand(P1) == (initial_deck[0],)
    assert state.hand(P2) == (peach, initial_deck[1])
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (harvest,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_harvest_plan_rejects_wrong_targets_and_operation_then_draws_on_short_deck() -> None:
    runtime, rules, recorder, ids = _runtime({1: (HARVEST,), 2: (PEACH,)}, seats=(1, 2))
    state = runtime.state
    harvest = ids[1][0]
    enter_play(runtime, 1, 1)
    valid = UseCardRequest(
        user=P1,
        name=HARVEST,
        materials=(harvest,),
        targets=(P1, P2),
        reason="standard_military.tricks/use-Harvest",
    )
    before = state.snapshot()
    records_before = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match="targets must be every living player"):
        drive(
            runtime,
            use_card(
                rules,
                UseCardRequest(
                    user=P1,
                    name=HARVEST,
                    materials=(harvest,),
                    targets=(P1,),
                    reason="standard_military.tricks/use-Harvest",
                ),
            ),
        )
    with pytest.raises(BasicRuleViolation, match="requires the USE operation"):
        drive(
            runtime,
            use_card(
                rules,
                UseCardRequest(
                    user=P1,
                    name=HARVEST,
                    materials=(harvest,),
                    targets=(P1, P2),
                    operation=CardOperation.PLAY,
                    reason="standard_military.tricks/use-Harvest",
                ),
            ),
        )
    assert state.snapshot() == before and len(recorder.records) == records_before

    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    state.move_cards(deck[1:], ZoneRef(ZoneKind.HAND, P2))
    assert tuple(generate_play_actions(rules, P1).iter_actions()) == (EndPlay(P1), valid)
    remaining_deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    outcome = drive(runtime, use_card(rules, valid))
    assert outcome == GameDraw(
        reason="draw_piles_insufficient",
        requested_cards=2,
        available_cards=1,
        purpose="standard_military.tricks/Harvest reveals top cards",
    )
    assert runtime.terminal == outcome
    assert state.hand(P1) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (harvest,)
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == remaining_deck
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()


def test_run_game_can_select_harvest_action_and_finish_play_phase() -> None:
    selected = False
    play_labels: list[tuple[str, ...]] = []
    harvest_decisions: list[PlayerId] = []

    def chooser(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        nonlocal selected
        assert observation.observer == request.context.player
        reason = request.context.reason
        if reason == "standard_military.tricks/harvest":
            harvest_decisions.append(request.context.player)
            return pick(view.options[0].handle)
        assert reason == PLAY_ACTION_REASON
        labels = tuple(option.label for option in view.options)
        play_labels.append(labels)
        if not selected:
            for option in view.options:
                if option.label.startswith("使用「五谷丰登」") and "seat-2" in option.label:
                    selected = True
                    return pick(option.handle)
            raise AssertionError(f"Harvest action missing from {labels}")
        for option in view.options:
            if option.label == "结束出牌":
                return pick(option.handle)
        raise AssertionError(f"EndPlay missing from {labels}")

    runtime, _basic, _recorder, _ids = _runtime(
        {1: (HARVEST,), 2: (PEACH,)},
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
    assert selected and play_labels[1][0] == "结束出牌"
    assert harvest_decisions == [P1, P2]
    assert len(state.hand(P1)) == 3 and len(state.hand(P2)) == 2
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_iron_chain_action_proposes_single_and_ordered_pairs_and_settles_through_use_card() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (IRON_CHAIN,), 2: (PEACH,)}, seats=(1, 2))
    state = runtime.state
    chain = ids[1][0]
    enter_play(runtime, 1, 1)

    actions = tuple(generate_play_actions(rules, P1).iter_actions())
    expected_targets = [(P1,), (P2,), (P1, P2)]
    assert actions[0] == EndPlay(P1)
    assert len(actions) == 1 + len(expected_targets) + 1
    chain_requests = actions[1:4]
    assert all(isinstance(action, UseCardRequest) for action in chain_requests)
    requests = [action for action in chain_requests if isinstance(action, UseCardRequest)]
    assert [request.targets for request in requests] == expected_targets
    assert all(request.name == IRON_CHAIN and request.materials == (chain,) for request in requests)
    assert actions[4] == RecastRequest(
        user=P1,
        name=IRON_CHAIN,
        card=chain,
        reason="standard_military.tricks/recast-Iron-Chain",
    )
    pair_request = requests[2]
    assert "seat-1" in describe_play_action(rules, pair_request)
    assert "seat-2" in describe_play_action(rules, pair_request)

    execution = drive(runtime, use_card(rules, pair_request))
    outcome = execution.outcome
    assert isinstance(outcome, IronChainUseOutcome)
    assert outcome.status is TrickUseStatus.RESOLVED
    assert outcome.targets == (P1, P2)
    assert [
        (result.target, result.canceled, result.chained_before, result.chained_after)
        for result in outcome.results
    ] == [(P1, False, False, True), (P2, False, False, True)]
    assert outcome.committed == execution.committed and outcome.use == execution.use
    assert is_chained(state, P1) and is_chained(state, P2)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (chain,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_iron_chain_plan_rejects_invalid_targets_and_operations_before_commit() -> None:
    runtime, rules, recorder, ids = _runtime({1: (IRON_CHAIN,), 2: (), 3: ()}, seats=(1, 2, 3))
    state = runtime.state
    chain = ids[1][0]
    enter_play(runtime, 1, 1)
    state.players[P3].alive = False
    before = state.snapshot()
    records_before = len(recorder.records)

    cases = (
        ((), "one or two distinct living players"),
        ((P1, P2, P3), "one or two distinct living players"),
        ((P1, P1), "one or two distinct living players"),
        ((P3,), "one or two distinct living players"),
    )
    for targets, message in cases:
        with pytest.raises(BasicRuleViolation, match=message):
            drive(
                runtime,
                use_card(
                    rules,
                    UseCardRequest(
                        user=P1,
                        name=IRON_CHAIN,
                        materials=(chain,),
                        targets=targets,
                        reason="standard_military.tricks/use-Iron-Chain",
                    ),
                ),
            )
    with pytest.raises(BasicRuleViolation, match="requires the USE operation"):
        drive(
            runtime,
            use_card(
                rules,
                UseCardRequest(
                    user=P1,
                    name=IRON_CHAIN,
                    materials=(chain,),
                    targets=(P1,),
                    operation=CardOperation.PLAY,
                    reason="standard_military.tricks/use-Iron-Chain",
                ),
            ),
        )
    assert state.snapshot() == before and len(recorder.records) == records_before
    assert state.hand(P1) == (chain,)


def test_run_game_can_select_iron_chain_action_and_finish_play_phase() -> None:
    selected = False
    play_labels: list[tuple[str, ...]] = []
    chain_choices: list[PlayerId] = []

    def chooser(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        nonlocal selected
        assert observation.observer == request.context.player
        reason = request.context.reason
        if reason == "standard_military.tricks/iron_chain_choice":
            chain_choices.append(request.context.player)
            return pick(view.options[0].handle)
        assert reason == PLAY_ACTION_REASON
        labels = tuple(option.label for option in view.options)
        play_labels.append(labels)
        if not selected:
            for option in view.options:
                if option.label.startswith("使用「铁索连环」") and "seat-1、seat-2" in option.label:
                    selected = True
                    return pick(option.handle)
            raise AssertionError(f"Iron Chain action missing from {labels}")
        for option in view.options:
            if option.label == "结束出牌":
                return pick(option.handle)
        raise AssertionError(f"EndPlay missing from {labels}")

    runtime, _basic, _recorder, _ids = _runtime(
        {1: (IRON_CHAIN,), 2: ()},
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
    assert selected and play_labels[1][0] == "结束出牌"
    assert chain_choices == [P1, P2]
    assert is_chained(state, P1) and is_chained(state, P2)
    assert state.invariant_violations() == []


def test_borrow_sword_actions_select_target_and_victim_and_settle_through_use_card() -> None:
    runtime, rules, _recorder, ids = _runtime(
        {1: (BORROW_SWORD,), 2: (SLASH,), 3: (EVADE,)}, seats=(1, 2, 3)
    )
    state = runtime.state
    borrow = ids[1][0]
    slash = ids[2][0]
    evade = ids[3][0]
    weapon = _equip(state, P2, "诸葛连弩")
    enter_play(runtime, 1, 1)

    actions = tuple(generate_play_actions(rules, P1).iter_actions())
    expected = (
        EndPlay(P1),
        UseCardRequest(
            user=P1,
            name=BORROW_SWORD,
            materials=(borrow,),
            targets=(P2,),
            selections=(P1,),
            reason="standard_military.tricks/use-Borrow-Sword",
        ),
        UseCardRequest(
            user=P1,
            name=BORROW_SWORD,
            materials=(borrow,),
            targets=(P2,),
            selections=(P3,),
            reason="standard_military.tricks/use-Borrow-Sword",
        ),
    )
    assert actions == expected
    victim_request = actions[2]
    assert isinstance(victim_request, UseCardRequest)
    label = describe_play_action(rules, victim_request)
    assert "seat-2" in label and "选择：seat-3" in label
    assert describe_play_action(rules, actions[1]) != label

    execution = drive(runtime, use_card(rules, victim_request))
    outcome = execution.outcome
    assert isinstance(outcome, BorrowSwordUseOutcome)
    assert outcome.status is TrickUseStatus.RESOLVED
    assert outcome.user == P1 and outcome.targets == (P2,) and outcome.victim == P3
    assert outcome.use.targets == (P2,)
    assert outcome.committed == execution.committed and outcome.use == execution.use
    assert outcome.weapon is None and outcome.slash is not None
    assert outcome.slash.attacker == P2 and outcome.slash.victim == P3
    assert outcome.slash.evaded and outcome.slash.damage is None
    assert state.players[P3].health == 4
    assert state.hand(P1) == () and state.hand(P2) == () and state.hand(P3) == ()
    discard = state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert set(discard) == {borrow, slash, evade}
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == (weapon,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_borrow_sword_plan_rejects_invalid_target_victim_range_and_operation() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (BORROW_SWORD,), 2: (), 3: (), 4: ()}, seats=(1, 2, 3, 4)
    )
    state = runtime.state
    borrow = ids[1][0]
    _equip(state, P2, "诸葛连弩")
    enter_play(runtime, 1, 1)
    before = state.snapshot()
    records_before = len(recorder.records)

    cases = (
        (
            UseCardRequest(
                user=P1,
                name=BORROW_SWORD,
                materials=(borrow,),
                targets=(P2,),
                reason="standard_military.tricks/use-Borrow-Sword",
            ),
            "select exactly one victim",
        ),
        (
            UseCardRequest(
                user=P1,
                name=BORROW_SWORD,
                materials=(borrow,),
                targets=(P1,),
                selections=(P2,),
                reason="standard_military.tricks/use-Borrow-Sword",
            ),
            "another living player",
        ),
        (
            UseCardRequest(
                user=P1,
                name=BORROW_SWORD,
                materials=(borrow,),
                targets=(P3,),
                selections=(P2,),
                reason="standard_military.tricks/use-Borrow-Sword",
            ),
            "equipped supported weapon",
        ),
        (
            UseCardRequest(
                user=P1,
                name=BORROW_SWORD,
                materials=(borrow,),
                targets=(P2,),
                selections=(P2,),
                reason="standard_military.tricks/use-Borrow-Sword",
            ),
            "victim must be another living player",
        ),
        (
            UseCardRequest(
                user=P1,
                name=BORROW_SWORD,
                materials=(borrow,),
                targets=(P2,),
                selections=(P4,),
                reason="standard_military.tricks/use-Borrow-Sword",
            ),
            "within the target's attack range",
        ),
        (
            UseCardRequest(
                user=P1,
                name=BORROW_SWORD,
                materials=(borrow,),
                targets=(P2,),
                selections=(P3,),
                operation=CardOperation.PLAY,
                reason="standard_military.tricks/use-Borrow-Sword",
            ),
            "requires the USE operation",
        ),
    )
    for request, message in cases:
        with pytest.raises(BasicRuleViolation, match=message):
            drive(runtime, use_card(rules, request))
    assert state.snapshot() == before and len(recorder.records) == records_before
    assert state.hand(P1) == (borrow,)


def test_run_game_can_select_borrow_sword_action_and_finish_play_phase() -> None:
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
                if (
                    option.label.startswith("使用「借刀杀人」")
                    and "seat-2" in option.label
                    and "选择：seat-3" in option.label
                ):
                    selected = True
                    return pick(option.handle)
            raise AssertionError(f"Borrow Sword action missing from {labels}")
        for option in view.options:
            if option.label == "结束出牌":
                return pick(option.handle)
        raise AssertionError(f"EndPlay missing from {labels}")

    runtime, _basic, _recorder, _ids = _runtime(
        {1: (BORROW_SWORD,), 2: (), 3: ()},
        seats=(1, 2, 3),
        policies={P1: ScriptedPolicy(chooser), P2: ScriptedPolicy(chooser)},
    )
    state = runtime.state
    weapon = _equip(state, P2, "诸葛连弩")
    runtime.scheduler = TurnScheduler(
        PRODUCTION_PHASES, (P1, P2, P3), lambda player: state.players[player].alive
    )

    result = drive(runtime, run_game(runtime, max_phases=3))

    assert result.stop_reason == "max_phases"
    assert result.phases_played == 3 and result.actions_taken == 1
    assert selected and play_labels[1][0] == "结束出牌"
    assert weapon in state.hand(P1)
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_iron_chain_recast_action_is_offered_and_executes_without_card_use() -> None:
    runtime, rules, recorder, ids = _runtime({1: (IRON_CHAIN,), 2: (PEACH,)}, seats=(1, 2))
    state = runtime.state
    chain = ids[1][0]
    initial_deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    enter_play(runtime, 1, 1)

    actions = tuple(generate_play_actions(rules, P1).iter_actions())
    assert isinstance(actions[-1], RecastRequest)
    recast = actions[-1]
    assert recast == RecastRequest(
        user=P1,
        name=IRON_CHAIN,
        card=chain,
        reason="standard_military.tricks/recast-Iron-Chain",
    )
    assert describe_play_action(rules, recast).startswith("重铸「铁索连环」")

    execution = drive(runtime, recast_card(rules, recast))
    outcome = execution.outcome
    assert execution.card == chain
    assert isinstance(outcome, RecastOutcome)
    assert outcome.user == P1 and outcome.card == chain
    assert outcome.drawn == initial_deck[:1]
    assert state.hand(P1) == (initial_deck[0],)
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == initial_deck[1:]
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (chain,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    assert "card_committed" not in [event.timing for event in events]
    assert state.invariant_violations() == []


def test_iron_chain_recast_is_offered_and_recycles_empty_deck_from_discard() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (IRON_CHAIN,), 2: ()}, seats=(1, 2))
    state = runtime.state
    chain = ids[1][0]
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    state.move_cards(deck, ZoneRef(ZoneKind.DISCARD))
    enter_play(runtime, 1, 1)

    actions = tuple(generate_play_actions(rules, P1).iter_actions())
    assert any(isinstance(action, RecastRequest) for action in actions)
    request = RecastRequest(
        user=P1,
        name=IRON_CHAIN,
        card=chain,
        reason="standard_military.tricks/recast-Iron-Chain",
    )
    execution = drive(runtime, recast_card(rules, request))
    assert execution.card == chain
    assert len(execution.outcome.drawn) == 1
    assert state.hand(P1) == execution.outcome.drawn
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_run_game_can_select_iron_chain_recast_action_and_finish_play_phase() -> None:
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
                if option.label.startswith("重铸「铁索连环」"):
                    selected = True
                    return pick(option.handle)
            raise AssertionError(f"Iron Chain recast action missing from {labels}")
        for option in view.options:
            if option.label == "结束出牌":
                return pick(option.handle)
        raise AssertionError(f"EndPlay missing from {labels}")

    runtime, _basic, _recorder, ids = _runtime(
        {1: (IRON_CHAIN,), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(chooser), P2: ScriptedPolicy(chooser)},
    )
    state = runtime.state
    chain = ids[1][0]
    runtime.scheduler = TurnScheduler(
        PRODUCTION_PHASES, (P1, P2), lambda player: state.players[player].alive
    )

    result = drive(runtime, run_game(runtime, max_phases=3))

    assert result.stop_reason == "max_phases"
    assert result.phases_played == 3 and result.actions_taken == 1
    assert selected and play_labels[1][0] == "结束出牌"
    assert chain in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert len(state.hand(P1)) == 3
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []
