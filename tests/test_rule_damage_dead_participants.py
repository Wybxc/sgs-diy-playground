"""Damage windows survive nonterminal source/target death per historical H/O sections."""

from __future__ import annotations

from typing import Any

import pytest

from generals.xia_hou_dun import GANGLIE, XiahouDun
from sgs.contracts.ids import CardEffectId, CardId, PlayerId, SkillId
from sgs.contracts.trace import EventRecord, StateRecord
from sgs.engine.events import GameEvent, TriggerInvocation, TriggerSource
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.authoring import (
    DAMAGE_AFTER,
    DAMAGE_BEFORE,
    DAMAGE_CAUSED,
    DAMAGE_RECEIVED,
    DAMAGE_SETTLED,
    DEATH_TIME,
    DYING_ENTER,
    BoundPlayer,
    Damage,
    DamageEditor,
    General,
    Skill,
)
from sgs.rules.domain.context_profiles import wrap_runtime_context
from sgs.rules.domain.dying import die
from sgs.rules.sdk import RuleBook
from sgs.rules.standard_military.identity import (
    identity_deaths,
    identity_interrupted,
    identity_victory,
)
from sgs.rules.standard_military.tricks import ARCHERY, TrickCardRules
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import drive, enter_play
from tests.test_standard_military_identity_rules import (
    P2,
    P3,
    P4,
    P5,
    _identity_runtime,
)
from tests.test_trigger_limits import _bundle


class NestedDamageDuringBefore(TriggerSource):
    """Resolve one nested lethal damage instance while an outer before window is open."""

    def __init__(
        self,
        *,
        outer_target: PlayerId,
        outer_amount: int,
        nested_source: PlayerId,
        nested_target: PlayerId,
    ) -> None:
        self.outer_target = outer_target
        self.outer_amount = outer_amount
        self.nested_source = nested_source
        self.nested_target = nested_target
        self.applied = False

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        del state
        if (
            self.applied
            or timing != "damage.before"
            or event.targets != (self.outer_target,)
            or event.payload.get("amount") != self.outer_amount
        ):
            return ()

        async def handle(
            runtime: GameRuntime, event: GameEvent, player: PlayerId, instance: int | None
        ) -> None:
            del event, player, instance
            self.applied = True
            await wrap_runtime_context(runtime).resolve_damage(
                self.nested_source,
                self.nested_target,
                4,
                source_skill=SkillId("test.damage-death/nested-lethal"),
            )

        return (
            TriggerInvocation(
                skill=SkillId("test.damage-death/nested-lethal"),
                player=P2,
                instance=None,
                order=(0, 0, 0),
                handler=handle,
                declaration_id="test.damage-death/nested-lethal",
            ),
        )


def _events(recorder: MemoryRecorder) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def test_target_dying_during_before_window_still_completes_outer_damage_timings() -> None:
    runtime, rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    trigger = NestedDamageDuringBefore(
        outer_target=P4,
        outer_amount=1,
        nested_source=P2,
        nested_target=P4,
    )
    runtime.triggers = trigger
    enter_play(runtime, P2, 1)

    outcome = drive(runtime, rules.context.resolve_damage(P2, P4, 1))

    assert trigger.applied
    assert outcome.requested == 1 and outcome.dealt == 1
    assert outcome.hp_before == 0 and outcome.hp_reduced == 0
    assert outcome.hp_after_application == 0 and outcome.hp_after_resolution == 0
    assert outcome.dying is None and not outcome.alive_after_resolution
    assert not state.players[P4].alive and state.players[P4].health == 0
    assert identity_victory(runtime) is None
    events = _events(recorder)
    before = sorted(
        (event for event in events if event.timing == "damage.before"),
        key=lambda event: event.seq,
    )
    after = sorted(
        (event for event in events if event.timing == "damage.after"),
        key=lambda event: event.seq,
    )
    assert len(before) == 2 and len(after) == 2
    assert [event.payload["amount"] for event in before] == [1, 4]
    outer_after = after[-1]
    assert outer_after.payload["amount"] == 1
    assert outer_after.payload["alive"] is False
    assert outer_after.payload["health_after"] == 0
    assert state.invariant_violations() == []


def test_source_dying_during_before_window_still_completes_outer_damage_timings() -> None:
    runtime, rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    trigger = NestedDamageDuringBefore(
        outer_target=P5,
        outer_amount=1,
        nested_source=P2,
        nested_target=P2,
    )
    runtime.triggers = trigger
    enter_play(runtime, P2, 1)

    outcome = drive(runtime, rules.context.resolve_damage(P2, P5, 1))

    assert trigger.applied
    assert not state.players[P2].alive
    assert state.players[P2].health == 0
    assert outcome.dealt == 1 and outcome.hp_reduced == 1
    assert state.players[P5].health == 3 and outcome.alive_after_resolution
    assert identity_victory(runtime) is None
    after = sorted(
        (event for event in _events(recorder) if event.timing == "damage.after"),
        key=lambda event: event.seq,
    )
    assert len(after) == 2
    assert after[-1].actor is None and after[-1].targets == (P5,)
    assert after[-1].payload["source"] is None
    assert after[0].actor is None and after[0].targets == (P2,)
    assert after[-1].payload["alive"] is True
    assert state.invariant_violations() == []


