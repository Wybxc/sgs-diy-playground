from __future__ import annotations

from typing import Protocol

from sgs.contracts.trace import TraceRecord


class Recorder(Protocol):
    """Sink for ordered trace records. It must never use game randomness."""

    def add(self, record: TraceRecord) -> None: ...


class NullRecorder:
    def add(self, record: TraceRecord) -> None:
        del record
