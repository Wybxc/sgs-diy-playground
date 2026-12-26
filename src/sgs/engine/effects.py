"""Typed engine effects requested by rule programs through one interpreter.

Each request carries the unforgeable identity token of the runtime that
created it. The interpreter validates that origin and the current session
before executing trusted kernel work or delegating a recursive child program.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal, NoReturn

from sgs.contracts.choice import Choice
from sgs.contracts.ids import (
    CardEffectId,
    CardId,
    CardUseId,
    EventId,
    InvocationId,
    PlayerId,
    RuleEffectId,
    SkillId,
)
from sgs.effects import Effect

from .events import ActorStep, GameEvent, TriggerHandler
from .state import (
    CardMove,
    CardTransfer,
    EquipmentCharge,
    GeneralPlacement,
    JudgePlacement,
    MarkSource,
    Placement,
    ZoneRef,
)


def _new_origin() -> object:
    return object()


@dataclass(frozen=True, slots=True)
class Choose[T](Effect[T]):
    """Ask one player to decide inside a rule-side choice space."""

    player: PlayerId
    choice: Choice[T]
    reason: str
    source_skill: SkillId | None = None
    invocation_id: InvocationId | None = None
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class RandomInt(Effect[int]):
    """Draw an integer from an independent deterministic random stream."""

    stream: str
    lower: int
    upper: int
    purpose: str
    invocation_id: InvocationId | None = None
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class DispatchEffect(Effect[GameEvent]):
    timing: str
    actor: PlayerId | None
    targets: tuple[PlayerId, ...]
    source_card: CardId | None
    source_skill: SkillId | None
    summary: str
    payload: dict[str, Any]
    during: Callable[[GameEvent], Awaitable[None]] | None
    parent_event: EventId | None
    invocation_id: InvocationId | None
    _dead_owner_opportunity: PlayerId | None = None
    actor_step: ActorStep | None = None
    _opening_moves: tuple[CardMove, ...] = ()
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class ShuffleZoneEffect(Effect[None]):
    zone: ZoneRef
    reason: str
    invocation_id: InvocationId | None
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class MoveCardsEffect(Effect[tuple[Any, ...]]):
    cards: tuple[CardId, ...]
    to: ZoneRef
    reason: str
    actor: PlayerId | None
    source_skill: SkillId | None
    placement: Placement
    run_hooks: bool
    general: GeneralPlacement | None = None
    simultaneous: tuple[CardTransfer, ...] = ()
    container: CardId | None = None
    charge: EquipmentCharge | None = None
    exchange: bool = False
    judge: JudgePlacement | None = None
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class DispatchCardMoveEffect(Effect[GameEvent]):
    moves: tuple[Any, ...]
    to: ZoneRef
    reason: str
    actor: PlayerId | None
    source_skill: SkillId | None
    run_hooks: bool
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class DrawCardsEffect(Effect[tuple[CardId, ...]]):
    player: PlayerId
    count: int
    reason: str
    source_skill: SkillId | None
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class InvokeHandlerEffect(Effect[None]):
    """Internal request to run one trigger handler in an untrusted child frame."""

    handler: TriggerHandler
    event: GameEvent
    player: PlayerId
    instance: int | None
    trusted_infrastructure: bool = False
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class RunCallbackEffect(Effect[Any]):
    """Internal request to run one rule-owned callback without kernel authority."""

    callback: Callable[..., Awaitable[Any]]
    args: tuple[Any, ...]
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class HealthOrigin:
    """Immediate cause of a health change, independent of the open invocation."""

    skill: SkillId | None = None
    card_effect: CardEffectId | None = None
    card_use: CardUseId | None = None
    rule_effect: RuleEffectId | None = None
    equipment: CardId | None = None

    def payload(self) -> dict[str, int]:
        links: dict[str, int] = {}
        if self.card_use is not None:
            links["source_use"] = int(self.card_use)
        if self.card_effect is not None:
            links["source_effect"] = int(self.card_effect)
        if self.rule_effect is not None:
            links["source_rule_effect"] = int(self.rule_effect)
        if self.equipment is not None:
            links["source_equipment"] = int(self.equipment)
        return links


UNATTRIBUTED_HEALTH = HealthOrigin()


@dataclass(frozen=True, slots=True)
class ChangeHealthEffect(Effect[int]):
    player: PlayerId
    delta: int
    reason: str
    source: HealthOrigin = UNATTRIBUTED_HEALTH
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class ChangeMaxHealthEffect(Effect[int]):
    player: PlayerId
    delta: int
    reason: str
    source: HealthOrigin = UNATTRIBUTED_HEALTH
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class SetAliveEffect(Effect[None]):
    player: PlayerId
    alive: bool
    reason: str
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class SetRoleEffect(Effect[None]):
    player: PlayerId
    role: str | None
    reason: str
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class AssignGeneralEffect(Effect[None]):
    """Assign one chosen general's identity and initial grants to an empty seat."""

    player: PlayerId
    general_id: str
    name: str
    faction: str
    gender: str | None
    max_health: int
    skill_ids: tuple[SkillId, ...]
    reason: str
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class GrantSkillEffect(Effect[int]):
    player: PlayerId
    skill: SkillId
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class RevokeSkillEffect(Effect[None]):
    player: PlayerId
    instance: int
    reason: str
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class SetCounterEffect(Effect[int]):
    player: PlayerId
    instance: int
    name: str
    value: int
    invocation: InvocationId | None = None
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class AddCounterEffect(Effect[int]):
    player: PlayerId
    instance: int
    name: str
    delta: int
    invocation: InvocationId | None = None
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class SetMarkEffect(Effect[int]):
    player: PlayerId
    namespace: str
    name: str
    value: int
    source: MarkSource | None = None
    invocation: InvocationId | None = None
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class AddMarkEffect(Effect[int]):
    """Add one concrete grant's contribution to a mark cell."""

    player: PlayerId
    namespace: str
    name: str
    delta: int
    source: MarkSource
    invocation: InvocationId | None = None
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class LeaveFieldEffect(Effect[None]):
    """Complete simultaneous system disposal before any move listener runs."""

    actor: PlayerId
    cards: tuple[CardId, ...]
    reason: str
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class SetPhaseContextEffect(Effect[None]):
    turn_number: int
    player: PlayerId
    phase: str
    turn_scope_active: bool = True
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class SetTurnScopeEffect(Effect[None]):
    """Change timing eligibility without advancing a phase or expiring its charges."""

    active: bool
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class InsertExtraTurnEffect(Effect[None]):
    """Queue one extra turn for a living role on the installed scheduler."""

    player: PlayerId
    new_round: bool = False
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class RecordInvocationDecisionEffect(Effect[None]):
    """Record one explicit commit or decline on an already-entered invocation."""

    invocation_id: InvocationId
    skill: SkillId
    owner: PlayerId
    instance: int
    status: Literal["committed", "declined"]
    counter: str | None
    counter_scope: Literal["turn", "phase", "game"] = "turn"
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class RecordDeclinedInvocationEffect(Effect[InvocationId]):
    """Record an active skill's pre-handler decline."""

    skill: SkillId
    owner: PlayerId
    instance: int
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class RunCommittedInvocationEffect(Effect[None]):
    """Open one committed invocation scope and run its handler without kernel rights."""

    skill: SkillId
    owner: PlayerId
    instance: int
    counter: str | None
    counter_scope: Literal["turn", "phase", "game"]
    run_handler: Callable[[Any], Awaitable[None]]
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


