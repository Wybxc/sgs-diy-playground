"""Production trick-use slice: eleven implemented tricks and nested 无懈可击.

This module is rule-layer production code on the real target deck and an
empty ``RuleBook``; it is not the simulation prototype and not an admission
claim. It implements only the following closed behavior:

* in their own entered ``play`` phase a living player may use a physical
  ``无中生有`` from hand when the draw pile already holds the two cards it
  draws. The trick is committed through the shared ``CommitCard`` kernel into
  the public processing zone. Before its effect, every living player
  (including the user) is asked once, starting at the current turn player in
  ascending living-seat order, whether to use one physical ``无懈可击`` from
  their own hand; players without one are not asked;
* an actual ``无懈可击`` commitment is itself a use whose target is the just
  committed card, so a fresh window opens immediately from the current turn
  player and the innermost commitment settles first. A ``无懈可击`` is
  effective only when no nested ``无懈可击`` canceled it; an effective
  outermost nullification cancels the trick, while an ineffective one lets it
  resolve. Every committed card leaves processing for discard when its own
  flow completes, innermost first;
* an uncanceled ``无中生有`` draws the real top two cards and a canceled one
  draws nothing. In both cases the physical trick leaves processing for
  discard only when its use flow finishes;
* a physical ``决斗`` against one other living player opens the same
  nullification window. An uncanceled Duel asks the target first and the two
  participants alternate: each is offered only their own held physical Slash
  faces (``杀``/``火杀``/``雷杀``) and may actually play one, which is
  committed as a separate ``CardOperation.PLAY`` and settles to discard
  before the other participant decides; a participant without one is not
  asked. The first participant who does not play keeps their hand and suffers
  one point of normal damage from the other participant, then the Duel
  settles to discard even when that damage was lethal. These plays are not
  Slash uses: they never touch the phase Slash limit or armed Wine, and Wine
  does not add to Duel damage;
* a physical ``南蛮入侵`` targets every other living player in seat order
  starting from the next living seat after the user (wrapping around). Each
  target gets its own pending ``CardEffect`` in that order; its own
  nullification window resolves before it, and an effective nullification
  cancels the effect for that target only. An uncanceled target is offered
  only their own held physical Slash faces and may actually play one
  (``CardOperation.PLAY``, committed into processing and discarded
  immediately, not a Slash use and not affected by Wine); otherwise the
  target keeps their hand and suffers one point of normal damage from the
  user. Later targets resolve even when an earlier target's damage is lethal
  and enters dying, and the physical trick settles to discard only after all
  targets finish;
* a physical ``万箭齐发`` targets every other living player in the same seat
  order as 南蛮入侵. Each target gets its own pending effect and nullification
  window; an uncanceled target is offered only their own held physical
  ``闪`` and may actually play one (``CardOperation.PLAY``, committed and
  discarded immediately), or else suffers one point of normal damage from
  the user. The same shared per-target resolution handles both response
  tricks; an equipped 八卦阵 first offers its optional judgment on the 万箭齐发
  Evade request exactly as on a Slash Evade request;
* a physical ``桃园结义`` targets every living player including the user, in
  living-seat order starting from the user. Each target gets its own pending
  ``CardEffect`` in that order and its own nullification window; an effective
  nullification cancels the healing for that target only. An uncanceled
  wounded target recovers one health through the recovery domain operation;
  an uncanceled target already at full health is not an error and simply
  recovers nothing. The trick settles to discard after every target finishes;
* a physical ``火攻`` targets one living player with positive health who holds
  at least one hand card (the user themself is allowed). Its single pending
  effect passes the nested 无懈可击 window first; an effective outermost
  nullification cancels it without any reveal or discard. Otherwise, if the
  target still holds a hand card, the target chooses one hand card and
  publicly reveals it through the domain reveal operation (``card_revealed``
  event, card stays in hand). If the target's hand was emptied by a
  nullification exchange, no reveal or cost happens and the outcome is
  ``NO_CARD``. The user may then decline or discard one own hand card of the
  revealed suit; discarding it deals one point of fire damage from the user to
  the target (entering production dying when lethal). The trick settles to
  discard after the effect (including any dying settlement) finishes;
* a physical ``五谷丰登`` targets every living player including the user, in
  living-seat order starting from the user. The top cards of the draw pile
  are revealed into the public processing zone, one per living player
  (requiring the draw pile to already hold that many cards). Each target gets
  its own pending ``CardEffect`` and nested 无懈可击 window; an effective
  nullification cancels that target's obtaining. Each uncanceled target then
  chooses one of the remaining revealed cards (public labels, mandatory when
  any remain) and gains it into hand. After all targets finish, any revealed
  cards not obtained are discarded and the trick itself settles to discard;
* a physical ``铁索连环`` chooses one or two distinct living players with
  positive health (including the user) as targets in the given order. The
  trick opens one pending effect per target and runs the nested 无懈可击
  window; an effective nullification cancels only that target's choice and
  leaves its chained status unchanged. Each uncanceled target chooses either
  to enter the chained status or to leave it; the choice is stored as the
  production chained mark in engine marks. Chained players later receiving
  positive fire or thunder damage propagate that same dealt amount and nature
  once to every other living chained player in living-seat order after the
  damaged player, then all chained marks are cleared;
* a physical ``铁索连环`` may instead be recast in the user's entered play
  phase: if the draw pile already has at least one card, the physical card is
  moved from hand to discard and the top card is drawn. Recast is not a card
  use or play, so it opens no ``CardUse``/``CardEffect`` identity or resolution
  frame, no nullification window and no decision, and leaves Slash/Wine usage
  marks unchanged;
* a physical ``借刀杀人`` targets one other living player with positive
  health who has one supported weapon equipped, plus a victim who is another
  living player with positive health within that target's current weapon
  attack range (using candidate mount-modified directed distance). After the
  nested 无懈可击 window, an effective outermost nullification cancels the
  trick with no Slash request and no weapon movement. Otherwise the target is
  offered their own physical Slash faces as a separate ``USE``; if the target
  actually uses one, it opens its own ``CardUse``/effect frames and resolves
  against the victim (whose equipped 仁王盾/藤甲 may invalidate the Slash
  unless the attacker's 青釭剑 ignores the victim's armor; otherwise its Evade
  request includes an equipped 八卦阵 unless ignored; an attacker's equipped
  朱雀羽扇 may change a normal Slash to fire before armor checks; damage uses
  the resulting Slash nature and the attacker's 古锭刀 handless target bonus,
  never the attacker's Wine or per-turn Slash limit; the attacker's 麒麟弓 may
  discard one victim mount after positive damage), then settles to discard. If
  the target declines or has no Slash, the equipped weapon card is moved
  into the user's hand instead. The trick settles to discard last;
* a physical ``过河拆桥`` targets one other living player with positive
  health who has at least one card in hand or in the equipment zone at
  commitment (no distance limit); ``顺手牵羊`` has the same target requirement
  at directed distance one (living-seat base distance with supported equipped
  mounts applied). Both open one pending effect and the same nested 无懈可击
  window; an effective outermost nullification cancels the trick without any
  area choice. Otherwise the user chooses one card from the target's hand or
  equipment zone through opaque options: each hand card has the identical
  hidden label ``目标的一张暗置手牌``, while each public equipment card has a
  ``装备区：<describe>`` label; ``过河拆桥`` discards the chosen card and
  ``顺手牵羊`` gains it into the user's hand. ``AreaTrickUseOutcome.chosen_area``
  records whether the card came from ``hand`` or ``equipment``; when a
  ``白银狮子`` leaves the target's equipment zone this way and the target is
  wounded, the target recovers one health and ``AreaTrickUseOutcome.recovery``
  records it. If a
  nullification exchange emptied both the target's hand and equipment zone
  after commitment, no choice is opened and the resolved trick settles with
  no card moved. The trick always settles to discard when its flow finishes.

The slice is closed over unimplemented rules: granted skills, equipment
outside ``PRODUCTION_EQUIPMENT_KINDS``, judgment-area and removed-zone cards
and a non-empty processing zone are rejected before commitment. Other tricks,
skills, different nullification
variants and recycling the discard pile when the draw pile is short are not
implemented.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from sgs.contracts.choice import ChoiceOption, Optional, Options
from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import (
    CardEffect,
    CardOperation,
    CardRequest,
    CardUse,
    CommittedCard,
    DamageNature,
    DamageOutcome,
    RecoveryOutcome,
    RuleViolation,
    describe,
)

from .armor import BaguaJudgment
from .basic import EVADE, SLASH_FACES, slash_nature
from .geometry import (
    EquippedWeapon,
    equipped_weapon,
    equipped_weapon_card,
)
from .play import (
    ClosedPlayRules,
    armor_invalidates_area_trick_card,
    armor_invalidates_slash_card,
    armor_loss_recovery,
    is_chained,
)

ARCHERY = "万箭齐发"
BORROW_SWORD = "借刀杀人"
DISMANTLE = "过河拆桥"
DUEL = "决斗"
FIRE_ATTACK = "火攻"
IRON_CHAIN = "铁索连环"
INSIGHT = "无中生有"
NULLIFY = "无懈可击"
PEACH_GARDEN = "桃园结义"
HARVEST = "五谷丰登"
SAVAGE = "南蛮入侵"
SNATCH = "顺手牵羊"
INSIGHT_DRAW = 2


class TrickRuleViolation(RuleViolation):
    """The requested trick use is illegal or outside this implemented slice."""


class TrickUseStatus(StrEnum):
    DAMAGED = "damaged"
    DISCARDED = "discarded"
    DRAWN = "drawn"
    GAINED = "gained"
    NO_CARD = "no_card"
    HARVESTED = "harvested"
    NULLIFIED = "nullified"
    REVEALED = "revealed"
    RESOLVED = "resolved"


class TrickCardArea(StrEnum):
    """Target area from which 过河拆桥/顺手牵羊 moved the chosen card."""

    HAND = "hand"
    EQUIPMENT = "equipment"


@dataclass(frozen=True, slots=True)
class NullificationUse:
    """One physical 无懈可击 committed against a pending card effect.

    ``effect`` is the nullification's own negation effect; its
    ``target_effect`` names the opposed effect (the original trick's effect
    or the immediately preceding 无懈可击's negation effect). ``effective`` is
    true only if no nested 无懈可击 canceled this use, so it took effect
    against that target effect. Entries in ``TrickUseOutcome.nullifications``
    are ordered by commitment, outer to inner; settlement and discard happen
    innermost first. This is a production slice observation, not a formal
    event or Outcome schema.
    """

    user: PlayerId
    card: CardId
    effect: CardEffect
    effective: bool


@dataclass(frozen=True, slots=True)
class DuelSlash:
    """One physical Slash face actually played (not used) during a Duel.

    ``use`` is the target-less ``CardUse`` identity opened for this ``PLAY``
    in its own ``card_use`` resolution frame under the Duel's effect frame.
    """

    player: PlayerId
    card: CardId
    use: CardUse


@dataclass(frozen=True, slots=True)
class TrickUseOutcome:
    """Typed observation of one completed production trick use.

    ``committed`` is the trick's shared commitment; ``use`` is the domain
    card-use identity opened for it and ``effects`` its per-target effects in
    settlement order. ``nullifications`` lists every actually committed
    无懈可击 in commitment order, including a chain that ultimately failed to
    cancel the trick; each entry's negation effect names the effect it opposed
    via ``target_effect``. ``drawn`` holds the real top cards for an
    uncanceled 无中生有 and is empty when the trick was canceled. ``damage`` is
    present for an uncanceled 决斗 and may belong to either participant;
    ``duel_slashes`` lists the physical Slashes actually played during that
    Duel in play order. These are observations of this slice, not a formal
    event or Outcome schema.
    """

    status: TrickUseStatus
    user: PlayerId
    targets: tuple[PlayerId, ...]
    committed: CommittedCard
    use: CardUse
    effects: tuple[CardEffect, ...] = ()
    drawn: tuple[CardId, ...] = ()
    nullifications: tuple[NullificationUse, ...] = ()
    damage: DamageOutcome | None = None
    duel_slashes: tuple[DuelSlash, ...] = ()


@dataclass(frozen=True, slots=True)
class SavageTargetOutcome:
    """One target's settlement inside a 南蛮入侵 use.

    ``effect`` is that target's own pending effect. ``canceled`` is true when
    an effective 无懈可击 canceled this target's effect, in which case no
    Slash request or damage occurred. Otherwise either ``slash`` holds the
    physical Slash face the target actually played together with its
    target-less ``CardUse`` in ``response_use``, or ``damage`` holds the one
    point of normal damage dealt by the user. An uncanceled target whose
    equipped 藤甲 invalidates 南蛮入侵 has neither response nor damage and
    records the armor name in ``invalidated_by``.
    """

    target: PlayerId
    effect: CardEffect
    canceled: bool
    slash: CardId | None = None
    damage: DamageOutcome | None = None
    response_use: CardUse | None = None
    invalidated_by: str | None = None


@dataclass(frozen=True, slots=True)
class SavageUseOutcome:
    """Typed observation of one completed production 南蛮入侵 use.

    ``targets`` are all other living players at commitment time in settlement
    order; ``effects`` and ``results`` follow the same order. ``nullifications``
    lists every actually committed 无懈可击 across all target windows in
    commitment order; each entry's negation effect names the target effect it
    opposed via ``target_effect``.
    """

    status: TrickUseStatus
    user: PlayerId
    targets: tuple[PlayerId, ...]
    committed: CommittedCard
    use: CardUse
    effects: tuple[CardEffect, ...]
    results: tuple[SavageTargetOutcome, ...]
    nullifications: tuple[NullificationUse, ...] = ()


@dataclass(frozen=True, slots=True)
class PeachGardenTargetOutcome:
    """One target's settlement inside a 桃园结义 use.

    ``effect`` is that target's own pending effect. ``canceled`` is true when
    an effective 无懈可击 canceled this target's effect. Otherwise
    ``recovery`` holds the recovery outcome for a wounded target or is
    ``None`` when the target was already at full health.
    """

    target: PlayerId
    effect: CardEffect
    canceled: bool
    recovery: RecoveryOutcome | None = None


@dataclass(frozen=True, slots=True)
class PeachGardenUseOutcome:
    """Typed observation of one completed production 桃园结义 use.

    ``targets`` are all living players at commitment time starting from the
    user; ``effects`` and ``results`` follow the same order. ``nullifications``
    lists every actually committed 无懈可击 across all target windows in
    commitment order; each entry's negation effect names the target effect it
    opposed via ``target_effect``.
    """

    status: TrickUseStatus
    user: PlayerId
    targets: tuple[PlayerId, ...]
    committed: CommittedCard
    use: CardUse
    effects: tuple[CardEffect, ...]
    results: tuple[PeachGardenTargetOutcome, ...]
    nullifications: tuple[NullificationUse, ...] = ()


@dataclass(frozen=True, slots=True)
class ArcheryTargetOutcome:
    """One target's settlement inside a 万箭齐发 use.

    ``effect`` is that target's own pending effect. ``canceled`` is true when
    an effective 无懈可击 canceled this target's effect. Otherwise either
    ``evade`` holds the physical Evade the target actually played together
    with its target-less ``CardUse`` in ``response_use``, or ``damage`` holds
    the one point of normal damage dealt by the user. An uncanceled target
    whose equipped 藤甲 invalidates 万箭齐发 has neither response nor damage
    and records the armor name in ``invalidated_by``.
    """

    target: PlayerId
    effect: CardEffect
    canceled: bool
    evade: CardId | None = None
    damage: DamageOutcome | None = None
    response_use: CardUse | None = None
    bagua: BaguaJudgment | None = None
    invalidated_by: str | None = None


@dataclass(frozen=True, slots=True)
class ArcheryUseOutcome:
    """Typed observation of one completed production 万箭齐发 use."""

    status: TrickUseStatus
    user: PlayerId
    targets: tuple[PlayerId, ...]
    committed: CommittedCard
    use: CardUse
    effects: tuple[CardEffect, ...]
    results: tuple[ArcheryTargetOutcome, ...]
    nullifications: tuple[NullificationUse, ...] = ()


@dataclass(frozen=True, slots=True)
class IronChainTargetOutcome:
    """One target's settlement inside a 铁索连环 use.

    ``effect`` is that target's own pending effect. ``canceled`` is true when
    an effective 无懈可击 canceled this target's choice, leaving its chained
    status unchanged. Otherwise the target chose enter/leave and
    ``chained_after`` reports the resulting production chained status.
    """

    target: PlayerId
    effect: CardEffect
    canceled: bool
    chained_before: bool
    chained_after: bool


@dataclass(frozen=True, slots=True)
class IronChainUseOutcome:
    """Typed observation of one completed production 铁索连环 use."""

    status: TrickUseStatus
    user: PlayerId
    targets: tuple[PlayerId, ...]
    committed: CommittedCard
    use: CardUse
    effects: tuple[CardEffect, ...]
    results: tuple[IronChainTargetOutcome, ...]
    nullifications: tuple[NullificationUse, ...] = ()


@dataclass(frozen=True, slots=True)
class RecastOutcome:
    """Typed observation of one completed 铁索连环 recast.

    Recast is not a card use or play: it opens no ``CardUse``/``CardEffect``,
    no resolution frame and no nullification window. ``card`` is the physical
    Iron Chain moved from hand to discard and ``drawn`` is the one real card
    then drawn from the top of the draw pile.
    """

    user: PlayerId
    card: CardId
    drawn: tuple[CardId, ...]


@dataclass(frozen=True, slots=True)
class ForcedSlash:
    """One physical Slash actually used by the target of a 借刀杀人.

    ``attacker`` is the Borrow Sword target and ``victim`` its chosen victim.
    ``committed`` is the separate ``USE`` commitment of the Slash; ``use`` and
    ``effect`` are its own domain identities. ``evaded`` is true when a
    physical Evade or a red 八卦阵 judgment avoided it; ``response_use`` is
    present only for a physical Evade. ``damage`` records the damage dealt to
    the victim when not evaded; ``discarded_mount`` records a victim mount
    actually discarded by the attacker's equipped 麒麟弓 after positive damage;
    ``nature_changed_by`` is ``"朱雀羽扇"`` when that weapon changed this
    normal Slash's effective nature to fire (otherwise ``None``).
    ``prevented_by`` is ``"寒冰剑"`` when the attacker's weapon prevented the
    Slash damage; ``forced_by`` is ``"贯石斧"`` when that weapon discarded two
    attacker cards after the victim's Evade and restored damage (``evaded``
    still records that the Evade or red 八卦阵 judgment occurred).
    ``discarded_cards`` lists cards discarded by the active weapon effect
    (target cards for 寒冰剑; attacker cost cards for 贯石斧) and ``recovery``
    records any 白银狮子 loss recovery they triggered.
    """

    attacker: PlayerId
    victim: PlayerId
    committed: CommittedCard
    use: CardUse
    effect: CardEffect
    evaded: bool
    evade: CommittedCard | None = None
    response_use: CardUse | None = None
    bagua: BaguaJudgment | None = None
    damage: DamageOutcome | None = None
    invalidated_by: str | None = None
    discarded_mount: CardId | None = None
    nature_changed_by: str | None = None
    prevented_by: str | None = None
    forced_by: str | None = None
    discarded_cards: tuple[CardId, ...] = ()
    recovery: RecoveryOutcome | None = None


@dataclass(frozen=True, slots=True)
class BorrowSwordUseOutcome:
    """Typed observation of one completed production 借刀杀人 use.

    ``status`` is ``NULLIFIED`` when an effective outermost 无懈可击 canceled
    the trick (neither ``slash`` nor ``weapon`` is set), otherwise
    ``RESOLVED``. ``slash`` is the target's actually used Slash when one was
    played; ``weapon`` is the physical weapon card moved from the target's
    equipment zone into the user's hand when the target declined or could not
    use a Slash. ``victim`` is the chosen victim parameter.
    """

    status: TrickUseStatus
    user: PlayerId
    targets: tuple[PlayerId, ...]
    victim: PlayerId
    committed: CommittedCard
    use: CardUse
    effects: tuple[CardEffect, ...]
    nullifications: tuple[NullificationUse, ...] = ()
    slash: ForcedSlash | None = None
    weapon: CardId | None = None


@dataclass(frozen=True, slots=True)
class FireAttackUseOutcome:
    """Typed observation of one completed production 火攻 use.

    ``status`` is ``NULLIFIED`` when an effective outermost 无懈可击 canceled
    the effect, ``NO_CARD`` when the target's hand was emptied by a
    nullification exchange (no reveal or damage), ``REVEALED`` when the target
    revealed a card but the user did not discard a matching-suit card, and
    ``DAMAGED`` when the user discarded one and dealt fire damage.
    ``revealed`` and ``discarded`` are the actual physical cards; revealing
    leaves ``revealed`` in the target's hand until possibly discarded later.
    """

    status: TrickUseStatus
    user: PlayerId
    targets: tuple[PlayerId, ...]
    committed: CommittedCard
    use: CardUse
    effects: tuple[CardEffect, ...]
    nullifications: tuple[NullificationUse, ...] = ()
    revealed: CardId | None = None
    discarded: CardId | None = None
    damage: DamageOutcome | None = None


@dataclass(frozen=True, slots=True)
class HarvestTargetOutcome:
    """One target's settlement inside a 五谷丰登 use.

    ``effect`` is that target's own pending effect. ``canceled`` is true when
    an effective 无懈可击 canceled this target's obtaining, in which case
    ``chosen`` is ``None``. Otherwise ``chosen`` is the public revealed card
    the target gained into hand (or ``None`` only if none remained).
    """

    target: PlayerId
    effect: CardEffect
    canceled: bool
    chosen: CardId | None = None


@dataclass(frozen=True, slots=True)
class HarvestUseOutcome:
    """Typed observation of one completed production 五谷丰登 use.

    ``targets`` are all living players at commitment time starting from the
    user; ``effects`` and ``results`` follow the same order. ``revealed`` holds
    the physical cards revealed from the top of the draw pile in order.
    ``nullifications`` lists every actually committed 无懈可击 across all
    target windows in commitment order.
    """

    status: TrickUseStatus
    user: PlayerId
    targets: tuple[PlayerId, ...]
    committed: CommittedCard
    use: CardUse
    effects: tuple[CardEffect, ...]
    revealed: tuple[CardId, ...]
    results: tuple[HarvestTargetOutcome, ...]
    nullifications: tuple[NullificationUse, ...] = ()


@dataclass(frozen=True, slots=True)
class _AreaTargetResult:
    target: PlayerId
    effect: CardEffect
    canceled: bool
    played: CardId | None = None
    damage: DamageOutcome | None = None
    response_use: CardUse | None = None
    bagua: BaguaJudgment | None = None
    invalidated_by: str | None = None


@dataclass(frozen=True, slots=True)
class AreaTrickUseOutcome:
    """Typed observation of one completed production 过河拆桥 or 顺手牵羊 use.

    ``effects`` holds the single target effect and ``nullifications`` the
    nested 无懈可击 chain, if any. ``chosen`` is the actual target card moved
    when the effect resolved and ``chosen_area`` is the target area it came
    from; both are ``None`` when canceled or when the target had no card left
    in hand or equipment after a nullification exchange. ``recovery`` records
    the bounded owner recovery when a 白银狮子 was lost from the equipment
    zone and its owner was wounded (otherwise ``None``).
    """

    status: TrickUseStatus
    user: PlayerId
    targets: tuple[PlayerId, ...]
    committed: CommittedCard
    use: CardUse
    effects: tuple[CardEffect, ...]
    nullifications: tuple[NullificationUse, ...] = ()
    chosen: CardId | None = None
    chosen_area: TrickCardArea | None = None
    recovery: RecoveryOutcome | None = None


class TrickCardRules(ClosedPlayRules):
    """Execute only the documented play-phase trick slice on one runtime.

    The object holds no shadow game state: every query and mutation goes
    through the runtime, ``RuleContext``, and the shared commitment kernel.
    Callers must not concurrently run two actions for the same runtime.
    """

    violation = TrickRuleViolation
    namespace = "standard_military.tricks"

    async def _resolve_nullification(
        self, target_effect: CardEffect
    ) -> tuple[bool, tuple[NullificationUse, ...]]:
        """Resolve one before-effect 无懈可击 window around a pending effect.

        The window targets a pending :class:`CardEffect` rather than a
        physical card, so it applies equally to ordinary tricks and to a
        preceding 无懈可击's own negation effect. Each living player is
        offered only their own held physical ``无懈可击`` cards once, in
        ascending seat order starting at the current turn player. Declines
        advance the cursor; the first actual commitment opens a new use with a
        negation effect targeting ``target_effect``, immediately opens a
        nested window for that negation effect, and ends this window when the
        nested flow finishes. Returns ``(canceled, uses)``: ``canceled`` tells
        whether an effective ``无懈可击`` took effect against
        ``target_effect``, and ``uses`` lists commitments of this nested chain
        in commitment order (outer to inner). A rejected policy answer
        propagates without rolling back an already accepted use; the cards
        left in processing then keep the table closed.
        """

        ledger = self.context.card_uses
        if not ledger.is_pending(target_effect):
            msg = "a nullification window requires a pending card effect"
            raise TrickRuleViolation(msg)
        state = self._state
        current = state.current_player
        if current is None or current not in state.players or not state.players[current].alive:
            msg = "a nullification window requires a living current turn player as anchor"
            raise TrickRuleViolation(msg)
        seats = tuple(
            player.id
            for player in sorted(state.players.values(), key=lambda item: item.seat)
            if player.alive
        )
        positions = {player: index for index, player in enumerate(seats)}
        target_name = ledger.use(target_effect.use).logical.name
        cursor = current
        for _ in range(len(seats)):
            responder = cursor
            response = await self.context.request_card(
                CardRequest(
                    player=responder,
                    names=frozenset((NULLIFY,)),
                    operation=CardOperation.USE,
                    prompt=f"是否使用一张【无懈可击】抵消【{target_name}】？",
                    options_prompt="请选择要使用的【无懈可击】",
                    label_prefix="使用",
                    reason="standard_military.tricks/nullify",
                    commit_reason="standard_military.tricks/use-Nullify",
                )
            )
            if response is not None:
                chosen = response.logical.materials[0]
                resolutions = self.context.resolutions
                with resolutions.frame("card_use") as use_frame:
                    nullify_use = ledger.open_use(
                        response.logical, responder, resolution=use_frame.id
                    )
                    with resolutions.frame("card_effect") as effect_frame:
                        nullify_effect = ledger.open_effect(
                            nullify_use,
                            target_effect=target_effect.id,
                            resolution=effect_frame.id,
                        )
                        nested_canceled, nested_uses = await self._resolve_nullification(
                            nullify_effect
                        )
                        ledger.close_effect(nullify_effect)
                    effective = not nested_canceled
                    disposition = "takes effect" if effective else "is canceled"
                    await self._discard(
                        chosen,
                        responder,
                        summary=f"Nullify {disposition}; settled to discard",
                    )
                    record = NullificationUse(responder, chosen, nullify_effect, effective)
                    return effective, (record, *nested_uses)
            cursor = seats[(positions[responder] + 1) % len(seats)]
        return False, ()

    async def use_insight(self, user: PlayerId, card: CardId) -> TrickUseOutcome:
        """Commit 无中生有 and resolve its nested 无懈可击 window before drawing.

        The pre-commit check requires two cards already in the draw pile even
        if the trick is later canceled: recycling a short pile is outside this
        slice. An effective outermost 无懈可击 cancels the draw; otherwise the
        real top two cards are drawn into the user's hand.
        """

        self._require_supported_table()
        self._require_play_card(user, card, frozenset((INSIGHT,)))
        if len(self._state.cards_in(ZoneRef(ZoneKind.DECK))) < INSIGHT_DRAW:
            msg = "无中生有 draws two cards and this slice does not recycle a short draw pile"
            raise TrickRuleViolation(msg)
        committed = await self.context.commit_card(
            user,
            INSIGHT,
            (card,),
            reason="standard_military.tricks/use-Insight",
        )
        ledger = self.context.card_uses
        resolutions = self.context.resolutions
        with resolutions.frame("card_use") as use_frame:
            use = ledger.open_use(committed.logical, user, targets=(user,), resolution=use_frame.id)
            with resolutions.frame("card_effect") as effect_frame:
                effect = ledger.open_effect(use, target=user, resolution=effect_frame.id)
                canceled, nullifications = await self._resolve_nullification(effect)
                ledger.close_effect(effect)
            if canceled:
                await self._discard(card, user, summary="Insight canceled; settled to discard")
                return TrickUseOutcome(
                    TrickUseStatus.NULLIFIED,
                    user,
                    (user,),
                    committed,
                    use,
                    effects=(effect,),
                    nullifications=nullifications,
                )
            drawn = await self.context.draw_with_recycle(
                user,
                INSIGHT_DRAW,
                reason="standard_military.tricks/Insight draws two",
            )
            await self._discard(card, user, summary="Insight resolved; settled to discard")
            return TrickUseOutcome(
                TrickUseStatus.DRAWN,
                user,
                (user,),
                committed,
                use,
                effects=(effect,),
                drawn=drawn,
                nullifications=nullifications,
            )

    async def _resolve_duel_slashes(
        self, card: CardId, user: PlayerId, target: PlayerId
    ) -> tuple[tuple[DuelSlash, ...], DamageOutcome]:
        """Ask the two Duel participants in turn to actually play a Slash face.

        Returns the Slashes actually played in play order and the typed damage
        outcome dealt to the first participant who did not play. Each played
        Slash is committed as ``CardOperation.PLAY`` into processing and
        immediately settles to discard before the other participant decides.
        The damage is one point of normal nature regardless of which Slash
        face was played and ignores any armed Wine.
        """

        played: list[DuelSlash] = []
        ledger = self.context.card_uses
        resolutions = self.context.resolutions
        responder, other = target, user
        while True:
            response = await self.context.request_card(
                CardRequest(
                    player=responder,
                    names=SLASH_FACES,
                    operation=CardOperation.PLAY,
                    prompt="是否打出一张【杀】响应【决斗】？",
                    options_prompt="请选择要打出的【杀】",
                    label_prefix="打出",
                    reason="standard_military.tricks/duel_slash",
                    commit_reason="standard_military.tricks/duel-play-Slash",
                )
            )
            if response is None:
                damage = await self._deal_production_damage(
                    other, responder, 1, nature=DamageNature.NORMAL, card=card
                )
                return tuple(played), damage
            chosen = response.logical.materials[0]
            with resolutions.frame("card_use") as play_frame:
                play_use = ledger.open_use(response.logical, responder, resolution=play_frame.id)
                await self._discard(
                    chosen, responder, summary="Duel Slash played; settled to discard"
                )
            played.append(DuelSlash(responder, chosen, play_use))
            responder, other = other, responder

    async def use_duel(self, user: PlayerId, card: CardId, target: PlayerId) -> TrickUseOutcome:
        """Commit 决斗 against one other living player and alternate Slash plays.

        The physical Duel is committed to processing and passes through the
        same nested before-effect 无懈可击 window as 无中生有. An effective
        outermost nullification cancels it without any Slash request or
        damage. Otherwise the target is asked first and the two participants
        alternate optional plays of held physical Slash faces; the first who
        does not play suffers one point of normal damage from the other, and
        the Duel settles to discard after that damage (including any lethal
        dying settlement) returns. No distance limit applies.
        """

        self._require_supported_table()
        self._require_play_card(user, card, frozenset((DUEL,)))
        state = self._state
        target_state = state.players.get(target)
        if (
            target_state is None
            or target == user
            or not target_state.alive
            or target_state.health <= 0
        ):
            msg = "Duel target must be another living player with positive health"
            raise TrickRuleViolation(msg)
        committed = await self.context.commit_card(
            user,
            DUEL,
            (card,),
            reason="standard_military.tricks/use-Duel",
        )
        ledger = self.context.card_uses
        resolutions = self.context.resolutions
        with resolutions.frame("card_use") as use_frame:
            use = ledger.open_use(
                committed.logical, user, targets=(target,), resolution=use_frame.id
            )
            with resolutions.frame("card_effect") as effect_frame:
                effect = ledger.open_effect(use, target=target, resolution=effect_frame.id)
                canceled, nullifications = await self._resolve_nullification(effect)
                if canceled:
                    ledger.close_effect(effect)
                    played: tuple[DuelSlash, ...] = ()
                    damage: DamageOutcome | None = None
                else:
                    played, damage = await self._resolve_duel_slashes(card, user, target)
                    ledger.close_effect(effect)
            if canceled:
                await self._discard(card, user, summary="Duel canceled; settled to discard")
                return TrickUseOutcome(
                    TrickUseStatus.NULLIFIED,
                    user,
                    (target,),
                    committed,
                    use,
                    effects=(effect,),
                    nullifications=nullifications,
                )
            await self._discard(card, user, summary="Duel resolved; settled to discard")
            return TrickUseOutcome(
                TrickUseStatus.DAMAGED,
                user,
                (target,),
                committed,
                use,
                effects=(effect,),
                nullifications=nullifications,
                damage=damage,
                duel_slashes=played,
            )

    def _living_from(self, start: PlayerId) -> tuple[PlayerId, ...]:
        """Return living players in seat order starting at ``start``, wrapping."""

        try:
            return self.context.queries.living_order(start=start)
        except RuleViolation as error:
            raise TrickRuleViolation(str(error)) from None

    async def _resolve_area_response_trick(
        self,
        *,
        user: PlayerId,
        card: CardId,
        name: str,
        targets: tuple[PlayerId, ...],
        response_names: frozenset[str],
        response_prompt: str,
        response_options_prompt: str,
        response_reason: str,
        response_commit_reason: str,
        response_discard_summary: str,
        use_reason: str,
        final_discard_summary: str,
        armor_evade: bool = False,
    ) -> tuple[
        CommittedCard,
        CardUse,
        tuple[CardEffect, ...],
        tuple[_AreaTargetResult, ...],
        tuple[NullificationUse, ...],
    ]:
        """Commit one area response trick and settle every target in order.

        Each target opens its own pending effect inside a resolution frame and
        gets its own nested 无懈可击 window. An uncanceled target is offered
        only physical cards in ``response_names`` as a ``PLAY`` commitment,
        which settles to discard immediately; otherwise the user deals one
        point of normal damage. The trick settles to discard after all
        targets finish.
        """

        committed = await self.context.commit_card(user, name, (card,), reason=use_reason)
        ledger = self.context.card_uses
        resolutions = self.context.resolutions
        with resolutions.frame("card_use") as use_frame:
            use = ledger.open_use(committed.logical, user, targets=targets, resolution=use_frame.id)
            effects: list[CardEffect] = []
            results: list[_AreaTargetResult] = []
            nullifications: list[NullificationUse] = []
            for order, target in enumerate(targets):
                with resolutions.frame("card_effect") as effect_frame:
                    effect = ledger.open_effect(
                        use, target=target, order=order, resolution=effect_frame.id
                    )
                    effects.append(effect)
                    canceled, chain = await self._resolve_nullification(effect)
                    nullifications.extend(chain)
                    if canceled:
                        ledger.close_effect(effect)
                        results.append(_AreaTargetResult(target, effect, canceled=True))
                        continue
                    invalidated_by = armor_invalidates_area_trick_card(self._state, target, name)
                    if invalidated_by is not None:
                        ledger.close_effect(effect)
                        results.append(
                            _AreaTargetResult(
                                target,
                                effect,
                                canceled=False,
                                invalidated_by=invalidated_by,
                            )
                        )
                        continue
                    bagua: BaguaJudgment | None = None
                    response_use: CardUse | None = None
                    if armor_evade:
                        answered = await self._request_evade(
                            target,
                            prompt=response_prompt,
                            options_prompt=response_options_prompt,
                            reason=response_reason,
                            commit_reason=response_commit_reason,
                        )
                        response = answered.committed
                        evaded = answered.evaded
                        bagua = answered.bagua
                        response_use = answered.virtual_use
                    else:
                        response = await self.context.request_card(
                            CardRequest(
                                player=target,
                                names=response_names,
                                operation=CardOperation.PLAY,
                                prompt=response_prompt,
                                options_prompt=response_options_prompt,
                                label_prefix="打出",
                                reason=response_reason,
                                commit_reason=response_commit_reason,
                            )
                        )
                        evaded = response is not None
                    if evaded:
                        chosen: CardId | None = None
                        if response is not None:
                            chosen = response.logical.materials[0]
                            with resolutions.frame("card_use") as play_frame:
                                response_use = ledger.open_use(
                                    response.logical, target, resolution=play_frame.id
                                )
                                await self._discard(
                                    chosen, target, summary=response_discard_summary
                                )
                        ledger.close_effect(effect)
                        results.append(
                            _AreaTargetResult(
                                target,
                                effect,
                                canceled=False,
                                played=chosen,
                                response_use=response_use,
                                bagua=bagua,
                            )
                        )
                        continue
                    damage = await self._deal_production_damage(
                        user, target, 1, nature=DamageNature.NORMAL, card=card
                    )
                    ledger.close_effect(effect)
                    results.append(
                        _AreaTargetResult(
                            target, effect, canceled=False, damage=damage, bagua=bagua
                        )
                    )
            await self._discard(card, user, summary=final_discard_summary)
            return (
                committed,
                use,
                tuple(effects),
                tuple(results),
                tuple(nullifications),
            )

    async def use_savage(self, user: PlayerId, card: CardId) -> SavageUseOutcome:
        """Commit 南蛮入侵 and resolve every other living player in seat order.

        Targets are all other living players ordered by the living seats
        following the user around the table. Each target gets its own pending
        effect and before-effect 无懈可击 window; an effective nullification
        cancels that target's effect only. An uncanceled target may actually
        play a held physical Slash face (committed as ``PLAY`` and discarded
        immediately, never touching Slash use limits or Wine) or else suffers
        one point of normal damage from the user through the damage domain
        and any lethal dying settlement. The trick settles to discard after
        every target finishes.
        """

        self._require_supported_table()
        self._require_play_card(user, card, frozenset((SAVAGE,)))
        living = self._living_from(user)
        targets = living[1:]
        if not targets:
            msg = "南蛮入侵 needs at least one other living player as a target"
            raise TrickRuleViolation(msg)
        (
            committed,
            use,
            effects,
            raw_results,
            nullifications,
        ) = await self._resolve_area_response_trick(
            user=user,
            card=card,
            name=SAVAGE,
            targets=targets,
            response_names=SLASH_FACES,
            response_prompt="是否打出一张【杀】响应【南蛮入侵】？",
            response_options_prompt="请选择要打出的【杀】",
            response_reason="standard_military.tricks/savage_slash",
            response_commit_reason="standard_military.tricks/savage-play-Slash",
            response_discard_summary="Savage Assault Slash played; settled to discard",
            use_reason="standard_military.tricks/use-Savage",
            final_discard_summary="Savage Assault resolved; settled to discard",
        )
        results = tuple(
            SavageTargetOutcome(
                result.target,
                result.effect,
                result.canceled,
                slash=result.played,
                damage=result.damage,
                response_use=result.response_use,
                invalidated_by=result.invalidated_by,
            )
            for result in raw_results
        )
        return SavageUseOutcome(
            TrickUseStatus.RESOLVED,
            user,
            targets,
            committed,
            use,
            effects,
            results,
            nullifications,
        )

    async def use_archery(self, user: PlayerId, card: CardId) -> ArcheryUseOutcome:
        """Commit 万箭齐发 and resolve every other living player in seat order.

        Targets are all other living players ordered by the living seats
        following the user around the table. Each target gets its own pending
        effect and before-effect 无懈可击 window; an effective nullification
        cancels that target's effect only. An uncanceled target may actually
        play a held physical Evade (committed as ``PLAY`` and discarded
        immediately) or else suffers one point of normal damage from the user
        through the damage domain and any lethal dying settlement. The trick
        settles to discard after every target finishes.
        """

        self._require_supported_table()
        self._require_play_card(user, card, frozenset((ARCHERY,)))
        living = self._living_from(user)
        targets = living[1:]
        if not targets:
            msg = "万箭齐发 needs at least one other living player as a target"
            raise TrickRuleViolation(msg)
        (
            committed,
            use,
            effects,
            raw_results,
            nullifications,
        ) = await self._resolve_area_response_trick(
            user=user,
            card=card,
            name=ARCHERY,
            targets=targets,
            response_names=frozenset((EVADE,)),
            response_prompt="是否打出一张【闪】响应【万箭齐发】？",
            response_options_prompt="请选择要打出的【闪】",
            response_reason="standard_military.tricks/archery_evade",
            response_commit_reason="standard_military.tricks/archery-play-Evade",
            response_discard_summary="Archery Attack Evade played; settled to discard",
            use_reason="standard_military.tricks/use-Archery",
            final_discard_summary="Archery Attack resolved; settled to discard",
            armor_evade=True,
        )
        results = tuple(
            ArcheryTargetOutcome(
                result.target,
                result.effect,
                result.canceled,
                evade=result.played,
                damage=result.damage,
                response_use=result.response_use,
                bagua=result.bagua,
                invalidated_by=result.invalidated_by,
            )
            for result in raw_results
        )
        return ArcheryUseOutcome(
            TrickUseStatus.RESOLVED,
            user,
            targets,
            committed,
            use,
            effects,
            results,
            nullifications,
        )

    async def use_peach_garden(self, user: PlayerId, card: CardId) -> PeachGardenUseOutcome:
        """Commit 桃园结义 and settle every living player starting with the user.

        Targets are all living players in living-seat order starting from the
        user (who is included). Each target gets its own pending effect and
        before-effect 无懈可击 window; an effective nullification cancels only
        that target's healing. An uncanceled wounded target recovers one
        health through the recovery domain operation; an uncanceled target
        already at full health simply recovers nothing. The trick settles to
        discard after every target finishes.
        """

        self._require_supported_table()
        self._require_play_card(user, card, frozenset((PEACH_GARDEN,)))
        targets = self._living_from(user)
        committed = await self.context.commit_card(
            user,
            PEACH_GARDEN,
            (card,),
            reason="standard_military.tricks/use-Peach-Garden",
        )
        ledger = self.context.card_uses
        resolutions = self.context.resolutions
        with resolutions.frame("card_use") as use_frame:
            use = ledger.open_use(committed.logical, user, targets=targets, resolution=use_frame.id)
            effects: list[CardEffect] = []
            results: list[PeachGardenTargetOutcome] = []
            nullifications: list[NullificationUse] = []
            state = self._state
            for order, target in enumerate(targets):
                with resolutions.frame("card_effect") as effect_frame:
                    effect = ledger.open_effect(
                        use, target=target, order=order, resolution=effect_frame.id
                    )
                    effects.append(effect)
                    canceled, chain = await self._resolve_nullification(effect)
                    nullifications.extend(chain)
                    if canceled:
                        ledger.close_effect(effect)
                        results.append(PeachGardenTargetOutcome(target, effect, canceled=True))
                        continue
                    player = state.players[target]
                    recovery: RecoveryOutcome | None = None
                    if player.alive and player.health < player.max_health:
                        recovery = await self.context.recover_health(
                            target,
                            1,
                            reason="standard_military.tricks/Peach-Garden recovery",
                            actor=user,
                        )
                    ledger.close_effect(effect)
                    results.append(
                        PeachGardenTargetOutcome(target, effect, canceled=False, recovery=recovery)
                    )
            await self._discard(card, user, summary="Peach Garden resolved; settled to discard")
            return PeachGardenUseOutcome(
                TrickUseStatus.RESOLVED,
                user,
                targets,
                committed,
                use,
                tuple(effects),
                tuple(results),
                tuple(nullifications),
            )

    def _require_area_trick_target(self, user: PlayerId, target: PlayerId, label: str) -> None:
        state = self._state
        target_state = state.players.get(target)
        if (
            target_state is None
            or target == user
            or not target_state.alive
            or target_state.health <= 0
        ):
            msg = f"{label} target must be another living player with positive health"
            raise TrickRuleViolation(msg)
        if not state.hand(target) and not state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, target)):
            msg = f"{label} target must have a card in their hand or equipment zone in this slice"
            raise TrickRuleViolation(msg)

    async def _choose_target_area_card(
        self, user: PlayerId, target: PlayerId, *, prompt: str, reason: str
    ) -> tuple[CardId, TrickCardArea] | None:
        """Let ``user`` pick a target hand or equipment card via opaque options."""

        state = self._state
        held = tuple(state.hand(target))
        equipped = tuple(state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, target)))
        if not held and not equipped:
            return None
        options = tuple(ChoiceOption("目标的一张暗置手牌", card) for card in held) + tuple(
            ChoiceOption(f"装备区：{describe(state.cards[card])}", card) for card in equipped
        )
        chosen: CardId = await self.context.choose(user, Options(prompt, options), reason=reason)
        if chosen in held and chosen in state.hand(target):
            area = TrickCardArea.HAND
        elif chosen in equipped and chosen in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, target)):
            area = TrickCardArea.EQUIPMENT
        else:
            msg = "area choice no longer selects a card held by the target"
            raise TrickRuleViolation(msg)
        return chosen, area

    async def _use_area_trick(
        self,
        user: PlayerId,
        card: CardId,
        target: PlayerId,
        *,
        name: str,
        gain: bool,
    ) -> AreaTrickUseOutcome:
        """Resolve one single-target hand/equipment trick after target validation."""

        prefix = f"standard_military.tricks/{'Snatch' if gain else 'Dismantle'}"
        committed = await self.context.commit_card(user, name, (card,), reason=f"{prefix}-use")
        ledger = self.context.card_uses
        resolutions = self.context.resolutions
        with resolutions.frame("card_use") as use_frame:
            use = ledger.open_use(
                committed.logical, user, targets=(target,), resolution=use_frame.id
            )
            with resolutions.frame("card_effect") as effect_frame:
                effect = ledger.open_effect(use, target=target, resolution=effect_frame.id)
                canceled, nullifications = await self._resolve_nullification(effect)
                if canceled:
                    ledger.close_effect(effect)
                    outcome = AreaTrickUseOutcome(
                        TrickUseStatus.NULLIFIED,
                        user,
                        (target,),
                        committed,
                        use,
                        (effect,),
                        nullifications=nullifications,
                    )
                else:
                    picked = await self._choose_target_area_card(
                        user,
                        target,
                        prompt=(
                            "请选择要获得的目标区域内一张牌"
                            if gain
                            else "请选择要弃置的目标区域内一张牌"
                        ),
                        reason=(
                            "standard_military.tricks/snatch_choice"
                            if gain
                            else "standard_military.tricks/dismantle_choice"
                        ),
                    )
                    if picked is None:
                        ledger.close_effect(effect)
                        outcome = AreaTrickUseOutcome(
                            TrickUseStatus.NO_CARD,
                            user,
                            (target,),
                            committed,
                            use,
                            (effect,),
                            nullifications=nullifications,
                        )
                    else:
                        chosen, area = picked
                        loss_recovery: RecoveryOutcome | None = None
                        if gain:
                            await self.runtime.move_cards(
                                (chosen,),
                                ZoneRef(ZoneKind.HAND, user),
                                reason=f"{prefix} gains chosen target {area.value} card",
                                actor=user,
                            )
                        else:
                            await self._discard(
                                chosen,
                                user,
                                summary=f"Dismantle discards chosen target {area.value} card",
                            )
                        if area is TrickCardArea.EQUIPMENT:
                            recovery_amount = armor_loss_recovery(self._state, chosen)
                            owner = self._state.players[target]
                            if recovery_amount and owner.health < owner.max_health:
                                loss_recovery = await self.context.recover_health(
                                    target,
                                    recovery_amount,
                                    reason="standard_military.tricks/Silver Lion loss recovery",
                                    actor=target,
                                )
                        ledger.close_effect(effect)
                        outcome = AreaTrickUseOutcome(
                            TrickUseStatus.GAINED if gain else TrickUseStatus.DISCARDED,
                            user,
                            (target,),
                            committed,
                            use,
                            (effect,),
                            nullifications=nullifications,
                            chosen=chosen,
                            chosen_area=area,
                            recovery=loss_recovery,
                        )
            await self._discard(
                card,
                user,
                summary=(
                    "Snatch resolved; settled to discard"
                    if gain
                    else "Dismantle resolved; settled to discard"
                ),
            )
            return outcome

    async def use_iron_chain(
        self, user: PlayerId, card: CardId, targets: tuple[PlayerId, ...]
    ) -> IronChainUseOutcome:
        """Commit 铁索连环 and let one or two living targets choose chain status."""

        self._require_supported_table()
        self._require_play_card(user, card, frozenset((IRON_CHAIN,)))
        state = self._state
        if (
            not isinstance(targets, tuple)
            or len(targets) not in (1, 2)
            or any(
                isinstance(target, bool)
                or not isinstance(target, int)
                or target not in state.players
                or not state.players[target].alive
                or state.players[target].health <= 0
                for target in targets
            )
            or len(set(targets)) != len(targets)
        ):
            msg = "Iron Chain requires one or two distinct living players with positive health"
            raise TrickRuleViolation(msg)
        committed = await self.context.commit_card(
            user,
            IRON_CHAIN,
            (card,),
            reason="standard_military.tricks/use-Iron-Chain",
        )
        ledger = self.context.card_uses
        resolutions = self.context.resolutions
        with resolutions.frame("card_use") as use_frame:
            use = ledger.open_use(committed.logical, user, targets=targets, resolution=use_frame.id)
            effects: list[CardEffect] = []
            results: list[IronChainTargetOutcome] = []
            nullifications: list[NullificationUse] = []
            for order, target in enumerate(targets):
                with resolutions.frame("card_effect") as effect_frame:
                    effect = ledger.open_effect(
                        use, target=target, order=order, resolution=effect_frame.id
                    )
                    effects.append(effect)
                    canceled, chain = await self._resolve_nullification(effect)
                    nullifications.extend(chain)
                    before = is_chained(state, target)
                    if canceled:
                        ledger.close_effect(effect)
                        results.append(IronChainTargetOutcome(target, effect, True, before, before))
                        continue
                    chosen: bool = await self.context.choose(
                        target,
                        Options(
                            "请选择横置或重置该角色的连环状态",
                            (
                                ChoiceOption("横置（进入连环状态）", True),
                                ChoiceOption("重置（解除连环状态）", False),
                            ),
                        ),
                        reason="standard_military.tricks/iron_chain_choice",
                    )
                    if not isinstance(chosen, bool):
                        msg = "Iron Chain choice must be a chain/unchain boolean"
                        raise TrickRuleViolation(msg)
                    self._set_chained(target, chosen)
                    ledger.close_effect(effect)
                    results.append(
                        IronChainTargetOutcome(
                            target, effect, False, before, is_chained(state, target)
                        )
                    )
            await self._discard(card, user, summary="Iron Chain resolved; settled to discard")
            return IronChainUseOutcome(
                TrickUseStatus.RESOLVED,
                user,
                targets,
                committed,
                use,
                tuple(effects),
                tuple(results),
                tuple(nullifications),
            )

    async def recast_iron_chain(self, user: PlayerId, card: CardId) -> RecastOutcome:
        """Recast a physical 铁索连环: move it to discard, then draw one card.

        Recast is available only for a living user in their own entered play
        phase holding the physical Iron Chain, with an empty processing zone
        and at least one card already in the draw pile (no recycle). It is not
        a card use: no ``CardUse``/``CardEffect``, resolution frame,
        nullification window or decision is opened.
        """

        self._require_supported_table()
        self._require_play_card(user, card, frozenset((IRON_CHAIN,)))
        if not self._state.cards_in(ZoneRef(ZoneKind.DECK)):
            msg = "Iron Chain recast needs a non-empty draw pile in this slice"
            raise TrickRuleViolation(msg)
        await self.runtime.move_cards(
            (card,),
            ZoneRef(ZoneKind.DISCARD),
            reason="standard_military.tricks/recast-Iron-Chain",
            actor=user,
        )
        drawn = await self.context.draw_with_recycle(
            user, 1, reason="standard_military.tricks/recast-Iron-Chain draw"
        )
        return RecastOutcome(user, card, drawn)

    async def _resolve_forced_slash(
        self,
        attacker: PlayerId,
        victim: PlayerId,
        committed_slash: CommittedCard,
        weapon: EquippedWeapon,
    ) -> ForcedSlash:
        """Resolve one Slash used by a Borrow Sword target against its victim."""

        state = self._state
        ledger = self.context.card_uses
        resolutions = self.context.resolutions
        physical = committed_slash.logical.materials[0]
        nature = slash_nature(committed_slash.logical.name)
        with resolutions.frame("card_use") as use_frame:
            use = ledger.open_use(
                committed_slash.logical,
                attacker,
                targets=(victim,),
                resolution=use_frame.id,
            )
            with resolutions.frame("card_effect") as effect_frame:
                effect = ledger.open_effect(use, target=victim, resolution=effect_frame.id)
                nature_changed_by: str | None = None
                if weapon.changes_normal_slash_to_fire and committed_slash.logical.name == "杀":
                    accepted = await self.context.confirm(
                        attacker,
                        "是否发动【朱雀羽扇】将普通【杀】改为火【杀】？",
                        reason="standard_military.weapon/zhuque_fan",
                        accept_label="发动朱雀羽扇",
                        decline_label="不发动",
                    )
                    if accepted:
                        nature = DamageNature.FIRE
                        nature_changed_by = "朱雀羽扇"
                ignores_target_armor = weapon.ignores_target_armor
                invalidated_by = (
                    None
                    if ignores_target_armor
                    else armor_invalidates_slash_card(state, victim, physical, nature=nature)
                )
                response: CommittedCard | None = None
                response_use: CardUse | None = None
                damage: DamageOutcome | None = None
                discarded_mount: CardId | None = None
                prevented_by: str | None = None
                forced_by: str | None = None
                discarded_cards: tuple[CardId, ...] = ()
                loss_recovery: RecoveryOutcome | None = None
                evaded = False
                bagua: BaguaJudgment | None = None
                if invalidated_by is not None:
                    ledger.close_effect(effect)
                else:
                    answered = await self._request_evade(
                        victim,
                        prompt="是否打出一张【闪】抵消此【杀】？",
                        options_prompt="请选择要打出的【闪】",
                        reason="standard_military.tricks/borrow_sword_evade",
                        commit_reason="standard_military.tricks/borrow_sword-play-Evade",
                        allow_bagua=not ignores_target_armor,
                    )
                    response = answered.committed
                    evaded = answered.evaded
                    bagua = answered.bagua
                    response_use = answered.virtual_use
                    if evaded:
                        if response is not None:
                            evade_card = response.logical.materials[0]
                            with resolutions.frame("card_use") as play_frame:
                                response_use = ledger.open_use(
                                    response.logical, victim, resolution=play_frame.id
                                )
                                await self._discard(
                                    evade_card,
                                    victim,
                                    summary="Borrow Sword Evade settled to discard",
                                )
                        forced = await self._resolve_guan_shi_axe(attacker, victim, weapon)
                        if forced is not None:
                            discarded_cards, loss_recovery = forced
                            forced_by = "贯石斧"
                            bonus = 0
                            if weapon.empty_hand_slash_bonus and not state.hand(victim):
                                bonus = weapon.empty_hand_slash_bonus
                            damage = await self._deal_production_damage(
                                attacker,
                                victim,
                                1 + bonus,
                                nature=nature,
                                card=physical,
                                ignore_target_armor=ignores_target_armor,
                            )
                            discarded_mount = await self._resolve_qilin_bow_mount_discard(
                                attacker, victim, weapon, damage
                            )
                            ledger.close_effect(effect)
                        else:
                            ledger.close_effect(effect)
                    else:
                        prevention = await self._resolve_hanbing_sword_prevention(
                            attacker, victim, weapon
                        )
                        if prevention is not None:
                            discarded_cards, loss_recovery = prevention
                            prevented_by = "寒冰剑"
                            ledger.close_effect(effect)
                        else:
                            bonus = 0
                            if weapon.empty_hand_slash_bonus and not state.hand(victim):
                                bonus = weapon.empty_hand_slash_bonus
                            damage = await self._deal_production_damage(
                                attacker,
                                victim,
                                1 + bonus,
                                nature=nature,
                                card=physical,
                                ignore_target_armor=ignores_target_armor,
                            )
                            discarded_mount = await self._resolve_qilin_bow_mount_discard(
                                attacker, victim, weapon, damage
                            )
                            ledger.close_effect(effect)
            await self._discard(
                physical, attacker, summary="Borrow Sword Slash resolved; settled to discard"
            )
            return ForcedSlash(
                attacker,
                victim,
                committed_slash,
                use,
                effect,
                evaded=evaded,
                evade=response,
                response_use=response_use,
                bagua=bagua,
                damage=damage,
                invalidated_by=invalidated_by,
                discarded_mount=discarded_mount,
                nature_changed_by=nature_changed_by,
                prevented_by=prevented_by,
                forced_by=forced_by,
                discarded_cards=discarded_cards,
                recovery=loss_recovery,
            )

    async def use_borrow_sword(
        self, user: PlayerId, card: CardId, target: PlayerId, victim: PlayerId
    ) -> BorrowSwordUseOutcome:
        """Commit 借刀杀人, forcing the armed target to Slash the victim or yield.

        The target must be another living player with positive health holding
        one supported equipped weapon; the victim must be another living
        player with positive health (possibly the user) within the target's
        weapon attack range using directed mount-modified distance. After the
        nested 无懈可击 window, the target is offered their own physical Slash
        faces as a separate ``USE`` on the victim. If they actually use one,
        the victim gets the shared Evade request (including equipped 八卦阵)
        and any un-evaded damage uses the printed Slash nature plus the
        attacker's 古锭刀 handless-target bonus, ignoring the attacker's Wine
        and per-turn Slash limit. If the target declines or holds no Slash, the
        weapon card is moved into the user's hand. The trick settles to
        discard after the effect.
        """

        self._require_supported_table()
        self._require_play_card(user, card, frozenset((BORROW_SWORD,)))
        state = self._state
        target_state = state.players.get(target)
        if (
            target_state is None
            or target == user
            or not target_state.alive
            or target_state.health <= 0
        ):
            msg = "Borrow Sword target must be another living player with positive health"
            raise TrickRuleViolation(msg)
        weapon = equipped_weapon(state, target)
        if weapon is None:
            msg = "Borrow Sword target must have an equipped supported weapon in this slice"
            raise TrickRuleViolation(msg)
        weapon_card = equipped_weapon_card(state, target)
        assert weapon_card is not None
        victim_state = state.players.get(victim)
        if (
            victim_state is None
            or victim == target
            or not victim_state.alive
            or victim_state.health <= 0
        ):
            msg = "Borrow Sword victim must be another living player with positive health"
            raise TrickRuleViolation(msg)
        attack_range = self.context.queries.attack_range(target)
        if self.context.queries.distance(target, victim) > attack_range:
            msg = "Borrow Sword victim must be within the target's attack range"
            raise TrickRuleViolation(msg)
        committed = await self.context.commit_card(
            user,
            BORROW_SWORD,
            (card,),
            reason="standard_military.tricks/use-Borrow-Sword",
        )
        ledger = self.context.card_uses
        resolutions = self.context.resolutions
        with resolutions.frame("card_use") as use_frame:
            use = ledger.open_use(
                committed.logical, user, targets=(target,), resolution=use_frame.id
            )
            with resolutions.frame("card_effect") as effect_frame:
                effect = ledger.open_effect(use, target=target, resolution=effect_frame.id)
                canceled, nullifications = await self._resolve_nullification(effect)
                forced: ForcedSlash | None = None
                gained_weapon: CardId | None = None
                if canceled:
                    ledger.close_effect(effect)
                    outcome = BorrowSwordUseOutcome(
                        TrickUseStatus.NULLIFIED,
                        user,
                        (target,),
                        victim,
                        committed,
                        use,
                        (effect,),
                        nullifications=nullifications,
                    )
                else:
                    response = await self.context.request_card(
                        CardRequest(
                            player=target,
                            names=SLASH_FACES,
                            operation=CardOperation.USE,
                            prompt=(f"是否对{self.context.player_name(victim)}使用一张【杀】？"),
                            options_prompt="请选择要使用的【杀】",
                            label_prefix="使用",
                            reason="standard_military.tricks/borrow_sword_slash",
                            commit_reason="standard_military.tricks/borrow_sword-use-Slash",
                        )
                    )
                    if response is None:
                        await self.runtime.move_cards(
                            (weapon_card,),
                            ZoneRef(ZoneKind.HAND, user),
                            reason="standard_military.tricks/Borrow-Sword weapon transferred",
                            actor=user,
                        )
                        gained_weapon = weapon_card
                    else:
                        forced = await self._resolve_forced_slash(target, victim, response, weapon)
                    ledger.close_effect(effect)
                    outcome = BorrowSwordUseOutcome(
                        TrickUseStatus.RESOLVED,
                        user,
                        (target,),
                        victim,
                        committed,
                        use,
                        (effect,),
                        nullifications=nullifications,
                        slash=forced,
                        weapon=gained_weapon,
                    )
            await self._discard(card, user, summary="Borrow Sword resolved; settled to discard")
            return outcome

    async def use_fire_attack(
        self, user: PlayerId, card: CardId, target: PlayerId
    ) -> FireAttackUseOutcome:
        """Commit 火攻, reveal one target hand card, then optionally pay for fire.

        The target must be a living player with positive health holding at
        least one hand card at commitment (the user themself is allowed).
        After the nested 无懈可击 window, an uncanceled effect makes the target
        reveal one hand card through the domain reveal operation. The user may
        then decline or discard one own hand card of the same suit to deal one
        point of fire damage from the user to the target. The trick settles to
        discard after the effect and any lethal dying settlement finish.
        """

        self._require_supported_table()
        self._require_play_card(user, card, frozenset((FIRE_ATTACK,)))
        state = self._state
        target_state = state.players.get(target)
        if target_state is None or not target_state.alive or target_state.health <= 0:
            msg = "Fire Attack target must be a living player with positive health"
            raise TrickRuleViolation(msg)
        if not state.hand(target):
            msg = "Fire Attack target must have a hand card in this slice"
            raise TrickRuleViolation(msg)
        committed = await self.context.commit_card(
            user,
            FIRE_ATTACK,
            (card,),
            reason="standard_military.tricks/use-Fire-Attack",
        )
        ledger = self.context.card_uses
        resolutions = self.context.resolutions
        with resolutions.frame("card_use") as use_frame:
            use = ledger.open_use(
                committed.logical, user, targets=(target,), resolution=use_frame.id
            )
            with resolutions.frame("card_effect") as effect_frame:
                effect = ledger.open_effect(use, target=target, resolution=effect_frame.id)
                canceled, nullifications = await self._resolve_nullification(effect)
                if canceled:
                    ledger.close_effect(effect)
                    outcome = FireAttackUseOutcome(
                        TrickUseStatus.NULLIFIED,
                        user,
                        (target,),
                        committed,
                        use,
                        (effect,),
                        nullifications=nullifications,
                    )
                else:
                    hand = state.hand(target)
                    if not hand:
                        ledger.close_effect(effect)
                        outcome = FireAttackUseOutcome(
                            TrickUseStatus.NO_CARD,
                            user,
                            (target,),
                            committed,
                            use,
                            (effect,),
                            nullifications=nullifications,
                        )
                    else:
                        reveal_options = tuple(
                            ChoiceOption(describe(state.cards[card_id]), card_id)
                            for card_id in hand
                        )
                        revealed_id: CardId = await self.context.choose(
                            target,
                            Options("请选择要展示的一张手牌", reveal_options),
                            reason="standard_military.tricks/fire_attack_reveal",
                        )
                        if revealed_id not in hand or revealed_id not in state.hand(target):
                            msg = "Fire Attack reveal no longer selects a card held by the target"
                            raise TrickRuleViolation(msg)
                        revealed = await self.context.reveal_hand_card(
                            target,
                            revealed_id,
                            reason="standard_military.tricks/Fire-Attack reveal",
                        )
                        matching = tuple(
                            card_id
                            for card_id in state.hand(user)
                            if state.cards[card_id].suit == revealed.suit
                        )
                        discarded: CardId | None = None
                        damage: DamageOutcome | None = None
                        status = TrickUseStatus.REVEALED
                        if matching:
                            discard_options = tuple(
                                ChoiceOption(describe(state.cards[card_id]), card_id)
                                for card_id in matching
                            )
                            chosen: CardId | None = await self.context.choose(
                                user,
                                Optional(
                                    f"目标展示了{describe(revealed)}，是否弃置一张同花色的手牌？",
                                    Options("请选择要弃置的同花色手牌", discard_options),
                                ),
                                reason="standard_military.tricks/fire_attack_discard",
                            )
                            if chosen is not None:
                                if chosen not in matching or chosen not in state.hand(user):
                                    msg = (
                                        "Fire Attack discard no longer selects a matching-suit "
                                        "hand card"
                                    )
                                    raise TrickRuleViolation(msg)
                                discarded = chosen
                                await self._discard(
                                    chosen,
                                    user,
                                    summary="Fire Attack discarded matching-suit card",
                                )
                                damage = await self._deal_production_damage(
                                    user, target, 1, nature=DamageNature.FIRE, card=card
                                )
                                status = TrickUseStatus.DAMAGED
                        ledger.close_effect(effect)
                        outcome = FireAttackUseOutcome(
                            status,
                            user,
                            (target,),
                            committed,
                            use,
                            (effect,),
                            nullifications=nullifications,
                            revealed=revealed_id,
                            discarded=discarded,
                            damage=damage,
                        )
            await self._discard(card, user, summary="Fire Attack resolved; settled to discard")
            return outcome

    async def use_harvest(self, user: PlayerId, card: CardId) -> HarvestUseOutcome:
        """Commit 五谷丰登 and reveal one top-deck card per living player.

        Targets are all living players ordered from the user around the
        living seats. The draw pile must already hold that many cards before
        commitment. The physical trick and the revealed top cards enter the
        public processing zone; each target gets its own pending effect and
        nested 无懈可击 window. An uncanceled target must choose one of the
        remaining revealed cards by its public label and gains it into hand.
        After every target finishes, leftovers and then the trick settle to
        discard.
        """

        self._require_supported_table()
        self._require_play_card(user, card, frozenset((HARVEST,)))
        targets = self._living_from(user)
        deck = self._state.cards_in(ZoneRef(ZoneKind.DECK))
        if len(deck) < len(targets):
            msg = (
                "五谷丰登 reveals one card per living player and this slice does not "
                "recycle a short draw pile"
            )
            raise TrickRuleViolation(msg)
        committed = await self.context.commit_card(
            user,
            HARVEST,
            (card,),
            reason="standard_military.tricks/use-Harvest",
        )
        ledger = self.context.card_uses
        resolutions = self.context.resolutions
        with resolutions.frame("card_use") as use_frame:
            use = ledger.open_use(committed.logical, user, targets=targets, resolution=use_frame.id)
            revealed = tuple(deck[: len(targets)])
            await self.runtime.move_cards(
                revealed,
                ZoneRef(ZoneKind.PROCESSING),
                reason="standard_military.tricks/Harvest reveals top cards",
                actor=user,
            )
            remaining = list(revealed)
            effects: list[CardEffect] = []
            results: list[HarvestTargetOutcome] = []
            nullifications: list[NullificationUse] = []
            for order, target in enumerate(targets):
                with resolutions.frame("card_effect") as effect_frame:
                    effect = ledger.open_effect(
                        use, target=target, order=order, resolution=effect_frame.id
                    )
                    effects.append(effect)
                    canceled, chain = await self._resolve_nullification(effect)
                    nullifications.extend(chain)
                    if canceled:
                        ledger.close_effect(effect)
                        results.append(HarvestTargetOutcome(target, effect, canceled=True))
                        continue
                    chosen: CardId | None = None
                    if remaining:
                        options = tuple(
                            ChoiceOption(describe(self._state.cards[card_id]), card_id)
                            for card_id in remaining
                        )
                        chosen = await self.context.choose(
                            target,
                            Options("请选择要获得的一张亮出的牌", options),
                            reason="standard_military.tricks/harvest",
                        )
                        if chosen not in remaining or chosen not in self._state.cards_in(
                            ZoneRef(ZoneKind.PROCESSING)
                        ):
                            msg = "五谷丰登 choice no longer selects a currently revealed card"
                            raise TrickRuleViolation(msg)
                        remaining.remove(chosen)
                        await self.runtime.move_cards(
                            (chosen,),
                            ZoneRef(ZoneKind.HAND, target),
                            reason="standard_military.tricks/Harvest gains chosen revealed card",
                            actor=target,
                        )
                    ledger.close_effect(effect)
                    results.append(
                        HarvestTargetOutcome(target, effect, canceled=False, chosen=chosen)
                    )
            if remaining:
                await self.runtime.move_cards(
                    tuple(remaining),
                    ZoneRef(ZoneKind.DISCARD),
                    reason="standard_military.tricks/Harvest leftovers to discard",
                    actor=user,
                )
            await self._discard(card, user, summary="Harvest resolved; settled to discard")
            return HarvestUseOutcome(
                TrickUseStatus.HARVESTED,
                user,
                targets,
                committed,
                use,
                tuple(effects),
                revealed,
                tuple(results),
                tuple(nullifications),
            )

    async def use_dismantle(
        self, user: PlayerId, card: CardId, target: PlayerId
    ) -> AreaTrickUseOutcome:
        """Use 过河拆桥 to discard one target hand or equipment card.

        The target must be another living player with positive health holding
        at least one card in hand or in the equipment zone at commitment; no
        distance limit applies. After an effective outermost 无懈可击 cancels
        the trick no area choice is opened.
        """

        self._require_supported_table()
        self._require_play_card(user, card, frozenset((DISMANTLE,)))
        self._require_area_trick_target(user, target, "Dismantle")
        return await self._use_area_trick(user, card, target, name=DISMANTLE, gain=False)

    async def use_snatch(
        self, user: PlayerId, card: CardId, target: PlayerId
    ) -> AreaTrickUseOutcome:
        """Use 顺手牵羊 to gain one target hand or equipment card at distance one.

        The target must be another living player with positive health holding
        at least one card in hand or in the equipment zone at commitment, at
        directed distance one after supported equipped mounts.
        """

        self._require_supported_table()
        self._require_play_card(user, card, frozenset((SNATCH,)))
        self._require_area_trick_target(user, target, "Snatch")
        if self.context.queries.distance(user, target) != 1:
            msg = "Snatch target must be at distance one in this slice"
            raise TrickRuleViolation(msg)
        return await self._use_area_trick(user, card, target, name=SNATCH, gain=True)


__all__ = [
    "ARCHERY",
    "BORROW_SWORD",
    "DISMANTLE",
    "DUEL",
    "FIRE_ATTACK",
    "HARVEST",
    "INSIGHT",
    "INSIGHT_DRAW",
    "IRON_CHAIN",
    "NULLIFY",
    "PEACH_GARDEN",
    "SAVAGE",
    "SNATCH",
    "ArcheryTargetOutcome",
    "ArcheryUseOutcome",
    "AreaTrickUseOutcome",
    "BorrowSwordUseOutcome",
    "DuelSlash",
    "FireAttackUseOutcome",
    "ForcedSlash",
    "HarvestTargetOutcome",
    "HarvestUseOutcome",
    "IronChainTargetOutcome",
    "IronChainUseOutcome",
    "NullificationUse",
    "PeachGardenTargetOutcome",
    "PeachGardenUseOutcome",
    "RecastOutcome",
    "SavageTargetOutcome",
    "SavageUseOutcome",
    "TrickCardArea",
    "TrickCardRules",
    "TrickRuleViolation",
    "TrickUseOutcome",
    "TrickUseStatus",
]
