"""Production skip-phase delayed tricks, judge phase and phase-skip events."""

from __future__ import annotations

from typing import Any

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.events import GameEvent, TriggerInvocation, TriggerSource
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import CardOperation, DamageNature
from sgs.rules.standard_military.actions import (
    EndPlay,
    describe_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.basic import PEACH, SLASH, BasicRuleViolation
from sgs.rules.standard_military.delayed import (
    DELAYED_TRICK_CARD_RULE,
    INDULGENCE,
    LIGHTNING,
    SUPPLY_SHORTAGE,
    DelayedTrickUseOutcome,
    DelayedTrickUseStatus,
)
from sgs.rules.standard_military.loop import (
    PHASE_END_EVENT,
    PHASE_SKIPPED_EVENT,
    PHASE_START_EVENT,
    PLAY_ACTION_REASON,
    run_game,
)
from sgs.rules.standard_military.phases import (
    DISCARD_PHASE,
    DRAW_PHASE,
    END_PHASE,
    JUDGE_PHASE,
    PLAY_PHASE,
    PREPARE_PHASE,
    TURN_PHASES,
    TurnPhaseRules,
)
from sgs.rules.standard_military.play import CHAIN_KEY, CHAIN_NAMESPACE
from sgs.rules.standard_military.tricks import NULLIFY, TrickCardRules, TrickRuleViolation
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2, P3, P4 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4)


def _deck_card(state: GameState, name: str, *, player: PlayerId | None = None) -> CardId:
    source = ZoneRef(ZoneKind.DECK) if player is None else ZoneRef(ZoneKind.HAND, player)
    return next(card for card in state.cards_in(source) if state.cards[card].name == name)


def _put_judge(state: GameState, player: PlayerId, card: CardId) -> None:
    state.move_cards((card,), ZoneRef(ZoneKind.JUDGE, player))


def _set_top(state: GameState, *cards: CardId) -> None:
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    assert all(card in deck for card in cards)
    state.move_cards(cards, ZoneRef(ZoneKind.DISCARD))
    state.move_cards(cards, ZoneRef(ZoneKind.DECK), placement="top")


def _top_with_suit(state: GameState, suit: str) -> CardId:
    return next(
        card for card in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[card].suit == suit
    )


def _top_matching(state: GameState, predicate: Any) -> CardId:
    return next(
        card for card in state.cards_in(ZoneRef(ZoneKind.DECK)) if predicate(state.cards[card])
    )


def _top_lightning_success(state: GameState) -> CardId:
    return _top_matching(state, lambda card: card.suit == "spade" and 2 <= card.rank <= 9)


def _top_lightning_failure(state: GameState) -> CardId:
    return _top_matching(state, lambda card: card.suit == "spade" and not 2 <= card.rank <= 9)


def _enter_judge(
    runtime: Any,
    player: PlayerId = P1,
    *,
    order: tuple[PlayerId, ...] = (P1, P2),
) -> tuple[TurnScheduler, TurnPhaseRules]:
    state = runtime.state
    scheduler = TurnScheduler(TURN_PHASES, order, lambda who: state.players[who].alive)
    runtime.scheduler = scheduler
    prepare = scheduler.next_phase()
    assert prepare is not None and prepare.phase == PREPARE_PHASE
    job = scheduler.next_phase()
    assert job is not None and job.phase == JUDGE_PHASE and job.player == player
    runtime.set_phase_context(job.turn_id, job.player, job.phase)
    return scheduler, TurnPhaseRules(runtime)


def _loan_policy(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
    assert observation.observer == request.context.player
    reason = request.context.reason
    if reason == PLAY_ACTION_REASON:
        for option in view.options:
            if option.label == "结束出牌":
                return pick(option.handle)
        raise AssertionError("EndPlay missing")
    if reason == "standard_military.phases/discard_choice":
        assert view.kind == "subset"
        return Selection(
            "list",
            items=tuple(pick(option.handle) for option in view.options[: view.minimum]),
        )
    if reason in ("standard_military.basic/dying_rescue", "standard_military.basic/evade"):
        return Selection("none")
    raise AssertionError(f"unexpected decision {reason}")


def _decline(_observation: Observation, _request: DecisionRequest, _view: ChoiceView) -> Selection:
    return Selection("none")


def _nullify_in_judge_only(
    observation: Observation, request: DecisionRequest, view: ChoiceView
) -> Selection:
    assert request.context.reason == "standard_military.tricks/nullify"
    assert view.kind == "optional" and len(view.children) == 1
    inner = view.children[0]
    if observation.phase != JUDGE_PHASE:
        return Selection("none")
    return Selection("some", items=(pick(inner.options[0].handle),))


def _reject(runtime: Any, rules: Any, recorder: Any, request: UseCardRequest, pattern: str) -> None:
    state = runtime.state
    before = state.snapshot()
    count = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match=pattern):
        drive(runtime, use_card(rules, request))
    assert state.snapshot() == before and len(recorder.records) == count


