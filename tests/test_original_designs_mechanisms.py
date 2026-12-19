"""Production and natural-game verification for the original synthetic designs."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from experiments.original_designs.scale_arbiter import JIAN_JI
from experiments.original_designs.shadow_artisan import MOU_CI
from experiments.original_designs.wick_inheritor import EMBER, KINDLE
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardUseId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import (
    DecisionRecord,
    EventRecord,
    InvocationRecord,
    RuleEffectRecord,
)
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import (
    CardOperation,
    PublicActorState,
    ResponsePurpose,
    ResponseQuery,
    ResponseRuleOp,
    rule_effect_ledger,
)
from sgs.rules.sdk import RuleBook
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.basic import EVADE, SLASH, BasicUseStatus
from sgs.rules.standard_military.loop import run_game
from sgs.rules.standard_military.tricks import ARCHERY, TrickCardRules
from sgs.simulation.production import DevelopmentConfig, run_development_game
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _accept_first, _runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
ROOT = Path(__file__).resolve().parents[1]
DESIGN_DIR = ROOT / "experiments" / "original_designs"


def _content(filename: str) -> Any:
    return ExtensionLoader().load_paths([DESIGN_DIR / filename])


def _active_action(rules: Any, player: PlayerId, skill: SkillId) -> UseActive:
    matches = [
        action
        for action in generate_play_actions(rules, player).iter_actions()
        if isinstance(action, UseActive) and action.skill == skill
    ]
    assert len(matches) == 1
    return matches[0]


def _select_second_target(
    observation: Observation, request: DecisionRequest, choice: ChoiceView
) -> Selection:
    if choice.kind == "subset":
        index = 1 if len(choice.options) > 1 else 0
        return Selection("list", items=(pick(choice.options[index].handle),))
    return _accept_first(observation, request, choice)


def _select_first_list(
    observation: Observation, request: DecisionRequest, choice: ChoiceView
) -> Selection:
    if choice.kind == "subset":
        return Selection("list", items=(pick(choice.options[0].handle),))
    return _accept_first(observation, request, choice)


def _equip_from_deck(runtime: Any, player: PlayerId, name: str) -> int:
    state = runtime.state
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def test_shadow_artisan_uses_typed_permissions_and_full_production_resolution() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (SLASH,), 2: (EVADE, EVADE), 3: (EVADE,), 4: ()},
        seats=(1, 2, 3, 4),
        policies={P1: ScriptedPolicy(_select_second_target)},
        triggers=RuleBook(_content("shadow_artisan.py")),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, MOU_CI))
    armor = _equip_from_deck(runtime, P1, "八卦阵")
    physical_slash = ids[1][0]
    p2_initial = tuple(ids[2])
    p3_evade = ids[3][0]
    enter_play(runtime, 1, 1)

    # Consume the ordinary Slash use limit first; 谋刺 declares a typed
    # USE_LIMIT + TARGET_RANGE permission and still remains legal.
    first = drive(runtime, rules.use_slash(P1, physical_slash, P2))
    assert first.status is BasicUseStatus.EVADED
    action = _active_action(rules, P1, MOU_CI)
    drive(runtime, execute_play_action(rules, P1, action))

    assert state.players[P2].health == 4
    assert state.hand(P2) == p2_initial[1:]
    assert state.players[P3].health == 3
    assert state.hand(P3) == (p3_evade,)
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert armor in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert state.invariant_violations() == []

    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert not [
        record
        for record in decisions
        if record.player == P3 and record.context == "standard_military.basic/evade"
    ]
    effects = [record for record in recorder.records if isinstance(record, RuleEffectRecord)]
    assert [record.action for record in effects] == ["applied", "revoked"]
    assert effects[0].source.startswith(f"skill:{MOU_CI}#instance:1@invocation:")
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    skill_use = next(
        record
        for record in events
        if record.timing == "skill_used" and record.source_skill == MOU_CI
    )
    assert skill_use.payload["material"] == [int(armor)]
    assert skill_use.payload["target"] == int(P3)
    assert skill_use.payload["converted"] is True
    outer_use_id = CardUseId(skill_use.payload["card_use"])
    assert outer_use_id > 0
    assert len(skill_use.payload["effects"]) == 1
    assert effects[0].correlation_use == effects[1].correlation_use == outer_use_id
    assert effects[0].source.endswith(f"@use:{int(outer_use_id)}")
    committed = next(
        record
        for record in events
        if record.timing == "card_committed" and record.source_skill == MOU_CI
    )
    assert committed.payload["name"] == SLASH
    assert committed.payload["materials"] == [int(armor)]
    assert committed.payload["virtual"] is True
    assert committed.payload["source_instance"] == 1
    assert rule_effect_ledger(runtime).active == ()


def test_scale_arbiter_blocks_only_higher_max_health_responder_until_phase_end() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (ARCHERY, SLASH), 2: (EVADE,), 3: (EVADE,)},
        seats=(1, 2, 3),
        triggers=RuleBook(_content("scale_arbiter.py")),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, JIAN_JI))
    state.players[P1].max_health = 3
    state.players[P1].health = 3
    state.players[P2].max_health = 4
    state.players[P2].health = 4
    state.players[P3].max_health = 3
    state.players[P3].health = 4
    archery, slash = ids[1]
    p2_evade = ids[2][0]
    enter_play(runtime, 1, 1)
    drive(runtime, execute_play_action(rules, P1, _active_action(rules, P1, JIAN_JI)))
    assert len(rule_effect_ledger(runtime).active) == 1

    trick_rules = TrickCardRules(runtime)
    drive(runtime, trick_rules.use_archery(P1, archery))

    assert state.players[P2].health == 3
    assert state.hand(P2) == (p2_evade,)
    assert state.players[P3].health == 4
    assert state.hand(P3) == ()
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert not [
        record
        for record in decisions
        if record.player == P2 and record.context == "standard_military.tricks/archery_evade"
    ]
    assert [
        record
        for record in decisions
        if record.player == P3 and record.context == "standard_military.tricks/archery_evade"
    ]

    loop = drive(runtime, run_game(runtime, max_phases=1, max_actions=1))
    assert loop.stop_reason == "max_phases"
    assert rule_effect_ledger(runtime).active == ()
    enter_play(runtime, 1, 2)
    second = drive(runtime, rules.use_slash(P1, slash, P2))
    assert second.status is BasicUseStatus.EVADED
    assert state.hand(P2) == ()
    assert state.players[P2].health == 3

    effects = [record for record in recorder.records if isinstance(record, RuleEffectRecord)]
    assert [record.action for record in effects] == ["applied", "revoked"]
    assert effects[0].rule_effect_id == effects[1].rule_effect_id
    assert effects[0].source.startswith(f"skill:{JIAN_JI}#instance:1@invocation:")
    assert effects[0].modifier_kind == "response_rule"


def test_wick_inheritor_grants_self_revoking_ember_and_keeps_independent_effect() -> None:
    runtime, rules, recorder, _ids = _runtime(
        {1: (), 2: (), 3: ()},
        seats=(1, 2, 3),
        policies={P1: ScriptedPolicy(_select_first_list)},
        triggers=RuleBook(_content("wick_inheritor.py")),
    )
    state = runtime.state
    runtime.grant_skill(P1, KINDLE)
    enter_play(runtime, 1, 1)

    drive(runtime, execute_play_action(rules, P1, _active_action(rules, P1, KINDLE)))

    assert state.players[P1].skills == []
    [grant] = state.players[P2].skills
    assert (grant.instance, grant.skill) == (2, EMBER)
    [effect] = rule_effect_ledger(runtime).active
    assert str(effect.source).startswith(f"skill:{KINDLE}#instance:1@invocation:")
    allowed = rules.context.queries.can_respond(
        ResponseQuery(
            responder=PublicActorState(
                P2, state.players[P2].health, state.players[P2].max_health, True
            ),
            source=PublicActorState(
                P1, state.players[P1].health, state.players[P1].max_health, True
            ),
            target=PublicActorState(
                P2, state.players[P2].health, state.players[P2].max_health, True
            ),
            purpose=ResponsePurpose.EVADE,
            operation=CardOperation.PLAY,
            names=frozenset({EVADE}),
        )
    )
    assert allowed.allowed
    assert allowed.last_contribution is not None
    assert allowed.last_contribution.source.startswith("rule_effect:")
    assert allowed.last_contribution.op is ResponseRuleOp.PERMIT
    hand_before = len(state.hand(P2))

    loop = drive(runtime, run_game(runtime, max_phases=1, max_actions=1))
    assert loop.stop_reason == "max_phases"

    assert state.players[P2].skills == []
    assert rule_effect_ledger(runtime).active == ()
    assert len(state.hand(P2)) == hand_before + 1
    invocations = [record for record in recorder.records if isinstance(record, InvocationRecord)]
    assert [record.status for record in invocations if record.skill == EMBER] == [
        "opportunity",
        "started",
        "completed",
    ]
    effects = [record for record in recorder.records if isinstance(record, RuleEffectRecord)]
    assert [record.action for record in effects] == ["applied", "revoked"]
    assert effects[0].rule_effect_id == effects[1].rule_effect_id


NATURAL_CASES = (
    (
        "shadow_artisan.py",
        "probe-shadow",
        ("铸影师",) * 8,
        "development-terminal",
        MOU_CI,
    ),
    (
        "scale_arbiter.py",
        "probe-scale",
        ("衡焰师",) * 8,
        "capped",
        JIAN_JI,
    ),
    (
        "wick_inheritor.py",
        "probe-wick",
        ("续灯人", "观灯客", "观灯客", "观灯客", "观灯客", "观灯客", "观灯客", "观灯客"),
        "capped",
        KINDLE,
    ),
)


@pytest.mark.parametrize(
    ("filename", "game_id", "generals", "expected_status", "skill"), NATURAL_CASES
)
def test_original_designs_execute_and_replay_in_natural_development_games(
    filename: str,
    game_id: str,
    generals: tuple[str, ...],
    expected_status: str,
    skill: SkillId,
) -> None:
    content = _content(filename)
    config = DevelopmentConfig(
        seed=1,
        game_id=game_id,
        max_phases=96,
        max_actions=300,
        policy="structured",
        generals=generals,
    )

    result = run_development_game(config, content=content)

    assert result.status == expected_status
    assert result.error is None
    assert "development-not-admitted" in result.trace.rules_version
    assert content.version in result.trace.rules_version
    assert result.trace.outcome is not None
    if result.status == "capped":
        assert result.trace.outcome["stop_reason"] in {"max_phases", "max_actions"}
        assert result.trace.outcome["victory"] is None
    else:
        assert result.trace.outcome["stop_reason"] == "identity_victory"
        assert result.trace.outcome["victory"] is not None

    replayed = run_development_game(config, content=content, replay=result.trace)
    assert replayed == result
    records = result.trace.records
    invocations = [record for record in records if isinstance(record, InvocationRecord)]
    stages = Counter((record.skill, record.status) for record in invocations)
    effects = [record for record in records if isinstance(record, RuleEffectRecord)]
    applied = {record.rule_effect_id: record for record in effects if record.action == "applied"}
    revoked = {record.rule_effect_id: record for record in effects if record.action == "revoked"}
    assert revoked.keys() <= applied.keys()
    assert all(applied[effect_id].source.startswith(f"skill:{skill}") for effect_id in revoked)
    assert all(applied[effect_id].seq < record.seq for effect_id, record in revoked.items())

    if filename == "shadow_artisan.py":
        assert stages[(MOU_CI, "committed")] >= 1
        assert stages[(MOU_CI, "started")] == stages[(MOU_CI, "committed")]
        assert (
            stages[(MOU_CI, "completed")] + stages[(MOU_CI, "terminated")]
            == stages[(MOU_CI, "started")]
        )
        assert stages[(MOU_CI, "completed")] >= 1
        assert all(record.source.startswith(f"skill:{MOU_CI}") for record in applied.values())
        assert len(applied) == stages[(MOU_CI, "committed")]
        assert len(applied) - len(revoked) <= stages[(MOU_CI, "terminated")]
        skill_events = [
            record
            for record in records
            if isinstance(record, EventRecord)
            and record.timing == "skill_used"
            and record.source_skill == MOU_CI
        ]
        assert skill_events
        assert all(event.payload["converted"] is True for event in skill_events)
        committed_events = [
            record
            for record in records
            if isinstance(record, EventRecord)
            and record.timing == "card_committed"
            and record.source_skill == MOU_CI
        ]
        assert len(committed_events) >= len(skill_events)
        assert all(event.payload["virtual"] is True for event in committed_events)
    elif filename == "scale_arbiter.py":
        assert stages[(JIAN_JI, "committed")] >= 1
        assert stages[(JIAN_JI, "completed")] == stages[(JIAN_JI, "committed")]
        assert len(applied) == len(revoked) == stages[(JIAN_JI, "completed")]
        assert all(1 <= int(record.subject) <= 8 for record in applied.values())
    else:
        assert stages[(KINDLE, "committed")] == 1
        assert stages[(KINDLE, "completed")] == 1
        assert stages[(EMBER, "opportunity")] >= 1
        assert stages[(EMBER, "started")] == stages[(EMBER, "opportunity")]
        assert stages[(EMBER, "completed")] == stages[(EMBER, "started")]
        assert len(applied) == len(revoked) == 1
        assert result.trace.final_state is not None
        players = result.trace.final_state["players"]
        assert all(not players[str(int(player))]["skills"] for player in players)
