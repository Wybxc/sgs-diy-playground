"""Whole-game usage identity, scope and reacquisition evidence."""

from __future__ import annotations

from typing import Any

from sgs.contracts.ids import PlayerId, SkillId
from sgs.rules.authoring import (
    DAMAGE_AFTER,
    BoundPlayer,
    Damage,
    General,
    OncePerGame,
    Skill,
    TriggerActivation,
)
from sgs.rules.domain import RuleContext
from sgs.rules.sdk import (
    ONCE_PER_GAME_COUNTER,
    ContentBundle,
    ContentRegistry,
    ExtensionPackage,
)
from tests.helpers import build_runtime, drive

P1 = PlayerId(1)
P2 = PlayerId(2)
SKILL = SkillId("test.once-per-game.shared")


class _Bystander(General):
    id = "test.once-per-game.bystander"
    name = "once-per-game-bystander"
    faction = "test"
    max_health = 4


def _bundle(probe: type[General]) -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.once-per-game",
            version="1",
            generals=(probe, _Bystander),
        ),
        digest="6" * 64,
    )
    return registry.resolve()


def _probe(
    active_calls: list[PlayerId],
    trigger_calls: list[int],
) -> type[General]:
    class DualEntryProbe(General):
        id = "test.once-per-game.dual-entry"
        name = "once-per-game-dual-entry"
        faction = "test"
        max_health = 4

        declaration = Skill("整局共识额度", id=SKILL)

        @declaration.active(
            offer="探针：发动整局限一次的主动入口",
            when=lambda self: True,
            limit=OncePerGame(),
        )
        async def active_entry(self: BoundPlayer) -> None:
            active_calls.append(self.id)

        @declaration.trigger(
            DAMAGE_AFTER.where(lambda self, event: event.target == self.id),
            activation=TriggerActivation.MANDATORY,
            limit=OncePerGame(),
        )
        async def trigger_entry(self: BoundPlayer, event: Damage) -> None:
            del self
            trigger_calls.append(event.amount)

    return DualEntryProbe


def test_once_per_game_is_shared_by_active_and_trigger_entries_and_ignores_turn_scope() -> None:
    active_calls: list[PlayerId] = []
    trigger_calls: list[int] = []
    probe = _probe(active_calls, trigger_calls)

    def activate(runtime: Any, rules: Any) -> None:
        requests = rules.active_requests(runtime, runtime.state, P2)
        assert len(requests) == 1
        instance, definition, request = requests[0]
        assert definition.active is not None
        drive(runtime, definition.active.execute(runtime, P2, instance, request))

    active_first, active_rules, _recorder = build_runtime(
        generals=("once-per-game-bystander", "once-per-game-dual-entry"),
        bundle=_bundle(probe),
    )
    active_first.set_phase_context(1, P2, "play")
    activate(active_first, active_rules)
    assert active_calls == [P2]
    assert active_first.counter(P2, 1, ONCE_PER_GAME_COUNTER) == 1
    assert active_first.state.usage_scopes[(P2, 1, ONCE_PER_GAME_COUNTER)] == ("game", 0)
    assert active_rules.active_requests(active_first, active_first.state, P2) == ()

    damage = RuleContext.wrap(active_first).damage
    assert drive(active_first, damage(P1, P2, 1)).dealt == 1
    assert trigger_calls == []
    active_first.set_phase_context(2, P1, "draw")
    assert active_rules.active_requests(active_first, active_first.state, P2) == ()
    assert active_first.counter(P2, 1, ONCE_PER_GAME_COUNTER) == 1
    assert active_first.state.usage_scopes[(P2, 1, ONCE_PER_GAME_COUNTER)] == ("game", 0)

    active_calls.clear()
    trigger_first, trigger_rules, _recorder = build_runtime(
        generals=("once-per-game-bystander", "once-per-game-dual-entry"),
        bundle=_bundle(probe),
    )
    trigger_first.set_phase_context(1, P1, "play")
    trigger_damage = RuleContext.wrap(trigger_first).damage
    assert drive(trigger_first, trigger_damage(P1, P2, 1)).dealt == 1
    assert trigger_calls == [1]
    assert trigger_first.counter(P2, 1, ONCE_PER_GAME_COUNTER) == 1
    assert trigger_rules.active_requests(trigger_first, trigger_first.state, P2) == ()
    trigger_first.set_phase_context(2, P2, "play")
    assert trigger_rules.active_requests(trigger_first, trigger_first.state, P2) == ()


def test_once_per_game_belongs_to_concrete_grant_and_new_grant_has_fresh_quota() -> None:
    calls: list[int] = []
    probe = _probe([], calls)
    runtime, _rules, recorder = build_runtime(
        generals=("once-per-game-bystander", "once-per-game-dual-entry"),
        bundle=_bundle(probe),
    )

    def grant() -> int:
        instance = drive(runtime, runtime.grant_skill_effect(P2, SKILL))
        assert isinstance(instance, int)
        return instance

    def hit(amount: int = 1) -> None:
        damage = RuleContext.wrap(runtime).damage
        assert drive(runtime, damage(P1, P2, amount)).dealt == amount

    drive(runtime, runtime.revoke_skill_effect(P2, 1, reason="证据：移除编译时授予"))
    first = grant()
    second = grant()
    assert (first, second) == (2, 3)
    runtime.set_phase_context(1, P1, "play")
    hit()
    assert calls == [1, 1]
    assert runtime.counter(P2, first, ONCE_PER_GAME_COUNTER) == 1
    assert runtime.counter(P2, second, ONCE_PER_GAME_COUNTER) == 1

    # Whole-game scope never expires on a new turn or phase.
    runtime.set_phase_context(2, P2, "draw")
    runtime.change_health(P2, 4, reason="测试：补满体力以继续受伤窗口")
    hit()
    assert calls == [1, 1]

    drive(runtime, runtime.revoke_skill_effect(P2, first, reason="证据：失去旧授予"))
    regranted = grant()
    assert regranted > second
    runtime.change_health(P2, 4, reason="测试：补满体力以继续受伤窗口")
    hit()
    assert calls == [1, 1, 1]
    assert runtime.counter(P2, second, ONCE_PER_GAME_COUNTER) == 1
    assert runtime.counter(P2, regranted, ONCE_PER_GAME_COUNTER) == 1

    # A different character using the same SkillId has an independent quota.
    other = drive(runtime, runtime.grant_skill_effect(P1, SKILL))
    assert isinstance(other, int)
    damage = RuleContext.wrap(runtime).damage
    assert drive(runtime, damage(P2, P1, 1)).dealt == 1
    assert calls == [1, 1, 1, 1]
    assert runtime.counter(P1, other, ONCE_PER_GAME_COUNTER) == 1
    assert runtime.counter(P2, regranted, ONCE_PER_GAME_COUNTER) == 1
    assert [record.reason for record in recorder.ordered() if hasattr(record, "reason")].count(
        f"set counter {ONCE_PER_GAME_COUNTER}"
    ) == 4
