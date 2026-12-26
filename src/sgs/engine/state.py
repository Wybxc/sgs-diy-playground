from __future__ import annotations

from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import Any, Literal

from sgs.contracts.cards import CardKind
from sgs.contracts.ids import CardId, CardUseId, PlayerId, SkillId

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
    GENERAL = "general"
    BESIDE = "beside"
    WAREHOUSE = "warehouse"


GENERAL_ZONES = (ZoneKind.GENERAL, ZoneKind.BESIDE)
PLAYER_ZONE_KINDS = (
    ZoneKind.HAND,
    ZoneKind.EQUIPMENT,
    ZoneKind.JUDGE,
    ZoneKind.REMOVED,
    *GENERAL_ZONES,
)
PUBLIC_ZONE_KINDS = frozenset(
    {ZoneKind.DECK, ZoneKind.DISCARD, ZoneKind.PROCESSING, ZoneKind.WAREHOUSE}
)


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
class GrantSource:
    """The exact acquisition responsible for a mark or card placement."""

    actor: PlayerId
    skill: SkillId
    instance: int

    def __post_init__(self) -> None:
        if isinstance(self.actor, bool) or not isinstance(self.actor, int) or self.actor <= 0:
            raise ValueError(f"invalid grant source actor {self.actor!r}")
        if not isinstance(self.skill, str) or not self.skill.strip():
            raise ValueError("grant source needs a non-empty skill id")
        if (
            isinstance(self.instance, bool)
            or not isinstance(self.instance, int)
            or self.instance <= 0
        ):
            raise ValueError(f"invalid grant source instance {self.instance!r}")


# Compatibility for existing rules and recorded mark contributions.
MarkSource = GrantSource


@dataclass(frozen=True, slots=True)
class GeneralPlacement:
    """A temporary name and face orientation, discarded on leaving this zone."""

    source: GrantSource
    label: str | None = None
    face_down: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.source, GrantSource):
            raise TypeError("general placement requires a concrete grant")
        if self.label is not None and (not isinstance(self.label, str) or not self.label.strip()):
            raise ValueError("a named card needs a non-empty label")
        if type(self.face_down) is not bool:
            raise TypeError("face_down must be a boolean")

    def snapshot(self) -> dict[str, Any]:
        return {
            "actor": self.source.actor,
            "skill": str(self.source.skill),
            "instance": self.source.instance,
            "label": self.label,
            "face_down": self.face_down,
        }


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


@dataclass(frozen=True, slots=True)
class JudgePlacement:
    """A fresh judge-zone entry. A seeded position has no prior use."""

    name: str
    use: CardUseId | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("judge placement needs a logical name")
        if self.use is not None and (type(self.use) is not int or self.use <= 0):
            raise ValueError("judge placement needs a positive use ID")

    def snapshot(self) -> dict[str, Any]:
        return {"name": self.name, "use": self.use}


@dataclass(frozen=True, slots=True)
class CardTransfer:
    """One ordered destination in a simultaneous movement."""

    cards: tuple[CardId, ...]
    to: ZoneRef
    placement: Placement = "append"
    general: GeneralPlacement | None = None
    container: CardId | None = None
    exchange: bool = False
    judge: JudgePlacement | None = None


@dataclass(frozen=True, slots=True)
class EquipmentCharge:
    """One phase-limited cost, bound to a specific equipment entry."""

    card: CardId
    instance: int
    phase: int
    ability: str


@dataclass(frozen=True, slots=True)
class LossMark:
    """An immediate mark and its single delayed operation on this departure."""

    namespace: str
    name: str
    order: int


@dataclass(frozen=True)
class CardMove:
    card: CardId
    from_zone: ZoneRef
    to_zone: ZoneRef
    from_index: int
    to_index: int
    from_general: GeneralPlacement | None = None
    to_general: GeneralPlacement | None = None
    from_judge: JudgePlacement | None = None
    to_judge: JudgePlacement | None = None
    loss_marks: tuple[LossMark, ...] = ()
    from_container: CardId | None = None
    from_container_holder: PlayerId | None = None
    to_container: CardId | None = None
    exchange: bool = False


