"""Shared fail-closed guards for the production play-phase card slices.

``sgs.rules.standard_military.basic`` and ``sgs.rules.standard_military.tricks``
execute closed slices of the target deck on an empty-``RuleBook`` production
runtime. Until granted skills, equipment other than a single equipped 八卦阵,
judgment areas, removed cards and pending settlements are implemented, both
slices reject such table states before any card is committed. This module
centralizes those guards, the production dying profile binding, the shared
Evade request with optional 八卦阵 judgment, and the common discard helper. It
defines no card face, no effect and changes neither S0 nor admission.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar

from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import CardOperation, CardRequest, CommittedCard, RuleContext, RuleViolation
from sgs.rules.domain.cards import is_red

from .armor import BaguaJudgment, equipped_bagua_card
from .dying import resolve_basic_dying
from .geometry import candidate_mount_names, printed_mount_kind

BAGUA_REASON = "standard_military.armor/bagua"
PRODUCTION_EQUIPMENT_KINDS: dict[str, str] = {
    "八卦阵": "armor",
    "古锭刀": "weapon",
    "诸葛连弩": "weapon",
    **{name: (printed_mount_kind(name) or "mount") for name in candidate_mount_names()},
}


@dataclass(frozen=True, slots=True)
class EvadeResponse:
    """Outcome of one production Evade request with optional 八卦阵 attempt.

    ``committed`` is the physical Evade committed as ``PLAY`` when one was
    actually played; ``bagua`` records an accepted optional 八卦阵 judgment
    (``produced_evade`` true only for a red result); ``evaded`` is true when
    either the red judgment or a physical Evade answered the request.
    """

    committed: CommittedCard | None = None
    bagua: BaguaJudgment | None = None
    evaded: bool = False


class ClosedPlayRules:
    """Base guard set shared by the production play-phase card slices."""

    violation: ClassVar[type[RuleViolation]] = RuleViolation
    namespace: ClassVar[str] = "standard_military.play"

    def __init__(self, runtime: GameRuntime) -> None:
        if not isinstance(runtime, GameRuntime):
            msg = "card rules need a GameRuntime"
            raise TypeError(msg)
        self.runtime = runtime
        self.context = RuleContext(runtime, dying=resolve_basic_dying)

    @property
    def _state(self) -> GameState:
        return self.runtime.state

    def _require_supported_table(self) -> None:
        state = self._state
        if state.current_player is None:
            msg = "card use requires an entered play phase"
            raise self.violation(msg)
        if any(player.skills for player in state.players.values()):
            msg = "this production slice does not execute granted skills"
            raise self.violation(msg)
        if state.cards_in(ZoneRef(ZoneKind.PROCESSING)):
            msg = "processing is not empty; an earlier paid commitment has not settled"
            raise self.violation(msg)
        for player in state.players:
            equipment = state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, player))
            slots: list[str] = []
            for card in equipment:
                slot = PRODUCTION_EQUIPMENT_KINDS.get(state.cards[card].name)
                if slot is None:
                    slots = []
                    break
                slots.append(slot)
            if (not slots and equipment) or len(slots) != len(set(slots)):
                msg = (
                    "this production slice does not implement equipment other than one "
                    "supported armor (八卦阵), one supported weapon (古锭刀/诸葛连弩), "
                    "one offensive and one defensive mount, judgment-area or removed-zone "
                    "card behavior"
                )
                raise self.violation(msg)
            for kind in (ZoneKind.JUDGE, ZoneKind.REMOVED):
                if state.cards_in(ZoneRef(kind, player)):
                    msg = (
                        "this production slice does not implement equipment, judgment-area "
                        "or removed-zone card behavior"
                    )
                    raise self.violation(msg)

    def _require_play_card(self, user: PlayerId, card: CardId, allowed: frozenset[str]) -> str:
        state = self._state
        actor = state.players.get(user)
        if actor is None or not actor.alive or actor.health <= 0:
            msg = "only a living player with positive health may use a card"
            raise self.violation(msg)
        if state.current_player != user or state.current_phase != "play":
            msg = "card use requires the user's own entered play phase"
            raise self.violation(msg)
        if isinstance(card, bool) or not isinstance(card, int) or card not in state.cards:
            msg = f"unknown physical card {card!r}"
            raise self.violation(msg)
        if card not in state.hand(user):
            msg = "the physical card is not in the user's hand"
            raise self.violation(msg)
        name = state.cards[card].name
        if name not in allowed:
            msg = f"this use does not accept the physical card face {name!r}"
            raise self.violation(msg)
        return name

    async def _request_evade(
        self,
        player: PlayerId,
        *,
        prompt: str,
        options_prompt: str,
        reason: str,
        commit_reason: str,
    ) -> EvadeResponse:
        """Ask one player for an Evade, offering equipped 八卦阵 judgment first.

        When the player has an equipped 八卦阵 and the draw pile is non-empty,
        an explicit confirmation is asked first. Accepting performs one real
        domain judgment; a red result yields a virtual Evade without asking
        for or consuming a hand card, while a black result continues to the
        ordinary physical/converted Evade request. Declining or not equipping
        八卦阵 also continues to that request. Without a non-empty draw pile
        no judgment is offered.
        """

        state = self._state
        armor_card = equipped_bagua_card(state, player)
        bagua: BaguaJudgment | None = None
        if armor_card is not None and state.cards_in(ZoneRef(ZoneKind.DECK)):
            accepted = await self.context.confirm(
                player,
                "是否发动【八卦阵】进行判定？若判定结果为红色，视为打出一张【闪】。",
                reason=BAGUA_REASON,
                accept_label="发动八卦阵",
                decline_label="不发动",
            )
            if accepted:
                judged = await self.context.judge(player, reason="八卦阵")
                red = is_red(judged)
                bagua = BaguaJudgment(player, armor_card, judged.id, red, red)
                if red:
                    return EvadeResponse(bagua=bagua, evaded=True)
        response = await self.context.request_card(
            CardRequest(
                player=player,
                names=frozenset(("闪",)),
                operation=CardOperation.PLAY,
                prompt=prompt,
                options_prompt=options_prompt,
                label_prefix="打出",
                reason=reason,
                commit_reason=commit_reason,
            )
        )
        return EvadeResponse(response, bagua, response is not None)

    async def _discard(self, card: CardId, actor: PlayerId, *, summary: str) -> None:
        await self.runtime.move_cards(
            (card,),
            ZoneRef(ZoneKind.DISCARD),
            reason=f"{self.namespace}/{summary}",
            actor=actor,
        )


__all__ = ["BAGUA_REASON", "PRODUCTION_EQUIPMENT_KINDS", "ClosedPlayRules", "EvadeResponse"]
