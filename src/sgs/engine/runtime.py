from __future__ import annotations

from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, replace
from typing import Any, Literal, NoReturn

from sgs.contracts.choice import Choice, ChoiceOption, HandleTable, Options, Selection
from sgs.contracts.ids import (
    CardEffectId,
    CardId,
    CardUseId,
    DecisionId,
    EventId,
    InvocationId,
    PlayerId,
    ResolutionId,
    RuleEffectId,
    SkillId,
)
from sgs.contracts.observation import (
    DecisionContext,
    DecisionRequest,
    Observation,
    PublicEvent,
)
from sgs.contracts.trace import (
    ChanceRecord,
    DecisionRecord,
    EventRecord,
    InvocationRecord,
    InvocationStatus,
    ResolutionAction,
    ResolutionOutcome,
    ResolutionRecord,
    RuleEffectAction,
    RuleEffectRecord,
    StateRecord,
    diff_snapshots,
)
from sgs.effects import InvalidSelectionError, StopExecution

from .authority import RuntimeAuthority
from .decisions import ChanceOracle, DecisionOracle
from .effects import (
    UNATTRIBUTED_HEALTH,
    AddCounterEffect,
    AddMarkEffect,
    AssignGeneralEffect,
    ChangeHealthEffect,
    ChangeMaxHealthEffect,
    Choose,
    DispatchCardMoveEffect,
    DispatchEffect,
    DrawCardsEffect,
    GrantSkillEffect,
    HealthOrigin,
    InsertExtraTurnEffect,
    InvokeHandlerEffect,
    LeaveFieldEffect,
    MoveCardsEffect,
    RandomInt,
    RecordDeclinedInvocationEffect,
    RecordInvocationDecisionEffect,
    RevokeSkillEffect,
    RunCallbackEffect,
    RunCommittedInvocationEffect,
    SetAliveEffect,
    SetCounterEffect,
    SetMarkEffect,
    SetPhaseContextEffect,
    SetRoleEffect,
    SetTurnScopeEffect,
    ShuffleZoneEffect,
    TerminateGameEffect,
)
from .errors import (
    DecisionRejectedError,
    DeckExhaustedError,
    ObservationUnavailableError,
    TriggerIdentityError,
)
from .events import ActorStep, GameEvent, TriggerInvocation, TriggerSource
from .recording import Recorder
from .scheduler import TurnScheduler
from .state import (
    CardMove,
    CardTransfer,
    EquipmentCharge,
    GameState,
    GeneralPlacement,
    GrantSource,
    JudgePlacement,
    LossMark,
    MarkSource,
    Placement,
    PlayerState,
    SkillGrant,
    ZoneKind,
    ZoneRef,
    _PlannedMovement,
)

ObservationBuilder = Callable[["GameRuntime", PlayerId], Observation]
OpeningMoveHook = Callable[[tuple[CardMove, ...]], Awaitable[None]]
LossMarker = Callable[[CardMove], tuple[LossMark, ...]]
PostMoveHook = Callable[[tuple[CardMove, ...], ZoneRef], Awaitable[None]]

MOVE_EVENT = "cards_moved"
DRAW_EVENT = "cards_drawn"
TRIGGER_ORDER_REASON = "rule.trigger_order"


