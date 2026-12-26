"""A bounded production Effect budget spans one whole game, including nested frames."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import DecisionRecord, InvocationRecord
from sgs.effects import CleanupViolationError
from sgs.rules.authoring import (
    PHASE_START,
    BoundPlayer,
    General,
    Skill,
    TriggerActivation,
    trigger,
)
from sgs.rules.identity import Role
from sgs.rules.sdk import ContentBundle, ContentRegistry, ExtensionPackage, OncePerTurn
from sgs.simulation.development_experiment import (
    ExperimentSpec,
    ExperimentVariant,
    run_development_experiment,
)
from sgs.simulation.policy_experiment import (
    PolicyExperimentSpec,
    PolicyVariant,
    run_policy_experiment,
)
from sgs.simulation.production import (
    DEFAULT_MAX_EFFECTS,
    DevelopmentConfig,
    run_development_game,
    uniform_policy_factory,
)
from sgs.simulation.trace_report import analyze_traces, render_trace_report_markdown

P1 = PlayerId(1)
ENDLESS = SkillId("test.production_effect_budget.endless")
ENDLESS_GENERAL_ID = "test.production_effect_budget.endless_general"
ENDLESS_GENERAL_NAME = "endless-budget"
QUIET_GENERAL_ID = "test.production_effect_budget.quiet"
QUIET_GENERAL_NAME = "quiet-budget"

ROSTER = {
    PlayerId(1): Role.LORD,
    PlayerId(2): Role.LOYALIST,
    PlayerId(3): Role.LOYALIST,
    PlayerId(4): Role.REBEL,
    PlayerId(5): Role.REBEL,
    PlayerId(6): Role.REBEL,
    PlayerId(7): Role.REBEL,
    PlayerId(8): Role.RENEGADE,
}


def _bundle(*generals: type[General]) -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.production-effect-budget",
            version="1",
            generals=generals,
        ),
        digest="e" * 64,
    )
    return registry.resolve()


def _endless_content(finalized: list[str]) -> ContentBundle:
    class Quiet(General):
        id = QUIET_GENERAL_ID
        name = QUIET_GENERAL_NAME
        faction = "test"
        max_health = 4

    class Endless(General):
        id = ENDLESS_GENERAL_ID
        name = ENDLESS_GENERAL_NAME
        faction = "test"
        max_health = 4

        @trigger(
            ENDLESS,
            "infinite nested effect requests",
            PHASE_START.where(lambda owner, event: event.actor == owner.id),
            activation=TriggerActivation.MANDATORY,
        )
        async def loop(self: BoundPlayer, event: Any) -> None:
            del event
            try:
                while True:
                    await self.confirm(
                        "继续请求效果？",
                        accept_label="继续",
                        decline_label="停止",
                        key="loop",
                    )
            finally:
                finalized.append("entered")
                try:
                    await self.confirm(
                        "清理阶段不应发起新效果",
                        accept_label="是",
                        decline_label="否",
                        key="cleanup",
                    )
                except CleanupViolationError:
                    finalized.append("effect-blocked")

    return _bundle(Endless, Quiet)


def _collapse_content() -> ContentBundle:
    collapse = SkillId("test.production_effect_budget.collapse")

    class Quiet(General):
        id = QUIET_GENERAL_ID
        name = QUIET_GENERAL_NAME
        faction = "test"
        max_health = 4

    class Collapse(General):
        id = "test.production_effect_budget.collapse_general"
        name = "collapse-budget"
        faction = "test"
        max_health = 5

        @trigger(
            collapse,
            "collapse the lord at the first phase start",
            PHASE_START.where(lambda owner, event: owner.id == P1 and event.actor == P1),
            activation=TriggerActivation.MANDATORY,
        )
        async def collapse_lord(self: BoundPlayer, event: Any) -> None:
            del event
            await self.damage(self, 5)

    return _bundle(Collapse, Quiet)


def test_production_effect_budget_caps_infinite_chain_and_blocks_cleanup_effects() -> None:
    finalized: list[str] = []
    content = _endless_content(finalized)
    config = DevelopmentConfig(
        seed=401,
        game_id="production-effect-budget-infinite",
        max_phases=4,
        max_actions=40,
        max_effects=280,
        roles=ROSTER,
        generals=(ENDLESS_GENERAL_NAME,) + (QUIET_GENERAL_NAME,) * 7,
    )

    run = run_development_game(config, content=content)

    assert run.status == "capped"
    assert run.error is None
    assert run.trace.scenario["max_effects"] == 280
    assert run.trace.outcome == {
        "status": "capped",
        "stop_reason": "max_effects",
        "phases_played": 1,
        "turns_started": 1,
        "actions_taken": 0,
        "alive": list(range(1, 9)),
        "victory": None,
        "draw": None,
        "effect_budget": 280,
        "effects_interpreted": 280,
    }
    assert finalized == ["entered", "effect-blocked"]
    decisions = [record for record in run.trace.records if isinstance(record, DecisionRecord)]
    assert any(record.context == f"{ENDLESS}/loop" for record in decisions)
    assert not any(record.context == f"{ENDLESS}/cleanup" for record in decisions)
    invocations = [
        record
        for record in run.trace.records
        if isinstance(record, InvocationRecord) and record.skill == ENDLESS
    ]
    assert [record.status for record in invocations][-1] == "failed"

    report = analyze_traces((run.trace,))
    assert report["dataset"]["status_counts"] == {"capped": 1}
    assert report["dataset"]["failed_runs"] == 0
    [capped] = report["termination"]["capped_runs"]
    assert capped["stop_reason"] == "max_effects"
    assert capped["effect_budget"] == 280
    assert capped["effects_interpreted"] == 280
    assert capped["effect_budget_fraction"] == 1.0
    assert "max_effects" in render_trace_report_markdown(report)

    replayed = run_development_game(config, content=content, replay=run.trace)
    assert replayed.trace == run.trace
    assert finalized == ["entered", "effect-blocked", "entered", "effect-blocked"]


def test_production_normal_terminal_is_unchanged_by_an_unused_effect_budget() -> None:
    content = _collapse_content()
    config = DevelopmentConfig(
        seed=409,
        game_id="production-effect-budget-terminal",
        max_phases=8,
        max_actions=40,
        max_effects=1000,
        roles=ROSTER,
        generals=("collapse-budget",) + (QUIET_GENERAL_NAME,) * 7,
    )

    run = run_development_game(config, content=content)

    assert run.status == "development-terminal"
    assert run.error is None
    assert run.trace.scenario["max_effects"] == 1000
    assert run.trace.outcome is not None
    assert run.trace.outcome["stop_reason"] == "identity_victory"
    assert run.trace.outcome["status"] == "development-terminal"


def test_development_config_validates_budget_and_replays_legacy_scenario_without_field() -> None:
    with pytest.raises(ValueError, match="effect budgets must be positive"):
        DevelopmentConfig(max_effects=0)
    legacy_config = DevelopmentConfig(
        seed=419,
        game_id="legacy-effect-budget",
        max_phases=1,
        max_actions=5,
    )
    result = run_development_game(legacy_config)
    legacy_trace = replace(
        result.trace,
        scenario={
            key: value for key, value in result.trace.scenario.items() if key != "max_effects"
        },
    )

    assert DevelopmentConfig.from_document(legacy_trace) == legacy_config
    assert legacy_config.max_effects == DEFAULT_MAX_EFFECTS
    assert (
        run_development_game(
            DevelopmentConfig.from_document(legacy_trace),
            content=ContentRegistry().resolve(),
            replay=legacy_trace,
        ).trace
        == result.trace
    )


def test_effect_budget_cap_propagates_through_development_and_policy_experiments() -> None:
    finalized: list[str] = []
    content = _endless_content(finalized)
    development = run_development_experiment(
        ExperimentSpec(
            experiment_id="effect-budget-development",
            seeds=(431,),
            generals=(ENDLESS_GENERAL_NAME,) + (QUIET_GENERAL_NAME,) * 7,
            skill_modes={ENDLESS: "trigger"},
            max_phases=4,
            max_actions=20,
            max_effects=280,
            roles=ROSTER,
        ),
        (ExperimentVariant("endless", content),),
        baseline="endless",
        treatment="endless",
    )
    aggregate = development["variants"]["endless"]["aggregate"]
    assert development["config"]["max_effects"] == 280
    assert aggregate["status_counts"] == {"capped": 1}
    assert aggregate["capped_stop_reasons"] == {"max_effects": 1}
    assert aggregate["failed_runs"] == 0

    policy_report = run_policy_experiment(
        PolicyExperimentSpec(
            experiment_id="effect-budget-policy",
            seeds=(433,),
            generals=(ENDLESS_GENERAL_NAME,) + (QUIET_GENERAL_NAME,) * 7,
            roles=ROSTER,
            max_phases=4,
            max_actions=20,
            max_effects=280,
        ),
        (PolicyVariant("uniform", uniform_policy_factory),),
        content=content,
        baseline="uniform",
    )
    policy_aggregate = policy_report["variants"]["uniform"]["aggregate"]
    assert policy_report["config"]["max_effects"] == 280
    assert policy_report["status_totals"] == {"capped": 1}
    assert policy_aggregate["capped_stop_reasons"] == {"max_effects": 1}
    assert policy_aggregate["failed_runs"] == 0


def test_same_window_grant_reentry_keeps_instance_limits_and_replays_as_capped() -> None:
    """A new grant can join this timing. Replacing it forever is an author bug."""

    class Quiet(General):
        id = QUIET_GENERAL_ID
        name = QUIET_GENERAL_NAME
        faction = "test"
        max_health = 4

    class Reenter(General):
        id = ENDLESS_GENERAL_ID
        name = ENDLESS_GENERAL_NAME
        faction = "test"
        max_health = 4
        loop = Skill("再授", id=ENDLESS)

        @loop.trigger(
            PHASE_START.where(lambda owner, event: event.actor == owner.id),
            limit=OncePerTurn(),
            activation=TriggerActivation.MANDATORY,
        )
        async def restart(self: BoundPlayer, event: Any) -> None:
            await self.revoke_skill(self.instance)
            assert not self.holds_current_grant
            await self.grant_skill(ENDLESS)
            assert self.has_skill(ENDLESS) and not self.holds_current_grant

    content = _bundle(Reenter, Quiet)
    config = DevelopmentConfig(
        seed=406,
        game_id="production-effect-budget-regrant",
        max_phases=4,
        max_actions=40,
        max_effects=280,
        roles=ROSTER,
        generals=(ENDLESS_GENERAL_NAME,) + (QUIET_GENERAL_NAME,) * 7,
    )
    run = run_development_game(config, content=content)
    assert run.status == "capped" and run.error is None
    assert run.trace.outcome is not None and run.trace.final_state is not None
    assert run.trace.outcome["stop_reason"] == "max_effects"
    assert run.trace.outcome["victory"] is None and run.trace.outcome["draw"] is None
    commits = [
        r
        for r in run.trace.records
        if isinstance(r, InvocationRecord) and r.skill == ENDLESS and r.status == "committed"
    ]
    assert len({r.event_id for r in commits}) == 1 and commits[0].event_id is not None
    assert len({r.instance for r in commits}) == len(commits) > 3
    assert len(run.trace.final_state["counters"]) <= 1
    assert run_development_game(config, content=content, replay=run.trace).trace == run.trace
