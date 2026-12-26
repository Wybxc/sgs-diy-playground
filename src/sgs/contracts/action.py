"""Public, policy-safe descriptions of domain actions.

Descriptions carry stable machine-readable intent, never executable closures,
private predicates, hidden card identities or engine state. They are values in
ChoiceView options and therefore part of the trace schema.

Known high-frequency actions use immutable typed subclasses with fixed ``kind``
discriminators (``UseCardActionView``, ``CommitCardActionView`` and
``SelectCardActionView``). Custom rule extensions still use the validated
pure-JSON ``ActionView(kind, parameters)`` form. All nested values are frozen
in memory and thawed into fresh JSON-native copies on access, so sharing an
ActionView cannot leak mutable containers between rule and policy layers.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal, cast

Json = Any
type JsonScalar = bool | int | float | str | None
type FrozenJson = JsonScalar | _FrozenArray | _FrozenObject


@dataclass(frozen=True, slots=True)
class _FrozenArray:
    items: tuple[FrozenJson, ...]


@dataclass(frozen=True, slots=True)
class _FrozenObject:
    items: tuple[tuple[str, FrozenJson], ...]


def _freeze_json(value: Any, *, path: str = "value") -> FrozenJson:
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if not math.isfinite(value):
            msg = f"action parameter {path} must contain finite JSON numbers"
            raise ValueError(msg)
        return value
    if isinstance(value, (list, tuple)):
        return _FrozenArray(
            tuple(_freeze_json(item, path=f"{path}[{index}]") for index, item in enumerate(value))
        )
    if isinstance(value, Mapping):
        items: list[tuple[str, FrozenJson]] = []
        for key, item in value.items():
            if not isinstance(key, str):
                msg = f"action parameter {path} has a non-string JSON key"
                raise ValueError(msg)
            items.append((key, _freeze_json(item, path=f"{path}.{key}")))
        return _FrozenObject(tuple(items))
    msg = f"action parameter {path} is not JSON-compatible: {type(value).__name__}"
    raise ValueError(msg)


def _thaw_json(value: FrozenJson) -> Json:
    if isinstance(value, _FrozenArray):
        return [_thaw_json(item) for item in value.items]
    if isinstance(value, _FrozenObject):
        return {key: _thaw_json(item) for key, item in value.items}
    return value


def _nonempty_str(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        msg = f"{label} must be a non-empty string"
        raise ValueError(msg)
    return value


def _positive_int(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        msg = f"{label} must be a positive integer"
        raise ValueError(msg)
    return value


def _nonnegative_int(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        msg = f"{label} must be a non-negative integer"
        raise ValueError(msg)
    return value


def _optional_skill(value: Any, label: str = "source_skill") -> str | None:
    if value is None:
        return None
    return _nonempty_str(value, label)


def _operation(value: Any) -> Literal["use", "play"]:
    if value not in {"use", "play"}:
        msg = "card action operation must be 'use' or 'play'"
        raise ValueError(msg)
    return cast(Literal["use", "play"], value)


class ActionView:
    """Immutable, JSON-safe action descriptor.

    The generic constructor is the extension path for custom capabilities.
    Built-in action kinds are parsed into typed immutable subclasses by
    :func:`parse_action_view` or :meth:`from_dict`.
    """

    __slots__ = ("_kind", "_parameters")

    def __init__(self, kind: str, parameters: Sequence[tuple[str, Json]] = ()) -> None:
        kind = _nonempty_str(kind, "action view kind")
        if isinstance(parameters, (str, bytes)):
            msg = "action parameters must be a sequence of name/value pairs"
            raise ValueError(msg)
        try:
            pairs = tuple(parameters)
        except TypeError as error:
            msg = "action parameters must be a sequence of name/value pairs"
            raise ValueError(msg) from error
        names: list[str] = []
        frozen: list[tuple[str, FrozenJson]] = []
        for pair in pairs:
            if not isinstance(pair, tuple) or len(pair) != 2:
                msg = "action parameters must be (name, value) tuples"
                raise ValueError(msg)
            name, value = pair
            if not isinstance(name, str) or not name:
                msg = "action parameter names must be non-empty strings"
                raise ValueError(msg)
            names.append(name)
            frozen.append((name, _freeze_json(value, path=name)))
        if len(names) != len(set(names)):
            msg = f"action view {kind!r} has duplicate parameter names"
            raise ValueError(msg)
        object.__setattr__(self, "_kind", kind)
        object.__setattr__(self, "_parameters", _FrozenObject(tuple(frozen)))

    def __setattr__(self, name: str, value: Any) -> None:
        del value
        msg = f"action view is immutable; cannot assign {name!r}"
        raise AttributeError(msg)

    @property
    def kind(self) -> str:
        kind: str = self._kind
        return kind

    @property
    def parameters(self) -> tuple[tuple[str, Json], ...]:
        """Return fresh JSON-native parameter pairs without sharing containers."""

        return tuple((name, _thaw_json(value)) for name, value in self._parameters.items)

    def get[T](self, name: str, default: T | None = None) -> Json | T | None:
        for key, value in self._parameters.items:
            if key == name:
                return _thaw_json(value)
        return default

    def to_dict(self) -> dict[str, Json]:
        return {
            "kind": self.kind,
            "parameters": {name: _thaw_json(value) for name, value in self._parameters.items},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> ActionView:
        raw_kind = data.get("kind")
        raw_parameters = data.get("parameters")
        if not isinstance(raw_kind, str) or not raw_kind:
            msg = "action view kind must be a non-empty string"
            raise ValueError(msg)
        if not isinstance(raw_parameters, dict):
            msg = "action view parameters must be a mapping"
            raise ValueError(msg)
        parameters: list[tuple[str, Json]] = []
        for name, value in raw_parameters.items():
            if not isinstance(name, str) or not name:
                msg = "action parameter names must be non-empty strings"
                raise ValueError(msg)
            parameters.append((name, value))
        return parse_action_view(ActionView(raw_kind, tuple(parameters)))

    def typed(self) -> ActionView:
        """Parse a built-in kind into its immutable typed subclass."""

        return parse_action_view(self)

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, ActionView):
            return NotImplemented
        return self.kind == other.kind and self._parameters == other._parameters

    def __hash__(self) -> int:
        return hash((self.kind, self._parameters))

    def __repr__(self) -> str:
        return f"{type(self).__name__}(kind={self.kind!r}, parameters={self.parameters!r})"


@dataclass(frozen=True, slots=True)
class CardFaceView:
    """Effective, policy-visible face of one card (no physical identity)."""

    name: str
    suit: str
    rank: int

    def __post_init__(self) -> None:
        _nonempty_str(self.name, "card-face name")
        if self.suit not in {"spade", "heart", "club", "diamond"}:
            raise ValueError("card-face suit must be spade/heart/club/diamond")
        if (
            isinstance(self.rank, bool)
            or not isinstance(self.rank, int)
            or not 1 <= self.rank <= 13
        ):
            raise ValueError("card-face rank must be an integer from 1 to 13")

    def to_dict(self) -> dict[str, Json]:
        return {"name": self.name, "suit": self.suit, "rank": self.rank}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> CardFaceView:
        if set(data) != {"name", "suit", "rank"}:
            raise ValueError("card face must contain exactly name, suit and rank")
        return cls(str(data["name"]), str(data["suit"]), data["rank"])


@dataclass(frozen=True, slots=True)
class MaterialView:
    """One material the actor can see and legally supply for this action."""

    id: int
    name: str
    suit: str
    rank: int
    zone: str | None = None

    def __post_init__(self) -> None:
        _positive_int(self.id, "material id")
        _nonempty_str(self.name, "material name")
        if self.suit not in {"spade", "heart", "club", "diamond"}:
            raise ValueError("material suit must be spade/heart/club/diamond")
        if (
            isinstance(self.rank, bool)
            or not isinstance(self.rank, int)
            or not 1 <= self.rank <= 13
        ):
            raise ValueError("material rank must be an integer from 1 to 13")
        if self.zone is not None:
            _nonempty_str(self.zone, "material zone")

    def to_dict(self) -> dict[str, Json]:
        data: dict[str, Json] = {
            "id": self.id,
            "name": self.name,
            "suit": self.suit,
            "rank": self.rank,
        }
        if self.zone is not None:
            data["zone"] = self.zone
        return data

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> MaterialView:
        allowed = {"id", "name", "suit", "rank", "zone"}
        if not {"id", "name", "suit", "rank"} <= set(data) or not set(data) <= allowed:
            raise ValueError("material view has invalid fields")
        return cls(
            id=_positive_int(data["id"], "material id"),
            name=_nonempty_str(data["name"], "material name"),
            suit=str(data["suit"]),
            rank=data["rank"],
            zone=None if data.get("zone") is None else str(data["zone"]),
        )


def _params(view: ActionView) -> dict[str, Json]:
    return {name: _thaw_json(value) for name, value in view._parameters.items}


def _check_keys(
    params: Mapping[str, Any], *, required: set[str], optional: set[str] | None = None
) -> None:
    allowed_optional = set() if optional is None else optional
    missing = required - set(params)
    extra = set(params) - required - allowed_optional
    if missing or extra:
        msg = (
            "action parameters do not match the typed schema: "
            f"missing {sorted(missing)!r}, unexpected {sorted(extra)!r}"
        )
        raise ValueError(msg)


def _int_list(value: Any, label: str) -> tuple[int, ...]:
    if not isinstance(value, list):
        msg = f"{label} must be a JSON array"
        raise ValueError(msg)
    return tuple(_positive_int(item, label) for item in value)


def _material_list(value: Any) -> tuple[MaterialView, ...]:
    if not isinstance(value, list):
        raise ValueError("materials must be a JSON array")
    if any(not isinstance(item, dict) for item in value):
        raise ValueError("each material must be a JSON object")
    return tuple(MaterialView.from_dict(item) for item in value)


class UseCardActionView(ActionView):
    """Typed immutable view for one logical card use or play."""

    __slots__ = (
        "materials",
        "name",
        "operation",
        "selections",
        "source_equipment",
        "source_instance",
        "source_skill",
        "targets",
        "user",
        "waivers",
    )
    KIND = "use_card"

    def __init__(
        self,
        *,
        user: int,
        name: str,
        operation: Literal["use", "play"],
        materials: tuple[MaterialView, ...],
        targets: tuple[int, ...],
        selections: tuple[int, ...],
        source_skill: str | None,
        source_instance: int | None,
        waivers: tuple[str, ...],
        source_equipment: int | None = None,
    ) -> None:
        user = _positive_int(user, "use-card user")
        name = _nonempty_str(name, "use-card name")
        operation = _operation(operation)
        if not isinstance(materials, tuple) or any(
            not isinstance(item, MaterialView) for item in materials
        ):
            raise ValueError("materials must be a tuple of MaterialView")
        for label, values in (("targets", targets), ("selections", selections)):
            if not isinstance(values, tuple) or any(
                isinstance(item, bool) or not isinstance(item, int) or item <= 0 for item in values
            ):
                raise ValueError(f"use-card {label} must be positive integer tuples")
        source_skill = _optional_skill(source_skill)
        if source_instance is not None:
            source_instance = _nonnegative_int(source_instance, "source_instance")
        if source_equipment is not None:
            source_equipment = _positive_int(source_equipment, "source_equipment")
            if source_skill is not None or source_instance is not None:
                raise ValueError("source_equipment cannot combine with a skill source")
        if not isinstance(waivers, tuple) or any(
            not isinstance(item, str) or not item for item in waivers
        ):
            raise ValueError("waivers must be non-empty string tuples")
        parameters: list[tuple[str, Json]] = [
            ("user", user),
            ("name", name),
            ("operation", operation),
            ("materials", [item.to_dict() for item in materials]),
            ("targets", list(targets)),
            ("selections", list(selections)),
            ("source_skill", source_skill),
            ("source_instance", source_instance),
        ]
        if source_equipment is not None:
            parameters.append(("source_equipment", source_equipment))
        parameters.append(("waivers", list(waivers)))
        super().__init__(self.KIND, tuple(parameters))
        object.__setattr__(self, "user", user)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "operation", operation)
        object.__setattr__(self, "materials", materials)
        object.__setattr__(self, "targets", targets)
        object.__setattr__(self, "selections", selections)
        object.__setattr__(self, "source_skill", source_skill)
        object.__setattr__(self, "source_instance", source_instance)
        object.__setattr__(self, "source_equipment", source_equipment)
        object.__setattr__(self, "waivers", waivers)

    @classmethod
    def _parse(cls, view: ActionView) -> UseCardActionView:
        params = _params(view)
        _check_keys(
            params,
            required={
                "user",
                "name",
                "operation",
                "materials",
                "targets",
                "selections",
                "source_skill",
                "source_instance",
                "waivers",
            },
            optional={"source_equipment"},
        )
        raw_skill = params["source_skill"]
        raw_instance = params["source_instance"]
        raw_equipment = params.get("source_equipment")
        raw_waivers = params["waivers"]
        if not isinstance(raw_waivers, list) or any(
            not isinstance(item, str) or not item for item in raw_waivers
        ):
            raise ValueError("waivers must be a non-empty string array")
        source_instance = (
            None if raw_instance is None else _nonnegative_int(raw_instance, "source_instance")
        )
        return cls(
            user=_positive_int(params["user"], "use-card user"),
            name=_nonempty_str(params["name"], "use-card name"),
            operation=_operation(params["operation"]),
            materials=_material_list(params["materials"]),
            targets=_int_list(params["targets"], "targets"),
            selections=_int_list(params["selections"], "selections"),
            source_skill=_optional_skill(raw_skill),
            source_instance=source_instance,
            source_equipment=None
            if raw_equipment is None
            else _positive_int(raw_equipment, "source_equipment"),
            waivers=tuple(raw_waivers),
        )


@dataclass(frozen=True, slots=True)
class SelfResourceStep:
    """One public, fixed, owner-only operation. It may never be reached."""

    kind: Literal["lose_health", "draw_cards"]
    amount: int

    def __post_init__(self) -> None:
        if self.kind not in ("lose_health", "draw_cards"):
            raise ValueError(f"unknown self resource step {self.kind!r}")
        _positive_int(self.amount, f"{self.kind} amount")

    def to_dict(self) -> dict[str, Json]:
        return {"kind": self.kind, "amount": self.amount}

    @classmethod
    def from_dict(cls, data: Json) -> SelfResourceStep:
        if not isinstance(data, dict) or set(data) != {"kind", "amount"}:
            raise ValueError("a self resource step requires only kind and amount")
        kind = data["kind"]
        if kind not in ("lose_health", "draw_cards"):
            raise ValueError(f"unknown self resource step {kind!r}")
        return cls(kind, _positive_int(data["amount"], f"{kind} amount"))


class UseActiveActionView(ActionView):
    """Typed view for selecting one currently eligible active-skill offer."""

    __slots__ = ("instance", "offer_key", "player", "skill", "steps")
    KIND = "use_active"

    def __init__(
        self,
        *,
        player: int,
        skill: str,
        instance: int,
        offer_key: str,
        steps: tuple[SelfResourceStep, ...] = (),
    ) -> None:
        player = _positive_int(player, "active-action player")
        skill = _nonempty_str(skill, "active-action skill")
        instance = _nonnegative_int(instance, "active-action instance")
        offer_key = _nonempty_str(offer_key, "active-action offer_key")
        if not isinstance(steps, tuple) or any(
            type(step) is not SelfResourceStep for step in steps
        ):
            raise ValueError("active steps must be an immutable tuple of SelfResourceStep")
        parameters: list[tuple[str, Json]] = [
            ("player", player),
            ("skill", skill),
            ("instance", instance),
            ("offer_key", offer_key),
        ]
        if steps:
            parameters.append(("steps", [step.to_dict() for step in steps]))
        super().__init__(self.KIND, parameters)
        object.__setattr__(self, "steps", steps)
        object.__setattr__(self, "player", player)
        object.__setattr__(self, "skill", skill)
        object.__setattr__(self, "instance", instance)
        object.__setattr__(self, "offer_key", offer_key)

    @classmethod
    def _parse(cls, view: ActionView) -> UseActiveActionView:
        params = _params(view)
        _check_keys(
            params, required={"player", "skill", "instance", "offer_key"}, optional={"steps"}
        )
        steps = params.get("steps", [])
        if not isinstance(steps, list) or ("steps" in params and not steps):
            raise ValueError("active steps must be a non-empty array when provided")
        return cls(
            player=_positive_int(params["player"], "active-action player"),
            skill=_nonempty_str(params["skill"], "active-action skill"),
            instance=_nonnegative_int(params["instance"], "active-action instance"),
            offer_key=_nonempty_str(params["offer_key"], "active-action offer_key"),
            steps=tuple(SelfResourceStep.from_dict(step) for step in steps),
        )


@dataclass(frozen=True, slots=True)
class ResponseProgress:
    """The current consecutive payment run, including this opportunity.

    Other routes indicate a public capability such as a judgment offer or
    declared assistance. No assertion about another player's hand is made.
    """

    required: int
    completed: int
    other_routes: bool = False

    def __post_init__(self) -> None:
        _positive_int(self.required, "response required")
        _nonnegative_int(self.completed, "response completed")
        if self.completed >= self.required:
            raise ValueError("a response opportunity must have an unpaid remainder")
        if not isinstance(self.other_routes, bool):
            raise ValueError("response other_routes must be boolean")

    @property
    def remaining(self) -> int:
        return self.required - self.completed

    def to_dict(self) -> dict[str, Json]:
        return {
            "required": self.required,
            "completed": self.completed,
            "other_routes": self.other_routes,
        }

    @classmethod
    def from_dict(cls, data: Any) -> ResponseProgress:
        if not isinstance(data, dict) or set(data) != {"required", "completed", "other_routes"}:
            raise ValueError("response_progress has invalid fields")
        return cls(data["required"], data["completed"], data["other_routes"])


class CommitCardActionView(ActionView):
    """Typed view for committing a physical or converted card.

    The legacy minimal shape from ``CommitCard.describe`` has no material
    detail. A response-card offer may extend it with known material faces,
    purpose, beneficiary, the public ``source_player`` whose pending action is
    being answered, and ``response_to`` (that pending action's public logical
    card name) and use_target (the declared recipient of an ensuing USE),
    while preserving the same wire discriminator. New causal
    fields are optional so older minimal and extended views still parse.
    """

    __slots__ = (
        "beneficiary",
        "material_count",
        "materials",
        "name",
        "operation",
        "player",
        "purpose",
        "response_progress",
        "response_to",
        "source_equipment",
        "source_instance",
        "source_player",
        "source_skill",
        "use_target",
        "virtual",
    )
    KIND = "commit_card"

    def __init__(
        self,
        *,
        player: int,
        name: str,
        operation: Literal["use", "play"],
        material_count: int,
        virtual: bool,
        source_skill: str | None,
        source_instance: int | None,
        source_equipment: int | None = None,
        materials: tuple[MaterialView, ...] | None = None,
        purpose: str | None = None,
        beneficiary: int | None = None,
        use_target: int | None = None,
        source_player: int | None = None,
        response_to: str | None = None,
        response_progress: ResponseProgress | None = None,
    ) -> None:
        player = _positive_int(player, "commit-card player")
        name = _nonempty_str(name, "commit-card name")
        operation = _operation(operation)
        material_count = _nonnegative_int(material_count, "material_count")
        if not isinstance(virtual, bool):
            raise ValueError("virtual must be a bool")
        source_skill = _optional_skill(source_skill)
        if source_instance is not None:
            source_instance = _nonnegative_int(source_instance, "source_instance")
        if source_equipment is not None:
            source_equipment = _positive_int(source_equipment, "source_equipment")
            if source_skill is not None or source_instance is not None:
                raise ValueError("source_equipment cannot combine with a skill source")
        if materials is not None:
            if not isinstance(materials, tuple) or any(
                not isinstance(item, MaterialView) for item in materials
            ):
                raise ValueError("materials must be a tuple of MaterialView")
            if len(materials) != material_count:
                raise ValueError("materials length must equal material_count")
        if purpose is not None:
            purpose = _nonempty_str(purpose, "purpose")
        if use_target is not None:
            use_target = _positive_int(use_target, "use_target")
        if beneficiary is not None:
            beneficiary = _positive_int(beneficiary, "beneficiary")
        if source_player is not None:
            source_player = _positive_int(source_player, "source_player")
        if response_progress is not None and (
            not isinstance(response_progress, ResponseProgress)
            or purpose is None
            or beneficiary is None
            or operation != "play"
        ):
            raise ValueError("response_progress requires a typed play response and beneficiary")
        if response_to is not None:
            response_to = _nonempty_str(response_to, "response_to")
        if (
            purpose is not None
            or beneficiary is not None
            or use_target is not None
            or source_player is not None
            or response_to is not None
        ) and materials is None:
            raise ValueError("extended commit-card fields require materials")
        parameters: list[tuple[str, Json]] = [
            ("player", player),
            ("name", name),
            ("operation", operation),
            ("material_count", material_count),
        ]
        if materials is not None:
            parameters.append(("materials", [item.to_dict() for item in materials]))
        parameters.extend(
            (
                ("virtual", virtual),
                ("source_skill", source_skill),
                ("source_instance", source_instance),
            )
        )
        if source_equipment is not None:
            parameters.append(("source_equipment", source_equipment))
        if purpose is not None:
            parameters.append(("purpose", purpose))
        if beneficiary is not None:
            parameters.append(("beneficiary", beneficiary))
        if use_target is not None:
            parameters.append(("use_target", use_target))
        if source_player is not None:
            parameters.append(("source_player", source_player))
        if response_to is not None:
            parameters.append(("response_to", response_to))
        if response_progress is not None:
            parameters.append(("response_progress", response_progress.to_dict()))
        super().__init__(self.KIND, tuple(parameters))
        object.__setattr__(self, "player", player)
        object.__setattr__(self, "name", name)
        object.__setattr__(self, "operation", operation)
        object.__setattr__(self, "material_count", material_count)
        object.__setattr__(self, "materials", materials)
        object.__setattr__(self, "virtual", virtual)
        object.__setattr__(self, "source_skill", source_skill)
        object.__setattr__(self, "source_instance", source_instance)
        object.__setattr__(self, "source_equipment", source_equipment)
        object.__setattr__(self, "purpose", purpose)
        object.__setattr__(self, "beneficiary", beneficiary)
        object.__setattr__(self, "use_target", use_target)
        object.__setattr__(self, "source_player", source_player)
        object.__setattr__(self, "response_to", response_to)
        object.__setattr__(self, "response_progress", response_progress)

    @classmethod
    def _parse(cls, view: ActionView) -> CommitCardActionView:
        params = _params(view)
        _check_keys(
            params,
            required={
                "player",
                "name",
                "operation",
                "material_count",
                "virtual",
                "source_skill",
                "source_instance",
            },
            optional={
                "materials",
                "purpose",
                "beneficiary",
                "use_target",
                "source_player",
                "response_to",
                "response_progress",
                "source_equipment",
            },
        )
        materials = _material_list(params["materials"]) if "materials" in params else None
        raw_skill = params["source_skill"]
        raw_instance = params["source_instance"]
        raw_equipment = params.get("source_equipment")
        source_instance = (
            None if raw_instance is None else _nonnegative_int(raw_instance, "source_instance")
        )
        raw_purpose = params.get("purpose")
        raw_beneficiary = params.get("beneficiary")
        raw_source_player = params.get("source_player")
        raw_response_to = params.get("response_to")
        return cls(
            player=_positive_int(params["player"], "commit-card player"),
            name=_nonempty_str(params["name"], "commit-card name"),
            operation=_operation(params["operation"]),
            material_count=_nonnegative_int(params["material_count"], "material_count"),
            materials=materials,
            virtual=params["virtual"],
            source_skill=_optional_skill(raw_skill),
            source_instance=source_instance,
            source_equipment=None
            if raw_equipment is None
            else _positive_int(raw_equipment, "source_equipment"),
            purpose=None if raw_purpose is None else _nonempty_str(raw_purpose, "purpose"),
            beneficiary=None
            if raw_beneficiary is None
            else _positive_int(raw_beneficiary, "beneficiary"),
            use_target=params.get("use_target"),
            source_player=None
            if raw_source_player is None
            else _positive_int(raw_source_player, "source_player"),
            response_to=None
            if raw_response_to is None
            else _nonempty_str(raw_response_to, "response_to"),
            response_progress=ResponseProgress.from_dict(params["response_progress"])
            if "response_progress" in params
            else None,
        )


class SelectCardActionView(ActionView):
    """Typed view for choosing a visible or hidden card."""

    __slots__ = ("card", "intent", "visibility", "zone")
    KIND = "select_card"

    def __init__(
        self,
        *,
        visibility: Literal["own", "public", "hidden"],
        zone: str | None,
        intent: str,
        card: CardFaceView | None,
    ) -> None:
        if visibility not in {"own", "public", "hidden"}:
            raise ValueError("select-card visibility must be own/public/hidden")
        if zone is not None:
            zone = _nonempty_str(zone, "select-card zone")
        intent = _nonempty_str(intent, "select-card intent")
        if visibility == "hidden":
            if card is not None:
                raise ValueError("hidden select-card views cannot carry a card face")
        elif not isinstance(card, CardFaceView):
            raise ValueError("visible select-card views require a CardFaceView")
        super().__init__(
            self.KIND,
            (
                ("visibility", visibility),
                ("zone", zone),
                ("intent", intent),
                ("card", None if card is None else card.to_dict()),
            ),
        )
        object.__setattr__(self, "visibility", visibility)
        object.__setattr__(self, "zone", zone)
        object.__setattr__(self, "intent", intent)
        object.__setattr__(self, "card", card)

    @classmethod
    def _parse(cls, view: ActionView) -> SelectCardActionView:
        params = _params(view)
        _check_keys(params, required={"visibility", "zone", "intent", "card"})
        visibility = params["visibility"]
        if visibility not in {"own", "public", "hidden"}:
            raise ValueError("select-card visibility must be own/public/hidden")
        raw_zone = params["zone"]
        zone = None if raw_zone is None else _nonempty_str(raw_zone, "select-card zone")
        raw_card = params["card"]
        if raw_card is None:
            card = None
        elif isinstance(raw_card, dict):
            card = CardFaceView.from_dict(raw_card)
        else:
            raise ValueError("select-card card must be an object or null")
        return cls(
            visibility=cast(Literal["own", "public", "hidden"], visibility),
            zone=zone,
            intent=_nonempty_str(params["intent"], "select-card intent"),
            card=card,
        )


def parse_action_view(view: ActionView) -> ActionView:
    """Return a validated typed subclass for built-in kinds or the generic view."""

    if not isinstance(view, ActionView):
        msg = f"expected ActionView, got {type(view).__name__}"
        raise TypeError(msg)
    if isinstance(
        view,
        (UseCardActionView, UseActiveActionView, CommitCardActionView, SelectCardActionView),
    ):
        return view
    if view.kind == UseCardActionView.KIND:
        return UseCardActionView._parse(view)
    if view.kind == UseActiveActionView.KIND:
        return UseActiveActionView._parse(view)
    if view.kind == CommitCardActionView.KIND:
        return CommitCardActionView._parse(view)
    if view.kind == SelectCardActionView.KIND:
        return SelectCardActionView._parse(view)
    return view


__all__ = [
    "ActionView",
    "CardFaceView",
    "CommitCardActionView",
    "FrozenJson",
    "Json",
    "JsonScalar",
    "MaterialView",
    "ResponseProgress",
    "SelectCardActionView",
    "SelfResourceStep",
    "UseActiveActionView",
    "UseCardActionView",
    "parse_action_view",
]
