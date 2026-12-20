"""Full-duty evidence for standard/標 Guan Yu and Zhang Fei obligations.

The source table and observation oracles below are derived from
bahamut-2018.3-16 sn=125 (the labeled 標 entries) without importing expected
values from the production general classes. They bind real package
compilation, card-use/response settlement and usage-limit queries while
rejecting counterfactual mutations.
"""

from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, replace

import pytest

from generals.guan_yu import WUSHENG, GuanYu
from generals.zhang_fei import PAOXIAO, ZhangFei
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import EventRecord, InvocationRecord
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import GameState, PlayerState, SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import (
    CardOperation,
    CardRequest,
    LogicalCard,
    RuleContext,
    is_red,
)
from sgs.rules.domain.cardrequest import request_card
from sgs.rules.domain.responsequery import ResponsePurpose
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook, SkillTag
from sgs.rules.standard_military import build_target_deck
from sgs.rules.standard_military.actions import generate_play_actions
from sgs.rules.standard_military.basic import (
    FIRE_SLASH,
    PEACH,
    SLASH,
    THUNDER_SLASH,
    WINE,
    BasicCardRules,
    BasicRuleViolation,
    BasicUseStatus,
)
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
    policy = ScriptedPolicy(_accept_first)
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
        decision_oracle=PolicyDecisionOracle({player.id: policy for player in players}),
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
        generals=(GuanYu, ZhangFei),
    )
    registry.install(package, digest="9" * 64)
    bundle = registry.resolve()

    facts: list[GeneralSourceFact] = []
    for name in ("关羽", "张飞"):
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
    assert facts == [SOURCE_GENERALS["关羽"], SOURCE_GENERALS["张飞"]]
    assert all(_general_violations(fact) == set() for fact in facts)
    assert bundle.general("关羽").id == "standard.guan_yu"
    assert bundle.general("张飞").id == "standard.zhang_fei"
    assert bundle.general("关羽").skills == (WUSHENG,)
    assert bundle.general("张飞").skills == (PAOXIAO,)


def test_reference_general_oracle_rejects_counterfactual_mutations() -> None:
    for fact in SOURCE_GENERALS.values():
        assert _general_violations(fact) == set()
    zhang_fei = SOURCE_GENERALS["张飞"]
    guan_yu = SOURCE_GENERALS["关羽"]
    cases = [
        (replace(zhang_fei, faction="魏"), "G1_FACTION"),
        (replace(zhang_fei, max_health=3), "G2_MAX_HEALTH"),
        (replace(zhang_fei, skills=(("咆哮", frozenset()),)), "G3_SKILL_MEMBERSHIP_OR_LOCKED_TAG"),
        (replace(zhang_fei, skills=()), "G3_SKILL_MEMBERSHIP_OR_LOCKED_TAG"),
        (
            replace(guan_yu, skills=(("武圣", frozenset({SkillTag.LOCKED})),)),
            "G3_SKILL_MEMBERSHIP_OR_LOCKED_TAG",
        ),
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
    with pytest.raises(BasicRuleViolation, match="already used a Slash this turn"):
        drive(runtime, rules.use_slash(P1, after_loss, P2))

    control, _control_recorder, control_ids = _runtime(
        {1: (SLASH, SLASH), 2: ()},
        book=_book(ZhangFei),
    )
    enter_play(control, 1, 13)
    control_rules = BasicCardRules(control)
    first = drive(control, control_rules.use_slash(P1, control_ids[1][0], P2))
    assert first.status is BasicUseStatus.DAMAGED
    with pytest.raises(BasicRuleViolation, match="already used a Slash this turn"):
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