def test_indulgence_action_space_offers_other_living_targets_and_places_in_judge_zone() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (INDULGENCE,), 2: (PEACH,), 3: ()}, seats=(1, 2, 3)
    )
    state = runtime.state
    card = ids[1][0]
    enter_play(runtime, 1, 1)

    space = generate_play_actions(rules, P1)
    to_p2 = UseCardRequest(
        user=P1,
        name=INDULGENCE,
        materials=(card,),
        targets=(P2,),
        reason="standard_military.delayed/use-Indulgence",
    )
    to_p3 = UseCardRequest(
        user=P1,
        name=INDULGENCE,
        materials=(card,),
        targets=(P3,),
        reason="standard_military.delayed/use-Indulgence",
    )
    assert tuple(space.iter_actions()) == (EndPlay(P1), to_p2, to_p3)
    assert describe_play_action(rules, to_p2).startswith("使用「乐不思蜀」")
    assert "seat-2" in describe_play_action(rules, to_p2)
    assert "seat-3" in describe_play_action(rules, to_p3)

    execution = drive(runtime, use_card(rules, to_p2))
    outcome = execution.outcome
    assert isinstance(outcome, DelayedTrickUseOutcome)
    assert outcome.status is DelayedTrickUseStatus.PLACED and outcome.placed
    assert (outcome.user, outcome.target, outcome.card) == (P1, P2, card)
    assert outcome.committed == execution.committed
    assert outcome.use == execution.use
    assert outcome.effects == execution.effects == ()
    assert outcome.nullifications == ()
    assert state.hand(P1) == () and state.hand(P2) == (ids[2][0],)
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P2)) == (card,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    rules.table.validate()
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    assert not any(event.timing in ("judgment", "delayed_trick.resolved") for event in events)
    assert any(
        event.timing == "cards_moved" and event.payload["reason"].endswith("placed in judge zone")
        for event in events
    )
    assert state.invariant_violations() == []


def test_supply_shortage_action_space_filters_distance_one_and_places_in_judge_zone() -> None:
    runtime, rules, _recorder, ids = _runtime(
        {1: (SUPPLY_SHORTAGE,), 2: (), 3: (), 4: ()}, seats=(1, 2, 3, 4)
    )
    state = runtime.state
    card = ids[1][0]
    enter_play(runtime, 1, 1)

    space = generate_play_actions(rules, P1)
    actions = tuple(space.iter_actions())
    assert len(actions) == 3 and actions[0] == EndPlay(P1)
    requests = [action for action in actions[1:] if isinstance(action, UseCardRequest)]
    assert [request.targets for request in requests] == [(P2,), (P4,)]
    assert all(
        request.name == SUPPLY_SHORTAGE and request.materials == (card,) for request in requests
    )
    assert "seat-2" in describe_play_action(rules, requests[0])

    execution = drive(runtime, use_card(rules, requests[0]))
    outcome = execution.outcome
    assert isinstance(outcome, DelayedTrickUseOutcome) and outcome.placed
    assert (outcome.user, outcome.target) == (P1, P2)
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P2)) == (card,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_delayed_trick_plan_rejects_invalid_requests_before_any_change() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (INDULGENCE, SUPPLY_SHORTAGE), 2: (), 3: ()}, seats=(1, 2, 3, 4)
    )
    state = runtime.state
    indulgence, supply = ids[1]
    enter_play(runtime, 1, 1)

    _reject(
        runtime,
        rules,
        recorder,
        UseCardRequest(P1, INDULGENCE, (P1,), (indulgence,), reason="test/self"),
        "another living player",
    )
    _reject(
        runtime,
        rules,
        recorder,
        UseCardRequest(P1, SUPPLY_SHORTAGE, (P3,), (supply,), reason="test/distance"),
        "distance one in this slice",
    )
    _reject(
        runtime,
        rules,
        recorder,
        UseCardRequest(P1, INDULGENCE, (), (indulgence,), reason="test/no-target"),
        "exactly one other living player",
    )
    _reject(
        runtime,
        rules,
        recorder,
        UseCardRequest(P1, INDULGENCE, (P2, P3), (indulgence,), reason="test/two-targets"),
        "exactly one other living player",
    )
    _reject(
        runtime,
        rules,
        recorder,
        UseCardRequest(P1, INDULGENCE, (P2,), (), reason="test/no-material"),
        "exactly one physical material",
    )
    _reject(
        runtime,
        rules,
        recorder,
        UseCardRequest(P1, INDULGENCE, (P2,), (indulgence, supply), reason="test/two-material"),
        "exactly one physical material",
    )
    _reject(
        runtime,
        rules,
        recorder,
        UseCardRequest(
            P1,
            INDULGENCE,
            (P2,),
            (indulgence,),
            operation=CardOperation.PLAY,
            reason="test/play-operation",
        ),
        "requires the USE operation",
    )
    _reject(
        runtime,
        rules,
        recorder,
        UseCardRequest(
            P1,
            INDULGENCE,
            (P2,),
            (indulgence,),
            selections=(P3,),
            reason="test/selections",
        ),
        "does not accept extra selections",
    )
    _reject(
        runtime,
        rules,
        recorder,
        UseCardRequest(P1, SUPPLY_SHORTAGE, (P2,), (indulgence,), reason="test/wrong-face"),
        "does not accept the physical card face",
    )
    # Duplicate delayed trick name in a judge zone is illegal.
    second_indulgence = _deck_card(state, INDULGENCE)
    _put_judge(state, P2, second_indulgence)
    _reject(
        runtime,
        rules,
        recorder,
        UseCardRequest(P1, INDULGENCE, (P2,), (indulgence,), reason="test/duplicate"),
        "already has 乐不思蜀",
    )
    # Table validation accepts distinct supported delayed tricks and rejects
    # unsupported, duplicate or removed cards.
    rules.table.validate()
    supply_copy = _deck_card(state, SUPPLY_SHORTAGE)
    _put_judge(state, P2, supply_copy)
    rules.table.validate()
    third = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == INDULGENCE
    )
    _put_judge(state, P2, third)
    with pytest.raises(BasicRuleViolation, match="two copies of the same delayed trick"):
        rules.table.validate()
    state.move_cards((third,), ZoneRef(ZoneKind.DECK))
    state.move_cards((second_indulgence, supply_copy), ZoneRef(ZoneKind.DECK))
    slash = _deck_card(state, SLASH)
    _put_judge(state, P2, slash)
    with pytest.raises(BasicRuleViolation, match="judgment-area"):
        rules.table.validate()
    state.move_cards((slash,), ZoneRef(ZoneKind.REMOVED, P2))
    with pytest.raises(BasicRuleViolation, match="removed-zone"):
        rules.table.validate()
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P2)) == ()


def test_delayed_trick_plan_requires_entered_play_phase() -> None:
    runtime, rules, recorder, ids = _runtime({1: (INDULGENCE,), 2: ()}, seats=(1, 2))
    card = ids[1][0]
    request = UseCardRequest(P1, INDULGENCE, (P2,), (card,), reason="test/no-phase")
    before = runtime.state.snapshot()
    count = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match="requires an entered play phase"):
        drive(runtime, use_card(rules, request))
    assert runtime.state.snapshot() == before and len(recorder.records) == count


