from __future__ import annotations

import random

from sgs.contracts.choice import ChoiceView, OptionView, Selection, pick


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
    """Sample a uniformly random legal-looking answer using only the public view.

    Some filters are intentionally private, so a sampled answer can still be
    rejected by the rules. Policies that need certainty must reason about
    visible constraints or handle rejection at a higher level.
    """

    if choice.kind == "options":
        return pick(rng.choice(choice.options).handle)
    if choice.kind == "optional":
        if rng.random() < 0.5:
            return Selection("none")
        inner = sample_view(choice.children[0], rng)
        return Selection("some", items=(inner,))
    if choice.kind == "subset":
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
