"""Unified rule-side selection spaces over trusted domain values.

A ``SelectionSpec`` is an immutable *description*, not a decision and not a
mutable controller. It snapshots an eager candidate collection or retains a
lazy read-only resolver for pre-commit parameters, narrows candidates before
building the public view, and delegates handles/answer validation to the
existing ``Choice`` engine. Policies still see only opaque handles and labels;
candidate values and predicates remain on the rule side.

This module supports generic values and owned cards with element narrowing and
rule-side tuple constraints such as ``SameBy``. Public property equality
constraints are serialisable in ``ChoiceView``; opaque predicates remain
private but expose an explicit bounded legal-completion fallback. Availability
checks prove that at least one satisfying combination exists before a choice
is offered. Dependent spaces, full domain collections, usage/cost policy and
richer constraint languages remain separate work.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any, cast

from sgs.contracts.choice import (
    LEGAL_COMPLETION_LIMIT,
    Choice,
    ChoiceOption,
    ChoicePropertyValue,
    ChoicePropertyView,
    Filtered,
    Optional,
    Options,
    SamePropertyConstraint,
    Subset,
)
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.effects import ChoiceUnavailableError

from .cards import describe
from .errors import RuleViolation

if TYPE_CHECKING:
    from sgs.engine.state import GameState

    from .context import RuleContext
    from .player import BoundPlayer


@dataclass(frozen=True, slots=True)
class Cardinality:
    """Allowed result count, inclusive; ``None`` maximum means unbounded."""

    minimum: int = 1
    maximum: int | None = None

    def __post_init__(self) -> None:
        if isinstance(self.minimum, bool) or not isinstance(self.minimum, int):
            raise ValueError("selection minimum must be an integer")
        if self.minimum < 0:
            raise ValueError("selection minimum must be non-negative")
        if self.maximum is not None:
            if isinstance(self.maximum, bool) or not isinstance(self.maximum, int):
                raise ValueError("selection maximum must be an integer or None")
            if self.maximum < self.minimum:
                raise ValueError("selection maximum must be >= minimum")

    def upper_for(self, candidate_count: int) -> int:
        if self.maximum is None:
            return candidate_count
        return min(self.maximum, candidate_count)


def Exactly(count: int) -> Cardinality:
    """Require exactly ``count`` candidates."""

    return Cardinality(minimum=count, maximum=count)


def Between(minimum: int, maximum: int) -> Cardinality:
    """Allow an inclusive count interval."""

    return Cardinality(minimum=minimum, maximum=maximum)


def AtLeast(minimum: int) -> Cardinality:
    """Allow ``minimum`` or more candidates."""

    return Cardinality(minimum=minimum, maximum=None)


def AtMost(maximum: int) -> Cardinality:
    """Allow zero through ``maximum`` candidates."""

    return Cardinality(minimum=0, maximum=maximum)


class _SameByPredicate[T]:
    __slots__ = ("key", "public_key")

    def __init__(self, key: Callable[[T], object], public_key: str | None = None) -> None:
        self.key = key
        self.public_key = public_key

    def __call__(self, values: tuple[T, ...]) -> bool:
        if len(values) <= 1:
            return True
        first = self.key(values[0])
        return all(self.key(value) == first for value in values[1:])


def SameBy[T](
    key: Callable[[T], object], *, public_key: str | None = None
) -> Callable[[tuple[T, ...]], bool]:
    """Build a tuple constraint: all selected values share the same key.

    Empty and single-value tuples satisfy the relation vacuously. Keys are
    trusted rule-side values compared by equality, not sent to policy. This is
    a plain predicate over the complete selected tuple; it never mutates the
    candidates or evaluates one element at a time. For example, generic values
    carrying a public suit label can use ``SameBy(lambda value: value.suit)``.
    """

    if not callable(key):
        raise ValueError("SameBy key must be callable")
    if public_key is not None and (not isinstance(public_key, str) or not public_key.strip()):
        raise ValueError("SameBy public_key must be a non-empty string or None")

    return _SameByPredicate(key, public_key)


type SelectionSource[T] = Iterable[T] | Callable[[BoundPlayer], Iterable[T]]
type SelectionLabel[T] = Callable[[T], str]
type GroupPredicate[T] = Callable[[tuple[T, ...]], bool]
type SelectionPublic[T] = Callable[[T], Mapping[str, ChoicePropertyValue]]


@dataclass(frozen=True, slots=True)
class _Candidate[T]:
    value: T
    label: str
    detail: str
    properties: tuple[ChoicePropertyView, ...] = ()


@dataclass(frozen=True, slots=True)
class PreparedSelection[T]:
    """Rule-side candidates and effective bounds for one current decision."""

    candidates: tuple[_Candidate[T], ...]
    minimum: int
    maximum: int


@dataclass(frozen=True, slots=True)
class SelectionSpec[T]:
    """Immutable selection space for a trusted rule/author decision.

    ``source`` is either an already evaluated iterable (snapshotted by
    ``select`` at construction) or a resolver receiving a read-only
    ``BoundPlayer`` for the actual grant. Element predicates added by
    ``where`` are evaluated in order on the rule side before options are
    published. ``where_group`` / ``SameBy`` add relations over the complete
    decoded tuple; they narrow combinations, not individual public options, and
    are checked by the existing choice decoder. This slice always answers with
    an ordered tuple; ``Exactly(1)`` therefore yields a one-element tuple unless
    ``optional=True`` permits the explicit cancellation answer ``None``.
    Cancellation is not an empty tuple.
    """

    prompt: str
    options_prompt: str
    count: Cardinality
    source: SelectionSource[T] = field(repr=False, compare=False)
    label: SelectionLabel[T] | None = field(default=None, repr=False, compare=False)
    detail: SelectionLabel[T] | None = field(default=None, repr=False, compare=False)
    key: str = "select"
    optional: bool = False
    predicates: tuple[Callable[[T], bool], ...] = field(default=(), repr=False, compare=False)
    group_predicates: tuple[GroupPredicate[T], ...] = field(default=(), repr=False, compare=False)
    public: SelectionPublic[T] | None = field(default=None, repr=False, compare=False)
    public_constraints: tuple[SamePropertyConstraint, ...] = ()
    _bound_label: Callable[[BoundPlayer, T], tuple[str, str]] | None = field(
        default=None, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        _validate_spec(self)

    def where(self, predicate: Callable[[T], bool]) -> SelectionSpec[T]:
        """Return a new space narrowed by an element predicate (AND order)."""

        if not callable(predicate):
            raise ValueError("selection element filter must be callable")
        return replace(self, predicates=(*self.predicates, predicate))

    def where_group(self, predicate: GroupPredicate[T]) -> SelectionSpec[T]:
        """Return a new space requiring predicate(selected_tuple) to hold.

        Multiple group constraints compose with AND in declaration order and
        apply only to the tuple actually selected. The predicate is trusted
        rule code evaluated by the choice decoder; an invalid answer is
        rejected by the engine rather than silently repaired. This slice does
        not prune unsupported options or expose a structured public constraint
        explanation, so a policy that ignores the relation may be rejected.
        """

        if not callable(predicate):
            raise ValueError("selection group filter must be callable")
        constraints = self.public_constraints
        public_key = predicate.public_key if isinstance(predicate, _SameByPredicate) else None
        if public_key is not None:
            constraint = SamePropertyConstraint(public_key)
            if constraint not in constraints:
                constraints = (*constraints, constraint)
        return replace(
            self,
            group_predicates=(*self.group_predicates, predicate),
            public_constraints=constraints,
        )

    def same_property(self, property: str) -> SelectionSpec[T]:
        """Declare a public all-equal relation over one candidate property."""

        constraint = SamePropertyConstraint(property)
        if constraint in self.public_constraints:
            return self
        return replace(self, public_constraints=(*self.public_constraints, constraint))


def _validate_spec[T](spec: SelectionSpec[T]) -> None:
    if not isinstance(spec.prompt, str) or not spec.prompt.strip():
        raise ValueError("selection needs a non-empty prompt")
    if not isinstance(spec.options_prompt, str) or not spec.options_prompt.strip():
        raise ValueError("selection needs a non-empty options_prompt")
    if not isinstance(spec.count, Cardinality):
        raise ValueError("selection count must be a Cardinality declaration")
    if not isinstance(spec.optional, bool):
        raise ValueError("selection optional must be a bool")
    if not isinstance(spec.key, str) or not spec.key.strip() or "/" in spec.key:
        raise ValueError("selection key must be a non-empty local key without '/'")
    if spec.label is not None and not callable(spec.label):
        raise ValueError("selection label must be callable or None")
    if spec.detail is not None and not callable(spec.detail):
        raise ValueError("selection detail must be callable or None")
    if any(not callable(predicate) for predicate in spec.group_predicates):
        raise ValueError("selection group filters must be callable")
    if spec.public is not None and not callable(spec.public):
        raise ValueError("selection public property projector must be callable or None")
    if not isinstance(spec.public_constraints, tuple) or any(
        not isinstance(item, SamePropertyConstraint) for item in spec.public_constraints
    ):
        raise ValueError("selection public_constraints must be SamePropertyConstraint values")
    if len(set(spec.public_constraints)) != len(spec.public_constraints):
        raise ValueError("selection public_constraints cannot contain duplicates")
    if not callable(spec.source) and isinstance(spec.source, (str, bytes)):
        raise ValueError("selection source must be a collection of values, not a string")


def select[T](
    source: SelectionSource[T],
    *,
    count: Cardinality | None = None,
    prompt: str,
    options_prompt: str | None = None,
    label: SelectionLabel[T] | None = None,
    detail: SelectionLabel[T] | None = None,
    public: SelectionPublic[T] | None = None,
    key: str = "select",
    optional: bool = False,
) -> SelectionSpec[T]:
    """Describe a selection from an eager collection or lazy read-only resolver.

    Eager iterables (including generators) are frozen to a tuple immediately so
    offer availability checks and execution cannot exhaust a one-shot iterator.
    Lazy callables are evaluated again against the current state at each check.
    """

    frozen_source: SelectionSource[T]
    if callable(source):
        frozen_source = source
    else:
        if isinstance(source, (str, bytes)):
            raise ValueError("selection source must be a collection of values, not a string")
        try:
            frozen_source = tuple(source)
        except TypeError as error:
            raise ValueError("selection source must be an iterable or a callable") from error
    return SelectionSpec(
        prompt=prompt,
        options_prompt=prompt if options_prompt is None else options_prompt,
        count=Exactly(1) if count is None else count,
        source=frozen_source,
        label=label,
        detail=detail,
        public=public,
        key=key,
        optional=optional,
    )


def select_cards(
    source: SelectionSource[CardId],
    *,
    count: Cardinality | None = None,
    prompt: str,
    options_prompt: str | None = None,
    key: str = "select_cards",
    optional: bool = False,
) -> SelectionSpec[CardId]:
    """Card-selection convenience with public face labels and opaque handles.

    The source is trusted rule code. Card faces are rendered through a
    read-only owner binding; the engine never exposes physical card IDs in the
    ChoiceView or DecisionRecord.
    """

    spec = select(
        source,
        count=count,
        prompt=prompt,
        options_prompt=options_prompt,
        key=key,
        optional=optional,
    )
    return replace(spec, _bound_label=_describe_card)


def _describe_card(owner: BoundPlayer, card: CardId) -> tuple[str, str]:
    if isinstance(card, bool) or not isinstance(card, int):
        raise RuleViolation(f"card selection candidate must be a CardId, got {card!r}")
    return describe(owner.card(card)), ""


def _candidate_properties(
    owner: BoundPlayer, spec: SelectionSpec[Any], value: Any
) -> tuple[ChoicePropertyView, ...]:
    if spec._bound_label is _describe_card:
        physical = owner.card(cast(CardId, value))
        return (
            ChoicePropertyView("name", physical.name),
            ChoicePropertyView("suit", physical.suit),
            ChoicePropertyView("rank", physical.rank),
        )
    if spec.public is None:
        return ()
    raw = spec.public(value)
    if not isinstance(raw, Mapping):
        raise RuleViolation("selection public property projector must return a mapping")
    properties: list[ChoicePropertyView] = []
    for name, item in raw.items():
        try:
            properties.append(ChoicePropertyView(name, item))
        except (TypeError, ValueError) as error:
            raise RuleViolation(f"invalid public selection property: {error}") from error
    return tuple(properties)


def _constraint_key(
    candidate: _Candidate[Any], constraints: tuple[SamePropertyConstraint, ...]
) -> tuple[ChoicePropertyValue, ...]:
    properties = {item.name: item.value for item in candidate.properties}
    values: list[ChoicePropertyValue] = []
    for constraint in constraints:
        if constraint.property not in properties:
            msg = f"selection candidate is missing public property {constraint.property!r}"
            raise RuleViolation(msg)
        values.append(properties[constraint.property])
    return tuple(values)


def _has_legal_combination(
    candidates: tuple[_Candidate[Any], ...],
    *,
    minimum: int,
    maximum: int,
    constraints: tuple[SamePropertyConstraint, ...],
    predicates: tuple[GroupPredicate[Any], ...],
) -> bool:
    groups: dict[tuple[ChoicePropertyValue, ...], list[_Candidate[Any]]] = {}
    for candidate in candidates:
        groups.setdefault(_constraint_key(candidate, constraints), []).append(candidate)
    inspected = 0
    for group in groups.values():
        if len(group) < minimum:
            continue
        upper = min(maximum, len(group))
        if not predicates:
            return True
        for count in range(minimum, upper + 1):
            for combination in itertools.combinations(group, count):
                inspected += 1
                if inspected > LEGAL_COMPLETION_LIMIT:
                    msg = (
                        "selection relation search exceeded "
                        f"{LEGAL_COMPLETION_LIMIT} combinations; availability cannot be proven"
                    )
                    raise ChoiceUnavailableError(msg)
                values = tuple(candidate.value for candidate in combination)
                if all(bool(predicate(values)) for predicate in predicates):
                    return True
    return False


def _prepare[T](
    state: GameState,
    *,
    actor: PlayerId,
    grant_owner: PlayerId | None = None,
    spec: SelectionSpec[T],
    skill: SkillId,
    instance: int,
    runtime: Any = None,
) -> PreparedSelection[T] | None:
    """Enumerate visible candidates for the actual actor and grant, or None."""

    from .player import BoundPlayer, PlayerRef
    from .skill import ReadOnlySkillContext

    view = ReadOnlySkillContext(
        state,
        owner=actor if grant_owner is None else grant_owner,
        skill=skill,
        instance=instance,
        runtime=runtime,
    )
    # Even an eager value space is executable only while the owning grant is
    # installed; a retained stale declaration cannot obtain a fresh decision.
    view._ensure_open()
    owner = BoundPlayer(PlayerRef(actor), view)
    source = spec.source
    produced: Iterable[T]
    if callable(source):
        resolver = cast(Callable[[BoundPlayer], Iterable[T]], source)
        produced = resolver(owner)
    else:
        produced = source
    if isinstance(produced, (str, bytes)):
        raise RuleViolation("selection source must yield individual candidate values")
    try:
        values = tuple(produced)
    except TypeError as error:
        raise RuleViolation("selection source did not produce an iterable of candidates") from error

    candidates: list[_Candidate[T]] = []
    for value in values:
        if spec._bound_label is not None:
            # A bound renderer reads the current grant; keep its denial explicit.
            view._ensure_open()
            rendered = spec._bound_label(owner, value)
            if not isinstance(rendered, tuple) or len(rendered) != 2:
                raise RuleViolation("bound selection renderer must return (label, detail)")
            label, detail = rendered
        else:
            raw_label = str(value) if spec.label is None else spec.label(value)
            label = raw_label
            detail = "" if spec.detail is None else spec.detail(value)
        if not isinstance(label, str) or not label.strip():
            raise RuleViolation("selection label must be a non-empty string")
        if not isinstance(detail, str):
            raise RuleViolation("selection detail must be a string")
        if any(value == existing.value for existing in candidates):
            raise RuleViolation(f"selection source contains duplicate value {value!r}")
        allowed = True
        for predicate in spec.predicates:
            allowed = bool(predicate(value))
            if not allowed:
                break
        if allowed:
            candidates.append(
                _Candidate(
                    value,
                    label,
                    detail,
                    _candidate_properties(owner, spec, value),
                )
            )

    if not candidates or len(candidates) < spec.count.minimum:
        return None
    maximum = spec.count.upper_for(len(candidates))
    if maximum < spec.count.minimum:
        return None
    for candidate in candidates:
        _constraint_key(candidate, spec.public_constraints)
    if (spec.public_constraints or spec.group_predicates) and not _has_legal_combination(
        tuple(candidates),
        minimum=spec.count.minimum,
        maximum=maximum,
        constraints=spec.public_constraints,
        predicates=spec.group_predicates,
    ):
        return None
    return PreparedSelection(tuple(candidates), spec.count.minimum, maximum)


def selection_available(
    state: GameState,
    *,
    actor: PlayerId,
    spec: SelectionSpec[Any],
    skill: SkillId,
    instance: int,
    runtime: Any = None,
) -> bool:
    """Whether the current filtered space can satisfy the minimum count."""

    return (
        _prepare(
            state,
            actor=actor,
            spec=spec,
            skill=skill,
            instance=instance,
            runtime=runtime,
        )
        is not None
    )


def _choice_for[T](spec: SelectionSpec[T], prepared: PreparedSelection[T]) -> Choice[Any]:
    options = Options(
        spec.options_prompt,
        tuple(
            ChoiceOption(
                item.label,
                item.value,
                item.detail,
                properties=item.properties,
            )
            for item in prepared.candidates
        ),
    )
    subset_prompt = spec.options_prompt if spec.optional else spec.prompt
    subset: Choice[Any] = Subset(
        subset_prompt,
        options,
        minimum=prepared.minimum,
        maximum=prepared.maximum,
    )
    if spec.group_predicates or spec.public_constraints:
        group_predicates = spec.group_predicates
        private_predicate: GroupPredicate[Any] | None = None
        if group_predicates:

            def allowed(values: tuple[Any, ...]) -> bool:
                return all(bool(constraint(values)) for constraint in group_predicates)

            private_predicate = allowed
        property_lookup: Callable[[tuple[Any, ...]], tuple[ChoicePropertyView, ...]] | None = None
        if spec.public_constraints:
            candidate_properties = tuple(
                (item.value, item.properties) for item in prepared.candidates
            )

            def lookup(values: tuple[Any, ...]) -> tuple[ChoicePropertyView, ...]:
                result: list[ChoicePropertyView] = []
                for value in values:
                    matched = next(
                        (
                            properties
                            for candidate_value, properties in candidate_properties
                            if candidate_value == value
                        ),
                        None,
                    )
                    if matched is None:
                        msg = "selected value is no longer one of the prepared candidates"
                        raise ChoiceUnavailableError(msg)
                    result.extend(matched)
                return tuple(result)

            property_lookup = lookup

        subset = Filtered(
            subset_prompt,
            subset,
            private_predicate,
            reason="the selected combination does not satisfy a declared relation",
            public_constraints=spec.public_constraints,
            opaque=bool(spec.group_predicates),
            property_lookup=property_lookup,
        )
    if spec.optional:
        return Optional(spec.prompt, subset)
    return subset


async def resolve_selection[T](
    context: RuleContext,
    actor: PlayerId,
    spec: SelectionSpec[T],
    *,
    reason: str,
    source_skill: SkillId | None = None,
    grant: tuple[SkillId, int] | None = None,
) -> tuple[T, ...] | None:
    """Ask one subset decision through the existing Choice/opaque-handle path.

    Returns an ordered tuple, or ``None`` only for an explicitly cancelled
    ``optional`` selection. Insufficient candidates raise before any decision
    is recorded; invalid policy answers are rejected by the choice engine.
    """

    if not isinstance(spec, SelectionSpec):
        raise RuleViolation("expected a SelectionSpec declaration")
    state = context._engine.state
    from .skill import SkillContext

    if isinstance(context, SkillContext):
        binding_skill, binding_instance = context.skill, context.instance
        grant_owner: PlayerId | None = context.owner
    elif grant is not None:
        binding_skill, binding_instance = grant
        grant_owner = actor
    else:
        raise RuleViolation("selection needs the skill grant that owns its read-only source")
    prepared = _prepare(
        state,
        actor=actor,
        grant_owner=grant_owner,
        spec=spec,
        skill=binding_skill,
        instance=binding_instance,
        runtime=context._engine,
    )
    if prepared is None:
        raise RuleViolation(
            f"selection {spec.prompt!r} cannot offer at least {spec.count.minimum} candidate(s)"
        )
    choice = _choice_for(spec, prepared)
    answer: Any = await context.choose(actor, choice, reason=reason, source_skill=source_skill)
    if answer is None:
        if not spec.optional:
            raise RuleViolation("a required selection cannot be cancelled")
        return None
    if not isinstance(answer, tuple):
        raise RuleViolation("selection answer must decode to a tuple")
    # Choice handles already bind each value to this decision. Recheck the
    # snapshot's bounds/cardinality as a defensive invariant before returning.
    if not prepared.minimum <= len(answer) <= prepared.maximum:
        raise RuleViolation("selection answer no longer satisfies the declared bounds")
    if any(
        answer[index] == answer[other] for other in range(len(answer)) for index in range(other)
    ):
        raise RuleViolation("selection answer contains duplicate candidates")
    return cast(tuple[T, ...], answer)


__all__ = [
    "AtLeast",
    "AtMost",
    "Between",
    "Cardinality",
    "Exactly",
    "SameBy",
    "SelectionSpec",
    "select",
    "select_cards",
    "selection_available",
]
