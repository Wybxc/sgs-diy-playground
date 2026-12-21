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
from sgs.contracts.ids import CardEffectId, CardId, CardUseId, PlayerId, ResolutionId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.errors import DecisionRejectedError
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import GameState, PlayerState, SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import CardOperation, DamageNature, Resolution, RuleViolation, describe
from sgs.rules.outcome import GameDraw
from sgs.rules.sdk import ContentRegistry, RuleBook
from sgs.rules.standard_military import build_target_deck
from sgs.rules.standard_military.basic import (
    EVADE,
    FIRE_SLASH,
    PEACH,
    SLASH,
    SLASH_FACES,
    THUNDER_SLASH,
    WINE,
    BasicCardRules,
    BasicUseStatus,
)
from sgs.rules.standard_military.tricks import (
    ARCHERY,
    DISMANTLE,
    DUEL,
    FIRE_ATTACK,
    HARVEST,
    INSIGHT,
    NULLIFY,
    PEACH_GARDEN,
    SAVAGE,
    SNATCH,
    TrickCardArea,
    TrickCardRules,
    TrickRuleViolation,
    TrickUseOutcome,
    TrickUseStatus,
)
from sgs.simulation.runner import build_observation
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive, enter_play, first_option

P1, P2, P3, P4 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4)
NULLIFY_REASON = "standard_military.tricks/nullify"
NULLIFY_PROMPT = "请选择要使用的【无懈可击】"
DUEL_REASON = "standard_military.tricks/duel_slash"
SAVAGE_REASON = "standard_military.tricks/savage_slash"
ARCHERY_REASON = "standard_military.tricks/archery_evade"
DISMANTLE_REASON = "standard_military.tricks/dismantle_choice"
SNATCH_REASON = "standard_military.tricks/snatch_choice"
HARVEST_REASON = "standard_military.tricks/harvest"
FIRE_REVEAL_REASON = "standard_military.tricks/fire_attack_reveal"
FIRE_DISCARD_REASON = "standard_military.tricks/fire_attack_discard"
SAVAGE_PROMPT = "请选择要打出的【杀】"
FORGED = "forged"


def _accept_first(
    _observation: Observation, _request: DecisionRequest, choice: ChoiceView
) -> Selection:
    if choice.kind == "optional":
        child = choice.children[0]
        return Selection("some", items=(pick(child.options[0].handle),))
    return first_option(choice)


class TrickResponder:
    """Answer ``nullify`` and ``duel_slash`` prompts from scripted steps.

    Each nullify step in ``script`` is ``(expected observer, physical card to
    use)``, ``(expected observer, None)`` to decline, or
    ``(expected observer, FORGED)`` to answer with a handle the engine must
    reject. ``duel_script``, ``savage_script`` and ``archery_script`` hold the
    same shapes for ``duel_slash``, ``savage_slash`` and ``archery_evade``
    prompts. ``hidden_script`` holds ``(expected observer, option index)`` for
    target-area choices in ``dismantle_choice`` and ``snatch_choice``;
    ``harvest_script`` holds ``(expected observer, option index or FORGED)``
    for public 五谷丰登 revealed-card choices; ``fire_reveal_script`` holds
    ``(expected observer, option index or FORGED)`` for 火攻 target reveals and
    ``fire_discard_script`` holds ``(expected observer, option index, NONE
    decline or FORGED)`` for the user's optional matching-suit discard.
    """

    def __init__(self, state: GameState) -> None:
        self._state = state
        self.script: list[tuple[PlayerId, CardId | str | None]] = []
        self.duel_script: list[tuple[PlayerId, CardId | str | None]] = []
        self.savage_script: list[tuple[PlayerId, CardId | str | None]] = []
        self.archery_script: list[tuple[PlayerId, CardId | str | None]] = []
        self.hidden_script: list[tuple[PlayerId, int]] = []
        self.harvest_script: list[tuple[PlayerId, int | str]] = []
        self.fire_reveal_script: list[tuple[PlayerId, int | str]] = []
        self.fire_discard_script: list[tuple[PlayerId, int | str | None]] = []
        self.asked: list[tuple[PlayerId, str]] = []
        self.observations: list[Observation] = []
        self.views: list[ChoiceView] = []
        self.duel_asked: list[tuple[PlayerId, str]] = []
        self.duel_observations: list[Observation] = []
        self.duel_views: list[ChoiceView] = []
        self.savage_asked: list[tuple[PlayerId, str]] = []
        self.savage_observations: list[Observation] = []
        self.savage_views: list[ChoiceView] = []
        self.archery_asked: list[tuple[PlayerId, str]] = []
        self.archery_observations: list[Observation] = []
        self.archery_views: list[ChoiceView] = []
        self.hidden_asked: list[tuple[PlayerId, str]] = []
        self.hidden_observations: list[Observation] = []
        self.hidden_views: list[ChoiceView] = []
        self.harvest_asked: list[tuple[PlayerId, str]] = []
        self.harvest_observations: list[Observation] = []
        self.harvest_views: list[ChoiceView] = []
        self.fire_reveal_asked: list[tuple[PlayerId, str]] = []
        self.fire_reveal_views: list[ChoiceView] = []
        self.fire_discard_asked: list[tuple[PlayerId, str]] = []
        self.fire_discard_views: list[ChoiceView] = []

    def __call__(
        self, observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        if request.context.reason == DUEL_REASON:
            return self._answer_duel(observation, choice)
        if request.context.reason == SAVAGE_REASON:
            return self._answer_savage(observation, choice)
        if request.context.reason == ARCHERY_REASON:
            return self._answer_archery(observation, choice)
        if request.context.reason in (DISMANTLE_REASON, SNATCH_REASON):
            return self._answer_hidden(observation, choice)
        if request.context.reason == HARVEST_REASON:
            return self._answer_harvest(observation, choice)
        if request.context.reason == FIRE_REVEAL_REASON:
            return self._answer_fire_reveal(observation, choice)
        if request.context.reason == FIRE_DISCARD_REASON:
            return self._answer_fire_discard(observation, choice)
        assert request.context.reason == NULLIFY_REASON
        assert self.script, "policy was asked more times than scripted"
        expected_player, action = self.script.pop(0)
        assert observation.observer == expected_player
        assert choice.kind == "optional"
        self.asked.append((observation.observer, choice.prompt))
        self.observations.append(observation)
        self.views.append(choice)
        return self._select(observation, choice, action, prefix="使用", names=frozenset({NULLIFY}))

    def _answer_duel(self, observation: Observation, choice: ChoiceView) -> Selection:
        assert self.duel_script, "policy was asked more times than scripted"
        expected_player, action = self.duel_script.pop(0)
        assert observation.observer == expected_player
        assert choice.kind == "optional"
        self.duel_asked.append((observation.observer, choice.prompt))
        self.duel_observations.append(observation)
        self.duel_views.append(choice)
        return self._select(observation, choice, action, prefix="打出", names=SLASH_FACES)

    def _answer_savage(self, observation: Observation, choice: ChoiceView) -> Selection:
        assert self.savage_script, "policy was asked more times than scripted"
        expected_player, action = self.savage_script.pop(0)
        assert observation.observer == expected_player
        assert choice.kind == "optional"
        self.savage_asked.append((observation.observer, choice.prompt))
        self.savage_observations.append(observation)
        self.savage_views.append(choice)
        return self._select(observation, choice, action, prefix="打出", names=SLASH_FACES)

    def _answer_archery(self, observation: Observation, choice: ChoiceView) -> Selection:
        assert self.archery_script, "policy was asked more times than scripted"
        expected_player, action = self.archery_script.pop(0)
        assert observation.observer == expected_player
        assert choice.kind == "optional"
        self.archery_asked.append((observation.observer, choice.prompt))
        self.archery_observations.append(observation)
        self.archery_views.append(choice)
        return self._select(observation, choice, action, prefix="打出", names=frozenset({EVADE}))

    def _answer_hidden(self, observation: Observation, choice: ChoiceView) -> Selection:
        assert self.hidden_script, "policy was asked more times than scripted"
        expected_player, index = self.hidden_script.pop(0)
        assert observation.observer == expected_player
        assert choice.kind == "options"
        self.hidden_asked.append((observation.observer, choice.prompt))
        self.hidden_observations.append(observation)
        self.hidden_views.append(choice)
        return pick(choice.options[index].handle)

    def _answer_harvest(self, observation: Observation, choice: ChoiceView) -> Selection:
        assert self.harvest_script, "policy was asked more times than scripted"
        expected_player, action = self.harvest_script.pop(0)
        assert observation.observer == expected_player
        assert choice.kind == "options"
        self.harvest_asked.append((observation.observer, choice.prompt))
        self.harvest_observations.append(observation)
        self.harvest_views.append(choice)
        if action == FORGED:
            return Selection("option", handle="d1:forged")
        assert isinstance(action, int)
        return pick(choice.options[action].handle)

    def _answer_fire_reveal(self, observation: Observation, choice: ChoiceView) -> Selection:
        assert self.fire_reveal_script, "policy was asked more times than scripted"
        expected_player, action = self.fire_reveal_script.pop(0)
        assert observation.observer == expected_player
        assert choice.kind == "options"
        self.fire_reveal_asked.append((observation.observer, choice.prompt))
        self.fire_reveal_views.append(choice)
        if action == FORGED:
            return Selection("option", handle="d1:forged")
        assert isinstance(action, int)
        return pick(choice.options[action].handle)

    def _answer_fire_discard(self, observation: Observation, choice: ChoiceView) -> Selection:
        assert self.fire_discard_script, "policy was asked more times than scripted"
        expected_player, action = self.fire_discard_script.pop(0)
        assert observation.observer == expected_player
        assert choice.kind == "optional"
        self.fire_discard_asked.append((observation.observer, choice.prompt))
        self.fire_discard_views.append(choice)
        if action is None:
            return Selection("none")
        inner = choice.children[0]
        assert inner.kind == "options"
        if action == FORGED:
            return Selection("some", items=(Selection("option", handle="d1:forged"),))
        assert isinstance(action, int)
        return Selection("some", items=(pick(inner.options[action].handle),))

    def _select(
        self,
        observation: Observation,
        choice: ChoiceView,
        action: CardId | str | None,
        *,
        prefix: str,
        names: frozenset[str],
    ) -> Selection:
        if action is None:
            return Selection("none")
        if action == FORGED:
            return Selection("some", items=(Selection("option", handle="d1:forged"),))
        assert isinstance(action, int)
        held = [
            card
            for card in self._state.hand(observation.observer)
            if self._state.cards[card].name in names
        ]
        index = held.index(action)
        inner = choice.children[0]
        assert inner.kind == "options"
        assert len(inner.options) == len(held)
        option = inner.options[index]
        assert option.label == f"{prefix}{describe(self._state.cards[action])}"
        return Selection("some", items=(pick(option.handle),))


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
    TrickResponder,
]:
    holder: list[TrickResponder] = []
    policy = ScriptedPolicy(lambda *args: holder[0](*args))
    runtime, rules, recorder, ids = _runtime(hands, policy=policy, seats=seats)
    responder = TrickResponder(runtime.state)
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
        "card_use.opened",
        "card.target",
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
    [nullification] = outcome.nullifications
    assert (nullification.user, nullification.card, nullification.effective) == (P2, used, True)
    trick_effect = outcome.effects[0]
    assert nullification.effect.target_effect == trick_effect.id
    assert trick_effect.use == outcome.use.id and trick_effect.target == P1
    assert trick_effect.order == 0
    assert outcome.use.logical == outcome.committed.logical
    assert (outcome.use.user, outcome.use.targets) == (P1, (P1,))
    ledger = rules.context.card_uses
    assert not ledger.is_pending(trick_effect)
    assert not ledger.is_pending(nullification.effect)
    assert ledger.use(outcome.use.id) == outcome.use
    assert ledger.effect(nullification.effect.id) == nullification.effect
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
        "card_use.opened",
        "card.target",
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
    first_use, second_use = outcome.nullifications
    assert [(item.user, item.card, item.effective) for item in outcome.nullifications] == [
        (P2, first, False),
        (P3, second, True),
    ]
    trick_effect = outcome.effects[0]
    assert first_use.effect.target_effect == trick_effect.id
    assert second_use.effect.target_effect == first_use.effect.id
    assert second_use.effect.target_effect != trick_effect.id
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
    first_use, second_use, third_use = outcome.nullifications
    assert [(item.user, item.card, item.effective) for item in outcome.nullifications] == [
        (P2, p2_nullify, True),
        (P1, p1_nullify, False),
        (P3, p3_nullify, True),
    ]
    trick_effect = outcome.effects[0]
    assert first_use.effect.target_effect == trick_effect.id
    assert second_use.effect.target_effect == first_use.effect.id
    assert third_use.effect.target_effect == second_use.effect.id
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
    [nullification] = outcome.nullifications
    assert (nullification.user, nullification.card, nullification.effective) == (P1, nullify, True)
    assert nullification.effect.target_effect == outcome.effects[0].id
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
    [nullification] = outcome.nullifications
    assert (nullification.user, nullification.card, nullification.effective) == (P2, second, True)
    assert nullification.effect.target_effect == outcome.effects[0].id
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
    first_use, second_use = outcome.nullifications
    assert [(item.user, item.card, item.effective) for item in outcome.nullifications] == [
        (P3, p3_nullify, False),
        (P2, p2_nullify, True),
    ]
    assert first_use.effect.target_effect == outcome.effects[0].id
    assert second_use.effect.target_effect == first_use.effect.id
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
    assert [event.timing for event in _events(recorder)] == [
        "cards_moved",
        "card_committed",
        "card_use.opened",
        "card.target",
    ]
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
        "card_use.opened",
        "card.target",
        "cards_moved",
        "card_committed",
        "card_use.opened",
    ]
    decisions = _decisions(recorder)
    assert [(record.player, record.accepted) for record in decisions] == [(P2, True), (P3, False)]
    assert decisions[1].rejection_reason and decisions[1].selected is not None
    count = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match="processing is not empty"):
        drive(runtime, rules.use_insight(P1, insight))
    assert len(recorder.records) == count


