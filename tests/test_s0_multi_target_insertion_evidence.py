"""Independent conformance evidence for inserted settlement within multi-target use."""

from __future__ import annotations

from dataclasses import dataclass, replace

from sgs.contracts.ids import PlayerId
from sgs.contracts.trace import EventRecord, ResolutionRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.standard_military.tricks import SAVAGE
from tests.helpers import drive, enter_play
from tests.test_rule_multi_target_death import KillTargetOnEvent
from tests.test_rule_multi_target_death import _runtime as _multi_target_runtime

P1, P2, P3, P4 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4)
HAND = ZoneRef(ZoneKind.HAND, P1)
PROCESSING = ZoneRef(ZoneKind.PROCESSING)
DISCARD = ZoneRef(ZoneKind.DISCARD)


@dataclass(frozen=True, slots=True)
class MultiTargetInsertionObservation:
    seat_order: tuple[PlayerId, ...]
    current_player: PlayerId
    user: PlayerId
    committed_targets: tuple[PlayerId, ...]
    result_targets: tuple[PlayerId, ...]
    effect_targets: tuple[PlayerId, ...]
    outer_after_id: int
    outer_after_seq: int
    nested_before_parent_id: int | None
    nested_death_seq: int
    later_effect_open_seq: int
    later_damage_before_seq: int
    later_health_before: int
    later_health_after: int
    victim_alive: bool
    victim_health: int
    later_alive: bool
    material: int
    hand_to_processing_seq: int | None
    commit_seq: int | None
    discard_seq: int | None
    processing_empty: bool
    material_in_discard: bool
    material_in_hand: bool


def _move_matches(
    event: EventRecord,
    *,
    card: int,
    from_kind: str,
    to_kind: str,
) -> bool:
    moves = event.payload.get("moves")
    if not isinstance(moves, list):
        return False
    return any(
        isinstance(move, dict)
        and move.get("card") == card
        and move.get("from_kind") == from_kind
        and move.get("to_kind") == to_kind
        for move in moves
    )


def _observe_savage_nested_kill() -> MultiTargetInsertionObservation:
    runtime, rules, recorder, ids = _multi_target_runtime(
        {1: (SAVAGE,), 2: (), 3: (), 4: ()},
        seats=(1, 2, 3, 4),
    )
    state = runtime.state
    material = ids[1][0]
    state.players[P4].health = 4
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "damage.after" and event.targets == (P2,),
        P3,
    )
    enter_play(runtime, 1, 1)
    later_health_before = state.players[P4].health

    outcome = drive(runtime, rules.use_savage(P1, material))

    ordered = recorder.ordered()
    events = tuple(record for record in ordered if isinstance(record, EventRecord))
    resolutions = tuple(record for record in ordered if isinstance(record, ResolutionRecord))
    outer_after = next(
        event for event in events if event.timing == "damage.after" and event.targets == (P2,)
    )
    nested_before = next(
        event for event in events if event.timing == "damage.before" and event.targets == (P3,)
    )
    nested_death = next(
        event for event in events if event.timing == "death" and event.targets == (P3,)
    )
    later_before = next(
        event for event in events if event.timing == "damage.before" and event.targets == (P4,)
    )
    later_effect = next(effect for effect in outcome.effects if effect.target == P4)
    later_open = next(
        record
        for record in resolutions
        if record.action == "opened"
        and record.frame_kind == "card_effect"
        and record.resolution_id == later_effect.resolution
    )
    hand_move = next(
        (
            event.seq
            for event in events
            if event.timing == "cards_moved"
            and _move_matches(event, card=int(material), from_kind="hand", to_kind="processing")
        ),
        None,
    )
    commit = next(
        (
            event.seq
            for event in events
            if event.timing == "card_committed" and event.source_card == material
        ),
        None,
    )
    discard_move = next(
        (
            event.seq
            for event in events
            if event.timing == "cards_moved"
            and _move_matches(
                event,
                card=int(material),
                from_kind="processing",
                to_kind="discard",
            )
        ),
        None,
    )
    assert state.invariant_violations() == []
    return MultiTargetInsertionObservation(
        seat_order=(P1, P2, P3, P4),
        current_player=P1,
        user=P1,
        committed_targets=outcome.targets,
        result_targets=tuple(result.target for result in outcome.results),
        effect_targets=tuple(effect.target for effect in outcome.effects),
        outer_after_id=int(outer_after.id),
        outer_after_seq=int(outer_after.seq),
        nested_before_parent_id=nested_before.parent,
        nested_death_seq=int(nested_death.seq),
        later_effect_open_seq=int(later_open.seq),
        later_damage_before_seq=int(later_before.seq),
        later_health_before=later_health_before,
        later_health_after=state.players[P4].health,
        victim_alive=state.players[P3].alive,
        victim_health=state.players[P3].health,
        later_alive=state.players[P4].alive,
        material=int(material),
        hand_to_processing_seq=hand_move,
        commit_seq=commit,
        discard_seq=discard_move,
        processing_empty=state.cards_in(PROCESSING) == (),
        material_in_discard=material in state.cards_in(DISCARD),
        material_in_hand=material in state.cards_in(HAND),
    )


