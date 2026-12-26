"""Pre-game allocation for controlled identity studies, separate from play RNG."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass
from random import Random
from typing import Any

from sgs.contracts.ids import PlayerId
from sgs.experiment.packs import identifier, names, table
from sgs.experiment.rule_evidence import digest
from sgs.rules.identity import Role, validate_role_assignment
from sgs.simulation.experiment_design import rotated_identity_roles

ALLOCATION_SCHEMA = "sgs.identity-allocation/1"
SEATS = tuple(range(1, 9))


def integer(value: Any, label: str, *, positive: bool = False) -> int:
    if type(value) is not int or abs(value) > 2**53 - 1 or (positive and value <= 0):
        raise ValueError(f"{label}: expected a{' positive' if positive else 'n'} safe integer")
    return value


def _role_plan(raw: Any) -> str | tuple[Role, ...]:
    if isinstance(raw, str) and raw in {"dealt", "rotating"}:
        return raw
    if not isinstance(raw, list) or len(raw) != 8:
        raise ValueError("roles: use dealt, rotating, or eight roles in seat order")
    roles = tuple(Role(value) for value in raw)
    if validate_role_assignment(_role_map(roles)) != 1:
        raise ValueError("seat 1 must be the lord")
    return roles


def _role_map(values: tuple[Role, ...]) -> dict[PlayerId, Role]:
    return {PlayerId(n): role for n, role in enumerate(values, 1)}


def _members(raw: Any, eligible: set[str], label: str) -> tuple[str, ...]:
    ids = names(raw, label, required=True)
    if invalid := set(ids) - eligible:
        raise ValueError(f"{label}: not selectable by stable ID: {sorted(invalid)}")
    return ids


@dataclass(frozen=True, slots=True)
class Draw:
    seat: int
    group: str
    tickets: int
    ticket: int
    general: str


@dataclass(frozen=True, slots=True)
class DrawGroup:
    """Sample candidates without replacement. One ID has one explicit weight."""

    name: str
    count: int
    weights: tuple[tuple[str, int], ...]

    @classmethod
    def parse(cls, name: str, raw: Any, available: set[str]) -> DrawGroup:
        label = f"groups.{identifier(name, 'group name')}"
        data = table(raw, label, {"count", "members", "weights"})
        count = integer(data.get("count"), label + ".count", positive=True)
        ids = _members(data.get("members"), available, label + ".members")
        if count > len(ids):
            raise ValueError(f"{label}: cannot draw {count} distinct candidates from {len(ids)}")
        declared = table(data.get("weights", {}), label + ".weights")
        if unused := set(declared) - set(ids):
            raise ValueError(f"{label}: weights outside group: {sorted(unused)}")
        weights = tuple(
            (key, integer(declared.get(key, 1), f"{label}.{key}", positive=True)) for key in ids
        )
        integer(sum(n for _, n in weights), label + ".total")
        return cls(name, count, weights)

    def manifest(self) -> dict[str, Any]:
        return {
            "members": [key for key, _ in self.weights],
            "count": self.count,
            "weights": dict(self.weights),
        }

    def sample(self, seed: int, stream: int, seats: list[int]) -> tuple[Draw, ...]:
        remaining = dict(self.weights)
        draws = []
        for index in range(self.count):
            # Independent ticket per draw. Changing a group cannot advance any
            # other group's stream, or the identity, deck or policy streams.
            key = digest([ALLOCATION_SCHEMA, "ticket", stream, seed, self.name, index])
            total = sum(remaining.values())
            ticket = Random(key).randrange(total)
            taken = 0
            for general, weight in remaining.items():
                taken += weight
                if ticket < taken:
                    draws.append(Draw(seats.pop(), self.name, total, ticket, general))
                    break
            del remaining[draws[-1].general]
        return tuple(draws)


@dataclass(frozen=True, slots=True)
class Arrangement:
    seed: int
    index: int
    focus_seat: int | None
    roles: tuple[Role, ...] | None
    generals: tuple[str, ...] | None
    draws: tuple[Draw, ...]

    def role_map(self) -> Mapping[PlayerId, Role] | None:
        return None if self.roles is None else _role_map(self.roles)

    def manifest(self) -> dict[str, Any]:
        return {
            "schema": ALLOCATION_SCHEMA,
            "seed": self.seed,
            "index": self.index,
            "focus_seat": self.focus_seat,
            "roles": None if self.roles is None else [role.value for role in self.roles],
            "generals": None if self.generals is None else list(self.generals),
            "draws": [asdict(draw) for draw in self.draws],
        }


@dataclass(frozen=True, slots=True)
class SelectionPlan:
    method: str
    stream: int
    roles: str | tuple[Role, ...]
    focus: str | None
    seat: int | None
    fixed: tuple[tuple[int, str], ...]
    groups: tuple[DrawGroup, ...]
    draft_pool: tuple[str, ...]

    @classmethod
    def parse(cls, raw: Any, eligible: tuple[str, ...]) -> SelectionPlan:
        data = table(
            raw,
            "selection",
            {"method", "stream", "roles", "focus", "seat", "fixed", "groups", "pool", "weights"},
        )
        method = data.get("method", "sample")
        stream = integer(data.get("stream", 0), "selection.stream")
        roles = _role_plan(data.get("roles", "dealt"))
        candidates = set(eligible)
        if method == "draft":
            if incompatible := set(data) - {"method", "stream", "roles", "pool"}:
                raise ValueError(f"private draft cannot override {sorted(incompatible)}")
            pool = _members(data.get("pool", eligible), candidates, "draft pool")
            return cls(method, stream, roles, None, None, (), (), pool)
        if method != "sample":
            raise ValueError("selection.method must be sample or draft")
        fixed: dict[int, str] = {}
        for key, name in table(data.get("fixed", {}), "selection.fixed").items():
            if key not in {str(n) for n in SEATS}:
                raise ValueError(f"invalid fixed seat {key!r}")
            fixed[int(key)] = identifier(name, f"seat {key}")
        focus = None
        seat = None
        if "focus" in data:
            focus = identifier(data["focus"], "selection.focus")
            if data.get("seat", "cycle") != "cycle":
                seat = integer(data["seat"], "selection.seat")
                if seat not in SEATS or seat in fixed:
                    raise ValueError("invalid or occupied focus seat")
        elif "seat" in data:
            raise ValueError("selection.seat requires a focus")
        reserved = list(fixed.values()) + ([focus] if focus is not None else [])
        if len(set(reserved)) != len(reserved) or len(reserved) > 8:
            raise ValueError("duplicate or excess reserved generals")
        if unknown := set(reserved) - candidates:
            raise ValueError(f"reserved generals outside selected packs: {sorted(unknown)}")
        remaining = candidates - set(reserved)
        needed = 8 - len(reserved)
        raw_groups = table(data.get("groups", {}), "groups")
        if "groups" in data:
            if "pool" in data or "weights" in data:
                raise ValueError("specify groups or a single pool, not both")
        elif needed:
            raw_groups = {
                "pool": {
                    "count": needed,
                    "members": data.get("pool", sorted(remaining)),
                    "weights": data.get("weights", {}),
                }
            }
        elif "pool" in data or "weights" in data:
            raise ValueError("no empty seat for the requested pool")
        groups = []
        for name, row in sorted(raw_groups.items()):
            group = DrawGroup.parse(name, row, remaining)
            # Disjoint draws make every declared assignment feasible and let a
            # single-group intervention hold other groups identically fixed.
            remaining.difference_update(key for key, _ in group.weights)
            groups.append(group)
        if sum(group.count for group in groups) != needed:
            raise ValueError(f"group counts must fill exactly {needed} seats")
        return cls(
            method, stream, roles, focus, seat, tuple(sorted(fixed.items())), tuple(groups), ()
        )

    def manifest(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "method": self.method,
            "stream": self.stream,
            "roles": self.roles if isinstance(self.roles, str) else [r.value for r in self.roles],
        }
        if self.method == "draft":
            data["pool"] = list(self.draft_pool)
        else:
            if self.focus is not None:
                data.update(focus=self.focus, seat=self.seat or "cycle")
            data["fixed"] = {str(k): v for k, v in self.fixed}
            data["groups"] = {group.name: group.manifest() for group in self.groups}
        return data

    def arrange(self, seed: int, index: int) -> Arrangement:
        integer(seed, "seed")
        if integer(index, "index") < 0:
            raise ValueError("negative block index")
        assigned = dict(self.fixed)
        free = [n for n in SEATS if n not in assigned]
        rotating = self.focus is not None and self.seat is None
        layer = index // len(free) if rotating else index
        focus_seat = self.seat
        if self.focus is not None:
            focus_seat = self.seat or free[index % len(free)]
            free.remove(focus_seat)
            assigned[focus_seat] = self.focus
        if self.roles == "rotating":
            roles = tuple(rotated_identity_roles(layer).values())
        else:
            roles = None if isinstance(self.roles, str) else self.roles
        if self.method == "draft":
            return Arrangement(seed, index, None, roles, None, ())
        free.sort(key=lambda n: digest([ALLOCATION_SCHEMA, "seat", self.stream, seed, n]))
        draws = tuple(d for g in self.groups for d in g.sample(seed, self.stream, free))
        assigned.update((d.seat, d.general) for d in draws)
        return Arrangement(seed, index, focus_seat, roles, tuple(assigned[n] for n in SEATS), draws)
