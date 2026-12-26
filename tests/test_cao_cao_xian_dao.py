"""User-authored 曹操〖献刀〗 on shared temporary grants and one-shot effects."""

from __future__ import annotations

from pathlib import Path

import pytest

from experiments.original_designs.cao_cao import (
    JIANXIONG,
    MOU_CI,
    XIAN_DAO,
    CaoCao,
)
from generals.cao_cao import JIANXIONG as STANDARD_JIANXIONG
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import EventRecord, InvocationRecord, RuleEffectRecord
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import GameState, PlayerState, SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import RuleContext, RuleEffectEvent
from sgs.rules.domain.context_profiles import wrap_runtime_context
from sgs.rules.domain.ruleeffects import AfterDamageRecovery, ExpireSkillGrant
from sgs.rules.domain.session import get_session
from sgs.rules.sdk import RuleBook
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.rules.sdk.registry import RuleDefinitionError
from sgs.rules.standard_military import build_target_deck
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.basic import BasicCardRules
from sgs.rules.standard_military.observation import build_production_observation
from sgs.simulation.production import (
    DevelopmentConfig,
    run_development_game,
    structured_policy_factory,
)
from sgs.strategy.content import StrategyLoader, seat_policy_factory
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive, enter_play, first_option

P1, P2 = PlayerId(1), PlayerId(2)
ROOT = Path(__file__).resolve().parents[1]
GENERALS_DIR = ROOT / "generals"
CAO_SOURCE = ROOT / "experiments" / "original_designs" / "cao_cao.py"
CAO_STRATEGY_SOURCE = ROOT / "experiments" / "original_designs" / "cao_cao_strategy.py"


def _book(*, standard: bool = True) -> RuleBook:
    paths: list[Path] = [CAO_SOURCE]
    if standard:
        paths.insert(0, GENERALS_DIR)
    return RuleBook(ExtensionLoader().load_paths(paths))


def _choose_target_last(
    _observation: Observation,
    _request: DecisionRequest,
    choice: ChoiceView,
) -> Selection:
    if choice.kind == "optional":
        child = choice.children[0]
        if child.kind == "subset":
            return Selection(
                "some",
                items=(Selection("list", items=(pick(child.options[-1].handle),)),),
            )
        if child.kind == "options":
            return Selection("some", items=(pick(child.options[-1].handle),))
    if choice.kind == "subset":
        return Selection("list", items=(pick(choice.options[-1].handle),))
    if choice.kind == "options":
        return pick(choice.options[0].handle)
    return first_option(choice)


def _runtime(
    book: RuleBook,
    *,
    cast_skill: bool = True,
    chooser=_choose_target_last,
) -> tuple[GameRuntime, BasicCardRules, MemoryRecorder]:
    cards = build_target_deck()
    players = (
        PlayerState(P1, "seat-1", 1, health=4, max_health=4),
        PlayerState(P2, "seat-2", 2, health=4, max_health=4),
    )
    state = GameState(cards, players)
    state.place_new_cards(tuple(card.id for card in cards), ZoneRef(ZoneKind.DECK))
    if cast_skill:
        state.players[P1].skills.append(SkillGrant(1, XIAN_DAO))
    recorder = MemoryRecorder()
    policy = ScriptedPolicy(chooser)
    runtime = GameRuntime(
        game_id="test-xian-dao",
        rules_version=book.version,
        seed=7,
        state=state,
        scheduler=TurnScheduler(
            ("play",),
            (P1, P2),
            lambda who: state.players[who].alive,
        ),
        triggers=book,
        decision_oracle=PolicyDecisionOracle({P1: policy, P2: policy}),
        chance_oracle=SeededChanceOracle(7),
        recorder=recorder,
        observer=build_production_observation,
    )
    rules = BasicCardRules(runtime)
    return runtime, rules, recorder


