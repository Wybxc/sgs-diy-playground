"""Production turn-phase resolution for the closed card slice.

``TurnPhaseRules`` defines the ordered candidate turn phases
``prepare -> judge -> draw -> play -> discard -> end``. It resolves draw and
discard phases described by the normalized target deck once a scheduler has
entered that phase for its current player; prepare, judge and end currently
validate phase entry and the closed table without performing official timing
work (delayed tricks and phase-skipping effects remain outside this slice).
Draw count and hand limit come from :class:`RuleQuery` so static skill
modifiers (for example Zhou Yu's ``draw_count``) compose with the base values
without changing this module. The discard phase asks the player for an exact
subset of hand cards over the limit and moves them to discard through the
shared production move hook. Phase lifecycle events are dispatched by the
automatic game loop. Nothing here freezes S0 or counts as admission coverage.
"""

from __future__ import annotations

from dataclasses import dataclass

from sgs.contracts.choice import ChoiceOption, Options, Subset
from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import RuleViolation, describe

from .play import ClosedPlayRules

PREPARE_PHASE = "prepare"
JUDGE_PHASE = "judge"
DRAW_PHASE = "draw"
PLAY_PHASE = "play"
DISCARD_PHASE = "discard"
END_PHASE = "end"
TURN_PHASES = (
    PREPARE_PHASE,
    JUDGE_PHASE,
    DRAW_PHASE,
    PLAY_PHASE,
    DISCARD_PHASE,
    END_PHASE,
)


class PhaseRuleViolation(RuleViolation):
    """The requested draw/discard phase resolution is outside this closed slice."""


@dataclass(frozen=True, slots=True)
class DrawPhaseOutcome:
    """Typed observation of one completed draw phase."""

    player: PlayerId
    count: int
    drawn: tuple[CardId, ...]


@dataclass(frozen=True, slots=True)
class PreparePhaseOutcome:
    """Typed observation of one completed prepare phase."""

    player: PlayerId


@dataclass(frozen=True, slots=True)
class JudgePhaseOutcome:
    """Typed observation of one completed judge phase.

    ``judged`` lists delayed-trick cards actually processed; it is empty until
    delayed tricks enter the production slice.
    """

    player: PlayerId
    judged: tuple[CardId, ...] = ()


@dataclass(frozen=True, slots=True)
class EndPhaseOutcome:
    """Typed observation of one completed end phase."""

    player: PlayerId


@dataclass(frozen=True, slots=True)
class DiscardPhaseOutcome:
    """Typed observation of one completed discard phase."""

    player: PlayerId
    hand_size_before: int
    hand_limit: int
    excess: int
    discarded: tuple[CardId, ...]


class TurnPhaseRules(ClosedPlayRules):
    """Resolve the documented production draw and discard phases."""

    violation = PhaseRuleViolation
    namespace = "standard_military.phases"

    def _require_current_phase(self, player: PlayerId, phase: str) -> None:
        state = self._state
        member = state.players.get(player)
        if member is None or not member.alive or member.health <= 0:
            msg = "phase resolution requires a living player with positive health"
            raise PhaseRuleViolation(msg)
        if state.current_player != player or state.current_phase != phase:
            msg = f"phase resolution requires the player's own entered {phase} phase"
            raise PhaseRuleViolation(msg)

    async def resolve_prepare_phase(self, player: PlayerId) -> PreparePhaseOutcome:
        """Validate entry into a prepare phase (no official prepare work yet)."""

        self._require_supported_table()
        self._require_current_phase(player, PREPARE_PHASE)
        return PreparePhaseOutcome(player)

    async def resolve_judge_phase(self, player: PlayerId) -> JudgePhaseOutcome:
        """Validate entry into a judge phase (delayed tricks not implemented yet)."""

        self._require_supported_table()
        self._require_current_phase(player, JUDGE_PHASE)
        return JudgePhaseOutcome(player, ())

    async def resolve_end_phase(self, player: PlayerId) -> EndPhaseOutcome:
        """Validate entry into an end phase (no official end work yet)."""

        self._require_supported_table()
        self._require_current_phase(player, END_PHASE)
        return EndPhaseOutcome(player)

    async def resolve_draw_phase(self, player: PlayerId) -> DrawPhaseOutcome:
        """Draw the player's modifier-adjusted draw-phase count."""

        self._require_supported_table()
        self._require_current_phase(player, DRAW_PHASE)
        count = self.context.queries.draw_count(player)
        drawn: tuple[CardId, ...] = ()
        if count:
            drawn = tuple(
                await self.context.draw_with_recycle(
                    player,
                    count,
                    reason="standard_military.phases/draw",
                )
            )
        return DrawPhaseOutcome(player, count, drawn)

    async def resolve_discard_phase(self, player: PlayerId) -> DiscardPhaseOutcome:
        """Ask the current player to discard down to their hand limit."""

        self._require_supported_table()
        self._require_current_phase(player, DISCARD_PHASE)
        state = self._state
        hand = tuple(state.hand(player))
        limit = self.context.queries.hand_limit(player)
        excess = max(0, len(hand) - limit)
        if excess <= 0:
            return DiscardPhaseOutcome(player, len(hand), limit, 0, ())
        options = tuple(ChoiceOption(describe(state.cards[card]), card) for card in hand)
        chosen: tuple[CardId, ...] = await self.context.choose(
            player,
            Subset(
                f"请弃置超过手牌上限的 {excess} 张手牌",
                Options("请选择要弃置的手牌", options),
                minimum=excess,
                maximum=excess,
            ),
            reason="standard_military.phases/discard_choice",
        )
        if (
            not isinstance(chosen, tuple)
            or len(chosen) != excess
            or len(set(chosen)) != len(chosen)
            or any(card not in hand for card in chosen)
        ):
            msg = "discard selection no longer selects the required hand cards"
            raise PhaseRuleViolation(msg)
        await self._move_cards(
            chosen,
            ZoneRef(ZoneKind.DISCARD),
            reason="standard_military.phases/discard",
            actor=player,
        )
        return DiscardPhaseOutcome(player, len(hand), limit, excess, chosen)


__all__ = [
    "DISCARD_PHASE",
    "DRAW_PHASE",
    "END_PHASE",
    "JUDGE_PHASE",
    "PLAY_PHASE",
    "PREPARE_PHASE",
    "TURN_PHASES",
    "DiscardPhaseOutcome",
    "DrawPhaseOutcome",
    "EndPhaseOutcome",
    "JudgePhaseOutcome",
    "PhaseRuleViolation",
    "PreparePhaseOutcome",
    "TurnPhaseRules",
]
