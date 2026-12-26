"""A small, explicitly non-official duel used to exercise the runtime.

The card faces are real standard cards, but this file is not a standard-mode or
1v1 implementation. In particular it has only four card names, no equipment,
no judgment and no general skills. Every rule here lives in the fixture
namespace and no formal experiment may treat its output as a strength report.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sgs.contracts.choice import (
    ChoiceOption,
    Options,
    Subset,
)
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import Observation, PlayerView, VisibleCard
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import (
    Card,
    GameState,
    PlayerState,
    SkillGrant,
    ZoneKind,
    ZoneRef,
)
from sgs.rules.domain.context import RuleContext
from sgs.rules.domain.damage import deal_damage as _domain_deal_damage
from sgs.rules.domain.deck import draw_with_recycle as _domain_draw_with_recycle
from sgs.rules.domain.deck import ensure_deck_has_card as _domain_ensure_deck_has_card
from sgs.rules.domain.deck import move_to_recycled_deck as _domain_move_to_recycled_deck
from sgs.rules.domain.dying import DyingOutcome
from sgs.rules.domain.dying import die as _domain_die
from sgs.rules.domain.dying import resolve_dying as _domain_resolve_dying
from sgs.rules.domain.judgment import perform_judgment as _domain_perform_judgment
from sgs.rules.domain.recovery import use_mend as _domain_use_mend
from sgs.rules.sdk.registry import RuleBook, RuleDefinitionError
from sgs.rules.sdk.types import ActiveRequest

from .cards import describe, fixture_deck
from .constants import (
    BASE_DRAW_COUNT,
    BASE_HAND_LIMIT_KEY,
    BASE_STRIKE_LIMIT,
    DISCARD_PHASE,
    DRAW_COUNT_KEY,
    DRAW_PHASE,
    EVADE,
    INSIGHT,
    MEND,
    PHASES,
    PLAY_PHASE,
    STRIKE,
    STRIKE_COUNT,
    STRIKE_LIMIT_KEY,
    TURN_SCOPE_INSTANCE,
    TURN_USED,
)
from .errors import FixtureRuleError
from .package import fixture_bundle

DECK = ZoneRef(ZoneKind.DECK)
DISCARD = ZoneRef(ZoneKind.DISCARD)
PROCESSING = ZoneRef(ZoneKind.PROCESSING)

ACTION_PROMPT = "出牌阶段：请选择下一项行动"
DISCARD_PROMPT = "弃牌阶段：选择恰好 {count} 张手牌弃置"
EVADE_PROMPT = "是否打出【闪】抵消这张【杀】？"
DYING_PROMPT = "是否对濒死的{name}使用【桃】？"


@dataclass(frozen=True)
class EndAction:
    pass


@dataclass(frozen=True)
class PlayCard:
    name: str
    materials: tuple[CardId, ...]
    targets: tuple[PlayerId, ...]
    source_skill: SkillId | None = None
    source_instance: int | None = None


@dataclass(frozen=True)
class UseActive:
    instance: int
    skill: SkillId
    offer: ActiveRequest


FixtureAction = EndAction | PlayCard | UseActive


def hand_zone(player: PlayerId) -> ZoneRef:
    return ZoneRef(ZoneKind.HAND, player)


# -- construction -------------------------------------------------------


def make_rulebook(bundle: Any | None = None) -> RuleBook:
    """Build the fixture's execution view over an explicit, digest-pinned bundle."""

    return RuleBook(fixture_bundle() if bundle is None else bundle)


def make_state(
    cards: tuple[Card, ...] | None = None,
    *,
    generals: tuple[str, str] = ("关羽", "张飞"),
    rules: RuleBook | None = None,
) -> GameState:
    """Build a duel between two real generals from resolved content definitions."""

    deck = fixture_deck() if cards is None else cards
    book = make_rulebook() if rules is None else rules
    definitions = tuple(book.bundle.general(name) for name in generals)
    players = tuple(
        PlayerState(
            id=PlayerId(index + 1),
            name=definition.name,
            seat=index,
            health=definition.max_health,
            max_health=definition.max_health,
            faction=definition.faction,
            gender=definition.gender,
        )
        for index, definition in enumerate(definitions)
    )
    state = GameState(deck, players)
    state.place_new_cards(tuple(card.id for card in deck), DECK)
    next_instance = 1
    for player, definition in zip(state.players.values(), definitions, strict=True):
        for skill in definition.initial_skills:
            player.skills.append(SkillGrant(next_instance, skill))
            next_instance += 1
    return state


