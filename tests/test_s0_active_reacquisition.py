"""sn=112 II.1 + sn=115 A.6 give even a play-only skill an activation timing."""

from __future__ import annotations

import pytest

from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import InvocationRecord
from sgs.rules.authoring import BoundPlayer, General, OncePerGame, Skill, SkillTag
from sgs.rules.domain import RuleViolation
from sgs.rules.sdk import ONCE_PER_GAME_COUNTER, RuleBook
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from tests.helpers import drive, enter_play
from tests.test_once_per_game_semantics import _bundle
from tests.test_standard_military_basic_rules import _runtime

P1, P2 = PlayerId(1), PlayerId(2)
LIMITED = SkillId("test.s0.play-only")


class _PlayOnly(General):
    id = "test.s0.play-only-probe"
    name = "主动限次探针"
    faction = "test"
    max_health = 4

    limited = Skill("重获", id=LIMITED, tags=(SkillTag.LIMITED,))

    @limited.active(offer="重获", when=lambda self: True, limit=OncePerGame())
    async def use(self: BoundPlayer) -> None:
        await self.set_counter("resolved", 1)


def test_play_only_limited_skill_is_counted_by_concrete_grant() -> None:
    runtime, rules, recorder, _ = _runtime({}, triggers=RuleBook(_bundle(_PlayOnly)))
    first = runtime.grant_skill(P1, LIMITED)
    other = runtime.grant_skill(P2, LIMITED)
    enter_play(runtime)

    def actions(player: PlayerId) -> dict[int, UseActive]:
        return {
            action.instance: action
            for action in generate_play_actions(rules, player).iter_actions()
            if isinstance(action, UseActive)
        }

    def use(player: PlayerId, instance: int) -> None:
        drive(runtime, execute_play_action(rules, player, actions(player)[instance]))
        assert runtime.counter(player, instance, "resolved") == 1
        assert runtime.counter(player, instance, ONCE_PER_GAME_COUNTER) == 1
        assert instance not in actions(player)

    old = actions(P1)[first]
    use(P1, first)
    enter_play(runtime, 2, 2)
    use(P2, other)
    enter_play(runtime, 1, 3)
    assert not actions(P1)
    drive(runtime, runtime.revoke_skill_effect(P1, first, reason="loss"))
    fresh = drive(runtime, runtime.grant_skill_effect(P1, LIMITED))
    assert isinstance(fresh, int) and fresh > other
    assert set(actions(P1)) == {fresh}
    with pytest.raises(RuleViolation, match="no longer legal"):
        drive(runtime, execute_play_action(rules, P1, old))
    use(P1, fresh)
    assert runtime.counter(P1, first, ONCE_PER_GAME_COUNTER) == 0
    assert runtime.counter(P2, other, ONCE_PER_GAME_COUNTER) == 1
    assert [
        (record.owner, record.instance)
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.status == "committed"
    ] == [(P1, first), (P2, other), (P1, fresh)]


@pytest.mark.parametrize(("player", "phase"), [(P1, "discard"), (P2, "play")])
def test_stale_active_offer_cannot_spend_quota_outside_owners_play(
    player: PlayerId, phase: str
) -> None:
    runtime, rules, recorder, _ = _runtime({}, triggers=RuleBook(_bundle(_PlayOnly)))
    instance = runtime.grant_skill(P1, LIMITED)
    enter_play(runtime)
    [offer] = [
        action
        for action in generate_play_actions(rules, P1).iter_actions()
        if isinstance(action, UseActive)
    ]
    runtime.set_phase_context(2, player, phase)
    with pytest.raises(RuleViolation, match="entered play phase"):
        drive(runtime, execute_play_action(rules, P1, offer))
    assert runtime.counter(P1, instance, ONCE_PER_GAME_COUNTER) == 0
    assert not any(isinstance(r, InvocationRecord) for r in recorder.records)
