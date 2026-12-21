"""Candidate printed-geometry queries for equipment, awaiting S0.5 review.

Only the normalized static values in the target equipment, mount and weapon
manifests are interpreted: living-seat base distance, directional mount ±1
deltas with a floor of one, printed attack ranges, seven narrow prototype
weapon effects (诸葛连弩 removing its owner's Slash use limit, 古锭刀 adding
one damage to its owner's Slash against a handless target, 寒冰剑 offering its
owner an optional damage prevention to discard up to two target cards
sequentially, 贯石斧 offering its owner an optional discard of two cards to
force damage after the Slash is evaded, 青釭剑 ignoring the target's armor for
its owner's Slash, 麒麟弓 offering its owner an optional discard of one target
mount after Slash damage, and 朱雀羽扇 offering to change its owner's normal
Slash nature to fire), plus production-only weapon effects: 青龙偃月刀
offering its owner an optional follow-up Slash on the same target after the
Slash is evaded, 雌雄双股剑 offering its owner an optional trigger after
their Slash targets an opposite-sex character, letting that target choose to
discard one hand card or let the owner draw one, and 方天画戟 allowing an
eligible last-hand-card Slash use to name up to two additional targets
(``equipped_production_weapon`` admits those and 丈八蛇矛 allowing two hand
cards to be declared as a normal Slash, while the prototype ``equipped_weapon``
query still rejects them).
The remaining weapon effects, armor and treasure effects, skills, replacement
timing and formal precedence are not implemented here. These values remain
candidate rules, not frozen official semantics or admission evidence.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import Any, Literal

from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.state import GameState, ZoneKind, ZoneRef

from . import BASELINE

MountKind = Literal["offensive_mount", "defensive_mount"]

MOUNT_MANIFEST = (
    Path(__file__).resolve().parents[4]
    / "rulesets"
    / "standard-military"
    / "s0"
    / "manifest"
    / "mount-effects.target.json"
)
WEAPON_MANIFEST = MOUNT_MANIFEST.with_name("weapon-effects.target.json")
EQUIPMENT_MANIFEST = MOUNT_MANIFEST.with_name("equipment-profiles.target.json")
_CANDIDATE_STATUS = "normalized-pending-cross-review"
_PROTOTYPE_WEAPON_NAMES = frozenset(
    {"诸葛连弩", "古锭刀", "寒冰剑", "贯石斧", "青釭剑", "麒麟弓", "朱雀羽扇"}
)
_PRODUCTION_WEAPON_NAMES = _PROTOTYPE_WEAPON_NAMES | {
    "青龙偃月刀",
    "雌雄双股剑",
    "方天画戟",
    "丈八蛇矛",
}


class EquipmentGeometryError(ValueError):
    """Equipment state is ambiguous, dead, unknown or outside this candidate."""


@dataclass(frozen=True, slots=True)
class _WeaponEffects:
    ignores_slash_limit: bool
    empty_hand_slash_bonus: int
    ignores_target_armor: bool
    discards_mount_on_slash_damage: bool
    changes_normal_slash_to_fire: bool
    prevent_slash_damage_discard_count: int
    forces_damage_after_evade: bool
    follow_up_slash_on_evade: bool = False
    sex_difference_choice: bool = False
    extra_slash_targets: int = 0
    two_hand_normal_slash: bool = False


@dataclass(frozen=True, slots=True)
class _Catalog:
    kinds: Mapping[str, str]
    weapon_ranges: Mapping[str, int]
    weapon_effects: Mapping[str, _WeaponEffects]
    production_weapon_effects: Mapping[str, _WeaponEffects]
    mount_deltas: Mapping[str, int]


@lru_cache(maxsize=1)
def _catalog() -> _Catalog:
    def load(path: Path) -> dict[str, Any]:
        data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        if data.get("baseline") != BASELINE:
            raise EquipmentGeometryError(f"{path.name} is not for baseline {BASELINE}")
        return data

    profiles = load(EQUIPMENT_MANIFEST)
    if profiles.get("schema") != "sgs.s0.target-equipment-profiles/1":
        raise EquipmentGeometryError("unsupported equipment profile manifest schema")
    kinds: dict[str, str] = {}
    raw_profiles = profiles.get("entries")
    if not isinstance(raw_profiles, list):
        raise EquipmentGeometryError("equipment profile manifest has no entries list")
    for entry in raw_profiles:
        if not isinstance(entry, dict):
            raise EquipmentGeometryError("malformed equipment profile entry")
        name, kind = entry.get("name"), entry.get("kind")
        if not isinstance(name, str) or not name or name in kinds:
            raise EquipmentGeometryError("equipment profile names must be unique non-empty strings")
        if kind not in {"weapon", "armor", "treasure", "offensive_mount", "defensive_mount"}:
            raise EquipmentGeometryError(f"unsupported equipment kind {kind!r}")
        kinds[name] = kind

    mounts = load(MOUNT_MANIFEST)
    if (
        mounts.get("schema") != "sgs.s0.target-card-effects/1"
        or mounts.get("status") != _CANDIDATE_STATUS
    ):
        raise EquipmentGeometryError("unsupported mount candidate manifest")
    mount_deltas: dict[str, int] = {}
    raw_mounts = mounts.get("entries")
    if not isinstance(raw_mounts, list):
        raise EquipmentGeometryError("mount candidate manifest has no entries list")
    for entry in raw_mounts:
        if not isinstance(entry, dict):
            raise EquipmentGeometryError("malformed mount candidate entry")
        name, kind, delta = entry.get("name"), entry.get("kind"), entry.get("distance_delta")
        direction = entry.get("direction")
        expected = {
            "offensive_mount": ("owner_to_other_characters", -1),
            "defensive_mount": ("other_characters_to_owner", 1),
        }.get(kind)
        if (
            expected is None
            or not isinstance(name, str)
            or kinds.get(name) != kind
            or name in mount_deltas
            or type(delta) is not int
            or (direction, delta) != expected
        ):
            raise EquipmentGeometryError(f"unsupported mount candidate {name!r}")
        mount_deltas[name] = delta

    weapons = load(WEAPON_MANIFEST)
    if (
        weapons.get("schema") != "sgs.s0.target-card-effects/1"
        or weapons.get("status") != _CANDIDATE_STATUS
    ):
        raise EquipmentGeometryError("unsupported weapon candidate manifest")
    weapon_ranges: dict[str, int] = {}
    weapon_effects: dict[str, _WeaponEffects] = {}
    production_weapon_effects: dict[str, _WeaponEffects] = {}
    raw_weapons = weapons.get("entries")
    if not isinstance(raw_weapons, list):
        raise EquipmentGeometryError("weapon candidate manifest has no entries list")
    for entry in raw_weapons:
        if not isinstance(entry, dict):
            raise EquipmentGeometryError("malformed weapon candidate entry")
        name, attack_range = entry.get("name"), entry.get("attack_range")
        if (
            not isinstance(name, str)
            or kinds.get(name) != "weapon"
            or name in weapon_ranges
            or type(attack_range) is not int
            or attack_range < 1
        ):
            raise EquipmentGeometryError(f"unsupported weapon candidate {name!r}")
        weapon_ranges[name] = attack_range
        effect = entry.get("effect")
        if name == "诸葛连弩":
            if (
                entry.get("locked") is not True
                or not isinstance(effect, dict)
                or set(effect) != {"kind", "scope"}
                or effect.get("kind") != "remove_slash_use_limit"
                or effect.get("scope") != "owner"
            ):
                raise EquipmentGeometryError("unexpected candidate effect for 诸葛连弩")
            weapon_effects[name] = _WeaponEffects(
                ignores_slash_limit=True,
                empty_hand_slash_bonus=0,
                ignores_target_armor=False,
                discards_mount_on_slash_damage=False,
                changes_normal_slash_to_fire=False,
                prevent_slash_damage_discard_count=0,
                forces_damage_after_evade=False,
            )
        elif name == "古锭刀":
            if (
                entry.get("locked") is not True
                or entry.get("trigger")
                != "when_owner_would_cause_damage_by_executing_slash_to_target_without_hand"
                or not isinstance(effect, dict)
                or set(effect) != {"damage_delta"}
                or type(effect.get("damage_delta")) is not int
                or effect.get("damage_delta") != 1
            ):
                raise EquipmentGeometryError("unexpected candidate effect for 古锭刀")
            weapon_effects[name] = _WeaponEffects(
                ignores_slash_limit=False,
                empty_hand_slash_bonus=1,
                ignores_target_armor=False,
                discards_mount_on_slash_damage=False,
                changes_normal_slash_to_fire=False,
                prevent_slash_damage_discard_count=0,
                forces_damage_after_evade=False,
            )
        elif name == "寒冰剑":
            if (
                entry.get("locked") is not False
                or entry.get("optional") is not True
                or entry.get("trigger") != "when_owner_would_deal_slash_damage_to_target_with_cards"
                or entry.get("cost") != "prevent_this_damage"
                or not isinstance(effect, dict)
                or effect != {"discard_from_target_cards": 2, "order": "sequential"}
            ):
                raise EquipmentGeometryError("unexpected candidate effect for 寒冰剑")
            weapon_effects[name] = _WeaponEffects(
                ignores_slash_limit=False,
                empty_hand_slash_bonus=0,
                ignores_target_armor=False,
                discards_mount_on_slash_damage=False,
                changes_normal_slash_to_fire=False,
                prevent_slash_damage_discard_count=2,
                forces_damage_after_evade=False,
            )
        elif name == "贯石斧":
            if (
                entry.get("locked") is not False
                or entry.get("optional") is not True
                or entry.get("trigger")
                != "after_owner_slash_negated_by_target_dodge_and_target_alive"
                or entry.get("cost") != "discard_two_cards"
            ):
                raise EquipmentGeometryError("unexpected candidate effect for 贯石斧")
            weapon_effects[name] = _WeaponEffects(
                ignores_slash_limit=False,
                empty_hand_slash_bonus=0,
                ignores_target_armor=False,
                discards_mount_on_slash_damage=False,
                changes_normal_slash_to_fire=False,
                prevent_slash_damage_discard_count=0,
                forces_damage_after_evade=True,
            )
        elif name == "青釭剑":
            if (
                entry.get("locked") is not True
                or entry.get("trigger") != "after_slash_targets_owner_uses"
                or not isinstance(effect, dict)
                or set(effect) != {"gain_marker", "target_armor_skills_invalid_until"}
                or effect.get("gain_marker") != "铮"
                or effect.get("target_armor_skills_invalid_until")
                != [
                    "invalid_slash_use_process_ends",
                    "slash_cancelled_by_dodge",
                    "before_preventing_damage_caused_by_this_slash",
                    "when_determining_final_damage_value_caused_by_this_slash",
                ]
            ):
                raise EquipmentGeometryError("unexpected candidate effect for 青釭剑")
            weapon_effects[name] = _WeaponEffects(
                ignores_slash_limit=False,
                empty_hand_slash_bonus=0,
                ignores_target_armor=True,
                discards_mount_on_slash_damage=False,
                changes_normal_slash_to_fire=False,
                prevent_slash_damage_discard_count=0,
                forces_damage_after_evade=False,
            )
        elif name == "麒麟弓":
            if (
                entry.get("locked") is not False
                or entry.get("optional") is not True
                or entry.get("trigger") != "when_owner_causes_damage_by_executing_slash_effect"
                or not isinstance(effect, dict)
                or effect != {"discard": "one_mount_card_from_target_equipment_zone"}
            ):
                raise EquipmentGeometryError("unexpected candidate effect for 麒麟弓")
            weapon_effects[name] = _WeaponEffects(
                ignores_slash_limit=False,
                empty_hand_slash_bonus=0,
                ignores_target_armor=False,
                discards_mount_on_slash_damage=True,
                changes_normal_slash_to_fire=False,
                prevent_slash_damage_discard_count=0,
                forces_damage_after_evade=False,
            )
        elif name == "朱雀羽扇":
            if (
                entry.get("locked") is not False
                or entry.get("optional") is not True
                or entry.get("trigger") != "after_owner_declares_slash"
                or entry.get("condition") != "slash_is_normal"
                or not isinstance(effect, dict)
                or effect != {"change_slash_nature_to": "fire"}
            ):
                raise EquipmentGeometryError("unexpected candidate effect for 朱雀羽扇")
            weapon_effects[name] = _WeaponEffects(
                ignores_slash_limit=False,
                empty_hand_slash_bonus=0,
                ignores_target_armor=False,
                discards_mount_on_slash_damage=False,
                changes_normal_slash_to_fire=True,
                prevent_slash_damage_discard_count=0,
                forces_damage_after_evade=False,
            )
        elif name == "雌雄双股剑":
            if (
                entry.get("locked") is not False
                or entry.get("optional") is not True
                or entry.get("trigger") != "after_slash_targets_owner_uses_and_target_different_sex"
                or not isinstance(effect, dict)
                or effect
                != {
                    "target_chooses": [
                        {"discard": "one_hand_card"},
                        {"owner_draws": 1},
                    ]
                }
            ):
                raise EquipmentGeometryError("unexpected candidate effect for 雌雄双股剑")
            production_weapon_effects[name] = _WeaponEffects(
                ignores_slash_limit=False,
                empty_hand_slash_bonus=0,
                ignores_target_armor=False,
                discards_mount_on_slash_damage=False,
                changes_normal_slash_to_fire=False,
                prevent_slash_damage_discard_count=0,
                forces_damage_after_evade=False,
                sex_difference_choice=True,
            )
        elif name == "方天画戟":
            if (
                entry.get("locked") is not True
                or not isinstance(effect, dict)
                or effect
                != {
                    "kind": "slash_target_limit_add",
                    "amount": 2,
                    "condition": "physical_materials_are_all_owner_hand_cards",
                }
            ):
                raise EquipmentGeometryError("unexpected candidate effect for 方天画戟")
            production_weapon_effects[name] = _WeaponEffects(
                ignores_slash_limit=False,
                empty_hand_slash_bonus=0,
                ignores_target_armor=False,
                discards_mount_on_slash_damage=False,
                changes_normal_slash_to_fire=False,
                prevent_slash_damage_discard_count=0,
                forces_damage_after_evade=False,
                extra_slash_targets=2,
            )
        elif name == "丈八蛇矛":
            if (
                entry.get("locked") is not False
                or entry.get("optional") is not True
                or entry.get("trigger") != "when_owner_declares_using_or_playing_normal_slash"
                or not isinstance(effect, dict)
                or effect != {"substitute_physical_material_selector": "two_hand_cards"}
            ):
                raise EquipmentGeometryError("unexpected candidate effect for 丈八蛇矛")
            production_weapon_effects[name] = _WeaponEffects(
                ignores_slash_limit=False,
                empty_hand_slash_bonus=0,
                ignores_target_armor=False,
                discards_mount_on_slash_damage=False,
                changes_normal_slash_to_fire=False,
                prevent_slash_damage_discard_count=0,
                forces_damage_after_evade=False,
                two_hand_normal_slash=True,
            )
        elif name == "青龙偃月刀":
            if (
                entry.get("locked") is not False
                or entry.get("trigger") != "after_owner_slash_negated_by_dodge"
                or not isinstance(effect, dict)
                or set(effect)
                != {
                    "optional",
                    "ignore_distance",
                    "target_restriction",
                    "pending",
                }
                or effect.get("optional") != "use_another_slash_on_that_character"
                or effect.get("ignore_distance") is not True
                or effect.get("target_restriction") != "only_that_character_until_target_timing"
                or not isinstance(effect.get("pending"), str)
            ):
                raise EquipmentGeometryError("unexpected candidate effect for 青龙偃月刀")
            production_weapon_effects[name] = _WeaponEffects(
                ignores_slash_limit=False,
                empty_hand_slash_bonus=0,
                ignores_target_armor=False,
                discards_mount_on_slash_damage=False,
                changes_normal_slash_to_fire=False,
                prevent_slash_damage_discard_count=0,
                forces_damage_after_evade=False,
                follow_up_slash_on_evade=True,
            )
        if name in weapon_effects:
            production_weapon_effects[name] = weapon_effects[name]

    if set(production_weapon_effects) != _PRODUCTION_WEAPON_NAMES:
        raise EquipmentGeometryError(
            "supported production weapon entries are missing from manifest"
        )
    if set(weapon_effects) != _PROTOTYPE_WEAPON_NAMES:
        raise EquipmentGeometryError("supported prototype weapon entries are missing from manifest")
    if set(mount_deltas) | set(weapon_ranges) != set(kinds) - {
        name for name, kind in kinds.items() if kind in {"armor", "treasure"}
    }:
        raise EquipmentGeometryError("equipment profiles and effect manifests disagree")
    return _Catalog(
        MappingProxyType(kinds),
        MappingProxyType(weapon_ranges),
        MappingProxyType(weapon_effects),
        MappingProxyType(production_weapon_effects),
        MappingProxyType(mount_deltas),
    )


@dataclass(frozen=True, slots=True)
class EquippedMount:
    """One recognized passive mount with its candidate signed distance delta."""

    name: str
    kind: MountKind
    distance_delta: int


def printed_equipment_kind(name: str) -> str | None:
    """Return the normalized profile kind for a printed equipment name, if known."""

    return _catalog().kinds.get(name)


def is_candidate_mount(name: str) -> bool:
    """Whether ``name`` has a passive candidate mount profile in the manifests."""

    return name in _catalog().mount_deltas


def candidate_mount_names() -> frozenset[str]:
    """All printed target-deck mount names with candidate distance profiles."""

    return frozenset(_catalog().mount_deltas)


def printed_mount_kind(name: str) -> MountKind | None:
    """Return the candidate mount slot for a printed name, else ``None``."""

    if name not in _catalog().mount_deltas:
        return None
    kind = _catalog().kinds[name]
    if kind == "offensive_mount":
        return "offensive_mount"
    if kind == "defensive_mount":
        return "defensive_mount"
    raise EquipmentGeometryError(f"mount {name!r} has inconsistent profile kind {kind!r}")


def equipped_mounts(state: GameState, player: PlayerId) -> tuple[EquippedMount, ...]:
    """Read one's recognized equipment, failing closed on unknown/duplicate mounts."""

    if player not in state.players or not state.players[player].alive:
        raise EquipmentGeometryError("equipment geometry requires a known living player")
    catalog = _catalog()
    found: dict[str, EquippedMount] = {}
    for card in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, player)):
        name = state.cards[card].name
        kind = catalog.kinds.get(name)
        if kind is None:
            raise EquipmentGeometryError(f"unknown equipment {name!r} in player {player}'s zone")
        if name not in catalog.mount_deltas:
            continue
        if kind not in ("offensive_mount", "defensive_mount"):  # pragma: no cover - catalog check
            raise EquipmentGeometryError(f"mount {name!r} has non-mount profile kind {kind!r}")
        if kind in found:
            raise EquipmentGeometryError(f"multiple {kind} entries in player {player}'s zone")
        found[kind] = EquippedMount(name, kind, catalog.mount_deltas[name])
    return tuple(found[kind] for kind in ("offensive_mount", "defensive_mount") if kind in found)


