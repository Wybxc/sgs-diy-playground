"""Automatic production turn/phase loop driven by scheduler and action space.

``run_game`` consumes the runtime scheduler's queued phases, dispatches public
``phase.skipped`` events for skipped jobs consumed by the scheduler, enters
each returned phase through ``set_phase_context``, dispatches public
``phase.start`` / ``phase.end`` events, resolves the production phases with
``TurnPhaseRules`` (including delayed-trick judgments and scheduled phase
skips), and repeatedly offers the current player's legal play-action space
until ``EndPlay`` or terminal state. It is an executable integration driver
for the production slice (not an admission claim and not a complete official
turn/timing contract). When the table carries a validated complete identity
roster, a recorded terminal identity victory stops the loop immediately with
``identity_victory`` (including during a play action or phase resolution);
full card action coverage is not implied.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from sgs.contracts.choice import Options
from sgs.contracts.ids import PlayerId
from sgs.engine.runtime import GameRuntime
from sgs.rules.domain import RuleEffectEvent, RuleViolation
from sgs.rules.domain.context_profiles import wrap_runtime_context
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

PRODUCTION_PHASES = (DRAW_PHASE, PLAY_PHASE, DISCARD_PHASE)
PHASE_START_EVENT = "phase.start"
PHASE_END_EVENT = "phase.end"
PHASE_SKIPPED_EVENT = "phase.skipped"
PLAY_ACTION_REASON = "standard_military.play_action"


def _is_positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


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

    def alive_players() -> tuple[PlayerId, ...]:
        return tuple(player for player, member in state.players.items() if member.alive)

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
        if job.turn_id != last_turn:
            last_turn = job.turn_id
            turns_started += 1
            progress.turns_started = turns_started
        await runtime.set_phase_context_effect(job.turn_id, job.player, job.phase)
        phases_played += 1
        progress.phases_played = phases_played
        if state.players[job.player].alive and state.players[job.player].health > 0:
            payload = {
                "player": int(job.player),
                "phase": job.phase,
                "turn": job.turn_id,
                "phase_id": job.phase_id,
                "round": job.round_number,
            }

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
            if not (state.players[job.player].alive and state.players[job.player].health > 0):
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
                        action, (UseCardRequest, RecastRequest, UseActive)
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
            if not (state.players[job.player].alive and state.players[job.player].health > 0):
                continue
            await runtime.dispatch(
                PHASE_END_EVENT,
                actor=job.player,
                targets=(job.player,),
                summary=f"{state.players[job.player].name} finishes {job.phase} phase",
                payload=dict(payload),
            )
            await wrap_runtime_context(runtime).signal_rule_event(
                RuleEffectEvent(PHASE_END_EVENT, subject=job.player)
            )


__all__ = [
    "PHASE_END_EVENT",
    "PHASE_SKIPPED_EVENT",
    "PHASE_START_EVENT",
    "PLAY_ACTION_REASON",
    "PRODUCTION_PHASES",
    "GameLoopResult",
    "run_game",
]
