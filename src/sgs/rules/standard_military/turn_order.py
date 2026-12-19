"""Shared historical turn/response order anchors for production rules."""

from __future__ import annotations

from sgs.contracts.ids import PlayerId
from sgs.engine.state import GameState


def living_turn_anchor(state: GameState) -> PlayerId | None:
    """Return the response/resolution anchor from the current turn player.

    If the recorded current turn player has left play, the historical rule
    moves the anchor to the next living player in seat order (the player's
    historical counterclockwise successor). ``None`` means there is no
    recorded turn player or no living responder.
    """

    current = state.current_player
    if current is None or current not in state.players:
        return None
    if state.players[current].alive:
        return current
    seats = tuple(
        player.id for player in sorted(state.players.values(), key=lambda item: item.seat)
    )
    start = seats.index(current)
    for offset in range(1, len(seats) + 1):
        candidate = seats[(start + offset) % len(seats)]
        if state.players[candidate].alive:
            return candidate
    return None


__all__ = ["living_turn_anchor"]