def _cast_xian_dao(runtime: GameRuntime, rules: BasicCardRules) -> None:
    matches = [
        action
        for action in generate_play_actions(rules, P1).iter_actions()
        if isinstance(action, UseActive) and action.skill == XIAN_DAO
    ]
    assert len(matches) == 1
    drive(runtime, execute_play_action(rules, P1, matches[0]))


def _processing_card(runtime: GameRuntime, name: str = "杀") -> CardId:
    state = runtime.state
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.PROCESSING))
    return card


def _healed_events(recorder: MemoryRecorder) -> list[EventRecord]:
    return [
        record
        for record in recorder.ordered()
        if isinstance(record, EventRecord) and record.timing == "healed"
    ]


def _rule_effects(recorder: MemoryRecorder) -> list[RuleEffectRecord]:
    return [record for record in recorder.ordered() if isinstance(record, RuleEffectRecord)]


def test_xian_dao_requires_standard_jianxiong_definition_and_is_available_when_composed() -> None:
    assert JIANXIONG == STANDARD_JIANXIONG
    compiled = CaoCao.compile()
    assert compiled.definition.initial_skills == (MOU_CI, XIAN_DAO)

    partial_book = _book(standard=False)
    partial_runtime, partial_rules, _ = _runtime(partial_book)
    enter_play(partial_runtime, 1, 1)
    assert not [
        action
        for action in generate_play_actions(partial_rules, P1).iter_actions()
        if isinstance(action, UseActive) and action.skill == XIAN_DAO
    ]
    with pytest.raises(RuleDefinitionError, match="not implemented"):
        partial_book.definition(JIANXIONG)

    full_runtime, full_rules, _ = _runtime(_book())
    enter_play(full_runtime, 1, 1)
    assert [
        action
        for action in generate_play_actions(full_rules, P1).iter_actions()
        if isinstance(action, UseActive) and action.skill == XIAN_DAO
    ]


