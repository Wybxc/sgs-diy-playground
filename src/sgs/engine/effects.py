from __future__ import annotations

from dataclasses import dataclass

from sgs.contracts.choice import Choice
from sgs.contracts.ids import InvocationId, PlayerId, SkillId
from sgs.effects import Effect


@dataclass(frozen=True)
class Choose[T](Effect[T]):
    """Ask one player to decide inside a rule-side choice space."""

    player: PlayerId
    choice: Choice[T]
    reason: str
    source_skill: SkillId | None = None
    invocation_id: InvocationId | None = None


@dataclass(frozen=True)
class RandomInt(Effect[int]):
    """Draw an integer from an independent deterministic random stream."""

    stream: str
    lower: int
    upper: int
    purpose: str
    invocation_id: InvocationId | None = None
