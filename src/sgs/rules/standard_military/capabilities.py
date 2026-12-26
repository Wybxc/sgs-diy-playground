"""Equipment capability hooks and the production equipment-loss timing.

A validated departure captures active loss capabilities while the card is
still equipped. Storage disposal runs before ordinary loss listeners and
recovery runs afterwards. Both typed and generic movements use the same
declaration. Incoming damage, invalidation and equipment responses share the
equipment registry but run at their own rule windows.

This remains a narrow production capability slice, not a unified
skill/equipment grant model. Weapons, mounts and general skills are still
described by their existing profiles and rule modules.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from itertools import combinations
from types import MappingProxyType
from typing import ClassVar, Protocol

from sgs.contracts.ids import CardEffectId, CardId, PlayerId
from sgs.engine.effects import HealthOrigin
from sgs.engine.state import Card, CardMove, GameState, LossMark, ZoneKind, ZoneRef
from sgs.rules.domain import (
    SLASH_TARGET_EFFECT_SETTLED,
    CapabilityCategory,
    CardOperation,
    CardRequest,
    DisableCapabilities,
    LogicalCard,
    RecoveryOutcome,
    ResponseContribution,
    ResponseOffer,
    ResponseOutcome,
    ResponsePurpose,
    ResponseQuery,
    ResponseStatus,
    RuleContext,
    RuleEffect,
    RuleEffectUntil,
    RuleViolation,
    TargetContribution,
    TargetQuery,
    ViewAsContext,
    open_virtual_use,
    response_permitted,
)
from sgs.rules.domain.cards import CardFace, is_black, is_red
from sgs.rules.domain.damage import DamageNature
from sgs.rules.sdk.types import VirtualCard

from .armor import BaguaJudgment, equipped_bagua_card, equipped_production_armor
from .geometry import (
    EquipmentGeometryError,
    equipped_production_weapon,
    equipped_production_weapon_card,
)

BAGUA_REASON = "standard_military.armor/bagua"
SLASH_EVADED = "slash.evaded"
DAMAGE_PREVENTED = "damage.prevented"
DAMAGE_FINALIZED = "damage.finalized"
QINGGANG_END_TIMINGS = (
    SLASH_TARGET_EFFECT_SETTLED,
    SLASH_EVADED,
    DAMAGE_PREVENTED,
    DAMAGE_FINALIZED,
)


class EquipmentLossCapability(Protocol):
    """One behavior triggered when a physical equipment card leaves equipment."""

    mark: ClassVar[LossMark]

    @property
    def name(self) -> str: ...

    @property
    def category(self) -> CapabilityCategory: ...

    def schedules_loss(self, move: CardMove, *, alive: bool) -> bool: ...

    async def on_lost(
        self, ctx: RuleContext, owner: PlayerId, card: CardId
    ) -> RecoveryOutcome | None: ...


@dataclass(frozen=True, slots=True)
class EquipmentCapability:
    """Base equipment capability with neutral versions of every narrow hook."""

    name: str
    category: ClassVar[CapabilityCategory] = CapabilityCategory.ARMOR

    def invalidates_slash(
        self,
        state: GameState,
        owner: PlayerId,
        card: Card | CardFace,
        *,
        nature: DamageNature | None,
    ) -> bool:
        del state, owner, card, nature
        return False

    def invalidates_area_trick(self, state: GameState, owner: PlayerId, name: str) -> bool:
        del state, owner, name
        return False

    def incoming_damage_bonus(
        self, state: GameState, owner: PlayerId, *, nature: DamageNature
    ) -> int:
        del state, owner, nature
        return 0

    def incoming_damage_cap(self, state: GameState, owner: PlayerId) -> int | None:
        del state, owner
        return None

    def response_offers(self, ctx: RuleContext, request: CardRequest) -> tuple[ResponseOffer, ...]:
        del ctx, request
        return ()

    def response_contributions(
        self, state: GameState, owner: PlayerId, query: ResponseQuery
    ) -> tuple[ResponseContribution, ...]:
        del state, owner, query
        return ()

    def target_contributions(
        self, state: GameState, owner: PlayerId, query: TargetQuery
    ) -> tuple[TargetContribution, ...]:
        del state, owner, query
        return ()

    async def on_lost(
        self, ctx: RuleContext, owner: PlayerId, card: CardId
    ) -> RecoveryOutcome | None:
        del ctx, owner, card
        return None


@dataclass(frozen=True, slots=True)
class RecoverOnLossCapability(EquipmentCapability):
    """Recover health for a wounded living owner after losing this equipment."""

    mark: ClassVar[LossMark] = LossMark("standard_military.equipment/白银狮子", "憩", 2)
    amount: int = 1

    def schedules_loss(self, move: CardMove, *, alive: bool) -> bool:
        return alive

    async def on_lost(
        self, ctx: RuleContext, owner: PlayerId, card: CardId
    ) -> RecoveryOutcome | None:
        state = ctx._engine.state
        player = state.players.get(owner)
        if player is None or not player.alive or player.health >= player.max_health:
            return None
        if self.amount <= 0:
            return None
        return await ctx.recover_health(
            owner,
            self.amount,
            reason=f"standard_military.capability/{self.name} lost",
            origin=HealthOrigin(equipment=card),
            actor=owner,
        )


@dataclass(frozen=True, slots=True)
class CappedRecoverOnLossCapability(RecoverOnLossCapability):
    """Silver-Lion style capability: damage cap plus recovery when lost."""

    max_damage: int = 1

    def incoming_damage_cap(self, state: GameState, owner: PlayerId) -> int | None:
        del state, owner
        return self.max_damage


@dataclass(slots=True)
class BaguaResponseOffer:
    """Attempt-response offer for one equipped 八卦阵.

    It implements the generic ``ResponseOffer`` protocol while keeping its
    rule-specific confirmation, judgment and virtual Evade ``CardUse``
    identity. A declined activation or black judgment returns
    ``ATTEMPT_FAILED`` so the caller's ordered pipeline can continue; each
    attempt stores any performed judgment on ``judgment``.
    """

    judgment: BaguaJudgment | None = None

    def available(self, ctx: RuleContext, request: CardRequest) -> bool:
        state = ctx._engine.state
        if (
            request.purpose is not ResponsePurpose.EVADE
            or "闪" not in request.names
            or request.operation is not CardOperation.PLAY
        ):
            return False
        return equipped_bagua_card(state, request.player) is not None and bool(
            state.cards_in(ZoneRef(ZoneKind.DECK)) or state.cards_in(ZoneRef(ZoneKind.DISCARD))
        )

    async def offer(self, ctx: RuleContext, request: CardRequest) -> ResponseOutcome:
        state = ctx._engine.state
        player = request.player
        armor_card = equipped_bagua_card(state, player)
        if armor_card is None:  # pragma: no cover - checked by available
            return ResponseOutcome(ResponseStatus.UNAVAILABLE)
        accepted = await ctx.confirm(
            player,
            "是否发动【八卦阵】进行判定？若判定结果为红色，视为打出一张【闪】。",
            reason=BAGUA_REASON,
            accept_label="发动八卦阵",
            decline_label="不发动",
        )
        if not accepted:
            return ResponseOutcome(ResponseStatus.ATTEMPT_FAILED)
        judged = await ctx.judge(player, reason="八卦阵")
        red = is_red(judged)
        # A judgment can finish after a nested death or a new prohibition.
        # The revealed colour is factual even when the response is now illegal.
        permitted = response_permitted(ctx, request)
        self.judgment = BaguaJudgment(player, armor_card, judged.id, red, red and permitted)
        if not permitted:
            return ResponseOutcome(ResponseStatus.UNAVAILABLE)
        if not red:
            return ResponseOutcome(ResponseStatus.ATTEMPT_FAILED)
        with open_virtual_use(
            ctx,
            LogicalCard(
                "闪",
                CardOperation.PLAY,
                (),
                generated_by="八卦阵",
            ),
            player,
        ) as virtual_use:
            pass
        return ResponseOutcome(ResponseStatus.GENERATED, virtual_use=virtual_use)


@dataclass(frozen=True, slots=True)
class BaguaCapability(EquipmentCapability):
    """八卦阵 contributes its attempt-style Evade response offer."""

    def response_offers(self, ctx: RuleContext, request: CardRequest) -> tuple[ResponseOffer, ...]:
        offer = BaguaResponseOffer()
        return (offer,) if offer.available(ctx, request) else ()


@dataclass(frozen=True, slots=True)
class RenwangShieldCapability(EquipmentCapability):
    """仁王盾 invalidates black physical Slash responses."""

    def invalidates_slash(
        self,
        state: GameState,
        owner: PlayerId,
        card: Card | CardFace,
        *,
        nature: DamageNature | None,
    ) -> bool:
        del state, owner, nature
        black = is_black(card)
        if black is None:
            raise RuleViolation("logical Slash color is unresolved for 仁王盾")
        return black


@dataclass(frozen=True, slots=True)
class VineArmorCapability(EquipmentCapability):
    """藤甲 invalidates normal Slash/area tricks and amplifies incoming fire."""

    def invalidates_slash(
        self,
        state: GameState,
        owner: PlayerId,
        card: Card | CardFace,
        *,
        nature: DamageNature | None,
    ) -> bool:
        del state, owner
        if card.name != "杀":
            return False
        return nature is None or nature is DamageNature.NORMAL

    def invalidates_area_trick(self, state: GameState, owner: PlayerId, name: str) -> bool:
        del state, owner
        return name in ("南蛮入侵", "万箭齐发")

    def incoming_damage_bonus(
        self, state: GameState, owner: PlayerId, *, nature: DamageNature
    ) -> int:
        del state, owner
        return 1 if nature is DamageNature.FIRE else 0


WOODEN_OX = "木牛流马"


@dataclass(frozen=True, slots=True)
class DiscardStorageOnLoss(EquipmentCapability):
    """A transfer or exchange preserves the contents. Death does not."""

    category: ClassVar[CapabilityCategory] = CapabilityCategory.TREASURE
    mark: ClassVar[LossMark] = LossMark("standard_military.equipment/木牛流马", "覆", 1)

    def schedules_loss(self, move: CardMove, *, alive: bool) -> bool:
        return not move.exchange and move.to_zone.kind is not ZoneKind.EQUIPMENT

    async def on_lost(self, ctx: RuleContext, owner: PlayerId, card: CardId) -> None:
        remaining = ctx._engine.state.stored_under(card)
        if remaining:
            await ctx._engine.move_cards(
                remaining,
                ZoneRef(ZoneKind.DISCARD),
                reason=f"standard_military.capability/{self.name} lost",
                actor=owner,
            )


EQUIPMENT_CAPABILITIES: Mapping[str, tuple[EquipmentCapability, ...]] = MappingProxyType(
    {
        "八卦阵": (BaguaCapability("八卦阵"),),
        "仁王盾": (RenwangShieldCapability("仁王盾"),),
        "藤甲": (VineArmorCapability("藤甲"),),
        "白银狮子": (CappedRecoverOnLossCapability("白银狮子", 1),),
        WOODEN_OX: (DiscardStorageOnLoss(WOODEN_OX),),
    }
)

EQUIPMENT_LOSS_CAPABILITIES: Mapping[str, tuple[EquipmentLossCapability, ...]] = MappingProxyType(
    {
        name: tuple(
            capability
            for capability in capabilities
            if isinstance(capability, (RecoverOnLossCapability, DiscardStorageOnLoss))
        )
        for name, capabilities in EQUIPMENT_CAPABILITIES.items()
        if any(
            isinstance(capability, (RecoverOnLossCapability, DiscardStorageOnLoss))
            for capability in capabilities
        )
    }
)


PUBLIC_LOSS_MARKS = frozenset(
    (capability.mark.namespace, capability.mark.name)
    for group in EQUIPMENT_LOSS_CAPABILITIES.values()
    for capability in group
)


def equipment_capabilities(name: str) -> tuple[EquipmentCapability, ...]:
    """Return every registered capability for one equipment name."""

    return EQUIPMENT_CAPABILITIES.get(name, ())


def equipment_loss_capabilities(name: str) -> tuple[EquipmentLossCapability, ...]:
    """Return loss-trigger capabilities registered for one equipment name."""

    return EQUIPMENT_LOSS_CAPABILITIES.get(name, ())


def equipment_view_as_offers(
    state: GameState,
    player: PlayerId,
    use: str,
    view_as: ViewAsContext | None = None,
) -> tuple[VirtualCard, ...]:
    """Return trusted equipped-weapon view-as offers for one owner and operation.

    The current production slice implements only 丈八蛇矛: its equipped owner
    may declare two distinct hand cards as a normal Slash when using or
    playing a Slash. This provider contributes material-selection offers only;
    the shared commit, response and use rules still own legality, limits,
    face resolution, material movement and lifecycle.
    """

    if use not in ("play", "respond"):
        return ()
    owner = state.players.get(player)
    if owner is None or not owner.alive or owner.health <= 0:
        return ()
    try:
        weapon = equipped_production_weapon(state, player)
        weapon_card = equipped_production_weapon_card(state, player)
    except EquipmentGeometryError:
        return ()
    if weapon is None or weapon_card is None or not weapon.two_hand_normal_slash:
        return ()
    hand = state.hand(player) + (() if view_as is None else view_as.storage_for(player))
    if len(hand) < 2:
        return ()
    return tuple(
        VirtualCard(
            name="杀",
            materials=materials,
            use=use,
            source_equipment=weapon_card,
            material_count=2,
        )
        for materials in combinations(hand, 2)
    )


def declare_equipment_loss(ctx: RuleContext, move: CardMove) -> tuple[LossMark, ...]:
    """Decide validity before losing the equipment grants, even at full health."""

    owner = move.from_zone.owner
    state = ctx._engine.state
    if owner is None or move.from_zone.kind is not ZoneKind.EQUIPMENT:
        return ()
    return tuple(
        capability.mark
        for capability in equipment_loss_capabilities(state.cards[move.card].name)
        if capability.schedules_loss(move, alive=state.players[owner].alive)
        and not ctx.capability_disabled(owner, capability.category)
    )


async def resolve_equipment_loss(
    ctx: RuleContext, moves: tuple[CardMove, ...], *, order: int = 2
) -> tuple[RecoveryOutcome, ...]:
    """Resolve only operations actually scheduled by these departures."""

    state = ctx._engine.state
    outcomes: list[RecoveryOutcome] = []
    for move in moves:
        owner = move.from_zone.owner
        if owner is None or not move.loss_marks:
            continue
        for capability in equipment_loss_capabilities(state.cards[move.card].name):
            if capability.mark.order != order or capability.mark not in move.loss_marks:
                continue
            outcome = await capability.on_lost(ctx, owner, move.card)
            if outcome is not None:
                outcomes.append(outcome)
    return tuple(outcomes)


def _equipped_armor_name(state: GameState, owner: PlayerId) -> str | None:
    armor = equipped_production_armor(state, owner)
    return None if armor is None else armor.name


def _enabled_equipment_capabilities(
    ctx: RuleContext, owner: PlayerId
) -> tuple[EquipmentCapability, ...]:
    state = ctx._engine.state
    armor_name = _equipped_armor_name(state, owner)
    if armor_name is None:
        return ()
    return tuple(
        capability
        for capability in equipment_capabilities(armor_name)
        if not ctx.capability_disabled(owner, capability.category)
    )


def resolve_slash_invalidation(
    ctx: RuleContext,
    owner: PlayerId,
    card: Card | CardFace,
    *,
    nature: DamageNature | None = None,
) -> str | None:
    """Return the enabled equipped capability invalidating this Slash, if any."""

    state = ctx._engine.state
    for capability in _enabled_equipment_capabilities(ctx, owner):
        if capability.invalidates_slash(state, owner, card, nature=nature):
            return capability.name
    return None


def resolve_area_trick_invalidation(ctx: RuleContext, owner: PlayerId, name: str) -> str | None:
    """Return the enabled equipped capability invalidating this area trick."""

    state = ctx._engine.state
    for capability in _enabled_equipment_capabilities(ctx, owner):
        if capability.invalidates_area_trick(state, owner, name):
            return capability.name
    return None


def resolve_incoming_damage_bonus(
    ctx: RuleContext, owner: PlayerId, *, nature: DamageNature
) -> int:
    """Return the summed enabled incoming-damage bonus for this target."""

    state = ctx._engine.state
    return sum(
        capability.incoming_damage_bonus(state, owner, nature=nature)
        for capability in _enabled_equipment_capabilities(ctx, owner)
    )


def resolve_incoming_damage_cap(ctx: RuleContext, owner: PlayerId) -> int | None:
    """Return the tightest enabled incoming-damage cap for this target."""

    state = ctx._engine.state
    caps = tuple(
        cap
        for capability in _enabled_equipment_capabilities(ctx, owner)
        if (cap := capability.incoming_damage_cap(state, owner)) is not None
    )
    return min(caps) if caps else None


def resolve_incoming_damage(
    ctx: RuleContext,
    owner: PlayerId,
    amount: int,
    *,
    nature: DamageNature,
) -> int:
    """Apply enabled equipped bonus and cap capabilities to incoming damage."""

    adjusted = amount + resolve_incoming_damage_bonus(ctx, owner, nature=nature)
    cap = resolve_incoming_damage_cap(ctx, owner)
    return adjusted if cap is None else min(adjusted, cap)


def equipment_response_offers(
    ctx: RuleContext,
    request: CardRequest,
) -> tuple[ResponseOffer, ...]:
    """Collect enabled response offers contributed by the player's armor."""

    offers: list[ResponseOffer] = []
    for capability in _enabled_equipment_capabilities(ctx, request.player):
        offers.extend(capability.response_offers(ctx, request))
    return tuple(offers)


