"""Skill-bound author context with automatic attribution and scope enforcement.

``SkillContext`` is a short-lived ``RuleContext`` for one invoked skill grant.
It adds identity, not state: the same engine, zones, decision oracle and random
streams are used. A retained context is read-only metadata after its invocation
ends; operations that decide or mutate raise ``InvocationClosedError``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

from sgs.contracts.choice import Choice
from sgs.contracts.ids import CardId, InvocationId, PlayerId, SkillId

from .context import RuleContext
from .errors import InvocationClosedError, RuleViolation

if TYPE_CHECKING:
    from sgs.engine.effects import RecordInvocationDecisionEffect, SetCounterEffect
    from sgs.engine.state import Card

    from .actions import ActionOption, BoundAction
    from .cardplay import ViewAsContext
    from .damage import DamageNature, DamageOutcome
    from .player import BoundPlayer
    from .readviews import ReadOnlyCardUseView, ReadOnlyResolutionView
    from .recovery import RecoveryOutcome
    from .responsequery import ResponsePurpose


class SkillContext(RuleContext):
    """Domain operations bound to ``owner``'s ``skill`` grant and invocation."""

    __slots__ = (
        "_instance",
        "_invocation",
        "_owner",
        "_skill",
        "_usage_counter",
        "_usage_scope",
    )

    def __init__(
        self,
        runtime: RuleContext,
        *,
        owner: PlayerId,
        skill: SkillId,
        instance: int,
        invocation: InvocationId,
        usage_counter: str | None = None,
        usage_scope: Literal["turn", "phase", "game"] = "turn",
    ) -> None:
        super().__init__(runtime._engine)
        self._owner = owner
        self._skill = skill
        self._instance = instance
        self._invocation = invocation
        self._usage_counter = usage_counter
        self._usage_scope = usage_scope

    @property
    def owner(self) -> PlayerId:
        return self._owner

    @property
    def skill(self) -> SkillId:
        return self._skill

    @property
    def instance(self) -> int:
        return self._instance

    @property
    def invocation(self) -> InvocationId:
        return self._invocation

    @property
    def open(self) -> bool:
        return self._engine.invocation_is_active(self._invocation)

    @property
    def committed(self) -> bool:
        """Whether this active invocation recorded its committed transition."""

        return self._engine.invocation_is_committed(self._invocation)

    @property
    def view_as_context(self) -> ViewAsContext | None:
        """Active invocations are not conversion offers."""

        return None

    @property
    def card_uses(self) -> ReadOnlyCardUseView:  # ty: ignore[incompatible-property-override]
        from .readviews import ReadOnlyCardUseView

        return ReadOnlyCardUseView(self._card_uses_ledger())

    @property
    def resolutions(self) -> ReadOnlyResolutionView:  # ty: ignore[incompatible-property-override]
        from .readviews import ReadOnlyResolutionView

        return ReadOnlyResolutionView(self._resolution_ledger())

    def _ensure_open(self) -> None:
        if not self.open:
            msg = (
                f"{self._skill} invocation {self._invocation} has ended; "
                "this skill context cannot make further decisions or changes"
            )
            raise InvocationClosedError(msg)

    def _attribute(self, source_skill: SkillId | None) -> SkillId:
        return self._skill if source_skill is None else source_skill

    def player(self, player: PlayerId) -> BoundPlayer:
        """Return an author proxy for a known player, bound to this invocation."""

        self._ensure_open()
        if player not in self._engine.state.players:
            msg = f"unknown player {player!r}"
            raise RuleViolation(msg)
        from .player import BoundPlayer, PlayerRef

        return BoundPlayer(PlayerRef(player), self)

    def _bound_source_skill(self) -> SkillId:
        # Bound actions resolve attribution from their current execution scope.
        # The pure Action never stores this invocation-derived value.
        return self._skill

    def set_counter(
        self, player: PlayerId, instance: int, name: str, value: int
    ) -> SetCounterEffect:
        self._ensure_open()
        return super().set_counter(player, instance, name, value)

    async def choose[T](
        self,
        player: PlayerId,
        choice: Choice[T],
        *,
        reason: str,
        source_skill: SkillId | None = None,
    ) -> T:
        self._ensure_open()
        return await super().choose(
            player, choice, reason=reason, source_skill=self._attribute(source_skill)
        )

    def _ensure_decidable(self) -> None:
        self._ensure_open()
        try:
            self._engine._decidable_invocation(
                self._invocation,
                skill=self._skill,
                owner=self._owner,
                instance=self._instance,
                counter=self._usage_counter,
            )
        except ValueError as error:
            raise RuleViolation(str(error)) from error

    def _decision_effect(
        self, status: Literal["committed", "declined"]
    ) -> RecordInvocationDecisionEffect:
        self._ensure_open()
        counter = self._usage_counter if status == "committed" else None
        try:
            self._engine._decidable_invocation(
                self._invocation,
                skill=self._skill,
                owner=self._owner,
                instance=self._instance,
                counter=counter,
            )
        except ValueError as error:
            raise RuleViolation(str(error)) from error
        return self._engine.record_invocation_decision_effect(
            invocation_id=self._invocation,
            skill=self._skill,
            owner=self._owner,
            instance=self._instance,
            status=status,
            counter=counter,
            counter_scope=self._usage_scope,
        )

    def commit_skill(self) -> RecordInvocationDecisionEffect:
        """Explicitly commit this already-entered invocation once.

        This is distinct from ordinary ``confirm`` and from returning normally.
        It charges a declared ``OncePerTurn``, ``OncePerPhase`` or
        ``OncePerGame`` trigger counter (if any) and then records ``committed``
        after the handler's ``started`` record. The framework does not infer
        effects, success, or a charge without a declaration. Mandatory trigger
        declarations commit through this path before the handler body runs.
        """

        return self._decision_effect("committed")

    def decline_skill(self) -> RecordInvocationDecisionEffect:
        """Explicitly decline this already-entered invocation once."""

        return self._decision_effect("declined")

    def discard_hand_cards(
        self,
        player: PlayerId,
        *,
        count: int | tuple[int, int],
        prompt: str,
        reason: str,
        decision_reason: str | None = None,
        source_skill: SkillId | None = None,
        actor: PlayerId | None = None,
        options_prompt: str = "选择要弃置的手牌",
    ) -> BoundAction[tuple[CardId, ...]]:
        self._ensure_open()
        from .actions import DiscardHandCards

        return DiscardHandCards(
            player=player,
            count=count,
            prompt=prompt,
            reason=reason,
            decision_reason=decision_reason,
            source_skill=source_skill,
            actor=actor,
            options_prompt=options_prompt,
        ).bind(self)

    def draw_with_recycle(
        self,
        player: PlayerId,
        count: int,
        *,
        reason: str,
        source_skill: SkillId | None = None,
    ) -> BoundAction[tuple[CardId, ...]]:
        self._ensure_open()
        from .actions import DrawCards

        return DrawCards(
            player=player,
            count=count,
            reason=reason,
            source_skill=source_skill,
        ).bind(self)

    def judge(
        self,
        player: PlayerId,
        *,
        reason: str,
        source_skill: SkillId | None = None,
        discard_result: bool = True,
    ) -> BoundAction[Card]:
        self._ensure_open()
        from .actions import Judge

        return Judge(
            player=player,
            reason=reason,
            source_skill=source_skill,
            discard_result=discard_result,
        ).bind(self)

    def damage(
        self,
        source: PlayerId | None,
        target: PlayerId,
        amount: int,
        *,
        nature: DamageNature | None = None,
        card: CardId | None = None,
        source_skill: SkillId | None = None,
    ) -> BoundAction[DamageOutcome]:
        self._ensure_open()
        from .actions import DealDamage
        from .damage import DamageNature

        return DealDamage(
            source=source,
            target=target,
            amount=amount,
            nature=DamageNature.NORMAL if nature is None else nature,
            card=card,
            source_skill=source_skill,
        ).bind(self)

    def use_card(self, request: Any) -> Any:
        """Request a complete logical-card use attributed to this invocation."""

        from .carduserequest import UseCardRequest
        from .effects import UseCardEffect

        self._ensure_open()
        if not isinstance(request, UseCardRequest):
            msg = "use_card needs a UseCardRequest"
            raise RuleViolation(msg)
        if request.generated_by is not None:
            msg = "material-less generated card use requires request_generated_card_use"
            raise RuleViolation(msg)
        if request.source_equipment is not None:
            msg = "equipment-sourced card use cannot be attributed to a skill invocation"
            raise RuleViolation(msg)
        if request.user != self._owner:
            msg = "a skill invocation may only request a card use for its owner"
            raise RuleViolation(msg)
        if (request.source_skill is not None or request.source_instance is not None) and (
            request.source_skill,
            request.source_instance,
        ) != (self._skill, self._instance):
            msg = "converted card-use attribution does not match this skill invocation"
            raise RuleViolation(msg)
        return UseCardEffect(request, self._invocation, _origin=self._engine._effect_origin)

    def request_generated_card_use(
        self,
        actor: PlayerId,
        name: str,
        targets: tuple[PlayerId, ...] = (),
        *,
        reason: str,
    ) -> Any:
        """Request one skill-caused material-less logical-card use by ``actor``."""

        from .carduserequest import UseCardRequest
        from .effects import UseCardEffect

        self._ensure_open()
        if actor not in self._engine.state.players:
            msg = f"generated card-use actor {actor!r} is not seated"
            raise RuleViolation(msg)
        if not isinstance(name, str) or not name.strip():
            msg = "generated card use needs a non-empty logical card name"
            raise RuleViolation(msg)
        if not isinstance(targets, tuple):
            msg = "generated card-use targets must be a tuple"
            raise RuleViolation(msg)
        if not isinstance(reason, str) or not reason.strip():
            msg = "generated card use needs a non-empty reason"
            raise RuleViolation(msg)
        request = UseCardRequest(
            user=actor,
            name=name,
            targets=targets,
            generated_by=str(self._skill),
            reason=reason,
        )
        return UseCardEffect(request, self._invocation, _origin=self._engine._effect_origin)

    async def request_assistance(self, request: Any) -> Any:
        """Ask eligible helpers through this invocation's assistance declaration."""

        self._ensure_open()
        from .cardrequest import CardRequest, request_assistance

        if not isinstance(request, CardRequest):
            msg = "request_assistance needs a CardRequest"
            raise RuleViolation(msg)
        return await request_assistance(self, request)

    def use_assisted_committed_card(self, request: Any) -> Any:
        """Execute an already committed provided card as the owner's logical use."""

        from .carduserequest import UseCardRequest
        from .effects import UseCardEffect

        self._ensure_open()
        if not isinstance(request, UseCardRequest):
            msg = "use_assisted_committed_card needs a UseCardRequest"
            raise RuleViolation(msg)
        if request.committed is None or request.committed.logical.provided_by is None:
            msg = "assisted card use needs an already committed provided card"
            raise RuleViolation(msg)
        scope = self._engine.current_invocation
        if (
            scope is None
            or scope.id != self._invocation
            or request.committed._assisted_invocation != self._invocation
        ):
            msg = "assisted card use must remain bound to the invocation that obtained it"
            raise RuleViolation(msg)
        if request.user != self._owner:
            msg = "assisted card use must belong to the active skill owner"
            raise RuleViolation(msg)
        return UseCardEffect(request, None, _origin=self._engine._effect_origin)

    def recover_health(
        self,
        target: PlayerId,
        amount: int,
        *,
        reason: str,
        actor: PlayerId | None = None,
        source_skill: SkillId | None = None,
        card_name: str | None = None,
        purpose: ResponsePurpose | None = None,
    ) -> BoundAction[RecoveryOutcome]:
        self._ensure_open()
        from .actions import RecoverHealth

        return RecoverHealth(
            target=target,
            amount=amount,
            reason=reason,
            actor=actor,
            source_skill=source_skill,
            card_name=card_name,
            purpose=purpose,
        ).bind(self)

    async def confirm(
        self,
        player: PlayerId,
        prompt: str,
        *,
        reason: str = "confirm",
        source_skill: SkillId | None = None,
        accept_label: str = "是",
        decline_label: str = "否",
    ) -> bool:
        self._ensure_open()
        return await super().confirm(
            player,
            prompt,
            reason=reason,
            source_skill=self._attribute(source_skill),
            accept_label=accept_label,
            decline_label=decline_label,
        )

    async def choose_one(
        self,
        player: PlayerId,
        prompt: str,
        *options: ActionOption[Any],
        reason: str = "choose_one",
        source_skill: SkillId | None = None,
        auto_single: bool = False,
    ) -> Any:
        self._ensure_open()
        return await super().choose_one(
            player,
            prompt,
            *options,
            reason=reason,
            source_skill=self._attribute(source_skill),
            auto_single=auto_single,
        )