def test_insight_short_draw_pile_recycles_discard_below_existing_top() -> None:
    runtime, rules, recorder, ids = _runtime({1: (INSIGHT,), 2: ()})
    state = runtime.state
    enter_play(runtime, 1, 1)
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    top = deck[0]
    state.move_cards(deck[1:], ZoneRef(ZoneKind.DISCARD))
    discarded_before = set(deck[1:])
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == (top,)

    outcome = drive(runtime, rules.use_insight(P1, ids[1][0]))

    assert outcome.status is TrickUseStatus.DRAWN
    assert len(outcome.drawn) == 2 and outcome.drawn[0] == top
    assert outcome.drawn[1] in discarded_before
    assert state.hand(P1) == outcome.drawn
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (ids[1][0],)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []
    # The same seed and refill path produce the same trajectory.
    runtime2, rules2, _recorder2, ids2 = _runtime({1: (INSIGHT,), 2: ()})
    state2 = runtime2.state
    enter_play(runtime2, 1, 1)
    deck2 = state2.cards_in(ZoneRef(ZoneKind.DECK))
    state2.move_cards(deck2[1:], ZoneRef(ZoneKind.DISCARD))
    outcome2 = drive(runtime2, rules2.use_insight(P1, ids2[1][0]))
    assert outcome2.drawn == outcome.drawn
    assert state2.cards_in(ZoneRef(ZoneKind.DECK)) == state.cards_in(ZoneRef(ZoneKind.DECK))
    assert recorder.records and _recorder2.records


def test_insight_ends_game_in_draw_when_draw_and_discard_pools_cannot_supply_two() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (INSIGHT,), 2: ()},
        policy=ScriptedPolicy(lambda *_args: Selection("none")),
    )
    state = runtime.state
    insight = ids[1][0]
    enter_play(runtime, 1, 1)
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    state.move_cards(deck[1:], ZoneRef(ZoneKind.HAND, P2))
    remaining_deck = state.cards_in(ZoneRef(ZoneKind.DECK))

    outcome = drive(runtime, rules.use_insight(P1, insight))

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
    events = _events(recorder)
    assert [event.timing for event in events].count("game.draw") == 1
    assert not [event for event in events if event.timing == "cards_drawn"]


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


def test_duel_target_without_slash_face_takes_one_normal_damage_and_duel_discards() -> None:
    runtime, rules, recorder, ids = _runtime({1: (DUEL, PEACH), 2: (PEACH,)})
    state = runtime.state
    enter_play(runtime, 1, 1)
    duel, retained = ids[1]

    outcome = drive(runtime, rules.use_duel(P1, duel, P2))

    assert outcome.status is TrickUseStatus.DAMAGED
    assert (outcome.user, outcome.targets) == (P1, (P2,))
    assert outcome.committed.logical.name == DUEL
    assert outcome.committed.logical.operation is CardOperation.USE
    assert outcome.committed.logical.materials == (duel,)
    assert outcome.drawn == () and outcome.nullifications == () and outcome.duel_slashes == ()
    damage = outcome.damage
    assert damage is not None
    assert (damage.requested, damage.dealt, damage.nature) == (1, 1, DamageNature.NORMAL)
    assert (damage.hp_before, damage.hp_after_application, damage.hp_after_resolution) == (
        4,
        3,
        3,
    )
    assert damage.dying is None and damage.target_alive
    assert state.players[P2].health == 3 and state.players[P1].health == 4
    assert state.hand(P1) == (retained,)
    assert state.hand(P2) == (ids[2][0],)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (duel,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []
    assert _decisions(recorder) == []
    damage_event = next(event for event in _events(recorder) if event.timing == "damage.before")
    assert damage_event.actor == P1 and damage_event.targets == (P2,)
    assert damage_event.source_card == duel
    assert damage_event.payload["source"] == int(P1)
    assert damage_event.payload["target"] == int(P2)
    assert damage_event.payload["amount"] == 1
    assert damage_event.payload["nature"] == "normal"
    assert damage_event.payload["card"] == int(duel)


def test_duel_target_plays_a_slash_then_user_without_slash_takes_damage_from_target() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (DUEL, PEACH), 2: (SLASH, PEACH)}
    )
    state = runtime.state
    duel, p1_retained = ids[1]
    p2_slash, p2_retained = ids[2]
    responder.duel_script.extend([(P2, p2_slash)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_duel(P1, duel, P2))

    assert outcome.status is TrickUseStatus.DAMAGED
    assert (outcome.user, outcome.targets) == (P1, (P2,))
    assert [(item.player, item.card) for item in outcome.duel_slashes] == [(P2, p2_slash)]
    assert outcome.nullifications == ()
    damage = outcome.damage
    assert damage is not None
    assert (damage.requested, damage.dealt, damage.nature) == (1, 1, DamageNature.NORMAL)
    assert (damage.hp_before, damage.health_after) == (4, 3)
    assert state.players[P1].health == 3 and state.players[P2].health == 4
    assert state.hand(P1) == (p1_retained,)
    assert state.hand(P2) == (p2_retained,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (p2_slash, duel)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    # P1 has no Slash face at all, so only P2 was asked and no empty decision exists.
    assert responder.duel_asked == [(P2, "是否打出一张【杀】响应【决斗】？")]
    assert [record.player for record in _decisions(recorder)] == [P2]
    # The played Slash is a PLAY commitment, not a Slash use.
    commits = [event for event in _events(recorder) if event.timing == "card_committed"]
    assert [
        (event.actor, event.payload["name"], event.payload["operation"]) for event in commits
    ] == [
        (P1, DUEL, "use"),
        (P2, SLASH, "play"),
    ]
    damage_event = next(event for event in _events(recorder) if event.timing == "damage.before")
    assert damage_event.actor == P2 and damage_event.targets == (P1,)
    assert damage_event.source_card == duel
    assert damage_event.payload["source"] == int(P2)
    assert damage_event.payload["target"] == int(P1)
    assert damage_event.payload["nature"] == "normal"


def test_duel_user_plays_slash_after_target_and_target_fails_on_second_round() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime({1: (DUEL, SLASH), 2: (SLASH,)})
    state = runtime.state
    duel, user_slash = ids[1]
    target_slash = ids[2][0]
    responder.duel_script.extend([(P2, target_slash), (P1, user_slash)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_duel(P1, duel, P2))

    assert outcome.status is TrickUseStatus.DAMAGED
    assert [(item.player, item.card) for item in outcome.duel_slashes] == [
        (P2, target_slash),
        (P1, user_slash),
    ]
    damage = outcome.damage
    assert damage is not None
    assert (damage.requested, damage.dealt, damage.nature) == (1, 1, DamageNature.NORMAL)
    assert state.players[P2].health == 3 and state.players[P1].health == 4
    assert state.hand(P1) == () and state.hand(P2) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (target_slash, user_slash, duel)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert [player for player, _prompt in responder.duel_asked] == [P2, P1]
    damage_event = next(event for event in _events(recorder) if event.timing == "damage.before")
    assert damage_event.actor == P1 and damage_event.targets == (P2,)
    assert damage_event.payload["source"] == int(P1)
    assert damage_event.payload["target"] == int(P2)
    assert [record.player for record in _decisions(recorder)] == [P2, P1]


@pytest.mark.parametrize("face", [SLASH, FIRE_SLASH, THUNDER_SLASH])
def test_duel_accepts_every_slash_face_as_a_play_but_damage_stays_normal(face: str) -> None:
    runtime, rules, _recorder, ids, responder = _responder_runtime({1: (DUEL,), 2: (face,)})
    state = runtime.state
    duel = ids[1][0]
    played_card = ids[2][0]
    responder.duel_script.extend([(P2, played_card)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_duel(P1, duel, P2))

    assert outcome.status is TrickUseStatus.DAMAGED
    assert [(item.player, item.card) for item in outcome.duel_slashes] == [(P2, played_card)]
    damage = outcome.damage
    assert damage is not None
    assert (damage.requested, damage.dealt, damage.nature) == (1, 1, DamageNature.NORMAL)
    assert state.players[P1].health == 3 and state.players[P2].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (played_card, duel)
    assert responder.duel_views[0].children[0].prompt == "请选择要打出的【杀】"


def test_duel_target_options_offer_only_own_held_slash_faces_and_decline_keeps_hand() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (DUEL, PEACH), 2: (EVADE, SLASH, FIRE_SLASH, THUNDER_SLASH)}
    )
    state = runtime.state
    duel, p1_retained = ids[1]
    evade, normal, fire, thunder = ids[2]
    responder.duel_script.extend([(P2, None)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_duel(P1, duel, P2))

    assert outcome.status is TrickUseStatus.DAMAGED and outcome.duel_slashes == ()
    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert state.hand(P2) == (evade, normal, fire, thunder)
    assert state.players[P2].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (duel,)
    inner = responder.duel_views[0].children[0]
    assert inner.prompt == "请选择要打出的【杀】"
    assert [option.label for option in inner.options] == [
        f"打出{describe(state.cards[normal])}",
        f"打出{describe(state.cards[fire])}",
        f"打出{describe(state.cards[thunder])}",
    ]
    observation = responder.duel_observations[0]
    own = next(player for player in observation.players if player.id == P2)
    assert own.hand is not None
    assert [card.id for card in own.hand] == [evade, normal, fire, thunder]
    other = next(player for player in observation.players if player.id == P1)
    assert other.hand is None and other.hand_count == 1
    decisions = _decisions(recorder)
    assert [(record.player, record.selected) for record in decisions] == [(P2, Selection("none"))]
    assert state.hand(P1) == (p1_retained,)


def test_nullify_cancels_duel_before_any_slash_request_or_damage() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (DUEL,), 2: (SLASH,), 3: (NULLIFY,)}
    )
    state = runtime.state
    duel = ids[1][0]
    p2_slash = ids[2][0]
    nullify = ids[3][0]
    responder.script.extend([(P3, nullify)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_duel(P1, duel, P2))

    assert outcome.status is TrickUseStatus.NULLIFIED
    assert (outcome.user, outcome.targets) == (P1, (P2,))
    assert outcome.damage is None and outcome.duel_slashes == ()
    [nullification] = outcome.nullifications
    assert (nullification.user, nullification.card, nullification.effective) == (P3, nullify, True)
    trick_effect = outcome.effects[0]
    assert nullification.effect.target_effect == trick_effect.id
    assert trick_effect.target == P2 and trick_effect.use == outcome.use.id
    assert outcome.use.targets == (P2,)
    assert state.hand(P2) == (p2_slash,)
    assert state.players[P2].health == 4 and state.players[P1].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (nullify, duel)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert responder.duel_asked == [] and responder.duel_views == []
    assert [record.player for record in _decisions(recorder)] == [P3]
    assert "damage.before" not in [event.timing for event in _events(recorder)]


def test_two_level_nullification_restores_duel_before_its_slash_prompts() -> None:
    runtime, rules, _recorder, ids, responder = _responder_runtime(
        {1: (DUEL,), 2: (NULLIFY, SLASH), 3: (NULLIFY,)}
    )
    state = runtime.state
    duel = ids[1][0]
    p2_nullify, p2_slash = ids[2]
    p3_nullify = ids[3][0]
    responder.script.extend([(P2, p2_nullify), (P3, p3_nullify)])
    responder.duel_script.extend([(P2, p2_slash)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_duel(P1, duel, P2))

    assert outcome.status is TrickUseStatus.DAMAGED
    first_use, second_use = outcome.nullifications
    assert [(item.user, item.card, item.effective) for item in outcome.nullifications] == [
        (P2, p2_nullify, False),
        (P3, p3_nullify, True),
    ]
    assert first_use.effect.target_effect == outcome.effects[0].id
    assert second_use.effect.target_effect == first_use.effect.id
    assert [(item.player, item.card) for item in outcome.duel_slashes] == [(P2, p2_slash)]
    damage = outcome.damage
    assert damage is not None and damage.nature is DamageNature.NORMAL
    assert state.players[P1].health == 3 and state.players[P2].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        p3_nullify,
        p2_nullify,
        p2_slash,
        duel,
    )
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert responder.asked == [
        (P2, "是否使用一张【无懈可击】抵消【决斗】？"),
        (P3, "是否使用一张【无懈可击】抵消【无懈可击】？"),
    ]
    assert [player for player, _prompt in responder.duel_asked] == [P2]


def test_duel_plays_and_damage_do_not_consume_slash_limit_or_wine() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (WINE, DUEL, SLASH, SLASH), 2: (SLASH,)}
    )
    basic = BasicCardRules(runtime)
    state = runtime.state
    wine, duel, played_slash, used_slash = ids[1]
    target_slash = ids[2][0]
    responder.duel_script.extend([(P2, target_slash), (P1, played_slash)])
    enter_play(runtime, 1, 1)

    assert drive(runtime, basic.use_wine(P1, wine)).status is BasicUseStatus.WINE_ARMED
    duel_outcome = drive(runtime, rules.use_duel(P1, duel, P2))

    assert duel_outcome.status is TrickUseStatus.DAMAGED and duel_outcome.damage is not None
    assert (duel_outcome.damage.requested, duel_outcome.damage.dealt) == (1, 1)
    assert duel_outcome.damage.nature is DamageNature.NORMAL
    assert state.players[P2].health == 3

    hit = drive(runtime, basic.use_slash(P1, used_slash, P2))

    assert hit.status is BasicUseStatus.DAMAGED and hit.damage is not None
    assert (hit.wine_bonus, hit.damage.requested, hit.damage.dealt) == (1, 2, 2)
    assert state.players[P2].health == 1
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        wine,
        target_slash,
        played_slash,
        duel,
        used_slash,
    )
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    contexts = [record.context for record in _decisions(recorder)]
    assert contexts == [DUEL_REASON, DUEL_REASON]


