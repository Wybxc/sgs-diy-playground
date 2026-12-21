"""Full-duty evidence for standard/標 reference general obligations.

The source table and observation oracles below are derived from
bahamut-2018.3-16 sn=125/sn=127 (the labeled 標 entries) and sn=115/sn=117/
sn=121 without importing expected values from the production general classes.
They bind real package compilation, card-use/response settlement, dying rescue,
active parameters and usage-limit queries while rejecting counterfactual
mutations.
"""

from __future__ import annotations

import json
from collections import defaultdict, deque
from dataclasses import dataclass, replace
from typing import Any, TypedDict

import pytest

from generals.guan_yu import WUSHENG, GuanYu
from generals.hua_tuo import JIJIU, QINGNANG, HuaTuo
from generals.huang_gai import KUROU, HuangGai
from generals.lv_bu import WUSHUANG, LvBu
from generals.zhang_fei import PAOXIAO, ZhangFei
from generals.zhao_yun import LONGDAN, ZhaoYun
from generals.zhou_yu import FANJIAN, YINGZI, ZhouYu
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import (
    DecisionRecord,
    EventRecord,
    InvocationRecord,
    RuleEffectRecord,
    StateRecord,
)
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import GameState, PlayerState, SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import (
    DRAW_PHASE_BODY_EVENT,
    CardOperation,
    CardRequest,
    DamageNature,
    LogicalCard,
    RuleContext,
    RuleEffectEvent,
    RuleViolation,
    is_red,
)
from sgs.rules.domain.cardrequest import request_card
from sgs.rules.domain.context_profiles import wrap_runtime_context
from sgs.rules.domain.responsequery import ResponsePurpose
from sgs.rules.sdk import (
    ONCE_PER_PHASE_COUNTER,
    ContentRegistry,
    ExtensionPackage,
    General,
    ModifierOp,
    ModifierSpec,
    RuleBook,
    Skill,
    SkillTag,
)
from sgs.rules.standard_military import build_target_deck
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.basic import (
    EVADE,
    FIRE_SLASH,
    PEACH,
    SLASH,
    THUNDER_SLASH,
    WINE,
    BasicCardRules,
    BasicRuleViolation,
    BasicUseStatus,
)
from sgs.rules.standard_military.loop import PHASE_END_EVENT, PHASE_START_EVENT
from sgs.rules.standard_military.phases import DRAW_PHASE, TurnPhaseRules
from sgs.rules.standard_military.tricks import (
    BORROW_SWORD,
    DUEL,
    TrickCardRules,
    TrickUseStatus,
)
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from sgs.simulation.runner import build_observation
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.trace.recorder import MemoryRecorder
from sgs.trace.serde import view_to_dict
from tests.helpers import ScriptedPolicy, drive, enter_play, first_option

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
DISCARD = ZoneRef(ZoneKind.DISCARD)


def _accept_first(
    _observation: Observation,
    _request: DecisionRequest,
    choice: ChoiceView,
) -> Selection:
    if choice.kind == "optional":
        child = choice.children[0]
        return Selection("some", items=(pick(child.options[0].handle),))
    return first_option(choice)


def _book(*generals: type[object]) -> RuleBook:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.s0-reference-general-evidence",
        version="1",
        generals=generals,
    )
    registry.install(package, digest="b" * 64)
    return RuleBook(registry.resolve())


def _runtime(
    hands: dict[int, tuple[str, ...]],
    *,
    seats: tuple[int, ...] = (1, 2),
    book: RuleBook | None = None,
    seed: int = 43,
    policy: ScriptedPolicy | None = None,
) -> tuple[GameRuntime, MemoryRecorder, dict[int, tuple[CardId, ...]]]:
    cards = build_target_deck()
    available: dict[str, deque[CardId]] = defaultdict(deque)
    for physical in cards:
        available[physical.name].append(physical.id)
    hand_ids: dict[int, tuple[CardId, ...]] = {}
    chosen: set[CardId] = set()
    for raw_player, names in hands.items():
        picked: list[CardId] = []
        for name in names:
            assert available[name], f"target deck has no remaining {name}"
            card_id = available[name].popleft()
            picked.append(card_id)
            chosen.add(card_id)
        hand_ids[raw_player] = tuple(picked)
    players = tuple(
        PlayerState(PlayerId(seat), f"seat-{seat}", seat, health=4, max_health=4) for seat in seats
    )
    state = GameState(cards, players)
    state.place_new_cards(
        tuple(card.id for card in cards if card.id not in chosen),
        ZoneRef(ZoneKind.DECK),
    )
    for raw_player, held in hand_ids.items():
        state.place_new_cards(held, ZoneRef(ZoneKind.HAND, PlayerId(raw_player)))
    recorder = MemoryRecorder()
    selected_policy = ScriptedPolicy(_accept_first) if policy is None else policy
    rules = RuleBook(ContentRegistry().resolve()) if book is None else book
    runtime = GameRuntime(
        game_id="s0-reference-general-evidence",
        rules_version="s0-reference-general-evidence-not-admitted",
        seed=seed,
        state=state,
        scheduler=TurnScheduler(
            ("play",),
            tuple(player.id for player in players),
            lambda who: state.players[who].alive,
        ),
        triggers=rules,
        decision_oracle=PolicyDecisionOracle({player.id: selected_policy for player in players}),
        chance_oracle=SeededChanceOracle(seed),
        recorder=recorder,
        observer=build_observation,
    )
    return runtime, recorder, hand_ids


def _grant(state: GameState, player: PlayerId, skill: SkillId) -> int:
    state.players[player].skills.append(SkillGrant(1, skill))
    return 1


def _move_equipment(runtime: GameRuntime, owner: PlayerId, name: str) -> CardId:
    state = runtime.state
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, owner))
    return card


@dataclass(frozen=True, slots=True)
class GeneralSourceFact:
    name: str
    faction: str
    max_health: int
    skills: tuple[tuple[str, frozenset[SkillTag]], ...]


SOURCE_GENERALS: dict[str, GeneralSourceFact] = {
    "关羽": GeneralSourceFact("关羽", "蜀", 4, (("武圣", frozenset()),)),
    "张飞": GeneralSourceFact(
        "张飞",
        "蜀",
        4,
        (("咆哮", frozenset({SkillTag.LOCKED})),),
    ),
    "赵云": GeneralSourceFact("赵云", "蜀", 4, (("龙胆", frozenset()),)),
    "华佗": GeneralSourceFact(
        "华佗",
        "群",
        3,
        (("急救", frozenset()), ("青囊", frozenset())),
    ),
    "吕布": GeneralSourceFact(
        "吕布",
        "群",
        4,
        (("无双", frozenset({SkillTag.LOCKED})),),
    ),
    "黄盖": GeneralSourceFact("黄盖", "吴", 4, (("苦肉", frozenset()),)),
    "周瑜": GeneralSourceFact(
        "周瑜",
        "吴",
        3,
        (("英姿", frozenset()), ("反间", frozenset())),
    ),
}


def _general_violations(fact: GeneralSourceFact) -> set[str]:
    expected = SOURCE_GENERALS.get(fact.name)
    if expected is None:
        return {"G0_UNKNOWN_GENERAL"}
    violations: set[str] = set()
    if fact.faction != expected.faction:
        violations.add("G1_FACTION")
    if fact.max_health != expected.max_health:
        violations.add("G2_MAX_HEALTH")
    if fact.skills != expected.skills:
        violations.add("G3_SKILL_MEMBERSHIP_OR_LOCKED_TAG")
    return violations


def test_reference_general_metadata_and_locked_classification_match_source() -> None:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.s0-reference-general-metadata",
        version="1",
        generals=(GuanYu, ZhangFei, ZhaoYun, HuaTuo, LvBu, HuangGai, ZhouYu),
    )
    registry.install(package, digest="9" * 64)
    bundle = registry.resolve()

    facts: list[GeneralSourceFact] = []
    for name in ("关羽", "张飞", "赵云", "华佗", "吕布", "黄盖", "周瑜"):
        definition = bundle.general(name)
        facts.append(
            GeneralSourceFact(
                name=definition.name,
                faction=definition.faction,
                max_health=definition.max_health,
                skills=tuple(
                    (bundle.skill(skill).display_name, bundle.skill(skill).tags)
                    for skill in definition.skills
                ),
            )
        )
    assert facts == [
        SOURCE_GENERALS["关羽"],
        SOURCE_GENERALS["张飞"],
        SOURCE_GENERALS["赵云"],
        SOURCE_GENERALS["华佗"],
        SOURCE_GENERALS["吕布"],
        SOURCE_GENERALS["黄盖"],
        SOURCE_GENERALS["周瑜"],
    ]
    assert all(_general_violations(fact) == set() for fact in facts)
    assert bundle.general("关羽").id == "standard.guan_yu"
    assert bundle.general("张飞").id == "standard.zhang_fei"
    assert bundle.general("赵云").id == "standard.zhao_yun"
    assert bundle.general("华佗").id == "standard.hua_tuo"
    assert bundle.general("吕布").id == "standard.lv_bu"
    assert bundle.general("黄盖").id == "standard.huang_gai"
    assert bundle.general("周瑜").id == "standard.zhou_yu"
    assert bundle.general("关羽").skills == (WUSHENG,)
    assert bundle.general("张飞").skills == (PAOXIAO,)
    assert bundle.general("赵云").skills == (LONGDAN,)
    assert bundle.general("华佗").skills == (JIJIU, QINGNANG)
    assert bundle.general("吕布").skills == (WUSHUANG,)
    assert bundle.general("黄盖").skills == (KUROU,)
    assert bundle.general("周瑜").skills == (YINGZI, FANJIAN)


def test_reference_general_oracle_rejects_counterfactual_mutations() -> None:
    for fact in SOURCE_GENERALS.values():
        assert _general_violations(fact) == set()
    zhang_fei = SOURCE_GENERALS["张飞"]
    guan_yu = SOURCE_GENERALS["关羽"]
    zhao_yun = SOURCE_GENERALS["赵云"]
    hua_tuo = SOURCE_GENERALS["华佗"]
    lv_bu = SOURCE_GENERALS["吕布"]
    huang_gai = SOURCE_GENERALS["黄盖"]
    zhou_yu = SOURCE_GENERALS["周瑜"]
    cases = [
        (replace(zhang_fei, faction="魏"), "G1_FACTION"),
        (replace(zhang_fei, max_health=3), "G2_MAX_HEALTH"),
        (replace(zhang_fei, skills=(("咆哮", frozenset()),)), "G3_SKILL_MEMBERSHIP_OR_LOCKED_TAG"),
        (replace(zhang_fei, skills=()), "G3_SKILL_MEMBERSHIP_OR_LOCKED_TAG"),
        (
            replace(guan_yu, skills=(("武圣", frozenset({SkillTag.LOCKED})),)),
            "G3_SKILL_MEMBERSHIP_OR_LOCKED_TAG",
        ),
        (
            replace(zhao_yun, skills=(("龙胆", frozenset({SkillTag.LOCKED})),)),
            "G3_SKILL_MEMBERSHIP_OR_LOCKED_TAG",
        ),
        (
            replace(hua_tuo, skills=(("急救", frozenset()),)),
            "G3_SKILL_MEMBERSHIP_OR_LOCKED_TAG",
        ),
        (replace(hua_tuo, max_health=4), "G2_MAX_HEALTH"),
        (
            replace(lv_bu, skills=(("无双", frozenset()),)),
            "G3_SKILL_MEMBERSHIP_OR_LOCKED_TAG",
        ),
        (replace(lv_bu, faction="魏"), "G1_FACTION"),
        (
            replace(huang_gai, skills=(("苦肉", frozenset({SkillTag.LOCKED})),)),
            "G3_SKILL_MEMBERSHIP_OR_LOCKED_TAG",
        ),
        (replace(huang_gai, faction="蜀"), "G1_FACTION"),
        (
            replace(zhou_yu, skills=(("英姿", frozenset()),)),
            "G3_SKILL_MEMBERSHIP_OR_LOCKED_TAG",
        ),
        (
            replace(
                zhou_yu, skills=(("英姿", frozenset()), ("反间", frozenset({SkillTag.LOCKED})))
            ),
            "G3_SKILL_MEMBERSHIP_OR_LOCKED_TAG",
        ),
        (replace(zhou_yu, max_health=4), "G2_MAX_HEALTH"),
    ]
    for mutated, code in cases:
        assert code in _general_violations(mutated)


@dataclass(frozen=True, slots=True)
class WushengObservation:
    scenario: str
    source_skill: SkillId | None
    virtual: bool
    name: str
    operation: CardOperation
    material_count: int
    material_red: bool
    material_owned: bool
    target_health_after: int
    material_discarded: bool
    trace_source_skill: SkillId | None
    trace_virtual: bool
    trace_source_card_none: bool
    has_wusheng_invocation: bool
    invariants_clean: bool


