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


def test_historical_target_structure_is_modern_candidate_plus_diamond_five_muniu() -> None:
    candidate = load()["cards"]
    target = json.loads((MANIFEST.with_name("cards.target.json")).read_text(encoding="utf-8"))
    assert target["schema"] == "sgs.s0.target-card-manifest/1"
    assert target["status"] == "structure-locked-effects-pending"
    assert target["baseline"] == "bahamut-2018.3-16"
    cards = target["cards"]
    assert len(cards) == 161 and len({card["id"] for card in cards}) == 161
    assert Counter((card["suit"], card["rank"], card["name"]) for card in cards) == Counter(
        (card["suit"], card["rank"], card["name"]) for card in candidate
    ) + Counter({("diamond", 5, "木牛流马"): 1})
    assert Counter(card["suit"] for card in cards) == {
        "spade": 40,
        "heart": 40,
        "club": 40,
        "diamond": 41,
    }
    assert target["counts"]["by_kind"] == {"basic": 85, "trick": 50, "equipment": 26}
    names = Counter(card["name"] for card in cards)
    assert names["杀"] + names["火杀"] + names["雷杀"] == 44
    assert names["闪"] == 24 and names["桃"] == 12 and names["酒"] == 5
    assert names["木牛流马"] == 1 and cards[-1]["id"] == "hist-i001"
    assert cards[-1]["suit"] == "diamond" and cards[-1]["rank"] == 5


def test_basic_effect_normalization_records_three_slash_natures_and_explicit_methods() -> None:
    target = json.loads(
        (MANIFEST.with_name("basic-effects.target.json")).read_text(encoding="utf-8")
    )
    assert target["schema"] == "sgs.s0.target-card-effects/1"
    assert target["status"] == "normalized-pending-cross-review"
    assert target["baseline"] == "bahamut-2018.3-16" and len(target["sources"]) == 1
    entries = {entry["name"]: entry for entry in target["entries"]}
    assert list(entries) == ["杀", "火杀", "雷杀", "闪", "桃", "酒"]
    for name, nature in (("杀", "normal"), ("火杀", "fire"), ("雷杀", "thunder")):
        entry = entries[name]
        assert entry["face_name"] == "杀" and len(entry["use"]) == 1
        use = entry["use"][0]
        assert use["frequency"] == "once_per_play_phase"
        assert use["effect"] == {"kind": "damage", "amount": 1, "nature": nature, "source": "user"}
        assert "target_with_physical" in use and "target_without_physical" in use
    assert entries["闪"]["use"][0]["effect"] == {"kind": "cancel", "object": "that_slash"}
    assert [method["timing"] for method in entries["桃"]["methods"]] == [
        "play_phase",
        "while_any_character_is_dying",
    ]
    assert all(
        method["effect"] == {"kind": "recover_health", "amount": 1}
        for method in entries["桃"]["methods"]
    )
    wine = entries["酒"]
    assert [method["id"] for method in wine["methods"]] == [1, 2]
    assert wine["methods"][0]["effect"] == {
        "kind": "augment_next_slash",
        "amount": 1,
        "part": "base_damage",
        "duration": "this_turn",
    }
    assert wine["methods"][1]["effect"] == {"kind": "recover_health", "amount": 1}
    assert "face_name" not in wine


def test_trick_normalization_covers_target_ordinary_and_delayed_names_without_other_modes() -> None:
    doc = json.loads((MANIFEST.with_name("trick-effects.target.json")).read_text(encoding="utf-8"))
    assert (
        doc["schema"] == "sgs.s0.target-card-effects/1"
        and doc["status"] == "normalized-pending-cross-review"
    )
    assert doc["baseline"] == "bahamut-2018.3-16" and doc["sources"][0]["article"].endswith(
        "sn=122"
    )
    entries = {entry["name"]: entry for entry in doc["entries"]}
    assert len(entries) == 15 and list(entries) == [
        "过河拆桥",
        "顺手牵羊",
        "决斗",
        "借刀杀人",
        "无中生有",
        "无懈可击",
        "万箭齐发",
        "南蛮入侵",
        "桃园结义",
        "五谷丰登",
        "闪电",
        "乐不思蜀",
        "铁索连环",
        "火攻",
        "兵粮寸断",
    ]
    assert {name for name, entry in entries.items() if entry["kind"] == "delayed_trick"} == {
        "闪电",
        "乐不思蜀",
        "兵粮寸断",
    }
    assert entries["无中生有"]["effect"] == {
        "kind": "draw",
        "count": 2,
        "to": "user",
    }
    assert entries["火攻"]["effect"]["steps"][1]["optional_user_cost"].startswith("discard")
    assert entries["闪电"]["effect"]["source"] is None and entries["闪电"]["effect"]["damage"] == 3
    assert {"闪电", "借刀杀人", "五谷丰登", "无懈可击"} <= {
        name for name, entry in entries.items() if entry.get("pending")
    }
    card_names = {card["name"] for card in load()["cards"]}
    assert set(entries) <= card_names