def test_death_flow_sets_positive_health_to_zero_before_departure() -> None:
    runtime, rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    assert state.players[P4].health == 4

    drive(runtime, die(rules.context, P4, None))

    assert not state.players[P4].alive
    assert state.players[P4].health == 0
    assert identity_victory(runtime) is None
    records = recorder.records
    death = next(
        record for record in records if isinstance(record, EventRecord) and record.timing == "death"
    )
    health_records = [
        record
        for record in records
        if isinstance(record, StateRecord)
        and record.seq < death.seq
        and any(operation.path == ("players", "4", "health") for operation in record.operations)
    ]
    assert health_records and health_records[-1].reason == "死亡流程将体力改为0"
    assert state.invariant_violations() == []


def test_nested_source_death_cannot_award_cards_to_a_dead_killer() -> None:
    runtime, rules, recorder, _ids = _identity_runtime({})
    trigger = NestedDamageDuringBefore(
        outer_target=P5,
        outer_amount=4,
        nested_source=P2,
        nested_target=P2,
    )
    runtime.triggers = trigger
    enter_play(runtime, P2, 1)
    outcome = drive(runtime, rules.context.resolve_damage(P2, P5, 4))

    assert trigger.applied and outcome.dying and outcome.dying.died
    assert outcome.dying.source is None
    assert not identity_interrupted(runtime) and identity_victory(runtime) is None
    assert not runtime.state.hand(P2)
    assert [d.consequences.deceased for d in identity_deaths(runtime)] == [P2, P5]
    assert not any(d.consequences.draw_reward or d.drawn for d in identity_deaths(runtime))
    records = [e for e in recorder.ordered() if isinstance(e, EventRecord) and e.targets == (P5,)]
    assert [
        (e.timing, e.actor)
        for e in records
        if e.timing
        in {"damage.before", "dying.enter", "identity.death_settled", "death", "damage.after"}
    ] == [
        ("damage.before", P2),
        ("dying.enter", None),
        ("identity.death_settled", None),
        ("death", None),
        ("damage.after", None),
    ]
    assert runtime.state.invariant_violations() == []


def test_absent_damage_source_does_not_erase_channel_or_suppress_windows() -> None:
    runtime, rules, recorder, _ids = _identity_runtime({})
    enter_play(runtime, P3, 1)
    drive(runtime, die(rules.context, P2, None))
    skill = SkillId("probe.channel")
    result = drive(
        runtime,
        rules.context.resolve_damage(
            P2, P5, 1, card=CardId(11), source_skill=skill, source_effect=CardEffectId(77)
        ),
    )
    assert result.hp_reduced == 1
    windows = [
        r
        for r in recorder.ordered()
        if isinstance(r, EventRecord) and r.timing in ("damage.before", "damage.after")
    ]
    assert len(windows) == 2
    for event in windows:
        assert event.actor is None and event.payload["source"] is None
        assert event.source_card == 11 and event.source_skill == skill
        assert event.payload["source_effect"] == 77


