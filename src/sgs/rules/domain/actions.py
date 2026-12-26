"""Immutable, lazy domain actions shared by rules, strategies and analysis.

An action is a value describing an intent. Construction and availability checks
have no game side effects. ``await action`` or ``await action.execute(ctx)``
revalidates and executes it. Actions do not replace one-shot Effects: player
choices and random numbers remain engine Effects requested by rule code.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Generator
from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sgs.contracts.action import ActionView
from sgs.contracts.choice import Options, Subset
from sgs.contracts.ids import CardId, CardUseId, InvocationId, PlayerId, SkillId
from sgs.effects import Effect
from sgs.engine.effects import HealthOrigin
from sgs.engine.state import Card, ZoneKind, ZoneRef

from .cardoptions import select_card_option
from .cards import describe
from .context_profiles import settlement_is_closed
from .errors import RuleViolation

if TYPE_CHECKING:
    from .context import RuleContext
    from .damage import Damage, DamageOutcome
    from .recovery import RecoveryOutcome
    from .responsequery import ResponsePurpose


def _require_context(ctx: RuleContext | None) -> RuleContext:
    from .context import RuleContext

    if not isinstance(ctx, RuleContext):
        msg = "an action needs a RuleContext; call action.bind(ctx)"
        raise RuleViolation(msg)
    return ctx


class Action[T](ABC):
    """An immutable, reusable domain description containing no game state.

    Binding produces a separate :class:`BoundAction` tied to one execution
    scope. A pure action may be bound more than once to different games; a
    bound one has no rebind API and becomes unusable when its scope closes.

    This class is an internal implementation base for trusted domain
    primitives, not an author extension point. The interpreter executes only
    explicitly registered implementations; authors compose public actions and
    effects in ordinary async helpers instead of overriding ``_execute``.
    """

    def bind(self, ctx: RuleContext) -> BoundAction[T]:
        """Bind this description to an execution scope, without side effects."""

        from .context import RuleContext

        if not isinstance(ctx, RuleContext):
            msg = f"an action can only bind a RuleContext, got {type(ctx).__name__}"
            raise TypeError(msg)
        return BoundAction(self, ctx)

    def available(self, ctx: RuleContext | None) -> bool:
        """Pure legality pre-check against an explicit context."""

        selected = _require_context(ctx)
        if settlement_is_closed(selected._engine):
            return False
        try:
            self._is_available(selected)
        except RuleViolation:
            return False
        return True

    @abstractmethod
    def _is_available(self, ctx: RuleContext) -> None:
        """Raise RuleViolation when this action cannot currently be attempted."""

    @abstractmethod
    def describe(self, ctx: RuleContext | None = None) -> ActionView:
        """Return the semantic description; attribution resolves from ``ctx``."""

    async def execute(self, ctx: RuleContext | None = None) -> T:
        """Execute against an explicit context without retaining a binding."""

        selected = _require_context(ctx)
        selected._ensure_open()
        return await ActionRequest(self, selected)

    @abstractmethod
    async def _execute(self, ctx: RuleContext) -> T:
        """Perform the operation; implementations must revalidate legality."""


@dataclass(frozen=True, slots=True)
class BoundAction[T]:
    """An action tied to one context and invocation; deliberately not rebindable."""

    action: Action[T]
    context: RuleContext = field(repr=False, compare=False, hash=False)

    def __post_init__(self) -> None:
        if not isinstance(self.action, Action):
            msg = "BoundAction needs a trusted domain Action description"
            raise TypeError(msg)

    @property
    def bound(self) -> bool:
        return True

    def available(self) -> bool:
        """Check this bound action; a closed invocation is an error, not a false option."""

        self.context._ensure_open()
        return self.action.available(self.context)

    def describe(self) -> ActionView:
        """Describe this bound intent, including its scope-derived attribution."""

        return self.action.describe(self.context)

    async def execute(self) -> T:
        """Revalidate the still-open scope and perform a fresh settlement."""

        self.context._ensure_open()
        return await ActionRequest(self.action, self.context)

    def __await__(self) -> Generator[Any, Any, T]:
        return self.execute().__await__()


@dataclass(frozen=True, slots=True)
class ActionRequest[T](Effect[T]):
    """One interpreter-mediated request to revalidate and execute an Action."""

    action: Action[T]
    context: Any = field(repr=False, compare=False, hash=False)
    _origin: object = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not isinstance(self.action, Action):
            msg = "ActionRequest needs an Action description"
            raise TypeError(msg)
        engine = getattr(self.context, "_engine", None)
        origin = getattr(engine, "_effect_origin", None)
        if origin is None:
            msg = "an ActionRequest needs a context bound to a live runtime"
            raise ValueError(msg)
        object.__setattr__(self, "_origin", origin)


class PublicSourceZone(StrEnum):
    """Public source zones from which an author may obtain one face-up card."""

    EQUIPMENT = "equipment"
    JUDGE = "judge"
    DISCARD = "discard"
    PROCESSING = "processing"


@dataclass(frozen=True, slots=True)
class ObtainPublicCard(Action[tuple[CardId, ...]]):
    """Move one currently face-up public card into the actor's hand."""

    actor: PlayerId
    source_owner: PlayerId | None
    card: CardId
    source_zone: PublicSourceZone = PublicSourceZone.EQUIPMENT
    reason: str = "获得公共区域的牌"
    source_skill: SkillId | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.source_zone, PublicSourceZone):
            msg = f"unknown public source zone {self.source_zone!r}"
            raise ValueError(msg)
        if (
            self.source_zone in {PublicSourceZone.EQUIPMENT, PublicSourceZone.JUDGE}
            and self.source_owner is None
        ):
            msg = f"{self.source_zone.value} source needs an owner"
            raise ValueError(msg)
        if (
            self.source_zone in {PublicSourceZone.DISCARD, PublicSourceZone.PROCESSING}
            and self.source_owner is not None
        ):
            msg = f"{self.source_zone.value} source must not name an owner"
            raise ValueError(msg)
        if not isinstance(self.reason, str) or not self.reason.strip():
            msg = "obtain card needs a non-empty reason"
            raise ValueError(msg)

    def _effective_skill(self, ctx: RuleContext | None) -> SkillId | None:
        if self.source_skill is not None:
            return self.source_skill
        return None if ctx is None else ctx._bound_source_skill()

    def _source_ref(self) -> ZoneRef:
        return ZoneRef(ZoneKind(self.source_zone.value), self.source_owner)

    def _is_available(self, ctx: RuleContext) -> None:
        state = ctx._engine.state
        actor = state.players.get(self.actor)
        if actor is None or not actor.alive or actor.health <= 0:
            msg = "obtain card needs a living actor with positive health"
            raise RuleViolation(msg)
        if self.source_zone in {PublicSourceZone.EQUIPMENT, PublicSourceZone.JUDGE}:
            source = state.players.get(self.source_owner)
            if source is None:
                msg = f"unknown source player {self.source_owner!r}"
                raise RuleViolation(msg)
        if self.card not in state.cards:
            msg = f"unknown physical card {self.card!r}"
            raise RuleViolation(msg)
        if self.card not in state.cards_in(self._source_ref()):
            msg = "card is no longer in the declared public source zone"
            raise RuleViolation(msg)

    def describe(self, ctx: RuleContext | None = None) -> ActionView:
        skill = self._effective_skill(ctx)
        return ActionView(
            "obtain_public_card",
            (
                ("player", int(self.actor)),
                ("source_owner", None if self.source_owner is None else int(self.source_owner)),
                ("source_zone", self.source_zone.value),
                ("card", int(self.card)),
                ("source_skill", None if skill is None else str(skill)),
            ),
        )

    async def _execute(self, ctx: RuleContext) -> tuple[CardId, ...]:
        self._is_available(ctx)
        await ctx._engine.move_cards(
            (self.card,),
            ZoneRef(ZoneKind.HAND, self.actor),
            reason=self.reason,
            actor=self.actor,
            source_skill=self._effective_skill(ctx),
        )
        return (self.card,)


