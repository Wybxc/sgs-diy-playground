"""Synthetic rule-semantics checks for chained elemental damage propagation."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.trace import EventRecord
from sgs.engine.events import GameEvent
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import GameState, PlayerState, ZoneKind, ZoneRef
from sgs.rules.domain import DamageNature
from sgs.rules.standard_military import build_target_deck
from sgs.rules.standard_military.basic import BasicCardRules
from sgs.rules.standard_military.play import (
    CHAIN_KEY,
    CHAIN_NAMESPACE,
    is_chained,
)
from sgs.simulation.runner import build_observation
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import drive

P1, P2, P3, P4, P5 = (PlayerId(index) for index in range(1, 6))
DECK = ZoneRef(ZoneKind.DECK)


class ChainProbe:
    """Trigger source recording windows/marks and optionally mutating marks."""

    def __init__(
        self,
        mutate: Callable[[str, GameEvent, GameState], None] | None = None,
    ) -> None:
        self.observed: list[
            tuple[str, tuple[PlayerId, ...], dict[tuple[PlayerId, str, str], int]]
        ] = []
        self._mutate = mutate

    def collect(self, timing: str, event: GameEvent, state: GameState) -> tuple[Any, ...]:
        if timing in {"damage.before", "damage.after", "dying.enter"}:
            self.observed.append((timing, event.targets, dict(state.marks)))
        if self._mutate is not None:
            self._mutate(timing, event, state)
        return ()


def _runtime(
    *,
    seats: tuple[PlayerId, ...] = (P1, P2, P3, P4),
    probe: ChainProbe | None = None,
) -> tuple[GameRuntime, BasicCardRules, MemoryRecorder, tuple[CardId, ...]]:
    cards = build_target_deck()
    players = tuple(
        PlayerState(player, f"seat-{player}", index + 1, health=4, max_health=4)
        for index, player in enumerate(seats)
    )
    state = GameState(cards, players)
    state.place_new_cards(tuple(card.id for card in cards), DECK)
    recorder = MemoryRecorder()
    runtime = GameRuntime(
        game_id="chain-semantics-test",
        rules_version="audit-not-admitted",
        seed=29,
        state=state,
        scheduler=TurnScheduler(
            ("play",),
            tuple(player.id for player in players),
            lambda player: state.players[player].alive,
        ),
        triggers=probe if probe is not None else ChainProbe(),
        decision_oracle=PolicyDecisionOracle({}),
        chance_oracle=SeededChanceOracle(29),
        recorder=recorder,
        observer=build_observation,
    )
    return runtime, BasicCardRules(runtime), recorder, tuple(card.id for card in cards[:4])


def _mark(runtime: GameRuntime, player: PlayerId) -> int:
    return runtime.mark(player, CHAIN_NAMESPACE, CHAIN_KEY)


def test_chain_uses_turn_order_and_resets_before_dying_or_after_windows() -> None:
    probe = ChainProbe()
    runtime, rules, _recorder, cards = _runtime(probe=probe)
    state = runtime.state
    runtime.set_phase_context(1, P4, "play")
    for player in (P1, P2, P3, P4):
        runtime.set_mark(player, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    state.players[P2].health = 1

    outcome = drive(
        runtime,
        rules.context.resolve_damage(
            P1,
            P2,
            1,
            nature=DamageNature.FIRE,
            card=cards[0],
            source_skill=SkillId("test.linked/fire"),
        ),
    )

    # Current turn player P4 anchors the chain; P2 (target) is skipped.
    before_targets = [
        targets[0] for timing, targets, _ in probe.observed if timing == "damage.before"
    ]
    assert before_targets == [P2, P4, P1, P3]
    assert len(outcome.follow_up) == 3
    assert not state.players[P2].alive and state.players[P2].health == 0
    assert [state.players[player].health for player in (P1, P3, P4)] == [3, 3, 3]
    assert all(_mark(runtime, player) == 0 for player in (P1, P2, P3, P4))

    # Before the deduction window the mark still exists; by dying.enter the
    # HP reduction has happened and the victim has left the chained state.
    before_p2 = next(
        marks
        for timing, targets, marks in probe.observed
        if timing == "damage.before" and targets == (P2,)
    )
    dying_p2 = next(
        marks
        for timing, targets, marks in probe.observed
        if timing == "dying.enter" and targets == (P2,)
    )
    assert before_p2[(P2, CHAIN_NAMESPACE, CHAIN_KEY)] == 1
    assert dying_p2.get((P2, CHAIN_NAMESPACE, CHAIN_KEY), 0) == 0

    # Source/card/skill identity is preserved on each propagated damage event.
    after = [targets for timing, targets, _ in probe.observed if timing == "damage.after"]
    assert after == [(P2,), (P4,), (P1,), (P3,)]
    for event in (record for record in _recorder.records if isinstance(record, EventRecord)):
        if event.timing != "damage.after":
            continue
        assert event.actor == P1
        assert event.source_card == cards[0]
        assert event.source_skill == SkillId("test.linked/fire")
        assert event.payload["nature"] == "fire"


def test_chain_does_not_clear_a_player_chained_by_a_later_triggered_effect() -> None:
    def chain_new_victim(timing: str, event: GameEvent, state: GameState) -> None:
        if timing == "dying.enter" and event.targets == (P3,):
            state.marks[(P5, CHAIN_NAMESPACE, CHAIN_KEY)] = 1

    probe = ChainProbe(chain_new_victim)
    runtime, rules, _recorder, _cards = _runtime(seats=(P1, P2, P3, P4, P5), probe=probe)
    state = runtime.state
    runtime.set_phase_context(1, P1, "play")
    runtime.set_mark(P2, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    runtime.set_mark(P3, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    state.players[P2].health = 1
    state.players[P3].health = 1

    outcome = drive(
        runtime,
        rules.context.resolve_damage(P1, P2, 1, nature=DamageNature.THUNDER),
    )

    assert len(outcome.follow_up) == 1
    assert not state.players[P2].alive and not state.players[P3].alive
    assert _mark(runtime, P2) == 0 and _mark(runtime, P3) == 0
    # P5 became chained only while the already-captured chain event was
    # resolving; it was not a chain victim and keeps its newly gained status.
    assert state.players[P5].alive and state.players[P5].health == 4
    assert _mark(runtime, P5) == 1
    assert is_chained(state, P5)


def test_chain_uses_target_state_changed_to_chained_during_before_window() -> None:
    def chain_target(timing: str, event: GameEvent, state: GameState) -> None:
        if timing == "damage.before" and event.targets == (P2,):
            state.marks[(P2, CHAIN_NAMESPACE, CHAIN_KEY)] = 1

    runtime, rules, _recorder, _cards = _runtime(seats=(P1, P2, P3), probe=ChainProbe(chain_target))
    state = runtime.state
    runtime.set_phase_context(1, P1, "play")
    runtime.set_mark(P3, CHAIN_NAMESPACE, CHAIN_KEY, 1)

    outcome = drive(
        runtime,
        rules.context.resolve_damage(P1, P2, 1, nature=DamageNature.FIRE),
    )

    assert len(outcome.follow_up) == 1
    assert (outcome.follow_up[0].hp_before, outcome.follow_up[0].hp_after_application) == (4, 3)
    assert state.players[P2].health == 3 and state.players[P3].health == 3
    assert runtime.mark(P2, CHAIN_NAMESPACE, CHAIN_KEY) == 0
    assert runtime.mark(P3, CHAIN_NAMESPACE, CHAIN_KEY) == 0


def test_chain_does_not_trigger_if_target_is_unchained_during_before_window() -> None:
    def unchain_target(timing: str, event: GameEvent, state: GameState) -> None:
        if timing == "damage.before" and event.targets == (P2,):
            state.marks[(P2, CHAIN_NAMESPACE, CHAIN_KEY)] = 0

    runtime, rules, _recorder, _cards = _runtime(
        seats=(P1, P2, P3), probe=ChainProbe(unchain_target)
    )
    state = runtime.state
    runtime.set_phase_context(1, P1, "play")
    runtime.set_mark(P2, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    runtime.set_mark(P3, CHAIN_NAMESPACE, CHAIN_KEY, 1)

    outcome = drive(
        runtime,
        rules.context.resolve_damage(P1, P2, 1, nature=DamageNature.FIRE),
    )

    assert outcome.follow_up == ()
    assert state.players[P2].health == 3 and state.players[P3].health == 4
    assert runtime.mark(P2, CHAIN_NAMESPACE, CHAIN_KEY) == 0
    assert runtime.mark(P3, CHAIN_NAMESPACE, CHAIN_KEY) == 1


def test_nonterminal_death_clears_dead_players_marks_but_keeps_living_marks() -> None:
    runtime, rules, _recorder, _cards = _runtime(seats=(P1, P2, P3, P4, P5))
    state = runtime.state
    runtime.set_phase_context(1, P1, "play")
    runtime.set_mark(P2, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    runtime.set_mark(P2, "test.marks", "poison", 2)
    runtime.set_mark(P3, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    state.players[P2].health = 1

    outcome = drive(runtime, rules.context.resolve_damage(P1, P2, 1))

    assert outcome.dealt == 1 and outcome.follow_up == ()
    assert not state.players[P2].alive
    assert runtime.mark(P2, CHAIN_NAMESPACE, CHAIN_KEY) == 0
    assert runtime.mark(P2, "test.marks", "poison") == 0
    assert runtime.mark(P3, CHAIN_NAMESPACE, CHAIN_KEY) == 1