_EXPECTED_WUSHENG_OPERATIONS = {
    "proactive_hand": CardOperation.USE,
    "proactive_equipment": CardOperation.USE,
    "forced_off_turn": CardOperation.USE,
    "response_play": CardOperation.PLAY,
}


def _wusheng_violations(observation: WushengObservation) -> set[str]:
    violations: set[str] = set()
    expected_operation = _EXPECTED_WUSHENG_OPERATIONS.get(observation.scenario)
    if expected_operation is None:
        violations.add("W0_SCENARIO")
    if observation.source_skill is not WUSHENG or not observation.virtual:
        violations.add("W1_PROVENANCE")
    if observation.name != SLASH:
        violations.add("W2_NORMAL_SLASH_ONLY")
    if expected_operation is not None and observation.operation is not expected_operation:
        violations.add("W3_USE_OR_PLAY")
    if (
        observation.material_count != 1
        or not observation.material_red
        or not observation.material_owned
    ):
        violations.add("W4_SINGLE_OWNED_RED_CARD")
    if observation.target_health_after != 3:
        violations.add("W5_NORMAL_SLASH_DAMAGE")
    if not observation.material_discarded:
        violations.add("W6_MATERIAL_CONSERVATION")
    if (
        observation.trace_source_skill is not WUSHENG
        or not observation.trace_virtual
        or not observation.trace_source_card_none
    ):
        violations.add("W7_COMMIT_TRACE")
    if observation.has_wusheng_invocation:
        violations.add("W8_NO_SYNTHETIC_USE")
    if not observation.invariants_clean:
        violations.add("W9_INVARIANTS")
    return violations


def _material_observation(
    state: GameState, player: PlayerId, material: CardId
) -> tuple[bool, bool]:
    owned = material in state.hand(player) or material in state.cards_in(
        ZoneRef(ZoneKind.EQUIPMENT, player)
    )
    return is_red(state.cards[material]) is True, owned


def _wusheng_observation(
    *,
    scenario: str,
    logical: LogicalCard,
    material_red: bool,
    material_owned: bool,
    target_health_after: int,
    recorder: MemoryRecorder,
    state: GameState,
) -> WushengObservation:
    events = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord)
        and record.timing == "card_committed"
        and record.source_skill == WUSHENG
    ]
    event = events[0] if len(events) == 1 else None
    return WushengObservation(
        scenario=scenario,
        source_skill=logical.source_skill,
        virtual=logical.virtual,
        name=logical.name,
        operation=logical.operation,
        material_count=len(logical.materials),
        material_red=material_red,
        material_owned=material_owned,
        target_health_after=target_health_after,
        material_discarded=all(card in state.cards_in(DISCARD) for card in logical.materials),
        trace_source_skill=None if event is None else event.source_skill,
        trace_virtual=False if event is None else bool(event.payload.get("virtual")),
        trace_source_card_none=event is not None and event.source_card is None,
        has_wusheng_invocation=any(
            isinstance(record, InvocationRecord) and record.skill == WUSHENG
            for record in recorder.records
        ),
        invariants_clean=state.invariant_violations() == [],
    )


def _wusheng_production_observations() -> list[WushengObservation]:
    observations: list[WushengObservation] = []

    runtime, recorder, _ids = _runtime({1: (PEACH,), 2: ()}, book=_book(GuanYu))
    state = runtime.state
    _grant(state, P1, WUSHENG)
    enter_play(runtime, 1, 6)
    rules = BasicCardRules(runtime)
    hand_offers = [
        action
        for action in generate_play_actions(rules, P1).iter_actions()
        if isinstance(action, UseCardRequest)
        and action.source_skill == WUSHENG
        and action.name == SLASH
    ]
    assert len(hand_offers) == 1
    material = hand_offers[0].materials[0]
    assert state.hand(P1) == (material,)
    assert not [
        record for record in recorder.records if isinstance(record, (EventRecord, InvocationRecord))
    ]
    red, owned = _material_observation(state, P1, material)
    execution = drive(runtime, use_card(rules, hand_offers[0]))
    assert execution.outcome.status is BasicUseStatus.DAMAGED
    observations.append(
        _wusheng_observation(
            scenario="proactive_hand",
            logical=execution.committed.logical,
            material_red=red,
            material_owned=owned,
            target_health_after=state.players[P2].health,
            recorder=recorder,
            state=state,
        )
    )

    runtime, recorder, _ids = _runtime({1: (), 2: ()}, book=_book(GuanYu))
    state = runtime.state
    _grant(state, P1, WUSHENG)
    horse = _move_equipment(runtime, P1, "赤兔")
    enter_play(runtime, 1, 7)
    rules = BasicCardRules(runtime)
    equipment_offers = [
        action
        for action in generate_play_actions(rules, P1).iter_actions()
        if isinstance(action, UseCardRequest)
        and action.source_skill == WUSHENG
        and action.materials == (horse,)
    ]
    assert len(equipment_offers) == 1
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == (horse,)
    assert not [
        record for record in recorder.records if isinstance(record, (EventRecord, InvocationRecord))
    ]
    red, owned = _material_observation(state, P1, horse)
    execution = drive(runtime, use_card(rules, equipment_offers[0]))
    assert execution.outcome.status is BasicUseStatus.DAMAGED
    observations.append(
        _wusheng_observation(
            scenario="proactive_equipment",
            logical=execution.committed.logical,
            material_red=red,
            material_owned=owned,
            target_health_after=state.players[P2].health,
            recorder=recorder,
            state=state,
        )
    )

    runtime, recorder, ids = _runtime(
        {1: (BORROW_SWORD,), 2: (PEACH,), 3: ()},
        seats=(1, 2, 3),
        book=_book(GuanYu),
    )
    state = runtime.state
    _grant(state, P2, WUSHENG)
    _move_equipment(runtime, P2, "青釭剑")
    red, owned = _material_observation(state, P2, ids[2][0])
    enter_play(runtime, 1, 8)
    forced_outcome = drive(
        runtime,
        TrickCardRules(runtime).use_borrow_sword(P1, ids[1][0], P2, P3),
    )
    assert forced_outcome.slash is not None
    observations.append(
        _wusheng_observation(
            scenario="forced_off_turn",
            logical=forced_outcome.slash.committed.logical,
            material_red=red,
            material_owned=owned,
            target_health_after=state.players[P3].health,
            recorder=recorder,
            state=state,
        )
    )

    runtime, recorder, ids = _runtime(
        {1: (DUEL,), 2: (PEACH,)},
        book=_book(GuanYu),
    )
    state = runtime.state
    _grant(state, P2, WUSHENG)
    red, owned = _material_observation(state, P2, ids[2][0])
    enter_play(runtime, 1, 9)
    duel_outcome = drive(runtime, TrickCardRules(runtime).use_duel(P1, ids[1][0], P2))
    assert duel_outcome.status is TrickUseStatus.DAMAGED
    assert len(duel_outcome.duel_slashes) == 1
    played = duel_outcome.duel_slashes[0]
    observations.append(
        _wusheng_observation(
            scenario="response_play",
            logical=played.use.logical,
            material_red=red,
            material_owned=owned,
            target_health_after=state.players[P1].health,
            recorder=recorder,
            state=state,
        )
    )
    return observations


def test_wusheng_full_duty_production_paths_match_source_oracle() -> None:
    observations = _wusheng_production_observations()

    assert len(observations) == 4
    assert all(_wusheng_violations(observation) == set() for observation in observations)


def test_wusheng_scope_negatives_and_grant_revocation_stay_closed() -> None:
    black_runtime, _recorder, _ids = _runtime(
        {1: ("铁索连环",), 2: ()},
        book=_book(GuanYu),
    )
    black_state = black_runtime.state
    _grant(black_state, P1, WUSHENG)
    enter_play(black_runtime, 1, 10)
    black_offers = [
        action
        for action in generate_play_actions(BasicCardRules(black_runtime), P1).iter_actions()
        if isinstance(action, UseCardRequest) and action.source_skill == WUSHENG
    ]
    assert black_offers == []

    wrong_face_runtime, wrong_face_recorder, ids = _runtime(
        {1: (), 2: (PEACH,)},
        book=_book(GuanYu),
    )
    _grant(wrong_face_runtime.state, P2, WUSHENG)
    assert ids[2][0] not in wrong_face_runtime.state.cards_in(DISCARD)
    request = CardRequest(
        player=P2,
        names=frozenset({FIRE_SLASH}),
        operation=CardOperation.USE,
        prompt="是否使用一张【火杀】？",
        options_prompt="请选择要使用的【火杀】",
        label_prefix="使用",
        reason="test.wusheng-fire-face",
        purpose=ResponsePurpose.SLASH_USE,
    )
    assert (
        drive(
            wrong_face_runtime,
            request_card(RuleContext.wrap(wrong_face_runtime), request),
        )
        is None
    )
    assert wrong_face_recorder.records == []

    revoked_runtime, _revoked_recorder, revoked_ids = _runtime(
        {1: (PEACH,), 2: ()},
        book=_book(GuanYu),
    )
    revoked_state = revoked_runtime.state
    instance = _grant(revoked_state, P1, WUSHENG)
    revoked_runtime.revoke_skill(P1, instance, reason="test: lose 武圣")
    enter_play(revoked_runtime, 1, 11)
    revoked_offers = [
        action
        for action in generate_play_actions(BasicCardRules(revoked_runtime), P1).iter_actions()
        if isinstance(action, UseCardRequest) and action.source_skill == WUSHENG
    ]
    assert revoked_offers == []
    assert revoked_state.hand(P1) == (revoked_ids[1][0],)


def test_wusheng_oracle_rejects_counterfactual_mutations() -> None:
    valid = WushengObservation(
        scenario="forced_off_turn",
        source_skill=WUSHENG,
        virtual=True,
        name=SLASH,
        operation=CardOperation.USE,
        material_count=1,
        material_red=True,
        material_owned=True,
        target_health_after=3,
        material_discarded=True,
        trace_source_skill=WUSHENG,
        trace_virtual=True,
        trace_source_card_none=True,
        has_wusheng_invocation=False,
        invariants_clean=True,
    )
    assert _wusheng_violations(valid) == set()
    cases = [
        (replace(valid, scenario="unknown"), "W0_SCENARIO"),
        (replace(valid, source_skill=PAOXIAO), "W1_PROVENANCE"),
        (replace(valid, virtual=False), "W1_PROVENANCE"),
        (replace(valid, name=FIRE_SLASH), "W2_NORMAL_SLASH_ONLY"),
        (replace(valid, operation=CardOperation.PLAY), "W3_USE_OR_PLAY"),
        (replace(valid, material_count=2), "W4_SINGLE_OWNED_RED_CARD"),
        (replace(valid, material_red=False), "W4_SINGLE_OWNED_RED_CARD"),
        (replace(valid, material_owned=False), "W4_SINGLE_OWNED_RED_CARD"),
        (replace(valid, target_health_after=4), "W5_NORMAL_SLASH_DAMAGE"),
        (replace(valid, material_discarded=False), "W6_MATERIAL_CONSERVATION"),
        (replace(valid, trace_source_skill=PAOXIAO), "W7_COMMIT_TRACE"),
        (replace(valid, trace_virtual=False), "W7_COMMIT_TRACE"),
        (replace(valid, trace_source_card_none=False), "W7_COMMIT_TRACE"),
        (replace(valid, has_wusheng_invocation=True), "W8_NO_SYNTHETIC_USE"),
        (replace(valid, invariants_clean=False), "W9_INVARIANTS"),
    ]
    for mutated, code in cases:
        assert code in _wusheng_violations(mutated)


@dataclass(frozen=True, slots=True)
class PaoxiaoObservation:
    successful_slash_uses: int
    victim_health_after: int
    wine_limit: int | None
    control_second_use_rejected: bool
    revocation_blocks_next_use: bool
    invariants_clean: bool


def _paoxiao_violations(observation: PaoxiaoObservation) -> set[str]:
    violations: set[str] = set()
    if observation.successful_slash_uses < 3:
        violations.add("P1_NO_SLASH_USAGE_CAP")
    if observation.victim_health_after != 1:
        violations.add("P2_SLASH_DAMAGE")
    if observation.wine_limit != 1:
        violations.add("P3_ONLY_SLASH_LIMIT")
    if not observation.control_second_use_rejected:
        violations.add("P4_BASELINE_LIMIT_CONTROL")
    if not observation.revocation_blocks_next_use:
        violations.add("P5_GRANT_BOUND")
    if not observation.invariants_clean:
        violations.add("P6_INVARIANTS")
    return violations