@dataclass(frozen=True, slots=True)
class ObtainDamageChannelCards(Action[tuple[CardId, ...]]):
    """Move all physical cards of one live damage channel to the damaged actor.

    The request is valid only while the matching public ``damage.after`` fact
    is open for this actor. If the damage came through a pending card effect,
    its complete logical-card materials are the channel, including every
    physical material of a converted card; otherwise a concrete channel card
    (such as a delayed trick in the judge zone) identifies itself. Only cards
    still in processing or a judgment zone are moved, so an earlier lawful
    acquisition is never duplicated and a skill-only or material-less
    generated damage cannot obtain any card.
    """

    actor: PlayerId
    damage: Damage
    reason: str = "获得伤害管道对应的实体牌"
    source_skill: SkillId | None = None

    def __post_init__(self) -> None:
        from .damage import Damage as DamageFact

        if not isinstance(self.damage, DamageFact):
            msg = "obtain_damage_channel_cards needs a Damage fact"
            raise ValueError(msg)
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("obtain_damage_channel_cards needs a non-empty reason")

    def _effective_skill(self, ctx: RuleContext | None) -> SkillId | None:
        if self.source_skill is not None:
            return self.source_skill
        return None if ctx is None else ctx._bound_source_skill()

    def _live_channel_cards(self, ctx: RuleContext) -> tuple[CardId, ...]:
        from .damage import Damage as DamageFact
        from .damage import DamageTiming, damage_channel_cards

        event = ctx._engine.current_event
        if event is None or event.timing != DamageTiming.AFTER.value:
            msg = "damage-channel cards are available only during damage.after"
            raise RuleViolation(msg)
        current = DamageFact.from_event(event)
        if current != self.damage:
            msg = "damage-channel request does not match the live damage.after fact"
            raise RuleViolation(msg)
        if current.target != self.actor:
            msg = "only the damaged character may obtain this damage channel"
            raise RuleViolation(msg)
        state = ctx._engine.state
        player = state.players.get(self.actor)
        if player is None or not player.alive or player.health <= 0:
            msg = "obtaining a damage channel needs the living damaged character"
            raise RuleViolation(msg)
        cards = damage_channel_cards(state, ctx._card_uses_ledger(), self.damage)
        if not cards:
            msg = "this damage channel has no physical cards left to obtain"
            raise RuleViolation(msg)
        return cards

    def _is_available(self, ctx: RuleContext) -> None:
        self._live_channel_cards(ctx)

    def describe(self, ctx: RuleContext | None = None) -> ActionView:
        skill = self._effective_skill(ctx)
        return ActionView(
            "obtain_damage_channel_cards",
            (
                ("player", int(self.actor)),
                ("source_skill", None if skill is None else str(skill)),
            ),
        )

    async def _execute(self, ctx: RuleContext) -> tuple[CardId, ...]:
        cards = self._live_channel_cards(ctx)
        await ctx._engine.move_cards(
            cards,
            ZoneRef(ZoneKind.HAND, self.actor),
            reason=self.reason,
            actor=self.actor,
            source_skill=self._effective_skill(ctx),
            placement="append",
        )
        return cards


@dataclass(frozen=True, slots=True)
class ObtainHandCard(Action[tuple[CardId, ...]]):
    """Move one selected hidden hand card from another player to the actor."""

    actor: PlayerId
    source: PlayerId
    card: CardId
    reason: str = "获得一张手牌"
    source_skill: SkillId | None = None

    def __post_init__(self) -> None:
        if self.actor == self.source:
            msg = "obtain_hand_card requires another player's hand card"
            raise ValueError(msg)
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("obtain_hand_card needs a non-empty reason")

    def _effective_skill(self, ctx: RuleContext | None) -> SkillId | None:
        if self.source_skill is not None:
            return self.source_skill
        return None if ctx is None else ctx._bound_source_skill()

    def _is_available(self, ctx: RuleContext) -> None:
        state = ctx._engine.state
        actor = state.players.get(self.actor)
        if actor is None or not actor.alive or actor.health <= 0:
            msg = "obtain_hand_card needs a living actor with positive health"
            raise RuleViolation(msg)
        source = state.players.get(self.source)
        if source is None or not source.alive or source.health <= 0:
            msg = "obtain_hand_card needs a living source with positive health"
            raise RuleViolation(msg)
        if self.card not in state.hand(self.source):
            msg = "selected card is no longer in the source player's hand"
            raise RuleViolation(msg)

    def describe(self, ctx: RuleContext | None = None) -> ActionView:
        skill = self._effective_skill(ctx)
        return ActionView(
            "obtain_hand_card",
            (
                ("player", int(self.actor)),
                ("source_owner", int(self.source)),
                ("source_skill", None if skill is None else str(skill)),
            ),
        )

    async def _execute(self, ctx: RuleContext) -> tuple[CardId, ...]:
        self._is_available(ctx)
        await ctx._engine.move_cards(
            (self.card,),
            ZoneRef(ZoneKind.HAND, self.actor),
            reason=self.reason,
            actor=self.actor,
            source_skill=self._effective_skill(ctx),
        )
        return (self.card,)


@dataclass(frozen=True, slots=True)
class GiveHandCards(Action[tuple[CardId, ...]]):
    """Move one or more physical cards from the actor's hand to another role.

    This is a single atomic give operation attributed to the actor's active
    skill invocation. Cards are taken from the actor's hand at execution time
    and appended in the declared order to a distinct living recipient's hand;
    construction, preview and stale or self transfers move nothing.
    """

    actor: PlayerId
    recipient: PlayerId
    cards: tuple[CardId, ...]
    reason: str = "交给另一名角色手牌"
    source_skill: SkillId | None = None

    def __post_init__(self) -> None:
        if self.actor == self.recipient:
            msg = "give_hand_cards needs a distinct recipient"
            raise ValueError(msg)
        if not isinstance(self.cards, tuple) or not self.cards:
            msg = "give_hand_cards needs a non-empty tuple of physical cards"
            raise ValueError(msg)
        if any(
            isinstance(card, bool) or not isinstance(card, int) or card <= 0 for card in self.cards
        ):
            msg = "give_hand_cards cards must be positive card ids"
            raise ValueError(msg)
        if len(set(self.cards)) != len(self.cards):
            msg = "give_hand_cards cannot give the same card twice"
            raise ValueError(msg)
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("give_hand_cards needs a non-empty reason")

    def _effective_skill(self, ctx: RuleContext | None) -> SkillId | None:
        if self.source_skill is not None:
            return self.source_skill
        return None if ctx is None else ctx._bound_source_skill()

    def _is_available(self, ctx: RuleContext) -> None:
        state = ctx._engine.state
        actor = state.players.get(self.actor)
        if actor is None or not actor.alive:
            msg = "give_hand_cards needs a living actor"
            raise RuleViolation(msg)
        recipient = state.players.get(self.recipient)
        if recipient is None or not recipient.alive:
            msg = "give_hand_cards needs a living recipient"
            raise RuleViolation(msg)
        hand = set(state.hand(self.actor))
        missing = tuple(card for card in self.cards if card not in hand)
        if missing:
            msg = f"cards {missing!r} are no longer in the actor's hand"
            raise RuleViolation(msg)

    def describe(self, ctx: RuleContext | None = None) -> ActionView:
        skill = self._effective_skill(ctx)
        return ActionView(
            "give_hand_cards",
            (
                ("actor", int(self.actor)),
                ("recipient", int(self.recipient)),
                ("card_count", len(self.cards)),
                ("source_skill", None if skill is None else str(skill)),
            ),
        )

    async def _execute(self, ctx: RuleContext) -> tuple[CardId, ...]:
        self._is_available(ctx)
        await ctx._engine.move_cards(
            self.cards,
            ZoneRef(ZoneKind.HAND, self.recipient),
            reason=self.reason,
            actor=self.actor,
            source_skill=self._effective_skill(ctx),
        )
        return self.cards


