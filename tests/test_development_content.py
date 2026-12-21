"""Development simulation with assigned compiled generals and pinned content."""

from __future__ import annotations

from typing import Any, cast

import pytest

from generals.sun_quan import ZHIHENG, SunQuan
from sgs.contracts.trace import InvocationRecord, StateRecord
from sgs.rules.sdk import ContentBundle, ContentError, ContentRegistry, ExtensionPackage
from sgs.simulation.production import DevelopmentConfig, run_development_game


def _content() -> ContentBundle:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.development-content",
        version="1",
        generals=(SunQuan,),
    )
    registry.install(package, digest="a" * 64)
    return registry.resolve()


def test_development_run_assigns_generals_uses_skills_and_replays_pinned_content() -> None:
    content = _content()
    config = DevelopmentConfig(
        seed=47,
        game_id="assigned-general-development",
        max_phases=24,
        policy="structured",
        generals=("孙权",) * 8,
    )

    result = run_development_game(config, content=content)

    assert result.status == "capped"
    assert "test.development-content==1#" + "a" * 64 in result.trace.rules_version
    assert result.trace.scenario["generals"] == ["孙权"] * 8
    players = result.trace.initial_state["players"]
    assert [players[str(seat)]["name"] for seat in range(1, 9)] == ["孙权"] * 8
    assert all(players[str(seat)]["max_health"] == 4 for seat in range(1, 9))
    assert all(players[str(seat)]["faction"] == "吴" for seat in range(1, 9))
    assert [
        [skill for _instance, skill in players[str(seat)]["skills"]] for seat in range(1, 9)
    ] == [[str(ZHIHENG), "standard.jiuyuan"]] * 8
    records = result.trace.records
    assert any(
        isinstance(record, InvocationRecord)
        and record.skill == ZHIHENG
        and record.status == "completed"
        for record in records
    )
    committed = [
        record
        for record in records
        if isinstance(record, InvocationRecord)
        and record.skill == ZHIHENG
        and record.status == "committed"
    ]
    assert committed
    assert all(record.owner is not None and record.instance is not None for record in committed)
    committed_ids = {record.invocation_id for record in committed}
    assert any(
        isinstance(record, StateRecord)
        and record.invocation_id in committed_ids
        and record.reason == "制衡：弃置牌"
        for record in records
    )
    skill_decisions = [
        decision
        for decision in result.trace.decisions
        if decision.context == "standard.zhiheng/discard"
    ]
    assert skill_decisions
    assert all(
        option.action is not None and option.action.kind == "select_card"
        for decision in skill_decisions
        for option in decision.view.options
    )
    assert run_development_game(config, content=content, replay=result.trace) == result


def test_general_assignment_requires_matching_content_and_exact_eight_references() -> None:
    missing = DevelopmentConfig(
        game_id="missing-general",
        max_phases=1,
        generals=("不存在的武将",) * 8,
    )
    with pytest.raises(ContentError, match="not provided"):
        run_development_game(missing)

    with pytest.raises(ValueError, match="eight general references"):
        DevelopmentConfig(generals=("孙权",) * 7)
    with pytest.raises(ValueError, match="non-empty string"):
        DevelopmentConfig(generals=("孙权",) * 7 + ("  ",))
    with pytest.raises(TypeError, match="ContentBundle"):
        run_development_game(
            DevelopmentConfig(max_phases=1),
            content=cast(Any, "not-a-bundle"),
        )
