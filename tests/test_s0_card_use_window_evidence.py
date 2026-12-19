"""Independent conformance evidence for production card-use target and frame order."""

from __future__ import annotations

from dataclasses import dataclass, replace

import pytest

from sgs.contracts.ids import CardId, PlayerId, ResolutionId
from sgs.contracts.trace import EventRecord, ResolutionRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.standard_military.actions import generate_play_actions
from sgs.rules.standard_military.basic import BasicRuleViolation
from sgs.rules.standard_military.tricks import IRON_CHAIN, TrickUseStatus
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

P1, P2, P3, P4 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4)
HAND = ZoneRef(ZoneKind.HAND, P1)
PROCESSING = ZoneRef(ZoneKind.PROCESSING)
DISCARD = ZoneRef(ZoneKind.DISCARD)


@dataclass(frozen=True, slots=True)
class CardUseLifecycleObservation:
    seat_order: tuple[PlayerId, ...]
    living_order: tuple[PlayerId, ...]
    current_player: PlayerId
    offered_targets: tuple[tuple[PlayerId, ...], ...]
    selected_targets: tuple[PlayerId, ...]
    use_targets: tuple[PlayerId, ...]
    effect_targets: tuple[tuple[PlayerId, int], ...]
    effect_frame_parents: tuple[ResolutionId | None, ...]
    use_resolution_id: ResolutionId | None
    outcome_status: TrickUseStatus
    use_open_seq: int | None
    hand_to_processing_seq: int | None
    commit_seq: int | None
    first_effect_open_seq: int | None
    last_effect_close_seq: int | None
    discard_seq: int | None
    use_close_seq: int | None
    processing_empty: bool
    card_in_discard: bool
    card_in_hand: bool
    invalid_rejected: bool
    invalid_state_unchanged: bool
    invalid_records_unchanged: bool


def _move_matches(
    event: EventRecord,
    *,
    card: CardId,
    from_kind: str,
    to_kind: str,
) -> bool:
    moves = event.payload.get("moves")
    if not isinstance(moves, list):
        return False
    return any(
        isinstance(move, dict)
        and move.get("card") == int(card)
        and move.get("from_kind") == from_kind
        and move.get("to_kind") == to_kind
        for move in moves
    )


