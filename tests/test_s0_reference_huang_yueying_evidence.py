"""Independent production evidence for standard/標 Huang Yueying 集智 and 奇才.

The expectations are derived from the selected ``bahamut-2018.3-16`` baseline:
sn=124 standard/標 Huang Yueying's optional non-delayed trick draw and locked
unrestricted trick distance, sn=117's distinction between formal card use and
play/responses, sn=115's play-phase timing, and sn=112's optional skill use.
All scenarios run through the real compiled general, card-use rules, shared
event/interpreter path and target deck.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import pytest

from generals.huang_yue_ying import JI_ZHI, QI_CAI, HuangYueYing
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardUseId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.authoring import (
    PHASE_START,
    BoundPlayer,
    CardOperation,
    CardUseOpened,
    General,
    RuleViolation,
    Skill,
    TriggerActivation,
)
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.actions import generate_play_actions
from sgs.rules.standard_military.basic import BasicCardRules
from sgs.rules.standard_military.delayed import DelayedTrickUseStatus
from sgs.rules.standard_military.loop import PHASE_START_EVENT
from sgs.rules.standard_military.tricks import TrickUseStatus
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

P1, P2, P3, P4 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4)
DISCARD = ZoneRef(ZoneKind.DISCARD)
DECK = ZoneRef(ZoneKind.DECK)
PROCESSING = ZoneRef(ZoneKind.PROCESSING)
JIZHI_REASON = "standard.jizhi/activate"
NULLIFY_REASON = "standard_military.tricks/nullify"
SNATCH_CHOICE_REASON = "standard_military.tricks/snatch_choice"
GENERATED_SKILL = SkillId("test.s0-huang-yueying.generated-trick")


def _book(*generals: type[General]) -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-huang-yueying-evidence",
            version="1",
            generals=(HuangYueYing, *generals),
        ),
        digest="6" * 64,
    )
    return RuleBook(registry.resolve())


@dataclass(frozen=True, slots=True)
class HuangYueYingDefinitionObservation:
    general_id: str
    name: str
    faction: str
    gender: str | None
    max_health: int
    skills: tuple[tuple[str, str, frozenset[str]], ...]
    initial_skills: tuple[str, ...]


def _observe_definition() -> HuangYueYingDefinitionObservation:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-huang-yueying-definition",
            version="1",
            generals=(HuangYueYing,),
        ),
        digest="7" * 64,
    )
    definition = registry.resolve().general("黄月英")
    compiled = HuangYueYing.compile()
    return HuangYueYingDefinitionObservation(
        general_id=definition.id,
        name=definition.name,
        faction=definition.faction,
        gender=definition.gender,
        max_health=definition.max_health,
        skills=tuple((str(skill.id), skill.display_name, skill.tags) for skill in compiled.skills),
        initial_skills=tuple(str(skill) for skill in definition.initial_skills),
    )


def _definition_violations(observation: HuangYueYingDefinitionObservation) -> set[str]:
    violations: set[str] = set()
    if (
        observation.general_id != "standard.huang_yue_ying"
        or observation.name != "黄月英"
        or observation.faction != "蜀"
        or observation.gender != "female"
        or observation.max_health != 3
    ):
        violations.add("G1_GENERAL_METADATA")
    if observation.skills != (
        (str(JI_ZHI), "集智", frozenset()),
        (str(QI_CAI), "奇才", frozenset({"locked"})),
    ):
        violations.add("G2_SKILL_DEFINITIONS")
    if observation.initial_skills != (str(JI_ZHI), str(QI_CAI)):
        violations.add("G3_INITIAL_SKILLS")
    return violations


def test_huang_yueying_reference_metadata_matches_source_oracle() -> None:
    observation = _observe_definition()
    assert _definition_violations(observation) == set(), observation


def test_huang_yueying_definition_oracle_rejects_mutations() -> None:
    valid = _observe_definition()
    assert "G1_GENERAL_METADATA" in _definition_violations(replace(valid, faction="魏"))
    assert "G1_GENERAL_METADATA" in _definition_violations(replace(valid, max_health=4))
    assert "G2_SKILL_DEFINITIONS" in _definition_violations(
        replace(
            valid,
            skills=(
                (str(JI_ZHI), "集智", frozenset({"locked"})),
                (str(QI_CAI), "奇才", frozenset({"locked"})),
            ),
        )
    )
    assert "G3_INITIAL_SKILLS" in _definition_violations(
        replace(valid, initial_skills=(str(QI_CAI), str(JI_ZHI)))
    )


class _DecisionPolicy:
    def __init__(self, *, accept_jizhi: bool = True, use_nullify: bool = True) -> None:
        self.accept_jizhi = accept_jizhi
        self.use_nullify = use_nullify
        self.labels: dict[str, tuple[str, ...]] = {}

    def __call__(
        self, _observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        reason = request.context.reason
        if reason == JIZHI_REASON:
            assert view.kind == "options"
            self.labels[reason] = tuple(option.label for option in view.options)
            return pick(view.options[0 if self.accept_jizhi else 1].handle)
        if reason == NULLIFY_REASON:
            assert view.kind == "optional" and len(view.children) == 1
            child = view.children[0]
            assert child.kind == "options"
            if not self.use_nullify:
                return Selection("none")
            return Selection("some", items=(pick(child.options[0].handle),))
        if reason == SNATCH_CHOICE_REASON:
            assert view.kind == "options"
            return pick(view.options[0].handle)
        raise AssertionError(f"unexpected decision {reason}")


class _GeneratedTrickSource(General):
    id = "test.s0-huang-yueying.generated-source"
    name = "generated-trick-source"
    faction = "test"
    max_health = 4

    generate = Skill("generate normal trick", id=GENERATED_SKILL)

    @generate.trigger(
        PHASE_START.where(
            lambda self, event: (
                event.payload.get("player") == int(self.id) and event.payload.get("phase") == "play"
            )
        ),
        activation=TriggerActivation.MANDATORY,
    )
    async def generate_trick(self: BoundPlayer, _event: Any) -> None:
        await self.request_generated_card_use(
            self,
            "决斗",
            (P2,),
            reason="证据：生成决斗",
        )


@dataclass(frozen=True, slots=True)
class JizhiObservation:
    scenario: str
    decision_contexts: tuple[str, ...]
    activate_labels: tuple[str, ...]
    invoke_statuses: tuple[str, ...]
    invoke_owners: tuple[int, ...]
    skill_draw_events: int
    cards_drawn: int
    hand_sizes: tuple[tuple[int, int], ...]
    opened_uses: tuple[tuple[str, str, str | None], ...]
    pending_effects: int
    open_resolutions: bool
    invariants_clean: bool


_EXPECTED_JIZHI: dict[str, dict[str, Any]] = {
    "accept_trick": {
        "decisions": (JIZHI_REASON,),
        "labels": ("发动【集智】", "不发动"),
        "statuses": ("opportunity", "started", "committed", "completed"),
        "owners": (int(P1),) * 4,
        "skill_draws": 1,
        "cards_drawn": 3,
        "hand_sizes": ((int(P1), 3), (int(P2), 0)),
        "opened": (("无中生有", "use", None),),
    },
    "decline_trick": {
        "decisions": (JIZHI_REASON,),
        "labels": ("发动【集智】", "不发动"),
        "statuses": ("opportunity", "started", "declined", "completed"),
        "owners": (int(P1),) * 4,
        "skill_draws": 0,
        "cards_drawn": 2,
        "hand_sizes": ((int(P1), 2), (int(P2), 0)),
        "opened": (("无中生有", "use", None),),
    },
    "delayed_trick": {
        "decisions": (),
        "labels": (),
        "statuses": (),
        "owners": (),
        "skill_draws": 0,
        "cards_drawn": 0,
        "hand_sizes": ((int(P1), 0), (int(P2), 0)),
        "opened": (("乐不思蜀", "use", None),),
    },
    "basic_card": {
        "decisions": (),
        "labels": (),
        "statuses": (),
        "owners": (),
        "skill_draws": 0,
        "cards_drawn": 0,
        "hand_sizes": ((int(P1), 0), (int(P2), 0)),
        "opened": (("杀", "use", None),),
    },
    "other_owner": {
        "decisions": (),
        "labels": (),
        "statuses": (),
        "owners": (),
        "skill_draws": 0,
        "cards_drawn": 2,
        "hand_sizes": ((int(P1), 0), (int(P2), 2)),
        "opened": (("无中生有", "use", None),),
    },
    "revoked": {
        "decisions": (),
        "labels": (),
        "statuses": (),
        "owners": (),
        "skill_draws": 0,
        "cards_drawn": 2,
        "hand_sizes": ((int(P1), 2), (int(P2), 0)),
        "opened": (("无中生有", "use", None),),
    },
    "nullify_use": {
        "decisions": (NULLIFY_REASON, JIZHI_REASON),
        "labels": ("发动【集智】", "不发动"),
        "statuses": ("opportunity", "started", "committed", "completed"),
        "owners": (int(P1),) * 4,
        "skill_draws": 1,
        "cards_drawn": 1,
        "hand_sizes": ((int(P1), 1), (int(P2), 0)),
        "opened": (("无中生有", "use", None), ("无懈可击", "use", None)),
    },
    "canceled_trick": {
        "decisions": (JIZHI_REASON, NULLIFY_REASON),
        "labels": ("发动【集智】", "不发动"),
        "statuses": ("opportunity", "started", "committed", "completed"),
        "owners": (int(P1),) * 4,
        "skill_draws": 1,
        "cards_drawn": 1,
        "hand_sizes": ((int(P1), 1), (int(P2), 0)),
        "opened": (("无中生有", "use", None), ("无懈可击", "use", None)),
    },
    "generated_trick": {
        "decisions": (JIZHI_REASON,),
        "labels": ("发动【集智】", "不发动"),
        "statuses": ("opportunity", "started", "committed", "completed"),
        "owners": (int(P1),) * 4,
        "skill_draws": 1,
        "cards_drawn": 1,
        "hand_sizes": ((int(P1), 1), (int(P2), 0)),
        "opened": (("决斗", "use", str(GENERATED_SKILL)),),
    },
}


def _jizhi_violations(observation: JizhiObservation) -> set[str]:
    expected = _EXPECTED_JIZHI.get(observation.scenario)
    if expected is None:
        return {"J0_SCENARIO"}
    violations: set[str] = set()
    actual = {
        "decisions": observation.decision_contexts,
        "labels": observation.activate_labels,
        "statuses": observation.invoke_statuses,
        "owners": observation.invoke_owners,
        "skill_draws": observation.skill_draw_events,
        "cards_drawn": observation.cards_drawn,
        "hand_sizes": observation.hand_sizes,
        "opened": observation.opened_uses,
    }
    for key, expected_value in expected.items():
        if actual[key] != expected_value:
            violations.add(f"J_{key.upper()}")
    if observation.pending_effects or observation.open_resolutions:
        violations.add("J_CLOSURE")
    if not observation.invariants_clean:
        violations.add("J_INVARIANTS")
    return violations


def _run_jizhi(scenario: str) -> JizhiObservation:
    accept = scenario in {
        "accept_trick",
        "canceled_trick",
        "nullify_use",
        "generated_trick",
    }
    p1_policy = _DecisionPolicy(
        accept_jizhi=accept,
        use_nullify=scenario == "nullify_use",
    )
    p2_policy = _DecisionPolicy(
        accept_jizhi=accept,
        use_nullify=scenario == "canceled_trick",
    )
    extra_generals: tuple[type[General], ...] = (
        (_GeneratedTrickSource,) if scenario == "generated_trick" else ()
    )
    hands: dict[int, tuple[str, ...]]
    if scenario in {"accept_trick", "decline_trick", "revoked"}:
        hands = {1: ("无中生有",), 2: ()}
    elif scenario == "delayed_trick":
        hands = {1: ("乐不思蜀",), 2: ()}
    elif scenario == "basic_card":
        hands = {1: ("杀",), 2: ()}
    elif scenario == "other_owner":
        hands = {1: (), 2: ("无中生有",)}
    elif scenario in {"nullify_use", "canceled_trick"}:
        hands = {1: ("无懈可击",), 2: ("无中生有",)}
        if scenario == "canceled_trick":
            hands = {1: ("无中生有",), 2: ("无懈可击",)}
    elif scenario == "generated_trick":
        hands = {1: (), 2: ()}
    else:
        raise AssertionError(scenario)
    runtime, rules, recorder, ids = _basic_runtime(
        hands,
        seats=(1, 2),
        policies={P1: ScriptedPolicy(p1_policy), P2: ScriptedPolicy(p2_policy)},
        triggers=_book(*extra_generals),
    )
    state = runtime.state
    if scenario != "revoked":
        state.players[P1].skills.append(SkillGrant(2, JI_ZHI))
    if scenario == "generated_trick":
        state.players[P1].skills.append(SkillGrant(1, GENERATED_SKILL))
    deck_before = len(state.cards_in(DECK))
    if scenario == "canceled_trick":
        while True:
            deck = state.cards_in(DECK)
            if not deck or state.cards[deck[0]].name != "无懈可击":
                break
            state.move_cards((deck[0],), DECK, placement="bottom")

    if scenario in {"accept_trick", "decline_trick", "revoked", "canceled_trick"}:
        enter_play(runtime, int(P1), 1)
        action = next(
            action
            for action in generate_play_actions(rules, P1).iter_actions()
            if isinstance(action, UseCardRequest) and action.name == "无中生有"
        )
        drive(runtime, use_card(rules, action))
    elif scenario == "delayed_trick":
        enter_play(runtime, int(P1), 1)
        action = next(
            action
            for action in generate_play_actions(rules, P1).iter_actions()
            if isinstance(action, UseCardRequest) and action.name == "乐不思蜀"
        )
        drive(runtime, use_card(rules, action))
    elif scenario == "basic_card":
        enter_play(runtime, int(P1), 1)
        drive(runtime, BasicCardRules(runtime).use_slash(P1, ids[1][0], P2))
    elif scenario in {"other_owner", "nullify_use"}:
        enter_play(runtime, int(P2), 1)
        action = next(
            action
            for action in generate_play_actions(rules, P2).iter_actions()
            if isinstance(action, UseCardRequest) and action.name == "无中生有"
        )
        drive(runtime, use_card(rules, action))
    else:
        enter_play(runtime, int(P1), 1)
        drive(
            runtime,
            runtime.dispatch(
                PHASE_START_EVENT,
                actor=P1,
                targets=(P1,),
                summary="证据：进入出牌阶段",
                payload={"player": int(P1), "phase": "play", "turn": 1, "round": 1},
            ),
        )

    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    decisions = [
        record.context for record in recorder.records if isinstance(record, DecisionRecord)
    ]
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == JI_ZHI
    ]
    opened = tuple(
        (
            str(event.payload["name"]),
            str(event.payload["operation"]),
            event.payload.get("generated_by"),
        )
        for event in events
        if event.timing == "card_use.opened"
    )
    return JizhiObservation(
        scenario=scenario,
        decision_contexts=tuple(decisions),
        activate_labels=p1_policy.labels.get(JIZHI_REASON, ()),
        invoke_statuses=tuple(record.status for record in invocations),
        invoke_owners=tuple(int(record.owner) for record in invocations),
        skill_draw_events=len(
            [
                event
                for event in events
                if event.timing == "cards_drawn" and event.source_skill == JI_ZHI
            ]
        ),
        cards_drawn=deck_before - len(state.cards_in(DECK)),
        hand_sizes=((int(P1), len(state.hand(P1))), (int(P2), len(state.hand(P2)))),
        opened_uses=opened,
        pending_effects=len(getattr(rules.context.card_uses, "_pending", ())),
        open_resolutions=bool(rules.context.resolutions.stack),
        invariants_clean=state.invariant_violations() == [],
    )


def test_jizhi_production_scenarios_match_source_oracle() -> None:
    for scenario in _EXPECTED_JIZHI:
        observation = _run_jizhi(scenario)
        assert _jizhi_violations(observation) == set(), (scenario, observation)


def test_jizhi_oracle_rejects_counterfactual_mutations() -> None:
    valid = _run_jizhi("accept_trick")
    assert "J_CARDS_DRAWN" in _jizhi_violations(replace(valid, cards_drawn=2))
    assert "J_STATUSES" in _jizhi_violations(
        replace(valid, invoke_statuses=("opportunity", "started", "declined", "completed"))
    )
    assert "J_SKILL_DRAWS" in _jizhi_violations(replace(valid, skill_draw_events=0))
    assert "J_LABELS" in _jizhi_violations(replace(valid, activate_labels=("出牌", "取消")))
    assert "J_OPENED" in _jizhi_violations(replace(valid, opened_uses=(("乐不思蜀", "use", None),)))
    assert "J_CLOSURE" in _jizhi_violations(replace(valid, pending_effects=1))


@dataclass(frozen=True, slots=True)
class QicaiObservation:
    scenario: str
    snatch_limit: int | None
    supply_limit: int | None
    snatch_targets: tuple[tuple[int, ...], ...]
    supply_targets: tuple[tuple[int, ...], ...]
    other_owner_limit: int | None
    other_owner_snatch_targets: tuple[tuple[int, ...], ...]
    direct_rejected: bool
    direct_state_unchanged: bool
    result_status: str | None
    result_card_zone_correct: bool
    pending_effects: int
    open_resolutions: bool
    invariants_clean: bool


def _target_tuples(rules: Any, player: PlayerId, name: str) -> tuple[tuple[int, ...], ...]:
    return tuple(
        tuple(int(target) for target in action.targets)
        for action in generate_play_actions(rules, player).iter_actions()
        if isinstance(action, UseCardRequest)
        and action.name == name
        and action.source_skill is None
    )


def _observe_qicai(scenario: str) -> QicaiObservation:
    policy = _DecisionPolicy()
    hands: dict[int, tuple[str, ...]]
    if scenario in {"no_skill", "with_skill", "revoked", "snatch_use", "supply_use"}:
        hands = {
            1: ("顺手牵羊", "兵粮寸断"),
            2: ("桃",),
            3: ("杀",),
            4: ("闪",),
        }
    else:
        hands = {1: ("闪",), 2: ("顺手牵羊",), 3: ("桃",), 4: ("酒",)}
    runtime, rules, _recorder, ids = _basic_runtime(
        hands,
        seats=(1, 2, 3, 4),
        policies={
            P1: ScriptedPolicy(policy),
            P2: ScriptedPolicy(policy),
            P3: ScriptedPolicy(policy),
            P4: ScriptedPolicy(policy),
        },
        triggers=_book(),
    )
    state = runtime.state
    if scenario in {"with_skill", "snatch_use", "supply_use", "other_owner"}:
        state.players[P1].skills.append(SkillGrant(1, QI_CAI))
    if scenario == "revoked":
        state.players[P1].skills.append(SkillGrant(1, QI_CAI))
        state.players[P1].skills.clear()

    enter_play(runtime, int(P1), 1)
    snatch_limit = rules.context.queries.trick_distance_limit(P1, "顺手牵羊")
    supply_limit = rules.context.queries.trick_distance_limit(P1, "兵粮寸断")
    snatch_targets = _target_tuples(rules, P1, "顺手牵羊")
    supply_targets = _target_tuples(rules, P1, "兵粮寸断")
    other_limit = rules.context.queries.trick_distance_limit(P2, "顺手牵羊")
    if scenario == "other_owner":
        enter_play(runtime, int(P2), 1)
        other_targets = _target_tuples(rules, P2, "顺手牵羊")
    else:
        other_targets = ()

    direct_rejected = False
    direct_unchanged = True
    status: str | None = None
    zone_correct = True
    if scenario in {"no_skill", "revoked"}:
        enter_play(runtime, int(P1), 1)
        for index, name in enumerate(("顺手牵羊", "兵粮寸断")):
            snapshot = state.snapshot()
            try:
                drive(
                    runtime,
                    use_card(
                        rules,
                        UseCardRequest(
                            user=P1,
                            name=name,
                            materials=(ids[1][index],),
                            targets=(P3,),
                            reason="证据：越距锦囊",
                        ),
                    ),
                )
            except RuleViolation as error:
                direct_rejected = "distance" in str(error)
            direct_unchanged = direct_unchanged and state.snapshot() == snapshot
    elif scenario == "snatch_use":
        enter_play(runtime, int(P1), 1)
        target_card = ids[3][0]
        outcome = drive(
            runtime,
            use_card(
                rules,
                UseCardRequest(
                    user=P1,
                    name="顺手牵羊",
                    materials=(ids[1][0],),
                    targets=(P3,),
                    reason="证据：奇才顺手牵羊",
                ),
            ),
        ).outcome
        status = outcome.status.value
        zone_correct = (
            outcome.status is TrickUseStatus.GAINED
            and target_card in state.hand(P1)
            and target_card not in state.hand(P3)
            and ids[1][0] in state.cards_in(DISCARD)
        )
    elif scenario == "supply_use":
        enter_play(runtime, int(P1), 1)
        outcome = drive(
            runtime,
            use_card(
                rules,
                UseCardRequest(
                    user=P1,
                    name="兵粮寸断",
                    materials=(ids[1][1],),
                    targets=(P3,),
                    reason="证据：奇才兵粮寸断",
                ),
            ),
        ).outcome
        status = outcome.status.value
        zone_correct = (
            outcome.status is DelayedTrickUseStatus.PLACED
            and outcome.destination == P3
            and state.cards_in(ZoneRef(ZoneKind.JUDGE, P3)) == (ids[1][1],)
            and ids[1][0] in state.hand(P1)
        )

    return QicaiObservation(
        scenario=scenario,
        snatch_limit=snatch_limit,
        supply_limit=supply_limit,
        snatch_targets=snatch_targets,
        supply_targets=supply_targets,
        other_owner_limit=other_limit,
        other_owner_snatch_targets=other_targets,
        direct_rejected=direct_rejected,
        direct_state_unchanged=direct_unchanged,
        result_status=status,
        result_card_zone_correct=zone_correct,
        pending_effects=len(getattr(rules.context.card_uses, "_pending", ())),
        open_resolutions=bool(rules.context.resolutions.stack),
        invariants_clean=state.invariant_violations() == [],
    )


def _qicai_violations(observation: QicaiObservation) -> set[str]:
    violations: set[str] = set()
    scenario = observation.scenario
    restricted = ((2,), (4,))
    all_targets = ((2,), (3,), (4,))
    if scenario in {"no_skill", "revoked"}:
        if observation.snatch_limit != 1 or observation.supply_limit != 1:
            violations.add("Q1_BASE_DISTANCE")
        if observation.snatch_targets != restricted or observation.supply_targets != restricted:
            violations.add("Q2_RESTRICTED_TARGETS")
        if not observation.direct_rejected or not observation.direct_state_unchanged:
            violations.add("Q3_DIRECT_REVALIDATION")
    elif scenario in {"with_skill", "snatch_use", "supply_use"}:
        if observation.snatch_limit is not None or observation.supply_limit is not None:
            violations.add("Q4_QICAI_LIMIT")
        if observation.snatch_targets != all_targets or observation.supply_targets != all_targets:
            violations.add("Q5_QICAI_TARGETS")
        if scenario == "snatch_use" and (
            observation.result_status != TrickUseStatus.GAINED.value
            or not observation.result_card_zone_correct
        ):
            violations.add("Q6_SNATCH_RESULT")
        if scenario == "supply_use" and (
            observation.result_status != DelayedTrickUseStatus.PLACED.value
            or not observation.result_card_zone_correct
        ):
            violations.add("Q7_SUPPLY_RESULT")
    elif scenario == "other_owner":
        if observation.other_owner_limit != 1:
            violations.add("Q8_OWNER_SCOPE")
        if observation.other_owner_snatch_targets != ((1,), (3,)):
            violations.add("Q8_OWNER_SCOPE")
    else:
        violations.add("Q0_SCENARIO")
    if observation.pending_effects or observation.open_resolutions:
        violations.add("Q9_CLOSURE")
    if not observation.invariants_clean:
        violations.add("Q10_INVARIANTS")
    return violations


def test_qicai_trick_distance_production_matches_source_oracle() -> None:
    scenarios = {
        name: _observe_qicai(name)
        for name in (
            "no_skill",
            "with_skill",
            "revoked",
            "other_owner",
            "snatch_use",
            "supply_use",
        )
    }
    for name, observation in scenarios.items():
        assert _qicai_violations(observation) == set(), (name, observation)
    assert scenarios["with_skill"].snatch_targets == ((2,), (3,), (4,))


def test_qicai_oracle_rejects_counterfactual_mutations() -> None:
    valid = _observe_qicai("with_skill")
    assert "Q4_QICAI_LIMIT" in _qicai_violations(replace(valid, snatch_limit=1))
    assert "Q5_QICAI_TARGETS" in _qicai_violations(replace(valid, supply_targets=((2,), (4,))))
    restricted = _observe_qicai("no_skill")
    assert "Q3_DIRECT_REVALIDATION" in _qicai_violations(
        replace(restricted, direct_state_unchanged=False)
    )
    other = _observe_qicai("other_owner")
    assert "Q8_OWNER_SCOPE" in _qicai_violations(
        replace(other, other_owner_snatch_targets=((1,), (3,), (4,)))
    )
    snatch = _observe_qicai("snatch_use")
    assert "Q6_SNATCH_RESULT" in _qicai_violations(replace(snatch, result_card_zone_correct=False))
    assert "Q9_CLOSURE" in _qicai_violations(replace(valid, open_resolutions=True))


def test_huang_yueying_absent_or_revoked_grants_do_not_execute() -> None:
    runtime, rules, recorder, ids = _basic_runtime(
        {1: ("无中生有", "顺手牵羊"), 2: ("桃",), 3: ("闪",), 4: ("酒",)},
        seats=(1, 2, 3, 4),
        policies={P1: ScriptedPolicy(_DecisionPolicy())},
        triggers=_book(),
    )
    state = runtime.state
    enter_play(runtime, int(P1), 1)
    assert _target_tuples(rules, P1, "顺手牵羊") == ((2,), (4,))
    assert rules.context.queries.trick_distance_limit(P1, "顺手牵羊") == 1
    assert not [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill in {JI_ZHI, QI_CAI}
    ]
    state.players[P1].skills.append(SkillGrant(1, QI_CAI))
    assert rules.context.queries.trick_distance_limit(P1, "顺手牵羊") is None
    assert _target_tuples(rules, P1, "顺手牵羊") == ((2,), (3,), (4,))
    state.players[P1].skills.clear()
    assert rules.context.queries.trick_distance_limit(P1, "顺手牵羊") == 1
    assert _target_tuples(rules, P1, "顺手牵羊") == ((2,), (4,))
    assert ids[1][0] in state.hand(P1)
    assert ids[1][1] in state.hand(P1)
    assert state.cards_in(PROCESSING) == ()
    assert state.invariant_violations() == []


def test_card_use_opened_fact_is_immutable_and_rejects_malformed_payloads() -> None:
    from sgs.rules.domain import CARD_USE_OPENED, EventPattern

    assert isinstance(CARD_USE_OPENED, EventPattern)
    fact = CardUseOpened(
        card_use=CardUseId(1),
        user=P1,
        name="无中生有",
        operation=CardOperation.USE,
        materials=(),
        targets=(P1,),
        generated_by="synthetic",
    )
    payload = fact.to_payload()
    assert CardUseOpened.from_payload(payload) == fact
    malformed = dict(payload)
    malformed["operation"] = "play?"
    with pytest.raises(RuleViolation, match="unknown operation"):
        CardUseOpened.from_payload(malformed)
    malformed = dict(payload)
    malformed["source_skill"] = str(JI_ZHI)
    with pytest.raises(RuleViolation, match="both source_skill and source_instance"):
        CardUseOpened.from_payload(malformed)
