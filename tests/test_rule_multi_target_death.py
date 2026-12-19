"""Synthetic checks that dead targets stop participating in later multi-target settlement."""

from __future__ import annotations

from collections.abc import Callable

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import EventRecord
from sgs.engine.events import GameEvent, TriggerInvocation, TriggerSource
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import DamageNature
from sgs.rules.domain.context_profiles import wrap_runtime_context
from sgs.rules.standard_military.play import CHAIN_KEY, CHAIN_NAMESPACE
from sgs.rules.standard_military.tricks import (
    HARVEST,
    IRON_CHAIN,
    NULLIFY,
    PEACH_GARDEN,
    SAVAGE,
    TrickCardRules,
)
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_tricks import _runtime

P1, P2, P3, P4, P5 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4), PlayerId(5)
NULLIFY_REASON = "standard_military.tricks/nullify"
IRON_CHAIN_CHOICE_REASON = "standard_military.tricks/iron_chain_choice"
HARVEST_REASON = "standard_military.tricks/harvest"
DYING_RESCUE_REASON = "standard_military.basic/dying_rescue"


class CounterChoicePolicy:
    """Script 无懈 answers and choose the first public option for trick choices."""

    def __init__(self, nullify_script: list[tuple[PlayerId, bool]]) -> None:
        self.nullify_script = list(nullify_script)
        self.asked: list[tuple[PlayerId, str]] = []

    def __call__(
        self, observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        reason = request.context.reason
        self.asked.append((observation.observer, reason))
        if reason == NULLIFY_REASON:
            expected, use = self.nullify_script.pop(0)
            assert observation.observer == expected
            assert view.kind == "optional"
            if not use:
                return Selection("none")
            return Selection("some", items=(pick(view.children[0].options[0].handle),))
        if reason in (HARVEST_REASON, IRON_CHAIN_CHOICE_REASON):
            assert view.kind == "options" and view.options
            return pick(view.options[0].handle)
        if reason == DYING_RESCUE_REASON:
            return Selection("none")
        raise AssertionError(f"unexpected decision {reason}")


class KillTargetOnEvent(TriggerSource):
    """A synthetic rule trigger inserting lethal damage for a later trick target."""

    def __init__(self, predicate: Callable[[GameEvent], bool], victim: PlayerId) -> None:
        self.predicate = predicate
        self.victim = victim
        self.applied = False

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        del timing, state
        if self.applied or not self.predicate(event):
            return ()

        async def handle(
            runtime: GameRuntime, event: GameEvent, player: PlayerId, instance: int | None
        ) -> None:
            del event, player, instance
            self.applied = True
            context = wrap_runtime_context(runtime)
            await context.resolve_damage(
                P1,
                self.victim,
                4,
                nature=DamageNature.NORMAL,
                source_skill=SkillId("test.multi-target/kill-later-target"),
            )

        return (
            TriggerInvocation(
                skill=SkillId("test.multi-target/kill-later-target"),
                player=P1,
                instance=None,
                order=(0, 0, 0),
                handler=handle,
                declaration_id="test.multi-target/kill-later-target",
            ),
        )


def _events(recorder: MemoryRecorder) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def test_savage_skips_a_target_who_dies_before_its_effect_frame() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (SAVAGE,), 2: (), 3: (), 4: ()},
        seats=(1, 2, 3, 4),
    )
    state = runtime.state
    savage = ids[1][0]
    probe = KillTargetOnEvent(
        lambda event: event.timing == "damage.after" and event.targets == (P2,),
        P3,
    )
    runtime.triggers = probe
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_savage(P1, savage))

    assert probe.applied
    assert outcome.targets == (P2, P3, P4)
    assert tuple(result.target for result in outcome.results) == (P2, P4)
    assert tuple(effect.target for effect in outcome.effects) == (P2, P4)
    assert state.players[P2].health == 3
    assert not state.players[P3].alive and state.players[P3].health == 0
    assert state.players[P4].health == 3
    assert state.locations[savage] == ZoneRef(ZoneKind.DISCARD)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []

    events = _events(recorder)
    p2_after = next(
        event for event in events if event.timing == "damage.after" and event.targets == (P2,)
    )
    p3_before = next(
        event for event in events if event.timing == "damage.before" and event.targets == (P3,)
    )
    assert p3_before.parent == p2_after.id
    assert not any(
        event.timing == "damage.before" and event.targets == (P3,) and event.parent is None
        for event in events
    )


