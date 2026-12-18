"""Candidate armor effects for the narrow target-deck prototype.

The normalized historical entries for 八卦阵, 仁王盾, 藤甲 and 白银狮子 are
parsed from the candidate manifest. The first three drive the narrow prototype
effects: 八卦阵 offers its owner an optional judgment when 闪 is needed and a
red judgment produces a virtual 闪 without moving a hand card; 仁王盾
invalidates a black Slash for its owner as target; 藤甲 invalidates a normal
Slash for its owner as target and adds one to fire damage that owner receives.
AOE invalidation is exposed by the pure ``armor_invalidates_area_trick``
predicate and used by the production area-trick slice, but is not executed by
the prototype. The production armor slice additionally recognizes 白银狮子
through ``equipped_production_armor``/``armor_profile``: it exposes a per-
instance damage cap of one (``max_damage_per_instance``) and a one-health
recovery when the equipment is lost (``recovers_on_loss``), while the prototype
query ``equipped_armor`` still rejects it. The source manifest stays
normalized-pending-cross-review; these are candidate rules, not frozen
official semantics or admission evidence. Other judgment triggers, armor
replacement or loss in the prototype, other damage sources, and formal trigger
windows are not executed here; ``BaguaJudgment``, ``equipped_bagua_card`` and
the armor invalidation/fire-bonus queries support the production armor slice
without changing that candidate status.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import Any

from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.state import Card, GameState, ZoneKind, ZoneRef
from sgs.rules.domain.cards import is_red
from sgs.rules.domain.damage import DamageNature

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
_BAGUA_TRIGGER = "when_owner_needs_to_use_or_play_dodge"
_BAGUA_EFFECT = [
    {"optional": "judge"},
    {
        "condition": "judgment_result_red",
        "result": "owner uses_or_plays_virtual_dodge_without_corresponding_physical_card",
    },
]
_PROTOTYPE_ARMOR_NAMES = frozenset({"八卦阵", "仁王盾", "藤甲"})


class ArmorEffectError(ValueError):
    """Armor state is unknown, ambiguous or outside this candidate subset."""


@dataclass(frozen=True, slots=True)
class BaguaJudgment:
    """One production 八卦阵 judgment and whether it produced a virtual Evade.

    ``armor_card`` is the physical 八卦阵 in the owner's equipment zone at the
    time of the judgment; ``judgment_card`` is the real revealed card. A red
    judgment produces a virtual Evade without consuming a hand card;
    ``produced_evade`` states that result explicitly.
    """

    owner: PlayerId
    armor_card: CardId
    judgment_card: CardId
    red: bool
    produced_evade: bool


@dataclass(frozen=True, slots=True)
class EquippedArmor:
    """One supported candidate armor and only its implemented effects.

    ``optional_judgment_evade`` is true only for 八卦阵 in this subset. It
    describes the optional judgment when its owner needs a 闪, not an
    unconditional or automatic trigger and not a general armor skill runtime.
    """

    name: str
    invalidates_black_slash: bool
    invalidates_normal_slash: bool
    fire_damage_bonus: int
    optional_judgment_evade: bool
    invalidates_area_tricks: bool
    max_damage_per_instance: int | None
    recovers_on_loss: int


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
        if name == "八卦阵":
            if (
                entry.get("kind") != "armor"
                or entry.get("skill_kind") != "optional_trigger"
                or entry.get("trigger") != _BAGUA_TRIGGER
                or entry.get("effect") != _BAGUA_EFFECT
            ):
                raise ArmorEffectError("unexpected candidate effect for 八卦阵")
            profiles[name] = EquippedArmor(
                name=name,
                invalidates_black_slash=False,
                invalidates_normal_slash=False,
                fire_damage_bonus=0,
                optional_judgment_evade=True,
                invalidates_area_tricks=False,
                max_damage_per_instance=None,
                recovers_on_loss=0,
            )
        elif name == "仁王盾":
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
                optional_judgment_evade=False,
                invalidates_area_tricks=False,
                max_damage_per_instance=None,
                recovers_on_loss=0,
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
                optional_judgment_evade=False,
                invalidates_area_tricks=True,
                max_damage_per_instance=None,
                recovers_on_loss=0,
            )

        elif name == "白银狮子":
            effects = entry.get("effects")
            if (
                entry.get("kind") != "armor"
                or entry.get("skill_kind") != "locked"
                or not isinstance(effects, list)
                or len(effects) != 3
                or not all(isinstance(effect, dict) for effect in effects)
            ):
                raise ArmorEffectError("unexpected candidate effect for 白银狮子")
            cap_effect, marker_effect, recovery_effect = effects
            if (
                cap_effect
                != {
                    "trigger": "when_owner_receives_damage",
                    "condition": "damage_amount_gt_1",
                    "effect": {"kind": "set_damage", "amount": 1},
                }
                or marker_effect
                != {
                    "trigger": "before_owner_loses_this_equipment_from_equipment_zone",
                    "operation": "gain_one_qi_marker",
                }
                or recovery_effect
                != {
                    "trigger": "after_owner_loses_this_equipment",
                    "effect": {"kind": "recover_health", "amount": 1, "target": "owner"},
                }
            ):
                raise ArmorEffectError("unexpected candidate effect for 白银狮子")
            profiles[name] = EquippedArmor(
                name=name,
                invalidates_black_slash=False,
                invalidates_normal_slash=False,
                fire_damage_bonus=0,
                optional_judgment_evade=False,
                invalidates_area_tricks=False,
                max_damage_per_instance=1,
                recovers_on_loss=1,
            )

    if set(profiles) != {"八卦阵", "仁王盾", "藤甲", "白银狮子"}:
        raise ArmorEffectError("supported candidate armor entries are missing from manifest")
    return MappingProxyType(profiles)


def candidate_armor_names() -> frozenset[str]:
    """Armor names whose in-prototype effects are implemented as candidates."""

    return _PROTOTYPE_ARMOR_NAMES


def production_armor_names() -> frozenset[str]:
    """Armor names parsed for the production armor slice (includes 白银狮子)."""

    return frozenset(_catalog())


def is_supported_candidate_armor(name: str) -> bool:
    """Whether ``name`` is one of the three executable prototype candidate armors."""

    return name in _PROTOTYPE_ARMOR_NAMES


def is_production_armor(name: str) -> bool:
    """Whether ``name`` is parsed by the production armor slice."""

    return name in _catalog()


def armor_profile(name: str) -> EquippedArmor:
    """Return the parsed candidate profile for any manifest armor name."""

    profile = _catalog().get(name)
    if profile is None:
        raise ArmorEffectError(f"armor {name!r} is not in the candidate armor manifest")
    return profile


def _read_equipped_armor(state: GameState, player: PlayerId) -> EquippedArmor | None:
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


def equipped_production_armor(state: GameState, player: PlayerId) -> EquippedArmor | None:
    """Read one living player's armor for the production slice, including 白银狮子."""

    return _read_equipped_armor(state, player)


