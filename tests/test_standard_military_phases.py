"""Production rule-layer tests for draw and discard phase resolution."""

from __future__ import annotations

import pytest

from generals.zhou_yu import YINGZI, ZhouYu
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.sdk import (
    ContentRegistry,
    ExtensionPackage,
    General,
    ModifierOp,
    ModifierSpec,
    RuleBook,
    Skill,
)
from sgs.rules.standard_military.phases import (
    DISCARD_PHASE,
    DRAW_PHASE,
    PhaseRuleViolation,
    TurnPhaseRules,
)
from tests.helpers import ScriptedPolicy, drive
from tests.test_standard_military_basic_rules import _runtime

P1, P2 = PlayerId(1), PlayerId(2)
PEACH = "桃"
FLASH = "闪"


def _pick_first_subset(
    _observation: Observation, _request: DecisionRequest, choice: ChoiceView
) -> Selection:
    assert choice.kind == "subset" and choice.minimum == choice.maximum
    items = tuple(pick(option.handle) for option in choice.options[: choice.minimum])
    return Selection("list", items=items)


def _book(*generals: type[object]) -> RuleBook:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.production-phases",
        version="1",
        generals=generals,
    )
    registry.install(package, digest="f" * 64)
    return RuleBook(registry.resolve())


LIMIT_SKILL = SkillId("test.production-phases.limit")
limit_skill = Skill("手牌上限", id=LIMIT_SKILL)


class LimitProbe(General):
    id = "test.production-phases.limit-probe"
    name = "limit-probe"
    faction = "test"
    max_health = 4

    limit = limit_skill

    @limit_skill.modifier()
    def hand_limit() -> ModifierSpec:
        return ModifierSpec("hand_limit", 0, 0, ModifierOp.ADD, 1, "test hand limit +1")


def test_draw_phase_draws_base_two_cards_and_zhou_yu_modifier_draws_three() -> None:
    runtime, _basic, _recorder, _ids = _runtime({}, seats=(1, 2))
    rules = TurnPhaseRules(runtime)
    runtime.set_phase_context(1, P1, DRAW_PHASE)

    outcome = drive(runtime, rules.resolve_draw_phase(P1))

    assert (outcome.player, outcome.count, len(outcome.drawn)) == (P1, 2, 2)
    assert runtime.state.hand(P1) == outcome.drawn

    runtime, _basic, _recorder, _ids = _runtime({}, seats=(1, 2))
    runtime.triggers = _book(ZhouYu)
    runtime.state.players[P1].skills.append(SkillGrant(1, YINGZI))
    rules = TurnPhaseRules(runtime)
    runtime.set_phase_context(1, P1, DRAW_PHASE)

    boosted = drive(runtime, rules.resolve_draw_phase(P1))

    assert (boosted.count, len(boosted.drawn)) == (3, 3)
    assert len(runtime.state.hand(P1)) == 3


def test_discard_phase_asks_for_exact_excess_and_moves_cards_to_discard() -> None:
    policy = ScriptedPolicy(_pick_first_subset)
    runtime, _basic, recorder, _ids = _runtime(
        {1: (FLASH, FLASH, FLASH, FLASH), 2: ()},
        policies={P1: policy},
        seats=(1, 2),
    )
    rules = TurnPhaseRules(runtime)
    runtime.state.players[P1].health = 2
    runtime.set_phase_context(1, P1, DISCARD_PHASE)
    hand_before = runtime.state.hand(P1)

    outcome = drive(runtime, rules.resolve_discard_phase(P1))

    assert (outcome.player, outcome.hand_size_before, outcome.hand_limit) == (P1, 4, 2)
    assert outcome.excess == 2 and outcome.discarded == hand_before[:2]
    assert runtime.state.hand(P1) == hand_before[2:]
    assert runtime.state.cards_in(ZoneRef(ZoneKind.DISCARD)) == hand_before[:2]
    decisions = [record for record in recorder.records if record.kind == "decision"]
    assert [record.context for record in decisions] == ["standard_military.phases/discard_choice"]


def test_discard_phase_uses_hand_limit_modifier_and_skips_when_within_limit() -> None:
    policy = ScriptedPolicy(_pick_first_subset)
    runtime, _basic, _recorder, _ids = _runtime(
        {1: (FLASH, FLASH, FLASH, FLASH), 2: ()},
        policies={P1: policy},
        seats=(1, 2),
    )
    runtime.triggers = _book(LimitProbe)
    runtime.state.players[P1].skills.append(SkillGrant(1, LIMIT_SKILL))
    runtime.state.players[P1].health = 2
    rules = TurnPhaseRules(runtime)
    runtime.set_phase_context(1, P1, DISCARD_PHASE)

    outcome = drive(runtime, rules.resolve_discard_phase(P1))

    assert (outcome.hand_limit, outcome.excess, len(outcome.discarded)) == (3, 1, 1)
    assert len(runtime.state.hand(P1)) == 3

    runtime2, _basic, recorder2, _ids = _runtime({1: (FLASH, FLASH), 2: ()}, seats=(1, 2))
    runtime2.state.players[P1].health = 2
    rules2 = TurnPhaseRules(runtime2)
    runtime2.set_phase_context(1, P1, DISCARD_PHASE)

    skipped = drive(runtime2, rules2.resolve_discard_phase(P1))

    assert skipped.excess == 0 and skipped.discarded == ()
    assert [record for record in recorder2.records if record.kind == "decision"] == []


def test_phase_resolution_rejects_wrong_phase_or_player() -> None:
    runtime, _basic, _recorder, _ids = _runtime({}, seats=(1, 2))
    rules = TurnPhaseRules(runtime)
    runtime.set_phase_context(1, P1, "play")

    with pytest.raises(PhaseRuleViolation, match="own entered draw phase"):
        drive(runtime, rules.resolve_draw_phase(P1))
    with pytest.raises(PhaseRuleViolation, match="own entered discard phase"):
        drive(runtime, rules.resolve_discard_phase(P1))

    runtime.set_phase_context(1, P1, DISCARD_PHASE)
    with pytest.raises(PhaseRuleViolation, match="own entered discard phase"):
        drive(runtime, rules.resolve_discard_phase(P2))
