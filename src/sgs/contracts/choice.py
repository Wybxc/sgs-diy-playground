from __future__ import annotations

import itertools
import math
import random
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any, Literal

from sgs.effects import ChoiceUnavailableError, InvalidSelectionError

from .action import ActionView

CHOSEN = "chosen"
LEGAL_COMPLETION_LIMIT = 4096

type ChoicePropertyValue = bool | int | float | str | None


@dataclass(frozen=True, slots=True)
class ChoicePropertyView:
    """One immutable scalar property exposed with a visible option."""

    name: str
    value: ChoicePropertyValue

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("choice property name must be a non-empty string")
        if not (
            self.value is None
            or isinstance(self.value, (bool, int, str))
            or (isinstance(self.value, float) and math.isfinite(self.value))
        ):
            raise ValueError("choice property values must be finite JSON scalars")


@dataclass(frozen=True, slots=True)
class SamePropertyConstraint:
    """Public relation: all selected options share one public property value."""

    property: str

    def __post_init__(self) -> None:
        if not isinstance(self.property, str) or not self.property.strip():
            raise ValueError("same-property constraint needs a non-empty property name")

    def to_dict(self) -> dict[str, str]:
        return {"kind": "same_property", "property": self.property}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SamePropertyConstraint:
        if set(data) != {"kind", "property"} or data.get("kind") != "same_property":
            raise ValueError("unknown choice constraint view")
        raw_property = data.get("property")
        if not isinstance(raw_property, str):
            raise ValueError("same-property constraint property must be a string")
        return cls(raw_property)


@dataclass(frozen=True)
class OptionView:
    """One policy-visible option.

    ``handle`` is scoped to a single decision and deliberately reveals nothing
    about the internal value. A hidden card and a public card use the same
    token shape; only the rule pack decides what ``label`` and ``detail`` show.
    """

    handle: str
    label: str
    detail: str = ""
    action: ActionView | None = None
    properties: tuple[ChoicePropertyView, ...] = ()


@dataclass(frozen=True)
class ChoiceView:
    """Policy-visible structure of a decision."""

    kind: Literal["options", "optional", "subset", "product"]
    prompt: str
    options: tuple[OptionView, ...] = ()
    children: tuple[ChoiceView, ...] = ()
    minimum: int = 0
    maximum: int | None = None
    constraints: tuple[SamePropertyConstraint, ...] = ()
    opaque_constraints: bool = False


@dataclass(frozen=True)
class Selection:
    """A serialisable answer expressed only with handles and structure."""

    kind: Literal["option", "none", "some", "list", "tuple", "legal"]
    handle: str | None = None
    items: tuple[Selection, ...] = ()


def pick(handle: str) -> Selection:
    return Selection("option", handle=handle)


def legal_selection() -> Selection:
    """Explicitly request one rule-side legal completion without seeing predicates."""

    return Selection("legal")


@dataclass(frozen=True)
class ChoiceOption[T]:
    label: str
    value: T
    detail: str = ""
    # Public semantics may be supplied independently of the private value.
    action: ActionView | None = None
    properties: tuple[ChoicePropertyView, ...] = ()


class HandleTable:
    """Rule-side map from decision-scoped tokens back to internal values."""

    def __init__(self, decision_prefix: str) -> None:
        self._decision_prefix = decision_prefix
        self._values: dict[str, tuple[str, Any]] = {}

    def add(self, path: str, index: int, value: Any) -> str:
        handle = f"{self._decision_prefix}:{path}:{index}"
        if handle in self._values:
            msg = f"duplicate option handle for path {path!r}"
            raise InvalidSelectionError(msg)
        self._values[handle] = (path, value)
        return handle

    def resolve(self, handle: str, path: str) -> Any:
        entry = self._values.get(handle)
        if entry is None or entry[0] != path:
            msg = f"handle {handle!r} is not an option of this decision position"
            raise InvalidSelectionError(msg)
        return entry[1]


class Choice[T]:
    """Rule-side decision space.

    Building a view only enumerates the options of each node. Combinations are
    produced lazily by the policy and are never materialised into the view.
    """

    prompt: str

    def build_view(self, handles: HandleTable, path: str) -> ChoiceView:
        raise NotImplementedError

    def decode(self, selection: Selection, handles: HandleTable, path: str) -> T:
        raise NotImplementedError

    def iter_values(self) -> Iterator[T]:
        raise NotImplementedError

    def sample(self, rng: random.Random) -> T:
        raise NotImplementedError

    def decode_legal(self) -> T:
        """Resolve an explicit ``Selection('legal')`` contract when supported."""

        msg = f"choice {self.prompt!r} does not offer legal completion fallback"
        raise InvalidSelectionError(msg)