def _observe_card_use_lifecycle() -> CardUseLifecycleObservation:
    runtime, rules, recorder, ids = _basic_runtime(
        {1: (IRON_CHAIN,), 2: (), 3: (), 4: ()},
        seats=(1, 2, 3, 4),
    )
    state = runtime.state
    enter_play(runtime, 1, 1)
    card = ids[1][0]
    actions = tuple(generate_play_actions(rules, P1).iter_actions())
    offered = tuple(
        action.targets
        for action in actions
        if isinstance(action, UseCardRequest) and action.name == IRON_CHAIN
    )
    selected_request = next(
        action
        for action in actions
        if isinstance(action, UseCardRequest)
        and action.name == IRON_CHAIN
        and len(action.targets) == 2
    )
    execution = drive(runtime, use_card(rules, selected_request))
    outcome = execution.outcome
    assert isinstance(outcome.status, TrickUseStatus)
    ordered = recorder.ordered()
    events = tuple(record for record in ordered if isinstance(record, EventRecord))
    resolutions = tuple(record for record in ordered if isinstance(record, ResolutionRecord))
    use_resolution = execution.use.resolution
    use_open = next(
        record
        for record in resolutions
        if record.action == "opened"
        and record.frame_kind == "card_use"
        and record.resolution_id == use_resolution
    )
    use_close = next(
        record
        for record in resolutions
        if record.action == "closed"
        and record.frame_kind == "card_use"
        and record.resolution_id == use_resolution
    )
    effect_opens = tuple(
        record
        for record in resolutions
        if record.action == "opened"
        and record.frame_kind == "card_effect"
        and record.parent == use_resolution
    )
    effect_closes = tuple(
        record
        for record in resolutions
        if record.action == "closed"
        and record.frame_kind == "card_effect"
        and record.parent == use_resolution
    )
    hand_to_processing = next(
        (
            record.seq
            for record in events
            if record.timing == "cards_moved"
            and _move_matches(record, card=card, from_kind="hand", to_kind="processing")
        ),
        None,
    )
    commit = next(
        (record for record in events if record.timing == "card_committed"),
        None,
    )
    discard = next(
        (
            record.seq
            for record in events
            if record.timing == "cards_moved"
            and _move_matches(record, card=card, from_kind="processing", to_kind="discard")
        ),
        None,
    )
    assert state.invariant_violations() == []

    invalid_runtime, invalid_rules, invalid_recorder, invalid_ids = _basic_runtime(
        {1: (IRON_CHAIN,), 2: (), 3: (), 4: ()},
        seats=(1, 2, 3, 4),
    )
    invalid_state = invalid_runtime.state
    enter_play(invalid_runtime, 1, 1)
    invalid_card = invalid_ids[1][0]
    reversed_targets = tuple(reversed(selected_request.targets))
    before_snapshot = invalid_state.snapshot()
    before_records = len(invalid_recorder.records)
    invalid_rejected = False
    with pytest.raises(BasicRuleViolation, match="action order"):
        drive(
            invalid_runtime,
            use_card(
                invalid_rules,
                UseCardRequest(
                    user=P1,
                    name=IRON_CHAIN,
                    materials=(invalid_card,),
                    targets=reversed_targets,
                    reason="standard_military.tricks/use-Iron-Chain",
                ),
            ),
        )
    invalid_rejected = True
    return CardUseLifecycleObservation(
        seat_order=(P1, P2, P3, P4),
        living_order=(P1, P2, P3, P4),
        current_player=P1,
        offered_targets=offered,
        selected_targets=selected_request.targets,
        use_targets=execution.use.targets,
        effect_targets=tuple((effect.target, effect.order) for effect in execution.effects),
        effect_frame_parents=tuple(record.parent for record in effect_opens),
        use_resolution_id=use_resolution,
        outcome_status=outcome.status,
        use_open_seq=int(use_open.seq),
        hand_to_processing_seq=hand_to_processing,
        commit_seq=None if commit is None else int(commit.seq),
        first_effect_open_seq=min((int(record.seq) for record in effect_opens), default=None),
        last_effect_close_seq=max((int(record.seq) for record in effect_closes), default=None),
        discard_seq=discard,
        use_close_seq=int(use_close.seq),
        processing_empty=state.cards_in(PROCESSING) == (),
        card_in_discard=card in state.cards_in(DISCARD),
        card_in_hand=card in state.cards_in(HAND),
        invalid_rejected=invalid_rejected,
        invalid_state_unchanged=invalid_state.snapshot() == before_snapshot,
        invalid_records_unchanged=len(invalid_recorder.records) == before_records,
    )


def _ordered_living(observation: CardUseLifecycleObservation) -> tuple[PlayerId, ...]:
    living = tuple(observation.living_order)
    if observation.current_player not in living:
        return living
    index = living.index(observation.current_player)
    return living[index:] + living[:index]


