"""Candidate armor effects for the narrow target-deck prototype.

Only the normalized historical entries for 仁王盾 and 藤甲 are interpreted,
and only for events the prototype can already produce: physical Slash targets
and typed damage from a Slash. 仁王盾 invalidates a black Slash for its owner
as target. 藤甲 invalidates a normal Slash for its owner as target and adds
one to fire damage that owner receives. Its AOE invalidation, armor replacement
or loss, armor skills, judgment, other damage sources, and formal windows are
not executed here. The source manifest stays normalized-pending-cross-review;
these are candidate rules, not frozen official semantics or admission evidence.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import Any

from sgs.contracts.ids import PlayerId
from sgs.engine.state import Card, GameState, ZoneKind, ZoneRef
from sgs.rules.domain.cards import is_red

from . import BASELINE
from .geometry import printed_equipment_kind

ARMOR_MANIFEST = (
    Path(__file__).resolve().parents[4]
    / "rulesets"
    / "standard-military"
    / "s0"
    / "manifest"
    / "armor-effects.target.json"
)
_CANDIDATE_STATUS = "normalized-pending-cross-review"
_RENWANG_TRIGGER = "when_black_slash_use_settlement_begins_for_owner_as_target"
_VINE_TRIGGER = "when_nanman_or_wanjian_or_normal_slash_use_settlement_begins_for_owner_as_target"
_VINE_DAMAGE_TRIGGER = "when_owner_receives_fire_damage"


class ArmorEffectError(ValueError):
    """Armor state is unknown, ambiguous or outside this candidate subset."""


@dataclass(frozen=True, slots=True)
class EquippedArmor:
    """One supported candidate armor and only its implemented passive effects."""

    name: str
    invalidates_black_slash: bool
    invalidates_normal_slash: bool
    fire_damage_bonus: int


@lru_cache(maxsize=1)
def _catalog() -> Mapping[str, EquippedArmor]:
    data: dict[str, Any] = json.loads(ARMOR_MANIFEST.read_text(encoding="utf-8"))
    if data.get("baseline") != BASELINE:
        raise ArmorEffectError(f"{ARMOR_MANIFEST.name} is not for baseline {BASELINE}")
    if (
        data.get("schema") != "sgs.s0.target-card-effects/1"
        or data.get("status") != _CANDIDATE_STATUS
    ):
        raise ArmorEffectError("unsupported armor candidate manifest")
    raw_entries = data.get("entries")
    if not isinstance(raw_entries, list):
        raise ArmorEffectError("armor candidate manifest has no entries list")

    profiles: dict[str, EquippedArmor] = {}
    for entry in raw_entries:
        if not isinstance(entry, dict):
            raise ArmorEffectError("malformed armor candidate entry")
        name = entry.get("name")
        if name == "仁王盾":
            if (
                entry.get("kind") != "armor"
                or entry.get("skill_kind") != "locked"
                or entry.get("trigger") != _RENWANG_TRIGGER
                or entry.get("effect")
                != {
                    "kind": "invalidate_card_for_owner_target",
                    "card": "杀",
                    "color": "black",
                }
            ):
                raise ArmorEffectError("unexpected candidate effect for 仁王盾")
            profiles[name] = EquippedArmor(
                name=name,
                invalidates_black_slash=True,
                invalidates_normal_slash=False,
                fire_damage_bonus=0,
            )
        elif name == "藤甲":
            effects = entry.get("effects")
            if (
                entry.get("kind") != "armor"
                or entry.get("skill_kind") != "locked"
                or not isinstance(effects, list)
                or len(effects) != 2
                or not all(isinstance(effect, dict) for effect in effects)
            ):
                raise ArmorEffectError("unexpected candidate effect for 藤甲")
            first, second = effects
            damage_effect = second.get("effect")
            if (
                first
                != {
                    "trigger": _VINE_TRIGGER,
                    "effect": {
                        "kind": "invalidate_card_for_owner_target",
                        "cards": ["南蛮入侵", "万箭齐发", "normal杀"],
                    },
                }
                or second.get("trigger") != _VINE_DAMAGE_TRIGGER
                or not isinstance(damage_effect, dict)
                or set(damage_effect) != {"kind", "amount_delta"}
                or damage_effect.get("kind") != "modify_damage"
                or type(damage_effect.get("amount_delta")) is not int
                or damage_effect.get("amount_delta") != 1
            ):
                raise ArmorEffectError("unexpected candidate effect for 藤甲")
            profiles[name] = EquippedArmor(
                name=name,
                invalidates_black_slash=False,
                invalidates_normal_slash=True,
                fire_damage_bonus=1,
            )

    if set(profiles) != {"仁王盾", "藤甲"}:
        raise ArmorEffectError("supported candidate armor entries are missing from manifest")
    return MappingProxyType(profiles)


def candidate_armor_names() -> frozenset[str]:
    """Armor names whose in-prototype effects are implemented as candidates."""

    return frozenset(_catalog())


def is_supported_candidate_armor(name: str) -> bool:
    """Whether ``name`` is one of the two executable candidate armors."""

    return name in _catalog()


def equipped_armor(state: GameState, player: PlayerId) -> EquippedArmor | None:
    """Read a living player's one supported candidate armor, failing closed otherwise.

    Unknown names, more than one armor and recognized but unsupported armors
    raise :class:`ArmorEffectError`; with no armor equipped this returns ``None``.
    Other equipment kinds are validated by their own candidate queries and are
    ignored here.
    """

    if player not in state.players or not state.players[player].alive:
        raise ArmorEffectError("armor effects require a known living player")
    armor_name: str | None = None
    for card in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, player)):
        name = state.cards[card].name
        kind = printed_equipment_kind(name)
        if kind is None:
            raise ArmorEffectError(f"unknown equipment {name!r} in player {player}'s zone")
        if kind != "armor":
            continue
        if armor_name is not None:
            raise ArmorEffectError(f"multiple armor entries in player {player}'s zone")
        armor_name = name
    if armor_name is None:
        return None
    profile = _catalog().get(armor_name)
    if profile is None:
        raise ArmorEffectError(
            f"armor effect {armor_name!r} is outside the implemented candidate subset"
        )
    return profile


def armor_invalidates_slash(armor: EquippedArmor, card: Card) -> bool:
    """Whether this candidate armor makes the physical Slash card ineffective.

    仁王盾 checks the physical suit colour for any Slash face whose printed
    name is 「杀」. 藤甲 checks only the normal face (physical name 「杀」).
    Virtual cards and AOE are outside this function's prototype scope.
    """

    if armor.invalidates_black_slash and not is_red(card):
        return True
    return armor.invalidates_normal_slash and card.name == "杀"


__all__ = [
    "ARMOR_MANIFEST",
    "ArmorEffectError",
    "EquippedArmor",
    "armor_invalidates_slash",
    "candidate_armor_names",
    "equipped_armor",
    "is_supported_candidate_armor",
]