def test_duel_forged_slash_answer_is_rejected_after_commit_without_damage() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime({1: (DUEL,), 2: (SLASH,)})
    state = runtime.state
    duel = ids[1][0]
    held = ids[2][0]
    responder.duel_script.extend([(P2, FORGED)])
    enter_play(runtime, 1, 1)

    with pytest.raises(DecisionRejectedError):
        drive(runtime, rules.use_duel(P1, duel, P2))

    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (duel,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.hand(P2) == (held,)
    assert state.players[P2].health == 4 and state.players[P1].health == 4
    assert [event.timing for event in _events(recorder)] == [
        "cards_moved",
        "card_committed",
        "card_use.opened",
        "card.target",
    ]
    [decision] = _decisions(recorder)
    assert decision.player == P2 and not decision.accepted and decision.rejection_reason
    assert decision.selected is not None and decision.context == DUEL_REASON
    count = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match="processing is not empty"):
        drive(runtime, rules.use_duel(P1, duel, P2))
    assert len(recorder.records) == count


def test_duel_lethal_damage_enters_production_dying_and_still_discards_duel() -> None:
    runtime, rules, recorder, ids = _runtime({1: (DUEL, PEACH), 2: (PEACH,)})
    state = runtime.state
    state.players[P2].health = 1
    enter_play(runtime, 1, 1)
    duel, rescue_peach = ids[1]

    outcome = drive(runtime, rules.use_duel(P1, duel, P2))

    assert outcome.status is TrickUseStatus.DAMAGED and outcome.damage is not None
    damage = outcome.damage
    assert (damage.requested, damage.dealt, damage.hp_after_application) == (1, 1, 0)
    assert (damage.hp_after_resolution, damage.health_after, damage.target_alive) == (1, 1, True)
    dying = damage.dying
    assert dying is not None and dying.rescued and not dying.died
    assert (dying.target, dying.source, dying.entered_at_health) == (P2, P1, 0)
    assert [(item.rescuer, item.card) for item in dying.rescues] == [(P1, rescue_peach)]
    assert state.players[P2].alive and state.players[P2].health == 1
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (rescue_peach, duel)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    commits = [event for event in _events(recorder) if event.timing == "card_committed"]
    assert [
        (event.actor, event.payload["name"], event.payload["operation"]) for event in commits
    ] == [
        (P1, DUEL, "use"),
        (P1, PEACH, "use"),
    ]


@pytest.mark.parametrize(
    ("method", "message"),
    [
        ("wrong-phase", "own entered play phase"),
        ("wrong-player", "own entered play phase"),
        ("wrong-hand", "not in the user's hand"),
        ("wrong-face", "does not accept the physical card face"),
        ("self-target", "another living player with positive health"),
        ("dead-target", "another living player with positive health"),
        ("unknown-target", "another living player with positive health"),
        ("unknown-card", "unknown physical card"),
    ],
)
def test_illegal_duel_requests_are_rejected_before_movement_and_leave_no_records(
    method: str, message: str
) -> None:
    runtime, rules, recorder, ids = _runtime({1: (DUEL, PEACH), 2: (DUEL,)})
    state = runtime.state
    duel, peach = ids[1]
    other_duel = ids[2][0]
    enter_play(runtime, 1, 1)
    target: PlayerId = P2
    if method == "wrong-phase":
        state.current_phase = "discard"
        program = rules.use_duel(P1, duel, P2)
    elif method == "wrong-player":
        program = rules.use_duel(P2, other_duel, P1)
    elif method == "wrong-hand":
        program = rules.use_duel(P1, other_duel, P2)
    elif method == "wrong-face":
        program = rules.use_duel(P1, peach, P2)
    elif method == "self-target":
        program = rules.use_duel(P1, duel, P1)
    elif method == "dead-target":
        state.players[P2].alive = False
        program = rules.use_duel(P1, duel, P2)
    elif method == "unknown-target":
        target = PlayerId(99)
        program = rules.use_duel(P1, duel, target)
    else:
        program = rules.use_duel(P1, CardId(999), P2)
    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match=message):
        drive(runtime, program)
    assert state.snapshot() == before and len(recorder.records) == initial_records
    assert state.hand(P1) == (duel, peach)
    assert state.hand(P2) == (other_duel,)


def test_duel_has_no_base_distance_limit() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (DUEL,), 2: (), 3: (PEACH,)}, seats=(1, 2, 3))
    state = runtime.state
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_duel(P1, ids[1][0], P3))

    assert outcome.status is TrickUseStatus.DAMAGED and outcome.damage is not None
    assert outcome.damage.dealt == 1
    assert state.players[P3].health == 3


