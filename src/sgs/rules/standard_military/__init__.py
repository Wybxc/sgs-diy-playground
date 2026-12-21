"""Target ruleset foundations for the selected Bahamut 2018.3-16 baseline.

This module itself provides the physical target-deck bootstrap. Adjacent
modules hold candidate rule queries and narrow production basic-card, dying
and trick slices; none freezes S0, runs an admitted game, or counts as formal
coverage.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Mapping
from pathlib import Path
from types import MappingProxyType
from typing import Any, cast

from sgs.contracts.cards import CardKind
from sgs.contracts.ids import CardId
from sgs.engine.state import Card, Suit

BASELINE = "bahamut-2018.3-16"
SUITS: tuple[Suit, ...] = ("spade", "heart", "club", "diamond")
TARGET_MANIFEST = (
    Path(__file__).resolve().parents[4]
    / "rulesets"
    / "standard-military"
    / "s0"
    / "manifest"
    / "cards.target.json"
)

TARGET_CARD_KINDS: Mapping[str, CardKind] = MappingProxyType(
    {
        "杀": CardKind.BASIC,
        "火杀": CardKind.BASIC,
        "雷杀": CardKind.BASIC,
        "闪": CardKind.BASIC,
        "桃": CardKind.BASIC,
        "酒": CardKind.BASIC,
        "无懈可击": CardKind.TRICK,
        "过河拆桥": CardKind.TRICK,
        "铁索连环": CardKind.TRICK,
        "顺手牵羊": CardKind.TRICK,
        "无中生有": CardKind.TRICK,
        "乐不思蜀": CardKind.TRICK,
        "决斗": CardKind.TRICK,
        "南蛮入侵": CardKind.TRICK,
        "火攻": CardKind.TRICK,
        "五谷丰登": CardKind.TRICK,
        "借刀杀人": CardKind.TRICK,
        "兵粮寸断": CardKind.TRICK,
        "闪电": CardKind.TRICK,
        "万箭齐发": CardKind.TRICK,
        "桃园结义": CardKind.TRICK,
        "八卦阵": CardKind.EQUIPMENT,
        "仁王盾": CardKind.EQUIPMENT,
        "藤甲": CardKind.EQUIPMENT,
        "白银狮子": CardKind.EQUIPMENT,
        "古锭刀": CardKind.EQUIPMENT,
        "诸葛连弩": CardKind.EQUIPMENT,
        "寒冰剑": CardKind.EQUIPMENT,
        "青龙偃月刀": CardKind.EQUIPMENT,
        "雌雄双股剑": CardKind.EQUIPMENT,
        "方天画戟": CardKind.EQUIPMENT,
        "丈八蛇矛": CardKind.EQUIPMENT,
        "贯石斧": CardKind.EQUIPMENT,
        "青釭剑": CardKind.EQUIPMENT,
        "麒麟弓": CardKind.EQUIPMENT,
        "朱雀羽扇": CardKind.EQUIPMENT,
        "赤兔": CardKind.EQUIPMENT,
        "大宛": CardKind.EQUIPMENT,
        "紫骍": CardKind.EQUIPMENT,
        "的卢": CardKind.EQUIPMENT,
        "绝影": CardKind.EQUIPMENT,
        "爪黄飞电": CardKind.EQUIPMENT,
        "骅骝": CardKind.EQUIPMENT,
        "木牛流马": CardKind.EQUIPMENT,
    }
)


def load_target_manifest(path: Path | None = None) -> dict[str, Any]:
    """Load and validate the structure-locked target deck; never effects."""

    selected = TARGET_MANIFEST if path is None else path
    data: dict[str, Any] = json.loads(selected.read_text(encoding="utf-8"))
    if data.get("schema") != "sgs.s0.target-card-manifest/1":
        raise ValueError("unsupported target card manifest schema")
    if data.get("baseline") != BASELINE or data.get("status") != "structure-locked-effects-pending":
        raise ValueError("target manifest is not the selected structure-only baseline")
    return data


def build_target_deck(path: Path | None = None) -> tuple[Card, ...]:
    """Instantiate the 161 physical target cards with deterministic local IDs.

    These IDs belong only to this fresh deck value. Pack provenance remains in
    the manifest; this function assigns no effects to any card.
    """

    data = load_target_manifest(path)
    rows = data.get("cards")
    if not isinstance(rows, list) or len(rows) != 161:
        raise ValueError("target identity deck must contain 161 physical cards")
    row_ids = [row.get("id") if isinstance(row, dict) else None for row in rows]
    if (
        any(
            not isinstance(entry_id, str) or not entry_id or entry_id != entry_id.strip()
            for entry_id in row_ids
        )
        or len(set(row_ids)) != 161
    ):
        raise ValueError("target manifest entries must have 161 distinct non-null string ids")
    labels = Counter(row.get("suit") for row in rows if isinstance(row, dict))
    if dict(labels) != {"spade": 40, "heart": 40, "club": 40, "diamond": 41}:
        raise ValueError("target manifest suit counts do not match the locked 161-card structure")
    cards: list[Card] = []
    for index, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise ValueError("malformed target card entry")
        name, suit, rank = row.get("name"), row.get("suit"), row.get("rank")
        if (
            not isinstance(name, str)
            or not name
            or not isinstance(rank, int)
            or isinstance(rank, bool)
            or not 1 <= rank <= 13
        ):
            raise ValueError(f"invalid card face at target row {index}")
        if suit not in SUITS:
            raise ValueError(f"invalid suit at target row {index}")
        kind = TARGET_CARD_KINDS.get(name)
        if kind is None:
            raise ValueError(f"target card {name!r} has no declared printed card kind")
        cards.append(Card(CardId(index), name, cast(Suit, suit), rank, kind))
    names = Counter(card.name for card in cards)
    if names["杀"] != 30 or names["闪"] != 24 or names["桃"] != 12:
        raise ValueError("target manifest core card-name counts do not match the locked structure")
    kinds = Counter(card.kind.value for card in cards if card.kind is not None)
    if dict(kinds) != data.get("counts", {}).get("by_kind"):
        raise ValueError("target manifest card-kind counts do not match the locked structure")
    return tuple(cards)


def target_deck_counts(cards: tuple[Card, ...]) -> dict[str, dict[str, int]]:
    """Return basic structural counts used by admission and deck tests."""

    return {
        "by_name": dict(sorted(Counter(card.name for card in cards).items())),
        "by_suit": dict(sorted(Counter(card.suit for card in cards).items())),
    }


__all__ = [
    "BASELINE",
    "TARGET_CARD_KINDS",
    "TARGET_MANIFEST",
    "build_target_deck",
    "load_target_manifest",
    "target_deck_counts",
]
