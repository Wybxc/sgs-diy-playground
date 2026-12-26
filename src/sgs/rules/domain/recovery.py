"""Recovery domain operation used by rescue and by the fixture's 桃 card."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.effects import UNATTRIBUTED_HEALTH, HealthOrigin
from sgs.engine.state import ZoneKind, ZoneRef

from .context_profiles import settlement_is_closed
from .errors import RuleViolation
from .recoveryquery import RecoveryQuery
from .responsequery import PublicActorState, ResponsePurpose

if TYPE_CHECKING:
    from .context import RuleContext


@dataclass(frozen=True, slots=True)
class RecoveryOutcome:
    """Result of one bounded recovery attempt; only ``recovered`` changed health."""

    target: PlayerId
    requested: int
    health_before: int
    health_after: int
    recovered: int


def validate_recovery(ctx: RuleContext, target: PlayerId, amount: int) -> None:
    """Reject malformed amounts, dead targets, and recovery at full health."""

    if settlement_is_closed(ctx._engine):
        msg = "recovery settlement is closed after game termination"
        raise RuleViolation(msg)
    if isinstance(amount, bool) or not isinstance(amount, int) or amount <= 0:
        msg = f"recovery amount must be a positive integer, got {amount!r}"
        raise RuleViolation(msg)
    state = ctx._engine.state
    if target not in state.players:
        msg = f"unknown recovery target {target!r}"
        raise RuleViolation(msg)
    player = state.players[target]
    if not player.alive:
        msg = f"dead player {target!r} cannot recover health"
        raise RuleViolation(msg)
    if player.health >= player.max_health:
        msg = f"player {target!r} is already at full health"
        raise RuleViolation(msg)


async def recover_health(
    ctx: RuleContext,
    target: PlayerId,
    amount: int,
    *,
    reason: str,
    origin: HealthOrigin = UNATTRIBUTED_HEALTH,
    actor: PlayerId | None = None,
    card_name: str | None = None,
    purpose: ResponsePurpose | None = None,
) -> RecoveryOutcome:
    """Recover up to ``amount`` health without exceeding the target's maximum.

    This is a generic domain operation for the non-official runtime profile.
    It does not itself decide whether dying, a card, or a skill may call it.
    """

    engine = ctx._engine
    state = engine.state
    if card_name is not None and actor is not None:
        user = state.players.get(actor)
        recipient = state.players.get(target)
        if user is not None and recipient is not None:
            query = RecoveryQuery(
                user=PublicActorState(user.id, user.health, user.max_health, user.alive),
                target=PublicActorState(
                    recipient.id,
                    recipient.health,
                    recipient.max_health,
                    recipient.alive,
                ),
                card_name=card_name,
                user_faction=user.faction,
                purpose=purpose,
            )
            amount = ctx.queries.recovery_amount(query, base=amount).amount
    validate_recovery(ctx, target, amount)
    if not isinstance(reason, str) or not reason.strip():
        msg = "recovery needs a non-empty visible reason"
        raise RuleViolation(msg)
    with ctx._resolution_ledger().frame("recovery"):
        before = engine.state.players[target].health
        maximum = engine.state.players[target].max_health
        recovered = min(amount, maximum - before)
        if recovered <= 0:
            msg = "recovery validation produced no recoverable health"
            raise RuleViolation(msg)
        after = await engine.change_health_effect(target, recovered, reason=reason, source=origin)
        outcome = RecoveryOutcome(target, amount, before, after, recovered)
        await engine.dispatch(
            "healed",
            actor=target if actor is None else actor,
            targets=(target,),
            source_skill=origin.skill,
            summary=f"{engine.state.players[target].name} 回复体力",
            payload={
                **origin.payload(),
                "target": int(target),
                "before": before,
                "after": after,
                "requested": amount,
                "recovered": recovered,
            },
        )
        return outcome


async def use_mend(
    ctx: RuleContext,
    user: PlayerId,
    target: PlayerId,
    materials: tuple[CardId, ...],
    *,
    reason: str,
) -> RecoveryOutcome | None:
    """Resolve one 桃 in the fixture profile and return actual recovery, if any.

    The degenerate direct-use-at-full-health fixture path returns ``None``;
    callers performing a dying rescue require a non-None bounded outcome.
    """

    engine = ctx._engine
    state = engine.state
    if user not in state.players or target not in state.players:
        msg = "桃 needs existing user and target"
        raise RuleViolation(msg)
    if len(materials) != 1 or state.cards[materials[0]].name != "桃":
        msg = "桃 requires exactly one physical 桃 as material"
        raise RuleViolation(msg)
    if state.location_of(materials[0]) != ZoneRef(ZoneKind.HAND, user):
        msg = "桃 material is not in the user's hand"
        raise RuleViolation(msg)
    if not state.players[user].alive or not state.players[target].alive:
        msg = "桃 cannot be used by or on a dead player"
        raise RuleViolation(msg)
    if settlement_is_closed(engine):
        msg = "Peach settlement is closed after game termination"
        raise RuleViolation(msg)
    await engine.move_cards(
        materials,
        ZoneRef(ZoneKind.PROCESSING),
        reason=f"{reason}：使用【桃】",
        actor=user,
        placement="append",
    )

    recovered: RecoveryOutcome | None = None

    async def resolve(event: object) -> None:
        nonlocal recovered
        del event
        before = engine.player(target).health
        maximum = engine.player(target).max_health
        if before < maximum:
            recovered = await recover_health(
                ctx,
                target,
                1,
                reason="【桃】回复体力",
                actor=user,
                card_name="桃",
            )
        else:
            # Preserve the fixture's observable no-op for a degenerate direct
            # use at full health; the generic RecoverHealth action rejects it.
            await engine.dispatch(
                "healed",
                actor=user,
                targets=(target,),
                summary=f"{engine.player(target).name} 回复体力",
                payload={
                    "user": int(user),
                    "target": int(target),
                    "before": before,
                    "after": engine.player(target).health,
                },
            )

    await engine.dispatch(
        "card_used",
        actor=user,
        targets=(target,),
        source_card=materials[0],
        summary=f"{engine.player(user).name} 使用【桃】",
        payload={
            "name": "桃",
            "materials": [int(card) for card in materials],
            "targets": [int(target)],
            "virtual": False,
            "context": reason,
        },
        during=resolve,
    )
    await engine.move_cards(
        materials,
        ZoneRef(ZoneKind.DISCARD),
        reason="【桃】结算完毕",
        actor=None,
        placement="append",
    )
    return recovered