def test_peach_garden_skips_a_target_who_dies_during_earlier_recovery() -> None:
    runtime, rules, _recorder, ids = _runtime(
        {1: (PEACH_GARDEN,), 2: (), 3: ()},
        seats=(1, 2, 3),
    )
    state = runtime.state
    garden = ids[1][0]
    state.players[P1].health = 3
    state.players[P2].health = 3
    probe = KillTargetOnEvent(
        lambda event: event.timing == "healed" and event.targets == (P1,),
        P3,
    )
    runtime.triggers = probe
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_peach_garden(P1, garden))

    assert probe.applied
    assert outcome.targets == (P1, P2, P3)
    assert tuple(result.target for result in outcome.results) == (P1, P2)
    assert tuple(effect.target for effect in outcome.effects) == (P1, P2)
    assert state.players[P1].health == 4
    assert state.players[P2].health == 4
    assert not state.players[P3].alive and state.players[P3].health == 0
    assert state.locations[garden] == ZoneRef(ZoneKind.DISCARD)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_harvest_skips_target_killed_after_reveal_and_discards_leftover() -> None:
    runtime, rules, _recorder, ids = _runtime(
        {1: (HARVEST,), 2: (), 3: ()},
        seats=(1, 2, 3),
    )
    state = runtime.state
    harvest = ids[1][0]
    probe = KillTargetOnEvent(
        lambda event: (
            event.timing == "cards_moved"
            and event.payload.get("reason") == "standard_military.tricks/Harvest reveals top cards"
        ),
        P3,
    )
    runtime.triggers = probe
    enter_play(runtime, 1, 1)
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))
    revealed = deck_before[:3]

    outcome = drive(runtime, rules.use_harvest(P1, harvest))

    assert probe.applied
    assert outcome.targets == (P1, P2, P3)
    assert outcome.revealed == revealed
    assert tuple(result.target for result in outcome.results) == (P1, P2)
    assert tuple(effect.target for effect in outcome.effects) == (P1, P2)
    assert tuple(result.chosen for result in outcome.results) == (revealed[0], revealed[1])
    assert state.hand(P1) == (revealed[0],)
    assert state.hand(P2) == (revealed[1],)
    assert not state.players[P3].alive and state.hand(P3) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (revealed[2], harvest)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_iron_chain_skips_target_killed_during_prior_target_nullification_window() -> None:
    def respond(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        if request.context.reason == NULLIFY_REASON:
            assert observation.observer in (P4, P5)
            assert view.kind == "optional"
            return Selection("some", items=(pick(view.children[0].options[0].handle),))
        assert request.context.reason == IRON_CHAIN_CHOICE_REASON
        assert observation.observer == P2
        assert view.kind == "options"
        return pick(view.options[0].handle)

    runtime, rules, _recorder, ids = _runtime(
        {1: (IRON_CHAIN,), 2: (), 3: (), 4: (NULLIFY,), 5: (NULLIFY,)},
        seats=(1, 2, 3, 4, 5),
        policy=ScriptedPolicy(respond),
    )
    state = runtime.state
    chain = ids[1][0]
    first_nullify, counter_nullify = ids[4][0], ids[5][0]
    probe = KillTargetOnEvent(
        lambda event: event.timing == "card_committed" and event.source_card == first_nullify,
        P3,
    )
    runtime.triggers = probe
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_iron_chain(P1, chain, (P2, P3)))

    assert probe.applied
    assert outcome.targets == (P2, P3)
    assert tuple(result.target for result in outcome.results) == (P2,)
    assert tuple(effect.target for effect in outcome.effects) == (P2,)
    assert outcome.results[0].chained_after
    assert not state.players[P3].alive and state.players[P3].health == 0
    assert runtime.mark(P3, CHAIN_NAMESPACE, CHAIN_KEY) == 0
    assert [(item.user, item.card, item.effective) for item in outcome.nullifications] == [
        (P4, first_nullify, False),
        (P5, counter_nullify, True),
    ]
    assert state.locations[chain] == ZoneRef(ZoneKind.DISCARD)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def _counter_policy_runtime(
    hands: dict[int, tuple[str, ...]],
    script: list[tuple[PlayerId, bool]],
) -> tuple[
    GameRuntime,
    TrickCardRules,
    MemoryRecorder,
    dict[int, list[CardId]],
    CounterChoicePolicy,
]:
    holder: list[CounterChoicePolicy] = []
    policy = ScriptedPolicy(lambda *args: holder[0](*args))
    runtime, rules, recorder, ids = _runtime(
        hands,
        seats=(1, 2, 3, 4, 5),
        policy=policy,
    )
    selected = CounterChoicePolicy(script)
    holder.append(selected)
    return runtime, rules, recorder, ids, selected


