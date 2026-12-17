from __future__ import annotations

from collections.abc import Generator


class Effect[T]:
    """A one-shot request yielded by a program driven by this package.

    Awaiting an Effect yields the effect object itself. The driver decides how
    to answer it and sends the answer back into the suspended coroutine.
    """

    __slots__ = ()

    def __await__(self) -> Generator[Effect[T], T, T]:
        answer = yield self
        return answer
