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


def test_candidate_general_roster_covers_25_standard_reference_generals() -> None:
    path = MANIFEST.with_name("generals.candidate.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["schema"] == "sgs.s0.general-roster.candidate/1"
    assert data["status"] == "candidate-not-locked"
    [scope_decision] = data["scope_decisions"]
    assert scope_decision["id"] == "scope:general:reference-pool-lord-applicability"
    assert scope_decision["decision"] == "resolved-by-existing-obligations"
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
    [ex_decision] = target["scope_decisions"]
    assert ex_decision["id"] == "scope:card:ex-entry-rules"
    assert ex_decision["decision"] == "included-in-identity-deck"
    ex_cards = [card for card in cards if card.get("ex")]
    assert {card["id"] for card in ex_cards} == set(ex_decision["cards"])
    assert {card["id"] for card in ex_cards if card["pack"] == "standard"} == {
        "std-025",
        "std-032",
        "std-079",
        "std-086",
    }
    assert {card["name"] for card in ex_cards} == {
        "闪电",
        "寒冰剑",
        "无懈可击",
        "仁王盾",
    }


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


def test_target_equipment_static_profiles_cover_twenty_three_distinct_equip_names_only() -> None:
    doc = json.loads(
        (MANIFEST.with_name("equipment-profiles.target.json")).read_text(encoding="utf-8")
    )
    assert (
        doc["status"] == "static-profiles-only-effects-pending"
        and doc["baseline"] == "bahamut-2018.3-16"
    )
    rows = {row["name"]: row for row in doc["entries"]}
    assert len(rows) == 23 and len(rows) == len(doc["entries"])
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
    assert rows["木牛流马"]["kind"] == "treasure"
    assert set(rows["木牛流马"]) == {"name", "kind", "labels_note"}
    assert all(row.get("effect") is None for row in rows.values())
    assert all(
        row.get("attack_range") is None for name, row in rows.items() if row["kind"] != "weapon"
    )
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


def test_mount_normalization_matches_static_directions_and_keeps_distance_runtime_pending() -> None:
    doc = json.loads((MANIFEST.with_name("mount-effects.target.json")).read_text(encoding="utf-8"))
    profiles = json.loads(
        (MANIFEST.with_name("equipment-profiles.target.json")).read_text(encoding="utf-8")
    )
    assert (
        doc["schema"] == "sgs.s0.target-card-effects/1"
        and doc["status"] == "normalized-pending-cross-review"
        and doc["baseline"] == "bahamut-2018.3-16"
    )
    assert [source["article"].rsplit("sn=", 1)[1] for source in doc["sources"]] == [
        "123",
        "110",
        "129",
    ]
    rows = {row["name"]: row for row in doc["entries"]}
    static_mounts = {
        row["name"]: row
        for row in profiles["entries"]
        if row["kind"] in {"offensive_mount", "defensive_mount"}
    }
    assert list(rows) == ["赤兔", "大宛", "紫骍", "的卢", "绝影", "爪黄飞电", "骅骝"]
    assert set(rows) == set(static_mounts) and "惊帆" not in rows
    for name, row in rows.items():
        profile = static_mounts[name]
        assert row["kind"] == profile["kind"]
        assert row["skill_kind"] == "continuous_distance_modifier" and row["operation"] == "add"
        if row["kind"] == "offensive_mount":
            assert profile["distance_from_owner_to_others"] == "-1"
            assert row["distance_delta"] == -1
            assert row["direction"] == "owner_to_other_characters"
            assert row["evidence"]["sn129_annotation"] == "-1"
        else:
            assert profile["distance_from_others_to_owner"] == "+1"
            assert row["distance_delta"] == 1
            assert row["direction"] == "other_characters_to_owner"
            assert row["evidence"]["sn129_annotation"] == "+1"
        assert row["effect"] == {
            "kind": "modify_distance",
            "relative_to": "the_equipped_owners_direction",
            "delta": row["distance_delta"],
        }
    assert "only 紫騂 is target" in rows["紫骍"]["evidence"]["sn123"]
    assert "only 爪黃飛電 is target" in rows["爪黄飞电"]["evidence"]["sn123"]
    assert "驊騮 is the military target" in rows["骅骝"]["evidence"]["sn123"]
    assert any("seat-distance calculation" in note for note in doc["pending"])
    assert any("驚帆" in note for note in doc["pending"])


def test_wooden_ox_normalization_separates_storage_permission_and_loss() -> None:
    doc = json.loads(
        (MANIFEST.with_name("treasure-effects.target.json")).read_text(encoding="utf-8")
    )
    assert (
        doc["schema"] == "sgs.s0.target-card-effects/1"
        and doc["status"] == "reconciled-historical-target"
        and doc["baseline"] == "bahamut-2018.3-16"
    )
    assert len(doc["entries"]) == 1
    entry = doc["entries"][0]
    assert entry["name"] == "木牛流马" and entry["kind"] == "treasure"
    assert entry["printed_labels"] == ["界限突破", "国-势备"]
    assert entry["applicability"].startswith("included_once_as_diamond_5_in_sn129")
    assert entry["skill_kind"] == "mixed_active_permission_and_delayed_effect"
    abilities = {ability["id"]: ability for ability in entry["abilities"]}
    assert list(abilities) == [1, 2, 3]
    active = abilities[1]
    assert active["kind"] == "active" and active["frequency"] == "once_per_play_phase"
    assert [step["optional"] for step in active["steps"]] == [True, True]
    assert "warehouse" in active["steps"][0]["to"] and active["visibility"] == {
        "辎": "only_current_equipped_holder"
    }
    permission = abilities[2]
    assert permission["kind"] == "continuous_permission"
    assert permission["permissions"][0]["effect"] == "may_use_or_play_as_hand_cards"
    assert permission["permissions"][1]["effect"] == (
        "may_operate_this_equipped_wooden_ox_while_using_this_skill"
    )
    delayed = abilities[3]
    assert delayed["kind"] == "persistent_delayed_effect"
    assert delayed["before_loss"]["conditions"] == [
        "not_lost_because_of_exchange",
        "destination_zone_is_not_another_players_equipment_zone",
    ]
    assert delayed["before_loss"]["effect"] == {"grant_to_owner": {"marker": "覆", "count": 1}}
    assert (
        "discard_pile"
        in delayed["after_loss"]["effect"]["move_remaining_contents_of_departed_card_to"]
    )
    assert "death process" in delayed["death_note"]
    assert active["scope"] == "per_equipment_entry_and_concrete_phase"
    assert active["steps"][0]["ownership"] == "actual_hand_only"
    assert active["steps"][1]["requires"] == [
        "first_step_committed",
        "same_equipment_entry_still_present",
        "other_living_actor_with_empty_treasure_slot",
    ]
    assert permission["access"] == {
        "zones": ["warehouse"],
        "extend": ["physical_use", "physical_play", "fixed_size_use_or_play_materials"],
        "exclude": ["all_hand", "recast", "discard_cost", "ownership", "hand_count"],
        "temporary_absence": "no_holder_no_access",
    }
    assert delayed["preserve_storage"] == ["direct_equipment_transfer", "exchange_via_processing"]
    assert (
        delayed["marker"]
        == "gain_once_per_qualifying_loss_keep_until_explicit_removal_or_departure"
    )
    assert doc["audit"] == "obligation-audit.json#card-rule:木牛流马"