@dataclass(frozen=True, slots=True)
class RevealHandCard(Action[Card]):
    """Publicly reveal one hand card without moving it.

    ``actor`` is the player performing the reveal and ``holder`` is the living
    player whose hand currently contains the card; they may be the same.
    """

    actor: PlayerId
    holder: PlayerId
    card: CardId
    reason: str
    source_skill: SkillId | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("reveal_hand_card needs a non-empty reason")

    def _effective_skill(self, ctx: RuleContext | None) -> SkillId | None:
        if self.source_skill is not None:
            return self.source_skill
        return None if ctx is None else ctx._bound_source_skill()

    def _is_available(self, ctx: RuleContext) -> None:
        state = ctx._engine.state
        for player_id in (self.holder, self.actor):
            if player_id not in state.players:
                msg = f"unknown player {player_id!r} cannot reveal a hand card"
                raise RuleViolation(msg)
            if not state.players[player_id].alive:
                msg = f"dead player {player_id!r} cannot reveal a hand card"
                raise RuleViolation(msg)
        if (
            isinstance(self.card, bool)
            or not isinstance(self.card, int)
            or self.card not in state.cards
        ):
            msg = f"unknown card {self.card!r}"
            raise RuleViolation(msg)
        if self.card not in state.hand(self.holder):
            msg = "only a card held in the revealing player's hand can be revealed"
            raise RuleViolation(msg)

    def describe(self, ctx: RuleContext | None = None) -> ActionView:
        skill = self._effective_skill(ctx)
        return ActionView(
            "reveal_hand_card",
            (
                ("actor", int(self.actor)),
                ("holder", int(self.holder)),
                ("source_skill", None if skill is None else str(skill)),
            ),
        )

    async def _execute(self, ctx: RuleContext) -> Card:
        from .reveal import reveal_hand_card

        self._is_available(ctx)
        return await reveal_hand_card(
            ctx,
            self.holder,
            self.card,
            reason=self.reason,
            source_skill=self._effective_skill(ctx),
            actor=self.actor,
        )


@dataclass(frozen=True, slots=True)
class DealDamage(Action["DamageOutcome"]):
    source: PlayerId | None
    target: PlayerId
    amount: int
    nature: Any = None
    card: CardId | None = None
    source_skill: SkillId | None = None

    def __post_init__(self) -> None:
        from .damage import DamageNature

        if self.nature is None:
            object.__setattr__(self, "nature", DamageNature.NORMAL)

    def _effective_skill(self, ctx: RuleContext | None) -> SkillId | None:
        if self.source_skill is not None:
            return self.source_skill
        return None if ctx is None else ctx._bound_source_skill()

    def _is_available(self, ctx: RuleContext) -> None:
        from .damage import validate_damage_request

        validate_damage_request(
            ctx,
            self.source,
            self.target,
            self.amount,
            nature=self.nature,
            card=self.card,
        )

    def describe(self, ctx: RuleContext | None = None) -> ActionView:
        # Physical card ids are deliberately omitted: they may identify hidden
        # hand cards. Public target/source players, count, nature and skill are safe.
        skill = self._effective_skill(ctx)
        return ActionView(
            "deal_damage",
            (
                ("source", None if self.source is None else int(self.source)),
                ("target", int(self.target)),
                ("amount", self.amount),
                ("nature", self.nature.value),
                ("source_skill", None if skill is None else str(skill)),
            ),
        )

    async def _execute(self, ctx: RuleContext) -> DamageOutcome:
        # Domain execution performs the authoritative validation again through
        # the runtime's installed full damage resolver, or the base settlement.
        return await ctx.resolve_damage(
            self.source,
            self.target,
            self.amount,
            nature=self.nature,
            card=self.card,
            source_skill=self._effective_skill(ctx),
        )


@dataclass(frozen=True, slots=True)
class LoseHealth(Action[None]):
    """Lose positive health directly (not damage), entering dying at zero."""

    target: PlayerId
    amount: int
    reason: str
    source_skill: SkillId | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("LoseHealth needs a non-empty visible reason")

    def _effective_skill(self, ctx: RuleContext | None) -> SkillId | None:
        if self.source_skill is not None:
            return self.source_skill
        return None if ctx is None else ctx._bound_source_skill()

    def _is_available(self, ctx: RuleContext) -> None:
        if isinstance(self.amount, bool) or not isinstance(self.amount, int) or self.amount <= 0:
            msg = f"lose_health needs a positive integer, got {self.amount!r}"
            raise RuleViolation(msg)
        player = ctx._engine.state.players.get(self.target)
        if player is None or not player.alive:
            msg = f"dead player {self.target!r} cannot lose health"
            raise RuleViolation(msg)

    def describe(self, ctx: RuleContext | None = None) -> ActionView:
        skill = self._effective_skill(ctx)
        return ActionView(
            "lose_health",
            (
                ("target", int(self.target)),
                ("amount", self.amount),
                ("source_skill", None if skill is None else str(skill)),
            ),
        )

    async def _execute(self, ctx: RuleContext) -> None:
        self._is_available(ctx)
        engine = ctx._engine
        current = engine.state.players[self.target].health
        reduced = min(self.amount, max(0, current))
        if reduced > 0:
            await engine.change_health_effect(
                self.target,
                -reduced,
                reason=self.reason,
                source=HealthOrigin(self._effective_skill(ctx)),
            )
        if engine.state.players[self.target].health <= 0:
            await ctx.resolve_dying(self.target, None)


@dataclass(frozen=True, slots=True)
class ChangeMaxHealth(Action[int]):
    """Increase or decrease one living role's maximum health."""

    target: PlayerId
    delta: int
    reason: str
    source_skill: SkillId | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("ChangeMaxHealth needs a non-empty visible reason")

    def _effective_skill(self, ctx: RuleContext | None) -> SkillId | None:
        if self.source_skill is not None:
            return self.source_skill
        return None if ctx is None else ctx._bound_source_skill()

    def _is_available(self, ctx: RuleContext) -> None:
        if isinstance(self.delta, bool) or not isinstance(self.delta, int) or self.delta == 0:
            msg = f"max-health change must be a non-zero integer, got {self.delta!r}"
            raise RuleViolation(msg)
        player = ctx._engine.state.players.get(self.target)
        if player is None or not player.alive:
            msg = f"dead player {self.target!r} cannot change max health"
            raise RuleViolation(msg)
        if player.max_health + self.delta < 0:
            msg = "max health cannot be reduced below 0"
            raise RuleViolation(msg)

    def describe(self, ctx: RuleContext | None = None) -> ActionView:
        skill = self._effective_skill(ctx)
        return ActionView(
            "change_max_health",
            (
                ("target", int(self.target)),
                ("delta", self.delta),
                ("source_skill", None if skill is None else str(skill)),
            ),
        )

    async def _execute(self, ctx: RuleContext) -> int:
        self._is_available(ctx)
        value = await ctx._engine.change_max_health_effect(
            self.target,
            self.delta,
            reason=self.reason,
            source=HealthOrigin(self._effective_skill(ctx)),
        )
        if ctx._engine.state.players[self.target].max_health <= 0:
            await ctx.resolve_direct_death(self.target, self.reason)
        return value


