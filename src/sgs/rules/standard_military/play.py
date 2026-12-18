"""Shared fail-closed guards for the production play-phase card slices.

``sgs.rules.standard_military.basic`` and ``sgs.rules.standard_military.tricks``
execute closed slices of the target deck on an empty-``RuleBook`` production
runtime. Until granted skills, equipment other than the supported armor,
weapons and mounts, judgment areas, removed cards and pending settlements are
implemented, both slices reject such table states before any card is
committed. This module centralizes those guards, the production dying profile
binding, the shared Evade request with optional 八卦阵 judgment, the chained
status/pure-production damage follow-up helper, and the common discard helper.
It defines no card face, no effect and changes neither S0 nor admission.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import ClassVar

from sgs.contracts.choice import ChoiceOption, Options
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, Placement, ZoneKind, ZoneRef
from sgs.rules.domain import (
    CardOperation,
    CardRequest,
    CardResponseOffer,
    CardUse,
    CommittedCard,
    DamageNature,
    DamageOutcome,
    LogicalCard,
    RecoveryOutcome,
    ResponseOutcome,
    ResponseStatus,
    RuleContext,
    RuleViolation,
    describe,
    request_response,
)
from sgs.rules.domain.cards import is_red

from .armor import (
    BaguaJudgment,
    armor_invalidates_area_trick,
    armor_invalidates_slash,
    equipped_bagua_card,
    equipped_production_armor,
)
from .capabilities import resolve_equipment_loss
from .dying import resolve_basic_dying
from .geometry import (
    EquipmentGeometryError,
    EquippedWeapon,
    candidate_attack_range,
    candidate_distance,
    candidate_mount_names,
    printed_mount_kind,
)

BAGUA_REASON = "standard_military.armor/bagua"
CHAIN_NAMESPACE = "standard_military.chain"
CHAIN_KEY = "chained"


def is_chained(state: GameState, player: PlayerId) -> bool:
    """Whether a living player currently holds the production chained status."""

    if player not in state.players or not state.players[player].alive:
        return False
    return state.marks.get((player, CHAIN_NAMESPACE, CHAIN_KEY), 0) == 1


PRODUCTION_EQUIPMENT_KINDS: dict[str, str] = {
    "八卦阵": "armor",
    "仁王盾": "armor",
    "藤甲": "armor",
    "白银狮子": "armor",
    "古锭刀": "weapon",
    "诸葛连弩": "weapon",
    "寒冰剑": "weapon",
    "贯石斧": "weapon",
    "青釭剑": "weapon",
    "麒麟弓": "weapon",
    "朱雀羽扇": "weapon",
    **{name: (printed_mount_kind(name) or "mount") for name in candidate_mount_names()},
}


def armor_invalidates_slash_card(
    state: GameState,
    target: PlayerId,
    card: CardId,
    *,
    nature: DamageNature | None = None,
) -> str | None:
    """Return the equipped armor name that invalidates this physical Slash."""

    armor = equipped_production_armor(state, target)
    if armor is None:
        return None
    return armor.name if armor_invalidates_slash(armor, state.cards[card], nature=nature) else None


def armor_invalidates_area_trick_card(state: GameState, target: PlayerId, name: str) -> str | None:
    """Return the equipped armor name that invalidates this area trick."""

    armor = equipped_production_armor(state, target)
    if armor is None:
        return None
    return armor.name if armor_invalidates_area_trick(armor, name) else None


def armor_fire_bonus(state: GameState, target: PlayerId, nature: DamageNature) -> int:
    """Return this target's equipped armor incoming fire damage bonus."""

    if nature is not DamageNature.FIRE:
        return 0
    armor = equipped_production_armor(state, target)
    return 0 if armor is None else armor.fire_damage_bonus


def armor_damage_cap(state: GameState, target: PlayerId) -> int | None:
    """Return this target's equipped armor per-instance incoming damage cap."""

    armor = equipped_production_armor(state, target)
    return None if armor is None else armor.max_damage_per_instance


