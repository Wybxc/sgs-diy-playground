"""Independent conformance evidence for turn and phase usage lifecycles."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from sgs.contracts.ids import PlayerId, SkillId
from sgs.rules.authoring import (
    BoundPlayer,
    General,
    OncePerPhase,
    OncePerTurn,
    Skill,
    TriggerActivation,
)
from sgs.rules.sdk import ContentBundle, ContentRegistry, ExtensionPackage
from tests.helpers import build_runtime, drive

P1, P2 = PlayerId(1), PlayerId(2)
TURN_TIMING = "test.s0-turn-phase-lifecycle/turn"
PHASE_TIMING = "test.s0-turn-phase-lifecycle/phase"
PROBE_SKILL = SkillId("test.s0-turn-phase-lifecycle/probe")


def _bundle(probe: type[General]) -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-turn-phase-lifecycle",
            version="1",
            generals=(probe, _Bystander),
        ),
        digest="4" * 64,
    )
    return registry.resolve()


class _Bystander(General):
    id = "test.s0-turn-phase-lifecycle.bystander"
    name = "turn-phase-lifecycle-bystander"
    faction = "test"
    max_health = 4


@dataclass(frozen=True, slots=True)
class LifecycleObservation:
    turn_first: tuple[tuple[int, str], ...]
    turn_repeat: tuple[tuple[int, str], ...]
    turn_same_turn_end: tuple[tuple[int, str], ...]
    phase_first: tuple[tuple[int, str], ...]
    phase_repeat: tuple[tuple[int, str], ...]
    phase_same_turn_end: tuple[tuple[int, str], ...]
    phase_repeat_after_reset: tuple[tuple[int, str], ...]
    turn_other_player_phase: tuple[tuple[int, str], ...]
    phase_other_player_phase: tuple[tuple[int, str], ...]
    phase_other_player_repeat: tuple[tuple[int, str], ...]
    turn_new_turn: tuple[tuple[int, str], ...]
    phase_new_turn: tuple[tuple[int, str], ...]


def _expected() -> LifecycleObservation:
    return LifecycleObservation(
        turn_first=((int(P1), "turn"),),
        turn_repeat=(),
        turn_same_turn_end=(),
        phase_first=((int(P1), "phase"),),
        phase_repeat=(),
        phase_same_turn_end=((int(P1), "phase"),),
        phase_repeat_after_reset=(),
        turn_other_player_phase=((int(P2), "turn"),),
        phase_other_player_phase=((int(P2), "phase"), (int(P1), "phase")),
        phase_other_player_repeat=(),
        turn_new_turn=((int(P1), "turn"), (int(P2), "turn")),
        phase_new_turn=((int(P1), "phase"), (int(P2), "phase")),
    )


def _violations(observation: LifecycleObservation, expected: LifecycleObservation) -> set[str]:
    violations: set[str] = set()
    if observation.turn_first != expected.turn_first:
        violations.add("TP1")
    if observation.turn_repeat != expected.turn_repeat:
        violations.add("TP2")
    if observation.turn_same_turn_end != expected.turn_same_turn_end:
        violations.add("TP3")
    if observation.phase_first != expected.phase_first:
        violations.add("TP4")
    if observation.phase_repeat != expected.phase_repeat:
        violations.add("TP5")
    if observation.phase_same_turn_end != expected.phase_same_turn_end:
        violations.add("TP6")
    if observation.phase_repeat_after_reset != expected.phase_repeat_after_reset:
        violations.add("TP7")
    if observation.turn_other_player_phase != expected.turn_other_player_phase:
        violations.add("TP8")
    if observation.phase_other_player_phase != expected.phase_other_player_phase:
        violations.add("TP9")
    if observation.phase_other_player_repeat != expected.phase_other_player_repeat:
        violations.add("TP10")
    if observation.turn_new_turn != expected.turn_new_turn:
        violations.add("TP11")
    if observation.phase_new_turn != expected.phase_new_turn:
        violations.add("TP12")
    return violations


def _observe() -> LifecycleObservation:
    log: list[tuple[int, str]] = []

    class LifecycleProbe(General):
        id = "test.s0-turn-phase-lifecycle.probe"
        name = "turn-phase-lifecycle-probe"
        faction = "test"
        max_health = 4

        declaration = Skill("周期限次探针", id=PROBE_SKILL)

        @declaration.trigger(
            TURN_TIMING,
            activation=TriggerActivation.MANDATORY,
            limit=OncePerTurn(),
        )
        async def once_turn(self: BoundPlayer, event: Any) -> None:
            del event
            log.append((int(self.id), "turn"))

        @declaration.trigger(
            PHASE_TIMING,
            activation=TriggerActivation.MANDATORY,
            limit=OncePerPhase(),
        )
        async def once_phase(self: BoundPlayer, event: Any) -> None:
            del event
            log.append((int(self.id), "phase"))

    runtime, _rules, _recorder = build_runtime(
        generals=("turn-phase-lifecycle-probe", "turn-phase-lifecycle-bystander"),
        bundle=_bundle(LifecycleProbe),
    )

    def calls(timing: str) -> tuple[tuple[int, str], ...]:
        start = len(log)
        drive(runtime, runtime.dispatch(timing, actor=None, targets=(), summary="周期证据窗口"))
        return tuple(log[start:])

    runtime.set_phase_context(1, P1, "play")
    turn_first = calls(TURN_TIMING)
    turn_repeat = calls(TURN_TIMING)
    phase_first = calls(PHASE_TIMING)
    phase_repeat = calls(PHASE_TIMING)

    runtime.set_phase_context(1, P1, "end")
    turn_same_turn_end = calls(TURN_TIMING)
    phase_same_turn_end = calls(PHASE_TIMING)
    phase_repeat_after_reset = calls(PHASE_TIMING)

    runtime.grant_skill(P2, PROBE_SKILL)
    runtime.set_phase_context(1, P2, "play")
    turn_other_player_phase = calls(TURN_TIMING)
    phase_other_player_phase = calls(PHASE_TIMING)
    phase_other_player_repeat = calls(PHASE_TIMING)

    runtime.set_phase_context(2, P1, "draw")
    turn_new_turn = calls(TURN_TIMING)
    phase_new_turn = calls(PHASE_TIMING)
    return LifecycleObservation(
        turn_first=turn_first,
        turn_repeat=turn_repeat,
        turn_same_turn_end=turn_same_turn_end,
        phase_first=phase_first,
        phase_repeat=phase_repeat,
        phase_same_turn_end=phase_same_turn_end,
        phase_repeat_after_reset=phase_repeat_after_reset,
        turn_other_player_phase=turn_other_player_phase,
        phase_other_player_phase=phase_other_player_phase,
        phase_other_player_repeat=phase_other_player_repeat,
        turn_new_turn=turn_new_turn,
        phase_new_turn=phase_new_turn,
    )


def test_production_turn_and_phase_limits_match_independent_lifecycle_oracle() -> None:
    observation = _observe()

    assert _violations(observation, _expected()) == set()
    assert observation.turn_first == ((int(P1), "turn"),)
    assert observation.turn_same_turn_end == ()
    assert observation.turn_other_player_phase == ((int(P2), "turn"),)
    assert observation.turn_new_turn == ((int(P1), "turn"), (int(P2), "turn"))
    assert observation.phase_same_turn_end == ((int(P1), "phase"),)
    assert observation.phase_other_player_phase == (
        (int(P2), "phase"),
        (int(P1), "phase"),
    )
    assert observation.phase_new_turn == ((int(P1), "phase"), (int(P2), "phase"))


def test_turn_phase_lifecycle_counterfactual_mutations_are_rejected_by_same_oracle() -> None:
    expected = _expected()
    assert _violations(expected, expected) == set()

    reset_on_phase_change = replace(
        expected,
        turn_same_turn_end=((int(P1), "turn"),),
    )
    assert "TP3" in _violations(reset_on_phase_change, expected)

    repeat_same_turn = replace(
        expected,
        turn_repeat=((int(P1), "turn"),),
    )
    assert "TP2" in _violations(repeat_same_turn, expected)

    phase_survives_new_phase = replace(expected, phase_same_turn_end=())
    assert "TP6" in _violations(phase_survives_new_phase, expected)

    phase_released_without_charge = replace(
        expected,
        phase_repeat=((int(P1), "phase"),),
    )
    assert "TP5" in _violations(phase_released_without_charge, expected)

    reset_only_incoming_actor = replace(
        expected,
        turn_new_turn=((int(P1), "turn"),),
    )
    assert "TP11" in _violations(reset_only_incoming_actor, expected)

    wrong_phase_order_or_missing_owner = replace(
        expected,
        phase_other_player_phase=((int(P2), "phase"),),
    )
    assert "TP9" in _violations(wrong_phase_order_or_missing_owner, expected)

    missing_new_phase_reset = replace(expected, phase_new_turn=())
    assert "TP12" in _violations(missing_new_phase_reset, expected)

    repeated_after_new_turn = replace(
        expected,
        turn_new_turn=((int(P1), "turn"), (int(P2), "turn"), (int(P1), "turn")),
    )
    assert "TP11" in _violations(repeated_after_new_turn, expected)