@dataclass(frozen=True, slots=True)
class RecoverHealth(Action["RecoveryOutcome"]):
    """Recover positive health up to a living target's maximum; never exceeds it."""

    target: PlayerId
    amount: int
    reason: str
    actor: PlayerId | None = None
    source_skill: SkillId | None = None
    card_name: str | None = None
    purpose: ResponsePurpose | None = None
    origin: HealthOrigin | None = None

    def __post_init__(self) -> None:
        if self.origin is not None and self.source_skill is not None:
            raise ValueError("supply one recovery origin")
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("RecoverHealth needs a non-empty visible reason")

    def _effective_skill(self, ctx: RuleContext | None) -> SkillId | None:
        if self.origin is not None:
            return self.origin.skill
        if self.source_skill is not None:
            return self.source_skill
        return None if ctx is None else ctx._bound_source_skill()

    def _is_available(self, ctx: RuleContext) -> None:
        from .recovery import validate_recovery

        validate_recovery(ctx, self.target, self.amount)

    def describe(self, ctx: RuleContext | None = None) -> ActionView:
        skill = self._effective_skill(ctx)
        return ActionView(
            "recover_health",
            (
                ("target", int(self.target)),
                ("amount", self.amount),
                ("source_skill", None if skill is None else str(skill)),
            ),
        )

    async def _execute(self, ctx: RuleContext) -> RecoveryOutcome:
        from .recovery import recover_health

        return await recover_health(
            ctx,
            self.target,
            self.amount,
            reason=self.reason,
            origin=self.origin or HealthOrigin(self._effective_skill(ctx)),
            actor=self.actor,
            card_name=self.card_name,
            purpose=self.purpose,
        )


def _discard_bounds(count: int | tuple[int, int]) -> tuple[int, int]:
    if isinstance(count, bool):
        msg = f"invalid discard count {count!r}"
        raise RuleViolation(msg)
    minimum, maximum = (count, count) if isinstance(count, int) else count
    if (
        isinstance(minimum, bool)
        or isinstance(maximum, bool)
        or not isinstance(minimum, int)
        or not isinstance(maximum, int)
        or minimum < 1
        or maximum < minimum
    ):
        msg = f"invalid discard count bounds {count!r}"
        raise RuleViolation(msg)
    return minimum, maximum


def validate_discard_request(
    ctx: RuleContext, player: PlayerId, count: int | tuple[int, int]
) -> tuple[int, int, tuple[CardId, ...]]:
    state = ctx._engine.state
    if player not in state.players or not state.players[player].alive:
        msg = f"cannot discard cards for unavailable player {player!r}"
        raise RuleViolation(msg)
    minimum, maximum = _discard_bounds(count)
    hand = state.hand(player)
    if len(hand) < minimum or len(hand) < maximum:
        msg = f"player {player} cannot discard between {minimum} and {maximum} cards"
        raise RuleViolation(msg)
    return minimum, maximum, hand


@dataclass(frozen=True, slots=True)
class DiscardHandCards(Action[tuple[CardId, ...]]):
    """Choose cards from exactly one living player's hand, then discard atomically."""

    player: PlayerId
    count: int | tuple[int, int]
    prompt: str
    reason: str
    decision_reason: str | None = None
    source_skill: SkillId | None = None
    actor: PlayerId | None = None
    options_prompt: str = "选择要弃置的手牌"

    def _effective_skill(self, ctx: RuleContext | None) -> SkillId | None:
        if self.source_skill is not None:
            return self.source_skill
        return None if ctx is None else ctx._bound_source_skill()

    def _is_available(self, ctx: RuleContext) -> None:
        validate_discard_request(ctx, self.player, self.count)

    def describe(self, ctx: RuleContext | None = None) -> ActionView:
        minimum, maximum = _discard_bounds(self.count)
        skill = self._effective_skill(ctx)
        return ActionView(
            "discard_cards",
            (
                ("player", int(self.player)),
                ("zone", "hand"),
                ("min_count", minimum),
                ("max_count", maximum),
                ("source_skill", None if skill is None else str(skill)),
            ),
        )

    async def _execute(self, ctx: RuleContext) -> tuple[CardId, ...]:
        engine = ctx._engine
        state = engine.state
        minimum, maximum, hand = validate_discard_request(ctx, self.player, self.count)
        source_skill = self._effective_skill(ctx)
        options = tuple(
            select_card_option(
                describe(state.cards[card]),
                card,
                state=state,
                card=card,
                observer=self.player,
                visibility="own",
                intent="discard",
            )
            for card in hand
        )
        chosen: tuple[CardId, ...] = await engine.choose(
            self.player,
            Subset(
                self.prompt,
                Options(self.options_prompt, options),
                minimum=minimum,
                maximum=maximum,
            ),
            reason=self.reason if self.decision_reason is None else self.decision_reason,
            source_skill=source_skill,
        )
        if any(card not in hand for card in chosen):
            msg = "discard selection contains a card no longer held by the player"
            raise RuleViolation(msg)
        await engine.move_cards(
            chosen,
            ZoneRef(ZoneKind.DISCARD),
            reason=self.reason,
            actor=self.player if self.actor is None else self.actor,
            source_skill=source_skill,
            placement="append",
        )
        return chosen


@dataclass(frozen=True, slots=True)
class DrawCards(Action[tuple[CardId, ...]]):
    """Draw cards from the deck, recycling the discard pile when required."""

    player: PlayerId
    count: int
    reason: str
    source_skill: SkillId | None = None

    def _effective_skill(self, ctx: RuleContext | None) -> SkillId | None:
        if self.source_skill is not None:
            return self.source_skill
        return None if ctx is None else ctx._bound_source_skill()

    def _is_available(self, ctx: RuleContext) -> None:
        if isinstance(self.count, bool) or not isinstance(self.count, int) or self.count < 0:
            msg = f"cannot draw {self.count!r} cards"
            raise RuleViolation(msg)
        state = ctx._engine.state
        if self.player not in state.players:
            msg = f"unknown player {self.player!r}"
            raise RuleViolation(msg)
        if not state.players[self.player].alive:
            msg = f"dead player {self.player} cannot draw cards"
            raise RuleViolation(msg)

    def describe(self, ctx: RuleContext | None = None) -> ActionView:
        skill = self._effective_skill(ctx)
        return ActionView(
            "draw_cards",
            (
                ("player", int(self.player)),
                ("count", self.count),
                ("recycle_discard", True),
                ("source_skill", None if skill is None else str(skill)),
            ),
        )

    async def _execute(self, ctx: RuleContext) -> tuple[CardId, ...]:
        from .deck import draw_with_recycle

        return await draw_with_recycle(
            ctx,
            self.player,
            self.count,
            reason=self.reason,
            source_skill=self._effective_skill(ctx),
        )


@dataclass(frozen=True, slots=True)
class Judge(Action["Card"]):
    """Reveal a judgment card and publish its public fact.

    By default the card settles to discard after the judgment window. With
    ``discard_result=False`` the caller retains responsibility for moving the
    still-public judgment card from processing after deciding whether to claim
    or otherwise use it.
    """

    player: PlayerId
    reason: str
    source_skill: SkillId | None = None
    discard_result: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.discard_result, bool):
            raise ValueError("judge discard_result must be a bool")

    def _effective_skill(self, ctx: RuleContext | None) -> SkillId | None:
        if self.source_skill is not None:
            return self.source_skill
        return None if ctx is None else ctx._bound_source_skill()

    def _is_available(self, ctx: RuleContext) -> None:
        state = ctx._engine.state
        if self.player not in state.players or not state.players[self.player].alive:
            msg = f"cannot perform judgment for unavailable player {self.player!r}"
            raise RuleViolation(msg)

    def describe(self, ctx: RuleContext | None = None) -> ActionView:
        skill = self._effective_skill(ctx)
        parameters: list[tuple[str, object]] = [
            ("player", int(self.player)),
            ("source_skill", None if skill is None else str(skill)),
        ]
        if not self.discard_result:
            parameters.append(("discard_result", False))
        return ActionView("judge", tuple(parameters))

    async def _execute(self, ctx: RuleContext) -> Card:
        from .judgment import perform_judgment

        # perform_judgment itself predates the action guard and does not check life.
        self._is_available(ctx)
        return await perform_judgment(
            ctx,
            self.player,
            reason=self.reason,
            source_skill=self._effective_skill(ctx),
            discard_result=self.discard_result,
        )


