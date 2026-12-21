"""Independent conformance evidence for same-timing trigger actor order."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, cast

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, InvocationRecord
from sgs.engine.runtime import TRIGGER_ORDER_REASON
from sgs.rules.authoring import (
    BoundPlayer,
    General,
    Skill,
    SkillTag,
    TriggerActivation,
    trigger,
)
from sgs.rules.sdk import ContentBundle, ContentRegistry, ExtensionPackage
from tests.helpers import ScriptedPolicy, build_runtime, drive

P1, P2, P3, P4 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4)
TIMING = "test.s0-trigger-order-evidence/simultaneous"


def _bundle(classes: tuple[type[General], ...], tag: str) -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name=f"test.s0-trigger-order-evidence.{tag}",
            version="1",
            generals=classes,
        ),
        digest="8" * 64,
    )
    return registry.resolve()


def _classes(log: list[tuple[PlayerId, str]]) -> tuple[type[General], type[General]]:
    class HighPriority(General):
        id = "test.s0-trigger-order-evidence.high"
        name = "s0-order-high"
        faction = "test"
        max_health = 4

        @trigger(
            SkillId("test.s0-trigger-order-evidence/high"),
            "high",
            TIMING,
            priority=100,
        )
        async def watch(self: BoundPlayer, event: Any) -> None:
            del event
            log.append((self.id, "high"))

    class LowPriority(General):
        id = "test.s0-trigger-order-evidence.low"
        name = "s0-order-low"
        faction = "test"
        max_health = 4

        @trigger(
            SkillId("test.s0-trigger-order-evidence/low"),
            "low",
            TIMING,
            priority=0,
        )
        async def watch(self: BoundPlayer, event: Any) -> None:
            del event
            log.append((self.id, "low"))

    return HighPriority, LowPriority


@dataclass(frozen=True, slots=True)
class TriggerOrderObservation:
    seat_order: tuple[PlayerId, ...]
    alive: tuple[tuple[PlayerId, bool], ...]
    priorities: tuple[tuple[PlayerId, int], ...]
    current_player: PlayerId | None
    observed: tuple[PlayerId, ...]
    handlers: tuple[str, ...]


def _expected_actor_order(observation: TriggerOrderObservation) -> tuple[PlayerId, ...]:
    """Derive the actor cycle from seat/alive/turn-anchor facts only."""

    alive = dict(observation.alive)
    living = tuple(player for player in observation.seat_order if alive.get(player, False))
    if not living:
        return ()
    current = observation.current_player
    if current is None or current not in observation.seat_order:
        return living
    current_index = observation.seat_order.index(current)
    if alive.get(current, False):
        anchor = current
    else:
        anchor = next(
            (
                observation.seat_order[(current_index + offset) % len(observation.seat_order)]
                for offset in range(1, len(observation.seat_order) + 1)
                if alive.get(
                    observation.seat_order[(current_index + offset) % len(observation.seat_order)],
                    False,
                )
            ),
            None,
        )
        if anchor is None:
            return ()
    anchor_index = living.index(anchor)
    return living[anchor_index:] + living[:anchor_index]


def _priority_tag(observation: TriggerOrderObservation, player: PlayerId) -> str:
    priority = dict(observation.priorities)[player]
    return "high" if priority == 100 else "low"


def _order_violations(observation: TriggerOrderObservation) -> set[str]:
    """Check sn=112 turn-anchored actor order without calling RuleBook.collect."""

    violations: set[str] = set()
    alive = dict(observation.alive)
    expected = _expected_actor_order(observation)
    if observation.observed != expected:
        violations.add("T1")
    if any(not alive.get(player, False) for player in observation.observed):
        violations.add("T2")
    if (
        len(observation.observed) != len(expected)
        or len(set(observation.observed)) != len(observation.observed)
        or set(observation.observed) != set(expected)
    ):
        violations.add("T3")
    if observation.handlers != tuple(
        _priority_tag(observation, player) for player in observation.observed
    ):
        violations.add("T3")
    return violations


def _observe_order(
    priorities: tuple[int, int, int, int],
    *,
    current_player: PlayerId | None,
    dead: tuple[PlayerId, ...] = (),
) -> TriggerOrderObservation:
    log: list[tuple[PlayerId, str]] = []
    high, low = _classes(log)
    names = tuple("s0-order-high" if priority == 100 else "s0-order-low" for priority in priorities)
    build_multi_seat = cast(Any, build_runtime)
    runtime, _rules, _recorder = build_multi_seat(
        generals=names,
        bundle=_bundle((high, low), "order"),
    )
    state = runtime.state
    for player in dead:
        state.players[player].alive = False
        state.players[player].health = 0
    if current_player is not None:
        runtime.set_phase_context(1, current_player, "play")
    drive(
        runtime,
        runtime.dispatch(
            TIMING,
            actor=None,
            targets=(),
            summary="same-timing actor-order evidence probe",
        ),
    )
    assert state.invariant_violations() == []
    assert all(player in {P1, P2, P3, P4} for player, _tag in log)
    return TriggerOrderObservation(
        seat_order=(P1, P2, P3, P4),
        alive=tuple((player, state.players[player].alive) for player in (P1, P2, P3, P4)),
        priorities=tuple(zip((P1, P2, P3, P4), priorities, strict=True)),
        current_player=current_player,
        observed=tuple(player for player, _tag in log),
        handlers=tuple(tag for _player, tag in log),
    )


def _scenarios() -> dict[str, TriggerOrderObservation]:
    priorities = (100, 0, 100, 0)
    return {
        "anchor_second": _observe_order(priorities, current_player=P2),
        "anchor_first": _observe_order(priorities, current_player=P1),
        "dead_non_current": _observe_order(priorities, current_player=P1, dead=(P2,)),
        "departed_anchor_middle": _observe_order(priorities, current_player=P2, dead=(P2,)),
        "departed_anchor_last": _observe_order(priorities, current_player=P4, dead=(P4,)),
    }


def _with_observed(
    observation: TriggerOrderObservation,
    actors: tuple[PlayerId, ...],
) -> TriggerOrderObservation:
    return replace(
        observation,
        observed=actors,
        handlers=tuple(_priority_tag(observation, actor) for actor in actors),
    )


def _mutate_order(observation: TriggerOrderObservation, mode: str) -> TriggerOrderObservation:
    alive = dict(observation.alive)
    living = [player for player in observation.seat_order if alive[player]]
    priorities = dict(observation.priorities)
    if mode == "global_priority":
        ordered = tuple(
            sorted(
                living,
                key=lambda player: (
                    -priorities[player],
                    observation.seat_order.index(player),
                ),
            )
        )
    elif mode == "fixed_seat_origin":
        ordered = tuple(living)
    elif mode == "departed_anchor_previous":
        assert observation.current_player is not None
        assert not alive[observation.current_player]
        current_index = observation.seat_order.index(observation.current_player)
        anchor = next(
            observation.seat_order[(current_index - offset) % len(observation.seat_order)]
            for offset in range(1, len(observation.seat_order) + 1)
            if alive[observation.seat_order[(current_index - offset) % len(observation.seat_order)]]
        )
        anchor_index = living.index(anchor)
        ordered = tuple(living[anchor_index:] + living[:anchor_index])
    elif mode == "include_dead_actor":
        dead = next(player for player in observation.seat_order if not alive[player])
        ordered = (*observation.observed, dead)
    elif mode == "duplicate_living_actor":
        ordered = (*observation.observed, observation.observed[0])
    else:
        raise AssertionError(f"unknown mutation mode {mode!r}")
    return _with_observed(observation, ordered)


def test_production_trigger_order_matches_independent_actor_anchor_oracle() -> None:
    scenarios = _scenarios()

    for name, scenario in scenarios.items():
        assert _order_violations(scenario) == set(), name

    assert scenarios["anchor_second"].observed == (P2, P3, P4, P1)
    assert scenarios["anchor_first"].observed == (P1, P2, P3, P4)
    assert scenarios["dead_non_current"].observed == (P1, P3, P4)
    assert scenarios["departed_anchor_middle"].observed == (P3, P4, P1)
    assert scenarios["departed_anchor_last"].observed == (P1, P2, P3)


def test_counterfactual_trigger_order_mutations_are_rejected_by_same_oracle() -> None:
    scenarios = _scenarios()

    for name, mode in (
        ("anchor_second", "global_priority"),
        ("anchor_second", "fixed_seat_origin"),
        ("anchor_first", "global_priority"),
    ):
        mutated = _mutate_order(scenarios[name], mode)
        assert "T1" in _order_violations(mutated)

    departed = _mutate_order(
        scenarios["departed_anchor_middle"],
        "departed_anchor_previous",
    )
    assert "T1" in _order_violations(departed)

    with_dead = _mutate_order(scenarios["dead_non_current"], "include_dead_actor")
    assert "T2" in _order_violations(with_dead)

    duplicate = _mutate_order(scenarios["anchor_second"], "duplicate_living_actor")
    assert "T3" in _order_violations(duplicate)


class _OrderPolicy:
    """Choose authored trigger order and optional activation answers explicitly."""

    def __init__(
        self,
        preferences: tuple[str, ...] = (),
        *,
        decline: tuple[str, ...] = (),
    ) -> None:
        self.preferences = list(preferences)
        self.decline = set(decline)
        self.order_views: list[tuple[str, ...]] = []
        self.activation_reasons: list[str] = []

    def __call__(
        self,
        _observation: Observation,
        request: DecisionRequest,
        view: ChoiceView,
    ) -> Selection:
        if request.context.reason == TRIGGER_ORDER_REASON:
            assert view.kind == "options"
            labels = tuple(option.label for option in view.options)
            self.order_views.append(labels)
            target = next(
                (label for label in self.preferences if label in labels),
                labels[0],
            )
            option = next(item for item in view.options if item.label == target)
            return pick(option.handle)
        if request.context.reason.endswith("/ask"):
            assert view.kind == "options"
            self.activation_reasons.append(request.context.reason)
            return pick(view.options[1 if request.context.reason in self.decline else 0].handle)
        raise AssertionError(f"unexpected decision {request.context.reason!r}")


def _chosen_label(record: DecisionRecord) -> str:
    assert record.selected is not None and record.selected.handle is not None
    return next(
        option.label for option in record.view.options if option.handle == record.selected.handle
    )


def test_same_actor_same_priority_trigger_order_is_player_chosen() -> None:
    alpha = SkillId("test.s0-trigger-order-evidence/choice-alpha")
    beta = SkillId("test.s0-trigger-order-evidence/choice-beta")
    log: list[str] = []

    class TwoTied(General):
        id = "test.s0-trigger-order-evidence.choice_two"
        name = "s0-order-choice-two"
        faction = "test"
        max_health = 4

        first = Skill("甲技", id=alpha)
        second = Skill("乙技", id=beta)

        @first.trigger(TIMING, priority=0, activation=TriggerActivation.MANDATORY)
        async def run_first(self: BoundPlayer, event: Any) -> None:
            del event
            log.append("alpha")

        @second.trigger(TIMING, priority=0, activation=TriggerActivation.MANDATORY)
        async def run_second(self: BoundPlayer, event: Any) -> None:
            del event
            log.append("beta")

    class ChoiceBystander(General):
        id = "test.s0-trigger-order-evidence.choice_bystander"
        name = "s0-order-choice-bystander"
        faction = "test"
        max_health = 4

    for tag, preferred, expected in (
        ("beta", "乙技", ("beta", "alpha")),
        ("alpha", "甲技", ("alpha", "beta")),
    ):
        log.clear()
        policy = _OrderPolicy((preferred,))
        runtime, _rules, recorder = build_runtime(
            generals=("s0-order-choice-two", "s0-order-choice-bystander"),
            bundle=_bundle((TwoTied, ChoiceBystander), f"choice-{tag}"),
            policies={P1: ScriptedPolicy(policy)},
        )
        runtime.set_phase_context(1, P1, "play")
        drive(
            runtime,
            runtime.dispatch(
                TIMING,
                actor=None,
                targets=(),
                summary="same-category trigger order probe",
            ),
        )
        assert tuple(log) == expected
        assert policy.order_views == [("甲技", "乙技")]
        decisions = [record for record in recorder.ordered() if isinstance(record, DecisionRecord)]
        assert len(decisions) == 1
        choice = decisions[0]
        assert choice.player == P1
        assert choice.context == TRIGGER_ORDER_REASON
        assert choice.source_skill is None
        assert choice.accepted
        assert _chosen_label(choice) == preferred
        opportunities = [
            record.skill
            for record in recorder.ordered()
            if isinstance(record, InvocationRecord) and record.status == "opportunity"
        ]
        assert tuple(opportunities) == ((alpha, beta) if preferred == "甲技" else (beta, alpha))
        invocations = [
            record for record in recorder.ordered() if isinstance(record, InvocationRecord)
        ]
        assert [record.status for record in invocations if record.skill == alpha] == [
            "opportunity",
            "started",
            "committed",
            "completed",
        ]
        assert [record.status for record in invocations if record.skill == beta] == [
            "opportunity",
            "started",
            "committed",
            "completed",
        ]


def test_priority_is_monotonic_and_locked_tag_does_not_create_priority() -> None:
    high = SkillId("test.s0-trigger-order-evidence/monotonic-high")
    low = SkillId("test.s0-trigger-order-evidence/monotonic-low")
    log: list[str] = []

    class PriorityProbe(General):
        id = "test.s0-trigger-order-evidence.priority_probe"
        name = "s0-order-priority-probe"
        faction = "test"
        max_health = 4

        high_skill = Skill("高优先", id=high)
        low_skill = Skill("低优先锁定", id=low, tags=(SkillTag.LOCKED,))

        @high_skill.trigger(TIMING, priority=10, activation=TriggerActivation.MANDATORY)
        async def run_high(self: BoundPlayer, event: Any) -> None:
            del event
            log.append("high")

        @low_skill.trigger(TIMING, priority=0, activation=TriggerActivation.MANDATORY)
        async def run_low(self: BoundPlayer, event: Any) -> None:
            del event
            log.append("low")

    class PriorityBystander(General):
        id = "test.s0-trigger-order-evidence.priority_bystander"
        name = "s0-order-priority-bystander"
        faction = "test"
        max_health = 4

    policy = _OrderPolicy(("低优先锁定",))
    runtime, _rules, _recorder = build_runtime(
        generals=("s0-order-priority-probe", "s0-order-priority-bystander"),
        bundle=_bundle((PriorityProbe, PriorityBystander), "priority"),
        policies={P1: ScriptedPolicy(policy)},
    )
    runtime.set_phase_context(1, P1, "play")
    drive(
        runtime,
        runtime.dispatch(
            TIMING,
            actor=None,
            targets=(),
            summary="priority monotonicity probe",
        ),
    )

    assert log == ["high", "low"]
    # The policy asked for the lower category, but it was not offered while
    # the higher category remained. LOCKED does not create priority.
    assert policy.order_views == []


def test_declining_optional_same_timing_trigger_consumes_only_that_opportunity() -> None:
    alpha = SkillId("test.s0-trigger-order-evidence/optional-alpha")
    beta = SkillId("test.s0-trigger-order-evidence/optional-beta")
    log: list[tuple[str, bool]] = []

    class OptionalPair(General):
        id = "test.s0-trigger-order-evidence.optional_pair"
        name = "s0-order-optional-pair"
        faction = "test"
        max_health = 4

        first = Skill("甲技", id=alpha)
        second = Skill("乙技", id=beta)

        @first.trigger(TIMING, priority=0)
        async def run_first(self: BoundPlayer, event: Any) -> None:
            del event
            log.append(("alpha", await self.invoke("发动甲技？", key="ask")))

        @second.trigger(TIMING, priority=0)
        async def run_second(self: BoundPlayer, event: Any) -> None:
            del event
            log.append(("beta", await self.invoke("发动乙技？", key="ask")))

    class OptionalBystander(General):
        id = "test.s0-trigger-order-evidence.optional_bystander"
        name = "s0-order-optional-bystander"
        faction = "test"
        max_health = 4

    policy = _OrderPolicy(("甲技", "乙技"), decline=(f"{alpha}/ask",))
    runtime, _rules, recorder = build_runtime(
        generals=("s0-order-optional-pair", "s0-order-optional-bystander"),
        bundle=_bundle((OptionalPair, OptionalBystander), "optional-decline"),
        policies={P1: ScriptedPolicy(policy)},
    )
    runtime.set_phase_context(1, P1, "play")
    drive(
        runtime,
        runtime.dispatch(
            TIMING,
            actor=None,
            targets=(),
            summary="optional trigger decline probe",
        ),
    )

    assert log == [("alpha", False), ("beta", True)]
    assert policy.order_views == [("甲技", "乙技")]
    assert policy.activation_reasons == [f"{alpha}/ask", f"{beta}/ask"]
    invocations = [record for record in recorder.ordered() if isinstance(record, InvocationRecord)]
    assert [record.status for record in invocations if record.skill == alpha] == [
        "opportunity",
        "started",
        "declined",
        "completed",
    ]
    assert [record.status for record in invocations if record.skill == beta] == [
        "opportunity",
        "started",
        "committed",
        "completed",
    ]
    assert sum(record.status == "opportunity" for record in invocations) == 2


def _bundle_with_initial(
    classes: tuple[type[General], ...],
    *,
    initial_skill: SkillId,
    tag: str,
) -> ContentBundle:
    compiled = tuple(general.compile() for general in classes)
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage(
            name=f"test.s0-trigger-order-evidence.{tag}",
            version="1",
            skills=tuple(skill for general in compiled for skill in general.skills),
            generals=tuple(
                replace(
                    general.definition,
                    initial_skills=(initial_skill,)
                    if general.definition.id == classes[0].id
                    else general.definition.initial_skills,
                )
                for general in compiled
            ),
        ),
        digest="9" * 64,
    )
    return registry.resolve()


def test_same_timing_newly_granted_trigger_respects_priority_ceiling() -> None:
    base = SkillId("test.s0-trigger-order-evidence/dynamic-base")
    high = SkillId("test.s0-trigger-order-evidence/dynamic-high")
    low = SkillId("test.s0-trigger-order-evidence/dynamic-low")

    def run_case(tag: str, granted: SkillId, priority: int) -> list[str]:
        log: list[str] = []
        granted_once = False

        class DynamicGrant(General):
            id = f"test.s0-trigger-order-evidence.dynamic_{tag}"
            name = f"s0-order-dynamic-{tag}"
            faction = "test"
            max_health = 4

            base_skill = Skill("基础", id=base)
            high_skill = Skill("新提高", id=high)
            low_skill = Skill("新提低", id=low)

            @base_skill.trigger(
                TIMING,
                priority=0,
                activation=TriggerActivation.MANDATORY,
            )
            async def run_base(self: BoundPlayer, event: Any) -> None:
                nonlocal granted_once
                del event
                log.append("base")
                if not granted_once:
                    granted_once = True
                    await self.grant_skill(granted)

            @high_skill.trigger(
                TIMING,
                priority=priority if granted == high else 100,
                activation=TriggerActivation.MANDATORY,
            )
            async def run_high(self: BoundPlayer, event: Any) -> None:
                del event
                log.append("granted-high")

            @low_skill.trigger(
                TIMING,
                priority=priority if granted == low else 0,
                activation=TriggerActivation.MANDATORY,
            )
            async def run_low(self: BoundPlayer, event: Any) -> None:
                del event
                log.append("granted-low")

        class DynamicBystander(General):
            id = f"test.s0-trigger-order-evidence.dynamic_by_{tag}"
            name = f"s0-order-dynamic-by-{tag}"
            faction = "test"
            max_health = 4

        runtime, _rules, _recorder = build_runtime(
            generals=(f"s0-order-dynamic-{tag}", f"s0-order-dynamic-by-{tag}"),
            bundle=_bundle_with_initial(
                (DynamicGrant, DynamicBystander),
                initial_skill=base,
                tag=tag,
            ),
            policies={P1: ScriptedPolicy(_OrderPolicy())},
        )
        runtime.set_phase_context(1, P1, "play")
        drive(
            runtime,
            runtime.dispatch(
                TIMING,
                actor=None,
                targets=(),
                summary="first dynamic grant probe",
            ),
        )
        drive(
            runtime,
            runtime.dispatch(
                TIMING,
                actor=None,
                targets=(),
                summary="second dynamic grant probe",
            ),
        )
        return log

    # A newly gained same-priority trigger participates in the same event;
    # a newly gained higher-priority trigger cannot reopen above the chosen
    # lower priority, but is eligible on a fresh event.
    assert run_case("low", low, 0) == ["base", "granted-low", "base", "granted-low"]
    assert run_case("high", high, 100) == ["base", "granted-high", "base"]


@dataclass(frozen=True, slots=True)
class _RunItem:
    actor: PlayerId
    skill: SkillId
    priority: int


@dataclass(frozen=True, slots=True)
class _ChoiceItem:
    actor: PlayerId
    offered: tuple[tuple[SkillId, int], ...]
    chosen: tuple[SkillId, int]


type _OrderTraceItem = _RunItem | _ChoiceItem


def _expected_cycle(
    seat_order: tuple[PlayerId, ...],
    alive: dict[PlayerId, bool],
    current_player: PlayerId,
) -> tuple[PlayerId, ...]:
    living = tuple(player for player in seat_order if alive.get(player, False))
    if not living:
        return ()
    current_index = seat_order.index(current_player)
    if alive.get(current_player, False):
        anchor = current_player
    else:
        anchor = next(
            seat_order[(current_index + offset) % len(seat_order)]
            for offset in range(1, len(seat_order) + 1)
            if alive.get(seat_order[(current_index + offset) % len(seat_order)], False)
        )
    anchor_index = living.index(anchor)
    return living[anchor_index:] + living[:anchor_index]


def _same_timing_violations(
    items: tuple[_OrderTraceItem, ...],
    *,
    seat_order: tuple[PlayerId, ...],
    alive: dict[PlayerId, bool],
    current_player: PlayerId,
    declarations: dict[PlayerId, dict[SkillId, int]],
) -> set[str]:
    """Independent same-timing contract: actor cycle, priorities, tie choice."""

    violations: set[str] = set()
    observed_blocks: list[PlayerId] = []
    for item in items:
        if isinstance(item, _RunItem) and (
            not observed_blocks or observed_blocks[-1] != item.actor
        ):
            observed_blocks.append(item.actor)
    expected_cycle = _expected_cycle(seat_order, alive, current_player)
    expected_blocks = tuple(actor for actor in expected_cycle if actor in set(observed_blocks))
    if tuple(observed_blocks) != expected_blocks:
        violations.add("actor_cycle")

    remaining = {actor: dict(skills) for actor, skills in declarations.items()}
    for index, item in enumerate(items):
        if isinstance(item, _ChoiceItem):
            if len(item.offered) < 2:
                violations.add("choice_without_tie")
            priorities = {priority for _, priority in item.offered}
            if len(priorities) != 1:
                violations.add("choice_crosses_priority")
            if item.chosen not in item.offered:
                violations.add("choice_not_offered")
            if not priorities or item.chosen[1] not in priorities:
                violations.add("choice_priority_mismatch")
            following = items[index + 1] if index + 1 < len(items) else None
            if (
                not isinstance(following, _RunItem)
                or following.actor != item.actor
                or (following.skill, following.priority) != item.chosen
            ):
                violations.add("choice_not_honored")
            continue
        actor_remaining = remaining.get(item.actor, {})
        if item.skill not in actor_remaining:
            violations.add("duplicate_or_unknown_run")
            continue
        if actor_remaining[item.skill] != item.priority:
            violations.add("priority_identity_mismatch")
        if actor_remaining and item.priority != max(actor_remaining.values()):
            violations.add("lower_priority_before_higher")
        if not alive.get(item.actor, False):
            violations.add("dead_actor")
        del actor_remaining[item.skill]
    return violations


def test_same_timing_contract_matches_independent_oracle_and_mutations() -> None:
    high = SkillId("test.s0-trigger-order-evidence/oracle-high")
    left = SkillId("test.s0-trigger-order-evidence/oracle-left")
    right = SkillId("test.s0-trigger-order-evidence/oracle-right")
    other = SkillId("test.s0-trigger-order-evidence/oracle-other")
    log: list[tuple[PlayerId, str]] = []

    class OracleOrder(General):
        id = "test.s0-trigger-order-evidence.oracle_order"
        name = "s0-order-oracle"
        faction = "test"
        max_health = 4

        high_skill = Skill("高优先技", id=high)
        left_skill = Skill("左技", id=left)
        right_skill = Skill("右技", id=right)

        @high_skill.trigger(TIMING, priority=10, activation=TriggerActivation.MANDATORY)
        async def run_high(self: BoundPlayer, event: Any) -> None:
            del event
            log.append((self.id, "high"))

        @left_skill.trigger(TIMING, priority=0, activation=TriggerActivation.MANDATORY)
        async def run_left(self: BoundPlayer, event: Any) -> None:
            del event
            log.append((self.id, "left"))

        @right_skill.trigger(TIMING, priority=0, activation=TriggerActivation.MANDATORY)
        async def run_right(self: BoundPlayer, event: Any) -> None:
            del event
            log.append((self.id, "right"))

    class OracleOther(General):
        id = "test.s0-trigger-order-evidence.oracle_other"
        name = "s0-order-other"
        faction = "test"
        max_health = 4

        other_skill = Skill("他人高优先", id=other)

        @other_skill.trigger(
            TIMING,
            priority=100,
            activation=TriggerActivation.MANDATORY,
        )
        async def run_other(self: BoundPlayer, event: Any) -> None:
            del event
            log.append((self.id, "other"))

    policy = _OrderPolicy(("右技",))
    runtime, _rules, recorder = build_runtime(
        generals=("s0-order-oracle", "s0-order-other"),
        bundle=_bundle((OracleOrder, OracleOther), "oracle-contract"),
        policies={P1: ScriptedPolicy(policy), P2: ScriptedPolicy(policy)},
    )
    runtime.set_phase_context(1, P1, "play")
    drive(
        runtime,
        runtime.dispatch(
            TIMING,
            actor=None,
            targets=(),
            summary="same-timing full contract probe",
        ),
    )

    assert log == [(P1, "high"), (P1, "right"), (P1, "left"), (P2, "other")]
    priorities = {high: 10, left: 0, right: 0, other: 100}
    skill_by_label = {"高优先技": high, "左技": left, "右技": right, "他人高优先": other}
    items: list[_OrderTraceItem] = []
    for record in sorted(recorder.ordered(), key=lambda item: item.seq):
        if isinstance(record, InvocationRecord) and record.status == "opportunity":
            if record.skill in priorities:
                items.append(_RunItem(record.owner, record.skill, priorities[record.skill]))
        elif isinstance(record, DecisionRecord) and record.context == TRIGGER_ORDER_REASON:
            assert record.selected is not None and record.selected.handle is not None
            label_by_handle = {option.handle: option.label for option in record.view.options}
            offered = tuple(
                (skill_by_label[option.label], priorities[skill_by_label[option.label]])
                for option in record.view.options
            )
            chosen_label = label_by_handle[record.selected.handle]
            items.append(
                _ChoiceItem(
                    record.player,
                    offered,
                    (skill_by_label[chosen_label], priorities[skill_by_label[chosen_label]]),
                )
            )

    def check(trace: tuple[_OrderTraceItem, ...]) -> set[str]:
        return _same_timing_violations(
            trace,
            seat_order=(P1, P2),
            alive={P1: True, P2: True},
            current_player=P1,
            declarations={
                P1: {high: 10, left: 0, right: 0},
                P2: {other: 100},
            },
        )

    observed = tuple(items)
    assert check(observed) == set()

    # Choosing a different tied option changes the observed order legally.
    choice_index = next(
        index for index, item in enumerate(observed) if isinstance(item, _ChoiceItem)
    )
    choice = cast(_ChoiceItem, observed[choice_index])
    alternate_choice = _ChoiceItem(
        choice.actor,
        choice.offered,
        (left, 0) if choice.chosen[0] == right else (right, 0),
    )
    # The production trace honors the recorded selection.
    dropped = (
        *observed[: choice_index + 1],
        _RunItem(P1, left, 0),
        _RunItem(P1, right, 0),
        observed[-1],
    )
    assert "choice_not_honored" in check(dropped)

    # A fixed platform order that ignores the selected choice must be rejected.
    wrong_choice = (
        *observed[:choice_index],
        alternate_choice,
        _RunItem(P1, right, 0),
        _RunItem(P1, left, 0),
        observed[-1],
    )
    assert "choice_not_honored" in check(wrong_choice)

    # A lower category cannot be chosen before a still-available higher one.
    reopened = list(observed)
    reopened[0], reopened[3] = reopened[3], reopened[0]
    assert "lower_priority_before_higher" in check(tuple(reopened))

    # Cross-character priority never moves another actor ahead of the turn
    # anchor's block.
    crossed = (*observed[:3], observed[-1], observed[3])
    assert "actor_cycle" in check(crossed)

    # Each declaration may run at most once in the event unless its pattern
    # explicitly reported multiple activations.
    duplicated = (observed[0], observed[0], *observed[1:])
    assert "duplicate_or_unknown_run" in check(duplicated)
