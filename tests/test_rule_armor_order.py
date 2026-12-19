"""Coverage of damage-before, armor finalization, prevention and Qinggang timing."""

from __future__ import annotations

from typing import Any

from sgs.contracts.ids import CardEffectId, PlayerId, SkillId
from sgs.contracts.trace import EventRecord
from sgs.engine.events import GameEvent, TriggerHandler, TriggerInvocation
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import GameState, PlayerState, ZoneKind, ZoneRef
from sgs.rules.domain import (
    CapabilityCategory,
    DamageEditor,
    DamageNature,
    DisableCapabilities,
    RuleEffectUntil,
)
from sgs.rules.domain.damage import typed_window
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

P1, P2 = PlayerId(1), PlayerId(2)
DECK = ZoneRef(ZoneKind.DECK)
EQUIPMENT = ZoneRef(ZoneKind.EQUIPMENT, P2)


class _BeforeProbe:
    def __init__(self, handler: TriggerHandler) -> None:
        self.handler_calls = 0

        async def counted(
            runtime: GameRuntime,
            event: GameEvent,
            player: PlayerId,
            instance: int | None,
        ) -> None:
            self.handler_calls += 1
            await handler(runtime, event, player, instance)

        self.handler: TriggerHandler = counted
        self.collect_calls = 0

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        del state
        if timing != "damage.before":
            return ()
        self.collect_calls += 1
        return (
            TriggerInvocation(
                skill=SkillId("test.armor-order/before"),
                player=P1,
                instance=None,
                order=(0,),
                handler=self.handler,
                declaration_id="test.armor-order/before",
            ),
        )


def _runtime(
    probe: _BeforeProbe,
    *,
    armor: str | None = None,
) -> tuple[GameRuntime, BasicCardRules, GameState, MemoryRecorder]:
    cards = build_target_deck()
    players = (
        PlayerState(P1, "attacker", 1, health=4, max_health=4),
        PlayerState(P2, "target", 2, health=4, max_health=4),
    )
    state = GameState(cards, players)
    state.place_new_cards(tuple(card.id for card in cards), DECK)
    if armor is not None:
        armor_card = next(card for card in cards if card.name == armor)
        state.move_cards((armor_card.id,), EQUIPMENT)
    recorder = MemoryRecorder()
    runtime = GameRuntime(
        game_id="armor-order-test",
        rules_version="audit-not-admitted",
        seed=7,
        state=state,
        scheduler=TurnScheduler(("play",), (P1, P2), lambda player: state.players[player].alive),
        triggers=probe,
        decision_oracle=PolicyDecisionOracle({}),
        chance_oracle=SeededChanceOracle(7),
        recorder=recorder,
        observer=build_observation,
    )
    runtime.set_phase_context(1, P1, "play")
    return runtime, BasicCardRules(runtime), state, recorder


def test_silver_lion_cap_runs_after_general_before_window_increment() -> None:
    async def add_one(
        runtime: Any, event: GameEvent, player: PlayerId, instance: int | None
    ) -> None:
        del runtime, player, instance
        window = typed_window(event)
        assert isinstance(window, DamageEditor)
        if event.targets == (P2,):
            window.set_amount(window.proposal.amount + 1)

    probe = _BeforeProbe(add_one)
    runtime, rules, state, recorder = _runtime(probe, armor="白银狮子")

    outcome = drive(runtime, rules.context.resolve_damage(P1, P2, 2))

    assert probe.handler_calls == 1
    assert probe.collect_calls == 2
    assert (outcome.requested, outcome.dealt) == (2, 1)
    assert state.players[P2].health == 3
    after = next(
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "damage.after"
    )
    assert after.payload["amount"] == 1


def test_disabled_armor_stays_disabled_through_finalization_then_revokes() -> None:
    effect_id = CardEffectId(99)

    async def add_one(
        runtime: Any, event: GameEvent, player: PlayerId, instance: int | None
    ) -> None:
        del runtime, player, instance
        window = typed_window(event)
        assert isinstance(window, DamageEditor)
        if event.targets == (P2,):
            window.set_amount(window.proposal.amount + 1)

    probe = _BeforeProbe(add_one)
    runtime, rules, state, _recorder = _runtime(probe, armor="白银狮子")
    disabled = drive(
        runtime,
        rules.context.apply_rule_effect(
            source="test.armor-order/qinggang-probe",
            subject=P2,
            modifier=DisableCapabilities(CapabilityCategory.ARMOR),
            correlation_effect=effect_id,
            until=RuleEffectUntil("damage.finalized", subject=P2, card_effect=effect_id),
        ),
    )
    assert rules.context.capability_disabled(P2, CapabilityCategory.ARMOR)

    outcome = drive(
        runtime,
        rules.context.resolve_damage(P1, P2, 1, source_effect=effect_id),
    )

    assert (outcome.requested, outcome.dealt) == (1, 2)
    assert state.players[P2].health == 2
    assert not rules.context.capability_disabled(P2, CapabilityCategory.ARMOR)
    assert disabled not in rules.context.rule_effects.active
    assert probe.handler_calls == 1
    assert probe.collect_calls == 2


def test_before_window_prevention_skips_armor_increment_and_chain_reset() -> None:
    async def prevent(
        runtime: Any, event: GameEvent, player: PlayerId, instance: int | None
    ) -> None:
        del runtime, player, instance
        window = typed_window(event)
        assert isinstance(window, DamageEditor)
        window.prevent("synthetic prevention")

    probe = _BeforeProbe(prevent)
    runtime, rules, state, _recorder = _runtime(probe, armor="藤甲")
    runtime.set_mark(P2, CHAIN_NAMESPACE, CHAIN_KEY, 1)

    outcome = drive(
        runtime,
        rules.context.resolve_damage(P1, P2, 1, nature=DamageNature.FIRE),
    )

    assert outcome.prevented and outcome.dealt == 0 and outcome.requested == 1
    assert state.players[P2].health == 4
    assert is_chained(state, P2)
    assert runtime.mark(P2, CHAIN_NAMESPACE, CHAIN_KEY) == 1
    assert state.invariant_violations() == []
    assert rules.context.resolutions.stack == ()
