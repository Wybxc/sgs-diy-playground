from __future__ import annotations

import ast
from pathlib import Path
from typing import Any

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, EventId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.events import GameEvent, TriggerHandler
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import (
    Damage,
    DamageDraft,
    DamageNature,
    RuleContext,
    RuleViolation,
    Suit,
    ViewContext,
    describe,
    is_red,
)
from sgs.rules.domain.damage import typed_window
from sgs.rules.fixture.cards import fixture_deck
from sgs.rules.fixture.errors import FixtureRuleError
from sgs.rules.sdk import (
    ContentBundle,
    ContentRegistry,
    ExtensionPackage,
    GeneralDef,
    SkillDef,
    TriggerSpec,
)
from tests.helpers import ScriptedPolicy, build_runtime, drive, enter_play

ROOT = Path(__file__).resolve().parents[1]
P1 = PlayerId(1)
P2 = PlayerId(2)


def test_general_classes_depend_only_on_domain_sdk_and_public_contracts() -> None:
    allowed = ("sgs.rules.sdk", "sgs.rules.domain", "sgs.contracts")
    paths = sorted((ROOT / "generals").glob("*.py"))
    assert len(paths) == 5
    for path in paths:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules.append(node.module)
            for module in modules:
                if not module.startswith("sgs"):
                    continue
                assert module.startswith(allowed), f"{path.name} imports {module}"
        source = path.read_text(encoding="utf-8")
        assert "sgs.rules.fixture" not in source
        assert "sgs.engine" not in source
        assert "GameRuntime" not in source


def test_view_context_exposes_only_reads_and_domain_card_helpers() -> None:
    runtime, _rules, _recorder = build_runtime(
        generals=("关羽", "张飞"), cards=fixture_deck()[:8], hands={1: (1, 2)}
    )
    view = ViewContext(runtime.state)
    assert not view.is_play_phase(P1)
    enter_play(runtime, 1)
    assert view.is_play_phase(P1)
    assert view.current_player == P1 and view.current_phase == "play"
    assert view.hand(P1) == (CardId(1), CardId(2))
    physical = view.card(CardId(1))
    assert describe(physical).startswith(f"「{physical.name}」")
    assert is_red(physical) is (physical.suit in ("heart", "diamond"))
    assert Suit.HEART.value == "heart"
    assert view.is_play_phase(P2) is False


def two_card_choice(
    observation: Observation, request: DecisionRequest, view: ChoiceView
) -> Selection:
    del observation
    assert request.context.reason == "probe_discard"
    assert view.kind == "subset"
    return Selection("list", items=tuple(pick(option.handle) for option in view.options[:2]))


def test_context_discard_owns_option_construction_validation_and_atomic_move() -> None:
    chooser = ScriptedPolicy(two_card_choice)
    runtime, _rules, recorder = build_runtime(
        generals=("张飞", "孙权"),
        cards=fixture_deck()[:8],
        hands={1: (1, 2, 3)},
        policies={P1: chooser},
    )
    enter_play(runtime, 1)
    ctx = RuleContext.wrap(runtime)
    assert ctx.hand(P1) == (CardId(1), CardId(2), CardId(3))
    assert ctx.is_alive(P1) and ctx.is_play_phase(P1)
    assert ctx.player_name(P1) == "张飞"

    chosen = drive(
        runtime,
        ctx.discard_hand_cards(
            P1,
            count=(1, 2),
            prompt="probe discard prompt",
            options_prompt="probe options",
            reason="probe move reason",
            decision_reason="probe_discard",
            source_skill=SkillId("standard.paoxiao"),
        ),
    )
    assert chosen == (CardId(1), CardId(2))
    assert runtime.state.hand(P1) == (CardId(3),)
    assert runtime.state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (CardId(1), CardId(2))
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert len(decisions) == 1
    assert decisions[0].context == "probe_discard"
    moved = next(
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "cards_moved"
    )
    assert moved.source_skill == SkillId("standard.paoxiao")
    assert moved.payload["reason"] == "probe move reason"
    assert [item["card"] for item in moved.payload["moves"]] == [1, 2]