def test_savage_hits_every_other_living_player_and_discards_trick() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SAVAGE, PEACH), 2: (PEACH,), 3: (PEACH,)})
    state = runtime.state
    enter_play(runtime, 1, 1)
    savage, retained = ids[1]
    p2_card = ids[2][0]
    p3_card = ids[3][0]

    outcome = drive(runtime, rules.use_savage(P1, savage))

    assert outcome.status is TrickUseStatus.RESOLVED
    assert (outcome.user, outcome.targets) == (P1, (P2, P3))
    assert outcome.committed.logical.name == SAVAGE
    assert outcome.committed.logical.operation is CardOperation.USE
    assert outcome.committed.logical.materials == (savage,)
    assert not outcome.committed.logical.virtual
    assert outcome.nullifications == ()
    assert outcome.use.targets == (P2, P3) and outcome.use.user == P1
    assert [effect.target for effect in outcome.effects] == [P2, P3]
    assert [effect.order for effect in outcome.effects] == [0, 1]
    assert all(effect.use == outcome.use.id for effect in outcome.effects)
    assert [(result.target, result.canceled, result.slash) for result in outcome.results] == [
        (P2, False, None),
        (P3, False, None),
    ]
    for result in outcome.results:
        damage = result.damage
        assert damage is not None
        assert (damage.requested, damage.dealt, damage.nature) == (1, 1, DamageNature.NORMAL)
        assert (damage.hp_before, damage.hp_after_application, damage.health_after) == (4, 3, 3)
        assert damage.dying is None and damage.target_alive
    assert state.players[P1].health == 4
    assert state.players[P2].health == 3 and state.players[P3].health == 3
    assert state.hand(P1) == (retained,) and state.hand(P2) == (p2_card,)
    assert state.hand(P3) == (p3_card,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (savage,)
    assert state.invariant_violations() == []
    assert _decisions(recorder) == []
    ledger = rules.context.card_uses
    assert all(
        ledger.effect(effect.id) == effect and not ledger.is_pending(effect)
        for effect in outcome.effects
    )
    damage_events = [event for event in _events(recorder) if event.timing == "damage.before"]
    assert [(event.actor, event.targets, event.source_card) for event in damage_events] == [
        (P1, (P2,), savage),
        (P1, (P3,), savage),
    ]
    assert all(
        event.payload["source"] == int(P1)
        and event.payload["nature"] == "normal"
        and event.payload["card"] == int(savage)
        for event in damage_events
    )


def test_savage_targets_skip_dead_and_wrap_from_next_living_seat() -> None:
    runtime, rules, _recorder, ids = _runtime(
        {1: (PEACH,), 2: (), 3: (SAVAGE,), 4: (PEACH,)}, seats=(1, 2, 3, 4)
    )
    state = runtime.state
    state.players[P2].alive = False
    enter_play(runtime, 3, 1)

    outcome = drive(runtime, rules.use_savage(P3, ids[3][0]))

    assert outcome.user == P3 and outcome.targets == (P4, P1)
    assert [effect.target for effect in outcome.effects] == [P4, P1]
    assert [effect.order for effect in outcome.effects] == [0, 1]
    assert [result.target for result in outcome.results] == [P4, P1]
    assert state.players[P4].health == 3 and state.players[P1].health == 3
    assert state.players[P2].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (ids[3][0],)


@pytest.mark.parametrize("face", [SLASH, FIRE_SLASH, THUNDER_SLASH])
def test_savage_accepts_every_slash_face_as_a_play_and_other_target_takes_damage(
    face: str,
) -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (SAVAGE,), 2: (face, PEACH), 3: (PEACH,)}
    )
    state = runtime.state
    savage = ids[1][0]
    played, p2_retained = ids[2]
    p3_card = ids[3][0]
    responder.savage_script.extend([(P2, played)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_savage(P1, savage))

    assert outcome.status is TrickUseStatus.RESOLVED
    played_result, hit_result = outcome.results
    assert (
        played_result.target,
        played_result.canceled,
        played_result.slash,
        played_result.damage,
    ) == (P2, False, played, None)
    assert hit_result.target == P3 and hit_result.canceled is False
    assert hit_result.slash is None and hit_result.damage is not None
    assert hit_result.damage.dealt == 1 and state.players[P3].health == 3
    assert state.players[P2].health == 4
    assert state.hand(P1) == ()
    assert state.hand(P2) == (p2_retained,) and state.hand(P3) == (p3_card,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (played, savage)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert responder.savage_asked == [(P2, "是否打出一张【杀】响应【南蛮入侵】？")]
    decisions = _decisions(recorder)
    assert [record.player for record in decisions] == [P2]
    assert decisions[0].context == SAVAGE_REASON
    commits = [event for event in _events(recorder) if event.timing == "card_committed"]
    assert [
        (event.actor, event.payload["name"], event.payload["operation"]) for event in commits
    ] == [(P1, SAVAGE, "use"), (P2, face, "play")]
    observation = responder.savage_observations[0]
    assert observation.observer == P2 and observation.active_player == P1
    inner = responder.savage_views[0].children[0]
    assert inner.prompt == SAVAGE_PROMPT
    assert [option.label for option in inner.options] == [f"打出{describe(state.cards[played])}"]


def test_savage_decliner_keeps_slash_and_takes_damage_while_other_target_plays() -> None:
    runtime, rules, _recorder, ids, responder = _responder_runtime(
        {1: (SAVAGE,), 2: (SLASH, PEACH), 3: (SLASH,)}
    )
    state = runtime.state
    savage = ids[1][0]
    p2_slash, p2_keep = ids[2]
    p3_slash = ids[3][0]
    responder.savage_script.extend([(P2, None), (P3, p3_slash)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_savage(P1, savage))

    first, second = outcome.results
    assert first.target == P2 and first.canceled is False and first.slash is None
    assert first.damage is not None and first.damage.dealt == 1
    assert second.target == P3 and second.slash == p3_slash and second.damage is None
    assert state.players[P2].health == 3 and state.players[P3].health == 4
    assert state.hand(P2) == (p2_slash, p2_keep) and state.hand(P3) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (p3_slash, savage)
    assert [record.player for record in _decisions(_recorder)] == [P2, P3]
    assert [record.context for record in _decisions(_recorder)] == [
        SAVAGE_REASON,
        SAVAGE_REASON,
    ]


def test_savage_per_target_nullification_cancels_only_that_target() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (SAVAGE,), 2: (PEACH,), 3: (NULLIFY, SLASH), 4: (PEACH,)},
        seats=(1, 2, 3, 4),
    )
    state = runtime.state
    savage = ids[1][0]
    p3_nullify, p3_slash = ids[3]
    responder.script.extend([(P3, p3_nullify)])
    responder.savage_script.extend([(P3, p3_slash)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_savage(P1, savage))

    assert outcome.targets == (P2, P3, P4)
    canceled, played, hit = outcome.results
    assert canceled.target == P2 and canceled.canceled is True
    assert canceled.slash is None and canceled.damage is None
    assert played.target == P3 and played.canceled is False and played.slash == p3_slash
    assert played.damage is None
    assert hit.target == P4 and hit.damage is not None and hit.damage.dealt == 1
    assert state.players[P2].health == 4 and state.players[P3].health == 4
    assert state.players[P4].health == 3
    [nullification] = outcome.nullifications
    assert (nullification.user, nullification.card, nullification.effective) == (
        P3,
        p3_nullify,
        True,
    )
    assert nullification.effect.target_effect == outcome.effects[0].id
    ledger = rules.context.card_uses
    assert not ledger.is_pending(nullification.effect)
    assert all(not ledger.is_pending(effect) for effect in outcome.effects)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (p3_nullify, p3_slash, savage)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.hand(P3) == ()
    assert responder.asked == [(P3, "是否使用一张【无懈可击】抵消【南蛮入侵】？")]
    # Canceled P2 was never asked for a Slash; only P3 played one.
    assert responder.savage_asked == [(P3, "是否打出一张【杀】响应【南蛮入侵】？")]
    assert [record.player for record in _decisions(recorder)] == [P3, P3]
    assert [record.context for record in _decisions(recorder)] == [
        NULLIFY_REASON,
        SAVAGE_REASON,
    ]


def test_savage_separate_target_effects_open_independent_nullification_windows() -> None:
    runtime, rules, _recorder, ids, responder = _responder_runtime(
        {1: (SAVAGE, NULLIFY), 2: (), 3: (NULLIFY, SLASH)}
    )
    state = runtime.state
    savage, p1_nullify = ids[1]
    p3_nullify, p3_slash = ids[3]
    responder.script.extend([(P1, p1_nullify), (P3, None), (P3, p3_nullify)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_savage(P1, savage))

    assert outcome.targets == (P2, P3)
    assert [(result.target, result.canceled) for result in outcome.results] == [
        (P2, True),
        (P3, True),
    ]
    assert [result.slash for result in outcome.results] == [None, None]
    assert [result.damage for result in outcome.results] == [None, None]
    assert [
        (item.user, item.card, item.effective, item.effect.target_effect)
        for item in outcome.nullifications
    ] == [
        (P1, p1_nullify, True, outcome.effects[0].id),
        (P3, p3_nullify, True, outcome.effects[1].id),
    ]
    assert state.players[P2].health == 4 and state.players[P3].health == 4
    assert state.hand(P3) == (p3_slash,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (p1_nullify, p3_nullify, savage)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert responder.savage_asked == []


def test_savage_nested_nullification_restores_one_target_while_later_target_resolves() -> None:
    runtime, rules, _recorder, ids, responder = _responder_runtime(
        {1: (SAVAGE,), 2: (), 3: (NULLIFY,), 4: (NULLIFY, SLASH)},
        seats=(1, 2, 3, 4),
    )
    state = runtime.state
    savage = ids[1][0]
    p3_nullify = ids[3][0]
    p4_nullify, p4_slash = ids[4]
    responder.script.extend([(P3, p3_nullify), (P4, p4_nullify)])
    responder.savage_script.extend([(P4, p4_slash)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_savage(P1, savage))

    first, second, third = outcome.results
    assert (first.target, first.canceled) == (P2, False)
    assert first.damage is not None and first.damage.dealt == 1
    assert (second.target, second.canceled) == (P3, False)
    assert second.damage is not None and second.damage.dealt == 1
    assert (third.target, third.canceled) == (P4, False)
    assert third.slash == p4_slash and third.damage is None
    outer, inner = outcome.nullifications
    assert (outer.user, outer.card, outer.effective) == (P3, p3_nullify, False)
    assert outer.effect.target_effect == outcome.effects[0].id
    assert (inner.user, inner.card, inner.effective) == (P4, p4_nullify, True)
    assert inner.effect.target_effect == outer.effect.id
    assert state.players[P2].health == 3 and state.players[P3].health == 3
    assert state.players[P4].health == 4
    # Innermost nullification discards first, then the outer one; P4's played
    # Slash settles to discard before the trick itself.
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        p4_nullify,
        p3_nullify,
        p4_slash,
        savage,
    )
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()


def test_savage_damage_and_played_slashes_do_not_use_slash_limit_or_wine() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (WINE, SAVAGE, SLASH), 2: (SLASH,), 3: (PEACH,)}
    )
    basic = BasicCardRules(runtime)
    state = runtime.state
    wine, savage, slash = ids[1]
    p2_slash = ids[2][0]
    responder.savage_script.extend([(P2, p2_slash)])
    enter_play(runtime, 1, 1)

    assert drive(runtime, basic.use_wine(P1, wine)).status is BasicUseStatus.WINE_ARMED
    savage_outcome = drive(runtime, rules.use_savage(P1, savage))

    assert savage_outcome.status is TrickUseStatus.RESOLVED
    p2_result, p3_result = savage_outcome.results
    assert p2_result.slash == p2_slash and p2_result.damage is None
    assert p3_result.damage is not None
    assert (p3_result.damage.requested, p3_result.damage.dealt) == (1, 1)
    assert p3_result.damage.nature is DamageNature.NORMAL
    assert state.players[P2].health == 4 and state.players[P3].health == 3

    hit = drive(runtime, basic.use_slash(P1, slash, P2))

    assert hit.status is BasicUseStatus.DAMAGED and hit.damage is not None
    assert (hit.wine_bonus, hit.damage.requested, hit.damage.dealt) == (1, 2, 2)
    assert state.players[P2].health == 2
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (wine, p2_slash, savage, slash)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert [record.context for record in _decisions(recorder)] == [SAVAGE_REASON]


def test_savage_lethal_damage_dies_and_remaining_target_still_resolves() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SAVAGE,), 2: (), 3: (SLASH,)})
    state = runtime.state
    state.players[P2].health = 1
    enter_play(runtime, 1, 1)
    savage = ids[1][0]
    p3_slash = ids[3][0]

    outcome = drive(runtime, rules.use_savage(P1, savage))

    died, played = outcome.results
    assert died.target == P2 and died.slash is None and died.damage is not None
    damage = died.damage
    assert (damage.hp_after_application, damage.hp_after_resolution) == (0, 0)
    assert not damage.target_alive
    dying = damage.dying
    assert dying is not None and dying.died and not dying.rescued
    assert (dying.target, dying.source, dying.entered_at_health) == (P2, P1, 0)
    assert not state.players[P2].alive
    assert played.target == P3 and played.slash == p3_slash and played.damage is None
    assert state.players[P3].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (p3_slash, savage)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    events = _events(recorder)
    assert any(event.timing == "death" and event.targets == (P2,) for event in events)
    assert [record.player for record in _decisions(recorder)] == [P3]
    assert [record.context for record in _decisions(recorder)] == [SAVAGE_REASON]


def test_savage_forged_slash_answer_is_rejected_after_commit_without_damage() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime({1: (SAVAGE,), 2: (SLASH,)})
    state = runtime.state
    savage = ids[1][0]
    held = ids[2][0]
    responder.savage_script.extend([(P2, FORGED)])
    enter_play(runtime, 1, 1)

    with pytest.raises(DecisionRejectedError):
        drive(runtime, rules.use_savage(P1, savage))

    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (savage,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.hand(P2) == (held,)
    assert state.players[P2].health == 4 and state.players[P1].health == 4
    assert [event.timing for event in _events(recorder)] == [
        "cards_moved",
        "card_committed",
        "card_use.opened",
        "card.target",
        "card.target",
    ]
    [decision] = _decisions(recorder)
    assert decision.player == P2 and not decision.accepted and decision.rejection_reason
    assert decision.context == SAVAGE_REASON
    count = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match="processing is not empty"):
        drive(runtime, rules.use_savage(P1, savage))
    assert len(recorder.records) == count


@pytest.mark.parametrize(
    ("method", "message"),
    [
        ("wrong-phase", "own entered play phase"),
        ("wrong-player", "own entered play phase"),
        ("wrong-hand", "not in the user's hand"),
        ("wrong-face", "does not accept the physical card face"),
        ("unknown-card", "unknown physical card"),
        ("no-targets", "needs at least one other living player"),
    ],
)
def test_illegal_savage_requests_are_rejected_before_movement_and_leave_no_records(
    method: str, message: str
) -> None:
    runtime, rules, recorder, ids = _runtime({1: (SAVAGE, PEACH), 2: (SAVAGE,)})
    state = runtime.state
    savage, peach = ids[1]
    other_savage = ids[2][0]
    enter_play(runtime, 1, 1)
    if method == "wrong-phase":
        state.current_phase = "discard"
        program = rules.use_savage(P1, savage)
    elif method == "wrong-player":
        program = rules.use_savage(P2, other_savage)
    elif method == "wrong-hand":
        program = rules.use_savage(P1, other_savage)
    elif method == "wrong-face":
        program = rules.use_savage(P1, peach)
    elif method == "unknown-card":
        program = rules.use_savage(P1, CardId(999))
    else:
        state.players[P2].alive = False
        state.players[P3].alive = False
        program = rules.use_savage(P1, savage)
    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match=message):
        drive(runtime, program)
    assert state.snapshot() == before and len(recorder.records) == initial_records
    assert state.hand(P1) == (savage, peach)
    assert state.hand(P2) == (other_savage,)


def test_peach_garden_heals_living_players_from_user_and_skips_full_health() -> None:
    runtime, rules, recorder, ids = _runtime({1: (PEACH_GARDEN, PEACH), 2: (PEACH,), 3: (PEACH,)})
    state = runtime.state
    state.players[P1].health = 3
    state.players[P2].health = 4
    state.players[P3].health = 2
    enter_play(runtime, 1, 1)
    garden, retained = ids[1]
    p2_card = ids[2][0]
    p3_card = ids[3][0]

    outcome = drive(runtime, rules.use_peach_garden(P1, garden))

    assert outcome.status is TrickUseStatus.RESOLVED
    assert (outcome.user, outcome.targets) == (P1, (P1, P2, P3))
    assert outcome.committed.logical.name == PEACH_GARDEN
    assert outcome.committed.logical.operation is CardOperation.USE
    assert outcome.committed.logical.materials == (garden,)
    assert not outcome.committed.logical.virtual
    assert outcome.nullifications == ()
    assert outcome.use.targets == (P1, P2, P3) and outcome.use.user == P1
    assert [effect.target for effect in outcome.effects] == [P1, P2, P3]
    assert [effect.order for effect in outcome.effects] == [0, 1, 2]
    assert all(effect.use == outcome.use.id for effect in outcome.effects)
    assert [(result.target, result.canceled) for result in outcome.results] == [
        (P1, False),
        (P2, False),
        (P3, False),
    ]
    first, full, third = outcome.results
    assert first.recovery is not None
    assert (
        first.recovery.target,
        first.recovery.requested,
        first.recovery.health_before,
        first.recovery.health_after,
        first.recovery.recovered,
    ) == (P1, 1, 3, 4, 1)
    assert full.recovery is None
    assert third.recovery is not None
    assert (third.recovery.health_before, third.recovery.health_after) == (2, 3)
    assert (state.players[P1].health, state.players[P2].health, state.players[P3].health) == (
        4,
        4,
        3,
    )
    assert state.hand(P1) == (retained,) and state.hand(P2) == (p2_card,)
    assert state.hand(P3) == (p3_card,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (garden,)
    assert state.invariant_violations() == []
    assert _decisions(recorder) == []
    healed = [event for event in _events(recorder) if event.timing == "healed"]
    assert [
        (
            event.actor,
            event.targets,
            event.payload["before"],
            event.payload["after"],
            event.payload["recovered"],
        )
        for event in healed
    ] == [(P1, (P1,), 3, 4, 1), (P1, (P3,), 2, 3, 1)]
    ledger = rules.context.card_uses
    assert all(
        ledger.effect(effect.id) == effect and not ledger.is_pending(effect)
        for effect in outcome.effects
    )


def test_peach_garden_targets_start_at_user_and_wrap_skipping_dead() -> None:
    runtime, rules, _recorder, ids = _runtime(
        {1: (PEACH,), 2: (), 3: (PEACH_GARDEN,), 4: (PEACH,)}, seats=(1, 2, 3, 4)
    )
    state = runtime.state
    state.players[P1].health = 2
    state.players[P2].alive = False
    state.players[P3].health = 3
    state.players[P4].health = 1
    enter_play(runtime, 3, 1)

    outcome = drive(runtime, rules.use_peach_garden(P3, ids[3][0]))

    assert outcome.targets == (P3, P4, P1)
    assert [effect.target for effect in outcome.effects] == [P3, P4, P1]
    assert [result.target for result in outcome.results] == [P3, P4, P1]
    assert (state.players[P3].health, state.players[P4].health, state.players[P1].health) == (
        4,
        2,
        3,
    )
    assert state.players[P2].health == 4 and not state.players[P2].alive
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (ids[3][0],)


def test_peach_garden_at_full_health_is_legal_and_heals_nothing() -> None:
    runtime, rules, recorder, ids = _runtime({1: (PEACH_GARDEN,), 2: ()}, seats=(1, 2))
    state = runtime.state
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_peach_garden(P1, ids[1][0]))

    assert outcome.status is TrickUseStatus.RESOLVED
    assert outcome.targets == (P1, P2)
    assert [result.recovery for result in outcome.results] == [None, None]
    assert [result.canceled for result in outcome.results] == [False, False]
    assert (state.players[P1].health, state.players[P2].health) == (4, 4)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (ids[1][0],)
    assert [event for event in _events(recorder) if event.timing == "healed"] == []


