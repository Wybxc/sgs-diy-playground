from __future__ import annotations

import hashlib

_MASK64 = (1 << 64) - 1


class PortableStream:
    """SplitMix64-based stream with unbiased bounded draws.

    This uses integer arithmetic only. It does not depend on the interpreter's
    ``random`` implementation, hash randomization, or object identity, so a
    CPython run and a PyPy run consume identical game randomness.
    """

    def __init__(self, seed: int, name: str) -> None:
        digest = hashlib.sha256(f"{seed}:{name}".encode()).digest()
        self._state = int.from_bytes(digest[:8], "big")

    def next_u64(self) -> int:
        self._state = (self._state + 0x9E3779B97F4A7C15) & _MASK64
        value = self._state
        value = ((value ^ (value >> 30)) * 0xBF58476D1CE4E5B9) & _MASK64
        value = ((value ^ (value >> 27)) * 0x94D049BB133111EB) & _MASK64
        return (value ^ (value >> 31)) & _MASK64

    def below(self, bound: int) -> int:
        if bound <= 0:
            msg = "bound must be positive"
            raise ValueError(msg)
        if bound == 1:
            return 0
        limit = (1 << 64) - ((1 << 64) % bound)
        while True:
            draw = self.next_u64()
            if draw < limit:
                return draw % bound


class SeededChanceOracle:
    """Live chance source. Every named stream is derived from the game seed."""

    def __init__(self, seed: int) -> None:
        self._seed = seed
        self._streams: dict[str, PortableStream] = {}

    def answer(self, stream: str, lower: int, upper: int, purpose: str) -> int:
        del purpose
        source = self._streams.get(stream)
        if source is None:
            source = PortableStream(self._seed, stream)
            self._streams[stream] = source
        return lower + source.below(upper - lower + 1)
