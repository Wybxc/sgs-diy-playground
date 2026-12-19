"""Losing health uses the same zero floor as a health-deduction settlement."""

from __future__ import annotations

from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import EventRecord
from sgs.rules.authoring import BoundPlayer, General, active
from sgs.rules.sdk import ContentBundle, ContentRegistry, ExtensionPackage
from tests.helpers import build_runtime, drive, enter_play

P1 = PlayerId(1)
LOSE_THREE = SkillId("test.lose-health.floor")


class _Bystander(General):
    id = "test.lose_health.bystander"
    name = "bystander"
    faction = "test"
    max_health = 4


class _LoseThree(General):
    id = "test.lose_health.lose_three"
    name = "lose-three"
    faction = "test"
    max_health = 4

    @active(
        LOSE_THREE,
        "lose three",
        offer="失去3点体力",
        when=lambda self: self.is_play_phase(),
    )
    async def lose_three(self: BoundPlayer) -> None:
        await self.lose_health(3, message="测试：失去3点体力")


def _bundle() -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.lose-health-floor",
            version="1",
            generals=(_LoseThree, _Bystander),
        ),
        digest="a" * 64,
    )
    return registry.resolve()


def test_lose_health_floors_at_zero_before_entering_dying() -> None:
    runtime, rules, recorder = build_runtime(
        generals=("lose-three", "bystander"),
        bundle=_bundle(),
    )
    state = runtime.state
    runtime.change_health(P1, -3, reason="test setup")
    assert state.players[P1].health == 1
    enter_play(runtime, P1, 1)
    requests = rules.active_requests(runtime, state, P1)
    assert len(requests) == 1
    instance, definition, offer = requests[0]
    assert definition.active is not None

    drive(runtime, definition.active.execute(runtime, P1, instance, offer))

    assert state.players[P1].health == 0
    assert not state.players[P1].alive
    dying = next(
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "dying.enter"
    )
    assert dying.payload["health"] == 0
    assert state.invariant_violations() == []