@dataclass(frozen=True, slots=True)
class DistanceBreakdown:
    """Directed candidate distance after only printed mount contributions."""

    source: PlayerId
    target: PlayerId
    living_seats: tuple[PlayerId, ...]
    base_distance: int
    offensive_mount: str | None
    offensive_delta: int
    defensive_mount: str | None
    defensive_delta: int
    raw_distance: int
    distance: int
    floored: bool


def candidate_distance(state: GameState, source: PlayerId, target: PlayerId) -> DistanceBreakdown:
    """Compute directed distance from ``source`` to ``target`` at this snapshot.

    The base is the shorter living-seat ring distance (zero to self). Only an
    offensive mount owned by ``source`` and a defensive mount owned by
    ``target`` contribute; the reverse-directed mounts do not. The final
    distance between distinct living players is clamped to at least one.
    """

    for player in (source, target):
        if player not in state.players:
            raise EquipmentGeometryError(f"unknown player {player!r}")
        if not state.players[player].alive:
            raise EquipmentGeometryError(f"dead player {player!r} has no distance")
    living = sorted(state.alive_players(), key=lambda item: (item.seat, item.id))
    if len({item.seat for item in living}) != len(living):
        raise EquipmentGeometryError("living players must occupy distinct seats")
    ring = tuple(item.id for item in living)
    if source == target:
        return DistanceBreakdown(source, target, ring, 0, None, 0, None, 0, 0, 0, False)
    if len(ring) < 2:
        raise EquipmentGeometryError("distance needs at least two living players")
    index = {player: position for position, player in enumerate(ring)}
    forward = (index[target] - index[source]) % len(ring)
    backward = (index[source] - index[target]) % len(ring)
    base = min(forward, backward)
    source_mount = next(
        (item for item in equipped_mounts(state, source) if item.kind == "offensive_mount"), None
    )
    target_mount = next(
        (item for item in equipped_mounts(state, target) if item.kind == "defensive_mount"), None
    )
    offensive = 0 if source_mount is None else source_mount.distance_delta
    defensive = 0 if target_mount is None else target_mount.distance_delta
    raw = base + offensive + defensive
    distance = max(1, raw)
    return DistanceBreakdown(
        source=source,
        target=target,
        living_seats=ring,
        base_distance=base,
        offensive_mount=None if source_mount is None else source_mount.name,
        offensive_delta=offensive,
        defensive_mount=None if target_mount is None else target_mount.name,
        defensive_delta=defensive,
        raw_distance=raw,
        distance=distance,
        floored=raw < 1,
    )


