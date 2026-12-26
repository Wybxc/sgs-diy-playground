"""Production dying and confirmed-death slice for basic-card games.

This implements the source-aligned rescue order distilled from Bahamut
``sn=118``/``sn=121`` without importing the non-admitted simulation prototype:

* damage that leaves a living player at nonpositive health enters dying;
* the first response window starts at the current turn player and proceeds in
  ascending living-seat order (the historical draft's counterclockwise order);
* each living responder can commit one held physical 桃 (method 2) for the
  dying player, or decline; only the dying player themself can instead commit
  physical 酒 (method 2);
* each committed rescue card is a real ``CommitCard`` use, then recovers one
  health, then settles to discard;
* if health remains nonpositive a fresh window starts with the rescuer who
  just acted and proceeds only through the current turn player's predecessor,
  rather than wrapping to earlier responders such as the current player;
  completing a window without a rescue confirms death;
* confirmation marks the target dead and, on a validated eight-seat identity
  table, reveals the role and checks immediate terminal victory before the
  shared low-level ``die`` cleanup; terminal victory stops all further
  settlement and cleanup, while a continuing game performs leave-field
  cleanup and identity rewards/penalties before the shared post-cleanup
  ``death`` event.
* the entry, after-entry, repeated still-dying and post-settlement windows
  are published on demand for an active grant declaration; nested dying
  settlement completes before an enclosing dying window resumes.

The selected standard/標 reference skills participate through card
conversion and recovery queries rather than named dying-only skills. This
is a production rules slice, not a complete aggregate dying contract and not
formal coverage evidence.
"""

from __future__ import annotations

from sgs.contracts.ids import PlayerId
from sgs.engine.effects import HealthOrigin
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import (
    DYING_AFTER_ENTER_EVENT,
    DYING_ENTER_EVENT,
    DYING_RESPONSE_EVENT,
    DYING_SETTLED_EVENT,
    CardOperation,
    CardRequest,
    DirectDeathOutcome,
    DyingOutcome,
    DyingRescue,
    ResponsePurpose,
    RuleContext,
    RuleViolation,
    notify_card_use_opened,
    open_committed_use,
)
from sgs.rules.domain.context_profiles import settlement_is_closed
from sgs.rules.domain.damage import living_damage_source
from sgs.rules.domain.dying import die

from .identity import (
    IdentityDeathConfirmation,
    confirm_identity_death,
    settle_identity_death,
)
from .turn_order import living_turn_anchor

PEACH = "桃"
WINE = "酒"


def _has_observable_trigger(runtime: GameRuntime, timing: str) -> bool:
    checker = getattr(runtime.triggers, "has_granted_trigger", None)
    return callable(checker) and bool(checker(timing, runtime.state))


async def _dispatch_dying_window(
    runtime: GameRuntime,
    timing: str,
    *,
    actor: PlayerId | None,
    target: PlayerId,
    summary: str,
    payload: dict[str, object],
) -> None:
    """Publish a dying sub-window when an active grant observes it."""

    if not _has_observable_trigger(runtime, timing):
        return
    await runtime.dispatch(
        timing,
        actor=actor,
        targets=(target,),
        summary=summary,
        payload=payload,
    )


