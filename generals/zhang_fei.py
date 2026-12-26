"""张飞：咆哮（锁定技修正）。"""

from __future__ import annotations

from sgs.contracts.ids import SkillId
from sgs.rules.sdk import General, ModifierOp, ModifierSpec, Skill, SkillTag

PAOXIAO = SkillId("standard.paoxiao")
STRIKE_LIMIT_KEY = "strike_limit"
# Legacy integer projection for fixture consumers. Production uses the operation category.
UNLIMITED_STRIKES = 1_000_000_000


class ZhangFei(General):
    id = "standard.zhang_fei"
    name = "张飞"
    faction = "蜀"
    gender = "male"
    max_health = 4

    paoxiao_skill = Skill("咆哮", id=PAOXIAO, tags=(SkillTag.LOCKED,))

    @paoxiao_skill.modifier()
    def paoxiao() -> ModifierSpec:
        return ModifierSpec(
            key=STRIKE_LIMIT_KEY,
            layer=0,
            priority=0,
            op=ModifierOp.UNLIMITED,
            value=UNLIMITED_STRIKES,
            reason="咆哮：使用【杀】无次数限制",
        )
