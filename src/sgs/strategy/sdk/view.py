from __future__ import annotations

import random

from sgs.contracts.choice import (
    ChoiceView,
    OptionView,
    Selection,
    legal_selection,
    pick,
)


def find_option(
    choice: ChoiceView, *, label: str | None = None, handle: str | None = None
) -> OptionView:
    """Find a directly offered option. Raises LookupError with a policy-safe message."""

    for option in choice.options:
        if (label is not None and option.label == label) or (
            handle is not None and option.handle == handle
        ):
            return option
    msg = "option not found in this view"
    raise LookupError(msg)


def sample_view(choice: ChoiceView, rng: random.Random) -> Selection:
    """Sample a random answer using only public handles, properties and constraints.

    Public same-property constraints are respected by grouping visible options.
    For intentionally opaque rule predicates the policy explicitly requests the
    bounded rule-side legal-completion contract instead of guessing and hoping
    the engine accepts the answer.
    """

    if choice.opaque_constraints and choice.kind in ("options", "subset"):
        return legal_selection()
    if choice.kind == "options":
        return pick(rng.choice(choice.options).handle)
    if choice.kind == "optional":
        if rng.random() < 0.5:
            return Selection("none")
        inner = sample_view(choice.children[0], rng)
        return Selection("some", items=(inner,))
    if choice.kind == "subset":
        if choice.constraints:
            groups: dict[tuple[object, ...], list[OptionView]] = {}
            for option in choice.options:
                values: list[object] = []
                properties = {item.name: item.value for item in option.properties}
                for constraint in choice.constraints:
                    if constraint.property not in properties:
                        msg = (
                            "choice view option is missing declared public property "
                            f"{constraint.property!r}"
                        )
                        raise ValueError(msg)
                    values.append(properties[constraint.property])
                groups.setdefault(tuple(values), []).append(option)
            valid = [group for group in groups.values() if len(group) >= choice.minimum]
            if not valid:
                msg = "no visible option group satisfies the public choice constraints"
                raise ValueError(msg)
            group = rng.choice(valid)
            upper = len(group) if choice.maximum is None else min(choice.maximum, len(group))
            count = rng.randint(choice.minimum, upper)
            chosen = rng.sample(group, count)
        else:
            upper = len(choice.options) if choice.maximum is None else choice.maximum
            count = rng.randint(choice.minimum, upper)
            chosen = rng.sample(choice.options, count)
        return Selection("list", items=tuple(pick(option.handle) for option in chosen))
    if choice.kind == "product":
        return Selection("tuple", items=tuple(sample_view(child, rng) for child in choice.children))
    msg = f"unknown choice kind {choice.kind!r}"
    raise ValueError(msg)


def all_option_handles(choice: ChoiceView) -> tuple[str, ...]:
    if choice.kind in ("options", "subset"):
        return tuple(option.handle for option in choice.options)
    handles: list[str] = []
    for child in choice.children:
        handles.extend(all_option_handles(child))
    return tuple(handles)
