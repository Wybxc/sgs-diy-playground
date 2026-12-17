"""Standard-edition general skills exercised by the runtime fixture.

Implemented text profile (common standard reprint wording):

- 武圣：你可以将一张红色牌当【杀】使用或打出。
- 咆哮：锁定技，你使用【杀】无次数限制。
- 制衡：出牌阶段限一次，你可以弃置任意张牌，然后摸等量的牌。
- 刚烈：当你受到伤害后，你可以进行判定，若结果不为红桃，伤害来源选择
  一项：1.弃置两张手牌；2.受到你造成的1点伤害。

Only the zones and situations present in the fixture are reachable. In
particular there is no equipment zone content, so 制衡 only has hand cards to
discard, and 刚烈 is the only implemented judgment-related skill.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

from sgs.contracts.choice import ChoiceOption, Optional, Options, Subset
from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.sdk.types import (
    ActiveOffer,
    ActiveSpec,
    ModifierOp,
    ModifierSpec,
    SkillDef,
    TriggerSpec,
    VirtualCard,
)

from .cards import RED_SUITS, describe
from .constants import (
    GANGLIE,
    PAOXIAO,
    PLAY_PHASE,
    STRIKE,
    STRIKE_LIMIT_KEY,
    TURN_USED,
    UNLIMITED_STRIKES,
    WUSHENG,
    ZHIHENG,
)
from .errors import FixtureRuleError

if TYPE_CHECKING:
    from sgs.engine.events import GameEvent
    from sgs.engine.runtime import GameRuntime


# -- 武圣 -----------------------------------------------------------------


def wusheng_view(
    state: GameState, player: PlayerId, instance: int, use: str
) -> Iterable[VirtualCard]:
    if use == "play":
        if state.current_player != player or state.current_phase != PLAY_PHASE:
            return ()
    elif use != "respond":
        return ()
    proposed: list[VirtualCard] = []
    for card in state.hand(player):
        physical = state.cards[card]
        if physical.suit in RED_SUITS and physical.name != STRIKE:
            proposed.append(
                VirtualCard(
                    name=STRIKE,
                    materials=(card,),
                    source_skill=WUSHENG,
                    source_instance=instance,
                    use=use,
                )
            )
    return tuple(proposed)


# -- 咆哮 -----------------------------------------------------------------


# 咆哮 has no procedural body; its whole effect is the modifier below.


# -- 制衡 -----------------------------------------------------------------


def zhiheng_offers(
    runtime: GameRuntime, player: PlayerId, instance: int
) -> tuple[ActiveOffer, ...]:
    state = runtime.state
    target = state.players[player]
    if not target.alive or state.current_player != player or state.current_phase != PLAY_PHASE:
        return ()
    if runtime.counter(player, instance, TURN_USED) != 0:
        return ()
    if not state.hand(player):
        return ()
    return (ActiveOffer("zhiheng", "制衡：弃置任意张手牌，然后摸等量的牌"),)


async def zhiheng_execute(
    runtime: GameRuntime,
    player: PlayerId,
    instance: int,
    offer: ActiveOffer,
) -> None:
    from .rules import draw_with_recycle

    del offer
    state = runtime.state
    target = state.players[player]
    if not target.alive or state.current_player != player or state.current_phase != PLAY_PHASE:
        msg = "制衡 can only be activated in the owner's play phase"
        raise FixtureRuleError(msg)
    if runtime.counter(player, instance, TURN_USED) != 0:
        msg = "制衡 has already been used this turn"
        raise FixtureRuleError(msg)
    hand = state.hand(player)
    if not hand:
        msg = "制衡 needs at least one card to discard"
        raise FixtureRuleError(msg)

    runtime.set_counter(player, instance, TURN_USED, 1)
    options = tuple(ChoiceOption(describe(state.cards[card]), card) for card in hand)
    chosen: tuple[CardId, ...] = await runtime.choose(
        player,
        Subset(
            "制衡：选择任意张牌弃置，然后摸等量的牌",
            Options("选择要弃置的牌", options),
            minimum=1,
            maximum=len(hand),
        ),
        reason="zhiheng_discard",
        source_skill=ZHIHENG,
    )
    if any(card not in hand for card in chosen):
        msg = "制衡 selected a card that is no longer in hand"
        raise FixtureRuleError(msg)
    await runtime.move_cards(
        chosen,
        ZoneRef(ZoneKind.DISCARD),
        reason="制衡：弃置牌",
        actor=player,
        source_skill=ZHIHENG,
        placement="append",
    )
    await draw_with_recycle(runtime, player, len(chosen), reason="制衡：摸牌")
    await runtime.dispatch(
        "skill_used",
        actor=player,
        targets=(player,),
        source_skill=ZHIHENG,
        summary="制衡：弃置并摸等量的牌",
        payload={
            "player": int(player),
            "skill": str(ZHIHENG),
            "instance": instance,
            "discarded": [int(card) for card in chosen],
            "drawn": len(chosen),
        },
    )


# -- 刚烈 -----------------------------------------------------------------


async def ganglie_after_damage(
    runtime: GameRuntime,
    event: GameEvent,
    player: PlayerId,
    instance: int | None,
) -> None:
    from .rules import deal_damage, perform_judgment

    del instance
    state = runtime.state
    if not state.players[player].alive:
        return
    if event.payload.get("target") != int(player):
        return
    amount = event.payload.get("amount", 0)
    if not isinstance(amount, int) or amount <= 0:
        return
    source_raw = event.payload.get("source")
    if not isinstance(source_raw, int):
        return
    source = PlayerId(source_raw)

    activate = await runtime.choose(
        player,
        Optional(
            "是否发动【刚烈】？",
            Options("进行判定", (ChoiceOption("发动【刚烈】", True),)),
        ),
        reason="ganglie_activate",
        source_skill=GANGLIE,
    )
    if activate is None:
        return
    judgment = await perform_judgment(runtime, player, reason="刚烈")
    if judgment.suit == "heart":
        return
    if not state.players[player].alive or not state.players[source].alive:
        return

    source_hand = state.hand(source)
    options: list[ChoiceOption[str]] = []
    if len(source_hand) >= 2:
        options.append(ChoiceOption("弃置两张手牌", "discard"))
    options.append(
        ChoiceOption(
            f"受到{runtime.player(player).name}造成的1点伤害",
            "damage",
        )
    )
    if len(options) == 1:
        choice = "damage"
    else:
        choice = await runtime.choose(
            source,
            Options("刚烈：伤害来源选择一项", tuple(options)),
            reason="ganglie_choice",
            source_skill=GANGLIE,
        )
    if choice == "discard":
        current_hand = state.hand(source)
        card_options = tuple(
            ChoiceOption(describe(state.cards[card]), card) for card in current_hand
        )
        discarded: tuple[CardId, ...] = await runtime.choose(
            source,
            Subset(
                "刚烈：伤害来源选择两张手牌弃置",
                Options("选择要弃置的两张手牌", card_options),
                minimum=2,
                maximum=2,
            ),
            reason="ganglie_discard",
            source_skill=GANGLIE,
        )
        if any(card not in current_hand for card in discarded):
            msg = "刚烈 selected a hand card that is no longer held"
            raise FixtureRuleError(msg)
        await runtime.move_cards(
            discarded,
            ZoneRef(ZoneKind.DISCARD),
            reason="刚烈：伤害来源弃置两张手牌",
            actor=source,
            source_skill=GANGLIE,
            placement="append",
        )
    elif choice == "damage":
        await deal_damage(runtime, player, source, 1, source_skill=GANGLIE)
    else:
        msg = f"unknown 刚烈 option {choice!r}"
        raise FixtureRuleError(msg)


# -- registry -------------------------------------------------------------


def fixture_skill_definitions() -> tuple[SkillDef, ...]:
    return (
        SkillDef(
            id=WUSHENG,
            display_name="武圣",
            view_as=wusheng_view,
        ),
        SkillDef(
            id=PAOXIAO,
            display_name="咆哮",
            modifiers=(
                ModifierSpec(
                    key=STRIKE_LIMIT_KEY,
                    layer=0,
                    priority=0,
                    op=ModifierOp.SET,
                    value=UNLIMITED_STRIKES,
                    reason="咆哮：使用【杀】无次数限制",
                ),
            ),
        ),
        SkillDef(
            id=ZHIHENG,
            display_name="制衡",
            active=ActiveSpec(enumerate=zhiheng_offers, execute=zhiheng_execute),
        ),
        SkillDef(
            id=GANGLIE,
            display_name="刚烈",
            triggers=(TriggerSpec("damage.after", 0, ganglie_after_damage),),
        ),
    )


def judgment_result(card: Any) -> Any:
    """Type-checking helper retained for callers that annotate judgments."""

    return card
