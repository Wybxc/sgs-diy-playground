"""夏侯惇：刚烈（受到伤害后的可选触发与嵌套领域操作）。"""

from __future__ import annotations

from sgs.contracts.choice import ChoiceOption, Optional, Options
from sgs.contracts.ids import SkillId
from sgs.rules.domain import Damage, DamageTiming, RuleViolation, SkillContext, Suit
from sgs.rules.sdk import General, trigger

GANGLIE = SkillId("standard.ganglie")


class XiahouDun(General):
    id = "standard.xia_hou_dun"
    name = "夏侯惇"
    faction = "魏"
    max_health = 4

    @trigger(GANGLIE, "刚烈", DamageTiming.AFTER)
    async def ganglie(self, ctx: SkillContext, event: Damage) -> None:
        player = ctx.owner
        if not ctx.is_alive(player) or event.target != player:
            return
        if event.source is None or event.amount <= 0:
            return
        source = event.source

        activate = await ctx.choose(
            player,
            Optional(
                "是否发动【刚烈】？",
                Options("进行判定", (ChoiceOption("发动【刚烈】", True),)),
            ),
            reason="ganglie_activate",
        )
        if activate is None:
            return
        judgment = await ctx.judge(player, reason="刚烈")
        if judgment.suit == Suit.HEART.value:
            return
        if not ctx.is_alive(player) or not ctx.is_alive(source):
            return

        source_hand = ctx.hand(source)
        options: list[ChoiceOption[str]] = []
        if len(source_hand) >= 2:
            options.append(ChoiceOption("弃置两张手牌", "discard"))
        options.append(
            ChoiceOption(
                f"受到{ctx.player_name(player)}造成的1点伤害",
                "damage",
            )
        )
        if len(options) == 1:
            choice = "damage"
        else:
            choice = await ctx.choose(
                source,
                Options("刚烈：伤害来源选择一项", tuple(options)),
                reason="ganglie_choice",
            )
        if choice == "discard":
            await ctx.discard_hand_cards(
                source,
                count=2,
                prompt="刚烈：伤害来源选择两张手牌弃置",
                options_prompt="选择要弃置的两张手牌",
                decision_reason="ganglie_discard",
                reason="刚烈：伤害来源弃置两张手牌",
                actor=source,
            )
        elif choice == "damage":
            await ctx.damage(player, source, 1)
        else:
            msg = f"unknown 刚烈 option {choice!r}"
            raise RuleViolation(msg)
