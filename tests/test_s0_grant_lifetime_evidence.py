"""Grant lifetime witnesses from sn=110 (skills), sn=112 §二.2 and sn=118 H/O.

Inputs: A starts with a single card and an accepted invocation. A and B
hold distinct copies of a +1 draw skill. A gives B an independent turn +2
and a one-shot after-damage recovery. In the middle, remove A's grant or
kill A. Never derive expectations from engine queries or recorded outcomes.
"""

from __future__ import annotations

from dataclasses import dataclass, fields, replace
from typing import Any

import pytest

from generals.ma_chao import MASHU, MaChao
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import (
    EventRecord,
    InvocationRecord,
    RuleEffectRecord,
    StateRecord,
    apply_operations,
)
from sgs.engine.scheduler import TurnScheduler
from sgs.rules.authoring import (
    PHASE_START,
    TURN_END,
    AfterDamageRecovery,
    BoundPlayer,
    General,
    Skill,
    add_mark,
    mark,
)
from sgs.rules.domain import RuleEffectUntil
from sgs.rules.sdk import ModifierOp, ModifierSpec, OncePerGame, RuleBook
from sgs.rules.standard_military.loop import run_game
from sgs.rules.standard_military.observation import build_production_observation
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime
from tests.test_trigger_limits import _bundle

A, B, C, D = (PlayerId(i) for i in (1, 2, 3, 4))
LEND = SkillId("test.lifetime/ember")


@dataclass(frozen=True)
class Lifetime:
    held_after_interruption: bool
    retained_old_cells: bool
    live_skills: tuple[str, ...]
    target_skills: tuple[str, ...]
    mark_after_interruption: int
    draw_during: int
    draw_after: int
    health: tuple[int, ...]
    damage_sources: tuple[int | None, ...]
    recoveries: int
    recovery_attributed: bool
    effects_closed_once: bool
    issuer_steps: tuple[str, ...]
    cleanup_atomic: bool


def _expected(death: bool) -> Lifetime:
    return Lifetime(
        held_after_interruption=False,
        retained_old_cells=False,
        live_skills=(),
        target_skills=(str(LEND),),
        mark_after_interruption=0,
        draw_during=2 + 1 + 2,
        draw_after=2 + 1,
        health=(4, 3),
        damage_sources=(None, None) if death else (1, 1),
        recoveries=1,
        recovery_attributed=True,
        effects_closed_once=True,
        issuer_steps=("opportunity", "started", "committed", "completed"),
        cleanup_atomic=True,
    )


def _violations(observed: Lifetime, death: bool) -> set[str]:
    expected = _expected(death)
    return {
        f.name for f in fields(expected) if getattr(expected, f.name) != getattr(observed, f.name)
    }