def test_indulgence_offers_nullification_only_after_leaving_judge_zone() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (INDULGENCE,), 2: (NULLIFY,), 3: ()}, seats=(1, 2, 3)
    )
    state = runtime.state
    indulgence = ids[1][0]
    nullify = ids[2][0]
    enter_play(runtime, 1, 1)

    execution = drive(
        runtime,
        use_card(
            rules,
            UseCardRequest(
                P1,
                INDULGENCE,
                (P2,),
                (indulgence,),
                reason="standard_military.delayed/use-Indulgence",
            ),
        ),
    )
    outcome = execution.outcome
    assert isinstance(outcome, DelayedTrickUseOutcome)
    assert outcome.status is DelayedTrickUseStatus.PLACED and outcome.destination == P2
    assert outcome.effects == outcome.nullifications == ()
    assert not any(isinstance(record, DecisionRecord) for record in recorder.records)
    assert state.hand(P2) == (nullify,)
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P2)) == (indulgence,)
    _scheduler, phase_rules = _enter_judge(runtime, P2, order=(P2, P1, P3))
    [resolution] = drive(runtime, phase_rules.resolve_judge_phase(P2)).resolutions
    assert resolution.nullified and resolution.judgment is None
    [used] = resolution.nullifications
    assert used.user == P2 and used.card == nullify and used.effective
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P2)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (nullify, indulgence)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_indulgence_judge_phase_non_heart_skips_play_and_heart_does_not() -> None:
    runtime, _rules, recorder, _ids = _runtime({1: (), 2: ()}, seats=(1, 2))
    state = runtime.state
    indulgence = _deck_card(state, INDULGENCE)
    _put_judge(state, P1, indulgence)
    judgment = _top_with_suit(state, "spade")
    _set_top(state, judgment)
    scheduler, phase_rules = _enter_judge(runtime)

    outcome = drive(runtime, phase_rules.resolve_judge_phase(P1))

    assert outcome.player == P1 and outcome.judged == (indulgence,)
    assert len(outcome.resolutions) == 1
    resolution = outcome.resolutions[0]
    assert (resolution.card, resolution.name, resolution.player) == (
        indulgence,
        INDULGENCE,
        P1,
    )
    assert (resolution.judgment, resolution.judgment_suit, resolution.judgment_rank) == (
        judgment,
        "spade",
        state.cards[judgment].rank,
    )
    assert resolution.skipped and resolution.skipped_phase == PLAY_PHASE
    assert resolution.skipped_phase_id is not None
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (judgment, indulgence)
    assert state.hand(P1) == () and state.current_phase == JUDGE_PHASE
    assert scheduler.skipped == []

    draw = scheduler.next_phase()
    assert draw is not None and draw.phase == DRAW_PHASE
    discard = scheduler.next_phase()
    assert discard is not None and discard.phase == DISCARD_PHASE
    assert len(scheduler.skipped) == 1
    skipped = scheduler.skipped[0]
    assert (skipped.player, skipped.phase) == (P1, PLAY_PHASE)
    assert skipped.phase_id == resolution.skipped_phase_id
    assert INDULGENCE in skipped.reason

    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    judgment_events = [event for event in events if event.timing == "judgment"]
    assert len(judgment_events) == 1
    assert judgment_events[0].actor == P1
    assert judgment_events[0].payload["reason"] == "【乐不思蜀】判定"
    assert judgment_events[0].payload["suit"] == "spade"
    resolved = [event for event in events if event.timing == "delayed_trick.resolved"]
    assert len(resolved) == 1
    assert resolved[0].source_card == indulgence
    assert resolved[0].payload == {
        "player": int(P1),
        "user": None,
        "placement_use": None,
        "card_effect": 1,
        "card": int(indulgence),
        "name": INDULGENCE,
        "judgment": int(judgment),
        "judgment_suit": "spade",
        "judgment_rank": state.cards[judgment].rank,
        "skipped": True,
        "skipped_phase": PLAY_PHASE,
        "skipped_phase_id": resolution.skipped_phase_id,
        "damage_dealt": None,
        "moved_to": None,
        "nullified": False,
        "nullifications": [],
    }
    assert state.invariant_violations() == []

    runtime2, _rules2, _recorder2, _ids2 = _runtime({1: (), 2: ()}, seats=(1, 2))
    state2 = runtime2.state
    indulgence2 = _deck_card(state2, INDULGENCE)
    _put_judge(state2, P1, indulgence2)
    heart = _top_with_suit(state2, "heart")
    _set_top(state2, heart)
    scheduler2, phase_rules2 = _enter_judge(runtime2)
    outcome2 = drive(runtime2, phase_rules2.resolve_judge_phase(P1))
    resolution2 = outcome2.resolutions[0]
    assert not resolution2.skipped and resolution2.skipped_phase is None
    assert resolution2.skipped_phase_id is None
    next_draw = scheduler2.next_phase()
    next_play = scheduler2.next_phase()
    assert next_draw is not None and next_draw.phase == DRAW_PHASE
    assert next_play is not None and next_play.phase == PLAY_PHASE
    assert scheduler2.skipped == []


@pytest.mark.parametrize(("suit", "skips"), [("spade", True), ("club", False)])
def test_supply_shortage_judgment_skips_draw_only_when_not_club(suit: str, skips: bool) -> None:
    runtime, _rules, recorder, _ids = _runtime({1: (), 2: ()}, seats=(1, 2))
    state = runtime.state
    supply = _deck_card(state, SUPPLY_SHORTAGE)
    _put_judge(state, P1, supply)
    judgment = _top_with_suit(state, suit)
    _set_top(state, judgment)
    scheduler, phase_rules = _enter_judge(runtime)

    outcome = drive(runtime, phase_rules.resolve_judge_phase(P1))

    resolution = outcome.resolutions[0]
    assert outcome.judged == (supply,)
    assert (resolution.judgment, resolution.judgment_suit) == (judgment, suit)
    assert resolution.skipped is skips
    assert resolution.skipped_phase == (DRAW_PHASE if skips else None)
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (judgment, supply)
    next_job = scheduler.next_phase()
    assert next_job is not None
    if skips:
        assert next_job.phase == PLAY_PHASE
        assert [(item.phase, item.player) for item in scheduler.skipped] == [(DRAW_PHASE, P1)]
    else:
        assert next_job.phase == DRAW_PHASE
        assert scheduler.skipped == []
    resolved = [
        event
        for event in (record for record in recorder.records if isinstance(record, EventRecord))
        if event.timing == "delayed_trick.resolved"
    ]
    assert resolved[0].payload["skipped"] is skips
    assert resolved[0].payload["skipped_phase"] == (DRAW_PHASE if skips else None)