def test_peach_garden_per_target_nullification_cancels_only_that_targets_healing() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (PEACH_GARDEN,), 2: (NULLIFY,), 3: ()}
    )
    state = runtime.state
    state.players[P1].health = 2
    state.players[P2].health = 3
    state.players[P3].health = 1
    garden = ids[1][0]
    p2_nullify = ids[2][0]
    responder.script.extend([(P2, p2_nullify)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_peach_garden(P1, garden))

    assert outcome.targets == (P1, P2, P3)
    canceled, healed_p2, healed_p3 = outcome.results
    assert canceled.target == P1 and canceled.canceled is True and canceled.recovery is None
    assert healed_p2.target == P2 and healed_p2.canceled is False
    assert healed_p2.recovery is not None and healed_p2.recovery.recovered == 1
    assert healed_p3.target == P3 and healed_p3.canceled is False
    assert healed_p3.recovery is not None and healed_p3.recovery.recovered == 1
    assert (state.players[P1].health, state.players[P2].health, state.players[P3].health) == (
        2,
        4,
        2,
    )
    [nullification] = outcome.nullifications
    assert (nullification.user, nullification.card, nullification.effective) == (
        P2,
        p2_nullify,
        True,
    )
    assert nullification.effect.target_effect == outcome.effects[0].id
    assert state.hand(P2) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (p2_nullify, garden)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert responder.asked == [(P2, "是否使用一张【无懈可击】抵消【桃园结义】？")]
    [decision] = _decisions(recorder)
    assert decision.player == P2 and decision.accepted and decision.context == NULLIFY_REASON
    healed = [event for event in _events(recorder) if event.timing == "healed"]
    assert [event.targets for event in healed] == [(P2,), (P3,)]


@pytest.mark.parametrize(
    ("method", "message"),
    [
        ("wrong-phase", "own entered play phase"),
        ("wrong-player", "own entered play phase"),
        ("wrong-hand", "not in the user's hand"),
        ("wrong-face", "does not accept the physical card face"),
        ("unknown-card", "unknown physical card"),
    ],
)
def test_illegal_peach_garden_requests_are_rejected_before_movement_and_leave_no_records(
    method: str, message: str
) -> None:
    runtime, rules, recorder, ids = _runtime({1: (PEACH_GARDEN, PEACH), 2: (PEACH,)})
    state = runtime.state
    garden, peach = ids[1]
    other_peach = ids[2][0]
    enter_play(runtime, 1, 1)
    if method == "wrong-phase":
        state.current_phase = "discard"
        program = rules.use_peach_garden(P1, garden)
    elif method == "wrong-player":
        program = rules.use_peach_garden(P2, other_peach)
    elif method == "wrong-hand":
        program = rules.use_peach_garden(P1, other_peach)
    elif method == "wrong-face":
        program = rules.use_peach_garden(P1, peach)
    else:
        program = rules.use_peach_garden(P1, CardId(999))
    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match=message):
        drive(runtime, program)
    assert state.snapshot() == before and len(recorder.records) == initial_records
    assert state.hand(P1) == (garden, peach)
    assert state.hand(P2) == (other_peach,)


def test_archery_hits_every_other_living_player_and_discards_trick() -> None:
    runtime, rules, recorder, ids = _runtime({1: (ARCHERY, PEACH), 2: (PEACH,), 3: (PEACH,)})
    state = runtime.state
    enter_play(runtime, 1, 1)
    archery, retained = ids[1]
    p2_card = ids[2][0]
    p3_card = ids[3][0]

    outcome = drive(runtime, rules.use_archery(P1, archery))

    assert outcome.status is TrickUseStatus.RESOLVED
    assert (outcome.user, outcome.targets) == (P1, (P2, P3))
    assert outcome.committed.logical.name == ARCHERY
    assert outcome.committed.logical.operation is CardOperation.USE
    assert outcome.committed.logical.materials == (archery,)
    assert outcome.nullifications == ()
    assert outcome.use.targets == (P2, P3) and outcome.use.user == P1
    assert [effect.target for effect in outcome.effects] == [P2, P3]
    assert [effect.order for effect in outcome.effects] == [0, 1]
    assert all(effect.use == outcome.use.id for effect in outcome.effects)
    assert [(result.target, result.canceled, result.evade) for result in outcome.results] == [
        (P2, False, None),
        (P3, False, None),
    ]
    for result in outcome.results:
        damage = result.damage
        assert damage is not None
        assert (damage.requested, damage.dealt, damage.nature) == (1, 1, DamageNature.NORMAL)
        assert (damage.hp_before, damage.hp_after_application, damage.health_after) == (4, 3, 3)
        assert damage.dying is None and damage.target_alive
    assert state.players[P1].health == 4
    assert state.players[P2].health == 3 and state.players[P3].health == 3
    assert state.hand(P1) == (retained,) and state.hand(P2) == (p2_card,)
    assert state.hand(P3) == (p3_card,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (archery,)
    assert state.invariant_violations() == []
    assert _decisions(recorder) == []
    assert outcome.use.resolution is not None and outcome.effects[0].resolution is not None
    damage_events = [event for event in _events(recorder) if event.timing == "damage.before"]
    assert [(event.actor, event.targets, event.source_card) for event in damage_events] == [
        (P1, (P2,), archery),
        (P1, (P3,), archery),
    ]
    ledger = rules.context.card_uses
    assert all(
        ledger.effect(effect.id) == effect and not ledger.is_pending(effect)
        for effect in outcome.effects
    )


def test_archery_target_plays_evade_and_other_decliner_takes_damage() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (ARCHERY,), 2: (EVADE, PEACH), 3: (EVADE, PEACH)}
    )
    state = runtime.state
    archery = ids[1][0]
    p2_evade, p2_keep = ids[2]
    p3_evade, p3_keep = ids[3]
    responder.archery_script.extend([(P2, p2_evade), (P3, None)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_archery(P1, archery))

    played, hit = outcome.results
    assert played.target == P2 and played.canceled is False
    assert played.evade == p2_evade and played.damage is None
    assert hit.target == P3 and hit.canceled is False and hit.evade is None
    assert hit.damage is not None and hit.damage.dealt == 1
    assert state.players[P2].health == 4 and state.players[P3].health == 3
    assert state.hand(P1) == ()
    assert state.hand(P2) == (p2_keep,) and state.hand(P3) == (p3_evade, p3_keep)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (p2_evade, archery)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert responder.archery_asked == [
        (P2, "是否打出一张【闪】响应【万箭齐发】？"),
        (P3, "是否打出一张【闪】响应【万箭齐发】？"),
    ]
    assert [record.player for record in _decisions(recorder)] == [P2, P3]
    assert [record.context for record in _decisions(recorder)] == [
        ARCHERY_REASON,
        ARCHERY_REASON,
    ]
    commits = [event for event in _events(recorder) if event.timing == "card_committed"]
    assert [
        (event.actor, event.payload["name"], event.payload["operation"]) for event in commits
    ] == [(P1, ARCHERY, "use"), (P2, EVADE, "play")]
    observation = responder.archery_observations[0]
    assert observation.observer == P2
    inner = responder.archery_views[0].children[0]
    assert inner.prompt == "请选择要打出的【闪】"
    assert [option.label for option in inner.options] == [f"打出{describe(state.cards[p2_evade])}"]


def test_archery_targets_skip_dead_and_wrap_from_next_living_seat() -> None:
    runtime, rules, _recorder, ids = _runtime(
        {1: (PEACH,), 2: (), 3: (ARCHERY,), 4: (PEACH,)}, seats=(1, 2, 3, 4)
    )
    state = runtime.state
    state.players[P2].alive = False
    enter_play(runtime, 3, 1)

    outcome = drive(runtime, rules.use_archery(P3, ids[3][0]))

    assert outcome.user == P3 and outcome.targets == (P4, P1)
    assert [effect.target for effect in outcome.effects] == [P4, P1]
    assert [result.target for result in outcome.results] == [P4, P1]
    assert state.players[P4].health == 3 and state.players[P1].health == 3
    assert state.players[P2].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (ids[3][0],)


def test_archery_per_target_nullification_cancels_only_that_targets_effect() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (ARCHERY,), 2: (EVADE,), 3: (NULLIFY,)}
    )
    state = runtime.state
    archery = ids[1][0]
    p2_evade = ids[2][0]
    p3_nullify = ids[3][0]
    responder.script.extend([(P3, p3_nullify)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_archery(P1, archery))

    assert outcome.targets == (P2, P3)
    canceled, hit = outcome.results
    assert canceled.target == P2 and canceled.canceled is True
    assert canceled.evade is None and canceled.damage is None
    assert hit.target == P3 and hit.canceled is False and hit.evade is None
    assert hit.damage is not None and hit.damage.dealt == 1
    assert state.players[P2].health == 4 and state.players[P3].health == 3
    assert state.hand(P2) == (p2_evade,) and state.hand(P3) == ()
    [nullification] = outcome.nullifications
    assert (nullification.user, nullification.card, nullification.effective) == (
        P3,
        p3_nullify,
        True,
    )
    assert nullification.effect.target_effect == outcome.effects[0].id
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (p3_nullify, archery)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert responder.asked == [(P3, "是否使用一张【无懈可击】抵消【万箭齐发】？")]
    assert responder.archery_asked == []
    assert [record.player for record in _decisions(recorder)] == [P3]
    assert [record.context for record in _decisions(recorder)] == [NULLIFY_REASON]


def test_archery_lethal_damage_dies_and_remaining_target_still_resolves() -> None:
    runtime, rules, recorder, ids = _runtime({1: (ARCHERY,), 2: (), 3: (EVADE,)})
    state = runtime.state
    state.players[P2].health = 1
    enter_play(runtime, 1, 1)
    archery = ids[1][0]
    p3_evade = ids[3][0]

    outcome = drive(runtime, rules.use_archery(P1, archery))

    died, escaped = outcome.results
    assert died.target == P2 and died.evade is None and died.damage is not None
    assert (died.damage.hp_after_application, died.damage.hp_after_resolution) == (0, 0)
    assert not died.damage.target_alive
    dying = died.damage.dying
    assert dying is not None and dying.died and not dying.rescued
    assert not state.players[P2].alive
    assert escaped.target == P3 and escaped.evade == p3_evade and escaped.damage is None
    assert state.players[P3].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (p3_evade, archery)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert any(event.timing == "death" and event.targets == (P2,) for event in _events(recorder))
    assert [record.player for record in _decisions(recorder)] == [P3]
    assert [record.context for record in _decisions(recorder)] == [ARCHERY_REASON]


def test_archery_forged_evade_answer_is_rejected_after_commit_without_damage() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime({1: (ARCHERY,), 2: (EVADE,)})
    state = runtime.state
    archery = ids[1][0]
    held = ids[2][0]
    responder.archery_script.extend([(P2, FORGED)])
    enter_play(runtime, 1, 1)

    with pytest.raises(DecisionRejectedError):
        drive(runtime, rules.use_archery(P1, archery))

    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (archery,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.hand(P2) == (held,)
    assert state.players[P2].health == 4 and state.players[P1].health == 4
    assert [event.timing for event in _events(recorder)] == [
        "cards_moved",
        "card_committed",
        "card_use.opened",
        "card.target",
        "card.target",
    ]
    assert rules.context.resolutions.stack == ()
    [decision] = _decisions(recorder)
    assert decision.player == P2 and not decision.accepted and decision.rejection_reason
    assert decision.context == ARCHERY_REASON
    count = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match="processing is not empty"):
        drive(runtime, rules.use_archery(P1, archery))
    assert len(recorder.records) == count


def test_archery_damage_and_evades_do_not_consume_slash_limit_or_wine() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (WINE, ARCHERY, SLASH), 2: (EVADE,), 3: (PEACH,)}
    )
    basic = BasicCardRules(runtime)
    state = runtime.state
    wine, archery, slash = ids[1]
    p2_evade = ids[2][0]
    responder.archery_script.extend([(P2, p2_evade)])
    enter_play(runtime, 1, 1)

    assert drive(runtime, basic.use_wine(P1, wine)).status is BasicUseStatus.WINE_ARMED
    archery_outcome = drive(runtime, rules.use_archery(P1, archery))

    assert archery_outcome.status is TrickUseStatus.RESOLVED
    p2_result, p3_result = archery_outcome.results
    assert p2_result.evade == p2_evade and p2_result.damage is None
    assert p3_result.damage is not None
    assert (p3_result.damage.requested, p3_result.damage.dealt) == (1, 1)
    assert p3_result.damage.nature is DamageNature.NORMAL
    assert state.players[P2].health == 4 and state.players[P3].health == 3

    hit = drive(runtime, basic.use_slash(P1, slash, P2))

    assert hit.status is BasicUseStatus.DAMAGED and hit.damage is not None
    assert (hit.wine_bonus, hit.damage.requested, hit.damage.dealt) == (1, 2, 2)
    assert state.players[P2].health == 2
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (wine, p2_evade, archery, slash)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert [record.context for record in _decisions(recorder)] == [ARCHERY_REASON]


