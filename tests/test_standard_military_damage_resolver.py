"""Shared production damage resolver tests for generic domain contexts."""

from __future__ import annotations

from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import (
    CapabilityCategory,
    DamageNature,
    DisableCapabilities,
    RuleContext,
)
from sgs.rules.standard_military.basic import BasicCardRules
from sgs.rules.standard_military.play import CHAIN_KEY, CHAIN_NAMESPACE, is_chained
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import drive
from tests.test_standard_military_basic_rules import _runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)


def _runtime_with_armor(
    armors: dict[PlayerId, str],
) -> tuple[GameRuntime, BasicCardRules, MemoryRecorder, GameState]:
    runtime, rules, recorder, _ids = _runtime({}, seats=(1, 2, 3))
    state = runtime.state
    for player, name in armors.items():
        card: CardId = next(
            item
            for item in state.cards_in(ZoneRef(ZoneKind.DECK))
            if state.cards[item].name == name
        )
        state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return runtime, rules, recorder, state


def test_skill_style_damage_context_uses_production_fire_bonus_and_chain() -> None:
    runtime, _rules, _recorder, state = _runtime_with_armor({P2: "藤甲"})
    runtime.set_mark(P2, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    runtime.set_mark(P3, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    context = RuleContext.wrap(runtime)

    outcome = drive(runtime, context.damage(P1, P2, 1, nature=DamageNature.FIRE))

    assert (outcome.requested, outcome.dealt, outcome.nature) == (
        1,
        2,
        DamageNature.FIRE,
    )
    assert state.players[P2].health == 2 and state.players[P3].health == 2
    [follow_up] = outcome.follow_up
    assert (follow_up.dealt, follow_up.nature) == (2, DamageNature.FIRE)
    assert not is_chained(state, P2) and not is_chained(state, P3)


def test_skill_style_damage_context_uses_silver_lion_cap() -> None:
    runtime, _rules, _recorder, state = _runtime_with_armor({P2: "白银狮子"})
    context = RuleContext.wrap(runtime)

    outcome = drive(runtime, context.damage(P1, P2, 3))

    assert (outcome.requested, outcome.dealt) == (3, 1)
    assert state.players[P2].health == 3


def test_apply_damage_bypasses_profile_and_disabled_armor_skips_profile_modifiers() -> None:
    runtime, _rules, _recorder, state = _runtime_with_armor({P2: "藤甲"})
    runtime.set_phase_context(1, P1, "play")
    context = RuleContext.wrap(runtime)

    raw = drive(runtime, context.apply_damage(P1, P2, 1, nature=DamageNature.FIRE))

    assert (raw.requested, raw.dealt) == (1, 1)
    assert state.players[P2].health == 3

    disabled = drive(
        runtime,
        context.apply_rule_effect(
            source="test.damage-resolver/probe",
            subject=P2,
            modifier=DisableCapabilities(CapabilityCategory.ARMOR),
        ),
    )
    ignored = drive(runtime, context.resolve_damage(P1, P2, 1, nature=DamageNature.FIRE))

    assert (ignored.requested, ignored.dealt) == (1, 1)
    assert state.players[P2].health == 2
    drive(runtime, context.revoke_rule_effect(disabled))
    restored = drive(runtime, context.resolve_damage(P1, P2, 1, nature=DamageNature.FIRE))
    assert (restored.requested, restored.dealt) == (1, 2)
    assert state.players[P2].health == 0
