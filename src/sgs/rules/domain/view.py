"""Narrow read-only context for view-as/query providers that receive no runtime."""

from __future__ import annotations

from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.state import Card, GameState


class ViewContext:
    """Read-only facade passed to capability providers such as ``@view_as``."""

    __slots__ = ("_state",)

    def __init__(self, state: GameState) -> None:
        self._state = state

    @property
    def current_player(self) -> PlayerId | None:
        return self._state.current_player

    @property
    def current_phase(self) -> str | None:
        return self._state.current_phase

    def is_play_phase(self, player: PlayerId) -> bool:
        return (
            self._state.players[player].alive
            and self._state.current_player == player
            and self._state.current_phase == "play"
        )

    def hand(self, player: PlayerId) -> tuple[CardId, ...]:
        return self._state.hand(player)

    def card(self, card: CardId) -> Card:
        return self._state.cards[card]