@pytest.mark.parametrize("bad_count", [0, -1, 4, True, (2, 1), (0, 1), (-1, 2)])
def test_context_discard_rejects_impossible_bounds_before_any_decision_or_mutation(
    bad_count: Any,
) -> None:
    runtime, _rules, recorder = build_runtime(
        generals=("张飞", "孙权"),
        cards=fixture_deck()[:8],
        hands={1: (1, 2, 3)},
    )
    enter_play(runtime, 1)
    before = runtime.state.snapshot()
    recorded = len(recorder.records)
    ctx = RuleContext.wrap(runtime)
    with pytest.raises(FixtureRuleError, match="discard"):
        drive(
            runtime,
            ctx.discard_hand_cards(
                P1,
                count=bad_count,
                prompt="invalid discard",
                reason="probe invalid discard",
            ),
        )
    assert runtime.state.snapshot() == before
    assert len(recorder.records) == recorded


def _probe_bundle(handler: TriggerHandler) -> ContentBundle:
    skill_id = SkillId("test.domain.damage_probe")
    skill = SkillDef(
        id=skill_id,
        display_name="domain damage probe",
        triggers=(TriggerSpec("damage.before", 0, handler),),
    )
    package = ExtensionPackage(
        name="test.domain.probes",
        version="1",
        skills=(skill,),
        generals=(
            GeneralDef("test.probe.owner", "probe-owner", "test", 4, (skill_id,)),
            GeneralDef("test.probe.other", "probe-other", "test", 4, ()),
        ),
    )
    registry = ContentRegistry()
    registry.install(package, digest="a" * 64)
    return registry.resolve()


async def _increase_damage(
    runtime: Any, event: GameEvent, player: PlayerId, instance: int | None
) -> None:
    del runtime, player, instance
    window = typed_window(event)
    assert isinstance(window, DamageDraft)
    assert not window.prevented
    window.set_amount(window.amount + 1)


async def _prevent_damage(
    runtime: Any, event: GameEvent, player: PlayerId, instance: int | None
) -> None:
    del runtime, player, instance
    window = typed_window(event)
    assert isinstance(window, DamageDraft)
    window.prevent("probe prevention")
    assert window.prevented


def _probe_runtime(handler: TriggerHandler) -> tuple[Any, Any]:
    runtime, _rules, recorder = build_runtime(
        generals=("probe-owner", "probe-other"), bundle=_probe_bundle(handler)
    )
    return runtime, recorder


def test_context_damage_returns_typed_outcome_and_emits_normal_nature_facts() -> None:
    runtime, recorder = _probe_runtime(_noop_probe)
    ctx = RuleContext.wrap(runtime)
    outcome = drive(runtime, ctx.damage(P1, P2, 1))
    assert outcome.requested == 1
    assert outcome.dealt == 1
    assert outcome.prevented is False
    assert outcome.nature is DamageNature.NORMAL
    assert outcome.target_alive is True
    assert outcome.health_after == runtime.state.players[P2].health == 3
    events = [record for record in recorder.ordered() if isinstance(record, EventRecord)]
    before_event = next(event for event in events if event.timing == "damage.before")
    after_event = next(event for event in events if event.timing == "damage.after")
    assert before_event.parent is None
    assert after_event.parent == before_event.id
    assert before_event.payload["nature"] == "normal"
    assert after_event.payload["source"] == 1 and after_event.payload["target"] == 2
    assert after_event.payload["amount"] == 1 and after_event.payload["health_after"] == 3


async def _noop_probe(
    runtime: Any, event: GameEvent, player: PlayerId, instance: int | None
) -> None:
    del runtime, event, player, instance


def test_typed_draft_can_modify_amount_before_hp_is_lost() -> None:
    runtime, recorder = _probe_runtime(_increase_damage)
    ctx = RuleContext.wrap(runtime)
    outcome = drive(runtime, ctx.damage(P1, P2, 1))
    assert outcome.requested == 1 and outcome.dealt == 2
    assert outcome.health_after == 2 and runtime.state.players[P2].health == 2
    after_events = [
        record
        for record in recorder.ordered()
        if isinstance(record, EventRecord) and record.timing == "damage.after"
    ]
    assert len(after_events) == 1
    assert after_events[0].payload["amount"] == 2
    assert after_events[0].payload["nature"] == "normal"


