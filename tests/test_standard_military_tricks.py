"""Production trick-slice tests on real physical target-deck cards.

These are direct rule-layer tests of ``TrickCardRules``. They do not invoke
``BasicUsePrototype``, do not claim a frozen S0 contract and do not change the
admission ledger or coverage count.
"""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Any, cast

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.errors import DecisionRejectedError
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import GameState, PlayerState, SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import CardOperation, RuleViolation, describe
from sgs.rules.sdk import ContentRegistry, RuleBook
from sgs.rules.standard_military import build_target_deck
from sgs.rules.standard_military.basic import (
    PEACH,
    SLASH,
    WINE,
    BasicCardRules,
    BasicUseStatus,
)
from sgs.rules.standard_military.tricks import (
    INSIGHT,
    NULLIFY,
    NullificationUse,
    TrickCardRules,
    TrickRuleViolation,
    TrickUseOutcome,
    TrickUseStatus,
)
from sgs.simulation.runner import build_observation
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive, enter_play, first_option

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
NULLIFY_REASON = "standard_military.tricks/nullify"
NULLIFY_PROMPT = "请选择要使用的【无懈可击】"
FORGED = "forged"


def _accept_first(
    _observation: Observation, _request: DecisionRequest, choice: ChoiceView
) -> Selection:
    if choice.kind == "optional":
        child = choice.children[0]
        return Selection("some", items=(pick(child.options[0].handle),))
    return first_option(choice)


class NullificationResponder:
    """Answer ``nullify`` prompts from a scripted list of per-responder steps.

    Each step is ``(expected observer, physical card to use)`` or
    ``(expected observer, None)`` to decline, or ``(expected observer, FORGED)``
    to answer with a handle the engine must reject.
    """

    def __init__(self, state: GameState) -> None:
        self._state = state
        self.script: list[tuple[PlayerId, CardId | str | None]] = []
        self.asked: list[tuple[PlayerId, str]] = []
        self.observations: list[Observation] = []
        self.views: list[ChoiceView] = []

    def __call__(
        self, observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        assert request.context.reason == NULLIFY_REASON
        assert self.script, "policy was asked more times than scripted"
        expected_player, action = self.script.pop(0)
        assert observation.observer == expected_player
        assert choice.kind == "optional"
        self.asked.append((observation.observer, choice.prompt))
        self.observations.append(observation)
        self.views.append(choice)
        if action is None:
            return Selection("none")
        if action == FORGED:
            return Selection("some", items=(Selection("option", handle="d1:forged"),))
        assert isinstance(action, int)
        inner = choice.children[0]
        assert inner.kind == "options"
        label = f"使用{describe(self._state.cards[action])}"
        matches = [option for option in inner.options if option.label == label]
        assert len(matches) == 1, [option.label for option in inner.options]
        return Selection("some", items=(pick(matches[0].handle),))


def _runtime(
    hands: dict[int, tuple[str, ...]],
    *,
    policy: ScriptedPolicy | None = None,
    seats: tuple[int, ...] = (1, 2, 3),
) -> tuple[GameRuntime, TrickCardRules, MemoryRecorder, dict[int, list[CardId]]]:
    cards = build_target_deck()
    available: dict[str, deque[CardId]] = defaultdict(deque)
    for card in cards:
        available[card.name].append(card.id)
    hand_ids: dict[int, list[CardId]] = {}
    chosen: set[CardId] = set()
    for raw_player, names in hands.items():
        picked: list[CardId] = []
        for name in names:
            assert available[name], f"target deck has no remaining {name}"
            card_id = available[name].popleft()
            picked.append(card_id)
            chosen.add(card_id)
        hand_ids[raw_player] = picked
    players = tuple(
        PlayerState(PlayerId(seat), f"seat-{seat}", seat, health=4, max_health=4) for seat in seats
    )
    state = GameState(cards, players)
    state.place_new_cards(
        tuple(card.id for card in cards if card.id not in chosen), ZoneRef(ZoneKind.DECK)
    )
    for raw_player, ids in hand_ids.items():
        state.place_new_cards(tuple(ids), ZoneRef(ZoneKind.HAND, PlayerId(raw_player)))
    empty_rules = RuleBook(ContentRegistry().resolve())
    recorder = MemoryRecorder()
    selected = ScriptedPolicy(_accept_first) if policy is None else policy
    runtime = GameRuntime(
        game_id="formal-trick-rules-test",
        rules_version="trick-slice-not-admitted",
        seed=13,
        state=state,
        scheduler=TurnScheduler(
            ("play",), tuple(player.id for player in players), lambda who: state.players[who].alive
        ),
        triggers=empty_rules,
        decision_oracle=PolicyDecisionOracle({player.id: selected for player in players}),
        chance_oracle=SeededChanceOracle(13),
        recorder=recorder,
        observer=build_observation,
    )
    return runtime, TrickCardRules(runtime), recorder, hand_ids


def _responder_runtime(
    hands: dict[int, tuple[str, ...]], *, seats: tuple[int, ...] = (1, 2, 3)
) -> tuple[
    GameRuntime,
    TrickCardRules,
    MemoryRecorder,
    dict[int, list[CardId]],
    NullificationResponder,
]:
    holder: list[NullificationResponder] = []
    policy = ScriptedPolicy(lambda *args: holder[0](*args))
    runtime, rules, recorder, ids = _runtime(hands, policy=policy, seats=seats)
    responder = NullificationResponder(runtime.state)
    holder.append(responder)
    return runtime, rules, recorder, ids, responder


def _events(recorder: MemoryRecorder) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def _decisions(recorder: MemoryRecorder) -> list[DecisionRecord]:
    return [record for record in recorder.records if isinstance(record, DecisionRecord)]


def test_insight_without_nullification_holders_draws_real_top_two_and_discards() -> None:
    runtime, rules, recorder, ids = _runtime({1: (INSIGHT, PEACH), 2: (PEACH,)})
    state = runtime.state
    enter_play(runtime, 1, 1)
    insight, retained = ids[1]
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))
    expected = deck_before[:2]

    outcome = drive(runtime, rules.use_insight(P1, insight))

    assert outcome.status is TrickUseStatus.DRAWN
    assert (outcome.user, outcome.targets) == (P1, (P1,))
    assert outcome.committed.logical.name == INSIGHT
    assert outcome.committed.logical.operation is CardOperation.USE
    assert outcome.committed.logical.materials == (insight,)
    assert not outcome.committed.logical.virtual
    assert outcome.nullifications == ()
    assert outcome.drawn == expected
    assert state.hand(P1) == (retained, *expected)
    assert state.hand(P2) == (ids[2][0],)
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before[2:]
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (insight,)
    assert state.invariant_violations() == []

    events = _events(recorder)
    commit = next(event for event in events if event.timing == "card_committed")
    assert commit.id == outcome.committed.event_id
    assert commit.actor == P1 and commit.source_card == insight
    assert commit.payload == {
        "player": 1,
        "name": INSIGHT,
        "operation": "use",
        "materials": [int(insight)],
        "virtual": False,
        "source_instance": None,
    }
    assert [event.timing for event in events] == [
        "cards_moved",
        "card_committed",
        "cards_moved",
        "cards_drawn",
        "cards_moved",
    ]
    assert not any(event.timing.startswith("decision") for event in events)
    assert all("prototype" not in (event.summary or "").lower() for event in events)


