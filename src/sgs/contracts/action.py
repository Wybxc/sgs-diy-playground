"""Public, policy-safe descriptions of domain actions.

Descriptions carry stable machine-readable intent, never executable closures,
private predicates, hidden card identities or engine state. They are values in
ChoiceView options and therefore part of the trace schema.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

Json = Any


@dataclass(frozen=True, slots=True)
class ActionView:
    """Immutable action descriptor with ordered, JSON-compatible parameters."""

    kind: str
    parameters: tuple[tuple[str, Json], ...] = ()

    def __post_init__(self) -> None:
        if not self.kind:
            msg = "an action view needs a non-empty kind"
            raise ValueError(msg)
        names = [name for name, _value in self.parameters]
        if len(names) != len(set(names)):
            msg = f"action view {self.kind!r} has duplicate parameter names"
            raise ValueError(msg)
        for name, _value in self.parameters:
            if not isinstance(name, str) or not name:
                msg = "action parameter names must be non-empty strings"
                raise ValueError(msg)

    def get[T](self, name: str, default: T | None = None) -> Json | T | None:
        for key, value in self.parameters:
            if key == name:
                return value
        return default

    def to_dict(self) -> dict[str, Json]:
        return {"kind": self.kind, "parameters": {name: value for name, value in self.parameters}}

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
        return cls(raw_kind, tuple(parameters))