@pytest.mark.parametrize(
    ("method", "message"),
    [
        ("wrong-phase", "own entered play phase"),
        ("wrong-player", "own entered play phase"),
        ("wrong-hand", "not in the user's hand"),
        ("wrong-face", "does not accept the physical card face"),
        ("unknown-card", "unknown physical card"),
        ("no-targets", "needs at least one other living player"),
    ],
)
def test_illegal_archery_requests_are_rejected_before_movement_and_leave_no_records(
    method: str, message: str
) -> None:
    runtime, rules, recorder, ids = _runtime({1: (ARCHERY, PEACH), 2: (PEACH,)})
    state = runtime.state
    archery, peach = ids[1]
    other_peach = ids[2][0]
    enter_play(runtime, 1, 1)
    if method == "wrong-phase":
        state.current_phase = "discard"
        program = rules.use_archery(P1, archery)
    elif method == "wrong-player":
        program = rules.use_archery(P2, other_peach)
    elif method == "wrong-hand":
        program = rules.use_archery(P1, other_peach)
    elif method == "wrong-face":
        program = rules.use_archery(P1, peach)
    elif method == "unknown-card":
        program = rules.use_archery(P1, CardId(999))
    else:
        state.players[P2].alive = False
        state.players[P3].alive = False
        program = rules.use_archery(P1, archery)
    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match=message):
        drive(runtime, program)
    assert state.snapshot() == before and len(recorder.records) == initial_records
    assert state.hand(P1) == (archery, peach)
    assert state.hand(P2) == (other_peach,)


def test_successive_uses_allocate_distinct_use_and_effect_identities() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (INSIGHT, INSIGHT), 2: ()})
    enter_play(runtime, 1, 1)
    first_insight, second_insight = ids[1]

    first = drive(runtime, rules.use_insight(P1, first_insight))
    second = drive(runtime, rules.use_insight(P1, second_insight))

    assert (first.use.id, first.effects[0].id) == (CardUseId(1), CardEffectId(1))
    assert (second.use.id, second.effects[0].id) == (CardUseId(2), CardEffectId(2))
    ledger = rules.context.card_uses
    assert not ledger.is_pending(first.effects[0])
    assert not ledger.is_pending(second.effects[0])
    assert ledger.use(first.use.id) == first.use
    assert ledger.effect(second.effects[0].id) == second.effects[0]


def test_card_use_identity_allocation_is_deterministic_across_identical_runs() -> None:
    def run() -> tuple[CardUseId, CardEffectId]:
        runtime, rules, _recorder, ids = _runtime({1: (INSIGHT,), 2: ()})

        enter_play(runtime, 1, 1)
        outcome = drive(runtime, rules.use_insight(P1, ids[1][0]))
        return outcome.use.id, outcome.effects[0].id

    assert run() == run() == (CardUseId(1), CardEffectId(1))


def test_dismantle_discards_one_hidden_target_hand_card_with_identical_labels() -> None:
    seen: list[tuple[Observation, DecisionRequest, ChoiceView]] = []

    def inspect(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        seen.append((observation, request, view))
        assert observation.observer == P1
        assert request.context.reason == DISMANTLE_REASON
        assert view.kind == "options"
        assert view.prompt == "请选择要弃置的目标区域内一张牌"
        assert [option.label for option in view.options] == [
            "目标的一张暗置手牌",
            "目标的一张暗置手牌",
        ]
        target_view = next(player for player in observation.players if player.id == P3)
        assert target_view.hand is None and target_view.hand_count == 2
        return pick(view.options[1].handle)

    runtime, rules, recorder, ids = _runtime(
        {1: (DISMANTLE, PEACH), 3: (SLASH, PEACH)},
        policy=ScriptedPolicy(inspect),
        seats=(1, 2, 3, 4),
    )
    state = runtime.state
    enter_play(runtime, 1, 1)
    dismantle, retained = ids[1]
    p3_slash, p3_peach = ids[3]

    outcome = drive(runtime, rules.use_dismantle(P1, dismantle, P3))

    assert len(seen) == 1
    assert outcome.status is TrickUseStatus.DISCARDED
    assert (outcome.user, outcome.targets) == (P1, (P3,))
    assert outcome.committed.logical.name == DISMANTLE
    assert outcome.committed.logical.operation is CardOperation.USE
    assert outcome.committed.logical.materials == (dismantle,)
    assert outcome.chosen == p3_peach
    assert outcome.nullifications == ()
    assert outcome.use.targets == (P3,) and outcome.use.user == P1
    assert len(outcome.effects) == 1
    assert outcome.effects[0].target == P3 and outcome.effects[0].order == 0
    assert outcome.use.resolution is not None and outcome.effects[0].resolution is not None
    assert state.hand(P1) == (retained,)
    assert state.hand(P3) == (p3_slash,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (p3_peach, dismantle)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []
    ledger = rules.context.card_uses
    assert not ledger.is_pending(outcome.effects[0])
    [decision] = _decisions(recorder)
    assert decision.player == P1 and decision.accepted and decision.context == DISMANTLE_REASON
    commits = [event for event in _events(recorder) if event.timing == "card_committed"]
    assert [
        (event.actor, event.payload["name"], event.payload["operation"]) for event in commits
    ] == [(P1, DISMANTLE, "use")]


def test_snatch_gains_one_hidden_target_hand_card_at_base_distance_one() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SNATCH, PEACH), 2: (SLASH, EVADE)})
    state = runtime.state
    enter_play(runtime, 1, 1)
    snatch, retained = ids[1]
    p2_slash, p2_evade = ids[2]

    outcome = drive(runtime, rules.use_snatch(P1, snatch, P2))

    assert outcome.status is TrickUseStatus.GAINED
    assert (outcome.user, outcome.targets) == (P1, (P2,))
    assert outcome.committed.logical.name == SNATCH
    assert outcome.committed.logical.operation is CardOperation.USE
    assert outcome.committed.logical.materials == (snatch,)
    assert outcome.chosen == p2_slash
    assert outcome.nullifications == ()
    assert state.hand(P1) == (retained, p2_slash)
    assert state.hand(P2) == (p2_evade,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (snatch,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []
    [decision] = _decisions(recorder)
    assert decision.player == P1 and decision.accepted and decision.context == SNATCH_REASON
    ledger = rules.context.card_uses
    assert not ledger.is_pending(outcome.effects[0])


def test_snatch_requires_base_distance_one_around_living_circle() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (SNATCH, PEACH), 2: (PEACH,), 3: (PEACH,)}, seats=(1, 2, 3, 4)
    )
    state = runtime.state
    enter_play(runtime, 1, 1)
    snatch, retained = ids[1]
    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match="distance one"):
        drive(runtime, rules.use_snatch(P1, snatch, P3))
    assert state.snapshot() == before and len(recorder.records) == initial_records

    state.players[P2].alive = False
    outcome = drive(runtime, rules.use_snatch(P1, snatch, P3))

    assert outcome.status is TrickUseStatus.GAINED
    assert outcome.targets == (P3,)
    assert outcome.chosen == ids[3][0]
    assert state.hand(P3) == ()
    assert state.hand(P1) == (retained, ids[3][0])


def test_dismantle_nullification_cancels_without_any_hidden_choice() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (DISMANTLE,), 2: (NULLIFY,), 3: (SLASH,)}
    )
    state = runtime.state
    dismantle = ids[1][0]
    p2_nullify = ids[2][0]
    p3_slash = ids[3][0]
    responder.script.extend([(P2, p2_nullify)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_dismantle(P1, dismantle, P3))

    assert outcome.status is TrickUseStatus.NULLIFIED
    assert outcome.chosen is None and outcome.targets == (P3,)
    [nullification] = outcome.nullifications
    assert (nullification.user, nullification.card, nullification.effective) == (
        P2,
        p2_nullify,
        True,
    )
    assert nullification.effect.target_effect == outcome.effects[0].id
    assert state.hand(P3) == (p3_slash,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (p2_nullify, dismantle)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert responder.asked == [(P2, "是否使用一张【无懈可击】抵消【过河拆桥】？")]
    assert responder.hidden_asked == []
    assert [record.player for record in _decisions(recorder)] == [P2]
    assert [record.context for record in _decisions(recorder)] == [NULLIFY_REASON]


def test_dismantle_nested_nullification_restores_hidden_choice_and_discard() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (DISMANTLE,), 2: (NULLIFY, SLASH), 3: (NULLIFY,)}
    )
    state = runtime.state
    dismantle = ids[1][0]
    p2_nullify, p2_slash = ids[2]
    p3_nullify = ids[3][0]
    responder.script.extend([(P2, p2_nullify), (P3, p3_nullify)])
    responder.hidden_script.extend([(P1, 0)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_dismantle(P1, dismantle, P2))

    assert outcome.status is TrickUseStatus.DISCARDED
    assert outcome.chosen == p2_slash
    outer, inner = outcome.nullifications
    assert (outer.user, outer.card, outer.effective) == (P2, p2_nullify, False)
    assert outer.effect.target_effect == outcome.effects[0].id
    assert (inner.user, inner.card, inner.effective) == (P3, p3_nullify, True)
    assert inner.effect.target_effect == outer.effect.id
    assert state.hand(P2) == () and state.hand(P3) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        p3_nullify,
        p2_nullify,
        p2_slash,
        dismantle,
    )
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert responder.hidden_asked == [(P1, "请选择要弃置的目标区域内一张牌")]
    hidden_observation = responder.hidden_observations[0]
    assert hidden_observation.observer == P1
    p2_view = next(player for player in hidden_observation.players if player.id == P2)
    assert p2_view.hand is None and p2_view.hand_count == 1
    hidden_view = responder.hidden_views[0]
    assert [option.label for option in hidden_view.options] == ["目标的一张暗置手牌"]
    assert [record.context for record in _decisions(recorder)] == [
        NULLIFY_REASON,
        NULLIFY_REASON,
        DISMANTLE_REASON,
    ]