def equipped_armor(state: GameState, player: PlayerId) -> EquippedArmor | None:
    """Read a living player's one supported prototype candidate armor.

    Unknown names, more than one armor and recognized but unsupported armors
    raise :class:`ArmorEffectError`; with no armor equipped this returns ``None``.
    Other equipment kinds are validated by their own candidate queries and are
    ignored here.
    """

    profile = _read_equipped_armor(state, player)
    if profile is not None and profile.name not in _PROTOTYPE_ARMOR_NAMES:
        raise ArmorEffectError(
            f"armor effect {profile.name!r} is outside the implemented candidate subset"
        )
    return profile


def equipped_bagua_card(state: GameState, player: PlayerId) -> CardId | None:
    """Return the physical equipped 八卦阵 of a living player, or ``None``.

    Fails closed with :class:`ArmorEffectError` on invalid armor states.
    """

    armor = equipped_production_armor(state, player)
    if armor is None or not armor.optional_judgment_evade:
        return None
    matches = tuple(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, player))
        if state.cards[card].name == "八卦阵"
    )
    if len(matches) != 1:
        raise ArmorEffectError(f"expected one equipped 八卦阵 for player {player}, got {matches!r}")
    return matches[0]


def armor_invalidates_slash(
    armor: EquippedArmor, card: Card, *, nature: DamageNature | None = None
) -> bool:
    """Whether this candidate armor makes the physical Slash card ineffective.

    仁王盾 checks the physical suit colour for any Slash face whose printed
    name is 「杀」. 藤甲 checks only a normal Slash: physical name 「杀」 and,
    when an effective ``nature`` is supplied (for example after 朱雀羽扇
    changes the nature to fire), that effective nature must be normal too.
    Virtual cards and AOE are outside this function's prototype scope.
    """

    if armor.invalidates_black_slash and not is_red(card):
        return True
    if not armor.invalidates_normal_slash or card.name != "杀":
        return False
    return nature is None or nature is DamageNature.NORMAL


def armor_invalidates_area_trick(armor: EquippedArmor, name: str) -> bool:
    """Whether this candidate armor makes a normal area trick ineffective.

    藤甲 is the only supported candidate armor with this clause, and only for
    the normal (non-elemental) physical tricks 南蛮入侵 and 万箭齐发. The
    caller decides which targets are checked and the timing around
    无懈可击; this pure query only answers the armor's own clause.
    """

    return armor.invalidates_area_tricks and name in ("南蛮入侵", "万箭齐发")


def armor_judgment_evades(armor: EquippedArmor, card: Card) -> bool:
    """Whether this candidate armor turns the judgment result into a virtual 闪.

    Only 八卦阵 has the optional-judgment clause in this subset, and it does so
    exactly for a red physical judgment card (heart or diamond). For any armor
    without that clause this pure query is false. Who may offer the judgment,
    when it is asked, and how the revealed card is moved belong to the actual
    settlement in the prototype, not to this predicate.
    """

    return armor.optional_judgment_evade and is_red(card)


__all__ = [
    "ARMOR_MANIFEST",
    "ArmorEffectError",
    "BaguaJudgment",
    "EquippedArmor",
    "armor_invalidates_area_trick",
    "armor_invalidates_slash",
    "armor_judgment_evades",
    "armor_profile",
    "candidate_armor_names",
    "equipped_armor",
    "equipped_bagua_card",
    "equipped_production_armor",
    "is_production_armor",
    "is_supported_candidate_armor",
    "production_armor_names",
]
