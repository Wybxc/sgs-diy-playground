"""Explicit fixture-profile session for the nonofficial two-player runtime."""

from __future__ import annotations

from sgs.engine.runtime import GameRuntime
from sgs.rules.domain.context_profiles import ContextProfiles
from sgs.rules.domain.damage import deal_damage
from sgs.rules.domain.dying import resolve_direct_death, resolve_dying
from sgs.rules.domain.session import RuleSession, ensure_session


def install_fixture_session(runtime: GameRuntime) -> RuleSession:
    """Select the nonofficial fixture resolvers for an unconfigured test game."""

    return ensure_session(
        runtime,
        ContextProfiles(
            dying=resolve_dying,
            direct_death=resolve_direct_death,
            damage_resolver=deal_damage,
        ),
    )


__all__ = ["install_fixture_session"]