def make_scheduler(state: GameState) -> TurnScheduler:
    return TurnScheduler(
        PHASES,
        tuple(state.players),
        lambda player: state.players[player].alive,
    )


# -- observation --------------------------------------------------------


def visible_card(state: GameState, card: CardId) -> VisibleCard:
    physical = state.cards[card]
    return VisibleCard(
        physical.id,
        physical.name,
        physical.suit,
        physical.rank,
        kind=physical.kind,
    )


def build_observation(runtime: GameRuntime, observer: PlayerId) -> Observation:
    """Project full state into the public and private knowledge of one player."""

    state = runtime.state
    views: list[PlayerView] = []
    for player in state.players.values():
        hand = state.hand(player.id)
        views.append(
            PlayerView(
                id=player.id,
                name=player.name,
                health=player.health,
                max_health=player.max_health,
                alive=player.alive,
                hand_count=len(hand),
                hand=tuple(visible_card(state, card) for card in hand)
                if player.id == observer
                else None,
                equipment=tuple(
                    visible_card(state, card)
                    for card in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, player.id))
                ),
                revealed_role=player.role if not player.alive else None,
                faction=player.faction,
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
        discard=tuple(visible_card(state, card) for card in state.cards_in(DISCARD)),
        processing=tuple(visible_card(state, card) for card in state.cards_in(PROCESSING)),
        deck_count=len(state.cards_in(DECK)),
    )


# -- outcome and drawing ------------------------------------------------


def fixture_outcome(runtime: GameRuntime) -> dict[str, Any] | None:
    alive = runtime.state.alive_players()
    if len(alive) > 1:
        return None
    if len(alive) == 1:
        return {"winner": int(alive[0].id), "reason": "last_alive"}
    return {"winner": None, "reason": "no_survivors"}


async def draw_with_recycle(
    runtime: GameRuntime, player: PlayerId, count: int, *, reason: str
) -> tuple[CardId, ...]:
    """Compatibility delegate; the domain operation owns the behaviour."""

    return await _domain_draw_with_recycle(RuleContext.wrap(runtime), player, count, reason=reason)


async def move_to_recycled_deck(runtime: GameRuntime, discard: tuple[CardId, ...]) -> None:
    await _domain_move_to_recycled_deck(RuleContext.wrap(runtime), discard)


async def ensure_deck_has_card(runtime: GameRuntime) -> None:
    await _domain_ensure_deck_has_card(RuleContext.wrap(runtime))


async def perform_judgment(runtime: GameRuntime, player: PlayerId, *, reason: str) -> Card:
    """Compatibility delegate to the judgment domain operation."""

    return await _domain_perform_judgment(RuleContext.wrap(runtime), player, reason=reason)


# -- damage, dying, death -----------------------------------------------


async def deal_damage(
    runtime: GameRuntime,
    source: PlayerId | None,
    target: PlayerId,
    amount: int,
    *,
    source_skill: SkillId | None = None,
) -> int:
    """Compatibility delegate returning the applied amount, not the outcome object."""

    outcome = await _domain_deal_damage(
        RuleContext.wrap(runtime), source, target, amount, source_skill=source_skill
    )
    return outcome.dealt


async def resolve_dying(
    runtime: GameRuntime, target: PlayerId, source: PlayerId | None
) -> DyingOutcome:
    return await _domain_resolve_dying(RuleContext.wrap(runtime), target, source)


async def die(runtime: GameRuntime, target: PlayerId, source: PlayerId | None) -> None:
    await _domain_die(RuleContext.wrap(runtime), target, source)


# -- card use -----------------------------------------------------------


async def use_mend(
    runtime: GameRuntime,
    user: PlayerId,
    target: PlayerId,
    materials: tuple[CardId, ...],
    *,
    reason: str,
) -> None:
    await _domain_use_mend(RuleContext.wrap(runtime), user, target, materials, reason=reason)


async def use_insight(runtime: GameRuntime, user: PlayerId, materials: tuple[CardId, ...]) -> None:
    await runtime.move_cards(
        materials,
        PROCESSING,
        reason="使用【无中生有】",
        actor=user,
        placement="append",
    )

    async def resolve(event: Any) -> None:
        del event
        await draw_with_recycle(runtime, user, 2, reason="【无中生有】摸两张牌")

    await runtime.dispatch(
        "card_used",
        actor=user,
        targets=(user,),
        source_card=materials[0] if len(materials) == 1 else None,
        summary=f"{runtime.player(user).name} 使用【无中生有】",
        payload={
            "name": INSIGHT,
            "materials": [int(card) for card in materials],
            "targets": [int(user)],
            "virtual": False,
        },
        during=resolve,
    )
    await runtime.move_cards(
        materials,
        DISCARD,
        reason="【无中生有】结算完毕",
        actor=None,
        placement="append",
    )


