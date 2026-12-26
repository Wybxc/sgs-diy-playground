"""Production execution slice for play-phase basic cards on the target deck.

This module is a rule-layer implementation, not part of the simulation
prototype and not an admission claim. It deliberately implements only the
rules below and rejects any table state or request outside them:

* a living player in their own entered ``play`` phase may use a physical
  ``杀``/``火杀``/``雷杀`` from hand against one other living player within
  base attack range one or an equipped supported weapon's range. All three
  faces share one use per turn in this slice unless an equipped 诸葛连弩 or an
  installed static ``strike_limit`` modifier removes it; converted cards are
  not yet offered by this slice. The face selects the typed damage nature and
  requests one base damage, or two after method-1 ``酒``. Only an actual
  physical ``闪`` played from the target's hand avoids it; target policy may
  decline. Otherwise typed damage is settled through the
  domain operation and the Slash is discarded. Lethal damage enters the
  production dying slice in ``dying.py``: successive physical 桃 or dying-self
  酒 method-2 rescues may restore health, otherwise confirmed death runs the
  shared low-level cleanup. Supported equipped mounts modify directed living
  distances (offensive mount shortens the owner's outgoing distance by one,
  defensive mount lengthens incoming distance to the owner by one, floored at
  one). An equipped 古锭刀 extends attack range to 2 and
  adds one damage to a Slash that actually deals damage to a target with no
  hand card; an equipped 诸葛连弩 removes the per-turn Slash use limit. 八卦阵
  equipped on the target is offered first as
  an optional real judgment when the target needs to play 闪; a red judgment
  yields a virtual Evade without consuming a hand card, while a black one
  continues to the ordinary physical Evade request. An equipped 仁王盾
  invalidates a black physical Slash and an equipped 藤甲 invalidates a normal
  Slash before any Evade request; 藤甲 also adds one to incoming fire damage.
  An equipped 青釭剑 ignores the target's armor for that Slash: no armor
  invalidation, no 八卦阵 judgment offer and no 藤甲 fire bonus on the primary
  damage. An equipped 寒冰剑 extends attack range to 2 and, when its owner's
  Slash would deal damage to a target holding a hand or equipment card, offers
  the owner an optional confirm to prevent that damage and sequentially
  discard up to two target cards from those areas. An equipped 麒麟弓 extends
  attack range to 5 and, after its owner's
  Slash deals positive damage, offers the owner an optional confirm to discard
  one mount card from the target's equipment zone (choosing among two mounts
  when both are present). An equipped 朱雀羽扇 offers the owner an optional
  confirm on a normal physical Slash to change its effective nature to fire
  (skipping 藤甲's normal-Slash invalidation and gaining its fire bonus). An
  equipped 青龙偃月刀 extends attack range to 3 and, after its owner's Slash is
  evaded, offers the owner an optional nested use of another physical Slash
  face from hand on the same target through the shared ``use_card`` path,
  ignoring target distance and the per-turn Slash limit while preserving
  inherited waivers (for example from 借刀杀人); the follow-up can itself
  trigger again when evaded and is recorded as ``follow_up_slash``; an
  equipped 雌雄双股剑 extends attack range to 2 and, after its owner uses a
  Slash whose target is a living opposite-sex player (both genders known as
  male/female), offers the owner an optional trigger; on acceptance the target
  chooses to discard one hand card (only offered when the target has one) or
  let the owner draw one card, recorded as ``cixiong_swords``; an equipped
  方天画戟 extends attack range to 4 and, when the used Slash consumes every
  hand card the user holds, allows that Slash use to name two or three distinct
  living targets in action order, resolving each target's effect sequentially
  while sharing one committed card, one use identity and one use count;
* method-1 ``酒`` and play-phase ``桃`` as described by the normalized
  ``sn=121`` specification follow the same commit-first path. Wine may be used
  once per turn and arms this turn's next committed Slash, even if that Slash
  is evaded. Peach requires a living wounded user and heals one.

Every effective card enters ``processing`` through the shared ``CommitCard``
operation and leaves for ``discard`` only when its own flow settles. No card
is moved or usage recorded when a pre-use legality check rejects. The slice
is intentionally closed over unimplemented rules: equipment outside
``PRODUCTION_EQUIPMENT_KINDS``, unsupported judgment-zone or removed-zone cards, skill
grants without a rule-content definition, pending processing cards, converted
uses, other cards and multi-target responses are rejected. Defined skill
grants may coexist and installed triggers/modifiers execute through the same
runtime during card resolution; active-skill and view-as conversion entry
points remain outside this slice. Dying skills, identity rewards and victory
windows are not part of the rescue slice. Those restrictions make
the narrow behavior executable and testable; they do not freeze S0 or count as
coverage of any complete card obligation.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from enum import StrEnum
from itertools import combinations
from typing import ClassVar, Self

from sgs.contracts.choice import ChoiceOption, Options
from sgs.contracts.ids import CardEffectId, CardId, CardUseId, PlayerId
from sgs.engine.events import ActorStep, GameEvent
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import (
    CardEffect,
    CardFace,
    CardOperation,
    CardRequest,
    CardUse,
    CardUseSettlement,
    CommitCard,
    CommittedCard,
    DamageNature,
    DamageOutcome,
    RecoveryOutcome,
    ResponsePurpose,
    RuleViolation,
    ViewAsContext,
    describe,
    open_committed_use,
    virtual_card_offers,
)
from sgs.rules.domain.cardplay import _trusted_commit_hook
from sgs.rules.domain.rulequery import RuleQuery

from .armor import BaguaJudgment
from .capabilities import (
    SLASH_EVADED,
    SLASH_TARGET_EFFECT_SETTLED,
    resolve_slash_invalidation,
)
from .geometry import EquippedWeapon, equipped_production_weapon, equipped_production_weapon_card
from .identity import identity_victory
from .play import ClosedPlayRules
from .usage import UseCardRequest, UsePermission, UseWaiver, use_card

SLASH = "杀"
FIRE_SLASH = "火杀"
THUNDER_SLASH = "雷杀"
EVADE = "闪"
PEACH = "桃"
WINE = "酒"
SLASH_FACES = frozenset((SLASH, FIRE_SLASH, THUNDER_SLASH))
USAGE_NAMESPACE = "standard_military.basic.rules"
SLASH_LIMIT = 1
WINE_LIMIT = 1
RENWANG_SHIELD = "仁王盾"

_SLASH_NATURE = {
    SLASH: DamageNature.NORMAL,
    FIRE_SLASH: DamageNature.FIRE,
    THUNDER_SLASH: DamageNature.THUNDER,
}


def slash_nature(face: str) -> DamageNature:
    """Return the typed damage nature for one physical Slash face name."""

    try:
        return _SLASH_NATURE[face]
    except KeyError:
        msg = f"unknown Slash face {face!r}"
        raise ValueError(msg) from None


class BasicRuleViolation(RuleViolation):
    """The requested basic-card use is illegal or outside this implemented slice."""


class BasicUseStatus(StrEnum):
    DAMAGED = "damaged"
    EVADED = "evaded"
    INVALIDATED = "invalidated"
    PREVENTED = "prevented"
    RECOVERED = "recovered"
    WINE_ARMED = "wine_armed"
    UNAVAILABLE = "unavailable"


class CixiongChoice(StrEnum):
    """The target's choice for an accepted 雌雄双股剑 trigger."""

    DISCARD_HAND_CARD = "discard_hand_card"
    OWNER_DRAWS = "owner_draws"


