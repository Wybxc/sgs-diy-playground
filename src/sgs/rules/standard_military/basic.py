"""Production execution slice for play-phase basic cards on the target deck.

This module is a rule-layer implementation, not part of the simulation
prototype and not an admission claim. It deliberately implements only the
rules below and rejects any table state or request outside them:

* a living player in their own entered ``play`` phase may use a physical
  ``杀``/``火杀``/``雷杀`` from hand against one other living player at base
  seat distance one. All three faces share one use per turn in this slice; no
  weapon, skill or converted card can alter that limit. The face selects the
  typed damage nature and requests one base damage, or two after method-1
  ``酒``. Only an actual physical ``闪`` played from the target's hand avoids
  it; target policy may decline. Otherwise typed damage is settled through the
  domain operation and the Slash is discarded. Lethal damage enters the
  production dying slice in ``dying.py``: successive physical 桃 or dying-self
  酒 method-2 rescues may restore health, otherwise confirmed death runs the
  shared low-level cleanup;
* method-1 ``酒`` and play-phase ``桃`` as described by the normalized
  ``sn=121`` specification follow the same commit-first path. Wine may be used
  once per turn and arms this turn's next committed Slash, even if that Slash
  is evaded. Peach requires a living wounded user and heals one.

Every effective card enters ``processing`` through the shared ``CommitCard``
operation and leaves for ``discard`` only when its own flow settles. No card
is moved or usage recorded when a pre-use legality check rejects. The slice
is intentionally closed over unimplemented rules: equipment or judgment-zone
cards, any granted skills, pending processing cards, converted uses, other
cards and multi-target responses are rejected. Dying skills, identity rewards
and victory windows are not part of the rescue slice. Those restrictions make
the narrow behavior executable and testable; they do not freeze S0 or count as
coverage of any complete card obligation.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from sgs.contracts.choice import ChoiceOption, Optional, Options
from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import (
    CardOperation,
    CommittedCard,
    DamageNature,
    DamageOutcome,
    RecoveryOutcome,
    RuleContext,
    RuleViolation,
)
from sgs.rules.domain.cards import describe

from .dying import resolve_basic_dying

SLASH = "杀"
FIRE_SLASH = "火杀"
THUNDER_SLASH = "雷杀"
EVADE = "闪"
PEACH = "桃"
WINE = "酒"
SLASH_FACES = frozenset((SLASH, FIRE_SLASH, THUNDER_SLASH))
USAGE_NAMESPACE = "standard_military.basic.rules"
SLASH_LIMIT = 1
WINE_LIMIT = 1

_SLASH_NATURE = {
    SLASH: DamageNature.NORMAL,
    FIRE_SLASH: DamageNature.FIRE,
    THUNDER_SLASH: DamageNature.THUNDER,
}


class BasicRuleViolation(RuleViolation):
    """The requested basic-card use is illegal or outside this implemented slice."""


class BasicUseStatus(StrEnum):
    DAMAGED = "damaged"
    EVADED = "evaded"
    RECOVERED = "recovered"
    WINE_ARMED = "wine_armed"


@dataclass(frozen=True, slots=True)
class BasicUseOutcome:
    """Typed observation of one completed play-phase basic use.

    ``committed`` is the effective card's shared commitment. ``response`` is
    the target's separately committed physical Evade when one was played.
    ``damage`` or ``recovery`` is present for the corresponding outcome.
    ``wine_bonus`` reports the points supplied by method-1 Wine: one on the
    arming use and on the next Slash that consumed it (even when evaded),
    otherwise zero. These are observations of this slice, not extra events.
    """

    status: BasicUseStatus
    user: PlayerId
    targets: tuple[PlayerId, ...]
    committed: CommittedCard
    damage: DamageOutcome | None = None
    recovery: RecoveryOutcome | None = None
    response: CommittedCard | None = None
    wine_bonus: int = 0


def seat_distance(state: GameState, source: PlayerId, target: PlayerId) -> int:
    """Return unmodified living-seat circular distance for two distinct players.

    Seats are ordered by their stable seat number. Dead players are absent from
    the circle. This is the base distance used by this slice, with no mounts,
    skills, range modifiers or other corrections.
    """

    for player in (source, target):
        member = state.players.get(player)
        if member is None or not member.alive:
            msg = f"distance needs two living players, got {player!r}"
            raise BasicRuleViolation(msg)
    if source == target:
        msg = "distance from a player to themself is undefined"
        raise BasicRuleViolation(msg)
    circle = tuple(
        player.id
        for player in sorted(state.players.values(), key=lambda item: item.seat)
        if player.alive
    )
    positions = {player: index for index, player in enumerate(circle)}
    difference = abs(positions[source] - positions[target])
    return min(difference, len(circle) - difference)


class BasicCardRules:
    """Execute only the documented play-phase basic slice on one runtime.

    The object holds no shadow game state: every query and mutation goes
    through the runtime, ``RuleContext``, and the shared commitment kernel.
    Use counts live in engine marks scoped by player, turn id and rule key.
    Callers must not concurrently run two actions for the same runtime.
    """

    def __init__(self, runtime: GameRuntime) -> None:
        if not isinstance(runtime, GameRuntime):
            msg = "BasicCardRules needs a GameRuntime"
            raise TypeError(msg)
        self.runtime = runtime
        self.context = RuleContext(runtime, dying=resolve_basic_dying)

    @property
    def _state(self) -> GameState:
        return self.runtime.state

    def _require_supported_table(self) -> None:
        state = self._state
        if state.current_player is None:
            msg = "basic-card use requires an entered play phase"
            raise BasicRuleViolation(msg)
        if any(player.skills for player in state.players.values()):
            msg = "this basic-only slice does not execute granted skills"
            raise BasicRuleViolation(msg)
        if state.cards_in(ZoneRef(ZoneKind.PROCESSING)):
            msg = "processing is not empty; an earlier paid commitment has not settled"
            raise BasicRuleViolation(msg)
        for player in state.players:
            for kind in (ZoneKind.EQUIPMENT, ZoneKind.JUDGE, ZoneKind.REMOVED):
                if state.cards_in(ZoneRef(kind, player)):
                    msg = (
                        "this basic-only slice does not implement equipment, judgment-area "
                        "or removed-zone card behavior"
                    )
                    raise BasicRuleViolation(msg)

    def _require_play_card(self, user: PlayerId, card: CardId, allowed: frozenset[str]) -> str:
        state = self._state
        actor = state.players.get(user)
        if actor is None or not actor.alive or actor.health <= 0:
            msg = "only a living player with positive health may use a card"
            raise BasicRuleViolation(msg)
        if state.current_player != user or state.current_phase != "play":
            msg = "basic-card play use requires the user's own entered play phase"
            raise BasicRuleViolation(msg)
        if isinstance(card, bool) or not isinstance(card, int) or card not in state.cards:
            msg = f"unknown physical card {card!r}"
            raise BasicRuleViolation(msg)
        if card not in state.hand(user):
            msg = "the physical card is not in the user's hand"
            raise BasicRuleViolation(msg)
        name = state.cards[card].name
        if name not in allowed:
            msg = f"this use does not accept the physical card face {name!r}"
            raise BasicRuleViolation(msg)
        return name

    def _mark(self, user: PlayerId, key: str) -> int:
        return self.runtime.mark(user, USAGE_NAMESPACE, f"{key}:{self._state.turn_number}:{user}")

    def _set_mark(self, user: PlayerId, key: str, value: int) -> None:
        self.runtime.set_mark(
            user, USAGE_NAMESPACE, f"{key}:{self._state.turn_number}:{user}", value
        )

    async def _discard(self, card: CardId, user: PlayerId, *, summary: str) -> None:
        await self.runtime.move_cards(
            (card,),
            ZoneRef(ZoneKind.DISCARD),
            reason=f"standard_military.basic/{summary}",
            actor=user,
        )

    async def use_slash(self, user: PlayerId, card: CardId, target: PlayerId) -> BasicUseOutcome:
        """Commit and settle one physical Slash against one adjacent living target.

        Base damage is one, plus one if this user armed method-1 Wine earlier in
        this turn. The limit is one Slash use per user per turn for all faces.
        Lethal damage invokes the injected production dying slice through the
        typed damage domain operation.
        """

        self._require_supported_table()
        face = self._require_play_card(user, card, SLASH_FACES)
        state = self._state
        target_state = state.players.get(target)
        if target_state is None or not target_state.alive or target_state.health <= 0:
            msg = "Slash target must be another living player with positive health"
            raise BasicRuleViolation(msg)
        if target == user:
            msg = "Slash target must be another living player with positive health"
            raise BasicRuleViolation(msg)
        if seat_distance(state, user, target) > 1:
            msg = "target is outside the base attack range one of this slice"
            raise BasicRuleViolation(msg)
        if self._mark(user, "slash_used") >= SLASH_LIMIT:
            msg = "this player has already used a Slash this turn"
            raise BasicRuleViolation(msg)

        wine_bonus = 1 if self._mark(user, "wine_pending") == self._state.turn_number + 1 else 0
        amount = 1 + wine_bonus
        nature = _SLASH_NATURE[face]
        committed = await self.context.commit_card(
            user,
            face,
            (card,),
            reason=f"standard_military.basic/use-Slash:{face}",
        )
        # The use is committed once the shared kernel moved it. No decision or
        # user-code callback occurs between that result and charging this slice's
        # accounting; a rejected command above has charged nothing.
        self._set_mark(user, "slash_used", self._mark(user, "slash_used") + 1)
        if wine_bonus:
            self._set_mark(user, "wine_pending", 0)

        evades = tuple(option for option in state.hand(target) if state.cards[option].name == EVADE)
        chosen: CardId | None = None
        if evades:
            options = tuple(
                ChoiceOption(f"打出{describe(state.cards[option])}", option) for option in evades
            )
            chosen = await self.context.choose(
                target,
                Optional(
                    "是否打出一张【闪】抵消此【杀】？",
                    Options("请选择要打出的【闪】", options),
                ),
                reason="standard_military.basic/evade",
            )
        if chosen is not None:
            response = await self.context.commit_card(
                target,
                EVADE,
                (chosen,),
                operation=CardOperation.PLAY,
                reason="standard_military.basic/play-Evade",
            )
            await self._discard(chosen, target, summary="Evade settled to discard")
            await self._discard(card, user, summary="Slash evaded and settled to discard")
            return BasicUseOutcome(
                BasicUseStatus.EVADED,
                user,
                (target,),
                committed,
                response=response,
                wine_bonus=wine_bonus,
            )

        damage = await self.context.damage(user, target, amount, nature=nature, card=card)
        await self._discard(card, user, summary="Slash damage settled; card to discard")
        return BasicUseOutcome(
            BasicUseStatus.DAMAGED,
            user,
            (target,),
            committed,
            damage=damage,
            wine_bonus=wine_bonus,
        )

    async def use_wine(self, user: PlayerId, card: CardId) -> BasicUseOutcome:
        """Use physical Wine method 1 once per turn and arm the next Slash."""

        self._require_supported_table()
        self._require_play_card(user, card, frozenset((WINE,)))
        if self._mark(user, "wine_used") >= WINE_LIMIT:
            msg = "this player has already used Wine method 1 this turn"
            raise BasicRuleViolation(msg)
        committed = await self.context.commit_card(
            user,
            WINE,
            (card,),
            reason="standard_military.basic/use-Wine",
        )
        self._set_mark(user, "wine_used", self._mark(user, "wine_used") + 1)
        self._set_mark(user, "wine_pending", self._state.turn_number + 1)
        await self._discard(card, user, summary="Wine used; next Slash base damage +1")
        return BasicUseOutcome(
            BasicUseStatus.WINE_ARMED,
            user,
            (user,),
            committed,
            wine_bonus=1,
        )

    async def use_peach(self, user: PlayerId, card: CardId) -> BasicUseOutcome:
        """Use physical Peach on the wounded living user in their own play phase."""

        self._require_supported_table()
        self._require_play_card(user, card, frozenset((PEACH,)))
        player = self._state.players[user]
        if player.health >= player.max_health:
            msg = "play-phase Peach requires a wounded user"
            raise BasicRuleViolation(msg)
        committed = await self.context.commit_card(
            user,
            PEACH,
            (card,),
            reason="standard_military.basic/use-Peach",
        )
        recovery = await self.context.recover_health(
            user, 1, reason="standard_military.basic/Peach recovery", actor=user
        )
        await self._discard(card, user, summary="Peach recovery settled; card to discard")
        return BasicUseOutcome(
            BasicUseStatus.RECOVERED,
            user,
            (user,),
            committed,
            recovery=recovery,
        )


__all__ = [
    "EVADE",
    "FIRE_SLASH",
    "PEACH",
    "SLASH",
    "SLASH_FACES",
    "SLASH_LIMIT",
    "THUNDER_SLASH",
    "USAGE_NAMESPACE",
    "WINE",
    "WINE_LIMIT",
    "BasicCardRules",
    "BasicRuleViolation",
    "BasicUseOutcome",
    "BasicUseStatus",
    "seat_distance",
]
