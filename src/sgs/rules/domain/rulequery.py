"""Read-only shared rule queries for seat geometry and living order.

This first slice centralizes the base questions that production card rules
previously duplicated: living players in seat order (optionally wrapping from
a start player), living circular seat distance, and the closed slice's base
attack range of one. :class:`RuleQuery` reads the live :class:`GameState` on
every call and copies nothing; equipment, skills, distance/range modifiers and
formal target legality are not modeled yet.
"""

from __future__ import annotations

from dataclasses import dataclass

from sgs.contracts.ids import PlayerId
from sgs.engine.state import GameState

from .errors import RuleViolation

BASE_ATTACK_RANGE = 1


@dataclass(frozen=True, slots=True)
class RuleQuery:
    """Read-only rule queries over one live game state."""

    _state: GameState

    def living_order(self, *, start: PlayerId | None = None) -> tuple[PlayerId, ...]:
        """Return living players by seat, wrapping from ``start`` when given."""

        living = tuple(
            player.id
            for player in sorted(self._state.players.values(), key=lambda item: item.seat)
            if player.alive
        )
        if start is None:
            return living
        if start not in living:
            msg = f"living order needs a living player as start, got {start!r}"
            raise RuleViolation(msg)
        index = living.index(start)
        return living[index:] + living[:index]

    def distance(self, source: PlayerId, target: PlayerId) -> int:
        """Return unmodified living-seat circular distance for distinct living players."""

        for player in (source, target):
            member = self._state.players.get(player)
            if member is None or not member.alive:
                msg = f"distance needs two living players, got {player!r}"
                raise RuleViolation(msg)
        if source == target:
            msg = "distance from a player to themself is undefined"
            raise RuleViolation(msg)
        circle = self.living_order()
        positions = {player: index for index, player in enumerate(circle)}
        difference = abs(positions[source] - positions[target])
        return min(difference, len(circle) - difference)

    def attack_range(self, player: PlayerId) -> int:
        """Return the base attack range of one living player in this slice."""

        member = self._state.players.get(player)
        if member is None or not member.alive:
            msg = f"attack range needs a living player, got {player!r}"
            raise RuleViolation(msg)
        return BASE_ATTACK_RANGE

    def in_attack_range(self, source: PlayerId, target: PlayerId) -> bool:
        """Return whether ``target`` is within the base attack range of ``source``."""

        return self.distance(source, target) <= self.attack_range(source)


__all__ = [
    "BASE_ATTACK_RANGE",
    "RuleQuery",
]