@dataclass(frozen=True, slots=True)
class DiscardProcessingCard(Action[CardId]):
    """Move one currently public processing-zone card to discard."""

    actor: PlayerId | None
    card: CardId
    reason: str
    source_skill: SkillId | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("discard_processing_card needs a non-empty reason")

    def _effective_skill(self, ctx: RuleContext | None) -> SkillId | None:
        if self.source_skill is not None:
            return self.source_skill
        return None if ctx is None else ctx._bound_source_skill()

    def _is_available(self, ctx: RuleContext) -> None:
        state = ctx._engine.state
        if self.actor is not None and self.actor not in state.players:
            msg = f"unknown actor {self.actor!r} for processing-card discard"
            raise RuleViolation(msg)
        if (
            isinstance(self.card, bool)
            or not isinstance(self.card, int)
            or self.card not in state.cards
        ):
            msg = f"unknown card {self.card!r}"
            raise RuleViolation(msg)
        if self.card not in state.cards_in(ZoneRef(ZoneKind.PROCESSING)):
            msg = "card is no longer in the public processing zone"
            raise RuleViolation(msg)

    def describe(self, ctx: RuleContext | None = None) -> ActionView:
        skill = self._effective_skill(ctx)
        return ActionView(
            "discard_processing_card",
            (
                ("actor", None if self.actor is None else int(self.actor)),
                ("source_skill", None if skill is None else str(skill)),
            ),
        )

    async def _execute(self, ctx: RuleContext) -> CardId:
        self._is_available(ctx)
        await ctx._engine.move_cards(
            (self.card,),
            ZoneRef(ZoneKind.DISCARD),
            reason=self.reason,
            actor=self.actor,
            source_skill=self._effective_skill(ctx),
            placement="append",
        )
        return self.card


def _active_judgment_editor(ctx: RuleContext):
    from .judgment import JUDGMENT_BEFORE_RESULT_EVENT, ensure_judgment_editor

    event = ctx._engine.current_event
    if event is None or event.timing != JUDGMENT_BEFORE_RESULT_EVENT:
        msg = "judgment replacement is only available during judgment.before_result"
        raise RuleViolation(msg)
    editor = ensure_judgment_editor(event)
    if editor is None or not editor.open:  # pragma: no cover - timing checked above
        msg = "judgment before-result window is closed"
        raise RuleViolation(msg)
    return editor


@dataclass(frozen=True, slots=True)
class ReplaceJudgmentCard(Action[Card]):
    """Replace the pending judgment card with one owned physical card.

    The action is valid only inside ``judgment.before_result``. The replacement
    enters processing first, then the previous judgment card moves to discard;
    legality and the optional ``expected_card`` stale check are revalidated at
    execution. A skill supplies any stricter eligibility (for example same
    card name or a colour restriction) through its trigger predicate/selection.
    """

    actor: PlayerId
    card: CardId
    reason: str
    source_skill: SkillId | None = None
    expected_card: CardId | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("ReplaceJudgmentCard needs a non-empty reason")

    def _effective_skill(self, ctx: RuleContext | None) -> SkillId | None:
        if self.source_skill is not None:
            return self.source_skill
        return None if ctx is None else ctx._bound_source_skill()

    def _is_available(self, ctx: RuleContext) -> None:
        editor = _active_judgment_editor(ctx)
        state = ctx._engine.state
        actor = state.players.get(self.actor)
        if actor is None or not actor.alive or actor.health <= 0:
            msg = f"judgment replacement needs a living actor, got {self.actor!r}"
            raise RuleViolation(msg)
        if (
            isinstance(self.card, bool)
            or not isinstance(self.card, int)
            or self.card not in state.cards
            or self.card == editor.proposal.card
        ):
            msg = f"invalid replacement judgment card {self.card!r}"
            raise RuleViolation(msg)
        if self.expected_card is not None and editor.proposal.card != self.expected_card:
            msg = "pending judgment card changed before replacement executed"
            raise RuleViolation(msg)
        location = state.locations.get(self.card)
        if (
            location is None
            or location.owner != self.actor
            or location.kind not in {ZoneKind.HAND, ZoneKind.EQUIPMENT}
        ):
            msg = "replacement judgment card must still be in the actor's hand or equipment zone"
            raise RuleViolation(msg)
        if state.location_of(editor.proposal.card) != ZoneRef(ZoneKind.PROCESSING):
            msg = "pending judgment card is no longer in the processing zone"
            raise RuleViolation(msg)

    def describe(self, ctx: RuleContext | None = None) -> ActionView:
        skill = self._effective_skill(ctx)
        return ActionView(
            "replace_judgment_card",
            (
                ("player", int(self.actor)),
                ("card", int(self.card)),
                ("source_skill", None if skill is None else str(skill)),
            ),
        )

    async def _execute(self, ctx: RuleContext) -> Card:
        self._is_available(ctx)
        editor = _active_judgment_editor(ctx)
        old_card = editor.proposal.card
        state = ctx._engine.state
        skill = self._effective_skill(ctx)
        processing = ZoneRef(ZoneKind.PROCESSING)
        discard = ZoneRef(ZoneKind.DISCARD)
        await ctx._engine.move_cards(
            (self.card,),
            processing,
            reason=self.reason,
            actor=self.actor,
            source_skill=skill,
            placement="append",
        )
        if not editor.open:
            msg = "judgment before-result window closed during replacement"
            raise RuleViolation(msg)
        if state.location_of(self.card) != processing or state.location_of(old_card) != processing:
            msg = "replacement judgment cards left processing before the old card was discarded"
            raise RuleViolation(msg)
        await ctx._engine.move_cards(
            (old_card,),
            discard,
            reason=f"{self.reason}（原判定牌进入弃牌堆）",
            actor=self.actor,
            source_skill=skill,
            placement="append",
        )
        if not editor.open:
            msg = "judgment before-result window closed during old-card discard"
            raise RuleViolation(msg)
        if state.location_of(self.card) != processing:
            msg = "replacement judgment card is no longer in processing"
            raise RuleViolation(msg)
        if state.location_of(old_card) != discard:
            msg = "original judgment card did not settle to discard"
            raise RuleViolation(msg)
        replacement = state.cards[self.card]
        editor.replace_card(replacement, actor=self.actor, source_skill=skill)
        return replacement


@dataclass(frozen=True, slots=True)
class TurnOver(Action[None]):
    """One physical change of orientation. A turn-start flip also records its boundary."""

    player: PlayerId
    terminating_turn: int | None = None

    def _is_available(self, ctx: RuleContext) -> None:
        if settlement_is_closed(ctx._engine):
            raise RuleViolation("turning over is closed after terminal settlement")
        member = ctx._engine.state.players.get(self.player)
        if member is None or not member.alive:
            raise RuleViolation("turning over needs a living character")
        if self.terminating_turn is not None and (
            ctx.current_player != self.player
            or ctx.turn_number != self.terminating_turn
            or not ctx.is_turned_over(self.player)
        ):
            raise RuleViolation("turn-start restoration needs the current face-down character")

    def describe(self, ctx: RuleContext | None = None) -> ActionView:
        skill = None if ctx is None else ctx._bound_source_skill()
        return ActionView(
            "turn_over",
            (("player", int(self.player)), ("source_skill", None if skill is None else str(skill))),
        )

    async def _execute(self, ctx: RuleContext) -> None:
        from sgs.contracts.observation import TURNED_OVER_MARK

        from .patterns import GENERAL_TURNED_OVER_EVENT

        self._is_available(ctx)
        down = not ctx.is_turned_over(self.player)
        runtime = ctx._engine
        name = runtime.state.players[self.player].name
        await runtime.set_mark_effect(self.player, *TURNED_OVER_MARK, int(down))
        await runtime.dispatch(
            GENERAL_TURNED_OVER_EVENT,
            actor=self.player,
            targets=(self.player,),
            source_skill=ctx._bound_source_skill(),
            summary=f"{name} turns face {'down' if down else 'up'}",
            payload={
                "player": int(self.player),
                "turned_over": down,
                "terminating_turn": self.terminating_turn,
            },
        )