def test_single_physical_nullify_cancels_insight_and_records_private_choice() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (INSIGHT, PEACH), 2: (NULLIFY, PEACH), 3: (PEACH,)}
    )
    state = runtime.state
    insight, retained = ids[1]
    used, p2_retained = ids[2]
    p3_retained = ids[3][0]
    responder.script.extend([(P2, used)])
    enter_play(runtime, 1, 1)
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))

    outcome = drive(runtime, rules.use_insight(P1, insight))

    assert outcome.status is TrickUseStatus.NULLIFIED
    assert outcome.drawn == ()
    assert outcome.nullifications == (NullificationUse(P2, used, insight, True),)
    assert state.hand(P1) == (retained,)
    assert state.hand(P2) == (p2_retained,)
    assert state.hand(P3) == (p3_retained,)
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (used, insight)
    assert state.invariant_violations() == []

    assert responder.asked == [(P2, "是否使用一张【无懈可击】抵消【无中生有】？")]
    observation = responder.observations[0]
    assert observation.observer == P2 and observation.active_player == P1
    own = next(player for player in observation.players if player.id == P2)
    assert own.hand is not None and [card.id for card in own.hand] == [used, p2_retained]
    other = next(player for player in observation.players if player.id == P1)
    assert other.hand is None and other.hand_count == 1
    inner = responder.views[0].children[0]
    assert inner.prompt == NULLIFY_PROMPT
    assert [option.label for option in inner.options] == [f"使用{describe(state.cards[used])}"]
    decisions = _decisions(recorder)
    assert [(record.player, record.accepted, record.context) for record in decisions] == [
        (P2, True, NULLIFY_REASON)
    ]
    commits = [event for event in _events(recorder) if event.timing == "card_committed"]
    assert [
        (event.actor, event.payload["name"], event.payload["operation"]) for event in commits
    ] == [
        (P1, INSIGHT, "use"),
        (P2, NULLIFY, "use"),
    ]
    assert all(event.source_skill is None for event in commits)