def _card_use_window_violations(observation: CardUseLifecycleObservation) -> set[str]:
    """Check sn=117 target-list order and card-use frame/material constraints."""

    violations: set[str] = set()
    ordered = _ordered_living(observation)
    expected_subsets = {(player,) for player in ordered} | {
        (ordered[first], ordered[second])
        for first in range(len(ordered))
        for second in range(first + 1, len(ordered))
    }
    if (
        len(observation.offered_targets) != len(set(observation.offered_targets))
        or set(observation.offered_targets) != expected_subsets
    ):
        violations.add("C1")
    for targets in observation.offered_targets:
        if targets != tuple(player for player in ordered if player in targets):
            violations.add("C1")
    if (
        observation.selected_targets not in expected_subsets
        or len(observation.selected_targets) != 2
    ):
        violations.add("C1")

    expected_effects = tuple(
        (target, index) for index, target in enumerate(observation.selected_targets)
    )
    if observation.use_targets != observation.selected_targets:
        violations.add("C2")
    if observation.effect_targets != expected_effects:
        violations.add("C2")
    if (
        observation.use_resolution_id is None
        or len(observation.effect_frame_parents) != len(expected_effects)
        or any(
            parent != observation.use_resolution_id for parent in observation.effect_frame_parents
        )
        or observation.outcome_status is not TrickUseStatus.RESOLVED
    ):
        violations.add("C2")

    sequence = (
        observation.use_open_seq,
        observation.hand_to_processing_seq,
        observation.commit_seq,
        observation.first_effect_open_seq,
        observation.last_effect_close_seq,
        observation.discard_seq,
        observation.use_close_seq,
    )
    if any(value is None for value in sequence):
        violations.add("C3")
    else:
        (
            use_open,
            hand_move,
            commit,
            effect_open,
            effect_close,
            discard,
            use_close,
        ) = (int(value) for value in sequence if value is not None)
        if not (use_open < hand_move < commit < effect_open <= effect_close < discard < use_close):
            violations.add("C3")
    if (
        not observation.processing_empty
        or observation.card_in_hand
        or not observation.card_in_discard
    ):
        violations.add("C3")
    if not (
        observation.invalid_rejected
        and observation.invalid_state_unchanged
        and observation.invalid_records_unchanged
    ):
        violations.add("C4")
    return violations


def _mutate_lifecycle(
    observation: CardUseLifecycleObservation,
    mode: str,
) -> CardUseLifecycleObservation:
    if mode == "reversed_offered_pair":
        return replace(
            observation,
            offered_targets=(
                *observation.offered_targets[:-1],
                tuple(reversed(observation.selected_targets)),
            ),
        )
    if mode == "duplicate_offered_subset":
        return replace(
            observation,
            offered_targets=(*observation.offered_targets, observation.offered_targets[0]),
        )
    if mode == "reversed_effect_targets":
        return replace(observation, effect_targets=tuple(reversed(observation.effect_targets)))
    if mode == "wrong_effect_parent":
        return replace(
            observation,
            effect_frame_parents=(ResolutionId(9999), *observation.effect_frame_parents[1:]),
        )
    if mode == "discard_before_effects":
        return replace(observation, discard_seq=observation.first_effect_open_seq)
    if mode == "commit_before_processing_move":
        return replace(
            observation,
            commit_seq=(
                None
                if observation.hand_to_processing_seq is None
                else observation.hand_to_processing_seq - 1
            ),
        )
    if mode == "processing_residue":
        return replace(observation, processing_empty=False)
    if mode == "accept_reversed_submission":
        return replace(observation, invalid_rejected=False)
    raise AssertionError(f"unknown card-use lifecycle mutation {mode!r}")


def test_production_card_use_lifecycle_matches_independent_target_frame_and_material_oracle() -> (
    None
):
    observation = _observe_card_use_lifecycle()

    assert observation.offered_targets and observation.selected_targets == (P1, P2)
    assert _card_use_window_violations(observation) == set()


def test_counterfactual_card_use_window_mutations_are_rejected_by_same_oracle() -> None:
    observation = _observe_card_use_lifecycle()

    expected_violations = {
        "reversed_offered_pair": "C1",
        "duplicate_offered_subset": "C1",
        "reversed_effect_targets": "C2",
        "wrong_effect_parent": "C2",
        "discard_before_effects": "C3",
        "commit_before_processing_move": "C3",
        "processing_residue": "C3",
        "accept_reversed_submission": "C4",
    }
    for mode, violation in expected_violations.items():
        mutated = _mutate_lifecycle(observation, mode)
        assert violation in _card_use_window_violations(mutated), mode
