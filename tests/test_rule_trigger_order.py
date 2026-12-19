"""Same-timing trigger order follows the current turn actor before priority."""

from __future__ import annotations

from typing import Any

from sgs.contracts.ids import PlayerId, SkillId
from sgs.rules.authoring import BoundPlayer, General, trigger
from sgs.rules.sdk import ContentBundle, ContentRegistry, ExtensionPackage
from tests.helpers import build_runtime, drive

P1, P2 = PlayerId(1), PlayerId(2)
TIMING = "test.trigger-order/simultaneous"


def _bundle(classes: tuple[type[General], ...], tag: str) -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name=f"test.trigger-order.{tag}",
            version="1",
            generals=classes,
        ),
        digest="7" * 64,
    )
    return registry.resolve()


def _classes(log: list[tuple[PlayerId, str]]) -> tuple[type[General], type[General]]:
    class LowPriorityCurrent(General):
        id = "test.trigger-order.low"
        name = "low-priority"
        faction = "test"
        max_health = 4

        @trigger(SkillId("test.trigger-order/low"), "low", TIMING, priority=0)
        async def watch(self: BoundPlayer, event: Any) -> None:
            del event
            log.append((self.id, "low"))

    class HighPriorityOther(General):
        id = "test.trigger-order.high"
        name = "high-priority"
        faction = "test"
        max_health = 4

        @trigger(SkillId("test.trigger-order/high"), "high", TIMING, priority=100)
        async def watch(self: BoundPlayer, event: Any) -> None:
            del event
            log.append((self.id, "high"))

    return LowPriorityCurrent, HighPriorityOther


def test_same_timing_order_starts_at_current_turn_actor_not_global_priority() -> None:
    log: list[tuple[PlayerId, str]] = []
    first, second = _classes(log)
    runtime, _rules, _recorder = build_runtime(
        generals=("low-priority", "high-priority"),
        bundle=_bundle((first, second), "current"),
    )

    runtime.set_phase_context(1, P1, "play")
    drive(
        runtime,
        runtime.dispatch(
            TIMING,
            actor=None,
            targets=(),
            summary="same-timing probe",
        ),
    )
    assert log == [(P1, "low"), (P2, "high")]

    log.clear()
    runtime.set_phase_context(1, P2, "play")
    drive(
        runtime,
        runtime.dispatch(
            TIMING,
            actor=None,
            targets=(),
            summary="same-timing probe reversed",
        ),
    )
    assert log == [(P2, "high"), (P1, "low")]


def test_same_timing_without_turn_player_falls_back_to_seat_order() -> None:
    log: list[tuple[PlayerId, str]] = []
    first, second = _classes(log)
    runtime, _rules, _recorder = build_runtime(
        generals=("low-priority", "high-priority"),
        bundle=_bundle((first, second), "no-turn"),
    )
    assert runtime.state.current_player is None

    drive(
        runtime,
        runtime.dispatch(
            TIMING,
            actor=None,
            targets=(),
            summary="same-timing probe without turn",
        ),
    )

    assert log == [(P1, "low"), (P2, "high")]