def test_dismantle_resolves_with_no_card_when_failed_nullification_emptied_target_hand() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (DISMANTLE,), 2: (NULLIFY,), 3: (NULLIFY,)}
    )
    state = runtime.state
    dismantle = ids[1][0]
    p2_nullify = ids[2][0]
    p3_nullify = ids[3][0]
    responder.script.extend([(P2, p2_nullify), (P3, p3_nullify)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_dismantle(P1, dismantle, P2))

    assert outcome.status is TrickUseStatus.NO_CARD
    assert outcome.chosen is None and outcome.targets == (P2,)
    outer, inner = outcome.nullifications
    assert (outer.user, outer.card, outer.effective) == (P2, p2_nullify, False)
    assert (inner.user, inner.card, inner.effective) == (P3, p3_nullify, True)
    assert state.hand(P2) == () and state.hand(P3) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (p3_nullify, p2_nullify, dismantle)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert responder.hidden_asked == []
    assert [record.player for record in _decisions(recorder)] == [P2, P3]
    assert [record.context for record in _decisions(recorder)] == [
        NULLIFY_REASON,
        NULLIFY_REASON,
    ]


def test_snatch_forged_hidden_choice_is_rejected_after_commit() -> None:
    def forged(*_args: Any) -> Selection:
        return Selection("option", handle="d1:forged")

    runtime, rules, recorder, ids = _runtime(
        {1: (SNATCH,), 2: (SLASH,)}, policy=ScriptedPolicy(forged)
    )
    state = runtime.state
    snatch = ids[1][0]
    held = ids[2][0]
    enter_play(runtime, 1, 1)

    with pytest.raises(DecisionRejectedError):
        drive(runtime, rules.use_snatch(P1, snatch, P2))

    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (snatch,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.hand(P2) == (held,)
    assert state.hand(P1) == ()
    assert [event.timing for event in _events(recorder)] == [
        "cards_moved",
        "card_committed",
        "card_use.opened",
        "card.target",
    ]
    assert rules.context.resolutions.stack == ()
    [decision] = _decisions(recorder)
    assert decision.player == P1 and not decision.accepted and decision.rejection_reason
    assert decision.context == SNATCH_REASON
    count = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match="processing is not empty"):
        drive(runtime, rules.use_snatch(P1, snatch, P2))
    assert len(recorder.records) == count


_ILLEGAL_HAND_TRICK_CASES = [
    (trick, method, message)
    for trick in (DISMANTLE, SNATCH)
    for method, message in [
        ("wrong-phase", "own entered play phase"),
        ("wrong-player", "own entered play phase"),
        ("wrong-hand", "not in the user's hand"),
        ("wrong-face", "does not accept the physical card face"),
        ("unknown-card", "unknown physical card"),
        ("self-target", "target must be another living player with positive health"),
        ("dead-target", "target must be another living player with positive health"),
        ("unknown-target", "target must be another living player with positive health"),
        ("no-card-target", "hand, equipment or judgment zone"),
    ]
] + [(SNATCH, "far-target", "distance one")]


@pytest.mark.parametrize(("trick", "method", "message"), _ILLEGAL_HAND_TRICK_CASES)
def test_illegal_hand_trick_requests_are_rejected_before_movement_and_leave_no_records(
    trick: str, method: str, message: str
) -> None:
    hands: dict[int, tuple[str, ...]] = (
        {1: (trick, PEACH), 3: (PEACH,)}
        if method == "no-card-target"
        else {1: (trick, PEACH), 2: (PEACH,), 3: (PEACH,)}
    )
    runtime, rules, recorder, ids = _runtime(hands, seats=(1, 2, 3, 4))
    state = runtime.state
    card, peach = ids[1]
    p3_peach = ids[3][0]
    use = rules.use_dismantle if trick == DISMANTLE else rules.use_snatch
    enter_play(runtime, 1, 1)
    if method == "wrong-phase":
        state.current_phase = "discard"
        program = use(P1, card, P2)
    elif method == "wrong-player":
        program = use(P2, ids[2][0], P3)
    elif method == "wrong-hand":
        program = use(P1, ids[2][0], P2)
    elif method == "wrong-face":
        program = use(P1, peach, P2)
    elif method == "unknown-card":
        program = use(P1, CardId(999), P2)
    elif method == "self-target":
        program = use(P1, card, P1)
    elif method == "dead-target":
        state.players[P2].alive = False
        program = use(P1, card, P2)
    elif method == "unknown-target":
        program = use(P1, card, PlayerId(99))
    elif method == "no-card-target":
        program = use(P1, card, P2)
    else:
        program = use(P1, card, P3)
    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match=message):
        drive(runtime, program)
    assert state.snapshot() == before and len(recorder.records) == initial_records
    assert state.hand(P1) == (card, peach)
    assert state.hand(P3) == (p3_peach,)
    if method != "no-card-target":
        assert state.hand(P2) == (ids[2][0],)


def test_harvest_reveals_one_card_per_living_player_and_each_gains_one_in_seat_order() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (HARVEST, PEACH), 2: (PEACH,), 3: (PEACH,)}
    )
    state = runtime.state
    harvest, retained = ids[1]
    p2_peach, p3_peach = ids[2][0], ids[3][0]
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))
    revealed = deck_before[:3]
    responder.harvest_script.extend([(P1, 1), (P2, 1), (P3, 0)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_harvest(P1, harvest))

    assert outcome.status is TrickUseStatus.HARVESTED
    assert (outcome.user, outcome.targets) == (P1, (P1, P2, P3))
    assert outcome.revealed == revealed
    assert [(item.target, item.canceled, item.chosen) for item in outcome.results] == [
        (P1, False, revealed[1]),
        (P2, False, revealed[2]),
        (P3, False, revealed[0]),
    ]
    assert state.hand(P1) == (retained, revealed[1])
    assert state.hand(P2) == (p2_peach, revealed[2])
    assert state.hand(P3) == (p3_peach, revealed[0])
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before[3:]
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (harvest,)
    assert state.invariant_violations() == []
    assert outcome.use.targets == (P1, P2, P3)
    assert outcome.use.resolution == ResolutionId(1)
    assert [effect.resolution for effect in outcome.effects] == [
        ResolutionId(2),
        ResolutionId(3),
        ResolutionId(4),
    ]
    resolutions = rules.context.resolutions
    assert resolutions.stack == ()
    for effect in outcome.effects:
        frame = resolutions.get(cast(ResolutionId, effect.resolution))
        assert frame.kind == "card_effect" and frame.parent == ResolutionId(1)
    assert [record.player for record in _decisions(recorder)] == [P1, P2, P3]
    assert [record.context for record in _decisions(recorder)] == [HARVEST_REASON] * 3
    assert [view.kind for view in responder.harvest_views] == ["options"] * 3
    assert [option.label for option in responder.harvest_views[0].options] == [
        describe(state.cards[card]) for card in revealed
    ]
    assert [option.label for option in responder.harvest_views[1].options] == [
        describe(state.cards[card]) for card in (revealed[0], revealed[2])
    ]
    assert [option.label for option in responder.harvest_views[2].options] == [
        describe(state.cards[revealed[0]])
    ]


def test_harvest_recycles_discard_at_bottom_and_keeps_existing_top_card() -> None:
    runtime, rules, _recorder, ids, responder = _responder_runtime({1: (HARVEST,), 2: (), 3: ()})
    state = runtime.state
    harvest = ids[1][0]
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    top = deck[0]
    state.move_cards(deck[1:], ZoneRef(ZoneKind.DISCARD))
    recycled_pool = set(deck[1:])
    responder.harvest_script.extend([(P1, 0), (P2, 0), (P3, 0)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_harvest(P1, harvest))

    assert outcome.targets == (P1, P2, P3)
    assert len(outcome.revealed) == 3 and outcome.revealed[0] == top
    assert set(outcome.revealed[1:]) <= recycled_pool
    assert state.hand(P1) == (top,)
    assert state.hand(P2) == (outcome.revealed[1],)
    assert state.hand(P3) == (outcome.revealed[2],)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (harvest,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_harvest_skips_dead_players_when_revealing_and_targeting() -> None:
    runtime, rules, _recorder, ids, responder = _responder_runtime(
        {1: (HARVEST,), 3: (PEACH,)}, seats=(1, 2, 3)
    )
    state = runtime.state
    harvest = ids[1][0]
    p3_peach = ids[3][0]
    state.players[P2].alive = False
    revealed = state.cards_in(ZoneRef(ZoneKind.DECK))[:2]
    responder.harvest_script.extend([(P1, 1), (P3, 0)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_harvest(P1, harvest))

    assert outcome.targets == (P1, P3)
    assert outcome.revealed == revealed
    assert [(item.target, item.chosen) for item in outcome.results] == [
        (P1, revealed[1]),
        (P3, revealed[0]),
    ]
    assert state.hand(P1) == (revealed[1],)
    assert state.hand(P3) == (p3_peach, revealed[0])
    assert state.hand(P2) == ()
    assert responder.harvest_asked == [
        (P1, "请选择要获得的一张亮出的牌"),
        (P3, "请选择要获得的一张亮出的牌"),
    ]


def test_harvest_nullification_cancels_one_target_and_discards_leftover_revealed_card() -> None:
    runtime, rules, _recorder, ids, responder = _responder_runtime(
        {1: (HARVEST, PEACH), 2: (NULLIFY, PEACH)}, seats=(1, 2)
    )
    state = runtime.state
    harvest = ids[1][0]
    nullify = ids[2][0]
    p2_peach = ids[2][1]
    revealed = state.cards_in(ZoneRef(ZoneKind.DECK))[:2]
    responder.script.append((P2, nullify))
    responder.harvest_script.append((P2, 0))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_harvest(P1, harvest))

    assert outcome.status is TrickUseStatus.HARVESTED
    assert outcome.revealed == revealed
    assert [(item.target, item.canceled, item.chosen) for item in outcome.results] == [
        (P1, True, None),
        (P2, False, revealed[0]),
    ]
    [nullification] = outcome.nullifications
    assert (nullification.user, nullification.card, nullification.effective) == (
        P2,
        nullify,
        True,
    )
    assert nullification.effect.target_effect == outcome.effects[0].id
    assert state.hand(P1) == (ids[1][1],)
    assert state.hand(P2) == (p2_peach, revealed[0])
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (nullify, revealed[1], harvest)
    assert responder.harvest_asked == [(P2, "请选择要获得的一张亮出的牌")]
    assert rules.context.resolutions.stack == ()


def test_harvest_forged_choice_is_rejected_after_commit_and_reveal() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (HARVEST,), 2: (PEACH,)}, seats=(1, 2)
    )
    state = runtime.state
    harvest = ids[1][0]
    revealed = state.cards_in(ZoneRef(ZoneKind.DECK))[:2]
    responder.harvest_script.append((P1, FORGED))
    enter_play(runtime, 1, 1)

    with pytest.raises(DecisionRejectedError):
        drive(runtime, rules.use_harvest(P1, harvest))

    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (harvest, *revealed)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert rules.context.resolutions.stack == ()
    [decision] = _decisions(recorder)
    assert decision.player == P1 and not decision.accepted
    assert decision.context == HARVEST_REASON
    count = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match="processing is not empty"):
        drive(runtime, rules.use_harvest(P1, harvest))
    assert len(recorder.records) == count


_HARVEST_ILLEGAL_CASES = [
    ("wrong-phase", "own entered play phase"),
    ("wrong-player", "own entered play phase"),
    ("wrong-hand", "not in the user's hand"),
    ("wrong-face", "does not accept the physical card face"),
    ("unknown-card", "unknown physical card"),
]


@pytest.mark.parametrize(("method", "message"), _HARVEST_ILLEGAL_CASES)
def test_illegal_harvest_requests_are_rejected_before_movement_and_leave_no_records(
    method: str, message: str
) -> None:
    runtime, rules, recorder, ids = _runtime({1: (HARVEST, PEACH), 2: (PEACH,)}, seats=(1, 2, 3, 4))
    state = runtime.state
    card, peach = ids[1]
    enter_play(runtime, 1, 1)
    if method == "wrong-phase":
        state.current_phase = "discard"
        program = rules.use_harvest(P1, card)
    elif method == "wrong-player":
        program = rules.use_harvest(P2, ids[2][0])
    elif method == "wrong-hand":
        program = rules.use_harvest(P1, ids[2][0])
    elif method == "wrong-face":
        program = rules.use_harvest(P1, peach)
    elif method == "unknown-card":
        program = rules.use_harvest(P1, CardId(999))
    else:
        program = rules.use_harvest(P1, card)
    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match=message):
        drive(runtime, program)
    assert state.snapshot() == before and len(recorder.records) == initial_records
    assert state.hand(P1) == (card, peach)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()


