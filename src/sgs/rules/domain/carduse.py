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

from collections.abc import AsyncGenerator, Callable, Generator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from sgs.contracts.ids import CardEffectId, CardId, CardUseId, PlayerId, ResolutionId, SkillId

from .cardplay import CardOperation, CommitCard, CommittedCard, LogicalCard

if TYPE_CHECKING:
    from sgs.engine.runtime import GameRuntime

    from .context import RuleContext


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


@dataclass(slots=True)
class CardUseSettlement:
    """One committed use/play opened inside its ``card_use`` resolution frame.

    The executor opens the resolution frame and registers the ``CardUse``
    identity *before* the shared ``CommitCard`` kernel moves materials and
    dispatches ``cards_moved``/``card_committed``, so both the identity and the
    causal frame already exist when commit windows run. ``effects`` collects
    the per-target ``CardEffect`` identities opened through :meth:`effect`.
    """

    context: RuleContext
    committed: CommittedCard
    use: CardUse
    effects: list[CardEffect] = field(default_factory=list)

    @contextmanager
    def effect(
        self,
        *,
        target: PlayerId | None = None,
        order: int = 0,
        target_effect: CardEffectId | None = None,
    ) -> Generator[CardEffect, None, None]:
        """Open a pending effect under a nested ``card_effect`` frame.

        The effect is appended to :attr:`effects` and closed when the block
        exits normally, before the frame itself closes. An exception unwinds
        the frame but leaves the effect pending, matching the existing rule
        code behavior for failed settlement attempts.
        """

        ledger = self.context.card_uses
        with self.context.resolutions.frame("card_effect") as frame:
            effect = ledger.open_effect(
                self.use,
                target=target,
                order=order,
                target_effect=target_effect,
                resolution=frame.id,
            )
            self.effects.append(effect)
            try:
                yield effect
            except BaseException:
                raise
            else:
                ledger.close_effect(effect)


@contextmanager
def open_committed_use(
    ctx: RuleContext,
    committed: CommittedCard,
    user: PlayerId,
    *,
    targets: tuple[PlayerId, ...] = (),
) -> Generator[CardUseSettlement, None, None]:
    """Open a ``card_use`` frame and identity for an already committed card.

    Response ``PLAY``/``USE`` commitments and forced Slash uses are committed
    by earlier request code; this helper still gives them one standard frame
    and identity lifecycle with optional nested effects. The caller moves the
    committed materials to their final destination inside the block.
    """

    with ctx.resolutions.frame("card_use") as frame:
        use = ctx.card_uses.open_use(committed.logical, user, targets=targets, resolution=frame.id)
        yield CardUseSettlement(ctx, committed, use)


@contextmanager
def open_virtual_use(
    ctx: RuleContext,
    logical: LogicalCard,
    user: PlayerId,
    *,
    targets: tuple[PlayerId, ...] = (),
) -> Generator[CardUse, None, None]:
    """Open a ``card_use`` frame and return the generated virtual ``CardUse``."""

    if logical.generated_by is None or logical.materials:
        msg = "a virtual generated use needs generated_by and no physical materials"
        raise ValueError(msg)
    with ctx.resolutions.frame("card_use") as frame:
        yield ctx.card_uses.open_use(logical, user, targets=targets, resolution=frame.id)


@asynccontextmanager
async def settle_card_use(
    ctx: RuleContext,
    *,
    player: PlayerId,
    name: str,
    materials: tuple[CardId, ...],
    targets: tuple[PlayerId, ...] = (),
    operation: CardOperation = CardOperation.USE,
    source_skill: SkillId | None = None,
    source_instance: int | None = None,
    reason: str,
    commit_reason: str | None = None,
    on_commit: Callable[[], None] | None = None,
) -> AsyncGenerator[CardUseSettlement]:
    """Commit one logical card inside an already-open ``card_use`` frame.

    Legality is prechecked before any frame or identity exists, so a rejected
    commit leaves neither trace records nor a ledger entry. Once valid, the
    ``card_use`` resolution frame and ``CardUse`` identity are opened first,
    then the shared :class:`CommitCard` kernel performs material validation,
    moves cards, runs the commit-point hook and dispatches the public commit
    events. Callers settle effects through :meth:`CardUseSettlement.effect` and
    move the committed card to its final destination before leaving the block.
    """

    action = CommitCard(
        player=player,
        name=name,
        materials=materials,
        operation=operation,
        source_skill=source_skill,
        source_instance=source_instance,
        reason=reason if commit_reason is None else commit_reason,
    )
    action._is_available(ctx)
    logical = LogicalCard(
        name=name,
        operation=operation,
        materials=materials,
        source_skill=source_skill,
        source_instance=source_instance,
    )
    with ctx.resolutions.frame("card_use") as frame:
        use = ctx.card_uses.open_use(logical, player, targets=targets, resolution=frame.id)
        committed = await ctx.commit_card(
            player,
            name,
            materials,
            operation=operation,
            source_skill=source_skill,
            source_instance=source_instance,
            reason=reason if commit_reason is None else commit_reason,
            on_commit=on_commit,
        )
        if committed.logical != logical:
            msg = "card commitment produced a different logical card"
            raise ValueError(msg)
        yield CardUseSettlement(ctx, committed, use)


__all__ = [
    "CardEffect",
    "CardUse",
    "CardUseLedger",
    "CardUseSettlement",
    "card_use_ledger",
    "open_committed_use",
    "open_virtual_use",
    "settle_card_use",
]
