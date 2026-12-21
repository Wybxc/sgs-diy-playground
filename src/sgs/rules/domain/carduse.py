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
from enum import StrEnum
from typing import TYPE_CHECKING

from sgs.contracts.ids import (
    CardEffectId,
    CardId,
    CardUseId,
    EventId,
    PlayerId,
    ResolutionId,
    SkillId,
)
from sgs.effects import StopExecution
from sgs.engine.state import ZoneKind, ZoneRef

from .cardplay import CardOperation, CommitCard, CommittedCard, LogicalCard, ViewAsContext
from .errors import RuleViolation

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


class CardEffectStatus(StrEnum):
    """Lifecycle state of one opened card effect in the session ledger.

    ``PENDING`` means the effect can still participate in settlement (for
    example as a nullification target). ``SETTLED`` is normal close regardless
    of domain result such as nullification; ``TERMINATED`` is normal terminal
    absorption; ``ABORTED`` is failure or cancellation interruption.
    """

    PENDING = "pending"
    SETTLED = "settled"
    TERMINATED = "terminated"
    ABORTED = "aborted"


@dataclass(frozen=True, slots=True)
class CommitAuthorization:
    """One session-issued commit instance, before or after its one-shot use."""

    event_id: EventId
    operator: PlayerId
    committed: CommittedCard
    runtime_token: object = field(repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class VirtualUseAuthorization:
    """Traceable session record for one material-less generated virtual use."""

    use_id: CardUseId
    user: PlayerId
    generated_by: str
    logical: LogicalCard
    runtime_token: object = field(repr=False, compare=False)


class CardUseLedger:
    """Per-runtime allocator and pending-effect registry for card uses."""

    def __init__(
        self,
        *,
        owner_token: object | None = None,
        terminal_probe: Callable[[], bool] | None = None,
    ) -> None:
        self._owner_token = owner_token
        self._terminal_probe = terminal_probe
        self._next_use = 0
        self._next_effect = 0
        self._uses: dict[CardUseId, CardUse] = {}
        self._effects: dict[CardEffectId, CardEffect] = {}
        self._effect_status: dict[CardEffectId, CardEffectStatus] = {}
        self._pending: set[CardEffectId] = set()
        self._commit_authorizations: dict[object, CommitAuthorization] = {}
        self._commit_event_tokens: dict[EventId, object] = {}
        self._committed_uses: dict[EventId, CardUseId] = {}
        self._virtual_use_authorizations: dict[CardUseId, VirtualUseAuthorization] = {}

    def _require_ledger_owner(self, runtime_token: object) -> None:
        if self._owner_token is not None and runtime_token is not self._owner_token:
            msg = "card-use authorization ledger belongs to a different game session"
            raise RuleViolation(msg)

    def _authorized_commit(self, committed: CommittedCard) -> CommitAuthorization:
        if not isinstance(committed, CommittedCard):
            msg = "commit authorization requires a CommittedCard"
            raise TypeError(msg)
        token = committed._authorization_token
        try:
            authorization = self._commit_authorizations.get(token)
        except TypeError:
            authorization = None
        if authorization is None:
            if committed.event_id in self._commit_event_tokens:
                msg = (
                    f"committed card event {committed.event_id!r} does not carry this "
                    "game session's authorization instance"
                )
                raise RuleViolation(msg)
            msg = (
                f"committed card event {committed.event_id!r} is not authorized for "
                "this game session"
            )
            raise RuleViolation(msg)
        if authorization.runtime_token is not self._owner_token:
            msg = "commit authorization belongs to a different game session"
            raise RuleViolation(msg)
        if authorization.committed != committed:
            msg = "committed card record does not match its authorized commit instance"
            raise RuleViolation(msg)
        return authorization

    def issue_commit_authorization(
        self,
        committed: CommittedCard,
        *,
        operator: PlayerId,
        action: CommitCard,
        runtime_token: object,
    ) -> object:
        """Bind one interpreter-executed CommitCard result to this game session."""

        self._require_ledger_owner(runtime_token)
        if not isinstance(committed, CommittedCard) or not isinstance(action, CommitCard):
            msg = "commit authorization needs a CommitCard action and CommittedCard result"
            raise TypeError(msg)
        if action.player != operator:
            msg = "commit operator must match the CommitCard actor"
            raise RuleViolation(msg)
        if committed.event_id in self._commit_event_tokens:
            msg = f"commit event {committed.event_id!r} is already authorized"
            raise RuleViolation(msg)
        if tuple(move.card for move in committed.moves) != action.materials:
            msg = "committed card moves do not match the declared materials"
            raise RuleViolation(msg)
        if any(move.from_zone.owner != operator for move in committed.moves):
            msg = "committed card materials must originate from the committing player"
            raise RuleViolation(msg)
        if any(move.to_zone != ZoneRef(ZoneKind.PROCESSING) for move in committed.moves):
            msg = "committed card materials must be moved to processing"
            raise RuleViolation(msg)
        logical = committed.logical
        if (
            logical.name,
            logical.operation,
            logical.materials,
            logical.source_skill,
            logical.source_instance,
        ) != (
            action.name,
            action.operation,
            action.materials,
            action.source_skill,
            action.source_instance,
        ):
            msg = "committed card logical identity does not match the CommitCard action"
            raise RuleViolation(msg)
        if committed.commit_hook_applied != (action.on_commit is not None):
            msg = "committed card hook state does not match the CommitCard action"
            raise RuleViolation(msg)
        token = object()
        authorization = CommitAuthorization(
            committed.event_id,
            operator,
            committed,
            runtime_token,
        )
        self._commit_event_tokens[committed.event_id] = token
        self._commit_authorizations[token] = authorization
        return token

    def require_commit_authorization(
        self,
        committed: CommittedCard,
        *,
        user: PlayerId,
        runtime_token: object,
    ) -> CommitAuthorization:
        """Validate game, record instance, operator, hook state, and one-shot use."""

        self._require_ledger_owner(runtime_token)
        authorization = self._authorized_commit(committed)
        if authorization.operator != user:
            msg = (
                f"committed card event {committed.event_id!r} belongs to player "
                f"{authorization.operator}, not {user}"
            )
            raise RuleViolation(msg)
        if committed.event_id in self._committed_uses:
            msg = f"committed card event {committed.event_id!r} already has a CardUse"
            raise RuleViolation(msg)
        if committed.commit_hook_applied:
            msg = "committed card already applied a rule commit hook and cannot be used again"
            raise RuleViolation(msg)
        return authorization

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
        self._effect_status[effect.id] = CardEffectStatus.PENDING
        self._pending.add(effect.id)
        return effect

    def close_effect(
        self,
        effect: CardEffect,
        *,
        status: CardEffectStatus = CardEffectStatus.SETTLED,
    ) -> None:
        """Close one pending effect with its honest lifecycle outcome."""

        if effect.id not in self._pending or self._effects.get(effect.id) != effect:
            msg = f"card effect {effect.id!r} is not pending in this ledger"
            raise ValueError(msg)
        if not isinstance(status, CardEffectStatus) or status is CardEffectStatus.PENDING:
            msg = f"invalid card-effect close status {status!r}"
            raise ValueError(msg)
        self._pending.discard(effect.id)
        self._effect_status[effect.id] = status

    @contextmanager
    def effect_scope(
        self,
        use: CardUse,
        *,
        target: PlayerId | None = None,
        order: int = 0,
        target_effect: CardEffectId | None = None,
        resolution: ResolutionId | None = None,
    ) -> Generator[CardEffect, None, None]:
        """Open one effect and close it with normal/terminal/abort lifecycle."""

        effect = self.open_effect(
            use,
            target=target,
            order=order,
            target_effect=target_effect,
            resolution=resolution,
        )
        try:
            yield effect
        except BaseException as error:
            if self.is_pending(effect):
                status = (
                    CardEffectStatus.TERMINATED
                    if isinstance(error, StopExecution)
                    or (self._terminal_probe is not None and self._terminal_probe())
                    else CardEffectStatus.ABORTED
                )
                self.close_effect(effect, status=status)
            raise
        else:
            self.close_effect(effect, status=CardEffectStatus.SETTLED)

    def bind_commit(self, committed: CommittedCard, use: CardUse) -> None:
        """Associate one authorized commit with its sole CardUse identity."""

        if self._uses.get(use.id) != use:
            msg = f"card use {use.id!r} is not registered in this ledger"
            raise RuleViolation(msg)
        if committed.event_id in self._committed_uses:
            msg = f"committed card event {committed.event_id!r} already has a CardUse"
            raise RuleViolation(msg)
        authorization = self._authorized_commit(committed)
        if authorization.operator != use.user:
            msg = (
                f"committed card event {committed.event_id!r} belongs to player "
                f"{authorization.operator}, not {use.user}"
            )
            raise RuleViolation(msg)
        if use.logical != committed.logical:
            msg = "card use logical identity does not match its committed card"
            raise RuleViolation(msg)
        self._committed_uses[committed.event_id] = use.id

    def has_commit_use(self, event_id: EventId) -> bool:
        """Whether a committed-card event has already entered a CardUse."""

        return event_id in self._committed_uses

    def use_for_commit(self, event_id: EventId) -> CardUse | None:
        """Return the one CardUse associated with a commitment, when opened."""

        use_id = self._committed_uses.get(event_id)
        return None if use_id is None else self._uses[use_id]

    def authorize_generated_use(
        self,
        use: CardUse,
        *,
        runtime_token: object,
    ) -> VirtualUseAuthorization:
        """Record traceable session authorization for a generated virtual use."""

        self._require_ledger_owner(runtime_token)
        if self._uses.get(use.id) != use:
            msg = f"card use {use.id!r} is not registered in this ledger"
            raise RuleViolation(msg)
        if use.logical.generated_by is None or use.logical.materials:
            msg = "a generated virtual use needs generated_by and no physical materials"
            raise RuleViolation(msg)
        if use.id in self._virtual_use_authorizations:
            msg = f"virtual use {use.id!r} is already authorized"
            raise RuleViolation(msg)
        authorization = VirtualUseAuthorization(
            use.id,
            use.user,
            use.logical.generated_by,
            use.logical,
            runtime_token,
        )
        self._virtual_use_authorizations[use.id] = authorization
        return authorization

    def generated_use_authorization(self, use_id: CardUseId) -> VirtualUseAuthorization:
        try:
            return self._virtual_use_authorizations[use_id]
        except KeyError:
            msg = f"virtual use {use_id!r} has no generated-use authorization"
            raise ValueError(msg) from None

    def is_pending(self, effect: CardEffect) -> bool:
        return (
            effect.id in self._pending
            and self._effects.get(effect.id) == effect
            and self._effect_status.get(effect.id) is CardEffectStatus.PENDING
        )

    def effect_status(self, effect: CardEffect) -> CardEffectStatus:
        if self._effects.get(effect.id) != effect:
            msg = f"card effect {effect.id!r} is not registered in this ledger"
            raise ValueError(msg)
        return self._effect_status[effect.id]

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


def card_use_ledger(runtime: GameRuntime) -> CardUseLedger:
    """Return the card-use ledger owned by the runtime's explicit session."""

    from .session import get_session

    return get_session(runtime).card_uses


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

        ledger = self.context._card_uses_ledger()
        with (
            self.context._resolution_ledger().frame("card_effect") as frame,
            ledger.effect_scope(
                self.use,
                target=target,
                order=order,
                target_effect=target_effect,
                resolution=frame.id,
            ) as effect,
        ):
            self.effects.append(effect)
            yield effect


@dataclass(slots=True)
class GeneratedCardUseSettlement:
    """One material-less generated use opened inside its ``card_use`` frame."""

    context: RuleContext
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
        """Open a pending effect under a nested ``card_effect`` frame."""

        ledger = self.context._card_uses_ledger()
        with (
            self.context._resolution_ledger().frame("card_effect") as frame,
            ledger.effect_scope(
                self.use,
                target=target,
                order=order,
                target_effect=target_effect,
                resolution=frame.id,
            ) as effect,
        ):
            self.effects.append(effect)
            yield effect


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

    ledger = ctx._card_uses_ledger()
    runtime_token = ctx._engine._effect_origin
    ledger.require_commit_authorization(
        committed,
        user=user,
        runtime_token=runtime_token,
    )
    with ctx._resolution_ledger().frame("card_use") as frame:
        use = ledger.open_use(committed.logical, user, targets=targets, resolution=frame.id)
        ledger.bind_commit(committed, use)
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
    ledger = ctx._card_uses_ledger()
    with ctx._resolution_ledger().frame("card_use") as frame:
        use = ledger.open_use(logical, user, targets=targets, resolution=frame.id)
        ledger.authorize_generated_use(
            use,
            runtime_token=ctx._engine._effect_origin,
        )
        yield use


@contextmanager
def open_generated_card_use(
    ctx: RuleContext,
    logical: LogicalCard,
    user: PlayerId,
    *,
    targets: tuple[PlayerId, ...] = (),
) -> Generator[GeneratedCardUseSettlement, None, None]:
    """Open a material-less generated use inside its settlement frame."""

    with open_virtual_use(ctx, logical, user, targets=targets) as use:
        yield GeneratedCardUseSettlement(ctx, use)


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
    view_as_context: ViewAsContext | None = None,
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
        _view_as_context=view_as_context,
    )
    logical = action.preview(ctx)
    ledger = ctx._card_uses_ledger()
    with ctx._resolution_ledger().frame("card_use") as frame:
        use = ledger.open_use(logical, player, targets=targets, resolution=frame.id)
        committed = await ctx.commit_card(
            player,
            name,
            materials,
            operation=operation,
            source_skill=source_skill,
            source_instance=source_instance,
            reason=reason if commit_reason is None else commit_reason,
            on_commit=on_commit,
            view_as_context=view_as_context,
        )
        ledger.bind_commit(committed, use)
        if committed.logical != logical:
            msg = "card commitment produced a different logical card"
            raise ValueError(msg)
        yield CardUseSettlement(ctx, committed, use)


__all__ = [
    "CardEffect",
    "CardEffectStatus",
    "CardUse",
    "CardUseLedger",
    "CardUseSettlement",
    "CommitAuthorization",
    "GeneratedCardUseSettlement",
    "VirtualUseAuthorization",
    "card_use_ledger",
    "open_committed_use",
    "open_generated_card_use",
    "open_virtual_use",
    "settle_card_use",
]
