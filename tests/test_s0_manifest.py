from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

MANIFEST = (
    Path(__file__).parents[1]
    / "rulesets"
    / "standard-military"
    / "s0"
    / "manifest"
    / "cards.candidate.json"
)
SUITS = ("spade", "heart", "club", "diamond")
STANDARD_NAMES = {
    "杀": 30,
    "闪": 15,
    "桃": 8,
    "过河拆桥": 6,
    "顺手牵羊": 5,
    "无中生有": 4,
    "无懈可击": 4,
    "乐不思蜀": 3,
    "决斗": 3,
    "南蛮入侵": 3,
    "五谷丰登": 2,
    "闪电": 2,
    "八卦阵": 2,
    "诸葛连弩": 2,
    "借刀杀人": 2,
    "桃园结义": 1,
    "万箭齐发": 1,
    "麒麟弓": 1,
    "赤兔": 1,
    "爪黄飞电": 1,
    "雌雄双股剑": 1,
    "寒冰剑": 1,
    "青龙偃月刀": 1,
    "绝影": 1,
    "青釭剑": 1,
    "丈八蛇矛": 1,
    "大宛": 1,
    "贯石斧": 1,
    "方天画戟": 1,
    "紫骍": 1,
    "仁王盾": 1,
    "的卢": 1,
}
MILITARY_NAMES = {
    "闪": 9,
    "雷杀": 9,
    "铁索连环": 6,
    "火杀": 5,
    "酒": 5,
    "桃": 4,
    "无懈可击": 3,
    "火攻": 3,
    "藤甲": 2,
    "兵粮寸断": 2,
    "白银狮子": 1,
    "古锭刀": 1,
    "朱雀羽扇": 1,
    "骅骝": 1,
}


def load() -> dict[str, Any]:
    return json.loads(MANIFEST.read_text(encoding="utf-8"))


def test_candidate_manifest_is_explicitly_not_a_locked_rule_set() -> None:
    data = load()
    assert data["schema"] == "sgs.s0.card-manifest.candidate/1"
    assert data["status"] == "candidate-not-locked"
    assert len(data["sources"]) == 2
    assert all(source["accessed"] == "2026-12-17" for source in data["sources"])
    assert data["conventions"]["ex_cards_included_in_108"] is True


def test_standard_pack_has_108_cards_including_four_ex_cards() -> None:
    cards = [card for card in load()["cards"] if card["pack"] == "standard"]
    assert len(cards) == 108
    assert Counter(card["suit"] for card in cards) == {suit: 27 for suit in SUITS}
    assert sum(card["ex"] for card in cards) == 4
    assert Counter(card["name"] for card in cards) == STANDARD_NAMES
    assert {card["id"] for card in cards if card["ex"]} == {
        "std-025",
        "std-032",
        "std-079",
        "std-086",
    }
    for suit in SUITS:
        for rank in range(1, 14):
            face = [card for card in cards if card["suit"] == suit and card["rank"] == rank]
            assert len([card for card in face if not card["ex"]]) == 2
            assert len([card for card in face if card["ex"]]) in (0, 1)


def test_military_pack_has_exactly_one_card_for_each_suit_and_rank() -> None:
    cards = [card for card in load()["cards"] if card["pack"] == "military"]
    assert len(cards) == 52
    assert Counter((card["suit"], card["rank"]) for card in cards) == Counter(
        (suit, rank) for suit in SUITS for rank in range(1, 14)
    )
    assert Counter(card["name"] for card in cards) == MILITARY_NAMES
    assert all(card["ex"] is False for card in cards)


def test_physical_ids_are_unique_and_ranks_are_numeric_not_strings() -> None:
    cards = load()["cards"]
    assert len(cards) == 160
    assert len({card["id"] for card in cards}) == 160
    assert all(type(card["rank"]) is int and 1 <= card["rank"] <= 13 for card in cards)
    assert all(
        card["suit"] in SUITS and type(card["name"]) is str and card["name"] for card in cards
    )


def test_manifest_does_not_mix_military_cards_into_standard_108() -> None:
    cards = load()["cards"]
    standard_names = {card["name"] for card in cards if card["pack"] == "standard"}
    military_only = {
        "火杀",
        "雷杀",
        "酒",
        "火攻",
        "铁索连环",
        "兵粮寸断",
        "白银狮子",
        "古锭刀",
        "朱雀羽扇",
        "藤甲",
        "骅骝",
    }
    assert standard_names.isdisjoint(military_only)


def test_candidate_general_roster_has_25_real_standard_generals_but_is_not_reference_pool() -> None:
    path = MANIFEST.with_name("generals.candidate.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["schema"] == "sgs.s0.general-roster.candidate/1"
    assert data["status"] == "candidate-not-locked"
    generals = data["generals"]
    assert len(generals) == 25
    assert len({general["id"] for general in generals}) == 25
    assert len({general["name"] for general in generals}) == 25
    assert Counter(general["faction"] for general in generals) == {
        "wei": 7,
        "shu": 7,
        "wu": 8,
        "qun": 3,
    }
    assert sum(len(general["skills"]) for general in generals) == 40
    assert all(
        type(general["max_health"]) is int and general["max_health"] in (3, 4)
        for general in generals
    )
    by_name = {general["name"]: general for general in generals}
    assert by_name["关羽"] == {
        "id": "std-general-09",
        "name": "关羽",
        "faction": "shu",
        "max_health": 4,
        "skills": ["武圣"],
    }
    assert by_name["孙权"]["skills"] == ["制衡", "救援"]