def _exercise(death: bool) -> Lifetime:
    during: list[tuple[bool, int, int]] = []
    health: list[int] = []

    class Lantern(General):
        id = "test.lifetime.lantern"
        name = "留灯"
        faction = "test"
        max_health = 4
        source = Skill("照夜", id=LEND)

        @source.modifier()
        def extra() -> ModifierSpec:
            return ModifierSpec("draw_count", 0, 0, ModifierOp.ADD, 1, "while held")

        @source.trigger(
            PHASE_START.where(lambda owner, event: owner.id == event.actor == A),
            limit=OncePerGame(),
        )
        async def onward(self: BoundPlayer, event: Any) -> None:
            await self.commit_skill()
            target = self.player(B)
            await self.set_counter("paid", 1)
            await add_mark(target, "flame", 1)
            until = RuleEffectUntil(TURN_END.timing, subject=A)
            await target.apply_rule_effect(
                ModifierSpec("draw_count", 0, 0, ModifierOp.ADD, 2, "until end"),
                until=until,
            )
            await target.apply_rule_effect(AfterDamageRecovery(), until=until)
            if death:
                await self.damage(self, 4)
            else:
                await self.revoke_skill(self.instance)
            during.append((self.holds_current_grant, mark(target, "flame"), target.draw_count))
            for _ in range(2):
                await self.damage(target, 1)
                health.append(target.hp)

    runtime, rules, recorder, ids = _runtime(
        {1: ("杀",)}, seats=(1, 2, 3), triggers=RuleBook(_bundle(Lantern))
    )
    runtime.scheduler = TurnScheduler(
        ("end",), (A, B, C), lambda player: runtime.player(player).alive
    )
    state = runtime.state
    snapshot = state.snapshot()
    old = runtime.grant_skill(A, LEND)
    runtime.grant_skill(B, LEND)
    result = drive(runtime, run_game(runtime, max_phases=2))
    assert result.stop_reason == "max_phases"
    assert not state.invariant_violations()
    assert state.players[A].alive != death
    [inside] = during
    records = recorder.records
    subjects = {p.id: p.skills for p in build_production_observation(runtime, C).players}
    calls = [
        r for r in records if isinstance(r, InvocationRecord) and r.skill == LEND and r.owner == A
    ]
    effects = [r for r in records if isinstance(r, RuleEffectRecord)]
    registrations = [r for r in effects if r.action == "applied"]
    [healing] = [r for r in registrations if r.modifier_kind == "after_damage_recovery"]
    events = [r for r in records if isinstance(r, EventRecord)]
    healed = [r for r in events if r.timing == "healed"]
    incoming = [r for r in events if r.timing == "damage.before" and r.targets == (B,)]
    # Walk the actual recorded patches. At the exact membership loss, the
    # original mark, usage limit and private counter must also be absent.
    transitions: list[bool] = []
    for r in records:
        if not isinstance(r, StateRecord):
            continue
        before = bool(snapshot["players"]["1"]["skills"])
        charged = len(snapshot["counters"]) == 2 and bool(snapshot["usage_scopes"])
        lit = bool(snapshot["marks"])
        apply_operations(snapshot, r.operations)
        if before and not snapshot["players"]["1"]["skills"]:
            transitions.append(
                charged
                and lit
                and not any(
                    snapshot[k]
                    for k in (
                        "counters",
                        "usage_scopes",
                        "marks",
                        "mark_sources",
                        "mark_contributions",
                    )
                )
                and (ids[1][0] in snapshot["zones"]["discard:"]) == death
            )
    assert snapshot == state.snapshot()
    return Lifetime(
        held_after_interruption=inside[0],
        retained_old_cells=any(
            who == A and instance == old
            for cells in (state.counters, state.usage_scopes)
            for who, instance, _ in cells
        ),
        live_skills=subjects[A],
        target_skills=subjects[B],
        mark_after_interruption=inside[1],
        draw_during=inside[2],
        draw_after=rules.context.queries.draw_count(B),
        health=tuple(health),
        damage_sources=tuple(r.payload["source"] for r in incoming),
        recoveries=len(healed),
        recovery_attributed=all(
            r.source_skill == LEND and r.payload["source_rule_effect"] == healing.rule_effect_id
            for r in healed
        ),
        effects_closed_once=(
            len(effects) == 4
            and len(registrations) == 2
            and not rules.context.rule_effects.active
            and all(
                r.source == f"skill:{LEND}#instance:{old}@invocation:{calls[0].invocation_id}"
                and r.subject == B
                and [x.action for x in effects if x.rule_effect_id == r.rule_effect_id]
                == ["applied", "revoked"]
                for r in registrations
            )
        ),
        issuer_steps=tuple(r.status for r in calls),
        cleanup_atomic=transitions == [True],
    )


@pytest.mark.parametrize("death", [False, True])
def test_committed_effects_survive_disposal_of_the_source_grant(death: bool) -> None:
    observed = _exercise(death)
    assert not _violations(observed, death), observed


@pytest.mark.parametrize("death", [False, True])
def test_grant_lifetime_oracle_rejects_each_counterfactual(death: bool) -> None:
    correct = _expected(death)
    for field in fields(correct):
        old = getattr(correct, field.name)
        replacement = (
            not old
            if isinstance(old, bool)
            else old + 1
            if isinstance(old, int)
            else (*old, "extra")
        )
        corrupted = replace(correct, **{field.name: replacement})
        assert _violations(corrupted, death) == {field.name}
    assert _violations(correct, not death) == {"damage_sources"}


def test_duplicate_static_grants_stack_and_only_lost_copy_stops() -> None:
    runtime, rules, _log, _ids = _runtime(
        {}, seats=(1, 2, 3, 4, 5, 6), triggers=RuleBook(_bundle(MaChao))
    )
    distance = rules.context.queries.distance
    assert distance(A, D) == 3
    first = runtime.grant_skill(A, MASHU)
    second = runtime.grant_skill(A, MASHU)
    runtime.grant_skill(D, MASHU)
    assert (distance(A, D), distance(D, A)) == (1, 2)
    drive(runtime, runtime.revoke_skill_effect(A, first, reason="lose first copy"))
    assert (distance(A, D), distance(D, A)) == (2, 2)
    drive(runtime, runtime.revoke_skill_effect(A, second, reason="lose second copy"))
    assert (distance(A, D), distance(D, A)) == (3, 2)
    assert not runtime.state.invariant_violations()


def test_cardless_departure_retires_unspent_skills_without_fake_move() -> None:
    runtime, rules, recorder, _ = _runtime({}, seats=(1, 2, 3), triggers=RuleBook(_bundle(MaChao)))
    runtime.grant_skill(A, MASHU)
    runtime.grant_skill(B, MASHU)
    enter_play(runtime, 3)
    drive(runtime, rules.context.resolve_damage(C, A, 4))
    assert not runtime.player(A).alive and not runtime.player(A).skills
    assert [grant.skill for grant in runtime.player(B).skills] == [MASHU]
    assert not any(
        isinstance(r, EventRecord) and r.timing == "cards_moved" for r in recorder.records
    )
    assert not runtime.state.invariant_violations()
