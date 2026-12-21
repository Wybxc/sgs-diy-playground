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
  settlement-start armor invalidation (for example 藤甲) precedes its
  nullification window, and an effective nullification cancels the effect for
  that target only. An uncanceled target is offered
  only their own held physical Slash faces and may actually play one
  (``CardOperation.PLAY``, committed into processing and discarded
  immediately, not a Slash use and not affected by Wine); otherwise the
  target keeps their hand and suffers one point of normal damage from the
  user. Later targets resolve even when an earlier target's damage is lethal
  and enters dying, and the physical trick settles to discard only after all
  targets finish;
* a physical ``万箭齐发`` targets every other living player in the same seat
  order as 南蛮入侵. Each target gets its own pending effect and nullification
  window, after the same settlement-start armor invalidation; an uncanceled
  target is offered only their own held physical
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
  are revealed by the system at the end of use pre-settlement into the public
  processing zone, one per target still living at that point (requiring the
  draw pile to already hold that many cards). Thus a user or target who dies
  before the reveal reduces X but does not suppress the system reveal. Each
  remaining target gets
  its own pending ``CardEffect`` and nested 无懈可击 window; an effective
  nullification cancels that target's obtaining. Each uncanceled target then
  chooses one of the remaining revealed cards (public labels, mandatory when
  any remain) and gains it into hand. After all targets finish, any revealed
  cards not obtained are discarded and the trick itself settles to discard;
* a physical ``铁索连环`` chooses one or two distinct living players with
  positive health (including the user) as targets in the given order. The
  trick opens one pending effect per target and runs the nested 无懈可击
  window; an effective nullification cancels only that target's choice and
  leaves its chained status unchanged. For each uncanceled target only the
  executable operation of 横置/重置 applies: an unchained target becomes
  chained and a chained target becomes unchained, without offering an
  inexecutable alternative. The state is stored as the production chained
  mark in engine marks. Chained players later receiving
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
  revalidated against the live table: if the original weapon is still equipped,
  the target is offered their own physical Slash faces as a separate ``USE``
  only while the victim is still a valid living target in range; if the target
  actually uses one, it opens its own ``CardUse``/effect frames and resolves
  against the victim (whose equipped 仁王盾/藤甲 may invalidate the Slash
  unless the attacker's 青釭剑 ignores the victim's armor; otherwise its Evade
  request includes an equipped 八卦阵 unless ignored; an attacker's equipped
  朱雀羽扇 may change a normal Slash to fire before armor checks; damage uses
  the resulting Slash nature and the attacker's 古锭刀 handless target bonus,
  never the attacker's Wine or per-turn Slash limit; the attacker's 麒麟弓 may
  discard one victim mount after positive damage), then settles to discard. If
  the target declines or has no Slash, the still-equipped original weapon card
  is moved into the user's hand instead. If the weapon left the target's
  equipment zone during the nested nullification window, neither operation can
  execute and the outcome is ``UNAVAILABLE`` without inventing a Slash request
  or moving a discarded card. The trick settles to discard last;
* a physical ``过河拆桥`` targets one other living player with positive
  health who has at least one card in the hand, equipment or judgment zone at
  commitment (no distance limit); ``顺手牵羊`` has the same target requirement
  at directed distance one (living-seat base distance with supported equipped
  mounts applied). Both open one pending effect and the same nested 无懈可击
  window; an effective outermost nullification cancels the trick without any
  area choice. Otherwise the user chooses one card from the target's hand,
  equipment or judgment zone through opaque options: each hand card has the identical
  hidden label ``目标的一张暗置手牌``, while each public equipment card has a
  ``装备区：<describe>`` label and each public judgment card has a
  ``判定区：<describe>`` label; ``过河拆桥`` discards the chosen card and
  ``顺手牵羊`` gains it into the user's hand. ``AreaTrickUseOutcome.chosen_area``
  records whether the card came from ``hand``, ``equipment`` or ``judge``; when a
  ``白银狮子`` leaves the target's equipment zone this way and the target is
  wounded, the target recovers one health and ``AreaTrickUseOutcome.recovery``
  records it. If a
  nullification exchange emptied the target's hand, equipment and judgment zone
  after commitment, no choice is opened and the resolved trick settles with
  no card moved. The trick always settles to discard when its flow finishes.

The slice is closed over unimplemented rules: skill grants without a
rule-content definition, equipment outside ``PRODUCTION_EQUIPMENT_KINDS``,
unsupported judgment-area cards, removed-zone cards and a non-empty processing
zone are rejected before commitment. Defined skills may coexist and execute
through the runtime. All eleven implemented ordinary tricks — 【无中生有】, 【决斗】,
【桃园结义】, 【南蛮入侵】, 【万箭齐发】, 【过河拆桥】, 【顺手牵羊】, 【火攻】,
【五谷丰登】, 【铁索连环】 use and 【借刀杀人】 — are also exposed through
``InsightCardRule`` / ``DuelCardRule`` / ``PeachGardenCardRule`` /
``AreaResponseCardRule`` / ``AreaTargetCardRule`` / ``FireAttackCardRule`` /
``HarvestCardRule`` / ``IronChainCardRule`` / ``BorrowSwordCardRule`` and the
shared ``use_card`` / play-action space; 【铁索连环】 recast is exposed through
``IronChainRecastRule`` and the shared ``RecastRequest`` / ``recast_card``
play-action entry; their
before-effect nullification window is the module-level
``resolve_nullification`` helper and the Duel Slash exchange is the shared
``resolve_duel_slashes`` helper. The three delayed tricks
【乐不思蜀】/【兵粮寸断】/【闪电】 are implemented in the adjacent ``delayed``
module; other tricks and different nullification variants are not implemented
as registered card-use rules. The shared refill rule covers short draw piles,
and two insufficient piles enter the historical immediate draw terminal.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import TYPE_CHECKING

from sgs.contracts.choice import Optional, Options
from sgs.contracts.ids import CardEffectId, CardId, CardUseId, PlayerId
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import (
    CardEffect,
    CardOperation,
    CardRequest,
    CardUse,
    CardUseSettlement,
    CommittedCard,
    DamageNature,
    DamageOutcome,
    GeneratedCardUseSettlement,
    RecoveryOutcome,
    ResponsePurpose,
    RuleViolation,
    ViewAsContext,
    describe,
    notify_card_use_opened,
    open_committed_use,
    virtual_card_offers,
)
from sgs.rules.domain.cardoptions import select_card_option, select_hidden_card_option
from sgs.rules.domain.deck import ensure_draw_pile

from .armor import BaguaJudgment
from .basic import EVADE, SLASH_FACES, BasicUseOutcome, CixiongSwordsEffect
from .geometry import (
    EquipmentGeometryError,
    equipped_production_weapon,
    equipped_production_weapon_card,
)
from .play import (
    ClosedPlayRules,
    armor_invalidates_area_trick_card,
    is_chained,
)
from .turn_order import living_turn_anchor
from .usage import (
    RecastRequest,
    UseCardRequest,
    UsePermission,
    UseWaiver,
    recast_card,
    use_card,
)

if TYPE_CHECKING:
    from .delayed import DelayedTrickUseOutcome

ARCHERY = "万箭齐发"
BORROW_SWORD = "借刀杀人"
DISMANTLE = "过河拆桥"
DUEL = "决斗"
FIRE_ATTACK = "火攻"
IRON_CHAIN = "铁索连环"
INSIGHT = "无中生有"
NULLIFY = "无懈可击"
PEACH_GARDEN = "桃园结义"

BORROW_SWORD_SLASH_PERMISSION = UsePermission(
    frozenset(
        {
            UseWaiver.PLAY_PHASE,
            UseWaiver.USE_LIMIT,
            UseWaiver.WINE,
            UseWaiver.TARGET_RANGE,
        }
    )
)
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
    UNAVAILABLE = "unavailable"


class TrickCardArea(StrEnum):
    """Target area from which 过河拆桥/顺手牵羊 moved the chosen card."""

    HAND = "hand"
    EQUIPMENT = "equipment"
    JUDGE = "judge"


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
    additional_materials: tuple[CardId, ...] = ()

    @property
    def materials(self) -> tuple[CardId, ...]:
        return (self.card, *self.additional_materials)


@dataclass(frozen=True, slots=True)
class DuelSlash:
    """One physical Slash face actually played (not used) during a Duel.

    ``use`` is the target-less ``CardUse`` identity opened for this ``PLAY``
    in its own ``card_use`` resolution frame under the Duel's effect frame.
    """

    player: PlayerId
    card: CardId
    use: CardUse
    additional_materials: tuple[CardId, ...] = ()

    @property
    def materials(self) -> tuple[CardId, ...]:
        return (self.card, *self.additional_materials)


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
    additional_materials: tuple[CardId, ...] = ()

    @property
    def materials(self) -> tuple[CardId, ...]:
        return () if self.slash is None else (self.slash, *self.additional_materials)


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
    an effective 无懈可击 canceled this target's effect. ``invalidated_by`` is
    set when the card is ineffective against this target (uninjured): per the
    shared invalidity rule no before-effect nullification window is generated
    and the target is not canceled. Otherwise ``recovery`` holds the recovery
    outcome.
    """

    target: PlayerId
    effect: CardEffect
    canceled: bool
    recovery: RecoveryOutcome | None = None
    invalidated_by: str | None = None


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
    additional_materials: tuple[CardId, ...] = ()

    @property
    def materials(self) -> tuple[CardId, ...]:
        return () if self.evade is None else (self.evade, *self.additional_materials)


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
    an effective 无懈可击 canceled this target's effect, leaving its chained
    status unchanged. Otherwise only the executable horizontal/vertical
    operation applies and ``chained_after`` reports the resulting production
    chained status.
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
    records any 白银狮子 loss recovery they triggered. ``follow_up_slash``
    mirrors the nested Slash outcome used by an equipped 青龙偃月刀 after this
    Slash was evaded (otherwise ``None``). ``cixiong_swords`` mirrors an
    accepted 雌雄双股剑 opposite-sex target choice on this forced Slash
    (otherwise ``None``). ``evade_requirement``, ``evades``, ``response_uses``
    and ``bagua_judgments`` mirror every sequential Evade requirement and
    response from ``BasicUseOutcome``; the older singular ``evade``,
    ``response_use`` and ``bagua`` fields mirror the first of each sequence.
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
    follow_up_slash: BasicUseOutcome | None = None
    cixiong_swords: CixiongSwordsEffect | None = None
    evades: tuple[CommittedCard, ...] = ()
    response_uses: tuple[CardUse, ...] = ()
    bagua_judgments: tuple[BaguaJudgment, ...] = ()
    evade_requirement: int = 1


@dataclass(frozen=True, slots=True)
class BorrowSwordUseOutcome:
    """Typed observation of one completed production 借刀杀人 use.

    ``status`` is ``NULLIFIED`` when an effective outermost 无懈可击 canceled
    the trick (neither ``slash`` nor ``weapon`` is set), otherwise
    ``RESOLVED``, or ``UNAVAILABLE`` when the original target weapon is no
    longer equipped after the nested nullification window (so neither the
    Slash response nor the fallback transfer can execute). ``slash`` is the
    target's actually used Slash when one was played; ``weapon`` is the same
    physical weapon card actually moved from the target's equipment zone into
    the user's hand when the target declined or could not use a Slash.
    ``victim`` is the chosen victim parameter.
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
    additional_materials: tuple[CardId, ...] = ()