@pytest.mark.parametrize("window", ["before", "dying", "death", "after"])
def test_later_listeners_read_live_sources_without_rewriting_opening_facts(window: str) -> None:
    observed = []
    interrupt = SkillId("probe.interrupt")
    watch = SkillId("probe.watch")

    class Probe(General):
        id = "probe.source"
        name = "交错"
        faction = "test"
        max_health = 4

        death = Skill("中断", id=interrupt)
        observer = Skill("旁观", id=watch)

        @death.trigger(DAMAGE_BEFORE.where(lambda owner, f: window == "before" and f.target == P5))
        async def before(self: BoundPlayer, event: DamageEditor) -> None:
            await self.commit_skill()
            assert event.proposal.source == P2
            await self.player(P2).lose_health(4)
            assert event.proposal.source is None

        @death.trigger(DYING_ENTER.where(lambda owner, f: window == "dying" and f.targets == (P5,)))
        async def dying(self: BoundPlayer, event: Any) -> None:
            await self.commit_skill()
            await self.player(P2).lose_health(4)

        @death.trigger(DEATH_TIME.where(lambda owner, f: window == "death" and f.targets == (P5,)))
        async def confirmed(self: BoundPlayer, event: Any) -> None:
            await self.commit_skill()
            await self.player(P2).lose_health(4)

        @death.trigger(DAMAGE_AFTER.where(lambda owner, f: window == "after" and f.target == P5))
        async def after(self: BoundPlayer, event: Damage) -> None:
            await self.commit_skill()
            await self.player(P2).lose_health(4)
            assert event.source == P2  # Immutable snapshot from this invocation.

        @observer.trigger(DAMAGE_BEFORE.where(lambda owner, f: f.source is None and f.target == P5))
        async def later_before(self: BoundPlayer, event: DamageEditor) -> None:
            observed.append(("before", event.proposal.source))

        @observer.trigger(DAMAGE_CAUSED.where(lambda owner, f: f.target == P5))
        async def caused(self: BoundPlayer, event: DamageEditor) -> None:
            observed.append(("caused", event.proposal.source))

        @observer.trigger(DAMAGE_RECEIVED.where(lambda owner, f: f.target == P5))
        async def received(self: BoundPlayer, event: DamageEditor) -> None:
            observed.append(("received", event.proposal.source))

        @observer.trigger(DAMAGE_AFTER.where(lambda owner, f: f.source is None and f.target == P5))
        async def later_after(self: BoundPlayer, event: Damage) -> None:
            observed.append(("after", event.source))

        @observer.trigger(DAMAGE_SETTLED.where(lambda owner, f: f.target == P5))
        async def settled(self: BoundPlayer, event: Damage) -> None:
            observed.append(("settled", event.source))

    runtime, rules, recorder, _ids = _identity_runtime({})
    runtime.triggers = RuleBook(_bundle(Probe))
    runtime.grant_skill(P3, interrupt)
    runtime.grant_skill(P4, watch)
    enter_play(runtime, P3, 1)
    outcome = drive(
        runtime, rules.context.resolve_damage(P2, P5, 4 if window in ("dying", "death") else 1)
    )
    early_source = None if window == "before" else P2
    assert observed == (
        ([("before", None)] if window == "before" else [])
        + [("caused", early_source)] * 2
        + [("received", early_source)] * 3
        + [("after", None), ("settled", None)]
    )
    assert not runtime.player(P2).alive
    if window == "dying":
        assert outcome.dying and outcome.dying.source == P2  # entry source
        assert not identity_deaths(runtime)[-1].consequences.draw_reward
    events = [e for e in _events(recorder) if e.targets == (P5,)]
    if window in ("death", "dying"):
        confirm = next(e for e in events if e.timing == "identity.death_settled")
        assert confirm.actor == (P2 if window == "death" else None)
        assert confirm.payload["drawn"] == [] and not runtime.state.hand(P2)
        if window == "death":
            assert confirm.payload["draw_reward"] == {"player": 2, "count": 3}
            assert confirm.payload["skipped_consequence"] == "killer_departed"
        else:
            assert confirm.payload["draw_reward"] is None
            assert "skipped_consequence" not in confirm.payload
    assert next(e for e in events if e.timing == "damage.before").actor == P2
    after = next(e for e in events if e.timing == "damage.after")
    assert after.actor == (P2 if window == "after" else None)
    assert after.payload["source"] == after.actor
    assert not identity_interrupted(runtime)


def test_archery_user_killed_by_ganglie_keeps_usage_but_not_later_kill_credit() -> None:
    # Real reference content. The only interventions are the initial HP,
    # hands and a non-heart judgment. Every subsequent choice is a legal one.
    runtime, _rules, recorder, hands = _identity_runtime({2: (ARCHERY,)})
    runtime.triggers = RuleBook(_bundle(XiahouDun))
    runtime.grant_skill(P3, GANGLIE)
    runtime.change_health(P2, -3, reason="setup")
    runtime.change_health(P4, -3, reason="setup")
    state = runtime.state
    deck = ZoneRef(ZoneKind.DECK)
    while state.cards[state.cards_in(deck)[0]].suit == "heart":
        state.move_cards(state.cards_in(deck)[:1], ZoneRef(ZoneKind.DISCARD))
    enter_play(runtime, P2, 1)
    (arrow,) = hands[2]
    result = drive(runtime, TrickCardRules(runtime).use_archery(P2, arrow))
    assert result.user == result.use.user == P2
    assert tuple(r.target for r in result.results) == (3, 4, 5, 6, 7, 8, 1)
    assert all(r.damage is not None and r.damage.dealt == 1 for r in result.results)
    assert not state.players[P2].alive and not state.players[P4].alive
    assert not state.hand(P2) and not identity_interrupted(runtime)
    assert all(not d.drawn for d in identity_deaths(runtime))
    events = [r for r in recorder.ordered() if isinstance(r, EventRecord)]
    death = next(e for e in events if e.timing == "death" and e.targets == (P2,))
    assert death.actor == P3
    damage = [e for e in events if e.timing == "damage.before" and e.source_card == arrow]
    assert damage[0].seq < death.seq < damage[1].seq
    assert [e.actor for e in damage] == [P2] + [None] * 6
    assert [e.payload["source_effect"] for e in damage] == [r.effect.id for r in result.results]
    assert state.location_of(arrow) == ZoneRef(ZoneKind.DISCARD)
    assert not state.invariant_violations()
