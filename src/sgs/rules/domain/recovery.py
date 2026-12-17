"""Recovery domain operation used by rescue and by the fixture's 桃 card."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.state import ZoneKind, ZoneRef

from .errors import RuleViolation

if TYPE_CHECKING:
    from .context import RuleContext


async def use_mend(
    ctx: RuleContext,
    user: PlayerId,
    target: PlayerId,
    materials: tuple[CardId, ...],
    *,
    reason: str,
) -> None:
    """Resolve one 桃 in the fixture profile, emitting its complete event chain."""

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
    await engine.move_cards(
        materials,
        ZoneRef(ZoneKind.PROCESSING),
        reason=f"{reason}：使用【桃】",
        actor=user,
        placement="append",
    )

    async def resolve(event: object) -> None:
        del event
        before = engine.player(target).health
        maximum = engine.player(target).max_health
        if before < maximum:
            engine.change_health(target, 1, reason="【桃】回复体力")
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
