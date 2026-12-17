"""夏侯惇：刚烈（受到伤害后的可选触发与嵌套结算）。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from sgs.contracts.choice import ChoiceOption, Optional, Options, Subset
from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.fixture.cards import describe
from sgs.rules.fixture.constants import GANGLIE
from sgs.rules.fixture.errors import FixtureRuleError
from sgs.rules.fixture.rules import deal_damage, perform_judgment
from sgs.rules.sdk import General, trigger

if TYPE_CHECKING:
    from sgs.engine.events import GameEvent
    from sgs.engine.runtime import GameRuntime


class XiahouDun(General):
    id = "standard.xia_hou_dun"
    name = "夏侯惇"
    faction = "魏"
    max_health = 4

    @trigger(GANGLIE, "刚烈", "damage.after")
    async def ganglie(
        self,
        runtime: GameRuntime,
        event: GameEvent,
        player: PlayerId,
        instance: int | None,
    ) -> None:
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
