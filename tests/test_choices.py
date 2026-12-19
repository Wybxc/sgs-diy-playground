from __future__ import annotations

import itertools
import random

import pytest

from sgs.contracts.choice import (
    ChoiceOption,
    ChoicePropertyView,
    Filtered,
    HandleTable,
    Optional,
    Options,
    Product,
    SamePropertyConstraint,
    Selection,
    Subset,
    legal_selection,
    pick,
)
from sgs.effects import ChoiceUnavailableError, InvalidSelectionError


def options(**labels_and_values: int) -> Options[int]:
    return Options(
        "pick", tuple(ChoiceOption(label, value) for label, value in labels_and_values.items())
    )


def test_view_uses_opaque_decision_scoped_handles_not_internal_values() -> None:
    choice = options(visible_card=42, other=99)
    handles = HandleTable("d5")
    view = choice.build_view(handles, "r")
    assert [option.handle for option in view.options] == ["d5:r:0", "d5:r:1"]
    assert [option.label for option in view.options] == ["visible_card", "other"]
    assert "42" not in repr(view)
    assert "99" not in repr(view)
    assert choice.decode(pick("d5:r:0"), handles, "r") == 42


def test_handles_from_other_decisions_or_positions_are_rejected() -> None:
    choice = options(a=1, b=2)
    handles = HandleTable("d1")
    choice.build_view(handles, "r")
    with pytest.raises(InvalidSelectionError):
        choice.decode(pick("d2:r:0"), handles, "r")
    with pytest.raises(InvalidSelectionError):
        choice.decode(pick("d1:r:0"), handles, "other")
    with pytest.raises(InvalidSelectionError):
        choice.decode(Selection("option", handle=None), handles, "r")
    with pytest.raises(InvalidSelectionError):
        choice.decode(Selection("list", items=(pick("d1:r:0"),)), handles, "r")


def test_optional_projection_and_decoding_are_structural() -> None:
    inner = options(yes=True, no=False)
    choice = Optional("continue?", inner)
    handles = HandleTable("d2")
    view = choice.build_view(handles, "r")
    assert view.kind == "optional"
    assert view.children[0].options[0].handle == "d2:r.some:0"
    assert choice.decode(Selection("none"), handles, "r") is None
    some = Selection("some", items=(pick("d2:r.some:1"),))
    assert choice.decode(some, handles, "r") is False
    for bad in (
        Selection("some"),
        Selection("some", items=(Selection("none"), Selection("none"))),
        Selection("none", items=(pick("d2:r.some:0"),)),
    ):
        with pytest.raises(InvalidSelectionError):
            choice.decode(bad, handles, "r")


def test_subset_bounds_and_duplicate_selection_are_checked() -> None:
    inner = options(a=1, b=2, c=3)
    choice = Subset("choose", inner, minimum=1, maximum=2)
    handles = HandleTable("d3")
    view = choice.build_view(handles, "r")
    assert view.kind == "subset"
    assert (view.minimum, view.maximum) == (1, 2)
    first = pick("d3:r.items:0")
    second = pick("d3:r.items:2")
    assert choice.decode(Selection("list", items=(first, second)), handles, "r") == (1, 3)
    for items in ((), (first, first), (first, second, pick("d3:r.items:1"))):
        with pytest.raises(InvalidSelectionError):
            choice.decode(Selection("list", items=items), handles, "r")
    with pytest.raises(InvalidSelectionError):
        choice.decode(Selection("option", handle="d3:r.items:0"), handles, "r")


def test_combinations_are_generated_lazily_not_materialised_in_view() -> None:
    inner = Options("numbers", tuple(ChoiceOption(str(n), n) for n in range(20)))
    choice = Subset("two", inner, minimum=2, maximum=2)
    handles = HandleTable("d4")
    view = choice.build_view(handles, "r")
    assert len(view.options) == 20
    iterator = choice.iter_values()
    assert next(iterator) == (0, 1)
    assert next(iterator) == (0, 2)
    assert sum(1 for _ in choice.iter_values()) == 190


def test_rule_side_sampling_always_returns_legal_values() -> None:
    rng = random.Random(19)
    inner = options(a=1, b=2, c=3)
    subset = Subset("choose", inner, minimum=1, maximum=2)
    filtered = Filtered("even", inner, lambda value: value % 2 == 0, reason="must be even")
    optional = Optional("maybe", inner)
    for _ in range(100):
        picked = subset.sample(rng)
        assert 1 <= len(picked) <= 2 and len(set(picked)) == len(picked)
        assert set(picked) <= {1, 2, 3}
        assert filtered.sample(rng) == 2
        assert optional.sample(rng) in (None, 1, 2, 3)
    assert set(filtered.iter_values()) == {2}
    assert list(optional.iter_values()) == [None, 1, 2, 3]