async def use_strike(
    runtime: GameRuntime,
    user: PlayerId,
    action: PlayCard,
) -> None:
    state = runtime.state
    target = action.targets[0]
    virtual = action.source_skill is not None
    await runtime.move_cards(
        action.materials,
        PROCESSING,
        reason=f"使用【{STRIKE}】",
        actor=user,
        source_skill=action.source_skill,
        placement="append",
    )
    await runtime.add_counter_effect(user, TURN_SCOPE_INSTANCE, STRIKE_COUNT, 1)

    async def resolve(event: Any) -> None:
        del event
        if not state.players[target].alive:
            return
        evaded = await request_evade(runtime, target)
        if not evaded and state.players[target].alive:
            await deal_damage(
                runtime,
                user,
                target,
                1,
                source_skill=action.source_skill,
            )

    await runtime.dispatch(
        "card_used",
        actor=user,
        targets=(target,),
        source_card=None if virtual else action.materials[0],
        source_skill=action.source_skill,
        summary=f"{state.players[user].name} 对 {state.players[target].name} 使用【{STRIKE}】",
        payload={
            "name": STRIKE,
            "materials": [int(card) for card in action.materials],
            "targets": [int(target)],
            "virtual": virtual,
        },
        during=resolve,
    )
    await runtime.move_cards(
        action.materials,
        DISCARD,
        reason=f"【{STRIKE}】结算完毕",
        actor=None,
        source_skill=action.source_skill,
        placement="append",
    )


async def request_evade(runtime: GameRuntime, target: PlayerId) -> bool:
    state = runtime.state
    evades = tuple(card for card in state.hand(target) if state.cards[card].name == EVADE)
    if not evades:
        return False
    options = tuple(ChoiceOption(describe(state.cards[card]), card) for card in evades)
    from sgs.contracts.choice import Optional

    chosen = await runtime.choose(
        target,
        Optional(EVADE_PROMPT, Options("选择一张【闪】", options)),
        reason="evade",
    )
    if chosen is None:
        return False
    if chosen not in state.hand(target) or state.cards[chosen].name != EVADE:
        msg = "response card is no longer a 闪 in hand"
        raise FixtureRuleError(msg)
    await runtime.move_cards(
        (chosen,),
        PROCESSING,
        reason="打出【闪】",
        actor=target,
        placement="append",
    )
    await runtime.dispatch(
        "card_responded",
        actor=target,
        targets=(target,),
        source_card=chosen,
        summary=f"{state.players[target].name} 打出【闪】",
        payload={"name": EVADE, "card": int(chosen)},
    )
    await runtime.move_cards(
        (chosen,),
        DISCARD,
        reason="【闪】结算完毕",
        actor=None,
        placement="append",
    )
    return True


# -- play actions -------------------------------------------------------


def strike_limit(rules: RuleBook, runtime: GameRuntime, player: PlayerId) -> int:
    result = rules.query_modifier(
        STRIKE_LIMIT_KEY,
        BASE_STRIKE_LIMIT,
        runtime.state,
        subject=player,
    )
    if result.forbidden:
        return 0
    return max(0, result.value)


def can_play(runtime: GameRuntime, rules: RuleBook, player: PlayerId, action: PlayCard) -> bool:
    state = runtime.state
    actor = state.players[player]
    if not actor.alive or state.current_player != player or state.current_phase != PLAY_PHASE:
        return False
    hand = state.hand(player)
    if not action.materials or len(set(action.materials)) != len(action.materials):
        return False
    if not all(card in hand for card in action.materials):
        return False
    if action.source_skill is None:
        if len(action.materials) != 1 or action.source_instance is not None:
            return False
        if state.cards[action.materials[0]].name != action.name:
            return False
    else:
        allowed = rules.virtual_cards(state, player, "play")
        if not any(
            card.name == action.name
            and card.materials == action.materials
            and card.source_skill == action.source_skill
            and card.source_instance == action.source_instance
            for card in allowed
        ):
            return False
    if action.name == STRIKE:
        if len(action.targets) != 1:
            return False
        target = action.targets[0]
        if target == player or not state.players[target].alive:
            return False
        used = runtime.counter(player, TURN_SCOPE_INSTANCE, STRIKE_COUNT)
        return used < strike_limit(rules, runtime, player)
    if action.name == MEND:
        return action.targets == (player,) and actor.health < actor.max_health
    if action.name == INSIGHT:
        return action.targets == (player,)
    return False


