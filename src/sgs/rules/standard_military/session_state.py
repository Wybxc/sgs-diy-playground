"""Mode-specific mutable facts owned by one standard-military RuleSession."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sgs.contracts.ids import CardId, CardUseId
from sgs.engine.runtime import GameRuntime
from sgs.rules.domain.session import RuleSession, get_session


@dataclass(slots=True)
class StandardMilitaryState:
    identity_deaths: list[Any] = field(default_factory=list)
    identity_victory: Any | None = None
    identity_interrupted: bool = False
    delayed_trick_uses: dict[CardId, CardUseId] = field(default_factory=dict)


def standard_military_state(runtime: GameRuntime) -> StandardMilitaryState:
    session = get_session(runtime)
    state = session.mode_state
    if state is None:
        state = StandardMilitaryState()
        session.attach_mode_state(state)
    if not isinstance(state, StandardMilitaryState):
        msg = "standard-military rules require a StandardMilitaryState session"
        raise TypeError(msg)
    return state


def optional_standard_military_state(runtime: GameRuntime) -> StandardMilitaryState | None:
    session = getattr(runtime, "domain_session", None)
    if not isinstance(session, RuleSession) or session.runtime is not runtime:
        return None
    return session.mode_state if isinstance(session.mode_state, StandardMilitaryState) else None


__all__ = [
    "StandardMilitaryState",
    "optional_standard_military_state",
    "standard_military_state",
]
