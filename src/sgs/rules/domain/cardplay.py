"""Atomic commitment of physical or converted logical cards.

This module is the first shared kernel operation for formal card play. It
records what a player committed as a logical card and which physical materials
it consumes; it does not decide any card's targeting, effect, resolution,
counter limit or final discard. Those belong to the standard-military rule
pack built on top of this primitive.

The existing author provider spells its use argument ``"play"`` for what this
module calls a committed *use* (使用), and ``"respond"`` for what it calls a
committed *play* (打出). That bridge is explicit below; provider results are
never trusted without revalidating the material zones and declared attribution.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sgs.contracts.action import ActionView
from sgs.contracts.ids import (
    CardEffectId,
    CardId,
    CardUseId,
    EventId,
    InvocationId,
    PlayerId,
    SkillId,
)
from sgs.engine.state import CardMove, ZoneKind, ZoneRef

from .actions import Action
from .cards import CardColor, CardFace
from .errors import RuleViolation
from .responsequery import ResponsePurpose

if TYPE_CHECKING:
    from .context import RuleContext

CARD_COMMITTED_EVENT = "card_committed"


class CardOperation(StrEnum):
    """How the logical card is committed.

    ``USE`` corresponds to 使用; ``PLAY`` corresponds to 打出. These are rule
    input meanings, not a statement that both have identical settlement.
    """

    USE = "use"
    PLAY = "play"


# Translate formal operations to the legacy strings accepted by view-as
# providers. Only providers for the same operation may authorize a conversion.
_PROVIDER_ARGUMENT = {
    CardOperation.USE: "play",
    CardOperation.PLAY: "respond",
}
_OWNED_MATERIAL_ZONES = frozenset({ZoneKind.HAND, ZoneKind.EQUIPMENT})
_UNISSUED_COMMIT_AUTHORIZATION = object()
_TRUSTED_COMMIT_HOOK_TOKEN = object()


class ViewAsOrigin(StrEnum):
    """Why a view-as provider is being consulted.

    ``PROACTIVE`` is an ordinary play-phase proposal or legacy inspection.
    ``REQUESTED`` is a consuming effect asking for a formal USE.
    ``FORCED`` is a consuming effect that explicitly overrides the user's own
    play-phase requirement (for example 借刀杀人 requiring a Slash).
    ``RESPONSE`` is a formal PLAY/response request.
    """

    PROACTIVE = "proactive"
    REQUESTED = "requested"
    FORCED = "forced"
    RESPONSE = "response"


@dataclass(frozen=True, slots=True)
class ViewAsContext:
    """Immutable read-only context for one view-as offer/revalidation.

    Providers may inspect it through ``BoundPlayer.view_as_context``. It never
    grants execution authority: the consuming rule still validates and commits
    the request through the unified domain path.
    """

    operation: CardOperation
    origin: ViewAsOrigin = ViewAsOrigin.PROACTIVE
    purpose: ResponsePurpose = ResponsePurpose.OTHER
    source_card: CardId | None = None
    source_use: CardUseId | None = None
    source_effect: CardEffectId | None = None
    beneficiary: PlayerId | None = None
    use_target: PlayerId | None = None
    _storage: tuple[PlayerId, tuple[CardId, ...]] | None = field(
        default=None, kw_only=True, repr=False, compare=False
    )

    def storage_for(self, player: PlayerId) -> tuple[CardId, ...]:
        """Supplemental candidates, scoped to this one live query and holder."""
        return () if self._storage is None or self._storage[0] != player else self._storage[1]

    def __post_init__(self) -> None:
        if not isinstance(self.operation, CardOperation):
            msg = f"unknown view-as operation {self.operation!r}"
            raise ValueError(msg)
        if not isinstance(self.origin, ViewAsOrigin):
            msg = f"unknown view-as origin {self.origin!r}"
            raise ValueError(msg)
        if not isinstance(self.purpose, ResponsePurpose):
            msg = f"unknown view-as purpose {self.purpose!r}"
            raise ValueError(msg)
        for label, value in (
            ("source card", self.source_card),
            ("source use", self.source_use),
            ("source effect", self.source_effect),
            ("beneficiary", self.beneficiary),
            ("use target", self.use_target),
        ):
            if value is not None and (
                isinstance(value, bool) or not isinstance(value, int) or value <= 0
            ):
                msg = f"view-as {label} must be a positive integer or None"
                raise ValueError(msg)

    @classmethod
    def proactive(cls, operation: CardOperation = CardOperation.USE) -> ViewAsContext:
        return cls(operation=operation, origin=ViewAsOrigin.PROACTIVE)

    @property
    def requested(self) -> bool:
        """Whether a consuming rule requested this card rather than ordinary play."""

        return self.origin is not ViewAsOrigin.PROACTIVE

    @property
    def forced(self) -> bool:
        """Whether the consumer explicitly overrides ordinary play-phase timing."""

        return self.origin is ViewAsOrigin.FORCED


def virtual_card_offers(
    source: Any,
    state: Any,
    player: PlayerId,
    use: str,
    *,
    view_as: ViewAsContext | None = None,
    context: RuleContext | None = None,
) -> tuple[Any, ...]:
    """Query a trigger source's view-as offers with optional typed context.

    Production rule books implement ``virtual_cards_with_context``. Test and
    fixture sources that implement only the original three-argument method are
    still inspected with their legacy semantics.
    """

    contextual = getattr(source, "virtual_cards_with_context", None)
    if view_as is not None and callable(contextual):
        if context is not None and (
            context._engine.state is not state or context._engine.triggers is not source
        ):
            raise RuleViolation("view-as query has another runtime's material scope")
        stored = () if context is None else context.storage_materials(player)
        # Never trust a retained query or a caller-supplied pool. Rebind even
        # when the holder no longer has any authorization.
        if stored or view_as._storage is not None:
            view_as = replace(view_as, _storage=(player, stored) if stored else None)
        offers = tuple(contextual(state, player, use, view_as))
    else:
        legacy = getattr(source, "virtual_cards", None)
        if not callable(legacy):
            msg = "selected trigger source cannot validate converted card offers"
            raise RuleViolation(msg)
        stored = ()
        offers = tuple(legacy(state, player, use))
    if state.containers:
        # One observed tuple cannot establish declared cardinality. Even
        # a legacy source returning an annotated card has no storage scope.
        for offer in offers:
            materials = getattr(offer, "materials", ())
            if not isinstance(materials, tuple):
                continue  # malformed shape is rejected by the consumer
            for card in materials:
                if isinstance(card, int) and card in state.containers:
                    count = getattr(offer, "material_count", None)
                    if card not in stored or type(count) is not int or count != len(materials):
                        raise RuleViolation("stored conversion requires a live fixed-size offer")
    return offers


class TrustedCommitHook:
    """Rule-pack-owned synchronous commit hook with explicit kernel permission."""

    __slots__ = ("_callback",)

    def __init__(self, callback: Callable[[], None], *, _token: object) -> None:
        if _token is not _TRUSTED_COMMIT_HOOK_TOKEN:
            msg = "trusted commit hooks are internal to the selected rule pack"
            raise TypeError(msg)
        if not callable(callback):
            msg = "trusted commit hook callback must be callable"
            raise TypeError(msg)
        self._callback = callback

    def __call__(self) -> None:
        self._callback()


def _trusted_commit_hook(callback: Callable[[], None]) -> TrustedCommitHook:
    """Internal factory for trusted rule-pack commit bookkeeping."""

    return TrustedCommitHook(callback, _token=_TRUSTED_COMMIT_HOOK_TOKEN)


@dataclass(frozen=True, slots=True)
class LogicalCard:
    """The effective card and exact materials committed for one operation.

    A physical commitment has exactly one material, no source skill/instance,
    and an effective name equal to that physical card's printed name. A
    converted commitment comes from one existing skill grant's view-as offer
    or one currently equipped physical card's trusted view-as offer; its
    materials can come from hand, equipment or authorized storage.
    ``effective_face`` records the converted card's rule-defined face. When it
    is absent, one material supplies suit/rank; multiple materials are red or
    black only when all materials share that colour and have no suit/rank;
    zero material has no colour, suit or rank. Material identities remain the
    payment and movement facts.
    A generated virtual card (for example 八卦阵's red-judgment virtual 闪)
    carries ``generated_by`` and no materials; it is a ``CardUse`` identity
    without a ``CommitCard`` commitment. The value contains no mutable game
    state and grants no further actions.
    """

    name: str
    operation: CardOperation
    materials: tuple[CardId, ...]
    source_skill: SkillId | None = None
    source_instance: int | None = None
    generated_by: str | None = None
    effective_face: CardFace | None = None
    source_equipment: CardId | None = None
    provided_by: PlayerId | None = None

    def __post_init__(self) -> None:
        if self.effective_face is not None and self.effective_face.name != self.name:
            raise ValueError("logical card face name must match the logical card name")
        if self.source_equipment is not None:
            if (
                isinstance(self.source_equipment, bool)
                or not isinstance(self.source_equipment, int)
                or self.source_equipment <= 0
            ):
                raise ValueError("logical card source_equipment must be a positive card id")
            if (
                self.source_skill is not None
                or self.source_instance is not None
                or self.generated_by is not None
            ):
                raise ValueError("logical card cannot combine equipment and other virtual sources")
        if self.provided_by is not None:
            if (
                isinstance(self.provided_by, bool)
                or not isinstance(self.provided_by, int)
                or self.provided_by <= 0
            ):
                raise ValueError("logical card provided_by must be a positive player id")
            if not self.materials:
                raise ValueError("a provided response card needs physical materials")

    @property
    def virtual(self) -> bool:
        return (
            self.source_skill is not None
            or self.source_equipment is not None
            or self.generated_by is not None
        )

    @property
    def face(self) -> CardFace:
        """Return this logical face, preserving unresolved attributes explicitly."""

        if self.effective_face is not None:
            return self.effective_face
        if not self.materials:
            return CardFace(self.name, suit=None, rank=None)
        return CardFace(self.name, suit_resolved=False, rank_resolved=False)


@dataclass(frozen=True, slots=True)
class CommittedCard:
    """Typed observation of one logical-card commitment already moved.

    ``moves`` are the actual atomic moves from the engine. ``event_id`` names
    the public ``card_committed`` fact. ``commit_hook_applied`` records whether
    this commitment ran its rule-supplied synchronous cost hook before event
    dispatch; material movement by itself never implies that rule costs ran.
    Triggers may subsequently change state
    while that fact is dispatched; the initial moves and logical identity stay
    as recorded. Resolution and final placement of the committed materials are
    deliberately outside this result. The private authorization token is only
    a session-issued instance identity for one-shot permission lookup; it is
    excluded from equality and is not part of the durable commitment record.
    """

    logical: LogicalCard
    moves: tuple[CardMove, ...]
    event_id: EventId
    commit_hook_applied: bool = False
    declared_target: PlayerId | None = field(default=None, kw_only=True)
    """Live target rules checked before this payment. Bound to the session authorization."""
    _authorization_token: object = field(
        default=_UNISSUED_COMMIT_AUTHORIZATION,
        repr=False,
        compare=False,
    )
    _assisted_invocation: InvocationId | None = field(
        default=None,
        repr=False,
        compare=False,
    )


def material_supplied_by(move: CardMove, operator: PlayerId) -> bool:
    """Verify origin after settlement, even if a container also left play.

    The live permission was checked by CommitCard before mutation. The
    movement record captures the previous holder while the card is still
    equipped, without attributing ownership of the warehouse to that player.
    """

    if move.from_zone.kind is ZoneKind.WAREHOUSE:
        return (
            move.from_zone.owner is None
            and move.from_container is not None
            and move.from_container_holder == operator
        )
    return move.from_zone.kind in _OWNED_MATERIAL_ZONES and move.from_zone.owner == operator


def _validate_material_owner(ctx: RuleContext, action: CommitCard) -> Any | None:
    engine = ctx._engine
    state = engine.state
    actor = state.players.get(action.player)
    if actor is None:
        msg = f"cannot commit a card for unknown player {action.player!r}"
        raise RuleViolation(msg)
    if not actor.alive:
        msg = f"dead player {action.player} cannot commit a card"
        raise RuleViolation(msg)

    if action.source_skill is None and action.source_equipment is None:
        if len(action.materials) != 1:
            msg = "a physical card commitment consumes exactly one material"
            raise RuleViolation(msg)
        material = action.materials[0]
        physical = state.cards.get(material)
        if physical is None:
            msg = f"unknown physical material {material!r}"
            raise RuleViolation(msg)
        if physical.name != action.name:
            msg = (
                f"physical card {material} is {physical.name!r}, "
                f"not declared logical card {action.name!r}"
            )
            raise RuleViolation(msg)
        if material not in ctx.use_or_play_cards(action.player):
            msg = "a physical card commitment requires the card in its player's hand or storage"
            raise RuleViolation(msg)
        return None

    if action.source_equipment is not None:
        if action.source_equipment not in state.cards or state.locations.get(
            action.source_equipment
        ) != ZoneRef(ZoneKind.EQUIPMENT, action.player):
            msg = (
                f"view-as source equipment {action.source_equipment} is not currently "
                f"equipped by player {action.player}"
            )
            raise RuleViolation(msg)
    else:
        assert action.source_skill is not None and action.source_instance is not None
        grant = state.grant_of(action.player, action.source_instance)
        if grant is None or grant.skill != action.source_skill:
            msg = (
                f"player {action.player} does not hold skill {action.source_skill} "
                f"as instance {action.source_instance}"
            )
            raise RuleViolation(msg)
    for material in action.materials:
        if material not in state.cards:
            msg = f"unknown physical material {material!r}"
            raise RuleViolation(msg)
        zone = state.locations.get(material)
        if zone is not None and zone.kind is ZoneKind.WAREHOUSE:
            if material not in ctx.storage_materials(action.player):
                raise RuleViolation(f"missing conversion access to stored material {material}")
            continue
        if zone is None or zone.owner != action.player or zone.kind not in _OWNED_MATERIAL_ZONES:
            msg = (
                f"material {material} for a converted card must be in player "
                f"{action.player}'s hand or equipment zone"
            )
            raise RuleViolation(msg)

    source = engine.triggers
    if not callable(getattr(source, "virtual_cards", None)) and not callable(
        getattr(source, "virtual_cards_with_context", None)
    ):
        msg = "selected trigger source cannot validate converted card offers"
        raise RuleViolation(msg)
    offer_operation = (
        action.operation if action._offer_operation is None else action._offer_operation
    )
    provider_argument = _PROVIDER_ARGUMENT[offer_operation]
    offered = virtual_card_offers(
        source,
        state,
        action.player,
        provider_argument,
        view_as=action._view_as_context,
        context=ctx,
    )
    accepted = next(
        (
            candidate
            for candidate in offered
            if getattr(candidate, "name", None) == action.name
            and getattr(candidate, "materials", None) == action.materials
            and getattr(candidate, "use", None) == provider_argument
            and getattr(candidate, "source_skill", None) == action.source_skill
            and getattr(candidate, "source_instance", None) == action.source_instance
            and getattr(candidate, "source_equipment", None) == action.source_equipment
        ),
        None,
    )
    if accepted is None:
        provider = (
            f"equipped card {action.source_equipment}"
            if action.source_equipment is not None
            else str(action.source_skill)
        )
        msg = (
            f"converted card {action.name!r} from materials {action.materials!r} "
            f"is not currently offered by {provider}"
        )
        raise RuleViolation(msg)
    effective_face = getattr(accepted, "effective_face", None)
    if effective_face is not None and (
        not isinstance(effective_face, CardFace) or effective_face.name != action.name
    ):
        raise RuleViolation("converted card offer has an invalid effective face")
    return accepted


@dataclass(frozen=True, slots=True)
class CommitCard(Action["CommittedCard"]):
    """Immutable intent to commit one physical or converted logical card.

    All structural checks happen at construction. Availability and execution
    re-read the live state, the skill grant and the provider's exact offer.
    A physical commitment consumes a hand card or an authorized stored card.
    Converted commitments use a live grant or equipment provider and its exact
    material selection. Storage requires an explicit fixed material count. A
    failed check does not move any material, write state or emit an event.

    ``on_commit`` is an optional synchronous commit-point observer. Ordinary
    callables run without kernel mutation authority; internal rule-pack
    bookkeeping hooks must be explicitly wrapped as :class:`TrustedCommitHook`
    by the domain package. Execution moves the materials, runs the hook, and
    only then dispatches ``cards_moved`` and ``card_committed``. The hook is
    not part of equality or description and is not serialized.
    """

    player: PlayerId
    name: str
    materials: tuple[CardId, ...]
    operation: CardOperation = CardOperation.USE
    source_skill: SkillId | None = None
    source_instance: int | None = None
    source_equipment: CardId | None = None
    reason: str = "commit logical card"
    on_commit: Callable[[], None] | None = field(default=None, compare=False, repr=False)
    _declared_target: PlayerId | None = field(default=None, kw_only=True, repr=False)
    _offer_operation: CardOperation | None = field(default=None, compare=False, repr=False)
    _view_as_context: ViewAsContext | None = field(default=None, compare=False, repr=False)

    def __post_init__(self) -> None:
        if isinstance(self.player, bool) or not isinstance(self.player, int):
            msg = f"invalid card-commit player {self.player!r}"
            raise ValueError(msg)
        if not isinstance(self.name, str) or not self.name or self.name != self.name.strip():
            msg = f"invalid logical card name {self.name!r}"
            raise ValueError(msg)
        if not isinstance(self.operation, CardOperation):
            msg = f"unknown card operation {self.operation!r}"
            raise ValueError(msg)
        if not isinstance(self.materials, tuple) or not self.materials:
            msg = "a logical card needs a non-empty tuple of physical materials"
            raise ValueError(msg)
        if any(isinstance(card, bool) or not isinstance(card, int) for card in self.materials):
            msg = "logical card materials must be integer card identifiers"
            raise ValueError(msg)
        if len(set(self.materials)) != len(self.materials):
            msg = "a logical card cannot consume the same material twice"
            raise ValueError(msg)
        if (self.source_skill is None) != (self.source_instance is None):
            msg = "converted card needs both source_skill and source_instance"
            raise ValueError(msg)
        if self.source_equipment is not None:
            if (
                isinstance(self.source_equipment, bool)
                or not isinstance(self.source_equipment, int)
                or self.source_equipment <= 0
            ):
                msg = f"invalid source equipment {self.source_equipment!r}"
                raise ValueError(msg)
            if self.source_skill is not None or self.source_instance is not None:
                msg = "a converted card cannot combine skill and equipment sources"
                raise ValueError(msg)
        if self.source_skill is not None and (
            not isinstance(self.source_skill, str) or not self.source_skill.strip()
        ):
            msg = f"invalid source skill {self.source_skill!r}"
            raise ValueError(msg)
        if self.source_instance is not None and (
            isinstance(self.source_instance, bool)
            or not isinstance(self.source_instance, int)
            or self.source_instance < 0
        ):
            msg = f"invalid source instance {self.source_instance!r}"
            raise ValueError(msg)
        if not isinstance(self.reason, str) or not self.reason.strip():
            msg = "CommitCard needs a non-empty reason"
            raise ValueError(msg)
        if self.on_commit is not None and not callable(self.on_commit):
            msg = "CommitCard on_commit must be callable or None"
            raise ValueError(msg)
        if self._view_as_context is not None and not isinstance(
            self._view_as_context, ViewAsContext
        ):
            msg = "CommitCard view-as context must be a ViewAsContext or None"
            raise ValueError(msg)
        if self._declared_target is not None and (
            type(self._declared_target) is not int
            or self._declared_target <= 0
            or self.operation is not CardOperation.USE
        ):
            raise ValueError("a declared target requires a USE and a positive player id")
        if self._offer_operation is not None and not isinstance(
            self._offer_operation, CardOperation
        ):
            msg = "CommitCard offer operation must be a CardOperation or None"
            raise ValueError(msg)

    def preview(self, ctx: RuleContext) -> LogicalCard:
        """Purely revalidate and return the logical face this offer currently means."""

        if self._declared_target is not None and not ctx.can_target(
            self.player, self._declared_target, self.name, source_skill=self.source_skill
        ):
            raise RuleViolation("declared target is no longer legal before commitment")
        offer = _validate_material_owner(ctx, self)
        offered_face = None if offer is None else getattr(offer, "effective_face", None)
        state = ctx._engine.state
        effective_face = offered_face
        if effective_face is None:
            materials = tuple(state.cards[card] for card in self.materials)
            if len(materials) == 1:
                material = materials[0]
                effective_face = CardFace(self.name, material.suit, material.rank)
            elif len(materials) > 1:
                colors = {
                    CardColor.RED if material.suit in {"heart", "diamond"} else CardColor.BLACK
                    for material in materials
                }
                effective_face = CardFace(
                    self.name,
                    suit=None,
                    rank=None,
                    color=next(iter(colors)) if len(colors) == 1 else None,
                )
            else:
                effective_face = CardFace(self.name, suit=None, rank=None)
        return LogicalCard(
            name=self.name,
            operation=self.operation,
            materials=self.materials,
            source_skill=self.source_skill,
            source_instance=self.source_instance,
            effective_face=effective_face,
            source_equipment=self.source_equipment,
        )

    def _is_available(self, ctx: RuleContext) -> None:
        self.preview(ctx)

    def describe(self, ctx: RuleContext | None = None) -> ActionView:
        del ctx
        # Material identities may come from a hidden hand; publish only the
        # logical declaration and its extent.
        parameters: list[tuple[str, Any]] = [
            ("player", int(self.player)),
            ("name", self.name),
            ("operation", self.operation.value),
            ("material_count", len(self.materials)),
            ("virtual", self.source_skill is not None or self.source_equipment is not None),
            ("source_skill", None if self.source_skill is None else str(self.source_skill)),
            (
                "source_instance",
                None if self.source_instance is None else self.source_instance,
            ),
        ]
        if self.source_equipment is not None:
            parameters.append(("source_equipment", int(self.source_equipment)))
        return ActionView("commit_card", tuple(parameters))

    async def _execute(self, ctx: RuleContext) -> CommittedCard:
        logical = self.preview(ctx)
        declared = self._declared_target
        engine = ctx._engine
        destination = ZoneRef(ZoneKind.PROCESSING)
        moves = engine.apply_card_move(
            self.materials, destination, reason=self.reason, placement="append"
        )
        if self.on_commit is not None:
            if isinstance(self.on_commit, TrustedCommitHook):
                self.on_commit()
            else:
                with engine._authority.untrusted_guard():
                    self.on_commit()
        await engine.dispatch_card_move(
            moves,
            destination,
            reason=self.reason,
            actor=self.player,
            source_skill=self.source_skill,
        )
        payload: dict[str, Any] = {
            "player": int(self.player),
            "name": logical.name,
            "operation": logical.operation.value,
            "materials": [int(card) for card in logical.materials],
            "virtual": logical.virtual,
            "source_instance": logical.source_instance,
        }
        if declared is not None:
            payload["declared_target"] = int(declared)
        if logical.source_equipment is not None:
            payload["source_equipment"] = int(logical.source_equipment)
        event = await engine.dispatch(
            CARD_COMMITTED_EVENT,
            actor=self.player,
            targets=(self.player,),
            source_card=self.materials[0] if not logical.virtual else None,
            source_skill=self.source_skill,
            summary=self.reason,
            payload=payload,
        )
        return CommittedCard(
            logical=logical,
            moves=moves,
            event_id=event.id,
            declared_target=declared,
            commit_hook_applied=self.on_commit is not None,
        )


@dataclass(frozen=True, slots=True)
class CommitAssistedCard(Action["CommittedCard"]):
    """Commit one response card physically provided by another player.

    The action is valid only inside the owner's active committed
    ``assist_skill``/``assist_instance`` invocation whose declared
    response-assistance predicate accepts ``provider`` for ``request``. The
    provider's hand/equipment ownership, conversion grant or equipped source,
    and exact live offer are revalidated through :class:`CommitCard`; the
    resulting logical-card user is ``user`` while every material move and
    state change remains attributed to ``provider``.
    """

    user: PlayerId
    provider: PlayerId
    assist_skill: SkillId
    assist_instance: int
    assist_spec_index: int
    request: Any
    name: str
    materials: tuple[CardId, ...]
    operation: CardOperation
    source_skill: SkillId | None = None
    source_instance: int | None = None
    source_equipment: CardId | None = None
    reason: str = "另一名角色提供响应牌"
    offer_operation: CardOperation | None = None
    _view_as_context: ViewAsContext | None = field(default=None, compare=False, repr=False)

    def __post_init__(self) -> None:
        from .cardrequest import CardRequest

        if not isinstance(self.request, CardRequest):
            raise ValueError("CommitAssistedCard needs its originating CardRequest")
        for label, value in (
            ("user", self.user),
            ("provider", self.provider),
            ("assist_instance", self.assist_instance),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
                raise ValueError(f"CommitAssistedCard {label} must be a positive integer")
        if self.user == self.provider:
            raise ValueError("response assistance must come from another player")
        if self.request.player != self.user:
            raise ValueError("response assistance request must belong to the card user")
        if (
            isinstance(self.assist_spec_index, bool)
            or not isinstance(self.assist_spec_index, int)
            or self.assist_spec_index < 0
        ):
            raise ValueError("CommitAssistedCard assist_spec_index must be non-negative")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("CommitAssistedCard needs a non-empty logical card name")
        if self.name not in self.request.names:
            raise ValueError("provided card is not one of the requested response names")
        if (
            not isinstance(self.operation, CardOperation)
            or self.operation is not self.request.operation
        ):
            raise ValueError("provided response card must use the requested operation")
        if not isinstance(self.materials, tuple) or not self.materials:
            raise ValueError("provided response card needs physical materials")
        if len(set(self.materials)) != len(self.materials):
            raise ValueError("provided response card cannot consume a material twice")
        if (self.source_skill is None) != (self.source_instance is None):
            raise ValueError("provided converted card needs both source_skill and source_instance")
        if not isinstance(self.assist_skill, str) or not self.assist_skill.strip():
            raise ValueError("CommitAssistedCard needs a non-empty assist_skill")
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("CommitAssistedCard needs a non-empty reason")
        if self.offer_operation is not None and not isinstance(self.offer_operation, CardOperation):
            raise ValueError("CommitAssistedCard offer_operation must be a CardOperation or None")
        effective_offer_operation = (
            self.operation if self.offer_operation is None else self.offer_operation
        )
        if self._view_as_context is not None and (
            not isinstance(self._view_as_context, ViewAsContext)
            or self._view_as_context.operation is not effective_offer_operation
        ):
            raise ValueError("assisted commit view-as context must match its operation")

    def _validated_logical(self, ctx: RuleContext) -> LogicalCard:
        state = ctx._engine.state
        scope = ctx._engine.current_invocation
        if scope is None or (
            scope.owner,
            scope.skill,
            scope.instance,
        ) != (self.user, self.assist_skill, self.assist_instance):
            msg = "assisted response commit requires the owner's active assistance invocation"
            raise RuleViolation(msg)
        user = state.players.get(self.user)
        provider = state.players.get(self.provider)
        if user is None or not user.alive:
            msg = "assisted response user is no longer living"
            raise RuleViolation(msg)
        if provider is None or not provider.alive:
            msg = "assisted response provider is no longer living"
            raise RuleViolation(msg)
        triggers = ctx._engine.triggers
        lookup = getattr(triggers, "definition", None)
        if not callable(lookup):
            msg = "selected rule source cannot validate response assistance"
            raise RuleViolation(msg)
        try:
            definition = lookup(self.assist_skill)
            grant = state.grant_of(self.user, self.assist_instance)
            specs = definition.response_assists
            spec = specs[self.assist_spec_index]
        except (AttributeError, IndexError, TypeError, ValueError) as error:
            msg = "response-assistance capability is not registered for this grant"
            raise RuleViolation(msg) from error
        if grant is None or grant.skill != self.assist_skill:
            msg = "response-assistance grant is no longer active"
            raise RuleViolation(msg)
        allowed_names = frozenset(spec.names & self.request.names)
        if self.operation not in spec.operations or self.name not in allowed_names:
            msg = "response-assistance capability does not accept this card or operation"
            raise RuleViolation(msg)
        expected_offer_operation = (
            self.request.operation if spec.provider_operation is None else spec.provider_operation
        )
        effective_offer_operation = (
            self.operation if self.offer_operation is None else self.offer_operation
        )
        if effective_offer_operation is not expected_offer_operation:
            msg = "response-assistance provider operation does not match its declaration"
            raise RuleViolation(msg)
        from .cardrequest import response_permitted

        # Check both sides against the originating request. In particular a
        # permitted provider cannot override a prohibition on the recipient.
        provider_request = self.request.for_provider(
            self.provider, allowed_names, effective_offer_operation
        )
        if not self.request.allows_target(ctx, self.name, self.source_skill):
            raise RuleViolation("assisted target is no longer legal before commitment")
        if not response_permitted(ctx, self.request) or not response_permitted(
            ctx, provider_request
        ):
            raise RuleViolation("assisted response is not permitted for the user or provider")
        helper_request = replace(self.request, names=allowed_names, allow_assistance=False)
        if not spec.when(
            state,
            self.user,
            self.assist_instance,
            self.provider,
            helper_request,
        ):
            msg = "response-assistance condition does not accept this provider"
            raise RuleViolation(msg)
        try:
            physical = CommitCard(
                player=self.provider,
                name=self.name,
                materials=self.materials,
                operation=self.operation,
                source_skill=self.source_skill,
                source_instance=self.source_instance,
                source_equipment=self.source_equipment,
                reason=self.reason,
                _offer_operation=self.offer_operation,
                _view_as_context=self._view_as_context,
            )
            logical = physical.preview(ctx)
        except (RuleViolation, ValueError) as error:
            raise RuleViolation(str(error)) from error
        return replace(logical, provided_by=self.provider)

    def _is_available(self, ctx: RuleContext) -> None:
        self._validated_logical(ctx)

    def describe(self, ctx: RuleContext | None = None) -> ActionView:
        del ctx
        return ActionView(
            "commit_assisted_card",
            (
                ("user", int(self.user)),
                ("provider", int(self.provider)),
                ("assist_skill", str(self.assist_skill)),
                ("name", self.name),
                ("operation", self.operation.value),
                ("material_count", len(self.materials)),
            ),
        )

    async def _execute(self, ctx: RuleContext) -> CommittedCard:
        logical = self._validated_logical(ctx)
        declared = self.request.use_target
        engine = ctx._engine
        destination = ZoneRef(ZoneKind.PROCESSING)
        moves = engine.apply_card_move(
            self.materials, destination, reason=self.reason, placement="append"
        )
        await engine.dispatch_card_move(
            moves,
            destination,
            reason=self.reason,
            actor=self.provider,
            source_skill=self.source_skill,
        )
        payload: dict[str, Any] = {
            "player": int(self.user),
            "provided_by": int(self.provider),
            "assisting_skill": str(self.assist_skill),
            "assisting_instance": self.assist_instance,
            "name": logical.name,
            "operation": logical.operation.value,
            "materials": [int(card) for card in logical.materials],
            "virtual": logical.virtual,
            "source_instance": logical.source_instance,
        }
        if declared is not None:
            payload["declared_target"] = int(declared)
        if logical.source_equipment is not None:
            payload["source_equipment"] = int(logical.source_equipment)
        event = await engine.dispatch(
            CARD_COMMITTED_EVENT,
            actor=self.user,
            targets=(self.user,),
            source_card=self.materials[0] if not logical.virtual else None,
            source_skill=self.source_skill,
            summary=self.reason,
            payload=payload,
        )
        return CommittedCard(
            logical=logical,
            moves=moves,
            event_id=event.id,
            declared_target=declared,
            commit_hook_applied=False,
            _assisted_invocation=(
                None if engine.current_invocation is None else engine.current_invocation.id
            ),
        )


__all__ = [
    "CARD_COMMITTED_EVENT",
    "CardOperation",
    "CommitAssistedCard",
    "CommitCard",
    "CommittedCard",
    "LogicalCard",
    "ViewAsContext",
    "ViewAsOrigin",
    "virtual_card_offers",
]