@dataclass(frozen=True, slots=True)
class AttackRangeBreakdown:
    """Printed weapon attack range only; other weapon effects are absent."""

    player: PlayerId
    weapon: str | None
    base_range: int
    attack_range: int


def candidate_attack_range(state: GameState, player: PlayerId) -> AttackRangeBreakdown:
    """Return the candidate printed weapon range (base one), without skills."""

    if player not in state.players or not state.players[player].alive:
        raise EquipmentGeometryError("attack range requires a known living player")
    catalog = _catalog()
    weapon: str | None = None
    for card in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, player)):
        name = state.cards[card].name
        kind = catalog.kinds.get(name)
        if kind is None:
            raise EquipmentGeometryError(f"unknown equipment {name!r} in player {player}'s zone")
        if kind != "weapon":
            continue
        if weapon is not None:
            raise EquipmentGeometryError(f"multiple weapon entries in player {player}'s zone")
        weapon = name
    base = 1
    return AttackRangeBreakdown(
        player=player,
        weapon=weapon,
        base_range=base,
        attack_range=base if weapon is None else catalog.weapon_ranges[weapon],
    )


@dataclass(frozen=True, slots=True)
class EquippedWeapon:
    """One candidate-supported weapon with printed range and narrow passive effects."""

    name: str
    attack_range: int
    ignores_slash_limit: bool
    empty_hand_slash_bonus: int
    ignores_target_armor: bool
    discards_mount_on_slash_damage: bool
    changes_normal_slash_to_fire: bool
    prevent_slash_damage_discard_count: int
    forces_damage_after_evade: bool
    follow_up_slash_on_evade: bool = False
    sex_difference_choice: bool = False
    extra_slash_targets: int = 0
    two_hand_normal_slash: bool = False