def test_all_living_nullify_holders_decline_in_order_and_keep_cards_then_draw() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (INSIGHT,), 2: (NULLIFY,), 3: (NULLIFY,)}
    )
    state = runtime.state
    insight = ids[1][0]
    p2_card, p3_card = ids[2][0], ids[3][0]
    responder.script.extend([(P2, None), (P3, None)])
    enter_play(runtime, 1, 1)
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))

    outcome = drive(runtime, rules.use_insight(P1, insight))

    assert outcome.status is TrickUseStatus.DRAWN
    assert outcome.drawn == deck_before[:2] and outcome.nullifications == ()
    assert [player for player, _prompt in responder.asked] == [P2, P3]
    assert all(
        prompt == "是否使用一张【无懈可击】抵消【无中生有】？"
        for _player, prompt in responder.asked
    )
    assert state.hand(P1) == deck_before[:2]
    assert state.hand(P2) == (p2_card,) and state.hand(P3) == (p3_card,)
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before[2:]
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (insight,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert [event.timing for event in _events(recorder)] == [
        "cards_moved",
        "card_committed",
        "cards_moved",
        "cards_drawn",
        "cards_moved",
    ]
    assert [(record.player, record.selected) for record in _decisions(recorder)] == [
        (P2, Selection("none")),
        (P3, Selection("none")),
    ]


def test_nullify_window_starts_at_current_turn_player_and_wraps_living_seats() -> None:
    runtime, rules, _recorder, ids, responder = _responder_runtime(
        {1: (NULLIFY,), 2: (INSIGHT,), 3: (NULLIFY,)}
    )
    state = runtime.state
    p1_card, insight, p3_card = ids[1][0], ids[2][0], ids[3][0]
    responder.script.extend([(P3, None), (P1, None)])
    enter_play(runtime, 2, 1)
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))

    outcome = drive(runtime, rules.use_insight(P2, insight))

    assert outcome.status is TrickUseStatus.DRAWN and outcome.user == P2
    assert outcome.drawn == deck_before[:2] and outcome.nullifications == ()
    # P2 is the current turn player and has no 无懈可击; the ring is P2 -> P3 -> P1.
    assert [player for player, _prompt in responder.asked] == [P3, P1]
    assert state.hand(P1) == (p1_card,) and state.hand(P3) == (p3_card,)
    assert state.hand(P2) == deck_before[:2]
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before[2:]
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (insight,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()


def test_two_level_chain_restores_draw_and_resolves_innermost_first() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (INSIGHT,), 2: (NULLIFY,), 3: (NULLIFY,)}
    )
    state = runtime.state
    insight = ids[1][0]
    first, second = ids[2][0], ids[3][0]
    responder.script.extend([(P2, first), (P3, second)])
    enter_play(runtime, 1, 1)
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))

    outcome = drive(runtime, rules.use_insight(P1, insight))

    assert outcome.status is TrickUseStatus.DRAWN
    assert outcome.drawn == deck_before[:2]
    assert outcome.nullifications == (
        NullificationUse(P2, first, insight, effective=False),
        NullificationUse(P3, second, first, effective=True),
    )
    assert responder.asked == [
        (P2, "是否使用一张【无懈可击】抵消【无中生有】？"),
        (P3, "是否使用一张【无懈可击】抵消【无懈可击】？"),
    ]
    assert state.hand(P1) == deck_before[:2]
    assert state.hand(P2) == () and state.hand(P3) == ()
    # The inner 无懈可击 was committed last and resolves first.
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (second, first, insight)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []
    assert [record.player for record in _decisions(recorder)] == [P2, P3]


