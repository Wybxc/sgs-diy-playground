"""Source matrix for modifier composition and ambiguity on the live rules path."""

from __future__ import annotations

from itertools import permutations

import pytest

from generals.xu_chu import LUOYI, XuChu
from generals.zhang_fei import PAOXIAO, ZhangFei
from generals.zhang_liao import TU_XI, ZhangLiao
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import DecisionRecord, InvocationRecord
from sgs.rules.domain import RuleViolation
from sgs.rules.domain.patterns import DRAW_PHASE_BODY_EVENT, DRAW_PHASE_START_SECOND_EVENT
from sgs.rules.sdk import General, ModifierOp, ModifierSpec, Skill
from sgs.rules.standard_military.actions import generate_play_actions
from sgs.rules.standard_military.basic import SLASH
from sgs.rules.standard_military.play import ModifierConflict
from sgs.rules.standard_military.usage import UseCardRequest
from sgs.simulation.production import DevelopmentConfig, run_development_game
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_s0_official_modifier_keys_evidence import _apply_temp, _equip, _revoke
from tests.test_s0_reference_general_evidence import _start_phase_event
from tests.test_s0_skill_lifecycle_evidence import _select_first_list
from tests.test_standard_military_basic_rules import _runtime
from tests.test_standard_military_modifier_composition import _book

P1, P2 = PlayerId(1), PlayerId(2)


@pytest.mark.parametrize("equipment", [False, True])
def test_unbounded_slash_is_a_category_and_denial_is_still_effective(equipment: bool) -> None:
    runtime, rules, _, ids = _runtime({1: (SLASH,)}, triggers=_book(ZhangFei))
    enter_play(runtime)
    if equipment:
        _equip(runtime, P1, "诸葛连弩")
    grant = runtime.grant_skill(P1, PAOXIAO)
    query = rules.context.queries
    limit = _apply_temp(
        runtime,
        rules,
        P1,
        ModifierSpec("strike_limit", 99, 8, ModifierOp.SET, 1),
        source="other.limit",
    )
    assert query.use_limit(P1, SLASH) is None
    assert query.use_limit(P2, SLASH) == 1
    assert query.use_limit(P1, "酒") == 1
    deny = _apply_temp(
        runtime,
        rules,
        P1,
        ModifierSpec("strike_limit", -5, 0, ModifierOp.PROHIBIT, 0, "ban"),
        source="other.ban",
    )
    assert query.use_limit(P1, SLASH) == 0
    assert not any(
        isinstance(a, UseCardRequest) for a in generate_play_actions(rules, P1).iter_actions()
    )
    before = runtime.state.snapshot()
    with pytest.raises(RuleViolation, match="already used"):
        drive(runtime, rules.use_slash(P1, ids[1][0], P2))
    assert runtime.state.snapshot() == before
    _revoke(runtime, rules, deny)
    assert query.use_limit(P1, SLASH) is None
    runtime.revoke_skill(P1, grant, reason="loss")
    assert query.use_limit(P1, SLASH) == (None if equipment else 1)
    _revoke(runtime, rules, limit)
    assert query.use_limit(P1, SLASH) == (None if equipment else 1)


@pytest.mark.parametrize(
    "timing,skill",
    [
        (DRAW_PHASE_BODY_EVENT, LUOYI),
        (DRAW_PHASE_START_SECOND_EVENT, TU_XI),
    ],
)
def test_zero_rated_draw_cannot_pay_a_draw_adjustment(timing: str, skill: SkillId) -> None:
    runtime, rules, recorder, _ = _runtime(
        {2: ("闪",)},
        triggers=_book(XuChu, ZhangLiao),
        policies={P1: ScriptedPolicy(_select_first_list)},
    )
    runtime.set_phase_context(1, P1, "draw")
    runtime.grant_skill(P1, skill)
    zero = _apply_temp(
        runtime, rules, P1, ModifierSpec("draw_count", 0, 0, ModifierOp.SET, 0), source="no.draw"
    )
    assert rules.context.queries.draw_count(P1) == 0
    before = runtime.state.snapshot()
    _start_phase_event(runtime, P1, "draw", timing=timing)
    assert not any(isinstance(r, (InvocationRecord, DecisionRecord)) for r in recorder.records)
    assert runtime.state.snapshot() == before
    _revoke(runtime, rules, zero)
    _start_phase_event(runtime, P1, "draw", timing=timing)
    assert [
        r.skill
        for r in recorder.records
        if isinstance(r, InvocationRecord) and r.status == "committed"
    ] == [skill]
    assert rules.context.queries.draw_count(P1) == (1 if skill == LUOYI else 0)


