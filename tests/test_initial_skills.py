"""Compiled general skill roster is distinct from the initial grants."""

from __future__ import annotations

from pathlib import Path

import pytest

from experiments.original_designs.dong_zhuo import (
    BAO_XI,
    BENG_HUAI,
    JIAN_JI,
    RU_JING,
)
from experiments.original_designs.guo_jia import SHENG_LUN, YI_JI
from sgs.contracts.ids import SkillId
from sgs.contracts.trace import InvocationRecord, StateRecord
from sgs.rules.sdk import (
    ContentError,
    ContentRegistry,
    ExtensionPackage,
    GeneralDef,
    SkillDef,
)
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.simulation.production import DevelopmentConfig, run_development_game

ROOT = Path(__file__).resolve().parents[1]
DONG_ZHUO_SOURCE = ROOT / "experiments" / "original_designs" / "dong_zhuo.py"
GUO_JIA_SOURCE = ROOT / "experiments" / "original_designs" / "guo_jia.py"


def _package(general: GeneralDef, *skills: SkillDef) -> ExtensionPackage:
    return ExtensionPackage(
        name="test.initial-skills",
        version="1",
        skills=skills,
        generals=(general,),
    )


def test_general_content_validates_that_initial_skills_are_declared_and_unique() -> None:
    starter = SkillDef(SkillId("test.initial-skills.starter"), "starter")
    derived = SkillDef(SkillId("test.initial-skills.derived"), "derived")

    undeclared = GeneralDef(
        "test.initial-skills.undeclared",
        "undeclared",
        "test",
        4,
        (starter.id,),
        (derived.id,),
    )
    with pytest.raises(ContentError, match="initially owns undeclared skills"):
        ContentRegistry().install(
            _package(undeclared, starter, derived),
            digest="a" * 64,
        )

    repeated = GeneralDef(
        "test.initial-skills.repeated",
        "repeated",
        "test",
        4,
        (starter.id,),
        (starter.id, starter.id),
    )
    with pytest.raises(ContentError, match="repeats an initial skill"):
        ContentRegistry().install(
            _package(repeated, starter),
            digest="b" * 64,
        )

    valid = GeneralDef(
        "test.initial-skills.valid",
        "valid",
        "test",
        4,
        (starter.id, derived.id),
        (starter.id,),
    )
    registry = ContentRegistry()
    registry.install(_package(valid, starter, derived), digest="c" * 64)
    assert registry.resolve().general("valid").initial_skills == (starter.id,)


def test_loaded_dong_zhuo_starts_with_only_bao_xi_and_ru_jing_then_awakens_in_production() -> None:
    content = ExtensionLoader().load_paths([DONG_ZHUO_SOURCE])
    definition = content.general("董卓")
    assert definition.skills == (BAO_XI, RU_JING, BENG_HUAI, JIAN_JI)
    assert definition.initial_skills == (BAO_XI, RU_JING)
    config = DevelopmentConfig(
        seed=1,
        game_id="dong-zhuo-real-initialization",
        max_phases=8,
        max_actions=40,
        policy="structured",
        generals=("董卓",) * 8,
    )

    run = run_development_game(config, content=content)

    assert run.status == "development-terminal"
    initial_players = run.trace.initial_state["players"]
    assert {
        tuple(skill for _instance, skill in initial_players[str(seat)]["skills"])
        for seat in range(1, 9)
    } == {(BAO_XI, RU_JING)}
    invocations = [
        record
        for record in run.trace.records
        if isinstance(record, InvocationRecord) and record.skill == RU_JING
    ]
    assert [(record.owner, record.status) for record in invocations] == [
        (1, "opportunity"),
        (1, "started"),
        (1, "committed"),
        (1, "completed"),
    ]
    granted = [
        record.reason
        for record in run.trace.records
        if isinstance(record, StateRecord) and record.reason.startswith("grant skill ")
    ]
    assert granted == [f"grant skill {BENG_HUAI}", f"grant skill {JIAN_JI}"]
    assert run.trace.final_state is not None
    final_players = run.trace.final_state["players"]
    assert [skill for _instance, skill in final_players["1"]["skills"]] == [
        RU_JING,
        BENG_HUAI,
        JIAN_JI,
    ]
    assert all(
        [skill for _instance, skill in final_players[str(seat)]["skills"]] == [BAO_XI, RU_JING]
        for seat in range(2, 9)
    )
    assert run_development_game(config, content=content, replay=run.trace) == run


def test_loaded_guo_jia_starts_with_both_authored_initial_skills() -> None:
    content = ExtensionLoader().load_paths([GUO_JIA_SOURCE])
    definition = content.general("郭嘉")
    assert definition.skills == (SHENG_LUN, YI_JI)
    assert definition.initial_skills == (SHENG_LUN, YI_JI)
    config = DevelopmentConfig(
        seed=2,
        game_id="guo-jia-real-initialization",
        max_phases=1,
        max_actions=1,
        policy="structured",
        generals=("郭嘉",) * 8,
    )

    run = run_development_game(config, content=content)

    initial_players = run.trace.initial_state["players"]
    assert {
        tuple(skill for _instance, skill in initial_players[str(seat)]["skills"])
        for seat in range(1, 9)
    } == {(SHENG_LUN, YI_JI)}