@dataclass(frozen=True, slots=True)
class CixiongSwordsEffect:
    """Typed observation of one accepted 雌雄双股剑 trigger.

    ``target`` is the opposite-sex Slash target. ``choice`` is what that
    target selected. ``discarded`` is the actual hand card moved to discard
    for ``DISCARD_HAND_CARD``; ``drawn`` lists the actual card drawn by the
    Slash user for ``OWNER_DRAWS`` (or empty if drawing was canceled/failed
    before return). Exactly one movement matches the chosen branch.
    """

    target: PlayerId
    choice: CixiongChoice
    discarded: CardId | None = None
    drawn: tuple[CardId, ...] = ()


@dataclass(frozen=True, slots=True)
class BasicUseOutcome:
    """Typed observation of one completed play-phase basic use.

    ``committed`` is the effective card's shared commitment. ``use`` is the
    domain card-use identity opened for it and ``effects`` its pending effect
    identities in resolution order. ``response`` is the target's separately
    committed physical Evade when one was played, and ``response_use`` is the
    target-less ``CardUse`` opened for that ``PLAY`` in its own ``card_use``
    resolution frame under this Slash's effect frame; for a red 八卦阵 virtual
    Evade it is the generated material-less ``闪`` ``CardUse`` while
    ``response`` remains ``None``. ``bagua`` records an accepted optional
    八卦阵 judgment when the target had one equipped and chose to judge; a
    black judgment continues to the ordinary Evade request and may still be
    followed by damage.
    ``damage`` or ``recovery`` is present for the corresponding outcome.
    ``wine_bonus`` reports the points supplied by method-1 Wine: one on the
    arming use and on the next Slash that consumed it (even when evaded),
    otherwise zero; ``weapon_bonus`` reports the points actually added by an
    equipped 古锭刀 to a damage-dealing Slash against a handless target.
    ``discarded_mount`` is the target mount card actually discarded by an
    equipped 麒麟弓 after positive Slash damage (otherwise ``None``).
    ``nature_changed_by`` is ``"朱雀羽扇"`` when that weapon changed this
    normal Slash's effective nature to fire (otherwise ``None``).
    ``prevented_by`` is ``"寒冰剑"`` when the weapon prevented this Slash's
    damage; ``forced_by`` is ``"贯石斧"`` when that weapon discarded two own
    cards after an Evade and restored this Slash's damage, in which case
    ``response``/``response_use``/``bagua`` still describe the actual Evade or
    red 八卦阵 judgment that preceded it. ``discarded_cards`` lists the cards
    discarded by the active weapon effect (target cards for 寒冰剑 prevention;
    attacker cost cards for 贯石斧 forced damage), and ``recovery`` records
    any 白银狮子 loss recovery those discards triggered. ``cixiong_swords``
    records an accepted 雌雄双股剑 trigger (the target's choice and the real
    discarded hand card or owner draw) or is ``None`` when it did not trigger
    or was declined. ``evade_requirement`` is the query-derived number of
    consecutive successful Evades required by the Slash user's modifiers;
    ``responses``, ``response_uses`` and ``bagua_judgments`` record every
    successful Evade commitment, its play ``CardUse`` (physical or generated)
    and every 八卦阵 judgment attempted while answering, in order. The older
    singular ``response``/``response_use``/``bagua`` fields mirror the first of
    each sequence when present. These are observations of this slice, not extra
    events.
    """

    status: BasicUseStatus
    user: PlayerId
    targets: tuple[PlayerId, ...]
    committed: CommittedCard
    use: CardUse
    effects: tuple[CardEffect, ...]
    damage: DamageOutcome | None = None
    recovery: RecoveryOutcome | None = None
    response: CommittedCard | None = None
    wine_bonus: int = 0
    response_use: CardUse | None = None
    bagua: BaguaJudgment | None = None
    weapon_bonus: int = 0
    invalidated_by: str | None = None
    discarded_mount: CardId | None = None
    nature_changed_by: str | None = None
    prevented_by: str | None = None
    forced_by: str | None = None
    discarded_cards: tuple[CardId, ...] = ()
    evaded: bool = False
    follow_up_slash: BasicUseOutcome | None = None
    cixiong_swords: CixiongSwordsEffect | None = None
    responses: tuple[CommittedCard, ...] = ()
    response_uses: tuple[CardUse, ...] = ()
    bagua_judgments: tuple[BaguaJudgment, ...] = ()
    evade_requirement: int = 1


def seat_distance(state: GameState, source: PlayerId, target: PlayerId) -> int:
    """Return unmodified living-seat circular distance for two distinct players.

    Seats are ordered by their stable seat number. Dead players are absent from
    the circle. This is the base distance used by this slice, with no mounts,
    skills, range modifiers or other corrections; the query itself lives in
    :class:`sgs.rules.domain.rulequery.RuleQuery`.
    """

    try:
        return RuleQuery(state).distance(source, target)
    except RuleViolation as error:
        raise BasicRuleViolation(str(error)) from None


def _usage_key(rules: ClosedPlayRules, user: PlayerId, key: str, *, phase_scoped: bool) -> str:
    marker = rules.runtime.phase_instance if phase_scoped else rules._state.turn_number
    scope = "phase" if phase_scoped else "turn"
    return f"{key}:{scope}:{marker}:{user}"


def _usage_mark(
    rules: ClosedPlayRules, user: PlayerId, key: str, *, phase_scoped: bool = False
) -> int:
    return rules.runtime.mark(
        user,
        USAGE_NAMESPACE,
        _usage_key(rules, user, key, phase_scoped=phase_scoped),
    )


def _set_usage_mark(
    rules: ClosedPlayRules,
    user: PlayerId,
    key: str,
    value: int,
    *,
    phase_scoped: bool = False,
) -> None:
    rules.runtime.set_mark(
        user,
        USAGE_NAMESPACE,
        _usage_key(rules, user, key, phase_scoped=phase_scoped),
        value,
    )