def test_harvest_short_deck_commits_card_then_ends_game_in_draw() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (HARVEST, PEACH), 2: (PEACH,)},
        seats=(1, 2, 3, 4),
    )
    state = runtime.state
    card, peach = ids[1]
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    state.move_cards(deck[2:], ZoneRef(ZoneKind.HAND, P2))
    remaining_deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_harvest(P1, card))

    assert outcome == GameDraw(
        reason="draw_piles_insufficient",
        requested_cards=4,
        available_cards=2,
        purpose="standard_military.tricks/Harvest reveals top cards",
    )
    assert runtime.terminal == outcome
    assert state.hand(P1) == (peach,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (card,)
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == remaining_deck
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert [event.timing for event in _events(recorder)].count("game.draw") == 1


def test_fire_attack_reveals_target_card_and_discards_same_suit_for_fire_damage() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (FIRE_ATTACK, SLASH, PEACH), 2: (SLASH, PEACH)}
    )
    state = runtime.state
    fire, slash1, peach1 = ids[1]
    slash2, peach2 = ids[2]
    assert state.cards[slash1].suit == state.cards[slash2].suit
    responder.fire_reveal_script.append((P2, 0))
    responder.fire_discard_script.append((P1, 0))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_fire_attack(P1, fire, P2))

    assert outcome.status is TrickUseStatus.DAMAGED
    assert (outcome.user, outcome.targets) == (P1, (P2,))
    assert (outcome.revealed, outcome.discarded) == (slash2, slash1)
    assert outcome.nullifications == ()
    damage = outcome.damage
    assert damage is not None
    assert (damage.requested, damage.dealt, damage.nature) == (1, 1, DamageNature.FIRE)
    assert state.players[P2].health == 3
    assert state.hand(P2) == (slash2, peach2)
    assert state.hand(P1) == (peach1,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (slash1, fire)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []
    reveal_events = [event for event in _events(recorder) if event.timing == "card_revealed"]
    assert len(reveal_events) == 1
    reveal_event = reveal_events[0]
    assert reveal_event.actor == P2 and reveal_event.source_card == slash2
    revealed_card = state.cards[slash2]
    assert reveal_event.payload == {
        "player": int(P2),
        "card": int(slash2),
        "name": revealed_card.name,
        "suit": revealed_card.suit,
        "rank": revealed_card.rank,
        "reason": "standard_military.tricks/Fire-Attack reveal",
    }
    assert [record.context for record in _decisions(recorder)] == [
        FIRE_REVEAL_REASON,
        FIRE_DISCARD_REASON,
    ]
    assert responder.fire_reveal_asked == [(P2, "请选择要展示的一张手牌")]
    assert [view.kind for view in responder.fire_discard_views] == ["optional"]
    discard_view = responder.fire_discard_views[0]
    assert describe(state.cards[slash2]) in discard_view.prompt
    child = discard_view.children[0]
    assert [option.label for option in child.options] == [
        describe(state.cards[slash1]),
        describe(state.cards[peach1]),
    ]
    assert outcome.use.resolution == ResolutionId(1)
    assert outcome.effects[0].resolution == ResolutionId(2)
    resolutions = rules.context.resolutions
    assert resolutions.stack == ()
    assert resolutions.lineage(ResolutionId(3)) == (
        Resolution(ResolutionId(1), "card_use", None),
        Resolution(ResolutionId(2), "card_effect", ResolutionId(1)),
        Resolution(ResolutionId(3), "damage", ResolutionId(2)),
    )


def test_fire_attack_user_may_decline_matching_suit_discard_and_deal_no_damage() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (FIRE_ATTACK, SLASH, PEACH), 2: (SLASH, PEACH)}
    )
    state = runtime.state
    fire, slash1, peach1 = ids[1]
    slash2, peach2 = ids[2]
    responder.fire_reveal_script.append((P2, 0))
    responder.fire_discard_script.append((P1, None))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_fire_attack(P1, fire, P2))

    assert outcome.status is TrickUseStatus.REVEALED
    assert outcome.revealed == slash2
    assert outcome.discarded is None and outcome.damage is None
    assert state.players[P2].health == 4
    assert state.hand(P1) == (slash1, peach1)
    assert state.hand(P2) == (slash2, peach2)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (fire,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert [record.context for record in _decisions(recorder)] == [
        FIRE_REVEAL_REASON,
        FIRE_DISCARD_REASON,
    ]
    assert len(responder.fire_discard_asked) == 1
    assert responder.fire_discard_asked[0][0] == P1
    assert describe(state.cards[slash2]) in responder.fire_discard_asked[0][1]


def test_fire_attack_without_matching_suit_skips_discard_decision() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (FIRE_ATTACK, PEACH), 2: (DUEL, PEACH)}
    )
    state = runtime.state
    fire, peach1 = ids[1]
    duel, _peach2 = ids[2]
    assert state.cards[duel].suit != state.cards[peach1].suit
    responder.fire_reveal_script.append((P2, 0))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_fire_attack(P1, fire, P2))

    assert outcome.status is TrickUseStatus.REVEALED
    assert outcome.revealed == duel
    assert outcome.discarded is None and outcome.damage is None
    assert responder.fire_discard_asked == []
    assert [record.context for record in _decisions(recorder)] == [FIRE_REVEAL_REASON]
    assert state.hand(P1) == (peach1,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (fire,)


def test_fire_attack_may_target_self_with_hand_and_deal_self_fire_damage() -> None:
    runtime, rules, _recorder, ids, responder = _responder_runtime({1: (FIRE_ATTACK, SLASH)})
    state = runtime.state
    fire, slash = ids[1]
    responder.fire_reveal_script.append((P1, 0))
    responder.fire_discard_script.append((P1, 0))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_fire_attack(P1, fire, P1))

    assert outcome.status is TrickUseStatus.DAMAGED
    assert (outcome.revealed, outcome.discarded) == (slash, slash)
    assert outcome.damage is not None and outcome.damage.nature is DamageNature.FIRE
    assert state.players[P1].health == 3
    assert state.hand(P1) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (slash, fire)


def test_fire_attack_nullification_cancels_before_any_reveal_or_discard() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (FIRE_ATTACK, PEACH), 2: (NULLIFY, PEACH)}
    )
    state = runtime.state
    fire = ids[1][0]
    nullify, peach2 = ids[2]
    responder.script.append((P2, nullify))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_fire_attack(P1, fire, P2))

    assert outcome.status is TrickUseStatus.NULLIFIED
    assert outcome.revealed is None and outcome.discarded is None and outcome.damage is None
    assert [(item.user, item.card, item.effective) for item in outcome.nullifications] == [
        (P2, nullify, True)
    ]
    assert responder.fire_reveal_views == [] and responder.fire_discard_asked == []
    assert state.hand(P2) == (peach2,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (nullify, fire)
    assert [record.context for record in _decisions(recorder)] == [NULLIFY_REASON]


def test_fire_attack_reports_no_card_when_failed_nullification_emptied_target_hand() -> None:
    runtime, rules, _recorder, ids, responder = _responder_runtime(
        {1: (FIRE_ATTACK,), 2: (NULLIFY,), 3: (NULLIFY,)}, seats=(1, 2, 3)
    )
    state = runtime.state
    fire = ids[1][0]
    p2_nullify = ids[2][0]
    p3_nullify = ids[3][0]
    responder.script.extend([(P2, p2_nullify), (P3, p3_nullify)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_fire_attack(P1, fire, P2))

    assert outcome.status is TrickUseStatus.NO_CARD
    assert outcome.revealed is None and outcome.discarded is None and outcome.damage is None
    assert [(item.user, item.card, item.effective) for item in outcome.nullifications] == [
        (P2, p2_nullify, False),
        (P3, p3_nullify, True),
    ]
    assert responder.fire_reveal_views == [] and responder.fire_discard_asked == []
    assert state.hand(P2) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (p3_nullify, p2_nullify, fire)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()


def test_fire_attack_forged_reveal_choice_is_rejected_after_commit() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime({1: (FIRE_ATTACK,), 2: (PEACH,)})
    state = runtime.state
    fire = ids[1][0]
    peach2 = ids[2][0]
    responder.fire_reveal_script.append((P2, FORGED))
    enter_play(runtime, 1, 1)

    with pytest.raises(DecisionRejectedError):
        drive(runtime, rules.use_fire_attack(P1, fire, P2))

    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (fire,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.hand(P2) == (peach2,)
    assert rules.context.resolutions.stack == ()
    [decision] = _decisions(recorder)
    assert decision.player == P2 and not decision.accepted
    assert decision.context == FIRE_REVEAL_REASON
    count = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match="processing is not empty"):
        drive(runtime, rules.use_fire_attack(P1, fire, P2))
    assert len(recorder.records) == count


_FIRE_ATTACK_ILLEGAL_CASES = [
    ("wrong-phase", "own entered play phase"),
    ("wrong-player", "own entered play phase"),
    ("wrong-hand", "not in the user's hand"),
    ("wrong-face", "does not accept the physical card face"),
    ("unknown-card", "unknown physical card"),
    ("dead-target", "Fire Attack target must be a living player with positive health"),
    ("unknown-target", "Fire Attack target must be a living player with positive health"),
    ("no-hand-target", "Fire Attack target must have a hand card in this slice"),
]


@pytest.mark.parametrize(("method", "message"), _FIRE_ATTACK_ILLEGAL_CASES)
def test_illegal_fire_attack_requests_are_rejected_before_movement_and_leave_no_records(
    method: str, message: str
) -> None:
    hands: dict[int, tuple[str, ...]] = (
        {1: (FIRE_ATTACK, PEACH), 2: (PEACH,)}
        if method == "no-hand-target"
        else {1: (FIRE_ATTACK, PEACH), 2: (PEACH,), 3: (PEACH,)}
    )
    runtime, rules, recorder, ids = _runtime(hands, seats=(1, 2, 3))
    state = runtime.state
    card, peach = ids[1]
    enter_play(runtime, 1, 1)
    if method == "wrong-phase":
        state.current_phase = "discard"
        program = rules.use_fire_attack(P1, card, P2)
    elif method == "wrong-player":
        program = rules.use_fire_attack(P2, ids[2][0], P1)
    elif method == "wrong-hand":
        program = rules.use_fire_attack(P1, ids[2][0], P2)
    elif method == "wrong-face":
        program = rules.use_fire_attack(P1, peach, P2)
    elif method == "unknown-card":
        program = rules.use_fire_attack(P1, CardId(999), P2)
    elif method == "dead-target":
        state.players[P2].alive = False
        program = rules.use_fire_attack(P1, card, P2)
    elif method == "unknown-target":
        program = rules.use_fire_attack(P1, card, PlayerId(99))
    else:
        program = rules.use_fire_attack(P1, card, P3)
    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match=message):
        drive(runtime, program)
    assert state.snapshot() == before and len(recorder.records) == initial_records
    assert state.hand(P1) == (card, peach)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()


def _equip_from_deck(state: GameState, player: PlayerId, name: str) -> CardId:
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def test_dismantle_can_discard_target_equipment_card_with_public_label() -> None:
    runtime, rules, recorder, ids, responder = _responder_runtime(
        {1: (DISMANTLE, PEACH), 2: (PEACH,)}, seats=(1, 2)
    )
    state = runtime.state
    dismantle, retained = ids[1]
    p2_peach = ids[2][0]
    weapon = _equip_from_deck(state, P2, "古锭刀")
    responder.hidden_script.extend([(P1, 1)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_dismantle(P1, dismantle, P2))

    assert outcome.status is TrickUseStatus.DISCARDED
    assert outcome.chosen == weapon
    assert outcome.chosen_area is TrickCardArea.EQUIPMENT
    assert state.hand(P1) == (retained,)
    assert state.hand(P2) == (p2_peach,)
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (weapon, dismantle)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert responder.hidden_asked == [(P1, "请选择要弃置的目标区域内一张牌")]
    assert [option.label for option in responder.hidden_views[0].options] == [
        "目标的一张暗置手牌",
        f"装备区：{describe(state.cards[weapon])}",
    ]
    [decision] = _decisions(recorder)
    assert decision.player == P1 and decision.context == DISMANTLE_REASON


def test_snatch_can_gain_target_equipment_card_when_target_has_no_hand() -> None:
    runtime, rules, _recorder, ids, responder = _responder_runtime(
        {1: (SNATCH, PEACH)}, seats=(1, 2)
    )
    state = runtime.state
    snatch, retained = ids[1]
    bagua = _equip_from_deck(state, P2, "八卦阵")
    responder.hidden_script.extend([(P1, 0)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_snatch(P1, snatch, P2))

    assert outcome.status is TrickUseStatus.GAINED
    assert outcome.chosen == bagua
    assert outcome.chosen_area is TrickCardArea.EQUIPMENT
    assert state.hand(P1) == (retained, bagua)
    assert state.hand(P2) == ()
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (snatch,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert [option.label for option in responder.hidden_views[0].options] == [
        f"装备区：{describe(state.cards[bagua])}"
    ]
    [decision] = _decisions(_recorder)
    assert decision.context == SNATCH_REASON


@pytest.mark.parametrize(
    ("trick", "method", "expected_status"),
    [
        (DISMANTLE, "use_dismantle", TrickUseStatus.DISCARDED),
        (SNATCH, "use_snatch", TrickUseStatus.GAINED),
    ],
)
def test_area_tricks_can_choose_public_judgment_frame_card(
    trick: str, method: str, expected_status: TrickUseStatus
) -> None:
    runtime, rules, _recorder, ids, responder = _responder_runtime(
        {1: (trick,), 2: ()}, seats=(1, 2)
    )
    state = runtime.state
    card = ids[1][0]
    delayed = next(
        item
        for item in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[item].name == "乐不思蜀"
    )
    state.move_cards((delayed,), ZoneRef(ZoneKind.JUDGE, P2))
    responder.hidden_script.append((P1, 0))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, getattr(rules, method)(P1, card, P2))

    assert outcome.status is expected_status
    assert outcome.chosen == delayed and outcome.chosen_area is TrickCardArea.JUDGE
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P2)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    [view] = responder.hidden_views
    [option] = view.options
    assert option.label == f"判定区：{describe(state.cards[delayed])}"
    assert option.action is not None and option.action.get("visibility") == "public"
    if method == "use_snatch":
        assert state.hand(P1) == (delayed,)
        assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (card,)
    else:
        assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (delayed, card)
    assert state.invariant_violations() == []


def test_dismantle_after_nullification_exchange_still_selects_remaining_equipment() -> None:
    runtime, rules, _recorder, ids, responder = _responder_runtime(
        {1: (DISMANTLE,), 2: (NULLIFY,), 3: (NULLIFY,)}
    )
    state = runtime.state
    dismantle = ids[1][0]
    p2_nullify = ids[2][0]
    p3_nullify = ids[3][0]
    bagua = _equip_from_deck(state, P2, "八卦阵")
    responder.script.extend([(P2, p2_nullify), (P3, p3_nullify)])
    responder.hidden_script.extend([(P1, 0)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_dismantle(P1, dismantle, P2))

    assert outcome.status is TrickUseStatus.DISCARDED
    assert outcome.chosen == bagua
    assert outcome.chosen_area is TrickCardArea.EQUIPMENT
    assert state.hand(P2) == () and state.hand(P3) == ()
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        p3_nullify,
        p2_nullify,
        bagua,
        dismantle,
    )
    assert [option.label for option in responder.hidden_views[0].options] == [
        f"装备区：{describe(state.cards[bagua])}"
    ]
