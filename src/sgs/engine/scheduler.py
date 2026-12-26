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
    turn_id: int
    round_number: int


class TurnScheduler:
    """Orders turns and phases without knowing any rule that inserts or skips them."""

    def __init__(
        self,
        phases: Sequence[str],
        order: Sequence[PlayerId],
        is_alive: Callable[[PlayerId], bool],
        *,
        round_leader: PlayerId | None = None,
    ) -> None:
        if not phases:
            msg = "a turn needs at least one phase"
            raise ValueError(msg)
        if not order:
            msg = "at least one player is needed"
            raise ValueError(msg)
        self.phases = tuple(phases)
        self.order = tuple(order)
        if len(set(self.order)) != len(self.order):
            msg = "turn order cannot contain duplicate players"
            raise ValueError(msg)
        leader = self.order[0] if round_leader is None else round_leader
        if leader not in self.order:
            msg = f"round leader {leader!r} is not in the turn order"
            raise ValueError(msg)
        self.round_leader = leader
        self._round_leader_position = self.order.index(leader)
        self._last_normal_position: int | None = None
        self._is_alive = is_alive
        self._queue: deque[ScheduledPhase] = deque()
        self._extra_turns: deque[tuple[PlayerId, bool]] = deque()
        self._turn_id = 0
        self._phase_id = 0
        self._round = 0
        self._seat_index = 0
        self.current: ScheduledPhase | None = None
        self._before_start_phase_id: int | None = None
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
            position = self._seat_index % len(self.order)
            player = self.order[position]
            self._seat_index = (self._seat_index + 1) % len(self.order)
            if self._is_alive(player):
                # sn=110 "#輪數": round 0 initially; a new round begins when
                # the round leader's rated normal turn starts. Normal turns
                # between that turn and the next cycle remain in the same
                # round, even when earlier seats have died; extra turns never
                # move the rated-turn cursor.
                cycled = (position - self._round_leader_position) % len(self.order)
                if self._last_normal_position is None:
                    self._round += 1
                else:
                    previous = (self._last_normal_position - self._round_leader_position) % len(
                        self.order
                    )
                    if cycled <= previous:
                        self._round += 1
                self._last_normal_position = position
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
                self.skipped.append(
                    SkippedPhase(
                        job.phase_id,
                        job.player,
                        job.phase,
                        reason,
                        job.turn_id,
                        job.round_number,
                    )
                )
                continue
            self.current = job
            return job

    def terminate_current_turn(self, job: ScheduledPhase) -> None:
        """Discard pending jobs of this turn without creating phase-skip windows."""

        if self.current != job or self._before_start_phase_id is not None:
            raise RuntimeError("turn termination requires the current job outside phase selection")
        self.current = None
        pending = deque[ScheduledPhase]()
        for other in self._queue:
            if other.turn_id == job.turn_id:
                self._skip_reasons.pop(other.phase_id, None)
            else:
                pending.append(other)
        self._queue = pending

    def has_pending_phase_for_turn(self, turn_id: int) -> bool:
        """Whether an unconsumed queued phase still belongs to ``turn_id``."""

        if isinstance(turn_id, bool) or not isinstance(turn_id, int) or turn_id <= 0:
            msg = "turn id must be a positive integer"
            raise ValueError(msg)
        return any(job.turn_id == turn_id for job in self._queue)

    def schedule_skip(self, phase_id: int, reason: str) -> None:
        if phase_id in self._skip_reasons:
            msg = f"phase {phase_id} is already marked to skip"
            raise ValueError(msg)
        self._skip_reasons[phase_id] = reason

    def begin_before_start(self, job: ScheduledPhase) -> None:
        """Open the single decision window before ``job`` starts."""

        if self.current != job:
            msg = "before-start window must belong to the scheduler's current job"
            raise ValueError(msg)
        if self._before_start_phase_id is not None:
            msg = "a before-start phase window is already open"
            raise RuntimeError(msg)
        self._before_start_phase_id = job.phase_id

    def end_before_start(self) -> None:
        """Close the current before-start decision window."""

        self._before_start_phase_id = None

    @property
    def before_start_job(self) -> ScheduledPhase | None:
        """The current job while its before-start window is open."""

        job = self.current
        if job is None or self._before_start_phase_id != job.phase_id:
            return None
        return job

    def skip_current(self, reason: str) -> None:
        """Skip the current phase from inside its open before-start window."""

        if self.current is None:
            msg = "there is no current phase to skip"
            raise RuntimeError(msg)
        if self._before_start_phase_id != self.current.phase_id:
            msg = "the current phase can only be skipped during its before-start window"
            raise RuntimeError(msg)
        if not isinstance(reason, str) or not reason.strip():
            msg = "skipping a phase needs a non-empty reason"
            raise ValueError(msg)
        job = self.current
        self.current = None
        self._before_start_phase_id = None
        self.skipped.append(
            SkippedPhase(
                job.phase_id,
                job.player,
                job.phase,
                reason,
                job.turn_id,
                job.round_number,
            )
        )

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
        """Insert immediately after the current turn and before earlier insertions."""

        self._extra_turns.appendleft((player, new_round))
