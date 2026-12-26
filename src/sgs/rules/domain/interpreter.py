"""The sole interpreter for engine and domain effects on one game runtime.

It validates request provenance, returns explicit immediate/delegated/stop
results to the generic one-shot driver, and chooses which runtime authority a
child program receives. Domain implementations run only in trusted child
frames; trigger handlers and rule callbacks run in untrusted child frames and
must request their effects through the same driver.
"""

from __future__ import annotations

from collections.abc import Coroutine
from dataclasses import replace
from typing import Any, cast

from sgs.contracts.ids import PlayerId
from sgs.effects import (
    Completed,
    Delegate,
    Immediate,
    Stop,
    Terminated,
    UnhandledEffectError,
    run_outcome,
)
from sgs.engine.effects import (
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
from sgs.engine.errors import InvalidEffectOrigin
from sgs.engine.runtime import GameRuntime

from .actions import (
    ActionRequest,
    BoundAction,
    ChangeMaxHealth,
    DealDamage,
    DiscardHandCards,
    DiscardProcessingCard,
    DiscardSelectedCards,
    DrawCards,
    GiveHandCards,
    GiveViewedCards,
    Judge,
    LoseHealth,
    ObtainDamageChannelCards,
    ObtainHandCard,
    ObtainPublicCard,
    PlaceViewedCards,
    RecoverHealth,
    ReplaceJudgmentCard,
    RevealHandCard,
    SkipCurrentPhase,
    TransferCardTarget,
    TurnOver,
    ViewDeckTop,
)
from .cardplay import CommitAssistedCard, CommitCard, CommittedCard
from .carduserequest import (
    CardUseExecution,
    CardUseInvocation,
    GeneratedCardUseExecution,
    UseCardRequest,
)
from .context import RuleContext
from .context_profiles import current_profiles
from .effects import (
    ApplyRuleEffect,
    GrantTemporarySkillEffect,
    RevokeRuleEffect,
    SignalRuleEventEffect,
    UseCardEffect,
)
from .errors import RuleViolation
from .general_cards import GeneralCardTransfer
from .ruleeffects import ExpireSkillGrant, RuleEffect, rule_effect_ledger
from .vitality import HEALTH_CHANGED_EVENT

_TRUSTED_ACTION_TYPES = frozenset(
    {
        DealDamage,
        DiscardProcessingCard,
        DiscardHandCards,
        DiscardSelectedCards,
        DrawCards,
        GeneralCardTransfer,
        GiveHandCards,
        GiveViewedCards,
        Judge,
        LoseHealth,
        ChangeMaxHealth,
        ObtainDamageChannelCards,
        ObtainHandCard,
        ObtainPublicCard,
        PlaceViewedCards,
        RecoverHealth,
        ReplaceJudgmentCard,
        RevealHandCard,
        SkipCurrentPhase,
        TransferCardTarget,
        TurnOver,
        ViewDeckTop,
        CommitAssistedCard,
        CommitCard,
    }
)

# These requests only inspect/choose, transition activation state, or enter an
# already committed active handler. Every other effect can alter game semantics
# and therefore requires an explicit committed invocation when one is active.
_PRECOMMIT_EFFECT_TYPES = frozenset(
    {
        Choose,
        InvokeHandlerEffect,
        RecordInvocationDecisionEffect,
        RecordDeclinedInvocationEffect,
        RunCommittedInvocationEffect,
    }
)


class RuleInterpreter:
    """Interpret one game's typed effects on a single recursive driver."""

    def __init__(self, runtime: GameRuntime) -> None:
        if not isinstance(runtime, GameRuntime):
            msg = "RuleInterpreter needs a GameRuntime"
            raise TypeError(msg)
        self._runtime = runtime
        self._start_terminal = runtime.terminal

    def interpret(self, effect: Any) -> Immediate[Any] | Delegate[Any] | Stop[Any]:
        runtime = self._runtime
        with runtime._authority.trusted_guard():
            terminal = runtime.terminal
            if terminal is not None:
                if self._start_terminal is None:
                    return Stop(terminal)
                msg = "action settlement is closed after game termination"
                raise RuleViolation(msg)
            if getattr(effect, "_origin", None) is not runtime._effect_origin:
                msg = f"effect {type(effect).__name__} does not originate from this game"
                raise InvalidEffectOrigin(msg)
            if type(effect) not in _PRECOMMIT_EFFECT_TYPES:
                try:
                    runtime.require_committed_invocation(type(effect).__name__)
                except ValueError as error:
                    raise RuleViolation(str(error)) from error
            elif isinstance(effect, RunCommittedInvocationEffect):
                # Starting a nested committed handler is infrastructure work,
                # not a way for an offered/declined outer invocation to gain
                # formal-effect permission. Root card rules may still open
                # assistance invocations when no outer skill scope is active.
                try:
                    runtime.require_committed_invocation("starting a nested committed invocation")
                except ValueError as error:
                    raise RuleViolation(str(error)) from error
            return self._interpret_trusted(effect)

    def _interpret_trusted(self, effect: Any) -> Immediate[Any] | Delegate[Any] | Stop[Any]:
        runtime = self._runtime
        trusted = runtime._authority.trusted_guard
        untrusted = runtime._authority.untrusted_guard
        unwind = runtime._authority.unwind_guard

        if isinstance(effect, ActionRequest):
            return Delegate(self._action_program(effect), trusted, unwind)
        if isinstance(effect, UseCardEffect):
            return Delegate(self._card_use_program(effect), trusted, unwind)
        if isinstance(effect, Choose):
            return Immediate(runtime.resolve_choose(effect))
        if isinstance(effect, RandomInt):
            return Immediate(runtime.resolve_random(effect))
        if isinstance(effect, DispatchEffect):
            return Delegate(runtime._run_dispatch(effect), trusted, unwind)
        if isinstance(effect, ShuffleZoneEffect):
            return Delegate(runtime._run_shuffle_zone(effect), trusted, unwind)
        if isinstance(effect, MoveCardsEffect):
            return Delegate(runtime._run_move_cards(effect), trusted, unwind)
        if isinstance(effect, DispatchCardMoveEffect):
            return Delegate(runtime._run_dispatch_card_move(effect), trusted, unwind)
        if isinstance(effect, DrawCardsEffect):
            return Delegate(runtime._run_draw_cards(effect), trusted, unwind)
        if isinstance(effect, InvokeHandlerEffect):
            guard = trusted if effect.trusted_infrastructure else untrusted
            prepare = getattr(effect.handler, "__sgs_driver_frame__", None)
            if callable(prepare):
                program = prepare(
                    runtime,
                    effect.event,
                    effect.player,
                    effect.instance,
                )
            else:
                program = effect.handler(
                    runtime,
                    effect.event,
                    effect.player,
                    effect.instance,
                )
            return Delegate(cast("Coroutine[Any, Any, None]", program), guard, unwind)
        if isinstance(effect, RunCallbackEffect):
            program = effect.callback(*effect.args)
            if not isinstance(program, Coroutine):
                msg = "a rule callback must return a one-shot coroutine"
                raise TypeError(msg)
            return Delegate(program, untrusted, unwind)
        if isinstance(effect, ChangeHealthEffect):
            return Delegate(self._change_health_program(effect), trusted, unwind)
        if isinstance(effect, ChangeMaxHealthEffect):
            return Delegate(self._change_max_health_program(effect), trusted, unwind)
        if isinstance(effect, SetAliveEffect):
            runtime.set_alive(effect.player, effect.alive, reason=effect.reason)
            return Immediate(None)
        if isinstance(effect, SetRoleEffect):
            runtime.set_role(effect.player, effect.role, reason=effect.reason)
            return Immediate(None)
        if isinstance(effect, AssignGeneralEffect):
            try:
                runtime.assign_general(
                    effect.player,
                    general_id=effect.general_id,
                    name=effect.name,
                    faction=effect.faction,
                    gender=effect.gender,
                    max_health=effect.max_health,
                    skill_ids=effect.skill_ids,
                    reason=effect.reason,
                )
            except ValueError as error:
                raise RuleViolation(str(error)) from error
            return Immediate(None)
        if isinstance(effect, GrantSkillEffect):
            return Immediate(runtime.grant_skill(effect.player, effect.skill))
        if isinstance(effect, GrantTemporarySkillEffect):
            member = runtime.state.players.get(effect.player)
            if member is None or not member.alive:
                msg = f"living player {effect.player!r} is required for a temporary skill grant"
                raise RuleViolation(msg)
            instance = runtime.grant_skill(effect.player, effect.skill)
            try:
                rule_effect_ledger(runtime).apply(
                    source=effect.source,
                    source_owner=self._effect_owner(effect.source),
                    subject=effect.player,
                    modifier=ExpireSkillGrant(instance=instance, skill=effect.skill),
                    until=effect.until,
                )
            except Exception:
                runtime.revoke_skill(
                    effect.player,
                    instance,
                    reason="rollback temporary skill expiry setup",
                )
                raise
            return Immediate(instance)
        if isinstance(effect, RevokeSkillEffect):
            return Delegate(
                runtime._run_revoke_skills(
                    ((effect.player, effect.instance),), reason=effect.reason
                ),
                trusted,
                unwind,
            )
        # A retained write cannot borrow another invocation's authority, even
        # when the same grant re-enters a nested or later window.
        if (
            isinstance(effect, (SetCounterEffect, AddCounterEffect, SetMarkEffect, AddMarkEffect))
            and effect.invocation != runtime.current_invocation_id
        ):
            raise RuleViolation("counter or mark write belongs to another invocation")
        if isinstance(effect, (SetCounterEffect, AddCounterEffect)):
            current = runtime.current_invocation
            if current is not None:
                if (effect.player, effect.instance) != (current.owner, current.instance):
                    raise RuleViolation("counter owner must match the active skill grant")
                grant = runtime.state.grant_of(effect.player, effect.instance)
                if grant is None or grant.skill != current.skill:
                    raise RuleViolation(
                        f"{current.skill} counter {effect.name!r} lost grant {effect.instance}"
                    )
                if (effect.player, effect.instance, effect.name) in runtime.state.usage_scopes:
                    raise RuleViolation(f"framework usage counter {effect.name!r} is read-only")
        if isinstance(effect, SetCounterEffect):
            return Immediate(
                runtime.set_counter(effect.player, effect.instance, effect.name, effect.value)
            )
        if isinstance(effect, AddCounterEffect):
            return Immediate(
                runtime.add_counter(effect.player, effect.instance, effect.name, effect.delta)
            )
        if isinstance(effect, SetMarkEffect):
            try:
                return Immediate(
                    runtime.set_mark(
                        effect.player,
                        effect.namespace,
                        effect.name,
                        effect.value,
                        source=effect.source,
                    )
                )
            except ValueError as error:
                raise RuleViolation(str(error)) from error
        if isinstance(effect, AddMarkEffect):
            try:
                return Immediate(
                    runtime.add_mark(
                        effect.player,
                        effect.namespace,
                        effect.name,
                        effect.delta,
                        source=effect.source,
                    )
                )
            except ValueError as error:
                raise RuleViolation(str(error)) from error
        if isinstance(effect, LeaveFieldEffect):
            return Delegate(runtime._run_leave_field(effect), trusted, unwind)
        if isinstance(effect, SetPhaseContextEffect):
            runtime.set_phase_context(
                effect.turn_number,
                effect.player,
                effect.phase,
                turn_scope_active=effect.turn_scope_active,
            )
            return Immediate(None)
        if isinstance(effect, SetTurnScopeEffect):
            runtime.set_turn_scope(effect.active)
            return Immediate(None)
        if isinstance(effect, InsertExtraTurnEffect):
            try:
                runtime.insert_extra_turn(effect.player, new_round=effect.new_round)
            except ValueError as error:
                raise RuleViolation(str(error)) from error
            return Immediate(None)
        if isinstance(effect, RecordInvocationDecisionEffect):
            runtime.record_invocation_decision(
                effect.invocation_id,
                skill=effect.skill,
                owner=effect.owner,
                instance=effect.instance,
                status=effect.status,
                counter=effect.counter,
                counter_scope=effect.counter_scope,
            )
            return Immediate(None)
        if isinstance(effect, RecordDeclinedInvocationEffect):
            return Immediate(
                runtime.record_declined_invocation(
                    skill=effect.skill,
                    owner=effect.owner,
                    instance=effect.instance,
                )
            )
        if isinstance(effect, RunCommittedInvocationEffect):
            return Delegate(self._committed_invocation_program(effect), trusted, unwind)
        if isinstance(effect, ApplyRuleEffect):
            if effect.subject not in runtime.state.players:
                raise RuleViolation(f"unknown rule-effect subject {effect.subject!r}")
            try:
                return Immediate(
                    rule_effect_ledger(runtime).apply(
                        source=effect.source,
                        source_owner=self._effect_owner(effect.source),
                        subject=effect.subject,
                        modifier=effect.modifier,
                        correlation_use=effect.correlation_use,
                        correlation_effect=effect.correlation_effect,
                        until=effect.until,
                    )
                )
            except ValueError as error:
                raise RuleViolation(str(error)) from error
        if isinstance(effect, (RevokeRuleEffect, SignalRuleEventEffect)):
            try:
                if isinstance(effect, RevokeRuleEffect):
                    rule_effect_ledger(runtime).revoke(effect.effect)
                    revoked = (effect.effect,)
                    result = None
                else:
                    revoked = rule_effect_ledger(runtime).signal(effect.event)
                    result = revoked
            except ValueError as error:
                raise RuleViolation(str(error)) from error
            expired = tuple(
                (item.subject, item.modifier.instance)
                for item in revoked
                if isinstance(item.modifier, ExpireSkillGrant)
                and (grant := runtime.state.grant_of(item.subject, item.modifier.instance))
                is not None
                and grant.skill == item.modifier.skill
            )
            if expired:
                return Delegate(self._expire_grants(expired, result), trusted, unwind)
            return Immediate(result)
        if isinstance(effect, TerminateGameEffect):
            runtime.terminate(effect.outcome)
        msg = f"rule interpreter does not accept {type(effect).__name__}"
        raise UnhandledEffectError(msg)

    def _effect_owner(self, label: str) -> PlayerId | None:
        # Equipment and nested system effects can execute inside a skill.
        # Bind the author only for this exact grant and invocation.
        scope = self._runtime.current_invocation
        if scope is None or scope.instance is None:
            return None
        expected = f"skill:{scope.skill}#instance:{scope.instance}@invocation:{scope.id}"
        return scope.owner if label == expected else None

    async def _expire_grants(
        self, grants: tuple[tuple[PlayerId, int], ...], result: tuple[RuleEffect, ...] | None
    ) -> tuple[RuleEffect, ...] | None:
        # One milestone can remove several grants. Make the whole loss visible
        # before opening the first nested card-move opportunity.
        await self._runtime._run_revoke_skills(grants, reason="temporary skill grant expired")
        return result

    async def _committed_invocation_program(self, effect: RunCommittedInvocationEffect) -> None:
        runtime = self._runtime
        async with runtime.committed_invocation(
            skill=effect.skill,
            owner=effect.owner,
            instance=effect.instance,
            counter=effect.counter,
            counter_scope=effect.counter_scope,
        ) as scope:
            await RunCallbackEffect(
                callback=effect.run_handler,
                args=(scope,),
                _origin=runtime._effect_origin,
            )

    async def _card_use_program(
        self, effect: UseCardEffect
    ) -> CardUseExecution[Any] | GeneratedCardUseExecution[Any]:
        runtime = self._runtime
        request = effect.request
        if not isinstance(request, UseCardRequest):
            msg = "UseCardEffect needs a UseCardRequest"
            raise RuleViolation(msg)
        if effect.invocation_id is None:
            assisted_provider_commit = (
                request.committed is not None and request.committed.logical.provided_by is not None
            )
            if not assisted_provider_commit and (
                request.source_skill is not None
                or request.source_instance is not None
                or request.source_equipment is not None
                or request.generated_by is not None
            ):
                msg = "virtual card-use attribution requires an active skill invocation"
                raise RuleViolation(msg)
        else:
            scope = runtime.current_invocation
            if scope is None or scope.id != effect.invocation_id:
                msg = "card-use request invocation is no longer active"
                raise RuleViolation(msg)
            if request.generated_by is None and request.user != scope.owner:
                msg = "a skill invocation may only request a card use for its owner"
                raise RuleViolation(msg)
            if request.source_equipment is not None:
                msg = "equipment-sourced card use cannot be attributed to a skill invocation"
                raise RuleViolation(msg)
            if request.generated_by is not None:
                if request.generated_by != str(scope.skill):
                    msg = "generated card-use attribution does not match the active invocation"
                    raise RuleViolation(msg)
            elif request.source_skill is not None or request.source_instance is not None:
                if (request.source_skill, request.source_instance) != (
                    scope.skill,
                    scope.instance,
                ):
                    msg = "converted card-use attribution does not match the active invocation"
                    raise RuleViolation(msg)
                if scope.instance is None:
                    msg = "converted card-use invocation has no skill grant instance"
                    raise RuleViolation(msg)
                grant = runtime.state.grant_of(scope.owner, scope.instance)
                if grant is None or grant.skill != scope.skill:
                    msg = "converted card-use source skill grant is no longer active"
                    raise RuleViolation(msg)
        profiles = current_profiles(runtime)
        resolver = None if profiles is None else profiles.card_use_resolver
        if resolver is None:
            msg = "the installed RuleSession has no card-use resolver"
            raise RuleViolation(msg)
        invocation = None
        if effect.invocation_id is not None:
            scope = runtime.current_invocation
            if scope is None or scope.id != effect.invocation_id or scope.instance is None:
                msg = "card-use request invocation is no longer active"
                raise RuleViolation(msg)
            invocation = CardUseInvocation(scope.skill, scope.instance, scope.id)
        result = await resolver(RuleContext(runtime), request, invocation=invocation)
        if not isinstance(result, (CardUseExecution, GeneratedCardUseExecution)):
            msg = "the installed card-use resolver returned an invalid result"
            raise RuleViolation(msg)
        return result

    def _action_program(self, request: ActionRequest[Any]) -> Coroutine[Any, Any, Any]:
        context = request.context
        engine = getattr(context, "_engine", None)
        if engine is not self._runtime:
            msg = "action context belongs to a different game runtime"
            raise RuleViolation(msg)
        context._ensure_open()
        action = request.action
        if isinstance(action, BoundAction):
            action = action.action
        if type(action) not in _TRUSTED_ACTION_TYPES:
            msg = (
                f"action {type(action).__name__} is not a registered trusted domain action; "
                "compose public domain effects in an async helper instead"
            )
            raise RuleViolation(msg)
        return self._execute_action(action, context)

    async def _change_health_program(self, effect: ChangeHealthEffect) -> int:
        runtime = self._runtime
        target = runtime.state.players.get(effect.player)
        if target is None:
            msg = f"unknown health-change player {effect.player!r}"
            raise RuleViolation(msg)
        health_before = target.health
        max_before = target.max_health
        value = runtime.change_health(effect.player, effect.delta, reason=effect.reason)
        target = runtime.state.players[effect.player]
        if target.health != health_before or target.max_health != max_before:
            await self._dispatch_health_change(
                effect.player,
                health_before=health_before,
                max_before=max_before,
                cause="health_change",
                source=effect.source,
                reason=effect.reason,
            )
        return value

    async def _change_max_health_program(self, effect: ChangeMaxHealthEffect) -> int:
        runtime = self._runtime
        target = runtime.state.players.get(effect.player)
        if target is None:
            msg = f"unknown maximum-health-change player {effect.player!r}"
            raise RuleViolation(msg)
        health_before = target.health
        max_before = target.max_health
        value = runtime.change_max_health(effect.player, effect.delta, reason=effect.reason)
        target = runtime.state.players[effect.player]
        if target.health != health_before or target.max_health != max_before:
            await self._dispatch_health_change(
                effect.player,
                health_before=health_before,
                max_before=max_before,
                cause="max_health_change",
                source=effect.source,
                reason=effect.reason,
            )
        return value

    async def _dispatch_health_change(
        self,
        target: PlayerId,
        *,
        health_before: int,
        max_before: int,
        cause: str,
        source: HealthOrigin,
        reason: str,
    ) -> None:
        runtime = self._runtime
        player = runtime.state.players[target]
        await runtime.dispatch(
            HEALTH_CHANGED_EVENT,
            actor=target,
            targets=(target,),
            source_skill=source.skill,
            summary=reason,
            payload={
                **source.payload(),
                "target": int(target),
                "health_before": health_before,
                "health_after": player.health,
                "health_delta": player.health - health_before,
                "max_health_before": max_before,
                "max_health_after": player.max_health,
                "max_health_delta": player.max_health - max_before,
                "cause": cause,
                "reason": reason,
                "alive": player.alive,
            },
        )

    async def _execute_action(self, action: Any, context: Any) -> Any:
        result = await action._execute(context)
        if isinstance(action, (CommitCard, CommitAssistedCard)) and isinstance(
            result, CommittedCard
        ):
            operator = action.player if isinstance(action, CommitCard) else action.provider
            token = context._card_uses_ledger().issue_commit_authorization(
                result,
                operator=operator,
                action=action,
                runtime_token=context._engine._effect_origin,
            )
            return replace(result, _authorization_token=token)
        return result


def run_rule_program[R](
    runtime: GameRuntime,
    program: Coroutine[Any, Any, R],
    *,
    max_steps: int | None = None,
) -> Completed[R] | Terminated[Any]:
    """Start one new rule program on a runtime that is still open."""

    if runtime.domain_session is None:
        program.close()
        msg = "a rule program needs an explicitly installed RuleSession"
        raise RuntimeError(msg)
    already_closed = runtime.terminal is not None
    outcome = run_outcome(
        program,
        RuleInterpreter(runtime),
        max_steps=max_steps,
        resume_guard=runtime._authority.untrusted_guard,
        unwind_guard=runtime._authority.unwind_guard,
        terminal_probe=runtime.terminal_probe,
    )
    if already_closed and isinstance(outcome, Completed):
        msg = "action settlement is closed after game termination"
        raise RuleViolation(msg)
    return outcome


__all__ = ["RuleInterpreter", "run_rule_program"]
