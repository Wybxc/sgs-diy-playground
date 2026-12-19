"""Immutable rule profiles and session-backed context construction.

A context is only a short-lived view over the one :class:`RuleSession`
installed on a game runtime. Constructing a wrapper never mutates runtime
configuration or selects a fallback resolver. Production and fixture
composition explicitly install their profile before the first driver runs.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .context import RuleContext

if TYPE_CHECKING:
    from sgs.engine.runtime import GameRuntime

    from .damage import DamageResolver
    from .dying import DyingResolver
    from .rulequery import RuleQueryProvider

type SettlementClosed = Callable[[GameRuntime], bool]


@dataclass(frozen=True, slots=True)
class ContextProfiles:
    """One immutable per-game profile bundle stored by RuleSession."""

    dying: DyingResolver | None = None
    damage_resolver: DamageResolver | None = None
    query_provider: RuleQueryProvider | None = None
    settlement_closed: SettlementClosed | None = None

    def merged(self, newer: ContextProfiles) -> ContextProfiles:
        return ContextProfiles(
            dying=newer.dying if newer.dying is not None else self.dying,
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
        )


def current_profiles(runtime: Any) -> ContextProfiles | None:
    """Return the installed immutable profile, or ``None`` before composition."""

    from .session import RuleSession

    session = getattr(runtime, "domain_session", None)
    if isinstance(session, RuleSession) and session.runtime is runtime:
        return session.profile
    return None


def register_context_profiles(runtime: Any, context: RuleContext) -> ContextProfiles:
    """Install the context's explicit profiles as one immutable session profile."""

    from .session import ensure_session

    if runtime is not context._engine:
        msg = "context profiles must be registered on the context's own runtime"
        raise ValueError(msg)
    profiles = ContextProfiles(
        dying=context._dying,
        damage_resolver=context._damage,
        query_provider=context._query,
    )
    return ensure_session(runtime, profiles).profile


def wrap_runtime_context(runtime: Any) -> RuleContext:
    """Return a context view backed by the runtime's installed session profile."""

    if isinstance(runtime, RuleContext):
        return runtime
    profiles = current_profiles(runtime)
    if profiles is None:
        # Construction is side-effect free; resolver lookup remains fail-closed
        # until a RuleSession is explicitly installed.
        return RuleContext(runtime)
    return RuleContext(
        runtime,
        dying=profiles.dying,
        damage_resolver=profiles.damage_resolver,
        query_provider=profiles.query_provider,
    )


def register_settlement_boundary(runtime: Any, closed: SettlementClosed) -> ContextProfiles:
    """Install an explicit failure-closed predicate without changing resolvers."""

    from .session import ensure_session

    if not callable(closed):
        msg = "settlement boundary must be callable"
        raise ValueError(msg)
    existing = current_profiles(runtime) or ContextProfiles()
    updated = ContextProfiles(
        dying=existing.dying,
        damage_resolver=existing.damage_resolver,
        query_provider=existing.query_provider,
        settlement_closed=closed,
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
    "ContextProfiles",
    "SettlementClosed",
    "current_profiles",
    "register_context_profiles",
    "register_settlement_boundary",
    "settlement_is_closed",
    "wrap_runtime_context",
]
