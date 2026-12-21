from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Literal

from sgs.contracts.cards import CardKind
from sgs.contracts.ids import CardId, PlayerId, SkillId

Suit = Literal["spade", "heart", "club", "diamond"]
Placement = Literal["append", "top", "bottom"]


@dataclass(frozen=True)
class Card:
    id: CardId
    name: str
    suit: Suit
    rank: int
    kind: CardKind | None = None


class ZoneKind(StrEnum):
    DECK = "deck"
    DISCARD = "discard"
    PROCESSING = "processing"
    HAND = "hand"
    EQUIPMENT = "equipment"
    JUDGE = "judge"
    REMOVED = "removed"


PLAYER_ZONE_KINDS = frozenset({ZoneKind.HAND, ZoneKind.EQUIPMENT, ZoneKind.JUDGE, ZoneKind.REMOVED})
PUBLIC_ZONE_KINDS = frozenset({ZoneKind.DECK, ZoneKind.DISCARD, ZoneKind.PROCESSING})


@dataclass(frozen=True)
class ZoneRef:
    kind: ZoneKind
    owner: PlayerId | None = None

    def __post_init__(self) -> None:
        if self.kind in PLAYER_ZONE_KINDS and self.owner is None:
            msg = f"zone {self.kind.value} needs an owner"
            raise ValueError(msg)
        if self.kind in PUBLIC_ZONE_KINDS and self.owner is not None:
            msg = f"zone {self.kind.value} does not take an owner"
            raise ValueError(msg)


@dataclass(frozen=True)
class SkillGrant:
    """One acquired skill instance owned by a player."""

    instance: int
    skill: SkillId


@dataclass(frozen=True, slots=True)
class MarkSource:
    """One concrete skill grant that contributed to a mark cell.

    ``add_mark`` records independent contributions under this identity, so
    revoking or losing one grant can subtract only its value while preserving
    contributions from other grants. Marks without a source (core usage and
    chain state) remain unattributed and are subject only to own-owner
    leave-field cleanup.
    """

    actor: PlayerId
    skill: SkillId
    instance: int

    def __post_init__(self) -> None:
        if isinstance(self.actor, bool) or not isinstance(self.actor, int) or self.actor <= 0:
            raise ValueError(f"invalid mark source actor {self.actor!r}")
        if not isinstance(self.skill, str) or not self.skill.strip():
            raise ValueError("mark source needs a non-empty skill id")
        if (
            isinstance(self.instance, bool)
            or not isinstance(self.instance, int)
            or self.instance <= 0
        ):
            raise ValueError(f"invalid mark source instance {self.instance!r}")


@dataclass
class PlayerState:
    id: PlayerId
    name: str
    seat: int
    health: int
    max_health: int
    alive: bool = True
    skills: list[SkillGrant] = field(default_factory=list)
    role: str | None = None
    faction: str | None = None
    gender: str | None = None
    general_id: str | None = None
    """Immutable content assignment exposed publicly; omitted from state diffs."""


@dataclass(frozen=True)
class CardMove:
    card: CardId
    from_zone: ZoneRef
    to_zone: ZoneRef
    from_index: int
    to_index: int


class IllegalMoveError(ValueError):
    """A requested batch card movement violates state invariants."""