@dataclass(frozen=True, slots=True)
class SkipCurrentPhase(Action[None]):
    """Skip the current turn phase during its open before-start window."""

    actor: PlayerId
    reason: str = "跳过当前阶段"
    source_skill: SkillId | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("skip_current_phase needs a non-empty reason")

    def _effective_skill(self, ctx: RuleContext | None) -> SkillId | None:
        if self.source_skill is not None:
            return self.source_skill
        return None if ctx is None else ctx._bound_source_skill()

    def _is_available(self, ctx: RuleContext) -> None:
        if settlement_is_closed(ctx._engine):
            msg = "phase skipping is closed after terminal settlement"
            raise RuleViolation(msg)
        _current_skill_invocation(ctx)
        job = ctx._engine.scheduler.before_start_job
        if job is None:
            msg = "a phase can only be skipped during its before-start window"
            raise RuleViolation(msg)
        if job.player != self.actor:
            msg = "only the phase owner may skip their own phase"
            raise RuleViolation(msg)
        actor = ctx._engine.state.players.get(self.actor)
        if actor is None or not actor.alive or actor.health <= 0:
            msg = "skipping a phase needs a living owner with positive health"
            raise RuleViolation(msg)

    def describe(self, ctx: RuleContext | None = None) -> ActionView:
        skill = self._effective_skill(ctx)
        return ActionView(
            "skip_current_phase",
            (
                ("player", int(self.actor)),
                ("source_skill", None if skill is None else str(skill)),
            ),
        )

    async def _execute(self, ctx: RuleContext) -> None:
        self._is_available(ctx)
        ctx._engine.skip_current_phase(self.reason)
        return None


def _current_skill_invocation(ctx: RuleContext) -> InvocationId:
    from .skill import SkillContext

    if not isinstance(ctx, SkillContext):
        msg = "private deck cards can only be handled inside a skill invocation"
        raise RuleViolation(msg)
    return ctx.invocation


def _require_private_cards(
    ctx: RuleContext,
    *,
    actor: PlayerId,
    cards: tuple[CardId, ...],
    invocation_id: InvocationId,
) -> None:
    from .session import get_session

    state = ctx._engine.state
    session = get_session(ctx._engine)
    processing = state.cards_in(ZoneRef(ZoneKind.PROCESSING))
    for card in cards:
        if card not in processing:
            msg = "privately viewed card is no longer in the processing zone"
            raise RuleViolation(msg)
        view = session.private_cards.get(card)
        if view is None or view.owner != actor or view.invocation_id != invocation_id:
            msg = "card is not privately viewed by this actor and invocation"
            raise RuleViolation(msg)


@dataclass(frozen=True, slots=True)
class ViewDeckTop(Action[tuple[CardId, ...]]):
    """Move deck-top cards into processing with faces visible only to one actor."""

    actor: PlayerId
    count: int
    reason: str
    source_skill: SkillId | None = None

    def __post_init__(self) -> None:
        if isinstance(self.count, bool) or not isinstance(self.count, int) or self.count < 0:
            raise ValueError("view_deck_top count must be a non-negative integer")
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("view_deck_top needs a non-empty reason")

    def _effective_skill(self, ctx: RuleContext | None) -> SkillId | None:
        if self.source_skill is not None:
            return self.source_skill
        return None if ctx is None else ctx._bound_source_skill()

    def _is_available(self, ctx: RuleContext) -> None:
        if settlement_is_closed(ctx._engine):
            msg = "private deck viewing is closed after terminal settlement"
            raise RuleViolation(msg)
        actor = ctx._engine.state.players.get(self.actor)
        if actor is None or not actor.alive or actor.health <= 0:
            msg = "view_deck_top needs a living actor with positive health"
            raise RuleViolation(msg)
        _current_skill_invocation(ctx)

    def describe(self, ctx: RuleContext | None = None) -> ActionView:
        skill = self._effective_skill(ctx)
        return ActionView(
            "view_deck_top",
            (
                ("player", int(self.actor)),
                ("count", self.count),
                ("source_skill", None if skill is None else str(skill)),
            ),
        )

    async def _execute(self, ctx: RuleContext) -> tuple[CardId, ...]:
        self._is_available(ctx)
        if self.count == 0:
            return ()
        invocation_id = _current_skill_invocation(ctx)
        from .deck import ensure_draw_pile
        from .session import get_session

        selected = await ensure_draw_pile(
            ctx,
            self.count,
            reason=self.reason,
            source_skill=self._effective_skill(ctx),
        )
        self._is_available(ctx)
        engine = ctx._engine
        state = engine.state
        deck = state.cards_in(ZoneRef(ZoneKind.DECK))
        if deck[: self.count] != selected:
            msg = "draw-pile top changed while preparing the private view"
            raise RuleViolation(msg)
        processing = ZoneRef(ZoneKind.PROCESSING)
        moves = engine.apply_card_move(
            selected,
            processing,
            reason=self.reason,
            placement="append",
        )
        session = get_session(engine)
        session.release_private_cards(selected)
        for card in selected:
            session.mark_private_card(card, owner=self.actor, invocation_id=invocation_id)
        await engine.dispatch_card_move(
            moves,
            processing,
            reason=self.reason,
            actor=self.actor,
            source_skill=self._effective_skill(ctx),
        )
        return selected


@dataclass(frozen=True, slots=True)
class PlaceViewedCards(Action[None]):
    """Place privately viewed processing cards at ordered deck-top/bottom ends."""

    actor: PlayerId
    top: tuple[CardId, ...] = ()
    bottom: tuple[CardId, ...] = ()
    reason: str = "排列牌堆顶与牌堆底"
    source_skill: SkillId | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.top, tuple) or not isinstance(self.bottom, tuple):
            raise ValueError("place_viewed_cards top and bottom must be tuples")
        cards = (*self.top, *self.bottom)
        if not cards:
            raise ValueError("place_viewed_cards needs at least one card")
        if len(set(cards)) != len(cards):
            raise ValueError("place_viewed_cards cannot place a card twice")
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("place_viewed_cards needs a non-empty reason")

    def _effective_skill(self, ctx: RuleContext | None) -> SkillId | None:
        if self.source_skill is not None:
            return self.source_skill
        return None if ctx is None else ctx._bound_source_skill()

    def _require_live_actor(self, ctx: RuleContext) -> None:
        if settlement_is_closed(ctx._engine):
            msg = "placing viewed cards is closed after terminal settlement"
            raise RuleViolation(msg)
        actor = ctx._engine.state.players.get(self.actor)
        if actor is None or not actor.alive or actor.health <= 0:
            msg = "place_viewed_cards needs a living actor with positive health"
            raise RuleViolation(msg)

    def _is_available(self, ctx: RuleContext) -> None:
        self._require_live_actor(ctx)
        _require_private_cards(
            ctx,
            actor=self.actor,
            cards=(*self.top, *self.bottom),
            invocation_id=_current_skill_invocation(ctx),
        )

    def describe(self, ctx: RuleContext | None = None) -> ActionView:
        skill = self._effective_skill(ctx)
        return ActionView(
            "place_viewed_cards",
            (
                ("player", int(self.actor)),
                ("top_count", len(self.top)),
                ("bottom_count", len(self.bottom)),
                ("source_skill", None if skill is None else str(skill)),
            ),
        )

    async def _execute(self, ctx: RuleContext) -> None:
        self._is_available(ctx)
        from .session import get_session

        engine = ctx._engine
        session = get_session(engine)
        deck = ZoneRef(ZoneKind.DECK)
        for cards, placement in ((self.top, "top"), (self.bottom, "append")):
            if not cards:
                continue
            self._require_live_actor(ctx)
            _require_private_cards(
                ctx,
                actor=self.actor,
                cards=cards,
                invocation_id=_current_skill_invocation(ctx),
            )
            moves = engine.apply_card_move(
                cards,
                deck,
                reason=self.reason,
                placement=placement,
            )
            session.release_private_cards(cards)
            await engine.dispatch_card_move(
                moves,
                deck,
                reason=self.reason,
                actor=self.actor,
                source_skill=self._effective_skill(ctx),
            )
        return None


