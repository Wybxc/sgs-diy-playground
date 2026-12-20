"""Skill activity comes from automatic invocation and effect records."""

from __future__ import annotations

from collections import defaultdict

from generals.sun_quan import ZHIHENG, SunQuan
from sgs.contracts.trace import EventRecord, InvocationRecord, StateRecord
from sgs.rules.domain import BoundPlayer, RuleContext, SkillContext
from sgs.rules.sdk import ContentRegistry, ExtensionPackage
from sgs.simulation.development_diagnostics import analyze_trace
from sgs.simulation.production import DevelopmentConfig, run_development_game


def test_author_facades_expose_no_manual_skill_use_recorder() -> None:
    assert not hasattr(RuleContext, "skill_used")
    assert not hasattr(SkillContext, "skill_used")
    assert not hasattr(SkillContext, "record_use")
    assert not hasattr(BoundPlayer, "record_use")


def test_real_trace_derives_skill_activity_from_automatic_records() -> None:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.automatic-skill-traces",
            version="1",
            generals=(SunQuan,),
        ),
        digest="c" * 64,
    )
    run = run_development_game(
        DevelopmentConfig(
            seed=1,
            game_id="automatic-skill-record",
            max_phases=24,
            max_actions=120,
            policy="structured",
            generals=("孙权",) * 8,
        ),
        content=registry.resolve(),
    )
    document = run.trace
    assert run.status in {"capped", "development-terminal"}

    assert not [
        record
        for record in document.records
        if isinstance(record, EventRecord) and record.timing == "skill_used"
    ]
    by_invocation: dict[int, list[InvocationRecord]] = defaultdict(list)
    for record in document.records:
        if isinstance(record, InvocationRecord):
            by_invocation[int(record.invocation_id)].append(record)
    assert by_invocation
    for stages in by_invocation.values():
        statuses = [record.status for record in stages]
        assert "started" in statuses
        assert statuses[-1] in {"completed", "failed", "terminated"}
        assert len({(record.skill, record.owner, record.instance) for record in stages}) == 1

    committed_ids = {
        int(record.invocation_id)
        for record in document.records
        if isinstance(record, InvocationRecord) and record.status == "committed"
    }
    assert any(
        isinstance(record, StateRecord) and int(record.invocation_id or 0) in committed_ids
        for record in document.records
    )

    diagnostic = analyze_trace(
        document,
        expected_skills={ZHIHENG: "active"},
    )
    active = diagnostic.skill(ZHIHENG)
    assert active.committed == active.completed > 0
    assert len(active.invocations) == active.committed
    assert all(
        item.statuses == ("committed", "started", "completed") for item in active.invocations
    )
    assert "skill_used_events" not in active.to_dict()
