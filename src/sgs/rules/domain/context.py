"""Three-Kingdoms-Kill domain operations offered to trusted rule authors.

A ``RuleContext`` is a short-lived view over one ``GameRuntime``. Skills and
cards call its operations instead of manipulating the runtime, effect handler,
zones, or event payloads directly. The engine remains unaware of this domain
layer. State may only change through the operations below; ``_engine`` is an
internal escape hatch for other modules of this domain package and is not part
of the authoring API.

This is the first controlled facade over the non-official fixture profile. It
centralizes the operations used by the existing four generals; official rules
and richer action semantics will extend it behind the same boundary.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from sgs.contracts.choice import Choice, ChoiceOption, Options, Subset
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.engine.state import Card, ZoneKind, ZoneRef

from .cards import describe
from .errors import RuleViolation

if TYPE_CHECKING:
    from sgs.engine.runtime import GameRuntime

    from .damage import DamageNature, DamageOutcome


class RuleContext:
    """Domain operations bound to one running game, not a second game state."""

    __slots__ = ("_engine",)

    def __init__(self, runtime: GameRuntime) -> None:
        self._engine = runtime

    @classmethod
    def wrap(cls, runtime: GameRuntime | RuleContext) -> RuleContext:
        """Return the existing context or bind one to an engine runtime."""

        if isinstance(runtime, RuleContext):
            return runtime
        return RuleContext(runtime)

    # -- read-only queries ----------------------------------------------

    @property
    def current_player(self) -> PlayerId | None:
        return self._engine.state.current_player

    @property
    def current_phase(self) -> str | None:
        return self._engine.state.current_phase

    def is_alive(self, player: PlayerId) -> bool:
        return self._engine.state.players[player].alive

    def player_name(self, player: PlayerId) -> str:
        return self._engine.state.players[player].name

    def is_play_phase(self, player: PlayerId) -> bool:
        state = self._engine.state
        return (
            state.players[player].alive
            and state.current_player == player
            and state.current_phase == "play"
        )

    def hand(self, player: PlayerId) -> tuple[CardId, ...]:
        return self._engine.state.hand(player)

    def card(self, card: CardId) -> Card:
        """Return the immutable physical card face for an id held by the caller."""

        return self._engine.state.cards[card]

    def describe_card(self, card: CardId) -> str:
        return describe(self.card(card))

    def counter(self, player: PlayerId, instance: int, name: str) -> int:
        return self._engine.counter(player, instance, name)

    def set_counter(self, player: PlayerId, instance: int, name: str, value: int) -> int:
        return self._engine.set_counter(player, instance, name, value)

    # -- decisions and public skill facts -------------------------------

    async def choose[T](
        self,
        player: PlayerId,
        choice: Choice[T],
        *,
        reason: str,
        source_skill: SkillId | None = None,
    ) -> T:
        """Ask ``player`` to answer a declarative choice; validate via the engine."""

        answer: T = await self._engine.choose(
            player, choice, reason=reason, source_skill=source_skill
        )
        return answer

    async def skill_used(
        self,
        player: PlayerId,
        instance: int,
        skill: SkillId,
        *,
        summary: str,
        details: Mapping[str, object] | None = None,
    ) -> None:
        """Publish a skill-use fact for tracing; domain mutations stay in operations."""

        payload: dict[str, Any] = {
            "player": int(player),
            "skill": str(skill),
            "instance": instance,
        }
        if details is not None:
            payload.update(details)
        await self._engine.dispatch(
            "skill_used",
            actor=player,
            targets=(player,),
            source_skill=skill,
            summary=summary,
            payload=payload,
        )

    # -- card operations -------------------------------------------------

    async def discard_hand_cards(
        self,
        player: PlayerId,
        *,
        count: int | tuple[int, int],
        prompt: str,
        reason: str,
        decision_reason: str | None = None,
        source_skill: SkillId | None = None,
        actor: PlayerId | None = None,
        options_prompt: str = "选择要弃置的手牌",
    ) -> tuple[CardId, ...]:
        """Choose and atomically discard cards from exactly this player's hand.

        The option list, subset bounds, ownership re-check, and atomic move are
        owned by the domain operation. A stale answer raises ``RuleViolation``
        without moving any card.
        """

        engine = self._engine
        state = engine.state
        if player not in state.players or not state.players[player].alive:
            msg = f"cannot discard cards for unavailable player {player!r}"
            raise RuleViolation(msg)
        if isinstance(count, bool):
            msg = f"invalid discard count {count!r}"
            raise RuleViolation(msg)
        minimum, maximum = (count, count) if isinstance(count, int) else count
        if (
            isinstance(minimum, bool)
            or isinstance(maximum, bool)
            or not isinstance(minimum, int)
            or not isinstance(maximum, int)
            or minimum < 1
            or maximum < minimum
        ):
            msg = f"invalid discard count bounds {count!r}"
            raise RuleViolation(msg)
        hand = state.hand(player)
        if len(hand) < minimum or len(hand) < maximum:
            msg = f"player {player} cannot discard between {minimum} and {maximum} cards"
            raise RuleViolation(msg)
        options = tuple(ChoiceOption(describe(state.cards[card]), card) for card in hand)
        chosen: tuple[CardId, ...] = await engine.choose(
            player,
            Subset(
                prompt,
                Options(options_prompt, options),
                minimum=minimum,
                maximum=maximum,
            ),
            reason=reason if decision_reason is None else decision_reason,
            source_skill=source_skill,
        )
        # Engine validation covers structure and membership in the decision's
        # original domain. Re-check current ownership as a domain transaction.
        if any(card not in hand for card in chosen):
            msg = "discard selection contains a card no longer held by the player"
            raise RuleViolation(msg)
        await engine.move_cards(
            chosen,
            ZoneRef(ZoneKind.DISCARD),
            reason=reason,
            actor=player if actor is None else actor,
            source_skill=source_skill,
            placement="append",
        )
        return chosen

    # -- card-flow domain operations ------------------------------------

    async def draw_with_recycle(
        self,
        player: PlayerId,
        count: int,
        *,
        reason: str,
        source_skill: SkillId | None = None,
    ) -> tuple[CardId, ...]:
        from .deck import draw_with_recycle

        return await draw_with_recycle(
            self, player, count, reason=reason, source_skill=source_skill
        )

    async def judge(
        self, player: PlayerId, *, reason: str, source_skill: SkillId | None = None
    ) -> Card:
        from .judgment import perform_judgment

        return await perform_judgment(self, player, reason=reason, source_skill=source_skill)

    # -- combat domain operation ----------------------------------------

    async def damage(
        self,
        source: PlayerId | None,
        target: PlayerId,
        amount: int,
        *,
        nature: DamageNature | None = None,
        card: CardId | None = None,
        source_skill: SkillId | None = None,
    ) -> DamageOutcome:
        from .damage import DamageNature, deal_damage

        return await deal_damage(
            self,
            source,
            target,
            amount,
            nature=DamageNature.NORMAL if nature is None else nature,
            card=card,
            source_skill=source_skill,
        )