@dataclass(frozen=True, slots=True)
class StandardMilitaryQueryProvider:
    """Final production distance/range queries using supported equipment geometry."""

    def distance(self, state: GameState, source: PlayerId, target: PlayerId) -> int:
        try:
            return candidate_distance(state, source, target).distance
        except EquipmentGeometryError as error:
            raise RuleViolation(str(error)) from error

    def attack_range(self, state: GameState, player: PlayerId) -> int:
        try:
            return candidate_attack_range(state, player).attack_range
        except EquipmentGeometryError as error:
            raise RuleViolation(str(error)) from error


STANDARD_MILITARY_QUERY_PROVIDER = StandardMilitaryQueryProvider()


async def resolve_standard_military_damage(
    ctx: RuleContext,
    source: PlayerId | None,
    target: PlayerId,
    amount: int,
    *,
    nature: DamageNature = DamageNature.NORMAL,
    card: CardId | None = None,
    source_skill: SkillId | None = None,
    ignore_armor: bool = False,
) -> DamageOutcome:
    """Resolve damage with production armor rules and chained follow-ups.

    Installed as the runtime's full damage resolver so card slices and skill
    actions share one damage entry. The base ``deal_damage`` operation still
    handles the typed before/after windows, HP application and dying.

    When ``ignore_armor`` is true, the target's armor does not add its incoming
    fire bonus to the primary damage and does not apply its damage cap (used
    by 青釭剑); follow-up targets' own armor bonuses and caps are unaffected.
    Otherwise a target equipped 白银狮子 caps the primary and every follow-up
    instance to one damage before the base operation runs. When ``target`` is
    chained before the primary damage and the settled outcome is positive
    fire/thunder damage, every other living chained player receives the same
    dealt amount and nature in living-seat order starting after ``target``.
    Those follow-up calls use the base operation directly so they never
    propagate again; after propagation all chained marks are cleared.
    """

    state = ctx._engine.state
    was_chained = is_chained(state, target)
    primary_amount = amount
    if nature is DamageNature.FIRE and not ignore_armor:
        primary_amount += armor_fire_bonus(state, target, nature)
    if not ignore_armor:
        primary_cap = armor_damage_cap(state, target)
        if primary_cap is not None:
            primary_amount = min(primary_amount, primary_cap)
    primary = await ctx.apply_damage(
        source,
        target,
        primary_amount,
        nature=nature,
        card=card,
        source_skill=source_skill,
    )
    if (
        not was_chained
        or primary.prevented
        or primary.dealt <= 0
        or primary.nature not in (DamageNature.FIRE, DamageNature.THUNDER)
    ):
        return primary
    seats = tuple(
        player_id
        for player_id, _player in sorted(state.players.items(), key=lambda item: item[1].seat)
    )
    index = seats.index(target)
    others = tuple(
        seats[(index + offset) % len(seats)]
        for offset in range(1, len(seats))
        if is_chained(state, seats[(index + offset) % len(seats)])
    )
    follow_ups: list[DamageOutcome] = []
    for other in others:
        if not state.players[other].alive:
            continue
        follow_amount = primary.dealt + armor_fire_bonus(state, other, primary.nature)
        follow_cap = armor_damage_cap(state, other)
        if follow_cap is not None:
            follow_amount = min(follow_amount, follow_cap)
        follow_ups.append(
            await ctx.apply_damage(
                source,
                other,
                follow_amount,
                nature=primary.nature,
                card=card,
                source_skill=source_skill,
            )
        )
    for player in state.players:
        if ctx._engine.mark(player, CHAIN_NAMESPACE, CHAIN_KEY):
            ctx._engine.set_mark(player, CHAIN_NAMESPACE, CHAIN_KEY, 0)
    return replace(primary, follow_up=tuple(follow_ups))