def test_paoxiao_full_duty_usage_limit_matches_independent_source_oracle() -> None:
    runtime, _recorder, ids = _runtime(
        {1: (SLASH, FIRE_SLASH, THUNDER_SLASH, SLASH, WINE), 2: ()},
        book=_book(ZhangFei),
    )
    state = runtime.state
    _grant(state, P1, PAOXIAO)
    enter_play(runtime, 1, 12)
    rules = BasicCardRules(runtime)
    normal, fire, thunder, after_loss, _wine = ids[1]
    for card in (normal, fire, thunder):
        outcome = drive(runtime, rules.use_slash(P1, card, P2))
        assert outcome.status is BasicUseStatus.DAMAGED
    wine_limit = rules.context.queries.use_limit(P1, WINE)
    instance = next(grant.instance for grant in state.players[P1].skills if grant.skill == PAOXIAO)
    runtime.revoke_skill(P1, instance, reason="test: lose 咆哮")
    with pytest.raises(BasicRuleViolation, match="already used a Slash in this play phase"):
        drive(runtime, rules.use_slash(P1, after_loss, P2))

    control, _control_recorder, control_ids = _runtime(
        {1: (SLASH, SLASH), 2: ()},
        book=_book(ZhangFei),
    )
    enter_play(control, 1, 13)
    control_rules = BasicCardRules(control)
    first = drive(control, control_rules.use_slash(P1, control_ids[1][0], P2))
    assert first.status is BasicUseStatus.DAMAGED
    with pytest.raises(BasicRuleViolation, match="already used a Slash in this play phase"):
        drive(control, control_rules.use_slash(P1, control_ids[1][1], P2))

    observation = PaoxiaoObservation(
        successful_slash_uses=3,
        victim_health_after=state.players[P2].health,
        wine_limit=wine_limit,
        control_second_use_rejected=True,
        revocation_blocks_next_use=True,
        invariants_clean=state.invariant_violations() == [],
    )
    assert _paoxiao_violations(observation) == set()


def test_paoxiao_oracle_rejects_counterfactual_mutations() -> None:
    valid = PaoxiaoObservation(
        successful_slash_uses=3,
        victim_health_after=1,
        wine_limit=1,
        control_second_use_rejected=True,
        revocation_blocks_next_use=True,
        invariants_clean=True,
    )
    assert _paoxiao_violations(valid) == set()
    cases = [
        (replace(valid, successful_slash_uses=1), "P1_NO_SLASH_USAGE_CAP"),
        (replace(valid, victim_health_after=4), "P2_SLASH_DAMAGE"),
        (replace(valid, wine_limit=None), "P3_ONLY_SLASH_LIMIT"),
        (replace(valid, control_second_use_rejected=False), "P4_BASELINE_LIMIT_CONTROL"),
        (replace(valid, revocation_blocks_next_use=False), "P5_GRANT_BOUND"),
        (replace(valid, invariants_clean=False), "P6_INVARIANTS"),
    ]
    for mutated, code in cases:
        assert code in _paoxiao_violations(mutated)


def _decline_optional(
    _observation: Observation,
    _request: DecisionRequest,
    choice: ChoiceView,
) -> Selection:
    if choice.kind == "optional":
        return Selection("none")
    return first_option(choice)


@dataclass(frozen=True, slots=True)
class LongdanObservation:
    scenario: str
    source_skill: SkillId | None
    source_instance: int | None
    virtual: bool
    material_name: str
    logical_name: str
    operation: CardOperation
    material_count: int
    material_owned_before: bool
    material_consumed: bool
    affected_health_after: int
    trace_source_skill: SkillId | None
    trace_virtual: bool
    trace_source_card_none: bool
    trace_operation: str | None
    has_longdan_invocation: bool
    invariants_clean: bool


_EXPECTED_LONGDAN_SCENARIOS = {
    "proactive_evade_as_normal_slash": ("闪", "杀", CardOperation.USE, 3),
    "forced_off_turn_evade_as_normal_slash": ("闪", "杀", CardOperation.USE, 3),
    "duel_evade_as_slash_play": ("闪", "杀", CardOperation.PLAY, 3),
    "respond_normal_slash_as_evade": ("杀", "闪", CardOperation.PLAY, 4),
    "respond_fire_slash_as_evade": ("火杀", "闪", CardOperation.PLAY, 4),
    "respond_thunder_slash_as_evade": ("雷杀", "闪", CardOperation.PLAY, 4),
}


def _longdan_violations(observation: LongdanObservation) -> set[str]:
    violations: set[str] = set()
    expected = _EXPECTED_LONGDAN_SCENARIOS.get(observation.scenario)
    if expected is None:
        violations.add("L0_SCENARIO")
    if (
        observation.source_skill is not LONGDAN
        or observation.source_instance != 1
        or not observation.virtual
    ):
        violations.add("L1_PROVENANCE")
    if expected is not None:
        material_name, logical_name, operation, health_after = expected
        if (
            observation.material_name != material_name
            or observation.logical_name != logical_name
            or observation.operation is not operation
        ):
            violations.add("L2_SOURCE_FACE_OR_OPERATION")
        if observation.affected_health_after != health_after:
            violations.add("L4_EFFECT_HEALTH")
    if (
        observation.material_count != 1
        or not observation.material_owned_before
        or not observation.material_consumed
    ):
        violations.add("L3_SINGLE_OWNED_MATERIAL")
    expected_operation = None if expected is None else expected[2].value
    if (
        observation.trace_source_skill is not LONGDAN
        or not observation.trace_virtual
        or not observation.trace_source_card_none
        or observation.trace_operation != expected_operation
    ):
        violations.add("L5_COMMIT_TRACE")
    if observation.has_longdan_invocation:
        violations.add("L6_NO_SYNTHETIC_USE")
    if not observation.invariants_clean:
        violations.add("L7_INVARIANTS")
    return violations


def _longdan_observation(
    *,
    scenario: str,
    logical: LogicalCard,
    material_owned_before: bool,
    affected_health_after: int,
    recorder: MemoryRecorder,
    state: GameState,
) -> LongdanObservation:
    events = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord)
        and record.timing == "card_committed"
        and record.source_skill == LONGDAN
    ]
    event = events[0] if len(events) == 1 else None
    material = logical.materials[0]
    return LongdanObservation(
        scenario=scenario,
        source_skill=logical.source_skill,
        source_instance=logical.source_instance,
        virtual=logical.virtual,
        material_name=state.cards[material].name,
        logical_name=logical.name,
        operation=logical.operation,
        material_count=len(logical.materials),
        material_owned_before=material_owned_before,
        material_consumed=material in state.cards_in(DISCARD),
        affected_health_after=affected_health_after,
        trace_source_skill=None if event is None else event.source_skill,
        trace_virtual=False if event is None else bool(event.payload.get("virtual")),
        trace_source_card_none=event is not None and event.source_card is None,
        trace_operation=None if event is None else event.payload.get("operation"),
        has_longdan_invocation=any(
            isinstance(record, InvocationRecord) and record.skill == LONGDAN
            for record in recorder.records
        ),
        invariants_clean=state.invariant_violations() == [],
    )


def _longdan_production_observations() -> list[LongdanObservation]:
    observations: list[LongdanObservation] = []
    book = _book(ZhaoYun)

    runtime, recorder, ids = _runtime(
        {1: (EVADE,), 2: ()},
        book=book,
    )
    state = runtime.state
    _grant(state, P1, LONGDAN)
    material = ids[1][0]
    enter_play(runtime, 1, 20)
    rules = BasicCardRules(runtime)
    offers = [
        action
        for action in generate_play_actions(rules, P1).iter_actions()
        if isinstance(action, UseCardRequest)
        and action.source_skill == LONGDAN
        and action.name == SLASH
    ]
    assert len(offers) == 1 and offers[0].materials == (material,)
    owned_before = material in state.hand(P1)
    assert owned_before
    assert not [
        record for record in recorder.records if isinstance(record, (EventRecord, InvocationRecord))
    ]
    execution = drive(runtime, use_card(rules, offers[0]))
    assert execution.outcome.status is BasicUseStatus.DAMAGED
    observations.append(
        _longdan_observation(
            scenario="proactive_evade_as_normal_slash",
            logical=execution.committed.logical,
            material_owned_before=owned_before,
            affected_health_after=state.players[P2].health,
            recorder=recorder,
            state=state,
        )
    )

    runtime, recorder, ids = _runtime(
        {1: (BORROW_SWORD,), 2: (EVADE,), 3: ()},
        seats=(1, 2, 3),
        book=book,
    )
    state = runtime.state
    _grant(state, P2, LONGDAN)
    _move_equipment(runtime, P2, "青釭剑")
    material = ids[2][0]
    owned_before = material in state.hand(P2)
    enter_play(runtime, 1, 21)
    forced = drive(
        runtime,
        TrickCardRules(runtime).use_borrow_sword(P1, ids[1][0], P2, P3),
    )
    assert forced.slash is not None
    observations.append(
        _longdan_observation(
            scenario="forced_off_turn_evade_as_normal_slash",
            logical=forced.slash.committed.logical,
            material_owned_before=owned_before,
            affected_health_after=state.players[P3].health,
            recorder=recorder,
            state=state,
        )
    )

    runtime, recorder, ids = _runtime(
        {1: (DUEL,), 2: (EVADE,)},
        book=book,
    )
    state = runtime.state
    _grant(state, P2, LONGDAN)
    material = ids[2][0]
    owned_before = material in state.hand(P2)
    enter_play(runtime, 1, 22)
    duel = drive(runtime, TrickCardRules(runtime).use_duel(P1, ids[1][0], P2))
    assert duel.status is TrickUseStatus.DAMAGED and len(duel.duel_slashes) == 1
    observations.append(
        _longdan_observation(
            scenario="duel_evade_as_slash_play",
            logical=duel.duel_slashes[0].use.logical,
            material_owned_before=owned_before,
            affected_health_after=state.players[P1].health,
            recorder=recorder,
            state=state,
        )
    )

    for turn, scenario, face in (
        (23, "respond_normal_slash_as_evade", SLASH),
        (24, "respond_fire_slash_as_evade", FIRE_SLASH),
        (25, "respond_thunder_slash_as_evade", THUNDER_SLASH),
    ):
        runtime, recorder, ids = _runtime(
            {1: (SLASH,), 2: (face,)},
            book=book,
        )
        state = runtime.state
        _grant(state, P2, LONGDAN)
        material = ids[2][0]
        owned_before = material in state.hand(P2)
        enter_play(runtime, 1, turn)
        outcome = drive(runtime, BasicCardRules(runtime).use_slash(P1, ids[1][0], P2))
        assert outcome.status is BasicUseStatus.EVADED and outcome.response is not None
        observations.append(
            _longdan_observation(
                scenario=scenario,
                logical=outcome.response.logical,
                material_owned_before=owned_before,
                affected_health_after=state.players[P2].health,
                recorder=recorder,
                state=state,
            )
        )
    return observations


def test_longdan_full_duty_production_conversions_match_source_oracle() -> None:
    observations = _longdan_production_observations()

    assert len(observations) == 6
    assert all(_longdan_violations(observation) == set() for observation in observations)


def test_longdan_scope_negatives_decline_and_revocation_stay_closed() -> None:
    book = _book(ZhaoYun)
    runtime, recorder, ids = _runtime(
        {1: (EVADE,), 2: ()},
        book=book,
    )
    state = runtime.state
    _grant(state, P1, LONGDAN)
    material = ids[1][0]
    assert book.virtual_cards(state, P1, "play") == ()
    enter_play(runtime, 1, 26)
    offers = book.virtual_cards(state, P1, "play")
    assert [
        (offer.name, offer.materials, offer.source_skill, offer.source_instance) for offer in offers
    ] == [(SLASH, (material,), LONGDAN, 1)]
    assert state.hand(P1) == (material,)
    assert not [
        record for record in recorder.records if isinstance(record, (EventRecord, InvocationRecord))
    ]
    wrong_face = CardRequest(
        player=P1,
        names=frozenset({FIRE_SLASH}),
        operation=CardOperation.USE,
        prompt="是否使用一张【火杀】？",
        options_prompt="请选择要使用的【火杀】",
        label_prefix="使用",
        reason="test.longdan-fire-face",
        purpose=ResponsePurpose.SLASH_USE,
    )
    assert drive(runtime, request_card(RuleContext.wrap(runtime), wrong_face)) is None
    assert state.hand(P1) == (material,)

    peach_runtime, _peach_recorder, _peach_ids = _runtime(
        {1: (PEACH,), 2: ()},
        book=book,
    )
    _grant(peach_runtime.state, P1, LONGDAN)
    enter_play(peach_runtime, 1, 27)
    assert book.virtual_cards(peach_runtime.state, P1, "play") == ()

    declined_runtime, declined_recorder, declined_ids = _runtime(
        {1: (SLASH,), 2: ()},
        book=book,
        policy=ScriptedPolicy(_decline_optional),
    )
    _grant(declined_runtime.state, P1, LONGDAN)
    enter_play(declined_runtime, 1, 28)
    response_request = CardRequest(
        player=P1,
        names=frozenset({EVADE}),
        operation=CardOperation.PLAY,
        prompt="是否打出一张【闪】？",
        options_prompt="请选择要打出的【闪】",
        label_prefix="打出",
        reason="test.longdan-decline",
        purpose=ResponsePurpose.OTHER,
    )
    assert (
        drive(
            declined_runtime,
            request_card(RuleContext.wrap(declined_runtime), response_request),
        )
        is None
    )
    assert declined_runtime.state.hand(P1) == (declined_ids[1][0],)
    assert not [
        record
        for record in declined_recorder.records
        if isinstance(record, (EventRecord, InvocationRecord))
    ]

    revoked_runtime, revoked_recorder, revoked_ids = _runtime(
        {1: (DUEL,), 2: (EVADE,)},
        book=book,
    )
    revoked_state = revoked_runtime.state
    instance = _grant(revoked_state, P2, LONGDAN)
    revoked_runtime.revoke_skill(P2, instance, reason="test: lose 龙胆")
    enter_play(revoked_runtime, 1, 29)
    revoked = drive(
        revoked_runtime,
        TrickCardRules(revoked_runtime).use_duel(P1, revoked_ids[1][0], P2),
    )
    assert revoked.status is TrickUseStatus.DAMAGED and revoked.duel_slashes == ()
    assert revoked_state.hand(P2) == (revoked_ids[2][0],)
    assert not [
        record
        for record in revoked_recorder.records
        if isinstance(record, EventRecord) and record.source_skill == LONGDAN
    ]