def test_multiple_delayed_tricks_judge_in_reverse_placement_order() -> None:
    runtime, _rules, recorder, _ids = _runtime({1: (), 2: ()}, seats=(1, 2))
    state = runtime.state
    indulgence = _deck_card(state, INDULGENCE)
    supply = _deck_card(state, SUPPLY_SHORTAGE)
    _put_judge(state, P1, indulgence)
    _put_judge(state, P1, supply)
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    first_judgment = next(card for card in deck if state.cards[card].suit == "spade")
    second_judgment = next(
        card for card in deck if card != first_judgment and state.cards[card].suit == "spade"
    )
    _set_top(state, first_judgment, second_judgment)
    scheduler, phase_rules = _enter_judge(runtime)

    outcome = drive(runtime, phase_rules.resolve_judge_phase(P1))

    assert outcome.judged == (supply, indulgence)
    assert [item.name for item in outcome.resolutions] == [SUPPLY_SHORTAGE, INDULGENCE]
    assert [item.judgment for item in outcome.resolutions] == [
        first_judgment,
        second_judgment,
    ]
    assert [item.skipped_phase for item in outcome.resolutions] == [
        DRAW_PHASE,
        PLAY_PHASE,
    ]
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        first_judgment,
        supply,
        second_judgment,
        indulgence,
    )
    next_job = scheduler.next_phase()
    assert next_job is not None and next_job.phase == DISCARD_PHASE
    assert [(item.phase, item.player) for item in scheduler.skipped] == [
        (DRAW_PHASE, P1),
        (PLAY_PHASE, P1),
    ]
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    assert [event.source_card for event in events if event.timing == "delayed_trick.resolved"] == [
        supply,
        indulgence,
    ]
    assert state.invariant_violations() == []


class _RemoveNextDelayedOnJudgment(TriggerSource):
    def __init__(self, card: CardId) -> None:
        self.card = card
        self.removed = False

    async def remove(
        self,
        runtime: GameRuntime,
        event: GameEvent,
        player: PlayerId,
        instance: int | None,
    ) -> None:
        del event, player, instance
        if not self.removed:
            self.removed = True
            await runtime.move_cards(
                (self.card,),
                ZoneRef(ZoneKind.DISCARD),
                reason="test: nested judgment removes remaining delayed trick",
                actor=None,
            )

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        del state
        if timing != "judgment" or event.targets != (P1,):
            return ()
        return (
            TriggerInvocation(
                skill=SkillId("test.delayed/remove-remaining"),
                player=P1,
                instance=None,
                order=(0, 0, 0),
                handler=self.remove,
                declaration_id="test.delayed/remove-remaining",
            ),
        )


class _AddDelayedOnJudgment(TriggerSource):
    def __init__(self, card: CardId) -> None:
        self.card = card
        self.added = False

    async def add(
        self,
        runtime: GameRuntime,
        event: GameEvent,
        player: PlayerId,
        instance: int | None,
    ) -> None:
        del event, player, instance
        if not self.added:
            self.added = True
            await runtime.move_cards(
                (self.card,),
                ZoneRef(ZoneKind.JUDGE, P1),
                reason="test: nested judgment inserts a new delayed trick",
                actor=None,
            )

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        del state
        if timing != "judgment" or event.targets != (P1,):
            return ()
        return (
            TriggerInvocation(
                skill=SkillId("test.delayed/add-during-judgment"),
                player=P1,
                instance=None,
                order=(0, 0, 0),
                handler=self.add,
                declaration_id="test.delayed/add-during-judgment",
            ),
        )


def test_judge_phase_skips_remaining_delayed_trick_removed_during_earlier_judgment() -> None:
    runtime, _rules, recorder, _ids = _runtime({1: (), 2: ()}, seats=(1, 2))
    state = runtime.state
    indulgence = _deck_card(state, INDULGENCE)
    lightning = _deck_card(state, LIGHTNING)
    _put_judge(state, P1, indulgence)
    _put_judge(state, P1, lightning)
    _set_top(state, _top_lightning_success(state))
    trigger = _RemoveNextDelayedOnJudgment(indulgence)
    runtime.triggers = trigger
    _scheduler, phase_rules = _enter_judge(runtime)

    outcome = drive(runtime, phase_rules.resolve_judge_phase(P1))

    assert trigger.removed
    assert outcome.judged == (lightning,)
    assert [item.name for item in outcome.resolutions] == [LIGHTNING]
    assert state.players[P1].health == 1
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD))[0] == indulgence
    assert lightning in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert [event.timing for event in recorder.records if isinstance(event, EventRecord)].count(
        "judgment"
    ) == 1
    assert state.invariant_violations() == []


