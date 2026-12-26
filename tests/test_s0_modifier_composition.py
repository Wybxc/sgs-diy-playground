"""Source matrix for modifier composition and ambiguity on the live rules path."""

from __future__ import annotations

from itertools import permutations

import pytest

from generals import SGS_EXTENSION
from generals.huang_yue_ying import QI_CAI, HuangYueYing
from generals.xu_chu import LUOYI, XuChu
from generals.zhang_fei import PAOXIAO, ZhangFei
from generals.zhang_liao import TU_XI, ZhangLiao
from generals.zhou_yu import YINGZI, ZhouYu
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import DecisionRecord, InvocationRecord
from sgs.rules.authoring import BoundPlayer
from sgs.rules.domain import RecoveryQuery, RuleViolation
from sgs.rules.domain.patterns import DRAW_PHASE_BODY_EVENT, DRAW_PHASE_START_SECOND_EVENT
from sgs.rules.sdk import General, ModifierOp, ModifierSpec, Skill
from sgs.rules.standard_military.actions import generate_play_actions
from sgs.rules.standard_military.basic import SLASH
from sgs.rules.standard_military.phases import TurnPhaseRules
from sgs.rules.standard_military.play import ModifierConflict
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from sgs.simulation.production import DevelopmentConfig, run_development_game
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_s0_official_modifier_keys_evidence import _apply_temp, _equip, _revoke
from tests.test_s0_reference_general_evidence import _end_phase_rule_event, _start_phase_event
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


@pytest.mark.parametrize("name", ["顺手牵羊", "兵粮寸断"])
def test_trick_waiver_is_neither_an_additive_zero_nor_a_finite_positive_limit(name: str) -> None:
    runtime, rules, _, ids = _runtime(
        {1: (name,), 2: ("闪",), 3: ("杀",)}, seats=(1, 2, 3, 4), triggers=_book(HuangYueYing)
    )
    enter_play(runtime)
    query = rules.context.queries

    def targets() -> set[PlayerId]:
        return {
            action.targets[0]
            for action in generate_play_actions(rules, P1).iter_actions()
            if isinstance(action, UseCardRequest) and action.name == name
        }

    far = PlayerId(3)
    request = UseCardRequest(P1, name, targets=(far,), materials=(ids[1][0],))
    assert P2 in targets() and far not in targets()
    _apply_temp(
        runtime,
        rules,
        P1,
        ModifierSpec("trick_distance_limit", 0, 0, ModifierOp.ADD, -1),
        source="shortened",
    )
    assert query.trick_distance_limit(P1, name) == 0 and not targets()
    before = runtime.state.snapshot()
    with pytest.raises(RuleViolation, match="distance limit"):
        drive(runtime, use_card(rules, request))
    assert runtime.state.snapshot() == before
    cap = _apply_temp(
        runtime,
        rules,
        P1,
        ModifierSpec("trick_distance_limit", 10, 1, ModifierOp.SET, 1),
        source="finite",
    )
    grant = runtime.grant_skill(P1, QI_CAI)
    assert query.trick_distance_limit(P1, name) is None
    assert far in targets() and query.trick_distance_limit(P2, name) == 1
    denial = _apply_temp(
        runtime,
        rules,
        P1,
        ModifierSpec("trick_distance_limit", -50, 0, ModifierOp.PROHIBIT, 0),
        source="ban",
    )
    assert not targets()
    with pytest.raises(RuleViolation, match="prohibited"):
        drive(runtime, use_card(rules, request))
    _revoke(runtime, rules, denial)
    runtime.revoke_skill(P1, grant, reason="失去距离豁免")
    assert query.trick_distance_limit(P1, name) == 1 and far not in targets()
    _revoke(runtime, rules, cap)
    assert query.trick_distance_limit(P1, name) == 0 and not targets()
    runtime.grant_skill(P1, QI_CAI)
    drive(runtime, use_card(rules, request))
    assert ids[1][0] not in runtime.state.hand(P1)
    assert not runtime.state.invariant_violations()