def generate_actions(
    runtime: GameRuntime, rules: RuleBook, player: PlayerId
) -> tuple[ChoiceOption[FixtureAction], ...]:
    state = runtime.state
    actor = state.players[player]
    if not actor.alive or state.current_player != player or state.current_phase != PLAY_PHASE:
        raise FixtureRuleError("actions can only be generated in the actor's play phase")
    actions: list[tuple[str, FixtureAction]] = [("结束出牌", EndAction())]
    targets = tuple(pid for pid in state.players if pid != player and state.players[pid].alive)
    hand = state.hand(player)

    if targets and runtime.counter(player, TURN_SCOPE_INSTANCE, STRIKE_COUNT) < strike_limit(
        rules, runtime, player
    ):
        for card in hand:
            if state.cards[card].name == STRIKE:
                for target in targets:
                    action = PlayCard(STRIKE, (card,), (target,))
                    label = f"使用{describe(state.cards[card])} → {state.players[target].name}"
                    actions.append((label, action))
        for virtual in rules.virtual_cards(state, player, "play"):
            if virtual.name != STRIKE:
                msg = f"fixture cannot use virtual card {virtual.name}"
                raise RuleDefinitionError(msg)
            for target in targets:
                action = PlayCard(
                    virtual.name,
                    virtual.materials,
                    (target,),
                    virtual.source_skill,
                    virtual.source_instance,
                )
                material_text = "、".join(describe(state.cards[card]) for card in virtual.materials)
                assert virtual.source_skill is not None
                provider = rules.definition(virtual.source_skill).display_name
                label = (
                    f"{provider}：将{material_text}当【{virtual.name}】使用 → "
                    f"{state.players[target].name}"
                )
                actions.append((label, action))

    for card in hand:
        physical = state.cards[card]
        if physical.name == MEND and actor.health < actor.max_health:
            actions.append(
                (f"使用{describe(physical)}，回复1点体力", PlayCard(MEND, (card,), (player,)))
            )
        elif physical.name == INSIGHT:
            actions.append(
                (f"使用{describe(physical)}，摸两张牌", PlayCard(INSIGHT, (card,), (player,)))
            )

    for instance, _definition, offer in rules.active_requests(runtime, state, player):
        actions.append((offer.label, UseActive(instance, _definition.id, offer)))

    return tuple(ChoiceOption(label, action) for label, action in actions)


async def play_phase(runtime: GameRuntime, rules: RuleBook, player: PlayerId) -> None:
    while fixture_outcome(runtime) is None and runtime.player(player).alive:
        options = generate_actions(runtime, rules, player)
        action: FixtureAction = await runtime.choose(
            player, Options(ACTION_PROMPT, options), reason="play_action"
        )
        if isinstance(action, EndAction):
            return
        if not isinstance(action, (PlayCard, UseActive)):
            msg = f"unknown fixture action {action!r}"
            raise FixtureRuleError(msg)
        await execute_action(runtime, rules, player, action)


async def execute_action(
    runtime: GameRuntime, rules: RuleBook, player: PlayerId, action: PlayCard | UseActive
) -> None:
    state = runtime.state
    if isinstance(action, UseActive):
        definition = rules.definition(action.skill)
        if definition.active is None:
            msg = f"skill {action.skill} has no active component"
            raise FixtureRuleError(msg)
        current = [
            offer
            for instance, defn, offer in rules.active_requests(runtime, state, player)
            if instance == action.instance and defn.id == action.skill
        ]
        if not any(offer == action.offer for offer in current):
            msg = "active skill offer is no longer legal"
            raise FixtureRuleError(msg)
        await definition.active.execute(runtime, player, action.instance, action.offer)
        return

    if not can_play(runtime, rules, player, action):
        msg = "play-card action is no longer legal"
        raise FixtureRuleError(msg)
    if action.name == STRIKE:
        await use_strike(runtime, player, action)
    elif action.name == MEND:
        await use_mend(runtime, player, player, action.materials, reason="出牌阶段")
    elif action.name == INSIGHT:
        await use_insight(runtime, player, action.materials)
    else:
        msg = f"unsupported fixture card name {action.name}"
        raise FixtureRuleError(msg)


# -- turn loop ----------------------------------------------------------


def reset_turn_state(runtime: GameRuntime, rules: RuleBook, player: PlayerId) -> None:
    runtime.set_counter(player, TURN_SCOPE_INSTANCE, STRIKE_COUNT, 0)
    for instance, _definition in rules.grants(runtime.state, player):
        runtime.set_counter(player, instance, TURN_USED, 0)