async def resolve_basic_dying(
    ctx: RuleContext, target: PlayerId, source: PlayerId | None
) -> DyingOutcome:
    """Resolve successive physical 桃/self-酒 rescue windows, then confirm death.

    The injected domain context anchors all choices and attribution. This
    routine is called by typed damage after health has already become
    nonpositive; it never changes damage nature or value. If policy rejects a
    choice or a committed response cannot finish, the error propagates with
    already committed cards and state remaining factual rather than rolled
    back or silently treated as death.
    """

    engine = ctx._engine
    state = engine.state
    if target not in state.players or not state.players[target].alive:
        msg = "dying settlement requires a living target"
        raise RuleViolation(msg)
    if state.players[target].health > 0:
        msg = "dying settlement cannot start above zero health"
        raise RuleViolation(msg)
    if settlement_is_closed(engine):
        return DyingOutcome(
            target=target,
            source=source,
            entered_at_health=state.players[target].health,
            rescues=(),
            died=False,
            health_after=state.players[target].health,
            aborted_by_terminal=True,
        )
    current = living_turn_anchor(state)
    if current is None:
        msg = "dying settlement requires a living current turn player as response anchor"
        raise RuleViolation(msg)

    entered_at = state.players[target].health
    await engine.dispatch(
        DYING_ENTER_EVENT,
        actor=living_damage_source(state, source),
        targets=(target,),
        summary=f"{ctx.player_name(target)} enters dying",
        payload={"target": int(target), "health": entered_at},
    )
    if settlement_is_closed(engine):
        return DyingOutcome(
            target=target,
            source=source,
            entered_at_health=entered_at,
            rescues=(),
            died=False,
            health_after=state.players[target].health,
            aborted_by_terminal=True,
        )
    if state.players[target].alive and state.players[target].health <= 0:
        await _dispatch_dying_window(
            engine,
            DYING_AFTER_ENTER_EVENT,
            actor=living_damage_source(state, source),
            target=target,
            summary=f"{ctx.player_name(target)} entered dying",
            payload={"target": int(target), "health": state.players[target].health},
        )
        if settlement_is_closed(engine):
            return DyingOutcome(
                target=target,
                source=source,
                entered_at_health=entered_at,
                rescues=(),
                died=False,
                health_after=state.players[target].health,
                aborted_by_terminal=True,
            )
    rescues: list[DyingRescue] = []
    seats = tuple(
        player.id for player in sorted(state.players.values(), key=lambda item: item.seat)
    )
    positions = {player: index for index, player in enumerate(seats)}
    cursor = living_turn_anchor(state) or current
    window = 0
    while state.players[target].alive and state.players[target].health <= 0:
        anchor = living_turn_anchor(state)
        if anchor is None:
            msg = "dying settlement requires a living current turn player as response anchor"
            raise RuleViolation(msg)
        anchor_index = positions[anchor]
        start_offset = (positions[cursor] - anchor_index) % len(seats)
        window_start = seats[(anchor_index + start_offset) % len(seats)]
        window += 1
        await _dispatch_dying_window(
            engine,
            DYING_RESPONSE_EVENT,
            actor=anchor,
            target=target,
            summary=f"{ctx.player_name(target)} awaits dying rescue window {window}",
            payload={
                "target": int(target),
                "health": state.players[target].health,
                "window": window,
                "anchor": int(anchor),
                "start": int(window_start),
            },
        )
        if settlement_is_closed(engine):
            return DyingOutcome(
                target=target,
                source=source,
                entered_at_health=entered_at,
                rescues=tuple(rescues),
                died=False,
                health_after=state.players[target].health,
                aborted_by_terminal=True,
            )
        if not state.players[target].alive or state.players[target].health > 0:
            break
        restarted_by_rescue = False
        for offset in range(start_offset, len(seats)):
            rescuer = seats[(anchor_index + offset) % len(seats)]
            if state.players[rescuer].alive:
                allowed = frozenset((PEACH, WINE)) if rescuer == target else frozenset((PEACH,))
                offers_wine = rescuer == target and any(
                    ctx.card(card).name == WINE for card in ctx.hand(rescuer)
                )
                prompt = (
                    f"{ctx.player_name(target)}处于濒死状态，是否使用一张【桃】或【酒】？"
                    if offers_wine
                    else f"{ctx.player_name(target)}处于濒死状态，是否使用一张【桃】救援？"
                )
                response = await ctx.request_card(
                    CardRequest(
                        player=rescuer,
                        names=allowed,
                        operation=CardOperation.USE,
                        prompt=prompt,
                        options_prompt="选择要使用的救援牌",
                        label_prefix="使用",
                        reason="standard_military.basic/dying_rescue",
                        commit_reason="standard_military.basic/dying-rescue",
                        purpose=ResponsePurpose.DYING_RESCUE,
                        beneficiary=target,
                    )
                )
                if response is not None:
                    materials = response.logical.materials
                    if not materials:
                        msg = "dying rescue response must carry physical materials"
                        raise RuleViolation(msg)
                    processing = set(state.cards_in(ZoneRef(ZoneKind.PROCESSING)))
                    if any(card not in processing for card in materials):
                        msg = "dying rescue materials are no longer in processing"
                        raise RuleViolation(msg)
                    chosen = materials[0]
                    rescue_name = response.logical.name
                    with open_committed_use(
                        ctx, response, rescuer, targets=(target,)
                    ) as rescue_settlement:
                        await notify_card_use_opened(ctx, rescue_settlement.use)
                        rescue_use = rescue_settlement.use
                        with rescue_settlement.effect(target=target) as rescue_effect:
                            recovery = await ctx.recover_health(
                                target,
                                1,
                                reason="standard_military.basic/dying rescue recovery",
                                origin=HealthOrigin(
                                    rescue_use.logical.source_skill,
                                    card_effect=rescue_effect.id,
                                    card_use=rescue_use.id,
                                ),
                                actor=rescuer,
                                card_name=rescue_name,
                                purpose=ResponsePurpose.DYING_RESCUE,
                            )
                    rescues.append(
                        DyingRescue(
                            rescuer,
                            chosen,
                            recovery,
                            use=rescue_use,
                            effect=rescue_effect,
                            additional_materials=materials[1:],
                        )
                    )
                    await engine.move_cards(
                        materials,
                        ZoneRef(ZoneKind.DISCARD),
                        reason="standard_military.basic/dying rescue settled",
                        actor=rescuer,
                    )
                    if state.players[target].health > 0:
                        break
                    cursor = rescuer
                    restarted_by_rescue = True
                    break
        if restarted_by_rescue:
            continue
        break
    if state.players[target].alive and state.players[target].health <= 0:
        # DyingOutcome tracks the entry source. Attribution of a kill is
        # determined on actual death, possibly after a nested death.
        await _die_with_identity(ctx, target, living_damage_source(state, source))
    outcome = DyingOutcome(
        target=target,
        source=source,
        entered_at_health=entered_at,
        rescues=tuple(rescues),
        died=not state.players[target].alive,
        health_after=state.players[target].health,
        aborted_by_terminal=False,
    )
    if not settlement_is_closed(engine):
        await _dispatch_dying_window(
            engine,
            DYING_SETTLED_EVENT,
            actor=living_damage_source(state, source),
            target=target,
            summary=f"{ctx.player_name(target)} dying settlement ended",
            payload={
                "target": int(target),
                "health": outcome.health_after,
                "died": outcome.died,
                "rescues": len(outcome.rescues),
                "windows": window,
            },
        )
    return outcome


