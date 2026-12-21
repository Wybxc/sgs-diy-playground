"""Judgment domain operation (fixture profile, not a frozen official rule set)."""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.engine.state import Card, ZoneKind, ZoneRef

from .cards import describe
from .context_profiles import settlement_is_closed
from .deck import DECK, DISCARD, ensure_deck_has_card
from .errors import RuleViolation

if TYPE_CHECKING:
    from sgs.engine.events import GameEvent

    from .context import RuleContext

PROCESSING = ZoneRef(ZoneKind.PROCESSING)
JUDGMENT_EVENT = "judgment"
JUDGMENT_BEFORE_RESULT_EVENT = "judgment.before_result"


@dataclass(frozen=True, slots=True)
class JudgmentReplacement:
    """One committed replacement of a pending judgment card."""

    previous: CardId
    card: CardId
    actor: PlayerId
    source_skill: SkillId | None = None

    @classmethod
    def from_payload(cls, raw: object) -> JudgmentReplacement:
        if not isinstance(raw, dict):
            msg = "judgment replacement must be an object"
            raise RuleViolation(msg)
        previous = CardId(_payload_int(raw, "previous"))
        card = CardId(_payload_int(raw, "card"))
        actor = _payload_int(raw, "actor")
        skill = raw.get("source_skill")
        if skill is not None and (not isinstance(skill, str) or not skill.strip()):
            msg = "judgment replacement source_skill must be a non-empty string or None"
            raise RuleViolation(msg)
        return cls(previous, card, PlayerId(actor), None if skill is None else SkillId(skill))

    def to_payload(self) -> dict[str, Any]:
        return {
            "previous": int(self.previous),
            "card": int(self.card),
            "actor": int(self.actor),
            "source_skill": None if self.source_skill is None else str(self.source_skill),
        }


@dataclass(frozen=True, slots=True)
class JudgmentProposal:
    """Immutable snapshot of the currently revealed judgment card.

    The ``judgment.before_result`` window exposes this read-only value to
    triggers. A legal replacement is requested through the author action and
    updates the next proposal observed by later listeners and the final event.
    """

    player: PlayerId
    card: CardId
    original_card: CardId
    name: str
    suit: str
    rank: int
    reason: str
    replacements: tuple[JudgmentReplacement, ...] = ()

    @property
    def heart(self) -> bool:
        return self.suit == "heart"

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> JudgmentProposal:
        card = CardId(_payload_int(payload, "card"))
        original = CardId(_payload_int_default(payload, "original_card", int(card)))
        replacements = _payload_replacements(payload)
        return cls(
            player=PlayerId(_payload_int(payload, "player")),
            card=card,
            original_card=original,
            name=_payload_str(payload, "name"),
            suit=_payload_str(payload, "suit"),
            rank=_payload_int(payload, "rank"),
            reason=_payload_str(payload, "reason"),
            replacements=replacements,
        )


@dataclass(frozen=True, slots=True)
class Judgment:
    """Final determined judgment result observed at the public judgment event."""

    player: PlayerId
    card: CardId
    original_card: CardId
    name: str
    suit: str
    rank: int
    reason: str
    replacements: tuple[JudgmentReplacement, ...] = ()

    @property
    def heart(self) -> bool:
        return self.suit == "heart"

    @classmethod
    def from_event(cls, event: GameEvent) -> Judgment:
        return cls.from_payload(event.payload)

    @classmethod
    def from_payload(cls, payload: dict[str, Any]) -> Judgment:
        card = CardId(_payload_int(payload, "card"))
        original = CardId(_payload_int_default(payload, "original_card", int(card)))
        return cls(
            player=PlayerId(_payload_int(payload, "player")),
            card=card,
            original_card=original,
            name=_payload_str(payload, "name"),
            suit=_payload_str(payload, "suit"),
            rank=_payload_int(payload, "rank"),
            reason=_payload_str(payload, "reason"),
            replacements=_payload_replacements(payload),
        )


def _payload_int(payload: dict[str, Any], key: str) -> int:
    value = payload.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        msg = f"judgment payload has invalid {key!r}: {value!r}"
        raise RuleViolation(msg)
    return value


def _payload_int_default(payload: dict[str, Any], key: str, default: int) -> int:
    if key not in payload:
        return default
    return _payload_int(payload, key)