def test_three_level_chain_alternates_effectiveness_and_discard_order() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (INSIGHT, NULLIFY), 2: (NULLIFY,), 3: (NULLIFY,)}
    )
    state = runtime.state
    insight, p1_nullify = ids[1]
    p2_nullify, p3_nullify = ids[2][0], ids[3][0]
    responder.script.extend([(P1, None), (P2, p2_nullify), (P1, p1_nullify), (P3, p3_nullify)])
    enter_play(runtime, 1, 1)
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))

    outcome = drive(runtime, rules.use_insight(P1, insight))

    assert outcome.status is TrickUseStatus.NULLIFIED
    assert outcome.drawn == ()
    assert outcome.nullifications == (
        NullificationUse(P2, p2_nullify, insight, effective=True),
        NullificationUse(P1, p1_nullify, p2_nullify, effective=False),
        NullificationUse(P3, p3_nullify, p1_nullify, effective=True),
    )
    assert responder.asked == [
        (P1, "是否使用一张【无懈可击】抵消【无中生有】？"),
        (P2, "是否使用一张【无懈可击】抵消【无中生有】？"),
        (P1, "是否使用一张【无懈可击】抵消【无懈可击】？"),
        (P3, "是否使用一张【无懈可击】抵消【无懈可击】？"),
    ]
    assert state.hand(P1) == () and state.hand(P2) == () and state.hand(P3) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        p3_nullify,
        p1_nullify,
        p2_nullify,
        insight,
    )
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    decisions = _decisions(recorder)
    assert [(record.player, record.accepted) for record in decisions] == [
        (P1, True),
        (P2, True),
        (P1, True),
        (P3, True),
    ]
    assert decisions[0].selected == Selection("none")


def test_user_may_use_own_physical_nullify_on_own_insight() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (INSIGHT, NULLIFY, PEACH), 2: (PEACH,)}
    )
    state = runtime.state
    insight, nullify, retained = ids[1]
    responder.script.extend([(P1, nullify)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_insight(P1, insight))

    assert outcome.status is TrickUseStatus.NULLIFIED
    assert outcome.nullifications == (NullificationUse(P1, nullify, insight, effective=True),)
    assert [player for player, _prompt in responder.asked] == [P1]
    assert state.hand(P1) == (retained,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (nullify, insight)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert [record.player for record in _decisions(recorder)] == [P1]


def test_multiple_nullifiers_are_own_opaque_options_and_nested_window_reoffers_remaining() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (INSIGHT,), 2: (NULLIFY, NULLIFY, PEACH)}
    )
    state = runtime.state
    insight = ids[1][0]
    first, second, retained = ids[2]
    responder.script.extend([(P2, second), (P2, None)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_insight(P1, insight))

    assert outcome.status is TrickUseStatus.NULLIFIED
    assert outcome.nullifications == (NullificationUse(P2, second, insight, effective=True),)
    assert state.hand(P2) == (first, retained)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (second, insight)
    assert [player for player, _prompt in responder.asked] == [P2, P2]
    first_view, nested_view = responder.views
    first_inner = first_view.children[0]
    assert [option.label for option in first_inner.options] == [
        f"使用{describe(state.cards[first])}",
        f"使用{describe(state.cards[second])}",
    ]
    assert all(PEACH not in option.label for option in first_inner.options)
    own = next(player for player in responder.observations[0].players if player.id == P2)
    assert own.hand is not None and [card.id for card in own.hand] == [first, second, retained]
    other = next(player for player in responder.observations[0].players if player.id == P1)
    assert other.hand is None and other.hand_count == 0
    nested_inner = nested_view.children[0]
    assert [option.label for option in nested_inner.options] == [
        f"使用{describe(state.cards[first])}"
    ]
    assert nested_view.prompt == "是否使用一张【无懈可击】抵消【无懈可击】？"
    decisions = _decisions(recorder)
    assert [record.selected for record in decisions] == [
        Selection("some", items=(pick(first_inner.options[1].handle),)),
        Selection("none"),
    ]


def test_outer_decliner_keeps_card_and_can_answer_nested_window() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (INSIGHT,), 2: (NULLIFY,), 3: (NULLIFY,)}
    )
    state = runtime.state
    insight = ids[1][0]
    p2_nullify, p3_nullify = ids[2][0], ids[3][0]
    responder.script.extend([(P2, None), (P3, p3_nullify), (P2, p2_nullify)])
    enter_play(runtime, 1, 1)
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))

    outcome = drive(runtime, rules.use_insight(P1, insight))

    assert outcome.status is TrickUseStatus.DRAWN
    assert outcome.drawn == deck_before[:2]
    assert outcome.nullifications == (
        NullificationUse(P3, p3_nullify, insight, effective=False),
        NullificationUse(P2, p2_nullify, p3_nullify, effective=True),
    )
    assert responder.asked == [
        (P2, "是否使用一张【无懈可击】抵消【无中生有】？"),
        (P3, "是否使用一张【无懈可击】抵消【无中生有】？"),
        (P2, "是否使用一张【无懈可击】抵消【无懈可击】？"),
    ]
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (p2_nullify, p3_nullify, insight)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.hand(P1) == deck_before[:2] and state.hand(P2) == () and state.hand(P3) == ()
    decisions = _decisions(recorder)
    assert [record.player for record in decisions] == [P2, P3, P2]
    assert decisions[0].selected == Selection("none")