def test_xian_dao_grants_temporary_jianxiong_separately_from_one_shot_recovery() -> None:
    runtime, rules, recorder = _runtime(_book())
    state = runtime.state
    enter_play(runtime, 1, 1)
    _cast_xian_dao(runtime, rules)

    assert not [
        action
        for action in generate_play_actions(rules, P1).iter_actions()
        if isinstance(action, UseActive) and action.skill == XIAN_DAO
    ]
    grants = [grant for grant in state.players[P2].skills if grant.skill == JIANXIONG]
    assert len(grants) == 1
    target_grant = grants[0]
    view = next(view for view in build_production_observation(runtime, P1).players if view.id == P2)
    assert str(JIANXIONG) in view.skills
    active_effects = get_session(runtime).rule_effects.active
    assert {type(effect.modifier) for effect in active_effects} == {
        ExpireSkillGrant,
        AfterDamageRecovery,
    }
    expiry = next(
        effect for effect in active_effects if isinstance(effect.modifier, ExpireSkillGrant)
    )
    recovery = next(
        effect for effect in active_effects if isinstance(effect.modifier, AfterDamageRecovery)
    )
    assert isinstance(expiry.modifier, ExpireSkillGrant)
    assert isinstance(recovery.modifier, AfterDamageRecovery)
    assert expiry.subject == recovery.subject == P2
    assert expiry.modifier.instance == target_grant.instance
    assert expiry.modifier.skill == JIANXIONG
    assert recovery.modifier.one_shot is True

    # Zero final damage is not an actual damage event: it neither triggers
    # recovery nor consumes the one-shot effect.
    drive(runtime, RuleContext.wrap(runtime).damage(None, P2, 0))
    assert any(
        isinstance(effect.modifier, AfterDamageRecovery)
        for effect in get_session(runtime).rule_effects.active
    )
    assert not _healed_events(recorder)

    # The first actual damage in this turn triggers standard 奸雄 and then
    # heals equal damage; the recovery effect is consumed, the granted skill
    # stays alive.
    first_card = _processing_card(runtime, "杀")
    drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1, card=first_card))
    assert state.players[P2].health == 4
    assert first_card in state.hand(P2)
    healed = _healed_events(recorder)
    assert len(healed) == 1
    assert healed[0].payload["target"] == int(P2)
    assert healed[0].payload["recovered"] == 1
    assert healed[0].source_skill == XIAN_DAO
    assert healed[0].actor == P1 and healed[0].targets == (P2,)
    assert healed[0].payload["source_rule_effect"] == recovery.id
    [restored] = [
        item
        for item in recorder.records
        if isinstance(item, EventRecord)
        and item.timing == "health.changed"
        and item.payload["health_delta"] > 0
    ]
    assert restored.source_skill == XIAN_DAO
    assert restored.payload["source_rule_effect"] == recovery.id
    assert any(
        isinstance(record, InvocationRecord)
        and record.skill == JIANXIONG
        and record.owner == P2
        and record.status == "committed"
        for record in recorder.ordered()
    )
    assert not [
        effect
        for effect in get_session(runtime).rule_effects.active
        if isinstance(effect.modifier, AfterDamageRecovery)
    ]
    assert any(
        effect.subject == P2 and isinstance(effect.modifier, ExpireSkillGrant)
        for effect in get_session(runtime).rule_effects.active
    )
    assert any(
        record.modifier_kind == "after_damage_recovery"
        and record.action == "revoked"
        and record.subject == P2
        for record in _rule_effects(recorder)
    )

    # The next damage in the same turn still triggers the temporary standard
    # 奸雄 but there is no second recovery.
    second_card = _processing_card(runtime, "杀")
    drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1, card=second_card))
    assert state.players[P2].health == 3
    assert len(_healed_events(recorder)) == 1
    assert any(grant.skill == JIANXIONG for grant in state.players[P2].skills)

    # At turn end the specific temporary grant is revoked while unrelated
    # state and cards remain intact.
    drive(
        runtime,
        wrap_runtime_context(runtime).signal_rule_event(RuleEffectEvent("turn.end", subject=P1)),
    )
    assert not any(grant.skill == JIANXIONG for grant in state.players[P2].skills)
    assert any(
        record.modifier_kind == "expire_skill_grant"
        and record.action == "revoked"
        and record.subject == P2
        for record in _rule_effects(recorder)
    )
    assert state.invariant_violations() == []


def test_xian_dao_recovery_survives_loss_of_granted_and_source_skills() -> None:
    runtime, rules, recorder = _runtime(_book())
    state = runtime.state
    enter_play(runtime, 1, 1)
    _cast_xian_dao(runtime, rules)
    temporary = next(grant for grant in state.players[P2].skills if grant.skill == JIANXIONG)
    drive(
        runtime,
        runtime.revoke_skill_effect(P2, temporary.instance, reason="test: lose 奸雄"),
    )
    drive(
        runtime,
        runtime.revoke_skill_effect(P1, 1, reason="test: lose 献刀"),
    )
    assert not state.players[P2].skills
    assert not state.players[P1].skills
    assert any(
        isinstance(effect.modifier, AfterDamageRecovery)
        for effect in get_session(runtime).rule_effects.active
    )

    card = _processing_card(runtime, "杀")
    drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1, card=card))
    assert state.players[P2].health == 4
    healed = _healed_events(recorder)
    assert len(healed) == 1 and healed[0].source_skill == XIAN_DAO
    assert not any(
        isinstance(record, InvocationRecord) and record.skill == JIANXIONG
        for record in recorder.ordered()
    )
    drive(
        runtime,
        wrap_runtime_context(runtime).signal_rule_event(RuleEffectEvent("turn.end", subject=P1)),
    )
    assert not get_session(runtime).rule_effects.active
    assert state.invariant_violations() == []