def _payload_str(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        msg = f"judgment payload has invalid {key!r}: {value!r}"
        raise RuleViolation(msg)
    return value


def _payload_replacements(payload: dict[str, Any]) -> tuple[JudgmentReplacement, ...]:
    raw = payload.get("replacements", ())
    if not isinstance(raw, (list, tuple)):
        msg = "judgment replacements must be a sequence"
        raise RuleViolation(msg)
    return tuple(JudgmentReplacement.from_payload(item) for item in raw)


def _judgment_payload(card: Card, player: PlayerId, reason: str) -> dict[str, Any]:
    return {
        "player": int(player),
        "reason": reason,
        "card": int(card.id),
        "name": card.name,
        "suit": card.suit,
        "rank": card.rank,
        "heart": card.suit == "heart",
    }


class JudgmentEditor:
    """Transient write handle for one open judgment before-result window."""

    __slots__ = ("_event", "_open", "_proposal")

    def __init__(self, event: GameEvent, proposal: JudgmentProposal) -> None:
        self._event = event
        self._open = True
        self._proposal = proposal

    @property
    def open(self) -> bool:
        return self._open

    @property
    def proposal(self) -> JudgmentProposal:
        return self._proposal

    def _ensure_open(self) -> None:
        if not self._open:
            msg = "judgment before-result window is closed"
            raise RuleViolation(msg)

    def replace_card(
        self,
        card: Card,
        *,
        actor: PlayerId,
        source_skill: SkillId | None = None,
    ) -> None:
        """Record one already-validated committed replacement."""

        self._ensure_open()
        replacement = JudgmentReplacement(
            previous=self._proposal.card,
            card=card.id,
            actor=actor,
            source_skill=source_skill,
        )
        self._proposal = replace(
            self._proposal,
            card=card.id,
            name=card.name,
            suit=card.suit,
            rank=card.rank,
            replacements=(*self._proposal.replacements, replacement),
        )
        payload = _judgment_payload(card, self._proposal.player, self._proposal.reason)
        payload["original_card"] = self._proposal.original_card
        payload["replacements"] = [item.to_payload() for item in self._proposal.replacements]
        self._event.payload.update(payload)
        self._event.source_card = card.id

    def close(self) -> None:
        """Close replacement permission; idempotent and terminal-safe."""

        self._open = False


def ensure_judgment_editor(event: GameEvent | None) -> JudgmentEditor | None:
    """Return the editor for an open before-result event, creating it lazily."""

    if event is None or event.timing != JUDGMENT_BEFORE_RESULT_EVENT:
        return None
    if isinstance(event.context, JudgmentEditor):
        return event.context
    if event.context is not None:
        msg = "judgment.before_result event has an incompatible domain context"
        raise RuleViolation(msg)
    editor = JudgmentEditor(event, JudgmentProposal.from_payload(event.payload))
    event.context = editor
    return editor


def judgment_window(event: GameEvent) -> JudgmentProposal | Judgment | None:
    """Return the immutable typed payload for a judgment timing, if any."""

    if event.timing == JUDGMENT_BEFORE_RESULT_EVENT:
        editor = ensure_judgment_editor(event)
        return None if editor is None else editor.proposal
    if event.timing == JUDGMENT_EVENT:
        return Judgment.from_payload(event.payload)
    return None


@dataclass(frozen=True, slots=True)
class JudgmentResult:
    """Observed judgment card and whether it was actually revealed."""

    card: Card | None
    revealed: bool
    proposal: JudgmentProposal | None = None


async def perform_judgment_result(
    ctx: RuleContext,
    player: PlayerId,
    *,
    reason: str,
    source_skill: SkillId | None = None,
    discard_result: bool = True,
) -> JudgmentResult:
    """Run the judgment operation and distinguish refill closure from reveal."""

    engine = ctx._engine
    state = engine.state
    if settlement_is_closed(engine):
        msg = "judgment settlement is closed after game termination"
        raise RuleViolation(msg)
    if player not in state.players or not state.players[player].alive:
        msg = f"cannot perform judgment for unavailable player {player!r}"
        raise RuleViolation(msg)
    with ctx._resolution_ledger().frame("judgment"):
        await ensure_deck_has_card(ctx, source_skill=source_skill)
        deck = state.cards_in(DECK)
        if not deck:
            msg = "judgment requires a draw-pile card after refill"
            raise RuleViolation(msg)
        card_id = deck[0]
        card = state.cards[card_id]
        await engine.move_cards(
            (card_id,),
            PROCESSING,
            reason=f"判定：{reason}",
            actor=player,
            source_skill=source_skill,
            placement="append",
        )
        before_result = await engine.dispatch(
            JUDGMENT_BEFORE_RESULT_EVENT,
            actor=player,
            targets=(player,),
            source_card=card_id,
            source_skill=source_skill,
            summary=f"{reason} 判定牌生效前",
            payload=_judgment_payload(card, player, reason),
        )
        editor = ensure_judgment_editor(before_result)
        if editor is None:  # pragma: no cover - dispatch returned this timing
            msg = "judgment before-result event is missing its typed window"
            raise RuleViolation(msg)
        editor.close()
        proposal = editor.proposal
        final_card = state.cards[proposal.card]
        final_payload = _judgment_payload(final_card, player, reason)
        if proposal.replacements:
            final_payload["original_card"] = proposal.original_card
            final_payload["replacements"] = [item.to_payload() for item in proposal.replacements]
        await engine.dispatch(
            JUDGMENT_EVENT,
            actor=player,
            targets=(player,),
            source_card=proposal.card,
            source_skill=source_skill,
            summary=f"{reason} 判定，结果为{describe(final_card)}",
            payload=final_payload,
        )
        if discard_result and state.location_of(proposal.card) == PROCESSING:
            await engine.move_cards(
                (proposal.card,),
                DISCARD,
                reason="判定牌进入弃牌堆",
                actor=None,
                source_skill=source_skill,
                placement="append",
            )
        return JudgmentResult(final_card, True, proposal)


__all__ = [
    "JUDGMENT_BEFORE_RESULT_EVENT",
    "JUDGMENT_EVENT",
    "Judgment",
    "JudgmentEditor",
    "JudgmentProposal",
    "JudgmentReplacement",
    "JudgmentResult",
    "ensure_judgment_editor",
    "judgment_window",
    "perform_judgment",
    "perform_judgment_result",
]


async def perform_judgment(
    ctx: RuleContext,
    player: PlayerId,
    *,
    reason: str,
    source_skill: SkillId | None = None,
    discard_result: bool = True,
) -> Card:
    """Reveal the top card as a judgment, announce it, then discard it."""

    result = await perform_judgment_result(
        ctx,
        player,
        reason=reason,
        source_skill=source_skill,
        discard_result=discard_result,
    )
    if result.card is None:
        msg = "judgment ended before a card could be determined"
        raise RuleViolation(msg)
    return result.card
