"""Observed health-loss (I) and shared deduction (J) windows over the one HP effect."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING, Literal

from sgs.contracts.ids import PlayerId, SkillId
from sgs.engine.effects import HealthOrigin
from sgs.engine.events import GameEvent

from .errors import RuleViolation

if TYPE_CHECKING:
    from .context import RuleContext
    from .dying import DyingOutcome


class DeductionTiming(StrEnum):
    LOSS_BEFORE = "health.loss.before"
    BEFORE = "health.deduction.before"
    APPLYING = "health.deduction.applying"
    AFTER = "health.deduction.after"
    SETTLED = "health.deduction.settled"
    LOSS_AFTER = "health.loss.after"
    LOSS_SETTLED = "health.loss.settled"


@dataclass(frozen=True, slots=True)
class DeductionWindow:
    """Immutable at each stage. The committed numbers survive rescue and nested edits."""

    timing: DeductionTiming
    cause: Literal["loss", "damage"]
    target: PlayerId
    source: PlayerId | None
    source_skill: SkillId | None
    amount: int
    health: int
    alive: bool
    before: int | None
    after: int | None

    @property
    def reduced(self) -> int | None:
        if self.before is None or self.after is None:
            return None
        return self.before - self.after

    @classmethod
    def from_event(cls, event: GameEvent) -> DeductionWindow:
        p = event.payload
        timing = DeductionTiming(event.timing)
        if (
            p.get("cause") not in ("damage", "loss")
            or len(event.targets) != 1
            or type(p.get("target")) is not int
            or p.get("target") != event.targets[0]
            or (
                timing
                in (
                    DeductionTiming.LOSS_BEFORE,
                    DeductionTiming.LOSS_AFTER,
                    DeductionTiming.LOSS_SETTLED,
                )
                and p.get("cause") != "loss"
            )
            or type(p.get("amount")) is not int
            or p["amount"] < 1
            or type(p.get("health")) is not int
            or type(p.get("alive")) is not bool
        ):
            raise RuleViolation(f"invalid {timing} event")
        before, after = p.get("before"), p.get("after")
        if timing in (
            DeductionTiming.LOSS_BEFORE,
            DeductionTiming.BEFORE,
            DeductionTiming.APPLYING,
        ):
            if before is not None or after is not None:
                raise RuleViolation(f"premature {timing} result")
        elif (
            type(before) is not int
            or type(after) is not int
            or not 0 <= before - after <= p["amount"]
        ):
            raise RuleViolation(f"invalid {timing} result")
        source = p.get("source")
        if source is not None and (type(source) is not int or source <= 0 or p["cause"] == "loss"):
            raise RuleViolation(f"invalid {timing} source")
        return cls(
            timing,
            p["cause"],
            event.targets[0],
            None if source is None else PlayerId(source),
            event.source_skill,
            p["amount"],
            p["health"],
            p["alive"],
            before,
            after,
        )


async def deduct_health(
    ctx: RuleContext,
    target: PlayerId,
    amount: int,
    *,
    cause: Literal["loss", "damage"],
    reason: str,
    origin: HealthOrigin,
    source: PlayerId | None = None,
    on_applied: Callable[[int, int], None] | None = None,
) -> DyingOutcome | None:
    """Share exactly one atomic deduction and one live dying check.

    Windows carry no editor. Before triggers may independently alter the live
    state. Capture the committed result before entering the dying flow, which
    can terminate the whole game without returning to the caller.
    """
    runtime = ctx._engine
    before: int | None = None
    after: int | None = None
    checker = getattr(runtime.triggers, "has_granted_trigger", None)

    def live_source() -> PlayerId | None:
        return source if source is not None and runtime.player(source).alive else None

    async def window(timing: DeductionTiming) -> None:
        if not callable(checker) or not checker(timing.value, runtime.state):
            return
        player = runtime.player(target)
        await runtime.dispatch(
            timing.value,
            actor=target,
            targets=(target,),
            source_skill=origin.skill,
            summary=reason,
            payload={
                **origin.payload(),
                "target": int(target),
                "source": live_source(),
                "amount": amount,
                "cause": cause,
                "health": player.health,
                "alive": player.alive,
                "before": before,
                "after": after,
            },
        )

    if cause == "loss":
        await window(DeductionTiming.LOSS_BEFORE)
    await window(DeductionTiming.BEFORE)
    await window(DeductionTiming.APPLYING)
    player = runtime.player(target)
    before = player.health
    # J and footnote 31. Dead participants retain damage timings but no HP cost.
    reduced = min(amount, max(0, before)) if player.alive else 0
    after = before
    if reduced:
        # The effect returns the atomic result, even when health.changed
        # handlers have since healed or further injured the target.
        after = await runtime.change_health_effect(target, -reduced, reason=reason, source=origin)
    if on_applied is not None:
        on_applied(before, after)
    await window(DeductionTiming.AFTER)
    dying = None
    if runtime.player(target).alive and runtime.player(target).health <= 0:
        dying = await ctx.resolve_dying(target, live_source())
    await window(DeductionTiming.SETTLED)
    if cause == "loss":
        await window(DeductionTiming.LOSS_AFTER)
        await window(DeductionTiming.LOSS_SETTLED)
    return dying