async def _resolve_qinglong_blade_follow_up(
    rules: ClosedPlayRules,
    *,
    permission: UsePermission,
    user: PlayerId,
    target: PlayerId,
    weapon: EquippedWeapon | None,
    source_card: CardId | None,
    source_use: CardUseId,
    source_effect: CardEffectId,
) -> BasicUseOutcome | None:
    """Offer 青龙偃月刀's optional follow-up Slash on the same target."""

    if weapon is None or not weapon.follow_up_slash_on_evade:
        return None
    state = rules._state
    target_state = state.players.get(target)
    if target_state is None or not target_state.alive or target_state.health <= 0:
        return None
    response = await rules.context.request_card(
        CardRequest(
            player=user,
            names=SLASH_FACES,
            operation=CardOperation.USE,
            prompt=(
                f"是否发动【青龙偃月刀】，对{rules.context.player_name(target)}再使用一张【杀】？"
            ),
            options_prompt="请选择要使用的【杀】",
            label_prefix="使用",
            reason="standard_military.weapon/qinglong_blade",
            commit_reason="standard_military.weapon/qinglong_blade-use-Slash",
            purpose=ResponsePurpose.SLASH_USE,
            source_card=source_card,
            source_use=source_use,
            source_effect=source_effect,
            beneficiary=user,
        )
    )
    if response is None:
        return None
    follow_permission = UsePermission(
        permission.waivers
        | frozenset((UseWaiver.PLAY_PHASE, UseWaiver.TARGET_RANGE, UseWaiver.USE_LIMIT))
    )
    execution = await use_card(
        rules,
        UseCardRequest.for_committed(
            response,
            user=user,
            targets=(target,),
            reason="standard_military.weapon/qinglong_blade-Slash",
            permission=follow_permission,
        ),
    )
    follow_up = execution.outcome
    if not isinstance(follow_up, BasicUseOutcome):
        msg = "Slash card rule returned an unexpected outcome"
        raise rules.violation(msg)
    return follow_up


async def _resolve_cixiong_swords(
    rules: ClosedPlayRules,
    *,
    user: PlayerId,
    target: PlayerId,
    weapon: EquippedWeapon | None,
) -> CixiongSwordsEffect | None:
    """Offer 雌雄双股剑's optional opposite-sex target choice for this Slash."""

    if weapon is None or not weapon.sex_difference_choice:
        return None
    state = rules._state
    actor = state.players.get(user)
    victim = state.players.get(target)
    if actor is None or victim is None or not actor.alive or not victim.alive:
        return None
    if {actor.gender, victim.gender} != {"male", "female"}:
        return None
    accepted = await rules.context.confirm(
        user,
        (
            "是否发动【雌雄双股剑】，令"
            f"{rules.context.player_name(target)}选择弃置一张手牌或令你摸一张牌？"
        ),
        reason="standard_military.weapon/cixiong_swords",
        accept_label="发动雌雄双股剑",
        decline_label="不发动",
    )
    if not accepted:
        return None
    held = tuple(state.hand(target))
    options: list[ChoiceOption[CixiongChoice]] = []
    if held:
        options.append(ChoiceOption("弃置一张手牌", CixiongChoice.DISCARD_HAND_CARD))
    options.append(ChoiceOption("令其摸一张牌", CixiongChoice.OWNER_DRAWS))
    choice: CixiongChoice = await rules.context.choose(
        target,
        Options("请选择【雌雄双股剑】的效果", tuple(options)),
        reason="standard_military.weapon/cixiong_swords_choice",
    )
    if not isinstance(choice, CixiongChoice):
        msg = "Cixiong Swords choice must be a CixiongChoice"
        raise rules.violation(msg)
    if choice is CixiongChoice.DISCARD_HAND_CARD:
        if not held:
            msg = "Cixiong Swords cannot discard from an empty hand"
            raise rules.violation(msg)
        card_options = tuple(ChoiceOption(describe(state.cards[card]), card) for card in held)
        chosen: CardId = await rules.context.choose(
            target,
            Options("请选择要弃置的一张手牌", card_options),
            reason="standard_military.weapon/cixiong_swords_discard",
        )
        if chosen not in held or chosen not in state.hand(target):
            msg = "Cixiong Swords discard no longer selects a hand card"
            raise rules.violation(msg)
        await rules._move_cards(
            (chosen,),
            ZoneRef(ZoneKind.DISCARD),
            reason="standard_military.weapon/cixiong_swords discard",
            actor=target,
        )
        return CixiongSwordsEffect(target, choice, discarded=chosen)
    drawn = tuple(
        await rules.context.draw_with_recycle(
            user,
            1,
            reason="standard_military.weapon/cixiong_swords draw",
        )
    )
    return CixiongSwordsEffect(target, choice, drawn=drawn)


