"""夏侯惇：刚烈（受到伤害后的可选触发与嵌套领域操作）。

「每当你受到伤害后」的资格由 ``DAMAGE_AFTER.where(...)`` 在机会记录前按
实际拥有者判定：只有仍存活且成为伤害目标的夏侯惇获得机会，无来源或零伤害
不触发。进入机会后，整段结算使用绑定当前技能发动的角色代理：作者以
``self`` 和 ``source`` 表达谁行动，以 ``self.invoke`` 明确询问是否发动：
接受才在本次已进入的 Invocation 上记录 ``committed``，拒绝记录
``declined``，随后仅已发动时判定并让伤害来源择优。普通 ``confirm`` 与正常
返回仍不代表提交；声明 `limit=OncePerTurn()` 时只有显式接受才扣该框架计数
（本夹具刚烈未声明），提交不证明收益。
"""

from __future__ import annotations

from sgs.contracts.ids import SkillId
from sgs.rules.domain import DAMAGE_AFTER, BoundPlayer, Damage, Suit, option
from sgs.rules.sdk import General, Skill

GANGLIE = SkillId("standard.ganglie")

# Eligibility, not handler control flow: no opportunity is recorded for other
# players, zero damage, or a dead owner. A source-less damage event still opens
# the optional judgment; after a non-heart result the missing source choice is
# locally unexecutable and is skipped (sn=112 topic 2 step-wise execution).
GANG_LIE_TRIGGER = DAMAGE_AFTER.where(
    lambda self, event: bool(self.alive and event.target == self.id and event.amount > 0)
)


class XiahouDun(General):
    id = "standard.xia_hou_dun"
    name = "夏侯惇"
    faction = "魏"
    gender = "male"
    max_health = 4

    ganglie_skill = Skill("刚烈", id=GANGLIE)

    @ganglie_skill.trigger(GANG_LIE_TRIGGER)
    async def ganglie(self: BoundPlayer, event: Damage) -> None:
        # Qualification held when the window opened. An earlier listener in
        # the same window could still have killed the owner before our turn.
        if not self.alive:
            return

        activate = await self.invoke(
            "是否发动【刚烈】？",
            accept_label="发动【刚烈】",
            decline_label="不发动",
            key="activate",
        )
        if not activate:
            return
        judgment = await self.judge(reason="刚烈")
        if judgment.suit == Suit.HEART.value:
            return
        if not self.alive or event.source is None:
            return
        source = self.player(event.source)
        if not source.alive:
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
