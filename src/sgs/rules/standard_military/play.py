"""Shared fail-closed guards for the production play-phase card slices.

``sgs.rules.standard_military.basic`` and ``sgs.rules.standard_military.tricks``
execute closed slices of the target deck on an empty-``RuleBook`` production
runtime. Until granted skills, equipment, judgment areas, removed cards and
pending settlements are implemented, both slices reject such table states
before any card is committed. This module centralizes those guards, the
production dying profile binding and the common discard helper. It defines no
card face, no effect and changes neither S0 nor admission.
"""

from __future__ import annotations

from typing import ClassVar

from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import RuleContext, RuleViolation

from .dying import resolve_basic_dying


class ClosedPlayRules:
    """Base guard set shared by the production play-phase card slices."""

    violation: ClassVar[type[RuleViolation]] = RuleViolation
    namespace: ClassVar[str] = "standard_military.play"

    def __init__(self, runtime: GameRuntime) -> None:
        if not isinstance(runtime, GameRuntime):
            msg = "card rules need a GameRuntime"
            raise TypeError(msg)
        self.runtime = runtime
        self.context = RuleContext(runtime, dying=resolve_basic_dying)

    @property
    def _state(self) -> GameState:
        return self.runtime.state

    def _require_supported_table(self) -> None:
        state = self._state
        if state.current_player is None:
            msg = "card use requires an entered play phase"
            raise self.violation(msg)
        if any(player.skills for player in state.players.values()):
            msg = "this production slice does not execute granted skills"
            raise self.violation(msg)
        if state.cards_in(ZoneRef(ZoneKind.PROCESSING)):
            msg = "processing is not empty; an earlier paid commitment has not settled"
            raise self.violation(msg)
        for player in state.players:
            for kind in (ZoneKind.EQUIPMENT, ZoneKind.JUDGE, ZoneKind.REMOVED):
                if state.cards_in(ZoneRef(kind, player)):
                    msg = (
                        "this production slice does not implement equipment, judgment-area "
                        "or removed-zone card behavior"
                    )
                    raise self.violation(msg)

    def _require_play_card(self, user: PlayerId, card: CardId, allowed: frozenset[str]) -> str:
        state = self._state
        actor = state.players.get(user)
        if actor is None or not actor.alive or actor.health <= 0:
            msg = "only a living player with positive health may use a card"
            raise self.violation(msg)
        if state.current_player != user or state.current_phase != "play":
            msg = "card use requires the user's own entered play phase"
            raise self.violation(msg)
        if isinstance(card, bool) or not isinstance(card, int) or card not in state.cards:
            msg = f"unknown physical card {card!r}"
            raise self.violation(msg)
        if card not in state.hand(user):
            msg = "the physical card is not in the user's hand"
            raise self.violation(msg)
        name = state.cards[card].name
        if name not in allowed:
            msg = f"this use does not accept the physical card face {name!r}"
            raise self.violation(msg)
        return name

    async def _discard(self, card: CardId, actor: PlayerId, *, summary: str) -> None:
        await self.runtime.move_cards(
            (card,),
            ZoneRef(ZoneKind.DISCARD),
            reason=f"{self.namespace}/{summary}",
            actor=actor,
        )


__all__ = ["ClosedPlayRules"]
