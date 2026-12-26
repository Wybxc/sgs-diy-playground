from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Protocol

from sgs.contracts.ids import CardId, EventId, PlayerId, SkillId

from .state import GameState

TriggerHandler = Callable[[Any, "GameEvent", PlayerId, int | None], Awaitable[None]]


@dataclass
class GameEvent:
    id: EventId
    timing: str
    parent: EventId | None
    actor: PlayerId | None
    targets: tuple[PlayerId, ...]
    source_card: CardId | None
    source_skill: SkillId | None
    summary: str
    payload: dict[str, Any] = field(default_factory=dict)
    cancelled: bool = False
    # Domain-owned transient settlement data; never serialized into EventRecord.
    # For example the damage domain stores its editor here for the open window.
    context: object | None = field(default=None, repr=False, compare=False)
    # Trusted domain window that may include one named deceased character's
    # grants for this event only. Never serialized; nested events start with
    # no such allowance.
    _dead_owner_opportunity: PlayerId | None = field(default=None, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class ActorStep:
    """A lower-priority rule step in the event actor's own timing block.

    Recheck eligibility after granted skills, before later seats. When run,
    this step closes higher-priority opportunities for its actor. The packet
    supplies the seat order and the operation, the kernel only sequences it.
    """

    order: tuple[PlayerId, ...]
    eligible: Callable[[], bool]
    resolve: Callable[[GameEvent], Awaitable[None]]


@dataclass(frozen=True)
class TriggerInvocation:
    """One skill instance participating in a timing.

    ``instance`` set to ``None`` marks a mode or rule-level listener that is not
    tied to a skill grant. A granted listener is skipped if its grant was
    removed before its turn in the window. ``max_activations`` is the positive
    per-event opportunity cap for this declaration; it defaults to one.

    ``priority`` is the rule-authored category priority for one character at
    this timing. ``None`` preserves an explicit custom-source order. When two
    authored declarations share the highest available priority, the actor
    chooses which one to process first; after a lower priority is chosen, a
    higher one cannot be reopened in the same event.
    """

    skill: SkillId
    player: PlayerId
    instance: int | None
    order: tuple[int, ...]
    handler: TriggerHandler
    declaration_id: str = ""
    trusted_infrastructure: bool = True
    max_activations: int = 1
    priority: int | None = None
    label: str = ""


class TriggerSource(Protocol):
    """Rule-side collector for one event timing."""

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        """Return participants in settlement order.

        The runtime recollects after each completed invocation so the next
        participant is chosen against current state. A capability already
        executed for this event is suppressed by its player, skill, grant
        instance and stable declaration identity; newly granted skills or newly
        satisfied conditions may therefore join the same window, while removed
        grants and owners who are no longer alive are omitted before they
        receive an opportunity.

        Each returned invocation must carry a non-empty, stable
        ``declaration_id`` unique within its player/skill/instance identity.
        Ordering is evaluated separately from that identity.
        """

        raise NotImplementedError