class Options[T](Choice[T]):
    def __init__(self, prompt: str, items: tuple[ChoiceOption[T], ...]) -> None:
        if not items:
            msg = "a choice must offer at least one option"
            raise ValueError(msg)
        self.prompt = prompt
        self.items = items

    def build_view(self, handles: HandleTable, path: str) -> ChoiceView:
        visible = tuple(
            OptionView(
                handle=handles.add(path, index, item.value),
                label=item.label,
                detail=item.detail,
                action=item.action,
                properties=item.properties,
            )
            for index, item in enumerate(self.items)
        )
        return ChoiceView("options", self.prompt, options=visible)

    def decode(self, selection: Selection, handles: HandleTable, path: str) -> T:
        if selection.kind != "option" or selection.handle is None or selection.items:
            msg = f"expected one option for {self.prompt!r}"
            raise InvalidSelectionError(msg)
        value: T = handles.resolve(selection.handle, path)
        return value

    def iter_values(self) -> Iterator[T]:
        for item in self.items:
            yield item.value

    def sample(self, rng: random.Random) -> T:
        return rng.choice(self.items).value


class Optional[T](Choice[T | None]):
    def __init__(self, prompt: str, inner: Choice[T]) -> None:
        self.prompt = prompt
        self.inner = inner

    def build_view(self, handles: HandleTable, path: str) -> ChoiceView:
        return ChoiceView(
            "optional",
            self.prompt,
            children=(self.inner.build_view(handles, f"{path}.some"),),
        )

    def decode(self, selection: Selection, handles: HandleTable, path: str) -> T | None:
        if selection.kind == "legal":
            if selection.handle is None and not selection.items:
                return self.inner.decode_legal()
            msg = "legal completion does not take a handle or nested items"
            raise InvalidSelectionError(msg)
        if selection.kind == "none" and selection.handle is None and not selection.items:
            return None
        if selection.kind == "some" and len(selection.items) == 1:
            return self.inner.decode(selection.items[0], handles, f"{path}.some")
        msg = f"expected none or one answer for {self.prompt!r}"
        raise InvalidSelectionError(msg)

    def iter_values(self) -> Iterator[T | None]:
        yield None
        yield from self.inner.iter_values()

    def sample(self, rng: random.Random) -> T | None:
        if rng.random() < 0.5:
            return None
        return self.inner.sample(rng)


class Subset[T](Choice[tuple[T, ...]]):
    def __init__(self, prompt: str, inner: Options[T], *, minimum: int, maximum: int) -> None:
        size = len(inner.items)
        if minimum < 0 or maximum < minimum or maximum > size:
            msg = f"invalid subset bounds [{minimum}, {maximum}] for {size} options"
            raise ValueError(msg)
        self.prompt = prompt
        self.inner = inner
        self.minimum = minimum
        self.maximum = maximum

    def build_view(self, handles: HandleTable, path: str) -> ChoiceView:
        inner = self.inner.build_view(handles, f"{path}.items")
        return ChoiceView(
            "subset",
            self.prompt,
            options=inner.options,
            minimum=self.minimum,
            maximum=self.maximum,
        )

    def decode(self, selection: Selection, handles: HandleTable, path: str) -> tuple[T, ...]:
        item_path = f"{path}.items"
        if selection.kind != "list" or selection.handle is not None:
            msg = f"expected a list of options for {self.prompt!r}"
            raise InvalidSelectionError(msg)
        count = len(selection.items)
        if count < self.minimum or count > self.maximum:
            msg = f"selected {count} options, allowed {self.minimum}..{self.maximum}"
            raise InvalidSelectionError(msg)
        chosen_values: list[T] = []
        seen: set[str] = set()
        for item in selection.items:
            value: T = self.inner.decode(item, handles, item_path)
            handle = item.handle
            if handle is None:
                msg = "a subset item must select an option handle"
                raise InvalidSelectionError(msg)
            if handle in seen:
                msg = "the same option was selected more than once"
                raise InvalidSelectionError(msg)
            seen.add(handle)
            chosen_values.append(value)
        return tuple(chosen_values)

    def iter_values(self) -> Iterator[tuple[T, ...]]:
        items = self.inner.items
        for count in range(self.minimum, self.maximum + 1):
            for combination in itertools.combinations(items, count):
                yield tuple(item.value for item in combination)

    def sample(self, rng: random.Random) -> tuple[T, ...]:
        count = rng.randint(self.minimum, self.maximum)
        picked = rng.sample(self.inner.items, count)
        return tuple(item.value for item in picked)


