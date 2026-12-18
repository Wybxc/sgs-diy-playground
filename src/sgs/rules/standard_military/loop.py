"""Automatic production turn/phase loop driven by scheduler and action space.

``run_game`` consumes the runtime scheduler's queued phases, enters each phase
through ``set_phase_context``, resolves production draw/discard phases with
``TurnPhaseRules``, and repeatedly offers the current player's legal
play-action space until ``EndPlay`` or terminal state. It is an executable
integration driver for the narrow production slice (not an admission claim and
not a complete official turn/timing contract): no prepare/end phases, phase
events, identity victory rules or full card action coverage are implied.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from sgs.contracts.choice import Options
from sgs.contracts.ids import PlayerId
from sgs.engine.runtime import GameRuntime
from sgs.rules.domain import RuleViolation

from .actions import (
    EndPlay,
    UseActive,
    action_choice_options,
    execute_play_action,
    generate_play_actions,
)
from .phases import DISCARD_PHASE, DRAW_PHASE, PhaseRuleViolation, TurnPhaseRules
from .usage import RecastRequest, UseCardRequest

PRODUCTION_PHASES = (DRAW_PHASE, "play", DISCARD_PHASE)
PLAY_ACTION_REASON = "standard_military.play_action"


def _is_positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


@dataclass(frozen=True, slots=True)
class GameLoopResult:
    """Typed observation of one stopped automatic production loop."""

    stop_reason: Literal["last_alive", "scheduler_exhausted", "max_phases", "max_actions"]
    phases_played: int
    turns_started: int
    actions_taken: int
    alive: tuple[PlayerId, ...]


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
    if any(phase not in PRODUCTION_PHASES for phase in scheduler.phases):
        msg = "run_game supports only draw/play/discard scheduler phases in this production slice"
        raise PhaseRuleViolation(msg)
    rules = TurnPhaseRules(runtime)
    state = runtime.state
    phases_played = 0
    turns_started = 0
    actions_taken = 0
    last_turn: int | None = None

    def alive_players() -> tuple[PlayerId, ...]:
        return tuple(player for player, member in state.players.items() if member.alive)

    while True:
        alive = alive_players()
        if len(alive) <= 1:
            return GameLoopResult("last_alive", phases_played, turns_started, actions_taken, alive)
        if phases_played >= max_phases:
            return GameLoopResult("max_phases", phases_played, turns_started, actions_taken, alive)
        job = scheduler.next_phase()
        if job is None:
            return GameLoopResult(
                "scheduler_exhausted",
                phases_played,
                turns_started,
                actions_taken,
                alive_players(),
            )
        if job.turn_id != last_turn:
            last_turn = job.turn_id
            turns_started += 1
        runtime.set_phase_context(job.turn_id, job.player, job.phase)
        phases_played += 1
        if state.players[job.player].alive and state.players[job.player].health > 0:
            if job.phase == DRAW_PHASE:
                await rules.resolve_draw_phase(job.player)
            elif job.phase == "play":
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
                    await execute_play_action(rules, job.player, action)
                    actions_taken += 1
            elif job.phase == DISCARD_PHASE:
                await rules.resolve_discard_phase(job.player)


__all__ = [
    "PLAY_ACTION_REASON",
    "PRODUCTION_PHASES",
    "GameLoopResult",
    "run_game",
]
