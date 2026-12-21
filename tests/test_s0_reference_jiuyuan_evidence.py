"""Full-duty evidence for 孙权·救援 and its lord-skill initialization."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from generals.sun_quan import JIUYUAN, ZHIHENG, SunQuan
from sgs.contracts.ids import PlayerId
from sgs.engine.state import SkillGrant
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.basic import PEACH, SLASH, BasicUseStatus
from sgs.simulation.production import DevelopmentConfig, run_development_game
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2 = PlayerId(1), PlayerId(2)


def _book() -> Any:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.s0-jiuyuan-evidence",
        version="1",
        generals=(SunQuan,),
    )
    registry.install(package, digest="5" * 64)
    return RuleBook(registry.resolve())


def _rescue(*, rescuer_faction: str, with_skill: bool) -> tuple[Any, Any]:
    runtime, rules, _recorder, ids = _runtime(
        {1: (SLASH, PEACH), 2: ()},
        policies={},
        triggers=_book(),
    )
    state = runtime.state
    state.players[P1].faction = rescuer_faction
    state.players[P2].faction = "吴"
    state.players[P2].role = "lord"
    state.players[P2].health = 1
    if with_skill:
        state.players[P2].skills.append(SkillGrant(1, JIUYUAN))
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, rules.use_slash(P1, ids[1][0], P2))
    assert outcome.status is BasicUseStatus.DAMAGED and outcome.damage is not None
    assert outcome.damage.dying is not None
    return outcome.damage.dying, state


@dataclass(frozen=True, slots=True)
class JiuyuanObservation:
    rescuer_faction: str
    with_skill: bool
    entered_at: int
    requested: int
    recovered: int
    health_after: int
    peach_discarded: bool
    saved: bool


def _violations(observation: JiuyuanObservation) -> set[str]:
    violations: set[str] = set()
    expected = 2 if observation.with_skill and observation.rescuer_faction == "吴" else 1
    if observation.entered_at != 0:
        violations.add("J1_ENTRY")
    if observation.requested != expected:
        violations.add("J2_AMOUNT")
    if observation.recovered != expected:
        violations.add("J3_RECOVERED")
    if observation.health_after != expected:
        violations.add("J4_HEALTH")
    if not observation.peach_discarded:
        violations.add("J5_PEACH")
    if not observation.saved:
        violations.add("J6_SURVIVAL")
    return violations


def _observe(*, faction: str, with_skill: bool) -> JiuyuanObservation:
    dying, state = _rescue(rescuer_faction=faction, with_skill=with_skill)
    rescue = dying.rescues[0].recovery
    return JiuyuanObservation(
        rescuer_faction=faction,
        with_skill=with_skill,
        entered_at=dying.entered_at_health,
        requested=rescue.requested,
        recovered=rescue.recovered,
        health_after=rescue.health_after,
        peach_discarded=len(state.hand(P1)) == 0,
        saved=state.players[P2].alive and not dying.died,
    )


def test_jiuyuan_full_duty_wu_peach_on_lord_recovers_two_matches_source_oracle() -> None:
    wu = _observe(faction="吴", with_skill=True)
    non_wu = _observe(faction="魏", with_skill=True)
    no_skill = _observe(faction="吴", with_skill=False)
    assert wu == JiuyuanObservation("吴", True, 0, 2, 2, 2, True, True)
    assert non_wu == JiuyuanObservation("魏", True, 0, 1, 1, 1, True, True)
    assert no_skill == JiuyuanObservation("吴", False, 0, 1, 1, 1, True, True)
    assert _violations(wu) == _violations(non_wu) == _violations(no_skill) == set()
    assert "J2_AMOUNT" in _violations(replace(wu, requested=1))
    assert "J2_AMOUNT" in _violations(replace(non_wu, requested=2))
    assert "J3_RECOVERED" in _violations(replace(wu, recovered=1))
    assert "J4_HEALTH" in _violations(replace(wu, health_after=1))
    assert "J5_PEACH" in _violations(replace(wu, peach_discarded=False))
    assert "J6_SURVIVAL" in _violations(replace(wu, saved=False))
    assert "J1_ENTRY" in _violations(replace(wu, entered_at=1))


def test_dynamically_granted_lord_skill_works_for_nonlord_holder() -> None:
    runtime, rules, _recorder, ids = _runtime(
        {1: (SLASH, PEACH), 2: ()},
        policies={},
        triggers=_book(),
    )
    state = runtime.state
    state.players[P1].faction = "吴"
    state.players[P2].faction = "吴"
    state.players[P2].role = "rebel"
    state.players[P2].health = 1
    instance = runtime.grant_skill(P2, JIUYUAN)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, ids[1][0], P2))

    assert instance > 0 and state.players[P2].role == "rebel"
    assert outcome.status is BasicUseStatus.DAMAGED and outcome.damage is not None
    dying = outcome.damage.dying
    assert dying is not None and dying.entered_at_health == 0
    [rescue] = dying.rescues
    assert (rescue.recovery.requested, rescue.recovery.recovered) == (2, 2)
    assert state.players[P2].alive and state.players[P2].health == 2
    assert state.invariant_violations() == []


def test_production_identity_setup_keeps_printed_lord_skill_only_on_lord() -> None:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.jiuyuan-production",
        version="1",
        generals=(SunQuan,),
    )
    registry.install(package, digest="4" * 64)
    content = registry.resolve()
    definition = content.general("孙权")
    assert (definition.name, definition.faction, definition.max_health) == ("孙权", "吴", 4)
    assert definition.skills == definition.initial_skills == (ZHIHENG, JIUYUAN)
    assert content.skill(JIUYUAN).display_name == "救援"
    assert content.skill(JIUYUAN).tags == frozenset({"lord", "locked"})
    run = run_development_game(
        DevelopmentConfig(
            seed=1,
            game_id="jiuyuan-lord-only",
            max_phases=1,
            max_actions=1,
            generals=("孙权",) * 8,
        ),
        content=content,
    )
    assert run.trace.final_state is not None
    players = run.trace.final_state["players"]
    lord_skills = [skill for _instance, skill in players["1"]["skills"]]
    assert lord_skills == [ZHIHENG, JIUYUAN]
    assert all(
        [skill for _instance, skill in players[str(seat)]["skills"]] == [ZHIHENG]
        for seat in range(2, 9)
    )