def test_xian_dao_decline_and_once_per_phase_reset() -> None:
    content = _book()

    def decline(_obs: Observation, _req: DecisionRequest, choice: ChoiceView) -> Selection:
        if choice.kind == "optional":
            return Selection("none")
        return first_option(choice)

    runtime, rules, _ = _runtime(content, chooser=decline)
    state = runtime.state
    enter_play(runtime, 1, 1)
    offer = next(
        action
        for action in generate_play_actions(rules, P1).iter_actions()
        if isinstance(action, UseActive) and action.skill == XIAN_DAO
    )
    drive(runtime, execute_play_action(rules, P1, offer))
    assert not state.players[P2].skills
    assert not get_session(runtime).rule_effects.active

    enter_play(runtime, 1, 2)
    assert [
        action
        for action in generate_play_actions(rules, P1).iter_actions()
        if isinstance(action, UseActive) and action.skill == XIAN_DAO
    ]


def test_xian_dao_lethal_damage_consumes_recovery_without_healing_draft() -> None:
    """Record the current open draft interpretation for lethal next damage."""

    runtime, rules, recorder = _runtime(_book())
    state = runtime.state
    enter_play(runtime, 1, 1)
    _cast_xian_dao(runtime, rules)
    runtime.change_health(P2, -3, reason="test setup: P2 at one health")
    card = _processing_card(runtime, "杀")
    drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1, card=card))
    assert not state.players[P2].alive
    assert not _healed_events(recorder)
    assert not [
        effect
        for effect in get_session(runtime).rule_effects.active
        if isinstance(effect.modifier, AfterDamageRecovery)
    ]
    assert any(
        record.modifier_kind == "after_damage_recovery"
        and record.action == "revoked"
        and record.subject == P2
        for record in _rule_effects(recorder)
    )
    assert state.invariant_violations() == []


def test_cao_cao_production_game_composes_standard_and_diy_content() -> None:
    content = ExtensionLoader().load_paths([GENERALS_DIR, CAO_SOURCE])
    config = DevelopmentConfig(
        seed=7,
        game_id="cao-cao-xian-dao-production",
        max_phases=384,
        max_actions=1000,
        max_effects=50_000,
        policy="structured",
        generals=("diy.user_design.cao_cao",) * 8,
    )
    run = run_development_game(config, content=content)
    assert run.error is None
    assert run.status == "development-terminal"
    assert all(record.accepted for record in run.trace.decisions)
    assert any(
        isinstance(record, RuleEffectRecord) and record.modifier_kind == "expire_skill_grant"
        for record in run.trace.records
    )
    assert run_development_game(config, content=content, replay=run.trace) == run


def test_cao_cao_recommended_strategy_uses_xian_dao_in_a_real_game_and_replays() -> None:
    content = ExtensionLoader().load_paths([GENERALS_DIR, CAO_SOURCE])
    bundle = StrategyLoader().load_paths([CAO_STRATEGY_SOURCE])
    factory = seat_policy_factory(
        bundle,
        general_ids_by_seat={PlayerId(seat): CaoCao.id for seat in range(1, 9)},
        fallback=structured_policy_factory,
    )
    config = DevelopmentConfig(
        seed=7,
        game_id="cao-cao-xian-dao-recommended",
        max_phases=384,
        max_actions=1000,
        max_effects=50_000,
        policy="structured",
        generals=("diy.user_design.cao_cao",) * 8,
    )
    run = run_development_game(config, factory, content=content)
    assert run.status == "development-terminal" and run.error is None
    assert any(
        isinstance(record, InvocationRecord)
        and record.skill == XIAN_DAO
        and record.status == "committed"
        for record in run.trace.records
    )
    assert any(
        isinstance(record, RuleEffectRecord)
        and record.modifier_kind == "after_damage_recovery"
        and record.action == "revoked"
        for record in run.trace.records
    )
    assert run_development_game(config, factory, content=content, replay=run.trace) == run
