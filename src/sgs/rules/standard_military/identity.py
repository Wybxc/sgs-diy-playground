"""Production eight-seat identity mode: setup, death settlement and victory.

This module composes the pure candidate contract in :mod:`sgs.rules.identity`
with the production runtime and state. Role assignment validates the exact
eight-player roster, requires the lord to occupy the first seat, and applies
the lord's maximum-health bonus before the game starts. When a living table
has a complete valid role roster, confirmed death settles the contract's
identity obligations on real state: a rebel's killer draws the top three
cards (without recycling), and a lord who killed a loyalist discards their
hand and equipment as one batch with ordinary equipment-loss recovery (for
example 白银狮子). Terminal victory is stored on the runtime immediately
after those obligations and published as a public event.

Role-aware observations live in :mod:`sgs.rules.standard_military.observation`.
An ordinary role-free table never enters this slice. No role dealing
randomness, general selection, lord-skill choice or formal death-window timing
is implemented here, and nothing in this module freezes S0 or counts as
admission coverage.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, cast

from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import RecoveryOutcome, RuleContext, RuleViolation
from sgs.rules.identity import (
    STANDARD_EIGHT_PLAYER_IDENTITY,
    DeathConsequences,
    IdentityContractError,
    Role,
    Victory,
    death_consequences,
    lord_max_health,
    validate_role_assignment,
    victory,
)

from .capabilities import resolve_equipment_loss

IDENTITY_DEATH_EVENT = "identity.death_settled"
IDENTITY_VICTORY_EVENT = "identity.victory"

_DISCARD = ZoneRef(ZoneKind.DISCARD)
_DEATHS_ATTR = "_domain_identity_deaths"
_VICTORY_ATTR = "_domain_identity_victory"
_INTERRUPTED_ATTR = "_domain_identity_interrupted"


@dataclass(frozen=True, slots=True)
class IdentityDeathSettlement:
    """Identity obligations and real cards moved for one confirmed death.

    ``consequences`` is the pure contract's decision. ``drawn`` lists the
    physical top cards actually drawn by a rebel's killer. ``discarded`` lists
    the actual cards moved from the lord's hand and equipment after killing a
    loyalist, in contract zone order. ``recoveries`` records any bounded
    recovery produced by loss of an equipped card in that forced discard
    (such as 白银狮子). Either movement is empty when the contract does not
    require it.
    """

    consequences: DeathConsequences
    drawn: tuple[CardId, ...] = ()
    discarded: tuple[CardId, ...] = ()
    recoveries: tuple[RecoveryOutcome, ...] = ()


def identity_roster(state: GameState) -> dict[PlayerId, Role] | None:
    """Return the valid eight-seat identity roster, or ``None`` for other tables.

    A table is treated as identity mode only when every seated player carries
    one valid role string and the complete mapping satisfies the candidate
    eight-player role arithmetic. This deliberately ignores seat order; setup
    enforces the lord-first rule, while a role-free table stays role-free.
    """

    if not isinstance(state, GameState):
        msg = "identity roster lookup needs a GameState"
        raise TypeError(msg)
    players = tuple(state.players.values())
    if len(players) != STANDARD_EIGHT_PLAYER_IDENTITY.player_count:
        return None
    roles: dict[PlayerId, Role] = {}
    for player in players:
        if player.role is None:
            return None
        try:
            role = Role(player.role)
        except ValueError:
            return None
        roles[player.id] = role
    try:
        validate_role_assignment(roles)
    except IdentityContractError:
        return None
    return roles


def assign_identity_roles(state: GameState, roles: Mapping[PlayerId, Role]) -> PlayerId:
    """Assign a validated eight-seat roster and return the lord's player id.

    Setup occurs before the game starts: the table must have exactly eight
    living, undamaged players with no pre-existing roles, the roster keys must
    match the seated player ids exactly, and the lord must occupy the first
    seat. The lord's maximum health and current health both receive the
    contract's bonus; every other player is unchanged. All validation happens
    before mutation, so a rejected setup leaves the state untouched.
    """

    if not isinstance(state, GameState):
        msg = "identity setup needs a GameState"
        raise TypeError(msg)
    if not isinstance(roles, Mapping):
        raise IdentityContractError("identity roles must be a mapping")
    contract = STANDARD_EIGHT_PLAYER_IDENTITY
    players = tuple(sorted(state.players.values(), key=lambda item: item.seat))
    if len(players) != contract.player_count:
        msg = f"identity setup needs exactly {contract.player_count} seated players"
        raise IdentityContractError(msg)
    expected = {player.id for player in players}
    unexpected = set(roles) - expected
    absent = expected - set(roles)
    if unexpected or absent:
        msg = (
            "identity roster must match the seated players exactly; "
            f"unexpected {sorted(unexpected)!r}, absent {sorted(absent)!r}"
        )
        raise IdentityContractError(msg)
    lord = validate_role_assignment(roles)
    if players[0].id != lord:
        msg = "identity setup requires the lord to occupy the first seat"
        raise IdentityContractError(msg)
    if state.turn_number != 0 or state.current_player is not None:
        msg = "identity roles must be assigned before the game starts"
        raise IdentityContractError(msg)
    if any(player.role is not None for player in players):
        msg = "identity roles are already assigned"
        raise IdentityContractError(msg)
    if any(not player.alive or player.health <= 0 for player in players):
        msg = "identity setup requires living players with positive health"
        raise IdentityContractError(msg)
    if any(player.health != player.max_health for player in players):
        msg = "identity setup requires every player at full health"
        raise IdentityContractError(msg)
    new_lord_max = lord_max_health(state.players[lord].max_health)
    for player in players:
        player.role = roles[player.id].value
    lord_state = state.players[lord]
    lord_state.max_health = new_lord_max
    lord_state.health = new_lord_max
    return lord


def identity_deaths(runtime: GameRuntime) -> tuple[IdentityDeathSettlement, ...]:
    """Return settled identity deaths in order for one runtime."""

    return tuple(getattr(runtime, _DEATHS_ATTR, ()))


def identity_victory(runtime: GameRuntime) -> Victory | None:
    """Return the terminal identity victory once recorded, otherwise ``None``."""

    return cast("Victory | None", getattr(runtime, _VICTORY_ATTR, None))


def identity_interrupted(runtime: GameRuntime) -> bool:
    """Whether a failed identity death settlement closed this table."""

    return bool(getattr(runtime, _INTERRUPTED_ATTR, False))


def _record_death(runtime: GameRuntime, settlement: IdentityDeathSettlement) -> None:
    existing = getattr(runtime, _DEATHS_ATTR, ())
    deaths = [*existing, settlement] if isinstance(existing, tuple) else [settlement]
    setattr(runtime, _DEATHS_ATTR, tuple(deaths))


def _settlement_payload(settlement: IdentityDeathSettlement) -> dict[str, Any]:
    consequences = settlement.consequences
    draw = consequences.draw_reward
    discard = consequences.forced_discard
    return {
        "deceased": int(consequences.deceased),
        "revealed_role": consequences.revealed_role.value,
        "draw_reward": None if draw is None else {"player": int(draw.player), "count": draw.count},
        "forced_discard": None
        if discard is None
        else {"player": int(discard.player), "zones": list(discard.zones)},
        "drawn": [int(card) for card in settlement.drawn],
        "discarded": [int(card) for card in settlement.discarded],
        "recoveries": [
            {
                "target": int(item.target),
                "recovered": item.recovered,
                "health_after": item.health_after,
            }
            for item in settlement.recoveries
        ],
    }


def _victory_payload(result: Victory) -> dict[str, Any]:
    return {
        "side": result.side.value,
        "winners": [int(player) for player in sorted(result.winners)],
        "reason": result.reason.value,
    }


async def settle_identity_death(
    ctx: RuleContext, deceased: PlayerId, killer: PlayerId | None
) -> IdentityDeathSettlement | None:
    """Execute identity death obligations after confirmed shared cleanup.

    Returns ``None`` for any table without a valid eight-seat identity roster.
    On an identity table the pure contract decides the killer's draw reward
    and the lord's forced discard; this function moves the real top cards and
    cards from the lord's hand and equipment, runs ordinary equipment-loss
    recovery for any equipped card discarded, records the settlement, and
    evaluates terminal victory from the post-consequence living set. A failed
    consequence (for example an exhausted deck during the reward draw) marks
    the runtime interrupted and re-raises rather than leaving the table
    playable in a half-settled state.
    """

    if not isinstance(ctx, RuleContext):
        msg = "identity death settlement needs a RuleContext"
        raise TypeError(msg)
    runtime = ctx._engine
    state = runtime.state
    roster = identity_roster(state)
    if roster is None:
        return None
    if identity_interrupted(runtime):
        msg = "identity table is closed after a failed death settlement"
        raise RuleViolation(msg)
    consequences = death_consequences(roster, deceased=deceased, killer=killer)
    try:
        drawn: tuple[CardId, ...] = ()
        discarded: tuple[CardId, ...] = ()
        recoveries: tuple[RecoveryOutcome, ...] = ()
        if consequences.draw_reward is not None:
            reward = consequences.draw_reward
            drawn = await runtime.draw_cards(
                reward.player,
                reward.count,
                reason="standard_military.identity/rebel kill reward",
            )
        if consequences.forced_discard is not None:
            penalty = consequences.forced_discard
            cards: list[CardId] = []
            for area in penalty.zones:
                if area == "hand":
                    cards.extend(state.hand(penalty.player))
                elif area == "equipment":
                    cards.extend(state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, penalty.player)))
                else:
                    msg = f"unsupported identity penalty zone {area!r}"
                    raise RuleViolation(msg)
            leaving = tuple(
                (penalty.player, card)
                for card in cards
                if (
                    card in state.locations
                    and state.locations[card].kind is ZoneKind.EQUIPMENT
                    and state.locations[card].owner is not None
                )
            )
            discarded = tuple(cards)
            if discarded:
                await runtime.move_cards(
                    discarded,
                    _DISCARD,
                    reason=(
                        "standard_military.identity/lord killed a loyalist; "
                        "discard hand and equipment"
                    ),
                    actor=penalty.player,
                    placement="append",
                )
                recovered: list[RecoveryOutcome] = []
                for owner, card in leaving:
                    recovered.extend(await resolve_equipment_loss(ctx, owner, card))
                recoveries = tuple(recovered)
        result_victory = victory(roster, alive={player.id for player in state.alive_players()})
        settlement = IdentityDeathSettlement(consequences, drawn, discarded, recoveries)
        _record_death(runtime, settlement)
        if result_victory is not None:
            setattr(runtime, _VICTORY_ATTR, result_victory)
    except Exception:
        setattr(runtime, _INTERRUPTED_ATTR, True)
        raise
    payload = _settlement_payload(settlement)
    if result_victory is not None:
        payload["victory"] = _victory_payload(result_victory)
    player_name = state.players[deceased].name
    await runtime.dispatch(
        IDENTITY_DEATH_EVENT,
        actor=killer,
        targets=(deceased,),
        summary=f"{player_name} identity revealed: {consequences.revealed_role.value}",
        payload=payload,
    )
    if result_victory is not None:
        winners = sorted(result_victory.winners)
        await runtime.dispatch(
            IDENTITY_VICTORY_EVENT,
            actor=None,
            targets=tuple(winners),
            summary=f"identity victory: {result_victory.side.value}",
            payload=_victory_payload(result_victory),
        )
    return settlement


__all__ = [
    "IDENTITY_DEATH_EVENT",
    "IDENTITY_VICTORY_EVENT",
    "IdentityDeathSettlement",
    "assign_identity_roles",
    "identity_deaths",
    "identity_interrupted",
    "identity_roster",
    "identity_victory",
    "settle_identity_death",
]