async def _resolve_slash_effect(
    rules: ClosedPlayRules,
    request: UseCardRequest,
    settlement: CardUseSettlement,
    effect: CardEffect,
    *,
    target: PlayerId,
    weapon: EquippedWeapon | None,
    wine_bonus: int,
    amount: int,
    nature: DamageNature,
    state: GameState,
    evade_requirement: int,
    cixiong: CixiongSwordsEffect | None,
) -> BasicUseOutcome:
    """Resolve one already-opened target effect of a Slash use."""

    user = request.user
    logical = settlement.use.logical
    effective_card = logical.face
    causal_source_card = (
        logical.materials[0] if not logical.virtual and len(logical.materials) == 1 else None
    )
    nature_changed_by = settlement.use.face_changed_by
    invalidated_by = resolve_slash_invalidation(
        rules.context, target, effective_card, nature=nature
    )
    responses: list[CommittedCard] = []
    bagua_judgments: list[BaguaJudgment] = []
    response_uses: list[CardUse] = []
    evades_completed = 0
    evaded = False
    if invalidated_by is not None:
        outcome = BasicUseOutcome(
            BasicUseStatus.INVALIDATED,
            user,
            (target,),
            settlement.committed,
            settlement.use,
            (effect,),
            wine_bonus=wine_bonus,
            invalidated_by=invalidated_by,
            nature_changed_by=nature_changed_by,
            cixiong_swords=cixiong,
            evade_requirement=evade_requirement,
        )
    else:
        for _ in range(evade_requirement):
            answered = await rules._request_evade(
                target,
                prompt="是否打出一张【闪】抵消此【杀】？",
                options_prompt="请选择要打出的【闪】",
                reason="standard_military.basic/evade",
                commit_reason="standard_military.basic/play-Evade",
                source_card=causal_source_card,
                source_use=settlement.use.id,
                source_effect=effect.id,
            )
            if answered.bagua is not None:
                bagua_judgments.append(answered.bagua)
            if not answered.evaded:
                break
            evades_completed += 1
            if answered.committed is not None:
                response = answered.committed
                responses.append(response)
                with open_committed_use(rules.context, response, target) as play_settlement:
                    response_uses.append(play_settlement.use)
                    await rules._discard_cards(
                        response.logical.materials,
                        target,
                        summary="Evade settled to discard",
                    )
            elif answered.virtual_use is not None:
                response_uses.append(answered.virtual_use)
        evaded = evades_completed == evade_requirement
    response = responses[0] if responses else None
    response_use = response_uses[0] if response_uses else None
    bagua = bagua_judgments[0] if bagua_judgments else None
    if invalidated_by is None and evaded:
        await rules._signal_rule_event(
            SLASH_EVADED,
            subject=target,
            card_use=settlement.use.id,
            card_effect=effect.id,
        )
        forced = await rules._resolve_guan_shi_axe(user, target, weapon)
        if forced is not None:
            discarded_cards, recovery, can_force_damage = forced
            if not can_force_damage:
                return BasicUseOutcome(
                    BasicUseStatus.EVADED,
                    user,
                    (target,),
                    settlement.committed,
                    settlement.use,
                    (effect,),
                    response=response,
                    responses=tuple(responses),
                    wine_bonus=wine_bonus,
                    response_use=response_use,
                    response_uses=tuple(response_uses),
                    bagua=bagua,
                    bagua_judgments=tuple(bagua_judgments),
                    nature_changed_by=nature_changed_by,
                    forced_by="贯石斧",
                    discarded_cards=discarded_cards,
                    recovery=recovery,
                    evaded=evaded,
                    cixiong_swords=cixiong,
                    evade_requirement=evade_requirement,
                )
            weapon_bonus = 0
            if weapon is not None and weapon.empty_hand_slash_bonus and not state.hand(target):
                weapon_bonus = weapon.empty_hand_slash_bonus
            resolution = await rules._deal_production_damage(
                user,
                target,
                amount + weapon_bonus,
                nature=nature,
                card=causal_source_card,
                source_effect=effect.id,
            )
            damage = resolution.outcome
            discarded_mount = resolution.discarded_mount
            outcome = BasicUseOutcome(
                BasicUseStatus.DAMAGED,
                user,
                (target,),
                settlement.committed,
                settlement.use,
                (effect,),
                damage=damage,
                response=response,
                responses=tuple(responses),
                wine_bonus=wine_bonus,
                response_use=response_use,
                response_uses=tuple(response_uses),
                bagua=bagua,
                bagua_judgments=tuple(bagua_judgments),
                weapon_bonus=weapon_bonus,
                discarded_mount=discarded_mount,
                nature_changed_by=nature_changed_by,
                forced_by="贯石斧",
                discarded_cards=discarded_cards,
                recovery=recovery,
                evaded=evaded,
                cixiong_swords=cixiong,
                evade_requirement=evade_requirement,
            )
        else:
            follow_up = await _resolve_qinglong_blade_follow_up(
                rules,
                permission=request.permission,
                user=user,
                target=target,
                weapon=weapon,
                source_card=causal_source_card,
                source_use=settlement.use.id,
                source_effect=effect.id,
            )
            outcome = BasicUseOutcome(
                BasicUseStatus.EVADED,
                user,
                (target,),
                settlement.committed,
                settlement.use,
                (effect,),
                response=response,
                responses=tuple(responses),
                wine_bonus=wine_bonus,
                response_use=response_use,
                response_uses=tuple(response_uses),
                bagua=bagua,
                bagua_judgments=tuple(bagua_judgments),
                nature_changed_by=nature_changed_by,
                evaded=evaded,
                follow_up_slash=follow_up,
                cixiong_swords=cixiong,
                evade_requirement=evade_requirement,
            )
    elif invalidated_by is None:
        resolution = await rules._deal_production_damage(
            user,
            target,
            amount,
            nature=nature,
            card=causal_source_card,
            source_effect=effect.id,
        )
        damage = resolution.outcome
        weapon_bonus = resolution.guding_bonus
        if weapon_bonus:
            damage = replace(damage, requested=damage.requested + weapon_bonus)
        prevention = resolution.hanbing_prevention if damage.prevented else None
        if prevention is not None:
            discarded_cards, recovery = prevention
            outcome = BasicUseOutcome(
                BasicUseStatus.PREVENTED,
                user,
                (target,),
                settlement.committed,
                settlement.use,
                (effect,),
                recovery=recovery,
                wine_bonus=wine_bonus,
                response=response,
                responses=tuple(responses),
                response_use=response_use,
                response_uses=tuple(response_uses),
                bagua=bagua,
                bagua_judgments=tuple(bagua_judgments),
                prevented_by="寒冰剑",
                discarded_cards=discarded_cards,
                nature_changed_by=nature_changed_by,
                evaded=evaded,
                cixiong_swords=cixiong,
                evade_requirement=evade_requirement,
            )
        else:
            discarded_mount = resolution.discarded_mount
            outcome = BasicUseOutcome(
                BasicUseStatus.DAMAGED,
                user,
                (target,),
                settlement.committed,
                settlement.use,
                (effect,),
                damage=damage,
                wine_bonus=wine_bonus,
                response=response,
                responses=tuple(responses),
                response_use=response_use,
                response_uses=tuple(response_uses),
                bagua=bagua,
                bagua_judgments=tuple(bagua_judgments),
                weapon_bonus=weapon_bonus,
                discarded_mount=discarded_mount,
                nature_changed_by=nature_changed_by,
                evaded=evaded,
                cixiong_swords=cixiong,
                evade_requirement=evade_requirement,
            )
    return outcome


async def _settle_slash_target(
    rules: ClosedPlayRules,
    request: UseCardRequest,
    settlement: CardUseSettlement,
    *,
    target: PlayerId,
    order: int = 0,
    wine_bonus: int,
    amount: int,
    nature: DamageNature,
    state: GameState,
    evade_requirement: int,
    cixiong: CixiongSwordsEffect | None,
) -> BasicUseOutcome:
    user = request.user
    actor = state.players.get(user)
    weapon = (
        equipped_production_weapon(state, user)
        if actor is not None and actor.alive and actor.health > 0
        else None
    )
    with settlement.effect(target=target, order=order) as effect:
        try:
            if target not in state.players or not state.players[target].alive:
                return BasicUseOutcome(
                    BasicUseStatus.UNAVAILABLE,
                    user,
                    (target,),
                    settlement.committed,
                    settlement.use,
                    (effect,),
                    wine_bonus=wine_bonus,
                    evade_requirement=evade_requirement,
                )
            return await _resolve_slash_effect(
                rules,
                request,
                settlement,
                effect,
                target=target,
                weapon=weapon,
                wine_bonus=wine_bonus,
                amount=amount,
                nature=nature,
                state=state,
                evade_requirement=evade_requirement,
                cixiong=cixiong,
            )
        finally:
            await rules._signal_rule_event(
                SLASH_TARGET_EFFECT_SETTLED,
                subject=target,
                card_use=settlement.use.id,
                card_effect=effect.id,
            )