def is_supported_candidate_weapon(name: str) -> bool:
    """Whether a weapon's printed effect has an implemented candidate subset."""

    return name in _catalog().weapon_effects


def candidate_weapon_names() -> frozenset[str]:
    """Weapon names whose whole manifest effect is executable in the prototype."""

    return frozenset(_catalog().weapon_effects)


def _equipped_weapon_card_for(
    state: GameState, player: PlayerId, weapon: EquippedWeapon | None
) -> CardId | None:
    if weapon is None:
        return None
    matches = tuple(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, player))
        if state.cards[card].name == weapon.name
    )
    if len(matches) != 1:
        raise EquipmentGeometryError(
            f"expected one equipped {weapon.name} for player {player}, got {matches!r}"
        )
    return matches[0]


def equipped_weapon_card(state: GameState, player: PlayerId) -> CardId | None:
    """Return the physical prototype-supported weapon card equipped by a player."""

    return _equipped_weapon_card_for(state, player, equipped_weapon(state, player))


def equipped_production_weapon_card(state: GameState, player: PlayerId) -> CardId | None:
    """Return the physical production-supported weapon card equipped by a player."""

    return _equipped_weapon_card_for(state, player, equipped_production_weapon(state, player))


def _equipped_weapon_for(
    state: GameState, player: PlayerId, *, production: bool
) -> EquippedWeapon | None:
    catalog = _catalog()
    breakdown = candidate_attack_range(state, player)
    if breakdown.weapon is None:
        return None
    effects_map = catalog.production_weapon_effects if production else catalog.weapon_effects
    effects = effects_map.get(breakdown.weapon)
    if effects is None:
        raise EquipmentGeometryError(
            f"weapon effect {breakdown.weapon!r} is outside the implemented candidate subset"
        )
    return EquippedWeapon(
        name=breakdown.weapon,
        attack_range=breakdown.attack_range,
        ignores_slash_limit=effects.ignores_slash_limit,
        empty_hand_slash_bonus=effects.empty_hand_slash_bonus,
        ignores_target_armor=effects.ignores_target_armor,
        discards_mount_on_slash_damage=effects.discards_mount_on_slash_damage,
        changes_normal_slash_to_fire=effects.changes_normal_slash_to_fire,
        prevent_slash_damage_discard_count=effects.prevent_slash_damage_discard_count,
        forces_damage_after_evade=effects.forces_damage_after_evade,
        follow_up_slash_on_evade=effects.follow_up_slash_on_evade,
        sex_difference_choice=effects.sex_difference_choice,
        extra_slash_targets=effects.extra_slash_targets,
        two_hand_normal_slash=effects.two_hand_normal_slash,
    )


