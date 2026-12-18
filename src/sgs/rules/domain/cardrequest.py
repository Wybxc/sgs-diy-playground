"""Unified response request for one physical card commitment from a player.

The production card slices previously searched a player's hand and built the
optional choice separately for Evade, Nullification, Duel Slashes and dying
rescues. :class:`CardRequest` and :func:`request_card` centralize that shape:
only the requested player is asked, only their own held physical cards whose
printed face name is in ``names`` are offered, and an actual selection is
revalidated and committed through the shared :class:`CommitCard` kernel.

This first slice covers physical hand cards only. Converted cards, virtual
cards and response attempts that may fail or produce further choices (such as
view-as skills or an armor judgment) will extend the candidate-provider side
of this operation; they are not modeled here.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from sgs.contracts.choice import ChoiceOption, Optional, Options
from sgs.contracts.ids import CardId, PlayerId

from .cardplay import CardOperation, CommittedCard
from .cards import describe
from .errors import RuleViolation

if TYPE_CHECKING:
    from .context import RuleContext


@dataclass(frozen=True, slots=True)
class CardRequest:
    """Request for one optional held physical card response from one player.

    ``names`` is the set of accepted printed face names. ``operation`` is the
    formal operation of the resulting commitment (``USE`` for 无懈可击 or
    rescue cards, ``PLAY`` for 闪 or Duel Slashes). The public optional choice
    offers each matching card as ``{label_prefix}{describe(card)}`` with the
    given prompts; ``reason`` is the decision reason and ``commit_reason``
    (defaulting to ``reason``) is attached to the resulting ``CommitCard``.
    """

    player: PlayerId
    names: frozenset[str]
    operation: CardOperation
    prompt: str
    options_prompt: str
    label_prefix: str
    reason: str
    commit_reason: str | None = None

    def __post_init__(self) -> None:
        if isinstance(self.player, bool) or not isinstance(self.player, int):
            msg = f"invalid card-request player {self.player!r}"
            raise ValueError(msg)
        if not isinstance(self.names, frozenset) or not self.names:
            msg = "a card request needs a non-empty frozenset of card names"
            raise ValueError(msg)
        if any(not isinstance(name, str) or not name.strip() for name in self.names):
            msg = "card-request names must be non-empty strings"
            raise ValueError(msg)
        if not isinstance(self.operation, CardOperation):
            msg = f"unknown card-request operation {self.operation!r}"
            raise ValueError(msg)
        for field_name, value in (
            ("prompt", self.prompt),
            ("options prompt", self.options_prompt),
            ("label prefix", self.label_prefix),
            ("reason", self.reason),
        ):
            if not isinstance(value, str) or not value.strip():
                msg = f"a card request needs a non-empty {field_name}"
                raise ValueError(msg)
        if self.commit_reason is not None and (
            not isinstance(self.commit_reason, str) or not self.commit_reason.strip()
        ):
            msg = "a card request commit reason must be a non-empty string or None"
            raise ValueError(msg)


async def request_card(ctx: RuleContext, request: CardRequest) -> CommittedCard | None:
    """Ask the requested player once whether to commit one matching held card.

    Returns ``None`` without any decision when the player holds no physical
    card whose printed face name is in ``request.names``, and ``None`` after an
    accepted decline when the player declines. An accepted selection is
    revalidated against the player's current hand and committed through
    ``RuleContext.commit_card`` with the declared operation and attribution.
    A malformed or stale selection raises without moving a card; an already
    accepted response is never rolled back by a later failure.
    """

    state = ctx._engine.state
    held = tuple(
        card for card in state.hand(request.player) if state.cards[card].name in request.names
    )
    if not held:
        return None
    options = tuple(
        ChoiceOption(f"{request.label_prefix}{describe(state.cards[card])}", card) for card in held
    )
    chosen: CardId | None = await ctx.choose(
        request.player,
        Optional(request.prompt, Options(request.options_prompt, options)),
        reason=request.reason,
    )
    if chosen is None:
        return None
    if chosen not in held or chosen not in state.hand(request.player):
        msg = "card response no longer selects a held matching physical card"
        raise RuleViolation(msg)
    return await ctx.commit_card(
        request.player,
        state.cards[chosen].name,
        (chosen,),
        operation=request.operation,
        reason=request.reason if request.commit_reason is None else request.commit_reason,
    )


__all__ = ["CardRequest", "request_card"]
