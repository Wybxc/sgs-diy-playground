"""Typed damage settlement over the engine runtime.

The domain model separates three concepts: an immutable ``Damage`` fact read
from an after-window; a mutable ``DamageDraft`` exposed only in the proposal
window; and ``DamageOutcome`` returned by the ``RuleContext.damage`` domain
coroutine. The underlying recorder still stores plain payload values.

The ordering here is the tested fixture profile, not a claim that all S0.5
official timing questions have been settled. Future official rules can refine
this one module without changing generals from manipulating event dictionaries.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.engine.events import GameEvent

from .errors import RuleViolation

if TYPE_CHECKING:
    from .context import RuleContext


class DamageTiming(StrEnum):
    BEFORE = "damage.before"
    PREVENTED = "damage.prevented"
    AFTER = "damage.after"


class DamageNature(StrEnum):
    NORMAL = "normal"
    FIRE = "fire"
    THUNDER = "thunder"


def _payload_int(payload: dict[str, Any], key: str) -> int:
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        msg = f"damage window has invalid {key!r}: {value!r}"
        raise RuleViolation(msg)
    return value


def _payload_source(payload: dict[str, Any]) -> PlayerId | None:
    raw = payload.get("source")
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, int):
        msg = f"damage window has invalid source: {raw!r}"
        raise RuleViolation(msg)
    return PlayerId(raw)


def _payload_suffix(payload: dict[str, Any]) -> tuple[DamageNature, CardId | None, SkillId | None]:
    # ``nature`` was added with the typed domain layer. Older serialized events
    # do not produce triggers; this default only keeps in-memory compatibility.
    raw_nature = payload.get("nature", DamageNature.NORMAL.value)
    try:
        nature = DamageNature(raw_nature)
    except ValueError as error:
        msg = f"damage window has unknown nature {raw_nature!r}"
        raise RuleViolation(msg) from error
    raw_card = payload.get("card")
    card = CardId(raw_card) if raw_card is not None else None
    raw_skill = payload.get("source_skill")
    skill = SkillId(raw_skill) if raw_skill is not None else None
    return nature, card, skill


@dataclass(frozen=True, slots=True)
class Damage:
    """Read-only fact visible after a damage amount was actually applied."""

    source: PlayerId | None
    target: PlayerId
    amount: int
    nature: DamageNature
    card: CardId | None = None
    source_skill: SkillId | None = None
    health_after: int | None = None
    target_alive: bool = True

    @classmethod
    def from_event(cls, event: GameEvent) -> Damage:
        payload = event.payload
        amount = _payload_int(payload, "amount")
        nature, card, skill = _payload_suffix(payload)
        health = payload.get("health_after")
        return cls(
            source=_payload_source(payload),
            target=PlayerId(_payload_int(payload, "target")),
            amount=amount,
            nature=nature,
            card=card,
            source_skill=skill,
            health_after=health if isinstance(health, int) else None,
            target_alive=bool(payload.get("alive", True)),
        )


@dataclass(slots=True)
class DamageDraft:
    """Mutable proposal window that may adjust or prevent pending damage only."""

    source: PlayerId | None
    target: PlayerId
    nature: DamageNature
    card: CardId | None = None
    source_skill: SkillId | None = None
    _event: GameEvent = field(repr=False, compare=False, kw_only=True)

    @classmethod
    def from_event(cls, event: GameEvent) -> DamageDraft:
        payload = event.payload
        amount = _payload_int(payload, "amount")
        if amount < 0:
            msg = f"invalid damage amount {amount!r}"
            raise RuleViolation(msg)
        nature, card, skill = _payload_suffix(payload)
        return cls(
            source=_payload_source(payload),
            target=PlayerId(_payload_int(payload, "target")),
            nature=nature,
            card=card,
            source_skill=skill,
            _event=event,
        )

    @property
    def amount(self) -> int:
        return _payload_int(self._event.payload, "amount")

    @property
    def prevented(self) -> bool:
        return self._event.cancelled

    def set_amount(self, value: int) -> None:
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            msg = f"invalid damage amount {value!r}"
            raise RuleViolation(msg)
        self._event.payload["amount"] = value

    def prevent(self, reason: str = "") -> None:
        self._event.cancelled = True
        if reason:
            self._event.payload["prevented_by"] = reason


DamageWindow = DamageDraft | Damage


@dataclass(frozen=True, slots=True)
class DamageOutcome:
    requested: int
    dealt: int
    prevented: bool
    nature: DamageNature
    target_alive: bool
    health_after: int


async def deal_damage(
    ctx: RuleContext,
    source: PlayerId | None,
    target: PlayerId,
    amount: int,
    *,
    nature: DamageNature = DamageNature.NORMAL,
    card: CardId | None = None,
    source_skill: SkillId | None = None,
) -> DamageOutcome:
    """Resolve one damage instance through before, prevention, HP, dying, after."""

    engine = ctx._engine
    state = engine.state
    if isinstance(amount, bool) or not isinstance(amount, int) or amount < 0:
        msg = f"invalid damage amount {amount!r}"
        raise RuleViolation(msg)
    if target not in state.players:
        msg = f"unknown damage target {target!r}"
        raise RuleViolation(msg)
    if source is not None and source not in state.players:
        msg = f"unknown damage source {source!r}"
        raise RuleViolation(msg)
    if not isinstance(nature, DamageNature):
        msg = f"unknown damage nature {nature!r}"
        raise RuleViolation(msg)
    if card is not None and card not in state.cards:
        msg = f"unknown damage card {card!r}"
        raise RuleViolation(msg)
    if not state.players[target].alive:
        msg = f"cannot deal damage to dead player {target}"
        raise RuleViolation(msg)

    request_payload: dict[str, Any] = {
        "source": None if source is None else int(source),
        "target": int(target),
        "amount": amount,
        "nature": nature.value,
        "card": None if card is None else int(card),
        "source_skill": None if source_skill is None else str(source_skill),
    }
    result = {"prevented": False, "dealt": 0}

    async def resolve(event: GameEvent) -> None:
        if event.cancelled:
            result["prevented"] = True
            await engine.dispatch(
                DamageTiming.PREVENTED,
                actor=source,
                targets=(target,),
                source_card=card,
                source_skill=source_skill,
                summary=f"{ctx.player_name(target)} 防止了伤害",
                payload={
                    "target": int(target),
                    "amount": amount,
                    "nature": nature.value,
                },
            )
            return
        actual = event.payload["amount"]
        if isinstance(actual, bool) or not isinstance(actual, int) or actual < 0:
            msg = f"invalid damage amount {actual!r}"
            raise RuleViolation(msg)
        if actual == 0:
            return
        result["dealt"] = actual
        engine.change_health(target, -actual, reason="受到伤害")
        event.payload["health_after"] = ctx._engine.player(target).health
        if ctx._engine.player(target).health <= 0:
            from .dying import resolve_dying

            await resolve_dying(ctx, target, source)
        await engine.dispatch(
            DamageTiming.AFTER,
            actor=source,
            targets=(target,),
            source_card=card,
            source_skill=source_skill,
            summary=f"{ctx.player_name(target)} 受到 {actual} 点伤害",
            payload={
                "source": None if source is None else int(source),
                "target": int(target),
                "amount": actual,
                "nature": nature.value,
                "card": None if card is None else int(card),
                "source_skill": None if source_skill is None else str(source_skill),
                "health_after": ctx._engine.player(target).health,
                "alive": ctx._engine.player(target).alive,
            },
        )

    await engine.dispatch(
        DamageTiming.BEFORE,
        actor=source,
        targets=(target,),
        source_card=card,
        source_skill=source_skill,
        summary=f"{ctx.player_name(target)} 即将受到伤害",
        payload=request_payload,
        during=resolve,
    )
    return DamageOutcome(
        requested=amount,
        dealt=int(result["dealt"]),
        prevented=bool(result["prevented"]),
        nature=nature,
        target_alive=ctx.is_alive(target),
        health_after=ctx._engine.player(target).health,
    )


def typed_window(event: GameEvent) -> DamageDraft | Damage | None:
    """Adapt an engine window for a typed trigger handler, if applicable."""

    if event.timing == DamageTiming.BEFORE.value:
        return DamageDraft.from_event(event)
    if event.timing == DamageTiming.AFTER.value:
        return Damage.from_event(event)
    return None