@dataclass(frozen=True, slots=True)
class InvocationScope:
    """Engine-owned identity of one currently executing skill handler."""

    id: InvocationId
    skill: SkillId
    owner: PlayerId
    instance: int | None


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
        self._effect_origin = object()
        self._authority = RuntimeAuthority()
        self._session: object | None = None
        self._seq = 0
        self._next_decision = 0
        self._next_event = 0
        self._next_skill_instance = max(
            [
                0,
                *(grant.instance for player in state.players.values() for grant in player.skills),
                *(m.source.instance for m in state.general_placements.values()),
            ]
        )
        self._event_stack: list[GameEvent] = []
        self._next_invocation = 0
        self._invocation_stack: list[InvocationScope] = []
        self._post_move_hooks: list[PostMoveHook] = []
        self._loss_markers: list[LossMarker] = []
        self._opening_move_hooks: list[OpeningMoveHook] = []
        # Neutral headers of completed events. Rule-side observers apply an
        # explicit visibility projection before exposing any header to policies.
        self._completed_event_headers: list[PublicEvent] = []
        # Explicit in-handler decisions are final per invocation. Metadata keeps
        # the original parent/event even if nested calls temporarily change the
        # top of the invocation stack.
        self._invocation_decisions: dict[InvocationId, Literal["committed", "declined"]] = {}
        self._invocation_meta: dict[InvocationId, tuple[InvocationId | None, EventId | None]] = {}
        self._phase_marker = 0

    # -- identifiers and recording --------------------------------------

    def _take_seq(self) -> int:
        self._seq += 1
        return self._seq

    @property
    def current_event(self) -> GameEvent | None:
        return self._event_stack[-1] if self._event_stack else None

    @property
    def current_invocation(self) -> InvocationScope | None:
        return self._invocation_stack[-1] if self._invocation_stack else None

    @property
    def phase_instance(self) -> int:
        """Monotonic marker of the currently entered concrete phase instance.

        Every ``set_phase_context`` call enters a new phase instance, even when
        the same phase label repeats under the same turn id. Rule code that
        tracks "once per play phase" state can key on this read-only marker.
        It is zero before any phase is entered.
        """

        return self._phase_marker

    @property
    def current_invocation_id(self) -> InvocationId | None:
        scope = self.current_invocation
        return None if scope is None else scope.id

    def invocation_is_active(self, invocation_id: InvocationId) -> bool:
        return any(scope.id == invocation_id for scope in self._invocation_stack)

    def invocation_is_committed(self, invocation_id: InvocationId | None = None) -> bool:
        """Whether an active skill invocation has recorded its committed transition."""

        if invocation_id is None:
            scope = self.current_invocation
        else:
            scope = next(
                (item for item in reversed(self._invocation_stack) if item.id == invocation_id),
                None,
            )
        return scope is None or self._invocation_decisions.get(scope.id) == "committed"

    def require_committed_invocation(self, operation: str) -> None:
        """Reject formal game-semantic work on an offered/declined invocation."""

        scope = self.current_invocation
        if scope is None:
            return
        decision = self._invocation_decisions.get(scope.id)
        if decision != "committed":
            state = "offered" if decision is None else decision
            msg = (
                f"skill {scope.skill} invocation {scope.id} cannot execute {operation} "
                f"before commit (state={state})"
            )
            raise ValueError(msg)

    def completed_event_headers(self) -> tuple[PublicEvent, ...]:
        """Return completed event headers with no payload or rule summary.

        Only trusted rule-side observation builders should project a selected
        subset into a policy ``Observation``. Keeping this feed neutral avoids
        making the generic engine responsible for rule visibility categories.
        """

        return tuple(self._completed_event_headers)

    @property
    def domain_session(self) -> object | None:
        return self._session

    def bind_session(self, session: object) -> None:
        """Bind the one explicit domain session for this game."""

        self.require_mutation("bind_session")
        if self._session is not None and self._session is not session:
            msg = "a game runtime can bind only one domain session"
            raise RuntimeError(msg)
        self._session = session

    @property
    def terminal(self) -> object | None:
        return self._authority.terminal

    def terminate(self, outcome: object) -> NoReturn:
        """Enter the one absorbing terminal control path for this game."""

        self.require_mutation("terminate")
        self._authority.terminate(outcome)

    def terminate_effect(self, outcome: object) -> TerminateGameEffect:
        return TerminateGameEffect(outcome, _origin=self._effect_origin)

    def terminal_probe(self) -> object | None:
        return self._authority.terminal

    def require_mutation(self, operation: str) -> None:
        self._authority.require_mutation(operation)

    def add_post_move_hook(
        self,
        hook: PostMoveHook,
        *,
        marker: LossMarker | None = None,
        opening: OpeningMoveHook | None = None,
    ) -> None:
        """Register rule-owned stages for a move.

        Optional pure declarations run before mutation. Mandatory early
        consequences run at event opening, before ordinary loss listeners.
        The final hook may instead be invoked by a typed outcome collector.
        """

        self.require_mutation("add_post_move_hook")
        if not callable(hook):
            msg = "post-move hook must be callable"
            raise TypeError(msg)
        if opening is not None and not callable(opening):
            raise TypeError("opening move hook must be callable")
        if marker is not None:
            if not callable(marker):
                raise TypeError("loss marker must be callable")
            self._loss_markers.append(marker)
        if opening is not None:
            self._opening_move_hooks.append(opening)
        self._post_move_hooks.append(hook)

    def _record_invocation(
        self,
        invocation_id: InvocationId,
        *,
        skill: SkillId,
        owner: PlayerId,
        instance: int | None,
        status: InvocationStatus,
        parent: InvocationId | None,
        event_id: EventId | None,
    ) -> None:
        self._record(
            InvocationRecord(
                seq=self._take_seq(),
                invocation_id=invocation_id,
                skill=skill,
                owner=owner,
                instance=instance,
                status=status,
                parent=parent,
                event_id=event_id,
            )
        )

    @asynccontextmanager
    async def invocation(
        self,
        *,
        skill: SkillId,
        owner: PlayerId,
        instance: int | None,
        event_id: EventId | None = None,
        invocation_id: InvocationId | None = None,
    ) -> AsyncGenerator[InvocationScope]:
        """Open a nested attribution scope; failed handlers leave a closed scope.

        A trigger passes the id already assigned to its opportunity record;
        direct active execution leaves it unset and gets a fresh id.
        """

        if invocation_id is None:
            self._next_invocation += 1
            invocation_id = InvocationId(self._next_invocation)
        parent = self.current_invocation_id
        cause = (
            event_id
            if event_id is not None
            else (None if self.current_event is None else self.current_event.id)
        )
        self._invocation_meta[invocation_id] = (parent, cause)
        self._record_invocation(
            invocation_id,
            skill=skill,
            owner=owner,
            instance=instance,
            status="started",
            parent=parent,
            event_id=cause,
        )
        scope = InvocationScope(invocation_id, skill, owner, instance)
        self._invocation_stack.append(scope)
        try:
            yield scope
        except StopExecution:
            self._invocation_stack.pop()
            self._record_invocation(
                invocation_id,
                skill=skill,
                owner=owner,
                instance=instance,
                status="terminated",
                parent=parent,
                event_id=cause,
            )
            raise
        except GeneratorExit:
            self._invocation_stack.pop()
            self._record_invocation(
                invocation_id,
                skill=skill,
                owner=owner,
                instance=instance,
                status="terminated" if self.terminal is not None else "failed",
                parent=parent,
                event_id=cause,
            )
            raise
        except BaseException:
            self._invocation_stack.pop()
            self._record_invocation(
                invocation_id,
                skill=skill,
                owner=owner,
                instance=instance,
                status="failed",
                parent=parent,
                event_id=cause,
            )
            raise
        else:
            self._invocation_stack.pop()
            self._record_invocation(
                invocation_id,
                skill=skill,
                owner=owner,
                instance=instance,
                status="completed",
                parent=parent,
                event_id=cause,
            )

    @asynccontextmanager
    async def committed_invocation(
        self,
        *,
        skill: SkillId,
        owner: PlayerId,
        instance: int,
        counter: str | None = None,
        counter_scope: Literal["turn", "phase", "game"] = "turn",
    ) -> AsyncGenerator[InvocationScope]:
        """Enter the handler only after pre-commit parameters were accepted.

        With ``counter`` the declared usage limit is consumed before the commit
        record is emitted, using ``counter_scope`` to decide whether new turns
        or phases may expire it. The subsequent
        ``started/completed/failed`` records share this invocation id. A failed
        handler does not refund the limit.
        """

        self.require_mutation("committed_invocation")
        if counter is not None and self.counter(owner, instance, counter) != 0:
            msg = f"active limit {counter!r} was already consumed"
            raise ValueError(msg)
        invocation_id = InvocationId(self._next_invocation + 1)
        self._next_invocation += 1
        if counter is not None:
            # Pre-handler charge keeps its historical unattributed state record.
            self._consume_usage_counter(
                owner,
                instance,
                counter,
                scope=counter_scope,
                invocation_id=None,
            )
        parent = self.current_invocation_id
        cause = None if self.current_event is None else self.current_event.id
        self._invocation_decisions[invocation_id] = "committed"
        self._invocation_meta[invocation_id] = (parent, cause)
        self._record_invocation(
            invocation_id,
            skill=skill,
            owner=owner,
            instance=instance,
            status="committed",
            parent=parent,
            event_id=cause,
        )
        async with self.invocation(
            skill=skill,
            owner=owner,
            instance=instance,
            event_id=cause,
            invocation_id=invocation_id,
        ) as scope:
            yield scope

    def record_declined_invocation(
        self, *, skill: SkillId, owner: PlayerId, instance: int
    ) -> InvocationId:
        """Record an explicit pre-commit decline without starting a handler."""

        self.require_mutation("record_declined_invocation")
        invocation_id = InvocationId(self._next_invocation + 1)
        self._next_invocation += 1
        cause = None if self.current_event is None else self.current_event.id
        self._invocation_decisions[invocation_id] = "declined"
        self._invocation_meta[invocation_id] = (self.current_invocation_id, cause)
        self._record_invocation(
            invocation_id,
            skill=skill,
            owner=owner,
            instance=instance,
            status="declined",
            parent=self.current_invocation_id,
            event_id=cause,
        )
        return invocation_id

    def _decidable_invocation(
        self,
        invocation_id: InvocationId,
        *,
        skill: SkillId,
        owner: PlayerId,
        instance: int,
        counter: str | None = None,
    ) -> InvocationScope:
        scope = next(
            (item for item in reversed(self._invocation_stack) if item.id == invocation_id), None
        )
        if scope is None:
            msg = f"{skill} invocation {invocation_id} is not active"
            raise ValueError(msg)
        if (scope.skill, scope.owner, scope.instance) != (skill, owner, instance):
            msg = f"{skill} binding does not match invocation {invocation_id}"
            raise ValueError(msg)
        previous = self._invocation_decisions.get(invocation_id)
        if previous is not None:
            msg = f"{skill} invocation {invocation_id} already recorded {previous}"
            raise ValueError(msg)
        grant = self.state.grant_of(owner, instance)
        if grant is None or grant.skill != skill:
            msg = f"{skill} grant instance {instance} is no longer active"
            raise ValueError(msg)
        if counter is not None and self.counter(owner, instance, counter) != 0:
            msg = f"{skill} usage limit {counter!r} was already consumed"
            raise ValueError(msg)
        return scope

    def _consume_usage_counter(
        self,
        owner: PlayerId,
        instance: int,
        counter: str,
        *,
        scope: Literal["turn", "phase", "game"] = "turn",
        invocation_id: InvocationId | None,
    ) -> None:
        """Charge a framework usage counter and remember its expiry scope."""

        key = (owner, instance, counter)
        if self.state.counters.get(key, 0) != 0:
            msg = f"usage limit {counter!r} was already consumed"
            raise ValueError(msg)
        before = self.state.snapshot()
        self.state.counters[key] = 1
        if scope == "turn":
            marker = self.state.turn_number
        elif scope == "phase":
            marker = self.phase_instance
        else:
            marker = 0
        self.state.usage_scopes[key] = (scope, marker)
        changes = diff_snapshots(before, self.state.snapshot())
        if changes:
            self._record(
                StateRecord(
                    self._take_seq(),
                    f"set counter {counter}",
                    changes,
                    invocation_id=invocation_id,
                )
            )

    def _expire_usages(self) -> None:
        """Clear framework counters from earlier turns/phases, for every owner."""

        current_turn = self.state.turn_number
        current_phase = self.phase_instance
        expired = [
            key
            for key, (scope, marker) in self.state.usage_scopes.items()
            if (scope == "turn" and marker != current_turn)
            or (scope == "phase" and marker != current_phase)
        ]
        for owner, instance, name in expired:
            self.set_counter(owner, instance, name, 0)

    def record_invocation_decision(
        self,
        invocation_id: InvocationId,
        *,
        skill: SkillId,
        owner: PlayerId,
        instance: int,
        status: Literal["committed", "declined"],
        counter: str | None = None,
        counter_scope: Literal["turn", "phase", "game"] = "turn",
    ) -> None:
        """Record an author's explicit in-handler decision on its own invocation.

        This is for a handler already entered after its ``started`` record.
        Active pre-handler commitment continues to use ``committed_invocation``.
        The decision is final: a second commit/decline is rejected, as is a
        decision for a closed invocation or a revoked grant. A declared
        ``counter`` is charged once before writing ``committed``; declines and
        counter-less invocations do not charge. Recording a commit never labels
        later effects as successful or beneficial.
        """

        self.require_mutation("record_invocation_decision")
        if status not in {"committed", "declined"}:
            msg = f"unknown in-handler invocation decision {status!r}"
            raise ValueError(msg)
        if counter is not None and status != "committed":
            msg = "only a committed in-handler decision may consume a usage counter"
            raise ValueError(msg)
        self._decidable_invocation(
            invocation_id, skill=skill, owner=owner, instance=instance, counter=counter
        )
        if counter is not None:
            self._consume_usage_counter(
                owner,
                instance,
                counter,
                scope=counter_scope,
                invocation_id=invocation_id,
            )
        parent, event_id = self._invocation_meta[invocation_id]
        self._record_invocation(
            invocation_id,
            skill=skill,
            owner=owner,
            instance=instance,
            status=status,
            parent=parent,
            event_id=event_id,
        )
        self._invocation_decisions[invocation_id] = status

    def record_invocation_decision_effect(
        self,
        *,
        invocation_id: InvocationId,
        skill: SkillId,
        owner: PlayerId,
        instance: int,
        status: Literal["committed", "declined"],
        counter: str | None = None,
        counter_scope: Literal["turn", "phase", "game"] = "turn",
    ) -> RecordInvocationDecisionEffect:
        return RecordInvocationDecisionEffect(
            invocation_id,
            skill,
            owner,
            instance,
            status,
            counter,
            counter_scope,
            _origin=self._effect_origin,
        )

    def record_declined_invocation_effect(
        self, *, skill: SkillId, owner: PlayerId, instance: int
    ) -> RecordDeclinedInvocationEffect:
        return RecordDeclinedInvocationEffect(
            skill,
            owner,
            instance,
            _origin=self._effect_origin,
        )

    def run_committed_invocation_effect(
        self,
        *,
        skill: SkillId,
        owner: PlayerId,
        instance: int,
        counter: str | None,
        counter_scope: Literal["turn", "phase", "game"],
        run_handler: Callable[[Any], Awaitable[None]],
    ) -> RunCommittedInvocationEffect:
        return RunCommittedInvocationEffect(
            skill,
            owner,
            instance,
            counter,
            counter_scope,
            run_handler,
            _origin=self._effect_origin,
        )

    def _record(self, record: Any) -> None:
        self._recorder.add(record)

    def record_resolution_frame(
        self,
        resolution_id: ResolutionId,
        frame_kind: str,
        parent: ResolutionId | None,
        action: ResolutionAction,
        outcome: ResolutionOutcome | None = None,
    ) -> None:
        """Record one settlement-frame open or close in the shared trace."""

        self._record(
            ResolutionRecord(
                self._take_seq(),
                resolution_id,
                frame_kind,
                parent,
                action,
                outcome,
            )
        )

    def record_rule_effect(
        self,
        rule_effect_id: RuleEffectId,
        source: str,
        subject: PlayerId,
        modifier_kind: str,
        category: str | None,
        correlation_use: CardUseId | None,
        correlation_effect: CardEffectId | None,
        action: RuleEffectAction,
    ) -> None:
        """Record one persistent rule-effect application or revocation."""

        self._record(
            RuleEffectRecord(
                seq=self._take_seq(),
                rule_effect_id=rule_effect_id,
                source=source,
                subject=subject,
                modifier_kind=modifier_kind,
                category=category,
                correlation_use=correlation_use,
                correlation_effect=correlation_effect,
                action=action,
            )
        )

    def _mutate(self, reason: str, operation: Callable[[], Any]) -> Any:
        self._authority.ensure_not_terminal()
        before = self.state.snapshot()
        result = operation()
        after = self.state.snapshot()
        changes = diff_snapshots(before, after)
        if changes:
            self._record(
                StateRecord(
                    self._take_seq(), reason, changes, invocation_id=self.current_invocation_id
                )
            )
        return result

    # -- choices and randomness -----------------------------------------

    def choose(
        self,
        player: PlayerId,
        choice: Choice[Any],
        *,
        reason: str,
        source_skill: SkillId | None = None,
    ) -> Choose[Any]:
        return Choose(
            player,
            choice,
            reason,
            source_skill,
            invocation_id=self.current_invocation_id,
            _origin=self._effect_origin,
        )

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
            invocation_id=int(effect.invocation_id) if effect.invocation_id is not None else None,
        )
        request = DecisionRequest(context=context, choice_kind=view.kind)
        if self.observer is None:
            raise ObservationUnavailableError(effect.reason)
        with self._authority.untrusted_guard():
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
                    invocation_id=effect.invocation_id,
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
                    invocation_id=effect.invocation_id,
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
                invocation_id=effect.invocation_id,
            )
        )
        return selected

    def random_int(self, stream: str, lower: int, upper: int, *, purpose: str) -> RandomInt:
        return RandomInt(
            stream,
            lower,
            upper,
            purpose,
            invocation_id=self.current_invocation_id,
            _origin=self._effect_origin,
        )

    def resolve_random(self, effect: RandomInt) -> int:
        if effect.lower > effect.upper:
            msg = f"empty random range [{effect.lower}, {effect.upper}]"
            raise ValueError(msg)
        with self._authority.untrusted_guard():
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
                invocation_id=effect.invocation_id,
            )
        )
        return result

    # -- card operations -------------------------------------------------

    def shuffle_zone(self, zone: ZoneRef, *, reason: str) -> ShuffleZoneEffect:
        return ShuffleZoneEffect(
            zone=zone,
            reason=reason,
            invocation_id=self.current_invocation_id,
            _origin=self._effect_origin,
        )

    async def _run_shuffle_zone(self, effect: ShuffleZoneEffect) -> None:
        zone = effect.zone
        reason = effect.reason
        self.require_mutation("shuffle_zone")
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
            self._record(
                StateRecord(
                    self._take_seq(), reason, changes, invocation_id=self.current_invocation_id
                )
            )

    def _mark_departures(self, plan: _PlannedMovement) -> _PlannedMovement:
        """Evaluate loss while the cards are still in their original zones.

        No event or other movement may interleave here. The delayed operation
        stays on the specific move, independent of later changes in marks,
        ability validity or ownership.
        """

        if not self._loss_markers or not any(
            move.from_zone.kind is ZoneKind.EQUIPMENT for move in plan.moves
        ):
            return plan
        stamped: list[CardMove] = []
        pending: list[tuple[LossMark, PlayerId]] = []
        with self._authority.untrusted_guard():
            for move in plan.moves:
                owner = move.from_zone.owner
                if owner is None or move.from_zone.kind is not ZoneKind.EQUIPMENT:
                    stamped.append(move)
                    continue
                marks = tuple(mark for declare in self._loss_markers for mark in declare(move))
                if len(set(marks)) != len(marks):
                    raise ValueError("duplicate delayed operation on one lost card")
                stamped.append(replace(move, loss_marks=marks))
                pending.extend((mark, owner) for mark in marks)
        for mark, owner in sorted(pending, key=lambda item: item[0].order):
            value = self.state.marks.get((owner, mark.namespace, mark.name), 0)
            self.set_mark(owner, mark.namespace, mark.name, value + 1)
        return replace(plan, moves=tuple(stamped))

    def apply_card_move(
        self,
        cards: tuple[CardId, ...],
        to: ZoneRef,
        *,
        reason: str,
        placement: Placement = "append",
        general: GeneralPlacement | None = None,
        simultaneous: tuple[CardTransfer, ...] = (),
        container: CardId | None = None,
        charge: EquipmentCharge | None = None,
        exchange: bool = False,
        judge: JudgePlacement | None = None,
    ) -> tuple[CardMove, ...]:
        """Apply one atomic card move and record its state diff without events.

        This is the mutation half of :meth:`move_cards`. A domain commit point
        can apply the move, finish its own state changes, and then call
        :meth:`dispatch_card_move` so no event window observes a half-finished
        commit.
        """

        self.require_mutation("apply_card_move")
        if charge is not None and (
            not cards
            or not charge.ability
            or self.phase_instance != charge.phase
            or self.state.equipment_instances.get(charge.card) != charge.instance
            or charge in self.state.equipment_charges
        ):
            raise ValueError("stale or consumed equipment charge")
        plan = self._mark_departures(
            self.state._plan_movement(
                cards,
                to,
                placement=placement,
                general=general,
                simultaneous=simultaneous,
                container=container,
                exchange=exchange,
                judge=judge,
            )
        )

        def apply() -> tuple[CardMove, ...]:
            if charge is not None:
                self.state.equipment_charges.add(charge)
            return self.state._commit_movement(plan)

        return self._mutate(reason, apply)

    def dispatch_card_move(
        self,
        moves: tuple[CardMove, ...],
        to: ZoneRef,
        *,
        reason: str,
        actor: PlayerId | None = None,
        source_skill: SkillId | None = None,
        run_hooks: bool = True,
    ) -> DispatchCardMoveEffect:
        """Dispatch the ``cards_moved`` fact for an already applied move."""

        return DispatchCardMoveEffect(
            moves=moves,
            to=to,
            reason=reason,
            actor=actor,
            source_skill=source_skill,
            run_hooks=run_hooks,
            _origin=self._effect_origin,
        )

    async def _run_dispatch_card_move(self, effect: DispatchCardMoveEffect) -> GameEvent:
        to = effect.to
        reason = effect.reason
        destinations = tuple(dict.fromkeys(move.to_zone for move in effect.moves)) or (to,)
        recipients = tuple(
            dict.fromkeys(zone.owner for zone in destinations if zone.owner is not None)
        )
        request = self.dispatch(
            MOVE_EVENT,
            actor=effect.actor,
            targets=recipients,
            source_skill=effect.source_skill,
            summary=reason,
            payload={
                "reason": reason,
                "moves": [move_payload(move) for move in effect.moves],
            },
        )
        if any(move.loss_marks for move in effect.moves):
            request = replace(request, _opening_moves=effect.moves)
        event = await request
        if effect.run_hooks:
            for hook in tuple(self._post_move_hooks):
                for zone in destinations:
                    group = tuple(move for move in effect.moves if move.to_zone == zone)
                    await RunCallbackEffect(
                        callback=hook,
                        args=(group, zone),
                        _origin=self._effect_origin,
                    )
        return event

    def move_cards(
        self,
        cards: tuple[CardId, ...],
        to: ZoneRef,
        *,
        reason: str,
        actor: PlayerId | None = None,
        source_skill: SkillId | None = None,
        placement: Placement = "append",
        run_hooks: bool = True,
        general: GeneralPlacement | None = None,
        simultaneous: tuple[CardTransfer, ...] = (),
        container: CardId | None = None,
        charge: EquipmentCharge | None = None,
        exchange: bool = False,
        judge: JudgePlacement | None = None,
    ) -> MoveCardsEffect:
        return MoveCardsEffect(
            cards=cards,
            to=to,
            reason=reason,
            actor=actor,
            source_skill=source_skill,
            placement=placement,
            general=general,
            simultaneous=simultaneous,
            container=container,
            charge=charge,
            exchange=exchange,
            judge=judge,
            run_hooks=run_hooks,
            _origin=self._effect_origin,
        )

    async def _run_move_cards(self, effect: MoveCardsEffect) -> tuple[CardMove, ...]:
        moves = self.apply_card_move(
            effect.cards,
            effect.to,
            reason=effect.reason,
            placement=effect.placement,
            general=effect.general,
            simultaneous=effect.simultaneous,
            container=effect.container,
            charge=effect.charge,
            exchange=effect.exchange,
            judge=effect.judge,
        )
        await self.dispatch_card_move(
            moves,
            effect.to,
            reason=effect.reason,
            actor=effect.actor,
            source_skill=effect.source_skill,
            run_hooks=effect.run_hooks,
        )
        return moves

    def draw_cards(
        self,
        player: PlayerId,
        count: int,
        *,
        reason: str,
        source_skill: SkillId | None = None,
    ) -> DrawCardsEffect:
        return DrawCardsEffect(
            player=player,
            count=count,
            reason=reason,
            source_skill=source_skill,
            _origin=self._effect_origin,
        )

    async def _run_draw_cards(self, effect: DrawCardsEffect) -> tuple[CardId, ...]:
        player = effect.player
        count = effect.count
        reason = effect.reason
        source_skill = effect.source_skill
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
        member = self.state.players.get(player)
        if member is None or not member.alive:
            return cards
        await self.dispatch(
            DRAW_EVENT,
            actor=player,
            targets=(player,),
            source_skill=source_skill,
            summary=f"draw {count}",
            payload={"player": int(player), "count": count},
        )
        return cards

    def set_phase_context(
        self, turn_number: int, player: PlayerId, phase: str, *, turn_scope_active: bool = True
    ) -> None:
        """Publish scheduler turn/phase and expire prior-scope framework usages.

        A turn id is a distinct turn instance. Starting one clears the declared
        turn-scoped counters of every player, not only the incoming actor: a
        trigger may have been committed during somebody else's turn. Each
        entered phase is likewise a distinct phase instance, so phase-scoped
        charges expire even when a repeated phase keeps the same turn id.
        Expiry is recorded as state changes and is independent of the fixture's
        helper.
        """

        self.require_mutation("set_phase_context")
        if type(turn_scope_active) is not bool:
            raise ValueError("turn_scope_active must be a boolean")

        def apply() -> None:
            self.state.turn_number = turn_number
            self.state.current_player = player
            self.state.current_phase = phase
            self.state.turn_scope_active = turn_scope_active
            self.state.equipment_charges.clear()

        self._mutate(f"enter phase {phase}", apply)
        self._phase_marker += 1
        self._expire_usages()

    def set_phase_context_effect(
        self, turn_number: int, player: PlayerId, phase: str, *, turn_scope_active: bool = True
    ) -> SetPhaseContextEffect:
        return SetPhaseContextEffect(
            turn_number=turn_number,
            player=player,
            phase=phase,
            turn_scope_active=turn_scope_active,
            _origin=self._effect_origin,
        )

    def set_turn_scope(self, active: bool) -> None:
        self.require_mutation("set_turn_scope")
        if type(active) is not bool or self.state.current_player is None:
            raise ValueError("a turn scope needs a current player and a boolean state")

        def apply() -> None:
            self.state.turn_scope_active = active

        self._mutate("open turn scope" if active else "close turn scope", apply)

    def set_turn_scope_effect(self, active: bool) -> SetTurnScopeEffect:
        return SetTurnScopeEffect(active, _origin=self._effect_origin)

    def skip_current_phase(self, reason: str) -> None:
        """Skip the current phase while its before-start decision window is open."""

        self.require_mutation("skip_current_phase")
        self.scheduler.skip_current(reason)

    def insert_extra_turn(self, player: PlayerId, *, new_round: bool = False) -> None:
        """Queue one living role's extra turn through the installed scheduler."""

        self.require_mutation("insert_extra_turn")
        member = self.state.players.get(player)
        if member is None or not member.alive or member.health <= 0:
            msg = f"extra turn needs a living player with positive health, got {player!r}"
            raise ValueError(msg)
        if not isinstance(new_round, bool):
            msg = "extra-turn new_round must be a bool"
            raise ValueError(msg)
        self._mutate(
            f"schedule extra turn for player {player}",
            lambda: self.scheduler.insert_extra_turn(player, new_round=new_round),
        )

    def insert_extra_turn_effect(
        self, player: PlayerId, *, new_round: bool = False
    ) -> InsertExtraTurnEffect:
        return InsertExtraTurnEffect(
            player=player,
            new_round=new_round,
            _origin=self._effect_origin,
        )

    # -- player state operations ----------------------------------------

    def player(self, player: PlayerId) -> PlayerState:
        try:
            return self.state.players[player]
        except KeyError:
            msg = f"unknown player {player}"
            raise KeyError(msg) from None

    def change_health(self, player: PlayerId, delta: int, *, reason: str) -> int:
        self.require_mutation("change_health")
        target = self.player(player)

        def apply() -> int:
            target.health += delta
            return target.health

        return self._mutate(reason, apply)

    def change_health_effect(
        self,
        player: PlayerId,
        delta: int,
        *,
        reason: str,
        source: HealthOrigin = UNATTRIBUTED_HEALTH,
    ) -> ChangeHealthEffect:
        return ChangeHealthEffect(
            player=player, delta=delta, reason=reason, source=source, _origin=self._effect_origin
        )

    def change_max_health(self, player: PlayerId, delta: int, *, reason: str) -> int:
        self.require_mutation("change_max_health")
        target = self.player(player)

        def apply() -> int:
            target.max_health = max(0, target.max_health + delta)
            if target.health > target.max_health:
                target.health = target.max_health
            return target.max_health

        return self._mutate(reason, apply)

    def change_max_health_effect(
        self,
        player: PlayerId,
        delta: int,
        *,
        reason: str,
        source: HealthOrigin = UNATTRIBUTED_HEALTH,
    ) -> ChangeMaxHealthEffect:
        return ChangeMaxHealthEffect(
            player=player, delta=delta, reason=reason, source=source, _origin=self._effect_origin
        )

    def set_alive(self, player: PlayerId, alive: bool, *, reason: str) -> None:
        self.require_mutation("set_alive")
        target = self.player(player)

        def apply() -> None:
            target.alive = alive

        self._mutate(reason, apply)

    def set_alive_effect(self, player: PlayerId, alive: bool, *, reason: str) -> SetAliveEffect:
        return SetAliveEffect(
            player=player, alive=alive, reason=reason, _origin=self._effect_origin
        )

    def set_role(self, player: PlayerId, role: str | None, *, reason: str) -> None:
        """Set one player's mode-defined role string and record the transition."""

        self.require_mutation("set_role")
        target = self.player(player)
        if role is not None and (not isinstance(role, str) or not role.strip()):
            msg = "a role must be a non-empty string or None"
            raise ValueError(msg)

        def apply() -> None:
            target.role = role

        self._mutate(reason, apply)

    def set_role_effect(self, player: PlayerId, role: str | None, *, reason: str) -> SetRoleEffect:
        return SetRoleEffect(player=player, role=role, reason=reason, _origin=self._effect_origin)

    def assign_general(
        self,
        player: PlayerId,
        *,
        general_id: str,
        name: str,
        faction: str,
        gender: str | None,
        max_health: int,
        skill_ids: tuple[SkillId, ...],
        reason: str,
    ) -> None:
        """Assign a selected general to one not-yet-assigned seat."""

        self.require_mutation("assign_general")
        target = self.player(player)
        if target.general_id is not None or target.skills:
            msg = f"player {player} already has an assigned general"
            raise ValueError(msg)
        if not isinstance(general_id, str) or not general_id.strip():
            msg = "general_id must be a non-empty string"
            raise ValueError(msg)
        if not isinstance(name, str) or not name.strip():
            msg = "general name must be a non-empty string"
            raise ValueError(msg)
        if not isinstance(faction, str) or not faction.strip():
            msg = "general faction must be a non-empty string"
            raise ValueError(msg)
        if gender not in {None, "male", "female"}:
            msg = f"unknown general gender {gender!r}"
            raise ValueError(msg)
        if isinstance(max_health, bool) or not isinstance(max_health, int) or max_health <= 0:
            msg = "general max health must be a positive integer"
            raise ValueError(msg)
        if any(not isinstance(skill, str) or not skill.strip() for skill in skill_ids):
            msg = "general initial skills must be non-empty SkillId values"
            raise ValueError(msg)
        if not isinstance(reason, str) or not reason.strip():
            msg = "general assignment needs a non-empty reason"
            raise ValueError(msg)

        def apply() -> None:
            target.general_id = general_id
            target.name = name
            target.faction = faction
            target.gender = gender
            target.max_health = max_health
            target.health = max_health
            grants: list[SkillGrant] = []
            for skill in skill_ids:
                self._next_skill_instance += 1
                grants.append(SkillGrant(self._next_skill_instance, skill))
            target.skills = grants

        self._mutate(reason, apply)

    def assign_general_effect(
        self,
        player: PlayerId,
        *,
        general_id: str,
        name: str,
        faction: str,
        gender: str | None,
        max_health: int,
        skill_ids: tuple[SkillId, ...],
        reason: str,
    ) -> AssignGeneralEffect:
        return AssignGeneralEffect(
            player=player,
            general_id=general_id,
            name=name,
            faction=faction,
            gender=gender,
            max_health=max_health,
            skill_ids=skill_ids,
            reason=reason,
            _origin=self._effect_origin,
        )

    def grant_skill(self, player: PlayerId, skill: SkillId) -> int:
        self.require_mutation("grant_skill")
        target = self.player(player)

        def apply() -> int:
            self._next_skill_instance += 1
            instance = self._next_skill_instance
            target.skills.append(SkillGrant(instance, skill))
            return instance

        return self._mutate(f"grant skill {skill}", apply)

    def grant_skill_effect(self, player: PlayerId, skill: SkillId) -> GrantSkillEffect:
        return GrantSkillEffect(player=player, skill=skill, _origin=self._effect_origin)

    def revoke_skill(self, player: PlayerId, instance: int, *, reason: str) -> None:
        """Synchronous setup helper. Eventful disposal always runs in the driver."""

        self._remove_grants(((player, instance),), reason=reason, dispatch=False)

    def _remove_grants(
        self, grants: tuple[tuple[PlayerId, int], ...], *, reason: str, dispatch: bool
    ) -> tuple[CardMove, ...]:
        self.require_mutation("revoke_skill")
        sources = tuple(
            GrantSource(player, grant.skill, instance)
            for player, instance in dict.fromkeys(grants)
            if (grant := self.state.grant_of(player, instance)) is not None
        )
        cards = tuple(
            card
            for source in sources
            for card in self.state.cards_in(ZoneRef(ZoneKind.GENERAL, source.actor))
            if self.state.general_placements[card].source == source
        )
        if cards and not dispatch:
            raise ValueError("attached cards require revoke_skill_effect")

        def apply() -> tuple[CardMove, ...]:
            moves = self.state.move_cards(cards, ZoneRef(ZoneKind.DISCARD))
            for source in sources:
                self._forget_grant(source)
            return moves

        return self._mutate(reason, apply)

    def _forget_grant(self, revoked_source: GrantSource) -> None:
        player, instance = revoked_source.actor, revoked_source.instance
        target = self.player(player)
        target.skills = [grant for grant in target.skills if grant.instance != instance]
        # A lost skill removes only the marks generated by that concrete
        # grant (on any character), subtracting exactly that grant's
        # contributions. Unattributed core marks, contributions owned by
        # other grants, and independent rule effects keep their own lives.
        for key, contributions in tuple(self.state.mark_contributions.items()):
            if revoked_source in contributions:
                self._remove_mark_contributions(
                    key,
                    (revoked_source,),
                )
        for key, mark_source in tuple(self.state.mark_sources.items()):
            if mark_source == revoked_source and key not in self.state.mark_contributions:
                self.state.marks[key] = 0
                self.state.mark_sources.pop(key, None)
        # Counters and their framework expiry metadata belong to the
        # concrete grant instance. A revoked or reacquired grant can never
        # act again, so retaining those cells would be inert state that
        # could be mistaken for an active limit. Other same-name grants
        # and other characters keep their independent cells untouched.
        for key in tuple(self.state.counters):
            if key[0] == player and key[1] == instance:
                self.state.counters.pop(key, None)
                self.state.usage_scopes.pop(key, None)

    async def _run_revoke_skills(
        self,
        grants: tuple[tuple[PlayerId, int], ...],
        *,
        reason: str,
    ) -> None:
        moves = self._remove_grants(grants, reason=reason, dispatch=True)
        if moves:
            await self.dispatch_card_move(moves, ZoneRef(ZoneKind.DISCARD), reason=reason)

    def revoke_skill_effect(
        self, player: PlayerId, instance: int, *, reason: str
    ) -> RevokeSkillEffect:
        return RevokeSkillEffect(
            player=player, instance=instance, reason=reason, _origin=self._effect_origin
        )

    def counter(self, player: PlayerId, instance: int, name: str) -> int:
        return self.state.counters.get((player, instance, name), 0)

    def set_counter(self, player: PlayerId, instance: int, name: str, value: int) -> int:
        self.require_mutation("set_counter")
        key = (player, instance, name)

        def apply() -> int:
            self.state.counters[key] = value
            if value == 0:
                # An external/manual clear also detaches framework expiry metadata.
                self.state.usage_scopes.pop(key, None)
            return value

        return self._mutate(f"set counter {name}", apply)

    def set_counter_effect(
        self, player: PlayerId, instance: int, name: str, value: int
    ) -> SetCounterEffect:
        return SetCounterEffect(
            player=player,
            instance=instance,
            name=name,
            value=value,
            invocation=self.current_invocation_id,
            _origin=self._effect_origin,
        )

    def add_counter(self, player: PlayerId, instance: int, name: str, delta: int) -> int:
        self.require_mutation("add_counter")
        new_value = self.counter(player, instance, name) + delta
        return self.set_counter(player, instance, name, new_value)

    def add_counter_effect(
        self, player: PlayerId, instance: int, name: str, delta: int
    ) -> AddCounterEffect:
        return AddCounterEffect(
            player=player,
            instance=instance,
            name=name,
            delta=delta,
            invocation=self.current_invocation_id,
            _origin=self._effect_origin,
        )

    def mark(self, player: PlayerId, namespace: str, name: str) -> int:
        return self.state.marks.get((player, namespace, name), 0)

    def _require_mark_source(self, source: MarkSource) -> None:
        if not isinstance(source, MarkSource):
            raise TypeError("mark source must be a MarkSource")
        current = self.current_invocation
        if current is None or (
            current.owner,
            current.skill,
            current.instance,
        ) != (source.actor, source.skill, source.instance):
            raise ValueError("mark provenance must match the active skill invocation")
        grant = self.state.grant_of(source.actor, source.instance)
        if grant is None or grant.skill != source.skill:
            raise ValueError(f"{source.skill} mark source grant {source.instance} was lost")

    def _sync_mark_source(self, key: tuple[PlayerId, str, str]) -> None:
        contributions = self.state.mark_contributions.get(key)
        total = self.state.marks.get(key, 0)
        if total and contributions and len(contributions) == 1:
            source, value = next(iter(contributions.items()))
            if value == total:
                self.state.mark_sources[key] = source
                return
        self.state.mark_sources.pop(key, None)

    def _remove_mark_contributions(
        self,
        key: tuple[PlayerId, str, str],
        sources: tuple[MarkSource, ...],
    ) -> None:
        contributions = self.state.mark_contributions.get(key)
        if not contributions:
            return
        removed = sum(contributions[source] for source in sources if source in contributions)
        if removed == 0:
            return
        remaining = {
            source: value
            for source, value in contributions.items()
            if source not in sources and value
        }
        total = self.state.marks.get(key, 0) - removed
        if total == 0:
            self.state.marks[key] = 0
            self.state.mark_contributions.pop(key, None)
            self.state.mark_sources.pop(key, None)
            return
        self.state.marks[key] = total
        if remaining:
            self.state.mark_contributions[key] = remaining
        else:
            self.state.mark_contributions.pop(key, None)
        self._sync_mark_source(key)

    def set_mark(
        self,
        player: PlayerId,
        namespace: str,
        name: str,
        value: int,
        *,
        source: MarkSource | None = None,
    ) -> int:
        self.require_mutation("set_mark")
        if source is not None:
            self._require_mark_source(source)
        key = (player, namespace, name)

        def apply() -> int:
            self.state.marks[key] = value
            if value == 0:
                self.state.mark_contributions.pop(key, None)
                self.state.mark_sources.pop(key, None)
            elif source is not None:
                self.state.mark_contributions[key] = {source: value}
                self.state.mark_sources[key] = source
            else:
                self.state.mark_contributions.pop(key, None)
                self.state.mark_sources.pop(key, None)
            return value

        return self._mutate(f"set mark {name}", apply)

    def add_mark(
        self,
        player: PlayerId,
        namespace: str,
        name: str,
        delta: int,
        *,
        source: MarkSource,
    ) -> int:
        """Add one source-owned contribution and return the effective value."""

        self.require_mutation("add_mark")
        self._require_mark_source(source)
        if isinstance(delta, bool) or not isinstance(delta, int) or delta == 0:
            raise ValueError("mark delta must be a non-zero integer")
        if player not in self.state.players:
            raise ValueError(f"unknown mark holder {player!r}")
        key = (player, namespace, name)

        def apply() -> int:
            contributions = dict(self.state.mark_contributions.get(key, {}))
            updated = contributions.get(source, 0) + delta
            if updated:
                contributions[source] = updated
            else:
                contributions.pop(source, None)
            total = self.state.marks.get(key, 0) + delta
            if total == 0:
                self.state.marks[key] = 0
                self.state.mark_contributions.pop(key, None)
                self.state.mark_sources.pop(key, None)
                return 0
            self.state.marks[key] = total
            if contributions:
                self.state.mark_contributions[key] = contributions
            else:
                self.state.mark_contributions.pop(key, None)
            self._sync_mark_source(key)
            return total

        return self._mutate(f"add mark {name}", apply)

    async def _run_leave_field(self, effect: LeaveFieldEffect) -> None:
        """Retire cards, owned grants, limits and marks in one departure mutation."""

        self.require_mutation("leave_field")
        actor = effect.actor
        if self.player(actor).alive:
            raise ValueError("only a deceased actor can leave the field")
        if any(self.state.location_of(card).owner != actor for card in effect.cards):
            raise ValueError("departure can only discard cards on the departed actor")
        discard = ZoneRef(ZoneKind.DISCARD)

        plan = self._mark_departures(self.state._plan_movement(effect.cards, discard))

        def apply() -> tuple[CardMove, ...]:
            moves = self.state._commit_movement(plan)
            for key, total in tuple(self.state.marks.items()):
                holder, _namespace, _name = key
                if holder == actor:
                    if total:
                        self.state.marks[key] = 0
                    self.state.mark_contributions.pop(key, None)
                    self.state.mark_sources.pop(key, None)
                    continue
                contributions = self.state.mark_contributions.get(key)
                if not contributions:
                    source = self.state.mark_sources.get(key)
                    if source is not None and source.actor == actor:
                        self.state.marks[key] = 0
                        self.state.mark_sources.pop(key, None)
                    continue
                affected = tuple(source for source in contributions if source.actor == actor)
                if affected:
                    self._remove_mark_contributions(key, affected)

            # Death-time and before-leaving windows have finished. Retire
            # membership with the general, before any discard listener sees
            # this batch. A committed invocation and independent rule effects
            # have their own lifetimes and still name the old grant in trace.
            for grant in tuple(self.player(actor).skills):
                self._forget_grant(GrantSource(actor, grant.skill, grant.instance))
            return moves

        moves = self._mutate(effect.reason, apply)
        if moves:
            await self.dispatch_card_move(moves, discard, reason=effect.reason)

    def set_mark_effect(
        self,
        player: PlayerId,
        namespace: str,
        name: str,
        value: int,
        *,
        source: MarkSource | None = None,
    ) -> SetMarkEffect:
        return SetMarkEffect(
            player=player,
            namespace=namespace,
            name=name,
            value=value,
            source=source,
            invocation=self.current_invocation_id,
            _origin=self._effect_origin,
        )

    def add_mark_effect(
        self,
        player: PlayerId,
        namespace: str,
        name: str,
        delta: int,
        *,
        source: MarkSource,
    ) -> AddMarkEffect:
        return AddMarkEffect(
            player=player,
            namespace=namespace,
            name=name,
            delta=delta,
            source=source,
            invocation=self.current_invocation_id,
            _origin=self._effect_origin,
        )

    def leave_field_effect(
        self, actor: PlayerId, cards: tuple[CardId, ...], *, reason: str
    ) -> LeaveFieldEffect:
        return LeaveFieldEffect(actor, cards, reason, _origin=self._effect_origin)

    # -- events ----------------------------------------------------------

    def dispatch(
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
        dead_owner_opportunity: PlayerId | None = None,
        actor_step: ActorStep | None = None,
    ) -> DispatchEffect:
        if actor_step is not None and (actor is None or actor not in actor_step.order):
            msg = "an actor step must include its actor in the timing order"
            raise ValueError(msg)
        return DispatchEffect(
            actor_step=actor_step,
            timing=timing,
            actor=actor,
            targets=targets,
            source_card=source_card,
            source_skill=source_skill,
            summary=summary,
            payload=dict(payload) if payload is not None else {},
            during=during,
            parent_event=None if self.current_event is None else self.current_event.id,
            invocation_id=self.current_invocation_id,
            _dead_owner_opportunity=dead_owner_opportunity,
            _origin=self._effect_origin,
        )

    async def _run_dispatch(self, request: DispatchEffect) -> GameEvent:
        timing = request.timing
        actor = request.actor
        targets = request.targets
        source_card = request.source_card
        source_skill = request.source_skill
        summary = request.summary
        self._next_event += 1
        parent = None if request.parent_event is None else EventId(int(request.parent_event))
        event = GameEvent(
            id=EventId(self._next_event),
            timing=timing,
            parent=parent,
            actor=actor,
            targets=targets,
            source_card=source_card,
            source_skill=source_skill,
            summary=summary,
            payload=dict(request.payload),
            _dead_owner_opportunity=request._dead_owner_opportunity,
        )
        # Reserve the logical opening position. Even a failed dispatch is recorded
        # below, so sequence numbers stay contiguous when a handler raises.
        event_seq = self._take_seq()
        self._event_stack.append(event)

        def write_record(status: str) -> None:
            assert status in {"completed", "failed", "terminated"}
            self._record(
                EventRecord(
                    seq=event_seq,
                    id=event.id,
                    parent=parent,
                    timing=timing,
                    actor=actor,
                    targets=targets,
                    source_card=event.source_card,
                    source_skill=source_skill,
                    summary=summary,
                    payload=event.payload,
                    invocation_id=self.current_invocation_id,
                    status=status,
                )
            )
            if status == "completed":
                self._completed_event_headers.append(
                    PublicEvent(
                        sequence=int(event.id),
                        kind=timing,
                        actor=actor,
                        targets=targets,
                        summary="",
                    )
                )

        try:
            if request._opening_moves:
                for hook in tuple(self._opening_move_hooks):
                    await RunCallbackEffect(
                        callback=hook, args=(request._opening_moves,), _origin=self._effect_origin
                    )
            executed: dict[tuple[PlayerId, SkillId, int | None, str], int] = {}
            stopped: set[tuple[PlayerId, SkillId, int | None, str]] = set()
            priority_ceilings: dict[PlayerId, int] = {}
            actor_step_done = False
            while True:
                invocation = await self._next_unexecuted_invocation(
                    timing,
                    event,
                    executed,
                    stopped,
                    priority_ceilings,
                    actor_step=request.actor_step,
                    actor_step_done=actor_step_done,
                )
                if isinstance(invocation, ActorStep):
                    actor_step_done = True
                    await RunCallbackEffect(
                        callback=invocation.resolve, args=(event,), _origin=self._effect_origin
                    )
                    continue
                if invocation is None:
                    break
                identity = (
                    invocation.player,
                    invocation.skill,
                    invocation.instance,
                    invocation.declaration_id,
                )
                if invocation.instance is not None and (
                    self.state.grant_of(invocation.player, invocation.instance) is None
                ):
                    continue
                if invocation.instance is None:
                    await InvokeHandlerEffect(
                        handler=invocation.handler,
                        event=event,
                        player=invocation.player,
                        instance=invocation.instance,
                        trusted_infrastructure=invocation.trusted_infrastructure,
                        _origin=self._effect_origin,
                    )
                    stopped.add(identity)
                    continue
                invocation_parent = self.current_invocation_id
                self._next_invocation += 1
                invocation_id = InvocationId(self._next_invocation)
                self._record_invocation(
                    invocation_id,
                    skill=invocation.skill,
                    owner=invocation.player,
                    instance=invocation.instance,
                    status="opportunity",
                    parent=invocation_parent,
                    event_id=event.id,
                )
                async with self.invocation(
                    skill=invocation.skill,
                    owner=invocation.player,
                    instance=invocation.instance,
                    event_id=event.id,
                    invocation_id=invocation_id,
                ):
                    await InvokeHandlerEffect(
                        handler=invocation.handler,
                        event=event,
                        player=invocation.player,
                        instance=invocation.instance,
                        trusted_infrastructure=invocation.trusted_infrastructure,
                        _origin=self._effect_origin,
                    )
                    if self._invocation_decisions.get(invocation_id) != "committed":
                        stopped.add(identity)
            if request.during is not None:
                # The event stays on the stack so nested responses, damage,
                # and dying windows keep it as their parent.
                await RunCallbackEffect(
                    callback=request.during,
                    args=(event,),
                    _origin=self._effect_origin,
                )
            write_record("completed")
            return event
        except StopExecution:
            write_record("terminated")
            raise
        except GeneratorExit:
            write_record("terminated" if self.terminal is not None else "failed")
            raise
        except BaseException:
            # Preserve the opened event and its partial factual payload; it is not
            # a completed settlement, and the original exception is re-raised.
            write_record("failed")
            raise
        finally:
            # Generic scope finalization: a domain context may expose close().
            close = getattr(event.context, "close", None)
            if callable(close):
                close()
            self._event_stack.pop()

    async def _next_unexecuted_invocation(
        self,
        timing: str,
        event: GameEvent,
        executed: dict[tuple[PlayerId, SkillId, int | None, str], int],
        stopped: set[tuple[PlayerId, SkillId, int | None, str]],
        priority_ceilings: dict[PlayerId, int],
        *,
        actor_step: ActorStep | None,
        actor_step_done: bool,
    ) -> TriggerInvocation | ActorStep | None:
        scoped_collect = getattr(self.triggers, "collect_with_runtime", None)
        if callable(scoped_collect):
            collected = scoped_collect(timing, event, self.state, runtime=self)
        else:
            collected = self.triggers.collect(timing, event, self.state)
        seen: set[tuple[PlayerId, SkillId, int | None, str]] = set()
        candidates: list[
            tuple[
                tuple[PlayerId, SkillId, int | None, str],
                int,
                TriggerInvocation,
            ]
        ] = []
        for candidate in collected:
            if (
                not isinstance(candidate.declaration_id, str)
                or not candidate.declaration_id.strip()
            ):
                msg = f"trigger {candidate.skill} needs a non-empty stable declaration_id"
                raise TriggerIdentityError(msg)
            key = (
                candidate.player,
                candidate.skill,
                candidate.instance,
                candidate.declaration_id,
            )
            if key in seen:
                msg = f"duplicate trigger declaration identity {key!r} in one collection"
                raise TriggerIdentityError(msg)
            seen.add(key)
            limit = candidate.max_activations
            if isinstance(limit, bool) or not isinstance(limit, int):
                msg = f"trigger {candidate.skill} has non-integer max_activations {limit!r}"
                raise TriggerIdentityError(msg)
            if limit <= 0:
                continue
            owner_state = self.state.players.get(candidate.player)
            if owner_state is None or (
                not owner_state.alive and event._dead_owner_opportunity != candidate.player
            ):
                # A departed character no longer participates in subsequent
                # settlement. A trusted death-process window may name exactly
                # that deceased character for its own event only; enforce this
                # at the executor boundary so custom TriggerSources cannot
                # reopen any other dead opportunity.
                continue
            if key in stopped or (actor_step_done and candidate.player == event.actor):
                continue
            used = executed.get(key, 0)
            if used >= limit:
                continue
            if candidate.priority is not None:
                ceiling = priority_ceilings.get(candidate.player)
                if ceiling is not None and candidate.priority > ceiling:
                    continue
            candidates.append((key, used, candidate))
        if actor_step is not None and not actor_step_done and event.actor is not None:
            order = actor_step.order
            # The collector already orders grants by seat. Insert the
            # actor's lower-priority step only at the end of their block.
            earlier_or_current = order[: order.index(event.actor) + 1]
            if (
                (not candidates or candidates[0][2].player not in earlier_or_current)
                and self.state.players[event.actor].alive
                and actor_step.eligible()
            ):
                return actor_step
        if not candidates:
            return None
        first_actor = candidates[0][2].player
        actor_candidates = [item for item in candidates if item[2].player == first_actor]
        selected = actor_candidates[0]
        if all(item[2].priority is not None for item in actor_candidates):
            top_priority = max(
                item[2].priority for item in actor_candidates if item[2].priority is not None
            )
            top = [item for item in actor_candidates if item[2].priority == top_priority]
            if len(top) > 1:
                selected = await self._choose_trigger_order(first_actor, top)
            else:
                selected = top[0]
        key, used, candidate = selected
        if candidate.priority is not None:
            ceiling = priority_ceilings.get(candidate.player)
            priority_ceilings[candidate.player] = (
                candidate.priority if ceiling is None else min(ceiling, candidate.priority)
            )
        executed[key] = used + 1
        return candidate

    async def _choose_trigger_order(
        self,
        player: PlayerId,
        candidates: list[
            tuple[
                tuple[PlayerId, SkillId, int | None, str],
                int,
                TriggerInvocation,
            ]
        ],
    ) -> tuple[tuple[PlayerId, SkillId, int | None, str], int, TriggerInvocation]:
        """Let one character choose which tied authored trigger resolves first."""

        by_key = {item[0]: item for item in candidates}
        labels = [item[2].label or str(item[2].skill) for item in candidates]
        duplicate_labels = len(labels) != len(set(labels))
        options = tuple(
            ChoiceOption(
                label=(
                    f"{label}（{item[2].declaration_id.rsplit(':', 1)[-1]}）"
                    if duplicate_labels
                    else label
                ),
                value=item[0],
                detail=f"技能 {item[2].skill}，时机声明 {item[2].declaration_id}",
            )
            for item, label in zip(candidates, labels, strict=True)
        )
        choice = Options(
            "同一时机有多个同优先级技能可处理，请选择先处理的一项",
            options,
        )
        selected = self.resolve_choose(
            Choose(
                player,
                choice,
                TRIGGER_ORDER_REASON,
                None,
                invocation_id=self.current_invocation_id,
                _origin=self._effect_origin,
            )
        )
        return by_key[selected]


