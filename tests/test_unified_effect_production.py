"""Production-path checks for unified effect execution, absorption and faults."""

from __future__ import annotations

from typing import Any, cast

import pytest

from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.effects import Completed, Terminated
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.authoring import BoundPlayer, General, PlayerRef, trigger
from sgs.rules.domain.interpreter import run_rule_program
from sgs.rules.identity import Victory, VictoryReason, WinningSide
from sgs.rules.sdk import ContentBundle, ContentRegistry, ExtensionPackage
from sgs.rules.sdk.registry import RuleBook
from sgs.rules.standard_military.identity import (
    IDENTITY_VICTORY_EVENT,
    identity_victory,
)
from tests.helpers import build_runtime, enter_play
from tests.test_standard_military_identity_rules import (
    P1,
    P2,
    P4,
    P8,
    REBELS,
    _events,
    _identity_runtime,
)


def _bundle(*classes: type[General]) -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.unified-effects",
            version="1",
            generals=classes,
        ),
        digest="9" * 64,
    )
    return registry.resolve()


async def _dispatch(
    runtime: Any,
    timing: str,
    *,
    actor: PlayerId,
    summary: str,
) -> Any:
    return await runtime.dispatch(
        timing,
        actor=actor,
        targets=(),
        summary=summary,
    )


def test_nested_skill_terminal_closes_frames_and_blocks_decisions_and_effects() -> None:
    skill = SkillId("test.unified.terminal_chain")
    timing = "test.unified.terminal_chain"
    calls: list[str] = []

    class TerminalChain(General):
        id = "test.unified.terminal_chain"
        name = "terminal-chain"
        faction = "test"
        max_health = 4

        @trigger(skill, "terminal chain", timing)
        async def watch(self: BoundPlayer, _event: Any) -> None:
            calls.append("handler:start")
            try:
                await self.commit_skill()
                await self.damage(PlayerRef(P1), 4)
                calls.append("after-inner")
                await self.confirm("must not ask", key="outer.decision")
            finally:
                calls.append("finally")
                try:
                    await self.draw(1)
                except BaseException:
                    calls.append("finally:caught")
                    cast(Any, self._context)._engine.change_health(P2, -1, reason="post-terminal")

    runtime, rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    runtime.change_health(P1, -4, reason="test setup")
    runtime.grant_skill(P8, skill)
    runtime.triggers = RuleBook(_bundle(TerminalChain))
    enter_play(runtime, P1, 1)
    hand_before = state.hand(P8)
    health_before = state.players[P2].health

    outcome = run_rule_program(
        runtime,
        _dispatch(runtime, timing, actor=P8, summary="outer trigger"),
    )

    victory = Victory(WinningSide.REBELS, REBELS, VictoryReason.REBELS_ON_LORD_DEATH)
    assert outcome == Terminated(victory)
    assert identity_victory(runtime) == victory
    assert "handler:start" in calls and "finally" in calls
    assert "after-inner" not in calls
    assert state.hand(P8) == hand_before
    assert state.players[P2].health == health_before
    assert state.hand(P8) == ()
    assert state.invariant_violations() == []
    assert rules.context.resolutions.stack == ()

    records = recorder.records
    assert not [
        record
        for record in records
        if isinstance(record, DecisionRecord) and "outer.decision" in record.context
    ]
    skill_stages = [
        record
        for record in records
        if isinstance(record, InvocationRecord) and record.skill == skill
    ]
    assert [record.status for record in skill_stages] == [
        "opportunity",
        "started",
        "committed",
        "terminated",
    ]
    outer_event = next(
        record for record in records if isinstance(record, EventRecord) and record.timing == timing
    )
    assert outer_event.status == "terminated"
    victories = [record for record in _events(recorder) if record.timing == IDENTITY_VICTORY_EVENT]
    assert len(victories) == 1 and victories[0].status == "completed"
    assert not [
        record
        for record in _events(recorder)
        if record.timing == "cards_drawn" and record.actor == P8
    ]


