"""Independent conformance evidence for chained elemental damage settlement."""

from __future__ import annotations

import ast
import importlib
import json
from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from sgs.contracts.ids import CardEffectId, CardId, PlayerId, SkillId
from sgs.engine.events import GameEvent
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import GameState, PlayerState, ZoneKind, ZoneRef
from sgs.experiment import evaluate_admission, load_candidate_catalog, load_ledger
from sgs.rules.domain import DamageEditor, DamageNature
from sgs.rules.domain.damage import typed_window
from sgs.rules.standard_military import build_target_deck
from sgs.rules.standard_military.basic import BasicCardRules
from sgs.rules.standard_military.play import CHAIN_KEY, CHAIN_NAMESPACE, is_chained
from sgs.simulation.runner import build_observation
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import drive

P1, P2, P3, P4, P5, P6 = (PlayerId(index) for index in range(1, 7))
ROOT = Path(__file__).resolve().parents[1]
S0 = ROOT / "rulesets" / "standard-military" / "s0"
MAP_PATH = S0 / "review-map.candidate.json"
DECK = ZoneRef(ZoneKind.DECK)
KEY = (CHAIN_NAMESPACE, CHAIN_KEY)


class _SceneProbe:
    """Capture public damage windows and optionally mutate test state."""

    def __init__(
        self,
        *,
        before: Callable[[GameEvent, GameState], None] | None = None,
        after: Callable[[GameEvent, GameState], None] | None = None,
        dying: Callable[[GameEvent, GameState], None] | None = None,
    ) -> None:
        self._callbacks = {
            "damage.before": before,
            "damage.after": after,
            "dying.enter": dying,
        }
        self.windows: list[
            tuple[str, PlayerId, dict[tuple[PlayerId, str, str], int], GameEvent]
        ] = []

    def collect(self, timing: str, event: GameEvent, state: GameState) -> tuple[Any, ...]:
        if timing in self._callbacks:
            assert len(event.targets) == 1
            self.windows.append((timing, event.targets[0], dict(state.marks), event))
            callback = self._callbacks[timing]
            if callback is not None:
                callback(event, state)
        return ()


def _runtime(
    seats: tuple[PlayerId, ...],
    *,
    probe: _SceneProbe | None = None,
) -> tuple[GameRuntime, BasicCardRules, MemoryRecorder, tuple[CardId, ...]]:
    cards = build_target_deck()
    players = tuple(
        PlayerState(player, f"seat-{player}", index + 1, health=4, max_health=4)
        for index, player in enumerate(seats)
    )
    state = GameState(cards, players)
    state.place_new_cards(tuple(card.id for card in cards), DECK)
    recorder = MemoryRecorder()
    runtime = GameRuntime(
        game_id="s0-chain-evidence",
        rules_version="audit-not-admitted",
        seed=37,
        state=state,
        scheduler=TurnScheduler(
            ("play",),
            tuple(player.id for player in players),
            lambda player: state.players[player].alive,
        ),
        triggers=probe if probe is not None else _SceneProbe(),
        decision_oracle=PolicyDecisionOracle({}),
        chance_oracle=SeededChanceOracle(37),
        recorder=recorder,
        observer=build_observation,
    )
    return runtime, BasicCardRules(runtime), recorder, tuple(card.id for card in cards[:2])


def _chained(mark: dict[tuple[PlayerId, str, str], int], player: PlayerId) -> bool:
    return mark.get((player, *KEY), 0) == 1


def _expected_chain_order(
    seats: tuple[PlayerId, ...],
    anchor: PlayerId,
    target: PlayerId,
    captured: frozenset[PlayerId],
) -> tuple[PlayerId, ...]:
    """Derive turn-anchored order solely from seats and trigger-time membership."""

    ordered = tuple(sorted(seats))
    start = ordered.index(anchor)
    return tuple(
        candidate
        for offset in range(len(ordered))
        if (candidate := ordered[(start + offset) % len(ordered)]) != target
        and candidate in captured
    )


