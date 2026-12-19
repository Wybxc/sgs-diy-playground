"""Trigger identity is stable, explicit, and separate from settlement order."""

from __future__ import annotations

from typing import Any

import pytest

from sgs.contracts.ids import PlayerId, SkillId
from sgs.engine.errors import TriggerIdentityError
from sgs.engine.events import GameEvent, TriggerInvocation, TriggerSource
from sgs.engine.state import GameState
from sgs.rules.authoring import BoundPlayer, General
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, Skill
from tests.helpers import build_runtime, drive

P1, P2 = PlayerId(1), PlayerId(2)
TIMING = "test.trigger_identity/probe"


def test_two_declared_triggers_on_one_skill_both_run_once() -> None:
    skill = SkillId("test.trigger_identity.echo")
    calls: list[str] = []

    class EchoPair(General):
        id = "test.trigger_identity.echo_pair"
        name = "echo-pair"
        faction = "test"
        max_health = 4

        echo = Skill("echo", id=skill)

        @echo.trigger(TIMING, priority=0)
        async def first(self: BoundPlayer, event: Any) -> None:
            del self, event
            calls.append("first")

        @echo.trigger(TIMING, priority=0)
        async def second(self: BoundPlayer, event: Any) -> None:
            del self, event
            calls.append("second")

    class Bystander(General):
        id = "test.trigger_identity.bystander"
        name = "identity-bystander"
        faction = "test"
        max_health = 4

    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.trigger-identity",
            version="1",
            generals=(EchoPair, Bystander),
        ),
        digest="8" * 64,
    )
    runtime, _rules, _recorder = build_runtime(
        generals=("echo-pair", "identity-bystander"),
        bundle=registry.resolve(),
    )

    drive(runtime, runtime.dispatch(TIMING, actor=P1, targets=(), summary="identity probe"))

    assert calls == ["first", "second"]


class _ReorderingSource(TriggerSource):
    def __init__(self, calls: list[str]) -> None:
        self.calls = calls
        self.collected = 0

    async def first(
        self, runtime: Any, event: GameEvent, player: PlayerId, instance: int | None
    ) -> None:
        del runtime, event, player, instance
        self.calls.append("first")

    async def second(
        self, runtime: Any, event: GameEvent, player: PlayerId, instance: int | None
    ) -> None:
        del runtime, event, player, instance
        self.calls.append("second")

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        del timing, event, state
        self.collected += 1
        entries = (
            TriggerInvocation(
                skill=SkillId("test.trigger_identity.first"),
                player=P2,
                instance=None,
                order=(0,),
                handler=self.first,
                declaration_id="first",
            ),
            TriggerInvocation(
                skill=SkillId("test.trigger_identity.second"),
                player=P2,
                instance=None,
                order=(1,),
                handler=self.second,
                declaration_id="second",
            ),
        )
        return entries if self.collected % 2 else tuple(reversed(entries))


def test_order_changes_do_not_repeat_or_skip_explicit_declarations() -> None:
    calls: list[str] = []
    runtime, _rules, _recorder = build_runtime()
    runtime.triggers = _ReorderingSource(calls)

    drive(runtime, runtime.dispatch(TIMING, actor=P1, targets=(), summary="reorder probe"))

    assert calls == ["first", "second"]


class _BrokenIdentitySource(TriggerSource):
    def __init__(self, invocations: tuple[TriggerInvocation, ...]) -> None:
        self.invocations = invocations

    async def noop(
        self, runtime: Any, event: GameEvent, player: PlayerId, instance: int | None
    ) -> None:
        del runtime, event, player, instance

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        del timing, event, state
        return self.invocations


def test_missing_or_duplicate_declaration_identity_is_rejected() -> None:
    runtime, _rules, _recorder = build_runtime()
    source = _BrokenIdentitySource(())
    runtime.triggers = source
    source.invocations = (
        TriggerInvocation(
            skill=SkillId("test.trigger_identity.missing"),
            player=P1,
            instance=None,
            order=(0,),
            handler=source.noop,
        ),
    )
    with pytest.raises(TriggerIdentityError, match="declaration_id"):
        drive(runtime, runtime.dispatch(TIMING, actor=P1, targets=(), summary="missing id"))

    duplicate = TriggerInvocation(
        skill=SkillId("test.trigger_identity.duplicate"),
        player=P1,
        instance=None,
        order=(0,),
        handler=source.noop,
        declaration_id="same",
    )
    source.invocations = (duplicate, duplicate)
    with pytest.raises(TriggerIdentityError, match="duplicate"):
        drive(runtime, runtime.dispatch(TIMING, actor=P1, targets=(), summary="duplicate id"))
