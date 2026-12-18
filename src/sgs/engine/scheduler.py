from __future__ import annotations

from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from sgs.contracts.ids import PlayerId


@dataclass(frozen=True)
class ScheduledPhase:
    phase: str
    player: PlayerId
    turn_id: int
    phase_id: int
    round_number: int
    extra: bool = False


@dataclass(frozen=True)
class SkippedPhase:
    phase_id: int
    player: PlayerId
    phase: str
    reason: str


class TurnScheduler:
    """Orders turns and phases without knowing any rule that inserts or skips them."""

    def __init__(
        self,
        phases: Sequence[str],
        order: Sequence[PlayerId],
        is_alive: Callable[[PlayerId], bool],
    ) -> None:
        if not phases:
            msg = "a turn needs at least one phase"
            raise ValueError(msg)
        if not order:
            msg = "at least one player is needed"
            raise ValueError(msg)
        self.phases = tuple(phases)
        self.order = tuple(order)
        self._is_alive = is_alive
        self._queue: deque[ScheduledPhase] = deque()
        self._extra_turns: deque[tuple[PlayerId, bool]] = deque()
        self._turn_id = 0
        self._phase_id = 0
        self._round = 0
        self._seat_index = 0
        self.current: ScheduledPhase | None = None
        self._skip_reasons: dict[int, str] = {}
        self.skipped: list[SkippedPhase] = []
        self.turns_started: list[tuple[int, PlayerId, int, bool]] = []

    @property
    def round_number(self) -> int:
        return self._round

    def _next_id(self, value: int) -> int:
        return value + 1

    def _queue_turn(self, player: PlayerId, *, extra: bool) -> None:
        self._turn_id = self._next_id(self._turn_id)
        self.turns_started.append((self._turn_id, player, self._round, extra))
        for phase in self.phases:
            self._phase_id = self._next_id(self._phase_id)
            self._queue.append(
                ScheduledPhase(
                    phase=phase,
                    player=player,
                    turn_id=self._turn_id,
                    phase_id=self._phase_id,
                    round_number=self._round,
                    extra=extra,
                )
            )

    def _start_next_turn(self) -> bool:
        if self._extra_turns:
            player, extra_round = self._extra_turns.popleft()
            if extra_round:
                self._round += 1
            self._queue_turn(player, extra=True)
            return True
        # Find the next living player in seat order.
        for _ in range(len(self.order)):
            player = self.order[self._seat_index % len(self.order)]
            self._seat_index = (self._seat_index + 1) % len(self.order)
            if self._is_alive(player):
                self._round += 1
                self._queue_turn(player, extra=False)
                return True
        return False

    def next_phase(self) -> ScheduledPhase | None:
        """Return the next phase, consuming and recording skipped ones."""

        while True:
            while not self._queue:
                if not self._start_next_turn():
                    self.current = None
                    return None
            job = self._queue.popleft()
            reason = self._skip_reasons.pop(job.phase_id, None)
            if reason is not None:
                self.skipped.append(SkippedPhase(job.phase_id, job.player, job.phase, reason))
                continue
            self.current = job
            return job

    def schedule_skip(self, phase_id: int, reason: str) -> None:
        if phase_id in self._skip_reasons:
            msg = f"phase {phase_id} is already marked to skip"
            raise ValueError(msg)
        self._skip_reasons[phase_id] = reason

    def skip_current(self, reason: str) -> None:
        if self.current is None:
            msg = "there is no current phase to skip"
            raise RuntimeError(msg)
        self.schedule_skip(self.current.phase_id, reason)

    def schedule_turn_phase_skip(self, player: PlayerId, phase: str, reason: str) -> int:
        """Mark the first queued phase for ``player`` matching ``phase`` to skip.

        The returned phase id is the queued job's id. This lets a rule running
        during an earlier phase of the turn (for example a judge-phase delayed
        trick) schedule a later phase skip without reaching into the queue.
        """

        if not isinstance(reason, str) or not reason.strip():
            msg = "a scheduled phase skip needs a non-empty reason"
            raise ValueError(msg)
        for job in self._queue:
            if job.player == player and job.phase == phase:
                self.schedule_skip(job.phase_id, reason)
                return job.phase_id
        msg = f"no queued {phase!r} phase exists to skip for player {player!r}"
        raise ValueError(msg)

    def insert_extra_phases(
        self, player: PlayerId, phases: Sequence[str], *, round_number: int
    ) -> tuple[int, ...]:
        """Insert extra phases before the remaining phases of the current turn."""

        if not phases:
            return ()
        if not self._queue:
            msg = "cannot insert extra phases without a queued turn"
            raise RuntimeError(msg)
        turn_id = self._queue[0].turn_id
        created: list[ScheduledPhase] = []
        for phase in phases:
            self._phase_id = self._next_id(self._phase_id)
            created.append(
                ScheduledPhase(
                    phase=phase,
                    player=player,
                    turn_id=turn_id,
                    phase_id=self._phase_id,
                    round_number=round_number,
                    extra=True,
                )
            )
        self._queue.extendleft(reversed(created))
        return tuple(job.phase_id for job in created)

    def insert_extra_turn(self, player: PlayerId, *, new_round: bool = False) -> None:
        self._extra_turns.append((player, new_round))