@dataclass(frozen=True, slots=True)
class ChainResolutionObservation:
    seats: tuple[PlayerId, ...]
    anchor: PlayerId
    primary_target: PlayerId
    captured_at_trigger: frozenset[PlayerId]
    primary_after_window_index: int
    follow_up_before_indices: tuple[int, ...]
    follow_up_after_indices: tuple[int, ...]
    follow_up_targets: tuple[PlayerId, ...]
    primary_before_chained: bool
    primary_dying_chained: bool
    follow_up_before_chained: tuple[bool, ...]
    follow_up_after_chained: tuple[bool, ...]
    captured_marks_at_end: tuple[bool, ...]
    late_target: PlayerId
    late_target_mark_at_end: bool
    primary_hp_reduced: int
    primary_signature: tuple[Any, ...]
    primary_source_effect: int | None
    follow_up_amounts: tuple[int, ...]
    follow_up_reductions: tuple[int, ...]
    follow_up_signatures: tuple[tuple[Any, ...], ...]
    follow_up_source_effects: tuple[int | None, ...]
    follow_up_recursion_counts: tuple[int, ...]


def _chain_resolution_violations(observation: ChainResolutionObservation) -> set[str]:
    """Check source constraints independently of production chain helpers."""

    violations: set[str] = set()
    expected_order = _expected_chain_order(
        observation.seats,
        observation.anchor,
        observation.primary_target,
        observation.captured_at_trigger,
    )
    if observation.follow_up_targets != expected_order:
        violations.add("CE2")
    if not observation.primary_before_chained or observation.primary_dying_chained:
        violations.add("CE1")
    if (
        not observation.follow_up_before_indices
        or observation.primary_after_window_index >= min(observation.follow_up_before_indices)
        or len(observation.follow_up_before_indices) != len(observation.follow_up_targets)
        or len(observation.follow_up_after_indices) != len(observation.follow_up_targets)
    ):
        violations.add("CE2")
    if not all(
        before < after
        for before, after in zip(
            observation.follow_up_before_indices,
            observation.follow_up_after_indices,
            strict=False,
        )
    ):
        violations.add("CE2")
    if any(
        left >= right
        for left, right in zip(
            observation.follow_up_after_indices,
            observation.follow_up_before_indices[1:],
            strict=False,
        )
    ):
        violations.add("CE2")
    if (
        not all(observation.follow_up_before_chained)
        or any(observation.follow_up_after_chained)
        or any(observation.captured_marks_at_end)
    ):
        violations.add("CE3")
    if not observation.late_target_mark_at_end:
        violations.add("CE3")
    if any(amount != observation.primary_hp_reduced for amount in observation.follow_up_amounts):
        violations.add("CE3")
    if any(
        reduction != observation.primary_hp_reduced
        for reduction in observation.follow_up_reductions
    ):
        violations.add("CE3")
    if any(
        signature != observation.primary_signature for signature in observation.follow_up_signatures
    ):
        violations.add("CE3")
    if observation.primary_source_effect is None or any(
        source_effect != observation.primary_source_effect
        for source_effect in observation.follow_up_source_effects
    ):
        violations.add("CE3")
    if any(observation.follow_up_recursion_counts):
        violations.add("CE3")
    return violations


@dataclass(frozen=True, slots=True)
class NestedFollowUpObservation:
    targets: tuple[PlayerId, ...]
    signatures: tuple[tuple[Any, ...], ...]
    before_chained: tuple[bool, ...]
    after_chained: tuple[bool, ...]
    reductions: tuple[int, ...]
    recursion_counts: tuple[int, ...]
    source_alive_at_end: bool
    expected_source: PlayerId
    expected_card: CardId
    expected_skill: SkillId
    expected_effect: CardEffectId