@pytest.mark.parametrize("living", [False, True])
def test_only_living_holders_supply_static_corrections_to_other_seats(living: bool) -> None:
    skill = SkillId("test.global-recovery")

    class Support(General):
        id = "test.recovery"
        name = "回复光环"
        faction = "test"
        max_health = 4
        bonus = Skill("援助", id=skill)

        @bonus.recovery_rule(layer=0, priority=0, bonus=1)
        def healing(self: BoundPlayer, query: RecoveryQuery) -> bool:
            return self.id != query.target.id

        @bonus.modifier()
        def quota() -> ModifierSpec:
            return ModifierSpec("hand_limit", 0, 0, ModifierOp.ADD, 1)

    book = _book(Support)
    runtime, rules, _, ids = _runtime({1: ("桃",)}, seats=(1, 2, 3), triggers=book)
    runtime.grant_skill(P2, skill)
    state = runtime.state
    state.players[P1].health = 1
    state.players[P2].alive = living
    enter_play(runtime)
    drive(runtime, rules.use_peach(P1, ids[1][0]))
    assert state.players[P1].health == (3 if living else 2)
    assert bool(book.modifier_contributions("hand_limit", state, subject=P2)) is living


def test_selected_general_contributors_match_the_source_inventory() -> None:
    """Catch a new conflicting static category in the selected 25-person pool."""

    skills = SGS_EXTENSION.skills
    assert len(SGS_EXTENSION.generals) == 25 and len(skills) == 40
    actual = sorted(
        (str(skill.id), m.key, str(m.op), None if m.op is ModifierOp.UNLIMITED else m.value)
        for skill in skills
        for m in skill.modifiers
    )
    # sn=125–127 and the cross-cutting settlement rules, independently
    # enumerated by source. Unknown additions must be adjudicated explicitly.
    assert actual == [
        ("standard.mashu", "distance", "add", -1),
        ("standard.paoxiao", "strike_limit", "unlimited", None),
        ("standard.qicai", "trick_distance_limit", "unlimited", None),
    ]
    # The query preview has no standing contribution to an actual use.
    assert sorted(
        (str(skill.id), m.key, str(m.op), m.value)
        for skill in skills
        for trigger in skill.triggers
        if (m := trigger.preview_modifier) is not None
    ) == [
        ("standard.wushuang", "duel_slash_count", "set", 2),
        ("standard.wushuang", "slash_evade_count", "set", 2),
    ]
    assert sorted((str(s.id), str(r.op)) for s in skills for r in s.target_rules) == [
        ("standard.kongcheng", "forbid"),
        ("standard.qianxun", "forbid"),
    ]
    assert [(str(s.id), r.bonus) for s in skills for r in s.recovery_rules] == [
        ("standard.jiuyuan", 1)
    ]
    assert not any(s.response_rules for s in skills)


@pytest.mark.parametrize("zero", [False, True])
def test_live_rated_draw_categories_are_independent_of_grant_order(zero: bool) -> None:
    """sn=110: addition, a cost requiring a positive count, and change to zero."""

    for order in permutations((YINGZI, LUOYI, TU_XI)):
        runtime, _, recorder, ids = _runtime(
            {2: ("闪",)} if zero else {},
            triggers=_book(ZhangLiao, ZhouYu, XuChu),
            policies={P1: ScriptedPolicy(_select_first_list)},
        )
        state = runtime.state
        for skill in order:
            runtime.grant_skill(P1, skill)
        rules = TurnPhaseRules(runtime)
        runtime.set_phase_context(1, P1, "draw")
        _start_phase_event(runtime, P1, "draw", timing=DRAW_PHASE_START_SECOND_EVENT)
        _start_phase_event(runtime, P1, "draw", timing=DRAW_PHASE_BODY_EVENT)
        result = drive(runtime, rules.resolve_draw_phase(P1))
        commits = [
            r.skill
            for r in recorder.ordered()
            if isinstance(r, InvocationRecord) and r.status == "committed"
        ]
        if zero:
            assert commits == [TU_XI, YINGZI]
            assert result.count == 0 and not result.drawn
            assert state.hand(P1) == tuple(ids[2])
        else:
            assert sorted(commits) == sorted([LUOYI, YINGZI])
            assert result.count == 2 and len(result.drawn) == len(state.hand(P1)) == 2
        _end_phase_rule_event(runtime, P1)
        assert rules.context.queries.draw_count(P1) == 2
        assert not state.invariant_violations()