@dataclass(frozen=True, slots=True)
class GiveViewedCards(Action[tuple[CardId, ...]]):
    """Hand privately viewed processing cards to explicitly assigned players."""

    actor: PlayerId
    assignments: tuple[tuple[CardId, PlayerId], ...]
    reason: str = "将牌交给角色"
    source_skill: SkillId | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.assignments, tuple) or not self.assignments:
            raise ValueError("give_viewed_cards needs a non-empty tuple of assignments")
        cards: list[CardId] = []
        for item in self.assignments:
            if not isinstance(item, tuple) or len(item) != 2:
                raise ValueError("each assignment must be a (card, recipient) pair")
            card, recipient = item
            if (
                isinstance(card, bool)
                or not isinstance(card, int)
                or card <= 0
                or isinstance(recipient, bool)
                or not isinstance(recipient, int)
                or recipient <= 0
            ):
                raise ValueError("assignment card and recipient must be positive ids")
            cards.append(card)
        if len(set(cards)) != len(cards):
            raise ValueError("give_viewed_cards cannot assign a card twice")
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("give_viewed_cards needs a non-empty reason")

    def _effective_skill(self, ctx: RuleContext | None) -> SkillId | None:
        if self.source_skill is not None:
            return self.source_skill
        return None if ctx is None else ctx._bound_source_skill()

    def _require_live_participants(
        self, ctx: RuleContext, assignments: tuple[tuple[CardId, PlayerId], ...]
    ) -> None:
        if settlement_is_closed(ctx._engine):
            msg = "giving viewed cards is closed after terminal settlement"
            raise RuleViolation(msg)
        state = ctx._engine.state
        actor = state.players.get(self.actor)
        if actor is None or not actor.alive or actor.health <= 0:
            msg = "give_viewed_cards needs a living actor with positive health"
            raise RuleViolation(msg)
        for _, recipient in assignments:
            target = state.players.get(recipient)
            if target is None or not target.alive or target.health <= 0:
                msg = f"recipient {recipient!r} is not a living available role"
                raise RuleViolation(msg)

    def _is_available(self, ctx: RuleContext) -> None:
        self._require_live_participants(ctx, self.assignments)
        _require_private_cards(
            ctx,
            actor=self.actor,
            cards=tuple(card for card, _ in self.assignments),
            invocation_id=_current_skill_invocation(ctx),
        )

    def describe(self, ctx: RuleContext | None = None) -> ActionView:
        skill = self._effective_skill(ctx)
        return ActionView(
            "give_viewed_cards",
            (
                ("player", int(self.actor)),
                ("card_count", len(self.assignments)),
                ("recipients", [int(recipient) for _, recipient in self.assignments]),
                ("source_skill", None if skill is None else str(skill)),
            ),
        )

    async def _execute(self, ctx: RuleContext) -> tuple[CardId, ...]:
        self._is_available(ctx)
        from .session import get_session

        engine = ctx._engine
        session = get_session(engine)
        grouped: dict[PlayerId, list[CardId]] = {}
        for card, recipient in self.assignments:
            grouped.setdefault(recipient, []).append(card)
        for recipient, cards in grouped.items():
            group = tuple(cards)
            self._require_live_participants(ctx, tuple((card, recipient) for card in group))
            _require_private_cards(
                ctx,
                actor=self.actor,
                cards=group,
                invocation_id=_current_skill_invocation(ctx),
            )
            destination = ZoneRef(ZoneKind.HAND, recipient)
            moves = engine.apply_card_move(
                group,
                destination,
                reason=self.reason,
                placement="append",
            )
            session.release_private_cards(group)
            await engine.dispatch_card_move(
                moves,
                destination,
                reason=self.reason,
                actor=self.actor,
                source_skill=self._effective_skill(ctx),
            )
        return tuple(card for card, _ in self.assignments)


def _validate_selected_discard(
    ctx: RuleContext, actor: PlayerId, cards: tuple[CardId, ...]
) -> tuple[ZoneKind, ...]:
    state = ctx._engine.state
    if actor not in state.players or not state.players[actor].alive:
        msg = f"cannot discard selected cards for unavailable player {actor!r}"
        raise RuleViolation(msg)
    if not cards or len(set(cards)) != len(cards):
        msg = "selected discard needs a non-empty tuple of distinct cards"
        raise RuleViolation(msg)
    origins: list[ZoneKind] = []
    for card in cards:
        zone = state.locations.get(card)
        if (
            not isinstance(zone, ZoneRef)
            or zone.owner != actor
            or zone.kind not in {ZoneKind.HAND, ZoneKind.EQUIPMENT}
        ):
            msg = f"selected card {card} is not in the actor's hand or equipment zone"
            raise RuleViolation(msg)
        origins.append(zone.kind)
    return tuple(origins)


@dataclass(frozen=True, slots=True)
class DiscardSelectedCards(Action[tuple[CardId, ...]]):
    """Discard already chosen cards from their actor's hand or equipment zone.

    This is the cost/action half of a pre-committed selection; it never asks a
    second question. Legality is rechecked when available or executed.
    """

    actor: PlayerId
    cards: tuple[CardId, ...]
    reason: str
    source_skill: SkillId | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("DiscardSelectedCards needs a non-empty visible reason")

    def _effective_skill(self, ctx: RuleContext | None) -> SkillId | None:
        if self.source_skill is not None:
            return self.source_skill
        return None if ctx is None else ctx._bound_source_skill()

    def _is_available(self, ctx: RuleContext) -> None:
        _validate_selected_discard(ctx, self.actor, self.cards)

    def describe(self, ctx: RuleContext | None = None) -> ActionView:
        skill = self._effective_skill(ctx)
        return ActionView(
            "discard_cards",
            (
                ("player", int(self.actor)),
                ("zone", "selected_owned"),
                ("count", len(self.cards)),
                ("source_skill", None if skill is None else str(skill)),
            ),
        )

    async def _execute(self, ctx: RuleContext) -> tuple[CardId, ...]:
        _validate_selected_discard(ctx, self.actor, self.cards)
        await ctx._engine.move_cards(
            self.cards,
            ZoneRef(ZoneKind.DISCARD),
            reason=self.reason,
            actor=self.actor,
            source_skill=self._effective_skill(ctx),
            placement="append",
        )
        return self.cards


def _retarget_use(ctx: RuleContext, card_use: CardUseId) -> Any:
    if isinstance(card_use, bool) or not isinstance(card_use, int) or card_use <= 0:
        msg = f"invalid card-use id for target transfer {card_use!r}"
        raise RuleViolation(msg)
    try:
        use = ctx._card_uses_ledger().use(card_use)
    except ValueError as error:
        raise RuleViolation(str(error)) from None
    from .cardplay import CardOperation

    if use.logical.operation is not CardOperation.USE:
        msg = "only a card use with player targets can transfer a target"
        raise RuleViolation(msg)
    return use


def _check_retarget_replacement(
    ctx: RuleContext,
    use: Any,
    *,
    actor: PlayerId,
    replacement: PlayerId,
    within_attack_range: bool,
) -> None:
    state = ctx._engine.state
    for label, player_id in (("actor", actor), ("replacement target", replacement)):
        member = state.players.get(player_id)
        if member is None or not member.alive or member.health <= 0:
            msg = f"target transfer {label} must be a living player with positive health"
            raise RuleViolation(msg)
    if replacement == actor:
        msg = "a target transfer must name a different replacement target"
        raise RuleViolation(msg)
    if use.logical.name in {"杀", "火杀", "雷杀"} and replacement == use.user:
        msg = "a Slash target transfer cannot designate the Slash user"
        raise RuleViolation(msg)
    if within_attack_range and not ctx.in_attack_range(actor, replacement):
        msg = "replacement target is outside the target transfer actor's attack range"
        raise RuleViolation(msg)
    from .targetquery import TargetPurpose, build_target_query

    try:
        query = build_target_query(
            state,
            source=use.user,
            target=replacement,
            name=use.logical.name,
            operation=use.logical.operation,
            purpose=TargetPurpose.CARD_USE,
            card_use=use.id,
            source_skill=use.logical.source_skill,
            generated_by=use.logical.generated_by,
        )
    except (TypeError, ValueError) as error:
        raise RuleViolation(str(error)) from error
    result = ctx.queries.can_target(query)
    if result.allowed:
        return
    denial = next(
        (
            contribution
            for contribution in result.contributions
            if contribution.op.value == "forbid"
        ),
        result.last_contribution,
    )
    reason = "" if denial is None else f": {denial.reason}"
    msg = f"replacement target {replacement!r} is not a legal target of this card use{reason}"
    raise RuleViolation(msg)


