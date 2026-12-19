"""Read-only author views over session-owned domain ledgers."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from sgs.contracts.ids import CardEffectId, CardUseId, ResolutionId

    from .carduse import CardEffect, CardEffectStatus, CardUse, CardUseLedger
    from .resolution import Resolution, ResolutionLedger


class ReadOnlyCardUseView:
    """Lookup-only view of committed card uses and pending effects."""

    __slots__ = ("_ledger",)

    def __init__(self, ledger: CardUseLedger) -> None:
        self._ledger = ledger

    def use(self, use_id: CardUseId) -> CardUse:
        return self._ledger.use(use_id)

    def effect(self, effect_id: CardEffectId) -> CardEffect:
        return self._ledger.effect(effect_id)

    def is_pending(self, effect: CardEffect) -> bool:
        return self._ledger.is_pending(effect)

    def effect_status(self, effect: CardEffect) -> CardEffectStatus:
        return self._ledger.effect_status(effect)


class ReadOnlyResolutionView:
    """Lookup-only view of active and historical resolution frames."""

    __slots__ = ("_ledger",)

    def __init__(self, ledger: ResolutionLedger) -> None:
        self._ledger = ledger

    @property
    def current(self) -> Resolution | None:
        return self._ledger.current

    @property
    def stack(self) -> tuple[Resolution, ...]:
        return self._ledger.stack

    def get(self, resolution_id: ResolutionId) -> Resolution:
        return self._ledger.get(resolution_id)

    def is_active(self, resolution_id: ResolutionId) -> bool:
        return self._ledger.is_active(resolution_id)

    def ancestors(self, resolution_id: ResolutionId) -> tuple[Resolution, ...]:
        return self._ledger.ancestors(resolution_id)

    def lineage(self, resolution_id: ResolutionId) -> tuple[Resolution, ...]:
        return self._ledger.lineage(resolution_id)


__all__ = ["ReadOnlyCardUseView", "ReadOnlyResolutionView"]