def test_typed_draft_prevention_short_circuits_hp_and_after_window() -> None:
    runtime, recorder = _probe_runtime(_prevent_damage)
    ctx = RuleContext.wrap(runtime)
    outcome = drive(runtime, ctx.damage(P1, P2, 1, nature=DamageNature.FIRE))
    assert outcome.prevented is True and outcome.dealt == 0 and outcome.requested == 1
    assert outcome.nature is DamageNature.FIRE
    assert outcome.health_after == 4 and runtime.state.players[P2].health == 4
    events = [record for record in recorder.ordered() if isinstance(record, EventRecord)]
    assert [event.timing for event in events] == ["damage.before", "damage.prevented"]
    prevented = events[-1]
    assert prevented.parent == events[0].id
    assert prevented.payload == {"target": 2, "amount": 1, "nature": "fire"}


def test_zero_damage_does_not_reach_after_or_alter_health() -> None:
    runtime, recorder = _probe_runtime(_noop_probe)
    ctx = RuleContext.wrap(runtime)
    outcome = drive(runtime, ctx.damage(P1, P2, 0))
    assert outcome.dealt == 0 and not outcome.prevented and outcome.health_after == 4
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    assert any(event.timing == "damage.before" for event in events)
    assert not any(event.timing == "damage.after" for event in events)


@pytest.mark.parametrize("bad", [-1, True, 1.5])
def test_damage_rejects_invalid_amounts_without_state_change(bad: Any) -> None:
    runtime, recorder = _probe_runtime(_noop_probe)
    ctx = RuleContext.wrap(runtime)
    before = runtime.state.snapshot()
    with pytest.raises(RuleViolation, match="invalid damage amount"):
        drive(runtime, ctx.damage(P1, P2, bad))
    assert runtime.state.snapshot() == before
    assert recorder.records == []


def test_damage_rejects_dead_target_and_unknown_players_without_records() -> None:
    runtime, recorder = _probe_runtime(_noop_probe)
    ctx = RuleContext.wrap(runtime)
    runtime.set_alive(P2, False, reason="probe")
    before = runtime.state.snapshot()
    recorded = len(recorder.records)
    with pytest.raises(RuleViolation, match="dead player"):
        drive(runtime, ctx.damage(P1, P2, 1))
    assert runtime.state.snapshot() == before
    assert len(recorder.records) == recorded
    with pytest.raises(RuleViolation, match="unknown damage target"):
        drive(runtime, ctx.damage(P1, PlayerId(99), 1))
    with pytest.raises(RuleViolation, match="unknown damage source"):
        drive(runtime, ctx.damage(PlayerId(99), P1, 1))
    assert len(recorder.records) == recorded


def test_damage_after_view_is_typed_and_does_not_alias_mutable_payload() -> None:
    event = GameEvent(
        id=EventId(1),
        timing="damage.after",
        parent=None,
        actor=P1,
        targets=(P2,),
        source_card=None,
        source_skill=None,
        summary="probe",
        payload={
            "source": 1,
            "target": 2,
            "amount": 2,
            "nature": "thunder",
            "card": 7,
            "source_skill": "standard.ganglie",
            "health_after": 1,
            "alive": True,
        },
    )
    view = typed_window(event)
    assert isinstance(view, Damage) and not isinstance(view, DamageDraft)
    assert view.source == P1 and view.target == P2
    assert view.amount == 2 and view.nature is DamageNature.THUNDER
    assert view.card == CardId(7) and view.source_skill == SkillId("standard.ganglie")
    assert view.health_after == 1 and view.target_alive
    event.payload["amount"] = 99
    assert view.amount == 2


def test_context_counter_and_skill_fact_helpers_use_runtime_records() -> None:
    runtime, _rules, recorder = build_runtime(generals=("张飞", "孙权"))
    ctx = RuleContext.wrap(runtime)
    assert ctx.counter(P1, 9, "probe") == 0
    assert ctx.set_counter(P1, 9, "probe", 3) == 3
    assert ctx.counter(P1, 9, "probe") == 3
    skill = SkillId("test.domain.fact")
    drive(
        runtime,
        ctx.skill_used(P1, 9, skill, summary="probe used", details={"value": 2}),
    )
    event = next(record for record in recorder.records if isinstance(record, EventRecord))
    assert event.timing == "skill_used" and event.source_skill == skill
    assert event.payload == {"player": 1, "skill": str(skill), "instance": 9, "value": 2}
