"""Production eight-seat identity mode: setup, death settlement and victory.

This module composes the pure candidate contract in :mod:`sgs.rules.identity`
with the production runtime and state. Role assignment validates the exact
eight-player roster, requires the lord to occupy the first seat, and applies
the lord's maximum-health bonus before the game starts. ``setup_identity_game``
starts a fresh table end to end: it validates every precondition before any
write, either accepts an explicit roster or deals the role deck with recorded
chance draws and rotates the result so the lord takes the first seat, shuffles
the deck through the runtime chance stream, applies the roles and lord bonus
as recorded state transitions, deals four private hand cards to every player in
lord-first seat order, installs a fresh six-phase lord-first scheduler, selects
the production observer, and publishes a public setup event that names only
the lord and hand counts. When a living table has a complete valid role
roster, confirmed death first reveals identity and performs the historical
immediate-victory check: a terminal result ends all settlement before
leave-field cleanup or rewards. If play continues, a rebel's killer draws
three cards, and a lord who killed a loyalist discards all cards in their
character areas (hand, equipment and judgment) as one batch with ordinary
equipment-loss recovery (for example 白银狮子).

Role-aware observations live in :mod:`sgs.rules.standard_military.observation`.
An ordinary role-free table never enters this slice. ``setup_identity_game``
can additionally run the opt-in general draft from the selected historical
procedure ``sn=115 A.3`` when every seat starts unassigned; fixed per-seat
generals remain the default development configuration. Formal death-window
timing and admission remain outside this module.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal, cast

from sgs.contracts.choice import ChoiceOption, ChoicePropertyView, Options
from sgs.contracts.ids import CardId, PlayerId
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import GameState, PlayerState, ZoneKind, ZoneRef
from sgs.rules.domain import RecoveryOutcome, RuleContext, RuleViolation
from sgs.rules.identity import (
    STANDARD_EIGHT_PLAYER_IDENTITY,
    DeathConsequences,
    IdentityContractError,
    Role,
    Victory,
    death_consequences,
    lord_max_health,
    validate_role_assignment,
    victory,
)
from sgs.rules.sdk.types import GeneralDef, SkillTag

from .capabilities import resolve_equipment_loss

IDENTITY_DEATH_EVENT = "identity.death_settled"
IDENTITY_VICTORY_EVENT = "identity.victory"
IDENTITY_SETUP_EVENT = "identity.setup"
IDENTITY_ROLE_STREAM = "identity:roles"
IDENTITY_GENERAL_STREAM = "identity:generals"
IDENTITY_GENERAL_DECISION_REASON = "standard_military.identity/select-general"
IDENTITY_GENERAL_ASSIGN_REASON = "standard_military.identity/assign-general"

_DISCARD = ZoneRef(ZoneKind.DISCARD)


@dataclass(frozen=True, slots=True)
class IdentitySetupOutcome:
    """Typed result of one complete production identity opening setup.

    ``roles`` and ``hands`` follow seat order and lord-first dealing order
    respectively (both coincide here because the lord takes the first seat).
    ``turn_order`` is the installed scheduler's living-player turn cycle
    starting at the lord. ``role_assignment`` distinguishes an explicit roster
    from a recorded random role deal.
    """

    lord: PlayerId
    roles: tuple[tuple[PlayerId, Role], ...]
    hands: tuple[tuple[PlayerId, tuple[CardId, ...]], ...]
    turn_order: tuple[PlayerId, ...]
    role_assignment: Literal["random", "explicit"]
    generals: tuple[tuple[PlayerId, str], ...] = ()


@dataclass(frozen=True, slots=True)
class IdentityDeathSettlement:
    """Identity obligations and real cards moved for one confirmed death.

    ``consequences`` is the pure contract's decision. ``drawn`` lists the
    physical top cards actually drawn by a rebel's killer. ``discarded`` lists
    the actual cards moved from the lord's hand, equipment and judgment area
    after killing a loyalist, in contract zone order. ``recoveries`` records
    any bounded recovery produced by loss of an equipped card in that forced
    discard (such as 白银狮子). Either movement is empty when the contract
    does not require it.
    """

    consequences: DeathConsequences
    drawn: tuple[CardId, ...] = ()
    discarded: tuple[CardId, ...] = ()
    recoveries: tuple[RecoveryOutcome, ...] = ()
    skipped_consequence: Literal["killer_departed"] | None = None
    """The nominal reward/penalty survived confirmation but lost its executor."""


@dataclass(frozen=True, slots=True)
class IdentityDeathConfirmation:
    """Identity reveal result before death-time/leave-field/penalty steps.

    ``victory`` records the immediate terminal check from the historical
    death flow. When set, all later settlement and death-flow steps are
    aborted, so the death settlement recorded on the runtime has no moved
    cards. A ``None`` victory means play continues to leave-field cleanup and
    identity consequences.
    """

    consequences: DeathConsequences
    killer: PlayerId | None = None
    victory: Victory | None = None


def identity_roster(state: GameState) -> dict[PlayerId, Role] | None:
    """Return the valid eight-seat identity roster, or ``None`` for other tables.

    A table is treated as identity mode only when every seated player carries
    one valid role string and the complete mapping satisfies the candidate
    eight-player role arithmetic. This deliberately ignores seat order; setup
    enforces the lord-first rule, while a role-free table stays role-free.
    """

    if not isinstance(state, GameState):
        msg = "identity roster lookup needs a GameState"
        raise TypeError(msg)
    players = tuple(state.players.values())
    if len(players) != STANDARD_EIGHT_PLAYER_IDENTITY.player_count:
        return None
    roles: dict[PlayerId, Role] = {}
    for player in players:
        if player.role is None:
            return None
        try:
            role = Role(player.role)
        except ValueError:
            return None
        roles[player.id] = role
    try:
        validate_role_assignment(roles)
    except IdentityContractError:
        return None
    return roles


def _setup_players(state: GameState) -> tuple[PlayerState, ...]:
    if not isinstance(state, GameState):
        msg = "identity setup needs a GameState"
        raise TypeError(msg)
    contract = STANDARD_EIGHT_PLAYER_IDENTITY
    players = tuple(sorted(state.players.values(), key=lambda item: item.seat))
    if len(players) != contract.player_count:
        msg = f"identity setup needs exactly {contract.player_count} seated players"
        raise IdentityContractError(msg)
    return players


def _require_pre_game_table(state: GameState, players: tuple[PlayerState, ...]) -> None:
    if state.turn_number != 0 or state.current_player is not None:
        msg = "identity roles must be assigned before the game starts"
        raise IdentityContractError(msg)
    if any(player.role is not None for player in players):
        msg = "identity roles are already assigned"
        raise IdentityContractError(msg)
    if any(not player.alive or player.health <= 0 for player in players):
        msg = "identity setup requires living players with positive health"
        raise IdentityContractError(msg)
    if any(player.health != player.max_health for player in players):
        msg = "identity setup requires every player at full health"
        raise IdentityContractError(msg)


def _validate_explicit_roles(
    players: tuple[PlayerState, ...], roles: Mapping[PlayerId, Role]
) -> tuple[dict[PlayerId, Role], PlayerId]:
    if not isinstance(roles, Mapping):
        raise IdentityContractError("identity roles must be a mapping")
    expected = {player.id for player in players}
    unexpected = set(roles) - expected
    absent = expected - set(roles)
    if unexpected or absent:
        msg = (
            "identity roster must match the seated players exactly; "
            f"unexpected {sorted(unexpected)!r}, absent {sorted(absent)!r}"
        )
        raise IdentityContractError(msg)
    lord = validate_role_assignment(roles)
    if players[0].id != lord:
        msg = "identity setup requires the lord to occupy the first seat"
        raise IdentityContractError(msg)
    return dict(roles), lord


def assign_identity_roles(state: GameState, roles: Mapping[PlayerId, Role]) -> PlayerId:
    """Assign a validated eight-seat roster and return the lord's player id.

    Setup occurs before the game starts: the table must have exactly eight
    living, undamaged players with no pre-existing roles, the roster keys must
    match the seated player ids exactly, and the lord must occupy the first
    seat. The lord's maximum health and current health both receive the
    contract's bonus; every other player is unchanged. All validation happens
    before mutation, so a rejected setup leaves the state untouched.
    """

    if not isinstance(state, GameState):
        msg = "identity setup needs a GameState"
        raise TypeError(msg)
    if not isinstance(roles, Mapping):
        raise IdentityContractError("identity roles must be a mapping")
    players = _setup_players(state)
    roster, lord = _validate_explicit_roles(players, roles)
    _require_pre_game_table(state, players)
    new_lord_max = lord_max_health(state.players[lord].max_health)
    for player in players:
        player.role = roster[player.id].value
    lord_state = state.players[lord]
    lord_state.max_health = new_lord_max
    lord_state.health = new_lord_max
    return lord


def _require_fresh_setup_zones(state: GameState, players: tuple[PlayerState, ...]) -> None:
    contract = STANDARD_EIGHT_PLAYER_IDENTITY
    for player in players:
        if state.hand(player.id):
            msg = "identity setup requires empty hands"
            raise IdentityContractError(msg)
        if (
            state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, player.id))
            or state.cards_in(ZoneRef(ZoneKind.JUDGE, player.id))
            or state.cards_in(ZoneRef(ZoneKind.REMOVED, player.id))
        ):
            msg = "identity setup requires empty equipment, judge and removed zones"
            raise IdentityContractError(msg)
    if state.cards_in(ZoneRef(ZoneKind.DISCARD)) or state.cards_in(ZoneRef(ZoneKind.PROCESSING)):
        msg = "identity setup requires empty discard and processing zones"
        raise IdentityContractError(msg)
    required = contract.initial_hand_size * contract.player_count
    if len(state.cards_in(ZoneRef(ZoneKind.DECK))) < required:
        msg = f"identity setup requires at least {required} cards in the deck"
        raise IdentityContractError(msg)


def _require_fresh_setup_scheduler(runtime: GameRuntime) -> None:
    scheduler = runtime.scheduler
    if (
        scheduler.current is not None
        or scheduler.turns_started
        or scheduler.skipped
        or scheduler.round_number != 0
    ):
        msg = "identity setup requires a fresh scheduler before any phase"
        raise IdentityContractError(msg)


def _general_selection_pool(runtime: GameRuntime) -> tuple[tuple[GeneralDef, ...], frozenset[str]]:
    """Validate the selectable general pool before setup mutates any state."""

    bundle = getattr(runtime.triggers, "bundle", None)
    raw_generals = getattr(bundle, "generals", None)
    if not isinstance(raw_generals, tuple) or not raw_generals:
        msg = "general selection needs a content bundle with general definitions"
        raise IdentityContractError(msg)
    definition_of = getattr(runtime.triggers, "definition", None)
    if not callable(definition_of):
        msg = "general selection needs a rule book with skill definitions"
        raise IdentityContractError(msg)
    pool = tuple(raw_generals)
    ids: set[str] = set()
    lord_ids: set[str] = set()
    for general in pool:
        if not isinstance(general, GeneralDef):
            msg = "general selection pool contains a non-GeneralDef value"
            raise IdentityContractError(msg)
        if not general.id.strip() or general.id in ids:
            msg = f"general selection pool has invalid or duplicate id {general.id!r}"
            raise IdentityContractError(msg)
        if general.faction not in {"魏", "蜀", "吴", "群"}:
            msg = (
                f"general {general.id!r} uses faction {general.faction!r}; "
                "the baseline's 神/西 faction choice is not implemented"
            )
            raise IdentityContractError(msg)
        ids.add(general.id)
        try:
            definitions = tuple(definition_of(skill) for skill in general.initial_skills)
        except Exception as error:
            msg = f"general {general.id!r} references an unavailable skill definition"
            raise IdentityContractError(msg) from error
        if any(SkillTag.LORD in definition.tags for definition in definitions):
            lord_ids.add(general.id)
    if len(lord_ids) < 3:
        msg = "general selection needs at least three lord general candidates"
        raise IdentityContractError(msg)
    # The lord receives three lord candidates plus two other candidates and
    # keeps one; seven other seats then receive three distinct candidates each.
    if len(pool) - 1 < 21:
        msg = "general selection needs at least 22 distinct general candidates"
        raise IdentityContractError(msg)
    return pool, frozenset(lord_ids)


def _require_unassigned_generals(players: tuple[PlayerState, ...]) -> None:
    if any(player.general_id is not None or player.skills for player in players):
        msg = "general selection requires every seat to start without a general"
        raise IdentityContractError(msg)


async def _take_random_generals(
    runtime: GameRuntime,
    candidates: list[GeneralDef],
    count: int,
    *,
    purpose: str,
) -> tuple[GeneralDef, ...]:
    if len(candidates) < count:
        msg = f"general selection needs {count} candidates but only {len(candidates)} remain"
        raise IdentityContractError(msg)
    picked: list[GeneralDef] = []
    for _ in range(count):
        index = await runtime.random_int(
            IDENTITY_GENERAL_STREAM,
            0,
            len(candidates) - 1,
            purpose=purpose,
        )
        picked.append(candidates.pop(index))
    return tuple(picked)


def _general_options(
    offer: tuple[GeneralDef, ...], lord_ids: frozenset[str]
) -> tuple[ChoiceOption[str], ...]:
    return tuple(
        ChoiceOption(
            general.name,
            general.id,
            detail=f"{general.faction} · 体力上限 {general.max_health}",
            properties=(
                ChoicePropertyView("general_id", general.id),
                ChoicePropertyView("faction", general.faction),
                ChoicePropertyView("max_health", general.max_health),
                ChoicePropertyView("lord_general", general.id in lord_ids),
            ),
        )
        for general in offer
    )


async def _choose_general(
    runtime: GameRuntime,
    player: PlayerId,
    offer: tuple[GeneralDef, ...],
    lord_ids: frozenset[str],
) -> GeneralDef:
    by_id = {general.id: general for general in offer}
    chosen_id: Any = await runtime.choose(
        player,
        Options(IDENTITY_GENERAL_DECISION_REASON, _general_options(offer, lord_ids)),
        reason=IDENTITY_GENERAL_DECISION_REASON,
    )
    if not isinstance(chosen_id, str) or chosen_id not in by_id:
        msg = f"policy selected an unknown general {chosen_id!r} for player {player}"
        raise IdentityContractError(msg)
    return by_id[chosen_id]


async def _assign_selected_general(
    runtime: GameRuntime, player: PlayerId, general: GeneralDef
) -> None:
    await runtime.assign_general_effect(
        player,
        general_id=general.id,
        name=general.name,
        faction=general.faction,
        gender=general.gender,
        max_health=general.max_health,
        skill_ids=general.initial_skills,
        reason=IDENTITY_GENERAL_ASSIGN_REASON,
    )


async def _select_identity_generals(
    runtime: GameRuntime,
    players: tuple[PlayerState, ...],
    lord: PlayerId,
    pool: tuple[GeneralDef, ...],
    lord_ids: frozenset[str],
) -> None:
    """Draft and assign generals using the selected sn=115 A.3 procedure."""

    lord_candidates = [general for general in pool if general.id in lord_ids]
    primary = await _take_random_generals(
        runtime,
        lord_candidates,
        3,
        purpose="standard_military.identity/general-selection-lord",
    )
    offered_ids = {general.id for general in primary}
    remaining = [general for general in pool if general.id not in offered_ids]
    secondary = await _take_random_generals(
        runtime,
        remaining,
        2,
        purpose="standard_military.identity/general-selection-lord",
    )
    chosen_lord = await _choose_general(runtime, lord, primary + secondary, lord_ids)
    await _assign_selected_general(runtime, lord, chosen_lord)

    # The four unchosen lord offers return to the pool. All other seats draw
    # three distinct cards and choose privately before their generals are
    # assigned together, so no later chooser observes an earlier choice.
    remaining_for_others = [general for general in pool if general.id != chosen_lord.id]
    chosen_others: list[tuple[PlayerId, GeneralDef]] = []
    for player in players:
        if player.id == lord:
            continue
        offer = await _take_random_generals(
            runtime,
            remaining_for_others,
            3,
            purpose="standard_military.identity/general-selection-other",
        )
        chosen_others.append(
            (player.id, await _choose_general(runtime, player.id, offer, lord_ids))
        )
    for player_id, general in chosen_others:
        await _assign_selected_general(runtime, player_id, general)


async def _draw_identity_roles(
    runtime: GameRuntime, players: tuple[PlayerState, ...]
) -> dict[PlayerId, Role]:
    cards = list(STANDARD_EIGHT_PLAYER_IDENTITY.role_deck())
    for index in range(len(cards) - 1, 0, -1):
        other = await runtime.random_int(
            IDENTITY_ROLE_STREAM,
            0,
            index,
            purpose="standard_military.identity/deal-role",
        )
        cards[index], cards[other] = cards[other], cards[index]
    lord_index = cards.index(Role.LORD)
    cards = cards[lord_index:] + cards[:lord_index]
    return {player.id: role for player, role in zip(players, cards, strict=True)}


async def setup_identity_game(
    runtime: GameRuntime,
    *,
    roles: Mapping[PlayerId, Role] | None = None,
    select_generals: bool = False,
) -> IdentitySetupOutcome:
    """Start one complete eight-seat identity game on a fresh runtime.

    Every precondition is validated before any randomness or state mutation:
    the runtime must hold a pre-game, full-health eight-seat table with empty
    non-deck zones, at least the thirty-two cards required by the contract's
    four-card initial hands, and a scheduler that has not started a turn.
    Without ``roles``, the contract's role deck is shuffled through the
    runtime chance oracle and rotated so the lord takes the first seat; the
    other seven roles are uniform across the remaining seats (a rotation of a
    full random deal is equivalent to fixing the lord at seat one because seat
    labels are cyclic). Passing ``roles`` uses the same explicit-roster
    validation as :func:`assign_identity_roles` and draws no role randomness.

    Setup then applies role assignments. With ``select_generals=True``, every
    seat must start unassigned and the resolved rule book must provide at least
    three lord-skill general definitions and twenty-two distinct definitions
    total. The lord draws three lord-skill candidates plus two other candidates
    and chooses one; the four unchosen offers return to the pool. Each of the
    other seven seats then privately draws and chooses one of three remaining
    candidates, and all seven choices are assigned together before setup
    continues. Every random draw is recorded on the general-selection stream,
    each stable ``GeneralDef.id`` and initial grant is assigned by one typed
    runtime transition, and non-lord seats lose any printed lord skill before
    play. The baseline's 神/西 faction-choice step is rejected rather than
    guessed. Without that option, callers supply fixed general assignments.

    Setup then applies the lord health bonus as recorded transitions,
    shuffles the deck through the runtime chance stream, deals four cards per
    player one at a time in lord-first seat order, installs a fresh six-phase
    ``TURN_PHASES`` scheduler in that order, selects the production observation
    builder, and publishes ``identity.setup`` with only public information
    (lord, first player, assignment source, general-selection flag, hand
    counts).
    """

    if not isinstance(runtime, GameRuntime):
        msg = "identity setup needs a GameRuntime"
        raise TypeError(msg)
    if not isinstance(select_generals, bool):
        msg = "select_generals must be a bool"
        raise TypeError(msg)
    state = runtime.state
    players = _setup_players(state)
    general_pool: tuple[GeneralDef, ...] | None = None
    lord_ids: frozenset[str] = frozenset()
    if select_generals:
        _require_unassigned_generals(players)
        general_pool, lord_ids = _general_selection_pool(runtime)
    roster: dict[PlayerId, Role] | None
    if roles is None:
        roster = None
        lord = players[0].id
        role_assignment: Literal["random", "explicit"] = "random"
    else:
        roster, lord = _validate_explicit_roles(players, roles)
        role_assignment = "explicit"
    _require_pre_game_table(state, players)
    _require_fresh_setup_zones(state, players)
    _require_fresh_setup_scheduler(runtime)
    if roster is None:
        roster = await _draw_identity_roles(runtime, players)
        lord = players[0].id
    role_reason = "standard_military.identity/setup assign roles"
    for player in players:
        await runtime.set_role_effect(player.id, roster[player.id].value, reason=role_reason)
    if general_pool is not None:
        from .observation import build_production_observation

        runtime.observer = build_production_observation
        await _select_identity_generals(runtime, players, lord, general_pool, lord_ids)
    definition_of = getattr(runtime.triggers, "definition", None)
    if callable(definition_of):
        for player in players:
            if roster[player.id] is Role.LORD:
                continue
            for grant in tuple(player.skills):
                definition = definition_of(grant.skill)
                if SkillTag.LORD in definition.tags:
                    await runtime.revoke_skill_effect(
                        player.id,
                        grant.instance,
                        reason="identity setup: non-lord does not own printed lord skill",
                    )
    bonus = STANDARD_EIGHT_PLAYER_IDENTITY.lord_max_health_bonus
    if bonus:
        bonus_reason = "standard_military.identity/setup lord health bonus"
        await runtime.change_max_health_effect(lord, bonus, reason=bonus_reason)
        await runtime.change_health_effect(lord, bonus, reason=bonus_reason)
    await runtime.shuffle_zone(
        ZoneRef(ZoneKind.DECK),
        reason="standard_military.identity/setup shuffle deck",
    )
    seat_order = tuple(player.id for player in players)
    start = seat_order.index(lord)
    turn_order = seat_order[start:] + seat_order[:start]
    dealt: list[tuple[PlayerId, tuple[CardId, ...]]] = []
    for player_id in turn_order:
        cards = await runtime.draw_cards(
            player_id,
            STANDARD_EIGHT_PLAYER_IDENTITY.initial_hand_size,
            reason="standard_military.identity/setup initial hand",
        )
        dealt.append((player_id, cards))
    from .observation import build_production_observation
    from .phases import TURN_PHASES

    runtime.scheduler = TurnScheduler(
        TURN_PHASES,
        turn_order,
        lambda player: state.players[player].alive,
        round_leader=lord,
    )
    runtime.observer = build_production_observation
    setup_payload: dict[str, Any] = {
        "lord": int(lord),
        "first_player": int(lord),
        "role_assignment": role_assignment,
        "initial_hand_size": STANDARD_EIGHT_PLAYER_IDENTITY.initial_hand_size,
        "dealt": [{"player": int(player_id), "count": len(cards)} for player_id, cards in dealt],
    }
    if select_generals:
        setup_payload["general_selection"] = True
    await runtime.dispatch(
        IDENTITY_SETUP_EVENT,
        actor=lord,
        targets=(lord,),
        summary=f"identity setup complete; {state.players[lord].name} is the lord",
        payload=setup_payload,
    )
    return IdentitySetupOutcome(
        lord=lord,
        roles=tuple((player.id, roster[player.id]) for player in players),
        hands=tuple(dealt),
        turn_order=turn_order,
        role_assignment=role_assignment,
        generals=tuple(
            (player.id, player.general_id) for player in players if player.general_id is not None
        ),
    )


def identity_deaths(runtime: GameRuntime) -> tuple[IdentityDeathSettlement, ...]:
    """Return settled identity deaths in order for one runtime."""

    from .session_state import optional_standard_military_state

    state = optional_standard_military_state(runtime)
    return () if state is None else tuple(state.identity_deaths)


def identity_victory(runtime: GameRuntime) -> Victory | None:
    """Return the terminal identity victory once recorded, otherwise ``None``."""

    from .session_state import optional_standard_military_state

    state = optional_standard_military_state(runtime)
    return None if state is None else cast("Victory | None", state.identity_victory)


def identity_interrupted(runtime: GameRuntime) -> bool:
    """Whether a failed identity death settlement closed this table."""

    from .session_state import optional_standard_military_state

    state = optional_standard_military_state(runtime)
    return False if state is None else bool(state.identity_interrupted)


def _record_death(runtime: GameRuntime, settlement: IdentityDeathSettlement) -> None:
    from .session_state import standard_military_state

    standard_military_state(runtime).identity_deaths.append(settlement)


def _settlement_payload(settlement: IdentityDeathSettlement) -> dict[str, Any]:
    consequences = settlement.consequences
    draw = consequences.draw_reward
    discard = consequences.forced_discard
    return {
        "deceased": int(consequences.deceased),
        "revealed_role": consequences.revealed_role.value,
        "draw_reward": None if draw is None else {"player": int(draw.player), "count": draw.count},
        "forced_discard": None
        if discard is None
        else {"player": int(discard.player), "zones": list(discard.zones)},
        **(
            {"skipped_consequence": settlement.skipped_consequence}
            if settlement.skipped_consequence
            else {}
        ),
        "drawn": [int(card) for card in settlement.drawn],
        "discarded": [int(card) for card in settlement.discarded],
        "recoveries": [
            {
                "target": int(item.target),
                "recovered": item.recovered,
                "health_after": item.health_after,
            }
            for item in settlement.recoveries
        ],
    }


def _victory_payload(result: Victory) -> dict[str, Any]:
    return {
        "side": result.side.value,
        "winners": [int(player) for player in sorted(result.winners)],
        "reason": result.reason.value,
    }


async def confirm_identity_death(
    ctx: RuleContext, deceased: PlayerId, killer: PlayerId | None
) -> IdentityDeathConfirmation | None:
    """Reveal a dead identity and perform the historical immediate terminal check.

    Returns ``None`` for any table without a valid eight-seat identity roster.
    On an identity table the pure contract derives the consequences and the
    terminal result from the current living set. A terminal result is recorded
    and published immediately without moving cards: the selected baseline
    checks victory before death-time skills, leave-field cleanup and identity
    rewards/penalties, and ends all settlement when it triggers. Nonterminal
    confirmation defers consequences and the reveal settlement payload until
    the shared leave-field cleanup has run.
    """

    if not isinstance(ctx, RuleContext):
        msg = "identity death settlement needs a RuleContext"
        raise TypeError(msg)
    runtime = ctx._engine
    state = runtime.state
    roster = identity_roster(state)
    if roster is None:
        return None
    if identity_interrupted(runtime):
        msg = "identity table is closed after a failed death settlement"
        raise RuleViolation(msg)
    consequences = death_consequences(roster, deceased=deceased, killer=killer)
    result_victory = victory(roster, alive={player.id for player in state.alive_players()})
    if result_victory is None:
        return IdentityDeathConfirmation(consequences, killer)
    try:
        from .session_state import standard_military_state

        settlement = IdentityDeathSettlement(consequences)
        _record_death(runtime, settlement)
        standard_military_state(runtime).identity_victory = result_victory
    except Exception:
        from .session_state import standard_military_state

        standard_military_state(runtime).identity_interrupted = True
        raise
    payload = _settlement_payload(settlement)
    payload["victory"] = _victory_payload(result_victory)
    player_name = state.players[deceased].name
    await runtime.dispatch(
        IDENTITY_DEATH_EVENT,
        actor=killer,
        targets=(deceased,),
        summary=f"{player_name} identity revealed: {consequences.revealed_role.value}",
        payload=payload,
    )
    winners = sorted(result_victory.winners)
    await runtime.dispatch(
        IDENTITY_VICTORY_EVENT,
        actor=None,
        targets=tuple(winners),
        summary=f"identity victory: {result_victory.side.value}",
        payload=_victory_payload(result_victory),
    )
    # This is the single absorbing domain terminal entry. The recursive
    # driver closes every remaining settlement continuation; the completed
    # records above are the already-published terminal facts.
    await runtime.terminate_effect(result_victory)
    return IdentityDeathConfirmation(consequences, killer, result_victory)  # pragma: no cover


async def settle_identity_death(
    ctx: RuleContext, confirmation: IdentityDeathConfirmation
) -> IdentityDeathSettlement | None:
    """Execute nonterminal identity rewards/penalties after shared cleanup.

    A confirmation carrying an immediate victory has already ended the game;
    calling this function for it is an invalid settlement path. On a
    nonterminal identity death the pure contract decides the killer's draw
    reward and the lord's forced discard of all character-area cards; this
    function moves real cards, runs ordinary equipment-loss recovery for
    equipment discarded from the lord, records and publishes the completed
    death settlement. If a reward draw
    finds both piles insufficient, the shared draw terminal absorbs the
    settlement before the identity death record is finalized. An unexpected
    consequence error marks the runtime interrupted and re-raises rather than
    leaving the table playable in a half-settled state.
    """

    if not isinstance(ctx, RuleContext):
        msg = "identity death settlement needs a RuleContext"
        raise TypeError(msg)
    if not isinstance(confirmation, IdentityDeathConfirmation):
        msg = "identity death settlement needs an IdentityDeathConfirmation"
        raise TypeError(msg)
    if confirmation.victory is not None:
        msg = "terminal identity death cannot execute rewards or penalties"
        raise RuleViolation(msg)
    runtime = ctx._engine
    state = runtime.state
    consequences = confirmation.consequences
    if identity_interrupted(runtime):
        msg = "identity table is closed after a failed death settlement"
        raise RuleViolation(msg)
    try:
        drawn: tuple[CardId, ...] = ()
        discarded: tuple[CardId, ...] = ()
        recoveries: tuple[RecoveryOutcome, ...] = ()
        # The confirmed killer is a historical fact. A death-time effect can
        # remove that character before the later reward/penalty operation.
        operation = consequences.draw_reward or consequences.forced_discard
        departed = operation is not None and not state.players[operation.player].alive
        if consequences.draw_reward is not None and not departed:
            reward = consequences.draw_reward
            drawn = await ctx.draw_with_recycle(
                reward.player,
                reward.count,
                reason="standard_military.identity/rebel kill reward",
            )
        if consequences.forced_discard is not None and not departed:
            penalty = consequences.forced_discard
            cards: list[CardId] = []
            for area in penalty.zones:
                if area == "hand":
                    cards.extend(state.hand(penalty.player))
                elif area == "equipment":
                    cards.extend(state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, penalty.player)))
                elif area == "judge":
                    cards.extend(state.cards_in(ZoneRef(ZoneKind.JUDGE, penalty.player)))
                else:
                    msg = f"unsupported identity penalty zone {area!r}"
                    raise RuleViolation(msg)
            leaving = tuple(
                (penalty.player, card)
                for card in cards
                if (
                    card in state.locations
                    and state.locations[card].kind is ZoneKind.EQUIPMENT
                    and state.locations[card].owner is not None
                )
            )
            discarded = tuple(cards)
            if discarded:
                await runtime.move_cards(
                    discarded,
                    _DISCARD,
                    reason=(
                        "standard_military.identity/lord killed a loyalist; "
                        "discard all character-area cards"
                    ),
                    actor=penalty.player,
                    placement="append",
                    run_hooks=False,
                )
                recovered: list[RecoveryOutcome] = []
                for owner, card in leaving:
                    recovered.extend(await resolve_equipment_loss(ctx, owner, card))
                recoveries = tuple(recovered)
        settlement = IdentityDeathSettlement(
            consequences,
            drawn,
            discarded,
            recoveries,
            skipped_consequence="killer_departed" if departed else None,
        )
        _record_death(runtime, settlement)
    except Exception:
        from .session_state import standard_military_state

        standard_military_state(runtime).identity_interrupted = True
        raise
    payload = _settlement_payload(settlement)
    deceased = consequences.deceased
    player_name = state.players[deceased].name
    await runtime.dispatch(
        IDENTITY_DEATH_EVENT,
        actor=confirmation.killer,
        targets=(deceased,),
        summary=f"{player_name} identity revealed: {consequences.revealed_role.value}",
        payload=payload,
    )
    return settlement


__all__ = [
    "IDENTITY_DEATH_EVENT",
    "IDENTITY_ROLE_STREAM",
    "IDENTITY_SETUP_EVENT",
    "IDENTITY_VICTORY_EVENT",
    "IdentityDeathConfirmation",
    "IdentityDeathSettlement",
    "IdentitySetupOutcome",
    "assign_identity_roles",
    "confirm_identity_death",
    "identity_deaths",
    "identity_interrupted",
    "identity_roster",
    "identity_victory",
    "settle_identity_death",
    "setup_identity_game",
]