def test_nonterminal_participant_death_still_lets_outer_skill_continue() -> None:
    skill = SkillId("test.unified.nonterminal_death")
    timing = "test.unified.nonterminal_death"
    drawn_counts: list[int] = []

    class ContinueAfterDeath(General):
        id = "test.unified.continue_after_death"
        name = "continue-after-death"
        faction = "test"
        max_health = 4

        @trigger(skill, "continue after death", timing)
        async def watch(self: BoundPlayer, _event: Any) -> None:
            await self.commit_skill()
            await self.damage(PlayerRef(P4), 4)
            drawn = await self.draw(1, message="outer unrelated draw")
            drawn_counts.append(len(drawn))

    runtime, _rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    runtime.grant_skill(P8, skill)
    runtime.triggers = RuleBook(_bundle(ContinueAfterDeath))
    enter_play(runtime, P1, 1)
    hand_before = len(state.hand(P8))

    outcome = run_rule_program(
        runtime,
        _dispatch(runtime, timing, actor=P8, summary="nonterminal outer trigger"),
    )

    assert isinstance(outcome, Completed)
    assert identity_victory(runtime) is None
    assert not state.players[P4].alive
    assert drawn_counts == [1]
    assert len(state.hand(P8)) == hand_before + 4  # rebel reward 3 + unrelated outer draw 1
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    records = recorder.records
    stages = [
        record
        for record in records
        if isinstance(record, InvocationRecord) and record.skill == skill
    ]
    assert [record.status for record in stages] == [
        "opportunity",
        "started",
        "committed",
        "completed",
    ]
    outer_event = next(
        record for record in records if isinstance(record, EventRecord) and record.timing == timing
    )
    assert outer_event.status == "completed"
    assert any(
        event.timing == "cards_drawn" and event.actor == P8 and event.payload.get("count") == 1
        for event in _events(recorder)
    )
    assert state.invariant_violations() == []


def test_author_fault_propagates_as_failure_not_normal_terminal() -> None:
    skill = SkillId("test.unified.fault")
    timing = "test.unified.fault"

    class Fault(General):
        id = "test.unified.fault"
        name = "fault"
        faction = "test"
        max_health = 4

        @trigger(skill, "fault", timing)
        async def watch(self: BoundPlayer, _event: Any) -> None:
            raise RuntimeError("author rule fault")

    runtime, _rules, recorder, _ids = _identity_runtime({})
    runtime.grant_skill(P8, skill)
    runtime.triggers = RuleBook(_bundle(Fault))
    enter_play(runtime, P1, 1)

    with pytest.raises(RuntimeError, match="author rule fault"):
        run_rule_program(
            runtime,
            _dispatch(runtime, timing, actor=P8, summary="faulting outer trigger"),
        )

    assert runtime.terminal is None
    assert identity_victory(runtime) is None
    stages = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == skill
    ]
    assert [record.status for record in stages] == ["opportunity", "started", "failed"]
    event = next(
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == timing
    )
    assert event.status == "failed"
    assert not any(
        isinstance(record, EventRecord) and record.status == "terminated"
        for record in recorder.records
    )


def test_trigger_identity_stays_stable_when_turn_anchor_order_changes() -> None:
    skill = SkillId("test.unified.stable_trigger")
    timing = "test.unified.stable_trigger"
    calls: list[PlayerId] = []

    class AnchorKiller(General):
        id = "test.unified.anchor_killer"
        name = "anchor-killer"
        faction = "test"
        max_health = 4

        @trigger(skill, "stable trigger", timing)
        async def watch(self: BoundPlayer, _event: Any) -> None:
            await self.commit_skill()
            calls.append(self.id)
            await self.damage(PlayerRef(PlayerId(1)), 4)

    class Bystander(General):
        id = "test.unified.anchor_bystander"
        name = "anchor-bystander"
        faction = "test"
        max_health = 4

    runtime, _rules, recorder = build_runtime(
        generals=("anchor-bystander", "anchor-killer"),
        bundle=_bundle(Bystander, AnchorKiller),
    )
    runtime.set_phase_context(1, PlayerId(1), "play")

    outcome = run_rule_program(
        runtime,
        _dispatch(runtime, timing, actor=PlayerId(1), summary="anchor change probe"),
    )

    assert isinstance(outcome, Completed)
    assert calls == [PlayerId(2)]
    assert not runtime.state.players[PlayerId(1)].alive
    stages = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == skill
    ]
    assert [record.status for record in stages] == [
        "opportunity",
        "started",
        "committed",
        "completed",
    ]
