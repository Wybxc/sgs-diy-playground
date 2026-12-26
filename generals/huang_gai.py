"""黄盖：苦肉（出牌阶段可重复使用；失去体力不是受到伤害）。"""

from __future__ import annotations

from sgs.contracts.ids import SkillId
from sgs.rules.sdk import General, Skill, draw, lose_health

KUROU = SkillId("standard.kurou")


class HuangGai(General):
    id = "standard.huang_gai"
    name = "黄盖"
    faction = "吴"
    gender = "male"
    max_health = 4

    kurou_skill = Skill("苦肉", id=KUROU)

    kurou = kurou_skill.active_sequence(
        lose_health(1),
        draw(2),
        key="kurou",
        when=lambda owner: owner.is_play_phase(),
    )
