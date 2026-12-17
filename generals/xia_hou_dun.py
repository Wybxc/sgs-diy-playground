"""夏侯惇：刚烈（受到伤害后的可选触发与嵌套领域操作）。

第二段结算使用绑定当前技能发动的角色代理：作者以 ``self`` 和 ``source``
表达谁行动，玩家提示、可选结算日志与局部稳定 key 分开书写。第一段是否
发动仍通过显式可选询问；发动提交状态机尚未实现，不把处理器进入当提交。
"""

from __future__ import annotations

from sgs.contracts.choice import ChoiceOption, Optional, Options
from sgs.contracts.ids import SkillId
from sgs.rules.domain import BoundPlayer, Damage, DamageTiming, SkillContext, Suit, option
from sgs.rules.sdk import General, trigger

GANGLIE = SkillId("standard.ganglie")


class XiahouDun(General):
    id = "standard.xia_hou_dun"
    name = "夏侯惇"
    faction = "魏"
    max_health = 4

    @trigger(GANGLIE, "刚烈", DamageTiming.AFTER)
    async def ganglie(self: BoundPlayer, ctx: SkillContext, event: Damage) -> None:
        if not self.alive or event.target != self.id:
            return
        if event.source is None or event.amount <= 0:
            return
        source = self.player(event.source)

        activate = await ctx.choose(
            self.id,
            Optional(
                "是否发动【刚烈】？",
                Options("进行判定", (ChoiceOption("发动【刚烈】", True),)),
            ),
            reason="ganglie_activate",
        )
        if activate is None:
            return
        judgment = await ctx.judge(self.id, reason="刚烈")
        if judgment.suit == Suit.HEART.value:
            return
        if not self.alive or not source.alive:
            return

        await source.choose_one(
            "刚烈：伤害来源选择一项",
            option(
                "弃置两张手牌",
                source.discard_hand(
                    2,
                    prompt="请选择要弃置的两张手牌",
                    message="刚烈：伤害来源弃置两张手牌",
                ),
            ),
            option(
                f"受到{self.name}造成的1点伤害",
                self.damage(source, 1),
            ),
            auto_single=True,
        )
