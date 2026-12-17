from __future__ import annotations

import itertools
import random
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Any, Literal

from sgs.effects import InvalidSelectionError

from .action import ActionView

CHOSEN = "chosen"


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


@dataclass(frozen=True)
class ChoiceView:
    """Policy-visible structure of a decision."""

    kind: Literal["options", "optional", "subset", "product"]
    prompt: str
    options: tuple[OptionView, ...] = ()
    children: tuple[ChoiceView, ...] = ()
    minimum: int = 0
    maximum: int | None = None


@dataclass(frozen=True)
class Selection:
    """A serialisable answer expressed only with handles and structure."""

    kind: Literal["option", "none", "some", "list", "tuple"]
    handle: str | None = None
    items: tuple[Selection, ...] = ()


def pick(handle: str) -> Selection:
    return Selection("option", handle=handle)


@dataclass(frozen=True)
class ChoiceOption[T]:
    label: str
    value: T
    detail: str = ""
    # Public semantics may be supplied independently of the private value.
    action: ActionView | None = None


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
    """Narrows a choice on the rule side without exposing its predicate."""

    def __init__(
        self,
        prompt: str,
        inner: Choice[T],
        predicate: Callable[[T], bool],
        *,
        reason: str = "the selection is not allowed here",
    ) -> None:
        self.prompt = prompt
        self.inner = inner
        self.predicate = predicate
        self.reason = reason

    def build_view(self, handles: HandleTable, path: str) -> ChoiceView:
        inner = self.inner.build_view(handles, f"{path}.filtered")
        # The public view keeps the original prompt; the filter itself stays private.
        return ChoiceView(
            inner.kind,
            self.prompt,
            options=inner.options,
            children=inner.children,
            minimum=inner.minimum,
            maximum=inner.maximum,
        )

    def decode(self, selection: Selection, handles: HandleTable, path: str) -> T:
        value = self.inner.decode(selection, handles, f"{path}.filtered")
        if not self.predicate(value):
            raise InvalidSelectionError(self.reason)
        return value

    def iter_values(self) -> Iterator[T]:
        for value in self.inner.iter_values():
            if self.predicate(value):
                yield value

    def sample(self, rng: random.Random) -> T:
        for _ in range(100):
            value = self.inner.sample(rng)
            if self.predicate(value):
                return value
        candidates = list(self.iter_values())
        if not candidates:
            msg = f"choice {self.prompt!r} has no legal values"
            raise ValueError(msg)
        return rng.choice(candidates)
