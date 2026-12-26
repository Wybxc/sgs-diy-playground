"""Production equipment use for the faces in ``PRODUCTION_EQUIPMENT_KINDS``.

An occupied slot is replaced in a single movement with two destinations.
The new equipment enters from processing while the old one leaves for
discard. Loss reactions see both destinations already populated. The use
outcome distinguishes departure and a later reaction moving the new card.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.state import CardTransfer, ZoneKind, ZoneRef
from sgs.rules.domain import (
    CardEffect,
    CardOperation,
    CardUse,
    CardUseSettlement,
    CommittedCard,
    RecoveryOutcome,
    RuleViolation,
)

from .play import PRODUCTION_EQUIPMENT_KINDS, ClosedPlayRules
from .usage import UseCardRequest, use_card

BAGUA = "八卦阵"
CIXIONG = "雌雄双股剑"
FANGTIAN = "方天画戟"
GUDINGDAO = "古锭刀"
GUAN_SHI_AXE = "贯石斧"
HANBING_SWORD = "寒冰剑"
QILIN = "麒麟弓"
QINGGANG = "青釭剑"
QINGLONG = "青龙偃月刀"
SILVER_LION = "白银狮子"
ZHUQUE_FAN = "朱雀羽扇"
ZHANGBA = "丈八蛇矛"
ZHUGE_CROSSBOW = "诸葛连弩"


_EQUIP_REASON_NAMES: dict[str, str] = {
    "八卦阵": "Bagua",
    "雌雄双股剑": "CixiongSwords",
    "方天画戟": "FangtianHalberd",
    "仁王盾": "RenwangShield",
    "藤甲": "VineArmor",
    "白银狮子": "SilverLion",
    "木牛流马": "WoodenOx",
    "古锭刀": "GuDingDao",
    "诸葛连弩": "ZhugeCrossbow",
    "寒冰剑": "IceSword",
    "青龙偃月刀": "QinglongBlade",
    "贯石斧": "GuanShiAxe",
    "青釭剑": "QinggangSword",
    "麒麟弓": "QilinBow",
    "朱雀羽扇": "ZhuqueFan",
    "丈八蛇矛": "ZhangbaSnakeSpear",
}


def _equip_reason_name(name: str) -> str:
    return _EQUIP_REASON_NAMES.get(name, PRODUCTION_EQUIPMENT_KINDS.get(name, "equip"))


def _equip_use_reason(name: str) -> str:
    return f"standard_military.equipment/use-{_equip_reason_name(name)}"


class EquipmentRuleViolation(RuleViolation):
    """The requested equipment use is illegal or outside this implemented slice."""


class EquipUseStatus(StrEnum):
    EQUIPPED = "equipped"
    MOVED_AFTER_PLACEMENT = "moved_after_placement"
    ABORTED_BY_DEPARTURE = "aborted_by_departure"


@dataclass(frozen=True, slots=True)
class EquipUseOutcome:
    """Typed observation of one completed production equipment use.

    ``committed`` is the card's shared commitment into processing, ``use`` and
    ``effects`` its domain identities, ``equipped`` the physical card now in
    the user's equipment zone (``None`` on departure or subsequent displacement).
    ``replaced`` is the physical card moved from that slot to discard when
    replacing an occupied slot (otherwise ``None``).
    ``recovery`` is the bounded domain recovery triggered when that replaced
    card was 白银狮子 and the owner was wounded (otherwise ``None``).
    """

    status: EquipUseStatus
    user: PlayerId
    committed: CommittedCard
    use: CardUse
    effects: tuple[CardEffect, ...]
    equipped: CardId | None
    replaced: CardId | None = None
    recovery: RecoveryOutcome | None = None


@dataclass(frozen=True, slots=True)
class EquipUsePlan:
    """Prepared supported-equipment use through the shared card-use entry."""

    rules: ClosedPlayRules
    request: UseCardRequest
    card: CardId
    name: str
    slot: str
    reason_name: str

    @property
    def on_commit(self) -> None:
        return None

    async def resolve(self, settlement: CardUseSettlement) -> EquipUseOutcome:
        rules = self.rules
        user = self.request.user
        if settlement.targets != (user,):
            msg = "equipment settlement must retain its user as sole target"
            raise rules.violation(msg)
        card = self.card
        state = rules._state

        if state.locations.get(card) != ZoneRef(ZoneKind.PROCESSING):
            msg = "equipment card is no longer in processing"
            raise rules.violation(msg)
        with settlement.effect(target=user) as effect:
            slot = ZoneRef(ZoneKind.EQUIPMENT, user)
            occupied = tuple(
                held
                for held in state.cards_in(slot)
                if PRODUCTION_EQUIPMENT_KINDS.get(state.cards[held].name) == self.slot
            )
            if len(occupied) > 1:
                raise rules.violation("equipment slot already holds multiple cards")
            replaced = occupied[0] if occupied else None
            recovery: RecoveryOutcome | None = None
            user_state = state.players.get(user)
            if user_state is None or not user_state.alive or user_state.health <= 0:
                if state.locations.get(card) == ZoneRef(ZoneKind.PROCESSING):
                    await rules._discard_committed(
                        settlement.committed,
                        user,
                        summary=(
                            "equipment use ended by user departure; "
                            "committed card settled to discard"
                        ),
                    )
                return EquipUseOutcome(
                    EquipUseStatus.ABORTED_BY_DEPARTURE,
                    user,
                    settlement.committed,
                    settlement.use,
                    (effect,),
                    None,
                )
            if replaced is None:
                await rules._move_cards(
                    (card,),
                    slot,
                    reason=f"standard_military.equipment/{self.reason_name} equipped",
                    actor=user,
                )
            else:
                # sn=117 equipment pre-settlement starts one movement with
                # two destinations. No loss observer may see a vacant slot.
                recoveries = await rules._move_cards(
                    (replaced,),
                    ZoneRef(ZoneKind.DISCARD),
                    reason=f"standard_military.equipment/replaced-{self.slot}",
                    actor=user,
                    simultaneous=(CardTransfer((card,), slot),),
                )
                if recoveries:
                    recovery = recoveries[-1]
            equipped = card if state.locations.get(card) == slot else None
            if equipped is None:
                user_state = state.players.get(user)
                departed = user_state is None or not user_state.alive or user_state.health <= 0
                return EquipUseOutcome(
                    EquipUseStatus.ABORTED_BY_DEPARTURE
                    if departed
                    else EquipUseStatus.MOVED_AFTER_PLACEMENT,
                    user,
                    settlement.committed,
                    settlement.use,
                    (effect,),
                    None,
                    replaced,
                    recovery,
                )
            same_slot = tuple(
                held
                for held in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, user))
                if held != card
                and PRODUCTION_EQUIPMENT_KINDS.get(state.cards[held].name) == self.slot
            )
            if same_slot:
                msg = "equipment slot is no longer singular after settlement"
                raise rules.violation(msg)
        return EquipUseOutcome(
            EquipUseStatus.EQUIPPED,
            user,
            settlement.committed,
            settlement.use,
            (effect,),
            card,
            replaced,
            recovery,
        )


@dataclass(frozen=True, slots=True)
class EquipCardRule:
    """Shared card-use rule for supported production equipment faces."""

    def accepts(self, name: str) -> bool:
        return name in PRODUCTION_EQUIPMENT_KINDS

    def propose(self, rules: ClosedPlayRules, player: PlayerId) -> tuple[UseCardRequest, ...]:
        state = rules._state
        actor = state.players.get(player)
        if actor is None or not actor.alive or actor.health <= 0:
            return ()
        requests: list[UseCardRequest] = []
        for card in rules.context.use_or_play_cards(player):
            name = state.cards[card].name
            if name not in PRODUCTION_EQUIPMENT_KINDS:
                continue
            requests.append(
                UseCardRequest(
                    user=player,
                    name=name,
                    materials=(card,),
                    targets=(player,),
                    reason=_equip_use_reason(name),
                )
            )
        return tuple(requests)

    def plan(self, rules: ClosedPlayRules, request: UseCardRequest) -> EquipUsePlan:
        if request.committed is not None:
            msg = "equipment use must be a fresh commitment"
            raise rules.violation(msg)
        if request.operation is not CardOperation.USE:
            msg = "equipment card use requires the USE operation"
            raise rules.violation(msg)
        rules._require_supported_table()
        if len(request.materials) != 1:
            msg = "equipment use needs exactly one physical material"
            raise rules.violation(msg)
        if request.targets != (request.user,):
            msg = "equipment use must target its user"
            raise rules.violation(msg)
        user = request.user
        card = request.materials[0]
        name = rules._require_play_card(user, card, frozenset((request.name,)))
        slot = PRODUCTION_EQUIPMENT_KINDS[name]
        return EquipUsePlan(
            rules,
            request,
            card,
            name,
            slot,
            _equip_reason_name(name),
        )


EQUIP_CARD_RULE = EquipCardRule()


class EquipmentCardRules(ClosedPlayRules):
    """Execute only the documented closed supported-equipment equip action."""

    violation = EquipmentRuleViolation
    namespace = "standard_military.equipment"

    async def exchange_equipment(self, first: PlayerId, second: PlayerId) -> None:
        """Exchange two equipment areas for an authorized rule effect.

        Equipment has no holder in processing. The two movements are distinct
        batches, including when only one of the areas was populated. An
        unsupported interruption fails the game rather than inventing a result.
        """

        self._require_active_identity_game()
        state = self._state
        if first == second or any(
            player not in state.players or not state.players[player].alive
            for player in (first, second)
        ):
            raise self.violation("equipment exchange requires two distinct living players")
        left, right = ZoneRef(ZoneKind.EQUIPMENT, first), ZoneRef(ZoneKind.EQUIPMENT, second)
        a, b = state.cards_in(left), state.cards_in(right)
        if not a and not b:
            raise self.violation("equipment exchange needs a card")
        staging = ZoneRef(ZoneKind.PROCESSING)
        await self.runtime.move_cards(
            (*a, *b), staging, reason="equipment exchange staging", exchange=True
        )
        if (
            not state.players[first].alive
            or not state.players[second].alive
            or any(state.location_of(card) != staging for card in (*a, *b))
            or state.cards_in(left)
            or state.cards_in(right)
        ):
            raise self.violation("equipment exchange was interrupted in processing")
        incoming = tuple(
            CardTransfer(cards, to, exchange=True) for cards, to in ((a, right), (b, left)) if cards
        )
        await self.runtime.move_cards(
            incoming[0].cards,
            incoming[0].to,
            reason="equipment exchange receipt",
            exchange=True,
            simultaneous=incoming[1:],
        )

    async def use_equip(self, user: PlayerId, card: CardId) -> EquipUseOutcome:
        """Commit a supported equipment face through the shared ``use_card`` entry."""

        self._require_supported_table()
        name = self._require_play_card(user, card, frozenset(PRODUCTION_EQUIPMENT_KINDS))
        request = UseCardRequest(
            user=user,
            name=name,
            materials=(card,),
            targets=(user,),
            reason=_equip_use_reason(name),
        )
        execution = await use_card(self, request)
        outcome = execution.outcome
        if not isinstance(outcome, EquipUseOutcome):
            msg = "equipment card rule returned an unexpected outcome"
            raise EquipmentRuleViolation(msg)
        return outcome


__all__ = [
    "BAGUA",
    "CIXIONG",
    "EQUIP_CARD_RULE",
    "FANGTIAN",
    "GUAN_SHI_AXE",
    "GUDINGDAO",
    "HANBING_SWORD",
    "QILIN",
    "QINGGANG",
    "QINGLONG",
    "SILVER_LION",
    "ZHANGBA",
    "ZHUGE_CROSSBOW",
    "ZHUQUE_FAN",
    "EquipCardRule",
    "EquipUseOutcome",
    "EquipUsePlan",
    "EquipUseStatus",
    "EquipmentCardRules",
    "EquipmentRuleViolation",
]
