"""Losing a grant inside an accepted effect cannot recreate its private cells."""

from __future__ import annotations

from typing import Any

import pytest

from generals.liu_bei import RENDE, LiuBei
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import InvocationRecord
from sgs.rules.authoring import CARDS_MOVED, BoundPlayer, General, Skill, add_mark, set_mark
from sgs.rules.domain import RuleViolation
from sgs.rules.sdk import OncePerTurn, RuleBook
from sgs.rules.standard_military.actions import execute_play_action
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_s0_reference_liu_bei_rende_evidence import _ControllerPolicy, _rende_action
from tests.test_skill_context import _bundle
from tests.test_standard_military_basic_rules import _runtime

P1, P2 = PlayerId(1), PlayerId(2)
BREAK = SkillId("test.grant-write.break")
PROBE = SkillId("test.grant-write.probe")
WINDOW = "test.grant-write/window"


def test_rende_loses_its_grant_during_give_without_losing_the_committed_recovery() -> None:
    class Break(General):
        id = "test.grant-write.interrupt"
        name = "Nested revocation"
        faction = "test"
        max_health = 4
        interrupt = Skill("中断", id=BREAK)

        @interrupt.trigger(CARDS_MOVED, limit=OncePerTurn())
        async def interrupt_gift(self: BoundPlayer, event: Any) -> None:
            await self.commit_skill()
            donor = self.player(P1)
            await donor.revoke_skill(RENDE)
            await donor.grant_skill(RENDE)

    policy = _ControllerPolicy()
    runtime, rules, recorder, ids = _runtime(
        {1: ("闪", "桃", "杀")},
        triggers=RuleBook(_bundle(LiuBei, Break)),
        policies={P1: ScriptedPolicy(policy)},
    )
    old = runtime.grant_skill(P1, RENDE)
    runtime.grant_skill(P2, BREAK)
    runtime.change_health(P1, -2, reason="wounded before play")
    enter_play(runtime)
    policy.plan = ((0, 1), "seat-2")
    drive(runtime, execute_play_action(rules, P1, _rende_action(rules)))
    state = runtime.state
    [replacement] = state.players[P1].skills
    assert replacement.skill == RENDE and replacement.instance != old
    assert state.hand(P2) == tuple(ids[1][:2]) and state.players[P1].health == 3
    assert [
        r.status for r in recorder.records if isinstance(r, InvocationRecord) and r.skill == RENDE
    ] == ["committed", "started", "completed"]
    assert not any(key[0] == P1 for key in state.counters)
    policy.plan = ((0,), "seat-2")
    drive(runtime, execute_play_action(rules, P1, _rende_action(rules)))
    assert state.hand(P2) == tuple(ids[1]) and state.players[P1].health == 3
    assert {key[1] for key in state.counters if key[0] == P1} == {replacement.instance}
    assert not state.invariant_violations()


@pytest.mark.parametrize("kind", ["counter", "overwrite", "add", "wrong_owner", "limit"])
def test_deferred_write_rechecks_the_concrete_grant_at_execution(kind: str) -> None:
    class Probe(General):
        id = "test.grant-write.probe.general"
        name = "Stale write probe"
        faction = "test"
        max_health = 4
        probe = Skill("探查", id=PROBE)

        @probe.trigger(WINDOW, limit=OncePerTurn())
        async def enter(self: BoundPlayer, event: Any) -> None:
            if self.instance != old:
                return
            await self.commit_skill()
            other = self.player(P2)
            if kind == "wrong_owner":
                await other.set_counter("round", 8)
                return
            if kind == "limit":
                await self.set_counter("used_this_turn", 0)
                return
            await self.set_counter("round", 1)
            await add_mark(other, "badge", 1)
            pending = {
                "counter": self.set_counter("round", 8),
                "overwrite": set_mark(other, "badge", 8),
                "add": add_mark(other, "badge", 8),
            }[kind]
            await self.revoke_skill(self.instance)
            await self.grant_skill(PROBE)
            await pending

    runtime, _rules, _log, _ids = _runtime({}, triggers=RuleBook(_bundle(Probe)))
    old = runtime.grant_skill(P1, PROBE)
    runtime.set_mark(P2, "skill", "badge", 4)
    enter_play(runtime)
    with pytest.raises(RuleViolation, match=r"grant|usage"):
        drive(runtime, runtime.dispatch(WINDOW, actor=P1, targets=(), summary="exercise write"))
    assert runtime.mark(P2, "skill", "badge") == 4
    if kind in {"limit", "wrong_owner"}:
        assert runtime.state.counters == {(P1, old, "used_this_turn"): 1}
    else:
        assert not runtime.state.counters and not runtime.state.usage_scopes
    assert not runtime.state.invariant_violations()


@pytest.mark.parametrize("kind", ["counter", "overwrite", "add"])
def test_new_invocation_of_same_grant_cannot_execute_old_write(kind: str) -> None:
    retained: list[Any] = []

    class Probe(General):
        id = "test.grant-write.retained.general"
        name = "Retained effect"
        faction = "test"
        max_health = 4
        probe = Skill("留置", id=PROBE)

        @probe.trigger(WINDOW)
        async def enter(self: BoundPlayer, event: Any) -> None:
            await self.commit_skill()
            assert self.holds_current_grant and not self.player(P2).holds_current_grant
            if not retained:
                retained.append(
                    {
                        "counter": self.set_counter("round", 2),
                        "overwrite": set_mark(self, "badge", 3),
                        "add": add_mark(self, "badge", 4),
                    }[kind]
                )
                return
            await retained.pop()

    runtime, _rules, _log, _ids = _runtime({}, triggers=RuleBook(_bundle(Probe)))
    runtime.grant_skill(P1, PROBE)
    drive(runtime, runtime.dispatch(WINDOW, actor=P1, targets=(), summary="retain"))
    snapshot = runtime.state.snapshot()
    with pytest.raises(RuleViolation, match="another invocation"):
        drive(runtime, runtime.dispatch(WINDOW, actor=P1, targets=(), summary="reuse"))
    assert runtime.state.snapshot() == snapshot
