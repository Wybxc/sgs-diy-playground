"""Production rule-layer tests for draw and discard phase resolution."""

from __future__ import annotations

import pytest

from generals.zhou_yu import YINGZI, ZhouYu
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import InvocationRecord, RuleEffectRecord
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import DRAW_PHASE_BODY_EVENT, RuleEffectEvent
from sgs.rules.domain.context_profiles import wrap_runtime_context
from sgs.rules.sdk import (
    ContentRegistry,
    ExtensionPackage,
    General,
    ModifierOp,
    ModifierSpec,
    RuleBook,
    Skill,
)
from sgs.rules.standard_military.loop import PHASE_END_EVENT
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


ZERO_DRAW_SKILL = SkillId("test.production-phases.zero-draw")
zero_draw_skill = Skill("额定摸牌归零", id=ZERO_DRAW_SKILL)


class ZeroDrawProbe(General):
    id = "test.production-phases.zero-draw-probe"
    name = "zero-draw-probe"
    faction = "test"
    max_health = 4

    zero = zero_draw_skill

    @zero_draw_skill.modifier()
    def draw_count() -> ModifierSpec:
        return ModifierSpec("draw_count", 0, 0, ModifierOp.SET, 0, "test rated draw count 0")


def _pick_last(
    _observation: Observation, _request: DecisionRequest, choice: ChoiceView
) -> Selection:
    return pick(choice.options[-1].handle)


def _dispatch_draw_phase_body(runtime: GameRuntime, player: PlayerId, phase: str) -> None:
    drive(
        runtime,
        runtime.dispatch(
            DRAW_PHASE_BODY_EVENT,
            actor=player,
            targets=(player,),
            summary="test phase body",
            payload={"player": int(player), "phase": phase, "turn": 1},
        ),
    )


def test_draw_phase_draws_base_two_and_optional_zhou_yu_modifier_draws_three() -> None:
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
    _dispatch_draw_phase_body(runtime, P1, DRAW_PHASE)
    assert rules.context.queries.draw_count(P1) == 3

    boosted = drive(runtime, rules.resolve_draw_phase(P1))

    assert (boosted.count, len(boosted.drawn)) == (3, 3)
    assert len(runtime.state.hand(P1)) == 3
    drive(
        runtime,
        wrap_runtime_context(runtime).signal_rule_event(
            RuleEffectEvent(PHASE_END_EVENT, subject=P1)
        ),
    )
    assert rules.context.queries.draw_count(P1) == 2

    declined, _basic, dec_recorder, _ids = _runtime(
        {},
        policies={P1: ScriptedPolicy(_pick_last)},
        seats=(1, 2),
    )
    declined.triggers = _book(ZhouYu)
    declined.state.players[P1].skills.append(SkillGrant(1, YINGZI))
    declined_rules = TurnPhaseRules(declined)
    declined.set_phase_context(1, P1, DRAW_PHASE)
    _dispatch_draw_phase_body(declined, P1, DRAW_PHASE)

    unboosted = drive(declined, declined_rules.resolve_draw_phase(P1))

    assert (unboosted.count, len(unboosted.drawn)) == (2, 2)
    assert not [record for record in dec_recorder.records if isinstance(record, RuleEffectRecord)]
    invocations = [
        record for record in dec_recorder.records if isinstance(record, InvocationRecord)
    ]
    assert [record.status for record in invocations] == [
        "opportunity",
        "started",
        "declined",
        "completed",
    ]


def test_zhou_yu_optional_add_still_obeys_rated_draw_count_zero_override() -> None:
    runtime, _basic, recorder, _ids = _runtime({}, seats=(1, 2))
    runtime.triggers = _book(ZhouYu, ZeroDrawProbe)
    state = runtime.state
    state.players[P1].skills.extend((SkillGrant(1, YINGZI), SkillGrant(2, ZERO_DRAW_SKILL)))
    rules = TurnPhaseRules(runtime)
    runtime.set_phase_context(1, P1, DRAW_PHASE)
    _dispatch_draw_phase_body(runtime, P1, DRAW_PHASE)

    assert rules.context.queries.draw_count(P1) == 0
    outcome = drive(runtime, rules.resolve_draw_phase(P1))

    assert (outcome.count, outcome.drawn, state.hand(P1)) == (0, (), ())
    effects = [record for record in recorder.records if isinstance(record, RuleEffectRecord)]
    assert [(record.modifier_kind, record.action) for record in effects] == [
        ("numeric_modifier", "applied")
    ]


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
