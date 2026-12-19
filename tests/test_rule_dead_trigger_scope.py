"""Dead characters do not participate in subsequent trigger windows."""

from __future__ import annotations

from sgs.contracts.choice import ChoiceView, Selection
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import EventRecord, InvocationRecord
from sgs.engine.events import GameEvent, TriggerInvocation, TriggerSource
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import GameState, PlayerState, SkillGrant, ZoneKind, ZoneRef
from sgs.rules.authoring import DAMAGE_AFTER, BoundPlayer, Damage, General, Skill
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military import build_target_deck
from sgs.rules.standard_military.basic import SLASH, BasicCardRules
from sgs.simulation.runner import build_observation
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive, enter_play

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
WATCHER = SkillId("test.dead-trigger/after-damage")


def _decline(
    _observation: Observation, _request: DecisionRequest, _choice: ChoiceView
) -> Selection:
    return Selection("none")


def _book_and_observed() -> tuple[RuleBook, list[tuple[PlayerId, PlayerId, int]]]:
    observed: list[tuple[PlayerId, PlayerId, int]] = []

    class UnconditionalWatcher(General):
        id = "test.dead-trigger.watcher"
        name = "unconditional-watcher"
        faction = "test"
        max_health = 4

        watcher = Skill("unconditional damage after", id=WATCHER)

        @watcher.trigger(DAMAGE_AFTER)
        async def watch(self: BoundPlayer, event: Damage) -> None:
            observed.append((self.id, event.target, event.amount))

    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.dead-trigger",
            version="1",
            generals=(UnconditionalWatcher,),
        ),
        digest="d" * 64,
    )
    return RuleBook(registry.resolve()), observed


def _runtime() -> tuple[
    GameRuntime,
    BasicCardRules,
    MemoryRecorder,
    tuple[CardId, ...],
    list[tuple[PlayerId, PlayerId, int]],
]:
    book, observed = _book_and_observed()
    cards = build_target_deck()
    slash = next(card for card in cards if card.name == SLASH)
    players = (
        PlayerState(P1, "seat-1", 1, health=4, max_health=4),
        PlayerState(P2, "seat-2", 2, health=1, max_health=4),
        PlayerState(P3, "seat-3", 3, health=4, max_health=4),
    )
    state = GameState(cards, players)
    state.place_new_cards(
        tuple(card.id for card in cards if card.id != slash.id),
        ZoneRef(ZoneKind.DECK),
    )
    state.place_new_cards((slash.id,), ZoneRef(ZoneKind.HAND, P1))
    state.players[P1].skills.append(SkillGrant(1, WATCHER))
    state.players[P2].skills.append(SkillGrant(2, WATCHER))
    recorder = MemoryRecorder()
    policy = ScriptedPolicy(_decline)
    runtime = GameRuntime(
        game_id="dead-trigger-scope-test",
        rules_version="audit-not-admitted",
        seed=13,
        state=state,
        scheduler=TurnScheduler(
            ("play",),
            (P1, P2, P3),
            lambda player: state.players[player].alive,
        ),
        triggers=book,
        decision_oracle=PolicyDecisionOracle({P1: policy, P2: policy, P3: policy}),
        chance_oracle=SeededChanceOracle(13),
        recorder=recorder,
        observer=build_observation,
    )
    return runtime, BasicCardRules(runtime), recorder, (slash.id,), observed


def test_lethal_damage_does_not_grant_dead_owner_a_damage_after_opportunity() -> None:
    runtime, rules, recorder, (slash,), observed = _runtime()
    state = runtime.state
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.damage is not None and outcome.damage.dying is not None
    assert outcome.damage.dying.died
    assert not state.players[P2].alive and state.players[P2].health == 0
    # The shared damage timing still occurs after death (sn=118 H), but only
    # a living owner participates in it (sn=118 O).
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    damage_after = next(
        event for event in events if event.timing == "damage.after" and event.targets == (P2,)
    )
    assert damage_after.payload["alive"] is False
    assert observed == [(P1, P2, 1)]
    invocations = [record for record in recorder.records if isinstance(record, InvocationRecord)]
    assert [(record.owner, record.skill, record.status) for record in invocations] == [
        (P1, WATCHER, "opportunity"),
        (P1, WATCHER, "started"),
        (P1, WATCHER, "completed"),
    ]
    assert all(record.status != "opportunity" for record in invocations if record.owner == P2)

    # A later independent damage window still never reopens the dead owner.
    observed.clear()
    drive(runtime, rules.context.resolve_damage(P1, P3, 1))
    assert observed == [(P1, P3, 1)]
    later = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.owner == P2
    ]
    assert later == []


class _DeadOwnerLeakSource(TriggerSource):
    """Custom source deliberately returning a dead owner for damage.after."""

    def __init__(self, calls: list[PlayerId]) -> None:
        self.calls = calls

    async def handle(
        self, runtime: GameRuntime, event: GameEvent, player: PlayerId, instance: int | None
    ) -> None:
        del runtime, event, instance
        self.calls.append(player)

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        del state
        if timing != "damage.after" or P2 not in event.targets:
            return ()
        return (
            TriggerInvocation(
                skill=WATCHER,
                player=P2,
                instance=None,
                order=(0, 0, 0),
                handler=self.handle,
                declaration_id="test.dead-trigger/watcher",
            ),
        )


def test_runtime_executor_rejects_dead_owner_from_custom_trigger_source() -> None:
    runtime, _basic, recorder, (slash,), _observed = _runtime()
    state = runtime.state
    state.players[P1].skills.clear()
    state.players[P2].skills.clear()
    calls: list[PlayerId] = []
    runtime.triggers = _DeadOwnerLeakSource(calls)
    rules = BasicCardRules(runtime)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.damage is not None and outcome.damage.dying is not None
    assert outcome.damage.dying.died and not state.players[P2].alive
    assert calls == []
    assert not [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.owner == P2
    ]
