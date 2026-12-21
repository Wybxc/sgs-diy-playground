"""Executable card rules supplied by a resolved trusted extension bundle."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, cast

import pytest

from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.trace import EventRecord
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import Card, ZoneKind, ZoneRef
from sgs.rules.authoring import RuleViolation
from sgs.rules.domain.cardrules import RecastRequest
from sgs.rules.domain.carduserequest import UseCardRequest
from sgs.rules.fixture.rules import make_rulebook, make_scheduler, make_state
from sgs.rules.sdk import (
    CardRecastPlan,
    CardUsePlan,
    ContentError,
    ContentRegistry,
    ExtensionPackage,
    General,
)
from sgs.rules.standard_military.actions import (
    UseCardRequest as PlayUseCardRequest,
)
from sgs.rules.standard_military.actions import (
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.basic import BasicCardRules
from sgs.rules.standard_military.usage import (
    RecastRequest as UsageRecastRequest,
)
from sgs.rules.standard_military.usage import (
    plan_card_use,
    plan_recast,
    registered_card_use_rules,
)
from sgs.simulation.runner import build_observation
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import demo_policies, drive, enter_play

P1, P2 = PlayerId(1), PlayerId(2)
USE_CARD = "试验·试墨"
RECAST_CARD = "试验·回砚"


class _Probe(General):
    id = "test.authored_card_rules.probe"
    name = "authored-card-rule-probe"
    faction = "test"
    max_health = 4


class _Other(General):
    id = "test.authored_card_rules.other"
    name = "authored-card-rule-other"
    faction = "test"
    max_health = 4


@dataclass(frozen=True, slots=True)
class _DrawPlan:
    rules: Any
    request: UseCardRequest

    @property
    def on_commit(self) -> None:
        return None

    async def resolve(self, settlement: Any) -> tuple[CardId, ...]:
        rules = self.rules
        user = self.request.user
        if settlement.targets != (user,):
            raise rules.violation("test card settlement must retain its user as only target")
        with settlement.effect(target=user):
            drawn = await rules.context.draw_with_recycle(
                user,
                1,
                reason="test authored card draw",
            )
        await rules._settle_committed_materials(
            settlement.committed,
            user,
            summary="test authored card settled to discard",
        )
        return tuple(drawn)


@dataclass(frozen=True, slots=True)
class _RecastPlan:
    rules: Any
    request: RecastRequest

    async def resolve(self) -> tuple[CardId, ...]:
        rules = self.rules
        await rules._move_cards(
            (self.request.card,),
            ZoneRef(ZoneKind.DISCARD),
            reason="test authored recast",
            actor=self.request.user,
        )
        drawn = await rules.context.draw_with_recycle(
            self.request.user,
            1,
            reason="test authored recast draw",
        )
        return tuple(drawn)


@dataclass(frozen=True, slots=True)
class _TrialCardRule:
    def accepts(self, name: str) -> bool:
        return name == USE_CARD

    def propose(self, rules: Any, player: PlayerId) -> tuple[UseCardRequest, ...]:
        state = rules._state
        actor = state.players.get(player)
        if actor is None or not actor.alive or actor.health <= 0:
            return ()
        return tuple(
            UseCardRequest(
                user=player,
                name=USE_CARD,
                materials=(card,),
                targets=(player,),
                reason="test authored card use",
            )
            for card in state.hand(player)
            if state.cards[card].name == USE_CARD
        )

    def plan(self, rules: Any, request: UseCardRequest) -> CardUsePlan:
        rules._require_supported_table()
        if request.targets != (request.user,) or len(request.materials) != 1:
            raise rules.violation("test authored card needs itself as sole target")
        rules._require_play_card(
            request.user,
            request.materials[0],
            frozenset((USE_CARD,)),
        )
        return _DrawPlan(rules, request)


@dataclass(frozen=True, slots=True)
class _TrialRecastRule:
    def accepts_recast(self, name: str) -> bool:
        return name == RECAST_CARD

    def propose_recasts(self, rules: Any, player: PlayerId) -> tuple[RecastRequest, ...]:
        state = rules._state
        actor = state.players.get(player)
        if actor is None or not actor.alive or actor.health <= 0:
            return ()
        return tuple(
            RecastRequest(
                user=player,
                name=RECAST_CARD,
                card=card,
                reason="test authored recast",
            )
            for card in state.hand(player)
            if state.cards[card].name == RECAST_CARD
        )

    def plan_recast(self, rules: Any, request: RecastRequest) -> CardRecastPlan:
        rules._require_supported_table()
        rules._require_play_card(
            request.user,
            request.card,
            frozenset((RECAST_CARD,)),
        )
        return _RecastPlan(rules, request)


def _bundle() -> Any:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.authored-card-rules",
            version="1",
            generals=(_Probe, _Other),
            cards=(USE_CARD, RECAST_CARD),
            card_use_rules=(_TrialCardRule(),),
            card_recast_rules=(_TrialRecastRule(),),
        ),
        digest="d" * 64,
    )
    return registry.resolve()


def _runtime(
    *,
    bundle: Any,
    cards: tuple[Card, ...],
    hands: dict[int, tuple[int, ...]],
) -> tuple[GameRuntime, MemoryRecorder]:
    selected = make_rulebook(bundle)
    state = make_state(
        cards,
        generals=("test.authored_card_rules.probe", "test.authored_card_rules.other"),
        rules=selected,
    )
    for raw_player, card_ids in hands.items():
        state.move_cards(
            tuple(CardId(card) for card in card_ids),
            ZoneRef(ZoneKind.HAND, PlayerId(raw_player)),
        )
    recorder = MemoryRecorder()
    runtime = GameRuntime(
        game_id="test-authored-card-rules",
        rules_version=selected.version,
        seed=7,
        state=state,
        scheduler=make_scheduler(state),
        triggers=selected,
        decision_oracle=PolicyDecisionOracle(demo_policies()),
        chance_oracle=SeededChanceOracle(7),
        recorder=recorder,
        observer=build_observation,
    )
    return runtime, recorder


def test_bundle_card_rules_enter_generation_commit_settlement_and_recast() -> None:
    bundle = _bundle()
    runtime, recorder = _runtime(
        bundle=bundle,
        cards=(
            Card(CardId(1), USE_CARD, "spade", 7),
            Card(CardId(2), RECAST_CARD, "heart", 3),
            Card(CardId(3), "闪", "diamond", 2),
            Card(CardId(4), "闪", "club", 2),
        ),
        hands={1: (1, 2)},
    )
    basic = BasicCardRules(runtime)
    state = runtime.state
    assert not any(rule.accepts(USE_CARD) for rule in registered_card_use_rules())
    assert any(rule.accepts(USE_CARD) for rule in registered_card_use_rules(basic))
    assert UsageRecastRequest is RecastRequest
    assert PlayUseCardRequest is UseCardRequest
    enter_play(runtime, 1, 1)

    space = generate_play_actions(basic, P1)
    use_action = next(
        action
        for action in space.iter_actions()
        if isinstance(action, UseCardRequest) and action.name == USE_CARD
    )
    recast_action = next(
        action for action in space.iter_actions() if isinstance(action, RecastRequest)
    )
    assert plan_card_use(basic, use_action)
    assert plan_recast(basic, recast_action)

    drive(runtime, execute_play_action(basic, P1, use_action))
    assert state.hand(P1) == (CardId(2), CardId(3))
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (CardId(1),)
    assert any(
        isinstance(record, EventRecord)
        and record.timing == "card_committed"
        and record.payload["name"] == USE_CARD
        for record in recorder.records
    )

    drive(runtime, execute_play_action(basic, P1, recast_action))
    assert state.hand(P1) == (CardId(3), CardId(4))
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (CardId(1), CardId(2))
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == ()
    assert state.invariant_violations() == []


def test_conflicting_or_malformed_card_rules_fail_before_commit() -> None:
    @dataclass(frozen=True, slots=True)
    class DuplicateRule:
        def accepts(self, name: str) -> bool:
            return name == USE_CARD

        def propose(self, rules: Any, player: PlayerId) -> tuple[UseCardRequest, ...]:
            del rules, player
            return ()

        def plan(self, rules: Any, request: UseCardRequest) -> CardUsePlan:
            raise rules.violation("duplicate rule must not be selected")

    duplicate = ExtensionPackage.from_generals(
        name="test.authored-card-rules.duplicate",
        version="1",
        generals=(_Probe, _Other),
        cards=(USE_CARD,),
        card_use_rules=(_TrialCardRule(), DuplicateRule()),
    )
    registry = ContentRegistry()
    registry.install(duplicate, digest="e" * 64)
    bundle = registry.resolve()
    runtime, _recorder = _runtime(
        bundle=bundle,
        cards=(Card(CardId(1), USE_CARD, "spade", 7),),
        hands={1: (1,)},
    )
    basic = BasicCardRules(runtime)
    enter_play(runtime, 1, 1)
    with pytest.raises(RuleViolation, match="multiple card use rules accept"):
        plan_card_use(
            basic,
            UseCardRequest(
                user=P1,
                name=USE_CARD,
                materials=(CardId(1),),
                targets=(P1,),
                reason="ambiguous custom rule",
            ),
        )
    assert runtime.state.invariant_violations() == []

    invalid = ExtensionPackage(
        name="test.authored-card-rules.invalid",
        version="1",
        cards=(USE_CARD,),
        card_use_rules=(cast("Any", object()),),
    )
    with pytest.raises(ContentError, match="invalid card-use rule"):
        ContentRegistry().install(invalid, digest="f" * 64)
