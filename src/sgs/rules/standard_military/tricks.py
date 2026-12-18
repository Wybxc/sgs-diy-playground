"""Production trick-use slice: 无中生有 with nested 无懈可击 nullification.

This module is rule-layer production code on the real target deck and an
empty ``RuleBook``; it is not the simulation prototype and not an admission
claim. It implements only the following closed behavior:

* in their own entered ``play`` phase a living player may use a physical
  ``无中生有`` from hand when the draw pile already holds the two cards it
  draws. The trick is committed through the shared ``CommitCard`` kernel into
  the public processing zone. Before its effect, every living player
  (including the user) is asked once, starting at the current turn player in
  ascending living-seat order, whether to use one physical ``无懈可击`` from
  their own hand; players without one are not asked;
* an actual ``无懈可击`` commitment is itself a use whose target is the just
  committed card, so a fresh window opens immediately from the current turn
  player and the innermost commitment settles first. A ``无懈可击`` is
  effective only when no nested ``无懈可击`` canceled it; an effective
  outermost nullification cancels the trick, while an ineffective one lets it
  resolve. Every committed card leaves processing for discard when its own
  flow completes, innermost first;
* an uncanceled ``无中生有`` draws the real top two cards and a canceled one
  draws nothing. In both cases the physical trick leaves processing for
  discard only when its use flow finishes.

The slice is closed over unimplemented rules: granted skills, equipment,
judgment-area and removed-zone cards and a non-empty processing zone are
rejected before commitment. Other tricks, multi-target timing, skills,
different nullification variants and recycling the discard pile when the draw
pile is short are not implemented.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from sgs.contracts.choice import ChoiceOption, Optional, Options
from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import CommittedCard, RuleViolation
from sgs.rules.domain.cards import describe

from .play import ClosedPlayRules

INSIGHT = "无中生有"
NULLIFY = "无懈可击"
INSIGHT_DRAW = 2


class TrickRuleViolation(RuleViolation):
    """The requested trick use is illegal or outside this implemented slice."""


class TrickUseStatus(StrEnum):
    DRAWN = "drawn"
    NULLIFIED = "nullified"


@dataclass(frozen=True, slots=True)
class NullificationUse:
    """One physical 无懈可击 committed against a public trick card.

    ``target_card`` is the original trick or the immediately preceding
    无懈可击. ``effective`` is true only if no nested 无懈可击 canceled this
    use, so it took effect against its target. Entries in
    ``TrickUseOutcome.nullifications`` are ordered by commitment, outer to
    inner; settlement and discard happen innermost first. This is a
    production slice observation, not a formal event or Outcome schema.
    """

    user: PlayerId
    card: CardId
    target_card: CardId
    effective: bool


@dataclass(frozen=True, slots=True)
class TrickUseOutcome:
    """Typed observation of one completed production trick use.

    ``committed`` is the trick's shared commitment. ``nullifications`` lists
    every actually committed 无懈可击 in commitment order, including a chain
    that ultimately failed to cancel the trick. ``drawn`` holds the real top
    cards for an uncanceled 无中生有 and is empty when the trick was canceled.
    These are observations of this slice, not a formal event or Outcome schema.
    """

    status: TrickUseStatus
    user: PlayerId
    targets: tuple[PlayerId, ...]
    committed: CommittedCard
    drawn: tuple[CardId, ...] = ()
    nullifications: tuple[NullificationUse, ...] = ()


class TrickCardRules(ClosedPlayRules):
    """Execute only the documented play-phase trick slice on one runtime.

    The object holds no shadow game state: every query and mutation goes
    through the runtime, ``RuleContext``, and the shared commitment kernel.
    Callers must not concurrently run two actions for the same runtime.
    """

    violation = TrickRuleViolation
    namespace = "standard_military.tricks"

    async def _resolve_nullification(
        self, target_card: CardId
    ) -> tuple[bool, tuple[NullificationUse, ...]]:
        """Resolve one before-effect 无懈可击 window around a processing card.

        Each living player is offered only their own held physical
        ``无懈可击`` cards once, in ascending seat order starting at the
        current turn player. Declines advance the cursor; the first actual
        commitment immediately opens a nested window for that card and ends
        this window when the nested use flow finishes. Returns
        ``(canceled, uses)``: ``canceled`` tells whether an effective
        ``无懈可击`` took effect against ``target_card``, and ``uses`` lists the
        commitments of this nested chain in commitment order (outer to inner).
        A rejected policy answer propagates without rolling back an already
        accepted use; the cards left in processing then keep the table closed.
        """

        state = self._state
        if target_card not in state.cards_in(ZoneRef(ZoneKind.PROCESSING)):
            msg = "a nullification window requires its target card in processing"
            raise TrickRuleViolation(msg)
        current = state.current_player
        if current is None or current not in state.players or not state.players[current].alive:
            msg = "a nullification window requires a living current turn player as anchor"
            raise TrickRuleViolation(msg)
        seats = tuple(
            player.id
            for player in sorted(state.players.values(), key=lambda item: item.seat)
            if player.alive
        )
        positions = {player: index for index, player in enumerate(seats)}
        target_name = state.cards[target_card].name
        cursor = current
        for _ in range(len(seats)):
            responder = cursor
            held = tuple(
                card for card in state.hand(responder) if state.cards[card].name == NULLIFY
            )
            chosen: CardId | None = None
            if held:
                options = tuple(
                    ChoiceOption(f"使用{describe(state.cards[card])}", card) for card in held
                )
                chosen = await self.context.choose(
                    responder,
                    Optional(
                        f"是否使用一张【无懈可击】抵消【{target_name}】？",
                        Options("请选择要使用的【无懈可击】", options),
                    ),
                    reason="standard_military.tricks/nullify",
                )
            if chosen is not None:
                if chosen not in held or chosen not in state.hand(responder):
                    msg = "nullification response no longer selects a held physical 无懈可击"
                    raise TrickRuleViolation(msg)
                await self.context.commit_card(
                    responder,
                    NULLIFY,
                    (chosen,),
                    reason="standard_military.tricks/use-Nullify",
                )
                nested_canceled, nested_uses = await self._resolve_nullification(chosen)
                effective = not nested_canceled
                disposition = "takes effect" if effective else "is canceled"
                await self._discard(
                    chosen,
                    responder,
                    summary=f"Nullify {disposition}; settled to discard",
                )
                record = NullificationUse(responder, chosen, target_card, effective)
                return effective, (record, *nested_uses)
            cursor = seats[(positions[responder] + 1) % len(seats)]
        return False, ()

    async def use_insight(self, user: PlayerId, card: CardId) -> TrickUseOutcome:
        """Commit 无中生有 and resolve its nested 无懈可击 window before drawing.

        The pre-commit check requires two cards already in the draw pile even
        if the trick is later canceled: recycling a short pile is outside this
        slice. An effective outermost 无懈可击 cancels the draw; otherwise the
        real top two cards are drawn into the user's hand.
        """

        self._require_supported_table()
        self._require_play_card(user, card, frozenset((INSIGHT,)))
        if len(self._state.cards_in(ZoneRef(ZoneKind.DECK))) < INSIGHT_DRAW:
            msg = "无中生有 draws two cards and this slice does not recycle a short draw pile"
            raise TrickRuleViolation(msg)
        committed = await self.context.commit_card(
            user,
            INSIGHT,
            (card,),
            reason="standard_military.tricks/use-Insight",
        )
        canceled, nullifications = await self._resolve_nullification(card)
        if canceled:
            await self._discard(card, user, summary="Insight canceled; settled to discard")
            return TrickUseOutcome(
                TrickUseStatus.NULLIFIED,
                user,
                (user,),
                committed,
                nullifications=nullifications,
            )
        drawn = await self.context.draw_with_recycle(
            user,
            INSIGHT_DRAW,
            reason="standard_military.tricks/Insight draws two",
        )
        await self._discard(card, user, summary="Insight resolved; settled to discard")
        return TrickUseOutcome(
            TrickUseStatus.DRAWN,
            user,
            (user,),
            committed,
            drawn=drawn,
            nullifications=nullifications,
        )


__all__ = [
    "INSIGHT",
    "INSIGHT_DRAW",
    "NULLIFY",
    "NullificationUse",
    "TrickCardRules",
    "TrickRuleViolation",
    "TrickUseOutcome",
    "TrickUseStatus",
]