def legal_retarget_candidates(
    ctx: RuleContext,
    actor: PlayerId,
    card_use: CardUseId,
    *,
    within_attack_range: bool = False,
) -> tuple[PlayerId, ...]:
    """Pure candidate query for replacing one target of an active card use."""

    use = _retarget_use(ctx, card_use)
    state = ctx._engine.state
    member = state.players.get(actor)
    if member is None or not member.alive or member.health <= 0:
        return ()
    result: list[PlayerId] = []
    for candidate in ctx.queries.turn_order():
        if candidate == actor:
            continue
        try:
            _check_retarget_replacement(
                ctx,
                use,
                actor=actor,
                replacement=candidate,
                within_attack_range=within_attack_range,
            )
        except RuleViolation:
            continue
        result.append(candidate)
    return tuple(result)


def _check_discard_cost(state: Any, actor: PlayerId, card: CardId) -> None:
    owned = set(state.hand(actor)) | set(state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, actor)))
    if card not in owned:
        msg = "target transfer discard cost is no longer held in the actor's hand or equipment"
        raise RuleViolation(msg)


def _transfer_window(ctx: RuleContext, use: Any, actor: PlayerId) -> Any:
    from .patterns import CARD_TARGET_BECOMING_EVENT

    ledger = ctx._card_uses_ledger()
    window = ledger.active_target_window(use.id)
    if window.phase != "becoming" or window.entry.target != actor:
        msg = "target transfer is only available while the actor is becoming this card's target"
        raise RuleViolation(msg)
    if window.entry not in ledger.target_entries(use.id):
        msg = "target transfer entry is no longer in the live target list"
        raise RuleViolation(msg)
    event = ctx._engine.current_event
    payload = None if event is None else getattr(event, "payload", None)
    if (
        event is None
        or event.timing != CARD_TARGET_BECOMING_EVENT
        or not isinstance(payload, dict)
        or payload.get("card_use") != int(use.id)
        or payload.get("target") != int(actor)
        or payload.get("target_entry") != window.entry.id
    ):
        msg = "target transfer requires the matching open target-becoming window"
        raise RuleViolation(msg)
    return window


@dataclass(frozen=True, slots=True)
class TransferCardTarget(Action[None]):
    """Replace the currently becoming target entry, optionally paying a card cost.

    The actor must be the target entry in an open ``card.target_becoming``
    window. A non-``None`` ``discard`` must be in the actor's hand/equipment
    before execution. The original entry is removed and a fresh entry identity
    for ``replacement`` is inserted and stably reordered by the current turn
    order. Target legality is re-evaluated through the shared ``TargetQuery``;
    ``within_attack_range`` additionally requires the replacement to lie in
    the actor's attack range.
    """

    actor: PlayerId
    card_use: CardUseId
    replacement: PlayerId
    discard: CardId | None = None
    within_attack_range: bool = False
    reason: str = "转移用牌目标"
    source_skill: SkillId | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("transfer_card_target needs a non-empty reason")
        if not isinstance(self.within_attack_range, bool):
            raise ValueError("transfer_card_target within_attack_range must be a bool")

    def _effective_skill(self, ctx: RuleContext | None) -> SkillId | None:
        if self.source_skill is not None:
            return self.source_skill
        return None if ctx is None else ctx._bound_source_skill()

    def _validate(self, ctx: RuleContext, *, require_window: bool) -> Any:
        from .skill import SkillContext

        if not isinstance(ctx, SkillContext):
            msg = "target transfer requires an active skill invocation"
            raise RuleViolation(msg)
        ctx._ensure_open()
        use = _retarget_use(ctx, self.card_use)
        window = _transfer_window(ctx, use, self.actor) if require_window else None
        _check_retarget_replacement(
            ctx,
            use,
            actor=self.actor,
            replacement=self.replacement,
            within_attack_range=self.within_attack_range,
        )
        if self.discard is not None:
            _check_discard_cost(ctx._engine.state, self.actor, self.discard)
        return use, window

    def _is_available(self, ctx: RuleContext) -> None:
        self._validate(ctx, require_window=True)

    def describe(self, ctx: RuleContext | None = None) -> ActionView:
        skill = self._effective_skill(ctx)
        return ActionView(
            "transfer_card_target",
            (
                ("actor", int(self.actor)),
                ("card_use", int(self.card_use)),
                ("replacement", int(self.replacement)),
                ("source_skill", None if skill is None else str(skill)),
            ),
        )

    async def _execute(self, ctx: RuleContext) -> None:
        from .patterns import CARD_TARGET_TRANSFERRED_EVENT

        use, window = self._validate(ctx, require_window=True)
        skill = self._effective_skill(ctx)
        if self.discard is not None:
            await ctx._engine.move_cards(
                (self.discard,),
                ZoneRef(ZoneKind.DISCARD),
                reason=self.reason,
                actor=self.actor,
                source_skill=skill,
                placement="append",
            )
            # A discard can trigger nested effects. Reconfirm the still-live
            # window and target eligibility before changing the target list.
            if ctx._card_uses_ledger().active_target_window(use.id) != window:
                msg = "target transfer window changed during cost settlement"
                raise RuleViolation(msg)
            _check_retarget_replacement(
                ctx,
                use,
                actor=self.actor,
                replacement=self.replacement,
                within_attack_range=False,
            )
        order = ctx.queries.turn_order()
        new_entry = ctx._card_uses_ledger().replace_target(
            use,
            window.entry.id,
            self.replacement,
            order=order,
        )
        await ctx._engine.dispatch(
            CARD_TARGET_TRANSFERRED_EVENT,
            actor=self.actor,
            targets=(self.replacement,),
            source_skill=skill,
            summary=self.reason,
            payload={
                "card_use": int(use.id),
                "from_target": int(window.entry.target),
                "to_target": int(self.replacement),
                "from_entry": int(window.entry.id),
                "to_entry": int(new_entry.id),
                "discard": None if self.discard is None else int(self.discard),
                "order": [
                    int(target) for target in ctx._card_uses_ledger().current_targets(use.id)
                ],
            },
        )


@dataclass(frozen=True, slots=True)
class ActionOption[T]:
    """One labelled offer; an Action is bound to the offering scope when chosen."""

    label: str
    action: Action[T] | BoundAction[T]
    detail: str = ""


def option[T](
    label: str, action: Action[T] | BoundAction[T], *, detail: str = ""
) -> ActionOption[T]:
    if not label.strip():
        msg = "an action option needs a non-empty player-visible label"
        raise ValueError(msg)
    if not isinstance(action, (Action, BoundAction)):
        msg = "option() requires a domain Action"
        raise TypeError(msg)
    return ActionOption(label, action, detail)


__all__ = [
    "Action",
    "ActionOption",
    "ActionRequest",
    "BoundAction",
    "ChangeMaxHealth",
    "DealDamage",
    "DiscardHandCards",
    "DiscardProcessingCard",
    "DiscardSelectedCards",
    "DrawCards",
    "GiveViewedCards",
    "Judge",
    "LoseHealth",
    "ObtainHandCard",
    "PlaceViewedCards",
    "RecoverHealth",
    "ReplaceJudgmentCard",
    "RevealHandCard",
    "SkipCurrentPhase",
    "TransferCardTarget",
    "ViewDeckTop",
    "legal_retarget_candidates",
    "option",
    "validate_discard_request",
]