class Product(Choice[tuple[Any, ...]]):
    def __init__(self, prompt: str, children: tuple[Choice[Any], ...]) -> None:
        if not children:
            msg = "a product needs at least one child choice"
            raise ValueError(msg)
        self.prompt = prompt
        self.children = children

    def build_view(self, handles: HandleTable, path: str) -> ChoiceView:
        return ChoiceView(
            "product",
            self.prompt,
            children=tuple(
                child.build_view(handles, f"{path}.{index}")
                for index, child in enumerate(self.children)
            ),
        )

    def decode(self, selection: Selection, handles: HandleTable, path: str) -> tuple[Any, ...]:
        if selection.kind != "tuple" or selection.handle is not None:
            msg = f"expected a tuple of answers for {self.prompt!r}"
            raise InvalidSelectionError(msg)
        if len(selection.items) != len(self.children):
            msg = f"expected {len(self.children)} answers for {self.prompt!r}"
            raise InvalidSelectionError(msg)
        return tuple(
            child.decode(item, handles, f"{path}.{index}")
            for index, (child, item) in enumerate(zip(self.children, selection.items, strict=True))
        )

    def iter_values(self) -> Iterator[tuple[Any, ...]]:
        for parts in itertools.product(*(child.iter_values() for child in self.children)):
            yield tuple(parts)

    def sample(self, rng: random.Random) -> tuple[Any, ...]:
        return tuple(child.sample(rng) for child in self.children)


class Filtered[T](Choice[T]):
    """Narrows a choice on the rule side with public and/or opaque constraints."""

    def __init__(
        self,
        prompt: str,
        inner: Choice[T],
        predicate: Callable[[T], bool] | None = None,
        *,
        reason: str = "the selection is not allowed here",
        public_constraints: tuple[SamePropertyConstraint, ...] = (),
        opaque: bool = False,
        property_lookup: Callable[[T], tuple[ChoicePropertyView, ...]] | None = None,
    ) -> None:
        self.prompt = prompt
        self.inner = inner
        self.predicate = predicate
        self.reason = reason
        self.public_constraints = public_constraints
        self.opaque = opaque or predicate is not None
        self._property_lookup = property_lookup
        if public_constraints and property_lookup is None:
            raise ValueError("public constraints require a property lookup")

    def build_view(self, handles: HandleTable, path: str) -> ChoiceView:
        inner = self.inner.build_view(handles, f"{path}.filtered")
        # The public view keeps the original prompt; predicates stay private
        # while public property relations are serialisable constraints.
        return ChoiceView(
            inner.kind,
            self.prompt,
            options=inner.options,
            children=inner.children,
            minimum=inner.minimum,
            maximum=inner.maximum,
            constraints=self.public_constraints,
            opaque_constraints=self.opaque,
        )

    def decode(self, selection: Selection, handles: HandleTable, path: str) -> T:
        if selection.kind == "legal":
            if selection.handle is None and not selection.items:
                return self.decode_legal()
            msg = "legal completion does not take a handle or nested items"
            raise InvalidSelectionError(msg)
        value = self.inner.decode(selection, handles, f"{path}.filtered")
        self._check_public(value)
        if self.predicate is not None and not self.predicate(value):
            raise InvalidSelectionError(self.reason)
        return value

    def decode_legal(self) -> T:
        iterator = self.inner.iter_values()
        for _ in range(LEGAL_COMPLETION_LIMIT):
            try:
                value = next(iterator)
            except StopIteration:
                msg = f"choice {self.prompt!r} has no legal completion"
                raise ChoiceUnavailableError(msg) from None
            if self._accepts(value):
                return value
        msg = (
            f"legal completion for {self.prompt!r} was not found within "
            f"{LEGAL_COMPLETION_LIMIT} combinations"
        )
        raise ChoiceUnavailableError(msg)

    def _selected_properties(self, value: T) -> tuple[ChoicePropertyView, ...]:
        if self._property_lookup is None:
            msg = f"choice {self.prompt!r} has no public property lookup"
            raise ChoiceUnavailableError(msg)
        return self._property_lookup(value)

    def _check_public(self, value: T) -> None:
        if not self.public_constraints:
            return
        properties = self._selected_properties(value)
        for constraint in self.public_constraints:
            values = [item.value for item in properties if item.name == constraint.property]
            if not values:
                msg = (
                    f"choice {self.prompt!r} candidate is missing public property "
                    f"{constraint.property!r}"
                )
                raise ChoiceUnavailableError(msg)
            if len(set(values)) > 1:
                msg = f"selected values do not share public property {constraint.property!r}"
                raise InvalidSelectionError(msg)

    def _accepts(self, value: T) -> bool:
        if self.public_constraints:
            properties = self._selected_properties(value)
            for constraint in self.public_constraints:
                values = [item.value for item in properties if item.name == constraint.property]
                if not values:
                    msg = (
                        f"choice {self.prompt!r} candidate is missing public property "
                        f"{constraint.property!r}"
                    )
                    raise ChoiceUnavailableError(msg)
                if len(set(values)) > 1:
                    # Candidate enumeration filters rule-side combinations; a
                    # public mismatch is not a malformed answer and must not
                    # abort legal-completion search before later candidates.
                    return False
        return self.predicate is None or self.predicate(value)

    def iter_values(self) -> Iterator[T]:
        for value in self.inner.iter_values():
            if self._accepts(value):
                yield value

    def sample(self, rng: random.Random) -> T:
        for _ in range(100):
            value = self.inner.sample(rng)
            if self._accepts(value):
                return value
        return self.decode_legal()
