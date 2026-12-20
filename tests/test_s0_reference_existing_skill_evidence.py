"""Full-duty evidence for existing standard/標 reference skills.

The source expectations below come from the labeled standard/標 entries in
bahamut-2018.3-16 sn=124 (甄姬), sn=126 (孙权) and sn=127 (貂蝉). They use
real production card-use, trigger, active-parameter, decision, rule-effect and
card-movement paths rather than fixture-only shortcuts.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import pytest

from generals.diao_chan import BIYUE, DiaoChan
from generals.sun_quan import ZHIHENG, SunQuan
from generals.zhen_ji import QINGGUO, ZhenJi
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import CardOperation, CardRequest, RuleContext
from sgs.rules.domain.cardrequest import request_card
from sgs.rules.domain.responsequery import ResponsePurpose
from sgs.rules.sdk import RuleBook
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.basic import (
    SLASH,
    BasicCardRules,
    BasicRuleViolation,
)
from sgs.rules.standard_military.phases import END_PHASE, PLAY_PHASE
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_s0_reference_general_evidence import (
    _book,
    _grant,
    _move_equipment,
    _runtime,
    _start_phase_event,
)

P1, P2 = PlayerId(1), PlayerId(2)
BLACK_CARD = "铁索连环"
RED_CARD = "无中生有"
EQUIPMENT_CARD = "青釭剑"

# -- 孙权·制衡 ---------------------------------------------------------------


class _ZhihengPolicy:
    def __init__(self, select_count: int) -> None:
        self.select_count = select_count
        self.views: list[tuple[DecisionRequest, ChoiceView]] = []

    def __call__(
        self, observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        del observation
        self.views.append((request, view))
        assert request.context.reason == f"{ZHIHENG}/discard"
        assert request.context.invocation_id is None
        assert view.kind == "subset"
        return Selection(
            "list",
            items=tuple(pick(option.handle) for option in view.options[: self.select_count]),
        )


def _zhiheng_offer(rules: BasicCardRules, player: PlayerId) -> UseActive | None:
    offers = [
        action
        for action in generate_play_actions(rules, player).iter_actions()
        if isinstance(action, UseActive) and action.skill == ZHIHENG
    ]
    assert len(offers) <= 1
    return offers[0] if offers else None


@dataclass(frozen=True, slots=True)
class ZhihengObservation:
    scenario: str
    offer_available: bool
    offer_read_only: bool
    precommit_unattributed: bool
    decision_source_skill: Any
    invocation_statuses: tuple[str, ...]
    selected_count: int
    discarded_count: int
    drawn_count: int
    deck_top_collected: bool
    retained_cards_correct: bool
    hand_size: int
    phase_counter: int
    turn_counter: int
    same_phase_offer: bool
    next_phase_offer: bool
    invariants_clean: bool


_EXPECTED_ZHIENG = {
    "discard_one_hand": {
        "selected": 1,
        "discarded": 1,
        "drawn": 1,
        "hand_size": 2,
        "same_phase_offer": False,
        "next_phase_offer": True,
    },
    "discard_mixed_three": {
        "selected": 3,
        "discarded": 3,
        "drawn": 3,
        "hand_size": 3,
        "same_phase_offer": False,
        "next_phase_offer": True,
    },
}


def _zhiheng_violations(observation: ZhihengObservation) -> set[str]:
    violations: set[str] = set()
    expected = _EXPECTED_ZHIENG.get(observation.scenario)
    if expected is None:
        violations.add("Z0_SCENARIO")
    if not observation.offer_available or not observation.offer_read_only:
        violations.add("Z1_OFFER")
    if not observation.precommit_unattributed:
        violations.add("Z2_PRECOMMIT_ATTRIBUTION")
    if observation.decision_source_skill != ZHIHENG:
        violations.add("Z2_PRECOMMIT_ATTRIBUTION")
    if observation.invocation_statuses != ("committed", "started", "completed"):
        violations.add("Z3_INVOCATION")
    if expected is not None:
        if observation.selected_count != expected["selected"]:
            violations.add("Z4_SELECTION")
        if observation.discarded_count != expected["discarded"]:
            violations.add("Z5_DISCARD")
        if observation.drawn_count != expected["drawn"]:
            violations.add("Z5_DRAW")
        if observation.hand_size != expected["hand_size"]:
            violations.add("Z5_DRAW")
        if observation.same_phase_offer is not expected["same_phase_offer"]:
            violations.add("Z6_PHASE_LIMIT")
        if observation.next_phase_offer is not expected["next_phase_offer"]:
            violations.add("Z6_PHASE_LIMIT")
    if not observation.deck_top_collected or not observation.retained_cards_correct:
        violations.add("Z5_REAL_CARDS")
    if observation.phase_counter != 1 or observation.turn_counter != 0:
        violations.add("Z6_PHASE_COUNTER")
    if not observation.invariants_clean:
        violations.add("Z7_INVARIANTS")
    return violations


def test_zhiheng_full_duty_optional_discard_draw_equals_count_and_phase_limit_matches_source() -> (
    None
):
    observations: list[ZhihengObservation] = []
    for scenario, select_count in (("discard_one_hand", 1), ("discard_mixed_three", 3)):
        policy = _ZhihengPolicy(select_count)
        runtime, recorder, ids = _runtime(
            {1: ("桃", "杀"), 2: ()},
            book=_book(SunQuan),
            policy=ScriptedPolicy(policy),
        )
        state = runtime.state
        _grant(state, P1, ZHIHENG)
        _move_equipment(runtime, P1, EQUIPMENT_CARD)
        enter_play(runtime, 1, 31)
        rules = BasicCardRules(runtime)
        snapshot = state.snapshot()
        offer = _zhiheng_offer(rules, P1)
        offer_read_only = snapshot == state.snapshot() and not [
            record
            for record in recorder.records
            if isinstance(record, (EventRecord, InvocationRecord))
        ]
        assert offer is not None
        deck_top = state.cards_in(ZoneRef(ZoneKind.DECK))[:select_count]
        initial_hand = state.hand(P1)
        initial_equipment = state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1))
        drive(runtime, execute_play_action(rules, P1, offer))

        decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
        stages = [
            record
            for record in recorder.records
            if isinstance(record, InvocationRecord) and record.skill == ZHIHENG
        ]
        drawn = [
            event
            for event in recorder.records
            if isinstance(event, EventRecord)
            and event.timing == "cards_drawn"
            and event.source_skill == ZHIHENG
        ]
        discarded = [
            event
            for event in recorder.records
            if isinstance(event, EventRecord)
            and event.timing == "cards_moved"
            and event.source_skill == ZHIHENG
            and event.payload.get("reason") == "制衡：弃置牌"
        ]
        selected_hand = initial_hand[:select_count]
        retained_hand = initial_hand[len(selected_hand) :]
        retained_cards_correct = state.hand(P1) == (
            retained_hand if select_count == 1 else ()
        ) + deck_top and state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == (
            () if select_count == 3 else initial_equipment
        )
        observations.append(
            ZhihengObservation(
                scenario=scenario,
                offer_available=offer is not None,
                offer_read_only=offer_read_only,
                precommit_unattributed=(len(decisions) == 1 and decisions[0].invocation_id is None),
                decision_source_skill=decisions[0].source_skill if decisions else None,
                invocation_statuses=tuple(record.status for record in stages),
                selected_count=len(
                    next(
                        view
                        for request, view in policy.views
                        if request.context.reason == f"{ZHIHENG}/discard"
                    ).options[:select_count]
                ),
                discarded_count=sum(
                    len(event.payload.get("moves", []))
                    for event in discarded
                    if isinstance(event.payload.get("moves"), list)
                ),
                drawn_count=sum(int(event.payload.get("count", 0)) for event in drawn),
                deck_top_collected=state.hand(P1)[-len(deck_top) :] == deck_top,
                retained_cards_correct=retained_cards_correct,
                hand_size=len(state.hand(P1)),
                phase_counter=runtime.counter(P1, 1, "used_this_phase"),
                turn_counter=runtime.counter(P1, 1, "used_this_turn"),
                same_phase_offer=_zhiheng_offer(rules, P1) is not None,
                next_phase_offer=(
                    runtime.set_phase_context(1, P1, "play") is None
                    and _zhiheng_offer(rules, P1) is not None
                ),
                invariants_clean=state.invariant_violations() == [],
            )
        )
        del ids

    assert len(observations) == 2
    assert all(_zhiheng_violations(observation) == set() for observation in observations)


def test_zhiheng_scope_requires_play_phase_grant_and_discardable_card() -> None:
    runtime, recorder, _ids = _runtime({1: (), 2: ()}, book=_book(SunQuan))
    state = runtime.state
    book = runtime.triggers
    assert isinstance(book, RuleBook)
    card = state.cards_in(ZoneRef(ZoneKind.DECK))[0]
    runtime.set_phase_context(1, P1, "play")
    rules = BasicCardRules(runtime)
    assert _zhiheng_offer(rules, P1) is None
    _grant(state, P1, ZHIHENG)
    assert _zhiheng_offer(rules, P1) is None
    state.move_cards((card,), ZoneRef(ZoneKind.HAND, P1))
    assert _zhiheng_offer(rules, P1) is not None
    runtime.set_phase_context(1, P1, "discard")
    assert not [
        request for request in book.active_requests(runtime, state, P1) if request[1].id == ZHIHENG
    ]
    runtime.set_phase_context(1, P1, "play")
    offer = _zhiheng_offer(rules, P1)
    assert offer is not None
    state.move_cards((card,), ZoneRef(ZoneKind.DISCARD))
    before = len(recorder.records)
    with pytest.raises(BasicRuleViolation):
        drive(runtime, execute_play_action(rules, P1, offer))
    assert len(recorder.records) == before
    assert runtime.counter(P1, 1, "used_this_phase") == 0


def test_zhiheng_oracle_rejects_counterfactual_mutations() -> None:
    valid = ZhihengObservation(
        scenario="discard_one_hand",
        offer_available=True,
        offer_read_only=True,
        precommit_unattributed=True,
        decision_source_skill=ZHIHENG,
        invocation_statuses=("committed", "started", "completed"),
        selected_count=1,
        discarded_count=1,
        drawn_count=1,
        deck_top_collected=True,
        retained_cards_correct=True,
        hand_size=2,
        phase_counter=1,
        turn_counter=0,
        same_phase_offer=False,
        next_phase_offer=True,
        invariants_clean=True,
    )
    assert _zhiheng_violations(valid) == set()
    cases = [
        (replace(valid, scenario="unknown"), "Z0_SCENARIO"),
        (replace(valid, offer_available=False), "Z1_OFFER"),
        (replace(valid, precommit_unattributed=False), "Z2_PRECOMMIT_ATTRIBUTION"),
        (replace(valid, invocation_statuses=("started", "completed")), "Z3_INVOCATION"),
        (replace(valid, selected_count=2), "Z4_SELECTION"),
        (replace(valid, discarded_count=2), "Z5_DISCARD"),
        (replace(valid, drawn_count=2), "Z5_DRAW"),
        (replace(valid, deck_top_collected=False), "Z5_REAL_CARDS"),
        (replace(valid, retained_cards_correct=False), "Z5_REAL_CARDS"),
        (replace(valid, same_phase_offer=True), "Z6_PHASE_LIMIT"),
        (replace(valid, next_phase_offer=False), "Z6_PHASE_LIMIT"),
        (replace(valid, phase_counter=0), "Z6_PHASE_COUNTER"),
        (replace(valid, turn_counter=1), "Z6_PHASE_COUNTER"),
        (replace(valid, invariants_clean=False), "Z7_INVARIANTS"),
    ]
    for mutated, code in cases:
        assert code in _zhiheng_violations(mutated)


# -- 貂蝉·闭月 ---------------------------------------------------------------


class _BiyuePolicy:
    def __init__(self, *, accept: bool) -> None:
        self.accept = accept
        self.views: list[tuple[PlayerId, DecisionRequest, ChoiceView]] = []

    def __call__(
        self, observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        self.views.append((observation.observer, request, view))
        assert request.context.reason == f"{BIYUE}/activate"
        assert view.kind == "options"
        assert [option.label for option in view.options] == ["发动【闭月】", "不发动"]
        return pick(view.options[0 if self.accept else 1].handle)


@dataclass(frozen=True, slots=True)
class BiyueObservation:
    scenario: str
    decision_owner: Any
    invocation_statuses: tuple[str, ...]
    handler_decision_attributed: bool
    hand_size: int
    drawn_count: int
    top_card_collected: bool
    draw_attributed: bool
    damage_events: int
    phase_events: int
    invariants_clean: bool


_EXPECTED_BIYUE = {
    "accepted": (("opportunity", "started", "committed", "completed"), 1, 1, True),
    "declined": (("opportunity", "started", "declined", "completed"), 0, 0, False),
}


def _biyue_violations(observation: BiyueObservation) -> set[str]:
    violations: set[str] = set()
    expected = _EXPECTED_BIYUE.get(observation.scenario)
    if expected is None:
        violations.add("B0_SCENARIO")
    if observation.decision_owner != P1:
        violations.add("B1_DECISION_OWNER")
    if expected is not None:
        statuses, hand_size, drawn, top_collected = expected
        if observation.invocation_statuses != statuses:
            violations.add("B2_INVOCATION")
        if observation.hand_size != hand_size:
            violations.add("B3_HAND_SIZE")
        if observation.drawn_count != drawn:
            violations.add("B3_DRAW_COUNT")
        if observation.top_card_collected is not top_collected:
            violations.add("B4_TOP_CARD")
    if not observation.handler_decision_attributed:
        violations.add("B5_DECISION_ATTRIBUTION")
    if not observation.draw_attributed:
        violations.add("B5_DRAW_ATTRIBUTION")
    if observation.damage_events != 0:
        violations.add("B6_NOT_DAMAGE")
    if observation.phase_events != 1:
        violations.add("B7_PHASE_WINDOW")
    if not observation.invariants_clean:
        violations.add("B8_INVARIANTS")
    return violations


def _run_biyue_scenario(scenario: str, *, accept: bool) -> BiyueObservation:
    policy = _BiyuePolicy(accept=accept)
    runtime, recorder, _ids = _runtime(
        {},
        book=_book(DiaoChan),
        policy=ScriptedPolicy(policy),
    )
    state = runtime.state
    _grant(state, P1, BIYUE)
    runtime.set_phase_context(1, P1, END_PHASE)
    top = state.cards_in(ZoneRef(ZoneKind.DECK))[:1]
    _start_phase_event(runtime, P1, END_PHASE)

    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    stages = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == BIYUE
    ]
    drawn = [
        event
        for event in recorder.records
        if isinstance(event, EventRecord)
        and event.timing == "cards_drawn"
        and event.source_skill == BIYUE
    ]
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    decision = decisions[0] if len(decisions) == 1 else None
    handler_decisions_attributed = bool(
        decision is not None
        and decision.player == P1
        and decision.source_skill == BIYUE
        and decision.invocation_id is not None
        and stages
        and decision.invocation_id == stages[0].invocation_id
    )
    draw_attributed = all(
        event.source_skill == BIYUE
        and event.actor == P1
        and stages
        and event.invocation_id == stages[0].invocation_id
        for event in drawn
    )
    phase_events = [
        event
        for event in events
        if event.timing in {"phase.start", "phase.end"} and event.payload.get("phase") == END_PHASE
    ]
    return BiyueObservation(
        scenario=scenario,
        decision_owner=None if decision is None else decision.player,
        invocation_statuses=tuple(record.status for record in stages),
        handler_decision_attributed=handler_decisions_attributed,
        hand_size=len(state.hand(P1)),
        drawn_count=sum(int(event.payload.get("count", 0)) for event in drawn),
        top_card_collected=bool(top) and state.hand(P1) == top,
        draw_attributed=draw_attributed,
        damage_events=sum(1 for event in events if event.timing.startswith("damage.")),
        phase_events=len(phase_events),
        invariants_clean=state.invariant_violations() == [],
    )


def test_biyue_full_duty_optional_end_phase_draw_matches_source_oracle() -> None:
    accepted = _run_biyue_scenario("accepted", accept=True)
    declined = _run_biyue_scenario("declined", accept=False)
    assert _biyue_violations(accepted) == set()
    assert _biyue_violations(declined) == set()


def test_biyue_only_opens_for_own_end_phase_and_repeats_across_turns() -> None:
    policy = _BiyuePolicy(accept=True)
    runtime, recorder, _ids = _runtime(
        {},
        book=_book(DiaoChan),
        policy=ScriptedPolicy(policy),
    )
    state = runtime.state
    _grant(state, P1, BIYUE)
    runtime.set_phase_context(1, P1, PLAY_PHASE)
    _start_phase_event(runtime, P1, PLAY_PHASE)
    runtime.set_phase_context(1, P2, END_PHASE)
    _start_phase_event(runtime, P2, END_PHASE)
    assert not [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == BIYUE
    ]
    runtime.set_phase_context(1, P1, END_PHASE)
    _start_phase_event(runtime, P1, END_PHASE)
    runtime.set_phase_context(2, P1, END_PHASE)
    _start_phase_event(runtime, P1, END_PHASE)
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == BIYUE
    ]
    assert [record.status for record in invocations] == [
        "opportunity",
        "started",
        "committed",
        "completed",
        "opportunity",
        "started",
        "committed",
        "completed",
    ]
    assert len(state.hand(P1)) == 2
    assert state.invariant_violations() == []


def test_biyue_oracle_rejects_counterfactual_mutations() -> None:
    valid = BiyueObservation(
        scenario="accepted",
        decision_owner=P1,
        invocation_statuses=("opportunity", "started", "committed", "completed"),
        handler_decision_attributed=True,
        hand_size=1,
        drawn_count=1,
        top_card_collected=True,
        draw_attributed=True,
        damage_events=0,
        phase_events=1,
        invariants_clean=True,
    )
    assert _biyue_violations(valid) == set()
    cases = [
        (replace(valid, scenario="unknown"), "B0_SCENARIO"),
        (replace(valid, decision_owner=P2), "B1_DECISION_OWNER"),
        (
            replace(valid, invocation_statuses=("opportunity", "started", "completed")),
            "B2_INVOCATION",
        ),
        (replace(valid, hand_size=0), "B3_HAND_SIZE"),
        (replace(valid, drawn_count=0), "B3_DRAW_COUNT"),
        (replace(valid, top_card_collected=False), "B4_TOP_CARD"),
        (replace(valid, handler_decision_attributed=False), "B5_DECISION_ATTRIBUTION"),
        (replace(valid, draw_attributed=False), "B5_DRAW_ATTRIBUTION"),
        (replace(valid, damage_events=1), "B6_NOT_DAMAGE"),
        (replace(valid, phase_events=0), "B7_PHASE_WINDOW"),
        (replace(valid, invariants_clean=False), "B8_INVARIANTS"),
    ]
    for mutated, code in cases:
        assert code in _biyue_violations(mutated)


# -- 甄姬·倾国 ---------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class QingguoObservation:
    scenario: str
    status: str
    logical_name: str | None
    operation: str | None
    materials: tuple[int, ...]
    source_skill: Any
    source_instance: int | None
    virtual: bool
    affected_health: int
    material_destination: str
    committed_trace_matches: bool
    synthetic_invocation: bool
    invariants_clean: bool


_EXPECTED_QINGGUO = {
    "black_hand_play": ("evaded", "闪", "play", "discard", 4, True),
    "red_hand_not_offered": ("damaged", None, None, "hand", 3, False),
    "black_equipment_not_offered": ("damaged", None, None, "equipment", 3, False),
    "formal_use_black_hand": ("committed", "闪", "use", "processing", 4, True),
}


def _qingguo_violations(observation: QingguoObservation) -> set[str]:
    violations: set[str] = set()
    expected = _EXPECTED_QINGGUO.get(observation.scenario)
    if expected is None:
        violations.add("Q0_SCENARIO")
    if expected is not None and observation.status != expected[0]:
        violations.add("Q1_STATUS")
    if expected is not None:
        status, logical_name, operation, destination, health, converted = expected
        del status
        if observation.logical_name != logical_name:
            violations.add("Q2_LOGICAL_CARD")
        if observation.operation != operation:
            violations.add("Q2_OPERATION")
        if observation.material_destination != destination:
            violations.add("Q3_MATERIAL_LOCATION")
        if observation.affected_health != health:
            violations.add("Q4_HEALTH")
        if converted:
            if (
                observation.source_skill != QINGGUO
                or observation.source_instance != 1
                or not observation.virtual
                or len(observation.materials) != 1
            ):
                violations.add("Q5_PROVENANCE")
            if not observation.committed_trace_matches:
                violations.add("Q6_TRACE")
        else:
            if (
                observation.source_skill is not None
                or observation.source_instance is not None
                or observation.virtual
                or observation.committed_trace_matches
            ):
                violations.add("Q5_NO_FALSE_CONVERSION")
    if observation.synthetic_invocation:
        violations.add("Q7_NO_SYNTHETIC_INVOCATION")
    if not observation.invariants_clean:
        violations.add("Q8_INVARIANTS")
    return violations


def _qingguo_observation(
    *,
    scenario: str,
    status: str,
    logical: Any,
    affected_health: int,
    material: CardId,
    material_zone: ZoneKind | None,
    state: GameState,
    recorder: Any,
) -> QingguoObservation:
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    committed = [
        event
        for event in events
        if event.timing == "card_committed" and event.source_skill == QINGGUO
    ]
    operation = None if logical is None else logical.operation.value
    expected_payload_operation = "play" if operation == "play" else "use"
    committed_trace_matches = (
        len(committed) == 1
        and committed[0].source_card is None
        and committed[0].payload.get("virtual") is True
        and committed[0].payload.get("operation") == expected_payload_operation
        and committed[0].payload.get("materials") == [int(material)]
        and committed[0].payload.get("source_instance") == 1
    )
    destination = (
        "processing"
        if material in state.cards_in(ZoneRef(ZoneKind.PROCESSING))
        else "discard"
        if material in state.cards_in(ZoneRef(ZoneKind.DISCARD))
        else "equipment"
        if material in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2))
        else zone_label(material_zone)
    )
    return QingguoObservation(
        scenario=scenario,
        status=status,
        logical_name=None if logical is None else logical.name,
        operation=operation,
        materials=() if logical is None else tuple(int(item) for item in logical.materials),
        source_skill=None if logical is None else logical.source_skill,
        source_instance=None if logical is None else logical.source_instance,
        virtual=False if logical is None else logical.virtual,
        affected_health=affected_health,
        material_destination=destination,
        committed_trace_matches=committed_trace_matches,
        synthetic_invocation=any(
            isinstance(record, InvocationRecord) and record.skill == QINGGUO
            for record in recorder.records
        ),
        invariants_clean=state.invariant_violations() == [],
    )


def zone_label(zone: ZoneKind | None) -> str:
    if zone is None:
        return "other"
    if zone is ZoneKind.EQUIPMENT:
        return "equipment"
    if zone is ZoneKind.DISCARD:
        return "discard"
    if zone is ZoneKind.PROCESSING:
        return "processing"
    return zone.value


def test_qingguo_full_duty_black_hand_use_play_and_scope_match_source_oracle() -> None:
    observations: list[QingguoObservation] = []

    runtime, recorder, ids = _runtime(
        {1: (SLASH,), 2: (BLACK_CARD, RED_CARD)},
        book=_book(ZhenJi),
    )
    basic = BasicCardRules(runtime)
    state = runtime.state
    _grant(state, P2, QINGGUO)
    slash = ids[1][0]
    black_card, _red_card = ids[2]
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, basic.use_slash(P1, slash, P2))
    observations.append(
        _qingguo_observation(
            scenario="black_hand_play",
            status=outcome.status.value,
            logical=None if outcome.response is None else outcome.response.logical,
            affected_health=state.players[P2].health,
            material=black_card,
            material_zone=None,
            state=state,
            recorder=recorder,
        )
    )

    runtime, recorder, ids = _runtime(
        {1: (SLASH,), 2: (RED_CARD,)},
        book=_book(ZhenJi),
    )
    basic = BasicCardRules(runtime)
    state = runtime.state
    _grant(state, P2, QINGGUO)
    slash = ids[1][0]
    red_card = ids[2][0]
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, basic.use_slash(P1, slash, P2))
    observations.append(
        _qingguo_observation(
            scenario="red_hand_not_offered",
            status=outcome.status.value,
            logical=None if outcome.response is None else outcome.response.logical,
            affected_health=state.players[P2].health,
            material=red_card,
            material_zone=ZoneKind.HAND,
            state=state,
            recorder=recorder,
        )
    )

    runtime, recorder, ids = _runtime(
        {1: (SLASH,), 2: ()},
        book=_book(ZhenJi),
    )
    basic = BasicCardRules(runtime)
    state = runtime.state
    _grant(state, P2, QINGGUO)
    equipment = _move_equipment(runtime, P2, EQUIPMENT_CARD)
    slash = ids[1][0]
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, basic.use_slash(P1, slash, P2))
    observations.append(
        _qingguo_observation(
            scenario="black_equipment_not_offered",
            status=outcome.status.value,
            logical=None if outcome.response is None else outcome.response.logical,
            affected_health=state.players[P2].health,
            material=equipment,
            material_zone=ZoneKind.EQUIPMENT,
            state=state,
            recorder=recorder,
        )
    )

    runtime, recorder, ids = _runtime(
        {1: (), 2: (BLACK_CARD,)},
        book=_book(ZhenJi),
    )
    state = runtime.state
    _grant(state, P2, QINGGUO)
    black_card = ids[2][0]
    request = CardRequest(
        player=P2,
        names=frozenset({"闪"}),
        operation=CardOperation.USE,
        prompt="是否使用一张【闪】？",
        options_prompt="请选择要使用的【闪】",
        label_prefix="使用",
        reason="test.qingguo-formal-use",
        purpose=ResponsePurpose.OTHER,
    )
    committed = drive(runtime, request_card(RuleContext.wrap(runtime), request))
    assert committed is not None
    observations.append(
        _qingguo_observation(
            scenario="formal_use_black_hand",
            status="committed",
            logical=committed.logical,
            affected_health=state.players[P2].health,
            material=black_card,
            material_zone=None,
            state=state,
            recorder=recorder,
        )
    )
    assert all(_qingguo_violations(observation) == set() for observation in observations)


def test_qingguo_oracle_rejects_counterfactual_mutations() -> None:
    valid = QingguoObservation(
        scenario="black_hand_play",
        status="evaded",
        logical_name="闪",
        operation="play",
        materials=(1,),
        source_skill=QINGGUO,
        source_instance=1,
        virtual=True,
        affected_health=4,
        material_destination="discard",
        committed_trace_matches=True,
        synthetic_invocation=False,
        invariants_clean=True,
    )
    assert _qingguo_violations(valid) == set()
    cases = [
        (replace(valid, scenario="unknown"), "Q0_SCENARIO"),
        (replace(valid, status="damaged"), "Q1_STATUS"),
        (replace(valid, logical_name="杀"), "Q2_LOGICAL_CARD"),
        (replace(valid, operation="use"), "Q2_OPERATION"),
        (replace(valid, material_destination="hand"), "Q3_MATERIAL_LOCATION"),
        (replace(valid, affected_health=3), "Q4_HEALTH"),
        (replace(valid, source_skill=None), "Q5_PROVENANCE"),
        (replace(valid, source_instance=2), "Q5_PROVENANCE"),
        (replace(valid, virtual=False), "Q5_PROVENANCE"),
        (replace(valid, committed_trace_matches=False), "Q6_TRACE"),
        (replace(valid, synthetic_invocation=True), "Q7_NO_SYNTHETIC_INVOCATION"),
        (replace(valid, invariants_clean=False), "Q8_INVARIANTS"),
    ]
    for mutated, code in cases:
        assert code in _qingguo_violations(mutated)