@dataclass(frozen=True, slots=True)
class _SlashPlan:
    """Facts shared by ordinary, forced and multiple-target Slashes."""

    effect_per_target: ClassVar[bool] = True

    rules: ClosedPlayRules
    request: UseCardRequest
    materials: tuple[CardId, ...]
    wine_bonus: int
    charge_commit: Callable[[], None] | None
    sword_choices: tuple[tuple[int, CixiongSwordsEffect], ...] = field(default=(), kw_only=True)

    def declaration_step(self, settlement: CardUseSettlement) -> ActorStep:
        """A fan changes the effective use once, without a second commitment."""

        rules = self.rules
        user = self.request.user

        def eligible() -> bool:
            if settlement.use.logical.name != SLASH or not rules._state.players[user].alive:
                return False
            weapon = equipped_production_weapon(rules._state, user)
            return weapon is not None and weapon.changes_normal_slash_to_fire

        async def resolve(event: GameEvent) -> None:
            if await rules.context.confirm(
                user,
                "是否发动【朱雀羽扇】将普通【杀】改为火【杀】？",
                reason="standard_military.weapon/zhuque_fan",
                accept_label="发动朱雀羽扇",
                decline_label="不发动",
            ):
                rules.context.card_uses._change_declared_face(
                    settlement, FIRE_SLASH, source="朱雀羽扇"
                )
                event.payload["modifier_equipment"] = equipped_production_weapon_card(
                    rules._state, user
                )
                event.payload["effective_name"] = FIRE_SLASH
                event.payload["changed_by"] = "朱雀羽扇"

        return ActorStep(rules.context.queries.turn_order(), eligible, resolve)

    def specification_step(
        self, settlement: CardUseSettlement, order: int, update: Callable[[Self], None]
    ) -> ActorStep:
        """Run the live weapon after the user's skills, before later seats."""

        rules = self.rules
        user = self.request.user
        target = settlement.targets[order]
        state = rules._state

        def eligible() -> bool:
            actor, victim = state.players[user], state.players[target]
            if not actor.alive or not victim.alive:
                return False
            weapon = equipped_production_weapon(state, user)
            return weapon is not None and (
                weapon.ignores_target_armor
                or (
                    weapon.sex_difference_choice
                    and {actor.gender, victim.gender} == {"male", "female"}
                )
            )

        async def resolve(event: GameEvent) -> None:
            weapon = equipped_production_weapon(state, user)
            if weapon is None:
                return
            if weapon.ignores_target_armor:
                await rules._apply_slash_armor_disable(
                    user, target, weapon, source_effect=CardEffectId(event.payload["card_effect"])
                )
            else:
                result = await _resolve_cixiong_swords(
                    rules, user=user, target=target, weapon=weapon
                )
                if result is not None:
                    update(replace(self, sword_choices=(*self.sword_choices, (order, result))))

        return ActorStep(rules.context.queries.turn_order(), eligible, resolve)


@dataclass(frozen=True, slots=True)
class SlashUsePlan(_SlashPlan):
    """Prepared one-target Slash use sharing normal and forced resolution."""

    target: PlayerId
    evade_requirement: int | None = None

    @property
    def on_commit(self) -> Callable[[], None] | None:
        return self.charge_commit

    def capture_target_specification(self, settlement: CardUseSettlement) -> SlashUsePlan:
        """Freeze 无双① and similar immediate requirements before target-after."""

        if self.evade_requirement is not None:
            return self
        return replace(
            self,
            evade_requirement=self.rules.context.queries.slash_evade_count(
                self.request.user, card_use=settlement.use.id
            ),
        )

    async def resolve(self, settlement: CardUseSettlement) -> BasicUseOutcome:
        """Settle the Slash inside the shared ``use_card`` settlement."""

        rules = self.rules
        user = self.request.user
        targets = settlement.targets
        if len(targets) != 1:
            msg = "a single-target Slash settlement must retain exactly one live target"
            raise rules.violation(msg)
        target = targets[0]
        evade_requirement = self.evade_requirement
        if evade_requirement is None:
            evade_requirement = rules.context.queries.slash_evade_count(
                user, card_use=settlement.use.id
            )
        outcome = await _settle_slash_target(
            rules,
            self.request,
            settlement,
            target=target,
            wine_bonus=self.wine_bonus,
            amount=1 + self.wine_bonus,
            nature=slash_nature(settlement.use.logical.name),
            state=rules._state,
            evade_requirement=evade_requirement,
            cixiong=dict(self.sword_choices).get(0),
        )
        if outcome.status is BasicUseStatus.INVALIDATED:
            await rules._settle_committed_materials(
                settlement.committed,
                user,
                summary="Slash invalidated by armor and settled to discard",
            )
        elif outcome.status is BasicUseStatus.EVADED:
            await rules._settle_committed_materials(
                settlement.committed,
                user,
                summary="Slash evaded and settled to discard",
            )
        elif outcome.status is BasicUseStatus.PREVENTED:
            await rules._settle_committed_materials(
                settlement.committed,
                user,
                summary="Slash damage prevented and settled to discard",
            )
        else:
            await rules._settle_committed_materials(
                settlement.committed,
                user,
                summary="Slash damage settled; card to discard",
            )
        return outcome


@dataclass(frozen=True, slots=True)
class MultiTargetSlashOutcome:
    """Typed observation of one Slash use resolved against several targets."""

    targets: tuple[PlayerId, ...]
    committed: CommittedCard
    use: CardUse
    effects: tuple[CardEffect, ...]
    results: tuple[BasicUseOutcome, ...]


@dataclass(frozen=True, slots=True)
class MultiTargetSlashUsePlan(_SlashPlan):
    """Prepared multi-target Slash use resolved target by target."""

    targets: tuple[PlayerId, ...]
    evade_requirements: tuple[int, ...] | None = None

    @property
    def on_commit(self) -> Callable[[], None] | None:
        return self.charge_commit

    def capture_target_specification(
        self, settlement: CardUseSettlement
    ) -> MultiTargetSlashUsePlan:
        """Freeze one requirement per surviving target before target-after triggers."""

        if self.evade_requirements is not None:
            return self
        requirement = self.rules.context.queries.slash_evade_count(
            self.request.user, card_use=settlement.use.id
        )
        return replace(
            self,
            evade_requirements=tuple(requirement for _target in settlement.targets),
        )

    async def resolve(self, settlement: CardUseSettlement) -> MultiTargetSlashOutcome:
        rules = self.rules
        request = self.request
        user = request.user
        # All targets are specified before the first effect settles. Wushuang
        # and analogous future modifiers therefore contribute one immutable
        # requirement per target; losing the source grant later in the same
        # multi-target use does not rewrite already-applied requirements.
        targets = settlement.targets
        captured = self.evade_requirements
        if captured is None or len(captured) != len(targets):
            requirement = rules.context.queries.slash_evade_count(user, card_use=settlement.use.id)
            captured = tuple(requirement for _target in targets)
        evade_requirements = list(captured)
        results: list[BasicUseOutcome] = []
        resolved: list[PlayerId] = []
        for order, target in enumerate(targets):
            outcome = await _settle_slash_target(
                rules,
                request,
                settlement,
                target=target,
                order=order,
                wine_bonus=self.wine_bonus,
                amount=1 + self.wine_bonus,
                nature=slash_nature(settlement.use.logical.name),
                state=rules._state,
                evade_requirement=evade_requirements[order],
                cixiong=dict(self.sword_choices).get(order),
            )
            results.append(outcome)
            resolved.append(target)
            if identity_victory(rules.runtime) is not None:
                break
        await rules._settle_committed_materials(
            settlement.committed,
            user,
            summary="Slash resolved against multiple targets; card to discard",
        )
        return MultiTargetSlashOutcome(
            targets=tuple(resolved),
            committed=settlement.committed,
            use=settlement.use,
            effects=tuple(settlement.effects),
            results=tuple(results),
        )


def _extra_slash_target_limit(
    state: GameState,
    player: PlayerId,
    materials: tuple[CardId, ...],
    weapon: EquippedWeapon | None,
) -> int:
    if weapon is None or weapon.extra_slash_targets <= 0 or not materials:
        return 0
    if set(materials) != set(state.hand(player)):
        return 0
    return weapon.extra_slash_targets


