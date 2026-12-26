"""Independent evidence for 无双③ target-after triggers and use-bound effects.

The expected sequences below are derived from ``bahamut-2018.3-16``:

* sn=127 标准/標吕布 无双③: becoming the Duel target after applies a fixed
  two-Slash exchange for the opponent (one for the holder), or two for each
  participant when clause② already affects the Duel;
* sn=117 use flow: ``成为目标后`` is a later timing whose own triggers resolve
  before use settlement;
* sn=112 二.2(2)b / 脚注1 and 專題二: same-timing triggers run in character
  order, a skill newly gained at that timing may participate, and an already
  applied immediate effect survives loss of its source skill;
* sn=112 / sn=117 card-use flow: an effect scoped to one Duel use ends with
  that use instead of rewriting later Duels.

These tests exercise the real compiled skills, target-window dispatcher,
trigger lifecycle and Duel resolver. The oracle is a small independent
sequence simulator over the distilled source rules, not a call into production
helpers.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from typing import Any

import pytest

from generals.lv_bu import WUSHUANG
from sgs.contracts.ids import CardEffectId, CardUseId, PlayerId, SkillId
from sgs.contracts.trace import InvocationRecord, RuleEffectRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.authoring import CARD_TARGET, BoundPlayer, General, Skill
from sgs.rules.domain import RuleViolation, rule_effect_ledger
from sgs.rules.sdk import ModifierOp, ModifierSpec
from sgs.rules.standard_military.basic import SLASH
from sgs.rules.standard_military.tricks import DUEL, TrickCardRules, TrickUseStatus
from tests.helpers import drive, enter_play
from tests.test_standard_military_wushuang_rules import _runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
TARGET_KEY = "duel_target_slash_count"


@dataclass(frozen=True, slots=True)
class Clause3Observation:
    scenario: str
    played: tuple[PlayerId, ...]
    damaged: PlayerId | None
    target_trigger_commits: int
    target_effects_after: int
    target_count_after: int
    reconciled_ledger: bool


def _source_oracle(scenario: str) -> tuple[tuple[PlayerId, ...], PlayerId]:
    """Derive the played sequence and Duel damage target from sn=127/117/112."""

    user_has_clause2 = scenario in {"both"}
    clause3_active = scenario in {
        "target_has_clause3",
        "revoked_after_opportunity",
        "granted_during_window",
        "granted_after_earlier_target_turn",
        "both",
    }
    target_requirement = 2 if user_has_clause2 else 1
    user_requirement = 2 if clause3_active else 1
    remaining = {P1: 2, P2: 2}
    played: list[PlayerId] = []
    responder = P2
    while True:
        required = target_requirement if responder == P2 else user_requirement
        if remaining[responder] < required:
            return tuple(played), responder
        played.extend((responder,) * required)
        remaining[responder] -= required
        responder = P1 if responder == P2 else P2


def _observation_violations(observation: Clause3Observation) -> set[str]:
    expected_played, expected_damaged = _source_oracle(observation.scenario)
    violations: set[str] = set()
    if observation.played != expected_played:
        violations.add("source-target-after-or-use-bound-sequence")
    if observation.damaged != expected_damaged:
        violations.add("source-duel-damage-target")
    expected_commits = 0 if observation.scenario == "revoked_before_opportunity" else 1
    if observation.target_trigger_commits != expected_commits:
        violations.add("runtime-target-clause3-opportunity")
    if observation.target_effects_after != 0:
        violations.add("card-use-close-revokes-correlated-rule-effect")
    if observation.target_count_after != 1:
        violations.add("target-count-returns-to-base-after-use")
    if not observation.reconciled_ledger:
        violations.add("trace-ledger-reconciles-applied-revoked-effects")
    return violations


def _probe_general(
    suffix: str,
    skill_id: SkillId,
    *,
    priority: int,
    action: Callable[[BoundPlayer, Any], Awaitable[None]],
) -> type[General]:
    class Probe(General):
        id = f"test.wushuang-clause3.{suffix}"
        name = f"wushuang-clause3-{suffix}"
        faction = "test"
        max_health = 4

        probe = Skill("成为目标后探针", id=skill_id)

        @probe.trigger(
            CARD_TARGET.where(
                lambda self, event: event.actor is not None and event.payload.get("name") == DUEL
            ),
            priority=priority,
        )
        async def act(self: BoundPlayer, event: Any) -> None:
            await self.commit_skill()
            await action(self, event)

    return Probe


def _production_scenario(scenario: str) -> Clause3Observation:
    hands = {1: (DUEL, SLASH, SLASH), 2: (SLASH, SLASH)}
    probe_skill = SkillId(f"test.wushuang-clause3.{scenario}")
    instances: dict[str, int] = {}
    extra: tuple[type[General], ...] = ()
    setup: Callable[[Any, dict[str, int]], None]

    if scenario == "target_has_clause3":

        def setup(runtime: Any, _instances: dict[str, int]) -> None:
            runtime.revoke_skill(P1, 1, reason="证据：使用者不持有无双")
            runtime.grant_skill(P2, WUSHUANG)

        extra_general = None
    elif scenario == "revoked_before_opportunity":

        async def revoke_before(self: BoundPlayer, event: Any) -> None:
            del event
            await self.player(P2).revoke_skill(
                instances["target"], message="证据：在目标自己的机会前撤销无双"
            )

        extra_general = _probe_general(
            "revoke-before", probe_skill, priority=0, action=revoke_before
        )

        def setup(runtime: Any, instances: dict[str, int]) -> None:
            runtime.revoke_skill(P1, 1, reason="证据：使用者不持有无双")
            instances["target"] = runtime.grant_skill(P2, WUSHUANG)
            runtime.grant_skill(P1, probe_skill)

    elif scenario == "revoked_after_opportunity":

        async def revoke_after(self: BoundPlayer, event: Any) -> None:
            del event
            await self.player(P2).revoke_skill(
                instances["target"], message="证据：在目标自己的机会后撤销无双"
            )

        extra_general = _probe_general(
            "revoke-after", probe_skill, priority=-10, action=revoke_after
        )

        def setup(runtime: Any, instances: dict[str, int]) -> None:
            runtime.revoke_skill(P1, 1, reason="证据：使用者不持有无双")
            instances["target"] = runtime.grant_skill(P2, WUSHUANG)
            runtime.grant_skill(P2, probe_skill)

    elif scenario == "granted_during_window":

        async def grant_before(self: BoundPlayer, event: Any) -> None:
            del event
            await self.player(P2).grant_skill(WUSHUANG)

        extra_general = _probe_general("grant-during", probe_skill, priority=0, action=grant_before)

        def setup(runtime: Any, _instances: dict[str, int]) -> None:
            runtime.revoke_skill(P1, 1, reason="证据：使用者不持有无双")
            runtime.grant_skill(P1, probe_skill)

    elif scenario == "granted_after_earlier_target_turn":

        async def grant_later(self: BoundPlayer, event: Any) -> None:
            del event
            await self.player(P2).grant_skill(WUSHUANG)

        extra_general = _probe_general(
            "grant-after-turn", probe_skill, priority=0, action=grant_later
        )

        def setup(runtime: Any, _instances: dict[str, int]) -> None:
            runtime.revoke_skill(P1, 1, reason="证据：使用者不持有无双")
            runtime.grant_skill(P3, probe_skill)

    elif scenario == "both":
        extra_general = None

        def setup(runtime: Any, _instances: dict[str, int]) -> None:
            runtime.grant_skill(P2, WUSHUANG)

    else:
        raise AssertionError(f"unknown scenario {scenario!r}")

    if extra_general is not None:
        extra = (extra_general,)
    runtime, _basic, recorder, ids = _runtime(
        hands,
        seats=(1, 2, 3),
        extra_generals=extra,
    )
    setup(runtime, instances)
    state = runtime.state
    enter_play(runtime, 1, 1)

    duel = ids[1][0]
    outcome = drive(runtime, TrickCardRules(runtime).use_duel(P1, duel, P2))
    assert outcome.status is TrickUseStatus.DAMAGED

    played = tuple(item.player for item in outcome.duel_slashes)
    damaged = P1 if state.players[P1].health < 4 else P2
    assert {P1: state.players[P1].health, P2: state.players[P2].health}[damaged] == 3
    other = P2 if damaged == P1 else P1
    assert state.players[other].health == 4

    target_commits = sum(
        isinstance(record, InvocationRecord)
        and record.skill == WUSHUANG
        and record.owner == P2
        and record.status == "committed"
        for record in recorder.ordered()
    )
    active_target_effects = [
        effect
        for effect in rule_effect_ledger(runtime).active
        if getattr(effect.modifier, "key", None) == TARGET_KEY
    ]
    effect_records = [
        record for record in recorder.ordered() if isinstance(record, RuleEffectRecord)
    ]
    target_effect_records = [
        record
        for record in effect_records
        if record.modifier_kind == "numeric_modifier" and record.subject == P2
    ]
    applied_ids = {
        record.rule_effect_id for record in target_effect_records if record.action == "applied"
    }
    revoked_ids = {
        record.rule_effect_id for record in target_effect_records if record.action == "revoked"
    }
    should_have_applied = scenario != "revoked_before_opportunity"
    reconciled = (
        len(applied_ids) == (1 if should_have_applied else 0) and revoked_ids == applied_ids
    )
    count_after = TrickCardRules(runtime).context.queries.duel_target_slash_count(P2)
    assert state.invariant_violations() == []
    return Clause3Observation(
        scenario=scenario,
        played=played,
        damaged=damaged,
        target_trigger_commits=target_commits,
        target_effects_after=len(active_target_effects),
        target_count_after=count_after,
        reconciled_ledger=reconciled,
    )


SCENARIOS = (
    "target_has_clause3",
    "revoked_before_opportunity",
    "revoked_after_opportunity",
    "granted_during_window",
    "granted_after_earlier_target_turn",
    "both",
)


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_wushuang_clause3_production_scenarios_match_source_oracle(scenario: str) -> None:
    observation = _production_scenario(scenario)

    assert _observation_violations(observation) == set()


def test_wushuang_clause3_oracle_rejects_counterfactual_mutations() -> None:
    baseline = _production_scenario("target_has_clause3")
    revoked_before = _production_scenario("revoked_before_opportunity")
    revoked_after = _production_scenario("revoked_after_opportunity")
    assert _observation_violations(baseline) == set()
    assert _observation_violations(revoked_before) == set()
    assert _observation_violations(revoked_after) == set()

    assert "source-target-after-or-use-bound-sequence" in _observation_violations(
        replace(baseline, played=(P2, P1, P2, P1))
    )
    assert "source-duel-damage-target" in _observation_violations(replace(baseline, damaged=P2))
    assert "runtime-target-clause3-opportunity" in _observation_violations(
        replace(baseline, target_trigger_commits=0)
    )
    assert "runtime-target-clause3-opportunity" in _observation_violations(
        replace(revoked_before, target_trigger_commits=1)
    )
    assert "source-target-after-or-use-bound-sequence" in _observation_violations(
        replace(revoked_after, played=(P2, P1, P2, P1))
    )
    assert "card-use-close-revokes-correlated-rule-effect" in _observation_violations(
        replace(revoked_after, target_effects_after=1)
    )
    assert "target-count-returns-to-base-after-use" in _observation_violations(
        replace(revoked_after, target_count_after=2)
    )
    assert "trace-ledger-reconciles-applied-revoked-effects" in _observation_violations(
        replace(baseline, reconciled_ledger=False)
    )


def test_target_requirement_survives_loss_but_cannot_cross_into_a_nested_duel() -> None:
    """A later target trigger generates another Duel on the same, now ordinary, target."""

    probe = SkillId("test.wushuang-clause3.nested")
    seen: list[tuple[PlayerId, ...]] = []

    async def nested(self: BoundPlayer, event: Any) -> None:
        if event.actor != P1:
            return
        await self.revoke_skill(grant, message="外层已生效，内层无此技能")
        result = await self.request_generated_card_use(self.player(P3), DUEL, (P2,))
        # One Slash each, then P2 plays again and P3 cannot answer.
        seen.append(tuple(item.player for item in result.outcome.duel_slashes))

    extra = _probe_general("nested", probe, priority=-10, action=nested)
    runtime, _basic, _recorder, ids = _runtime(
        {1: (DUEL, SLASH), 2: (SLASH, SLASH, SLASH), 3: (SLASH,)},
        seats=(1, 2, 3),
        extra_generals=(extra,),
    )
    runtime.revoke_skill(P1, 1, reason="使用者无双仅用于初始化")
    grant = runtime.grant_skill(P2, WUSHUANG)
    runtime.grant_skill(P2, probe)
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, TrickCardRules(runtime).use_duel(P1, ids[1][0], P2))
    assert seen == [(P2, P3, P2)]
    assert tuple(item.player for item in outcome.duel_slashes) == (P2, P1)
    assert [runtime.state.players[p].health for p in (P1, P2, P3)] == [3, 4, 3]
    assert rule_effect_ledger(runtime).active == ()
    assert runtime.state.invariant_violations() == []


def test_generated_use_cannot_treat_stale_or_uncommitted_processing_as_a_parent() -> None:
    runtime, rules, _, ids = _runtime({1: (DUEL, SLASH), 2: ()})
    enter_play(runtime, 1, 1)
    drive(runtime, TrickCardRules(runtime).use_duel(P1, ids[1][0], P2))
    for card in ids[1]:
        runtime.state.move_cards((card,), ZoneRef(ZoneKind.PROCESSING))
        before = runtime.state.snapshot()
        with pytest.raises(RuleViolation, match="processing is not empty"):
            rules.table.validate(generated=True)
        assert runtime.state.snapshot() == before
        runtime.state.move_cards((card,), ZoneRef(ZoneKind.DISCARD))


@pytest.mark.parametrize(
    "key", ["duel_target_slash_count", "duel_slash_count", "slash_evade_count"]
)
def test_numeric_use_scope_is_exact_and_disjoint_from_effect_ids(key: str) -> None:
    runtime, rules, _, _ = _runtime({1: (), 2: ()})
    context = rules.context
    ledger = context.rule_effects
    query = getattr(context.queries, key)
    use = ModifierSpec(key, 0, 0, ModifierOp.ADD, 1)
    effect = ModifierSpec(key, 0, 0, ModifierOp.ADD, 2)
    drive(
        runtime,
        context.apply_rule_effect(
            source="probe.use", subject=P2, modifier=use, correlation_use=CardUseId(1)
        ),
    )
    drive(
        runtime,
        context.apply_rule_effect(
            source="probe.effect", subject=P2, modifier=effect, correlation_effect=CardEffectId(1)
        ),
    )
    assert query(P2) == query(P2, card_use=CardUseId(2)) == 1
    assert query(P2, card_use=CardUseId(1)) == 2
    assert ledger.numeric_modifiers(key, subject=P2) == ()
    assert ledger.numeric_modifiers(key, subject=P2, card_use=CardUseId(1)) == (use,)
    assert ledger.numeric_modifiers(key, subject=P2, card_effect=CardEffectId(1)) == (effect,)
