"""Typed runtime-scoped rule profiles shared by freshly wrapped contexts.

A rule context is a per-game view over one configured rule set. The base
``RuleContext.wrap`` remains the compatibility/default path for unconfigured
runtimes; production composition registers one immutable
:class:`ContextProfiles` value and SDK wrappers reuse it, so skill contexts do
not silently fall back to a different dying/damage/query profile.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from .context import RuleContext

if TYPE_CHECKING:
    from .damage import DamageResolver
    from .dying import DyingResolver
    from .rulequery import RuleQueryProvider

PROFILE_ATTRIBUTE = "_domain_context_profiles"
type SettlementClosed = Callable[[], bool]


@dataclass(frozen=True, slots=True)
class ContextProfiles:
    """One immutable per-game profile bundle installed by rule composition."""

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


def register_context_profiles(runtime: Any, context: RuleContext) -> ContextProfiles:
    """Merge one context's explicit profiles into the runtime's typed bundle."""

    if runtime is not context._engine:
        msg = "context profiles must be registered on the context's own runtime"
        raise ValueError(msg)
    existing = getattr(runtime, PROFILE_ATTRIBUTE, None)
    previous = existing if isinstance(existing, ContextProfiles) else ContextProfiles()
    current = ContextProfiles(
        dying=context._dying,
        damage_resolver=context._damage,
        query_provider=context._query,
    )
    profiles = previous.merged(current)
    setattr(runtime, PROFILE_ATTRIBUTE, profiles)
    return profiles


def wrap_runtime_context(runtime: Any) -> RuleContext:
    """Return a context preserving every installed typed profile."""

    if isinstance(runtime, RuleContext):
        return runtime
    profiles = getattr(runtime, PROFILE_ATTRIBUTE, None)
    if not isinstance(profiles, ContextProfiles):
        return RuleContext.wrap(runtime)
    return RuleContext(
        runtime,
        dying=profiles.dying,
        damage_resolver=profiles.damage_resolver,
        query_provider=profiles.query_provider,
    )


def register_settlement_boundary(runtime: Any, closed: SettlementClosed) -> ContextProfiles:
    """Install the generic terminal-settlement guard on a runtime's profile bundle."""

    if not callable(closed):
        msg = "settlement boundary must be callable"
        raise ValueError(msg)
    existing = getattr(runtime, PROFILE_ATTRIBUTE, None)
    profiles = existing if isinstance(existing, ContextProfiles) else ContextProfiles()
    updated = ContextProfiles(
        dying=profiles.dying,
        damage_resolver=profiles.damage_resolver,
        query_provider=profiles.query_provider,
        settlement_closed=closed,
    )
    setattr(runtime, PROFILE_ATTRIBUTE, updated)
    set_stop_predicate = getattr(runtime, "set_stop_predicate", None)
    if callable(set_stop_predicate):
        set_stop_predicate(closed)
    return updated


def settlement_is_closed(runtime: Any) -> bool:
    """Whether the configured rule profile has terminated further settlement."""

    profiles = getattr(runtime, PROFILE_ATTRIBUTE, None)
    if not isinstance(profiles, ContextProfiles) or profiles.settlement_closed is None:
        return False
    return bool(profiles.settlement_closed())


__all__ = [
    "PROFILE_ATTRIBUTE",
    "ContextProfiles",
    "SettlementClosed",
    "register_context_profiles",
    "register_settlement_boundary",
    "settlement_is_closed",
    "wrap_runtime_context",
]