def _slash_target_sets(
    state: GameState,
    player: PlayerId,
    targets: tuple[PlayerId, ...],
    *,
    materials: tuple[CardId, ...],
) -> tuple[tuple[PlayerId, ...], ...]:
    """Return legal single-target tuples and eligible multi-target combinations."""

    requests: list[tuple[PlayerId, ...]] = [(target,) for target in targets]
    weapon = equipped_production_weapon(state, player)
    extra = _extra_slash_target_limit(state, player, materials, weapon)
    if extra:
        for size in range(2, min(len(targets), 1 + extra) + 1):
            requests.extend(combinations(targets, size))
    return tuple(requests)


@dataclass(frozen=True, slots=True)
class SlashCardRule:
    """Shared Slash card-use rule for normal and forced uses."""

    def accepts(self, name: str) -> bool:
        return name in SLASH_FACES

    def propose(self, rules: ClosedPlayRules, player: PlayerId) -> tuple[UseCardRequest, ...]:
        """Propose every physical Slash/target pair from the player's hand."""

        state = rules._state
        actor = state.players.get(player)
        if actor is None or not actor.alive or actor.health <= 0:
            return ()
        targets = tuple(
            target
            for target in rules.context.queries.living_order(start=player)
            if target != player and state.players[target].health > 0
        )
        if not targets:
            return ()
        requests: list[UseCardRequest] = []
        for card in state.hand(player):
            face = state.cards[card].name
            if face not in SLASH_FACES:
                continue
            for legal_targets in _slash_target_sets(state, player, targets, materials=(card,)):
                requests.append(
                    UseCardRequest(
                        user=player,
                        name=face,
                        materials=(card,),
                        targets=legal_targets,
                        reason=f"standard_military.basic/use-Slash:{face}",
                    )
                )
        triggers = rules.runtime.triggers
        if callable(getattr(triggers, "virtual_cards", None)) or callable(
            getattr(triggers, "virtual_cards_with_context", None)
        ):
            for virtual in virtual_card_offers(
                triggers,
                state,
                player,
                "play",
                view_as=ViewAsContext.proactive(),
            ):
                if (
                    virtual.name not in SLASH_FACES
                    or (
                        virtual.source_equipment is None
                        and (virtual.source_skill is None or virtual.source_instance is None)
                    )
                    or (
                        virtual.source_equipment is not None
                        and (
                            virtual.source_skill is not None or virtual.source_instance is not None
                        )
                    )
                ):
                    continue
                for legal_targets in _slash_target_sets(
                    state, player, targets, materials=virtual.materials
                ):
                    requests.append(
                        UseCardRequest(
                            user=player,
                            name=virtual.name,
                            materials=virtual.materials,
                            targets=legal_targets,
                            source_skill=virtual.source_skill,
                            source_instance=virtual.source_instance,
                            source_equipment=virtual.source_equipment,
                            permission=virtual.permission,
                            rule_effects=virtual.rule_effects,
                            reason=f"standard_military.basic/use-Slash:{virtual.name}",
                        )
                    )
        return tuple(requests)

    def plan(
        self, rules: ClosedPlayRules, request: UseCardRequest
    ) -> SlashUsePlan | MultiTargetSlashUsePlan:
        state = rules._state
        user = request.user
        if request.name not in SLASH_FACES:
            msg = f"this use does not accept the physical card face {request.name!r}"
            raise rules.violation(msg)
        if request.operation is not CardOperation.USE:
            msg = "Slash card use requires the USE operation"
            raise rules.violation(msg)
        rules._require_active_identity_game()
        converted = request.source_skill is not None or request.source_equipment is not None
        if request.committed is None:
            rules._require_supported_table()
            if converted:
                if request.source_equipment is None and request.source_instance is None:
                    msg = "converted card needs both source_skill and source_instance"
                    raise rules.violation(msg)
                if not request.permission.waives(UseWaiver.PLAY_PHASE):
                    rules._require_play_actor(user)
                else:
                    actor = state.players.get(user)
                    if actor is None or not actor.alive or actor.health <= 0:
                        msg = "only a living player with positive health may use a card"
                        raise rules.violation(msg)
                try:
                    commit = CommitCard(
                        player=user,
                        name=request.name,
                        materials=request.materials,
                        operation=request.operation,
                        source_skill=request.source_skill,
                        source_instance=request.source_instance,
                        source_equipment=request.source_equipment,
                        reason=request.reason,
                        _view_as_context=request.view_as_context,
                    )
                    if not commit.available(rules.context):
                        msg = "converted card is not a currently offered view-as use"
                        raise rules.violation(msg)
                    logical_face = commit.preview(rules.context).face
                except (RuleViolation, ValueError) as error:
                    raise rules.violation(str(error)) from None
                materials = request.materials
            else:
                if len(request.materials) != 1:
                    msg = "Slash use needs exactly one physical material"
                    raise rules.violation(msg)
                card = request.materials[0]
                if not request.permission.waives(UseWaiver.PLAY_PHASE):
                    rules._require_play_card(user, card, frozenset((request.name,)))
                else:
                    actor = state.players.get(user)
                    if actor is None or not actor.alive or actor.health <= 0:
                        msg = "only a living player with positive health may use a card"
                        raise rules.violation(msg)
                    if card not in state.cards:
                        msg = f"unknown physical card {card!r}"
                        raise rules.violation(msg)
                    if card not in state.hand(user):
                        msg = "the physical card is not in the user's hand"
                        raise rules.violation(msg)
                    if state.cards[card].name != request.name:
                        actual = state.cards[card].name
                        msg = f"this use does not accept the physical card face {actual!r}"
                        raise rules.violation(msg)
                logical_face = CardFace(
                    request.name,
                    state.cards[card].suit,
                    state.cards[card].rank,
                )
                materials = request.materials
        else:
            actor = state.players.get(user)
            if actor is None or not actor.alive or actor.health <= 0:
                msg = "only a living player with positive health may use a card"
                raise rules.violation(msg)
            if not request.permission.waives(UseWaiver.PLAY_PHASE) and state.current_player != user:
                msg = "card use requires the user's own entered play phase"
                raise rules.violation(msg)
            if (
                not request.permission.waives(UseWaiver.PLAY_PHASE)
                and state.current_phase != "play"
            ):
                msg = "card use requires the user's own entered play phase"
                raise rules.violation(msg)
            if not converted and len(request.materials) != 1:
                msg = "Slash use needs exactly one physical material"
                raise rules.violation(msg)
            logical_face = request.committed.logical.face
            materials = request.materials
        if not request.targets:
            msg = "Slash must target at least one other living player"
            raise rules.violation(msg)
        if len(set(request.targets)) != len(request.targets):
            msg = "Slash targets must be distinct"
            raise rules.violation(msg)
        if logical_face.color_resolved is False:
            for target in request.targets:
                has_renwang = any(
                    state.cards[card].name == RENWANG_SHIELD
                    for card in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, target))
                )
                if has_renwang:
                    msg = "Slash needs an explicit effective color when the target has 仁王盾"
                    raise rules.violation(msg)
        weapon = equipped_production_weapon(state, user)
        extra_targets = 0
        if request.committed is None:
            extra_targets = _extra_slash_target_limit(state, user, materials, weapon)
        max_targets = 1 + extra_targets
        if len(request.targets) > max_targets:
            if extra_targets == 0:
                msg = (
                    "Slash may target multiple players only with an eligible "
                    "方天画戟 last-hand-card use"
                )
            else:
                msg = f"Slash may target at most {max_targets} players in this use"
            raise rules.violation(msg)
        for target in request.targets:
            target_state = state.players.get(target)
            if target_state is None or not target_state.alive or target_state.health <= 0:
                msg = "Slash target must be another living player with positive health"
                raise rules.violation(msg)
            if target == user:
                msg = "Slash target must be another living player with positive health"
                raise rules.violation(msg)
            if not request.permission.waives(
                UseWaiver.TARGET_RANGE
            ) and not rules.context.queries.in_attack_range(user, target):
                attack_range = rules.context.queries.attack_range(user)
                if attack_range == 1:
                    msg = "target is outside the base attack range one of this slice"
                else:
                    msg = f"target is outside the attack range {attack_range} of this slice"
                raise rules.violation(msg)
        if len(request.targets) > 1:
            selected = set(request.targets)
            action_order = tuple(
                target
                for target in rules.context.queries.living_order(start=user)
                if target in selected
            )
            if request.targets != action_order:
                msg = "multi-target Slash targets must follow action order after the user"
                raise rules.violation(msg)
        wine_bonus = 0
        track_use_limit = not request.permission.waives(UseWaiver.USE_LIMIT)
        track_wine = not request.permission.waives(UseWaiver.WINE)
        if track_use_limit:
            slash_limit = rules.context.queries.use_limit(user, SLASH)
            if (
                slash_limit is not None
                and _usage_mark(rules, user, "slash_used", phase_scoped=True) >= slash_limit
            ):
                msg = "this player has already used a Slash in this play phase"
                raise rules.violation(msg)
        if track_wine:
            wine_bonus = (
                1 if _usage_mark(rules, user, "wine_pending") == state.turn_number + 1 else 0
            )

        def charge_commit() -> None:
            if track_use_limit:
                _set_usage_mark(
                    rules,
                    user,
                    "slash_used",
                    _usage_mark(rules, user, "slash_used", phase_scoped=True) + 1,
                    phase_scoped=True,
                )
            if track_wine and wine_bonus:
                _set_usage_mark(rules, user, "wine_pending", 0)

        charge = (
            _trusted_commit_hook(charge_commit)
            if track_use_limit or (track_wine and wine_bonus)
            else None
        )
        if len(request.targets) > 1:
            return MultiTargetSlashUsePlan(
                rules=rules,
                request=request,
                targets=request.targets,
                materials=materials,
                wine_bonus=wine_bonus,
                charge_commit=charge,
            )
        return SlashUsePlan(
            rules=rules,
            request=request,
            target=request.targets[0],
            materials=materials,
            wine_bonus=wine_bonus,
            charge_commit=charge,
        )


