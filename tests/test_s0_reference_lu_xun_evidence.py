"""Independent source-derived evidence for standard/標 陆逊·谦逊 and 连营."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import pytest

from generals.lu_xun import LIANYING, QIANXUN, LuXun
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import RuleViolation
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.actions import generate_play_actions
from sgs.rules.standard_military.usage import UseCardRequest, plan_card_use, use_card
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
DECK = ZoneRef(ZoneKind.DECK)
DISCARD = ZoneRef(ZoneKind.DISCARD)
PROCESSING = ZoneRef(ZoneKind.PROCESSING)


@dataclass(frozen=True, slots=True)
class LuXunDefinitionObservation:
    general_id: str
    name: str
    faction: str
    gender: str | None
    max_health: int
    skills: tuple[tuple[str, str, frozenset[str]], ...]
    initial_skills: tuple[str, ...]


def _observe_definition() -> LuXunDefinitionObservation:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-reference-lu-xun",
            version="1",
            generals=(LuXun,),
        ),
        digest="d" * 64,
    )
    definition = registry.resolve().general("陆逊")
    compiled = LuXun.compile()
    return LuXunDefinitionObservation(
        general_id=definition.id,
        name=definition.name,
        faction=definition.faction,
        gender=definition.gender,
        max_health=definition.max_health,
        skills=tuple((str(skill.id), skill.display_name, skill.tags) for skill in compiled.skills),
        initial_skills=tuple(str(skill) for skill in definition.initial_skills),
    )


def _definition_violations(observation: LuXunDefinitionObservation) -> set[str]:
    violations: set[str] = set()
    if (
        observation.general_id != "standard.lu_xun"
        or observation.name != "陆逊"
        or observation.faction != "吴"
        or observation.gender != "male"
        or observation.max_health != 3
    ):
        violations.add("G1_GENERAL_METADATA")
    if observation.skills != (
        (str(QIANXUN), "谦逊", frozenset({"locked"})),
        (str(LIANYING), "连营", frozenset()),
    ):
        violations.add("G2_SKILL_DEFINITIONS")
    if observation.initial_skills != (str(QIANXUN), str(LIANYING)):
        violations.add("G3_INITIAL_SKILLS")
    return violations


def test_lu_xun_definition_matches_source_oracle() -> None:
    observation = _observe_definition()
    assert _definition_violations(observation) == set(), observation


def test_lu_xun_definition_oracle_rejects_wrong_variant_mutations() -> None:
    valid = _observe_definition()
    assert _definition_violations(valid) == set()
    assert "G1_GENERAL_METADATA" in _definition_violations(replace(valid, max_health=4))
    assert "G1_GENERAL_METADATA" in _definition_violations(replace(valid, gender="female"))
    assert "G2_SKILL_DEFINITIONS" in _definition_violations(
        replace(
            valid,
            skills=(
                (str(QIANXUN), "谦逊", frozenset()),
                (str(LIANYING), "连营", frozenset()),
            ),
        )
    )
    assert "G3_INITIAL_SKILLS" in _definition_violations(
        replace(valid, initial_skills=(str(LIANYING), str(QIANXUN)))
    )


def _book() -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-lu-xun-evidence",
            version="1",
            generals=(LuXun,),
        ),
        digest="e" * 64,
    )
    return RuleBook(registry.resolve())


@dataclass(frozen=True, slots=True)
class QianxunObservation:
    target_names_with_qianxun: tuple[str, ...]
    follow_targets_with_qianxun: tuple[tuple[int, ...], ...]
    le_targets_with_qianxun: tuple[tuple[int, ...], ...]
    dismantle_targets_with_qianxun: tuple[tuple[int, ...], ...]
    follow_targets_after_revoke: tuple[tuple[int, ...], ...]
    le_targets_after_revoke: tuple[tuple[int, ...], ...]
    direct_follow_rejected: bool
    direct_le_rejected: bool
    direct_dismantle_allowed: bool
    rejected_state_unchanged: bool
    pending_effects: int
    open_resolutions: bool
    invariants_clean: bool


def _action_targets(actions: tuple[Any, ...], name: str) -> tuple[tuple[int, ...], ...]:
    return tuple(
        tuple(int(target) for target in action.targets)
        for action in actions
        if isinstance(action, UseCardRequest)
        and action.name == name
        and action.source_skill is None
    )


def _observe_qianxun() -> tuple[QianxunObservation, Any, dict[int, list[CardId]]]:
    runtime, rules, _recorder, ids = _basic_runtime(
        {1: ("顺手牵羊", "乐不思蜀", "过河拆桥"), 2: ("闪",), 3: ("闪",)},
        seats=(1, 2, 3),
        triggers=_book(),
    )
    state = runtime.state
    state.players[P2].skills.append(SkillGrant(1, QIANXUN))
    enter_play(runtime, P1, 1)
    actions = tuple(generate_play_actions(rules, P1).iter_actions())
    follow = _action_targets(actions, "顺手牵羊")
    le = _action_targets(actions, "乐不思蜀")
    dismantle = _action_targets(actions, "过河拆桥")
    follow_expected = ((int(P3),),)
    le_expected = ((int(P3),),)

    before = state.snapshot()
    follow_request = UseCardRequest(
        user=P1,
        name="顺手牵羊",
        materials=(ids[1][0],),
        targets=(P2,),
        reason="test/qianxun/follow",
    )
    le_request = UseCardRequest(
        user=P1,
        name="乐不思蜀",
        materials=(ids[1][1],),
        targets=(P2,),
        reason="test/qianxun/le",
    )
    direct_follow_rejected = False
    direct_le_rejected = False
    with pytest.raises(RuleViolation, match="prohibited by a live target rule"):
        drive(runtime, use_card(rules, follow_request))
    direct_follow_rejected = True
    assert state.snapshot() == before
    with pytest.raises(RuleViolation, match="prohibited by a live target rule"):
        drive(runtime, use_card(rules, le_request))
    direct_le_rejected = True
    assert state.snapshot() == before
    dismantle_request = UseCardRequest(
        user=P1,
        name="过河拆桥",
        materials=(ids[1][2],),
        targets=(P2,),
        reason="test/qianxun/dismantle",
    )
    direct_dismantle_allowed = plan_card_use(rules, dismantle_request) is not None

    state.players[P2].skills.clear()
    after_revoke = tuple(generate_play_actions(rules, P1).iter_actions())
    follow_revoked = _action_targets(after_revoke, "顺手牵羊")
    le_revoked = _action_targets(after_revoke, "乐不思蜀")
    state.players[P2].skills.append(SkillGrant(2, QIANXUN))
    after_regrant = tuple(generate_play_actions(rules, P1).iter_actions())
    assert _action_targets(after_regrant, "顺手牵羊") == follow_expected
    assert _action_targets(after_regrant, "乐不思蜀") == le_expected
    observation = QianxunObservation(
        target_names_with_qianxun=("顺手牵羊", "乐不思蜀"),
        follow_targets_with_qianxun=follow,
        le_targets_with_qianxun=le,
        dismantle_targets_with_qianxun=dismantle,
        follow_targets_after_revoke=follow_revoked,
        le_targets_after_revoke=le_revoked,
        direct_follow_rejected=direct_follow_rejected,
        direct_le_rejected=direct_le_rejected,
        direct_dismantle_allowed=direct_dismantle_allowed,
        rejected_state_unchanged=True,
        pending_effects=len(getattr(rules.context.card_uses, "_pending", ())),
        open_resolutions=bool(rules.context.resolutions.stack),
        invariants_clean=state.invariant_violations() == [],
    )
    return observation, rules, ids


def _qianxun_violations(observation: QianxunObservation) -> set[str]:
    violations: set[str] = set()
    expected = {
        "follow_targets_with_qianxun": ((int(P3),),),
        "le_targets_with_qianxun": ((int(P3),),),
        "dismantle_targets_with_qianxun": ((int(P2),), (int(P3),)),
        "follow_targets_after_revoke": ((int(P2),), (int(P3),)),
        "le_targets_after_revoke": ((int(P2),), (int(P3),)),
    }
    for field, value in expected.items():
        if getattr(observation, field) != value:
            violations.add("QIANXUN_TARGET_FILTER")
    if not (
        observation.direct_follow_rejected
        and observation.direct_le_rejected
        and observation.direct_dismantle_allowed
        and observation.rejected_state_unchanged
    ):
        violations.add("QIANXUN_SUBMISSION_REVALIDATION")
    if observation.pending_effects or observation.open_resolutions:
        violations.add("QIANXUN_CLOSURE")
    if not observation.invariants_clean:
        violations.add("QIANXUN_INVARIANTS")
    return violations


def test_qianxun_target_rule_matches_source_oracle() -> None:
    observation, _rules, _ids = _observe_qianxun()
    assert _qianxun_violations(observation) == set(), observation


def test_qianxun_oracle_rejects_counterfactual_mutations() -> None:
    observation, _rules, _ids = _observe_qianxun()
    assert _qianxun_violations(observation) == set()
    assert "QIANXUN_TARGET_FILTER" in _qianxun_violations(
        replace(observation, follow_targets_with_qianxun=((int(P2),), (int(P3),)))
    )
    assert "QIANXUN_TARGET_FILTER" in _qianxun_violations(
        replace(observation, le_targets_after_revoke=((int(P3),),))
    )
    assert "QIANXUN_SUBMISSION_REVALIDATION" in _qianxun_violations(
        replace(observation, direct_follow_rejected=False)
    )
    assert "QIANXUN_SUBMISSION_REVALIDATION" in _qianxun_violations(
        replace(observation, direct_dismantle_allowed=False)
    )
    assert "QIANXUN_CLOSURE" in _qianxun_violations(replace(observation, pending_effects=1))


class _LianyingPolicy:
    def __init__(self, *, accept: bool) -> None:
        self.accept = accept
        self.labels: dict[str, tuple[str, ...]] = {}

    def __call__(
        self, _observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        reason = request.context.reason
        if reason == "test/lianying/discard":
            assert view.kind == "subset"
            self.labels[reason] = tuple(option.label for option in view.options)
            return Selection(
                "list",
                items=tuple(pick(option.handle) for option in view.options[: view.minimum]),
            )
        if reason == "standard.lianying/activate":
            assert view.kind == "options"
            self.labels[reason] = tuple(option.label for option in view.options)
            return pick(view.options[0 if self.accept else 1].handle)
        raise AssertionError(f"unexpected decision {reason}")


@dataclass(frozen=True, slots=True)
class LianyingObservation:
    scenario: str
    hand_before: tuple[int, ...]
    hand_after: tuple[int, ...]
    draw_pile_before: tuple[int, ...]
    draw_pile_after: tuple[int, ...]
    discard: tuple[int, ...]
    move_count: int
    decision_contexts: tuple[str, ...]
    activate_labels: tuple[str, ...]
    invoke_statuses: tuple[str, ...]
    invoke_owners: tuple[int, ...]
    draw_event_count: int
    pending_effects: int
    open_resolutions: bool
    invariants_clean: bool


def _observe_lianying(
    scenario: str,
    *,
    skill_present: bool = True,
) -> LianyingObservation:
    accept = scenario == "accept_batch"
    policy = _LianyingPolicy(accept=accept)
    runtime, rules, recorder, _ids = _basic_runtime(
        {1: (), 2: ("闪", "桃")},
        seats=(1, 2),
        policies={P2: ScriptedPolicy(policy)},
        triggers=_book(),
    )
    state = runtime.state
    if skill_present:
        state.players[P2].skills.append(SkillGrant(1, LIANYING))
    hand_before = tuple(int(card) for card in state.hand(P2))
    deck_before = tuple(int(card) for card in state.cards_in(DECK))
    count = 1 if scenario == "keep_one" else 2
    drive(
        runtime,
        rules.context.discard_hand_cards(
            P2,
            count=count,
            prompt="弃置手牌",
            reason="test/lianying/discard-action",
            decision_reason="test/lianying/discard",
            actor=P1,
        ),
    )
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    moves = [
        event
        for event in events
        if event.timing == "cards_moved"
        and event.payload.get("reason") == "test/lianying/discard-action"
    ]
    move_count = len(moves[0].payload.get("moves", [])) if len(moves) == 1 else -1
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == LIANYING
    ]
    labels = policy.labels.get("standard.lianying/activate", ())
    draw_events = [
        event
        for event in events
        if event.timing == "cards_drawn" and event.source_skill == LIANYING
    ]
    return LianyingObservation(
        scenario=scenario,
        hand_before=hand_before,
        hand_after=tuple(int(card) for card in state.hand(P2)),
        draw_pile_before=deck_before,
        draw_pile_after=tuple(int(card) for card in state.cards_in(DECK)),
        discard=tuple(int(card) for card in state.cards_in(DISCARD)),
        move_count=move_count,
        decision_contexts=tuple(record.context for record in decisions),
        activate_labels=labels,
        invoke_statuses=tuple(record.status for record in invocations),
        invoke_owners=tuple(int(record.owner) for record in invocations),
        draw_event_count=len(draw_events),
        pending_effects=len(getattr(rules.context.card_uses, "_pending", ())),
        open_resolutions=bool(rules.context.resolutions.stack),
        invariants_clean=state.invariant_violations() == [],
    )


def _lianying_violations(observation: LianyingObservation) -> set[str]:
    violations: set[str] = set()
    if observation.scenario == "accept_batch":
        if (
            observation.hand_after != (int(observation.draw_pile_before[0]),)
            or observation.draw_pile_after != observation.draw_pile_before[1:]
            or observation.discard != observation.hand_before
            or observation.move_count != 2
            or observation.decision_contexts
            != ("test/lianying/discard", "standard.lianying/activate")
            or observation.activate_labels != ("发动【连营】", "不发动")
            or observation.invoke_statuses != ("opportunity", "started", "committed", "completed")
            or observation.invoke_owners != (int(P2),) * 4
            or observation.draw_event_count != 1
        ):
            violations.add("L1_ACCEPT_BATCH")
    elif observation.scenario == "decline_batch":
        if (
            observation.hand_after != ()
            or observation.draw_pile_after != observation.draw_pile_before
            or observation.discard != observation.hand_before
            or observation.move_count != 2
            or observation.activate_labels != ("发动【连营】", "不发动")
            or observation.invoke_statuses != ("opportunity", "started", "declined", "completed")
            or observation.invoke_owners != (int(P2),) * 4
            or observation.draw_event_count != 0
        ):
            violations.add("L2_DECLINE_BATCH")
    elif observation.scenario == "keep_one":
        if (
            len(observation.hand_after) != 1
            or observation.draw_pile_after != observation.draw_pile_before
            or observation.activate_labels != ()
            or observation.invoke_statuses != ()
            or observation.draw_event_count != 0
        ):
            violations.add("L3_NOT_EMPTY")
    elif observation.scenario == "revoked":
        if (
            observation.hand_after != ()
            or observation.draw_pile_after != observation.draw_pile_before
            or observation.activate_labels != ()
            or observation.invoke_statuses != ()
            or observation.draw_event_count != 0
        ):
            violations.add("L4_REVOKED")
    else:
        violations.add("L0_SCENARIO")
    if observation.pending_effects or observation.open_resolutions:
        violations.add("L5_CLOSURE")
    if not observation.invariants_clean:
        violations.add("L6_INVARIANTS")
    return violations


def test_lianying_full_duty_production_matches_source_oracle() -> None:
    accept = _observe_lianying("accept_batch")
    assert _lianying_violations(accept) == set(), accept
    assert accept.hand_after == (accept.draw_pile_before[0],)
    decline = _observe_lianying("decline_batch")
    assert _lianying_violations(decline) == set(), decline
    assert decline.hand_after == ()
    keep_one = _observe_lianying("keep_one")
    assert _lianying_violations(keep_one) == set(), keep_one
    revoked = _observe_lianying("revoked", skill_present=False)
    assert _lianying_violations(revoked) == set(), revoked


def test_lianying_oracle_rejects_counterfactual_mutations() -> None:
    valid = _observe_lianying("accept_batch")
    assert _lianying_violations(valid) == set()
    assert "L1_ACCEPT_BATCH" in _lianying_violations(replace(valid, hand_after=()))
    assert "L1_ACCEPT_BATCH" in _lianying_violations(
        replace(valid, invoke_statuses=("opportunity", "started", "committed"))
    )
    assert "L1_ACCEPT_BATCH" in _lianying_violations(replace(valid, draw_event_count=2))
    assert "L2_DECLINE_BATCH" in _lianying_violations(
        replace(_observe_lianying("decline_batch"), hand_after=(1,))
    )
    assert "L3_NOT_EMPTY" in _lianying_violations(
        replace(_observe_lianying("keep_one"), activate_labels=("发动【连营】",))
    )


def test_lianying_triggers_after_losing_last_hand_card_to_an_actual_use() -> None:
    policy = _LianyingPolicy(accept=True)
    runtime, rules, recorder, ids = _basic_runtime(
        {1: (), 2: ("无中生有",)},
        seats=(1, 2),
        policies={P2: ScriptedPolicy(policy)},
        triggers=_book(),
    )
    state = runtime.state
    state.players[P2].skills.append(SkillGrant(1, LIANYING))
    base_card = ids[2][0]
    deck_before = tuple(state.cards_in(DECK))
    enter_play(runtime, P2, 1)
    action = next(
        item
        for item in generate_play_actions(rules, P2).iter_actions()
        if isinstance(item, UseCardRequest) and item.name == "无中生有"
    )

    drive(runtime, use_card(rules, action))

    assert state.hand(P2) == deck_before[:3]
    assert state.cards_in(DECK) == deck_before[3:]
    assert base_card in state.cards_in(DISCARD)
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    lianying_draws = [
        event
        for event in events
        if event.timing == "cards_drawn" and event.source_skill == LIANYING
    ]
    assert len(lianying_draws) == 1
    assert events.index(lianying_draws[0]) < next(
        index
        for index, event in enumerate(events)
        if event.timing == "cards_drawn" and event.source_skill is None
    )
    assert tuple(
        record.status
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == LIANYING
    ) == ("opportunity", "started", "committed", "completed")
    assert state.invariant_violations() == []
    assert rules.context.resolutions.stack == ()