@dataclass(frozen=True, slots=True)
class AreaTrickUseOutcome:
    """Typed observation of one completed production 过河拆桥 or 顺手牵羊 use.

    ``effects`` holds the single target effect and ``nullifications`` the
    nested 无懈可击 chain, if any. ``chosen`` is the actual target card moved
    when the effect resolved and ``chosen_area`` is the target area it came
    from; both are ``None`` when canceled or when the target had no card left
    in hand, equipment or judgment after a nullification exchange. ``recovery`` records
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


async def resolve_nullification(
    rules: ClosedPlayRules, target_effect: CardEffect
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

    ledger = rules.context.card_uses
    if not ledger.is_pending(target_effect):
        msg = "a nullification window requires a pending card effect"
        raise TrickRuleViolation(msg)
    state = rules._state
    current = living_turn_anchor(state)
    if current is None:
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
        response = await rules.context.request_card(
            CardRequest(
                player=responder,
                names=frozenset((NULLIFY,)),
                operation=CardOperation.USE,
                prompt=f"是否使用一张【无懈可击】抵消【{target_name}】？",
                options_prompt="请选择要使用的【无懈可击】",
                label_prefix="使用",
                reason="standard_military.tricks/nullify",
                commit_reason="standard_military.tricks/use-Nullify",
                purpose=ResponsePurpose.NULLIFY,
                source_use=target_effect.use,
                source_effect=target_effect.id,
            )
        )
        if response is not None:
            rules._require_committed_materials_in_processing(response, label="Nullification card")
            materials = response.logical.materials
            chosen = materials[0]
            with open_committed_use(rules.context, response, responder) as play_settlement:
                await notify_card_use_opened(rules.context, play_settlement.use)
                with play_settlement.effect(target_effect=target_effect.id) as nullify_effect:
                    nested_canceled, nested_uses = await resolve_nullification(
                        rules, nullify_effect
                    )
                rules._require_committed_materials_in_processing(
                    response, label="Nullification card"
                )
                effective = not nested_canceled
                disposition = "takes effect" if effective else "is canceled"
                await rules._discard_cards(
                    response.logical.materials,
                    responder,
                    summary=f"Nullify {disposition}; settled to discard",
                )
                record = NullificationUse(
                    responder, chosen, nullify_effect, effective, materials[1:]
                )
                return effective, (record, *nested_uses)
        cursor = seats[(positions[responder] + 1) % len(seats)]
    return False, ()


async def resolve_duel_slashes(
    rules: ClosedPlayRules,
    card: CardId | None,
    user: PlayerId,
    target: PlayerId,
    *,
    source_use: CardUseId,
    source_effect: CardEffectId,
    required_slashes: Mapping[PlayerId, int] | None = None,
) -> tuple[tuple[DuelSlash, ...], DamageOutcome | None]:
    """Ask the two Duel participants in turn to actually play a Slash face.

    Returns the Slashes actually played in play order and the typed damage
    outcome dealt to the first participant who did not play. Each played
    Slash is committed as ``CardOperation.PLAY`` into processing and
    immediately settles to discard before the other participant decides.
    ``required_slashes`` may carry the per-responder requirements frozen when
    the Duel target was specified. Without it, callers get the live query for
    backwards-compatible direct helper use; the production Duel plan always
    passes its frozen mapping so later grant loss cannot rewrite the exchange.
    The damage is one point of normal nature regardless of which Slash
    face was played and ignores any armed Wine.
    """

    if required_slashes is not None:
        if set(required_slashes) != {user, target}:
            msg = "Duel requirements must name both the user and the target"
            raise TrickRuleViolation(msg)
        if any(
            isinstance(count, bool) or not isinstance(count, int) or count < 1
            for count in required_slashes.values()
        ):
            msg = "Duel requirements must be positive integers for both participants"
            raise TrickRuleViolation(msg)
    played: list[DuelSlash] = []
    responder, other = target, user
    state = rules._state
    while True:
        required = (
            rules.context.queries.duel_slash_count(other)
            if required_slashes is None
            else required_slashes[responder]
        )
        for _ in range(required):
            if not _is_living_positive(state, responder) or not _is_living_positive(state, other):
                return tuple(played), None
            response = await rules.context.request_card(
                CardRequest(
                    player=responder,
                    names=SLASH_FACES,
                    operation=CardOperation.PLAY,
                    prompt="是否打出一张【杀】响应【决斗】？",
                    options_prompt="请选择要打出的【杀】",
                    label_prefix="打出",
                    reason="standard_military.tricks/duel_slash",
                    commit_reason="standard_military.tricks/duel-play-Slash",
                    purpose=ResponsePurpose.SLASH_PLAY,
                    source_card=card,
                    source_use=source_use,
                    source_effect=source_effect,
                    beneficiary=responder,
                )
            )
            if response is None:
                if not _is_living_positive(state, responder) or not _is_living_positive(
                    state, other
                ):
                    return tuple(played), None
                damage = (
                    await rules._deal_production_damage(
                        other,
                        responder,
                        1,
                        nature=DamageNature.NORMAL,
                        card=card,
                        source_effect=source_effect,
                    )
                ).outcome
                return tuple(played), damage
            rules._require_committed_materials_in_processing(response, label="Duel Slash")
            materials = response.logical.materials
            chosen = materials[0]
            with open_committed_use(rules.context, response, responder) as play_settlement:
                await notify_card_use_opened(rules.context, play_settlement.use)
                play_use = play_settlement.use
                await rules._discard_cards(
                    response.logical.materials,
                    responder,
                    summary="Duel Slash played; settled to discard",
                )
            played.append(DuelSlash(responder, chosen, play_use, materials[1:]))
            if not _is_living_positive(state, responder) or not _is_living_positive(state, other):
                return tuple(played), None
        responder, other = other, responder


async def resolve_area_response_trick(
    rules: ClosedPlayRules,
    settlement: CardUseSettlement,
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
    final_discard_summary: str,
    armor_evade: bool = False,
) -> tuple[
    CommittedCard,
    CardUse,
    tuple[CardEffect, ...],
    tuple[_AreaTargetResult, ...],
    tuple[NullificationUse, ...],
]:
    """Settle every target of one area response trick inside a shared use.

    Each target opens its own pending effect inside a resolution frame.
    Settlement-start armor invalidation (such as 藤甲) is checked first, so an
    invalidated target never reaches its before-effect 无懈可击 window or
    response request. Other targets get their own nested 无懈可击 window; an
    uncanceled target is offered only physical cards in ``response_names`` as
    a ``PLAY`` commitment, which settles to discard immediately; otherwise the
    user deals one point of normal damage. The trick settles to discard after
    all targets finish.
    """

    results: list[_AreaTargetResult] = []
    nullifications: list[NullificationUse] = []
    state = rules._state
    for order, target in enumerate(targets):
        target_state = state.players.get(target)
        if target_state is None or not target_state.alive or target_state.health <= 0:
            # Death removes the character from later settlement; the original
            # use's target list remains an immutable commitment snapshot.
            continue
        with settlement.effect(target=target, order=order) as effect:
            invalidated_by = armor_invalidates_area_trick_card(rules.context, target, name)
            if invalidated_by is not None:
                results.append(
                    _AreaTargetResult(
                        target,
                        effect,
                        canceled=False,
                        invalidated_by=invalidated_by,
                    )
                )
                continue
            canceled, chain = await resolve_nullification(rules, effect)
            nullifications.extend(chain)
            if not _is_living_positive(state, target):
                continue
            if canceled:
                results.append(_AreaTargetResult(target, effect, canceled=True))
                continue
            bagua: BaguaJudgment | None = None
            response_use: CardUse | None = None
            if armor_evade:
                answered = await rules._request_evade(
                    target,
                    prompt=response_prompt,
                    options_prompt=response_options_prompt,
                    reason=response_reason,
                    commit_reason=response_commit_reason,
                    source_card=card,
                    source_use=settlement.use.id,
                    source_effect=effect.id,
                )
                response = answered.committed
                evaded = answered.evaded
                bagua = answered.bagua
                response_use = answered.virtual_use
            else:
                response = await rules.context.request_card(
                    CardRequest(
                        player=target,
                        names=response_names,
                        operation=CardOperation.PLAY,
                        prompt=response_prompt,
                        options_prompt=response_options_prompt,
                        label_prefix="打出",
                        reason=response_reason,
                        commit_reason=response_commit_reason,
                        purpose=ResponsePurpose.SLASH_PLAY,
                        source_card=card,
                        source_use=settlement.use.id,
                        source_effect=effect.id,
                        beneficiary=target,
                    )
                )
                evaded = response is not None
            if evaded:
                chosen: CardId | None = None
                additional_materials: tuple[CardId, ...] = ()
                if response is not None:
                    rules._require_committed_materials_in_processing(
                        response, label="Area response"
                    )
                    materials = response.logical.materials
                    chosen = materials[0]
                    additional_materials = materials[1:]
                    with open_committed_use(rules.context, response, target) as play_settlement:
                        await notify_card_use_opened(rules.context, play_settlement.use)
                        response_use = play_settlement.use
                        await rules._discard_cards(
                            response.logical.materials,
                            target,
                            summary=response_discard_summary,
                        )
                results.append(
                    _AreaTargetResult(
                        target,
                        effect,
                        canceled=False,
                        played=chosen,
                        response_use=response_use,
                        bagua=bagua,
                        additional_materials=additional_materials,
                    )
                )
                continue
            damage = (
                await rules._deal_production_damage(
                    user,
                    target,
                    1,
                    nature=DamageNature.NORMAL,
                    card=card,
                    source_effect=effect.id,
                )
            ).outcome
            results.append(
                _AreaTargetResult(target, effect, canceled=False, damage=damage, bagua=bagua)
            )
    await rules._settle_committed_materials(
        settlement.committed, user, summary=final_discard_summary
    )
    return (
        settlement.committed,
        settlement.use,
        tuple(settlement.effects),
        tuple(results),
        tuple(nullifications),
    )


def require_area_trick_target(
    rules: ClosedPlayRules, user: PlayerId, target: PlayerId, label: str
) -> None:
    state = rules._state
    target_state = state.players.get(target)
    if target_state is None or target == user or not target_state.alive or target_state.health <= 0:
        msg = f"{label} target must be another living player with positive health"
        raise rules.violation(msg)
    if not _target_has_area_card(state, target):
        msg = f"{label} target must have a card in their hand, equipment or judgment zone"
        raise rules.violation(msg)


def _target_has_area_card(state: GameState, target: PlayerId) -> bool:
    return bool(
        state.hand(target)
        or state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, target))
        or state.cards_in(ZoneRef(ZoneKind.JUDGE, target))
    )


def _is_living_positive(state: GameState, player: PlayerId) -> bool:
    member = state.players.get(player)
    return member is not None and member.alive and member.health > 0


async def choose_target_area_card(
    rules: ClosedPlayRules, user: PlayerId, target: PlayerId, *, prompt: str, reason: str
) -> tuple[CardId, TrickCardArea] | None:
    """Let ``user`` pick a target hand, equipment or judgment card via options."""

    state = rules._state
    held = tuple(state.hand(target))
    equipped = tuple(state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, target)))
    judged = tuple(state.cards_in(ZoneRef(ZoneKind.JUDGE, target)))
    if not held and not equipped and not judged:
        return None
    options = (
        tuple(
            select_hidden_card_option(
                "目标的一张暗置手牌",
                card,
                state=state,
                card=card,
                observer=user,
                intent="choose",
            )
            for card in held
        )
        + tuple(
            select_card_option(
                f"装备区：{describe(state.cards[card])}",
                card,
                state=state,
                card=card,
                observer=user,
                visibility="public",
                intent="choose",
            )
            for card in equipped
        )
        + tuple(
            select_card_option(
                f"判定区：{describe(state.cards[card])}",
                card,
                state=state,
                card=card,
                observer=user,
                visibility="public",
                intent="choose",
            )
            for card in judged
        )
    )
    chosen: CardId = await rules.context.choose(user, Options(prompt, options), reason=reason)
    if chosen in held and chosen in state.hand(target):
        area = TrickCardArea.HAND
    elif chosen in equipped and chosen in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, target)):
        area = TrickCardArea.EQUIPMENT
    elif chosen in judged and chosen in state.cards_in(ZoneRef(ZoneKind.JUDGE, target)):
        area = TrickCardArea.JUDGE
    else:
        msg = "area choice no longer selects a card in the target's areas"
        raise rules.violation(msg)
    return chosen, area


async def resolve_area_trick(
    rules: ClosedPlayRules,
    settlement: CardUseSettlement,
    *,
    user: PlayerId,
    card: CardId,
    target: PlayerId,
    name: str,
    gain: bool,
) -> AreaTrickUseOutcome:
    """Settle one single-target area trick inside a shared use."""

    prefix = f"standard_military.tricks/{'Snatch' if gain else 'Dismantle'}"
    rules._require_committed_materials_in_processing(settlement.committed, label=f"{name} card")
    with settlement.effect(target=target) as effect:
        canceled, nullifications = await resolve_nullification(rules, effect)
        if canceled:
            outcome = AreaTrickUseOutcome(
                TrickUseStatus.NULLIFIED,
                user,
                (target,),
                settlement.committed,
                settlement.use,
                (effect,),
                nullifications=nullifications,
            )
        elif not _is_living_positive(rules._state, target) or not _is_living_positive(
            rules._state, user
        ):
            outcome = AreaTrickUseOutcome(
                TrickUseStatus.UNAVAILABLE,
                user,
                (target,),
                settlement.committed,
                settlement.use,
                (effect,),
                nullifications=nullifications,
            )
        else:
            picked = await choose_target_area_card(
                rules,
                user,
                target,
                prompt=(
                    "请选择要获得的目标区域内一张牌" if gain else "请选择要弃置的目标区域内一张牌"
                ),
                reason=(
                    "standard_military.tricks/snatch_choice"
                    if gain
                    else "standard_military.tricks/dismantle_choice"
                ),
            )
            if picked is None:
                outcome = AreaTrickUseOutcome(
                    TrickUseStatus.NO_CARD,
                    user,
                    (target,),
                    settlement.committed,
                    settlement.use,
                    (effect,),
                    nullifications=nullifications,
                )
            else:
                chosen, area = picked
                loss_recovery: RecoveryOutcome | None = None
                if gain:
                    recoveries = await rules._move_cards(
                        (chosen,),
                        ZoneRef(ZoneKind.HAND, user),
                        reason=f"{prefix} gains chosen target {area.value} card",
                        actor=user,
                    )
                else:
                    recoveries = await rules._discard(
                        chosen,
                        user,
                        summary=f"Dismantle discards chosen target {area.value} card",
                    )
                if recoveries:
                    loss_recovery = recoveries[-1]
                outcome = AreaTrickUseOutcome(
                    TrickUseStatus.GAINED if gain else TrickUseStatus.DISCARDED,
                    user,
                    (target,),
                    settlement.committed,
                    settlement.use,
                    (effect,),
                    nullifications=nullifications,
                    chosen=chosen,
                    chosen_area=area,
                    recovery=loss_recovery,
                )
    await rules._discard_committed(
        settlement.committed,
        user,
        summary=(
            "Snatch resolved; settled to discard"
            if gain
            else "Dismantle resolved; settled to discard"
        ),
    )
    return outcome


@dataclass(frozen=True, slots=True)
class _AreaResponseRuleSpec:
    name: str
    response_names: frozenset[str]
    response_prompt: str
    response_options_prompt: str
    response_reason: str
    response_commit_reason: str
    response_discard_summary: str
    use_reason: str
    final_discard_summary: str
    armor_evade: bool = False


_AREA_RESPONSE_SPECS: dict[str, _AreaResponseRuleSpec] = {
    SAVAGE: _AreaResponseRuleSpec(
        SAVAGE,
        SLASH_FACES,
        "是否打出一张【杀】响应【南蛮入侵】？",
        "请选择要打出的【杀】",
        "standard_military.tricks/savage_slash",
        "standard_military.tricks/savage-play-Slash",
        "Savage Assault Slash played; settled to discard",
        "standard_military.tricks/use-Savage",
        "Savage Assault resolved; settled to discard",
    ),
    ARCHERY: _AreaResponseRuleSpec(
        ARCHERY,
        frozenset((EVADE,)),
        "是否打出一张【闪】响应【万箭齐发】？",
        "请选择要打出的【闪】",
        "standard_military.tricks/archery_evade",
        "standard_military.tricks/archery-play-Evade",
        "Archery Attack Evade played; settled to discard",
        "standard_military.tricks/use-Archery",
        "Archery Attack resolved; settled to discard",
        True,
    ),
}


@dataclass(frozen=True, slots=True)
class AreaResponseUsePlan:
    """Prepared 南蛮入侵 or 万箭齐发 use through the shared card-use entry."""

    rules: ClosedPlayRules
    request: UseCardRequest
    card: CardId
    name: str
    targets: tuple[PlayerId, ...]

    @property
    def on_commit(self) -> None:
        return None

    async def resolve(self, settlement: CardUseSettlement) -> SavageUseOutcome | ArcheryUseOutcome:
        rules = self.rules
        user = self.request.user
        spec = _AREA_RESPONSE_SPECS[self.name]
        targets = settlement.targets
        rules._require_committed_materials_in_processing(
            settlement.committed, label=f"{self.name} card"
        )
        committed, use, effects, raw_results, nullifications = await resolve_area_response_trick(
            rules,
            settlement,
            user=user,
            card=self.card,
            name=self.name,
            targets=targets,
            response_names=spec.response_names,
            response_prompt=spec.response_prompt,
            response_options_prompt=spec.response_options_prompt,
            response_reason=spec.response_reason,
            response_commit_reason=spec.response_commit_reason,
            response_discard_summary=spec.response_discard_summary,
            final_discard_summary=spec.final_discard_summary,
            armor_evade=spec.armor_evade,
        )
        if committed != settlement.committed or use != settlement.use:
            msg = f"{self.name} settlement identities diverged from the shared use"
            raise TrickRuleViolation(msg)
        status = TrickUseStatus.RESOLVED
        if self.name == SAVAGE:
            results = tuple(
                SavageTargetOutcome(
                    result.target,
                    result.effect,
                    result.canceled,
                    slash=result.played,
                    damage=result.damage,
                    response_use=result.response_use,
                    invalidated_by=result.invalidated_by,
                    additional_materials=result.additional_materials,
                )
                for result in raw_results
            )
            return SavageUseOutcome(
                status,
                user,
                targets,
                committed,
                use,
                effects,
                results,
                nullifications,
            )
        archery_results = tuple(
            ArcheryTargetOutcome(
                result.target,
                result.effect,
                result.canceled,
                evade=result.played,
                damage=result.damage,
                response_use=result.response_use,
                bagua=result.bagua,
                invalidated_by=result.invalidated_by,
                additional_materials=result.additional_materials,
            )
            for result in raw_results
        )
        return ArcheryUseOutcome(
            status,
            user,
            targets,
            committed,
            use,
            effects,
            archery_results,
            nullifications,
        )


@dataclass(frozen=True, slots=True)
class AreaResponseCardRule:
    """Shared 南蛮入侵/万箭齐发 card-use rule for play and action space."""

    def accepts(self, name: str) -> bool:
        return name in _AREA_RESPONSE_SPECS

    def _targets(
        self, rules: ClosedPlayRules, player: PlayerId, name: str, *, require: bool
    ) -> tuple[PlayerId, ...]:
        try:
            living = rules.context.queries.living_order(start=player)
        except RuleViolation as error:
            if require:
                raise rules.violation(str(error)) from None
            return ()
        targets = living[1:]
        if not targets and require:
            msg = f"{name} needs at least one other living player as a target"
            raise rules.violation(msg)
        return targets

    def propose(self, rules: ClosedPlayRules, player: PlayerId) -> tuple[UseCardRequest, ...]:
        state = rules._state
        actor = state.players.get(player)
        if actor is None or not actor.alive or actor.health <= 0:
            return ()
        requests: list[UseCardRequest] = []
        for card in state.hand(player):
            name = state.cards[card].name
            if name not in _AREA_RESPONSE_SPECS:
                continue
            targets = self._targets(rules, player, name, require=False)
            if not targets:
                continue
            requests.append(
                UseCardRequest(
                    user=player,
                    name=name,
                    materials=(card,),
                    targets=targets,
                    reason=_AREA_RESPONSE_SPECS[name].use_reason,
                )
            )
        return tuple(requests)

    def plan(self, rules: ClosedPlayRules, request: UseCardRequest) -> AreaResponseUsePlan:
        if request.name not in _AREA_RESPONSE_SPECS:
            msg = f"no area-response rule accepts {request.name!r}"
            raise rules.violation(msg)
        if request.committed is not None:
            msg = f"{request.name} use must be a fresh commitment"
            raise rules.violation(msg)
        if request.operation is not CardOperation.USE:
            msg = f"{request.name} card use requires the USE operation"
            raise rules.violation(msg)
        rules._require_supported_table()
        if len(request.materials) != 1:
            msg = f"{request.name} use needs exactly one physical material"
            raise rules.violation(msg)
        user = request.user
        card = request.materials[0]
        rules._require_play_card(user, card, frozenset((request.name,)))
        targets = self._targets(rules, user, request.name, require=True)
        if request.targets != targets:
            msg = (
                f"{request.name} targets must be every other living player "
                "in seat order after the user"
            )
            raise rules.violation(msg)
        return AreaResponseUsePlan(rules, request, card, request.name, targets)


AREA_RESPONSE_CARD_RULE = AreaResponseCardRule()


@dataclass(frozen=True, slots=True)
class AreaTargetCardUsePlan:
    """Prepared 过河拆桥 or 顺手牵羊 use through the shared card-use entry."""

    rules: ClosedPlayRules
    request: UseCardRequest
    card: CardId
    target: PlayerId
    name: str
    gain: bool

    @property
    def on_commit(self) -> None:
        return None

    async def resolve(self, settlement: CardUseSettlement) -> AreaTrickUseOutcome:
        targets = settlement.targets
        if len(targets) != 1:
            msg = f"{self.name} settlement must retain exactly one live target"
            raise self.rules.violation(msg)
        return await resolve_area_trick(
            self.rules,
            settlement,
            user=self.request.user,
            card=self.card,
            target=targets[0],
            name=self.name,
            gain=self.gain,
        )


@dataclass(frozen=True, slots=True)
class AreaTargetCardRule:
    """Shared 过河拆桥/顺手牵羊 card-use rule for play and action space."""

    def accepts(self, name: str) -> bool:
        return name in (DISMANTLE, SNATCH)

    def propose(self, rules: ClosedPlayRules, player: PlayerId) -> tuple[UseCardRequest, ...]:
        state = rules._state
        actor = state.players.get(player)
        if actor is None or not actor.alive or actor.health <= 0:
            return ()
        targets = tuple(
            other
            for other, target_state in state.players.items()
            if other != player
            and target_state.alive
            and target_state.health > 0
            and _target_has_area_card(state, other)
        )
        if not targets:
            return ()
        requests: list[UseCardRequest] = []
        for card in state.hand(player):
            name = state.cards[card].name
            if name not in (DISMANTLE, SNATCH):
                continue
            prefix = "Snatch" if name == SNATCH else "Dismantle"
            for target in targets:
                if name == SNATCH:
                    try:
                        limit = rules.context.queries.trick_distance_limit(player, name)
                        distance = rules.context.queries.distance(player, target)
                    except RuleViolation:
                        continue
                    if limit is not None and distance > limit:
                        continue
                requests.append(
                    UseCardRequest(
                        user=player,
                        name=name,
                        materials=(card,),
                        targets=(target,),
                        reason=f"standard_military.tricks/{prefix}-use",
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
                    virtual.name not in (DISMANTLE, SNATCH)
                    or virtual.source_skill is None
                    or virtual.source_instance is None
                ):
                    continue
                prefix = "Snatch" if virtual.name == SNATCH else "Dismantle"
                for target in targets:
                    if virtual.name == SNATCH:
                        try:
                            limit = rules.context.queries.trick_distance_limit(player, virtual.name)
                            distance = rules.context.queries.distance(player, target)
                        except RuleViolation:
                            continue
                        if limit is not None and distance > limit:
                            continue
                    requests.append(
                        UseCardRequest(
                            user=player,
                            name=virtual.name,
                            materials=virtual.materials,
                            targets=(target,),
                            source_skill=virtual.source_skill,
                            source_instance=virtual.source_instance,
                            permission=virtual.permission,
                            rule_effects=virtual.rule_effects,
                            reason=f"standard_military.tricks/{prefix}-use",
                        )
                    )
        return tuple(requests)

    def plan(self, rules: ClosedPlayRules, request: UseCardRequest) -> AreaTargetCardUsePlan:
        name = request.name
        gain = name == SNATCH
        if name not in (DISMANTLE, SNATCH):
            msg = f"no area-target rule accepts {name!r}"
            raise rules.violation(msg)
        if request.committed is not None:
            msg = f"{name} use must be a fresh commitment"
            raise rules.violation(msg)
        if request.operation is not CardOperation.USE:
            msg = f"{name} card use requires the USE operation"
            raise rules.violation(msg)
        rules._require_supported_table()
        if len(request.materials) != 1:
            msg = f"{name} use needs exactly one physical material"
            raise rules.violation(msg)
        if len(request.targets) != 1:
            msg = f"{name} must target exactly one other living player"
            raise rules.violation(msg)
        user = request.user
        card = request.materials[0]
        target = request.targets[0]
        converted = request.source_skill is not None or request.source_instance is not None
        if converted:
            rules._require_converted_play_card(request, frozenset((name,)))
        else:
            rules._require_play_card(user, card, frozenset((name,)))
        require_area_trick_target(rules, user, target, "Snatch" if gain else "Dismantle")
        if gain:
            limit = rules.context.queries.trick_distance_limit(user, name)
            distance = rules.context.queries.distance(user, target)
            if limit is not None and distance > limit:
                msg = (
                    "Snatch target must be at distance one in this slice"
                    if limit == 1
                    else f"Snatch target exceeds the active distance limit {limit}"
                )
                raise rules.violation(msg)
        return AreaTargetCardUsePlan(rules, request, card, target, name, gain)


AREA_TARGET_CARD_RULE = AreaTargetCardRule()


@dataclass(frozen=True, slots=True)
class FireAttackUsePlan:
    """Prepared physical 火攻 use through the shared card-use entry."""

    rules: ClosedPlayRules
    request: UseCardRequest
    card: CardId
    target: PlayerId

    @property
    def on_commit(self) -> None:
        return None

    async def resolve(self, settlement: CardUseSettlement) -> FireAttackUseOutcome:
        rules = self.rules
        user = self.request.user
        targets = settlement.targets
        if len(targets) != 1:
            msg = "Fire Attack settlement must retain exactly one live target"
            raise rules.violation(msg)
        target = targets[0]
        state = rules._state
        outcome: FireAttackUseOutcome
        rules._require_committed_materials_in_processing(
            settlement.committed, label="Fire Attack card"
        )
        with settlement.effect(target=target) as effect:
            canceled, nullifications = await resolve_nullification(rules, effect)
            if canceled:
                outcome = FireAttackUseOutcome(
                    TrickUseStatus.NULLIFIED,
                    user,
                    (target,),
                    settlement.committed,
                    settlement.use,
                    (effect,),
                    nullifications=nullifications,
                )
            elif not _is_living_positive(state, target):
                outcome = FireAttackUseOutcome(
                    TrickUseStatus.UNAVAILABLE,
                    user,
                    (target,),
                    settlement.committed,
                    settlement.use,
                    (effect,),
                    nullifications=nullifications,
                )
            else:
                hand = state.hand(target)
                if not hand:
                    outcome = FireAttackUseOutcome(
                        TrickUseStatus.NO_CARD,
                        user,
                        (target,),
                        settlement.committed,
                        settlement.use,
                        (effect,),
                        nullifications=nullifications,
                    )
                else:
                    reveal_options = tuple(
                        select_card_option(
                            describe(state.cards[card_id]),
                            card_id,
                            state=state,
                            card=card_id,
                            observer=target,
                            visibility="own",
                            intent="reveal",
                        )
                        for card_id in hand
                    )
                    revealed_id: CardId = await rules.context.choose(
                        target,
                        Options("请选择要展示的一张手牌", reveal_options),
                        reason="standard_military.tricks/fire_attack_reveal",
                    )
                    if revealed_id not in hand or revealed_id not in state.hand(target):
                        msg = "Fire Attack reveal no longer selects a card held by the target"
                        raise rules.violation(msg)
                    revealed = await rules.context.reveal_hand_card(
                        target,
                        revealed_id,
                        reason="standard_military.tricks/Fire-Attack reveal",
                    )
                    if not _is_living_positive(state, user) or not _is_living_positive(
                        state, target
                    ):
                        outcome = FireAttackUseOutcome(
                            TrickUseStatus.UNAVAILABLE,
                            user,
                            (target,),
                            settlement.committed,
                            settlement.use,
                            (effect,),
                            nullifications=nullifications,
                            revealed=revealed_id,
                        )
                    else:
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
                                select_card_option(
                                    describe(state.cards[card_id]),
                                    card_id,
                                    state=state,
                                    card=card_id,
                                    observer=user,
                                    visibility="own",
                                    intent="discard",
                                )
                                for card_id in matching
                            )
                            chosen: CardId | None = await rules.context.choose(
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
                                    raise rules.violation(msg)
                                discarded = chosen
                                await rules._discard(
                                    chosen,
                                    user,
                                    summary="Fire Attack discarded matching-suit card",
                                )
                                if not _is_living_positive(state, target):
                                    status = TrickUseStatus.UNAVAILABLE
                                else:
                                    damage = (
                                        await rules._deal_production_damage(
                                            user,
                                            target,
                                            1,
                                            nature=DamageNature.FIRE,
                                            card=self.card,
                                            source_effect=effect.id,
                                        )
                                    ).outcome
                                    status = TrickUseStatus.DAMAGED
                        outcome = FireAttackUseOutcome(
                            status,
                            user,
                            (target,),
                            settlement.committed,
                            settlement.use,
                            (effect,),
                            nullifications=nullifications,
                            revealed=revealed_id,
                            discarded=discarded,
                            damage=damage,
                        )
        await rules._settle_committed_materials(
            settlement.committed, user, summary="Fire Attack resolved; settled to discard"
        )
        return outcome


@dataclass(frozen=True, slots=True)
class FireAttackCardRule:
    """Shared 火攻 card-use rule for play-phase usage and action space."""

    def accepts(self, name: str) -> bool:
        return name == FIRE_ATTACK

    def propose(self, rules: ClosedPlayRules, player: PlayerId) -> tuple[UseCardRequest, ...]:
        state = rules._state
        actor = state.players.get(player)
        if actor is None or not actor.alive or actor.health <= 0:
            return ()
        targets = tuple(
            target
            for target, target_state in state.players.items()
            if target_state.alive and target_state.health > 0 and state.hand(target)
        )
        if not targets:
            return ()
        requests: list[UseCardRequest] = []
        for card in state.hand(player):
            if state.cards[card].name != FIRE_ATTACK:
                continue
            for target in targets:
                requests.append(
                    UseCardRequest(
                        user=player,
                        name=FIRE_ATTACK,
                        materials=(card,),
                        targets=(target,),
                        reason="standard_military.tricks/use-Fire-Attack",
                    )
                )
        return tuple(requests)

    def plan(self, rules: ClosedPlayRules, request: UseCardRequest) -> FireAttackUsePlan:
        if request.committed is not None:
            msg = "Fire Attack use must be a fresh commitment"
            raise rules.violation(msg)
        if request.operation is not CardOperation.USE:
            msg = "Fire Attack card use requires the USE operation"
            raise rules.violation(msg)
        rules._require_supported_table()
        if len(request.materials) != 1:
            msg = "Fire Attack use needs exactly one physical material"
            raise rules.violation(msg)
        if len(request.targets) != 1:
            msg = "Fire Attack must target exactly one living player"
            raise rules.violation(msg)
        user = request.user
        card = request.materials[0]
        target = request.targets[0]
        rules._require_play_card(user, card, frozenset((request.name,)))
        target_state = rules._state.players.get(target)
        if target_state is None or not target_state.alive or target_state.health <= 0:
            msg = "Fire Attack target must be a living player with positive health"
            raise rules.violation(msg)
        if not rules._state.hand(target):
            msg = "Fire Attack target must have a hand card in this slice"
            raise rules.violation(msg)
        return FireAttackUsePlan(rules, request, card, target)


FIRE_ATTACK_CARD_RULE = FireAttackCardRule()


@dataclass(frozen=True, slots=True)
class HarvestUsePlan:
    """Prepared physical 五谷丰登 use through the shared card-use entry."""

    rules: ClosedPlayRules
    request: UseCardRequest
    card: CardId
    targets: tuple[PlayerId, ...]

    @property
    def on_commit(self) -> None:
        return None

    async def resolve(self, settlement: CardUseSettlement) -> HarvestUseOutcome:
        rules = self.rules
        user = self.request.user
        state = rules._state
        targets = settlement.targets
        rules._require_committed_materials_in_processing(settlement.committed, label="Harvest card")
        # sn=122 action 1 and footnote[41]: dead targets are removed from the
        # target list at the end of pre-settlement, so X excludes them, while
        # the system still performs the reveal even if the user died.
        reveal_count = sum(1 for target in targets if _is_living_positive(state, target))
        revealed = await ensure_draw_pile(
            rules.context,
            reveal_count,
            reason="standard_military.tricks/Harvest reveals top cards",
        )
        await rules._move_cards(
            revealed,
            ZoneRef(ZoneKind.PROCESSING),
            reason="standard_military.tricks/Harvest reveals top cards",
            actor=user,
        )
        remaining = list(revealed)
        results: list[HarvestTargetOutcome] = []
        nullifications: list[NullificationUse] = []
        for order, target in enumerate(targets):
            member = state.players.get(target)
            if member is None or not member.alive or member.health <= 0:
                continue
            with settlement.effect(target=target, order=order) as effect:
                canceled, chain = await resolve_nullification(rules, effect)
                nullifications.extend(chain)
                if not _is_living_positive(state, target):
                    continue
                if canceled:
                    results.append(HarvestTargetOutcome(target, effect, canceled=True))
                    continue
                chosen: CardId | None = None
                if remaining:
                    options = tuple(
                        select_card_option(
                            describe(state.cards[card_id]),
                            card_id,
                            state=state,
                            card=card_id,
                            observer=target,
                            visibility="public",
                            intent="gain",
                        )
                        for card_id in remaining
                    )
                    chosen = await rules.context.choose(
                        target,
                        Options("请选择要获得的一张亮出的牌", options),
                        reason="standard_military.tricks/harvest",
                    )
                    if chosen not in remaining or chosen not in state.cards_in(
                        ZoneRef(ZoneKind.PROCESSING)
                    ):
                        msg = "五谷丰登 choice no longer selects a currently revealed card"
                        raise rules.violation(msg)
                    remaining.remove(chosen)
                    await rules._move_cards(
                        (chosen,),
                        ZoneRef(ZoneKind.HAND, target),
                        reason="standard_military.tricks/Harvest gains chosen revealed card",
                        actor=target,
                    )
                results.append(HarvestTargetOutcome(target, effect, canceled=False, chosen=chosen))
        if remaining:
            await rules._move_cards(
                tuple(remaining),
                ZoneRef(ZoneKind.DISCARD),
                reason="standard_military.tricks/Harvest leftovers to discard",
                actor=user,
            )
        await rules._discard_committed(
            settlement.committed, user, summary="Harvest resolved; settled to discard"
        )
        return HarvestUseOutcome(
            TrickUseStatus.HARVESTED,
            user,
            targets,
            settlement.committed,
            settlement.use,
            tuple(settlement.effects),
            revealed,
            tuple(results),
            tuple(nullifications),
        )


@dataclass(frozen=True, slots=True)
class HarvestCardRule:
    """Shared 五谷丰登 card-use rule for play-phase usage and action space."""

    def accepts(self, name: str) -> bool:
        return name == HARVEST

    def _living_order(
        self, rules: ClosedPlayRules, player: PlayerId, *, require: bool
    ) -> tuple[PlayerId, ...]:
        try:
            return rules.context.queries.living_order(start=player)
        except RuleViolation as error:
            if require:
                raise rules.violation(str(error)) from None
            return ()

    def propose(self, rules: ClosedPlayRules, player: PlayerId) -> tuple[UseCardRequest, ...]:
        state = rules._state
        actor = state.players.get(player)
        if actor is None or not actor.alive or actor.health <= 0:
            return ()
        targets = self._living_order(rules, player, require=False)
        if not targets:
            return ()
        return tuple(
            UseCardRequest(
                user=player,
                name=HARVEST,
                materials=(card,),
                targets=targets,
                reason="standard_military.tricks/use-Harvest",
            )
            for card in state.hand(player)
            if state.cards[card].name == HARVEST
        )

    def plan(self, rules: ClosedPlayRules, request: UseCardRequest) -> HarvestUsePlan:
        if request.committed is not None:
            msg = "Harvest use must be a fresh commitment"
            raise rules.violation(msg)
        if request.operation is not CardOperation.USE:
            msg = "Harvest card use requires the USE operation"
            raise rules.violation(msg)
        rules._require_supported_table()
        if len(request.materials) != 1:
            msg = "Harvest use needs exactly one physical material"
            raise rules.violation(msg)
        user = request.user
        card = request.materials[0]
        rules._require_play_card(user, card, frozenset((request.name,)))
        targets = self._living_order(rules, user, require=True)
        if request.targets != targets:
            msg = "Harvest targets must be every living player starting with the user"
            raise rules.violation(msg)
        return HarvestUsePlan(rules, request, card, targets)


HARVEST_CARD_RULE = HarvestCardRule()


@dataclass(frozen=True, slots=True)
class IronChainUsePlan:
    """Prepared physical 铁索连环 use through the shared card-use entry."""

    rules: ClosedPlayRules
    request: UseCardRequest
    card: CardId
    targets: tuple[PlayerId, ...]

    @property
    def on_commit(self) -> None:
        return None

    async def resolve(self, settlement: CardUseSettlement) -> IronChainUseOutcome:
        rules = self.rules
        user = self.request.user
        state = rules._state
        targets = settlement.targets
        rules._require_committed_materials_in_processing(
            settlement.committed, label="Iron Chain card"
        )
        results: list[IronChainTargetOutcome] = []
        nullifications: list[NullificationUse] = []
        for order, target in enumerate(targets):
            member = state.players.get(target)
            if member is None or not member.alive or member.health <= 0:
                continue
            with settlement.effect(target=target, order=order) as effect:
                canceled, chain = await resolve_nullification(rules, effect)
                nullifications.extend(chain)
                if not _is_living_positive(state, target):
                    continue
                before = is_chained(state, target)
                if canceled:
                    results.append(IronChainTargetOutcome(target, effect, True, before, before))
                    continue
                # sn=113's choice rule forbids selecting an option whose
                # unconditional operation cannot execute; with 横置/重置 only
                # one operation is executable for a target's live chain state.
                await rules._set_chained(target, not before)
                results.append(
                    IronChainTargetOutcome(target, effect, False, before, is_chained(state, target))
                )
        await rules._discard_committed(
            settlement.committed, user, summary="Iron Chain resolved; settled to discard"
        )
        return IronChainUseOutcome(
            TrickUseStatus.RESOLVED,
            user,
            targets,
            settlement.committed,
            settlement.use,
            tuple(settlement.effects),
            tuple(results),
            tuple(nullifications),
        )


@dataclass(frozen=True, slots=True)
class IronChainCardRule:
    """Shared 铁索连环 card-use rule for play-phase usage and action space."""

    def accepts(self, name: str) -> bool:
        return name == IRON_CHAIN

    def _targets(self, rules: ClosedPlayRules, player: PlayerId) -> tuple[PlayerId, ...]:
        try:
            living = rules.context.queries.living_order(start=player)
        except RuleViolation:
            return ()
        return tuple(
            target
            for target in living
            if target in rules._state.players
            and rules._state.players[target].alive
            and rules._state.players[target].health > 0
        )

    def propose(self, rules: ClosedPlayRules, player: PlayerId) -> tuple[UseCardRequest, ...]:
        state = rules._state
        actor = state.players.get(player)
        if actor is None or not actor.alive or actor.health <= 0:
            return ()
        candidates = self._targets(rules, player)
        if not candidates:
            return ()
        target_lists: list[tuple[PlayerId, ...]] = [(target,) for target in candidates]
        target_lists.extend(
            (candidates[first], candidates[second])
            for first in range(len(candidates))
            for second in range(first + 1, len(candidates))
        )
        requests: list[UseCardRequest] = []
        for card in state.hand(player):
            if state.cards[card].name != IRON_CHAIN:
                continue
            for targets in target_lists:
                requests.append(
                    UseCardRequest(
                        user=player,
                        name=IRON_CHAIN,
                        materials=(card,),
                        targets=targets,
                        reason="standard_military.tricks/use-Iron-Chain",
                    )
                )
        return tuple(requests)

    def plan(self, rules: ClosedPlayRules, request: UseCardRequest) -> IronChainUsePlan:
        if request.committed is not None:
            msg = "Iron Chain use must be a fresh commitment"
            raise rules.violation(msg)
        if request.operation is not CardOperation.USE:
            msg = "Iron Chain card use requires the USE operation"
            raise rules.violation(msg)
        rules._require_supported_table()
        if len(request.materials) != 1:
            msg = "Iron Chain use needs exactly one physical material"
            raise rules.violation(msg)
        user = request.user
        card = request.materials[0]
        rules._require_play_card(user, card, frozenset((request.name,)))
        state = rules._state
        targets = request.targets
        if (
            len(targets) not in (1, 2)
            or any(
                target not in state.players
                or not state.players[target].alive
                or state.players[target].health <= 0
                for target in targets
            )
            or len(set(targets)) != len(targets)
        ):
            msg = "Iron Chain requires one or two distinct living players with positive health"
            raise rules.violation(msg)
        action_order = tuple(target for target in self._targets(rules, user) if target in targets)
        if targets != action_order:
            msg = "Iron Chain targets must follow current turn player action order"
            raise rules.violation(msg)
        return IronChainUsePlan(rules, request, card, targets)


IRON_CHAIN_CARD_RULE = IronChainCardRule()


async def resolve_forced_slash(
    rules: ClosedPlayRules,
    attacker: PlayerId,
    victim: PlayerId,
    committed_slash: CommittedCard,
) -> ForcedSlash:
    """Settle a Borrow Sword Slash through the shared ``use_card`` path."""

    request = UseCardRequest.for_committed(
        committed_slash,
        user=attacker,
        targets=(victim,),
        reason="standard_military.tricks/borrow_sword-Slash",
        permission=BORROW_SWORD_SLASH_PERMISSION,
    )
    execution = await use_card(rules, request)
    outcome = execution.outcome
    if not isinstance(outcome, BasicUseOutcome):
        msg = "Slash card rule returned an unexpected outcome"
        raise rules.violation(msg)
    return ForcedSlash(
        attacker,
        victim,
        execution.committed,
        execution.use,
        outcome.effects[0],
        evaded=outcome.evaded,
        evade=outcome.response,
        response_use=outcome.response_use,
        bagua=outcome.bagua,
        damage=outcome.damage,
        invalidated_by=outcome.invalidated_by,
        discarded_mount=outcome.discarded_mount,
        nature_changed_by=outcome.nature_changed_by,
        prevented_by=outcome.prevented_by,
        forced_by=outcome.forced_by,
        discarded_cards=outcome.discarded_cards,
        recovery=outcome.recovery,
        follow_up_slash=outcome.follow_up_slash,
        cixiong_swords=outcome.cixiong_swords,
        evades=outcome.responses,
        response_uses=outcome.response_uses,
        bagua_judgments=outcome.bagua_judgments,
        evade_requirement=outcome.evade_requirement,
    )


@dataclass(frozen=True, slots=True)
class BorrowSwordUsePlan:
    """Prepared physical 借刀杀人 use through the shared card-use entry."""

    rules: ClosedPlayRules
    request: UseCardRequest
    card: CardId
    target: PlayerId
    victim: PlayerId
    weapon_card: CardId

    @property
    def on_commit(self) -> None:
        return None

    async def resolve(self, settlement: CardUseSettlement) -> BorrowSwordUseOutcome:
        rules = self.rules
        user = self.request.user
        targets = settlement.targets
        if len(targets) != 1:
            msg = "Borrow Sword settlement must retain exactly one live target"
            raise rules.violation(msg)
        target = targets[0]
        victim = self.victim
        outcome: BorrowSwordUseOutcome
        rules._require_committed_materials_in_processing(
            settlement.committed, label="Borrow Sword card"
        )
        with settlement.effect(target=target) as effect:
            canceled, nullifications = await resolve_nullification(rules, effect)
            forced: ForcedSlash | None = None
            gained_weapon: CardId | None = None
            if canceled:
                outcome = BorrowSwordUseOutcome(
                    TrickUseStatus.NULLIFIED,
                    user,
                    (target,),
                    victim,
                    settlement.committed,
                    settlement.use,
                    (effect,),
                    nullifications=nullifications,
                )
            else:
                state = rules._state
                target_state = state.players.get(target)
                weapon_available = (
                    target_state is not None
                    and target_state.alive
                    and target_state.health > 0
                    and state.locations.get(self.weapon_card) == ZoneRef(ZoneKind.EQUIPMENT, target)
                )
                if not weapon_available:
                    # The historical example for 借刀杀人 applies the general
                    # "skip an unexecutable operation, then evaluate the next"
                    # rule: if the target lost this weapon while the nested
                    # nullification window settled, it can neither answer with
                    # a Slash nor lose a weapon that is no longer equipped.
                    outcome = BorrowSwordUseOutcome(
                        TrickUseStatus.UNAVAILABLE,
                        user,
                        (target,),
                        victim,
                        settlement.committed,
                        settlement.use,
                        (effect,),
                        nullifications=nullifications,
                    )
                else:
                    victim_state = state.players.get(victim)
                    victim_in_range = (
                        victim_state is not None
                        and victim_state.alive
                        and victim_state.health > 0
                        and victim != target
                        and rules.context.queries.distance(target, victim)
                        <= rules.context.queries.attack_range(target)
                    )
                    response = None
                    if victim_in_range:
                        response = await rules.context.request_card(
                            CardRequest(
                                player=target,
                                names=SLASH_FACES,
                                operation=CardOperation.USE,
                                prompt=(
                                    f"是否对{rules.context.player_name(victim)}使用一张【杀】？"
                                ),
                                options_prompt="请选择要使用的【杀】",
                                label_prefix="使用",
                                reason="standard_military.tricks/borrow_sword_slash",
                                commit_reason="standard_military.tricks/borrow_sword-use-Slash",
                                purpose=ResponsePurpose.SLASH_USE,
                                source_card=self.card,
                                source_use=settlement.use.id,
                                source_effect=effect.id,
                                beneficiary=target,
                            )
                        )
                    if response is not None:
                        rules._require_committed_materials_in_processing(
                            response, label="Borrow Sword Slash"
                        )
                        forced = await resolve_forced_slash(rules, target, victim, response)
                    elif (
                        state.locations.get(self.weapon_card) == ZoneRef(ZoneKind.EQUIPMENT, target)
                        and state.players.get(user) is not None
                        and state.players[user].alive
                        and state.players[user].health > 0
                    ):
                        await rules._move_cards(
                            (self.weapon_card,),
                            ZoneRef(ZoneKind.HAND, user),
                            reason="standard_military.tricks/Borrow-Sword weapon transferred",
                            actor=user,
                        )
                        gained_weapon = self.weapon_card
                    outcome = BorrowSwordUseOutcome(
                        TrickUseStatus.RESOLVED,
                        user,
                        (target,),
                        victim,
                        settlement.committed,
                        settlement.use,
                        (effect,),
                        nullifications=nullifications,
                        slash=forced,
                        weapon=gained_weapon,
                    )
        await rules._discard_committed(
            settlement.committed, user, summary="Borrow Sword resolved; settled to discard"
        )
        return outcome


@dataclass(frozen=True, slots=True)
class BorrowSwordCardRule:
    """Shared 借刀杀人 card-use rule for play-phase usage and action space."""

    def accepts(self, name: str) -> bool:
        return name == BORROW_SWORD

    def _target_weapon(
        self, rules: ClosedPlayRules, user: PlayerId, target: PlayerId
    ) -> CardId | None:
        state = rules._state
        target_state = state.players.get(target)
        if (
            target_state is None
            or target == user
            or not target_state.alive
            or target_state.health <= 0
        ):
            return None
        try:
            weapon = equipped_production_weapon(state, target)
            if weapon is None:
                return None
            return equipped_production_weapon_card(state, target)
        except EquipmentGeometryError:
            return None

    def propose(self, rules: ClosedPlayRules, player: PlayerId) -> tuple[UseCardRequest, ...]:
        state = rules._state
        actor = state.players.get(player)
        if actor is None or not actor.alive or actor.health <= 0:
            return ()
        living = tuple(
            candidate
            for candidate, candidate_state in state.players.items()
            if candidate_state.alive and candidate_state.health > 0
        )
        requests: list[UseCardRequest] = []
        for card in state.hand(player):
            if state.cards[card].name != BORROW_SWORD:
                continue
            for target in living:
                if self._target_weapon(rules, player, target) is None:
                    continue
                try:
                    attack_range = rules.context.queries.attack_range(target)
                except RuleViolation:
                    continue
                for victim in living:
                    if victim == target:
                        continue
                    try:
                        if rules.context.queries.distance(target, victim) > attack_range:
                            continue
                    except RuleViolation:
                        continue
                    requests.append(
                        UseCardRequest(
                            user=player,
                            name=BORROW_SWORD,
                            materials=(card,),
                            targets=(target,),
                            selections=(victim,),
                            reason="standard_military.tricks/use-Borrow-Sword",
                        )
                    )
        return tuple(requests)

    def plan(self, rules: ClosedPlayRules, request: UseCardRequest) -> BorrowSwordUsePlan:
        if request.committed is not None:
            msg = "Borrow Sword use must be a fresh commitment"
            raise rules.violation(msg)
        if request.operation is not CardOperation.USE:
            msg = "Borrow Sword card use requires the USE operation"
            raise rules.violation(msg)
        rules._require_supported_table()
        if len(request.materials) != 1:
            msg = "Borrow Sword use needs exactly one physical material"
            raise rules.violation(msg)
        if len(request.targets) != 1:
            msg = "Borrow Sword must target exactly one living player"
            raise rules.violation(msg)
        if len(request.selections) != 1:
            msg = "Borrow Sword must select exactly one victim"
            raise rules.violation(msg)
        user = request.user
        card = request.materials[0]
        target = request.targets[0]
        victim = request.selections[0]
        rules._require_play_card(user, card, frozenset((request.name,)))
        state = rules._state
        target_state = state.players.get(target)
        if (
            target_state is None
            or target == user
            or not target_state.alive
            or target_state.health <= 0
        ):
            msg = "Borrow Sword target must be another living player with positive health"
            raise rules.violation(msg)
        try:
            weapon = equipped_production_weapon(state, target)
        except EquipmentGeometryError as error:
            raise rules.violation(str(error)) from None
        if weapon is None:
            msg = "Borrow Sword target must have an equipped supported weapon in this slice"
            raise rules.violation(msg)
        weapon_card = equipped_production_weapon_card(state, target)
        if weapon_card is None:
            msg = "Borrow Sword target must have an equipped supported weapon in this slice"
            raise rules.violation(msg)
        victim_state = state.players.get(victim)
        if (
            victim_state is None
            or victim == target
            or not victim_state.alive
            or victim_state.health <= 0
        ):
            msg = "Borrow Sword victim must be another living player with positive health"
            raise rules.violation(msg)
        attack_range = rules.context.queries.attack_range(target)
        if rules.context.queries.distance(target, victim) > attack_range:
            msg = "Borrow Sword victim must be within the target's attack range"
            raise rules.violation(msg)
        return BorrowSwordUsePlan(rules, request, card, target, victim, weapon_card)


BORROW_SWORD_CARD_RULE = BorrowSwordCardRule()


@dataclass(frozen=True, slots=True)
class IronChainRecastPlan:
    """Prepared 铁索连环 recast through the shared recast entry."""

    rules: ClosedPlayRules
    request: RecastRequest

    async def resolve(self) -> RecastOutcome:
        rules = self.rules
        request = self.request
        await rules._move_cards(
            (request.card,),
            ZoneRef(ZoneKind.DISCARD),
            reason="standard_military.tricks/recast-Iron-Chain",
            actor=request.user,
        )
        drawn: tuple[CardId, ...] = ()
        if _is_living_positive(rules._state, request.user):
            drawn = await rules.context.draw_with_recycle(
                request.user, 1, reason="standard_military.tricks/recast-Iron-Chain draw"
            )
        return RecastOutcome(request.user, request.card, drawn)


@dataclass(frozen=True, slots=True)
class IronChainRecastRule:
    """Shared 铁索连环 recast rule for play-phase action space."""

    def accepts_recast(self, name: str) -> bool:
        return name == IRON_CHAIN

    def propose_recasts(
        self, rules: ClosedPlayRules, player: PlayerId
    ) -> tuple[RecastRequest, ...]:
        state = rules._state
        actor = state.players.get(player)
        if actor is None or not actor.alive or actor.health <= 0:
            return ()
        return tuple(
            RecastRequest(
                user=player,
                name=IRON_CHAIN,
                card=card,
                reason="standard_military.tricks/recast-Iron-Chain",
            )
            for card in state.hand(player)
            if state.cards[card].name == IRON_CHAIN
        )

    def plan_recast(self, rules: ClosedPlayRules, request: RecastRequest) -> IronChainRecastPlan:
        rules._require_supported_table()
        rules._require_play_card(request.user, request.card, frozenset((request.name,)))
        return IronChainRecastPlan(rules, request)


IRON_CHAIN_RECAST_RULE = IronChainRecastRule()


@dataclass(frozen=True, slots=True)
class PeachGardenUsePlan:
    """Prepared physical 桃园结义 use through the shared card-use entry."""

    rules: ClosedPlayRules
    request: UseCardRequest
    card: CardId
    targets: tuple[PlayerId, ...]

    @property
    def on_commit(self) -> None:
        return None

    async def resolve(self, settlement: CardUseSettlement) -> PeachGardenUseOutcome:
        rules = self.rules
        user = self.request.user
        targets = settlement.targets
        results: list[PeachGardenTargetOutcome] = []
        nullifications: list[NullificationUse] = []
        state = rules._state
        rules._require_committed_materials_in_processing(
            settlement.committed, label="Peach Garden card"
        )
        for order, target in enumerate(targets):
            member = state.players.get(target)
            if member is None or not member.alive or member.health <= 0:
                continue
            with settlement.effect(target=target, order=order) as effect:
                if member.health >= member.max_health:
                    results.append(
                        PeachGardenTargetOutcome(
                            target,
                            effect,
                            canceled=False,
                            invalidated_by=PEACH_GARDEN,
                        )
                    )
                    continue
                canceled, chain = await resolve_nullification(rules, effect)
                nullifications.extend(chain)
                if not _is_living_positive(state, target):
                    continue
                if canceled:
                    results.append(PeachGardenTargetOutcome(target, effect, canceled=True))
                    continue
                recovery: RecoveryOutcome | None = None
                player = state.players[target]
                if player.alive and player.health < player.max_health:
                    recovery = await rules.context.recover_health(
                        target,
                        1,
                        reason="standard_military.tricks/Peach-Garden recovery",
                        actor=user,
                    )
                results.append(
                    PeachGardenTargetOutcome(target, effect, canceled=False, recovery=recovery)
                )
        await rules._discard_committed(
            settlement.committed, user, summary="Peach Garden resolved; settled to discard"
        )
        return PeachGardenUseOutcome(
            TrickUseStatus.RESOLVED,
            user,
            targets,
            settlement.committed,
            settlement.use,
            tuple(settlement.effects),
            tuple(results),
            tuple(nullifications),
        )


@dataclass(frozen=True, slots=True)
class PeachGardenCardRule:
    """Shared 桃园结义 card-use rule for play-phase usage and action space."""

    def accepts(self, name: str) -> bool:
        return name == PEACH_GARDEN

    def _living_order(self, rules: ClosedPlayRules, player: PlayerId) -> tuple[PlayerId, ...]:
        try:
            return rules.context.queries.living_order(start=player)
        except RuleViolation as error:
            raise rules.violation(str(error)) from None

    def propose(self, rules: ClosedPlayRules, player: PlayerId) -> tuple[UseCardRequest, ...]:
        state = rules._state
        actor = state.players.get(player)
        if actor is None or not actor.alive or actor.health <= 0:
            return ()
        targets = self._living_order(rules, player)
        if not targets:
            return ()
        return tuple(
            UseCardRequest(
                user=player,
                name=PEACH_GARDEN,
                materials=(card,),
                targets=targets,
                reason="standard_military.tricks/use-Peach-Garden",
            )
            for card in state.hand(player)
            if state.cards[card].name == PEACH_GARDEN
        )

    def plan(self, rules: ClosedPlayRules, request: UseCardRequest) -> PeachGardenUsePlan:
        if request.committed is not None:
            msg = "Peach Garden use must be a fresh commitment"
            raise rules.violation(msg)
        if request.operation is not CardOperation.USE:
            msg = "Peach Garden card use requires the USE operation"
            raise rules.violation(msg)
        rules._require_supported_table()
        if len(request.materials) != 1:
            msg = "Peach Garden use needs exactly one physical material"
            raise rules.violation(msg)
        user = request.user
        card = request.materials[0]
        rules._require_play_card(user, card, frozenset((request.name,)))
        targets = self._living_order(rules, user)
        if request.targets != targets:
            msg = "Peach Garden targets must be every living player starting with the user"
            raise rules.violation(msg)
        return PeachGardenUsePlan(rules, request, card, targets)


PEACH_GARDEN_CARD_RULE = PeachGardenCardRule()


async def _resolve_duel_effect(
    rules: ClosedPlayRules,
    settlement: CardUseSettlement | GeneratedCardUseSettlement,
    *,
    user: PlayerId,
    target: PlayerId,
    card: CardId | None,
) -> tuple[
    bool,
    CardEffect,
    tuple[NullificationUse, ...],
    tuple[DuelSlash, ...],
    DamageOutcome | None,
]:
    played: tuple[DuelSlash, ...] = ()
    damage: DamageOutcome | None = None
    if _is_living_positive(rules._state, user) and _is_living_positive(rules._state, target):
        # The Duel effect is fixed at target specification, before its nested
        # nullification window. Each participant's response count depends on
        # the other participant's Wushuang clauses ②/③ at this moment and
        # persists even if that grant disappears mid-exchange. A material-less
        # Duel still has the real user as damage source but no physical card.
        required_slashes = {
            target: rules.context.queries.duel_slash_count(user),
            user: rules.context.queries.duel_slash_count(target),
        }
    else:
        required_slashes = {target: 1, user: 1}
    with settlement.effect(target=target) as effect:
        canceled, nullifications = await resolve_nullification(rules, effect)
        if (
            not canceled
            and _is_living_positive(rules._state, user)
            and _is_living_positive(rules._state, target)
        ):
            played, damage = await resolve_duel_slashes(
                rules,
                card,
                user,
                target,
                source_use=settlement.use.id,
                source_effect=effect.id,
                required_slashes=required_slashes,
            )
    return canceled, effect, nullifications, played, damage


@dataclass(frozen=True, slots=True)
class DuelUsePlan:
    """Prepared physical 决斗 use through the shared card-use entry."""

    rules: ClosedPlayRules
    request: UseCardRequest
    card: CardId
    target: PlayerId

    @property
    def on_commit(self) -> None:
        return None

    async def resolve(self, settlement: CardUseSettlement) -> TrickUseOutcome:
        rules = self.rules
        user = self.request.user
        targets = settlement.targets
        if len(targets) != 1:
            msg = "Duel settlement must retain exactly one live target"
            raise rules.violation(msg)
        target = targets[0]
        rules._require_committed_materials_in_processing(settlement.committed, label="Duel card")
        canceled, effect, nullifications, played, damage = await _resolve_duel_effect(
            rules,
            settlement,
            user=user,
            target=target,
            card=self.card,
        )
        if canceled:
            await rules._discard_committed(
                settlement.committed, user, summary="Duel canceled; settled to discard"
            )
            return TrickUseOutcome(
                TrickUseStatus.NULLIFIED,
                user,
                (target,),
                settlement.committed,
                settlement.use,
                effects=(effect,),
                nullifications=nullifications,
            )
        await rules._settle_committed_materials(
            settlement.committed, user, summary="Duel resolved; settled to discard"
        )
        return TrickUseOutcome(
            TrickUseStatus.DAMAGED if damage is not None else TrickUseStatus.UNAVAILABLE,
            user,
            (target,),
            settlement.committed,
            settlement.use,
            effects=(effect,),
            nullifications=nullifications,
            damage=damage,
            duel_slashes=played,
        )


@dataclass(frozen=True, slots=True)
class GeneratedDuelUseOutcome:
    """Typed observation of a material-less Duel caused by another skill."""

    status: TrickUseStatus
    user: PlayerId
    targets: tuple[PlayerId, ...]
    use: CardUse
    effects: tuple[CardEffect, ...]
    nullifications: tuple[NullificationUse, ...] = ()
    damage: DamageOutcome | None = None
    duel_slashes: tuple[DuelSlash, ...] = ()


@dataclass(frozen=True, slots=True)
class GeneratedDuelUsePlan:
    """Prepared material-less 决斗 use caused by a rule program."""

    rules: ClosedPlayRules
    user: PlayerId
    target: PlayerId

    async def resolve(self, settlement: GeneratedCardUseSettlement) -> GeneratedDuelUseOutcome:
        targets = settlement.targets
        if len(targets) != 1:
            msg = "generated Duel settlement must retain exactly one live target"
            raise self.rules.violation(msg)
        target = targets[0]
        canceled, effect, nullifications, played, damage = await _resolve_duel_effect(
            self.rules,
            settlement,
            user=self.user,
            target=target,
            card=None,
        )
        status = (
            TrickUseStatus.NULLIFIED
            if canceled
            else TrickUseStatus.DAMAGED
            if damage is not None
            else TrickUseStatus.UNAVAILABLE
        )
        return GeneratedDuelUseOutcome(
            status,
            self.user,
            (target,),
            settlement.use,
            (effect,),
            nullifications=nullifications,
            damage=damage,
            duel_slashes=played,
        )


@dataclass(frozen=True, slots=True)
class DuelCardRule:
    """Shared 决斗 card-use rule for play-phase usage and action space."""

    def accepts(self, name: str) -> bool:
        return name == DUEL

    def propose(self, rules: ClosedPlayRules, player: PlayerId) -> tuple[UseCardRequest, ...]:
        state = rules._state
        actor = state.players.get(player)
        if actor is None or not actor.alive or actor.health <= 0:
            return ()
        targets = tuple(
            other
            for other, target_state in state.players.items()
            if other != player and target_state.alive and target_state.health > 0
        )
        if not targets:
            return ()
        requests: list[UseCardRequest] = []
        for card in state.hand(player):
            if state.cards[card].name != DUEL:
                continue
            for target in targets:
                requests.append(
                    UseCardRequest(
                        user=player,
                        name=DUEL,
                        materials=(card,),
                        targets=(target,),
                        reason="standard_military.tricks/use-Duel",
                    )
                )
        return tuple(requests)

    def plan(self, rules: ClosedPlayRules, request: UseCardRequest) -> DuelUsePlan:
        if request.generated_by is not None:
            msg = "material-less Duel must use plan_generated"
            raise rules.violation(msg)
        if request.committed is not None:
            msg = "Duel use must be a fresh commitment"
            raise rules.violation(msg)
        if request.operation is not CardOperation.USE:
            msg = "Duel card use requires the USE operation"
            raise rules.violation(msg)
        rules._require_supported_table()
        if len(request.materials) != 1:
            msg = "Duel use needs exactly one physical material"
            raise rules.violation(msg)
        if len(request.targets) != 1:
            msg = "Duel must target exactly one other living player"
            raise rules.violation(msg)
        user = request.user
        card = request.materials[0]
        target = request.targets[0]
        rules._require_play_card(user, card, frozenset((request.name,)))
        target_state = rules._state.players.get(target)
        if (
            target_state is None
            or target == user
            or not target_state.alive
            or target_state.health <= 0
        ):
            msg = "Duel target must be another living player with positive health"
            raise rules.violation(msg)
        return DuelUsePlan(rules, request, card, target)

    def plan_generated(
        self, rules: ClosedPlayRules, request: UseCardRequest
    ) -> GeneratedDuelUsePlan:
        """Validate a skill-caused material-less Duel use.

        Unlike an ordinary play-phase card offer, this forced skill effect is
        not tied to the actor's own play phase. It still revalidates the live
        actor, target, supported table and terminal boundary before opening
        the generated CardUse.
        """

        if request.generated_by is None or request.committed is not None or request.materials:
            msg = "generated Duel requires material-less generated provenance"
            raise rules.violation(msg)
        if request.source_skill is not None or request.source_instance is not None:
            msg = "generated Duel cannot also claim a converted-card source"
            raise rules.violation(msg)
        if request.operation is not CardOperation.USE:
            msg = "Duel card use requires the USE operation"
            raise rules.violation(msg)
        rules._require_supported_table()
        if len(request.targets) != 1:
            msg = "Duel must target exactly one other living player"
            raise rules.violation(msg)
        user = request.user
        target = request.targets[0]
        actor = rules._state.players.get(user)
        target_state = rules._state.players.get(target)
        if actor is None or not actor.alive or actor.health <= 0:
            msg = "generated Duel user must be a living player with positive health"
            raise rules.violation(msg)
        if (
            target_state is None
            or target == user
            or not target_state.alive
            or target_state.health <= 0
        ):
            msg = "Duel target must be another living player with positive health"
            raise rules.violation(msg)
        return GeneratedDuelUsePlan(rules, user, target)


DUEL_CARD_RULE = DuelCardRule()


@dataclass(frozen=True, slots=True)
class InsightUsePlan:
    """Prepared physical 无中生有 use through the shared card-use entry."""

    rules: ClosedPlayRules
    request: UseCardRequest
    card: CardId

    @property
    def on_commit(self) -> None:
        return None

    async def resolve(self, settlement: CardUseSettlement) -> TrickUseOutcome:
        rules = self.rules
        request = self.request
        user = request.user
        if settlement.targets != (user,):
            msg = "Insight settlement must retain its user as sole target"
            raise rules.violation(msg)
        drawn: tuple[CardId, ...] = ()
        rules._require_committed_materials_in_processing(settlement.committed, label="Insight card")
        with settlement.effect(target=user) as effect:
            canceled, nullifications = await resolve_nullification(rules, effect)
            if not canceled and _is_living_positive(rules._state, user):
                drawn = await rules.context.draw_with_recycle(
                    user,
                    INSIGHT_DRAW,
                    reason="standard_military.tricks/Insight draws two",
                )
        if canceled:
            await rules._discard_committed(
                settlement.committed, user, summary="Insight canceled; settled to discard"
            )
            return TrickUseOutcome(
                TrickUseStatus.NULLIFIED,
                user,
                (user,),
                settlement.committed,
                settlement.use,
                effects=(effect,),
                nullifications=nullifications,
            )
        await rules._discard_committed(
            settlement.committed, user, summary="Insight resolved; settled to discard"
        )
        return TrickUseOutcome(
            TrickUseStatus.DRAWN if drawn else TrickUseStatus.UNAVAILABLE,
            user,
            (user,),
            settlement.committed,
            settlement.use,
            effects=(effect,),
            drawn=drawn,
            nullifications=nullifications,
        )


@dataclass(frozen=True, slots=True)
class InsightCardRule:
    """Shared 无中生有 card-use rule for play-phase usage and action space."""

    def accepts(self, name: str) -> bool:
        return name == INSIGHT

    def propose(self, rules: ClosedPlayRules, player: PlayerId) -> tuple[UseCardRequest, ...]:
        state = rules._state
        actor = state.players.get(player)
        if actor is None or not actor.alive or actor.health <= 0:
            return ()
        return tuple(
            UseCardRequest(
                user=player,
                name=INSIGHT,
                materials=(card,),
                targets=(player,),
                reason="standard_military.tricks/use-Insight",
            )
            for card in state.hand(player)
            if state.cards[card].name == INSIGHT
        )

    def plan(self, rules: ClosedPlayRules, request: UseCardRequest) -> InsightUsePlan:
        if request.committed is not None:
            msg = "Insight use must be a fresh commitment"
            raise rules.violation(msg)
        if request.operation is not CardOperation.USE:
            msg = "Insight card use requires the USE operation"
            raise rules.violation(msg)
        rules._require_supported_table()
        if len(request.materials) != 1:
            msg = "Insight use needs exactly one physical material"
            raise rules.violation(msg)
        if request.targets != (request.user,):
            msg = "Insight use must target its user"
            raise rules.violation(msg)
        user = request.user
        card = request.materials[0]
        rules._require_play_card(user, card, frozenset((request.name,)))
        return InsightUsePlan(rules, request, card)


INSIGHT_CARD_RULE = InsightCardRule()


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
        """Resolve one before-effect 无懈可击 window around a pending effect."""

        return await resolve_nullification(self, target_effect)

    async def use_insight(self, user: PlayerId, card: CardId) -> TrickUseOutcome:
        """Commit 无中生有 and resolve its nested 无懈可击 window before drawing.

        The shared refill rule supplies the top two cards if the draw pile is
        short and the discard pile can make up the difference. An effective
        outermost 无懈可击 cancels the draw; otherwise the real top two cards
        are drawn into the user's hand.
        """

        self._require_supported_table()
        self._require_play_card(user, card, frozenset((INSIGHT,)))
        execution = await use_card(
            self,
            UseCardRequest(
                user=user,
                name=INSIGHT,
                materials=(card,),
                targets=(user,),
                reason="standard_military.tricks/use-Insight",
            ),
        )
        outcome = execution.outcome
        if not isinstance(outcome, TrickUseOutcome):
            msg = "Insight card rule returned an unexpected outcome"
            raise TrickRuleViolation(msg)
        return outcome

    async def _resolve_duel_slashes(
        self,
        card: CardId,
        user: PlayerId,
        target: PlayerId,
        *,
        source_use: CardUseId,
        source_effect: CardEffectId,
    ) -> tuple[tuple[DuelSlash, ...], DamageOutcome | None]:
        """Ask the two Duel participants in turn to actually play a Slash face."""

        return await resolve_duel_slashes(
            self,
            card,
            user,
            target,
            source_use=source_use,
            source_effect=source_effect,
        )

    async def use_duel(self, user: PlayerId, card: CardId, target: PlayerId) -> TrickUseOutcome:
        """Commit 决斗 against one other living player and alternate Slash plays.

        The physical Duel is committed to processing and passes through the
        same nested before-effect 无懈可击 window as 无中生有. An effective
        outermost nullification cancels it without any Slash request or
        damage. Otherwise the target is asked first and the two participants
        alternate optional plays of held Slash faces; the first who does not
        play suffers one point of normal damage from the other, and the Duel
        settles to discard after that damage (including any lethal dying
        settlement) returns. No distance limit applies.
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
        execution = await use_card(
            self,
            UseCardRequest(
                user=user,
                name=DUEL,
                materials=(card,),
                targets=(target,),
                reason="standard_military.tricks/use-Duel",
            ),
        )
        outcome = execution.outcome
        if not isinstance(outcome, TrickUseOutcome):
            msg = "Duel card rule returned an unexpected outcome"
            raise TrickRuleViolation(msg)
        return outcome

    def _living_from(self, start: PlayerId) -> tuple[PlayerId, ...]:
        """Return living players in seat order starting at ``start``, wrapping."""

        try:
            return self.context.queries.living_order(start=start)
        except RuleViolation as error:
            raise TrickRuleViolation(str(error)) from None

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
        execution = await use_card(
            self,
            UseCardRequest(
                user=user,
                name=SAVAGE,
                materials=(card,),
                targets=targets,
                reason="standard_military.tricks/use-Savage",
            ),
        )
        outcome = execution.outcome
        if not isinstance(outcome, SavageUseOutcome):
            msg = "Savage Assault card rule returned an unexpected outcome"
            raise TrickRuleViolation(msg)
        return outcome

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
        execution = await use_card(
            self,
            UseCardRequest(
                user=user,
                name=ARCHERY,
                materials=(card,),
                targets=targets,
                reason="standard_military.tricks/use-Archery",
            ),
        )
        outcome = execution.outcome
        if not isinstance(outcome, ArcheryUseOutcome):
            msg = "Archery Attack card rule returned an unexpected outcome"
            raise TrickRuleViolation(msg)
        return outcome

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
        execution = await use_card(
            self,
            UseCardRequest(
                user=user,
                name=PEACH_GARDEN,
                materials=(card,),
                targets=targets,
                reason="standard_military.tricks/use-Peach-Garden",
            ),
        )
        outcome = execution.outcome
        if not isinstance(outcome, PeachGardenUseOutcome):
            msg = "Peach Garden card rule returned an unexpected outcome"
            raise TrickRuleViolation(msg)
        return outcome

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
        if not _target_has_area_card(state, target):
            msg = f"{label} target must have a card in their hand, equipment or judgment zone"
            raise TrickRuleViolation(msg)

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
        execution = await use_card(
            self,
            UseCardRequest(
                user=user,
                name=IRON_CHAIN,
                materials=(card,),
                targets=targets,
                reason="standard_military.tricks/use-Iron-Chain",
            ),
        )
        outcome = execution.outcome
        if not isinstance(outcome, IronChainUseOutcome):
            msg = "Iron Chain card rule returned an unexpected outcome"
            raise TrickRuleViolation(msg)
        return outcome

    async def recast_iron_chain(self, user: PlayerId, card: CardId) -> RecastOutcome:
        """Recast a physical 铁索连环: move it to discard, then draw one card.

        Recast is available only for a living user in their own entered play
        phase holding the physical Iron Chain and with an empty processing
        zone. The shared refill rule applies after the card enters discard, so
        an empty draw pile can be reshuffled from the discard pile. It is not
        a card use: no ``CardUse``/``CardEffect``, resolution frame,
        nullification window or decision is opened.
        """

        self._require_supported_table()
        self._require_play_card(user, card, frozenset((IRON_CHAIN,)))
        execution = await recast_card(
            self,
            RecastRequest(
                user=user,
                name=IRON_CHAIN,
                card=card,
                reason="standard_military.tricks/recast-Iron-Chain",
            ),
        )
        outcome = execution.outcome
        if not isinstance(outcome, RecastOutcome):
            msg = "Iron Chain recast rule returned an unexpected outcome"
            raise TrickRuleViolation(msg)
        return outcome

    async def _resolve_forced_slash(
        self,
        attacker: PlayerId,
        victim: PlayerId,
        committed_slash: CommittedCard,
    ) -> ForcedSlash:
        """Settle a Borrow Sword Slash through the shared ``use_card`` path."""

        return await resolve_forced_slash(self, attacker, victim, committed_slash)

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
        weapon = equipped_production_weapon(state, target)
        if weapon is None:
            msg = "Borrow Sword target must have an equipped supported weapon in this slice"
            raise TrickRuleViolation(msg)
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
        execution = await use_card(
            self,
            UseCardRequest(
                user=user,
                name=BORROW_SWORD,
                materials=(card,),
                targets=(target,),
                selections=(victim,),
                reason="standard_military.tricks/use-Borrow-Sword",
            ),
        )
        outcome = execution.outcome
        if not isinstance(outcome, BorrowSwordUseOutcome):
            msg = "Borrow Sword card rule returned an unexpected outcome"
            raise TrickRuleViolation(msg)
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
        execution = await use_card(
            self,
            UseCardRequest(
                user=user,
                name=FIRE_ATTACK,
                materials=(card,),
                targets=(target,),
                reason="standard_military.tricks/use-Fire-Attack",
            ),
        )
        outcome = execution.outcome
        if not isinstance(outcome, FireAttackUseOutcome):
            msg = "Fire Attack card rule returned an unexpected outcome"
            raise TrickRuleViolation(msg)
        return outcome

    async def use_harvest(self, user: PlayerId, card: CardId) -> HarvestUseOutcome:
        """Commit 五谷丰登 and reveal one top-deck card per living player.

        Targets are all living players ordered from the user around the
        living seats. The shared refill rule supplies top cards if the draw
        pile is short and the two piles together suffice. The physical trick
        and the revealed top cards enter the
        public processing zone; each target gets its own pending effect and
        nested 无懈可击 window. An uncanceled target must choose one of the
        remaining revealed cards by its public label and gains it into hand.
        After every target finishes, leftovers and then the trick settle to
        discard.
        """

        self._require_supported_table()
        self._require_play_card(user, card, frozenset((HARVEST,)))
        targets = self._living_from(user)
        execution = await use_card(
            self,
            UseCardRequest(
                user=user,
                name=HARVEST,
                materials=(card,),
                targets=targets,
                reason="standard_military.tricks/use-Harvest",
            ),
        )
        outcome = execution.outcome
        if not isinstance(outcome, HarvestUseOutcome):
            msg = "Harvest card rule returned an unexpected outcome"
            raise TrickRuleViolation(msg)
        return outcome

    async def use_dismantle(
        self, user: PlayerId, card: CardId, target: PlayerId
    ) -> AreaTrickUseOutcome:
        """Use 过河拆桥 to discard one target hand, equipment or judgment card.

        The target must be another living player with positive health holding
        at least one card in hand, equipment or judgment zone at commitment; no
        distance limit applies. After an effective outermost 无懈可击 cancels
        the trick no area choice is opened.
        """

        self._require_supported_table()
        self._require_play_card(user, card, frozenset((DISMANTLE,)))
        self._require_area_trick_target(user, target, "Dismantle")
        execution = await use_card(
            self,
            UseCardRequest(
                user=user,
                name=DISMANTLE,
                materials=(card,),
                targets=(target,),
                reason="standard_military.tricks/Dismantle-use",
            ),
        )
        outcome = execution.outcome
        if not isinstance(outcome, AreaTrickUseOutcome):
            msg = "Dismantle card rule returned an unexpected outcome"
            raise TrickRuleViolation(msg)
        return outcome

    async def use_snatch(
        self, user: PlayerId, card: CardId, target: PlayerId
    ) -> AreaTrickUseOutcome:
        """Use 顺手牵羊 to gain one target hand, equipment or judgment card at distance one.

        The target must be another living player with positive health holding
        at least one card in hand, equipment or judgment zone at commitment, at
        directed distance one after supported equipped mounts.
        """

        self._require_supported_table()
        self._require_play_card(user, card, frozenset((SNATCH,)))
        self._require_area_trick_target(user, target, "Snatch")
        limit = self.context.queries.trick_distance_limit(user, SNATCH)
        distance = self.context.queries.distance(user, target)
        if limit is not None and distance > limit:
            msg = (
                "Snatch target must be at distance one in this slice"
                if limit == 1
                else f"Snatch target exceeds the active distance limit {limit}"
            )
            raise TrickRuleViolation(msg)
        execution = await use_card(
            self,
            UseCardRequest(
                user=user,
                name=SNATCH,
                materials=(card,),
                targets=(target,),
                reason="standard_military.tricks/Snatch-use",
            ),
        )
        outcome = execution.outcome
        if not isinstance(outcome, AreaTrickUseOutcome):
            msg = "Snatch card rule returned an unexpected outcome"
            raise TrickRuleViolation(msg)
        return outcome

    async def use_indulgence(
        self, user: PlayerId, card: CardId, target: PlayerId
    ) -> DelayedTrickUseOutcome:
        """Use 乐不思蜀 on another living player through the shared use entry."""

        from .delayed import INDULGENCE, DelayedTrickUseOutcome

        execution = await use_card(
            self,
            UseCardRequest(
                user=user,
                name=INDULGENCE,
                materials=(card,),
                targets=(target,),
                reason="standard_military.delayed/use-Indulgence",
            ),
        )
        outcome = execution.outcome
        if not isinstance(outcome, DelayedTrickUseOutcome):
            msg = "Indulgence card rule returned an unexpected outcome"
            raise TrickRuleViolation(msg)
        return outcome

    async def use_supply_shortage(
        self, user: PlayerId, card: CardId, target: PlayerId
    ) -> DelayedTrickUseOutcome:
        """Use 兵粮寸断 on another living player at distance one through ``use_card``."""

        from .delayed import SUPPLY_SHORTAGE, DelayedTrickUseOutcome

        execution = await use_card(
            self,
            UseCardRequest(
                user=user,
                name=SUPPLY_SHORTAGE,
                materials=(card,),
                targets=(target,),
                reason="standard_military.delayed/use-Supply-Shortage",
            ),
        )
        outcome = execution.outcome
        if not isinstance(outcome, DelayedTrickUseOutcome):
            msg = "Supply Shortage card rule returned an unexpected outcome"
            raise TrickRuleViolation(msg)
        return outcome

    async def use_lightning(self, user: PlayerId, card: CardId) -> DelayedTrickUseOutcome:
        """Use 闪电 targeting the user through the shared card-use entry."""

        from .delayed import LIGHTNING, DelayedTrickUseOutcome

        execution = await use_card(
            self,
            UseCardRequest(
                user=user,
                name=LIGHTNING,
                materials=(card,),
                targets=(user,),
                reason="standard_military.delayed/use-Lightning",
            ),
        )
        outcome = execution.outcome
        if not isinstance(outcome, DelayedTrickUseOutcome):
            msg = "Lightning card rule returned an unexpected outcome"
            raise TrickRuleViolation(msg)
        return outcome