@dataclass(frozen=True, slots=True)
class TerminateGameEffect(Effect[NoReturn]):
    """Request the single absorbing normal terminal outcome for this game."""

    outcome: object
    _origin: object = field(default_factory=_new_origin, repr=False, compare=False)


EngineEffect = (
    Choose[Any]
    | RandomInt
    | DispatchEffect
    | ShuffleZoneEffect
    | MoveCardsEffect
    | DispatchCardMoveEffect
    | DrawCardsEffect
    | InvokeHandlerEffect
    | RunCallbackEffect
    | ChangeHealthEffect
    | ChangeMaxHealthEffect
    | SetAliveEffect
    | SetRoleEffect
    | AssignGeneralEffect
    | GrantSkillEffect
    | RevokeSkillEffect
    | SetCounterEffect
    | AddCounterEffect
    | SetMarkEffect
    | AddMarkEffect
    | LeaveFieldEffect
    | SetPhaseContextEffect
    | SetTurnScopeEffect
    | InsertExtraTurnEffect
    | RecordInvocationDecisionEffect
    | RecordDeclinedInvocationEffect
    | RunCommittedInvocationEffect
    | TerminateGameEffect
)


__all__ = [
    "UNATTRIBUTED_HEALTH",
    "AddCounterEffect",
    "AddMarkEffect",
    "AssignGeneralEffect",
    "ChangeHealthEffect",
    "ChangeMaxHealthEffect",
    "Choose",
    "DispatchCardMoveEffect",
    "DispatchEffect",
    "DrawCardsEffect",
    "EngineEffect",
    "GrantSkillEffect",
    "HealthOrigin",
    "InsertExtraTurnEffect",
    "InvokeHandlerEffect",
    "LeaveFieldEffect",
    "MoveCardsEffect",
    "RandomInt",
    "RecordDeclinedInvocationEffect",
    "RecordInvocationDecisionEffect",
    "RevokeSkillEffect",
    "RunCallbackEffect",
    "RunCommittedInvocationEffect",
    "SetAliveEffect",
    "SetCounterEffect",
    "SetMarkEffect",
    "SetPhaseContextEffect",
    "SetRoleEffect",
    "SetTurnScopeEffect",
    "ShuffleZoneEffect",
    "TerminateGameEffect",
]
