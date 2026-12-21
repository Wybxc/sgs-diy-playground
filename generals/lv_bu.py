"""吕布：无双（锁定技修正）。"""

from __future__ import annotations

from sgs.contracts.ids import SkillId
from sgs.rules.sdk import General, ModifierOp, ModifierSpec, Skill, SkillTag

WUSHUANG = SkillId("standard.wushuang")


class LvBu(General):
    id = "standard.lv_bu"
    name = "吕布"
    faction = "群"
    gender = "male"
    max_health = 4

    wushuang_skill = Skill("无双", id=WUSHUANG, tags=(SkillTag.LOCKED,))

    @wushuang_skill.modifier()
    def wushuang() -> tuple[ModifierSpec, ...]:
        return (
            ModifierSpec(
                key="slash_evade_count",
                layer=0,
                priority=0,
                op=ModifierOp.SET,
                value=2,
                reason="无双：将抵消【杀】的方式改为依次使用两张【闪】",
            ),
            ModifierSpec(
                key="duel_slash_count",
                layer=0,
                priority=0,
                op=ModifierOp.SET,
                value=2,
                reason="无双：将【决斗】循环改为固定两张【杀】交换序列",
            ),
        )
