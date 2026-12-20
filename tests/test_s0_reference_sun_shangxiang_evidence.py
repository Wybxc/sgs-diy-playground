"""Full-duty evidence for standard/標 孙尚香·结姻 and 枭姬.

Source expectations are derived from bahamut-2018.3-16 sn=126 (the labeled
standard/標 Sun Shangxiang entry and shared 结姻/枭姬 wording), sn=113 (an
operation moving X cards at once gives up to X 枭姬 opportunities after
equipment cards leave the equipment zone), sn=117 (batch move facts), and
sn=123 (枭姬 is offered before the lost Silver Lion recovery). The observations
come from real compiled content, active-skill offers, unified discard
execution, equipment replacement, trigger dispatch and trace records.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import pytest

from generals.sun_quan import ZHIHENG, SunQuan
from generals.sun_shang_xiang import JIEYIN, XIAOJI, SunShangXiang
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import DiscardSelectedCards, RuleViolation
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook, SkillTag
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.basic import PEACH, SLASH, BasicCardRules
from sgs.rules.standard_military.equipment import (
    BAGUA,
    SILVER_LION,
    EquipmentCardRules,
    EquipUseStatus,
)
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_s0_reference_general_evidence import (
    _book,
    _grant,
    _move_equipment,
    _runtime,
)

P1, P2 = PlayerId(1), PlayerId(2)
DISCARD = ZoneRef(ZoneKind.DISCARD)
DISCARD_REASON = "孙尚香证据：弃置牌"
ZHIENG_DISCARD_REASON = "制衡：弃置牌"
XIAOJI_ACTIVATE = f"{XIAOJI}/activate"
XIAOJI_LABELS = ("发动【枭姬】", "不发动")
DRAW_EVENT = "cards_drawn"
DRAW_COUNT = 2


# -- Metadata: standard/標 孙尚香 ------------------------------------------------


@dataclass(frozen=True, slots=True)
class SunShangXiangSourceObservation:
    general_id: str
    name: str
    faction: str
    gender: str | None
    max_health: int
    skills: tuple[tuple[Any, str, frozenset[SkillTag]], ...]
    initial_skills: tuple[Any, ...]


def _sun_shangxiang_metadata() -> SunShangXiangSourceObservation:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-reference-sun-shangxiang",
            version="1",
            generals=(SunShangXiang,),
        ),
        digest="d" * 64,
    )
    definition = registry.resolve().general("孙尚香")
    compiled = SunShangXiang.compile()
    return SunShangXiangSourceObservation(
        general_id=definition.id,
        name=definition.name,
        faction=definition.faction,
        gender=definition.gender,
        max_health=definition.max_health,
        skills=tuple((skill.id, skill.display_name, skill.tags) for skill in compiled.skills),
        initial_skills=definition.initial_skills,
    )


def _metadata_violations(observation: SunShangXiangSourceObservation) -> set[str]:
    violations: set[str] = set()
    if observation.general_id != "standard.sun_shang_xiang":
        violations.add("G1_GENERAL_ID")
    if observation.name != "孙尚香":
        violations.add("G2_NAME")
    if observation.faction != "吴":
        violations.add("G3_FACTION")
    if observation.gender != "female":
        violations.add("G4_GENDER")
    if observation.max_health != 3:
        violations.add("G5_MAX_HEALTH")
    if observation.initial_skills != (JIEYIN, XIAOJI):
        violations.add("G6_INITIAL_SKILLS")
    if observation.skills != (
        (JIEYIN, "结姻", frozenset()),
        (XIAOJI, "枭姬", frozenset()),
    ):
        violations.add("G7_SKILL_DEFINITIONS")
    return violations


def test_sun_shangxiang_metadata_matches_source_snapshot() -> None:
    assert _metadata_violations(_sun_shangxiang_metadata()) == set()


def test_sun_shangxiang_metadata_oracle_rejects_counterfactual_mutations() -> None:
    valid = _sun_shangxiang_metadata()
    assert _metadata_violations(valid) == set()
    assert "G1_GENERAL_ID" in _metadata_violations(
        replace(valid, general_id="standard.sun_shang_xiang.sp")
    )
    assert "G2_NAME" in _metadata_violations(replace(valid, name="孙尚香（界）"))
    assert "G3_FACTION" in _metadata_violations(replace(valid, faction="蜀"))
    assert "G4_GENDER" in _metadata_violations(replace(valid, gender="male"))
    assert "G5_MAX_HEALTH" in _metadata_violations(replace(valid, max_health=4))
    assert "G6_INITIAL_SKILLS" in _metadata_violations(replace(valid, initial_skills=()))
    assert "G6_INITIAL_SKILLS" in _metadata_violations(replace(valid, initial_skills=(JIEYIN,)))
    assert "G7_SKILL_DEFINITIONS" in _metadata_violations(
        replace(
            valid,
            skills=(
                (JIEYIN, "结姻", frozenset()),
                (XIAOJI, "枭姬", frozenset({SkillTag.LOCKED})),
            ),
        )
    )
    assert "G7_SKILL_DEFINITIONS" in _metadata_violations(
        replace(valid, skills=((JIEYIN, "结姻", frozenset()),))
    )


# -- 结姻 scope and live revalidation ------------------------------------------


def _jieyin_offers(rules: BasicCardRules, player: PlayerId) -> list[UseActive]:
    return [
        action
        for action in generate_play_actions(rules, player).iter_actions()
        if isinstance(action, UseActive) and action.skill == JIEYIN
    ]


def test_jieyin_requires_live_grant_owner_and_stale_offer_cannot_commit() -> None:
    runtime, recorder, ids = _runtime(
        {1: (SLASH, PEACH), 2: ()},
        book=_book(SunShangXiang),
    )
    state = runtime.state
    rules = BasicCardRules(runtime)
    book = runtime.triggers
    assert isinstance(book, RuleBook)
    state.players[P1].gender = "female"
    state.players[P1].max_health = 3
    state.players[P1].health = 2
    state.players[P2].gender = "male"
    state.players[P2].health = 3

    assert [
        request for request in book.active_requests(runtime, state, P1) if request[1].id == JIEYIN
    ] == []
    _grant(state, P1, JIEYIN)
    assert [
        request for request in book.active_requests(runtime, state, P1) if request[1].id == JIEYIN
    ] == []
    enter_play(runtime, 1, 1)
    [offer] = _jieyin_offers(rules, P1)
    assert len(state.hand(P1)) == 2
    assert len(state.cards_in(DISCARD)) == 0

    state.players[P1].alive = False
    assert [
        request for request in book.active_requests(runtime, state, P1) if request[1].id == JIEYIN
    ] == []
    state.players[P1].alive = True

    state.players[P2].health = state.players[P2].max_health
    before = len(recorder.records)
    with pytest.raises(RuleViolation):
        drive(runtime, execute_play_action(rules, P1, offer))

    assert len(recorder.records) == before
    assert state.hand(P1) == ids[1]
    assert state.cards_in(DISCARD) == ()
    assert state.players[P2].health == state.players[P2].max_health
    assert runtime.counter(P1, offer.instance, "used_this_phase") == 0
    assert not [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == JIEYIN
    ]
    assert state.invariant_violations() == []

    state.players[P2].health = 2
    [offer] = _jieyin_offers(rules, P1)
    state.players[P1].skills.clear()
    assert [
        request for request in book.active_requests(runtime, state, P1) if request[1].id == JIEYIN
    ] == []
    with pytest.raises(RuleViolation):
        drive(runtime, execute_play_action(rules, P1, offer))
    assert state.hand(P1) == ids[1]
    assert runtime.counter(P1, offer.instance, "used_this_phase") == 0
    assert state.invariant_violations() == []


# -- 枭姬: optional draw after each own equipment loss in one batch ----------------


class _XiaojiPolicy:
    def __init__(self, accepts: tuple[bool, ...]) -> None:
        self.accepts = accepts
        self.asked = 0
        self.contexts: list[str] = []
        self.label_views: list[tuple[str, ...]] = []

    def __call__(
        self, observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        del observation
        assert request.context.reason == XIAOJI_ACTIVATE
        assert view.kind == "options"
        labels = tuple(option.label for option in view.options)
        assert labels == XIAOJI_LABELS
        accept = self.accepts[self.asked]
        self.asked += 1
        self.contexts.append(request.context.reason)
        self.label_views.append(labels)
        return pick(view.options[0 if accept else 1].handle)


class _ZhihengThenXiaojiPolicy(_XiaojiPolicy):
    def __call__(
        self, observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        if request.context.reason == f"{ZHIHENG}/discard":
            assert view.kind == "subset"
            assert len(view.options) == 2
            return Selection(
                "list",
                items=tuple(pick(option.handle) for option in view.options),
            )
        return super().__call__(observation, request, view)


@dataclass(frozen=True, slots=True)
class XiaojiObservation:
    scenario: str
    xiaoji_statuses: tuple[str, ...]
    decision_contexts: tuple[str, ...]
    decision_labels: tuple[tuple[str, ...], ...]
    chosen_labels: tuple[str, ...]
    all_decisions_accepted: bool
    trigger_moves: tuple[tuple[tuple[str, int, str], ...], ...]
    xiaoji_draw_count: int
    xiaoji_draw_event_count: int
    zhiheng_draw_count: int
    zhiheng_statuses: tuple[str, ...]
    owner_hand_count: int
    owner_equipment_count: int
    owner_hand: tuple[int, ...]
    deck_top_eight: tuple[int, ...]
    invariants_clean: bool


EXPECTED_XIAOJI: dict[str, dict[str, Any]] = {
    "accept_single": {
        "xiaoji_statuses": ("opportunity", "started", "committed", "completed"),
        "decision_contexts": (XIAOJI_ACTIVATE,),
        "decision_labels": (XIAOJI_LABELS,),
        "chosen_labels": ("发动【枭姬】",),
        "trigger_moves": ((("equipment", int(P1), "discard"),),),
        "xiaoji_draw_count": DRAW_COUNT,
        "xiaoji_draw_event_count": 1,
        "zhiheng_draw_count": 0,
        "zhiheng_statuses": (),
        "owner_hand_count": 2,
        "owner_equipment_count": 0,
    },
    "decline_single": {
        "xiaoji_statuses": ("opportunity", "started", "declined", "completed"),
        "decision_contexts": (XIAOJI_ACTIVATE,),
        "decision_labels": (XIAOJI_LABELS,),
        "chosen_labels": ("不发动",),
        "trigger_moves": ((("equipment", int(P1), "discard"),),),
        "xiaoji_draw_count": 0,
        "xiaoji_draw_event_count": 0,
        "zhiheng_draw_count": 0,
        "zhiheng_statuses": (),
        "owner_hand_count": 0,
        "owner_equipment_count": 0,
    },
    "batch_two_accept_both": {
        "xiaoji_statuses": (
            "opportunity",
            "started",
            "committed",
            "completed",
            "opportunity",
            "started",
            "committed",
            "completed",
        ),
        "decision_contexts": (XIAOJI_ACTIVATE, XIAOJI_ACTIVATE),
        "decision_labels": (XIAOJI_LABELS, XIAOJI_LABELS),
        "chosen_labels": ("发动【枭姬】", "发动【枭姬】"),
        "trigger_moves": (
            (
                ("equipment", int(P1), "discard"),
                ("equipment", int(P1), "discard"),
            ),
        ),
        "xiaoji_draw_count": 4,
        "xiaoji_draw_event_count": 2,
        "zhiheng_draw_count": 0,
        "zhiheng_statuses": (),
        "owner_hand_count": 4,
        "owner_equipment_count": 0,
    },
    "batch_two_accept_then_decline": {
        "xiaoji_statuses": (
            "opportunity",
            "started",
            "committed",
            "completed",
            "opportunity",
            "started",
            "declined",
            "completed",
        ),
        "decision_contexts": (XIAOJI_ACTIVATE, XIAOJI_ACTIVATE),
        "decision_labels": (XIAOJI_LABELS, XIAOJI_LABELS),
        "chosen_labels": ("发动【枭姬】", "不发动"),
        "trigger_moves": (
            (
                ("equipment", int(P1), "discard"),
                ("equipment", int(P1), "discard"),
            ),
        ),
        "xiaoji_draw_count": 2,
        "xiaoji_draw_event_count": 1,
        "zhiheng_draw_count": 0,
        "zhiheng_statuses": (),
        "owner_hand_count": 2,
        "owner_equipment_count": 0,
    },
    "batch_two_decline_first": {
        "xiaoji_statuses": ("opportunity", "started", "declined", "completed"),
        "decision_contexts": (XIAOJI_ACTIVATE,),
        "decision_labels": (XIAOJI_LABELS,),
        "chosen_labels": ("不发动",),
        "trigger_moves": (
            (
                ("equipment", int(P1), "discard"),
                ("equipment", int(P1), "discard"),
            ),
        ),
        "xiaoji_draw_count": 0,
        "xiaoji_draw_event_count": 0,
        "zhiheng_draw_count": 0,
        "zhiheng_statuses": (),
        "owner_hand_count": 0,
        "owner_equipment_count": 0,
    },
    "hand_only": {
        "xiaoji_statuses": (),
        "decision_contexts": (),
        "decision_labels": (),
        "chosen_labels": (),
        "trigger_moves": ((("hand", int(P1), "discard"),),),
        "xiaoji_draw_count": 0,
        "xiaoji_draw_event_count": 0,
        "zhiheng_draw_count": 0,
        "zhiheng_statuses": (),
        "owner_hand_count": 0,
        "owner_equipment_count": 0,
    },
    "other_owner": {
        "xiaoji_statuses": (),
        "decision_contexts": (),
        "decision_labels": (),
        "chosen_labels": (),
        "trigger_moves": ((("equipment", int(P2), "discard"),),),
        "xiaoji_draw_count": 0,
        "xiaoji_draw_event_count": 0,
        "zhiheng_draw_count": 0,
        "zhiheng_statuses": (),
        "owner_hand_count": 0,
        "owner_equipment_count": 0,
    },
    "revoked_grant": {
        "xiaoji_statuses": (),
        "decision_contexts": (),
        "decision_labels": (),
        "chosen_labels": (),
        "trigger_moves": ((("equipment", int(P1), "discard"),),),
        "xiaoji_draw_count": 0,
        "xiaoji_draw_event_count": 0,
        "zhiheng_draw_count": 0,
        "zhiheng_statuses": (),
        "owner_hand_count": 0,
        "owner_equipment_count": 0,
    },
    "zhiheng_batch_two": {
        "xiaoji_statuses": (
            "opportunity",
            "started",
            "committed",
            "completed",
            "opportunity",
            "started",
            "committed",
            "completed",
        ),
        "decision_contexts": (XIAOJI_ACTIVATE, XIAOJI_ACTIVATE),
        "decision_labels": (XIAOJI_LABELS, XIAOJI_LABELS),
        "chosen_labels": ("发动【枭姬】", "发动【枭姬】"),
        "trigger_moves": (
            (
                ("equipment", int(P1), "discard"),
                ("equipment", int(P1), "discard"),
            ),
        ),
        "xiaoji_draw_count": 4,
        "xiaoji_draw_event_count": 2,
        "zhiheng_draw_count": 2,
        "zhiheng_statuses": ("committed", "started", "completed"),
        "owner_hand_count": 6,
        "owner_equipment_count": 0,
    },
}


def _xiaoji_violations(observation: XiaojiObservation) -> set[str]:
    violations: set[str] = set()
    expected = EXPECTED_XIAOJI.get(observation.scenario)
    if expected is None:
        return {"X0_SCENARIO"}
    for field, code in (
        ("xiaoji_statuses", "X1_INVOCATION"),
        ("decision_contexts", "X2_DECISION_CONTEXT"),
        ("decision_labels", "X2_DECISION_LABELS"),
        ("chosen_labels", "X2_CHOSEN_LABEL"),
        ("trigger_moves", "X3_EQUIPMENT_LOSS_BATCH"),
        ("xiaoji_draw_count", "X4_DRAW_COUNT"),
        ("xiaoji_draw_event_count", "X4_DRAW_EVENTS"),
        ("zhiheng_draw_count", "X4_ZHIENG_DRAW"),
        ("zhiheng_statuses", "X7_ZHIENG_LIFECYCLE"),
        ("owner_hand_count", "X5_HAND_COUNT"),
        ("owner_equipment_count", "X6_EQUIPMENT_COUNT"),
    ):
        if getattr(observation, field) != expected[field]:
            violations.add(code)
    if not observation.all_decisions_accepted:
        violations.add("X2_DECISION_REJECTED")
    total_draws = expected["xiaoji_draw_count"] + expected["zhiheng_draw_count"]
    if observation.owner_hand != observation.deck_top_eight[:total_draws]:
        violations.add("X5_DECK_ORDER")
    if not observation.invariants_clean:
        violations.add("X8_INVARIANTS")
    return violations


def _chosen_label(record: DecisionRecord) -> str:
    assert record.selected is not None and record.selected.kind == "option"
    return next(
        option.label for option in record.view.options if option.handle == record.selected.handle
    )


def _move_triples(event: EventRecord) -> tuple[tuple[str, int, str], ...]:
    moves = event.payload.get("moves")
    assert isinstance(moves, list)
    return tuple(
        (
            str(move.get("from_kind")),
            int(move["from_owner"]) if isinstance(move.get("from_owner"), int) else 0,
            str(move.get("to_kind")),
        )
        for move in moves
        if isinstance(move, dict)
    )


def _observe_xiaoji(scenario: str) -> XiaojiObservation:
    if scenario in {"accept_single", "decline_single"}:
        accepts: tuple[bool, ...] = (scenario == "accept_single",)
    elif scenario in {"batch_two_accept_both"}:
        accepts = (True, True)
    elif scenario == "batch_two_accept_then_decline":
        accepts = (True, False)
    elif scenario == "batch_two_decline_first":
        accepts = (False,)
    elif scenario == "zhiheng_batch_two":
        accepts = (True, True)
    else:
        accepts = ()

    if scenario == "zhiheng_batch_two":
        policy: _XiaojiPolicy = _ZhihengThenXiaojiPolicy(accepts)
        runtime, recorder, _ids = _runtime(
            {1: (), 2: ()},
            book=_book(SunShangXiang, SunQuan),
            policy=ScriptedPolicy(policy),
        )
    else:
        policy = _XiaojiPolicy(accepts)
        hands: dict[int, tuple[str, ...]] = (
            {1: (PEACH,), 2: ()} if scenario == "hand_only" else {1: (), 2: ()}
        )
        runtime, recorder, _ids = _runtime(
            hands,
            book=_book(SunShangXiang),
            policy=ScriptedPolicy(policy),
        )

    state = runtime.state
    state.players[P1].max_health = 3
    state.players[P1].health = 3
    state.players[P1].gender = "female"
    state.players[P2].gender = "male"
    _grant(state, P1, XIAOJI)
    if scenario == "zhiheng_batch_two":
        state.players[P1].skills.append(SkillGrant(2, ZHIHENG))

    actor = P1
    cards_to_discard: tuple[int, ...]
    if scenario == "hand_only":
        cards_to_discard = state.hand(P1)
    elif scenario == "other_owner":
        actor = P2
        cards_to_discard = (_move_equipment(runtime, P2, "青釭剑"),)
    elif scenario == "batch_two_accept_both" or scenario in {
        "batch_two_accept_then_decline",
        "batch_two_decline_first",
        "zhiheng_batch_two",
    }:
        cards_to_discard = (
            _move_equipment(runtime, P1, "青釭剑"),
            _move_equipment(runtime, P1, BAGUA),
        )
    else:
        cards_to_discard = (_move_equipment(runtime, P1, "青釭剑"),)

    if scenario == "revoked_grant":
        state.players[P1].skills.clear()

    deck_top_eight = state.cards_in(ZoneRef(ZoneKind.DECK))[:8]
    rules = BasicCardRules(runtime)
    if scenario == "zhiheng_batch_two":
        enter_play(runtime, 1, 1)
        offers = [
            action
            for action in generate_play_actions(rules, P1).iter_actions()
            if isinstance(action, UseActive) and action.skill == ZHIHENG
        ]
        assert len(offers) == 1
        drive(runtime, execute_play_action(rules, P1, offers[0]))
        trigger_reason = ZHIENG_DISCARD_REASON
    else:
        drive(
            runtime,
            DiscardSelectedCards(
                actor=actor,
                cards=cards_to_discard,
                reason=DISCARD_REASON,
            ).bind(rules.context),
        )
        trigger_reason = DISCARD_REASON

    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == XIAOJI
    ]
    zhiheng_invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == ZHIHENG
    ]
    decisions = [
        record
        for record in recorder.records
        if isinstance(record, DecisionRecord) and record.source_skill == XIAOJI
    ]
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    trigger_events = [
        event
        for event in events
        if event.timing == "cards_moved" and event.payload.get("reason") == trigger_reason
    ]
    draw_events = [
        event for event in events if event.timing == DRAW_EVENT and event.source_skill == XIAOJI
    ]
    zhiheng_draws = [
        event for event in events if event.timing == DRAW_EVENT and event.source_skill == ZHIHENG
    ]
    return XiaojiObservation(
        scenario=scenario,
        xiaoji_statuses=tuple(record.status for record in invocations),
        decision_contexts=tuple(record.context for record in decisions),
        decision_labels=tuple(
            tuple(option.label for option in record.view.options) for record in decisions
        ),
        chosen_labels=tuple(_chosen_label(record) for record in decisions),
        all_decisions_accepted=all(record.accepted for record in decisions),
        trigger_moves=tuple(_move_triples(event) for event in trigger_events),
        xiaoji_draw_count=sum(int(event.payload.get("count", 0)) for event in draw_events),
        xiaoji_draw_event_count=len(draw_events),
        zhiheng_draw_count=sum(int(event.payload.get("count", 0)) for event in zhiheng_draws),
        zhiheng_statuses=tuple(record.status for record in zhiheng_invocations),
        owner_hand_count=len(state.hand(P1)),
        owner_equipment_count=len(state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1))),
        owner_hand=state.hand(P1),
        deck_top_eight=deck_top_eight,
        invariants_clean=state.invariant_violations() == [],
    )


def test_xiaoji_full_duty_production_scenarios_match_independent_source_oracle() -> None:
    observations = [_observe_xiaoji(scenario) for scenario in EXPECTED_XIAOJI]
    assert [observation.scenario for observation in observations] == list(EXPECTED_XIAOJI)
    for observation in observations:
        assert _xiaoji_violations(observation) == set(), observation
    assert _observe_xiaoji("accept_single").xiaoji_draw_count == 2
    assert _observe_xiaoji("batch_two_accept_both").xiaoji_draw_count == 4
    assert _observe_xiaoji("batch_two_accept_then_decline").xiaoji_draw_count == 2
    assert _observe_xiaoji("batch_two_decline_first").decision_contexts == (XIAOJI_ACTIVATE,)


def test_xiaoji_oracle_rejects_counterfactual_mutations() -> None:
    valid = _observe_xiaoji("accept_single")
    assert _xiaoji_violations(valid) == set()
    cases = [
        (replace(valid, scenario="unknown"), "X0_SCENARIO"),
        (replace(valid, xiaoji_statuses=("started", "completed")), "X1_INVOCATION"),
        (
            replace(valid, xiaoji_statuses=("opportunity", "started", "declined", "completed")),
            "X1_INVOCATION",
        ),
        (replace(valid, decision_contexts=("wrong/context",)), "X2_DECISION_CONTEXT"),
        (replace(valid, decision_labels=(("只发动",),)), "X2_DECISION_LABELS"),
        (replace(valid, chosen_labels=("不发动",)), "X2_CHOSEN_LABEL"),
        (replace(valid, all_decisions_accepted=False), "X2_DECISION_REJECTED"),
        (replace(valid, trigger_moves=()), "X3_EQUIPMENT_LOSS_BATCH"),
        (
            replace(
                valid,
                trigger_moves=(
                    (("equipment", int(P1), "discard"),),
                    (("equipment", int(P1), "discard"),),
                ),
            ),
            "X3_EQUIPMENT_LOSS_BATCH",
        ),
        (replace(valid, xiaoji_draw_count=4), "X4_DRAW_COUNT"),
        (replace(valid, xiaoji_draw_event_count=2), "X4_DRAW_EVENTS"),
        (replace(valid, zhiheng_draw_count=2), "X4_ZHIENG_DRAW"),
        (replace(valid, zhiheng_statuses=("committed",)), "X7_ZHIENG_LIFECYCLE"),
        (replace(valid, owner_hand_count=4), "X5_HAND_COUNT"),
        (replace(valid, owner_equipment_count=1), "X6_EQUIPMENT_COUNT"),
        (replace(valid, owner_hand=tuple(reversed(valid.owner_hand))), "X5_DECK_ORDER"),
        (
            replace(valid, deck_top_eight=tuple(reversed(valid.deck_top_eight))),
            "X5_DECK_ORDER",
        ),
        (replace(valid, invariants_clean=False), "X8_INVARIANTS"),
    ]
    for mutated, code in cases:
        assert code in _xiaoji_violations(mutated)


def test_xiaoji_cross_owner_batch_counts_only_each_owners_lost_equipment() -> None:
    policy = _XiaojiPolicy(accepts=(True, True))
    runtime, recorder, _ids = _runtime(
        {1: (), 2: ()},
        book=_book(SunShangXiang),
        policy=ScriptedPolicy(policy),
    )
    state = runtime.state
    state.players[P1].max_health = 3
    state.players[P1].health = 3
    state.players[P2].max_health = 3
    state.players[P2].health = 3
    _grant(state, P1, XIAOJI)
    _grant(state, P2, XIAOJI)
    weapon = _move_equipment(runtime, P1, "青釭剑")
    armor = _move_equipment(runtime, P2, BAGUA)
    deck_top_four = state.cards_in(ZoneRef(ZoneKind.DECK))[:4]
    enter_play(runtime, 1, 1)

    drive(
        runtime,
        runtime.move_cards(
            (weapon, armor),
            DISCARD,
            reason=DISCARD_REASON,
        ),
    )

    assert state.hand(P1) == deck_top_four[:2]
    assert state.hand(P2) == deck_top_four[2:]
    decisions = [
        record
        for record in recorder.records
        if isinstance(record, DecisionRecord) and record.source_skill == XIAOJI
    ]
    assert [(record.player, record.context) for record in decisions] == [
        (P1, XIAOJI_ACTIVATE),
        (P2, XIAOJI_ACTIVATE),
    ]
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == XIAOJI
    ]
    for owner in (P1, P2):
        statuses = [record.status for record in invocations if record.owner == owner]
        assert statuses == ["opportunity", "started", "committed", "completed"]
    assert state.invariant_violations() == []


@pytest.mark.parametrize("accept_xiaoji", [True, False])
def test_xiaoji_replacement_is_offered_before_lost_silver_lion_recovery(
    accept_xiaoji: bool,
) -> None:
    policy = _XiaojiPolicy(accepts=(accept_xiaoji,))
    runtime, recorder, ids = _runtime(
        {1: (SILVER_LION, BAGUA), 2: ()},
        book=_book(SunShangXiang),
        policy=ScriptedPolicy(policy),
    )
    state = runtime.state
    state.players[P1].max_health = 3
    state.players[P1].health = 2
    state.players[P1].gender = "female"
    _grant(state, P1, XIAOJI)
    rules = EquipmentCardRules(runtime)
    enter_play(runtime, 1, 1)
    lion, bagua = ids[1]
    assert drive(runtime, rules.use_equip(P1, lion)).status is EquipUseStatus.EQUIPPED
    deck_top_two = state.cards_in(ZoneRef(ZoneKind.DECK))[:2]
    before = len(recorder.records)

    outcome = drive(runtime, rules.use_equip(P1, bagua))

    assert outcome.status is EquipUseStatus.EQUIPPED
    assert outcome.replaced == lion
    assert outcome.recovery is not None
    assert (outcome.recovery.requested, outcome.recovery.recovered) == (1, 1)
    assert state.players[P1].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == (bagua,)
    assert state.cards_in(DISCARD) == (lion,)
    assert state.hand(P1) == (deck_top_two if accept_xiaoji else ())

    records = recorder.records[before:]
    events = [record for record in records if isinstance(record, EventRecord)]
    move_event = next(
        event
        for event in events
        if event.timing == "cards_moved"
        and any(
            isinstance(move, dict)
            and move.get("card") == int(lion)
            and move.get("from_kind") == "equipment"
            for move in event.payload.get("moves", [])
        )
        and event.payload.get("reason") == "standard_military.equipment/replaced-armor"
    )
    healed = next(event for event in events if event.timing == "healed" and event.targets == (P1,))
    draws = [
        event for event in events if event.timing == DRAW_EVENT and event.source_skill == XIAOJI
    ]
    invocations = [
        record
        for record in records
        if isinstance(record, InvocationRecord) and record.skill == XIAOJI
    ]
    decisions = [
        record
        for record in records
        if isinstance(record, DecisionRecord) and record.source_skill == XIAOJI
    ]
    assert [record.status for record in invocations] == (
        ["opportunity", "started", "committed", "completed"]
        if accept_xiaoji
        else ["opportunity", "started", "declined", "completed"]
    )
    assert len(decisions) == 1
    assert move_event.seq < healed.seq
    if accept_xiaoji:
        assert len(draws) == 1
        assert sum(int(event.payload.get("count", 0)) for event in draws) == DRAW_COUNT
        assert move_event.seq < draws[0].seq < healed.seq
    else:
        assert draws == []
    assert state.invariant_violations() == []
