"""Independent conformance evidence for same-timing trigger actor order."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any, cast

from sgs.contracts.ids import PlayerId, SkillId
from sgs.rules.authoring import BoundPlayer, General, trigger
from sgs.rules.sdk import ContentBundle, ContentRegistry, ExtensionPackage
from tests.helpers import build_runtime, drive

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