SLASH_CARD_RULE = SlashCardRule()


@dataclass(frozen=True, slots=True)
class WineUsePlan:
    """Prepared physical method-1 Wine use through the shared entry."""

    rules: ClosedPlayRules
    request: UseCardRequest
    card: CardId
    charge_commit: Callable[[], None] | None

    @property
    def on_commit(self) -> Callable[[], None] | None:
        return self.charge_commit

    async def resolve(self, settlement: CardUseSettlement) -> BasicUseOutcome:
        rules = self.rules
        user = self.request.user
        if settlement.targets != (user,):
            msg = "Wine settlement must retain its user as sole target"
            raise rules.violation(msg)
        card = self.card
        with settlement.effect(target=user) as effect:
            pass
        await rules._discard(card, user, summary="Wine used; next Slash base damage +1")
        return BasicUseOutcome(
            BasicUseStatus.WINE_ARMED,
            user,
            (user,),
            settlement.committed,
            settlement.use,
            (effect,),
            wine_bonus=1,
        )


@dataclass(frozen=True, slots=True)
class WineCardRule:
    """Shared Wine card-use rule for method-1 play-phase usage."""

    def accepts(self, name: str) -> bool:
        return name == WINE

    def propose(self, rules: ClosedPlayRules, player: PlayerId) -> tuple[UseCardRequest, ...]:
        state = rules._state
        actor = state.players.get(player)
        if actor is None or not actor.alive or actor.health <= 0:
            return ()
        requests: list[UseCardRequest] = []
        for card in state.hand(player):
            if state.cards[card].name != WINE:
                continue
            requests.append(
                UseCardRequest(
                    user=player,
                    name=WINE,
                    materials=(card,),
                    targets=(player,),
                    reason="standard_military.basic/use-Wine",
                )
            )
        return tuple(requests)

    def plan(self, rules: ClosedPlayRules, request: UseCardRequest) -> WineUsePlan:
        if request.committed is not None:
            msg = "Wine use must be a fresh commitment"
            raise rules.violation(msg)
        if request.operation is not CardOperation.USE:
            msg = "Wine card use requires the USE operation"
            raise rules.violation(msg)
        rules._require_supported_table()
        if len(request.materials) != 1:
            msg = "Wine use needs exactly one physical material"
            raise rules.violation(msg)
        if request.targets != (request.user,):
            msg = "Wine use must target its user"
            raise rules.violation(msg)
        user = request.user
        card = request.materials[0]
        rules._require_play_card(user, card, frozenset((request.name,)))
        wine_limit = rules.context.queries.use_limit(user, WINE)
        if wine_limit is not None and _usage_mark(rules, user, "wine_used") >= wine_limit:
            msg = "this player has already used Wine method 1 this turn"
            raise rules.violation(msg)

        def charge_commit() -> None:
            _set_usage_mark(rules, user, "wine_used", _usage_mark(rules, user, "wine_used") + 1)
            _set_usage_mark(rules, user, "wine_pending", rules._state.turn_number + 1)

        return WineUsePlan(rules, request, card, _trusted_commit_hook(charge_commit))


WINE_CARD_RULE = WineCardRule()


@dataclass(frozen=True, slots=True)
class PeachUsePlan:
    """Prepared physical play-phase Peach use through the shared entry."""

    rules: ClosedPlayRules
    request: UseCardRequest
    card: CardId

    @property
    def on_commit(self) -> Callable[[], None] | None:
        return None

    async def resolve(self, settlement: CardUseSettlement) -> BasicUseOutcome:
        rules = self.rules
        user = self.request.user
        if settlement.targets != (user,):
            msg = "Peach settlement must retain its user as sole target"
            raise rules.violation(msg)
        card = self.card
        with settlement.effect(target=user) as effect:
            recovery = await rules.context.recover_health(
                user,
                1,
                reason="standard_military.basic/Peach recovery",
                actor=user,
                card_name=PEACH,
            )
        await rules._discard(card, user, summary="Peach recovery settled; card to discard")
        return BasicUseOutcome(
            BasicUseStatus.RECOVERED,
            user,
            (user,),
            settlement.committed,
            settlement.use,
            (effect,),
            recovery=recovery,
        )