class GameState:
    """Mutable rules state. Only the engine and rule SDK may touch it directly."""

    def __init__(self, cards: tuple[Card, ...], players: tuple[PlayerState, ...]) -> None:
        self.cards: dict[CardId, Card] = {}
        for card in cards:
            if card.id in self.cards:
                msg = f"duplicate card id {card.id}"
                raise ValueError(msg)
            self.cards[card.id] = card

        self.players: dict[PlayerId, PlayerState] = {}
        for player in players:
            if player.id in self.players:
                msg = f"duplicate player id {player.id}"
                raise ValueError(msg)
            self.players[player.id] = player

        self.zones: dict[ZoneRef, list[CardId]] = {
            ZoneRef(ZoneKind.DECK): [],
            ZoneRef(ZoneKind.DISCARD): [],
            ZoneRef(ZoneKind.PROCESSING): [],
        }
        for player in players:
            for kind in (ZoneKind.HAND, ZoneKind.EQUIPMENT, ZoneKind.JUDGE, ZoneKind.REMOVED):
                self.zones[ZoneRef(kind, player.id)] = []

        self.locations: dict[CardId, ZoneRef] = {}
        self.turn_number = 0
        self.current_player: PlayerId | None = None
        self.current_phase: str | None = None
        self.counters: dict[tuple[PlayerId, int, str], int] = {}
        # Engine metadata for framework-consumed counters: (scope, marker).
        # A "turn" entry expires when ``turn_number`` advances to a new marker.
        self.usage_scopes: dict[tuple[PlayerId, int, str], tuple[str, int]] = {}
        self.marks: dict[tuple[PlayerId, str, str], int] = {}
        self.mark_sources: dict[tuple[PlayerId, str, str], MarkSource] = {}
        # Per-source additive values behind ``marks``. ``mark_sources`` remains
        # the single-source projection for compatibility and easy inspection.
        self.mark_contributions: dict[tuple[PlayerId, str, str], dict[MarkSource, int]] = {}

    # -- queries ---------------------------------------------------------

    def zone(self, ref: ZoneRef) -> list[CardId]:
        try:
            return self.zones[ref]
        except KeyError:
            msg = f"unknown zone {ref}"
            raise KeyError(msg) from None

    def location_of(self, card: CardId) -> ZoneRef:
        try:
            return self.locations[card]
        except KeyError:
            msg = f"card {card} is not in play"
            raise KeyError(msg) from None

    def cards_in(self, ref: ZoneRef) -> tuple[CardId, ...]:
        try:
            contents = self.zones[ref]
        except KeyError:
            msg = f"unknown zone {ref}"
            raise KeyError(msg) from None
        return tuple(contents)

    def hand(self, player: PlayerId) -> tuple[CardId, ...]:
        return self.cards_in(ZoneRef(ZoneKind.HAND, player))

    def alive_players(self) -> tuple[PlayerState, ...]:
        return tuple(p for p in self.players.values() if p.alive)

    def grant_of(self, player: PlayerId, instance: int) -> SkillGrant | None:
        for grant in self.players[player].skills:
            if grant.instance == instance:
                return grant
        return None

    def place_new_cards(self, cards: tuple[CardId, ...], zone: ZoneRef) -> None:
        """Place never-used cards during setup, bypassing events and recording."""

        if zone not in self.zones:
            msg = f"unknown zone {zone}"
            raise KeyError(msg)
        for card in cards:
            if card not in self.cards:
                msg = f"unknown card {card}"
                raise KeyError(msg)
            if card in self.locations:
                msg = f"card {card} is already placed"
                raise IllegalMoveError(msg)
        self.zones[zone].extend(cards)
        for card in cards:
            self.locations[card] = zone

    # -- card movement ---------------------------------------------------

    def move_cards(
        self,
        cards: tuple[CardId, ...],
        to: ZoneRef,
        *,
        placement: Placement = "append",
    ) -> tuple[CardMove, ...]:
        """Atomically move a batch of cards.

        Nothing is mutated until every card and both endpoints are checked.
        The resulting moves refer to indices before removal and after insertion.
        """

        if not cards:
            return ()
        if len(set(cards)) != len(cards):
            msg = "a card cannot appear twice in one batch"
            raise IllegalMoveError(msg)
        if to not in self.zones:
            msg = f"unknown destination zone {to}"
            raise IllegalMoveError(msg)

        sources: list[tuple[CardId, ZoneRef, int]] = []
        for card in cards:
            if card not in self.cards:
                msg = f"unknown card {card}"
                raise IllegalMoveError(msg)
            source = self.locations.get(card)
            if source is None or source not in self.zones:
                msg = f"card {card} is not in exactly one zone"
                raise IllegalMoveError(msg)
            if source == to:
                msg = f"card {card} is already in destination zone {to}"
                raise IllegalMoveError(msg)
            sources.append((card, source, self.zones[source].index(card)))

        # Simulate removals on copies. Using sets per zone keeps repeated indices honest.
        remaining = {zone: list(contents) for zone, contents in self.zones.items()}
        removed_sets = set(cards)
        for zone in {source for _, source, _ in sources}:
            remaining[zone] = [card for card in remaining[zone] if card not in removed_sets]

        destination = remaining[to]
        if placement == "top":
            destination[0:0] = list(cards)
        else:
            destination.extend(cards)

        # Commit. Index records come from the simulated final state.
        moves = tuple(
            CardMove(
                card=card,
                from_zone=source,
                to_zone=to,
                from_index=index,
                to_index=destination.index(card),
            )
            for card, source, index in sources
        )
        self.zones = remaining
        for card in cards:
            self.locations[card] = to
        return moves

    # -- invariants and snapshots ---------------------------------------

    def invariant_violations(self) -> list[str]:
        problems: list[str] = []
        seen: dict[CardId, ZoneRef] = {}
        for zone, contents in self.zones.items():
            for card in contents:
                if card in seen:
                    problems.append(f"card {card} appears in {seen[card]} and {zone}")
                seen[card] = zone
                if card not in self.cards:
                    problems.append(f"unknown card {card} appears in {zone}")
        for card in self.cards:
            if card not in seen:
                problems.append(f"card {card} is in no zone")
        for card, zone in self.locations.items():
            if seen.get(card) != zone:
                problems.append(f"location of card {card} disagrees with zones")
        for player in self.players.values():
            if player.alive and player.seat < 0:
                problems.append(f"living player {player.id} has a negative seat")
        for key, source in self.mark_sources.items():
            if not self.marks.get(key, 0):
                problems.append(f"mark source {source!r} is attached to an absent mark {key!r}")
            if source.actor not in self.players:
                problems.append(f"mark source {source!r} names unknown player {source.actor!r}")
        for key, contributions in self.mark_contributions.items():
            if not contributions:
                problems.append(f"mark contributions for {key!r} are empty")
            if not self.marks.get(key, 0):
                problems.append(f"mark contributions for {key!r} have no effective value")
            for source, value in contributions.items():
                if not isinstance(source, MarkSource):
                    problems.append(f"mark contribution {key!r} has invalid source {source!r}")
                    continue
                if source.actor not in self.players:
                    problems.append(
                        f"mark contribution {source!r} names unknown player {source.actor!r}"
                    )
                if value == 0:
                    problems.append(f"mark contribution {key!r} keeps a zero value for {source!r}")
        for key, source in self.mark_sources.items():
            contributions = self.mark_contributions.get(key)
            if contributions is not None and contributions != {source: self.marks.get(key, 0)}:
                problems.append(
                    f"single mark source {source!r} disagrees with contributions for {key!r}"
                )
        return problems

    def snapshot(self) -> dict[str, Any]:
        """JSON-compatible full state, for trace storage only."""

        return {
            "players": {
                str(player.id): {
                    "name": player.name,
                    "seat": player.seat,
                    "health": player.health,
                    "max_health": player.max_health,
                    "alive": player.alive,
                    "role": player.role,
                    "faction": player.faction,
                    "gender": player.gender,
                    "skills": [[grant.instance, str(grant.skill)] for grant in player.skills],
                }
                for player in self.players.values()
            },
            "zones": {
                f"{zone.kind.value}:{'' if zone.owner is None else zone.owner}": list(contents)
                for zone, contents in self.zones.items()
            },
            "turn": self.turn_number,
            "current_player": self.current_player,
            "current_phase": self.current_phase,
            "counters": [
                [player, instance, name, value]
                for (player, instance, name), value in self.counters.items()
                if value
            ],
            "usage_scopes": [
                [player, instance, name, scope, marker]
                for (player, instance, name), (scope, marker) in sorted(self.usage_scopes.items())
            ],
            "marks": [
                [player, namespace, name, value]
                for (player, namespace, name), value in self.marks.items()
                if value
            ],
            "mark_sources": [
                [
                    player,
                    namespace,
                    name,
                    source.actor,
                    str(source.skill),
                    source.instance,
                ]
                for (player, namespace, name), source in sorted(self.mark_sources.items())
                if self.marks.get((player, namespace, name), 0)
            ],
            "mark_contributions": [
                [
                    player,
                    namespace,
                    name,
                    source.actor,
                    str(source.skill),
                    source.instance,
                    value,
                ]
                for (player, namespace, name), contributions in sorted(
                    self.mark_contributions.items()
                )
                for source, value in sorted(
                    contributions.items(),
                    key=lambda item: (
                        item[0].actor,
                        str(item[0].skill),
                        item[0].instance,
                    ),
                )
                if self.marks.get((player, namespace, name), 0)
            ],
        }