def test_longdan_oracle_rejects_counterfactual_mutations() -> None:
    valid = LongdanObservation(
        scenario="forced_off_turn_evade_as_normal_slash",
        source_skill=LONGDAN,
        source_instance=1,
        virtual=True,
        material_name="闪",
        logical_name=SLASH,
        operation=CardOperation.USE,
        material_count=1,
        material_owned_before=True,
        material_consumed=True,
        affected_health_after=3,
        trace_source_skill=LONGDAN,
        trace_virtual=True,
        trace_source_card_none=True,
        trace_operation="use",
        has_longdan_invocation=False,
        invariants_clean=True,
    )
    assert _longdan_violations(valid) == set()
    cases = [
        (replace(valid, scenario="unknown"), "L0_SCENARIO"),
        (replace(valid, source_skill=WUSHENG), "L1_PROVENANCE"),
        (replace(valid, virtual=False), "L1_PROVENANCE"),
        (replace(valid, logical_name=FIRE_SLASH), "L2_SOURCE_FACE_OR_OPERATION"),
        (replace(valid, operation=CardOperation.PLAY), "L2_SOURCE_FACE_OR_OPERATION"),
        (replace(valid, material_count=2), "L3_SINGLE_OWNED_MATERIAL"),
        (replace(valid, material_consumed=False), "L3_SINGLE_OWNED_MATERIAL"),
        (replace(valid, affected_health_after=4), "L4_EFFECT_HEALTH"),
        (replace(valid, trace_source_skill=WUSHENG), "L5_COMMIT_TRACE"),
        (replace(valid, trace_virtual=False), "L5_COMMIT_TRACE"),
        (replace(valid, trace_source_card_none=False), "L5_COMMIT_TRACE"),
        (replace(valid, trace_operation="play"), "L5_COMMIT_TRACE"),
        (replace(valid, has_longdan_invocation=True), "L6_NO_SYNTHETIC_USE"),
        (replace(valid, invariants_clean=False), "L7_INVARIANTS"),
    ]
    for mutated, code in cases:
        assert code in _longdan_violations(mutated)


JIJIU_RED_CARD = "无中生有"


@dataclass(frozen=True, slots=True)
class JijiuObservation:
    scenario: str
    rescuer: PlayerId
    victim: PlayerId
    source_skill: SkillId | None
    source_instance: int | None
    virtual: bool
    material_name: str
    material_red: bool
    material_owned_before: bool
    material_consumed: bool
    rescued: bool
    victim_alive: bool
    victim_health_after: int
    trace_source_skill: SkillId | None
    trace_virtual: bool
    trace_source_card_none: bool
    trace_operation: str | None
    has_jijiu_invocation: bool
    invariants_clean: bool


_EXPECTED_JIJIU_SCENARIOS = {
    "self_rescue_with_red_hand": (P1, P1, JIJIU_RED_CARD, 1),
    "rescue_other_with_red_equipment": (P1, P3, "赤兔", 1),
}


def _jijiu_violations(observation: JijiuObservation) -> set[str]:
    violations: set[str] = set()
    expected = _EXPECTED_JIJIU_SCENARIOS.get(observation.scenario)
    if expected is None:
        violations.add("J0_SCENARIO")
    if (
        observation.source_skill is not JIJIU
        or observation.source_instance != 1
        or not observation.virtual
    ):
        violations.add("J1_PROVENANCE")
    if expected is not None:
        rescuer, victim, material_name, health_after = expected
        if observation.rescuer != rescuer or observation.victim != victim:
            violations.add("J2_RESCUER_OR_VICTIM")
        if observation.material_name != material_name or not observation.material_red:
            violations.add("J3_RED_MATERIAL")
        if observation.victim_health_after != health_after:
            violations.add("J4_RECOVERY")
    if (
        not observation.material_owned_before
        or not observation.material_consumed
        or not observation.rescued
        or not observation.victim_alive
    ):
        violations.add("J5_OUTCOME_OR_CONSERVATION")
    if (
        observation.trace_source_skill is not JIJIU
        or not observation.trace_virtual
        or not observation.trace_source_card_none
        or observation.trace_operation != CardOperation.USE.value
    ):
        violations.add("J6_COMMIT_TRACE")
    if observation.has_jijiu_invocation:
        violations.add("J7_NO_SYNTHETIC_USE")
    if not observation.invariants_clean:
        violations.add("J8_INVARIANTS")
    return violations


def _jijiu_observation(
    *,
    scenario: str,
    rescue: Any,
    victim: PlayerId,
    material: CardId,
    material_red: bool,
    material_owned_before: bool,
    recorder: MemoryRecorder,
    state: GameState,
) -> JijiuObservation:
    events = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord)
        and record.timing == "card_committed"
        and record.source_skill == JIJIU
    ]
    event = events[0] if len(events) == 1 else None
    logical = rescue.use.logical
    return JijiuObservation(
        scenario=scenario,
        rescuer=rescue.rescuer,
        victim=victim,
        source_skill=logical.source_skill,
        source_instance=logical.source_instance,
        virtual=logical.virtual,
        material_name=state.cards[material].name,
        material_red=material_red,
        material_owned_before=material_owned_before,
        material_consumed=material in state.cards_in(DISCARD),
        rescued=True,
        victim_alive=state.players[victim].alive,
        victim_health_after=state.players[victim].health,
        trace_source_skill=None if event is None else event.source_skill,
        trace_virtual=False if event is None else bool(event.payload.get("virtual")),
        trace_source_card_none=event is not None and event.source_card is None,
        trace_operation=None if event is None else event.payload.get("operation"),
        has_jijiu_invocation=any(
            isinstance(record, InvocationRecord) and record.skill == JIJIU
            for record in recorder.records
        ),
        invariants_clean=state.invariant_violations() == [],
    )


def _jijiu_production_observations() -> list[JijiuObservation]:
    observations: list[JijiuObservation] = []
    book = _book(HuaTuo)

    runtime, recorder, ids = _runtime(
        {1: (JIJIU_RED_CARD,), 2: (SLASH,)},
        book=book,
    )
    state = runtime.state
    _grant(state, P1, JIJIU)
    material = ids[1][0]
    material_red, owned_before = _material_observation(state, P1, material)
    state.players[P1].health = 1
    enter_play(runtime, 2, 50)
    self_hit = drive(runtime, BasicCardRules(runtime).use_slash(P2, ids[2][0], P1))
    assert self_hit.status is BasicUseStatus.DAMAGED and self_hit.damage is not None
    self_dying = self_hit.damage.dying
    assert self_dying is not None and self_dying.rescued and len(self_dying.rescues) == 1
    observations.append(
        _jijiu_observation(
            scenario="self_rescue_with_red_hand",
            rescue=self_dying.rescues[0],
            victim=self_dying.target,
            material=material,
            material_red=material_red,
            material_owned_before=owned_before,
            recorder=recorder,
            state=state,
        )
    )

    runtime, recorder, ids = _runtime(
        {1: (), 2: (SLASH,), 3: ()},
        seats=(1, 2, 3),
        book=book,
    )
    state = runtime.state
    _grant(state, P1, JIJIU)
    material = _move_equipment(runtime, P1, "赤兔")
    material_red, owned_before = _material_observation(state, P1, material)
    state.players[P3].health = 1
    enter_play(runtime, 2, 51)
    other_hit = drive(runtime, BasicCardRules(runtime).use_slash(P2, ids[2][0], P3))
    assert other_hit.status is BasicUseStatus.DAMAGED and other_hit.damage is not None
    other_dying = other_hit.damage.dying
    assert other_dying is not None and other_dying.rescued and len(other_dying.rescues) == 1
    observations.append(
        _jijiu_observation(
            scenario="rescue_other_with_red_equipment",
            rescue=other_dying.rescues[0],
            victim=other_dying.target,
            material=material,
            material_red=material_red,
            material_owned_before=owned_before,
            recorder=recorder,
            state=state,
        )
    )
    return observations


def test_jijiu_full_duty_dying_rescues_match_source_oracle() -> None:
    observations = _jijiu_production_observations()

    assert len(observations) == 2
    assert all(_jijiu_violations(observation) == set() for observation in observations)


def test_jijiu_scope_negatives_decline_and_revocation_stay_closed() -> None:
    book = _book(HuaTuo)
    owned_turn, owned_recorder, owned_ids = _runtime(
        {1: (JIJIU_RED_CARD,), 2: ()},
        book=book,
    )
    owned_state = owned_turn.state
    _grant(owned_state, P1, JIJIU)
    enter_play(owned_turn, 1, 52)
    assert book.virtual_cards(owned_state, P1, "play") == ()
    owned_request = CardRequest(
        player=P1,
        names=frozenset({PEACH}),
        operation=CardOperation.USE,
        prompt="是否使用一张【桃】？",
        options_prompt="请选择要使用的【桃】",
        label_prefix="使用",
        reason="test.jijiu-own-turn",
        purpose=ResponsePurpose.OTHER,
    )
    assert drive(owned_turn, request_card(RuleContext.wrap(owned_turn), owned_request)) is None
    assert owned_state.hand(P1) == (owned_ids[1][0],)
    assert not [
        record
        for record in owned_recorder.records
        if isinstance(record, (EventRecord, InvocationRecord))
    ]

    invalid, _invalid_recorder, invalid_ids = _runtime(
        {1: ("铁索连环", PEACH, JIJIU_RED_CARD), 2: ()},
        book=book,
    )
    invalid_state = invalid.state
    _grant(invalid_state, P1, JIJIU)
    enter_play(invalid, 2, 53)
    black_or_physical, physical_peach, red_card = invalid_ids[1]
    offered = book.virtual_cards(invalid_state, P1, "play")
    assert [
        (offer.name, offer.materials, offer.use, offer.source_skill, offer.source_instance)
        for offer in offered
    ] == [(PEACH, (red_card,), "play", JIJIU, 1)]
    assert black_or_physical in invalid_state.hand(P1)
    assert physical_peach != red_card
    assert book.virtual_cards(invalid_state, P1, "respond") == ()
    wrong_card = CardRequest(
        player=P1,
        names=frozenset({SLASH}),
        operation=CardOperation.USE,
        prompt="是否使用一张【杀】？",
        options_prompt="请选择要使用的【杀】",
        label_prefix="使用",
        reason="test.jijiu-wrong-card",
        purpose=ResponsePurpose.OTHER,
    )
    assert drive(invalid, request_card(RuleContext.wrap(invalid), wrong_card)) is None
    assert invalid_state.hand(P1) == invalid_ids[1]

    declined, declined_recorder, declined_ids = _runtime(
        {1: (JIJIU_RED_CARD,), 2: ()},
        book=book,
        policy=ScriptedPolicy(_decline_optional),
    )
    _grant(declined.state, P1, JIJIU)
    enter_play(declined, 2, 54)
    decline_request = CardRequest(
        player=P1,
        names=frozenset({PEACH}),
        operation=CardOperation.USE,
        prompt="是否使用一张【桃】？",
        options_prompt="请选择要使用的【桃】",
        label_prefix="使用",
        reason="test.jijiu-decline",
        purpose=ResponsePurpose.OTHER,
    )
    assert drive(declined, request_card(RuleContext.wrap(declined), decline_request)) is None
    assert declined.state.hand(P1) == (declined_ids[1][0],)
    assert not [
        record
        for record in declined_recorder.records
        if isinstance(record, (EventRecord, InvocationRecord))
    ]

    revoked, revoked_recorder, revoked_ids = _runtime(
        {1: (JIJIU_RED_CARD,), 2: ()},
        book=book,
    )
    instance = _grant(revoked.state, P1, JIJIU)
    revoked.revoke_skill(P1, instance, reason="test: lose 急救")
    enter_play(revoked, 2, 55)
    assert book.virtual_cards(revoked.state, P1, "play") == ()
    assert drive(revoked, request_card(RuleContext.wrap(revoked), decline_request)) is None
    assert revoked.state.hand(P1) == (revoked_ids[1][0],)
    assert not [
        record
        for record in revoked_recorder.records
        if isinstance(record, EventRecord) and record.source_skill == JIJIU
    ]


