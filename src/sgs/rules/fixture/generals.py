from __future__ import annotations

from sgs.rules.sdk.types import GeneralDef

from .constants import GANGLIE, PAOXIAO, WUSHENG, ZHIHENG

# Standard-edition generals and their real non-lord skills. 孙权's lord skill
# 救援 is not applicable in this non-identity fixture. Every skill listed here
# has an implementation in skills.py for the mechanisms the fixture supports.
GUAN_YU = GeneralDef("standard.guan_yu", "关羽", "蜀", 4, (WUSHENG,))
ZHANG_FEI = GeneralDef("standard.zhang_fei", "张飞", "蜀", 4, (PAOXIAO,))
SUN_QUAN = GeneralDef("standard.sun_quan", "孙权", "吴", 4, (ZHIHENG,))
XIA_HOU_DUN = GeneralDef("standard.xia_hou_dun", "夏侯惇", "魏", 4, (GANGLIE,))

FIXTURE_GENERALS: tuple[GeneralDef, ...] = (GUAN_YU, ZHANG_FEI, SUN_QUAN, XIA_HOU_DUN)
