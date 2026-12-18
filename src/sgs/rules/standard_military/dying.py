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
  just acted; completing a window without a rescue confirms death;
* confirmation invokes the shared low-level ``die`` cleanup.

No rescuer skills, other cards, injury-source rewards, identity roles or
victory rules participate. This is a production rules slice, not a complete
dying contract and not formal coverage evidence.
"""

from __future__ import annotations

from sgs.contracts.ids import PlayerId
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import (
    CardOperation,
    CardRequest,
    DyingOutcome,
    DyingRescue,
    RuleContext,
    RuleViolation,
)
from sgs.rules.domain.dying import die

PEACH = "桃"
WINE = "酒"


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
    current = state.current_player
    if current is None or current not in state.players or not state.players[current].alive:
        msg = "dying settlement requires a living current turn player as response anchor"
        raise RuleViolation(msg)

    entered_at = state.players[target].health
    await engine.dispatch(
        "dying.enter",
        actor=source,
        targets=(target,),
        summary=f"{ctx.player_name(target)} enters dying",
        payload={"target": int(target), "health": entered_at},
    )
    rescues: list[DyingRescue] = []
    seats = tuple(
        player.id for player in sorted(state.players.values(), key=lambda item: item.seat)
    )
    positions = {player: index for index, player in enumerate(seats)}
    cursor = current
    while state.players[target].alive and state.players[target].health <= 0:
        window_start = cursor
        restarted_by_rescue = False
        while True:
            rescuer = cursor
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
                    )
                )
                if response is not None:
                    chosen = response.logical.materials[0]
                    ledger = ctx.card_uses
                    with ctx.resolutions.frame("card_use") as use_frame:
                        rescue_use = ledger.open_use(
                            response.logical,
                            rescuer,
                            targets=(target,),
                            resolution=use_frame.id,
                        )
                        with ctx.resolutions.frame("card_effect") as effect_frame:
                            rescue_effect = ledger.open_effect(
                                rescue_use, target=target, resolution=effect_frame.id
                            )
                            recovery = await ctx.recover_health(
                                target,
                                1,
                                reason="standard_military.basic/dying rescue recovery",
                                actor=rescuer,
                            )
                            ledger.close_effect(rescue_effect)
                        await engine.move_cards(
                            (chosen,),
                            ZoneRef(ZoneKind.DISCARD),
                            reason="standard_military.basic/dying rescue settled",
                            actor=rescuer,
                        )
                    rescues.append(
                        DyingRescue(
                            rescuer,
                            chosen,
                            recovery,
                            use=rescue_use,
                            effect=rescue_effect,
                        )
                    )
                    if state.players[target].health > 0:
                        break
                    cursor = rescuer
                    restarted_by_rescue = True
                    break
            cursor = seats[(positions[cursor] + 1) % len(seats)]
            if cursor == window_start:
                break
        if restarted_by_rescue:
            continue
        break
    if state.players[target].alive and state.players[target].health <= 0:
        await die(ctx, target, source)
    return DyingOutcome(
        target=target,
        source=source,
        entered_at_health=entered_at,
        rescues=tuple(rescues),
        died=not state.players[target].alive,
        health_after=state.players[target].health,
    )


__all__ = ["PEACH", "WINE", "resolve_basic_dying"]