def test_jijiu_oracle_rejects_counterfactual_mutations() -> None:
    valid = JijiuObservation(
        scenario="rescue_other_with_red_equipment",
        rescuer=P1,
        victim=P3,
        source_skill=JIJIU,
        source_instance=1,
        virtual=True,
        material_name="赤兔",
        material_red=True,
        material_owned_before=True,
        material_consumed=True,
        rescued=True,
        victim_alive=True,
        victim_health_after=1,
        trace_source_skill=JIJIU,
        trace_virtual=True,
        trace_source_card_none=True,
        trace_operation="use",
        has_jijiu_invocation=False,
        invariants_clean=True,
    )
    assert _jijiu_violations(valid) == set()
    cases = [
        (replace(valid, scenario="unknown"), "J0_SCENARIO"),
        (replace(valid, source_skill=QINGNANG), "J1_PROVENANCE"),
        (replace(valid, virtual=False), "J1_PROVENANCE"),
        (replace(valid, rescuer=P2), "J2_RESCUER_OR_VICTIM"),
        (replace(valid, material_name="青釭剑"), "J3_RED_MATERIAL"),
        (replace(valid, material_red=False), "J3_RED_MATERIAL"),
        (replace(valid, victim_health_after=2), "J4_RECOVERY"),
        (replace(valid, material_consumed=False), "J5_OUTCOME_OR_CONSERVATION"),
        (replace(valid, rescued=False), "J5_OUTCOME_OR_CONSERVATION"),
        (replace(valid, trace_source_skill=QINGNANG), "J6_COMMIT_TRACE"),
        (replace(valid, trace_virtual=False), "J6_COMMIT_TRACE"),
        (replace(valid, trace_source_card_none=False), "J6_COMMIT_TRACE"),
        (replace(valid, trace_operation="play"), "J6_COMMIT_TRACE"),
        (replace(valid, has_jijiu_invocation=True), "J7_NO_SYNTHETIC_USE"),
        (replace(valid, invariants_clean=False), "J8_INVARIANTS"),
    ]
    for mutated, code in cases:
        assert code in _jijiu_violations(mutated)


@dataclass(frozen=True, slots=True)
class QingnangObservation:
    scenario: str
    offer_available: bool
    offer_read_only: bool
    invocation_statuses: tuple[str, ...]
    cost_decision_unattributed: bool
    target_decision_attributed: bool
    attributed_state_records: int
    source_skill_on_heal: SkillId | None
    discarded_expected_material: bool
    hand_delta: int
    healed_target: PlayerId | None
    target_health_delta: int
    other_wounded_health_delta: int
    recovered_amount: int | None
    phase_counter_after_use: int
    same_phase_suppressed: bool
    repeated_play_phase_resets: bool
    invariants_clean: bool


def _qingnang_violations(observation: QingnangObservation) -> set[str]:
    violations: set[str] = set()
    if observation.scenario != "discard_then_choose_one_wounded_target":
        violations.add("Q0_SCENARIO")
    if not observation.offer_available or not observation.offer_read_only:
        violations.add("Q1_OFFER_NOT_PURE")
    if observation.invocation_statuses != ("committed", "started", "completed"):
        violations.add("Q2_INVOCATION")
    if not observation.cost_decision_unattributed or not observation.target_decision_attributed:
        violations.add("Q3_DECISION_ATTRIBUTION")
    if observation.attributed_state_records < 2:
        violations.add("Q4_EFFECT_ATTRIBUTION")
    if observation.source_skill_on_heal is not QINGNANG:
        violations.add("Q5_SOURCE_SKILL")
    if not observation.discarded_expected_material or observation.hand_delta != -1:
        violations.add("Q6_DISCARD_COST")
    if (
        observation.healed_target != P2
        or observation.target_health_delta != 1
        or observation.other_wounded_health_delta != 0
        or observation.recovered_amount != 1
    ):
        violations.add("Q7_RECOVERY_TARGET_AND_AMOUNT")
    if observation.phase_counter_after_use != 1 or not observation.same_phase_suppressed:
        violations.add("Q8_PHASE_LIMIT")
    if not observation.repeated_play_phase_resets:
        violations.add("Q9_REPEATED_PLAY_PHASE_RESET")
    if not observation.invariants_clean:
        violations.add("Q10_INVARIANTS")
    return violations


def _qingnang_offers(rules: BasicCardRules, player: PlayerId) -> list[UseActive]:
    return [
        action
        for action in generate_play_actions(rules, player).iter_actions()
        if isinstance(action, UseActive) and action.skill == QINGNANG
    ]


def test_qingnang_full_duty_phase_scope_cost_and_recovery_match_source_oracle() -> None:
    decisions_seen: list[tuple[str, Any]] = []

    def choose(observation: Observation, request: DecisionRequest, choice: ChoiceView) -> Selection:
        if request.context.reason == f"{QINGNANG}/discard":
            decisions_seen.append(("discard", request.context.invocation_id))
            assert choice.kind == "subset" and len(choice.options) == 2
            return Selection("list", items=(pick(choice.options[1].handle),))
        if request.context.reason == f"{QINGNANG}/choose_one":
            decisions_seen.append(("choose_one", request.context.invocation_id))
            assert len(choice.options) == 2
            return pick(choice.options[1].handle)
        return _accept_first(observation, request, choice)

    runtime, recorder, ids = _runtime(
        {1: (SLASH, PEACH), 2: ()},
        book=_book(HuaTuo),
        policy=ScriptedPolicy(choose),
    )
    state = runtime.state
    _grant(state, P1, QINGNANG)
    kept_material, discard_material = ids[1]
    state.players[P1].health = 3
    state.players[P2].health = 2
    enter_play(runtime, P1, 60)
    rules = BasicCardRules(runtime)
    hand_before = state.hand(P1)
    [offer] = _qingnang_offers(rules, P1)
    assert offer.skill == QINGNANG and offer.instance == 1
    invocations_before = [
        record for record in recorder.records if isinstance(record, InvocationRecord)
    ]
    offer_read_only = state.hand(P1) == hand_before and not invocations_before

    drive(runtime, execute_play_action(rules, P1, offer))

    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == QINGNANG
    ]
    statuses = tuple(record.status for record in invocations)
    invocation_id = invocations[0].invocation_id if invocations else None
    decisions = [
        record
        for record in recorder.records
        if isinstance(record, DecisionRecord) and record.source_skill == QINGNANG
    ]
    discard_decisions = [record for record in decisions if record.context.endswith("/discard")]
    target_decisions = [record for record in decisions if record.context.endswith("/choose_one")]
    cost_decision_unattributed = (
        len(discard_decisions) == 1 and discard_decisions[0].invocation_id is None
    )
    target_decision_attributed = (
        len(target_decisions) == 1
        and invocation_id is not None
        and target_decisions[0].invocation_id == invocation_id
    )
    attributed_states = [
        record
        for record in recorder.records
        if isinstance(record, StateRecord)
        and invocation_id is not None
        and record.invocation_id == invocation_id
    ]
    healed = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord)
        and record.timing == "healed"
        and record.source_skill == QINGNANG
    ]
    heal_event = healed[0] if len(healed) == 1 else None
    phase_counter = runtime.counter(P1, offer.instance, ONCE_PER_PHASE_COUNTER)
    same_phase_suppressed = _qingnang_offers(rules, P1) == []
    runtime.set_phase_context(1, P1, "end")
    runtime.set_phase_context(1, P1, "play")
    repeated_reset = (
        runtime.counter(P1, offer.instance, ONCE_PER_PHASE_COUNTER) == 0
        and len(_qingnang_offers(rules, P1)) == 1
    )

    observation = QingnangObservation(
        scenario="discard_then_choose_one_wounded_target",
        offer_available=True,
        offer_read_only=offer_read_only,
        invocation_statuses=statuses,
        cost_decision_unattributed=cost_decision_unattributed,
        target_decision_attributed=target_decision_attributed,
        attributed_state_records=len(attributed_states),
        source_skill_on_heal=None if heal_event is None else heal_event.source_skill,
        discarded_expected_material=(
            discard_material in state.cards_in(DISCARD) and state.hand(P1) == (kept_material,)
        ),
        hand_delta=len(state.hand(P1)) - len(hand_before),
        healed_target=(
            None if heal_event is None or not heal_event.targets else heal_event.targets[0]
        ),
        target_health_delta=state.players[P2].health - 2,
        other_wounded_health_delta=state.players[P1].health - 3,
        recovered_amount=(None if heal_event is None else heal_event.payload.get("recovered")),
        phase_counter_after_use=phase_counter,
        same_phase_suppressed=same_phase_suppressed,
        repeated_play_phase_resets=repeated_reset,
        invariants_clean=state.invariant_violations() == [],
    )
    assert [kind for kind, _ in decisions_seen] == ["discard", "choose_one"]
    assert _qingnang_violations(observation) == set()


def test_qingnang_availability_negatives_and_precommit_revalidation_stay_closed() -> None:
    def fresh(
        hands: dict[int, tuple[str, ...]],
    ) -> tuple[GameRuntime, BasicCardRules, MemoryRecorder, dict[int, tuple[CardId, ...]]]:
        book = _book(HuaTuo)
        runtime, recorder, ids = _runtime(hands, book=book, policy=ScriptedPolicy(_accept_first))
        _grant(runtime.state, P1, QINGNANG)
        return runtime, BasicCardRules(runtime), recorder, ids

    healthy, healthy_rules, _healthy_recorder, _ = fresh({1: (SLASH,), 2: ()})
    enter_play(healthy, P1, 61)
    assert _qingnang_offers(healthy_rules, P1) == []

    no_hand, no_hand_rules, _no_hand_recorder, _ = fresh({1: (), 2: ()})
    no_hand.state.players[P2].health = 2
    enter_play(no_hand, P1, 62)
    assert _qingnang_offers(no_hand_rules, P1) == []

    dead_target, dead_rules, _dead_recorder, _ = fresh({1: (SLASH,), 2: ()})
    dead_target.state.players[P2].health = 2
    dead_target.state.players[P2].alive = False
    enter_play(dead_target, P1, 63)
    assert _qingnang_offers(dead_rules, P1) == []

    dying_context, _dying_rules, _dying_recorder, _ = fresh({1: (SLASH,), 2: ()})
    dying_context.state.players[P1].health = 0
    enter_play(dying_context, P1, 64)
    assert _book(HuaTuo).active_requests(dying_context, dying_context.state, P1) == ()

    invalidated, rules, recorder, ids = fresh({1: (SLASH,), 2: ()})
    invalidated.state.players[P2].health = 2
    enter_play(invalidated, P1, 65)
    [offer] = _qingnang_offers(rules, P1)
    invalidated.state.players[P2].health = 4
    before = invalidated.state.snapshot()
    with pytest.raises(RuleViolation, match="no longer legal"):
        drive(invalidated, execute_play_action(rules, P1, offer))
    assert invalidated.state.snapshot() == before
    assert invalidated.state.hand(P1) == (ids[1][0],)
    assert invalidated.counter(P1, offer.instance, ONCE_PER_PHASE_COUNTER) == 0
    assert not [record for record in recorder.records if isinstance(record, InvocationRecord)]

    revoked, revoked_rules, _revoked_recorder, _ = fresh({1: (SLASH,), 2: ()})
    revoked.state.players[P2].health = 2
    revoked.revoke_skill(P1, 1, reason="test: lose 青囊")
    enter_play(revoked, P1, 66)
    assert _qingnang_offers(revoked_rules, P1) == []