@dataclass(frozen=True, slots=True)
class PeachCardRule:
    """Shared Peach card-use rule for play-phase self-recovery."""

    def accepts(self, name: str) -> bool:
        return name == PEACH

    def propose(self, rules: ClosedPlayRules, player: PlayerId) -> tuple[UseCardRequest, ...]:
        state = rules._state
        actor = state.players.get(player)
        if actor is None or not actor.alive or actor.health <= 0:
            return ()
        requests: list[UseCardRequest] = []
        for card in state.hand(player):
            if state.cards[card].name != PEACH:
                continue
            requests.append(
                UseCardRequest(
                    user=player,
                    name=PEACH,
                    materials=(card,),
                    targets=(player,),
                    reason="standard_military.basic/use-Peach",
                )
            )
        return tuple(requests)

    def plan(self, rules: ClosedPlayRules, request: UseCardRequest) -> PeachUsePlan:
        if request.committed is not None:
            msg = "Peach play must be a fresh commitment"
            raise rules.violation(msg)
        if request.operation is not CardOperation.USE:
            msg = "Peach card use requires the USE operation"
            raise rules.violation(msg)
        rules._require_supported_table()
        if len(request.materials) != 1:
            msg = "Peach use needs exactly one physical material"
            raise rules.violation(msg)
        if request.targets != (request.user,):
            msg = "Peach use must target its user"
            raise rules.violation(msg)
        user = request.user
        card = request.materials[0]
        rules._require_play_card(user, card, frozenset((request.name,)))
        player = rules._state.players[user]
        if player.health >= player.max_health:
            msg = "play-phase Peach requires a wounded user"
            raise rules.violation(msg)
        return PeachUsePlan(rules, request, card)


PEACH_CARD_RULE = PeachCardRule()


class BasicCardRules(ClosedPlayRules):
    """Execute only the documented play-phase basic slice on one runtime.

    The object holds no shadow game state: every query and mutation goes
    through the runtime, ``RuleContext``, and the shared commitment kernel.
    Use counts live in engine marks scoped by player, turn id and rule key.
    Callers must not concurrently run two actions for the same runtime.
    """

    violation = BasicRuleViolation
    namespace = "standard_military.basic"

    def _mark(self, user: PlayerId, key: str) -> int:
        return self.runtime.mark(user, USAGE_NAMESPACE, f"{key}:{self._state.turn_number}:{user}")

    def _set_mark(self, user: PlayerId, key: str, value: int) -> None:
        self.runtime.set_mark(
            user, USAGE_NAMESPACE, f"{key}:{self._state.turn_number}:{user}", value
        )

    async def use_slash(self, user: PlayerId, card: CardId, target: PlayerId) -> BasicUseOutcome:
        """Use one physical Slash through the shared ``use_card`` entry.

        This convenience method only derives the logical Slash face from the
        physical card and builds a normal ``UseCardRequest``; legality, commit
        bookkeeping and effect settlement all live in ``SlashCardRule``.
        """

        state = self._state
        if isinstance(card, bool) or not isinstance(card, int) or card not in state.cards:
            msg = f"unknown physical card {card!r}"
            raise BasicRuleViolation(msg)
        face = state.cards[card].name
        if face not in SLASH_FACES:
            msg = f"this use does not accept the physical card face {face!r}"
            raise BasicRuleViolation(msg)
        request = UseCardRequest(
            user=user,
            name=face,
            materials=(card,),
            targets=(target,),
            reason=f"standard_military.basic/use-Slash:{face}",
        )
        execution = await use_card(self, request)
        outcome = execution.outcome
        if not isinstance(outcome, BasicUseOutcome):
            msg = "Slash card rule returned an unexpected outcome"
            raise BasicRuleViolation(msg)
        return outcome

    async def use_slash_targets(
        self, user: PlayerId, card: CardId, targets: tuple[PlayerId, ...]
    ) -> MultiTargetSlashOutcome:
        """Use one physical Slash against several targets through ``use_card``.

        The shared Slash rule requires at least two action-ordered distinct
        targets and an eligible 方天画戟 last-hand-card condition; legality and
        settlement remain in ``SlashCardRule``.
        """

        state = self._state
        if isinstance(card, bool) or not isinstance(card, int) or card not in state.cards:
            msg = f"unknown physical card {card!r}"
            raise BasicRuleViolation(msg)
        face = state.cards[card].name
        if face not in SLASH_FACES:
            msg = f"this use does not accept the physical card face {face!r}"
            raise BasicRuleViolation(msg)
        if len(targets) < 2:
            msg = "multi-target Slash use needs at least two targets"
            raise BasicRuleViolation(msg)
        request = UseCardRequest(
            user=user,
            name=face,
            materials=(card,),
            targets=targets,
            reason=f"standard_military.basic/use-Slash:{face}",
        )
        execution = await use_card(self, request)
        outcome = execution.outcome
        if not isinstance(outcome, MultiTargetSlashOutcome):
            msg = "Slash card rule did not return a multi-target outcome"
            raise BasicRuleViolation(msg)
        return outcome

    async def use_wine(self, user: PlayerId, card: CardId) -> BasicUseOutcome:
        """Use physical Wine method 1 through the shared ``use_card`` entry."""

        request = UseCardRequest(
            user=user,
            name=WINE,
            materials=(card,),
            targets=(user,),
            reason="standard_military.basic/use-Wine",
        )
        execution = await use_card(self, request)
        outcome = execution.outcome
        if not isinstance(outcome, BasicUseOutcome):
            msg = "Wine card rule returned an unexpected outcome"
            raise BasicRuleViolation(msg)
        return outcome

    async def use_peach(self, user: PlayerId, card: CardId) -> BasicUseOutcome:
        """Use physical Peach through the shared ``use_card`` entry."""

        request = UseCardRequest(
            user=user,
            name=PEACH,
            materials=(card,),
            targets=(user,),
            reason="standard_military.basic/use-Peach",
        )
        execution = await use_card(self, request)
        outcome = execution.outcome
        if not isinstance(outcome, BasicUseOutcome):
            msg = "Peach card rule returned an unexpected outcome"
            raise BasicRuleViolation(msg)
        return outcome


__all__ = [
    "EVADE",
    "FIRE_SLASH",
    "PEACH",
    "PEACH_CARD_RULE",
    "SLASH",
    "SLASH_CARD_RULE",
    "SLASH_FACES",
    "SLASH_LIMIT",
    "THUNDER_SLASH",
    "USAGE_NAMESPACE",
    "WINE",
    "WINE_CARD_RULE",
    "WINE_LIMIT",
    "BasicCardRules",
    "BasicRuleViolation",
    "BasicUseOutcome",
    "BasicUseStatus",
    "CixiongChoice",
    "CixiongSwordsEffect",
    "MultiTargetSlashOutcome",
    "PeachCardRule",
    "SlashCardRule",
    "WineCardRule",
    "seat_distance",
    "slash_nature",
]
