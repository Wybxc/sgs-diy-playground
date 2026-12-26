"""Independent source-derived evidence for Indulgence, Supply Shortage and Lightning.

sn=122 gives:
- 乐不思蜀: target another character, judge; non-heart skips the play phase.
- 兵粮寸断: target another character at distance one; non-club skips the draw phase.
- 闪电: play-phase target self; judge, and spade 2–9 deals 3 unsourced thunder damage.
  Its special judge-phase use changes the discard destination to the next legal
  judge zone when judgment fails or that special use is nullified. By sn=117
  the play-phase placement ends before any before-effect window.
sn=115 fixes the phase-entry set and newest-first judgment order; sn=118 O and
sn=112 require live revalidation and stop dead participants from later effects.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.standard_military.delayed import (
    INDULGENCE,
    LIGHTNING,
    SUPPLY_SHORTAGE,
    DelayedTrickUseStatus,
)
from sgs.rules.standard_military.phases import DRAW_PHASE, PLAY_PHASE
from sgs.rules.standard_military.tricks import NULLIFY, TrickCardRules
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_delayed_tricks import (
    P1,
    P2,
    P3,
    P4,
    _deck_card,
    _enter_judge,
    _nullify_in_judge_only,
    _put_judge,
    _runtime,
    _set_top,
    _top_lightning_failure,
    _top_lightning_success,
    _top_with_suit,
)


def _decisions(recorder: MemoryRecorder) -> list[DecisionRecord]:
    return [record for record in recorder.records if isinstance(record, DecisionRecord)]


def _events(recorder: MemoryRecorder) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def _zone_ids(state: GameState, zone: ZoneRef) -> tuple[CardId, ...]:
    return state.cards_in(zone)


@dataclass(frozen=True, slots=True)
class SkipTrickExpectation:
    name: str
    delayed_card: CardId
    judgment_card: CardId
    judgment_suit: str
    avoid_suit: str
    skip_phase: str
    owner: PlayerId


@dataclass(frozen=True, slots=True)
class SkipTrickObservation:
    placement_status: str
    destination: PlayerId | None
    in_target_judge_after_placement: bool
    placement_decisions: int
    judged: tuple[CardId, ...]
    resolved_names: tuple[str, ...]
    resolution_nullified: bool
    judgment_card: CardId | None
    judgment_suit: str | None
    judgment_rank: int | None
    skipped_phase: str | None
    skipped_phase_id: int | None
    scheduler_skipped: tuple[tuple[PlayerId, str, int], ...]
    skipped_ids_match: bool
    next_phase_after: str | None
    judgment_event_count: int
    resolved_event_cards: tuple[CardId, ...]
    judge_zone_empty: bool
    processing_empty: bool
    discard_ids: tuple[CardId, ...]
    decision_count: int
    pending_effects: int
    open_resolutions: bool


def _skip_violations(
    observation: SkipTrickObservation, expectation: SkipTrickExpectation
) -> set[str]:
    violations: set[str] = set()
    if (
        observation.placement_status != "placed"
        or observation.destination != expectation.owner
        or not observation.in_target_judge_after_placement
        or observation.placement_decisions != 0
    ):
        violations.add("S1_PLACEMENT")
    if (
        observation.judged != (expectation.delayed_card,)
        or observation.resolved_names != (expectation.name,)
        or observation.resolution_nullified
        or observation.judgment_card != expectation.judgment_card
        or observation.judgment_suit != expectation.judgment_suit
        or observation.judgment_rank is None
        or observation.judgment_event_count != 1
        or observation.resolved_event_cards != (expectation.delayed_card,)
    ):
        violations.add("S2_JUDGMENT_AND_RESOLVED_FACTS")
    should_skip = expectation.judgment_suit != expectation.avoid_suit
    if should_skip:
        expected_next = PLAY_PHASE if expectation.skip_phase == DRAW_PHASE else DRAW_PHASE
        if (
            observation.skipped_phase != expectation.skip_phase
            or observation.skipped_phase_id is None
            or observation.scheduler_skipped
            != (
                (
                    expectation.owner,
                    expectation.skip_phase,
                    observation.skipped_phase_id,
                ),
            )
            or not observation.skipped_ids_match
            or observation.next_phase_after != expected_next
        ):
            violations.add("S3_SKIP_POLARITY_AND_PHASE")
    elif (
        observation.skipped_phase is not None
        or observation.skipped_phase_id is not None
        or observation.scheduler_skipped
        or not observation.skipped_ids_match
        or observation.next_phase_after != DRAW_PHASE
    ):
        violations.add("S3_SKIP_POLARITY_AND_PHASE")
    if (
        not observation.judge_zone_empty
        or not observation.processing_empty
        or observation.discard_ids != (expectation.judgment_card, expectation.delayed_card)
    ):
        violations.add("S4_MATERIAL_SETTLEMENT")
    if (
        observation.decision_count != 0
        or observation.pending_effects
        or observation.open_resolutions
    ):
        violations.add("S5_LEDGER_CLOSURE")
    return violations


def _observe_skip_trick(
    name: str, judgment_suit: str
) -> tuple[SkipTrickObservation, SkipTrickExpectation]:
    runtime, _basic_rules, recorder, ids = _runtime({1: (name,), 2: ()}, seats=(1, 2, 3))
    state = runtime.state
    delayed = ids[1][0]
    tricks = TrickCardRules(runtime)
    enter_play(runtime, 1, 1)
    if name == INDULGENCE:
        placement = drive(runtime, tricks.use_indulgence(P1, delayed, P2))
    else:
        assert name == SUPPLY_SHORTAGE
        placement = drive(runtime, tricks.use_supply_shortage(P1, delayed, P2))
    placement_decisions = len(_decisions(recorder))
    in_judge = delayed in state.cards_in(ZoneRef(ZoneKind.JUDGE, P2))
    judgment_card = _top_with_suit(state, judgment_suit)
    _set_top(state, judgment_card)
    scheduler, phase_rules = _enter_judge(runtime, P2, order=(P2, P1, P3))

    judge_outcome = drive(runtime, phase_rules.resolve_judge_phase(P2))
    resolution = judge_outcome.resolutions[0]
    next_job = scheduler.next_phase()
    if resolution.skipped_phase == PLAY_PHASE:
        scheduler.next_phase()
    skipped = tuple((item.player, item.phase, item.phase_id) for item in scheduler.skipped)
    events = _events(recorder)
    pending = sum(int(tricks.context.card_uses.is_pending(effect)) for effect in placement.effects)
    observation = SkipTrickObservation(
        placement_status=placement.status.value,
        destination=placement.destination,
        in_target_judge_after_placement=in_judge,
        placement_decisions=placement_decisions,
        judged=judge_outcome.judged,
        resolved_names=tuple(item.name for item in judge_outcome.resolutions),
        resolution_nullified=resolution.nullified,
        judgment_card=resolution.judgment,
        judgment_suit=resolution.judgment_suit,
        judgment_rank=resolution.judgment_rank,
        skipped_phase=resolution.skipped_phase,
        skipped_phase_id=resolution.skipped_phase_id,
        scheduler_skipped=skipped,
        skipped_ids_match=(
            (resolution.skipped_phase_id is None and not skipped)
            or (bool(skipped) and resolution.skipped_phase_id == skipped[0][2])
        ),
        next_phase_after=None if next_job is None else next_job.phase,
        judgment_event_count=sum(event.timing == "judgment" for event in events),
        resolved_event_cards=tuple(
            event.source_card
            for event in events
            if event.timing == "delayed_trick.resolved" and event.source_card is not None
        ),
        judge_zone_empty=not state.cards_in(ZoneRef(ZoneKind.JUDGE, P2)),
        processing_empty=not state.cards_in(ZoneRef(ZoneKind.PROCESSING)),
        discard_ids=_zone_ids(state, ZoneRef(ZoneKind.DISCARD)),
        decision_count=len(_decisions(recorder)),
        pending_effects=pending,
        open_resolutions=bool(tricks.context.resolutions.stack),
    )
    avoid_suit, skip_phase = ("heart", PLAY_PHASE) if name == INDULGENCE else ("club", DRAW_PHASE)
    expectation = SkipTrickExpectation(
        name=name,
        delayed_card=delayed,
        judgment_card=judgment_card,
        judgment_suit=state.cards[judgment_card].suit,
        avoid_suit=avoid_suit,
        skip_phase=skip_phase,
        owner=P2,
    )
    return observation, expectation


def test_indulgence_production_matches_source_heart_and_spade_oracle() -> None:
    for suit in ("heart", "spade"):
        observation, expectation = _observe_skip_trick(INDULGENCE, suit)
        assert _skip_violations(observation, expectation) == set(), observation


def test_supply_shortage_production_matches_source_club_and_spade_oracle() -> None:
    for suit in ("club", "spade"):
        observation, expectation = _observe_skip_trick(SUPPLY_SHORTAGE, suit)
        assert _skip_violations(observation, expectation) == set(), observation


def test_skip_trick_oracles_reject_counterfactual_mutations() -> None:
    heart, heart_expectation = _observe_skip_trick(INDULGENCE, "heart")
    club, club_expectation = _observe_skip_trick(SUPPLY_SHORTAGE, "club")
    assert _skip_violations(heart, heart_expectation) == set()
    assert _skip_violations(club, club_expectation) == set()
    assert "S1_PLACEMENT" in _skip_violations(
        replace(heart, destination=P3, placement_decisions=1), heart_expectation
    )
    assert "S2_JUDGMENT_AND_RESOLVED_FACTS" in _skip_violations(
        replace(heart, judgment_card=None), heart_expectation
    )
    assert "S3_SKIP_POLARITY_AND_PHASE" in _skip_violations(
        replace(
            heart,
            skipped_phase=PLAY_PHASE,
            skipped_phase_id=1,
            scheduler_skipped=((P2, PLAY_PHASE, 1),),
            skipped_ids_match=True,
            next_phase_after=DRAW_PHASE,
        ),
        heart_expectation,
    )
    assert "S3_SKIP_POLARITY_AND_PHASE" in _skip_violations(
        replace(club, skipped_phase=PLAY_PHASE), club_expectation
    )
    assert "S4_MATERIAL_SETTLEMENT" in _skip_violations(
        replace(heart, discard_ids=tuple(reversed(heart.discard_ids))), heart_expectation
    )
    assert "S5_LEDGER_CLOSURE" in _skip_violations(
        replace(heart, pending_effects=1), heart_expectation
    )


@dataclass(frozen=True, slots=True)
class LightningPlacementObservation:
    status: str
    destination: PlayerId | None
    nullification_count: int
    effective_nullification_count: int
    card_zone_kind: str
    card_zone_owner: PlayerId | None
    owner_judge: tuple[CardId, ...]
    other_hand: tuple[CardId, ...]
    effect_count: int
    holder_judge_preserved: bool
    next_target_judge_has_lightning: bool
    discard_ids: tuple[CardId, ...]
    processing_empty: bool
    decision_count: int
    pending_effects: int
    open_resolutions: bool


def _lightning_placement_violations(
    observation: LightningPlacementObservation,
    *,
    lightning: CardId,
    nullify: CardId,
) -> set[str]:
    violations: set[str] = set()
    if (
        observation.status != DelayedTrickUseStatus.PLACED.value
        or observation.destination != P1
        or observation.nullification_count != 0
        or observation.effective_nullification_count != 0
        or observation.effect_count != 0
        or observation.decision_count != 0
    ):
        violations.add("L1_PLACEMENT_RESULT")
    if (
        observation.card_zone_kind != "judge"
        or observation.card_zone_owner != P1
        or observation.owner_judge != (lightning,)
        or observation.other_hand != (nullify,)
        or not observation.holder_judge_preserved
        or observation.next_target_judge_has_lightning
        or observation.discard_ids != ()
    ):
        violations.add("L1_PLACEMENT_DESTINATION")
    if (
        not observation.processing_empty
        or observation.pending_effects
        or observation.open_resolutions
    ):
        violations.add("L5_LEDGER_CLOSURE")
    return violations


def _observe_lightning_placement() -> tuple[LightningPlacementObservation, CardId, CardId]:
    runtime, _basic_rules, recorder, ids = _runtime(
        {1: (LIGHTNING,), 2: (NULLIFY,), 3: ()}, seats=(1, 2, 3)
    )
    state = runtime.state
    lightning = ids[1][0]
    nullify = ids[2][0]
    second_lightning = _deck_card(state, LIGHTNING)
    _put_judge(state, P2, second_lightning)
    enter_play(runtime, 1, 1)
    tricks = TrickCardRules(runtime)

    outcome = drive(runtime, tricks.use_lightning(P1, lightning))

    zone = state.locations.get(lightning)
    pending = sum(int(tricks.context.card_uses.is_pending(effect)) for effect in outcome.effects)
    observation = LightningPlacementObservation(
        status=outcome.status.value,
        destination=outcome.destination,
        nullification_count=len(outcome.nullifications),
        effective_nullification_count=sum(item.effective for item in outcome.nullifications),
        card_zone_kind="" if zone is None else zone.kind.value,
        card_zone_owner=None if zone is None else zone.owner,
        owner_judge=state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)),
        other_hand=state.hand(P2),
        effect_count=len(outcome.effects),
        holder_judge_preserved=state.cards_in(ZoneRef(ZoneKind.JUDGE, P2)) == (second_lightning,),
        next_target_judge_has_lightning=bool(state.cards_in(ZoneRef(ZoneKind.JUDGE, P3))),
        discard_ids=_zone_ids(state, ZoneRef(ZoneKind.DISCARD)),
        processing_empty=not state.cards_in(ZoneRef(ZoneKind.PROCESSING)),
        decision_count=len(_decisions(recorder)),
        pending_effects=pending,
        open_resolutions=bool(tricks.context.resolutions.stack),
    )
    return observation, lightning, nullify


@dataclass(frozen=True, slots=True)
class LightningJudgmentExpectation:
    mode: Literal["success", "failure", "nullify"]
    owner: PlayerId
    lightning: CardId
    second_lightning: CardId
    planned_judgment: CardId
    next_legal: PlayerId
    nullify: CardId | None = None


@dataclass(frozen=True, slots=True)
class LightningJudgmentObservation:
    judged: tuple[CardId, ...]
    resolution_name: str
    resolution_nullified: bool
    judgment_card: CardId | None
    judgment_suit: str | None
    judgment_rank: int | None
    damage: tuple[PlayerId | None, PlayerId | None, int | None, str | None] | None
    owner_health: int
    moved_to: PlayerId | None
    card_zone_kind: str
    card_zone_owner: PlayerId | None
    second_lightning_zone_owner: PlayerId | None
    discard_ids: tuple[CardId, ...]
    deck_top_unchanged: bool
    judgment_event_count: int
    damage_event_count: int
    resolved_event_count: int
    nullification_count: int
    effective_nullification_count: int
    resolution_skipped: bool
    scheduler_skipped_count: int
    processing_empty: bool
    pending_effects: int
    open_resolutions: bool


def _lightning_judgment_violations(
    observation: LightningJudgmentObservation,
    expectation: LightningJudgmentExpectation,
) -> set[str]:
    violations: set[str] = set()
    if (
        observation.judged != (expectation.lightning,)
        or observation.resolution_name != LIGHTNING
        or observation.second_lightning_zone_owner != P2
        or observation.resolution_skipped
        or observation.scheduler_skipped_count
    ):
        violations.add("L2_BASIC_JUDGMENT")
    source_success = (
        observation.judgment_suit == "spade"
        and observation.judgment_rank is not None
        and 2 <= observation.judgment_rank <= 9
    )
    if source_success != (expectation.mode == "success"):
        violations.add("L2_BASIC_JUDGMENT")
    if expectation.mode == "success":
        if (
            observation.resolution_nullified
            or observation.judgment_card != expectation.planned_judgment
            or observation.judgment_event_count != 1
            or observation.damage_event_count != 1
            or observation.damage != (None, expectation.owner, 3, "thunder")
            or observation.owner_health != 1
            or observation.moved_to is not None
            or observation.card_zone_kind != "discard"
            or observation.card_zone_owner is not None
            or observation.discard_ids != (expectation.planned_judgment, expectation.lightning)
            or observation.nullification_count != 0
        ):
            violations.add("L2_SUCCESS_DAMAGE_AND_DISCARD")
    elif expectation.mode == "failure":
        if (
            observation.resolution_nullified
            or observation.judgment_card != expectation.planned_judgment
            or observation.judgment_event_count != 1
            or observation.damage_event_count != 0
            or observation.damage is not None
            or observation.owner_health != 4
            or observation.moved_to != expectation.next_legal
            or observation.card_zone_kind != "judge"
            or observation.card_zone_owner != expectation.next_legal
            or observation.discard_ids != (expectation.planned_judgment,)
            or observation.nullification_count != 0
        ):
            violations.add("L3_FAILURE_RELOCATION")
    else:
        if (
            not observation.resolution_nullified
            or observation.judgment_card is not None
            or observation.judgment_suit is not None
            or observation.judgment_rank is not None
            or observation.judgment_event_count != 0
            or observation.damage_event_count != 0
            or observation.damage is not None
            or observation.owner_health != 4
            or observation.moved_to != expectation.next_legal
            or observation.card_zone_kind != "judge"
            or observation.card_zone_owner != expectation.next_legal
            or observation.discard_ids != (expectation.nullify,)
            or not observation.deck_top_unchanged
            or observation.nullification_count != 1
            or observation.effective_nullification_count != 1
        ):
            violations.add("L4_NULLIFIED_NO_JUDGMENT_AND_RELOCATION")
    if (
        not observation.processing_empty
        or observation.pending_effects
        or observation.open_resolutions
        or observation.resolved_event_count != 1
    ):
        violations.add("L5_LEDGER_CLOSURE")
    return violations


def _observe_lightning_judgment(
    mode: Literal["success", "failure", "nullify"],
) -> tuple[LightningJudgmentObservation, LightningJudgmentExpectation]:
    hands: dict[int, tuple[str, ...]] = {2: (NULLIFY,)} if mode == "nullify" else {}
    policies = {P2: ScriptedPolicy(_nullify_in_judge_only)} if mode == "nullify" else None
    runtime, _basic_rules, recorder, ids = _runtime(
        hands,
        seats=(1, 2, 3, 4),
        policies=policies,
    )
    state = runtime.state
    lightning = _deck_card(state, LIGHTNING)
    second_lightning = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if card != lightning and state.cards[card].name == LIGHTNING
    )
    _put_judge(state, P1, lightning)
    _put_judge(state, P2, second_lightning)
    state.players[P3].alive = False
    planned_judgment = (
        _top_lightning_success(state)
        if mode in ("success", "nullify")
        else _top_lightning_failure(state)
    )
    _set_top(state, planned_judgment)
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))
    scheduler, phase_rules = _enter_judge(runtime, P1, order=(P1, P2, P3, P4))

    outcome = drive(runtime, phase_rules.resolve_judge_phase(P1))

    resolution = outcome.resolutions[0]
    events = _events(recorder)
    damage_events = [event for event in events if event.timing == "damage.before"]
    damage: tuple[PlayerId | None, PlayerId | None, int | None, str | None] | None = None
    if damage_events:
        event = damage_events[0]
        damage = (
            event.actor,
            event.targets[0] if event.targets else None,
            int(event.payload["amount"]),
            str(event.payload["nature"]),
        )
    zone = state.locations.get(lightning)
    second_zone = state.locations.get(second_lightning)
    observation = LightningJudgmentObservation(
        judged=outcome.judged,
        resolution_name=resolution.name,
        resolution_nullified=resolution.nullified,
        judgment_card=resolution.judgment,
        judgment_suit=resolution.judgment_suit,
        judgment_rank=resolution.judgment_rank,
        damage=damage,
        owner_health=state.players[P1].health,
        moved_to=resolution.moved_to,
        card_zone_kind="" if zone is None else zone.kind.value,
        card_zone_owner=None if zone is None else zone.owner,
        second_lightning_zone_owner=None if second_zone is None else second_zone.owner,
        discard_ids=_zone_ids(state, ZoneRef(ZoneKind.DISCARD)),
        deck_top_unchanged=(
            bool(deck_before)
            and bool(state.cards_in(ZoneRef(ZoneKind.DECK)))
            and deck_before[0] == state.cards_in(ZoneRef(ZoneKind.DECK))[0]
        ),
        judgment_event_count=sum(event.timing == "judgment" for event in events),
        damage_event_count=len(damage_events),
        resolved_event_count=sum(event.timing == "delayed_trick.resolved" for event in events),
        nullification_count=len(resolution.nullifications),
        effective_nullification_count=sum(item.effective for item in resolution.nullifications),
        resolution_skipped=resolution.skipped,
        scheduler_skipped_count=len(scheduler.skipped),
        processing_empty=not state.cards_in(ZoneRef(ZoneKind.PROCESSING)),
        pending_effects=0,
        open_resolutions=bool(phase_rules.context.resolutions.stack),
    )
    expectation = LightningJudgmentExpectation(
        mode=mode,
        owner=P1,
        lightning=lightning,
        second_lightning=second_lightning,
        planned_judgment=planned_judgment,
        next_legal=P4,
        nullify=None if mode != "nullify" else ids[2][0],
    )
    return observation, expectation


def test_lightning_placement_and_judgment_modes_match_source_oracles() -> None:
    placement, lightning, nullify = _observe_lightning_placement()
    assert (
        _lightning_placement_violations(placement, lightning=lightning, nullify=nullify) == set()
    ), placement
    for mode in ("success", "failure", "nullify"):
        observation, expectation = _observe_lightning_judgment(mode)
        assert _lightning_judgment_violations(observation, expectation) == set(), observation


def test_lightning_source_oracles_reject_counterfactual_mutations() -> None:
    placement, lightning, nullify = _observe_lightning_placement()
    assert _lightning_placement_violations(placement, lightning=lightning, nullify=nullify) == set()
    assert "L1_PLACEMENT_RESULT" in _lightning_placement_violations(
        replace(placement, destination=P3), lightning=lightning, nullify=nullify
    )
    assert "L1_PLACEMENT_DESTINATION" in _lightning_placement_violations(
        replace(placement, card_zone_kind="judge", card_zone_owner=P3),
        lightning=lightning,
        nullify=nullify,
    )
    for premature in (
        replace(placement, status="nullified", destination=None),
        replace(placement, decision_count=1),
        replace(placement, effect_count=1),
        replace(placement, nullification_count=1, effective_nullification_count=1),
    ):
        assert "L1_PLACEMENT_RESULT" in _lightning_placement_violations(
            premature, lightning=lightning, nullify=nullify
        )
    assert "L1_PLACEMENT_DESTINATION" in _lightning_placement_violations(
        replace(placement, discard_ids=(nullify, lightning), other_hand=(), owner_judge=()),
        lightning=lightning,
        nullify=nullify,
    )
    success, success_expectation = _observe_lightning_judgment("success")
    assert _lightning_judgment_violations(success, success_expectation) == set()
    assert "L2_SUCCESS_DAMAGE_AND_DISCARD" in _lightning_judgment_violations(
        replace(success, damage=(P2, P1, 3, "thunder")), success_expectation
    )
    assert "L2_SUCCESS_DAMAGE_AND_DISCARD" in _lightning_judgment_violations(
        replace(success, damage=(None, P1, 3, "normal")), success_expectation
    )
    failure, failure_expectation = _observe_lightning_judgment("failure")
    assert _lightning_judgment_violations(failure, failure_expectation) == set()
    assert "L3_FAILURE_RELOCATION" in _lightning_judgment_violations(
        replace(failure, moved_to=P2, card_zone_owner=P2), failure_expectation
    )
    nullified, nullified_expectation = _observe_lightning_judgment("nullify")
    assert _lightning_judgment_violations(nullified, nullified_expectation) == set()
    assert "L4_NULLIFIED_NO_JUDGMENT_AND_RELOCATION" in _lightning_judgment_violations(
        replace(nullified, judgment_event_count=1, moved_to=None), nullified_expectation
    )
    assert "L5_LEDGER_CLOSURE" in _lightning_judgment_violations(
        replace(success, pending_effects=1), success_expectation
    )