def _expected_other_targets(observation: MultiTargetInsertionObservation) -> tuple[PlayerId, ...]:
    living = tuple(player for player in observation.seat_order if player != observation.user)
    if observation.current_player not in living:
        return living
    index = living.index(observation.current_player)
    return living[index:] + living[:index]


def _multi_target_insertion_violations(
    observation: MultiTargetInsertionObservation,
) -> set[str]:
    """Check sn=112 insertion precedence and sn=118 dead-target exclusion."""

    violations: set[str] = set()
    expected_targets = _expected_other_targets(observation)
    if observation.committed_targets != expected_targets:
        violations.add("M1")
    if observation.victim_alive or observation.victim_health != 0:
        violations.add("M1")

    if observation.nested_before_parent_id != observation.outer_after_id:
        violations.add("M2")
    if not (
        observation.outer_after_seq
        < observation.nested_death_seq
        < observation.later_effect_open_seq
        < observation.later_damage_before_seq
    ):
        violations.add("M2")

    expected_effective = tuple(target for target in expected_targets if target != P3)
    if (
        observation.result_targets != expected_effective
        or observation.effect_targets != expected_effective
        or not observation.later_alive
        or observation.later_health_after != observation.later_health_before - 1
    ):
        violations.add("M3")
    if (
        observation.hand_to_processing_seq is None
        or observation.commit_seq is None
        or observation.discard_seq is None
        or not (
            observation.hand_to_processing_seq < observation.commit_seq < observation.discard_seq
        )
        or not observation.processing_empty
        or not observation.material_in_discard
        or observation.material_in_hand
    ):
        violations.add("M4")
    return violations


def _mutate_insertion(
    observation: MultiTargetInsertionObservation,
    mode: str,
) -> MultiTargetInsertionObservation:
    if mode == "drop_committed_dead_target":
        return replace(observation, committed_targets=(P2, P4))
    if mode == "victim_not_dead":
        return replace(observation, victim_alive=True, victim_health=1)
    if mode == "unchain_insertion_parent":
        return replace(observation, nested_before_parent_id=observation.outer_after_id + 1)
    if mode == "outer_later_effect_before_nested_death":
        return replace(
            observation,
            later_effect_open_seq=observation.nested_death_seq - 1,
        )
    if mode == "continue_dead_target":
        return replace(
            observation,
            result_targets=(P2, P3, P4),
            effect_targets=(P2, P3, P4),
        )
    if mode == "abort_later_living_target":
        return replace(
            observation,
            result_targets=(P2,),
            effect_targets=(P2,),
        )
    if mode == "skip_later_damage":
        return replace(observation, later_health_after=observation.later_health_before)
    if mode == "leave_material_in_processing":
        return replace(observation, processing_empty=False)
    if mode == "discard_before_commit":
        return replace(
            observation,
            discard_seq=observation.commit_seq,
        )
    raise AssertionError(f"unknown multi-target insertion mutation {mode!r}")


def test_production_multi_target_insertion_matches_independent_skip_and_order_oracle() -> None:
    observation = _observe_savage_nested_kill()

    assert observation.committed_targets == (P2, P3, P4)
    assert _multi_target_insertion_violations(observation) == set()


def test_counterfactual_multi_target_insertion_mutations_are_rejected_by_same_oracle() -> None:
    observation = _observe_savage_nested_kill()

    expected_violations = {
        "drop_committed_dead_target": "M1",
        "victim_not_dead": "M1",
        "unchain_insertion_parent": "M2",
        "outer_later_effect_before_nested_death": "M2",
        "continue_dead_target": "M3",
        "abort_later_living_target": "M3",
        "skip_later_damage": "M3",
        "leave_material_in_processing": "M4",
        "discard_before_commit": "M4",
    }
    for mode, violation in expected_violations.items():
        mutated = _mutate_insertion(observation, mode)
        assert violation in _multi_target_insertion_violations(mutated), mode
