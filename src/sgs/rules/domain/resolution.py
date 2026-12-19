"""Resolution scope: active settlement frames and their causal parent chain.

A :class:`Resolution` names one settlement frame opened by rule code, such as
a logical card use or one pending card effect. Frames nest strictly: opening a
new frame sets its ``parent`` to the frame that was active at that moment, and
closing requires the frame to be the current top. :class:`CardUse` and
:class:`CardEffect` may carry the id of the frame that contains them, so a
nested use opened while an outer effect is settling (for example 无懈可击
used against a pending effect) yields an explicit causal chain without
duplicating any game state.

The per-runtime :class:`ResolutionLedger` allocates deterministic identifiers,
keeps the active stack, and retains completed frames for lookup. It does not
move cards, copy zones or health, or emit events.
"""

from __future__ import annotations

from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal

from sgs.contracts.ids import ResolutionId
from sgs.contracts.trace import ResolutionOutcome
from sgs.effects import StopExecution

if TYPE_CHECKING:
    from sgs.engine.runtime import GameRuntime


@dataclass(frozen=True, slots=True)
class Resolution:
    """One settlement frame with a stable id and causal parent id."""

    id: ResolutionId
    kind: str
    parent: ResolutionId | None = None


ResolutionEvent = Literal["opened", "closed"]
ResolutionObserver = Callable[[Resolution, ResolutionEvent, ResolutionOutcome | None], None]


class ResolutionLedger:
    """Per-runtime stack and registry of settlement frames.

    An optional observer receives every open and close in order; the runtime
    ledger installs one that appends :class:`ResolutionRecord` entries to the
    shared trace. Standalone ledgers without an observer behave identically.
    """

    def __init__(
        self,
        observer: ResolutionObserver | None = None,
        *,
        terminal_probe: Callable[[], bool] | None = None,
    ) -> None:
        self._next = 0
        self._stack: list[Resolution] = []
        self._records: dict[ResolutionId, Resolution] = {}
        self._outcomes: dict[ResolutionId, ResolutionOutcome] = {}
        self._observer = observer
        self._terminal_probe = terminal_probe

    def open(self, kind: str) -> Resolution:
        """Open a child frame of the currently active frame (if any)."""

        if not isinstance(kind, str) or not kind.strip() or kind != kind.strip():
            msg = f"invalid resolution kind {kind!r}"
            raise ValueError(msg)
        parent = self._stack[-1].id if self._stack else None
        self._next += 1
        resolution = Resolution(ResolutionId(self._next), kind, parent)
        self._records[resolution.id] = resolution
        self._stack.append(resolution)
        if self._observer is not None:
            self._observer(resolution, "opened", None)
        return resolution

    def close(self, resolution: Resolution, *, outcome: ResolutionOutcome = "settled") -> None:
        """Close the frame that is currently the stack top."""

        if not isinstance(resolution, Resolution):
            msg = "close needs a Resolution"
            raise ValueError(msg)
        if not self._stack or self._stack[-1] != resolution:
            msg = f"resolution {resolution.id!r} is not the active top frame"
            raise ValueError(msg)
        if outcome not in {"settled", "terminated", "aborted"}:
            msg = f"unknown resolution outcome {outcome!r}"
            raise ValueError(msg)
        self._stack.pop()
        self._outcomes[resolution.id] = outcome
        if self._observer is not None:
            self._observer(resolution, "closed", outcome)

    @contextmanager
    def frame(self, kind: str) -> Generator[Resolution]:
        """Open ``kind`` for the duration of a ``with`` block, closing on exit."""

        resolution = self.open(kind)
        outcome: ResolutionOutcome = "settled"
        try:
            yield resolution
        except StopExecution:
            outcome = "terminated"
            raise
        except BaseException:
            outcome = (
                "terminated"
                if self._terminal_probe is not None and self._terminal_probe()
                else "aborted"
            )
            raise
        finally:
            self.close(resolution, outcome=outcome)

    @property
    def current(self) -> Resolution | None:
        return self._stack[-1] if self._stack else None

    @property
    def stack(self) -> tuple[Resolution, ...]:
        return tuple(self._stack)

    def get(self, resolution_id: ResolutionId) -> Resolution:
        try:
            return self._records[resolution_id]
        except KeyError:
            msg = f"unknown resolution {resolution_id!r}"
            raise ValueError(msg) from None

    def is_active(self, resolution_id: ResolutionId) -> bool:
        return any(frame.id == resolution_id for frame in self._stack)

    def outcome(self, resolution_id: ResolutionId) -> ResolutionOutcome | None:
        """Return this frame's close outcome, or ``None`` while still active."""

        self.get(resolution_id)
        return self._outcomes.get(resolution_id)

    def ancestors(self, resolution_id: ResolutionId) -> tuple[Resolution, ...]:
        """Return root-to-immediate-parent frames for ``resolution_id``."""

        chain: list[Resolution] = []
        current = self.get(resolution_id).parent
        while current is not None:
            frame = self.get(current)
            chain.append(frame)
            current = frame.parent
        chain.reverse()
        return tuple(chain)

    def lineage(self, resolution_id: ResolutionId) -> tuple[Resolution, ...]:
        """Return root-to-``resolution_id`` frames inclusive."""

        return (*self.ancestors(resolution_id), self.get(resolution_id))


def resolution_ledger(runtime: GameRuntime) -> ResolutionLedger:
    """Return the resolution ledger owned by the runtime's explicit session."""

    from .session import get_session

    return get_session(runtime).resolutions


__all__ = [
    "Resolution",
    "ResolutionEvent",
    "ResolutionLedger",
    "ResolutionObserver",
    "resolution_ledger",
]
