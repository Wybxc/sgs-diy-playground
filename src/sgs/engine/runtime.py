from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from sgs.contracts.choice import Choice, HandleTable, Selection
from sgs.contracts.ids import (
    CardId,
    DecisionId,
    EventId,
    PlayerId,
    SkillId,
)
from sgs.contracts.observation import DecisionContext, DecisionRequest, Observation
from sgs.contracts.trace import (
    ChanceRecord,
    DecisionRecord,
    EventRecord,
    StateRecord,
    diff_snapshots,
)
from sgs.effects import InvalidSelectionError, UnhandledEffectError

from .decisions import ChanceOracle, DecisionOracle
from .effects import Choose, RandomInt
from .errors import DecisionRejectedError, DeckExhaustedError, ObservationUnavailableError
from .events import GameEvent, TriggerSource
from .recording import Recorder
from .scheduler import TurnScheduler
from .state import (
    CardMove,
    GameState,
    Placement,
    PlayerState,
    SkillGrant,
    ZoneKind,
    ZoneRef,
)

ObservationBuilder = Callable[["GameRuntime", PlayerId], Observation]

MOVE_EVENT = "cards_moved"
DRAW_EVENT = "cards_drawn"


class GameRuntime:
    """Connects rule operations to state, decisions, records, and events."""

    def __init__(
        self,
        *,
        game_id: str,
        rules_version: str,
        seed: int,
        state: GameState,
        scheduler: TurnScheduler,
        triggers: TriggerSource,
        decision_oracle: DecisionOracle,
        chance_oracle: ChanceOracle,
        recorder: Recorder,
        observer: ObservationBuilder | None = None,
    ) -> None:
        self.game_id = game_id
        self.rules_version = rules_version
        self.seed = seed
        self.state = state
        self.scheduler = scheduler
        self.triggers = triggers
        self.observer = observer
        self._decision_oracle = decision_oracle
        self._chance_oracle = chance_oracle
        self._recorder = recorder
        self._seq = 0
        self._next_decision = 0
        self._next_event = 0
        self._next_skill_instance = max(
            (grant.instance for player in state.players.values() for grant in player.skills),
            default=0,
        )
        self._event_stack: list[GameEvent] = []

    # -- identifiers and recording --------------------------------------

    def _take_seq(self) -> int:
        self._seq += 1
        return self._seq

    @property
    def current_event(self) -> GameEvent | None:
        return self._event_stack[-1] if self._event_stack else None

    def _record(self, record: Any) -> None:
        self._recorder.add(record)

    def _mutate(self, reason: str, operation: Callable[[], Any]) -> Any:
        before = self.state.snapshot()
        result = operation()
        after = self.state.snapshot()
        changes = diff_snapshots(before, after)
        if changes:
            self._record(StateRecord(self._take_seq(), reason, changes))
        return result

    # -- choices and randomness -----------------------------------------

    async def choose(
        self,
        player: PlayerId,
        choice: Choice[Any],
        *,
        reason: str,
        source_skill: SkillId | None = None,
    ) -> Any:
        return await Choose(player, choice, reason, source_skill)

    def resolve_choose(self, effect: Choose[Any]) -> Any:
        if effect.player not in self.state.players:
            msg = f"unknown player {effect.player}"
            raise ValueError(msg)
        self._next_decision += 1
        decision_id = DecisionId(self._next_decision)
        handles = HandleTable(f"d{decision_id}")
        view = effect.choice.build_view(handles, "r")
        event_id = int(self.current_event.id) if self.current_event is not None else None
        context = DecisionContext(
            decision_id=int(decision_id),
            player=effect.player,
            reason=effect.reason,
            turn=self.state.turn_number,
            phase=self.state.current_phase or "",
            source_skill=str(effect.source_skill) if effect.source_skill is not None else None,
            event_id=event_id,
        )
        request = DecisionRequest(context=context, choice_kind=view.kind)
        if self.observer is None:
            raise ObservationUnavailableError(effect.reason)
        observation = self.observer(self, effect.player)
        answer = self._decision_oracle.answer(request, observation, view)

        seq = self._take_seq()
        if not isinstance(answer, Selection):
            reason = "policy returned a value that is not a Selection"
            self._record(
                DecisionRecord(
                    seq,
                    decision_id,
                    effect.player,
                    view,
                    effect.reason,
                    effect.source_skill,
                    None,
                    False,
                    reason,
                    EventId(event_id) if event_id is not None else None,
                )
            )
            raise DecisionRejectedError(int(decision_id), reason)
        try:
            selected = effect.choice.decode(answer, handles, "r")
        except InvalidSelectionError as error:
            self._record(
                DecisionRecord(
                    seq,
                    decision_id,
                    effect.player,
                    view,
                    effect.reason,
                    effect.source_skill,
                    answer,
                    False,
                    str(error),
                    EventId(event_id) if event_id is not None else None,
                )
            )
            raise DecisionRejectedError(int(decision_id), str(error)) from error
        self._record(
            DecisionRecord(
                seq,
                decision_id,
                effect.player,
                view,
                effect.reason,
                effect.source_skill,
                answer,
                True,
                None,
                EventId(event_id) if event_id is not None else None,
            )
        )
        return selected

    async def random_int(self, stream: str, lower: int, upper: int, *, purpose: str) -> int:
        return await RandomInt(stream, lower, upper, purpose)

    def resolve_random(self, effect: RandomInt) -> int:
        if effect.lower > effect.upper:
            msg = f"empty random range [{effect.lower}, {effect.upper}]"
            raise ValueError(msg)
        result = self._chance_oracle.answer(
            effect.stream, effect.lower, effect.upper, effect.purpose
        )
        if not isinstance(result, int) or isinstance(result, bool):
            msg = f"chance oracle returned non-integer {result!r}"
            raise TypeError(msg)
        if not effect.lower <= result <= effect.upper:
            msg = f"chance result {result} is outside [{effect.lower}, {effect.upper}]"
            raise ValueError(msg)
        self._record(
            ChanceRecord(
                self._take_seq(),
                effect.stream,
                effect.purpose,
                effect.lower,
                effect.upper,
                result,
            )
        )
        return result

    # -- card operations -------------------------------------------------

    async def shuffle_zone(self, zone: ZoneRef, *, reason: str) -> None:
        if zone not in self.state.zones:
            msg = f"unknown zone {zone}"
            raise KeyError(msg)
        before = self.state.snapshot()
        cards = list(self.state.zones[zone])
        stream = f"shuffle:{zone_label(zone)}"
        for index in range(len(cards) - 1, 0, -1):
            other = await self.random_int(stream, 0, index, purpose=reason)
            cards[index], cards[other] = cards[other], cards[index]
        self.state.zones[zone] = cards
        after = self.state.snapshot()
        changes = diff_snapshots(before, after)
        if changes:
            self._record(StateRecord(self._take_seq(), reason, changes))

    async def move_cards(
        self,
        cards: tuple[CardId, ...],
        to: ZoneRef,
        *,
        reason: str,
        actor: PlayerId | None = None,
        source_skill: SkillId | None = None,
        placement: Placement = "append",
    ) -> tuple[CardMove, ...]:
        moves = self._mutate(reason, lambda: self.state.move_cards(cards, to, placement=placement))
        recipient = to.owner
        await self.dispatch(
            MOVE_EVENT,
            actor=actor,
            targets=(recipient,) if recipient is not None else (),
            source_skill=source_skill,
            summary=reason,
            payload={
                "reason": reason,
                "moves": [move_payload(move) for move in moves],
            },
        )
        return moves

    async def draw_cards(
        self,
        player: PlayerId,
        count: int,
        *,
        reason: str,
        source_skill: SkillId | None = None,
    ) -> tuple[CardId, ...]:
        if count < 0:
            msg = "cannot draw a negative number of cards"
            raise ValueError(msg)
        if count == 0:
            return ()
        deck = self.state.cards_in(ZoneRef(ZoneKind.DECK))
        if len(deck) < count:
            msg = f"deck has {len(deck)} cards but {count} were requested"
            raise DeckExhaustedError(msg)
        cards = deck[:count]
        await self.move_cards(
            cards,
            ZoneRef(ZoneKind.HAND, player),
            reason=reason,
            actor=player,
            source_skill=source_skill,
        )
        await self.dispatch(
            DRAW_EVENT,
            actor=player,
            targets=(player,),
            source_skill=source_skill,
            summary=f"draw {count}",
            payload={"player": int(player), "count": count},
        )
        return cards

    def set_phase_context(self, turn_number: int, player: PlayerId, phase: str) -> None:
        """Publish the scheduler's current turn and phase in rule state."""

        def apply() -> None:
            self.state.turn_number = turn_number
            self.state.current_player = player
            self.state.current_phase = phase

        self._mutate(f"enter phase {phase}", apply)

    # -- player state operations ----------------------------------------

    def player(self, player: PlayerId) -> PlayerState:
        try:
            return self.state.players[player]
        except KeyError:
            msg = f"unknown player {player}"
            raise KeyError(msg) from None

    def change_health(self, player: PlayerId, delta: int, *, reason: str) -> int:
        target = self.player(player)

        def apply() -> int:
            target.health += delta
            return target.health

        return self._mutate(reason, apply)

    def change_max_health(self, player: PlayerId, delta: int, *, reason: str) -> int:
        target = self.player(player)

        def apply() -> int:
            target.max_health += delta
            return target.max_health

        return self._mutate(reason, apply)

    def set_alive(self, player: PlayerId, alive: bool, *, reason: str) -> None:
        target = self.player(player)

        def apply() -> None:
            target.alive = alive

        self._mutate(reason, apply)

    def grant_skill(self, player: PlayerId, skill: SkillId) -> int:
        target = self.player(player)

        def apply() -> int:
            self._next_skill_instance += 1
            instance = self._next_skill_instance
            target.skills.append(SkillGrant(instance, skill))
            return instance

        return self._mutate(f"grant skill {skill}", apply)

    def revoke_skill(self, player: PlayerId, instance: int, *, reason: str) -> None:
        target = self.player(player)

        def apply() -> None:
            target.skills = [grant for grant in target.skills if grant.instance != instance]

        self._mutate(reason, apply)

    def counter(self, player: PlayerId, instance: int, name: str) -> int:
        return self.state.counters.get((player, instance, name), 0)

    def set_counter(self, player: PlayerId, instance: int, name: str, value: int) -> int:
        key = (player, instance, name)

        def apply() -> int:
            self.state.counters[key] = value
            return value

        return self._mutate(f"set counter {name}", apply)

    def add_counter(self, player: PlayerId, instance: int, name: str, delta: int) -> int:
        new_value = self.counter(player, instance, name) + delta
        return self.set_counter(player, instance, name, new_value)

    def mark(self, player: PlayerId, namespace: str, name: str) -> int:
        return self.state.marks.get((player, namespace, name), 0)

    def set_mark(self, player: PlayerId, namespace: str, name: str, value: int) -> int:
        key = (player, namespace, name)

        def apply() -> int:
            self.state.marks[key] = value
            return value

        return self._mutate(f"set mark {name}", apply)

    # -- events ----------------------------------------------------------

    async def dispatch(
        self,
        timing: str,
        *,
        actor: PlayerId | None,
        targets: tuple[PlayerId, ...] = (),
        source_card: CardId | None = None,
        source_skill: SkillId | None = None,
        summary: str,
        payload: dict[str, Any] | None = None,
        during: Callable[[GameEvent], Awaitable[None]] | None = None,
    ) -> GameEvent:
        self._next_event += 1
        parent = self.current_event.id if self.current_event is not None else None
        event = GameEvent(
            id=EventId(self._next_event),
            timing=timing,
            parent=parent,
            actor=actor,
            targets=targets,
            source_card=source_card,
            source_skill=source_skill,
            summary=summary,
            payload=dict(payload) if payload is not None else {},
        )
        event_seq = self._take_seq()
        self._event_stack.append(event)
        try:
            invocations = self.triggers.collect(timing, event, self.state)
            for invocation in invocations:
                if invocation.instance is not None and (
                    self.state.grant_of(invocation.player, invocation.instance) is None
                ):
                    continue
                await invocation.handler(self, event, invocation.player, invocation.instance)
            if during is not None:
                # The event stays on the stack so nested responses, damage,
                # and dying windows keep it as their parent.
                await during(event)
            self._record(
                EventRecord(
                    seq=event_seq,
                    id=event.id,
                    parent=parent,
                    timing=timing,
                    actor=actor,
                    targets=targets,
                    source_card=source_card,
                    source_skill=source_skill,
                    summary=summary,
                    payload=event.payload,
                )
            )
            return event
        finally:
            self._event_stack.pop()


def move_payload(move: CardMove) -> dict[str, Any]:
    return {
        "card": int(move.card),
        "from_kind": move.from_zone.kind.value,
        "from_owner": move.from_zone.owner,
        "to_kind": move.to_zone.kind.value,
        "to_owner": move.to_zone.owner,
        "from_index": move.from_index,
        "to_index": move.to_index,
    }


def zone_label(zone: ZoneRef) -> str:
    return zone.kind.value if zone.owner is None else f"{zone.kind.value}:{zone.owner}"


def handle_rule_effect(runtime: GameRuntime, effect: Any) -> Any:
    """Rule handler: accepts only rule-side effects."""

    if isinstance(effect, Choose):
        return runtime.resolve_choose(effect)
    if isinstance(effect, RandomInt):
        return runtime.resolve_random(effect)
    msg = f"rule handler does not accept {type(effect).__name__}"
    raise UnhandledEffectError(msg)


class RuleEffectHandler:
    """Handler object accepted by the generic synchronous driver."""

    def __init__(self, runtime: GameRuntime) -> None:
        self._runtime = runtime

    def handle(self, effect: Any) -> Any:
        return handle_rule_effect(self._runtime, effect)