class ReadOnlySkillContext:
    """Grant-bound read access for view-as and availability predicates.

    It deliberately is not a ``RuleContext`` subclass and owns no invocation.
    ``BoundPlayer`` reads work with this binding; every action requires a live
    :class:`SkillContext` opened for an actual invocation.
    """

    __slots__ = ("_instance", "_owner", "_runtime", "_skill", "_state", "_view_as_context")

    def __init__(
        self,
        state: Any,
        *,
        owner: PlayerId,
        skill: SkillId,
        instance: int,
        view_as_context: ViewAsContext | None = None,
        runtime: Any = None,
    ) -> None:
        self._state = state
        self._runtime = runtime
        self._owner = owner
        self._skill = skill
        self._instance = instance
        self._view_as_context = view_as_context

    @property
    def owner(self) -> PlayerId:
        return self._owner

    @property
    def skill(self) -> SkillId:
        return self._skill

    @property
    def instance(self) -> int:
        return self._instance

    @property
    def view_as_context(self) -> ViewAsContext | None:
        """The current immutable conversion request, or legacy inspection."""

        return self._view_as_context

    def faction(self, player: PlayerId) -> str:
        """Return one seated player's public faction metadata for a pure query."""

        return self._state.players[player].faction or ""

    @property
    def turn_number(self) -> int:
        self._ensure_open()
        return int(self._state.turn_number)

    @property
    def phase_instance(self) -> int:
        self._ensure_open()
        if self._runtime is None:
            msg = "phase_instance query requires a runtime-backed rule binding"
            raise RuleViolation(msg)
        return int(self._runtime.phase_instance)

    @property
    def open(self) -> bool:
        grant = self._state.grant_of(self._owner, self._instance)
        return grant is not None and grant.skill == self._skill

    def _ensure_open(self) -> None:
        if not self.open:
            msg = f"{self._skill} grant instance {self._instance} is no longer active"
            raise InvocationClosedError(msg)

    def player_name(self, player: PlayerId) -> str:
        self._ensure_open()
        return str(self._state.players[player].name)

    def gender(self, player: PlayerId) -> str | None:
        self._ensure_open()
        value = self._state.players[player].gender
        return None if value is None else str(value)

    def judge_zone(self, player: PlayerId) -> tuple[CardId, ...]:
        from sgs.engine.state import ZoneKind, ZoneRef

        self._ensure_open()
        return self._state.cards_in(ZoneRef(ZoneKind.JUDGE, player))

    def player_ids(self) -> tuple[PlayerId, ...]:
        self._ensure_open()
        return tuple(
            player.id for player in sorted(self._state.players.values(), key=lambda item: item.seat)
        )

    def is_current_player(self, player: PlayerId) -> bool:
        self._ensure_open()
        return bool(self._state.current_player == player)

    def has_skill(self, player: PlayerId, skill: SkillId | str) -> bool:
        self._ensure_open()
        if not isinstance(skill, str) or not skill.strip():
            msg = f"invalid skill id {skill!r}"
            raise RuleViolation(msg)
        member = self._state.players.get(player)
        if member is None:
            return False
        normalized = SkillId(skill)
        return any(grant.skill == normalized for grant in member.skills)

    def has_skill_definition(self, skill: SkillId | str) -> bool:
        """Whether the current rule source defines ``skill`` by stable id."""

        self._ensure_open()
        if not isinstance(skill, str) or not skill.strip():
            msg = f"invalid skill id {skill!r}"
            raise RuleViolation(msg)
        if self._runtime is None:
            return False
        from .rulequery import skill_definition_available

        return skill_definition_available(self._runtime.triggers, SkillId(skill))

    def is_play_phase(self, player: PlayerId) -> bool:
        self._ensure_open()
        state = self._state
        return (
            state.players[player].alive
            and state.current_player == player
            and state.current_phase == "play"
        )

    def is_alive(self, player: PlayerId) -> bool:
        self._ensure_open()
        return bool(self._state.players[player].alive)

    def health(self, player: PlayerId) -> int:
        self._ensure_open()
        return int(self._state.players[player].health)

    def max_health(self, player: PlayerId) -> int:
        self._ensure_open()
        return int(self._state.players[player].max_health)

    def can_target(self, source: PlayerId, target: PlayerId, name: str) -> bool:
        """Pure target-permission query when this binding has a live runtime."""

        self._ensure_open()
        from .targetquery import build_target_query

        try:
            query = build_target_query(
                self._state,
                source=source,
                target=target,
                name=name,
            )
        except (TypeError, ValueError) as error:
            raise RuleViolation(str(error)) from error
        return self._rule_query().can_target(query).allowed

    def _rule_query(self) -> Any:
        """Return shared read-only geometry/limit queries for this binding."""

        self._ensure_open()
        if self._runtime is None:
            msg = "rule query requires a runtime-backed skill binding"
            raise RuleViolation(msg)
        from .context_profiles import current_profiles
        from .rulequery import RuleQuery

        profiles = current_profiles(self._runtime)
        provider = None if profiles is None else profiles.query_provider
        return RuleQuery(self._state, provider)

    def in_attack_range(self, source: PlayerId, target: PlayerId) -> bool:
        """Pure query for final distance within the source's attack range."""

        return bool(self._rule_query().in_attack_range(source, target))

    def use_limit(self, player: PlayerId, name: str) -> int | None:
        """Pure query for one player's current use limit of ``name``."""

        return self._rule_query().use_limit(player, name)

    def used_in_phase(
        self,
        player: PlayerId,
        names: str | tuple[str, ...] | list[str],
        *,
        phase: str = "play",
    ) -> int:
        """Count formal card uses by ``player`` in this turn's concrete phase."""

        from .cardplay import CardOperation
        from .context import _normalize_card_names

        self._ensure_open()
        card_names = _normalize_card_names(names)
        if not isinstance(phase, str) or not phase.strip():
            msg = "used_in_phase needs a non-empty phase"
            raise RuleViolation(msg)
        if self._runtime is None:
            msg = "card-use history query requires a runtime-backed skill binding"
            raise RuleViolation(msg)
        from .session import get_session

        try:
            ledger = get_session(self._runtime).card_uses
        except (RuntimeError, ValueError) as error:
            raise RuleViolation(str(error)) from error
        uses = ledger.uses_in_phase(
            player=player,
            turn_number=self._state.turn_number,
            phase=phase,
            names=card_names,
            operation=CardOperation.USE,
            phase_instance=self.phase_instance,
        )
        return len(uses)

    def hand(self, player: PlayerId) -> tuple[CardId, ...]:
        self._ensure_open()
        return self._state.hand(player)

    def equipment(self, player: PlayerId) -> tuple[CardId, ...]:
        from sgs.engine.state import ZoneKind, ZoneRef

        self._ensure_open()
        return self._state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, player))

    def card(self, card: CardId) -> Card:
        self._ensure_open()
        return self._state.cards[card]

    def counter(self, player: PlayerId, instance: int, name: str) -> int:
        self._ensure_open()
        return int(self._state.counters.get((player, instance, name), 0))

    def player(self, player: PlayerId) -> BoundPlayer:
        self._ensure_open()
        if player not in self._state.players:
            msg = f"unknown player {player!r}"
            raise RuleViolation(msg)
        from .player import BoundPlayer, PlayerRef

        return BoundPlayer(PlayerRef(player), self)


__all__ = ["ReadOnlySkillContext", "SkillContext"]
