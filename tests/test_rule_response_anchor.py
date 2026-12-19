"""Response anchors after the current turn player has left play."""

from __future__ import annotations

from collections import defaultdict, deque

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import GameState, PlayerState, ZoneKind, ZoneRef
from sgs.rules.domain import CardOperation, LogicalCard
from sgs.rules.sdk import ContentRegistry, RuleBook
from sgs.rules.standard_military import build_target_deck
from sgs.rules.standard_military.basic import PEACH, BasicCardRules
from sgs.rules.standard_military.tricks import (
    INSIGHT,
    NULLIFY,
    TrickCardRules,
    resolve_nullification,
)
from sgs.simulation.runner import build_observation
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
DECK = ZoneRef(ZoneKind.DECK)
DISCARD = ZoneRef(ZoneKind.DISCARD)


def _accept_first(
    _observation: Observation, _request: DecisionRequest, view: ChoiceView
) -> Selection:
    assert view.kind == "optional" and len(view.children) == 1
    inner = view.children[0]
    assert inner.kind == "options" and inner.options
    return Selection("some", items=(pick(inner.options[0].handle),))


def _runtime(
    hands: dict[PlayerId, tuple[str, ...]],
) -> tuple[GameRuntime, MemoryRecorder, dict[PlayerId, tuple[CardId, ...]]]:
    cards = build_target_deck()
    available: dict[str, deque[CardId]] = defaultdict(deque)
    for card in cards:
        available[card.name].append(card.id)
    allocated: dict[PlayerId, tuple[CardId, ...]] = {}
    used: set[CardId] = set()
    for player, names in hands.items():
        picked = tuple(available[name].popleft() for name in names)
        allocated[player] = picked
        used.update(picked)
    players = tuple(
        PlayerState(player, f"seat-{player}", index + 1, health=4, max_health=4)
        for index, player in enumerate((P1, P2, P3))
    )
    state = GameState(cards, players)
    state.place_new_cards(tuple(card.id for card in cards if card.id not in used), DECK)
    for player, card_ids in allocated.items():
        state.place_new_cards(card_ids, ZoneRef(ZoneKind.HAND, player))
    recorder = MemoryRecorder()
    policy = ScriptedPolicy(_accept_first)
    runtime = GameRuntime(
        game_id="response-anchor-test",
        rules_version="audit-not-admitted",
        seed=5,
        state=state,
        scheduler=TurnScheduler(
            ("play",), (P1, P2, P3), lambda player: state.players[player].alive
        ),
        triggers=RuleBook(ContentRegistry().resolve()),
        decision_oracle=PolicyDecisionOracle({P1: policy, P2: policy, P3: policy}),
        chance_oracle=SeededChanceOracle(5),
        recorder=recorder,
        observer=build_observation,
    )
    runtime.set_phase_context(1, P1, "play")
    runtime.set_alive(P1, False, reason="test setup: current player left play")
    return runtime, recorder, allocated


def test_dying_anchor_moves_to_next_living_seat_after_current_player_left() -> None:
    runtime, _recorder, allocated = _runtime({P3: (PEACH,)})
    state = runtime.state
    state.players[P2].health = 0
    peach = allocated[P3][0]
    rules = BasicCardRules(runtime)

    outcome = drive(runtime, rules.context.resolve_dying(P2, P1))

    assert not outcome.died and outcome.health_after == 1
    assert len(outcome.rescues) == 1
    assert (outcome.rescues[0].rescuer, outcome.rescues[0].card) == (P3, peach)
    assert state.players[P2].alive and state.players[P2].health == 1
    assert state.hand(P3) == () and state.cards_in(DISCARD) == (peach,)
    assert state.invariant_violations() == []


def test_nullification_anchor_moves_to_next_living_seat_after_current_player_left() -> None:
    runtime, _recorder, allocated = _runtime({P3: (NULLIFY,)})
    state = runtime.state
    nullify = allocated[P3][0]
    rules = TrickCardRules(runtime)
    dummy = state.cards_in(DECK)[0]
    ledger = rules.context.card_uses
    use = ledger.open_use(
        LogicalCard(INSIGHT, CardOperation.USE, (dummy,)),
        P2,
        targets=(P2,),
    )
    effect = ledger.open_effect(use, target=P2, order=0)

    effective, chain = drive(runtime, resolve_nullification(rules, effect))

    assert effective is True
    assert len(chain) == 1
    record = chain[0]
    assert (record.user, record.card, record.effective) == (P3, nullify, True)
    assert state.hand(P3) == ()
    assert state.cards_in(DISCARD) == (nullify,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []
