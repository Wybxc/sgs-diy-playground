from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from .cards import CardKind
from .ids import CardId, PlayerId

# A public status in identity play. Distinct from concealing an identity
# or placing a physical card face down on a general.
TURNED_OVER_MARK = ("general", "turned_over")

OBSERVATION_SCHEMA_VERSION = "sgs.observation/5"


@dataclass(frozen=True)
class VisibleCard:
    id: CardId
    name: str
    suit: str
    rank: int
    logical_name: str | None = None
    """Rule-visible logical name when it differs from the physical face."""
    kind: CardKind | None = None
    """Printed broad category when the deck declares it; never a hidden-state claim."""


@dataclass(frozen=True, slots=True)
class VisibleMark:
    """One nonzero public mark value projected onto a player view."""

    namespace: str
    name: str
    value: int


@dataclass(frozen=True, slots=True)
class GeneralCardView:
    """Public designation and orientation. Only the holder sees a closed face."""

    label: str | None
    face_down: bool
    card: VisibleCard | None


@dataclass(frozen=True, slots=True)
class StorageView:
    """One public container. Contents are visible to the authorized observer only."""

    container: CardId
    count: int
    cards: tuple[VisibleCard, ...] | None


@dataclass(frozen=True)
class PlayerView:
    id: PlayerId
    name: str
    health: int
    max_health: int
    alive: bool
    hand_count: int
    hand: tuple[VisibleCard, ...] | None
    equipment: tuple[VisibleCard, ...] = ()
    judge: tuple[VisibleCard, ...] = ()
    chained: bool = False
    public_marks: tuple[VisibleMark, ...] = ()
    revealed_role: str | None = None
    faction: str | None = None
    own_role: str | None = None
    """Private role shown only on the observer's own ``PlayerView``."""
    skills: tuple[str, ...] = ()
    """Publicly visible granted skill ids in stable app-defined form."""
    general_id: str | None = None
    """Public stable ``GeneralDef.id`` assigned to this seat, when one exists.

    This is an opaque app-defined identifier, never a localized general name.
    Unassigned seats and generic test fixtures leave it as ``None``.
    """
    on_general: tuple[GeneralCardView, ...] = ()
    beside_general: tuple[GeneralCardView, ...] = ()
    storage: tuple[StorageView, ...] = ()

    @property
    def turned_over(self) -> bool:
        return any(
            (mark.namespace, mark.name) == TURNED_OVER_MARK and mark.value == 1
            for mark in self.public_marks
        )


@dataclass(frozen=True)
class PublicEvent:
    sequence: int
    kind: str
    actor: PlayerId | None
    targets: tuple[PlayerId, ...]
    summary: str


@dataclass(frozen=True)
class Observation:
    """What one player may know when making a decision.

    The policy receives this value and a ChoiceView. There is no route from
    either to the engine state.
    """

    observer: PlayerId
    turn: int
    phase: str
    active_player: PlayerId | None
    alive: tuple[PlayerId, ...]
    players: tuple[PlayerView, ...]
    public_events: tuple[PublicEvent, ...] = ()
    discard: tuple[VisibleCard, ...] = ()
    processing: tuple[VisibleCard, ...] = ()
    deck_count: int = 0
    turn_scope_active: bool | None = None
    """Whether the active seat is inside its own turn. None if not recorded."""


@dataclass(frozen=True)
class DecisionContext:
    decision_id: int
    player: PlayerId
    reason: str
    turn: int
    phase: str
    source_skill: str | None = None
    event_id: int | None = None
    invocation_id: int | None = None


@dataclass(frozen=True)
class DecisionRequest:
    context: DecisionContext
    choice_kind: Literal["options", "optional", "subset", "product"]
