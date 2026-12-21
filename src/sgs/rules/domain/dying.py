"""Typed dying outcomes and the non-official fixture rescue profile.

``DyingOutcome``/``DyingRescue`` describe entry, committed rescue cards and the
final state. ``RuleContext.resolve_dying`` may delegate to an explicitly
injected ``DyingResolver`` profile; without one it uses ``resolve_dying`` here,
which is still the fixture's simplified order and is not frozen official rules.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol

from sgs.contracts.choice import ChoiceOption, Optional, Options
from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.state import ZoneKind, ZoneRef

from .cards import describe
from .context_profiles import settlement_is_closed
from .errors import RuleViolation
from .recovery import use_mend

if TYPE_CHECKING:
    from .carduse import CardEffect, CardUse
    from .context import RuleContext
    from .recovery import RecoveryOutcome

DISCARD = ZoneRef(ZoneKind.DISCARD)
DYING_PROMPT = "是否对濒死的{name}使用【桃】？"
DYING_ENTER_EVENT = "dying.enter"
DYING_AFTER_ENTER_EVENT = "dying.after_enter"
DYING_RESPONSE_EVENT = "dying.response"
DYING_SETTLED_EVENT = "dying.settled"
DEATH_TIME_EVENT = "death.time"
DEATH_BEFORE_LEAVE_EVENT = "death.before_leave"
DEATH_AFTER_EVENT = "death"


@dataclass(frozen=True, slots=True)
class DyingRescue:
    """One committed rescue card and the bounded recovery it produced.

    Production rule profiles may record the rescue card's ``use`` and
    ``effect`` identities when they settle the rescue as a full card use;
    fixture profiles and older callers leave them as ``None``. ``card`` is the
    first (and for a physical card only) material for compatibility;
    ``additional_materials`` retains any further converted-card materials and
    ``materials`` exposes the complete committed tuple.
    """

    rescuer: PlayerId
    card: CardId
    recovery: RecoveryOutcome
    use: CardUse | None = None
    effect: CardEffect | None = None
    additional_materials: tuple[CardId, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.additional_materials, tuple):
            msg = "dying rescue additional_materials must be a tuple"
            raise ValueError(msg)
        if any(
            isinstance(card, bool) or not isinstance(card, int)
            for card in self.additional_materials
        ):
            msg = "dying rescue additional materials must be card ids"
            raise ValueError(msg)
        all_materials = (self.card, *self.additional_materials)
        if len(set(all_materials)) != len(all_materials):
            msg = "a dying rescue cannot repeat a physical material"
            raise ValueError(msg)

    @property
    def materials(self) -> tuple[CardId, ...]:
        """All physical materials committed for this rescue, in commit order."""

        return (self.card, *self.additional_materials)


@dataclass(frozen=True, slots=True)
class DyingOutcome:
    """Typed entry and final result of one dying settlement.

    ``entered_at_health`` is the nonpositive health on entry. ``rescues`` lists
    committed cards in order. ``died`` is authoritative even when a profile
    leaves a dead target's health at or below zero; it does not by itself assert
    any official order, eligible rescuer, reward, or terminal rule.
    ``aborted_by_terminal`` is true only when terminal settlement closure
    interrupted dying before a living target at nonpositive health could be
    rescued or confirmed dead.
    """

    target: PlayerId
    source: PlayerId | None
    entered_at_health: int
    rescues: tuple[DyingRescue, ...]
    died: bool
    health_after: int
    aborted_by_terminal: bool = False

    @property
    def rescued(self) -> bool:
        return not self.died and self.health_after > 0


class DyingResolver(Protocol):
    """Rule-profile hook called when damage leaves a target at nonpositive health.

    The callable is trusted rule code and receives the domain context through
    which choices, card movement and recovery can be requested. The default
    domain resolver is the nonofficial fixture order. A profile must return
    after the target is rescued or has died.
    """

    async def __call__(
        self, ctx: RuleContext, target: PlayerId, source: PlayerId | None
    ) -> DyingOutcome: ...


@dataclass(frozen=True, slots=True)
class DirectDeathOutcome:
    """Result of an unrescuable direct death such as maximum health reaching zero."""

    target: PlayerId
    reason: str
    died: bool
    aborted_by_terminal: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.reason, str) or not self.reason.strip():
            raise ValueError("direct death needs a non-empty reason")


class DirectDeathResolver(Protocol):
    """Trusted profile hook for an unrescuable death without a dying window."""

    async def __call__(
        self, ctx: RuleContext, target: PlayerId, reason: str
    ) -> DirectDeathOutcome: ...


def _dying_choice(options: tuple[ChoiceOption[CardId], ...], name: str) -> Any:
    return Optional(
        DYING_PROMPT.format(name=name),
        Options("选择要使用的【桃】", options),
    )


async def resolve_dying(
    ctx: RuleContext, target: PlayerId, source: PlayerId | None
) -> DyingOutcome:
    """Resolve the nonofficial fixture rescue profile and return its outcome."""

    engine = ctx._engine
    state = engine.state
    if settlement_is_closed(engine):
        return DyingOutcome(
            target,
            source,
            state.players[target].health,
            (),
            died=not state.players[target].alive,
            health_after=state.players[target].health,
            aborted_by_terminal=state.players[target].alive and state.players[target].health <= 0,
        )
    entered_at = state.players[target].health
    rescues: list[DyingRescue] = []
    await engine.dispatch(
        "dying.enter",
        actor=source,
        targets=(target,),
        summary=f"{state.players[target].name} 濒死",
        payload={"target": int(target), "health": state.players[target].health},
    )
    while state.players[target].alive and state.players[target].health <= 0:
        healed_in_pass = False
        order = [target, *(pid for pid in state.players if pid != target)]
        for rescuer in order:
            if state.players[target].health > 0:
                break
            if not state.players[rescuer].alive:
                continue
            mends = tuple(card for card in state.hand(rescuer) if state.cards[card].name == "桃")
            if not mends:
                continue
            options = tuple(ChoiceOption(describe(state.cards[card]), card) for card in mends)
            chosen = await engine.choose(
                rescuer,
                _dying_choice(options, state.players[target].name),
                reason="dying_rescue",
            )
            if chosen is None:
                continue
            if chosen not in state.hand(rescuer) or state.cards[chosen].name != "桃":
                msg = "rescue card is no longer a 桃 in hand"
                raise RuleViolation(msg)
            recovery = await use_mend(ctx, rescuer, target, (chosen,), reason="濒死救援")
            if recovery is None:
                msg = "a dying target must actually recover from a rescue Peach"
                raise RuleViolation(msg)
            rescues.append(DyingRescue(rescuer, chosen, recovery))
            healed_in_pass = True
        if state.players[target].health > 0:
            return DyingOutcome(
                target,
                source,
                entered_at,
                tuple(rescues),
                died=False,
                health_after=state.players[target].health,
            )
        if not healed_in_pass:
            break

    if state.players[target].alive:
        await die(ctx, target, source)
    return DyingOutcome(
        target,
        source,
        entered_at,
        tuple(rescues),
        died=not state.players[target].alive,
        health_after=state.players[target].health,
        aborted_by_terminal=(state.players[target].alive and state.players[target].health <= 0),
    )


async def resolve_direct_death(
    ctx: RuleContext, target: PlayerId, reason: str
) -> DirectDeathOutcome:
    """Resolve an unrescuable death through the shared low-level cleanup."""

    engine = ctx._engine
    state = engine.state
    if target not in state.players:
        msg = f"direct death needs a known target, got {target!r}"
        raise RuleViolation(msg)
    if not isinstance(reason, str) or not reason.strip():
        msg = "direct death needs a non-empty reason"
        raise RuleViolation(msg)
    player = state.players[target]
    if settlement_is_closed(engine):
        return DirectDeathOutcome(
            target,
            reason,
            died=not player.alive,
            aborted_by_terminal=player.alive,
        )
    if not player.alive:
        return DirectDeathOutcome(target, reason, died=True)
    if player.max_health > 0 or player.health > 0:
        msg = "direct death requires nonpositive current and maximum health"
        raise RuleViolation(msg)
    await die(ctx, target, None)
    return DirectDeathOutcome(target, reason, died=not state.players[target].alive)


async def die(
    ctx: RuleContext,
    target: PlayerId,
    source: PlayerId | None,
    *,
    before_cleanup: (
        Callable[[RuleContext, PlayerId, PlayerId | None], Awaitable[bool]] | None
    ) = None,
    after_cleanup: (
        Callable[[RuleContext, PlayerId, PlayerId | None], Awaitable[None]] | None
    ) = None,
) -> None:
    """Shared death flow: mark dead, run death-stage windows, clean up, publish ``death``.

    Hand, equipment and judgment-area cards leave in one batch (the production
    delayed-trick slice keeps its judge-zone cards here). At the same
    leave-field step, marks owned by the dead player and marks other players
    received from activating that dead player's skills are cleared. Core
    status marks without an author-provided source remain untouched unless
    owned by the dead player. This does not decide when death is confirmed or
    apply identity rewards or victory. A production mode may pass
    ``before_cleanup`` after the player is marked dead; returning ``False``
    means that flow terminated (for example immediate identity victory), so
    leave-field cleanup and the ``death`` event do not run. Otherwise the
    ``death.time`` and ``death.before_leave`` public windows run before
    cleanup; each permits only this deceased character's grant to participate
    for that event while living characters keep the ordinary seat order, and
    nested events get no dead-owner allowance. ``after_cleanup`` runs after
    the one-batch card discard and mark cleanup but before the shared
    ``death`` (death-after) event, allowing mode consequences to finish
    before that fact is published. An exception from either hook propagates
    and leaves the later stages unpublished.
    """

    engine = ctx._engine
    state = engine.state
    if settlement_is_closed(engine):
        msg = "death settlement is closed after game termination"
        raise RuleViolation(msg)
    if state.players[target].health > 0:
        await engine.change_health_effect(
            target,
            -state.players[target].health,
            reason="死亡流程将体力改为0",
        )
    await engine.set_alive_effect(target, False, reason="角色死亡")
    if before_cleanup is not None and not await before_cleanup(ctx, target, source):
        return
    death_payload = {
        "target": int(target),
        "source": None if source is None else int(source),
    }
    await engine.dispatch(
        DEATH_TIME_EVENT,
        actor=source,
        targets=(target,),
        summary=f"{state.players[target].name} 死亡时",
        payload=death_payload,
        dead_owner_opportunity=target,
    )
    await engine.dispatch(
        DEATH_BEFORE_LEAVE_EVENT,
        actor=source,
        targets=(target,),
        summary=f"{state.players[target].name} 离场前",
        payload=death_payload,
        dead_owner_opportunity=target,
    )
    held = (
        *state.hand(target),
        *state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, target)),
        *state.cards_in(ZoneRef(ZoneKind.JUDGE, target)),
    )
    if held:
        await engine.move_cards(
            held,
            DISCARD,
            reason="死亡角色弃置手牌、装备区与判定区牌",
            actor=None,
            placement="append",
        )
    for (owner, namespace, name), value in tuple(state.marks.items()):
        mark_source = state.mark_sources.get((owner, namespace, name))
        from_dead_skill = mark_source is not None and mark_source.actor == target
        if value and (owner == target or from_dead_skill):
            await engine.set_mark_effect(owner, namespace, name, 0)
    if after_cleanup is not None:
        await after_cleanup(ctx, target, source)
    await engine.dispatch(
        DEATH_AFTER_EVENT,
        actor=source,
        targets=(target,),
        summary=f"{state.players[target].name} 死亡",
        payload=death_payload,
    )
