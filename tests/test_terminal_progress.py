"""Terminal absorption must retain the progress already performed by the loop."""

from __future__ import annotations

from typing import Any

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import EventRecord
from sgs.rules.authoring import BoundPlayer, General, trigger
from sgs.rules.identity import Role
from sgs.rules.sdk import ContentBundle, ContentRegistry, ExtensionPackage
from sgs.rules.standard_military.identity import identity_victory
from sgs.rules.standard_military.loop import PLAY_ACTION_REASON, run_game
from sgs.rules.standard_military.session_state import (
    GameLoopProgress,
    standard_military_state,
)
from sgs.simulation.production import DevelopmentConfig, run_development_game
from tests.helpers import ScriptedPolicy, drive
from tests.test_standard_military_identity_rules import (
    DUEL,
    P1,
    P2,
    P3,
    P4,
    P5,
    P6,
    P7,
    P8,
    _identity_runtime,
)


def _content() -> ContentBundle:
    collapse = SkillId("test.terminal_progress.collapse")

    class Quiet(General):
        id = "test.terminal_progress.quiet"
        name = "Quiet"
        faction = "test"
        max_health = 4

    class EarlyCollapse(General):
        id = "test.terminal_progress.collapse"
        name = "Early Collapse"
        faction = "test"
        max_health = 4

        @trigger(collapse, "early collapse", "phase.start")
        async def begin(self: BoundPlayer, event: Any) -> None:
            if self.id == PlayerId(1) and event.actor == PlayerId(1):
                await self.commit_skill()
                await self.damage(self, 5)

    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.terminal-progress",
            version="1",
            generals=(Quiet, EarlyCollapse),
        ),
        digest="7" * 64,
    )
    return registry.resolve()


def test_production_terminal_keeps_phase_and_turn_progress() -> None:
    roles = {
        PlayerId(1): Role.LORD,
        PlayerId(2): Role.LOYALIST,
        PlayerId(3): Role.LOYALIST,
        PlayerId(4): Role.REBEL,
        PlayerId(5): Role.REBEL,
        PlayerId(6): Role.REBEL,
        PlayerId(7): Role.REBEL,
        PlayerId(8): Role.RENEGADE,
    }
    config = DevelopmentConfig(
        seed=73,
        game_id="terminal-progress",
        max_phases=20,
        max_actions=50,
        roles=roles,
        generals=("Early Collapse",) + ("Quiet",) * 7,
    )

    result = run_development_game(config, content=_content())

    assert result.status == "development-terminal"
    assert result.error is None
    assert result.trace.outcome is not None
    assert result.trace.outcome["stop_reason"] == "identity_victory"
    assert result.trace.outcome["phases_played"] == 1
    assert result.trace.outcome["turns_started"] == 1
    assert result.trace.outcome["actions_taken"] == 0
    phase_starts = [
        record
        for record in result.trace.records
        if isinstance(record, EventRecord) and record.timing == "phase.start"
    ]
    assert len(phase_starts) == 1
    assert phase_starts[0].status == "terminated"


def test_loop_progress_counts_action_when_terminal_occurs_during_it() -> None:
    def choose_duel(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert observation.observer == P1
        assert request.context.reason == PLAY_ACTION_REASON
        for option in view.options:
            if "决斗" in option.label and "seat-4" in option.label:
                return pick(option.handle)
        raise AssertionError("Duel action missing")

    runtime, _rules, _recorder, _ids = _identity_runtime(
        {1: (DUEL,)},
        policies={P1: ScriptedPolicy(choose_duel)},
    )
    state = runtime.state
    for player in (P2, P3, P5, P6, P7, P8):
        runtime.set_alive(player, False, reason="test setup")
    runtime.change_health(P4, -3, reason="test setup")
    runtime.scheduler = type(runtime.scheduler)(
        ("play",),
        tuple(player.id for player in state.players.values()),
        lambda player: state.players[player].alive,
    )

    victory = drive(runtime, run_game(runtime, max_phases=10))

    assert victory == identity_victory(runtime)
    assert standard_military_state(runtime).loop_progress == GameLoopProgress(
        phases_played=1,
        turns_started=1,
        actions_taken=1,
    )
