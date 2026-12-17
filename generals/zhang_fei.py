"""张飞：咆哮（锁定技修正）。"""

from __future__ import annotations

from sgs.contracts.ids import SkillId
from sgs.rules.sdk import General, ModifierOp, ModifierSpec, modifier

PAOXIAO = SkillId("standard.paoxiao")
STRIKE_LIMIT_KEY = "strike_limit"
UNLIMITED_STRIKES = 1_000_000_000


class ZhangFei(General):
    id = "standard.zhang_fei"
    name = "张飞"
    faction = "蜀"
    max_health = 4

    @modifier(PAOXIAO, "咆哮")
    def paoxiao(self) -> ModifierSpec:
        return ModifierSpec(
            key=STRIKE_LIMIT_KEY,
            layer=0,
            priority=0,
            op=ModifierOp.SET,
            value=UNLIMITED_STRIKES,
            reason="咆哮：使用【杀】无次数限制",
        )
