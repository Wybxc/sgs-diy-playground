"""Automatic production turn/phase loop driven by scheduler and action space.

``run_game`` consumes the runtime scheduler's queued phases, dispatches public
``phase.skipped`` events for skipped jobs consumed by the scheduler, enters
each returned phase through ``set_phase_context``, dispatches public
``phase.start`` / ``phase.end`` events, resolves the production phases with
``TurnPhaseRules`` (including delayed-trick judgments and scheduled phase
skips), and repeatedly offers the current player's legal play-action space
until ``EndPlay`` or terminal state. Identity-mode turns also expose the
numbered ``turn.after_start`` and ``turn.before_end`` slots and the draw-phase
start-2/body subwindows when an active grant declares them; a turn has one
final public ``turn.end`` boundary after its last live phase or after a
nonterminal departed current player's unfinished event returns. It is an
executable integration driver for the production slice (not an admission claim
and not a complete official turn/timing contract). When the table carries a validated
complete identity roster, a recorded terminal identity victory stops the loop
immediately with ``identity_victory`` (including during a play action or phase
resolution); full card action coverage is not implied.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from sgs.contracts.choice import Options
from sgs.contracts.ids import PlayerId
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import ScheduledPhase
from sgs.rules.domain import RuleEffectEvent, RuleViolation
from sgs.rules.domain.actions import TurnOver
from sgs.rules.domain.context_profiles import wrap_runtime_context
from sgs.rules.domain.patterns import (
    DRAW_PHASE_BODY_EVENT,
    DRAW_PHASE_START_SECOND_EVENT,
    TURN_AFTER_START_EVENT,
    TURN_AFTER_START_SLOTS,
    TURN_BEFORE_END_EVENT,
    TURN_BEFORE_END_SLOTS,
)
from sgs.rules.identity import Victory
from sgs.rules.outcome import GameDraw

from .actions import (
    EndPlay,
    UseActive,
    action_choice_options,
    execute_play_action,
    generate_play_actions,
)
from .identity import identity_victory
from .phases import (
    DISCARD_PHASE,
    DRAW_PHASE,
    END_PHASE,
    JUDGE_PHASE,
    PLAY_PHASE,
    PREPARE_PHASE,
    TURN_PHASES,
    PhaseRuleViolation,
    TurnPhaseRules,
)
from .session_state import standard_military_state
from .usage import RecastRequest, UseCardRequest
from .warehouse import StoreCard

PRODUCTION_PHASES = (DRAW_PHASE, PLAY_PHASE, DISCARD_PHASE)
PHASE_START_EVENT = "phase.start"
PHASE_BEFORE_START_EVENT = "phase.before_start"
PHASE_END_EVENT = "phase.end"
PHASE_SKIPPED_EVENT = "phase.skipped"
TURN_END_EVENT = "turn.end"
PLAY_ACTION_REASON = "standard_military.play_action"


def _is_positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


def _has_observable_trigger(runtime: GameRuntime, timing: str) -> bool:
    checker = getattr(runtime.triggers, "has_granted_trigger", None)
    return callable(checker) and bool(checker(timing, runtime.state))


async def _dispatch_observed_window(
    runtime: GameRuntime,
    timing: str,
    *,
    actor: PlayerId,
    targets: tuple[PlayerId, ...],
    summary: str,
    payload: Mapping[str, object],
) -> None:
    if not _has_observable_trigger(runtime, timing):
        return
    await runtime.dispatch(
        timing,
        actor=actor,
        targets=targets,
        summary=summary,
        payload=dict(payload),
    )


@dataclass(frozen=True, slots=True)
class GameLoopResult:
    """Typed observation of one stopped automatic production loop."""

    stop_reason: Literal[
        "last_alive",
        "scheduler_exhausted",
        "max_phases",
        "max_actions",
        "identity_victory",
        "draw",
    ]
    phases_played: int
    turns_started: int
    actions_taken: int
    alive: tuple[PlayerId, ...]
    victory: Victory | None = None
    draw: GameDraw | None = None


async def run_game(
    runtime: GameRuntime,
    *,
    max_phases: int = 200,
    max_actions: int = 500,
) -> GameLoopResult:
    """Advance the production scheduler until one player remains or a cap stops."""

    if not isinstance(runtime, GameRuntime):
        msg = "run_game needs a GameRuntime"
        raise TypeError(msg)
    if not _is_positive_int(max_phases):
        msg = "max_phases must be a positive integer"
        raise ValueError(msg)
    if not _is_positive_int(max_actions):
        msg = "max_actions must be a positive integer"
        raise ValueError(msg)
    scheduler = runtime.scheduler
    if any(phase not in TURN_PHASES for phase in scheduler.phases):
        msg = "run_game supports only the configured prepare/judge/draw/play/discard/end phases"
        raise PhaseRuleViolation(msg)
    rules = TurnPhaseRules(runtime)
    state = runtime.state
    progress = standard_military_state(runtime).loop_progress
    progress.phases_played = 0
    progress.turns_started = 0
    progress.actions_taken = 0
    phases_played = 0
    turns_started = 0
    actions_taken = 0
    last_turn: int | None = None
    started_turns: set[int] = set()
    ended_turns: set[int] = set()

    def alive_players() -> tuple[PlayerId, ...]:
        return tuple(player for player, member in state.players.items() if member.alive)

    async def finish_turn(
        *,
        turn_id: int,
        player: PlayerId,
        round_number: int,
        phase: str,
        early: bool,
    ) -> None:
        if turn_id in ended_turns:
            return
        ended_turns.add(turn_id)
        player_name = state.players[player].name if player in state.players else str(player)
        boundary_payload: dict[str, object] = {
            "player": int(player),
            "turn": turn_id,
            "round": round_number,
            "phase": phase,
            "ended_early": early,
        }
        for slot in TURN_BEFORE_END_SLOTS:
            if slot == TURN_BEFORE_END_SLOTS[-1]:
                if state.turn_scope_active:
                    await runtime.set_turn_scope_effect(False)
                await wrap_runtime_context(runtime).signal_rule_event(
                    RuleEffectEvent(TURN_BEFORE_END_EVENT, subject=player)
                )
                if identity_victory(runtime) is not None:
                    return
            if _has_observable_trigger(runtime, TURN_BEFORE_END_EVENT):
                await runtime.dispatch(
                    TURN_BEFORE_END_EVENT,
                    actor=player,
                    targets=(player,),
                    summary=f"{player_name} reaches turn-end-before {slot}",
                    payload={**boundary_payload, "slot": slot},
                )
                if identity_victory(runtime) is not None:
                    return
        await runtime.dispatch(
            TURN_END_EVENT,
            actor=player,
            targets=(player,),
            summary=f"{player_name} finishes turn {turn_id}",
            payload=boundary_payload,
        )
        await wrap_runtime_context(runtime).signal_rule_event(
            RuleEffectEvent(TURN_END_EVENT, subject=player)
        )

    async def restore_and_terminate(job: ScheduledPhase) -> None:
        # Identity A.6, slot 5. The change itself can have nested consequences.
        # Termination suppresses all later timing windows, including turn.end.
        context = wrap_runtime_context(runtime)
        await TurnOver(job.player, terminating_turn=job.turn_id).execute(context)
        scheduler.terminate_current_turn(job)
        ended_turns.add(job.turn_id)
        # Duration boundaries still retire modifiers and temporary grants.
        # Signalling an expiry condition never dispatches a trigger window.
        for boundary in (TURN_BEFORE_END_EVENT, TURN_END_EVENT):
            if identity_victory(runtime) is not None:
                return
            await context.signal_rule_event(RuleEffectEvent(boundary, subject=job.player))

    async def close_phase(player: PlayerId) -> None:
        # Expiry is a scope boundary. Departure finishes the pending window
        # without opening an otherwise omitted phase.end trigger window.
        await wrap_runtime_context(runtime).signal_rule_event(
            RuleEffectEvent(PHASE_END_EVENT, subject=player)
        )

    async def finish_if_departed(job: ScheduledPhase, *, in_phase: bool = False) -> bool:
        member = state.players.get(job.player)
        if member is not None and member.alive and member.health > 0:
            return False
        if in_phase:
            await close_phase(job.player)
        await finish_turn(
            turn_id=job.turn_id,
            player=job.player,
            round_number=job.round_number,
            phase=job.phase,
            early=True,
        )
        return True

    while True:
        alive = alive_players()
        victory = identity_victory(runtime)
        if victory is not None:
            return GameLoopResult(
                "identity_victory",
                phases_played,
                turns_started,
                actions_taken,
                alive,
                victory,
            )
        if len(alive) <= 1:
            return GameLoopResult("last_alive", phases_played, turns_started, actions_taken, alive)
        if phases_played >= max_phases:
            return GameLoopResult("max_phases", phases_played, turns_started, actions_taken, alive)
        skipped_before = len(scheduler.skipped)
        job = scheduler.next_phase()
        skipped_batch = scheduler.skipped[skipped_before:]
        for skipped in scheduler.skipped[skipped_before:]:
            member = state.players.get(skipped.player)
            if member is None or not member.alive or member.health <= 0:
                # A departed character no longer participates in settlement;
                # suppress the queued skip notice instead of publishing it.
                continue
            player_name = (
                state.players[skipped.player].name
                if skipped.player in state.players
                else str(skipped.player)
            )
            await runtime.dispatch(
                PHASE_SKIPPED_EVENT,
                actor=skipped.player,
                targets=(skipped.player,),
                summary=f"{player_name} skips {skipped.phase} phase",
                payload={
                    "player": int(skipped.player),
                    "phase": skipped.phase,
                    "phase_id": skipped.phase_id,
                    "reason": skipped.reason,
                    "turn": skipped.turn_id,
                    "round": skipped.round_number,
                },
            )
            victory = identity_victory(runtime)
            if victory is not None:
                return GameLoopResult(
                    "identity_victory",
                    phases_played,
                    turns_started,
                    actions_taken,
                    alive_players(),
                    victory,
                )
            member = state.players.get(skipped.player)
            if (
                member is None or not member.alive or member.health <= 0
            ) and skipped.turn_id in started_turns:
                await finish_turn(
                    turn_id=skipped.turn_id,
                    player=skipped.player,
                    round_number=skipped.round_number,
                    phase=skipped.phase,
                    early=True,
                )
        for skipped in skipped_batch:
            member = state.players.get(skipped.player)
            if skipped.turn_id not in started_turns or skipped.turn_id in ended_turns:
                continue
            if member is None or not member.alive or member.health <= 0:
                await finish_turn(
                    turn_id=skipped.turn_id,
                    player=skipped.player,
                    round_number=skipped.round_number,
                    phase=skipped.phase,
                    early=True,
                )
            elif (job is None or job.turn_id != skipped.turn_id) and not (
                scheduler.has_pending_phase_for_turn(skipped.turn_id)
            ):
                await finish_turn(
                    turn_id=skipped.turn_id,
                    player=skipped.player,
                    round_number=skipped.round_number,
                    phase=skipped.phase,
                    early=False,
                )
        if job is None:
            return GameLoopResult(
                "scheduler_exhausted",
                phases_played,
                turns_started,
                actions_taken,
                alive_players(),
            )
        if not (state.players[job.player].alive and state.players[job.player].health > 0):
            # Queued phases of a departed character are not played and must not
            # consume the development loop's phase budget.
            continue
        new_turn = job.turn_id != last_turn
        if new_turn:
            last_turn = job.turn_id
            turns_started += 1
            progress.turns_started = turns_started
        started_turns.add(job.turn_id)
        await runtime.set_phase_context_effect(
            job.turn_id, job.player, job.phase, turn_scope_active=not new_turn
        )
        payload = {
            "player": int(job.player),
            "phase": job.phase,
            "turn": job.turn_id,
            "phase_id": job.phase_id,
            "round": job.round_number,
        }
        if new_turn:
            turn_aborted = False
            turn_context = wrap_runtime_context(runtime)
            for slot in TURN_AFTER_START_SLOTS:
                if slot == 6:
                    await runtime.set_turn_scope_effect(True)
                if not _has_observable_trigger(runtime, TURN_AFTER_START_EVENT):
                    if slot > 5 or not turn_context.is_turned_over(job.player):
                        break
                    if slot < 5:
                        continue
                await runtime.dispatch(
                    TURN_AFTER_START_EVENT,
                    actor=job.player,
                    targets=(job.player,),
                    summary=f"{state.players[job.player].name} reaches turn-start-after {slot}",
                    payload={
                        "player": int(job.player),
                        "turn": job.turn_id,
                        "round": job.round_number,
                        "slot": slot,
                    },
                )
                victory = identity_victory(runtime)
                if victory is not None:
                    return GameLoopResult(
                        "identity_victory",
                        phases_played,
                        turns_started,
                        actions_taken,
                        alive_players(),
                        victory,
                    )
                if await finish_if_departed(job):
                    turn_aborted = True
                    break
                if slot == 5 and turn_context.is_turned_over(job.player):
                    await restore_and_terminate(job)
                    turn_aborted = True
                    break
            if turn_aborted:
                continue
            if not state.turn_scope_active:
                # No listener needed the remaining start slots. The duration
                # boundary still precedes all phase opportunities.
                await runtime.set_turn_scope_effect(True)
        scheduler.begin_before_start(job)
        try:
            await runtime.dispatch(
                PHASE_BEFORE_START_EVENT,
                actor=job.player,
                targets=(job.player,),
                summary=f"{state.players[job.player].name} is about to enter {job.phase} phase",
                payload=dict(payload),
            )
        finally:
            scheduler.end_before_start()
        victory = identity_victory(runtime)
        if victory is not None:
            return GameLoopResult(
                "identity_victory",
                phases_played,
                turns_started,
                actions_taken,
                alive_players(),
                victory,
            )
        if await finish_if_departed(job):
            continue
        if scheduler.current is None:
            skipped = scheduler.skipped[-1] if scheduler.skipped else None
            if skipped is None or skipped.phase_id != job.phase_id:
                msg = "before-start skip did not record the current phase"
                raise RuntimeError(msg)
            await runtime.dispatch(
                PHASE_SKIPPED_EVENT,
                actor=skipped.player,
                targets=(skipped.player,),
                summary=f"{state.players[skipped.player].name} skips {skipped.phase} phase",
                payload={
                    "player": int(skipped.player),
                    "phase": skipped.phase,
                    "phase_id": skipped.phase_id,
                    "reason": skipped.reason,
                    "turn": skipped.turn_id,
                    "round": skipped.round_number,
                },
            )
            victory = identity_victory(runtime)
            if victory is not None:
                return GameLoopResult(
                    "identity_victory",
                    phases_played,
                    turns_started,
                    actions_taken,
                    alive_players(),
                    victory,
                )
            if await finish_if_departed(job):
                continue
            if not scheduler.has_pending_phase_for_turn(job.turn_id):
                await finish_turn(
                    turn_id=job.turn_id,
                    player=job.player,
                    round_number=job.round_number,
                    phase=job.phase,
                    early=False,
                )
            continue
        phases_played += 1
        progress.phases_played = phases_played
        if state.players[job.player].alive and state.players[job.player].health > 0:
            await runtime.dispatch(
                PHASE_START_EVENT,
                actor=job.player,
                targets=(job.player,),
                summary=f"{state.players[job.player].name} enters {job.phase} phase",
                payload=dict(payload),
            )
            victory = identity_victory(runtime)
            if victory is not None:
                return GameLoopResult(
                    "identity_victory",
                    phases_played,
                    turns_started,
                    actions_taken,
                    alive_players(),
                    victory,
                )
            if await finish_if_departed(job, in_phase=True):
                continue
            if job.phase == DRAW_PHASE:
                await _dispatch_observed_window(
                    runtime,
                    DRAW_PHASE_START_SECOND_EVENT,
                    actor=job.player,
                    targets=(job.player,),
                    summary=f"{state.players[job.player].name} enters draw-phase start 2",
                    payload=payload,
                )
                victory = identity_victory(runtime)
                if victory is not None:
                    return GameLoopResult(
                        "identity_victory",
                        phases_played,
                        turns_started,
                        actions_taken,
                        alive_players(),
                        victory,
                    )
                if await finish_if_departed(job, in_phase=True):
                    continue
                await _dispatch_observed_window(
                    runtime,
                    DRAW_PHASE_BODY_EVENT,
                    actor=job.player,
                    targets=(job.player,),
                    summary=f"{state.players[job.player].name} enters draw-phase body",
                    payload=payload,
                )
                victory = identity_victory(runtime)
                if victory is not None:
                    return GameLoopResult(
                        "identity_victory",
                        phases_played,
                        turns_started,
                        actions_taken,
                        alive_players(),
                        victory,
                    )
                if await finish_if_departed(job, in_phase=True):
                    continue
            if job.phase == PREPARE_PHASE:
                await rules.resolve_prepare_phase(job.player)
            elif job.phase == JUDGE_PHASE:
                await rules.resolve_judge_phase(job.player)
            elif job.phase == DRAW_PHASE:
                await rules.resolve_draw_phase(job.player)
            elif job.phase == PLAY_PHASE:
                while state.players[job.player].alive and state.players[job.player].health > 0:
                    alive = alive_players()
                    if len(alive) <= 1:
                        return GameLoopResult(
                            "last_alive",
                            phases_played,
                            turns_started,
                            actions_taken,
                            alive,
                        )
                    if actions_taken >= max_actions:
                        return GameLoopResult(
                            "max_actions",
                            phases_played,
                            turns_started,
                            actions_taken,
                            alive,
                        )
                    space = generate_play_actions(rules, job.player)
                    action = await runtime.choose(
                        job.player,
                        Options(
                            "请选择出牌阶段行动",
                            action_choice_options(rules, space),
                        ),
                        reason=PLAY_ACTION_REASON,
                    )
                    if isinstance(action, EndPlay):
                        break
                    if not isinstance(
                        action, (UseCardRequest, RecastRequest, UseActive, StoreCard)
                    ) or not space.contains(action):
                        msg = "selected play action is not in the offered action space"
                        raise RuleViolation(msg)
                    # Count the chosen action before settlement starts: terminal
                    # absorption closes this frame while the action has already
                    # happened and its trace facts remain in the game.
                    actions_taken += 1
                    progress.actions_taken = actions_taken
                    await execute_play_action(rules, job.player, action)
                    victory = identity_victory(runtime)
                    if victory is not None:
                        return GameLoopResult(
                            "identity_victory",
                            phases_played,
                            turns_started,
                            actions_taken,
                            alive_players(),
                            victory,
                        )
            elif job.phase == DISCARD_PHASE:
                await rules.resolve_discard_phase(job.player)
            elif job.phase == END_PHASE:
                await rules.resolve_end_phase(job.player)
            victory = identity_victory(runtime)
            if victory is not None:
                return GameLoopResult(
                    "identity_victory",
                    phases_played,
                    turns_started,
                    actions_taken,
                    alive_players(),
                    victory,
                )
            if await finish_if_departed(job, in_phase=True):
                continue
            await runtime.dispatch(
                PHASE_END_EVENT,
                actor=job.player,
                targets=(job.player,),
                summary=f"{state.players[job.player].name} finishes {job.phase} phase",
                payload=dict(payload),
            )
            await close_phase(job.player)
            if await finish_if_departed(job):
                continue
            if not scheduler.has_pending_phase_for_turn(job.turn_id):
                await finish_turn(
                    turn_id=job.turn_id,
                    player=job.player,
                    round_number=job.round_number,
                    phase=job.phase,
                    early=False,
                )


__all__ = [
    "PHASE_BEFORE_START_EVENT",
    "PHASE_END_EVENT",
    "PHASE_SKIPPED_EVENT",
    "PHASE_START_EVENT",
    "PLAY_ACTION_REASON",
    "PRODUCTION_PHASES",
    "TURN_END_EVENT",
    "GameLoopResult",
    "run_game",
]