def test_nullified_insight_leaves_runtime_usable_by_basic_slice_without_consuming_wine() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (WINE, INSIGHT, SLASH), 2: (NULLIFY,)}
    )
    basic = BasicCardRules(runtime)
    state = runtime.state
    wine, insight, slash = ids[1]
    used = ids[2][0]
    responder.script.extend([(P2, used)])
    enter_play(runtime, 1, 1)

    armed = drive(runtime, basic.use_wine(P1, wine))
    canceled = drive(runtime, rules.use_insight(P1, insight))
    hit = drive(runtime, basic.use_slash(P1, slash, P2))

    assert armed.status is BasicUseStatus.WINE_ARMED
    assert canceled.status is TrickUseStatus.NULLIFIED and canceled.drawn == ()
    assert hit.status is BasicUseStatus.DAMAGED and hit.damage is not None
    assert (hit.wine_bonus, hit.damage.requested, hit.damage.dealt) == (1, 2, 2)
    assert state.players[P2].health == 2 and state.players[P1].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (wine, used, insight, slash)
    assert [record.context for record in _decisions(recorder)] == [NULLIFY_REASON]


def test_forged_outer_nullify_answer_is_rejected_and_committed_trick_fails_closed() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime({1: (INSIGHT,), 2: (NULLIFY,)})
    state = runtime.state
    insight = ids[1][0]
    held = ids[2][0]
    responder.script.extend([(P2, FORGED)])
    enter_play(runtime, 1, 1)
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))

    with pytest.raises(DecisionRejectedError):
        drive(runtime, rules.use_insight(P1, insight))

    assert state.hand(P1) == () and state.hand(P2) == (held,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (insight,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before
    assert [event.timing for event in _events(recorder)] == ["cards_moved", "card_committed"]
    [decision] = _decisions(recorder)
    assert decision.player == P2 and not decision.accepted and decision.rejection_reason
    assert decision.selected is not None and decision.context == NULLIFY_REASON
    # The committed trick is not rolled back when a response fails; the
    # processing card keeps the closed slice unusable for later uses.
    count = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match="processing is not empty"):
        drive(runtime, rules.use_insight(P1, insight))
    assert len(recorder.records) == count


def test_forged_nested_nullify_answer_leaves_outer_use_committed_and_fails_closed() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (INSIGHT,), 2: (NULLIFY,), 3: (NULLIFY,)}
    )
    state = runtime.state
    insight = ids[1][0]
    first, second = ids[2][0], ids[3][0]
    responder.script.extend([(P2, first), (P3, FORGED)])
    enter_play(runtime, 1, 1)
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))

    with pytest.raises(DecisionRejectedError):
        drive(runtime, rules.use_insight(P1, insight))

    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (insight, first)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.hand(P2) == () and state.hand(P3) == (second,)
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before
    assert [event.timing for event in _events(recorder)] == [
        "cards_moved",
        "card_committed",
        "cards_moved",
        "card_committed",
    ]
    decisions = _decisions(recorder)
    assert [(record.player, record.accepted) for record in decisions] == [(P2, True), (P3, False)]
    assert decisions[1].rejection_reason and decisions[1].selected is not None
    count = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match="processing is not empty"):
        drive(runtime, rules.use_insight(P1, insight))
    assert len(recorder.records) == count


def test_short_draw_pile_is_rejected_before_commitment_without_recycling() -> None:
    runtime, rules, recorder, ids = _runtime({1: (INSIGHT,), 2: ()})
    state = runtime.state
    enter_play(runtime, 1, 1)
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    state.move_cards(deck[1:], ZoneRef(ZoneKind.DISCARD))
    assert len(state.cards_in(ZoneRef(ZoneKind.DECK))) == 1
    before = state.snapshot()
    initial_records = len(recorder.records)

    with pytest.raises(TrickRuleViolation, match="does not recycle a short draw pile"):
        drive(runtime, rules.use_insight(P1, ids[1][0]))

    assert state.snapshot() == before and len(recorder.records) == initial_records