def test_target_equipment_static_profiles_cover_twenty_two_distinct_equip_names_only() -> None:
    doc = json.loads(
        (MANIFEST.with_name("equipment-profiles.target.json")).read_text(encoding="utf-8")
    )
    assert (
        doc["status"] == "static-profiles-only-effects-pending"
        and doc["baseline"] == "bahamut-2018.3-16"
    )
    rows = {row["name"]: row for row in doc["entries"]}
    assert len(rows) == 22 and len(rows) == len(doc["entries"])
    weapons = {name: row["attack_range"] for name, row in rows.items() if row["kind"] == "weapon"}
    assert weapons == {
        "诸葛连弩": 1,
        "雌雄双股剑": 2,
        "寒冰剑": 2,
        "青釭剑": 2,
        "青龙偃月刀": 3,
        "丈八蛇矛": 3,
        "贯石斧": 3,
        "方天画戟": 4,
        "麒麟弓": 5,
        "古锭刀": 2,
        "朱雀羽扇": 4,
    }
    assert {name for name, row in rows.items() if row["kind"] == "armor"} == {
        "八卦阵",
        "仁王盾",
        "藤甲",
        "白银狮子",
    }
    assert {name for name, row in rows.items() if row["kind"] == "offensive_mount"} == {
        "赤兔",
        "大宛",
        "紫骍",
    }
    assert {name for name, row in rows.items() if row["kind"] == "defensive_mount"} == {
        "的卢",
        "绝影",
        "爪黄飞电",
        "骅骝",
    }
    assert all(row.get("effect") is None for row in rows.values())
    # Static profiles do not claim any effects or formal coverage.
    target_names = {
        card["name"]
        for card in json.loads(
            (MANIFEST.with_name("cards.target.json")).read_text(encoding="utf-8")
        )["cards"]
    }
    assert set(rows) < target_names


def test_armor_effect_normalization_covers_four_target_armors_and_keeps_timing_unfrozen() -> None:
    doc = json.loads((MANIFEST.with_name("armor-effects.target.json")).read_text(encoding="utf-8"))
    assert (
        doc["status"] == "normalized-pending-cross-review"
        and doc["baseline"] == "bahamut-2018.3-16"
    )
    rows = {row["name"]: row for row in doc["entries"]}
    assert list(rows) == ["八卦阵", "仁王盾", "藤甲", "白银狮子"]
    bagua = rows["八卦阵"]
    assert (
        bagua["skill_kind"] == "optional_trigger"
        and bagua["effect"][1]["condition"] == "judgment_result_red"
    )
    assert "dodge" in bagua["effect"][1]["result"]
    renwang = rows["仁王盾"]
    assert (
        renwang["skill_kind"] == "locked"
        and renwang["effect"]["card"] == "杀"
        and renwang["effect"]["color"] == "black"
    )
    vine = rows["藤甲"]
    assert vine["skill_kind"] == "locked" and len(vine["effects"]) == 2
    assert set(vine["effects"][0]["effect"]["cards"]) == {"南蛮入侵", "万箭齐发", "normal杀"}
    assert vine["effects"][1]["effect"] == {"kind": "modify_damage", "amount_delta": 1}
    lion = rows["白银狮子"]
    assert [
        item["effect"]["kind"] if "effect" in item else item["operation"]
        for item in lion["effects"]
    ] == ["set_damage", "gain_one_qi_marker", "recover_health"]
    assert any("时机" in note or "时序" in note for note in doc["unresolved"])
    assert doc["sources"][0]["article"].endswith("sn=123")


def test_weapon_normalization_covers_all_eleven_profiles_and_marks_optional_or_locked() -> None:
    doc = json.loads((MANIFEST.with_name("weapon-effects.target.json")).read_text(encoding="utf-8"))
    profiles = json.loads(
        (MANIFEST.with_name("equipment-profiles.target.json")).read_text(encoding="utf-8")
    )
    expected = {
        row["name"]: row["attack_range"] for row in profiles["entries"] if row["kind"] == "weapon"
    }
    rows = {row["name"]: row for row in doc["entries"]}
    assert (
        doc["status"] == "normalized-pending-cross-review"
        and doc["baseline"] == "bahamut-2018.3-16"
    )
    assert {name: row["attack_range"] for name, row in rows.items()} == expected and len(rows) == 11
    assert {name for name, row in rows.items() if row["locked"]} == {
        "诸葛连弩",
        "青釭剑",
        "方天画戟",
        "古锭刀",
    }
    assert rows["古锭刀"]["effect"] == {"damage_delta": 1}
    assert rows["朱雀羽扇"]["effect"] == {"change_slash_nature_to": "fire"}
    assert rows["麒麟弓"]["effect"] == {"discard": "one_mount_card_from_target_equipment_zone"}
    assert rows["丈八蛇矛"]["effect"]["substitute_physical_material_selector"] == "two_hand_cards"
    assert rows["雌雄双股剑"]["effect"]["target_chooses"] == [
        {"discard": "one_hand_card"},
        {"owner_draws": 1},
    ]
    assert rows["方天画戟"]["effect"]["amount"] == 2
    assert "pending" in rows["贯石斧"] and "pending" in rows["青釭剑"]
