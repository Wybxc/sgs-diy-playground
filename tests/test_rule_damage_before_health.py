"""Damage outcomes report health immediately before application after before windows."""

from __future__ import annotations

from sgs.contracts.ids import PlayerId, SkillId
from sgs.engine.events import GameEvent, TriggerInvocation, TriggerSource
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState
from sgs.rules.domain import RuleContext
from sgs.rules.domain.context_profiles import wrap_runtime_context
from tests.helpers import build_runtime, drive

P1, P2 = PlayerId(1), PlayerId(2)


class HealBeforeDamage(TriggerSource):
    async def heal(
        self,
        runtime: GameRuntime,
        event: GameEvent,
        player: PlayerId,
        instance: int | None,
    ) -> None:
        del event, instance
        await wrap_runtime_context(runtime).recover_health(
            player,
            1,
            reason="test before-window recovery",
            actor=player,
        )

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        del state
        if timing != "damage.before" or event.targets != (P2,):
            return ()
        return (
            TriggerInvocation(
                skill=SkillId("test.damage-before/heal"),
                player=P2,
                instance=None,
                order=(0, 0, 0),
                handler=self.heal,
                declaration_id="test.damage-before/heal",
            ),
        )


def test_damage_outcome_hp_before_reflects_health_changed_in_before_window() -> None:
    runtime, _rules, _recorder = build_runtime()
    runtime.state.players[P2].health = 3
    runtime.triggers = HealBeforeDamage()

    outcome = drive(runtime, RuleContext.wrap(runtime).damage(P1, P2, 1))

    assert runtime.state.players[P2].health == 3
    assert outcome.hp_before == 4
    assert outcome.hp_reduced == 1
    assert outcome.hp_after_application == 3
    assert outcome.hp_before - outcome.hp_reduced == outcome.hp_after_application