@pytest.mark.parametrize(
    ("method", "message"),
    [
        ("no-phase", "entered play phase"),
        ("wrong-phase", "own entered play phase"),
        ("wrong-player", "own entered play phase"),
        ("wrong-hand", "not in the user's hand"),
        ("wrong-face", "does not accept the physical card face"),
        ("unknown-card", "unknown physical card"),
        ("bool-card", "unknown physical card"),
        ("dead-user", "positive health"),
    ],
)
def test_illegal_insight_requests_are_rejected_before_movement_and_leave_no_records(
    method: str, message: str
) -> None:
    runtime, rules, recorder, ids = _runtime({1: (INSIGHT, NULLIFY, PEACH), 2: (INSIGHT,)})
    state = runtime.state
    insight, nullify, peach = ids[1]
    other_insight = ids[2][0]
    if method == "no-phase":
        program = rules.use_insight(P1, insight)
    elif method == "wrong-phase":
        enter_play(runtime, 1, 1)
        state.current_phase = "discard"
        program = rules.use_insight(P1, insight)
    elif method == "wrong-player":
        enter_play(runtime, 1, 1)
        program = rules.use_insight(P2, other_insight)
    elif method == "wrong-hand":
        enter_play(runtime, 1, 1)
        program = rules.use_insight(P1, other_insight)
    elif method == "wrong-face":
        enter_play(runtime, 1, 1)
        program = rules.use_insight(P1, nullify)
    elif method == "unknown-card":
        enter_play(runtime, 1, 1)
        program = rules.use_insight(P1, CardId(999))
    elif method == "bool-card":
        enter_play(runtime, 1, 1)
        program = rules.use_insight(P1, cast(Any, True))
    else:
        enter_play(runtime, 1, 1)
        state.players[P1].alive = False
        program = rules.use_insight(P1, insight)
    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match=message):
        drive(runtime, program)
    assert state.snapshot() == before and len(recorder.records) == initial_records
    assert state.hand(P1) == (insight, nullify, peach)
    assert state.hand(P2) == (other_insight,)


def test_unsupported_table_features_fail_closed_before_any_use() -> None:
    runtime, rules, recorder, ids = _runtime({1: (INSIGHT, NULLIFY), 2: (PEACH,)})
    state = runtime.state
    enter_play(runtime, 1, 1)
    insight, spare = ids[1]

    state.move_cards((spare,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match="does not implement equipment"):
        drive(runtime, rules.use_insight(P1, insight))
    assert state.snapshot() == before and len(recorder.records) == initial_records

    state.move_cards((spare,), ZoneRef(ZoneKind.HAND, P1))
    state.players[P2].skills.append(SkillGrant(1, SkillId("standard.wusheng")))
    before_skill = state.snapshot()
    initial_skill_records = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match="does not execute granted skills"):
        drive(runtime, rules.use_insight(P1, insight))
    assert state.snapshot() == before_skill and len(recorder.records) == initial_skill_records

    state.players[P2].skills.clear()
    state.move_cards((spare,), ZoneRef(ZoneKind.PROCESSING))
    before_pending = state.snapshot()
    initial_pending_records = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match="processing is not empty"):
        drive(runtime, rules.use_insight(P1, insight))
    assert state.snapshot() == before_pending and len(recorder.records) == initial_pending_records

    assert isinstance(TrickRuleViolation("x"), RuleViolation)


def test_nullify_cards_outside_hand_do_not_open_a_decision() -> None:
    runtime, rules, recorder, ids = _runtime({1: (INSIGHT,), 2: (NULLIFY,)})
    state = runtime.state
    insight, stray = ids[1][0], ids[2][0]
    state.move_cards((stray,), ZoneRef(ZoneKind.DISCARD))
    enter_play(runtime, 1, 1)

    outcome: TrickUseOutcome = drive(runtime, rules.use_insight(P1, insight))

    assert outcome.status is TrickUseStatus.DRAWN and outcome.nullifications == ()
    assert state.hand(P2) == ()
    assert not any(event.timing.startswith("decision") for event in _events(recorder))
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (stray, insight)


def test_responder_script_exhaustion_means_no_unexpected_question() -> None:
    runtime, rules, _recorder, ids, _responder = _responder_runtime({1: (INSIGHT,), 2: (NULLIFY,)})
    enter_play(runtime, 1, 1)
    with pytest.raises(AssertionError, match="asked more times than scripted"):
        drive(runtime, rules.use_insight(P1, ids[1][0]))