def test_delayed_trick_added_during_judge_phase_waits_for_later_turn() -> None:
    runtime, _rules, recorder, _ids = _runtime({1: (), 2: ()}, seats=(1, 2))
    state = runtime.state
    indulgence = _deck_card(state, INDULGENCE)
    supply = _deck_card(state, SUPPLY_SHORTAGE)
    _put_judge(state, P1, indulgence)
    judgment = _top_matching(
        state,
        lambda card: (
            card.id not in {indulgence, supply}
            and card.name not in {INDULGENCE, LIGHTNING, SUPPLY_SHORTAGE}
        ),
    )
    _set_top(state, judgment)
    trigger = _AddDelayedOnJudgment(supply)
    runtime.triggers = trigger
    _scheduler, phase_rules = _enter_judge(runtime)

    outcome = drive(runtime, phase_rules.resolve_judge_phase(P1))

    assert trigger.added
    assert outcome.judged == (indulgence,)
    assert [item.name for item in outcome.resolutions] == [INDULGENCE]
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)) == (supply,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (judgment, indulgence)
    events = [event for event in recorder.records if isinstance(event, EventRecord)]
    assert [event.timing for event in events].count("judgment") == 1
    assert [event.source_card for event in events if event.timing == "delayed_trick.resolved"] == [
        indulgence
    ]
    assert state.invariant_violations() == []


def test_run_game_skips_indulgence_play_phase_and_dispatches_phase_skipped() -> None:
    runtime, _basic, recorder, _ids = _runtime(
        {1: (), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(_loan_policy), P2: ScriptedPolicy(_loan_policy)},
    )
    state = runtime.state
    indulgence = _deck_card(state, INDULGENCE)
    _put_judge(state, P1, indulgence)
    judgment = _top_with_suit(state, "spade")
    _set_top(state, judgment)
    runtime.scheduler = TurnScheduler(
        TURN_PHASES, (P1, P2), lambda player: state.players[player].alive
    )

    result = drive(runtime, run_game(runtime, max_phases=5))

    assert result.stop_reason == "max_phases"
    assert (result.phases_played, result.turns_started, result.actions_taken) == (5, 1, 0)
    assert state.current_player == P1 and state.current_phase == END_PHASE
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)) == ()
    assert len(state.hand(P1)) == 2
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    phase_events = [
        event for event in events if event.timing in (PHASE_START_EVENT, PHASE_END_EVENT)
    ]
    started = [
        event.payload["phase"] for event in phase_events if event.timing == PHASE_START_EVENT
    ]
    ended = [event.payload["phase"] for event in phase_events if event.timing == PHASE_END_EVENT]
    assert started == [PREPARE_PHASE, JUDGE_PHASE, DRAW_PHASE, DISCARD_PHASE, END_PHASE]
    assert ended == [PREPARE_PHASE, JUDGE_PHASE, DRAW_PHASE, DISCARD_PHASE, END_PHASE]
    skipped_events = [event for event in events if event.timing == PHASE_SKIPPED_EVENT]
    assert len(skipped_events) == 1
    skipped = skipped_events[0]
    assert skipped.actor == P1 and skipped.targets == (P1,)
    assert skipped.payload["player"] == int(P1)
    assert skipped.payload["phase"] == PLAY_PHASE
    assert INDULGENCE in skipped.payload["reason"]
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert decisions == []
    assert state.invariant_violations() == []


def test_run_game_skips_supply_shortage_draw_phase_and_still_enters_play() -> None:
    runtime, _basic, recorder, _ids = _runtime(
        {1: (), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(_loan_policy), P2: ScriptedPolicy(_loan_policy)},
    )
    state = runtime.state
    supply = _deck_card(state, SUPPLY_SHORTAGE)
    _put_judge(state, P1, supply)
    judgment = _top_with_suit(state, "spade")
    _set_top(state, judgment)
    runtime.scheduler = TurnScheduler(
        TURN_PHASES, (P1, P2), lambda player: state.players[player].alive
    )

    result = drive(runtime, run_game(runtime, max_phases=5))

    assert result.stop_reason == "max_phases"
    assert (result.phases_played, result.turns_started, result.actions_taken) == (5, 1, 0)
    assert state.current_player == P1 and state.current_phase == END_PHASE
    assert state.hand(P1) == ()
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    skipped_events = [event for event in events if event.timing == PHASE_SKIPPED_EVENT]
    assert len(skipped_events) == 1
    assert skipped_events[0].payload["phase"] == DRAW_PHASE
    started = [event.payload["phase"] for event in events if event.timing == PHASE_START_EVENT]
    assert started == [PREPARE_PHASE, JUDGE_PHASE, PLAY_PHASE, DISCARD_PHASE, END_PHASE]
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert [(record.player, record.context) for record in decisions] == [(P1, PLAY_ACTION_REASON)]
    assert state.invariant_violations() == []


def test_trick_rules_convenience_wrappers_use_shared_delayed_rule() -> None:
    runtime, basic, _recorder, ids = _runtime(
        {1: (INDULGENCE, SUPPLY_SHORTAGE), 2: (), 3: ()}, seats=(1, 2, 3)
    )
    state = runtime.state
    indulgence, supply = ids[1]
    rules = TrickCardRules(runtime)
    enter_play(runtime, 1, 1)
    assert DELAYED_TRICK_CARD_RULE.accepts(INDULGENCE)
    assert DELAYED_TRICK_CARD_RULE.accepts(SUPPLY_SHORTAGE)
    assert not DELAYED_TRICK_CARD_RULE.accepts(SLASH)

    first = drive(runtime, rules.use_indulgence(P1, indulgence, P2))
    assert isinstance(first, DelayedTrickUseOutcome) and first.placed
    second = drive(runtime, rules.use_supply_shortage(P1, supply, P2))
    assert isinstance(second, DelayedTrickUseOutcome) and second.placed
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P2)) == (indulgence, supply)
    duplicate = _deck_card(state, INDULGENCE)
    state.move_cards((duplicate,), ZoneRef(ZoneKind.HAND, P1))
    with pytest.raises(TrickRuleViolation, match="already has 乐不思蜀"):
        drive(runtime, rules.use_indulgence(P1, duplicate, P2))
    assert basic is not None


def test_death_cleanup_discards_judge_zone_delayed_trick() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (SLASH,), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(_decline), P2: ScriptedPolicy(_decline)},
    )
    state = runtime.state
    slash = ids[1][0]
    indulgence = _deck_card(state, INDULGENCE)
    _put_judge(state, P2, indulgence)
    state.players[P2].health = 1
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert not state.players[P2].alive
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P2)) == ()
    assert indulgence in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    rules.table.validate()
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    assert any(event.timing == "death" and event.targets == (P2,) for event in events)
    assert outcome.targets == (P2,)
    assert state.invariant_violations() == []


