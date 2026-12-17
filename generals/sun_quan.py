"""孙权：制衡（出牌阶段限一次的主动技；君主技救援不在双人夹具内）。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sgs.contracts.choice import ChoiceOption, Options, Subset
from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.fixture.cards import describe
from sgs.rules.fixture.constants import PLAY_PHASE, TURN_USED, ZHIHENG
from sgs.rules.fixture.errors import FixtureRuleError
from sgs.rules.fixture.rules import draw_with_recycle
from sgs.rules.sdk import (
    ActiveOffer,
    General,
    active_execute,
    active_offers,
)

if TYPE_CHECKING:
    from sgs.engine.runtime import GameRuntime


class SunQuan(General):
    id = "standard.sun_quan"
    name = "孙权"
    faction = "吴"
    max_health = 4

    @active_offers(ZHIHENG, "制衡")
    def zhiheng_offers(
        self, runtime: GameRuntime, player: PlayerId, instance: int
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

    @active_execute(ZHIHENG, "制衡")
    async def zhiheng_execute(
        self,
        runtime: GameRuntime,
        player: PlayerId,
        instance: int,
        offer: ActiveOffer,
    ) -> None:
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
