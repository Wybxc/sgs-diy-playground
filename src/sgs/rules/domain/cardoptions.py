"""Policy-safe structured views for concrete card choices.

These helpers keep card-option projection consistent across play actions,
response requests, discard costs and public/hidden target-card selections.
Visibility is checked against the actual card location and acting observer at
the shared projection entry; callers cannot relabel another player's hidden
hand card as own/public or pass it as a material. Hidden option views omit the
card face and physical id entirely.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from sgs.contracts.action import CardFaceView, MaterialView, SelectCardActionView
from sgs.contracts.choice import ChoiceOption
from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.state import GameState, ZoneKind

if TYPE_CHECKING:
    from .context import RuleContext


type CardVisibility = Literal["own", "public", "hidden"]
type CardIntent = Literal["select", "discard", "reveal", "gain", "choose"]

_OWN_VISIBLE_ZONES = frozenset({ZoneKind.HAND, ZoneKind.EQUIPMENT, ZoneKind.JUDGE})
_PUBLIC_VISIBLE_ZONES = frozenset(
    {ZoneKind.EQUIPMENT, ZoneKind.JUDGE, ZoneKind.DISCARD, ZoneKind.PROCESSING}
)


def material_view(
    state: GameState, card: CardId, *, observer: PlayerId, context: RuleContext | None = None
) -> MaterialView:
    """Describe one authorized play/commit material after boundary checks."""

    physical = state.cards.get(card)
    location = state.locations.get(card)
    if physical is None or location is None:
        msg = f"material card {card} is not present on the table"
        raise ValueError(msg)
    if location.kind is ZoneKind.WAREHOUSE:
        if (
            context is None
            or context._engine.state is not state
            or card not in context.storage_materials(observer)
        ):
            raise ValueError("stored material is not visible to the observing player")
    elif location.owner != observer or location.kind not in {ZoneKind.HAND, ZoneKind.EQUIPMENT}:
        msg = "a projected material must belong to the observing player's hand or equipment zone"
        raise ValueError(msg)
    return MaterialView(
        id=int(physical.id),
        name=physical.name,
        suit=physical.suit,
        rank=physical.rank,
        zone=location.kind.value,
    )


def _face_view(state: GameState, card: CardId) -> CardFaceView:
    physical = state.cards.get(card)
    if physical is None:
        msg = f"card {card} is not present on the table"
        raise ValueError(msg)
    # Deliberately omit the physical ID: selection handles already pin the
    # concrete card without placing hidden identities into semantic views.
    return CardFaceView(physical.name, physical.suit, physical.rank)


def select_card_view(
    state: GameState,
    card: CardId,
    *,
    observer: PlayerId,
    visibility: CardVisibility,
    intent: CardIntent = "select",
) -> SelectCardActionView:
    """Build a typed view after checking the card against the observer's vision."""

    if visibility == "hidden":
        msg = "hidden card faces cannot be projected with select_card_view"
        raise ValueError(msg)
    location = state.locations.get(card)
    if location is None:
        msg = f"card {card} is not present on the table"
        raise ValueError(msg)
    if visibility == "own":
        if location.owner != observer or location.kind not in _OWN_VISIBLE_ZONES:
            msg = "own card visibility requires a card in the observer's visible owned zones"
            raise ValueError(msg)
    elif location.kind not in _PUBLIC_VISIBLE_ZONES:
        msg = "public card visibility requires an equipment, judgment, discard or processing card"
        raise ValueError(msg)
    return SelectCardActionView(
        visibility=visibility,
        zone=location.kind.value,
        intent=intent,
        card=_face_view(state, card),
    )


def select_card_option[T](
    label: str,
    value: T,
    *,
    state: GameState,
    card: CardId,
    observer: PlayerId,
    visibility: CardVisibility,
    intent: CardIntent = "select",
    detail: str = "",
) -> ChoiceOption[T]:
    """Build a labelled card option with checked face/zone visibility semantics."""

    return ChoiceOption(
        label,
        value,
        detail,
        action=select_card_view(
            state,
            card,
            observer=observer,
            visibility=visibility,
            intent=intent,
        ),
    )


def select_hidden_card_option[T](
    label: str,
    value: T,
    *,
    state: GameState,
    card: CardId,
    observer: PlayerId,
    intent: CardIntent = "choose",
    detail: str = "",
) -> ChoiceOption[T]:
    """Build an option only when the card is actually hidden from the observer."""

    location = state.locations.get(card)
    if card not in state.cards or location is None:
        msg = f"hidden card {card} is not present on the table"
        raise ValueError(msg)
    if location.kind is not ZoneKind.HAND or location.owner == observer:
        msg = "hidden card options require another player's hand card"
        raise ValueError(msg)
    return ChoiceOption(
        label,
        value,
        detail,
        action=SelectCardActionView(
            visibility="hidden",
            zone=location.kind.value,
            intent=intent,
            card=None,
        ),
    )


__all__ = [
    "CardIntent",
    "CardVisibility",
    "material_view",
    "select_card_option",
    "select_card_view",
    "select_hidden_card_option",
]