def test_qingnang_oracle_rejects_counterfactual_mutations() -> None:
    valid = QingnangObservation(
        scenario="discard_then_choose_one_wounded_target",
        offer_available=True,
        offer_read_only=True,
        invocation_statuses=("committed", "started", "completed"),
        cost_decision_unattributed=True,
        target_decision_attributed=True,
        attributed_state_records=2,
        source_skill_on_heal=QINGNANG,
        discarded_expected_material=True,
        hand_delta=-1,
        healed_target=P2,
        target_health_delta=1,
        other_wounded_health_delta=0,
        recovered_amount=1,
        phase_counter_after_use=1,
        same_phase_suppressed=True,
        repeated_play_phase_resets=True,
        invariants_clean=True,
    )
    assert _qingnang_violations(valid) == set()
    cases = [
        (replace(valid, scenario="unknown"), "Q0_SCENARIO"),
        (replace(valid, offer_read_only=False), "Q1_OFFER_NOT_PURE"),
        (replace(valid, invocation_statuses=("started", "completed")), "Q2_INVOCATION"),
        (replace(valid, cost_decision_unattributed=False), "Q3_DECISION_ATTRIBUTION"),
        (replace(valid, attributed_state_records=1), "Q4_EFFECT_ATTRIBUTION"),
        (replace(valid, source_skill_on_heal=JIJIU), "Q5_SOURCE_SKILL"),
        (replace(valid, hand_delta=0), "Q6_DISCARD_COST"),
        (replace(valid, healed_target=P1), "Q7_RECOVERY_TARGET_AND_AMOUNT"),
        (replace(valid, target_health_delta=0), "Q7_RECOVERY_TARGET_AND_AMOUNT"),
        (replace(valid, other_wounded_health_delta=1), "Q7_RECOVERY_TARGET_AND_AMOUNT"),
        (replace(valid, recovered_amount=2), "Q7_RECOVERY_TARGET_AND_AMOUNT"),
        (replace(valid, phase_counter_after_use=0), "Q8_PHASE_LIMIT"),
        (replace(valid, same_phase_suppressed=False), "Q8_PHASE_LIMIT"),
        (replace(valid, repeated_play_phase_resets=False), "Q9_REPEATED_PLAY_PHASE_RESET"),
        (replace(valid, invariants_clean=False), "Q10_INVARIANTS"),
    ]
    for mutated, code in cases:
        assert code in _qingnang_violations(mutated)


@dataclass(frozen=True, slots=True)
class KurouObservation:
    scenario: str
    offer_available: bool
    offer_read_only: bool
    invocation_statuses: tuple[str, ...]
    health_after: int
    hand_size_after: int
    top_cards_collected: bool
    drawn_total: int
    loss_states_attributed: bool
    draw_events_attributed: bool
    damage_events: int
    dying_entries: int
    rescue_uses: int
    death_events: int
    alive_after: bool
    invariants_clean: bool


_EXPECTED_KUROU_SCENARIOS = {
    "repeat_twice_in_play_phase": (6, 2, 4, 4, 0, 0, 0, True),
    "rescued_loss_continues_to_draw": (3, 1, 2, 2, 1, 1, 0, True),
    "unrescued_loss_stops_before_draw": (3, 0, 0, 0, 1, 0, 1, False),
}


def _kurou_violations(observation: KurouObservation) -> set[str]:
    violations: set[str] = set()
    expected = _EXPECTED_KUROU_SCENARIOS.get(observation.scenario)
    if expected is None:
        violations.add("K0_SCENARIO")
    if not observation.offer_available or not observation.offer_read_only:
        violations.add("K1_OFFER_NOT_PURE")
    if expected is not None:
        statuses, health, hand_size, drawn, dying, rescues, deaths, alive = expected
        if len(observation.invocation_statuses) != statuses or any(
            status not in {"committed", "started", "completed"}
            for status in observation.invocation_statuses
        ):
            violations.add("K2_INVOCATION")
        if observation.health_after != health or observation.alive_after is not alive:
            violations.add("K3_HEALTH_OR_LIFE")
        if observation.hand_size_after != hand_size or observation.drawn_total != drawn:
            violations.add("K4_DRAW_COUNT")
        if (
            observation.dying_entries != dying
            or observation.rescue_uses != rescues
            or observation.death_events != deaths
        ):
            violations.add("K5_DYING_RESCUE_DEATH_ORDER")
    if not observation.top_cards_collected:
        violations.add("K6_TOP_CARDS_NOT_DRAWN")
    if not observation.loss_states_attributed or not observation.draw_events_attributed:
        violations.add("K7_ATTRIBUTION")
    if observation.damage_events != 0:
        violations.add("K8_LOSS_IS_NOT_DAMAGE")
    if not observation.invariants_clean:
        violations.add("K9_INVARIANTS")
    return violations


def _kurou_observation(
    *,
    scenario: str,
    offer_available: bool,
    offer_read_only: bool,
    top_cards: tuple[CardId, ...],
    recorder: MemoryRecorder,
    state: GameState,
) -> KurouObservation:
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == KUROU
    ]
    committed_ids = {record.invocation_id for record in invocations if record.status == "committed"}
    loss_states = [
        record
        for record in recorder.records
        if isinstance(record, StateRecord) and record.reason == "苦肉：失去1点体力"
    ]
    draw_events = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "cards_drawn"
    ]
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    return KurouObservation(
        scenario=scenario,
        offer_available=offer_available,
        offer_read_only=offer_read_only,
        invocation_statuses=tuple(record.status for record in invocations),
        health_after=state.players[P1].health,
        hand_size_after=len(state.hand(P1)),
        top_cards_collected=state.hand(P1) == top_cards,
        drawn_total=sum(
            int(event.payload.get("count", 0))
            for event in draw_events
            if isinstance(event.payload.get("count"), int)
        ),
        loss_states_attributed=(
            len(loss_states) == len(committed_ids)
            and all(record.invocation_id in committed_ids for record in loss_states)
        ),
        draw_events_attributed=all(
            event.source_skill == KUROU and event.invocation_id in committed_ids
            for event in draw_events
        ),
        damage_events=sum(1 for event in events if event.timing.startswith("damage.")),
        dying_entries=sum(1 for event in events if event.timing == "dying.enter"),
        rescue_uses=sum(
            1
            for event in events
            if event.timing == "card_committed"
            and event.payload.get("player") == int(P1)
            and event.payload.get("name") == PEACH
            and event.payload.get("operation") == CardOperation.USE.value
        ),
        death_events=sum(1 for event in events if event.timing == "death"),
        alive_after=state.players[P1].alive,
        invariants_clean=state.invariant_violations() == [],
    )


def _kurou_offer(rules: Any, player: PlayerId) -> UseActive | None:
    offers = [
        action
        for action in generate_play_actions(rules, player).iter_actions()
        if isinstance(action, UseActive) and action.skill == KUROU
    ]
    assert len(offers) <= 1
    return offers[0] if offers else None


def test_kurou_full_duty_repeat_dying_and_death_paths_match_source_oracle() -> None:
    book = _book(HuangGai)
    observations: list[KurouObservation] = []

    runtime, recorder, _ids = _runtime({1: (), 2: ()}, book=book)
    state = runtime.state
    _grant(state, P1, KUROU)
    enter_play(runtime, 1, 70)
    snapshot = state.snapshot()
    rules = BasicCardRules(runtime)
    offer = _kurou_offer(rules, P1)
    assert offer is not None
    top_cards = state.cards_in(ZoneRef(ZoneKind.DECK))[:4]
    offer_read_only = state.snapshot() == snapshot and not [
        record for record in recorder.records if isinstance(record, InvocationRecord)
    ]
    drive(runtime, execute_play_action(rules, P1, offer))
    assert state.players[P1].health == 3 and len(state.hand(P1)) == 2
    drive(runtime, execute_play_action(rules, P1, offer))
    observations.append(
        _kurou_observation(
            scenario="repeat_twice_in_play_phase",
            offer_available=True,
            offer_read_only=offer_read_only,
            top_cards=top_cards,
            recorder=recorder,
            state=state,
        )
    )

    runtime, recorder, _ids = _runtime({1: (PEACH,), 2: ()}, book=book)
    state = runtime.state
    _grant(state, P1, KUROU)
    state.players[P1].health = 1
    enter_play(runtime, 1, 71)
    snapshot = state.snapshot()
    rules = BasicCardRules(runtime)
    offer = _kurou_offer(rules, P1)
    assert offer is not None
    top_cards = state.cards_in(ZoneRef(ZoneKind.DECK))[:2]
    offer_read_only = state.snapshot() == snapshot and not [
        record for record in recorder.records if isinstance(record, InvocationRecord)
    ]
    drive(runtime, execute_play_action(rules, P1, offer))
    observations.append(
        _kurou_observation(
            scenario="rescued_loss_continues_to_draw",
            offer_available=True,
            offer_read_only=offer_read_only,
            top_cards=top_cards,
            recorder=recorder,
            state=state,
        )
    )

    runtime, recorder, _ids = _runtime({1: (), 2: ()}, book=book)
    state = runtime.state
    _grant(state, P1, KUROU)
    state.players[P1].health = 1
    enter_play(runtime, 1, 72)
    snapshot = state.snapshot()
    rules = BasicCardRules(runtime)
    offer = _kurou_offer(rules, P1)
    assert offer is not None
    offer_read_only = state.snapshot() == snapshot and not [
        record for record in recorder.records if isinstance(record, InvocationRecord)
    ]
    drive(runtime, execute_play_action(rules, P1, offer))
    observations.append(
        _kurou_observation(
            scenario="unrescued_loss_stops_before_draw",
            offer_available=True,
            offer_read_only=offer_read_only,
            top_cards=(),
            recorder=recorder,
            state=state,
        )
    )

    assert len(observations) == 3
    assert all(_kurou_violations(observation) == set() for observation in observations)


def test_kurou_requires_play_phase_grant_and_positive_health() -> None:
    book = _book(HuangGai)
    runtime, _recorder, _ids = _runtime({1: (), 2: ()}, book=book)
    state = runtime.state
    assert book.active_requests(runtime, state, P1) == ()
    _grant(state, P1, KUROU)
    assert book.active_requests(runtime, state, P1) == ()
    enter_play(runtime, 1, 73)
    assert len(book.active_requests(runtime, state, P1)) == 1
    enter_play(runtime, 2, 73)
    assert book.active_requests(runtime, state, P1) == ()
    runtime.set_phase_context(2, P1, "draw")
    assert book.active_requests(runtime, state, P1) == ()
    runtime.set_phase_context(2, P1, "play")
    assert len(book.active_requests(runtime, state, P1)) == 1

    runtime.revoke_skill(P1, 1, reason="测试：失去苦肉")
    assert book.active_requests(runtime, state, P1) == ()

    dying_runtime, _dying_recorder, _dying_ids = _runtime({1: (), 2: ()}, book=book)
    dying_state = dying_runtime.state
    _grant(dying_state, P1, KUROU)
    dying_state.players[P1].health = 0
    enter_play(dying_runtime, 1, 74)
    assert book.active_requests(dying_runtime, dying_state, P1) == ()


def test_kurou_oracle_rejects_counterfactual_mutations() -> None:
    valid = KurouObservation(
        scenario="repeat_twice_in_play_phase",
        offer_available=True,
        offer_read_only=True,
        invocation_statuses=(
            "committed",
            "started",
            "completed",
            "committed",
            "started",
            "completed",
        ),
        health_after=2,
        hand_size_after=4,
        top_cards_collected=True,
        drawn_total=4,
        loss_states_attributed=True,
        draw_events_attributed=True,
        damage_events=0,
        dying_entries=0,
        rescue_uses=0,
        death_events=0,
        alive_after=True,
        invariants_clean=True,
    )
    assert _kurou_violations(valid) == set()
    cases = [
        (replace(valid, scenario="unknown"), "K0_SCENARIO"),
        (replace(valid, offer_read_only=False), "K1_OFFER_NOT_PURE"),
        (
            replace(valid, invocation_statuses=("committed", "started", "completed")),
            "K2_INVOCATION",
        ),
        (replace(valid, health_after=3), "K3_HEALTH_OR_LIFE"),
        (replace(valid, hand_size_after=2), "K4_DRAW_COUNT"),
        (replace(valid, drawn_total=2), "K4_DRAW_COUNT"),
        (replace(valid, death_events=1), "K5_DYING_RESCUE_DEATH_ORDER"),
        (replace(valid, top_cards_collected=False), "K6_TOP_CARDS_NOT_DRAWN"),
        (replace(valid, loss_states_attributed=False), "K7_ATTRIBUTION"),
        (replace(valid, draw_events_attributed=False), "K7_ATTRIBUTION"),
        (replace(valid, damage_events=1), "K8_LOSS_IS_NOT_DAMAGE"),
        (replace(valid, invariants_clean=False), "K9_INVARIANTS"),
    ]
    for mutated, code in cases:
        assert code in _kurou_violations(mutated)


YINGZI_ZERO_DRAW_SKILL = SkillId("test.s0-reference-general.yingzi-zero-draw")
_yingzi_zero_draw = Skill("额定摸牌归零", id=YINGZI_ZERO_DRAW_SKILL)


class YingziZeroDrawProbe(General):
    id = "test.s0-reference-general.yingzi-zero-draw-probe"
    name = "yingzi-zero-draw-probe"
    faction = "test"
    max_health = 4

    zero = _yingzi_zero_draw

    @_yingzi_zero_draw.modifier()
    def draw_count() -> ModifierSpec:
        return ModifierSpec("draw_count", 0, 0, ModifierOp.SET, 0, "test draw count zero")


def _pick_last_option(
    _observation: Observation,
    _request: DecisionRequest,
    choice: ChoiceView,
) -> Selection:
    return pick(choice.options[-1].handle)