async def _reset_turn_state_effect(runtime: GameRuntime, rules: RuleBook, player: PlayerId) -> None:
    await runtime.set_counter_effect(player, TURN_SCOPE_INSTANCE, STRIKE_COUNT, 0)
    for instance, _definition in rules.grants(runtime.state, player):
        await runtime.set_counter_effect(player, instance, TURN_USED, 0)


async def discard_phase(runtime: GameRuntime, rules: RuleBook, player: PlayerId) -> None:
    state = runtime.state
    actor = state.players[player]
    if not actor.alive:
        return
    hand = state.hand(player)
    modifier = rules.query_modifier(BASE_HAND_LIMIT_KEY, actor.health, state, subject=player)
    limit = max(0, modifier.value)
    excess = len(hand) - limit
    if excess <= 0:
        return
    options = tuple(ChoiceOption(describe(state.cards[card]), card) for card in hand)
    chosen = await runtime.choose(
        player,
        Subset(
            DISCARD_PROMPT.format(count=excess),
            Options("选择要弃置的手牌", options),
            minimum=excess,
            maximum=excess,
        ),
        reason="discard",
    )
    if any(card not in hand for card in chosen):
        msg = "discard selection contains a card no longer in hand"
        raise FixtureRuleError(msg)
    await runtime.move_cards(
        chosen,
        DISCARD,
        reason="弃牌阶段弃置",
        actor=player,
        placement="append",
    )


async def play_fixture_game(runtime: GameRuntime, rules: RuleBook) -> dict[str, Any]:
    """Run fixture turns until one duelist remains."""

    scheduler = runtime.scheduler
    state = runtime.state
    seen_skips = len(scheduler.skipped)
    first_phase = PHASES[0]
    last_phase = PHASES[-1]

    while True:
        outcome = fixture_outcome(runtime)
        if outcome is not None:
            return outcome
        job = scheduler.next_phase()
        for skipped in scheduler.skipped[seen_skips:]:
            await runtime.dispatch(
                "phase_skipped",
                actor=skipped.player,
                targets=(skipped.player,),
                summary=f"跳过 {skipped.phase}",
                payload={
                    "player": int(skipped.player),
                    "phase": skipped.phase,
                    "phase_id": skipped.phase_id,
                    "reason": skipped.reason,
                },
            )
        seen_skips = len(scheduler.skipped)
        if job is None:
            return {"winner": None, "reason": "scheduler_exhausted"}

        await runtime.set_phase_context_effect(job.turn_id, job.player, job.phase)
        if job.phase == first_phase:
            await _reset_turn_state_effect(runtime, rules, job.player)
            await runtime.dispatch(
                "turn.started",
                actor=job.player,
                targets=(job.player,),
                summary=f"{state.players[job.player].name} 的回合开始",
                payload={
                    "player": int(job.player),
                    "turn_id": job.turn_id,
                    "round": job.round_number,
                },
            )
        await runtime.dispatch(
            "phase.started",
            actor=job.player,
            targets=(job.player,),
            summary=f"进入 {job.phase} 阶段",
            payload={
                "player": int(job.player),
                "phase": job.phase,
                "phase_id": job.phase_id,
                "turn_id": job.turn_id,
            },
        )

        if state.players[job.player].alive and fixture_outcome(runtime) is None:
            if job.phase == DRAW_PHASE:
                draw_count = rules.query_modifier(
                    DRAW_COUNT_KEY, BASE_DRAW_COUNT, state, subject=job.player
                )
                count = 0 if draw_count.forbidden else max(0, draw_count.value)
                await draw_with_recycle(runtime, job.player, count, reason=f"摸牌阶段摸{count}张牌")
            elif job.phase == PLAY_PHASE:
                await play_phase(runtime, rules, job.player)
            elif job.phase == DISCARD_PHASE:
                await discard_phase(runtime, rules, job.player)

        await runtime.dispatch(
            "phase.ended",
            actor=job.player,
            targets=(job.player,),
            summary=f"离开 {job.phase} 阶段",
            payload={
                "player": int(job.player),
                "phase": job.phase,
                "phase_id": job.phase_id,
                "turn_id": job.turn_id,
            },
        )
        if job.phase == last_phase:
            await runtime.dispatch(
                "turn.ended",
                actor=job.player,
                targets=(job.player,),
                summary=f"{state.players[job.player].name} 的回合结束",
                payload={"player": int(job.player), "turn_id": job.turn_id},
            )


__all__ = [
    "ACTION_PROMPT",
    "build_observation",
    "fixture_outcome",
    "make_rulebook",
    "make_scheduler",
    "make_state",
    "perform_judgment",
    "play_fixture_game",
]