@dataclass(frozen=True, slots=True)
class _PlannedMovement:
    """Validated against the current zones. Commit before any intervening move."""

    moves: tuple[CardMove, ...]
    zones: dict[ZoneRef, list[CardId]]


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
            ZoneRef(ZoneKind.WAREHOUSE): [],
        }
        for player in players:
            for kind in PLAYER_ZONE_KINDS:
                self.zones[ZoneRef(kind, player.id)] = []

        self.locations: dict[CardId, ZoneRef] = {}
        self.general_placements: dict[CardId, GeneralPlacement] = {}
        self.judge_placements: dict[CardId, JudgePlacement] = {}
        # The warehouse has no player owner. Storage follows a physical card,
        # while a wearer's use limit belongs to a particular equipment entry.
        self.containers: dict[CardId, CardId] = {}
        self.equipment_instances: dict[CardId, int] = {}
        self._equipment_serial = 0
        self.equipment_charges: set[EquipmentCharge] = set()
        self.turn_number = 0
        self.current_player: PlayerId | None = None
        self.current_phase: str | None = None
        # Seat order can already have an anchor outside that character's
        # in-turn skill window. Only the installed rules open and close it.
        self.turn_scope_active = False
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

    def stored_under(self, container: CardId) -> tuple[CardId, ...]:
        """Ordered physical contents, independent of current access permission."""

        return tuple(
            card
            for card in self.zones[ZoneRef(ZoneKind.WAREHOUSE)]
            if self.containers[card] == container
        )

    def _enter_equipment(self, card: CardId) -> None:
        self._equipment_serial += 1
        self.equipment_instances[card] = self._equipment_serial

    def grant_of(self, player: PlayerId, instance: int) -> SkillGrant | None:
        for grant in self.players[player].skills:
            if grant.instance == instance:
                return grant
        return None

    def place_new_cards(self, cards: tuple[CardId, ...], zone: ZoneRef) -> None:
        """Place never-used cards during setup, bypassing events and recording."""

        if zone.kind is ZoneKind.WAREHOUSE:
            raise IllegalMoveError("warehoused cards require a container")
        if zone.kind in GENERAL_ZONES:
            raise IllegalMoveError("general cards need a placement and a live source")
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
            if zone.kind is ZoneKind.EQUIPMENT:
                self._enter_equipment(card)
            if zone.kind is ZoneKind.JUDGE:
                self.judge_placements[card] = JudgePlacement(self.cards[card].name)

    # -- card movement ---------------------------------------------------

    def _validate_destination(self, transfer: CardTransfer) -> None:
        to, general = transfer.to, transfer.general
        if to not in self.zones:
            raise IllegalMoveError(f"unknown destination zone {to}")
        if transfer.placement not in {"top", "bottom", "append"}:
            raise IllegalMoveError(f"unknown card placement {transfer.placement}")
        if to.kind is ZoneKind.WAREHOUSE:
            if (
                type(transfer.container) is not int
                or transfer.container not in self.equipment_instances
            ):
                raise IllegalMoveError("warehouse needs an equipped container")
        elif transfer.container is not None:
            raise IllegalMoveError("container is only valid for warehouse placement")
        if transfer.judge is not None and (
            to.kind is not ZoneKind.JUDGE
            or len(transfer.cards) != 1
            or not isinstance(transfer.judge, JudgePlacement)
        ):
            raise IllegalMoveError(
                "a logical judge placement requires one card entering a judge zone"
            )
        if type(transfer.exchange) is not bool:
            raise IllegalMoveError("invalid exchange flag")
        if to.kind in GENERAL_ZONES:
            if not isinstance(general, GeneralPlacement):
                raise IllegalMoveError("moving to a general zone requires a placement")
            source = general.source
            if source.actor not in self.players:
                raise IllegalMoveError("general placement source grant is absent")
            grant = self.grant_of(source.actor, source.instance)
            if grant is None or grant.skill != source.skill:
                raise IllegalMoveError("general placement source grant is absent")
        elif general is not None:
            raise IllegalMoveError("placement metadata outside a general zone")

    def move_cards(
        self,
        cards: tuple[CardId, ...],
        to: ZoneRef,
        *,
        placement: Placement = "append",
        general: GeneralPlacement | None = None,
        simultaneous: tuple[CardTransfer, ...] = (),
        container: CardId | None = None,
        exchange: bool = False,
        judge: JudgePlacement | None = None,
    ) -> tuple[CardMove, ...]:
        """Validate all legs against the same initial state and publish one result.

        Each destination takes one explicitly ordered group. Indices refer to
        the original and final zones, including when a destination is a source.
        """

        return self._commit_movement(
            self._plan_movement(
                cards,
                to,
                placement=placement,
                general=general,
                simultaneous=simultaneous,
                container=container,
                exchange=exchange,
                judge=judge,
            )
        )

    def _plan_movement(
        self,
        cards: tuple[CardId, ...],
        to: ZoneRef,
        *,
        placement: Placement = "append",
        general: GeneralPlacement | None = None,
        simultaneous: tuple[CardTransfer, ...] = (),
        container: CardId | None = None,
        exchange: bool = False,
        judge: JudgePlacement | None = None,
    ) -> _PlannedMovement:
        transfers = (
            CardTransfer(cards, to, placement, general, container, exchange, judge),
            *simultaneous,
        )
        if not cards and not simultaneous:
            return _PlannedMovement((), self.zones)
        destinations: set[ZoneRef] = set()
        removed: set[CardId] = set()
        sources: list[tuple[CardId, ZoneRef, int, CardTransfer]] = []
        for group in transfers:
            if not group.cards:
                raise IllegalMoveError("simultaneous transfers cannot be empty")
            self._validate_destination(group)
            if group.to in destinations:
                raise IllegalMoveError("multiple groups for one destination")
            destinations.add(group.to)
            for card in group.cards:
                if card in removed:
                    raise IllegalMoveError("a card cannot appear twice in one batch")
                if card not in self.cards:
                    raise IllegalMoveError(f"unknown card {card}")
                source = self.locations.get(card)
                if source is None or source not in self.zones:
                    raise IllegalMoveError(f"card {card} is not in exactly one zone")
                if source == group.to:
                    raise IllegalMoveError(f"card {card} is already in destination zone {source}")
                if group.exchange and (
                    (source.kind, group.to.kind)
                    not in (
                        (ZoneKind.EQUIPMENT, ZoneKind.PROCESSING),
                        (ZoneKind.PROCESSING, ZoneKind.EQUIPMENT),
                    )
                ):
                    raise IllegalMoveError("an equipment exchange must pass through processing")
                removed.add(card)
                sources.append((card, source, self.zones[source].index(card), group))

        if any(group.container in removed for group in transfers):
            raise IllegalMoveError("cannot store under a departing container")
        # Remove everything first so opposing transfers never see incoming cards.
        remaining = self.zones.copy()
        for zone in {source for _, source, _, _ in sources} | destinations:
            remaining[zone] = [card for card in self.zones[zone] if card not in removed]
        for group in transfers:
            if group.placement == "top":
                remaining[group.to][0:0] = group.cards
            else:
                remaining[group.to].extend(group.cards)
        moves = tuple(
            CardMove(
                card=card,
                from_zone=source,
                to_zone=group.to,
                from_index=index,
                to_index=remaining[group.to].index(card),
                from_general=self.general_placements.get(card),
                to_general=group.general,
                from_judge=self.judge_placements.get(card),
                to_judge=self._judge_entry(card, group),
                from_container=self.containers.get(card),
                from_container_holder=(
                    self.locations[self.containers[card]].owner
                    if card in self.containers and self.containers[card] in self.equipment_instances
                    else None
                ),
                to_container=group.container,
                exchange=group.exchange,
            )
            for card, source, index, group in sources
        )
        return _PlannedMovement(moves, remaining)

    def _judge_entry(self, card: CardId, group: CardTransfer) -> JudgePlacement | None:
        if group.to.kind is ZoneKind.PROCESSING:
            return self.judge_placements.get(card)
        if group.to.kind is not ZoneKind.JUDGE:
            return None
        prior = group.judge or self.judge_placements.get(card)
        # A transfer preserves logical identity but starts a new stay.
        return replace(prior) if prior is not None else JudgePlacement(self.cards[card].name)

    def _commit_movement(self, plan: _PlannedMovement) -> tuple[CardMove, ...]:
        self.zones = plan.zones
        moves = plan.moves
        for move in moves:
            self.locations[move.card] = move.to_zone
            if move.from_zone.kind is ZoneKind.EQUIPMENT:
                del self.equipment_instances[move.card]
                self.equipment_charges = {
                    cost for cost in self.equipment_charges if cost.card != move.card
                }
            if move.to_zone.kind is ZoneKind.EQUIPMENT:
                self._enter_equipment(move.card)
            if move.to_container is not None:
                self.containers[move.card] = move.to_container
            elif move.from_container is not None:
                del self.containers[move.card]
            if move.to_judge is not None:
                self.judge_placements[move.card] = move.to_judge
            elif move.from_judge is not None:
                del self.judge_placements[move.card]
            if move.to_general is not None:
                self.general_placements[move.card] = move.to_general
            else:
                self.general_placements.pop(move.card, None)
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
        if {
            card for card, zone in seen.items() if zone.kind in GENERAL_ZONES
        } != self.general_placements.keys():
            problems.append("general placements disagree with card locations")
        if {
            c for c, zone in seen.items() if zone.kind is ZoneKind.WAREHOUSE
        } != self.containers.keys():
            problems.append("warehouse placements disagree with card locations")
        for card, container in self.containers.items():
            if container == card or container not in seen or container in self.containers:
                problems.append(f"invalid container {container} for card {card}")
        if {
            c for c, zone in seen.items() if zone.kind is ZoneKind.EQUIPMENT
        } != self.equipment_instances.keys():
            problems.append("equipment instances disagree with card locations")
        for cost in self.equipment_charges:
            if self.equipment_instances.get(cost.card) != cost.instance:
                problems.append(f"equipment charge after loss of card {cost.card}")
        instances = set(self.equipment_instances.values())
        if len(instances) != len(self.equipment_instances) or any(
            not 0 < i <= self._equipment_serial for i in instances
        ):
            problems.append("invalid equipment instance")
        if not (
            {c for c, z in seen.items() if z.kind is ZoneKind.JUDGE}
            <= self.judge_placements.keys()
            <= {c for c, z in seen.items() if z.kind in {ZoneKind.JUDGE, ZoneKind.PROCESSING}}
        ):
            problems.append("judge placements disagree with card locations")
        for card, metadata in self.general_placements.items():
            source = metadata.source
            if source.actor not in self.players:
                problems.append(f"card {card} names unknown placing actor")
            elif seen.get(card) == ZoneRef(ZoneKind.GENERAL, source.actor):
                grant = self.grant_of(source.actor, source.instance)
                if grant is None or grant.skill != source.skill:
                    problems.append(f"card {card} left on its owner's general after grant loss")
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
            "equipment_serial": self._equipment_serial,
            "equipment_charges": sorted(
                [cost.card, cost.instance, cost.phase, cost.ability]
                for cost in self.equipment_charges
            ),
            "equipment_instances": {
                str(card): entry for card, entry in self.equipment_instances.items()
            },
            "containers": {str(card): container for card, container in self.containers.items()},
            "judge_placements": {str(c): p.snapshot() for c, p in self.judge_placements.items()},
            "general_placements": {
                str(card): placement.snapshot()
                for card, placement in self.general_placements.items()
            },
            "turn": self.turn_number,
            "current_player": self.current_player,
            "current_phase": self.current_phase,
            "turn_scope_active": self.turn_scope_active,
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
