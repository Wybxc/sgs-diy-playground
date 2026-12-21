"""标准/標吕蒙：克己（出牌阶段未使用或打出杀时可跳过弃牌阶段）。"""

from __future__ import annotations

from typing import Any

from sgs.contracts.ids import SkillId
from sgs.rules.domain import PHASE_BEFORE_START, BoundPlayer
from sgs.rules.sdk import General, Skill

KE_JI = SkillId("standard.ke_ji")
_SLASH_FACES = ("杀", "火杀", "雷杀")


def _is_owner_discard_before_start(owner: BoundPlayer, event: Any) -> bool:
    payload = getattr(event, "payload", None)
    return bool(
        owner.alive
        and event.actor == owner.id
        and isinstance(payload, dict)
        and payload.get("player") == int(owner.id)
        and payload.get("phase") == "discard"
    )


def _can_activate_keji(owner: BoundPlayer, event: Any) -> bool:
    return bool(
        _is_owner_discard_before_start(owner, event)
        and not owner.used_or_played_in_phase(_SLASH_FACES, phase="play")
    )


class LvMeng(General):
    id = "standard.lv_meng"
    name = "吕蒙"
    faction = "吴"
    gender = "male"
    max_health = 4

    keji_skill = Skill("克己", id=KE_JI)

    @keji_skill.trigger(PHASE_BEFORE_START.where(_can_activate_keji))
    async def keji(self: BoundPlayer, event: Any) -> None:
        del event
        if not self.alive or self.used_or_played_in_phase(_SLASH_FACES, phase="play"):
            return
        if not await self.invoke(
            "是否发动【克己】跳过弃牌阶段？",
            accept_label="发动【克己】",
            decline_label="不发动",
            key="activate",
        ):
            return
        if not self.alive:
            return
        await self.skip_current_phase(message="克己：跳过弃牌阶段")
