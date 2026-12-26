"""Read-only shared rule queries for seat geometry and living order.

This module centralizes the shared read-only questions that card rules and
skill contexts need: living players in seat order (optionally wrapping from a
start player), living circular seat distance, and attack range. :class:`RuleQuery`
reads the live :class:`GameState` on every call and copies nothing. Without an
installed provider it answers the base seat distance and base range one; a
rule set may install a :class:`RuleQueryProvider` on the runtime so all
contexts share final distance/range semantics (for example mounts and printed
weapons), while still leaving formal target legality to later queries.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Protocol

from sgs.contracts.ids import CardEffectId, CardUseId, PlayerId, SkillId
from sgs.engine.state import GameState

from .errors import RuleViolation
from .recoveryquery import (
    RecoveryContribution,
    RecoveryQuery,
    RecoveryQueryResult,
    evaluate_recovery,
)
from .responsequery import (
    ResponseContribution,
    ResponseQuery,
    ResponseQueryResult,
    evaluate_response_rules,
)
from .targetquery import (
    TargetContribution,
    TargetQuery,
    TargetQueryResult,
    evaluate_target_rules,
)

BASE_ATTACK_RANGE = 1
BASE_DRAW_COUNT = 2
# Finite encoding of the historical ``攻击范围无限`` category for the integer
# query API; ``in_attack_range`` treats every other living character as in
# range whenever this value is returned.
UNLIMITED_ATTACK_RANGE = 1_000_000_000
BASE_USE_LIMITS: Mapping[str, int] = MappingProxyType({"杀": 1, "酒": 1})
TRICK_DISTANCE_LIMIT_KEY = "trick_distance_limit"
PER_NAME_USE_LIMIT_KEY = "per_name_use_limit"


def skill_definition_available(triggers: Any, skill: SkillId) -> bool:
    """Whether the selected rule source can resolve ``skill`` by stable id."""

    skills = getattr(triggers, "skills", None)
    if isinstance(skills, dict):
        return skill in skills
    lookup = getattr(triggers, "definition", None)
    if not callable(lookup):
        return False
    try:
        lookup(skill)
    except Exception:
        return False
    return True


class RuleQueryProvider(Protocol):
    """Rule-set-specific final distance, range, limit and phase-count profile."""

    def distance(self, state: GameState, source: PlayerId, target: PlayerId) -> int: ...

    def attack_range(self, state: GameState, player: PlayerId) -> int: ...

    def covers_distance(self, state: GameState, player: PlayerId, distance: int) -> bool: ...

    def use_limit(self, state: GameState, player: PlayerId, name: str) -> int | None: ...

    def per_name_use_limit(self, state: GameState, player: PlayerId) -> int | None: ...

    def trick_distance_limit(self, state: GameState, player: PlayerId, name: str) -> int | None: ...

    def draw_count(self, state: GameState, player: PlayerId) -> int: ...

    def hand_limit(self, state: GameState, player: PlayerId) -> int: ...

    def slash_evade_count(
        self,
        state: GameState,
        source: PlayerId,
        *,
        card_use: CardUseId | None = None,
        card_effect: CardEffectId | None = None,
    ) -> int: ...

    def duel_slash_count(
        self, state: GameState, opponent: PlayerId, *, card_use: CardUseId | None = None
    ) -> int: ...

    def duel_target_slash_count(
        self, state: GameState, target: PlayerId, *, card_use: CardUseId | None = None
    ) -> int: ...

    def response_contributions(
        self, state: GameState, query: ResponseQuery
    ) -> tuple[ResponseContribution, ...]: ...

    def target_contributions(
        self, state: GameState, query: TargetQuery
    ) -> tuple[TargetContribution, ...]: ...

    def recovery_contributions(
        self, state: GameState, query: RecoveryQuery
    ) -> tuple[RecoveryContribution, ...]: ...


@dataclass(frozen=True, slots=True)
class RuleQuery:
    """Read-only rule queries over one live game state."""

    _state: GameState
    _provider: RuleQueryProvider | None = field(default=None, repr=False, compare=False)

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

    def turn_order(self) -> tuple[PlayerId, ...]:
        """Return living players from the current turn player in seat order.

        If the recorded current turn player has already died, the anchor is
        the next living player after that seat, wrapping through the seating
        ring. This is a read-only ordering query for target-list reordering and
        does not change turn ownership.
        """

        current = self._state.current_player
        if current is None or current not in self._state.players:
            return self.living_order()
        member = self._state.players[current]
        if member.alive:
            return self.living_order(start=current)
        living = self.living_order()
        if not living:
            return ()
        seats = tuple(
            player.id for player in sorted(self._state.players.values(), key=lambda item: item.seat)
        )
        start = seats.index(current)
        for offset in range(1, len(seats) + 1):
            candidate = seats[(start + offset) % len(seats)]
            if candidate in living:
                index = living.index(candidate)
                return living[index:] + living[:index]
        return living

    def distance(self, source: PlayerId, target: PlayerId) -> int:
        """Return final directed distance between two living players.

        Historical ``sn=110`` defines a character's distance to itself as zero;
        distinct-player base geometry is the living-seat circle and floors at
        one after additive corrections.
        """

        for player in (source, target):
            member = self._state.players.get(player)
            if member is None or not member.alive:
                msg = f"distance needs two living players, got {player!r}"
                raise RuleViolation(msg)
        if source == target:
            return 0
        if self._provider is not None:
            return self._provider.distance(self._state, source, target)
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
        if self._provider is not None:
            return self._provider.attack_range(self._state, player)
        return BASE_ATTACK_RANGE

    def use_limit(self, player: PlayerId, name: str) -> int | None:
        """Return one player's use limit for a card name, or ``None``.

        Without an installed provider the base slice limits 【杀】 and 【酒】 to
        once per applicable scope and reports no limit for other names. A rule set may
        override this through its provider (for example removing the Slash
        limit while an appropriate weapon is equipped).
        """

        member = self._state.players.get(player)
        if member is None or not member.alive:
            msg = f"use limit needs a living player, got {player!r}"
            raise RuleViolation(msg)
        if not isinstance(name, str) or not name.strip():
            msg = f"use limit needs a non-empty card name, got {name!r}"
            raise RuleViolation(msg)
        if self._provider is not None:
            return self._provider.use_limit(self._state, player, name)
        return BASE_USE_LIMITS.get(name)

    def per_name_use_limit(self, player: PlayerId) -> int | None:
        """Return a shared cap per logical card name in one play phase, or ``None``.

        The cap composes owner-scoped static modifiers (a locked skill may set
        one) and active temporary rule effects. It is an upper bound for each
        card name independently, not a shared total across names; actual use
        history remains in the card-use ledger and is consulted separately.
        """

        member = self._state.players.get(player)
        if member is None or not member.alive:
            msg = f"per-name use limit needs a living player, got {player!r}"
            raise RuleViolation(msg)
        if self._provider is None:
            return None
        limit = self._provider.per_name_use_limit(self._state, player)
        if limit is None:
            return None
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
            msg = "per-name use limit provider must return a non-negative integer or None"
            raise RuleViolation(msg)
        return limit

    def trick_distance_limit(self, player: PlayerId, name: str) -> int | None:
        """Return the maximum distance for a distance-restricted trick, or ``None``.

        A ``None`` result means the named card has no distance restriction for
        this player (for example under a valid waiver such as 奇才). The
        selected rule packet may compose owner-scoped modifiers over its base
        distance rule; this query never reads hidden cards or requests choices.
        """

        member = self._state.players.get(player)
        if member is None or not member.alive:
            msg = f"trick distance limit needs a living player, got {player!r}"
            raise RuleViolation(msg)
        if not isinstance(name, str) or not name.strip():
            msg = f"trick distance limit needs a non-empty card name, got {name!r}"
            raise RuleViolation(msg)
        if self._provider is None:
            return None
        limit = self._provider.trick_distance_limit(self._state, player, name)
        if limit is None:
            return None
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 0:
            msg = "trick distance limit provider must return a non-negative integer or None"
            raise RuleViolation(msg)
        return limit

    def draw_count(self, player: PlayerId) -> int:
        """Return how many cards this living player draws in their draw phase."""

        member = self._state.players.get(player)
        if member is None or not member.alive:
            msg = f"draw count needs a living player, got {player!r}"
            raise RuleViolation(msg)
        if self._provider is not None:
            return self._provider.draw_count(self._state, player)
        return BASE_DRAW_COUNT

    def hand_limit(self, player: PlayerId) -> int:
        """Return this living player's discard-phase hand limit floor."""

        member = self._state.players.get(player)
        if member is None or not member.alive:
            msg = f"hand limit needs a living player, got {player!r}"
            raise RuleViolation(msg)
        if self._provider is not None:
            return self._provider.hand_limit(self._state, player)
        return max(0, member.health)

    def slash_evade_count(
        self,
        source: PlayerId,
        *,
        card_use: CardUseId | None = None,
        card_effect: CardEffectId | None = None,
    ) -> int:
        """Return how many consecutive Evades a Slash from ``source`` requires.

        An unbound query may forecast a mandatory trigger. A concrete use
        reads actual contributions, including those specific to this entry.
        Without an installed provider the base requirement is one.
        """

        member = self._state.players.get(source)
        if member is None or (
            not member.alive and (card_use is None or card_effect is None or self._provider is None)
        ):
            msg = f"Slash Evade count needs a living source, got {source!r}"
            raise RuleViolation(msg)
        if self._provider is None:
            count = 1
        else:
            if card_effect is None:
                count = self._provider.slash_evade_count(self._state, source, card_use=card_use)
            else:
                count = self._provider.slash_evade_count(
                    self._state, source, card_use=card_use, card_effect=card_effect
                )
            if isinstance(count, bool) or not isinstance(count, int):
                msg = "slash evade count provider must return an integer"
                raise RuleViolation(msg)
        return max(1, count)

    def duel_slash_count(self, opponent: PlayerId, *, card_use: CardUseId | None = None) -> int:
        """Return Slashes a Duel participant must play against ``opponent``.

        The modifier is queried on the opponent's own skills (for example 吕布's
        无双); without an installed provider or modifier the base requirement is
        one. The final requirement is always at least one.
        """

        member = self._state.players.get(opponent)
        if member is None or not member.alive:
            msg = f"Duel Slash count needs a living opponent, got {opponent!r}"
            raise RuleViolation(msg)
        if self._provider is None:
            count = 1
        else:
            count = self._provider.duel_slash_count(self._state, opponent, card_use=card_use)
            if isinstance(count, bool) or not isinstance(count, int):
                msg = "duel Slash count provider must return an integer"
                raise RuleViolation(msg)
        return max(1, count)

    def duel_target_slash_count(
        self, target: PlayerId, *, card_use: CardUseId | None = None
    ) -> int:
        """Return Slashes the Duel user must play against this target.

        This reads the target-side trigger contribution (for example 吕布's
        无双③ when the holder became the Duel target). Without an installed
        provider or modifier the base requirement is one.
        """

        member = self._state.players.get(target)
        if member is None or not member.alive:
            msg = f"Duel target Slash count needs a living target, got {target!r}"
            raise RuleViolation(msg)
        if self._provider is None:
            count = 1
        else:
            count = self._provider.duel_target_slash_count(self._state, target, card_use=card_use)
            if isinstance(count, bool) or not isinstance(count, int):
                msg = "duel target Slash count provider must return an integer"
                raise RuleViolation(msg)
        return max(1, count)

    def in_attack_range(self, source: PlayerId, target: PlayerId) -> bool:
        """Return whether ``target`` is within the final attack range of ``source``."""

        if source == target:
            return False
        distance = self.distance(source, target)
        if self._provider is not None:
            return self._provider.covers_distance(self._state, source, distance)
        return distance <= self.attack_range(source)

    def can_respond(self, query: ResponseQuery) -> ResponseQueryResult:
        """Evaluate typed response permissions from explicit rule contributions.

        This is a pure eligibility query. It never requests a decision, emits an
        event, or mutates state; a prohibition is returned as a typed result
        rather than encoded as a numeric response count of zero.
        """

        if not isinstance(query, ResponseQuery):
            msg = "can_respond needs a ResponseQuery"
            raise RuleViolation(msg)
        contributions: tuple[ResponseContribution, ...] = ()
        if self._provider is not None:
            contributions = self._provider.response_contributions(self._state, query)
        return evaluate_response_rules(contributions)

    def can_target(self, query: TargetQuery) -> TargetQueryResult:
        """Evaluate typed target-legality contributions over public state.

        This is a pure eligibility query. It never requests a decision, emits
        an event or mutates state; the selected card rule remains responsible
        for full legality such as distance, target counts and card limits.
        """

        if not isinstance(query, TargetQuery):
            msg = "can_target needs a TargetQuery"
            raise RuleViolation(msg)
        contributions: tuple[TargetContribution, ...] = ()
        if self._provider is not None:
            contributions = self._provider.target_contributions(self._state, query)
        return evaluate_target_rules(contributions)

    def recovery_amount(self, query: RecoveryQuery, *, base: int = 1) -> RecoveryQueryResult:
        """Compose conditional additive corrections to one recovery amount."""

        if not isinstance(query, RecoveryQuery):
            msg = "recovery_amount needs a RecoveryQuery"
            raise RuleViolation(msg)
        contributions: tuple[RecoveryContribution, ...] = ()
        if self._provider is not None:
            contributions = self._provider.recovery_contributions(self._state, query)
        return evaluate_recovery(base, contributions)


__all__ = [
    "BASE_ATTACK_RANGE",
    "BASE_DRAW_COUNT",
    "BASE_USE_LIMITS",
    "PER_NAME_USE_LIMIT_KEY",
    "TRICK_DISTANCE_LIMIT_KEY",
    "UNLIMITED_ATTACK_RANGE",
    "RuleQuery",
    "RuleQueryProvider",
]
