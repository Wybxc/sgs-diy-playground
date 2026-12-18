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
                op=ModifierOp.ADD,
                value=1,
                reason="无双：使用【杀】的目标需连续使用两张【闪】",
            ),
            ModifierSpec(
                key="duel_slash_count",
                layer=0,
                priority=0,
                op=ModifierOp.ADD,
                value=1,
                reason="无双：决斗对手每次需连续打出两张【杀】",
            ),
        )