@dataclass(frozen=True, slots=True)
class EvadeResponse:
    """Outcome of one production Evade request with optional 八卦阵 attempt.

    ``committed`` is the physical Evade committed as ``PLAY`` when one was
    actually played; ``virtual_use`` is the material-less ``CardUse`` opened
    for a red 八卦阵 judgment's virtual Evade; ``bagua`` records an accepted
    optional 八卦阵 judgment (``produced_evade`` true only for a red result);
    ``evaded`` is true when either the red judgment or a physical Evade
    answered the request.
    """

    committed: CommittedCard | None = None
    bagua: BaguaJudgment | None = None
    evaded: bool = False
    virtual_use: CardUse | None = None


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
        if "闪" not in request.names or request.operation is not CardOperation.PLAY:
            return False
        return equipped_bagua_card(state, request.player) is not None and bool(
            state.cards_in(ZoneRef(ZoneKind.DECK))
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
        self.judgment = BaguaJudgment(player, armor_card, judged.id, red, red)
        if not red:
            return ResponseOutcome(ResponseStatus.ATTEMPT_FAILED)
        with ctx.resolutions.frame("card_use") as use_frame:
            virtual_use = ctx.card_uses.open_use(
                LogicalCard(
                    "闪",
                    CardOperation.PLAY,
                    (),
                    generated_by="八卦阵",
                ),
                player,
                resolution=use_frame.id,
            )
        return ResponseOutcome(ResponseStatus.GENERATED, virtual_use=virtual_use)


class ClosedPlayRules:
    """Base guard set shared by the production play-phase card slices."""

    violation: ClassVar[type[RuleViolation]] = RuleViolation
    namespace: ClassVar[str] = "standard_military.play"

    def __init__(self, runtime: GameRuntime) -> None:
        if not isinstance(runtime, GameRuntime):
            msg = "card rules need a GameRuntime"
            raise TypeError(msg)
        self.runtime = runtime
        self.context = RuleContext(
            runtime,
            dying=resolve_basic_dying,
            damage_resolver=resolve_standard_military_damage,
            query_provider=STANDARD_MILITARY_QUERY_PROVIDER,
        )

    @property
    def _state(self) -> GameState:
        return self.runtime.state

    def _require_supported_table(self) -> None:
        state = self._state
        if state.current_player is None:
            msg = "card use requires an entered play phase"
            raise self.violation(msg)
        if any(player.skills for player in state.players.values()):
            msg = "this production slice does not execute granted skills"
            raise self.violation(msg)
        if state.cards_in(ZoneRef(ZoneKind.PROCESSING)):
            msg = "processing is not empty; an earlier paid commitment has not settled"
            raise self.violation(msg)
        for player in state.players:
            equipment = state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, player))
            slots: list[str] = []
            for card in equipment:
                slot = PRODUCTION_EQUIPMENT_KINDS.get(state.cards[card].name)
                if slot is None:
                    slots = []
                    break
                slots.append(slot)
            if (not slots and equipment) or len(slots) != len(set(slots)):
                msg = (
                    "this production slice does not implement equipment other than one "
                    "supported armor (八卦阵/仁王盾/藤甲/白银狮子), one supported weapon "
                    "(古锭刀/诸葛连弩/寒冰剑/贯石斧/青釭剑/麒麟弓/朱雀羽扇), one offensive and one "
                    "defensive mount, "
                    "judgment-area or removed-zone card behavior"
                )
                raise self.violation(msg)
            for kind in (ZoneKind.JUDGE, ZoneKind.REMOVED):
                if state.cards_in(ZoneRef(kind, player)):
                    msg = (
                        "this production slice does not implement equipment, judgment-area "
                        "or removed-zone card behavior"
                    )
                    raise self.violation(msg)

    def _require_play_card(self, user: PlayerId, card: CardId, allowed: frozenset[str]) -> str:
        state = self._state
        actor = state.players.get(user)
        if actor is None or not actor.alive or actor.health <= 0:
            msg = "only a living player with positive health may use a card"
            raise self.violation(msg)
        if state.current_player != user or state.current_phase != "play":
            msg = "card use requires the user's own entered play phase"
            raise self.violation(msg)
        if isinstance(card, bool) or not isinstance(card, int) or card not in state.cards:
            msg = f"unknown physical card {card!r}"
            raise self.violation(msg)
        if card not in state.hand(user):
            msg = "the physical card is not in the user's hand"
            raise self.violation(msg)
        name = state.cards[card].name
        if name not in allowed:
            msg = f"this use does not accept the physical card face {name!r}"
            raise self.violation(msg)
        return name

    async def _request_evade(
        self,
        player: PlayerId,
        *,
        prompt: str,
        options_prompt: str,
        reason: str,
        commit_reason: str,
        allow_bagua: bool = True,
    ) -> EvadeResponse:
        """Ask one player for an Evade, offering equipped 八卦阵 judgment first.

        When ``allow_bagua`` is true, the player has an equipped 八卦阵 and the
        draw pile is non-empty, an explicit confirmation is asked first. Accepting performs one real
        domain judgment; a red result yields a virtual Evade without asking
        for or consuming a hand card, while a black result continues to the
        ordinary physical/converted Evade request. Declining or not equipping
        八卦阵 also continues to that request. Without a non-empty draw pile
        no judgment is offered.
        """

        request = CardRequest(
            player=player,
            names=frozenset(("闪",)),
            operation=CardOperation.PLAY,
            prompt=prompt,
            options_prompt=options_prompt,
            label_prefix="打出",
            reason=reason,
            commit_reason=commit_reason,
        )
        bagua_offer = BaguaResponseOffer() if allow_bagua else None
        offers = ((bagua_offer,) if bagua_offer is not None else ()) + (CardResponseOffer(),)
        result = await request_response(self.context, request, offers)
        bagua = None if bagua_offer is None else bagua_offer.judgment
        if result.status is ResponseStatus.GENERATED:
            return EvadeResponse(bagua=bagua, evaded=True, virtual_use=result.virtual_use)
        if result.status is ResponseStatus.COMMITTED:
            return EvadeResponse(result.committed, bagua, True)
        return EvadeResponse(bagua=bagua, evaded=False)

    def _set_chained(self, player: PlayerId, chained: bool) -> None:
        current = self.runtime.mark(player, CHAIN_NAMESPACE, CHAIN_KEY)
        target = 1 if chained else 0
        if current != target:
            self.runtime.set_mark(player, CHAIN_NAMESPACE, CHAIN_KEY, target)

    async def _deal_production_damage(
        self,
        source: PlayerId | None,
        target: PlayerId,
        amount: int,
        *,
        nature: DamageNature | None = None,
        card: CardId | None = None,
        ignore_target_armor: bool = False,
    ) -> DamageOutcome:
        """Resolve damage through the shared production damage profile."""

        return await self.context.resolve_damage(
            source,
            target,
            amount,
            nature=nature,
            card=card,
            ignore_armor=ignore_target_armor,
        )

    async def _resolve_hanbing_sword_prevention(
        self,
        attacker: PlayerId,
        target: PlayerId,
        weapon: EquippedWeapon | None,
    ) -> tuple[tuple[CardId, ...], RecoveryOutcome | None] | None:
        """Offer 寒冰剑's optional damage prevention and sequential discards.

        Returns ``None`` when the weapon lacks the effect, the target has no
        card in hand or equipment, or the attacker declines. Accepting prevents
        the entire incoming Slash damage and lets the attacker choose up to
        the weapon's printed count of target hand/equipment cards one by one,
        discarding each before the next choice. A chosen 白银狮子 still uses
        its equipment-loss recovery for the wounded target.
        """

        if weapon is None or weapon.prevent_slash_damage_discard_count <= 0:
            return None
        state = self._state
        if not state.hand(target) and not state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, target)):
            return None
        accepted = await self.context.confirm(
            attacker,
            "是否发动【寒冰剑】防止此伤害，依次弃置目标两张牌？",
            reason="standard_military.weapon/hanbing_sword",
            accept_label="发动寒冰剑",
            decline_label="不发动",
        )
        if not accepted:
            return None
        discarded: list[CardId] = []
        recovery: RecoveryOutcome | None = None
        count = weapon.prevent_slash_damage_discard_count
        for index in range(count):
            held = tuple(state.hand(target))
            equipped = tuple(state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, target)))
            if not held and not equipped:
                break
            options = tuple(ChoiceOption("目标的一张暗置手牌", card) for card in held) + tuple(
                ChoiceOption(f"装备区：{describe(state.cards[card])}", card) for card in equipped
            )
            chosen: CardId = await self.context.choose(
                attacker,
                Options(f"请选择要弃置的目标第{index + 1}张牌", options),
                reason="standard_military.weapon/hanbing_sword_choice",
            )
            if not (
                (chosen in held and chosen in state.hand(target))
                or (
                    chosen in equipped
                    and chosen in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, target))
                )
            ):
                msg = "Ice Sword choice no longer selects a card held by the target"
                raise self.violation(msg)
            recoveries = await self._move_cards(
                (chosen,),
                ZoneRef(ZoneKind.DISCARD),
                reason="standard_military.weapon/Ice Sword discards target card",
                actor=attacker,
            )
            discarded.append(chosen)
            if recoveries:
                recovery = recoveries[-1]
        return tuple(discarded), recovery

    async def _resolve_guan_shi_axe(
        self,
        attacker: PlayerId,
        target: PlayerId,
        weapon: EquippedWeapon | None,
    ) -> tuple[tuple[CardId, ...], RecoveryOutcome | None] | None:
        """Offer 贯石斧's optional forced damage after this Slash was evaded.

        Returns ``None`` unless the weapon has this effect, the target is still
        alive, the attacker has at least two cards across hand and equipment,
        and the attacker accepts. Accepting lets the attacker choose two own
        cards sequentially (hand labels are public to their owner) and moves
        each to discard; discarding an equipped 白银狮子 still triggers loss
        recovery for a wounded attacker.
        """

        if weapon is None or not weapon.forces_damage_after_evade:
            return None
        state = self._state
        if not state.players[target].alive:
            return None
        own_cards = len(state.hand(attacker)) + len(
            state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, attacker))
        )
        if own_cards < 2:
            return None
        accepted = await self.context.confirm(
            attacker,
            "是否发动【贯石斧】弃置两张牌，使此【杀】仍然造成伤害？",
            reason="standard_military.weapon/guan_shi_axe",
            accept_label="发动贯石斧",
            decline_label="不发动",
        )
        if not accepted:
            return None
        discarded: list[CardId] = []
        recovery: RecoveryOutcome | None = None
        for index in range(2):
            held = tuple(state.hand(attacker))
            equipped = tuple(state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, attacker)))
            options = tuple(
                ChoiceOption(f"手牌：{describe(state.cards[card])}", card) for card in held
            ) + tuple(
                ChoiceOption(f"装备区：{describe(state.cards[card])}", card) for card in equipped
            )
            chosen: CardId = await self.context.choose(
                attacker,
                Options(f"请选择要弃置的第{index + 1}张牌", options),
                reason="standard_military.weapon/guan_shi_axe_choice",
            )
            if not (
                (chosen in held and chosen in state.hand(attacker))
                or (
                    chosen in equipped
                    and chosen in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, attacker))
                )
            ):
                msg = "Guan Shi Axe choice no longer selects a card held by the attacker"
                raise self.violation(msg)
            recoveries = await self._move_cards(
                (chosen,),
                ZoneRef(ZoneKind.DISCARD),
                reason="standard_military.weapon/Guan Shi Axe discards cost card",
                actor=attacker,
            )
            discarded.append(chosen)
            if recoveries:
                recovery = recoveries[-1]
        return tuple(discarded), recovery

    async def _resolve_qilin_bow_mount_discard(
        self,
        attacker: PlayerId,
        target: PlayerId,
        weapon: EquippedWeapon | None,
        damage: DamageOutcome | None,
    ) -> CardId | None:
        """Offer 麒麟弓's optional mount discard after Slash damage is dealt."""

        if (
            weapon is None
            or not weapon.discards_mount_on_slash_damage
            or damage is None
            or damage.dealt <= 0
        ):
            return None
        state = self._state
        if not state.players[target].alive:
            return None
        mounts = tuple(
            card
            for card in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, target))
            if printed_mount_kind(state.cards[card].name) is not None
        )
        if not mounts:
            return None
        accepted = await self.context.confirm(
            attacker,
            "是否发动【麒麟弓】弃置目标装备区里的一张坐骑牌？",
            reason="standard_military.weapon/qilin_bow",
            accept_label="发动麒麟弓",
            decline_label="不发动",
        )
        if not accepted:
            return None
        if len(mounts) == 1:
            chosen = mounts[0]
        else:
            options = tuple(
                ChoiceOption(f"坐骑：{describe(state.cards[card])}", card) for card in mounts
            )
            chosen: CardId = await self.context.choose(
                attacker,
                Options("请选择要弃置的一张坐骑牌", options),
                reason="standard_military.weapon/qilin_bow_choice",
            )
            if chosen not in mounts or chosen not in state.cards_in(
                ZoneRef(ZoneKind.EQUIPMENT, target)
            ):
                msg = "Qilin Bow choice no longer selects an equipped mount"
                raise self.violation(msg)
        await self._move_cards(
            (chosen,),
            ZoneRef(ZoneKind.DISCARD),
            reason="standard_military.weapon/Qilin Bow discards mount",
            actor=attacker,
        )
        return chosen

    async def _move_cards(
        self,
        cards: tuple[CardId, ...],
        to: ZoneRef,
        *,
        reason: str,
        actor: PlayerId | None = None,
        source_skill: SkillId | None = None,
        placement: Placement = "append",
    ) -> tuple[RecoveryOutcome, ...]:
        """Move cards and run registered equipment-loss capabilities centrally.

        Cards that were in a player's equipment zone before the move trigger
        every capability registered for their printed name after the move and
        its public events complete. Returns any recovery outcomes produced so
        callers can report them in their own typed result.
        """

        state = self._state
        leaving: list[tuple[PlayerId, CardId]] = []
        for card in cards:
            location = state.locations.get(card)
            if (
                location is not None
                and location.kind is ZoneKind.EQUIPMENT
                and location.owner is not None
                and location != to
            ):
                leaving.append((location.owner, card))
        await self.runtime.move_cards(
            cards,
            to,
            reason=reason,
            actor=actor,
            source_skill=source_skill,
            placement=placement,
        )
        recoveries: list[RecoveryOutcome] = []
        for owner, card in leaving:
            recoveries.extend(await resolve_equipment_loss(self.context, owner, card))
        return tuple(recoveries)

    async def _discard(
        self, card: CardId, actor: PlayerId, *, summary: str
    ) -> tuple[RecoveryOutcome, ...]:
        return await self._move_cards(
            (card,),
            ZoneRef(ZoneKind.DISCARD),
            reason=f"{self.namespace}/{summary}",
            actor=actor,
        )


__all__ = [
    "BAGUA_REASON",
    "CHAIN_KEY",
    "CHAIN_NAMESPACE",
    "PRODUCTION_EQUIPMENT_KINDS",
    "STANDARD_MILITARY_QUERY_PROVIDER",
    "BaguaResponseOffer",
    "ClosedPlayRules",
    "EvadeResponse",
    "StandardMilitaryQueryProvider",
    "armor_damage_cap",
    "armor_fire_bonus",
    "armor_invalidates_area_trick_card",
    "armor_invalidates_slash_card",
    "is_chained",
    "resolve_standard_military_damage",
]
