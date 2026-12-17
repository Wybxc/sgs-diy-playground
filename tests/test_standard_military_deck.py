from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

import pytest

from sgs.rules.standard_military import BASELINE, build_target_deck, target_deck_counts
from sgs.rules.standard_military import __file__ as module_file


def test_target_deck_builder_instantiates_exactly_161_distinct_physical_values() -> None:
    cards = build_target_deck()
    assert len(cards) == 161 and len(set(cards)) == 161
    assert {card.id for card in cards} == set(range(1, 162))
    assert {card.suit for card in cards} == {"spade", "heart", "club", "diamond"}
    counts = target_deck_counts(cards)
    assert counts["by_suit"] == {"club": 40, "diamond": 41, "heart": 40, "spade": 40}
    names = Counter(card.name for card in cards)
    assert names["杀"] + names["火杀"] + names["雷杀"] == 44
    assert names["闪"] == 24 and names["桃"] == 12 and names["酒"] == 5 and names["木牛流马"] == 1
    assert BASELINE == "bahamut-2018.3-16"


def test_target_deck_builder_rejects_wrong_baseline_and_keeps_effects_out_of_scope(
    tmp_path: Path,
) -> None:
    source = (
        Path(module_file).resolve().parents[4]
        / "rulesets/standard-military/s0/manifest/cards.target.json"
    )
    original = json.loads(source.read_text(encoding="utf-8"))
    assert original["status"] == "structure-locked-effects-pending"
    wrong = tmp_path / "wrong.json"
    wrong.write_text(json.dumps({**original, "baseline": "modern-unfrozen"}), encoding="utf-8")
    with pytest.raises(ValueError, match="selected structure-only baseline"):
        build_target_deck(wrong)
    duplicate = {
        **original,
        "cards": [
            {**original["cards"][0], "id": original["cards"][1]["id"]},
            *original["cards"][1:],
        ],
    }
    dup_path = tmp_path / "duplicate.json"
    dup_path.write_text(json.dumps(duplicate), encoding="utf-8")
    with pytest.raises(ValueError, match="161 distinct non-null"):
        build_target_deck(dup_path)
    wrong_suit = {
        **original,
        "cards": [{**original["cards"][0], "suit": "club"}, *original["cards"][1:]],
    }
    suit_path = tmp_path / "wrong-suit.json"
    suit_path.write_text(json.dumps(wrong_suit), encoding="utf-8")
    with pytest.raises(ValueError, match="suit counts"):
        build_target_deck(suit_path)
    for bad_id in (None, "", " std-001", ["std-001"]):
        malformed_id = {
            **original,
            "cards": [{**original["cards"][0], "id": bad_id}, *original["cards"][1:]],
        }
        id_path = tmp_path / "malformed-id.json"
        id_path.write_text(json.dumps(malformed_id), encoding="utf-8")
        with pytest.raises(ValueError, match="distinct non-null string ids"):
            build_target_deck(id_path)