def _nested_follow_up_violations(observation: NestedFollowUpObservation) -> set[str]:
    violations: set[str] = set()
    expected = (
        observation.expected_source,
        DamageNature.FIRE.value,
        observation.expected_card,
        observation.expected_skill,
        int(observation.expected_effect),
    )
    if observation.targets != (P3, P4, P5):
        violations.add("NE1")
    # P6 is alive when P4's window opens, then dies during it. P5 still
    # receives the captured follow-up with the same channel but no source.
    if observation.signatures != (expected, expected, (None, *expected[1:])):
        violations.add("NE2")
    if observation.before_chained != (True, True, False) or observation.after_chained != (
        False,
        False,
        False,
    ):
        violations.add("NE3")
    if observation.reductions != (1, 1, 1) or any(observation.recursion_counts):
        violations.add("NE4")
    if observation.source_alive_at_end:
        violations.add("NE5")
    return violations


@dataclass(frozen=True, slots=True)
class EligibilityObservation:
    gained_in_before_follow_up_targets: tuple[PlayerId, ...]
    gained_primary_mark_after: bool
    gained_other_mark_after: bool
    lost_in_before_follow_up_targets: tuple[PlayerId, ...]
    lost_primary_mark_after: bool
    lost_unrelated_mark_after: bool


def _eligibility_violations(observation: EligibilityObservation) -> set[str]:
    violations: set[str] = set()
    if (
        observation.gained_in_before_follow_up_targets != (P3,)
        or observation.gained_primary_mark_after
        or observation.gained_other_mark_after
    ):
        violations.add("CE1")
    if (
        observation.lost_in_before_follow_up_targets
        or observation.lost_primary_mark_after
        or not observation.lost_unrelated_mark_after
    ):
        violations.add("CE1")
    return violations


@dataclass(frozen=True, slots=True)
class NonTriggeringObservation:
    normal_follow_up_count: int
    normal_primary_chained: bool
    normal_other_chained: bool
    prevented: bool
    prevented_follow_up_count: int
    prevented_primary_chained: bool
    prevented_other_chained: bool


def _non_triggering_violations(observation: NonTriggeringObservation) -> set[str]:
    violations: set[str] = set()
    if (
        observation.normal_follow_up_count != 0
        or not observation.normal_primary_chained
        or not observation.normal_other_chained
    ):
        violations.add("CE4")
    if (
        not observation.prevented
        or observation.prevented_follow_up_count != 0
        or not observation.prevented_primary_chained
        or not observation.prevented_other_chained
    ):
        violations.add("CE4")
    return violations


