"""Trusted card-rule protocols selected by a resolved content bundle.

These interfaces describe executable card implementations contributed by a
trusted rule package. Plans receive the rule-set execution context only after
the shared card-use entry has validated provenance and committed the call;
they resolve inside the shared settlement so material, response and terminal
rules stay in one path.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

from sgs.contracts.ids import CardId, PlayerId

from .carduserequest import UseCardRequest

if TYPE_CHECKING:
    from .carduse import CardUseSettlement, GeneratedCardUseSettlement


@dataclass(frozen=True, slots=True)
class RecastRequest:
    """One logical card recast request (not a card use or play).

    Recast moves one physical hand card to discard and performs the card's
    recast action without opening ``CardUse``/``CardEffect`` identities.
    """

    user: PlayerId
    name: str
    card: CardId
    reason: str

    def __post_init__(self) -> None:
        if isinstance(self.user, bool) or not isinstance(self.user, int) or self.user <= 0:
            msg = f"invalid recast user {self.user!r}"
            raise ValueError(msg)
        if not isinstance(self.name, str) or not self.name.strip():
            msg = "a recast request needs a non-empty card name"
            raise ValueError(msg)
        if isinstance(self.card, bool) or not isinstance(self.card, int) or self.card <= 0:
            msg = f"invalid recast card {self.card!r}"
            raise ValueError(msg)
        if not isinstance(self.reason, str) or not self.reason.strip():
            msg = "a recast request needs a non-empty reason"
            raise ValueError(msg)


class CardUsePlan(Protocol):
    """Rule-specific plan produced before commitment and resolved inside it."""

    @property
    def on_commit(self) -> Callable[[], None] | None: ...

    async def resolve(self, settlement: CardUseSettlement) -> Any: ...


class GeneratedCardUsePlan(Protocol):
    """Rule-specific plan for a skill-caused material-less virtual use."""

    async def resolve(self, settlement: GeneratedCardUseSettlement) -> Any: ...


class CardUseRule(Protocol):
    """Card-specific legality, proposal and resolution rule selected by name."""

    def accepts(self, name: str) -> bool: ...

    def propose(self, rules: Any, player: PlayerId) -> tuple[UseCardRequest, ...]: ...

    def plan(self, rules: Any, request: UseCardRequest) -> CardUsePlan: ...


class CardRecastPlan(Protocol):
    """Rule-specific plan resolved through the recast action entry."""

    async def resolve(self) -> Any: ...


class CardRecastRule(Protocol):
    """Card-specific recast proposal, legality and resolution rule."""

    def accepts_recast(self, name: str) -> bool: ...

    def propose_recasts(self, rules: Any, player: PlayerId) -> tuple[RecastRequest, ...]: ...

    def plan_recast(self, rules: Any, request: RecastRequest) -> CardRecastPlan: ...


__all__ = [
    "CardRecastPlan",
    "CardRecastRule",
    "CardUsePlan",
    "CardUseRule",
    "GeneratedCardUsePlan",
    "RecastRequest",
]
