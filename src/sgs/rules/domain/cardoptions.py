"""Policy-safe structured views for concrete card choices.

These helpers keep card-option projection consistent across play actions,
response requests, discard costs and public/hidden target-card selections.
They never expose hidden card faces or physical IDs through an ActionView.
"""

from __future__ import annotations

from typing import Any, Literal

from sgs.contracts.action import ActionView
from sgs.contracts.choice import ChoiceOption
from sgs.contracts.ids import CardId
from sgs.engine.state import GameState

type CardVisibility = Literal["own", "public", "hidden"]
type CardIntent = Literal["select", "discard", "reveal", "gain", "choose"]


def material_view(state: GameState, card: CardId) -> dict[str, Any]:
    """Describe one acting player's known material for a play/commit view."""

    physical = state.cards.get(card)
    if physical is None:
        return {"id": int(card)}
    view: dict[str, Any] = {
        "id": int(physical.id),
        "name": physical.name,
        "suit": physical.suit,
        "rank": physical.rank,
    }
    location = state.locations.get(card)
    if location is not None:
        view["zone"] = location.kind.value
    return view


def _face_view(state: GameState, card: CardId) -> dict[str, Any] | None:
    physical = state.cards.get(card)
    if physical is None:
        return None
    # Deliberately omit the physical ID: selection handles already pin the
    # concrete card without placing hidden identities into semantic views.
    return {
        "name": physical.name,
        "suit": physical.suit,
        "rank": physical.rank,
    }


def _zone_name(state: GameState, card: CardId) -> str | None:
    location = state.locations.get(card)
    return None if location is None else location.kind.value


def select_card_view(
    state: GameState,
    card: CardId,
    *,
    visibility: CardVisibility,
    intent: CardIntent = "select",
    detail: str = "",
) -> ActionView:
    """Build one choice option view for a visible known card."""

    if visibility == "hidden":
        msg = "hidden card faces cannot be projected with select_card_view"
        raise ValueError(msg)
    return ActionView(
        "select_card",
        (
            ("visibility", visibility),
            ("zone", _zone_name(state, card)),
            ("intent", intent),
            ("card", _face_view(state, card)),
        ),
    )


def select_card_option[T](
    label: str,
    value: T,
    *,
    state: GameState,
    card: CardId,
    visibility: CardVisibility,
    intent: CardIntent = "select",
    detail: str = "",
) -> ChoiceOption[T]:
    """Build a labelled card option with face/zone visibility semantics."""

    return ChoiceOption(
        label,
        value,
        detail,
        action=select_card_view(
            state,
            card,
            visibility=visibility,
            intent=intent,
        ),
    )


def select_hidden_card_option[T](
    label: str,
    value: T,
    *,
    zone: str = "hand",
    intent: CardIntent = "choose",
    detail: str = "",
) -> ChoiceOption[T]:
    """Build an option whose hidden card has no visible identity or face."""

    return ChoiceOption(
        label,
        value,
        detail,
        action=ActionView(
            "select_card",
            (
                ("visibility", "hidden"),
                ("zone", zone),
                ("intent", intent),
                ("card", None),
            ),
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
