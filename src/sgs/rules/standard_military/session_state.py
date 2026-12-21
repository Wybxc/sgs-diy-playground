"""Mode-specific mutable facts owned by one standard-military RuleSession."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from sgs.contracts.ids import CardId, CardUseId
from sgs.engine.runtime import GameRuntime
from sgs.rules.domain.session import RuleSession, get_session


@dataclass(slots=True)
class GameLoopProgress:
    """Durable progress of the automatic production loop for one session."""

    phases_played: int = 0
    turns_started: int = 0
    actions_taken: int = 0


@dataclass(slots=True)
class StandardMilitaryState:
    identity_deaths: list[Any] = field(default_factory=list)
    identity_victory: Any | None = None
    identity_interrupted: bool = False
    delayed_trick_uses: dict[CardId, CardUseId] = field(default_factory=dict)
    delayed_trick_names: dict[CardId, str] = field(default_factory=dict)
    qilin_damage_collector: Any | None = None
    hanbing_damage_collector: Any | None = None
    loop_progress: GameLoopProgress = field(default_factory=GameLoopProgress)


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


def delayed_trick_logical_name(runtime: GameRuntime, card: CardId) -> str | None:
    """Return a judge-zone card's recorded logical delayed-trick name if any."""

    mode = optional_standard_military_state(runtime)
    if mode is not None:
        recorded = mode.delayed_trick_names.get(card)
        if recorded is not None:
            return recorded
    face = runtime.state.cards.get(card)
    return None if face is None else face.name


__all__ = [
    "GameLoopProgress",
    "StandardMilitaryState",
    "delayed_trick_logical_name",
    "optional_standard_military_state",
    "standard_military_state",
]