def _start_phase_event(
    runtime: GameRuntime,
    player: PlayerId,
    phase: str,
    *,
    turn: int = 1,
    timing: str = PHASE_START_EVENT,
) -> None:
    drive(
        runtime,
        runtime.dispatch(
            timing,
            actor=player,
            targets=(player,),
            summary="test phase start",
            payload={"player": int(player), "phase": phase, "turn": turn},
        ),
    )


def _end_phase_rule_event(runtime: GameRuntime, player: PlayerId) -> None:
    drive(
        runtime,
        wrap_runtime_context(runtime).signal_rule_event(
            RuleEffectEvent(PHASE_END_EVENT, subject=player)
        ),
    )


@dataclass(frozen=True, slots=True)
class YingziObservation:
    scenario: str
    invocation_statuses: tuple[str, ...]
    decisions: int
    effect_actions: tuple[tuple[str, str], ...]
    count_before_draw: int
    count_after_phase_end: int
    outcome_count: int
    drawn_count: int
    top_cards_collected: bool
    invariants_clean: bool


_EXPECTED_YINGZI_SCENARIOS = {
    "accepted": (
        ("opportunity", "started", "committed", "completed"),
        (("numeric_modifier", "applied"), ("numeric_modifier", "revoked")),
        3,
        2,
        3,
    ),
    "declined": (
        ("opportunity", "started", "declined", "completed"),
        (),
        2,
        2,
        2,
    ),
    "accepted_with_zero_override": (
        ("opportunity", "started", "committed", "completed"),
        (("numeric_modifier", "applied"), ("numeric_modifier", "revoked")),
        0,
        0,
        0,
    ),
}


def _yingzi_violations(observation: YingziObservation) -> set[str]:
    violations: set[str] = set()
    expected = _EXPECTED_YINGZI_SCENARIOS.get(observation.scenario)
    if expected is None:
        violations.add("Y0_SCENARIO")
    elif observation.invocation_statuses != expected[0]:
        violations.add("Y1_INVOCATION")
    if observation.decisions != 1:
        violations.add("Y2_DECISION")
    if expected is not None and observation.effect_actions != expected[1]:
        violations.add("Y3_RULE_EFFECT_LIFECYCLE")
    if expected is not None and observation.count_before_draw != expected[2]:
        violations.add("Y4_RATED_COUNT_BEFORE_DRAW")
    if expected is not None and observation.count_after_phase_end != expected[3]:
        violations.add("Y5_PHASE_END_REVOCATION")
    if expected is not None and observation.outcome_count != expected[4]:
        violations.add("Y6_DRAW_COUNT")
    if observation.drawn_count != observation.outcome_count:
        violations.add("Y7_ACTUAL_DRAW_MISMATCH")
    if not observation.top_cards_collected:
        violations.add("Y8_TOP_CARDS")
    if not observation.invariants_clean:
        violations.add("Y9_INVARIANTS")
    return violations


def _yingzi_observation(
    *,
    scenario: str,
    top_cards: tuple[CardId, ...],
    count_before_draw: int,
    count_after_phase_end: int,
    outcome_count: int,
    recorder: MemoryRecorder,
    state: GameState,
) -> YingziObservation:
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == YINGZI
    ]
    decisions = [
        record
        for record in recorder.records
        if isinstance(record, DecisionRecord) and record.source_skill == YINGZI
    ]
    effects = [
        record
        for record in recorder.records
        if isinstance(record, RuleEffectRecord) and "skill:standard.yingzi" in record.source
    ]
    return YingziObservation(
        scenario=scenario,
        invocation_statuses=tuple(record.status for record in invocations),
        decisions=len(decisions),
        effect_actions=tuple((record.modifier_kind, record.action) for record in effects),
        count_before_draw=count_before_draw,
        count_after_phase_end=count_after_phase_end,
        outcome_count=outcome_count,
        drawn_count=len(top_cards) if state.hand(P1) == top_cards else -1,
        top_cards_collected=state.hand(P1) == top_cards,
        invariants_clean=state.invariant_violations() == [],
    )


def test_yingzi_full_duty_optional_draw_modifier_matches_source_oracle() -> None:
    observations: list[YingziObservation] = []

    accepted_runtime, accepted_recorder, _ids = _runtime({}, book=_book(ZhouYu))
    accepted_state = accepted_runtime.state
    _grant(accepted_state, P1, YINGZI)
    accepted_rules = TurnPhaseRules(accepted_runtime)
    accepted_runtime.set_phase_context(1, P1, DRAW_PHASE)
    _start_phase_event(accepted_runtime, P1, DRAW_PHASE, timing=DRAW_PHASE_BODY_EVENT)
    count_before = accepted_rules.context.queries.draw_count(P1)
    top_cards = accepted_state.cards_in(ZoneRef(ZoneKind.DECK))[:3]
    accepted = drive(accepted_runtime, accepted_rules.resolve_draw_phase(P1))
    _end_phase_rule_event(accepted_runtime, P1)
    observations.append(
        _yingzi_observation(
            scenario="accepted",
            top_cards=top_cards,
            count_before_draw=count_before,
            count_after_phase_end=accepted_rules.context.queries.draw_count(P1),
            outcome_count=accepted.count,
            recorder=accepted_recorder,
            state=accepted_state,
        )
    )

    decline_runtime, decline_recorder, _ids = _runtime(
        {},
        book=_book(ZhouYu),
        policy=ScriptedPolicy(_pick_last_option),
    )
    decline_state = decline_runtime.state
    _grant(decline_state, P1, YINGZI)
    decline_rules = TurnPhaseRules(decline_runtime)
    decline_runtime.set_phase_context(1, P1, DRAW_PHASE)
    _start_phase_event(decline_runtime, P1, DRAW_PHASE, timing=DRAW_PHASE_BODY_EVENT)
    count_before = decline_rules.context.queries.draw_count(P1)
    top_cards = decline_state.cards_in(ZoneRef(ZoneKind.DECK))[:2]
    declined = drive(decline_runtime, decline_rules.resolve_draw_phase(P1))
    _end_phase_rule_event(decline_runtime, P1)
    observations.append(
        _yingzi_observation(
            scenario="declined",
            top_cards=top_cards,
            count_before_draw=count_before,
            count_after_phase_end=decline_rules.context.queries.draw_count(P1),
            outcome_count=declined.count,
            recorder=decline_recorder,
            state=decline_state,
        )
    )

    zero_runtime, zero_recorder, _ids = _runtime({}, book=_book(ZhouYu, YingziZeroDrawProbe))
    zero_state = zero_runtime.state
    _grant(zero_state, P1, YINGZI)
    zero_state.players[P1].skills.append(SkillGrant(2, YINGZI_ZERO_DRAW_SKILL))
    zero_rules = TurnPhaseRules(zero_runtime)
    zero_runtime.set_phase_context(1, P1, DRAW_PHASE)
    _start_phase_event(zero_runtime, P1, DRAW_PHASE, timing=DRAW_PHASE_BODY_EVENT)
    count_before = zero_rules.context.queries.draw_count(P1)
    zero = drive(zero_runtime, zero_rules.resolve_draw_phase(P1))
    _end_phase_rule_event(zero_runtime, P1)
    observations.append(
        _yingzi_observation(
            scenario="accepted_with_zero_override",
            top_cards=(),
            count_before_draw=count_before,
            count_after_phase_end=zero_rules.context.queries.draw_count(P1),
            outcome_count=zero.count,
            recorder=zero_recorder,
            state=zero_state,
        )
    )

    assert len(observations) == 3
    assert all(_yingzi_violations(observation) == set() for observation in observations)


def test_yingzi_only_offers_in_owner_draw_phase_and_repeats_in_a_later_draw_phase() -> None:
    runtime, recorder, _ids = _runtime({}, book=_book(ZhouYu))
    state = runtime.state
    rules = TurnPhaseRules(runtime)
    runtime.set_phase_context(1, P1, "play")
    _start_phase_event(runtime, P1, "play", timing=DRAW_PHASE_BODY_EVENT)
    assert not [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == YINGZI
    ]
    assert rules.context.queries.draw_count(P1) == 2

    _grant(state, P1, YINGZI)
    runtime.set_phase_context(1, P2, DRAW_PHASE)
    _start_phase_event(runtime, P2, DRAW_PHASE, timing=DRAW_PHASE_BODY_EVENT)
    assert not [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == YINGZI
    ]
    assert rules.context.queries.draw_count(P1) == 2
    assert rules.context.queries.draw_count(P2) == 2

    runtime.set_phase_context(2, P1, DRAW_PHASE)
    _start_phase_event(runtime, P1, DRAW_PHASE, turn=2, timing=DRAW_PHASE_BODY_EVENT)
    first = drive(runtime, rules.resolve_draw_phase(P1))
    _end_phase_rule_event(runtime, P1)
    assert first.count == 3 and rules.context.queries.draw_count(P1) == 2

    runtime.set_phase_context(3, P1, DRAW_PHASE)
    _start_phase_event(runtime, P1, DRAW_PHASE, turn=3, timing=DRAW_PHASE_BODY_EVENT)
    assert rules.context.queries.draw_count(P1) == 3
    second = drive(runtime, rules.resolve_draw_phase(P1))
    _end_phase_rule_event(runtime, P1)
    assert second.count == 3 and len(state.hand(P1)) == 6
    committed = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord)
        and record.skill == YINGZI
        and record.status == "committed"
    ]
    assert len(committed) == 2
    assert state.invariant_violations() == []


def test_yingzi_oracle_rejects_counterfactual_mutations() -> None:
    valid = YingziObservation(
        scenario="accepted",
        invocation_statuses=("opportunity", "started", "committed", "completed"),
        decisions=1,
        effect_actions=(("numeric_modifier", "applied"), ("numeric_modifier", "revoked")),
        count_before_draw=3,
        count_after_phase_end=2,
        outcome_count=3,
        drawn_count=3,
        top_cards_collected=True,
        invariants_clean=True,
    )
    assert _yingzi_violations(valid) == set()
    cases = [
        (replace(valid, scenario="unknown"), "Y0_SCENARIO"),
        (
            replace(valid, invocation_statuses=("opportunity", "started", "completed")),
            "Y1_INVOCATION",
        ),
        (replace(valid, decisions=0), "Y2_DECISION"),
        (replace(valid, effect_actions=()), "Y3_RULE_EFFECT_LIFECYCLE"),
        (replace(valid, count_before_draw=2), "Y4_RATED_COUNT_BEFORE_DRAW"),
        (replace(valid, count_after_phase_end=3), "Y5_PHASE_END_REVOCATION"),
        (replace(valid, outcome_count=2), "Y6_DRAW_COUNT"),
        (replace(valid, drawn_count=2), "Y7_ACTUAL_DRAW_MISMATCH"),
        (replace(valid, top_cards_collected=False), "Y8_TOP_CARDS"),
        (replace(valid, invariants_clean=False), "Y9_INVARIANTS"),
    ]
    for mutated, code in cases:
        assert code in _yingzi_violations(mutated)


