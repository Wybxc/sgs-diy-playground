"""Typed identity for a logical-card use and its per-target effects.

A :class:`CardUse` records one player's use (使用) or play (打出) of a
:class:`LogicalCard` with its own stable identifier. A :class:`CardEffect` is
one pending effect of that use: normally a per-target effect, or a negation
effect such as 无懈可击's that opposes another pending effect. Effect-level
rules therefore act on effect identities instead of on a physical card, which
also covers converted or virtual cards and multi-target tricks whose effects
settle separately.

The per-runtime :class:`CardUseLedger` allocates deterministic identifiers and
tracks which effects are still pending. It is domain bookkeeping alongside
``GameState``, not a second copy of it: materials, zones, health and players
remain in the engine state, and closing an effect never moves cards.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from sgs.contracts.ids import CardEffectId, CardUseId, PlayerId, ResolutionId

from .cardplay import LogicalCard

if TYPE_CHECKING:
    from sgs.engine.runtime import GameRuntime


@dataclass(frozen=True, slots=True)
class CardUse:
    """One logical-card use or play with its own identity and lifecycle.

    ``logical`` is the effective card and the exact materials it consumed;
    ``user`` is the committing player; ``targets`` are the chosen player
    targets in settlement order (empty when the use has no player target, as
    for a response 无懈可击). ``resolution`` identifies the containing
    :class:`~sgs.rules.domain.resolution.Resolution` frame when rule code
    opened one; causal parent links live on those frames.
    """

    id: CardUseId
    logical: LogicalCard
    user: PlayerId
    targets: tuple[PlayerId, ...] = ()
    resolution: ResolutionId | None = None


@dataclass(frozen=True, slots=True)
class CardEffect:
    """One pending effect of a :class:`CardUse`.

    A normal card effect names the ``target`` player it applies to and its
    zero-based ``order`` among that use's targets. A negation effect (for
    example 无懈可击's) has no player target; it names the ``target_effect`` it
    opposes instead. Exactly one of ``target`` and ``target_effect`` is set.
    """

    id: CardEffectId
    use: CardUseId
    target: PlayerId | None = None
    order: int = 0
    target_effect: CardEffectId | None = None
    resolution: ResolutionId | None = None


class CardUseLedger:
    """Per-runtime allocator and pending-effect registry for card uses."""

    def __init__(self) -> None:
        self._next_use = 0
        self._next_effect = 0
        self._uses: dict[CardUseId, CardUse] = {}
        self._effects: dict[CardEffectId, CardEffect] = {}
        self._pending: set[CardEffectId] = set()

    def open_use(
        self,
        logical: LogicalCard,
        user: PlayerId,
        *,
        targets: tuple[PlayerId, ...] = (),
        resolution: ResolutionId | None = None,
    ) -> CardUse:
        """Record one use of a committed logical card and return its identity."""

        if not isinstance(logical, LogicalCard):
            msg = "a card use needs a LogicalCard"
            raise TypeError(msg)
        if not isinstance(user, int) or isinstance(user, bool):
            msg = f"invalid card-use player {user!r}"
            raise ValueError(msg)
        if not isinstance(targets, tuple) or any(
            not isinstance(target, int) or isinstance(target, bool) for target in targets
        ):
            msg = "card-use targets must be a tuple of player ids"
            raise ValueError(msg)
        if resolution is not None and (
            not isinstance(resolution, int) or isinstance(resolution, bool) or resolution < 1
        ):
            msg = f"invalid card-use resolution {resolution!r}"
            raise ValueError(msg)
        self._next_use += 1
        use = CardUse(CardUseId(self._next_use), logical, user, targets, resolution)
        self._uses[use.id] = use
        return use

    def open_effect(
        self,
        use: CardUse,
        *,
        target: PlayerId | None = None,
        order: int = 0,
        target_effect: CardEffectId | None = None,
        resolution: ResolutionId | None = None,
    ) -> CardEffect:
        """Open one pending effect of ``use``.

        A normal effect targets a player with a non-negative ``order``. A
        negation effect instead names another currently pending ``target_effect``
        and has no player target.
        """

        if self._uses.get(use.id) != use:
            msg = f"card use {use.id!r} is not registered in this ledger"
            raise ValueError(msg)
        if (target is None) == (target_effect is None):
            msg = "a card effect needs exactly one of player target or target effect"
            raise ValueError(msg)
        if target is not None and (not isinstance(target, int) or isinstance(target, bool)):
            msg = f"invalid card-effect target {target!r}"
            raise ValueError(msg)
        if isinstance(order, bool) or not isinstance(order, int) or order < 0:
            msg = f"invalid card-effect order {order!r}"
            raise ValueError(msg)
        if target_effect is not None and target_effect not in self._pending:
            msg = f"target effect {target_effect!r} is not pending in this ledger"
            raise ValueError(msg)
        if resolution is not None and (
            not isinstance(resolution, int) or isinstance(resolution, bool) or resolution < 1
        ):
            msg = f"invalid card-effect resolution {resolution!r}"
            raise ValueError(msg)
        self._next_effect += 1
        effect = CardEffect(
            CardEffectId(self._next_effect), use.id, target, order, target_effect, resolution
        )
        self._effects[effect.id] = effect
        self._pending.add(effect.id)
        return effect

    def close_effect(self, effect: CardEffect) -> None:
        """Mark a pending effect as settled; it can no longer be targeted."""

        if effect.id not in self._pending or self._effects.get(effect.id) != effect:
            msg = f"card effect {effect.id!r} is not pending in this ledger"
            raise ValueError(msg)
        self._pending.discard(effect.id)

    def is_pending(self, effect: CardEffect) -> bool:
        return effect.id in self._pending and self._effects.get(effect.id) == effect

    def use(self, use_id: CardUseId) -> CardUse:
        try:
            return self._uses[use_id]
        except KeyError:
            msg = f"unknown card use {use_id!r}"
            raise ValueError(msg) from None

    def effect(self, effect_id: CardEffectId) -> CardEffect:
        try:
            return self._effects[effect_id]
        except KeyError:
            msg = f"unknown card effect {effect_id!r}"
            raise ValueError(msg) from None


_LEDGER_ATTRIBUTE = "_domain_card_use_ledger"


def card_use_ledger(runtime: GameRuntime) -> CardUseLedger:
    """Return the lazily created domain ledger belonging to one runtime."""

    ledger = getattr(runtime, _LEDGER_ATTRIBUTE, None)
    if ledger is None:
        ledger = CardUseLedger()
        setattr(runtime, _LEDGER_ATTRIBUTE, ledger)
    if not isinstance(ledger, CardUseLedger):
        msg = "runtime carries an invalid card-use ledger"
        raise TypeError(msg)
    return ledger


__all__ = [
    "CardEffect",
    "CardUse",
    "CardUseLedger",
    "card_use_ledger",
]
