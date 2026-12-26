"""Typed damage settlement over the engine runtime.

Immutable ``DamageProposal`` is the current proposed damage. A ``DamageEditor``
is the sole mutation capability, valid only while the before-window is open.
``Damage`` is an immutable after-window fact. ``DamageOutcome`` separates the
direct HP application from final state after dying/after-trigger settlement.
Its optional ``dying`` carries the typed result returned by the context's
resolver when HP becomes nonpositive; profiles are injected, not hard-coded.

The order is the tested fixture profile, not a claim that all S0.5 official
timing questions are settled. Engine events still transport plain payloads
internally; authors only receive these domain objects.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import TYPE_CHECKING, Any, Protocol

from sgs.contracts.ids import CardEffectId, CardId, PlayerId, SkillId
from sgs.engine.effects import HealthOrigin
from sgs.engine.events import GameEvent
from sgs.engine.state import GameState, ZoneKind

from .context_profiles import settlement_is_closed
from .errors import RuleViolation
from .judgment import Judgment, JudgmentProposal, judgment_window
from .ruleeffects import AfterDamageRecovery, RuleEffectEvent

if TYPE_CHECKING:
    from .context import RuleContext
    from .dying import DyingOutcome


class DamageTiming(StrEnum):
    SETTLEMENT_BEFORE = "damage.settlement.before"
    SETTLEMENT_START = "damage.settlement.start"
    CAUSED = "damage.caused"
    BEFORE = "damage.before"
    RECEIVED = "damage.received"
    PREVENTED = "damage.prevented"
    CAUSED_AFTER = "damage.caused.after"
    AFTER = "damage.after"
    SETTLED = "damage.settled"


_PRE_FINALIZATION_TIMINGS = frozenset(
    {
        DamageTiming.SETTLEMENT_BEFORE.value,
        DamageTiming.SETTLEMENT_START.value,
        DamageTiming.CAUSED.value,
        DamageTiming.BEFORE.value,
        DamageTiming.RECEIVED.value,
    }
)
_AFTER_TIMINGS = frozenset(
    {
        DamageTiming.CAUSED_AFTER.value,
        DamageTiming.AFTER.value,
        DamageTiming.SETTLED.value,
    }
)


class DamageResolver(Protocol):
    """Full damage-resolution profile installed on a runtime.

    A resolver owns the complete candidate damage settlement for one rule set:
    primary modifiers, caps, prevention and follow-up propagation. The base
    :func:`deal_damage` operation remains the lower-level damage settlement
    (before-window, HP application, dying, after-window) used by the resolver
    itself and by low-level infrastructure.
    """

    async def __call__(
        self,
        ctx: RuleContext,
        source: PlayerId | None,
        target: PlayerId,
        amount: int,
        *,
        nature: DamageNature,
        card: CardId | None = None,
        source_skill: SkillId | None = None,
        source_effect: CardEffectId | None = None,
    ) -> DamageOutcome: ...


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


def _payload_source_effect(payload: dict[str, Any]) -> CardEffectId | None:
    raw = payload.get("source_effect")
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, int) or raw <= 0:
        msg = f"damage window has invalid source_effect: {raw!r}"
        raise RuleViolation(msg)
    return CardEffectId(raw)


def _payload_suffix(
    payload: dict[str, Any],
) -> tuple[DamageNature, CardId | None, SkillId | None]:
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


def _payload_stage_fields(payload: dict[str, Any]) -> tuple[str | None, int | None]:
    raw_stage = payload.get("stage")
    if raw_stage is not None and (not isinstance(raw_stage, str) or not raw_stage.strip()):
        msg = f"damage window has invalid stage {raw_stage!r}"
        raise RuleViolation(msg)
    raw_slot = payload.get("slot")
    if raw_slot is not None and (
        isinstance(raw_slot, bool) or not isinstance(raw_slot, int) or raw_slot <= 0
    ):
        msg = f"damage window has invalid slot {raw_slot!r}"
        raise RuleViolation(msg)
    return raw_stage, raw_slot


@dataclass(frozen=True, slots=True)
class DamageProposal:
    """Value snapshot of pending damage; no field can be reassigned."""

    source: PlayerId | None
    target: PlayerId
    amount: int
    nature: DamageNature = DamageNature.NORMAL
    card: CardId | None = None
    source_skill: SkillId | None = None
    source_effect: CardEffectId | None = None
    prevented: bool = False
    stage: str | None = None
    slot: int | None = None

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> DamageProposal:
        amount = _payload_int(payload, "amount")
        if amount < 0:
            msg = f"invalid damage amount {amount!r}"
            raise RuleViolation(msg)
        nature, card, skill = _payload_suffix(payload)
        stage, slot = _payload_stage_fields(payload)
        return cls(
            source=_payload_source(payload),
            target=PlayerId(_payload_int(payload, "target")),
            amount=amount,
            nature=nature,
            card=card,
            source_skill=skill,
            source_effect=_payload_source_effect(payload),
            stage=stage,
            slot=slot,
        )


def living_damage_source(state: GameState, source: PlayerId | None) -> PlayerId | None:
    """A dead source stops being a damage source, even mid-settlement.

    Dying alone is insufficient. The card's user and the damage channel stay
    on the immutable use/effect records.
    """
    if source is None:
        return None
    if source not in state.players:
        raise RuleViolation(f"unknown damage source {source!r}")
    return source if state.players[source].alive else None


def live_damage_snapshot[T: DamageProposal | Damage](state: GameState, fact: T) -> T:
    if fact.source is not None and living_damage_source(state, fact.source) is None:
        return replace(fact, source=None)
    return fact


class DamageEditor:
    """Single write capability for a pending proposal during one open window."""

    __slots__ = ("_event", "_open", "_proposal", "_refresh")

    def __init__(self, event: GameEvent, proposal: DamageProposal) -> None:
        self._event = event
        self._proposal = proposal
        self._open = True
        self._refresh: Callable[[DamageProposal], DamageProposal] | None = None

    def _bind_liveness(self, state: GameState) -> None:
        if self._open and self._refresh is None:
            self._refresh = lambda proposal: live_damage_snapshot(state, proposal)

    @property
    def proposal(self) -> DamageProposal:
        """Current immutable proposal; remains readable after the window closes."""

        return self._proposal if self._refresh is None else self._refresh(self._proposal)

    @property
    def open(self) -> bool:
        return self._open

    def _ensure_open(self) -> None:
        if not self._open:
            msg = "damage window is closed; the proposal can no longer be edited"
            raise RuleViolation(msg)

    def set_amount(self, value: int) -> None:
        self._ensure_open()
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            msg = f"invalid damage amount {value!r}"
            raise RuleViolation(msg)
        self._event.payload["amount"] = value
        self._proposal = replace(self._proposal, amount=value)

    def prevent(self, reason: str = "") -> None:
        self._ensure_open()
        self._event.cancelled = True
        if reason:
            self._event.payload["prevented_by"] = reason
        self._proposal = replace(self._proposal, prevented=True)

    def close(self) -> None:
        """Close edit permission; idempotent and also called by the event scope."""

        self._proposal = self.proposal
        self._refresh = None
        self._open = False


@dataclass(frozen=True, slots=True)
class Damage:
    """Read-only fact visible in the after-damage window."""

    source: PlayerId | None
    target: PlayerId
    amount: int
    nature: DamageNature
    card: CardId | None = None
    source_skill: SkillId | None = None
    source_effect: CardEffectId | None = None
    health_after: int | None = None
    target_alive: bool = True
    stage: str | None = None
    slot: int | None = None

    @classmethod
    def from_event(cls, event: GameEvent) -> Damage:
        payload = event.payload
        amount = _payload_int(payload, "amount")
        nature, card, skill = _payload_suffix(payload)
        health = payload.get("health_after")
        stage, slot = _payload_stage_fields(payload)
        return cls(
            source=_payload_source(payload),
            target=PlayerId(_payload_int(payload, "target")),
            amount=amount,
            nature=nature,
            card=card,
            source_skill=skill,
            source_effect=_payload_source_effect(payload),
            health_after=health if isinstance(health, int) else None,
            target_alive=bool(payload.get("alive", True)),
            stage=stage,
            slot=slot,
        )


DamageWindow = DamageEditor | Damage
WindowContext = DamageEditor | Damage | JudgmentProposal | Judgment | None


@dataclass(frozen=True, slots=True)
class DamageOutcome:
    """Direct damage application separated from final post-resolution state.

    ``dealt`` is the finalized damage value, which may exceed the target's
    current health. Health deduction hides at most the currently present
    health, so ``hp_reduced`` records the actual health points removed (for
    example, a 3-point damage instance against 1 health has ``dealt == 3``
    and ``hp_reduced == 1``). Chain propagation uses that actual reduction.

    ``follow_up`` lists separate damage outcomes initiated by a rule profile
    after this primary damage settled (for example chained elemental
    propagation); the domain operation itself never populates it.
    """

    requested: int
    dealt: int
    prevented: bool
    nature: DamageNature
    hp_before: int
    hp_after_application: int
    hp_after_resolution: int
    alive_after_resolution: bool
    dying: DyingOutcome | None = None
    follow_up: tuple[DamageOutcome, ...] = ()
    hp_reduced: int = 0

    @property
    def health_after(self) -> int:
        """Compatibility alias for ``hp_after_resolution`` (final health)."""

        return self.hp_after_resolution

    @property
    def target_alive(self) -> bool:
        return self.alive_after_resolution


def _damage_payload(
    proposal: DamageProposal,
    *,
    stage: str | None = None,
    slot: int | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "source": None if proposal.source is None else int(proposal.source),
        "target": int(proposal.target),
        "amount": proposal.amount,
        "nature": proposal.nature.value,
        "card": None if proposal.card is None else int(proposal.card),
        "source_skill": None if proposal.source_skill is None else str(proposal.source_skill),
    }
    if proposal.source_effect is not None:
        payload["source_effect"] = int(proposal.source_effect)
    if stage is not None:
        payload["stage"] = stage
    if slot is not None:
        payload["slot"] = slot
    return payload


def _has_observable_stage(engine: Any, timing: str) -> bool:
    checker = getattr(engine.triggers, "has_granted_trigger", None)
    return callable(checker) and bool(checker(timing, engine.state))


async def _dispatch_pre_finalization_stage(
    ctx: RuleContext,
    timing: DamageTiming,
    slot: int,
    proposal: DamageProposal,
) -> DamageProposal:
    """Publish one editable pre-finalization damage stage when observed."""

    engine = ctx._engine
    proposal = live_damage_snapshot(engine.state, proposal)
    if not _has_observable_stage(engine, timing.value):
        return replace(proposal, stage=None, slot=None)
    staged = replace(proposal, stage=timing.value, slot=slot)
    captured = staged

    async def capture(event: GameEvent) -> None:
        nonlocal captured
        window = typed_window(event, state=engine.state)
        if not isinstance(window, DamageEditor):
            msg = f"{timing.value} window is missing its editor"
            raise RuleViolation(msg)
        window.close()
        captured = replace(window.proposal, stage=None, slot=None)

    await engine.dispatch(
        timing.value,
        actor=proposal.source,
        targets=(proposal.target,),
        source_card=proposal.card,
        source_skill=proposal.source_skill,
        summary=(f"{ctx.player_name(proposal.target)} damage {timing.value} slot {slot}"),
        payload=_damage_payload(staged, stage=timing.value, slot=slot),
        during=capture,
    )
    return live_damage_snapshot(engine.state, captured)


def damage_channel_cards(
    state: Any,
    ledger: Any,
    damage: Damage,
) -> tuple[CardId, ...]:
    """Return a damage channel's physical cards that are still obtainable.

    A pending card effect identifies its complete logical card and therefore
    all physical materials of a multi-material conversion. When no card effect
    is supplied, the concrete channel card carried by the damage fact (for
    example a delayed trick in the judge zone) is the channel. Only physical
    cards still in a public channel zone (processing or judge) remain
    obtainable; skill-only and material-less generated damage has no physical
    card channel.
    """

    if not isinstance(damage, Damage):
        msg = "damage_channel_cards needs a Damage fact"
        raise TypeError(msg)
    if damage.source_effect is not None:
        try:
            effect = ledger.effect(damage.source_effect)
            if not ledger.is_pending(effect):
                return ()
            use = ledger.use(effect.use)
        except (ValueError, RuleViolation):
            return ()
        materials = use.logical.materials
    elif damage.card is not None:
        materials = (damage.card,)
    else:
        return ()
    cards: list[CardId] = []
    for card in materials:
        if card not in state.cards:
            continue
        location = state.locations.get(card)
        if location is not None and location.kind in {ZoneKind.PROCESSING, ZoneKind.JUDGE}:
            cards.append(card)
    return tuple(cards)


def validate_damage_request(
    ctx: RuleContext,
    source: PlayerId | None,
    target: PlayerId,
    amount: int,
    *,
    nature: DamageNature = DamageNature.NORMAL,
    card: CardId | None = None,
) -> None:
    """Pure precondition check shared by action availability and execution."""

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


async def deal_damage(
    ctx: RuleContext,
    source: PlayerId | None,
    target: PlayerId,
    amount: int,
    *,
    nature: DamageNature = DamageNature.NORMAL,
    card: CardId | None = None,
    source_skill: SkillId | None = None,
    source_effect: CardEffectId | None = None,
    adjust_amount: (
        Callable[[RuleContext, DamageProposal], Awaitable[DamageProposal]] | None
    ) = None,
    on_stage: (
        Callable[[RuleContext, DamageTiming, int, DamageProposal], Awaitable[DamageProposal]] | None
    ) = None,
    before_health_deduction: (
        Callable[[RuleContext, PlayerId, DamageNature, int], Awaitable[None]] | None
    ) = None,
    finalize_damage: (Callable[[RuleContext, DamageProposal], Awaitable[int]] | None) = None,
) -> DamageOutcome:
    """Resolve one damage instance through the shared damage-event windows.

    The canonical order is: ``damage.settlement.before`` slots 1/2 (with the
    profile's ``adjust_amount`` hook after slot 1), ``damage.settlement.start``
    slots 1/2/3, the legacy editable ``damage.before`` compatibility window,
    ``damage.caused`` slots 1/2, ``damage.received`` slots 1/2/3, finalization
    and the ``damage.finalized`` rule-event signal, bounded HP deduction with
    dying insertion, ``damage.caused.after``, ``damage.after`` (received-after)
    and ``damage.settled``. New numbered windows are published only while a
    living grant declares that timing; ``damage.before`` and ``damage.after``
    retain their established always-published contract. ``on_stage`` lets the
    profile apply equipment effects after author triggers at that stage.
    ``finalize_damage`` remains available as a post-received-stage hook and
    ``before_health_deduction`` runs after finalization and before HP loss.
    """

    validate_damage_request(ctx, source, target, amount, nature=nature, card=card)
    engine = ctx._engine
    if settlement_is_closed(engine):
        msg = "damage settlement is closed after game termination"
        raise RuleViolation(msg)

    def live_source() -> PlayerId | None:
        return living_damage_source(engine.state, source)

    hp_before = engine.player(target).health
    applied = {
        "dealt": 0,
        "prevented": False,
        "hp_before": hp_before,
        "hp_after_application": hp_before,
        "hp_reduced": 0,
    }
    dying_outcome: DyingOutcome | None = None
    proposal = DamageProposal(
        source=live_source(),
        target=target,
        amount=amount,
        nature=nature,
        card=card,
        source_skill=source_skill,
        source_effect=source_effect,
    )

    def require_proposal(value: Any, label: str) -> DamageProposal:
        if not isinstance(value, DamageProposal):
            msg = f"{label} returned {type(value).__name__}, expected DamageProposal"
            raise RuleViolation(msg)
        if isinstance(value.amount, bool) or not isinstance(value.amount, int) or value.amount < 0:
            msg = f"{label} returned invalid damage amount {value.amount!r}"
            raise RuleViolation(msg)
        return live_damage_snapshot(engine.state, replace(value, stage=None, slot=None))

    async def finish_prevented(current: DamageProposal) -> None:
        if source_effect is not None:
            await ctx.signal_rule_event(
                RuleEffectEvent("damage.prevented", subject=target, card_effect=source_effect)
            )
        applied["prevented"] = True
        await engine.dispatch(
            DamageTiming.PREVENTED,
            actor=live_source(),
            targets=(target,),
            source_card=card,
            source_skill=source_skill,
            summary=f"{ctx.player_name(target)} 防止了伤害",
            payload={
                "target": int(target),
                "amount": current.amount,
                "nature": current.nature.value,
            },
        )

    def build_outcome() -> DamageOutcome:
        return DamageOutcome(
            requested=amount,
            dealt=int(applied["dealt"]),
            prevented=bool(applied["prevented"]),
            nature=nature,
            hp_before=int(applied["hp_before"]),
            hp_after_application=int(applied["hp_after_application"]),
            hp_after_resolution=engine.player(target).health,
            alive_after_resolution=ctx.is_alive(target),
            dying=dying_outcome,
            hp_reduced=int(applied["hp_reduced"]),
        )

    proposal = await _dispatch_pre_finalization_stage(
        ctx, DamageTiming.SETTLEMENT_BEFORE, 1, proposal
    )
    if not proposal.prevented and adjust_amount is not None:
        proposal = require_proposal(await adjust_amount(ctx, proposal), "damage amount adjuster")
    if not proposal.prevented:
        proposal = await _dispatch_pre_finalization_stage(
            ctx, DamageTiming.SETTLEMENT_BEFORE, 2, proposal
        )
    for slot in (1, 2, 3):
        if proposal.prevented:
            break
        proposal = await _dispatch_pre_finalization_stage(
            ctx, DamageTiming.SETTLEMENT_START, slot, proposal
        )
    if proposal.prevented:
        await finish_prevented(proposal)
        return build_outcome()

    async def resolve(event: GameEvent) -> None:
        nonlocal dying_outcome
        # Reuse the instance handed to before-window listeners: it carries their edits.
        window = typed_window(event, state=engine.state)
        if not isinstance(window, DamageEditor):
            msg = "damage.before window is missing its editor"
            raise RuleViolation(msg)
        window.close()  # all before-window listeners ran; core settlement is now read-only
        health_after_window = engine.player(target).health
        applied["hp_before"] = health_after_window
        applied["hp_after_application"] = health_after_window
        current = window.proposal
        if current.prevented:
            await finish_prevented(current)
            return
        for slot in (1, 2):
            if current.prevented:
                break
            current = await _dispatch_pre_finalization_stage(
                ctx, DamageTiming.CAUSED, slot, current
            )
            if current.prevented:
                break
            if on_stage is not None:
                current = require_proposal(
                    await on_stage(ctx, DamageTiming.CAUSED, slot, current),
                    "damage caused-stage hook",
                )
        for slot in (1, 2, 3):
            if current.prevented:
                break
            current = await _dispatch_pre_finalization_stage(
                ctx, DamageTiming.RECEIVED, slot, current
            )
            if current.prevented:
                break
            if on_stage is not None:
                current = require_proposal(
                    await on_stage(ctx, DamageTiming.RECEIVED, slot, current),
                    "damage received-stage hook",
                )
        if current.prevented:
            await finish_prevented(current)
            return
        if finalize_damage is not None:
            finalized = await finalize_damage(ctx, current)
            if isinstance(finalized, bool) or not isinstance(finalized, int) or finalized < 0:
                msg = f"damage finalizer returned invalid amount {finalized!r}"
                raise RuleViolation(msg)
            actual = finalized
        else:
            actual = current.amount
        if source_effect is not None:
            await ctx.signal_rule_event(
                RuleEffectEvent("damage.finalized", subject=target, card_effect=source_effect)
            )
        if actual == 0:
            return
        if before_health_deduction is not None:
            await before_health_deduction(ctx, target, current.nature, actual)
        applied["dealt"] = actual
        health_before_deduction = engine.player(target).health
        applied["hp_before"] = health_before_deduction
        # Historical baseline J and footnote 31: damage may have a final value
        # larger than current health, but HP deduction hides at most the
        # currently exposed magatama, flooring the resulting health at zero.
        # Historical baseline H: a target that died during an earlier damage
        # window still receives the remaining timings, but a dead character no
        # longer deducts health or enters a fresh dying flow.
        health_reduced = (
            min(actual, max(0, health_before_deduction)) if engine.player(target).alive else 0
        )
        if health_reduced > 0:
            await engine.change_health_effect(
                target,
                -health_reduced,
                reason="受到伤害",
                source=HealthOrigin(source_skill, card_effect=source_effect),
            )
        applied["hp_reduced"] = health_reduced
        applied["hp_after_application"] = engine.player(target).health
        event.payload["health_after"] = applied["hp_after_application"]
        if engine.player(target).alive and engine.player(target).health <= 0:
            dying_outcome = await ctx.resolve_dying(target, live_source())

        def after_payload() -> dict[str, Any]:
            payload: dict[str, Any] = {
                "source": live_source(),
                "target": int(target),
                "amount": actual,
                "nature": current.nature.value,
                "card": None if card is None else int(card),
                "source_skill": None if source_skill is None else str(source_skill),
                # This timing is after HP deduction and dying resolution, so
                # the observed health is the post-dying state, not the
                # intermediate zero before a rescue.
                "health_after": engine.player(target).health,
                "alive": engine.player(target).alive,
            }
            if source_effect is not None:
                payload["source_effect"] = int(source_effect)
            return payload

        if _has_observable_stage(engine, DamageTiming.CAUSED_AFTER.value):
            caused_payload = after_payload()
            caused_payload["stage"] = DamageTiming.CAUSED_AFTER.value
            await engine.dispatch(
                DamageTiming.CAUSED_AFTER,
                actor=live_source(),
                targets=(target,),
                source_card=card,
                source_skill=source_skill,
                summary=f"{ctx.player_name(target)} 受到伤害后（来源）",
                payload=caused_payload,
            )
        await engine.dispatch(
            DamageTiming.AFTER,
            actor=live_source(),
            targets=(target,),
            source_card=card,
            source_skill=source_skill,
            summary=f"{ctx.player_name(target)} 受到 {actual} 点伤害",
            payload=after_payload(),
        )
        damage_fact = Damage(
            source=live_source(),
            target=target,
            amount=actual,
            nature=current.nature,
            card=card,
            source_skill=source_skill,
            source_effect=source_effect,
            health_after=engine.player(target).health,
            target_alive=engine.player(target).alive,
        )
        await _apply_after_damage_recoveries(ctx, damage_fact)
        if _has_observable_stage(engine, DamageTiming.SETTLED.value):
            settled_payload = after_payload()
            settled_payload["stage"] = DamageTiming.SETTLED.value
            await engine.dispatch(
                DamageTiming.SETTLED,
                actor=live_source(),
                targets=(target,),
                source_card=card,
                source_skill=source_skill,
                summary=f"{ctx.player_name(target)} 伤害结算结束",
                payload=settled_payload,
            )

    with ctx._resolution_ledger().frame("damage"):
        await engine.dispatch(
            DamageTiming.BEFORE,
            actor=live_source(),
            targets=(target,),
            source_card=card,
            source_skill=source_skill,
            summary=f"{ctx.player_name(target)} 即将受到伤害",
            payload=_damage_payload(proposal),
            during=resolve,
        )
        return build_outcome()


def typed_window(event: GameEvent, *, state: GameState | None = None) -> WindowContext:
    """Return the reusable typed value for a supported rule window, if any."""

    if event.timing in _PRE_FINALIZATION_TIMINGS:
        if event.context is None:
            event.context = DamageEditor(event, DamageProposal.from_payload(event.payload))
        if not isinstance(event.context, DamageEditor):
            msg = f"{event.timing} event has an incompatible domain context"
            raise RuleViolation(msg)
        if state is not None:
            event.context._bind_liveness(state)
        return event.context
    if event.timing in _AFTER_TIMINGS:
        fact = Damage.from_event(event)
        return fact if state is None else live_damage_snapshot(state, fact)
    return judgment_window(event)


def _skill_from_rule_effect_source(source: str) -> SkillId | None:
    """Recover the originating skill id from canonical ``skill:`` sources."""

    if not source.startswith("skill:"):
        return None
    marker = source.find("#")
    raw = source[len("skill:") :] if marker < 0 else source[len("skill:") : marker]
    if not raw.strip():
        return None
    return SkillId(raw)


async def _apply_after_damage_recoveries(ctx: RuleContext, damage: Damage) -> None:
    """Consume and apply matching after-damage recovery rule effects."""

    engine = ctx._engine
    matches = ctx.rule_effects.after_damage_recoveries(subject=damage.target, damage=damage)
    # All matching one-shots belong to this damage fact. Healing the first
    # recipient can dispatch another damage window before the next recovery.
    for effect in matches:
        if isinstance(effect.modifier, AfterDamageRecovery) and effect.modifier.one_shot:
            await ctx.revoke_rule_effect(effect)
    for effect in matches:
        modifier = effect.modifier
        if not isinstance(modifier, AfterDamageRecovery):
            continue
        if not modifier.one_shot and not ctx.rule_effects.is_active(effect):
            continue
        player = engine.player(damage.target)
        if not player.alive or player.health >= player.max_health:
            continue
        amount = damage.amount if modifier.amount is None else modifier.amount
        if amount <= 0:
            continue
        await ctx.recover_health(
            damage.target,
            amount,
            reason=modifier.reason or "受到伤害后回复体力",
            actor=effect.source_owner,
            origin=HealthOrigin(
                _skill_from_rule_effect_source(str(effect.source)), rule_effect=effect.id
            ),
        )
