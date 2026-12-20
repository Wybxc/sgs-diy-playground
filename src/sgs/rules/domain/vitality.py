"""Typed shared milestone for committed health and maximum-health changes."""

from __future__ import annotations

from dataclasses import dataclass

from sgs.contracts.ids import PlayerId
from sgs.engine.events import GameEvent

from .errors import RuleViolation

HEALTH_CHANGED_EVENT = "health.changed"


@dataclass(frozen=True, slots=True)
class HealthChange:
    """One atomic committed change to health and/or maximum health.

    ``health_delta`` and ``max_health_delta`` are actual before/after
    differences, not requested amounts. A maximum-health reduction may clamp
    current health in the same operation: that produces one fact with both
    deltas, rather than separate health and maximum-health events.
    """

    target: PlayerId
    health_before: int
    health_after: int
    health_delta: int
    max_health_before: int
    max_health_after: int
    max_health_delta: int
    cause: str
    reason: str
    alive: bool

    @property
    def health_changed(self) -> bool:
        return self.health_delta != 0

    @property
    def max_health_changed(self) -> bool:
        return self.max_health_delta != 0

    @classmethod
    def from_event(cls, event: GameEvent) -> HealthChange:
        return cls.from_payload(event.payload)

    @classmethod
    def from_payload(cls, payload: dict[str, object]) -> HealthChange:
        target = _payload_player(payload)
        before = _payload_int(payload, "health_before")
        after = _payload_int(payload, "health_after")
        max_before = _payload_int(payload, "max_health_before")
        max_after = _payload_int(payload, "max_health_after")
        health_delta = _payload_int(payload, "health_delta")
        max_delta = _payload_int(payload, "max_health_delta")
        if health_delta != after - before or max_delta != max_after - max_before:
            msg = "health.changed deltas do not match before/after values"
            raise RuleViolation(msg)
        cause = payload.get("cause")
        reason = payload.get("reason")
        alive = payload.get("alive")
        if not isinstance(cause, str) or not cause.strip():
            msg = "health.changed needs a non-empty cause"
            raise RuleViolation(msg)
        if not isinstance(reason, str) or not reason.strip():
            msg = "health.changed needs a non-empty reason"
            raise RuleViolation(msg)
        if not isinstance(alive, bool):
            msg = "health.changed needs a boolean alive fact"
            raise RuleViolation(msg)
        return cls(
            target=target,
            health_before=before,
            health_after=after,
            health_delta=health_delta,
            max_health_before=max_before,
            max_health_after=max_after,
            max_health_delta=max_delta,
            cause=cause,
            reason=reason,
            alive=alive,
        )


def _payload_int(payload: dict[str, object], key: str) -> int:
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        msg = f"health.changed has invalid {key!r}: {value!r}"
        raise RuleViolation(msg)
    return value


def _payload_player(payload: dict[str, object]) -> PlayerId:
    value = _payload_int(payload, "target")
    if value <= 0:
        msg = f"health.changed has invalid target {value!r}"
        raise RuleViolation(msg)
    return PlayerId(value)


__all__ = ["HEALTH_CHANGED_EVENT", "HealthChange"]
