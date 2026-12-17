from __future__ import annotations

from sgs.contracts.trace import TraceRecord


class MemoryRecorder:
    """Collects records without touching game state or randomness."""

    def __init__(self) -> None:
        self.records: list[TraceRecord] = []

    def add(self, record: TraceRecord) -> None:
        self.records.append(record)

    def ordered(self) -> tuple[TraceRecord, ...]:
        ordered = tuple(sorted(self.records, key=lambda record: record.seq))
        sequences = [record.seq for record in ordered]
        if sequences != list(range(1, len(ordered) + 1)):
            msg = "trace sequence numbers are not contiguous from 1"
            raise ValueError(msg)
        return ordered