def equipped_weapon(state: GameState, player: PlayerId) -> EquippedWeapon | None:
    """Read one living player's prototype-supported weapon, failing closed otherwise.

    Unknown, duplicate or unsupported-effect weapons are rejected rather than
    treated as plain stat sticks. With no weapon equipped this returns ``None``.
    """

    return _equipped_weapon_for(state, player, production=False)


def equipped_production_weapon(state: GameState, player: PlayerId) -> EquippedWeapon | None:
    """Read one living player's production-supported weapon, failing closed otherwise.

    This accepts the prototype candidate weapons plus the production-only
    青龙偃月刀 follow-up Slash effect, 雌雄双股剑 opposite-sex choice and
    方天画戟 extra Slash targets; the prototype query above still rejects them.
    """

    return _equipped_weapon_for(state, player, production=True)


__all__ = [
    "EQUIPMENT_MANIFEST",
    "MOUNT_MANIFEST",
    "WEAPON_MANIFEST",
    "AttackRangeBreakdown",
    "DistanceBreakdown",
    "EquipmentGeometryError",
    "EquippedMount",
    "EquippedWeapon",
    "MountKind",
    "candidate_attack_range",
    "candidate_distance",
    "candidate_mount_names",
    "candidate_weapon_names",
    "equipped_mounts",
    "equipped_production_weapon",
    "equipped_production_weapon_card",
    "equipped_weapon",
    "equipped_weapon_card",
    "is_candidate_mount",
    "is_supported_candidate_weapon",
    "printed_equipment_kind",
    "printed_mount_kind",
]