def test_lightning_action_targets_self_places_in_own_judge_zone_and_rejects_invalid() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (LIGHTNING,), 2: (PEACH,)}, seats=(1, 2))
    state = runtime.state
    card = ids[1][0]
    enter_play(runtime, 1, 1)
    expected = UseCardRequest(
        P1,
        LIGHTNING,
        (P1,),
        (card,),
        reason="standard_military.delayed/use-Lightning",
    )
    space = generate_play_actions(rules, P1)
    assert tuple(space.iter_actions()) == (EndPlay(P1), expected)
    assert describe_play_action(rules, expected).startswith("使用「闪电」")
    assert "→" not in describe_play_action(rules, expected)

    execution = drive(runtime, use_card(rules, expected))
    outcome = execution.outcome
    assert isinstance(outcome, DelayedTrickUseOutcome) and outcome.placed
    assert (outcome.user, outcome.target, outcome.destination) == (P1, P1, P1)
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)) == (card,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert tuple(generate_play_actions(rules, P1).iter_actions()) == (EndPlay(P1),)

    runtime2, rules2, recorder2, ids2 = _runtime({1: (LIGHTNING,), 2: ()}, seats=(1, 2))
    state2 = runtime2.state
    card2 = ids2[1][0]
    enter_play(runtime2, 1, 1)
    _reject(
        runtime2,
        rules2,
        recorder2,
        UseCardRequest(P1, LIGHTNING, (P2,), (card2,), reason="test/other"),
        "Lightning must target its user",
    )
    second = _deck_card(state2, LIGHTNING)
    _put_judge(state2, P1, second)
    _reject(
        runtime2,
        rules2,
        recorder2,
        UseCardRequest(P1, LIGHTNING, (P1,), (card2,), reason="test/duplicate"),
        "user already has 闪电",
    )
    assert state2.cards_in(ZoneRef(ZoneKind.JUDGE, P1)) == (second,)
    assert state2.hand(P1) == (card2,)
    rules2.table.validate()


def test_lightning_relocates_only_after_judge_phase_nullification() -> None:
    runtime, rules, _recorder, ids = _runtime(
        {1: (LIGHTNING,), 2: (NULLIFY,), 3: ()}, seats=(1, 2, 3)
    )
    state = runtime.state
    lightning = ids[1][0]
    nullify = ids[2][0]
    second_lightning = _deck_card(state, LIGHTNING)
    _put_judge(state, P2, second_lightning)
    enter_play(runtime, 1, 1)

    execution = drive(
        runtime,
        use_card(
            rules,
            UseCardRequest(
                P1,
                LIGHTNING,
                (P1,),
                (lightning,),
                reason="standard_military.delayed/use-Lightning",
            ),
        ),
    )
    outcome = execution.outcome
    assert isinstance(outcome, DelayedTrickUseOutcome)
    assert outcome.status is DelayedTrickUseStatus.PLACED and outcome.destination == P1
    assert outcome.effects == outcome.nullifications == ()
    assert state.hand(P2) == (nullify,)
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)) == (lightning,)
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P2)) == (second_lightning,)
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P3)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    _scheduler, phase_rules = _enter_judge(runtime, P1, order=(P1, P2, P3))
    [resolution] = drive(runtime, phase_rules.resolve_judge_phase(P1)).resolutions
    assert resolution.nullified and resolution.moved_to == P3
    assert resolution.judgment is None and resolution.damage is None
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == deck
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P2)) == (second_lightning,)
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P3)) == (lightning,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (nullify,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_lightning_judgment_success_deals_three_thunder_and_discards() -> None:
    runtime, _rules, recorder, _ids = _runtime({1: (), 2: ()}, seats=(1, 2))
    state = runtime.state
    lightning = _deck_card(state, LIGHTNING)
    _put_judge(state, P1, lightning)
    judgment = _top_lightning_success(state)
    _set_top(state, judgment)
    scheduler, phase_rules = _enter_judge(runtime)

    outcome = drive(runtime, phase_rules.resolve_judge_phase(P1))

    assert outcome.judged == (lightning,)
    resolution = outcome.resolutions[0]
    assert resolution.name == LIGHTNING and resolution.moved_to is None
    assert not resolution.skipped and resolution.skipped_phase is None
    damage = resolution.damage
    assert damage is not None
    assert (damage.requested, damage.dealt, damage.prevented) == (3, 3, False)
    assert damage.nature is DamageNature.THUNDER
    assert (damage.hp_before, damage.hp_after_application, damage.hp_after_resolution) == (
        4,
        1,
        1,
    )
    assert damage.alive_after_resolution
    assert state.players[P1].health == 1 and state.players[P2].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (judgment, lightning)
    assert scheduler.skipped == []
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    resolved = [event for event in events if event.timing == "delayed_trick.resolved"]
    assert len(resolved) == 1 and resolved[0].payload["damage_dealt"] == 3
    assert resolved[0].payload["moved_to"] is None
    before = [event for event in events if event.timing == "damage.before"]
    assert len(before) == 1
    assert before[0].targets == (P1,) and before[0].actor is None
    assert before[0].payload["source"] is None
    assert before[0].payload["target"] == int(P1)
    assert before[0].payload["amount"] == 3 and before[0].payload["nature"] == "thunder"
    assert before[0].payload["card"] == int(lightning)
    assert state.invariant_violations() == []


def test_lightning_judgment_failure_moves_to_next_legal_target_skipping_dead_and_held() -> None:
    runtime, _rules, recorder, _ids = _runtime({1: (), 2: (), 3: (), 4: ()}, seats=(1, 2, 3, 4))
    state = runtime.state
    first = _deck_card(state, LIGHTNING)
    _put_judge(state, P1, first)
    second = _deck_card(state, LIGHTNING)
    _put_judge(state, P2, second)
    state.players[P3].alive = False
    judgment = _top_lightning_failure(state)
    _set_top(state, judgment)
    scheduler, phase_rules = _enter_judge(runtime, order=(P1, P2, P3, P4))

    outcome = drive(runtime, phase_rules.resolve_judge_phase(P1))

    resolution = outcome.resolutions[0]
    assert resolution.name == LIGHTNING and resolution.damage is None
    assert resolution.moved_to == P4
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P2)) == (second,)
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P4)) == (first,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (judgment,)
    assert scheduler.skipped == []
    resolved = [
        event
        for event in (record for record in recorder.records if isinstance(record, EventRecord))
        if event.timing == "delayed_trick.resolved"
    ]
    assert resolved[0].payload["moved_to"] == int(P4)
    assert resolved[0].payload["damage_dealt"] is None
    assert state.invariant_violations() == []


def test_lightning_judgment_failure_without_legal_next_target_discards() -> None:
    runtime, _rules, _recorder, _ids = _runtime({1: (), 2: ()}, seats=(1, 2))
    state = runtime.state
    first = _deck_card(state, LIGHTNING)
    _put_judge(state, P1, first)
    second = _deck_card(state, LIGHTNING)
    _put_judge(state, P2, second)
    judgment = _top_lightning_failure(state)
    _set_top(state, judgment)
    scheduler, phase_rules = _enter_judge(runtime)

    outcome = drive(runtime, phase_rules.resolve_judge_phase(P1))

    resolution = outcome.resolutions[0]
    assert resolution.name == LIGHTNING and resolution.moved_to is None
    assert resolution.damage is None
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P2)) == (second,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (judgment, first)
    assert scheduler.skipped == []


def test_lethal_lightning_kills_owner_stops_judge_phase_and_clears_judge_zone() -> None:
    runtime, _rules, recorder, _ids = _runtime(
        {1: (), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(_decline), P2: ScriptedPolicy(_decline)},
    )
    state = runtime.state
    indulgence = _deck_card(state, INDULGENCE)
    lightning = _deck_card(state, LIGHTNING)
    _put_judge(state, P1, indulgence)
    _put_judge(state, P1, lightning)
    state.players[P1].health = 1
    judgment = _top_lightning_success(state)
    _set_top(state, judgment)
    _scheduler, phase_rules = _enter_judge(runtime)

    outcome = drive(runtime, phase_rules.resolve_judge_phase(P1))

    assert outcome.judged == (lightning,)
    resolution = outcome.resolutions[0]
    assert resolution.name == LIGHTNING
    assert resolution.damage is not None and resolution.damage.dealt == 3
    assert resolution.damage.dying is not None and resolution.damage.dying.died
    assert not state.players[P1].alive
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (judgment, indulgence, lightning)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    assert any(event.timing == "death" and event.targets == (P1,) for event in events)
    resolved = [event for event in events if event.timing == "delayed_trick.resolved"]
    assert len(resolved) == 1 and resolved[0].source_card == lightning
    assert state.invariant_violations() == []


def test_lightning_thunder_damage_propagates_through_chained_players() -> None:
    runtime, _rules, _recorder, _ids = _runtime({1: (), 2: (), 3: ()}, seats=(1, 2, 3))
    state = runtime.state
    lightning = _deck_card(state, LIGHTNING)
    _put_judge(state, P1, lightning)
    judgment = _top_lightning_success(state)
    _set_top(state, judgment)
    runtime.set_mark(P1, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    runtime.set_mark(P2, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    _scheduler, phase_rules = _enter_judge(runtime, order=(P1, P2, P3))

    outcome = drive(runtime, phase_rules.resolve_judge_phase(P1))

    damage = outcome.resolutions[0].damage
    assert damage is not None and damage.dealt == 3
    assert len(damage.follow_up) == 1 and damage.follow_up[0].dealt == 3
    assert damage.follow_up[0].nature is DamageNature.THUNDER
    assert state.players[P1].health == 1
    assert state.players[P2].health == 1
    assert state.players[P3].health == 4
    assert state.marks.get((P1, CHAIN_NAMESPACE, CHAIN_KEY), 0) == 0
    assert state.marks.get((P2, CHAIN_NAMESPACE, CHAIN_KEY), 0) == 0
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (judgment, lightning)


def _physical_negation(
    player: PlayerId,
    card: CardId,
    *,
    use: int,
    effect: int,
    opposed: int,
    resolution: int,
    effective: bool,
) -> dict[str, Any]:
    return {
        "card_use": use,
        "user": int(player),
        "name": NULLIFY,
        "operation": "use",
        "materials": [int(card)],
        "targets": [],
        "source_skill": None,
        "source_instance": None,
        "generated_by": None,
        "card_effect": effect,
        "target_effect": opposed,
        "effect_resolution": resolution,
        "player": int(player),
        "card": int(card),
        "effective": effective,
    }


def test_judge_phase_nullification_cancels_indulgence_without_judgment_or_skip() -> None:
    runtime, _rules, recorder, ids = _runtime(
        {1: (INDULGENCE,), 2: (NULLIFY,), 3: ()},
        seats=(1, 2, 3),
        policies={P2: ScriptedPolicy(_nullify_in_judge_only)},
    )
    state = runtime.state
    rules = TrickCardRules(runtime)
    indulgence, nullify = ids[1][0], ids[2][0]
    enter_play(runtime, 1, 1)
    placement = drive(runtime, rules.use_indulgence(P1, indulgence, P2))
    assert placement.placed and state.cards_in(ZoneRef(ZoneKind.JUDGE, P2)) == (indulgence,)
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))
    scheduler, phase_rules = _enter_judge(runtime, P2, order=(P2, P1, P3))

    outcome = drive(runtime, phase_rules.resolve_judge_phase(P2))

    assert outcome.judged == (indulgence,)
    resolution = outcome.resolutions[0]
    assert resolution.name == INDULGENCE and resolution.nullified
    assert resolution.judgment is None and resolution.judgment_suit is None
    assert resolution.judgment_rank is None
    assert not resolution.skipped and resolution.skipped_phase is None
    assert resolution.damage is None and resolution.moved_to is None
    assert len(resolution.nullifications) == 1
    used = resolution.nullifications[0]
    assert (used.user, used.card, used.effective) == (P2, nullify, True)
    assert used.effect.target_effect is not None
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P2)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (nullify, indulgence)
    assert scheduler.skipped == []
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    assert not any(event.timing == "judgment" for event in events)
    resolved = [event for event in events if event.timing == "delayed_trick.resolved"]
    assert len(resolved) == 1
    assert resolved[0].payload == {
        "player": int(P2),
        "user": None,
        "placement_use": int(placement.use.id),
        "card_effect": 1,
        "card": int(indulgence),
        "name": INDULGENCE,
        "judgment": None,
        "judgment_suit": None,
        "judgment_rank": None,
        "skipped": False,
        "skipped_phase": None,
        "skipped_phase_id": None,
        "damage_dealt": None,
        "moved_to": None,
        "nullified": True,
        "nullifications": [
            _physical_negation(
                P2, nullify, use=2, effect=2, opposed=1, resolution=4, effective=True
            )
        ],
    }