def move_payload(move: CardMove) -> dict[str, Any]:
    return {
        "card": int(move.card),
        "from_kind": move.from_zone.kind.value,
        "from_owner": move.from_zone.owner,
        "to_kind": move.to_zone.kind.value,
        "to_owner": move.to_zone.owner,
        "from_index": move.from_index,
        "to_index": move.to_index,
        **({"from_container": move.from_container} if move.from_container is not None else {}),
        **(
            {"from_container_holder": move.from_container_holder}
            if move.from_container_holder is not None
            else {}
        ),
        **({"to_container": move.to_container} if move.to_container is not None else {}),
        **({"exchange": True} if move.exchange else {}),
        **({"from_judge": move.from_judge.snapshot()} if move.from_judge else {}),
        **({"to_judge": move.to_judge.snapshot()} if move.to_judge else {}),
        **({"from_general": move.from_general.snapshot()} if move.from_general else {}),
        **({"to_general": move.to_general.snapshot()} if move.to_general else {}),
        **(
            {
                "loss_marks": [
                    {"namespace": mark.namespace, "name": mark.name, "order": mark.order}
                    for mark in move.loss_marks
                ]
            }
            if move.loss_marks
            else {}
        ),
    }


def zone_label(zone: ZoneRef) -> str:
    return zone.kind.value if zone.owner is None else f"{zone.kind.value}:{zone.owner}"


__all__ = ["GameRuntime", "move_payload", "zone_label"]