def equipment_response_contributions(
    ctx: RuleContext, query: ResponseQuery
) -> tuple[ResponseContribution, ...]:
    """Collect enabled equipment-authored response permission contributions."""

    state = ctx._engine.state
    contributions: list[ResponseContribution] = []
    for player in sorted(state.players.values(), key=lambda item: item.seat):
        if not player.alive:
            continue
        for capability in _enabled_equipment_capabilities(ctx, player.id):
            contributions.extend(capability.response_contributions(state, player.id, query))
    return tuple(contributions)


def equipment_target_contributions(
    ctx: RuleContext, query: TargetQuery
) -> tuple[TargetContribution, ...]:
    """Collect enabled equipment-authored target-legality contributions."""

    state = ctx._engine.state
    contributions: list[TargetContribution] = []
    for player in sorted(state.players.values(), key=lambda item: item.seat):
        if not player.alive:
            continue
        for capability in _enabled_equipment_capabilities(ctx, player.id):
            contributions.extend(capability.target_contributions(state, player.id, query))
    return tuple(contributions)


async def apply_qinggang_armor_disable(
    ctx: RuleContext,
    *,
    attacker: PlayerId,
    target: PlayerId,
    weapon_card: CardId,
    source_effect: CardEffectId,
) -> RuleEffect:
    """Apply Qinggang Sword's persistent armor disable for one Slash target.

    The effect is correlated with the target's pending Slash effect and lists
    the four historical-baseline termination milestones. The rule engine
    revokes it by effect identity when a matching semantic milestone is
    signalled, independent of whether Qinggang Sword is still equipped.
    """

    source = f"standard_military.weapon/qinggang:{attacker}:{weapon_card}"
    until = tuple(
        RuleEffectUntil(
            timing,
            subject=target,
            card_effect=source_effect,
        )
        for timing in QINGGANG_END_TIMINGS
    )
    return await ctx.apply_rule_effect(
        source=source,
        subject=target,
        modifier=DisableCapabilities(CapabilityCategory.ARMOR),
        correlation_effect=source_effect,
        until=until,
    )


__all__ = [
    "BAGUA_REASON",
    "DAMAGE_FINALIZED",
    "DAMAGE_PREVENTED",
    "EQUIPMENT_CAPABILITIES",
    "EQUIPMENT_LOSS_CAPABILITIES",
    "PUBLIC_LOSS_MARKS",
    "QINGGANG_END_TIMINGS",
    "SLASH_EVADED",
    "SLASH_TARGET_EFFECT_SETTLED",
    "WOODEN_OX",
    "BaguaCapability",
    "BaguaResponseOffer",
    "CappedRecoverOnLossCapability",
    "EquipmentCapability",
    "EquipmentLossCapability",
    "RecoverOnLossCapability",
    "RenwangShieldCapability",
    "VineArmorCapability",
    "apply_qinggang_armor_disable",
    "declare_equipment_loss",
    "equipment_capabilities",
    "equipment_loss_capabilities",
    "equipment_response_contributions",
    "equipment_response_offers",
    "equipment_target_contributions",
    "equipment_view_as_offers",
    "resolve_area_trick_invalidation",
    "resolve_equipment_loss",
    "resolve_incoming_damage",
    "resolve_incoming_damage_bonus",
    "resolve_incoming_damage_cap",
    "resolve_slash_invalidation",
]