def test_judge_phase_nullification_relocates_lightning_to_next_legal_target() -> None:
    runtime, _rules, recorder, ids = _runtime(
        {1: (LIGHTNING,), 2: (NULLIFY,), 3: (), 4: ()},
        seats=(1, 2, 3, 4),
        policies={P2: ScriptedPolicy(_nullify_in_judge_only)},
    )
    state = runtime.state
    rules = TrickCardRules(runtime)
    lightning, nullify = ids[1][0], ids[2][0]
    second_lightning = _deck_card(state, LIGHTNING)
    _put_judge(state, P2, second_lightning)
    runtime.set_alive(P4, False, reason="test setup")
    enter_play(runtime, 1, 1)
    placement = drive(runtime, rules.use_lightning(P1, lightning))
    assert placement.placed
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)) == (lightning,)
    judgment = _top_lightning_success(state)
    _set_top(state, judgment)
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))
    _scheduler, phase_rules = _enter_judge(runtime, P1, order=(P1, P2, P3, P4))

    outcome = drive(runtime, phase_rules.resolve_judge_phase(P1))

    resolution = outcome.resolutions[0]
    assert resolution.name == LIGHTNING and resolution.nullified
    assert resolution.judgment is None and resolution.damage is None
    assert resolution.moved_to == P3 and not resolution.skipped
    assert len(resolution.nullifications) == 1
    assert resolution.nullifications[0].card == nullify
    assert resolution.nullifications[0].effective
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P2)) == (second_lightning,)
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P3)) == (lightning,)
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (nullify,)
    assert state.players[P1].health == 4
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    assert not any(event.timing == "judgment" for event in events)
    resolved = [event for event in events if event.timing == "delayed_trick.resolved"]
    assert resolved[0].payload["nullified"] is True
    assert resolved[0].payload["judgment"] is None
    assert resolved[0].payload["moved_to"] == int(P3)
    assert resolved[0].payload["nullifications"] == [
        _physical_negation(P2, nullify, use=2, effect=2, opposed=1, resolution=4, effective=True)
    ]
    assert state.invariant_violations() == []


