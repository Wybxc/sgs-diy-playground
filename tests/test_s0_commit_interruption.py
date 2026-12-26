"""The movement is real. The next fact and its effects require a live game."""

from __future__ import annotations

from typing import Any

import pytest

from generals.guan_yu import WUSHENG, GuanYu
from generals.liu_bei import JIJIANG, LiuBei
from sgs.contracts.ids import SkillId
from sgs.contracts.trace import ResolutionRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.authoring import CARDS_MOVED, BoundPlayer, General, Skill
from sgs.rules.identity import Victory, WinningSide
from sgs.rules.sdk import OncePerTurn
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.identity import identity_victory
from sgs.rules.standard_military.play import ClosedPlayRules
from sgs.rules.standard_military.usage import UseCardRequest
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_rule_multi_target_death import KillTargetOnEvent
from tests.test_rule_trick_commit_revalidation import TRICK_NAMES, _events, _run_trick
from tests.test_s0_reference_general_evidence import _book
from tests.test_s0_reference_liu_bei_jijiang_evidence import _QueuedPolicy
from tests.test_standard_military_identity_rules import P1, P2, P4, P8, PIDS, _identity_runtime

INTERRUPT = SkillId("test.commit.stop-at-move")


def _check_stop(recorder: MemoryRecorder, paid: int, provider: int) -> None:
    events = _events(recorder)
    (move,) = [
        e for e in events if e.timing == "cards_moved" and e.payload["moves"][0]["card"] == paid
    ]
    (win,) = [e for e in events if e.timing == "identity.victory"]
    assert move.actor == provider and move.seq < win.seq
    assert move.status == "terminated" and win.status == "completed"
    assert move.payload["moves"][0]["to_kind"] == "processing"
    assert not [e for e in events if e.timing in ("card_committed", "card_use.opened")]
    assert not [e for e in events if e.seq > win.seq]
    assert not [
        r
        for r in recorder.records
        if isinstance(r, ResolutionRecord)
        and r.seq > win.seq
        and (r.action != "closed" or r.outcome != "terminated")
    ]


@pytest.mark.parametrize("name", TRICK_NAMES)
def test_victory_on_trick_move_emits_no_later_commit(name: str) -> None:
    rt, _, recorder, hands = _identity_runtime({1: (name,), 4: ("杀",), 8: ("酒",)})
    paid = hands[1][0]
    rt.change_health(P1, -4, reason="wounded lord")
    rt.triggers = KillTargetOnEvent(lambda e: e.timing == "cards_moved", P1)
    enter_play(rt, P1, 1)
    result = drive(rt, _run_trick(name, rt, paid))
    assert isinstance(result, Victory) and result.side == WinningSide.REBELS
    assert result == identity_victory(rt)
    assert rt.state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (paid,)
    assert not rt.state.invariant_violations()
    _check_stop(recorder, paid, P1)


@pytest.mark.parametrize("terminal", [True, False])
@pytest.mark.parametrize("route", ["physical", "converted", "assisted", "assisted_conversion"])
def test_slash_commit_depends_on_victory_not_just_nested_death(route: str, terminal: bool) -> None:
    assisted = route.startswith("assisted")
    converted = route in ("converted", "assisted_conversion")
    provider = P2 if assisted else P1
    victim = P1 if terminal else P4

    class Interrupt(General):
        id = "test.commit.interrupt"
        name = "合成移牌中断"
        faction = "test"
        max_health = 4
        interrupt = Skill("中断", id=INTERRUPT)

        @interrupt.trigger(CARDS_MOVED, limit=OncePerTurn())
        async def hit(self: BoundPlayer, event: Any) -> None:
            await self.commit_skill()
            await self.damage(self.player(victim), 5)

    policy = _QueuedPolicy({1: ("target:seat-8",), 2: ("converted" if converted else "card",)})
    rt, _, recorder, hands = _identity_runtime(
        {provider: ("桃" if converted else "杀",)},
        policies={p: ScriptedPolicy(policy) for p in PIDS},
    )
    rt.triggers = _book(Interrupt, LiuBei, GuanYu)
    rt.state.players[P1].faction = rt.state.players[P2].faction = "蜀"
    rt.grant_skill(P2, INTERRUPT)
    if assisted:
        rt.grant_skill(P1, JIJIANG)
    if converted:
        rt.grant_skill(provider, WUSHENG)
    enter_play(rt, P1, 1)
    rules = ClosedPlayRules(rt)
    actions = generate_play_actions(rules, P1).iter_actions()
    if assisted:
        action = next(a for a in actions if isinstance(a, UseActive) and a.skill == JIJIANG)
    else:
        action = next(
            a
            for a in actions
            if isinstance(a, UseCardRequest) and a.name == "杀" and a.targets == (P8,)
        )
    result = drive(rt, execute_play_action(rules, P1, action))
    paid = hands[provider][0]
    state = rt.state
    assert not state.players[victim].alive and not state.invariant_violations()
    assert paid not in state.hand(provider)
    # P2 kills a rebel in the live control, receiving the three-card reward.
    assert len(state.hand(P2)) == (0 if terminal else 3)
    if terminal:
        assert result == identity_victory(rt) and isinstance(result, Victory)
        assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (paid,)
        assert state.players[P8].health == 4
        _check_stop(recorder, paid, provider)
    else:
        assert identity_victory(rt) is None
        assert state.players[P8].health == 3
        assert paid in state.cards_in(ZoneRef(ZoneKind.DISCARD))
        events = _events(recorder)
        (death,) = [e for e in events if e.timing == "death"]
        (commit,) = [e for e in events if e.timing == "card_committed"]
        (opened,) = [e for e in events if e.timing == "card_use.opened"]
        assert death.seq < commit.seq < opened.seq
        assert commit.actor == P1 and commit.payload["materials"] == [paid]
        assert commit.payload.get("provided_by", P1) == provider
        assert commit.payload["virtual"] == converted
