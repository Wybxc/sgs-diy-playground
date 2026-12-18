"""Production play-phase equipment use slice for a physical 八卦阵.

This module is rule-layer production code on the target deck, not the
simulation prototype and not an admission claim. It implements only one
equipment use: in their own entered ``play`` phase a living player may use a
physical ``八卦阵`` from hand into an empty armor slot. The card is committed
through the shared ``CommitCard`` kernel into processing, recorded with a
``CardUse`` and nested ``card_use``/``card_effect`` resolution frames, then
moved from processing into the user's equipment zone. Replacement, other
equipment faces, trigger windows and all formal equipment contracts are
outside this slice and rejected before commitment.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import CardEffect, CardUse, CommittedCard, RuleViolation

from .play import ClosedPlayRules

BAGUA = "八卦阵"


class EquipmentRuleViolation(RuleViolation):
    """The requested equipment use is illegal or outside this implemented slice."""


class EquipUseStatus(StrEnum):
    EQUIPPED = "equipped"


@dataclass(frozen=True, slots=True)
class EquipUseOutcome:
    """Typed observation of one completed production 八卦阵 equipment use.

    ``committed`` is the card's shared commitment into processing, ``use`` and
    ``effects`` its domain identities, and ``equipped`` the physical card now
    in the user's equipment zone.
    """

    status: EquipUseStatus
    user: PlayerId
    committed: CommittedCard
    use: CardUse
    effects: tuple[CardEffect, ...]
    equipped: CardId


class EquipmentCardRules(ClosedPlayRules):
    """Execute only the documented closed 八卦阵 equip action on one runtime."""

    violation = EquipmentRuleViolation
    namespace = "standard_military.equipment"

    async def use_equip(self, user: PlayerId, card: CardId) -> EquipUseOutcome:
        """Commit physical 八卦阵 and move it into the user's empty armor slot."""

        self._require_supported_table()
        self._require_play_card(user, card, frozenset((BAGUA,)))
        state = self._state
        if state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, user)):
            msg = "this slice does not implement equipment replacement"
            raise EquipmentRuleViolation(msg)
        committed = await self.context.commit_card(
            user,
            BAGUA,
            (card,),
            reason="standard_military.equipment/use-Bagua",
        )
        ledger = self.context.card_uses
        resolutions = self.context.resolutions
        with resolutions.frame("card_use") as use_frame:
            use = ledger.open_use(committed.logical, user, targets=(user,), resolution=use_frame.id)
            with resolutions.frame("card_effect") as effect_frame:
                effect = ledger.open_effect(use, target=user, resolution=effect_frame.id)
                await self.runtime.move_cards(
                    (card,),
                    ZoneRef(ZoneKind.EQUIPMENT, user),
                    reason="standard_military.equipment/Bagua equipped",
                    actor=user,
                )
                ledger.close_effect(effect)
            return EquipUseOutcome(EquipUseStatus.EQUIPPED, user, committed, use, (effect,), card)


__all__ = [
    "BAGUA",
    "EquipUseOutcome",
    "EquipUseStatus",
    "EquipmentCardRules",
    "EquipmentRuleViolation",
]
