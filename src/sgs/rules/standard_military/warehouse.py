"""Production storage permissions and the two distinct steps of loading a treasure.

The first choice pays a real hand card. Only after the payment has settled
may the actor decide whether to move the same equipment to an empty slot.
"""

from __future__ import annotations

from dataclasses import dataclass

from sgs.contracts.action import ActionView
from sgs.contracts.choice import ChoiceOption, Options
from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import EquipmentCharge, ZoneKind, ZoneRef
from sgs.rules.domain import CapabilityCategory
from sgs.rules.domain.session import RuleSession

from .capabilities import WOODEN_OX
from .play import PRODUCTION_EQUIPMENT_KINDS, ClosedPlayRules

STORAGE = ZoneRef(ZoneKind.WAREHOUSE)
STORE_REASON = "standard_military.treasure/store"
TRANSFER_REASON = "standard_military.treasure/transfer"


def storage_access(runtime: GameRuntime, player: PlayerId, equipment: CardId) -> bool:
    """Visibility and the permission to use stored cards follow the live holder."""

    state = runtime.state
    session = runtime.domain_session
    return (
        player in state.players
        and state.players[player].alive
        and state.locations.get(equipment) == ZoneRef(ZoneKind.EQUIPMENT, player)
        and state.cards[equipment].name == WOODEN_OX
        and isinstance(session, RuleSession)
        and not session.rule_effects.disables_capabilities(player, CapabilityCategory.TREASURE)
    )


def stored_cards(runtime: GameRuntime, player: PlayerId) -> tuple[CardId, ...]:
    """Return authorized storage, without altering hand counts or ownership."""

    state = runtime.state
    return tuple(
        card
        for equipment in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, player))
        if storage_access(runtime, player, equipment)
        for card in state.stored_under(equipment)
    )


@dataclass(frozen=True, slots=True)
class StoreCard:
    player: PlayerId
    material: CardId
    charge: EquipmentCharge

    def __post_init__(self) -> None:
        if not isinstance(self.charge, EquipmentCharge) or any(
            type(value) is not int or value <= 0
            for value in (
                self.player,
                self.material,
                self.charge.card,
                self.charge.instance,
                self.charge.phase,
            )
        ):
            raise ValueError(
                "storage needs positive player, material, equipment, entry and phase IDs"
            )


def storage_offers(rules: ClosedPlayRules, player: PlayerId) -> tuple[StoreCard, ...]:
    state = rules._state
    if (
        state.current_phase != "play"
        or state.current_player != player
        or state.players[player].health <= 0
    ):
        return ()
    offers: list[StoreCard] = []
    for equipment in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, player)):
        if not storage_access(rules.runtime, player, equipment):
            continue
        entry = state.equipment_instances[equipment]
        charge = EquipmentCharge(equipment, entry, rules.runtime.phase_instance, STORE_REASON)
        if charge not in state.equipment_charges:
            offers.extend(StoreCard(player, card, charge) for card in state.hand(player))
    return tuple(offers)


def _recipients(rules: ClosedPlayRules, offer: StoreCard) -> tuple[PlayerId, ...]:
    state = rules._state
    equipment = offer.charge.card
    # The payment has committed. Recheck the physical recipient of the
    # effect, without testing activation permission a second time.
    if (
        state.equipment_instances.get(equipment) != offer.charge.instance
        or not state.players[offer.player].alive
        or state.locations.get(equipment) != ZoneRef(ZoneKind.EQUIPMENT, offer.player)
    ):
        return ()
    return tuple(
        member.id
        for member in state.alive_players()
        if member.id != offer.player
        and not any(
            PRODUCTION_EQUIPMENT_KINDS.get(state.cards[card].name) == "treasure"
            for card in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, member.id))
        )
    )


def _transfer_view(offer: StoreCard, target: PlayerId | None) -> ActionView:
    return ActionView(
        "transfer_equipment",
        (
            ("player", int(offer.player)),
            ("equipment", int(offer.charge.card)),
            ("instance", offer.charge.instance),
            ("targets", [] if target is None else [int(target)]),
        ),
    )


async def store_card(rules: ClosedPlayRules, player: PlayerId, offer: StoreCard) -> None:
    rules._require_supported_table()
    rules._require_play_actor(player)
    state = rules._state
    if offer not in storage_offers(rules, player):
        raise rules.violation("storage offer is no longer legal")
    equipment = offer.charge.card
    await rules.runtime.move_cards(
        (offer.material,),
        STORAGE,
        reason=STORE_REASON,
        actor=player,
        container=equipment,
        charge=offer.charge,
    )
    targets = _recipients(rules, offer)
    if not targets:
        return
    choices: list[ChoiceOption[PlayerId | None]] = [
        ChoiceOption("保留宝物", None, action=_transfer_view(offer, None))
    ]
    for target in targets:
        choices.append(
            ChoiceOption(
                f"移给{state.players[target].name}", target, action=_transfer_view(offer, target)
            )
        )
    selected: PlayerId | None = await rules.context.choose(
        player, Options("入仓后是否转移宝物", tuple(choices)), reason=TRANSFER_REASON
    )
    if selected is None:
        return
    if selected not in targets or selected not in _recipients(rules, offer):
        raise rules.violation("invalid treasure recipient")
    await rules.runtime.move_cards(
        (equipment,), ZoneRef(ZoneKind.EQUIPMENT, selected), reason=TRANSFER_REASON, actor=player
    )
