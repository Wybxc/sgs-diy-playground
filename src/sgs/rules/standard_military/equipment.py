"""Production play-phase equipment use slice for supported equipment faces.

This module is rule-layer production code on the target deck, not the
simulation prototype and not an admission claim. It implements only the
supported equipment faces listed by ``PRODUCTION_EQUIPMENT_KINDS`` (the
candidate armors 八卦阵/仁王盾/藤甲/白银狮子, candidate weapons
古锭刀/诸葛连弩/寒冰剑/贯石斧/青釭剑/麒麟弓/朱雀羽扇, and the seven candidate
offensive/defensive mounts): in
their own entered ``play`` phase a living player may use a physical supported
card into its slot. The card is committed through the shared ``CommitCard``
kernel into processing, recorded with a ``CardUse`` and nested
``card_use``/``card_effect`` resolution frames, then moved from processing
into the user's equipment zone. If the user already has equipment in that
slot, the previous physical card is discarded first and reported as
``EquipUseOutcome.replaced``; losing 白银狮子 this way lets a wounded owner
recover one health through the domain recovery operation (``recovery``).
Other equipment faces, other equipment loss triggers, trigger windows and all
formal equipment contracts are outside this slice and rejected before
commitment.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import (
    CardEffect,
    CardUse,
    CommittedCard,
    RecoveryOutcome,
    RuleViolation,
)

from .play import PRODUCTION_EQUIPMENT_KINDS, ClosedPlayRules, armor_loss_recovery

BAGUA = "八卦阵"
GUDINGDAO = "古锭刀"
GUAN_SHI_AXE = "贯石斧"
HANBING_SWORD = "寒冰剑"
QILIN = "麒麟弓"
QINGGANG = "青釭剑"
SILVER_LION = "白银狮子"
ZHUQUE_FAN = "朱雀羽扇"
ZHUGE_CROSSBOW = "诸葛连弩"


class EquipmentRuleViolation(RuleViolation):
    """The requested equipment use is illegal or outside this implemented slice."""


class EquipUseStatus(StrEnum):
    EQUIPPED = "equipped"


@dataclass(frozen=True, slots=True)
class EquipUseOutcome:
    """Typed observation of one completed production equipment use.

    ``committed`` is the card's shared commitment into processing, ``use`` and
    ``effects`` its domain identities, ``equipped`` the physical card now in
    the user's equipment zone, and ``replaced`` the physical card moved from
    that slot to discard when replacing an occupied slot (otherwise ``None``).
    ``recovery`` is the bounded domain recovery triggered when that replaced
    card was 白银狮子 and the owner was wounded (otherwise ``None``).
    """

    status: EquipUseStatus
    user: PlayerId
    committed: CommittedCard
    use: CardUse
    effects: tuple[CardEffect, ...]
    equipped: CardId
    replaced: CardId | None = None
    recovery: RecoveryOutcome | None = None


class EquipmentCardRules(ClosedPlayRules):
    """Execute only the documented closed supported-equipment equip action."""

    violation = EquipmentRuleViolation
    namespace = "standard_military.equipment"

    async def use_equip(self, user: PlayerId, card: CardId) -> EquipUseOutcome:
        """Commit a supported equipment face into its armor/weapon/mount slot."""

        self._require_supported_table()
        name = self._require_play_card(user, card, frozenset(PRODUCTION_EQUIPMENT_KINDS))
        state = self._state
        slot = PRODUCTION_EQUIPMENT_KINDS[name]
        replaced = next(
            (
                held
                for held in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, user))
                if PRODUCTION_EQUIPMENT_KINDS.get(state.cards[held].name) == slot
            ),
            None,
        )
        reason_name = {
            "八卦阵": "Bagua",
            "仁王盾": "RenwangShield",
            "藤甲": "VineArmor",
            "白银狮子": "SilverLion",
            "古锭刀": "GuDingDao",
            "诸葛连弩": "ZhugeCrossbow",
            "寒冰剑": "IceSword",
            "贯石斧": "GuanShiAxe",
            "青釭剑": "QinggangSword",
            "麒麟弓": "QilinBow",
            "朱雀羽扇": "ZhuqueFan",
        }.get(name, slot)
        committed = await self.context.commit_card(
            user,
            name,
            (card,),
            reason=f"standard_military.equipment/use-{reason_name}",
        )
        ledger = self.context.card_uses
        resolutions = self.context.resolutions
        with resolutions.frame("card_use") as use_frame:
            use = ledger.open_use(committed.logical, user, targets=(user,), resolution=use_frame.id)
            with resolutions.frame("card_effect") as effect_frame:
                effect = ledger.open_effect(use, target=user, resolution=effect_frame.id)
                recovery: RecoveryOutcome | None = None
                if replaced is not None:
                    recovery_amount = armor_loss_recovery(state, replaced)
                    await self.runtime.move_cards(
                        (replaced,),
                        ZoneRef(ZoneKind.DISCARD),
                        reason=f"standard_military.equipment/replaced-{slot}",
                        actor=user,
                    )
                    owner = state.players[user]
                    if recovery_amount and owner.health < owner.max_health:
                        recovery = await self.context.recover_health(
                            user,
                            recovery_amount,
                            reason="standard_military.equipment/Silver Lion loss recovery",
                            actor=user,
                        )
                await self.runtime.move_cards(
                    (card,),
                    ZoneRef(ZoneKind.EQUIPMENT, user),
                    reason=f"standard_military.equipment/{reason_name} equipped",
                    actor=user,
                )
                ledger.close_effect(effect)
            return EquipUseOutcome(
                EquipUseStatus.EQUIPPED,
                user,
                committed,
                use,
                (effect,),
                card,
                replaced,
                recovery,
            )


__all__ = [
    "BAGUA",
    "GUAN_SHI_AXE",
    "GUDINGDAO",
    "HANBING_SWORD",
    "QILIN",
    "QINGGANG",
    "SILVER_LION",
    "ZHUGE_CROSSBOW",
    "ZHUQUE_FAN",
    "EquipUseOutcome",
    "EquipUseStatus",
    "EquipmentCardRules",
    "EquipmentRuleViolation",
]
