"""Dying, rescue, and death operations for the non-official fixture profile."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sgs.contracts.choice import ChoiceOption, Optional, Options
from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.state import ZoneKind, ZoneRef

from .cards import describe
from .errors import RuleViolation
from .recovery import use_mend

if TYPE_CHECKING:
    from .context import RuleContext

DISCARD = ZoneRef(ZoneKind.DISCARD)
DYING_PROMPT = "是否对濒死的{name}使用【桃】？"


def _dying_choice(options: tuple[ChoiceOption[CardId], ...], name: str) -> Any:
    return Optional(
        DYING_PROMPT.format(name=name),
        Options("选择要使用的【桃】", options),
    )


async def resolve_dying(ctx: RuleContext, target: PlayerId, source: PlayerId | None) -> None:
    """Offer rescue in fixture order until the target is saved or dies."""

    engine = ctx._engine
    state = engine.state
    await engine.dispatch(
        "dying.enter",
        actor=source,
        targets=(target,),
        summary=f"{state.players[target].name} 濒死",
        payload={"target": int(target), "health": state.players[target].health},
    )
    while state.players[target].alive and state.players[target].health <= 0:
        healed_in_pass = False
        order = [target, *(pid for pid in state.players if pid != target)]
        for rescuer in order:
            if state.players[target].health > 0:
                break
            if not state.players[rescuer].alive:
                continue
            mends = tuple(card for card in state.hand(rescuer) if state.cards[card].name == "桃")
            if not mends:
                continue
            options = tuple(ChoiceOption(describe(state.cards[card]), card) for card in mends)
            chosen = await engine.choose(
                rescuer,
                _dying_choice(options, state.players[target].name),
                reason="dying_rescue",
            )
            if chosen is None:
                continue
            if chosen not in state.hand(rescuer) or state.cards[chosen].name != "桃":
                msg = "rescue card is no longer a 桃 in hand"
                raise RuleViolation(msg)
            await use_mend(ctx, rescuer, target, (chosen,), reason="濒死救援")
            healed_in_pass = True
        if state.players[target].health > 0:
            return
        if not healed_in_pass:
            break

    if state.players[target].alive:
        await die(ctx, target, source)


async def die(ctx: RuleContext, target: PlayerId, source: PlayerId | None) -> None:
    """Mark dead, discard hand cards, and publish the death event (fixture scope)."""

    engine = ctx._engine
    state = engine.state
    engine.set_alive(target, False, reason="角色死亡")
    hand = state.hand(target)
    if hand:
        await engine.move_cards(
            hand,
            DISCARD,
            reason="死亡角色弃置手牌",
            actor=None,
            placement="append",
        )
    await engine.dispatch(
        "death",
        actor=source,
        targets=(target,),
        summary=f"{state.players[target].name} 死亡",
        payload={"target": int(target), "source": None if source is None else int(source)},
    )
