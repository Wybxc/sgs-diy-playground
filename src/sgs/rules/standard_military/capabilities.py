"""Narrow rule-capability hooks for production equipment effects.

This is the first capability slice: an equipment-loss timing keyed by printed
equipment name. ``ClosedPlayRules._move_cards`` detects physical equipment
cards leaving an owner's equipment zone and invokes every registered loss
capability, so individual card paths (equipment replacement, Dismantle/Snatch,
weapon discards, future effects) no longer duplicate loss-trigger logic.
Future increments can grow this registry toward unified equipment/skill
capability grants without creating a separate equipment SDK.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Protocol

from sgs.contracts.ids import CardId, PlayerId
from sgs.rules.domain import RecoveryOutcome, RuleContext


class EquipmentLossCapability(Protocol):
    """One behavior triggered when a physical equipment card leaves equipment."""

    @property
    def name(self) -> str: ...

    async def on_lost(
        self, ctx: RuleContext, owner: PlayerId, card: CardId
    ) -> RecoveryOutcome | None: ...


@dataclass(frozen=True, slots=True)
class RecoverOnLossCapability:
    """Recover health for a wounded living owner after losing this equipment."""

    name: str
    amount: int

    async def on_lost(
        self, ctx: RuleContext, owner: PlayerId, card: CardId
    ) -> RecoveryOutcome | None:
        del card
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
            actor=owner,
        )


EQUIPMENT_LOSS_CAPABILITIES: Mapping[str, tuple[EquipmentLossCapability, ...]] = MappingProxyType(
    {
        "白银狮子": (RecoverOnLossCapability("白银狮子", 1),),
    }
)


def equipment_loss_capabilities(name: str) -> tuple[EquipmentLossCapability, ...]:
    """Return loss-trigger capabilities registered for one equipment name."""

    return EQUIPMENT_LOSS_CAPABILITIES.get(name, ())


async def resolve_equipment_loss(
    ctx: RuleContext, owner: PlayerId, card: CardId
) -> tuple[RecoveryOutcome, ...]:
    """Run all registered equipment-loss capabilities for one lost card."""

    state = ctx._engine.state
    name = state.cards[card].name
    outcomes: list[RecoveryOutcome] = []
    for capability in equipment_loss_capabilities(name):
        outcome = await capability.on_lost(ctx, owner, card)
        if outcome is not None:
            outcomes.append(outcome)
    return tuple(outcomes)


__all__ = [
    "EQUIPMENT_LOSS_CAPABILITIES",
    "EquipmentLossCapability",
    "RecoverOnLossCapability",
    "equipment_loss_capabilities",
    "resolve_equipment_loss",
]
