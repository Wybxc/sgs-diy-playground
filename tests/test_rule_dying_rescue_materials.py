"""Dying rescue material conservation and causal identity for converted cards."""

from __future__ import annotations

from typing import Any

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.events import GameEvent
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import GameState, PlayerState, SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import DyingRescue, RecoveryOutcome, RuleViolation
from sgs.rules.sdk import VirtualCard
from sgs.rules.sdk.types import SkillDef
from sgs.rules.standard_military import build_target_deck
from sgs.rules.standard_military.basic import PEACH, BasicCardRules
from sgs.simulation.runner import build_observation
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive

P1, P2 = PlayerId(1), PlayerId(2)
DECK = ZoneRef(ZoneKind.DECK)
SKILL = SkillId("test.rescue/two-material-peach")


class _RescueSource:
    def __init__(self, materials: tuple[CardId, ...]) -> None:
        self.materials = materials
        self.offers = 0

    def collect(self, timing: str, event: GameEvent, state: GameState) -> tuple[Any, ...]:
        del timing, event, state
        return ()

    def definition(self, skill: SkillId) -> object | None:
        return SkillDef(skill, "synthetic rescue conversion") if skill == SKILL else None

    def virtual_cards(
        self, state: GameState, player: PlayerId, use: str
    ) -> tuple[VirtualCard, ...]:
        del state
        if player != P2 or use != "play":
            return ()
        self.offers += 1
        return (
            VirtualCard(
                name=PEACH,
                materials=self.materials,
                use="play",
                source_skill=SKILL,
                source_instance=1,
            ),
        )


def _runtime(
    materials: tuple[CardId, ...],
    *,
    hand: tuple[CardId, ...],
) -> tuple[GameRuntime, BasicCardRules, MemoryRecorder, _RescueSource]:
    cards = build_target_deck()
    players = (
        PlayerState(P1, "source", 1, health=4, max_health=4),
        PlayerState(P2, "rescuer", 2, health=4, max_health=4),
    )
    state = GameState(cards, players)
    ids = {card.id for card in cards}
    state.place_new_cards(tuple(card.id for card in cards if card.id not in hand), DECK)
    if hand:
        state.place_new_cards(hand, ZoneRef(ZoneKind.HAND, P2))
    assert set(hand) <= ids
    state.players[P2].skills.append(SkillGrant(1, SKILL))
    source = _RescueSource(materials)
    recorder = MemoryRecorder()

    def choose(_observation: Observation, _request: DecisionRequest, view: ChoiceView) -> Selection:
        assert view.kind == "optional"
        inner = view.children[0]
        assert inner.kind == "options" and len(inner.options) == 1
        return Selection("some", items=(pick(inner.options[0].handle),))

    runtime = GameRuntime(
        game_id="dying-materials-test",
        rules_version="audit-not-admitted",
        seed=11,
        state=state,
        scheduler=TurnScheduler(("play",), (P1, P2), lambda player: state.players[player].alive),
        triggers=source,  # type: ignore[arg-type]
        decision_oracle=PolicyDecisionOracle({P2: ScriptedPolicy(choose)}),
        chance_oracle=SeededChanceOracle(11),
        recorder=recorder,
        observer=build_observation,
    )
    runtime.set_phase_context(1, P2, "play")
    return runtime, BasicCardRules(runtime), recorder, source


def test_two_material_converted_rescue_records_all_materials_and_causal_frames() -> None:
    cards = build_target_deck()
    materials = (cards[0].id, cards[1].id)
    runtime, rules, recorder, source = _runtime(materials, hand=materials)
    state = runtime.state
    assert all(state.cards[card].name != PEACH for card in materials)

    outcome = drive(runtime, rules.context.resolve_damage(P1, P2, 4))

    dying = outcome.dying
    assert dying is not None and dying.rescued and not dying.died
    assert dying.health_after == 1 and state.players[P2].health == 1
    assert len(dying.rescues) == 1
    rescue = dying.rescues[0]
    assert rescue.card == materials[0]
    assert rescue.additional_materials == (materials[1],)
    assert rescue.materials == materials
    assert rescue.recovery == RecoveryOutcome(P2, 1, 0, 1, 1)
    assert rescue.use is not None and rescue.effect is not None
    assert rescue.use.user == P2 and rescue.use.targets == (P2,)
    assert rescue.use.logical.name == PEACH
    assert rescue.use.logical.materials == materials
    assert rescue.use.logical.virtual and rescue.use.logical.source_skill == SKILL
    assert rescue.effect.use == rescue.use.id and rescue.effect.target == P2

    assert state.hand(P2) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == materials
    assert state.invariant_violations() == []
    # One eligibility pass for the offered option and one commit-time recheck.
    assert source.offers == 2

    ledger = rules.context.card_uses
    assert ledger.use(rescue.use.id) == rescue.use
    assert ledger.effect(rescue.effect.id) == rescue.effect
    resolutions = rules.context.resolutions
    assert resolutions.stack == ()
    assert [frame.kind for frame in resolutions.lineage(rescue.effect.resolution)] == [
        "damage",
        "dying",
        "card_use",
        "card_effect",
    ]

    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    committed = [
        event
        for event in events
        if event.timing == "card_committed" and event.source_skill == SKILL
    ]
    assert len(committed) == 1
    assert committed[0].payload["materials"] == [int(card) for card in materials]
    assert committed[0].payload["virtual"] is True
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert len(decisions) == 1 and decisions[0].accepted
    [decision] = decisions
    assert decision.view.kind == "optional"
    option = decision.view.children[0].options[0]
    assert option.handle == "d1:r.some:0"
    assert option.action is not None and option.action.get("material_count") == 2


def test_zero_material_converted_rescue_fails_before_movement_or_decision() -> None:
    cards = build_target_deck()
    hand_card = cards[0].id
    runtime, rules, recorder, _source = _runtime((), hand=(hand_card,))
    state = runtime.state
    before = state.snapshot()

    with pytest.raises(RuleViolation, match="malformed converted materials"):
        drive(runtime, rules.context.resolve_damage(P1, P2, 4))

    assert state.players[P2].alive and state.players[P2].health == 0
    assert state.hand(P2) == (hand_card,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert not [r for r in recorder.records if isinstance(r, DecisionRecord)]
    assert state.snapshot()["zones"] == before["zones"]


def test_dying_rescue_rejects_duplicate_material_records() -> None:
    card = CardId(1)
    with pytest.raises(ValueError, match="cannot repeat"):
        DyingRescue(P2, card, RecoveryOutcome(P2, 1, 0, 1, 1), additional_materials=(card,))