class _FanjianEvidencePolicy:
    """Source-test policy for 反间 without using production labels as an oracle."""

    def __init__(self, *, suit_label: str, card_index: int, decline: bool = False) -> None:
        self.suit_label = suit_label
        self.card_index = card_index
        self.decline = decline
        self.views: list[tuple[PlayerId, str, ChoiceView]] = []

    def __call__(
        self, observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        self.views.append((observation.observer, request.context.reason, view))
        if request.context.reason == f"{FANJIAN}/target":
            if self.decline:
                return Selection("none")
            assert view.kind == "optional" and view.children[0].kind == "subset"
            inner = view.children[0]
            return Selection(
                "some",
                items=(Selection("list", items=(pick(inner.options[0].handle),)),),
            )
        if request.context.reason == f"{FANJIAN}/suit":
            assert view.kind == "subset"
            handle = next(
                option.handle for option in view.options if option.label == self.suit_label
            )
            return Selection("list", items=(pick(handle),))
        if request.context.reason == f"{FANJIAN}/card":
            assert view.kind == "options"
            return pick(view.options[self.card_index].handle)
        raise AssertionError(request.context.reason)


def _fanjian_play_offer(rules: Any, player: PlayerId) -> UseActive | None:
    offers = [
        action
        for action in generate_play_actions(rules, player).iter_actions()
        if isinstance(action, UseActive) and action.skill == FANJIAN
    ]
    assert len(offers) <= 1
    return offers[0] if offers else None


@dataclass(frozen=True, slots=True)
class FanjianObservation:
    scenario: str
    offer_available: bool
    offer_read_only: bool
    invocation_statuses: tuple[str, ...]
    decision_contexts: tuple[str, ...]
    precommit_target_unattributed: bool
    handler_decisions_attributed: bool
    hidden_card_view_safe: bool
    reveal_actor: int | None
    reveal_holder: int | None
    reveal_before_move: bool
    card_location: str
    hand_total_preserved: bool
    target_health_after: int
    damage_events: int
    damage_attributed: bool
    damage_normal_one: bool
    phase_counter_after: int
    offer_after_use: bool
    invariants_clean: bool


class _FanjianExpected(TypedDict):
    statuses: tuple[str, ...]
    contexts: tuple[str, ...]
    reveal: tuple[int, int] | None
    location: str
    health: int
    damage: int
    counter: int
    offer_after: bool


_EXPECTED_FANJIAN_SCENARIOS: dict[str, _FanjianExpected] = {
    "mismatch_heart_vs_spade": {
        "statuses": ("committed", "started", "completed"),
        "contexts": ("target", "suit", "card"),
        "reveal": (int(P2), int(P1)),
        "location": "target",
        "health": 3,
        "damage": 2,
        "counter": 1,
        "offer_after": False,
    },
    "match_spade_vs_spade": {
        "statuses": ("committed", "started", "completed"),
        "contexts": ("target", "suit", "card"),
        "reveal": (int(P2), int(P1)),
        "location": "target",
        "health": 4,
        "damage": 0,
        "counter": 1,
        "offer_after": False,
    },
    "declined_before_commit": {
        "statuses": ("declined",),
        "contexts": ("target",),
        "reveal": None,
        "location": "owner",
        "health": 4,
        "damage": 0,
        "counter": 0,
        "offer_after": True,
    },
}


def _fanjian_violations(observation: FanjianObservation) -> set[str]:
    violations: set[str] = set()
    expected = _EXPECTED_FANJIAN_SCENARIOS.get(observation.scenario)
    if expected is None:
        violations.add("F0_SCENARIO")
    if not observation.offer_available or not observation.offer_read_only:
        violations.add("F1_OFFER")
    if expected is not None:
        if observation.invocation_statuses != expected["statuses"]:
            violations.add("F2_INVOCATION")
        if observation.decision_contexts != tuple(
            f"{FANJIAN}/{context}" for context in expected["contexts"]
        ):
            violations.add("F3_DECISIONS")
        expected_reveal = expected["reveal"]
        if observation.reveal_actor != (
            None if expected_reveal is None else expected_reveal[0]
        ) or observation.reveal_holder != (None if expected_reveal is None else expected_reveal[1]):
            violations.add("F6_REVEAL")
        if observation.card_location != expected["location"]:
            violations.add("F7_TRANSFER")
        if observation.target_health_after != expected["health"]:
            violations.add("F8_RESULT")
        if observation.damage_events != expected["damage"]:
            violations.add("F8_RESULT")
        if observation.phase_counter_after != expected["counter"]:
            violations.add("F10_LIMIT")
        if observation.offer_after_use is not expected["offer_after"]:
            violations.add("F10_LIMIT")
    if not observation.precommit_target_unattributed:
        violations.add("F4_PRECOMMIT_ATTRIBUTION")
    if not observation.handler_decisions_attributed:
        violations.add("F4_HANDLER_ATTRIBUTION")
    if not observation.hidden_card_view_safe:
        violations.add("F5_HIDDEN_INFORMATION")
    if not observation.reveal_before_move:
        violations.add("F6_REVEAL")
    if not observation.hand_total_preserved:
        violations.add("F7_TRANSFER")
    if not observation.damage_attributed or not observation.damage_normal_one:
        violations.add("F9_DAMAGE_ATTRIBUTION")
    if not observation.invariants_clean:
        violations.add("F11_INVARIANTS")
    return violations


def _fanjian_observation(
    *,
    scenario: str,
    offer_available: bool,
    offer_read_only: bool,
    chosen_card: CardId,
    policy: _FanjianEvidencePolicy,
    rules: Any,
    recorder: MemoryRecorder,
    state: GameState,
) -> FanjianObservation:
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == FANJIAN
    ]
    committed = next(
        (record for record in invocations if record.status == "committed"),
        None,
    )
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    target_decision = next(
        (record for record in decisions if record.context == f"{FANJIAN}/target"),
        None,
    )
    handler_decisions = [
        record for record in decisions if record.context in {f"{FANJIAN}/suit", f"{FANJIAN}/card"}
    ]
    handler_decisions_attributed = all(
        committed is not None
        and record.invocation_id == committed.invocation_id
        and record.player == P2
        for record in handler_decisions
    ) and len(handler_decisions) == (0 if committed is None else 2)
    card_record = next(
        (record for record in decisions if record.context == f"{FANJIAN}/card"),
        None,
    )
    hidden_card_view_safe = True
    if card_record is not None:
        options = card_record.view.options
        hidden_card_view_safe = bool(options) and all(
            option.label.startswith("第")
            and option.action is not None
            and option.action.get("visibility") == "hidden"
            and option.action.get("card") is None
            and option.action.get("zone") == "hand"
            for option in options
        )
        serialized = json.dumps(view_to_dict(card_record.view), ensure_ascii=False)
        hidden_card_view_safe = hidden_card_view_safe and not any(
            token in serialized
            for token in (
                state.cards[chosen_card].name,
                state.cards[chosen_card].suit,
                str(int(chosen_card)),
            )
        )
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    reveal = next((event for event in events if event.timing == "card_revealed"), None)
    moved = next((event for event in events if event.timing == "cards_moved"), None)
    reveal_before_move = (reveal is None and moved is None) or (
        reveal is not None and moved is not None and reveal.seq < moved.seq
    )
    location = (
        "target"
        if chosen_card in state.hand(P2)
        else "owner"
        if chosen_card in state.hand(P1)
        else "discard"
        if chosen_card in state.cards_in(ZoneRef(ZoneKind.DISCARD))
        else "other"
    )
    damage_events = [event for event in events if event.timing.startswith("damage.")]
    damage_attributed = all(
        committed is not None
        and event.source_skill == FANJIAN
        and event.invocation_id == committed.invocation_id
        and event.payload.get("source") == int(P1)
        and event.payload.get("target") == int(P2)
        and event.payload.get("amount") == 1
        and event.payload.get("nature") == DamageNature.NORMAL.value
        for event in damage_events
    )
    reveal_actor = None if reveal is None or reveal.actor is None else int(reveal.actor)
    raw_reveal_holder = None if reveal is None else reveal.payload.get("player")
    reveal_holder = int(raw_reveal_holder) if isinstance(raw_reveal_holder, int) else None
    return FanjianObservation(
        scenario=scenario,
        offer_available=offer_available,
        offer_read_only=offer_read_only,
        invocation_statuses=tuple(record.status for record in invocations),
        decision_contexts=tuple(record.context for record in decisions),
        precommit_target_unattributed=(
            target_decision is not None and target_decision.invocation_id is None
        ),
        handler_decisions_attributed=handler_decisions_attributed,
        hidden_card_view_safe=hidden_card_view_safe,
        reveal_actor=reveal_actor,
        reveal_holder=reveal_holder,
        reveal_before_move=reveal_before_move,
        card_location=location,
        hand_total_preserved=len(state.hand(P1)) + len(state.hand(P2)) == 2,
        target_health_after=state.players[P2].health,
        damage_events=len(damage_events),
        damage_attributed=damage_attributed,
        damage_normal_one=True,
        phase_counter_after=runtime_counter_for_fanjian(state),
        offer_after_use=_fanjian_play_offer(rules, P1) is not None,
        invariants_clean=state.invariant_violations() == [],
    )


def runtime_counter_for_fanjian(state: GameState) -> int:
    return int(state.counters.get((P1, 1, ONCE_PER_PHASE_COUNTER), 0))


def test_fanjian_full_duty_hidden_choice_obtain_and_damage_match_source_oracle() -> None:
    observations: list[FanjianObservation] = []
    scenarios = (
        ("mismatch_heart_vs_spade", "红桃", False, 1),
        ("match_spade_vs_spade", "黑桃", False, 1),
        ("declined_before_commit", "红桃", True, 1),
    )
    for scenario, suit_label, decline, card_index in scenarios:
        policy = _FanjianEvidencePolicy(
            suit_label=suit_label,
            card_index=card_index,
            decline=decline,
        )
        runtime, recorder, ids = _runtime(
            {1: ("桃", "决斗"), 2: ()},
            book=_book(ZhouYu),
            policy=ScriptedPolicy(policy),
        )
        state = runtime.state
        _grant(state, P1, FANJIAN)
        runtime.set_phase_context(1, P1, "play")
        rules = BasicCardRules(runtime)
        snapshot = state.snapshot()
        offer = _fanjian_play_offer(rules, P1)
        offer_available = offer is not None
        offer_read_only = snapshot == state.snapshot() and not [
            record
            for record in recorder.records
            if isinstance(record, (EventRecord, InvocationRecord))
        ]
        assert offer is not None
        drive(runtime, execute_play_action(rules, P1, offer))
        observations.append(
            _fanjian_observation(
                scenario=scenario,
                offer_available=offer_available,
                offer_read_only=offer_read_only,
                chosen_card=ids[1][card_index],
                policy=policy,
                rules=rules,
                recorder=recorder,
                state=state,
            )
        )
    assert len(observations) == 3
    assert all(_fanjian_violations(observation) == set() for observation in observations)


def test_fanjian_requires_play_phase_grant_hand_and_living_target() -> None:
    runtime, recorder, ids = _runtime({1: ("桃",)}, book=_book(ZhouYu))
    state = runtime.state
    held = ids[1][0]
    runtime.set_phase_context(1, P1, "play")
    rules = BasicCardRules(runtime)
    book = runtime.triggers
    assert isinstance(book, RuleBook)
    assert _fanjian_play_offer(rules, P1) is None
    _grant(state, P1, FANJIAN)
    assert _fanjian_play_offer(rules, P1) is not None
    runtime.set_phase_context(2, P1, "draw")
    assert not [
        request for request in book.active_requests(runtime, state, P1) if request[1].id == FANJIAN
    ]
    runtime.set_phase_context(3, P1, "play")
    state.move_cards((held,), ZoneRef(ZoneKind.DISCARD))
    assert _fanjian_play_offer(rules, P1) is None
    state.move_cards((held,), ZoneRef(ZoneKind.HAND, P1))
    state.players[P2].alive = False
    assert _fanjian_play_offer(rules, P1) is None
    state.players[P2].alive = True
    assert _fanjian_play_offer(rules, P1) is not None
    offer = _fanjian_play_offer(rules, P1)
    assert offer is not None
    state.move_cards((held,), ZoneRef(ZoneKind.DISCARD))
    with pytest.raises(BasicRuleViolation):
        drive(runtime, execute_play_action(rules, P1, offer))
    assert runtime.counter(P1, 1, ONCE_PER_PHASE_COUNTER) == 0
    assert not [record for record in recorder.records if isinstance(record, InvocationRecord)]


def test_fanjian_oracle_rejects_counterfactual_mutations() -> None:
    valid = FanjianObservation(
        scenario="mismatch_heart_vs_spade",
        offer_available=True,
        offer_read_only=True,
        invocation_statuses=("committed", "started", "completed"),
        decision_contexts=(
            f"{FANJIAN}/target",
            f"{FANJIAN}/suit",
            f"{FANJIAN}/card",
        ),
        precommit_target_unattributed=True,
        handler_decisions_attributed=True,
        hidden_card_view_safe=True,
        reveal_actor=int(P2),
        reveal_holder=int(P1),
        reveal_before_move=True,
        card_location="target",
        hand_total_preserved=True,
        target_health_after=3,
        damage_events=2,
        damage_attributed=True,
        damage_normal_one=True,
        phase_counter_after=1,
        offer_after_use=False,
        invariants_clean=True,
    )
    assert _fanjian_violations(valid) == set()
    cases = [
        (replace(valid, scenario="unknown"), "F0_SCENARIO"),
        (replace(valid, offer_available=False), "F1_OFFER"),
        (
            replace(valid, invocation_statuses=("started", "completed")),
            "F2_INVOCATION",
        ),
        (replace(valid, decision_contexts=()), "F3_DECISIONS"),
        (replace(valid, precommit_target_unattributed=False), "F4_PRECOMMIT_ATTRIBUTION"),
        (replace(valid, handler_decisions_attributed=False), "F4_HANDLER_ATTRIBUTION"),
        (replace(valid, hidden_card_view_safe=False), "F5_HIDDEN_INFORMATION"),
        (replace(valid, reveal_actor=int(P1)), "F6_REVEAL"),
        (replace(valid, reveal_holder=int(P2)), "F6_REVEAL"),
        (replace(valid, reveal_before_move=False), "F6_REVEAL"),
        (replace(valid, card_location="owner"), "F7_TRANSFER"),
        (replace(valid, hand_total_preserved=False), "F7_TRANSFER"),
        (replace(valid, target_health_after=4), "F8_RESULT"),
        (replace(valid, damage_events=0), "F8_RESULT"),
        (replace(valid, damage_attributed=False), "F9_DAMAGE_ATTRIBUTION"),
        (replace(valid, phase_counter_after=0), "F10_LIMIT"),
        (replace(valid, offer_after_use=True), "F10_LIMIT"),
        (replace(valid, invariants_clean=False), "F11_INVARIANTS"),
    ]
    for mutated, code in cases:
        assert code in _fanjian_violations(mutated)
