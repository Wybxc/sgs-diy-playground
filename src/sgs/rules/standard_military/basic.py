"""Production execution slice for play-phase basic cards on the target deck.

This module is a rule-layer implementation, not part of the simulation
prototype and not an admission claim. It deliberately implements only the
rules below and rejects any table state or request outside them:

* a living player in their own entered ``play`` phase may use a physical
  ``杀``/``火杀``/``雷杀`` from hand against one other living player within
  base attack range one or an equipped supported weapon's range. All three
  faces share one use per turn in this slice unless an equipped 诸葛连弩
  removes the limit; no skill or converted card can alter it. The face selects the
  typed damage nature and requests one base damage, or two after method-1
  ``酒``. Only an actual physical ``闪`` played from the target's hand avoids
  it; target policy may decline. Otherwise typed damage is settled through the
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
  (skipping 藤甲's normal-Slash invalidation and gaining its fire bonus);
* method-1 ``酒`` and play-phase ``桃`` as described by the normalized
  ``sn=121`` specification follow the same commit-first path. Wine may be used
  once per turn and arms this turn's next committed Slash, even if that Slash
  is evaded. Peach requires a living wounded user and heals one.

Every effective card enters ``processing`` through the shared ``CommitCard``
operation and leaves for ``discard`` only when its own flow settles. No card
is moved or usage recorded when a pre-use legality check rejects. The slice
is intentionally closed over unimplemented rules: equipment outside
``PRODUCTION_EQUIPMENT_KINDS``, judgment-zone or removed-zone cards, any
granted skills, pending processing cards, converted uses, other cards and
multi-target responses are rejected. Dying skills, identity rewards and
victory windows are not part of the rescue slice. Those restrictions make
the narrow behavior executable and testable; they do not freeze S0 or count as
coverage of any complete card obligation.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.state import GameState
from sgs.rules.domain import (
    CardEffect,
    CardUse,
    CommittedCard,
    DamageNature,
    DamageOutcome,
    RecoveryOutcome,
    RuleViolation,
    open_committed_use,
    settle_card_use,
)
from sgs.rules.domain.rulequery import RuleQuery

from .armor import BaguaJudgment
from .capabilities import DAMAGE_PREVENTED, SLASH_EVADED, SLASH_TARGET_EFFECT_SETTLED
from .geometry import equipped_weapon
from .play import ClosedPlayRules, armor_invalidates_slash_card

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
    any 白银狮子 loss recovery those discards triggered. These are
    observations of this slice, not extra events.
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
        """Commit and settle one physical Slash against one adjacent living target.

        Base damage is one, plus one if this user armed method-1 Wine earlier in
        this turn. The limit is one Slash use per user per turn for all faces.
        Lethal damage invokes the injected production dying slice through the
        typed damage domain operation.
        """

        self._require_supported_table()
        face = self._require_play_card(user, card, SLASH_FACES)
        state = self._state
        target_state = state.players.get(target)
        if target_state is None or not target_state.alive or target_state.health <= 0:
            msg = "Slash target must be another living player with positive health"
            raise BasicRuleViolation(msg)
        if target == user:
            msg = "Slash target must be another living player with positive health"
            raise BasicRuleViolation(msg)
        weapon = equipped_weapon(state, user)
        attack_range = self.context.queries.attack_range(user)
        if self.context.queries.distance(user, target) > attack_range:
            if attack_range == 1:
                msg = "target is outside the base attack range one of this slice"
            else:
                msg = f"target is outside the attack range {attack_range} of this slice"
            raise BasicRuleViolation(msg)
        slash_limit = self.context.queries.use_limit(user, SLASH)
        if slash_limit is not None and self._mark(user, "slash_used") >= slash_limit:
            msg = "this player has already used a Slash this turn"
            raise BasicRuleViolation(msg)

        wine_bonus = 1 if self._mark(user, "wine_pending") == self._state.turn_number + 1 else 0
        amount = 1 + wine_bonus
        nature = _SLASH_NATURE[face]

        def charge_commit() -> None:
            # Commit-point bookkeeping: runs after the materials move and
            # before cards_moved/card_committed are dispatched, so no trigger
            # window observes an uncharged Slash use or an unconsumed Wine.
            self._set_mark(user, "slash_used", self._mark(user, "slash_used") + 1)
            if wine_bonus:
                self._set_mark(user, "wine_pending", 0)

        async with settle_card_use(
            self.context,
            player=user,
            name=face,
            materials=(card,),
            targets=(target,),
            reason=f"standard_military.basic/use-Slash:{face}",
            on_commit=charge_commit,
        ) as settlement:
            with settlement.effect(target=target) as effect:
                try:
                    self._apply_slash_armor_disable(user, target, weapon, source_effect=effect.id)
                    nature_changed_by: str | None = None
                    if weapon is not None and weapon.changes_normal_slash_to_fire and face == SLASH:
                        accepted = await self.context.confirm(
                            user,
                            "是否发动【朱雀羽扇】将普通【杀】改为火【杀】？",
                            reason="standard_military.weapon/zhuque_fan",
                            accept_label="发动朱雀羽扇",
                            decline_label="不发动",
                        )
                        if accepted:
                            nature = DamageNature.FIRE
                            nature_changed_by = "朱雀羽扇"
                    invalidated_by = armor_invalidates_slash_card(
                        self.context, target, card, nature=nature
                    )
                    answered = None
                    response: CommittedCard | None = None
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
                        )
                    else:
                        answered = await self._request_evade(
                            target,
                            prompt="是否打出一张【闪】抵消此【杀】？",
                            options_prompt="请选择要打出的【闪】",
                            reason="standard_military.basic/evade",
                            commit_reason="standard_military.basic/play-Evade",
                            source_card=card,
                            source_use=settlement.use.id,
                            source_effect=effect.id,
                        )
                        response = answered.committed
                    if invalidated_by is None and answered is not None and answered.evaded:
                        response_use = answered.virtual_use
                        if response is not None:
                            evade = response.logical.materials[0]
                            with open_committed_use(
                                self.context, response, target
                            ) as play_settlement:
                                response_use = play_settlement.use
                                await self._discard(
                                    evade, target, summary="Evade settled to discard"
                                )
                        self._signal_rule_event(
                            SLASH_EVADED,
                            subject=target,
                            card_use=settlement.use.id,
                            card_effect=effect.id,
                        )
                        forced = await self._resolve_guan_shi_axe(user, target, weapon)
                        if forced is not None:
                            discarded_cards, recovery = forced
                            weapon_bonus = 0
                            if (
                                weapon is not None
                                and weapon.empty_hand_slash_bonus
                                and not state.hand(target)
                            ):
                                weapon_bonus = weapon.empty_hand_slash_bonus
                            damage = await self._deal_production_damage(
                                user,
                                target,
                                amount + weapon_bonus,
                                nature=nature,
                                card=card,
                                source_effect=effect.id,
                            )
                            discarded_mount = await self._resolve_qilin_bow_mount_discard(
                                user, target, weapon, damage
                            )
                            outcome = BasicUseOutcome(
                                BasicUseStatus.DAMAGED,
                                user,
                                (target,),
                                settlement.committed,
                                settlement.use,
                                (effect,),
                                damage=damage,
                                response=response,
                                wine_bonus=wine_bonus,
                                response_use=response_use,
                                bagua=answered.bagua,
                                weapon_bonus=weapon_bonus,
                                discarded_mount=discarded_mount,
                                nature_changed_by=nature_changed_by,
                                forced_by="贯石斧",
                                discarded_cards=discarded_cards,
                                recovery=recovery,
                            )
                        else:
                            outcome = BasicUseOutcome(
                                BasicUseStatus.EVADED,
                                user,
                                (target,),
                                settlement.committed,
                                settlement.use,
                                (effect,),
                                response=response,
                                wine_bonus=wine_bonus,
                                response_use=response_use,
                                bagua=answered.bagua,
                                nature_changed_by=nature_changed_by,
                            )
                    elif invalidated_by is None and answered is not None:
                        prevention = await self._resolve_hanbing_sword_prevention(
                            user,
                            target,
                            weapon,
                            on_prevent=lambda: self._signal_rule_event(
                                DAMAGE_PREVENTED,
                                subject=target,
                                card_use=settlement.use.id,
                                card_effect=effect.id,
                            ),
                        )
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
                                bagua=answered.bagua,
                                prevented_by="寒冰剑",
                                discarded_cards=discarded_cards,
                                nature_changed_by=nature_changed_by,
                            )
                        else:
                            weapon_bonus = 0
                            if (
                                weapon is not None
                                and weapon.empty_hand_slash_bonus
                                and not state.hand(target)
                            ):
                                weapon_bonus = weapon.empty_hand_slash_bonus
                            damage = await self._deal_production_damage(
                                user,
                                target,
                                amount + weapon_bonus,
                                nature=nature,
                                card=card,
                                source_effect=effect.id,
                            )
                            discarded_mount = await self._resolve_qilin_bow_mount_discard(
                                user, target, weapon, damage
                            )
                            outcome = BasicUseOutcome(
                                BasicUseStatus.DAMAGED,
                                user,
                                (target,),
                                settlement.committed,
                                settlement.use,
                                (effect,),
                                damage=damage,
                                wine_bonus=wine_bonus,
                                bagua=answered.bagua,
                                weapon_bonus=weapon_bonus,
                                discarded_mount=discarded_mount,
                                nature_changed_by=nature_changed_by,
                            )
                finally:
                    self._signal_rule_event(
                        SLASH_TARGET_EFFECT_SETTLED,
                        subject=target,
                        card_use=settlement.use.id,
                        card_effect=effect.id,
                    )
            if outcome.status is BasicUseStatus.INVALIDATED:
                await self._discard(
                    card, user, summary="Slash invalidated by armor and settled to discard"
                )
            elif outcome.status is BasicUseStatus.EVADED:
                await self._discard(card, user, summary="Slash evaded and settled to discard")
            elif outcome.status is BasicUseStatus.PREVENTED:
                await self._discard(
                    card, user, summary="Slash damage prevented and settled to discard"
                )
            else:
                await self._discard(card, user, summary="Slash damage settled; card to discard")
            return outcome

    async def use_wine(self, user: PlayerId, card: CardId) -> BasicUseOutcome:
        """Use physical Wine method 1 once per turn and arm the next Slash."""

        self._require_supported_table()
        self._require_play_card(user, card, frozenset((WINE,)))
        wine_limit = self.context.queries.use_limit(user, WINE)
        if wine_limit is not None and self._mark(user, "wine_used") >= wine_limit:
            msg = "this player has already used Wine method 1 this turn"
            raise BasicRuleViolation(msg)

        def charge_commit() -> None:
            self._set_mark(user, "wine_used", self._mark(user, "wine_used") + 1)
            self._set_mark(user, "wine_pending", self._state.turn_number + 1)

        async with settle_card_use(
            self.context,
            player=user,
            name=WINE,
            materials=(card,),
            targets=(user,),
            reason="standard_military.basic/use-Wine",
            on_commit=charge_commit,
        ) as settlement:
            with settlement.effect(target=user) as effect:
                pass
            await self._discard(card, user, summary="Wine used; next Slash base damage +1")
            return BasicUseOutcome(
                BasicUseStatus.WINE_ARMED,
                user,
                (user,),
                settlement.committed,
                settlement.use,
                (effect,),
                wine_bonus=1,
            )

    async def use_peach(self, user: PlayerId, card: CardId) -> BasicUseOutcome:
        """Use physical Peach on the wounded living user in their own play phase."""

        self._require_supported_table()
        self._require_play_card(user, card, frozenset((PEACH,)))
        player = self._state.players[user]
        if player.health >= player.max_health:
            msg = "play-phase Peach requires a wounded user"
            raise BasicRuleViolation(msg)
        async with settle_card_use(
            self.context,
            player=user,
            name=PEACH,
            materials=(card,),
            targets=(user,),
            reason="standard_military.basic/use-Peach",
        ) as settlement:
            with settlement.effect(target=user) as effect:
                recovery = await self.context.recover_health(
                    user, 1, reason="standard_military.basic/Peach recovery", actor=user
                )
            await self._discard(card, user, summary="Peach recovery settled; card to discard")
            return BasicUseOutcome(
                BasicUseStatus.RECOVERED,
                user,
                (user,),
                settlement.committed,
                settlement.use,
                (effect,),
                recovery=recovery,
            )


__all__ = [
    "EVADE",
    "FIRE_SLASH",
    "PEACH",
    "SLASH",
    "SLASH_FACES",
    "SLASH_LIMIT",
    "THUNDER_SLASH",
    "USAGE_NAMESPACE",
    "WINE",
    "WINE_LIMIT",
    "BasicCardRules",
    "BasicRuleViolation",
    "BasicUseOutcome",
    "BasicUseStatus",
    "seat_distance",
    "slash_nature",
]