def test_judge_phase_nullified_lightning_discards_when_no_legal_target() -> None:
    runtime, _rules, _recorder, ids = _runtime(
        {1: (NULLIFY,), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(_nullify_in_judge_only)},
    )
    state = runtime.state
    lightning = _deck_card(state, LIGHTNING)
    nullify = ids[1][0]
    _put_judge(state, P1, lightning)
    runtime.set_alive(P2, False, reason="test setup")
    judgment = _top_lightning_success(state)
    _set_top(state, judgment)
    _scheduler, phase_rules = _enter_judge(runtime, P1, order=(P1, P2))

    outcome = drive(runtime, phase_rules.resolve_judge_phase(P1))

    resolution = outcome.resolutions[0]
    assert resolution.nullified and resolution.judgment is None
    assert resolution.damage is None and resolution.moved_to is None
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (nullify, lightning)
    assert state.cards_in(ZoneRef(ZoneKind.DECK))[0] == judgment
    assert state.players[P1].health == 4


def test_judge_phase_failed_nullification_chain_judges_normally_and_records_chain() -> None:
    runtime, _rules, recorder, ids = _runtime(
        {2: (NULLIFY,), 3: (NULLIFY,)},
        seats=(1, 2, 3),
        policies={
            P2: ScriptedPolicy(_nullify_in_judge_only),
            P3: ScriptedPolicy(_nullify_in_judge_only),
        },
    )
    state = runtime.state
    indulgence = _deck_card(state, INDULGENCE)
    first_nullify, second_nullify = ids[2][0], ids[3][0]
    _put_judge(state, P1, indulgence)
    judgment = _top_with_suit(state, "spade")
    _set_top(state, judgment)
    scheduler, phase_rules = _enter_judge(runtime, P1, order=(P1, P2, P3))

    outcome = drive(runtime, phase_rules.resolve_judge_phase(P1))

    resolution = outcome.resolutions[0]
    assert not resolution.nullified
    assert resolution.judgment == judgment and resolution.judgment_suit == "spade"
    assert resolution.skipped and resolution.skipped_phase == PLAY_PHASE
    assert [(item.user, item.card, item.effective) for item in resolution.nullifications] == [
        (P2, first_nullify, False),
        (P3, second_nullify, True),
    ]
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        second_nullify,
        first_nullify,
        judgment,
        indulgence,
    )
    draw = scheduler.next_phase()
    assert draw is not None and draw.phase == DRAW_PHASE
    discard = scheduler.next_phase()
    assert discard is not None and discard.phase == DISCARD_PHASE
    assert len(scheduler.skipped) == 1
    assert scheduler.skipped[0].phase == PLAY_PHASE
    assert scheduler.skipped[0].phase_id == resolution.skipped_phase_id
    resolved = [
        event
        for event in (record for record in recorder.records if isinstance(record, EventRecord))
        if event.timing == "delayed_trick.resolved"
    ]
    assert resolved[0].payload["nullified"] is False
    assert resolved[0].payload["judgment"] == int(judgment)
    assert resolved[0].payload["skipped"] is True
    assert resolved[0].payload["nullifications"] == [
        _physical_negation(
            P2, first_nullify, use=1, effect=2, opposed=1, resolution=3, effective=False
        ),
        _physical_negation(
            P3, second_nullify, use=2, effect=3, opposed=2, resolution=5, effective=True
        ),
    ]