def _main_chain_observation() -> ChainResolutionObservation:
    seats = (P1, P2, P3, P4, P5, P6)

    def chain_late_primary(event: GameEvent, state: GameState) -> None:
        if event.targets == (P2,):
            state.marks[(P5, *KEY)] = 1

    def chain_late_follow_up(event: GameEvent, state: GameState) -> None:
        if event.targets == (P4,):
            state.marks[(P6, *KEY)] = 1

    probe = _SceneProbe(after=chain_late_primary, dying=chain_late_follow_up)
    runtime, rules, _recorder, cards = _runtime(seats, probe=probe)
    state = runtime.state
    runtime.set_phase_context(1, P4, "play")
    for player in (P1, P2, P3, P4):
        runtime.set_mark(player, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    state.players[P2].health = 1
    state.players[P4].health = 1
    source_skill = SkillId("test.s0-chain/source")

    outcome = drive(
        runtime,
        rules.context.resolve_damage(
            P1,
            P2,
            3,
            nature=DamageNature.FIRE,
            card=cards[0],
            source_skill=source_skill,
            source_effect=CardEffectId(41),
        ),
    )

    indexed_windows = list(enumerate(probe.windows))
    before_windows = [item for item in indexed_windows if item[1][0] == "damage.before"]
    after_windows = [item for item in indexed_windows if item[1][0] == "damage.after"]
    dying_windows = [item for item in indexed_windows if item[1][0] == "dying.enter"]
    primary_before = next(item for item in before_windows if item[1][1] == P2)
    primary_after = next(item for item in after_windows if item[1][1] == P2)
    primary_dying = next(item for item in dying_windows if item[1][1] == P2)
    follow_up_before = [item for item in before_windows if item[1][1] != P2]
    follow_up_after = [item for item in after_windows if item[1][1] != P2]
    follow_up_targets = tuple(item[1][1] for item in follow_up_after)
    primary_event = primary_before[1][3]
    primary_signature = (
        primary_event.actor,
        primary_event.payload.get("nature"),
        primary_event.source_card,
        primary_event.source_skill,
    )
    captured = frozenset({P1, P2, P3, P4, P5})
    return ChainResolutionObservation(
        seats=seats,
        anchor=P4,
        primary_target=P2,
        captured_at_trigger=captured,
        primary_after_window_index=primary_after[0],
        follow_up_before_indices=tuple(item[0] for item in follow_up_before),
        follow_up_after_indices=tuple(item[0] for item in follow_up_after),
        follow_up_targets=follow_up_targets,
        primary_before_chained=_chained(primary_before[1][2], P2),
        primary_dying_chained=_chained(primary_dying[1][2], P2),
        follow_up_before_chained=tuple(
            _chained(item[1][2], item[1][1]) for item in follow_up_before
        ),
        follow_up_after_chained=tuple(_chained(item[1][2], item[1][1]) for item in follow_up_after),
        captured_marks_at_end=tuple(is_chained(state, player) for player in captured),
        late_target=P6,
        late_target_mark_at_end=is_chained(state, P6),
        primary_hp_reduced=outcome.hp_reduced,
        primary_signature=primary_signature,
        primary_source_effect=primary_event.payload.get("source_effect"),
        follow_up_amounts=tuple(item.dealt for item in outcome.follow_up),
        follow_up_reductions=tuple(item.hp_reduced for item in outcome.follow_up),
        follow_up_signatures=tuple(
            (
                item[1][3].actor,
                item[1][3].payload.get("nature"),
                item[1][3].source_card,
                item[1][3].source_skill,
            )
            for item in follow_up_before
        ),
        follow_up_source_effects=tuple(
            item[1][3].payload.get("source_effect") for item in follow_up_before
        ),
        follow_up_recursion_counts=tuple(len(item.follow_up) for item in outcome.follow_up),
    )


def _nested_follow_up_observation() -> NestedFollowUpObservation:
    expected_card = CardId(10)
    expected_skill = SkillId("test.s0-chain/nested-source")
    expected_effect = CardEffectId(43)

    def change_during_follow_up(event: GameEvent, state: GameState) -> None:
        if event.targets != (P4,):
            return
        # The source dies nonterminally and a later captured target loses its
        # chain mark before its own turn in the already-triggered chain event.
        state.players[P6].alive = False
        state.players[P6].health = 0
        state.marks[(P5, *KEY)] = 0

    probe = _SceneProbe(before=change_during_follow_up)
    runtime, rules, _recorder, _cards = _runtime((P1, P2, P3, P4, P5, P6), probe=probe)
    runtime.set_phase_context(1, P1, "play")
    for player in (P2, P3, P4, P5):
        runtime.set_mark(player, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    outcome = drive(
        runtime,
        rules.context.resolve_damage(
            P6,
            P2,
            1,
            nature=DamageNature.FIRE,
            card=expected_card,
            source_skill=expected_skill,
            source_effect=expected_effect,
        ),
    )
    follow_up_before = [
        event
        for timing, _target, _marks, event in probe.windows
        if timing == "damage.before" and event.targets != (P2,)
    ]
    follow_up_before_records = [
        (marks, event)
        for timing, _target, marks, event in probe.windows
        if timing == "damage.before" and event.targets != (P2,)
    ]
    follow_up_after_records = [
        (marks, event)
        for timing, _target, marks, event in probe.windows
        if timing == "damage.after" and event.targets != (P2,)
    ]
    return NestedFollowUpObservation(
        targets=tuple(event.targets[0] for event in follow_up_before),
        signatures=tuple(
            (
                event.actor,
                event.payload.get("nature"),
                event.source_card,
                event.source_skill,
                event.payload.get("source_effect"),
            )
            for event in follow_up_before
        ),
        before_chained=tuple(
            _chained(marks, event.targets[0]) for marks, event in follow_up_before_records
        ),
        after_chained=tuple(
            _chained(marks, event.targets[0]) for marks, event in follow_up_after_records
        ),
        reductions=tuple(item.hp_reduced for item in outcome.follow_up),
        recursion_counts=tuple(len(item.follow_up) for item in outcome.follow_up),
        source_alive_at_end=runtime.state.players[P6].alive,
        expected_source=P6,
        expected_card=expected_card,
        expected_skill=expected_skill,
        expected_effect=expected_effect,
    )


def _eligibility_observation() -> EligibilityObservation:
    def gain_in_before(event: GameEvent, state: GameState) -> None:
        if event.targets == (P2,):
            state.marks[(P2, *KEY)] = 1

    gained_probe = _SceneProbe(before=gain_in_before)
    runtime, rules, _recorder, _cards = _runtime(
        (P1, P2, P3),
        probe=gained_probe,
    )
    state = runtime.state
    runtime.set_phase_context(1, P1, "play")
    runtime.set_mark(P3, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    drive(
        runtime,
        rules.context.resolve_damage(P1, P2, 1, nature=DamageNature.FIRE),
    )
    gained_targets = tuple(
        target
        for timing, target, _marks, _event in gained_probe.windows
        if timing == "damage.after" and target != P2
    )

    def lose_in_before(event: GameEvent, state: GameState) -> None:
        if event.targets == (P2,):
            state.marks[(P2, *KEY)] = 0

    lost_probe = _SceneProbe(before=lose_in_before)
    lost_runtime, lost_rules, _lost_recorder, _lost_cards = _runtime(
        (P1, P2, P3),
        probe=lost_probe,
    )
    lost_state = lost_runtime.state
    lost_runtime.set_phase_context(1, P1, "play")
    for player in (P2, P3):
        lost_runtime.set_mark(player, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    drive(
        lost_runtime,
        lost_rules.context.resolve_damage(P1, P2, 1, nature=DamageNature.FIRE),
    )
    lost_targets = tuple(
        target
        for timing, target, _marks, _event in lost_probe.windows
        if timing == "damage.after" and target != P2
    )
    return EligibilityObservation(
        gained_in_before_follow_up_targets=gained_targets,
        gained_primary_mark_after=is_chained(state, P2),
        gained_other_mark_after=is_chained(state, P3),
        lost_in_before_follow_up_targets=lost_targets,
        lost_primary_mark_after=is_chained(lost_state, P2),
        lost_unrelated_mark_after=is_chained(lost_state, P3),
    )


def _non_triggering_observation() -> NonTriggeringObservation:
    runtime, rules, _recorder, _cards = _runtime((P1, P2, P3))
    state = runtime.state
    runtime.set_phase_context(1, P1, "play")
    for player in (P2, P3):
        runtime.set_mark(player, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    normal = drive(
        runtime,
        rules.context.resolve_damage(P1, P2, 1, nature=DamageNature.NORMAL),
    )

    def prevent(event: GameEvent, state: GameState) -> None:
        del state
        window = typed_window(event)
        assert isinstance(window, DamageEditor)
        window.prevent("s0 chain evidence")

    prevented_runtime, prevented_rules, _prevented_recorder, _prevented_cards = _runtime(
        (P1, P2, P3),
        probe=_SceneProbe(before=prevent),
    )
    prevented_state = prevented_runtime.state
    prevented_runtime.set_phase_context(1, P1, "play")
    for player in (P2, P3):
        prevented_runtime.set_mark(player, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    prevented = drive(
        prevented_runtime,
        prevented_rules.context.resolve_damage(P1, P2, 1, nature=DamageNature.FIRE),
    )
    return NonTriggeringObservation(
        normal_follow_up_count=len(normal.follow_up),
        normal_primary_chained=is_chained(state, P2),
        normal_other_chained=is_chained(state, P3),
        prevented=prevented.prevented,
        prevented_follow_up_count=len(prevented.follow_up),
        prevented_primary_chained=is_chained(prevented_state, P2),
        prevented_other_chained=is_chained(prevented_state, P3),
    )


def test_production_chain_semantics_match_independent_source_constraints() -> None:
    observation = _main_chain_observation()
    assert observation.follow_up_targets == (P4, P5, P1, P3)
    assert observation.primary_hp_reduced == 1
    assert observation.follow_up_amounts == (1, 1, 1, 1)
    assert observation.follow_up_reductions == (1, 1, 1, 1)
    assert observation.primary_source_effect == 41
    assert observation.follow_up_source_effects == (41, 41, 41, 41)
    assert observation.late_target_mark_at_end
    assert _chain_resolution_violations(observation) == set()

    nested = _nested_follow_up_observation()
    assert nested.targets == (P3, P4, P5)
    assert _nested_follow_up_violations(nested) == set()

    eligibility = _eligibility_observation()
    assert eligibility.gained_in_before_follow_up_targets == (P3,)
    assert _eligibility_violations(eligibility) == set()

    non_triggering = _non_triggering_observation()
    assert _non_triggering_violations(non_triggering) == set()


def test_counterfactual_chain_mutations_are_rejected_by_same_oracles() -> None:
    correct = ChainResolutionObservation(
        seats=(P1, P2, P3, P4, P5, P6),
        anchor=P4,
        primary_target=P2,
        captured_at_trigger=frozenset({P1, P2, P3, P4, P5}),
        primary_after_window_index=3,
        follow_up_before_indices=(4, 6, 8, 10),
        follow_up_after_indices=(5, 7, 9, 11),
        follow_up_targets=(P4, P5, P1, P3),
        primary_before_chained=True,
        primary_dying_chained=False,
        follow_up_before_chained=(True, True, True, True),
        follow_up_after_chained=(False, False, False, False),
        captured_marks_at_end=(False, False, False, False, False),
        late_target=P6,
        late_target_mark_at_end=True,
        primary_hp_reduced=1,
        primary_signature=(P1, "fire", 10, "test.s0-chain/source"),
        primary_source_effect=41,
        follow_up_amounts=(1, 1, 1, 1),
        follow_up_reductions=(1, 1, 1, 1),
        follow_up_signatures=((P1, "fire", 10, "test.s0-chain/source"),) * 4,
        follow_up_source_effects=(41, 41, 41, 41),
        follow_up_recursion_counts=(0, 0, 0, 0),
    )
    assert _chain_resolution_violations(correct) == set()
    assert "CE1" in _chain_resolution_violations(replace(correct, primary_dying_chained=True))
    assert "CE2" in _chain_resolution_violations(
        replace(correct, follow_up_targets=(P5, P4, P1, P3))
    )
    assert "CE2" in _chain_resolution_violations(replace(correct, primary_after_window_index=5))
    assert "CE3" in _chain_resolution_violations(replace(correct, follow_up_amounts=(3, 3, 3, 3)))
    assert "CE3" in _chain_resolution_violations(
        replace(correct, follow_up_signatures=((P1, "normal", 10, "other"),) * 4)
    )
    assert "CE3" in _chain_resolution_violations(
        replace(correct, follow_up_recursion_counts=(1, 0, 0, 0))
    )
    assert "CE3" in _chain_resolution_violations(
        replace(correct, follow_up_source_effects=(41, None, 41, 41))
    )
    assert "CE3" in _chain_resolution_violations(replace(correct, late_target_mark_at_end=False))

    nested = NestedFollowUpObservation(
        targets=(P3, P4, P5),
        signatures=tuple(
            (source, "fire", CardId(10), SkillId("test.s0-chain/nested-source"), 43)
            for source in (P6, P6, None)
        ),
        before_chained=(True, True, False),
        after_chained=(False, False, False),
        reductions=(1, 1, 1),
        recursion_counts=(0, 0, 0),
        source_alive_at_end=False,
        expected_source=P6,
        expected_card=CardId(10),
        expected_skill=SkillId("test.s0-chain/nested-source"),
        expected_effect=CardEffectId(43),
    )
    assert _nested_follow_up_violations(nested) == set()
    assert "NE1" in _nested_follow_up_violations(replace(nested, targets=(P3, P5)))
    assert "NE2" in _nested_follow_up_violations(
        replace(nested, signatures=((*nested.signatures[0][:-1], 44),) * 3)
    )
    assert "NE2" in _nested_follow_up_violations(
        replace(nested, signatures=nested.signatures[:1] * 3)
    )
    assert "NE3" in _nested_follow_up_violations(replace(nested, before_chained=(True, True, True)))
    assert "NE4" in _nested_follow_up_violations(replace(nested, reductions=(1, 0, 1)))
    assert "NE5" in _nested_follow_up_violations(replace(nested, source_alive_at_end=True))

    eligibility = EligibilityObservation(
        gained_in_before_follow_up_targets=(P3,),
        gained_primary_mark_after=False,
        gained_other_mark_after=False,
        lost_in_before_follow_up_targets=(),
        lost_primary_mark_after=False,
        lost_unrelated_mark_after=True,
    )
    assert _eligibility_violations(eligibility) == set()
    assert "CE1" in _eligibility_violations(
        replace(eligibility, gained_in_before_follow_up_targets=())
    )
    assert "CE1" in _eligibility_violations(replace(eligibility, lost_unrelated_mark_after=False))

    non_triggering = NonTriggeringObservation(
        normal_follow_up_count=0,
        normal_primary_chained=True,
        normal_other_chained=True,
        prevented=True,
        prevented_follow_up_count=0,
        prevented_primary_chained=True,
        prevented_other_chained=True,
    )
    assert _non_triggering_violations(non_triggering) == set()
    assert "CE4" in _non_triggering_violations(replace(non_triggering, normal_follow_up_count=1))
    assert "CE4" in _non_triggering_violations(
        replace(non_triggering, prevented_other_chained=False)
    )


def _test_nodes() -> set[str]:
    nodes: set[str] = set()
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                nodes.add(f"tests/{path.name}::{node.name}")
    return nodes


def test_chain_evidence_is_linked_and_admission_stays_blocked() -> None:
    data = json.loads(MAP_PATH.read_text(encoding="utf-8"))
    review = next(item for item in data["reviews"] if item["id"] == "review.chain-evidence")
    assert review["obligation"] == "timing:attribute-and-linked-chain"
    assert review["source_locator"].startswith(f"{data['baseline']} sn=118 H/J")
    verification = review["evidence_verification"]
    assert verification["test_module"] == "tests/test_s0_chain_evidence.py"
    assert {item["id"] for item in review["independent_expectations"]} == {
        "CE1",
        "CE2",
        "CE3",
        "CE4",
        "CE5",
    }
    assert {item["id"] for item in review["counterfactual_mutations"]} == {
        "CEM1",
        "CEM2",
        "CEM3",
        "CEM4",
        "CEM5",
    }
    known_tests = _test_nodes()
    for node_id in review["evidence_tests"]:
        assert node_id in known_tests
    for spec in review["implementation"]:
        module_name, attribute = spec.split(":", 1)
        target: Any = importlib.import_module(module_name)
        for part in attribute.split("."):
            assert hasattr(target, part), spec
            target = getattr(target, part)

    catalog = load_candidate_catalog(S0 / "manifest")
    ledger = load_ledger(S0 / "coverage.candidate.json")
    report = evaluate_admission(catalog, ledger)
    assert ledger.entries == ()
    assert catalog.status == "candidate-not-locked"
    assert report.status == "blocked"
    assert (report.required, report.covered) == (131, 0)
    assert verification["admission"] == {
        "status": "blocked",
        "formal_covered": False,
        "reason": (
            "ruleset remains candidate-not-locked; candidate obligation evidence "
            "does not change the 130-required/0-covered admission report"
        ),
    }
