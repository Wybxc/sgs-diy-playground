"""Full-duty evidence for inserted settlement and multi-target scheduling.

The independent expectations are derived from bahamut-2018.3-16 sn=112
二.2(1) (an inserted event completes before the interrupted flow resumes),
sn=112 二.2(2)a (multi-target settlement starts from the current turn
character in seat order), sn=117 (per-target use settlement), and sn=118 O
(a dead character no longer participates in later settlement; immediate
terminal victory stops every remaining settlement). Real production runs use
TrickCardRules on target-deck Savage, an authored synthetic trigger source to
insert damage during damage.after, real per-target Nullify windows, and the
identity-mode terminal path.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import EventRecord, ResolutionRecord
from sgs.engine.events import GameEvent, TriggerInvocation, TriggerSource
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import DamageNature
from sgs.rules.domain.context_profiles import wrap_runtime_context
from sgs.rules.identity import Victory
from sgs.rules.standard_military.identity import (
    IDENTITY_VICTORY_EVENT,
    identity_victory,
)
from sgs.rules.standard_military.tricks import NULLIFY, SAVAGE, TrickCardRules
from tests.helpers import drive, enter_play
from tests.test_standard_military_identity_rules import _identity_runtime
from tests.test_standard_military_tricks import _responder_runtime, _runtime

P1, P2, P3, P4 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4)
P5, P6, P7, P8 = (PlayerId(index) for index in range(5, 9))
DISCARD = ZoneRef(ZoneKind.DISCARD)
PROCESSING = ZoneRef(ZoneKind.PROCESSING)


class _CascadingDamageTrigger(TriggerSource):
    """Insert one damage event for selected damage.after targets.

    The trigger is a generic synthetic skill, not a special-case rule path:
    its handler calls the same domain damage resolver through a wrapped
    runtime context. Each configured target fires at most once, so a nested
    event can itself insert the next event without infinite recursion.
    """

    def __init__(self, cascades: dict[PlayerId, tuple[PlayerId, int]]) -> None:
        self.cascades = dict(cascades)
        self.done: set[PlayerId] = set()

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        del timing, state
        if event.timing != "damage.after" or len(event.targets) != 1:
            return ()
        target = event.targets[0]
        if target not in self.cascades or target in self.done:
            return ()
        victim, amount = self.cascades[target]
        self.done.add(target)

        async def handle(
            runtime: Any, event: GameEvent, player: PlayerId, instance: int | None
        ) -> None:
            del event, player, instance
            await wrap_runtime_context(runtime).resolve_damage(
                P1,
                victim,
                amount,
                nature=DamageNature.NORMAL,
                source_skill=SkillId(f"test.inserted-multi-target/cascade-{int(target)}"),
            )

        return (
            TriggerInvocation(
                skill=SkillId(f"test.inserted-multi-target/cascade-{int(target)}"),
                player=P1,
                instance=None,
                order=(0, 0, 0),
                handler=handle,
                declaration_id=f"test.inserted-multi-target/cascade-{int(target)}",
            ),
        )


@dataclass(frozen=True, slots=True)
class InsertionObservation:
    scenario: str
    seat_order: tuple[PlayerId, ...]
    current_player: PlayerId
    user: PlayerId
    committed_targets: tuple[PlayerId, ...]
    result_targets: tuple[PlayerId, ...]
    effect_targets: tuple[PlayerId, ...]
    health: tuple[tuple[PlayerId, int], ...]
    alive: tuple[tuple[PlayerId, bool], ...]
    nested_parent_correct: bool
    nested_before_outer_resume: bool
    dead_target_has_no_outer_frame: bool
    processing_empty: bool
    discard_has_material: bool
    invariants_clean: bool


EXPECTED_SCHEDULE: dict[str, dict[str, Any]] = {
    "nested_two_levels": {
        "current_player": P1,
        "user": P1,
        "committed_targets": (P2, P3, P4),
        "result_targets": (P2, P3, P4),
        "effect_targets": (P2, P3, P4),
        "health": ((P2, 3), (P3, 2), (P4, 2)),
        "alive": ((P2, True), (P3, True), (P4, True)),
        "nested_parent_correct": True,
        "nested_before_outer_resume": True,
        "dead_target_has_no_outer_frame": True,
        "processing_empty": True,
        "discard_has_material": True,
    },
    "wrap_order": {
        "current_player": P3,
        "user": P3,
        "committed_targets": (P4, P1, P2),
        "result_targets": (P4, P1, P2),
        "effect_targets": (P4, P1, P2),
        "health": ((P4, 3), (P1, 3), (P2, 3)),
        "alive": ((P4, True), (P1, True), (P2, True)),
        "nested_parent_correct": True,
        "nested_before_outer_resume": True,
        "dead_target_has_no_outer_frame": True,
        "processing_empty": True,
        "discard_has_material": True,
    },
    "dead_target_skipped": {
        "current_player": P1,
        "user": P1,
        "committed_targets": (P2, P3, P4),
        "result_targets": (P2, P4),
        "effect_targets": (P2, P4),
        "health": ((P2, 3), (P3, 0), (P4, 3)),
        "alive": ((P2, True), (P3, False), (P4, True)),
        "nested_parent_correct": True,
        "nested_before_outer_resume": True,
        "dead_target_has_no_outer_frame": True,
        "processing_empty": True,
        "discard_has_material": True,
    },
}


def _schedule_violations(observation: InsertionObservation) -> set[str]:
    violations: set[str] = set()
    expected = EXPECTED_SCHEDULE.get(observation.scenario)
    if expected is None:
        return {"S0_SCENARIO"}
    if observation.seat_order != (P1, P2, P3, P4):
        violations.add("S1_SEAT_ORDER")
    if (
        observation.current_player != expected["current_player"]
        or observation.user != expected["user"]
    ):
        violations.add("S1_ANCHOR")
    if observation.committed_targets != expected["committed_targets"]:
        violations.add("S1_COMMITTED_TARGETS")
    if (
        observation.result_targets != expected["result_targets"]
        or observation.effect_targets != expected["effect_targets"]
    ):
        violations.add("S2_TARGET_PARTICIPATION")
    if observation.health != expected["health"] or observation.alive != expected["alive"]:
        violations.add("S3_OUTCOME")
    if observation.nested_parent_correct != expected["nested_parent_correct"]:
        violations.add("S4_PARENT_LINK")
    if observation.nested_before_outer_resume != expected["nested_before_outer_resume"]:
        violations.add("S5_INSERTION_ORDER")
    if observation.dead_target_has_no_outer_frame != expected["dead_target_has_no_outer_frame"]:
        violations.add("S6_DEAD_TARGET_FRAME")
    if observation.processing_empty != expected["processing_empty"]:
        violations.add("S7_PROCESSING")
    if observation.discard_has_material != expected["discard_has_material"]:
        violations.add("S7_DISCARD")
    if not observation.invariants_clean:
        violations.add("S8_INVARIANTS")
    return violations


def _events(recorder: Any) -> tuple[EventRecord, ...]:
    return tuple(record for record in recorder.ordered() if isinstance(record, EventRecord))


def _resolutions(recorder: Any) -> tuple[ResolutionRecord, ...]:
    return tuple(record for record in recorder.ordered() if isinstance(record, ResolutionRecord))


def _health_and_alive(
    state: GameState, players: tuple[PlayerId, ...]
) -> tuple[tuple[tuple[PlayerId, int], ...], tuple[tuple[PlayerId, bool], ...]]:
    return (
        tuple((player, state.players[player].health) for player in players),
        tuple((player, state.players[player].alive) for player in players),
    )


def _observe_nested_two_levels() -> InsertionObservation:
    runtime, rules, recorder, ids = _runtime(
        {1: (SAVAGE,), 2: (), 3: (), 4: ()},
        seats=(1, 2, 3, 4),
    )
    state = runtime.state
    material = ids[1][0]
    runtime.triggers = _CascadingDamageTrigger(
        {
            P2: (P3, 1),
            P3: (P4, 1),
        }
    )
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_savage(P1, material))

    events = _events(recorder)
    p2_after = next(
        event for event in events if event.timing == "damage.after" and event.targets == (P2,)
    )
    p3_befores = tuple(
        event for event in events if event.timing == "damage.before" and event.targets == (P3,)
    )
    p4_befores = tuple(
        event for event in events if event.timing == "damage.before" and event.targets == (P4,)
    )
    p3_afters = tuple(
        event for event in events if event.timing == "damage.after" and event.targets == (P3,)
    )
    p4_afters = tuple(
        event for event in events if event.timing == "damage.after" and event.targets == (P4,)
    )
    nested_p3_before, outer_p3_before = p3_befores[0], p3_befores[1]
    nested_p4_before, outer_p4_before = p4_befores[0], p4_befores[1]
    nested_p3_after = p3_afters[0]
    nested_p4_after = p4_afters[0]
    parent_correct = (
        nested_p3_before.parent == p2_after.id and nested_p4_before.parent == nested_p3_after.id
    )
    insertion_order = bool(
        p2_after.seq
        < nested_p3_before.seq
        < nested_p3_after.seq
        < nested_p4_before.seq
        < nested_p4_after.seq
        < outer_p3_before.seq
        < outer_p4_before.seq
    )
    health, alive = _health_and_alive(state, (P2, P3, P4))
    return InsertionObservation(
        scenario="nested_two_levels",
        seat_order=(P1, P2, P3, P4),
        current_player=P1,
        user=P1,
        committed_targets=tuple(outcome.targets),
        result_targets=tuple(result.target for result in outcome.results),
        effect_targets=tuple(effect.target for effect in outcome.effects),
        health=health,
        alive=alive,
        nested_parent_correct=parent_correct,
        nested_before_outer_resume=insertion_order,
        dead_target_has_no_outer_frame=len(p3_befores) == 2 and len(p4_befores) == 2,
        processing_empty=state.cards_in(PROCESSING) == (),
        discard_has_material=material in state.cards_in(DISCARD),
        invariants_clean=state.invariant_violations() == [],
    )


def _observe_wrap_order() -> InsertionObservation:
    runtime, rules, recorder, ids = _runtime(
        {3: (SAVAGE,), 1: (), 2: (), 4: ()},
        seats=(1, 2, 3, 4),
    )
    state = runtime.state
    material = ids[3][0]
    enter_play(runtime, 3, 1)

    outcome = drive(runtime, rules.use_savage(P3, material))

    events = _events(recorder)
    prerequisites = tuple(
        next(
            event.seq
            for event in events
            if event.timing == "damage.before" and event.targets == (player,)
        )
        for player in (P4, P1, P2)
    )
    health, alive = _health_and_alive(state, (P4, P1, P2))
    return InsertionObservation(
        scenario="wrap_order",
        seat_order=(P1, P2, P3, P4),
        current_player=P3,
        user=P3,
        committed_targets=tuple(outcome.targets),
        result_targets=tuple(result.target for result in outcome.results),
        effect_targets=tuple(effect.target for effect in outcome.effects),
        health=health,
        alive=alive,
        nested_parent_correct=True,
        nested_before_outer_resume=prerequisites[0] < prerequisites[1] < prerequisites[2],
        dead_target_has_no_outer_frame=True,
        processing_empty=state.cards_in(PROCESSING) == (),
        discard_has_material=material in state.cards_in(DISCARD),
        invariants_clean=state.invariant_violations() == [],
    )


def _observe_dead_target_skipped() -> InsertionObservation:
    runtime, rules, recorder, ids = _runtime(
        {1: (SAVAGE,), 2: (), 3: (), 4: ()},
        seats=(1, 2, 3, 4),
    )
    state = runtime.state
    material = ids[1][0]
    runtime.triggers = _CascadingDamageTrigger({P2: (P3, 4)})
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_savage(P1, material))

    events = _events(recorder)
    resolutions = _resolutions(recorder)
    p2_after = next(
        event for event in events if event.timing == "damage.after" and event.targets == (P2,)
    )
    p3_befores = tuple(
        event for event in events if event.timing == "damage.before" and event.targets == (P3,)
    )
    nested_p3_before = p3_befores[0]
    death = next(event for event in events if event.timing == "death" and event.targets == (P3,))
    p4_effect = next(effect for effect in outcome.effects if effect.target == P4)
    later_effect_open = next(
        record
        for record in resolutions
        if record.action == "opened"
        and record.frame_kind == "card_effect"
        and record.resolution_id == p4_effect.resolution
    )
    p4_before = next(
        event for event in events if event.timing == "damage.before" and event.targets == (P4,)
    )
    parent_correct = nested_p3_before.parent == p2_after.id and len(p3_befores) == 1
    insertion_order = bool(
        p2_after.seq < nested_p3_before.seq < death.seq < later_effect_open.seq < p4_before.seq
    )
    health, alive = _health_and_alive(state, (P2, P3, P4))
    return InsertionObservation(
        scenario="dead_target_skipped",
        seat_order=(P1, P2, P3, P4),
        current_player=P1,
        user=P1,
        committed_targets=tuple(outcome.targets),
        result_targets=tuple(result.target for result in outcome.results),
        effect_targets=tuple(effect.target for effect in outcome.effects),
        health=health,
        alive=alive,
        nested_parent_correct=parent_correct,
        nested_before_outer_resume=insertion_order,
        dead_target_has_no_outer_frame=bool(
            len(p3_befores) == 1 and P3 not in tuple(effect.target for effect in outcome.effects)
        ),
        processing_empty=state.cards_in(PROCESSING) == (),
        discard_has_material=material in state.cards_in(DISCARD),
        invariants_clean=state.invariant_violations() == [],
    )


@dataclass(frozen=True, slots=True)
class PartialCancelObservation:
    scenario: str
    committed_targets: tuple[PlayerId, ...]
    effect_targets: tuple[PlayerId, ...]
    result_targets: tuple[PlayerId, ...]
    canceled_targets: tuple[PlayerId, ...]
    damaged_targets: tuple[PlayerId, ...]
    health: tuple[tuple[PlayerId, int], ...]
    nullify_links: tuple[tuple[PlayerId, bool, PlayerId], ...]
    nullify_link_correct: bool
    processing_empty: bool
    discard_has_both: bool
    invariants_clean: bool


def _observe_partial_cancel() -> PartialCancelObservation:
    runtime, rules, _recorder, ids, responder = _responder_runtime(
        {1: (SAVAGE,), 2: (NULLIFY,), 3: (), 4: ()},
        seats=(1, 2, 3, 4),
    )
    state = runtime.state
    savage = ids[1][0]
    nullify = ids[2][0]
    responder.script.extend([(P2, None), (P2, nullify)])
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_savage(P1, savage))

    canceled = tuple(result.target for result in outcome.results if result.canceled)
    damaged = tuple(result.target for result in outcome.results if result.damage is not None)
    target_by_effect = {effect.id: effect.target for effect in outcome.effects}
    links_list: list[tuple[PlayerId, bool, PlayerId]] = []
    for item in outcome.nullifications:
        target = target_by_effect.get(item.effect.target_effect)
        assert target is not None
        links_list.append((item.user, item.effective, target))
    links = tuple(links_list)
    links_valid = bool(
        len(links) == len(outcome.nullifications) and len(links) == 1 and links[0] == (P2, True, P3)
    )
    return PartialCancelObservation(
        scenario="one_of_three_canceled",
        committed_targets=tuple(outcome.targets),
        effect_targets=tuple(effect.target for effect in outcome.effects),
        result_targets=tuple(result.target for result in outcome.results),
        canceled_targets=canceled,
        damaged_targets=damaged,
        health=tuple((player, state.players[player].health) for player in (P2, P3, P4)),
        nullify_links=links,
        nullify_link_correct=links_valid,
        processing_empty=state.cards_in(PROCESSING) == (),
        discard_has_both=nullify in state.cards_in(DISCARD) and savage in state.cards_in(DISCARD),
        invariants_clean=state.invariant_violations() == [],
    )


@dataclass(frozen=True, slots=True)
class PartialCancelExpected:
    committed_targets: tuple[PlayerId, ...]
    effect_targets: tuple[PlayerId, ...]
    result_targets: tuple[PlayerId, ...]
    canceled_targets: tuple[PlayerId, ...]
    damaged_targets: tuple[PlayerId, ...]
    health: tuple[tuple[PlayerId, int], ...]
    nullify_links: tuple[tuple[PlayerId, bool, PlayerId], ...]


EXPECTED_PARTIAL_CANCEL = PartialCancelExpected(
    committed_targets=(P2, P3, P4),
    effect_targets=(P2, P3, P4),
    result_targets=(P2, P3, P4),
    canceled_targets=(P3,),
    damaged_targets=(P2, P4),
    health=((P2, 3), (P3, 4), (P4, 3)),
    nullify_links=((P2, True, P3),),
)


def _partial_cancel_violations(observation: PartialCancelObservation) -> set[str]:
    violations: set[str] = set()
    if observation.scenario != "one_of_three_canceled":
        return {"P0_SCENARIO"}
    expected = EXPECTED_PARTIAL_CANCEL
    if observation.committed_targets != expected.committed_targets:
        violations.add("P1_TARGET_LIST")
    if (
        observation.effect_targets != expected.effect_targets
        or observation.result_targets != expected.result_targets
    ):
        violations.add("P1_RESULT_COVERAGE")
    if observation.canceled_targets != expected.canceled_targets:
        violations.add("P2_CANCELED_SET")
    if (
        observation.damaged_targets != expected.damaged_targets
        or observation.health != expected.health
    ):
        violations.add("P3_PARTIAL_EFFECT")
    if observation.nullify_links != expected.nullify_links or not observation.nullify_link_correct:
        violations.add("P4_NULLIFY_LINK")
    if not observation.processing_empty:
        violations.add("P5_PROCESSING")
    if not observation.discard_has_both:
        violations.add("P5_DISCARD")
    if not observation.invariants_clean:
        violations.add("P6_INVARIANTS")
    return violations


@dataclass(frozen=True, slots=True)
class TerminalObservation:
    scenario: str
    returned_victory: bool
    terminal_count: int
    no_event_after_terminal: bool
    later_targets_untouched: bool
    first_target_dead: bool
    processing_has_material: bool
    discard_empty: bool
    invariants_clean: bool


def _observe_terminal_during_first_target() -> TerminalObservation:
    runtime, _basic, recorder, ids = _identity_runtime({8: (SAVAGE,)})
    state = runtime.state
    material = ids[8][0]
    runtime.change_health(P1, -4, reason="test setup")
    enter_play(runtime, 8, 1)

    result = drive(runtime, TrickCardRules(runtime).use_savage(P8, material))

    victory = identity_victory(runtime)
    events = _events(recorder)
    terminal_events = tuple(event for event in events if event.timing == IDENTITY_VICTORY_EVENT)
    no_event_after = bool(
        len(terminal_events) == 1
        and not any(event.seq > terminal_events[0].seq for event in events)
    )
    later_untouched = all(
        state.players[player].alive and state.players[player].health == 4
        for player in (P2, P3, P4, P5, P6, P7, P8)
    )
    return TerminalObservation(
        scenario="terminal_in_first_target",
        returned_victory=victory is not None and isinstance(result, Victory) and result == victory,
        terminal_count=len(terminal_events),
        no_event_after_terminal=no_event_after,
        later_targets_untouched=later_untouched,
        first_target_dead=not state.players[P1].alive and state.players[P1].health == 0,
        processing_has_material=material in state.cards_in(PROCESSING),
        discard_empty=state.cards_in(DISCARD) == (),
        invariants_clean=state.invariant_violations() == [],
    )


def _terminal_violations(observation: TerminalObservation) -> set[str]:
    violations: set[str] = set()
    if observation.scenario != "terminal_in_first_target":
        return {"T0_SCENARIO"}
    if not observation.returned_victory:
        violations.add("T1_RETURN")
    if observation.terminal_count != 1:
        violations.add("T1_TERMINAL_FACT")
    if not observation.no_event_after_terminal:
        violations.add("T2_CONTINUED_SETTLEMENT")
    if not observation.later_targets_untouched:
        violations.add("T2_LATER_TARGET")
    if not observation.first_target_dead:
        violations.add("T2_TARGET_OUTCOME")
    if not observation.processing_has_material:
        violations.add("T3_MATERIAL_FACT")
    if not observation.discard_empty:
        violations.add("T3_DISCARD")
    if not observation.invariants_clean:
        violations.add("T4_INVARIANTS")
    return violations


def test_inserted_multi_target_full_duty_scenarios_match_source_oracle() -> None:
    observations = {
        "nested_two_levels": _observe_nested_two_levels(),
        "wrap_order": _observe_wrap_order(),
        "dead_target_skipped": _observe_dead_target_skipped(),
    }
    for scenario, observation in observations.items():
        assert observation.scenario == scenario
        assert _schedule_violations(observation) == set(), observation

    cancel = _observe_partial_cancel()
    assert _partial_cancel_violations(cancel) == set(), cancel

    terminal = _observe_terminal_during_first_target()
    assert _terminal_violations(terminal) == set(), terminal


def test_inserted_multi_target_oracles_reject_counterfactual_mutations() -> None:
    valid = _observe_nested_two_levels()
    assert _schedule_violations(valid) == set()
    schedule_cases = [
        (replace(valid, scenario="unknown"), "S0_SCENARIO"),
        (replace(valid, seat_order=(P2, P1, P3, P4)), "S1_SEAT_ORDER"),
        (replace(valid, committed_targets=(P2, P4)), "S1_COMMITTED_TARGETS"),
        (replace(valid, result_targets=(P2, P4)), "S2_TARGET_PARTICIPATION"),
        (replace(valid, effect_targets=(P2, P3)), "S2_TARGET_PARTICIPATION"),
        (replace(valid, health=((P2, 3), (P3, 3), (P4, 2))), "S3_OUTCOME"),
        (
            replace(valid, alive=((P2, True), (P3, False), (P4, True))),
            "S3_OUTCOME",
        ),
        (replace(valid, nested_parent_correct=False), "S4_PARENT_LINK"),
        (replace(valid, nested_before_outer_resume=False), "S5_INSERTION_ORDER"),
        (replace(valid, processing_empty=False), "S7_PROCESSING"),
        (replace(valid, discard_has_material=False), "S7_DISCARD"),
        (replace(valid, invariants_clean=False), "S8_INVARIANTS"),
    ]
    for mutated, code in schedule_cases:
        assert code in _schedule_violations(mutated)

    dead = _observe_dead_target_skipped()
    assert "S6_DEAD_TARGET_FRAME" in _schedule_violations(
        replace(dead, dead_target_has_no_outer_frame=False)
    )
    assert "S1_COMMITTED_TARGETS" in _schedule_violations(replace(dead, committed_targets=(P2, P4)))
    assert "S2_TARGET_PARTICIPATION" in _schedule_violations(
        replace(dead, result_targets=(P2, P3, P4), effect_targets=(P2, P3, P4))
    )

    valid_cancel = _observe_partial_cancel()
    cancel_cases = [
        (replace(valid_cancel, scenario="wrong"), "P0_SCENARIO"),
        (replace(valid_cancel, canceled_targets=()), "P2_CANCELED_SET"),
        (replace(valid_cancel, canceled_targets=(P2, P3, P4)), "P2_CANCELED_SET"),
        (replace(valid_cancel, damaged_targets=(P2,)), "P3_PARTIAL_EFFECT"),
        (replace(valid_cancel, damaged_targets=(P2, P3, P4)), "P3_PARTIAL_EFFECT"),
        (replace(valid_cancel, health=((P2, 3), (P3, 3), (P4, 3))), "P3_PARTIAL_EFFECT"),
        (replace(valid_cancel, nullify_links=((P2, True, P4),)), "P4_NULLIFY_LINK"),
        (replace(valid_cancel, nullify_link_correct=False), "P4_NULLIFY_LINK"),
        (replace(valid_cancel, processing_empty=False), "P5_PROCESSING"),
        (replace(valid_cancel, discard_has_both=False), "P5_DISCARD"),
        (replace(valid_cancel, invariants_clean=False), "P6_INVARIANTS"),
    ]
    for mutated, code in cancel_cases:
        assert code in _partial_cancel_violations(mutated)

    valid_terminal = _observe_terminal_during_first_target()
    terminal_cases = [
        (replace(valid_terminal, scenario="wrong"), "T0_SCENARIO"),
        (replace(valid_terminal, returned_victory=False), "T1_RETURN"),
        (replace(valid_terminal, terminal_count=2), "T1_TERMINAL_FACT"),
        (replace(valid_terminal, no_event_after_terminal=False), "T2_CONTINUED_SETTLEMENT"),
        (replace(valid_terminal, later_targets_untouched=False), "T2_LATER_TARGET"),
        (replace(valid_terminal, first_target_dead=False), "T2_TARGET_OUTCOME"),
        (replace(valid_terminal, processing_has_material=False), "T3_MATERIAL_FACT"),
        (replace(valid_terminal, discard_empty=False), "T3_DISCARD"),
        (replace(valid_terminal, invariants_clean=False), "T4_INVARIANTS"),
    ]
    for mutated, code in terminal_cases:
        assert code in _terminal_violations(mutated)