def test_filter_predicate_and_reason_never_enter_public_view() -> None:
    def secret_predicate(value: int) -> bool:
        return value == 7

    choice = Filtered(
        "choose a legal number", options(one=1, seven=7), secret_predicate, reason="secret reason"
    )
    handles = HandleTable("d6")
    view = choice.build_view(handles, "r")
    assert [option.label for option in view.options] == ["one", "seven"]
    assert "secret" not in repr(view)
    assert "predicate" not in repr(view)
    assert choice.decode(pick("d6:r.filtered:1"), handles, "r") == 7
    with pytest.raises(InvalidSelectionError, match="secret reason"):
        choice.decode(pick("d6:r.filtered:0"), handles, "r")


def test_filtered_public_mismatch_is_skipped_during_legal_completion() -> None:
    inner = Options(
        "cards",
        (
            ChoiceOption("heart one", (1, "heart")),
            ChoiceOption("spade two", (2, "spade")),
            ChoiceOption("heart three", (3, "heart")),
        ),
    )
    choice = Filtered(
        "same suit pair",
        Subset("pair", inner, minimum=2, maximum=2),
        lambda values: values == ((1, "heart"), (3, "heart")),
        public_constraints=(SamePropertyConstraint("suit"),),
        property_lookup=lambda values: tuple(
            ChoicePropertyView("suit", suit) for _number, suit in values
        ),
    )
    handles = HandleTable("d-filtered-public")
    choice.build_view(handles, "r")

    # The lexicographically first pair mixes suits, but legal completion must
    # continue past it, while an explicit answer selecting that pair is bad.
    assert list(choice.iter_values()) == [((1, "heart"), (3, "heart"))]
    assert choice.decode(legal_selection(), handles, "r") == (
        (1, "heart"),
        (3, "heart"),
    )
    assert choice.sample(random.Random(3)) == ((1, "heart"), (3, "heart"))
    mismatched = Selection(
        "list",
        items=(
            pick("d-filtered-public:r.filtered.items:0"),
            pick("d-filtered-public:r.filtered.items:1"),
        ),
    )
    with pytest.raises(InvalidSelectionError, match="do not share public property"):
        choice.decode(mismatched, handles, "r")


def test_filtered_empty_legal_set_raises_choice_unavailable_for_completion_and_sampling() -> None:
    inner = Options(
        "cards",
        (
            ChoiceOption("heart one", (1, "heart")),
            ChoiceOption("spade two", (2, "spade")),
        ),
    )
    choice = Filtered(
        "no same-suit pair",
        Subset("pair", inner, minimum=2, maximum=2),
        lambda _values: True,
        public_constraints=(SamePropertyConstraint("suit"),),
        property_lookup=lambda values: tuple(
            ChoicePropertyView("suit", suit) for _number, suit in values
        ),
    )

    assert list(choice.iter_values()) == []
    with pytest.raises(ChoiceUnavailableError, match="no legal completion"):
        choice.decode_legal()
    with pytest.raises(ChoiceUnavailableError, match="no legal completion"):
        choice.sample(random.Random(1))

    private_empty = Filtered("no value", options(a=1, b=2), lambda _value: False)
    assert list(private_empty.iter_values()) == []
    with pytest.raises(ChoiceUnavailableError, match="no legal completion"):
        private_empty.decode_legal()


def test_filtered_missing_public_property_is_a_rule_configuration_failure() -> None:
    inner = Options(
        "cards",
        (
            ChoiceOption("one", (1, "heart")),
            ChoiceOption("two", (2, "spade")),
        ),
    )
    choice = Filtered(
        "missing suit",
        Subset("pair", inner, minimum=2, maximum=2),
        public_constraints=(SamePropertyConstraint("suit"),),
        property_lookup=lambda _values: (),
    )
    with pytest.raises(ChoiceUnavailableError, match="missing public property 'suit'"):
        choice.decode_legal()


def test_product_requires_matching_nested_structure() -> None:
    left = options(a=1, b=2)
    right = Optional("or none", options(x=10, y=20))
    choice = Product("both", (left, right))
    handles = HandleTable("d7")
    view = choice.build_view(handles, "r")
    assert [child.kind for child in view.children] == ["options", "optional"]
    answer = Selection(
        "tuple",
        items=(
            pick("d7:r.0:1"),
            Selection("some", items=(pick("d7:r.1.some:0"),)),
        ),
    )
    assert choice.decode(answer, handles, "r") == (2, 10)
    with pytest.raises(InvalidSelectionError):
        choice.decode(Selection("tuple", items=(pick("d7:r.0:0"),)), handles, "r")
    with pytest.raises(InvalidSelectionError):
        choice.decode(
            Selection("tuple", items=(Selection("none"), Selection("none"))), handles, "r"
        )


def test_large_subset_iteration_matches_combinations_and_first_items_are_lazy() -> None:
    inner = Options("big", tuple(ChoiceOption(str(n), n) for n in range(12)))
    subset = Subset("three", inner, minimum=3, maximum=3)
    expected = list(itertools.combinations(range(12), 3))
    assert list(subset.iter_values()) == expected
    assert len(expected) == 220