async def _die_with_identity(ctx: RuleContext, target: PlayerId, source: PlayerId | None) -> None:
    state = ctx._engine.state
    confirmed: list[IdentityDeathConfirmation | None] = []

    async def confirm_before_cleanup(
        death_ctx: RuleContext,
        deceased: PlayerId,
        killer: PlayerId | None,
    ) -> bool:
        confirmation = await confirm_identity_death(death_ctx, deceased, killer)
        confirmed.append(confirmation)
        return confirmation is None or confirmation.victory is None

    async def settle_after_cleanup(
        death_ctx: RuleContext,
        deceased: PlayerId,
        killer: PlayerId | None,
    ) -> None:
        del deceased, killer
        if confirmed and confirmed[0] is not None and confirmed[0].victory is None:
            await settle_identity_death(death_ctx, confirmed[0])

    if state.players[target].alive:
        await die(
            ctx,
            target,
            source,
            before_cleanup=confirm_before_cleanup,
            after_cleanup=settle_after_cleanup,
        )


async def resolve_standard_military_direct_death(
    ctx: RuleContext, target: PlayerId, reason: str
) -> DirectDeathOutcome:
    """Confirm identity, then settle an unrescuable maximum-health-zero death."""

    engine = ctx._engine
    state = engine.state
    if target not in state.players:
        msg = f"direct death needs a known target, got {target!r}"
        raise RuleViolation(msg)
    if not isinstance(reason, str) or not reason.strip():
        msg = "direct death needs a non-empty reason"
        raise RuleViolation(msg)
    player = state.players[target]
    if settlement_is_closed(engine):
        return DirectDeathOutcome(
            target,
            reason,
            died=not player.alive,
            aborted_by_terminal=player.alive,
        )
    if not player.alive:
        return DirectDeathOutcome(target, reason, died=True)
    if player.max_health > 0 or player.health > 0:
        msg = "direct death requires nonpositive current and maximum health"
        raise RuleViolation(msg)
    await _die_with_identity(ctx, target, None)
    return DirectDeathOutcome(target, reason, died=not state.players[target].alive)


__all__ = [
    "PEACH",
    "WINE",
    "resolve_basic_dying",
    "resolve_standard_military_direct_death",
]
