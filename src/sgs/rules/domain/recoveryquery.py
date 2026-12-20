"""Typed, read-only recovery-amount contributions for skill rules."""

from __future__ import annotations

from dataclasses import dataclass

from .responsequery import PublicActorState, ResponsePurpose


@dataclass(frozen=True, slots=True)
class RecoveryQuery:
    """Public facts for a recovery amount caused by one user and card."""

    user: PublicActorState
    target: PublicActorState
    card_name: str
    user_faction: str | None = None
    purpose: ResponsePurpose | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.user, PublicActorState) or not isinstance(
            self.target, PublicActorState
        ):
            raise TypeError("recovery query user and target must be PublicActorState")
        if not isinstance(self.card_name, str) or not self.card_name.strip():
            raise ValueError("recovery query card_name must be a non-empty string")
        if self.user_faction is not None and not isinstance(self.user_faction, str):
            raise ValueError("recovery query user_faction must be a string or None")
        if self.purpose is not None and not isinstance(self.purpose, ResponsePurpose):
            raise ValueError("recovery query purpose must be a ResponsePurpose or None")


@dataclass(frozen=True, slots=True)
class RecoveryContribution:
    """One source-attributed additive correction to recovery."""

    source: str
    bonus: int
    layer: int = 0
    priority: int = 0
    seat: int = 0
    instance: int = 0
    reason: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.source, str) or not self.source.strip():
            raise ValueError("recovery contribution needs a non-empty source")
        if isinstance(self.bonus, bool) or not isinstance(self.bonus, int):
            raise ValueError("recovery contribution bonus must be an integer")
        for label, value in (
            ("layer", self.layer),
            ("priority", self.priority),
            ("seat", self.seat),
            ("instance", self.instance),
        ):
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValueError(f"recovery contribution {label} must be an integer")
        if not isinstance(self.reason, str):
            raise ValueError("recovery contribution reason must be a string")

    @property
    def order_key(self) -> tuple[int, int, int, int, str]:
        return (self.layer, self.priority, self.seat, self.instance, self.source)


@dataclass(frozen=True, slots=True)
class RecoveryQueryResult:
    amount: int
    contributions: tuple[RecoveryContribution, ...] = ()


def evaluate_recovery(
    base: int,
    contributions: tuple[RecoveryContribution, ...],
) -> RecoveryQueryResult:
    if isinstance(base, bool) or not isinstance(base, int) or base < 0:
        raise ValueError("recovery base must be a non-negative integer")
    ordered = tuple(sorted(contributions, key=lambda item: item.order_key))
    return RecoveryQueryResult(max(0, base + sum(item.bonus for item in ordered)), ordered)


__all__ = [
    "RecoveryContribution",
    "RecoveryQuery",
    "RecoveryQueryResult",
    "evaluate_recovery",
]