def test_unbounded_range_is_distinct_from_a_large_finite_range_in_actual_play() -> None:
    runtime, rules, _, ids = _runtime({1: (SLASH,)})
    enter_play(runtime)
    _apply_temp(
        runtime, rules, P1, ModifierSpec("distance", 0, 0, ModifierOp.SET, 10**12), source="far"
    )
    _apply_temp(
        runtime,
        rules,
        P1,
        ModifierSpec("attack_range", 0, 0, ModifierOp.ADD, 10**9 - 1),
        source="long",
    )
    query = rules.context.queries
    assert not query.in_attack_range(P1, P2)
    _apply_temp(
        runtime,
        rules,
        P1,
        ModifierSpec("attack_range", 0, 0, ModifierOp.UNLIMITED, 0),
        source="unbounded",
    )
    assert not query.in_attack_range(P1, P1)
    assert query.in_attack_range(P1, P2)
    assert any(
        isinstance(a, UseCardRequest) for a in generate_play_actions(rules, P1).iter_actions()
    )
    drive(runtime, rules.use_slash(P1, ids[1][0], P2))
    assert runtime.state.players[P2].health == 3


def test_explicit_priority_and_category_composition_are_registration_independent() -> None:
    # Compare all 24 registration orders. Final overrides defeat base and additive
    # categories. Author-supplied ranks distinguish development extensions only.
    entries = (
        ModifierSpec("hand_limit", 1, 9, ModifierOp.SET, 3),
        ModifierSpec("hand_limit", 2, 0, ModifierOp.SET, 5),
        ModifierSpec("hand_limit", 2, 1, ModifierOp.SET, 6),
        ModifierSpec("hand_limit", 3, 1, ModifierOp.ADD, 1),
    )
    for permutation in permutations(entries):
        runtime, rules, _, _ = _runtime({})
        effects = {}
        for spec in permutation:
            effects[spec.value] = _apply_temp(runtime, rules, P1, spec, source=f"cap.{spec.value}")
        query = rules.context.queries
        for value in (6, 5, 3):
            before = runtime.state.snapshot()
            assert query.hand_limit(P1) == value
            assert query.hand_limit(P2) == 4
            assert runtime.state.snapshot() == before
            _revoke(runtime, rules, effects[value])
        assert query.hand_limit(P1) == 5


@pytest.mark.parametrize("values", [(1, 2), (2, 1)])
def test_ambiguous_top_rank_is_not_silently_decided_by_allocation_order(
    values: tuple[int, int],
) -> None:
    runtime, rules, recorder, _ = _runtime({1: (SLASH,)})
    enter_play(runtime)
    effects = [
        _apply_temp(
            runtime,
            rules,
            P1,
            ModifierSpec("strike_limit", 1, 0, ModifierOp.SET, n),
            source=f"cap.{n}",
        )
        for n in (*values, 2)
    ]
    before = runtime.state.snapshot()
    total = len(recorder.records)
    with pytest.raises(ModifierConflict) as error:
        generate_play_actions(rules, P1)
    assert "cap.1=1" in str(error.value) and "cap.2=2" in str(error.value)
    assert "strike_limit" in str(error.value)
    assert runtime.state.snapshot() == before and len(recorder.records) == total
    top = _apply_temp(
        runtime, rules, P1, ModifierSpec("strike_limit", 1, 1, ModifierOp.SET, 4), source="dominant"
    )
    assert rules.context.queries.use_limit(P1, SLASH) == 4
    _revoke(runtime, rules, top)
    with pytest.raises(ModifierConflict):
        rules.context.queries.use_limit(P1, SLASH)
    _revoke(runtime, rules, effects[values.index(1)])
    assert rules.context.queries.use_limit(P1, SLASH) == 2


class _Conflicting(General):
    id = "test.incompatible-limits"
    name = "等阶冲突"
    faction = "test"
    max_health = 4
    conflict = Skill("冲突")

    @conflict.modifier()
    def limits() -> tuple[ModifierSpec, ...]:
        return tuple(ModifierSpec("hand_limit", 0, 0, ModifierOp.SET, n) for n in (1, 2))


def test_eight_seat_conflicting_extension_does_not_generate_a_victory() -> None:
    game = run_development_game(
        DevelopmentConfig(seed=7, generals=(_Conflicting.id,) * 8, policy="structured"),
        content=_book(_Conflicting).bundle,
    )
    assert game.status == "rule-violation"
    assert game.error and "ambiguous hand_limit" in game.error and _Conflicting.id in game.error
    assert game.trace.outcome is not None and "victory" not in game.trace.outcome