__all__ = [
    "ARCHERY",
    "AREA_RESPONSE_CARD_RULE",
    "AREA_TARGET_CARD_RULE",
    "BORROW_SWORD",
    "BORROW_SWORD_CARD_RULE",
    "DISMANTLE",
    "DUEL",
    "DUEL_CARD_RULE",
    "FIRE_ATTACK",
    "FIRE_ATTACK_CARD_RULE",
    "HARVEST",
    "HARVEST_CARD_RULE",
    "INSIGHT",
    "INSIGHT_CARD_RULE",
    "INSIGHT_DRAW",
    "IRON_CHAIN",
    "IRON_CHAIN_CARD_RULE",
    "IRON_CHAIN_RECAST_RULE",
    "NULLIFY",
    "PEACH_GARDEN",
    "PEACH_GARDEN_CARD_RULE",
    "SAVAGE",
    "SNATCH",
    "ArcheryTargetOutcome",
    "ArcheryUseOutcome",
    "AreaResponseCardRule",
    "AreaResponseUsePlan",
    "AreaTargetCardRule",
    "AreaTargetCardUsePlan",
    "AreaTrickUseOutcome",
    "BorrowSwordCardRule",
    "BorrowSwordUseOutcome",
    "BorrowSwordUsePlan",
    "DuelCardRule",
    "DuelSlash",
    "DuelUsePlan",
    "FireAttackCardRule",
    "FireAttackUseOutcome",
    "FireAttackUsePlan",
    "ForcedSlash",
    "HarvestCardRule",
    "HarvestTargetOutcome",
    "HarvestUseOutcome",
    "HarvestUsePlan",
    "InsightCardRule",
    "InsightUsePlan",
    "IronChainCardRule",
    "IronChainRecastPlan",
    "IronChainRecastRule",
    "IronChainTargetOutcome",
    "IronChainUseOutcome",
    "IronChainUsePlan",
    "NullificationUse",
    "PeachGardenCardRule",
    "PeachGardenTargetOutcome",
    "PeachGardenUseOutcome",
    "PeachGardenUsePlan",
    "RecastOutcome",
    "SavageTargetOutcome",
    "SavageUseOutcome",
    "TrickCardArea",
    "TrickCardRules",
    "TrickRuleViolation",
    "TrickUseOutcome",
    "TrickUseStatus",
    "choose_target_area_card",
    "require_area_trick_target",
    "resolve_nullification",
]
