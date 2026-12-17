"""Identifiers for the runtime fixture.

Card names and general skills are real standard-edition content. The fixture
implements a deliberately small, explicitly non-official duel around four
single-skill generals so that runtime mechanics can be tested.
"""

from sgs.contracts.ids import SkillId

STRIKE = "杀"
EVADE = "闪"
MEND = "桃"
INSIGHT = "无中生有"
FIXTURE_CARDS = (STRIKE, EVADE, MEND, INSIGHT)
PLAYABLE_CARDS = (STRIKE, MEND, INSIGHT)

# Standard-edition general skills. IDs are stable machine names; display names
# are the real skill names.
WUSHENG = SkillId("standard.wusheng")  # 武圣 — 关羽
PAOXIAO = SkillId("standard.paoxiao")  # 咆哮 — 张飞
ZHIHENG = SkillId("standard.zhiheng")  # 制衡 — 孙权
GANGLIE = SkillId("standard.ganglie")  # 刚烈 — 夏侯惇

PHASES = ("prepare", "draw", "play", "discard", "end")
DRAW_PHASE = "draw"
PLAY_PHASE = "play"
DISCARD_PHASE = "discard"

STRIKE_COUNT = "strikes_used"
TURN_USED = "used_this_turn"
TURN_SCOPE_INSTANCE = 0

STRIKE_LIMIT_KEY = "strike_limit"
BASE_STRIKE_LIMIT = 1
UNLIMITED_STRIKES = 1_000_000_000
BASE_HAND_LIMIT_KEY = "hand_limit"

# Version tag for trace records. This is a fixture profile, not a claim that the
# complete standard + military rules environment has been implemented.
GAME_VERSION = "fixture-duel-standard-skills-v1"
