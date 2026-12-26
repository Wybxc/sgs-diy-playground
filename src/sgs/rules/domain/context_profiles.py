"""Immutable rule profiles and session-backed context construction.

A context is only a short-lived view over the one :class:`RuleSession`
installed on a game runtime. Constructing a wrapper never mutates runtime
configuration or selects a fallback resolver. Production and fixture
composition explicitly install their profile before the first driver runs.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

from .context import RuleContext

if TYPE_CHECKING:
    from sgs.contracts.ids import CardId, PlayerId
    from sgs.engine.runtime import GameRuntime

    from .carduserequest import (
        CardUseExecution,
        CardUseInvocation,
        GeneratedCardUseExecution,
        UseCardRequest,
    )
    from .damage import DamageResolver
    from .dying import DirectDeathResolver, DyingResolver
    from .rulequery import RuleQueryProvider

type SettlementClosed = Callable[[GameRuntime], bool]


class CardUseResolver(Protocol):
    """Selected rule packet implementation for a complete logical-card use."""

    async def __call__(
        self,
        context: RuleContext,
        request: UseCardRequest,
        *,
        invocation: CardUseInvocation | None = None,
    ) -> CardUseExecution[Any] | GeneratedCardUseExecution[Any]: ...


@dataclass(frozen=True, slots=True)
class ContextProfiles:
    """One immutable per-game profile bundle stored by RuleSession."""

    dying: DyingResolver | None = None
    direct_death: DirectDeathResolver | None = None
    damage_resolver: DamageResolver | None = None
    query_provider: RuleQueryProvider | None = None
    settlement_closed: SettlementClosed | None = None
    card_use_resolver: CardUseResolver | None = None
    storage_materials: Callable[[GameRuntime, PlayerId], tuple[CardId, ...]] | None = None

    def merged(self, newer: ContextProfiles) -> ContextProfiles:
        return ContextProfiles(
            dying=newer.dying if newer.dying is not None else self.dying,
            direct_death=(
                newer.direct_death if newer.direct_death is not None else self.direct_death
            ),
            damage_resolver=(
                newer.damage_resolver if newer.damage_resolver is not None else self.damage_resolver
            ),
            query_provider=(
                newer.query_provider if newer.query_provider is not None else self.query_provider
            ),
            settlement_closed=(
                newer.settlement_closed
                if newer.settlement_closed is not None
                else self.settlement_closed
            ),
            storage_materials=newer.storage_materials
            if newer.storage_materials is not None
            else self.storage_materials,
            card_use_resolver=(
                newer.card_use_resolver
                if newer.card_use_resolver is not None
                else self.card_use_resolver
            ),
        )


def current_profiles(runtime: Any) -> ContextProfiles | None:
    """Return the installed immutable profile, or ``None`` before composition."""

    from .session import RuleSession

    session = getattr(runtime, "domain_session", None)
    if isinstance(session, RuleSession) and session.runtime is runtime:
        return session.profile
    return None


def wrap_runtime_context(runtime: Any) -> RuleContext:
    """Return a context view backed by the runtime's installed session profile."""

    if isinstance(runtime, RuleContext):
        return runtime
    return RuleContext(runtime)


def register_settlement_boundary(runtime: Any, closed: SettlementClosed) -> ContextProfiles:
    """Install an explicit failure-closed predicate without changing resolvers."""

    from .session import ensure_session

    if not callable(closed):
        msg = "settlement boundary must be callable"
        raise ValueError(msg)
    existing = current_profiles(runtime) or ContextProfiles()
    updated = ContextProfiles(
        dying=existing.dying,
        direct_death=existing.direct_death,
        damage_resolver=existing.damage_resolver,
        query_provider=existing.query_provider,
        settlement_closed=closed,
        card_use_resolver=existing.card_use_resolver,
    )
    return ensure_session(runtime, updated).profile


def settlement_is_closed(runtime: Any) -> bool:
    """Whether terminal control or a declared failure boundary closed play."""

    terminal = getattr(runtime, "terminal", None)
    if terminal is not None:
        return True
    profiles = current_profiles(runtime)
    if profiles is None or profiles.settlement_closed is None:
        return False
    return bool(profiles.settlement_closed(runtime))


__all__ = [
    "CardUseResolver",
    "ContextProfiles",
    "SettlementClosed",
    "current_profiles",
    "register_settlement_boundary",
    "settlement_is_closed",
    "wrap_runtime_context",
]
