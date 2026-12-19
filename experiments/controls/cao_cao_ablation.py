"""Development ablation control: same Cao Cao shell without 谋刺 behavior."""

from __future__ import annotations

from sgs.rules.sdk import ExtensionPackage, General


class CaoCaoAblation(General):
    id = "diy.user_design.cao_cao"
    name = "曹操"
    faction = "群"
    max_health = 3


SGS_EXTENSION = ExtensionPackage.from_generals(
    name="diy.user-design.cao-cao-ablation",
    version="ablation-no-skills",
    generals=(CaoCaoAblation,),
)

__all__ = ["SGS_EXTENSION", "CaoCaoAblation"]
