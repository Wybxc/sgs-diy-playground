"""Role-aware production observation projection.

``build_production_observation`` projects the live production state into one
observer's public and private knowledge without exposing the engine state to a
policy. It follows the existing public/private shape: only the observer sees
their own hand; every player's equipment is public; other hands are hidden.

On a valid eight-seat identity table, ``revealed_role`` is the common public
projection from :func:`sgs.rules.identity.revealed_roles`: the lord is public
from setup and every dead player's role is public, while living non-lords
stay hidden. Only the observer's own view carries ``own_role``. Ordinary
tables keep their existing dead-role reveal behavior and reveal no living
role. This is an observation projection, not a complete official hidden-info
or public-event contract.
"""

from __future__ import annotations

from functools import lru_cache

from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import (
    TURNED_OVER_MARK,
    GeneralCardView,
    Observation,
    PlayerView,
    StorageView,
    VisibleCard,
    VisibleMark,
)
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import Card, GameState, ZoneKind, ZoneRef
from sgs.rules.domain.marks import SKILL_MARK_NAMESPACE
from sgs.rules.domain.session import private_card_owner
from sgs.rules.identity import revealed_roles

from .capabilities import PUBLIC_LOSS_MARKS, WOODEN_OX
from .identity import identity_roster
from .session_state import delayed_trick_logical_name

_PUBLIC_EVENT_TIMINGS = frozenset(
    {
        "phase.before_start",
        "phase.start",
        "phase.draw_start.secondary",
        "phase.draw_body",
        "phase.end",
        "phase.skipped",
        "general.turned_over",
        "turn.after_start",
        "turn.before_end",
        "turn.end",
        "card_committed",
        "card_used",
        "damage.prevented",
        "damage.after",
        "dying.enter",
        "dying.after_enter",
        "dying.response",
        "dying.settled",
        "death.time",
        "death.before_leave",
        "death",
        "healed",
        "judgment",
        "identity.setup",
        "identity.reveal",
        "identity.death_settled",
        "identity.victory",
        "game.draw",
    }
)


@lru_cache(maxsize=4096)
def _visible_face(physical: Card, logical_name: str | None) -> VisibleCard:
    return VisibleCard(
        physical.id,
        physical.name,
        physical.suit,
        physical.rank,
        logical_name=logical_name,
        kind=physical.kind,
    )


def _visible_card(
    state: GameState, card: CardId, *, logical_name: str | None = None
) -> VisibleCard:
    return _visible_face(state.cards[card], logical_name)


def _general_cards(
    state: GameState, zone: ZoneRef, observer: PlayerId
) -> tuple[GeneralCardView, ...]:
    views = []
    for card in state.cards_in(zone):
        placement = state.general_placements[card]
        seen = zone.owner == observer or not placement.face_down
        views.append(
            GeneralCardView(
                placement.label, placement.face_down, _visible_card(state, card) if seen else None
            )
        )
    return tuple(views)


def build_production_observation(runtime: GameRuntime, observer: PlayerId) -> Observation:
    """Project one observer's legal view of a production game state."""

    if not isinstance(runtime, GameRuntime):
        msg = "observation needs a GameRuntime"
        raise TypeError(msg)
    state = runtime.state
    if observer not in state.players:
        msg = f"observation requires a known seated player, got {observer!r}"
        raise ValueError(msg)
    roster = identity_roster(state)
    public_roles: dict[PlayerId, str] = {}
    if roster is not None:
        public_roles = {
            player: role.value
            for player, role in revealed_roles(
                roster, alive={member.id for member in state.alive_players()}
            ).items()
        }
    else:
        public_roles = {
            player.id: player.role
            for player in state.players.values()
            if player.role is not None and not player.alive
        }
    from .play import is_chained
    from .warehouse import storage_access

    views: list[PlayerView] = []
    for player in state.players.values():
        own = player.id == observer
        hand = tuple(_visible_card(state, card) for card in state.hand(player.id))
        equipment = tuple(
            _visible_card(state, card)
            for card in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, player.id))
        )
        storage = tuple(
            StorageView(
                item.id,
                len(cards),
                tuple(_visible_card(state, c) for c in cards)
                if own and storage_access(runtime, player.id, item.id)
                else None,
            )
            for item in equipment
            if item.name == WOODEN_OX
            for cards in (state.stored_under(item.id),)
        )
        judge = tuple(
            _visible_card(
                state,
                card,
                logical_name=delayed_trick_logical_name(runtime, card),
            )
            for card in state.cards_in(ZoneRef(ZoneKind.JUDGE, player.id))
        )
        public_marks = tuple(
            VisibleMark(namespace, name, value)
            for (holder, namespace, name), value in sorted(state.marks.items())
            if holder == player.id
            and value != 0
            and (
                namespace == SKILL_MARK_NAMESPACE
                or (namespace, name) == TURNED_OVER_MARK
                or (namespace, name) in PUBLIC_LOSS_MARKS
            )
        )
        views.append(
            PlayerView(
                id=player.id,
                name=player.name,
                health=player.health,
                max_health=player.max_health,
                alive=player.alive,
                hand_count=len(hand),
                hand=hand if own else None,
                equipment=equipment,
                storage=storage,
                judge=judge,
                on_general=_general_cards(state, ZoneRef(ZoneKind.GENERAL, player.id), observer),
                beside_general=_general_cards(state, ZoneRef(ZoneKind.BESIDE, player.id), observer),
                chained=is_chained(state, player.id),
                public_marks=public_marks,
                revealed_role=public_roles.get(player.id),
                faction=player.faction,
                own_role=player.role if own else None,
                skills=tuple(str(grant.skill) for grant in player.skills),
                general_id=player.general_id,
            )
        )
    return Observation(
        observer=observer,
        turn=state.turn_number,
        phase=state.current_phase or "",
        active_player=state.current_player,
        turn_scope_active=state.turn_scope_active,
        alive=tuple(player.id for player in state.alive_players()),
        players=tuple(views),
        public_events=tuple(
            header
            for header in runtime.completed_event_headers()
            if header.kind in _PUBLIC_EVENT_TIMINGS
        ),
        discard=tuple(
            _visible_card(state, card) for card in state.cards_in(ZoneRef(ZoneKind.DISCARD))
        ),
        processing=tuple(
            _visible_card(state, card)
            for card in state.cards_in(ZoneRef(ZoneKind.PROCESSING))
            if (private_owner := private_card_owner(runtime, card)) is None
            or private_owner == observer
        ),
        deck_count=len(state.cards_in(ZoneRef(ZoneKind.DECK))),
    )


__all__ = ["build_production_observation"]