def test_savage_skips_target_killed_during_its_own_nullification_window() -> None:
    runtime, rules, _recorder, ids, policy = _counter_policy_runtime(
        {1: (SAVAGE,), 4: (NULLIFY,), 5: (NULLIFY,)},
        [(PlayerId(4), True), (PlayerId(5), True)],
    )
    state = runtime.state
    savage = ids[1][0]
    first_nullify, counter_nullify = ids[4][0], ids[5][0]
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "card_committed" and event.source_card == first_nullify,
        P2,
    )
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_savage(P1, savage))

    assert outcome.targets == (P2, P3, P4, P5)
    assert tuple(result.target for result in outcome.results) == (P3, P4, P5)
    assert tuple(effect.target for effect in outcome.effects) == (P2, P3, P4, P5)
    assert not state.players[P2].alive and state.players[P2].health == 0
    assert [state.players[player].health for player in (P3, P4, P5)] == [3, 3, 3]
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        counter_nullify,
        first_nullify,
        savage,
    )
    assert [reason for _, reason in policy.asked] == [NULLIFY_REASON, NULLIFY_REASON]
    assert state.invariant_violations() == []


def test_iron_chain_skips_target_killed_during_its_own_nullification_window() -> None:
    runtime, rules, _recorder, ids, _policy = _counter_policy_runtime(
        {1: (IRON_CHAIN,), 4: (NULLIFY,), 5: (NULLIFY,)},
        [(PlayerId(4), True), (PlayerId(5), True)],
    )
    state = runtime.state
    chain = ids[1][0]
    first_nullify, counter_nullify = ids[4][0], ids[5][0]
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "card_committed" and event.source_card == first_nullify,
        P2,
    )
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_iron_chain(P1, chain, (P2, P3)))

    assert outcome.targets == (P2, P3)
    assert tuple(result.target for result in outcome.results) == (P3,)
    assert tuple(effect.target for effect in outcome.effects) == (P2, P3)
    assert outcome.results[0].chained_after
    assert not state.players[P2].alive
    assert runtime.mark(P2, CHAIN_NAMESPACE, CHAIN_KEY) == 0
    assert runtime.mark(P3, CHAIN_NAMESPACE, CHAIN_KEY) == 1
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        counter_nullify,
        first_nullify,
        chain,
    )
    assert state.invariant_violations() == []


def test_peach_garden_skips_target_killed_during_its_own_nullification_window() -> None:
    runtime, rules, _recorder, ids, policy = _counter_policy_runtime(
        {1: (PEACH_GARDEN,), 4: (NULLIFY,), 5: (NULLIFY,)},
        [
            (PlayerId(4), False),
            (PlayerId(5), False),
            (PlayerId(4), True),
            (PlayerId(5), True),
        ],
    )
    state = runtime.state
    garden = ids[1][0]
    first_nullify, counter_nullify = ids[4][0], ids[5][0]
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "card_committed" and event.source_card == first_nullify,
        P2,
    )
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_peach_garden(P1, garden))

    assert outcome.targets == (P1, P2, P3, P4, P5)
    assert tuple(result.target for result in outcome.results) == (P1, P3, P4, P5)
    assert tuple(effect.target for effect in outcome.effects) == (P1, P2, P3, P4, P5)
    assert not state.players[P2].alive
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        counter_nullify,
        first_nullify,
        garden,
    )
    assert [reason for _, reason in policy.asked] == [
        NULLIFY_REASON,
        NULLIFY_REASON,
        NULLIFY_REASON,
        NULLIFY_REASON,
    ]
    assert state.invariant_violations() == []


def test_harvest_skips_target_killed_during_its_own_nullification_window() -> None:
    runtime, rules, _recorder, ids, _policy = _counter_policy_runtime(
        {1: (HARVEST,), 4: (NULLIFY,), 5: (NULLIFY,)},
        [
            (PlayerId(4), False),
            (PlayerId(5), False),
            (PlayerId(4), True),
            (PlayerId(5), True),
        ],
    )
    state = runtime.state
    harvest = ids[1][0]
    first_nullify, counter_nullify = ids[4][0], ids[5][0]
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "card_committed" and event.source_card == first_nullify,
        P2,
    )
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_harvest(P1, harvest))

    assert outcome.targets == (P1, P2, P3, P4, P5)
    assert tuple(result.target for result in outcome.results) == (P1, P3, P4, P5)
    assert tuple(effect.target for effect in outcome.effects) == (P1, P2, P3, P4, P5)
    chosen = tuple(result.chosen for result in outcome.results)
    assert all(card is not None for card in chosen)
    assert len(set(chosen)) == 4 and set(outcome.revealed) - set(chosen) == {outcome.revealed[-1]}
    assert not state.players[P2].alive
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        counter_nullify,
        first_nullify,
        outcome.revealed[-1],
        harvest,
    )
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []
