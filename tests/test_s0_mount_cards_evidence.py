"""Independent source-derived evidence for the seven target mount cards.

The selected 2018 terminology defines distance on the living-seat ring,
distinguishes offensive and defensive mounts, gives directional examples for
赤兔 and 的卢, and clamps additive results to at least one (sn=110). The
equipment list names the seven target mounts and prints the -1/+1 offensive or
defensive templates (sn=123). The identity-deck annotation gives each target
mount's sign (sn=129).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import RuleContext
from sgs.rules.domain.dying import die
from sgs.rules.standard_military.basic import (
    BasicCardRules,
    BasicRuleViolation,
)
from sgs.rules.standard_military.equipment import (
    EquipmentCardRules,
    EquipmentRuleViolation,
    EquipUseStatus,
)
from sgs.rules.standard_military.tricks import (
    SNATCH,
    TrickCardRules,
    TrickRuleViolation,
)
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2, P3, P4, P5, P6 = (PlayerId(index) for index in range(1, 7))
MountKind = Literal["offensive_mount", "defensive_mount"]

# Independent source constants: sn=123 category/phrase plus sn=129 identity list.
MOUNTS: dict[str, tuple[MountKind, int, str]] = {
    "赤兔": ("offensive_mount", -1, "大宛"),
    "大宛": ("offensive_mount", -1, "紫骍"),
    "紫骍": ("offensive_mount", -1, "赤兔"),
    "的卢": ("defensive_mount", 1, "绝影"),
    "绝影": ("defensive_mount", 1, "爪黄飞电"),
    "爪黄飞电": ("defensive_mount", 1, "骅骝"),
    "骅骝": ("defensive_mount", 1, "的卢"),
}


def _seat_distance(living: tuple[PlayerId, ...], source: PlayerId, target: PlayerId) -> int:
    if source == target:
        return 0
    source_index = living.index(source)
    target_index = living.index(target)
    difference = abs(source_index - target_index)
    return min(difference, len(living) - difference)


def _source_distance(
    living: tuple[PlayerId, ...],
    owner: PlayerId,
    kind: MountKind,
    delta: int,
    source: PlayerId,
    target: PlayerId,
) -> int:
    if source == target:
        return 0
    contribution = 0
    if source == owner and kind == "offensive_mount":
        contribution = delta
    if target == owner and kind == "defensive_mount":
        contribution = delta
    return max(1, _seat_distance(living, source, target) + contribution)


@dataclass(frozen=True, slots=True)
class PlayIntegrationObservation:
    primary_status: str
    secondary_rejected: bool
    secondary_preserved_state: bool


@dataclass(frozen=True, slots=True)
class MountObservation:
    name: str
    source_mount: CardId
    ring: tuple[PlayerId, ...]
    owner: PlayerId
    directed_distances: tuple[tuple[PlayerId, PlayerId, int], ...]
    committed_name: str
    committed_materials: tuple[CardId, ...]
    committed_operation: str
    use_targets: tuple[PlayerId, ...]
    equipment_after_first: tuple[str, ...]
    processing_empty: bool
    pending_effects: int
    open_resolutions: bool
    decision_count: int
    committed_event_count: int
    pre_phase_rejected_without_change: bool
    foreign_user_rejected_without_change: bool
    replaced_name: str | None
    equipment_after_replacement: tuple[str, ...]
    discard_after_replacement: tuple[str, ...]
    dead_owner: bool
    death_equipment: tuple[str, ...]
    death_discard: tuple[str, ...]
    post_death_ring: tuple[PlayerId, ...]
    post_death_distance: int
    play: PlayIntegrationObservation


def _equipment_names(state: GameState, *zones: ZoneRef) -> tuple[str, ...]:
    names: list[str] = []
    for zone in zones:
        for card in state.cards_in(zone):
            names.append(state.cards[card].name)
    return tuple(names)


def _observe_play_integration(name: str, kind: MountKind) -> PlayIntegrationObservation:
    if kind == "offensive_mount":
        runtime, _basic_rules, recorder, ids = _runtime(
            {1: (name, SNATCH), 3: ("桃", "杀")}, seats=(1, 2, 3, 4)
        )
        state = runtime.state
        mount, snatch = ids[1]
        enter_play(runtime, 1, 1)
        drive(runtime, EquipmentCardRules(runtime).use_equip(P1, mount))
        snatch_outcome = drive(runtime, TrickCardRules(runtime).use_snatch(P1, snatch, P3))
        primary_status = snatch_outcome.status.value
        assert snatch_outcome.chosen == ids[3][0]
        enter_play(runtime, 3, 2)
        slash = ids[3][1]
        before = state.snapshot()
        records_before = len(recorder.records)
        try:
            drive(runtime, BasicCardRules(runtime).use_slash(P3, slash, P1))
        except BasicRuleViolation:
            rejected = True
        else:
            rejected = False
        preserved = state.snapshot() == before and len(recorder.records) == records_before
        return PlayIntegrationObservation(primary_status, rejected, preserved)

    runtime, _basic_rules, recorder, ids = _runtime(
        {1: (name, "杀"), 2: (SNATCH,)}, seats=(1, 2, 3, 4)
    )
    state = runtime.state
    mount, slash = ids[1]
    enter_play(runtime, 1, 1)
    drive(runtime, EquipmentCardRules(runtime).use_equip(P1, mount))
    enter_play(runtime, 2, 2)
    before = state.snapshot()
    records_before = len(recorder.records)
    try:
        drive(runtime, TrickCardRules(runtime).use_snatch(P2, ids[2][0], P1))
    except TrickRuleViolation:
        rejected = True
    else:
        rejected = False
    preserved = state.snapshot() == before and len(recorder.records) == records_before
    enter_play(runtime, 1, 3)
    slash_outcome = drive(runtime, BasicCardRules(runtime).use_slash(P1, slash, P2))
    return PlayIntegrationObservation(slash_outcome.status.value, rejected, preserved)


def _observe_mount(name: str) -> MountObservation:
    replacement_name = MOUNTS[name][2]
    runtime, _basic_rules, recorder, ids = _runtime(
        {1: (name, replacement_name)}, seats=(1, 2, 3, 4, 5, 6)
    )
    state = runtime.state
    mount, replacement = ids[1]
    rules = EquipmentCardRules(runtime)

    before = state.snapshot()
    records_before = len(recorder.records)
    try:
        drive(runtime, rules.use_equip(P1, mount))
    except EquipmentRuleViolation:
        pre_phase_rejected = state.snapshot() == before and len(recorder.records) == records_before
    else:
        pre_phase_rejected = False

    enter_play(runtime, 2, 2)
    before_foreign = state.snapshot()
    records_before_foreign = len(recorder.records)
    try:
        drive(runtime, rules.use_equip(P2, mount))
    except EquipmentRuleViolation:
        foreign_rejected = (
            state.snapshot() == before_foreign and len(recorder.records) == records_before_foreign
        )
    else:
        foreign_rejected = False

    enter_play(runtime, 1, 3)
    outcome = drive(runtime, rules.use_equip(P1, mount))
    assert outcome.status is EquipUseStatus.EQUIPPED
    queries = RuleContext.wrap(runtime).queries
    ring = tuple(player.id for player in sorted(state.alive_players(), key=lambda p: p.seat))
    directed = tuple(
        (source, target, queries.distance(source, target))
        for source in ring
        for target in ring
        if source != target
    )
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    committed_event_count = sum(
        event.timing == "card_committed" and event.actor == P1 and event.source_card == mount
        for event in events
    )
    pending_effects = sum(
        int(rules.context.card_uses.is_pending(effect)) for effect in outcome.effects
    )
    decisions = sum(isinstance(record, DecisionRecord) for record in recorder.records)
    equipment_after_first = _equipment_names(state, ZoneRef(ZoneKind.EQUIPMENT, P1))

    replacement_outcome = drive(runtime, rules.use_equip(P1, replacement))
    assert replacement_outcome.status is EquipUseStatus.EQUIPPED
    replaced_name = (
        None
        if replacement_outcome.replaced is None
        else state.cards[replacement_outcome.replaced].name
    )
    equipment_after_replacement = _equipment_names(state, ZoneRef(ZoneKind.EQUIPMENT, P1))
    discard_after_replacement = _equipment_names(state, ZoneRef(ZoneKind.DISCARD))

    death_runtime, _death_basic, _death_recorder, death_ids = _runtime(
        {1: (name,)}, seats=(1, 2, 3, 4)
    )
    death_state = death_runtime.state
    death_mount = death_ids[1][0]
    enter_play(death_runtime, 1, 1)
    death_rules = EquipmentCardRules(death_runtime)
    drive(death_runtime, death_rules.use_equip(P1, death_mount))
    drive(death_runtime, die(death_rules.context, P1, None))
    post_death_ring = tuple(
        player.id for player in sorted(death_state.alive_players(), key=lambda p: p.seat)
    )
    post_death_distance = RuleContext.wrap(death_runtime).queries.distance(P2, P4)

    return MountObservation(
        name=name,
        source_mount=mount,
        ring=ring,
        owner=P1,
        directed_distances=directed,
        committed_name=outcome.committed.logical.name,
        committed_materials=outcome.committed.logical.materials,
        committed_operation=outcome.committed.logical.operation.value,
        use_targets=outcome.use.targets,
        equipment_after_first=equipment_after_first,
        processing_empty=not state.cards_in(ZoneRef(ZoneKind.PROCESSING)),
        pending_effects=pending_effects,
        open_resolutions=bool(rules.context.resolutions.stack),
        decision_count=decisions,
        committed_event_count=committed_event_count,
        pre_phase_rejected_without_change=pre_phase_rejected,
        foreign_user_rejected_without_change=foreign_rejected,
        replaced_name=replaced_name,
        equipment_after_replacement=equipment_after_replacement,
        discard_after_replacement=discard_after_replacement,
        dead_owner=not death_state.players[P1].alive,
        death_equipment=_equipment_names(death_state, ZoneRef(ZoneKind.EQUIPMENT, P1)),
        death_discard=_equipment_names(death_state, ZoneRef(ZoneKind.DISCARD)),
        post_death_ring=post_death_ring,
        post_death_distance=post_death_distance,
        play=_observe_play_integration(name, MOUNTS[name][0]),
    )


def _violations(observation: MountObservation, name: str) -> set[str]:
    kind, delta, replacement_name = MOUNTS[name]
    violations: set[str] = set()
    if (
        observation.name != name
        or observation.committed_name != name
        or observation.committed_materials != (observation.source_mount,)
        or observation.committed_operation != "use"
        or observation.use_targets != (observation.owner,)
        or observation.equipment_after_first != (name,)
        or observation.decision_count != 0
        or observation.committed_event_count != 1
        or not observation.pre_phase_rejected_without_change
        or not observation.foreign_user_rejected_without_change
    ):
        violations.add("M1_USE_AND_COMMITMENT")
    expected_distances = tuple(
        (
            source,
            target,
            _source_distance(observation.ring, observation.owner, kind, delta, source, target),
        )
        for source in observation.ring
        for target in observation.ring
        if source != target
    )
    if observation.directed_distances != expected_distances:
        violations.add("M2_DIRECTIONAL_DISTANCE_AND_FLOOR")
    if (
        observation.replaced_name != name
        or observation.equipment_after_replacement != (replacement_name,)
        or observation.discard_after_replacement != (name,)
    ):
        violations.add("M3_REPLACEMENT")
    expected_primary = "gained" if kind == "offensive_mount" else "damaged"
    if (
        observation.play.primary_status != expected_primary
        or not observation.play.secondary_rejected
        or not observation.play.secondary_preserved_state
    ):
        violations.add("M4_PRODUCTION_GAMEPLAY")
    post_death_expected = _seat_distance(observation.post_death_ring, P2, P4)
    if (
        not observation.dead_owner
        or observation.death_equipment
        or observation.death_discard != (name,)
        or observation.owner in observation.post_death_ring
        or observation.post_death_distance != post_death_expected
    ):
        violations.add("M5_DEATH_CLEANUP")
    if (
        not observation.processing_empty
        or observation.pending_effects
        or observation.open_resolutions
    ):
        violations.add("M6_LEDGER_CLOSURE")
    return violations


def _assert_mount(name: str) -> None:
    observation = _observe_mount(name)
    assert _violations(observation, name) == set(), observation


def test_chitu_matches_source_mount_lifecycle_and_directed_distance() -> None:
    _assert_mount("赤兔")


def test_dawan_matches_source_mount_lifecycle_and_directed_distance() -> None:
    _assert_mount("大宛")


def test_zixing_matches_source_mount_lifecycle_and_directed_distance() -> None:
    _assert_mount("紫骍")


def test_dilu_matches_source_mount_lifecycle_and_directed_distance() -> None:
    _assert_mount("的卢")


def test_jueying_matches_source_mount_lifecycle_and_directed_distance() -> None:
    _assert_mount("绝影")


def test_zhuahuangfeidian_matches_source_mount_lifecycle_and_directed_distance() -> None:
    _assert_mount("爪黄飞电")


def test_hualiu_matches_source_mount_lifecycle_and_directed_distance() -> None:
    _assert_mount("骅骝")


def test_mount_source_oracle_rejects_counterfactual_mutations() -> None:
    observation = _observe_mount("赤兔")
    assert _violations(observation, "赤兔") == set()

    wrong_reverse = tuple(
        (source, target, 2 if (source, target) == (P4, P1) else distance)
        for source, target, distance in observation.directed_distances
    )
    assert "M2_DIRECTIONAL_DISTANCE_AND_FLOOR" in _violations(
        replace(observation, directed_distances=wrong_reverse), "赤兔"
    )
    assert "M1_USE_AND_COMMITMENT" in _violations(
        replace(observation, equipment_after_first=("赤兔", "赤兔")), "赤兔"
    )
    assert "M3_REPLACEMENT" in _violations(
        replace(observation, equipment_after_replacement=("大宛", "赤兔")), "赤兔"
    )
    assert "M4_PRODUCTION_GAMEPLAY" in _violations(
        replace(
            observation,
            play=replace(observation.play, primary_status="evaded"),
        ),
        "赤兔",
    )
    assert "M5_DEATH_CLEANUP" in _violations(
        replace(observation, death_equipment=("赤兔",)), "赤兔"
    )
    assert "M6_LEDGER_CLOSURE" in _violations(replace(observation, pending_effects=1), "赤兔")
