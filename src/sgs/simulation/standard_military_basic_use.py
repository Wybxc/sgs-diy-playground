"""Executable prototype for basic-use settlement (not admitted formal rules).

This slice runs outside the fixture on the 161-card target structure and the
engine's state, move, choice, damage, recovery and draw operations. It uses an
empty rule book, so no fixture general skill participates. It deliberately
implements only a narrow, fail-closed subset:

* a physical normal ``杀``, ``火杀`` or ``雷杀`` in its user's play phase,
  once per entered play phase unless the equipped candidate weapon is
  诸葛连弩, against another living player within candidate directed distance
  no greater than base one or the equipped supported weapon's printed range.
  The face selects normal, fire or thunder typed damage. Base damage is one,
  plus armed Wine and, only for an equipped 古锭刀 against a target who still
  has no hand when damage is applied, its printed +1. Three candidate armors
  are recognized: 仁王盾 makes a black physical Slash ineffective against its
  owner as target; 藤甲 makes a normal Slash ineffective and adds one to fire
  damage that owner receives (typed thunder is unchanged). 八卦阵 belongs to
  the target and, when that owner needs a 闪 in response to a Slash, offers an
  optional judgment; a red judged card yields a virtual 闪 without consuming
  or requiring a hand card, while black does not itself evade. Candidate
  青釭剑 makes its wearer's Slash ignore target armor, 寒冰剑 offers its
  wearer an optional prevention of incoming Slash damage to sequentially
  discard up to two target hand/equipment cards, 贯石斧 offers its wearer an
  optional discard of two own cards to force damage after the Slash is
  evaded, 麒麟弓 offers an optional discard of one target mount after positive
  damage, and 朱雀羽扇 offers to change a normal Slash's nature to fire before
  armor checks. Other
  armor effects, skills, chained elemental transmission, other weapon effects
  or extra targets are absent;
* for a Slash not invalidated by candidate armor, an equipped candidate 八卦阵
  first lets its owner decline or accept a real domain judgment (when the
  shared judgment operation can supply a card). If red it produces the
  ``evaded`` result with no physical response card; after black or a decline
  the target may commit an actual ``闪`` from hand to discard to cancel the
  Slash. Otherwise its damage is settled and the Slash discarded. An
  invalidated Slash is still committed: its use count increments and armed
  Wine is consumed, but no Evade or armor judgment is offered, no damage is
  requested, and the card is discarded with status ``invalidated``;
* ``酒`` method 1 once per turn in the user's play phase commits the physical
  card and arms +1 base damage for that user's next Slash used in the same
  turn; it is consumed when that Slash is committed, whether evaded or not;
* lethal damage enters an explicitly injected prototype dying profile, never
  the fixture rescue defaults. Living rescuers may commit actual ``桃`` method
  2 cards; the dying player itself may alternatively commit actual ``酒``
  method 2. Each committed card recovers one; unresolved dying kills the
  target and discards their whole hand and equipment area in one batch.
  Dying-state skills are not implemented;
* ``桃`` recovers one health for its wounded living user in their play phase;
* ``无中生有`` moves the physical card to processing, then asks every living
  player for an actual ``无懈可击`` response. Each committed 无懈可击 opens
  its own nested before-effect response against that physical card; only
  an uncanceled outermost 无懈可击 stops the two-card draw. All physical
  Wuxie cards settle to discard in nested (innermost-first) order;
* ``决斗`` targets any other living player without base-range restriction.
  The same nested 无懈可击 candidate can cancel it; otherwise its target
  starts an alternating sequence of actually played Slash cards (normal,
  fire or thunder face). A player who cannot or declines to play keeps
  their hand, stops the sequence and takes one normal damage from the other
  participant. Played Slash cards are not Slash uses, do not consume this
  phase's use count or armed Wine, and the Duel itself is not boosted by it;
* ``过河拆桥`` targets any other living player with at least one hand card
  in this prototype's hand-only area subset. ``顺手牵羊`` has the same
  target requirement at base distance exactly one. Both share the candidate
  single-target nullification chain. If not canceled and the target still
  has hand cards, the user picks one through handles whose identical labels
  hide its face; it is discarded or gained into the user's hand, respectively.
  If a target spent its last hand card in a failed nullification exchange,
  the unresolved effect simply finds no card and the trick still settles;
* an optional eight-seat identity table takes an exact candidate role
  roster, gives the lord its +1 maximum/starting health and exposes only the
  lord's public role plus each observer's own private role. Confirmed death
  records the candidate identity consequence: a killer of a rebel draws
  three real cards, a lord killing a loyalist discards their hand and all
  equipped cards; then terminal ``Victory`` is stored and all further
  prototype actions are rejected. No skills, lord selection, role dealing
  randomization or formal mode runtime;
* ``use_equip`` may place a real printed mount or an executable candidate
  weapon (诸葛连弩, 古锭刀, 寒冰剑, 贯石斧, 青釭剑, 麒麟弓 or 朱雀羽扇) or armor
  (八卦阵, 仁王盾 or 藤甲) from the user's hand into an empty printed slot in
  their equipment zone. Other weapons, armor (白银狮子), treasures, replacement and every
  unimplemented equipment effect are rejected. Candidate directional distance
  and supported printed attack range affect Slash targeting; 顺手牵羊 still
  uses candidate distance only. Target-owned armor only can cause an
  optional judgment for a virtual Evade, invalidate the incoming physical
  Slash or increase incoming fire damage; it does not modify outgoing damage
  from its wearer or Duel damage. Confirmed death discards the dead player's
  hand and equipment together. Equipment effects are candidate interpretations
  of normalized historical entries, not formal rules. 八卦阵 uses the shared
  judgment operation's fixture recycling and publishes its public judgment
  fact; formal reshuffle, trigger ordering, skill commitment and cancellation
  windows are not claimed. Fire damage from sources other than active Slash
  cannot arise in this prototype, and AOE armor clauses remain unused.

S0 effect and settlement evidence is still pending cross-review and the
formal catalog is not frozen. Candidate directed mount distance/printed
range use, per-phase usage accounting and atomicity on abandoned responses
remain prototype hypotheses.
Dying response-window order and Peach/Wine method 2 eligibility follow the
historical draft's ``sn=118``/``sn=121`` to the extent implemented below, but
skills and full death windows remain absent; the optional identity behavior
uses the separate candidate contract in ``sgs.rules.identity`` and is not a
claim that official identity mode is implemented. The 无懈可击 candidate follows
the same draft's general response-order and before-effect rules
(``sn=112``/``sn=117``/``sn=122``) only for the single-target tricks below
(insight, duel and the two hand-area tricks), not as a general multi-target
settlement engine. This
module establishes no formal coverage claim and unsupported interactions are
rejected, never approximated with fixture skills.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Literal

from sgs.contracts.choice import ChoiceOption, Optional, Options
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import Observation, PlayerView, VisibleCard
from sgs.engine.decisions import ChanceOracle, DecisionOracle
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import Card, GameState, PlayerState, ZoneKind, ZoneRef
from sgs.rules.domain import (
    DamageNature,
    DamageOutcome,
    DirectDeathOutcome,
    DyingOutcome,
    DyingRescue,
    RecoveryOutcome,
    RuleContext,
    RuleViolation,
)
from sgs.rules.domain.cards import describe, is_red
from sgs.rules.domain.context_profiles import ContextProfiles, wrap_runtime_context
from sgs.rules.domain.damage import deal_damage
from sgs.rules.domain.dying import die
from sgs.rules.domain.session import ensure_session
from sgs.rules.identity import (
    STANDARD_EIGHT_PLAYER_IDENTITY,
    DeathConsequences,
    IdentityContractError,
    Role,
    Victory,
    death_consequences,
    lord_max_health,
    revealed_roles,
    validate_role_assignment,
    victory,
)
from sgs.rules.sdk import ContentBundle, RuleBook
from sgs.rules.standard_military import build_target_deck
from sgs.rules.standard_military.armor import (
    ArmorEffectError,
    armor_invalidates_slash,
    armor_judgment_evades,
    candidate_armor_names,
    equipped_armor,
    is_supported_candidate_armor,
)
from sgs.rules.standard_military.geometry import (
    EquipmentGeometryError,
    EquippedWeapon,
    candidate_distance,
    candidate_mount_names,
    candidate_weapon_names,
    equipped_mounts,
    equipped_weapon,
    is_candidate_mount,
    is_supported_candidate_weapon,
    printed_mount_kind,
)
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.strategy.sdk.policy import Policy
from sgs.trace.recorder import MemoryRecorder

SLASH = "杀"
FIRE_SLASH = "火杀"
THUNDER_SLASH = "雷杀"
EVADE = "闪"
PEACH = "桃"
WINE = "酒"
INSIGHT = "无中生有"
NULLIFY = "无懈可击"
DUEL = "决斗"
DISMANTLE = "过河拆桥"
SNATCH = "顺手牵羊"
SLASH_FACES = frozenset((SLASH, FIRE_SLASH, THUNDER_SLASH))
_SLASH_DAMAGE_NATURE = {
    SLASH: DamageNature.NORMAL,
    FIRE_SLASH: DamageNature.FIRE,
    THUNDER_SLASH: DamageNature.THUNDER,
}
MARK_NAMESPACE = "standard_military.basic_use.prototype"
PROTOTYPE_RULES_VERSION = "standard_military.basic-use.prototype.v9"
"""Explicitly non-admitted rules version; never the selected baseline version."""

type BasicUseStatus = Literal[
    "damaged",
    "evaded",
    "invalidated",
    "prevented",
    "healed",
    "wine_armed",
    "drawn",
    "nullified",
    "discarded",
    "gained",
    "no_card",
    "equipped",
]


class UseRejected(ValueError):
    """A requested prototype action is illegal or uses an unsupported rule."""


@dataclass(frozen=True, slots=True)
class NullificationUse:
    """One physical 无懈可击 committed against a public trick card.

    ``target_card`` is the original trick or the immediately preceding
    无懈可击. ``effective`` is true only if no nested 无懈可击 canceled this
    use, so it took effect against its target. This is a prototype result, not
    a formal event or Outcome schema.
    """

    user: PlayerId
    card: CardId
    target_card: CardId
    effective: bool


@dataclass(frozen=True, slots=True)
class DuelSlash:
    """One physical Slash card actually played (not used) during a Duel."""

    player: PlayerId
    card: CardId


@dataclass(frozen=True, slots=True)
class IdentityDeathSettlement:
    """Candidate identity obligations and the real cards moved for one death.

    ``consequences`` is the pure contract's decision. ``drawn`` contains the
    actual top cards drawn by a rebel's killer; ``discarded`` contains the
    actual cards moved from the lord's hand, equipment and judgment area after
    killing a loyalist. Either movement is empty when the contract does not
    require it.
    This is a prototype observation, not a formal death-event payload.
    """

    consequences: DeathConsequences
    drawn: tuple[CardId, ...] = ()
    discarded: tuple[CardId, ...] = ()


@dataclass(frozen=True, slots=True)
class BaguaJudgment:
    """One judgment actually performed for an equipped candidate 八卦阵.

    ``owner`` chose to activate the armor, ``armor_card`` was still in that
    player's equipment zone, and ``judgment_card`` was revealed by the shared
    domain judgment operation. ``red`` reflects the revealed physical card's
    suit; ``produced_evade`` records whether that red result yielded the
    virtual 闪 for this Slash response. A black judgment is not itself an
    Evade: a later physical 闪 may still cancel the Slash, in which case the
    enclosing result is ``evaded`` with a ``response_card`` but this field's
    ``produced_evade`` remains false. This is a prototype observation, not a
    formal skill-use or outcome schema.
    """

    owner: PlayerId
    armor_card: CardId
    judgment_card: CardId
    name: str
    suit: str
    rank: int
    red: bool
    produced_evade: bool


@dataclass(frozen=True, slots=True)
class BasicUseResult:
    """Observed result of one completed prototype action.

    ``damage`` is present for an un-evaded Slash actually settled or a
    resolved Duel, ``response_card`` only for a physical 闪 actually committed
    from hand. A red candidate 八卦阵 judgment produces ``status="evaded"``
    with ``response_card=None`` and ``bagua_judgment.produced_evade=True``;
    its physical hand is retained. A black judgment can be followed by a
    physical 闪 (both fields present, ``produced_evade=False``) or by damage
    (``bagua_judgment`` present, no response_card). ``bagua_judgment`` is
    present only when its owner actually accepted and performed the judgment;
    it is ``None`` after declining, when no 八卦阵 applies, or when an armor
    invalidation returns before any Evade need. A committed Slash made
    ineffective by candidate armor returns ``status="invalidated"`` with
    neither damage nor response_card; its use count and armed Wine are already
    consumed. ``recovery`` only
    for play-phase Peach, ``drawn`` only for an uncanceled 无中生有 and
    ``duel_slashes`` only for Slash cards actually played during a Duel, in
    play order. A canceled Duel or 无中生有 returns ``status="nullified"``;
    a resolved Duel still returns ``status="damaged"`` and its damage may be
    on either participant. ``nullifications`` lists every actually committed
    无懈可击 in chronological commitment order (empty when none was used),
    including a chain that ultimately failed to cancel the trick. ``wine_armed``
    means Wine method 1 has been committed for this turn; its +1 is observable
    on the next Slash's ``damage.requested``. For a resolved 过河拆桥 or
    顺手牵羊, ``target_hand_card`` is the actual card discarded or gained and
    the status is ``"discarded"`` or ``"gained"``; if a failed nullification
    exchange already emptied the target's hand, status is ``"no_card"`` and
    this field is ``None``. A weapon prevention returns ``status="prevented"``
    with ``prevented_by="寒冰剑"`` and the target ``discarded_cards``; a
    贯石斧 forced-damage continuation returns ``status="damaged"`` with
    ``forced_by="贯石斧"``, the attacker's cost ``discarded_cards``, and the
    preceding ``response_card``/``bagua_judgment`` retained. This is not a
    formal event or Outcome schema.
    """

    status: BasicUseStatus
    user: PlayerId
    card: CardId
    targets: tuple[PlayerId, ...]
    damage: DamageOutcome | None = None
    response_card: CardId | None = None
    recovery: RecoveryOutcome | None = None
    drawn: tuple[CardId, ...] = ()
    nullifications: tuple[NullificationUse, ...] = ()
    duel_slashes: tuple[DuelSlash, ...] = ()
    target_hand_card: CardId | None = None
    bagua_judgment: BaguaJudgment | None = None
    discarded_mount: CardId | None = None
    nature_changed_by: str | None = None
    prevented_by: str | None = None
    forced_by: str | None = None
    discarded_cards: tuple[CardId, ...] = ()


def alive_distance(state: GameState, source: PlayerId, target: PlayerId) -> int:
    """Compute the prototype's base seat distance among living players.

    Adjacent living seats are distance one in either direction, dead seats are
    skipped, and the shorter directed distance wins. Equipment, mount, skill
    and mode modifiers are outside this function and this prototype.
    """

    for player in (source, target):
        if player not in state.players:
            raise UseRejected(f"unknown player {player!r}")
        if not state.players[player].alive:
            raise UseRejected(f"dead player {player!r} has no distance")
    if source == target:
        return 0
    alive = sorted(
        (player for player in state.players.values() if player.alive), key=lambda item: item.seat
    )
    if len(alive) < 2:
        raise UseRejected("distance needs at least two living players")
    indices = {player.id: index for index, player in enumerate(alive)}
    size = len(alive)
    forward = (indices[target] - indices[source]) % size
    backward = (indices[source] - indices[target]) % size
    return min(forward, backward)


def _visible(card: Card) -> VisibleCard:
    return VisibleCard(card.id, card.name, card.suit, card.rank)


def _observe(runtime: GameRuntime, observer: PlayerId) -> Observation:
    """Role-filtered observation for prototype decisions and inspections.

    Only the observer's own view carries ``own_role``. ``revealed_role`` is the
    common public projection: the lord from setup and every dead player's role.
    Non-identity tables have no role values and therefore reveal nothing.
    """

    state = runtime.state
    identities = {
        player.id: Role(player.role)
        for player in state.players.values()
        if player.role in {role.value for role in Role}
    }
    public_roles = (
        revealed_roles(identities, alive={player.id for player in state.alive_players()})
        if len(identities) == STANDARD_EIGHT_PLAYER_IDENTITY.player_count
        else {}
    )
    views: list[PlayerView] = []
    for player in state.players.values():
        own = player.id == observer
        hand = tuple(_visible(state.cards[card]) for card in state.hand(player.id)) if own else None
        equipment = tuple(
            _visible(state.cards[card])
            for card in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, player.id))
        )
        views.append(
            PlayerView(
                id=player.id,
                name=player.name,
                health=player.health,
                max_health=player.max_health,
                alive=player.alive,
                hand_count=len(state.hand(player.id)),
                hand=hand,
                equipment=equipment,
                revealed_role=(
                    public_roles[player.id].value if player.id in public_roles else None
                ),
                faction=player.faction,
                own_role=player.role if own else None,
                general_id=player.general_id,
            )
        )
    processing = tuple(
        _visible(state.cards[card]) for card in state.cards_in(ZoneRef(ZoneKind.PROCESSING))
    )
    discard = tuple(
        _visible(state.cards[card]) for card in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    )
    return Observation(
        observer=observer,
        turn=state.turn_number,
        phase=state.current_phase or "",
        active_player=state.current_player,
        alive=tuple(player.id for player in state.alive_players()),
        players=tuple(views),
        public_events=(),
        discard=discard,
        processing=processing,
        deck_count=len(state.cards_in(ZoneRef(ZoneKind.DECK))),
    )


type DyingDeathHook = Callable[[PlayerId, PlayerId | None], Awaitable[None]]


async def resolve_basic_dying(
    ctx: RuleContext,
    target: PlayerId,
    source: PlayerId | None,
    *,
    on_death: DyingDeathHook | None = None,
) -> DyingOutcome:
    """Resolve this prototype's source-aligned, still nonformal dying subset.

    The selected historical draft's dying-event clause (Bahamut ``sn=118``)
    describes successive "while dying" response windows. This candidate
    mirrors these observations with ascending seat order as counterclockwise:

    * the first window begins at the current turn player;
    * each living responder may commit one eligible held card when offered,
      or decline: a 桃 (method 2) may be used for any dying character; a 酒
      (method 2) is offered only to the dying player itself;
    * if a committed card leaves health positive the process ends rescued;
    * if it leaves health nonpositive, a new window begins with that same
      rescuer (so they may commit another card before the others respond);
    * completing a window with no committed card confirms death.

    Physical 桃/酒 in hand are the only responses handled. Dying skills are
    not implemented, so this is not a complete implementation of the clause.
    Low-level confirmed death uses the shared ``die`` cleanup. An optional
    trusted ``on_death`` hook runs once immediately after that cleanup and
    before this function returns; the prototype table uses it to settle its
    optional candidate identity consequences and terminal result. A hook
    error propagates after the low-level death has happened. The caller must
    have entered a turn so ``current_player`` anchors response order.
    """

    engine = ctx._engine
    state = engine.state
    if target not in state.players or not state.players[target].alive:
        raise RuleViolation("prototype dying requires a living target")
    if state.players[target].health > 0:
        raise RuleViolation("prototype dying cannot start above zero health")
    if state.current_player is None:
        raise RuleViolation("prototype dying requires a current turn player")
    entered_at = state.players[target].health
    await engine.dispatch(
        "dying.enter",
        actor=source,
        targets=(target,),
        summary=f"{ctx.player_name(target)} enters dying (prototype)",
        payload={"target": int(target), "health": entered_at},
    )
    rescues: list[DyingRescue] = []
    seats = tuple(
        player.id for player in sorted(state.players.values(), key=lambda item: item.seat)
    )
    positions = {player: index for index, player in enumerate(seats)}
    cursor = state.current_player
    while state.players[target].alive and state.players[target].health <= 0:
        window_start = cursor
        restarted_by_rescue = False
        while True:
            rescuer = cursor
            if state.players[rescuer].alive:
                allowed_names = {PEACH, WINE} if rescuer == target else {PEACH}
                rescuers_cards = tuple(
                    card for card in ctx.hand(rescuer) if ctx.card(card).name in allowed_names
                )
                chosen: CardId | None = None
                if rescuers_cards:
                    options: tuple[ChoiceOption[CardId], ...] = tuple(
                        ChoiceOption(f"使用{describe(ctx.card(card))}", card)
                        for card in rescuers_cards
                    )
                    offers_wine = rescuer == target and any(
                        ctx.card(card).name == WINE for card in rescuers_cards
                    )
                    prompt = (
                        f"{ctx.player_name(target)}处于濒死状态，是否使用一张【桃】或【酒】？"
                        if offers_wine
                        else f"{ctx.player_name(target)}处于濒死状态，是否使用一张【桃】救援？"
                    )
                    chosen = await ctx.choose(
                        rescuer,
                        Optional(prompt, Options("选择要使用的救援牌", options)),
                        reason="standard_military.prototype/dying_rescue",
                    )
                if chosen is not None:
                    if chosen not in rescuers_cards or chosen not in ctx.hand(rescuer):
                        raise RuleViolation("rescue no longer selects a held 桃 or self-use 酒")
                    await engine.move_cards(
                        (chosen,),
                        ZoneRef(ZoneKind.DISCARD),
                        reason="basic-use prototype: dying rescue card committed",
                        actor=rescuer,
                    )
                    recovery = await ctx.recover_health(
                        target,
                        1,
                        reason="basic-use prototype: dying rescue recovers 1",
                        actor=rescuer,
                    )
                    rescues.append(DyingRescue(rescuer, chosen, recovery))
                    if state.players[target].health > 0:
                        break
                    # A new response window starts with B, the rescuer.
                    cursor = rescuer
                    restarted_by_rescue = True
                    break
            cursor = seats[(positions[cursor] + 1) % len(seats)]
            if cursor == window_start:
                break
        if restarted_by_rescue:
            continue
        break
    if state.players[target].alive and state.players[target].health <= 0:
        await die(ctx, target, source)
        if on_death is not None:
            await on_death(target, source)
    return DyingOutcome(
        target=target,
        source=source,
        entered_at_health=entered_at,
        rescues=tuple(rescues),
        died=not state.players[target].alive,
        health_after=state.players[target].health,
    )


class BasicUsePrototype:
    """Standalone target-deck table for basic-use settlement experiments.

    The caller supplies public policies for every seat and opens each play
    phase via :meth:`enter_play`. No fixture skills or shortcuts participate.
    Trace v6 records engine operations and choices; replay is not added here.

    Passing ``roles`` opts into the candidate eight-seat identity contract.
    That layer validates the exact role multiset at seats 1..8, requires the
    lord at first-player seat 1 and the candidate four-card initial deal. It
    applies the lord's maximum and starting health bonus, projects
    public/private role observations, settles confirmed-death obligations and
    records ``victory`` when terminal. It does not randomly assign roles, run
    turns automatically or implement any general skill. Without ``roles`` the
    original role-free table keeps its configurable deal and seat count.

    Public policies are the normal decision source. Trusted composition code
    may instead inject a ``decision_oracle`` and optional ``chance_oracle``
    (for example the trace playback adapters) without passing policies; both
    answer through the same engine protocol and do not alter rule semantics.
    """

    def __init__(
        self,
        policies: Mapping[PlayerId, Policy] | None = None,
        *,
        players: int = 3,
        deck: tuple[Card, ...] | None = None,
        seed: int = 7,
        deal: int = 4,
        roles: Mapping[PlayerId, Role] | None = None,
        game_id: str = "standard-military-basic-use-prototype",
        decision_oracle: DecisionOracle | None = None,
        chance_oracle: ChanceOracle | None = None,
    ) -> None:
        if isinstance(players, bool) or not isinstance(players, int) or players < 2:
            raise ValueError("prototype needs at least two players")
        if isinstance(deal, bool) or not isinstance(deal, int) or not 0 <= deal <= 4:
            raise ValueError("prototype deal count must be an integer from 0 to 4")
        roster = None if roles is None else dict(roles)
        if roster is not None:
            if players != STANDARD_EIGHT_PLAYER_IDENTITY.player_count:
                raise IdentityContractError("identity prototype requires exactly eight players")
            if deal != STANDARD_EIGHT_PLAYER_IDENTITY.initial_hand_size:
                raise IdentityContractError(
                    "identity prototype requires the candidate initial deal of four cards"
                )
            lord = validate_role_assignment(roster)
            expected = {PlayerId(index + 1) for index in range(players)}
            unexpected = set(roster) - expected
            absent = expected - set(roster)
            if unexpected or absent:
                raise IdentityContractError(
                    "identity prototype roster must match seats 1..8 exactly; "
                    f"unexpected {sorted(unexpected)!r}, absent {sorted(absent)!r}"
                )
            if lord != PlayerId(1):
                raise IdentityContractError(
                    "identity prototype requires the lord to be first player seat 1"
                )
        cards = build_target_deck() if deck is None else deck
        maximums = tuple(
            lord_max_health(4)
            if roster is not None and roster[PlayerId(index + 1)] is Role.LORD
            else 4
            for index in range(players)
        )
        states = tuple(
            PlayerState(
                PlayerId(index + 1),
                f"seat-{index + 1}",
                index,
                maximums[index],
                maximums[index],
                role=None if roster is None else roster[PlayerId(index + 1)].value,
            )
            for index in range(players)
        )
        policy_versions: dict[str, str] = {}
        oracle: DecisionOracle
        if decision_oracle is None:
            if policies is None:
                raise ValueError("prototype requires policies for every seat or a decision oracle")
            missing = tuple(seat.id for seat in states if seat.id not in policies)
            if missing:
                raise ValueError(f"prototype requires a policy for every seat; missing {missing!r}")
            policy_oracle = PolicyDecisionOracle(policies)
            oracle = policy_oracle
            policy_versions = policy_oracle.versions
        else:
            if policies is not None:
                raise ValueError("provide either public policies or a decision oracle, not both")
            oracle = decision_oracle
        self.policy_versions = policy_versions
        self.roles: Mapping[PlayerId, Role] | None = roster
        self.identity_deaths: list[IdentityDeathSettlement] = []
        self.victory: Victory | None = None
        self._identity_interrupted = False
        state = GameState(cards, states)
        self.state = state
        deck_ref = ZoneRef(ZoneKind.DECK)
        state.place_new_cards(tuple(card.id for card in cards), deck_ref)
        for _ in range(deal):
            for seat in states:
                remaining = state.cards_in(deck_ref)
                if not remaining:
                    break
                state.move_cards((remaining[0],), ZoneRef(ZoneKind.HAND, seat.id))
        self.recorder = MemoryRecorder()
        triggers = RuleBook(ContentBundle(packages=(), skills=(), generals=(), cards=()))
        self.rules = triggers
        scheduler = TurnScheduler(
            ("play",),
            tuple(seat.id for seat in states),
            lambda player: state.players[player].alive,
        )
        self.runtime = GameRuntime(
            game_id=game_id,
            rules_version=PROTOTYPE_RULES_VERSION,
            seed=seed,
            state=state,
            scheduler=scheduler,
            triggers=triggers,
            decision_oracle=oracle,
            chance_oracle=(SeededChanceOracle(seed) if chance_oracle is None else chance_oracle),
            recorder=self.recorder,
            observer=_observe,
        )
        ensure_session(
            self.runtime,
            ContextProfiles(
                dying=self._resolve_dying,
                direct_death=self._resolve_direct_death,
                damage_resolver=deal_damage,
                settlement_closed=lambda _runtime: self._identity_interrupted,
            ),
        )
        self.context = wrap_runtime_context(self.runtime)
        self._play_phase_token = 0

    def observe(self, observer: PlayerId) -> Observation:
        """Return the prototype's role-filtered observation for one seated player."""

        if observer not in self.state.players:
            raise ValueError(f"observation requires a known seated player, got {observer!r}")
        return _observe(self.runtime, observer)

    async def _resolve_dying(
        self, ctx: RuleContext, target: PlayerId, source: PlayerId | None
    ) -> DyingOutcome:
        return await resolve_basic_dying(ctx, target, source, on_death=self._settle_identity_death)

    async def _resolve_direct_death(
        self, ctx: RuleContext, target: PlayerId, reason: str
    ) -> DirectDeathOutcome:
        state = ctx._engine.state
        if target not in state.players:
            raise RuleViolation(f"direct death needs a known target, got {target!r}")
        if not isinstance(reason, str) or not reason.strip():
            raise RuleViolation("direct death needs a non-empty reason")
        player = state.players[target]
        if self.victory is not None or self._identity_interrupted:
            return DirectDeathOutcome(
                target,
                reason,
                died=not player.alive,
                aborted_by_terminal=player.alive,
            )
        if not player.alive:
            return DirectDeathOutcome(target, reason, died=True)
        if player.max_health > 0 or player.health > 0:
            raise RuleViolation("direct death requires nonpositive current and maximum health")
        await die(ctx, target, None)
        await self._settle_identity_death(target, None)
        return DirectDeathOutcome(target, reason, died=not state.players[target].alive)

    async def _settle_identity_death(self, target: PlayerId, source: PlayerId | None) -> None:
        """Execute candidate identity death obligations after shared cleanup.

        The pure contract decides rewards/penalties; this table moves actual
        cards through the engine. A killer of a rebel draws the top three real
        cards (no recycling; a short deck fails after death and closes the
        table). A lord who killed a loyalist discards every card in the
        contract's hand/equipment/judgment zones as one batch, in that zone
        order, with no player choice. Victory is then evaluated from the post-consequence
        living set and stored immediately. The already committed use finishes
        its engine event and physical-card bookkeeping, but no further policy
        decision or new prototype action is accepted. A failed consequence
        closes the table rather than leaving it playable in a half-settled
        state. Role-free tables never enter this hook.
        """

        roles = self.roles
        if roles is None:
            return
        try:
            consequences = death_consequences(roles, deceased=target, killer=source)
            drawn: tuple[CardId, ...] = ()
            discarded: tuple[CardId, ...] = ()
            if consequences.draw_reward is not None:
                reward = consequences.draw_reward
                drawn = await self.runtime.draw_cards(
                    reward.player, reward.count, reason="identity prototype: rebel kill reward"
                )
            if consequences.forced_discard is not None:
                penalty = consequences.forced_discard
                cards: list[CardId] = []
                for area in penalty.zones:
                    if area == "hand":
                        cards.extend(self.state.hand(penalty.player))
                    elif area == "equipment":
                        cards.extend(
                            self.state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, penalty.player))
                        )
                    elif area == "judge":
                        cards.extend(self.state.cards_in(ZoneRef(ZoneKind.JUDGE, penalty.player)))
                    else:
                        raise RuleViolation(f"unsupported identity penalty zone {area!r}")
                discarded = tuple(cards)
                if discarded:
                    await self.runtime.move_cards(
                        discarded,
                        ZoneRef(ZoneKind.DISCARD),
                        reason=(
                            "identity prototype: lord killed a loyalist; "
                            "discard all character-area cards"
                        ),
                        actor=penalty.player,
                    )
            self.identity_deaths.append(IdentityDeathSettlement(consequences, drawn, discarded))
            alive = {player.id for player in self.state.alive_players()}
            self.victory = victory(roles, alive=alive)
        except Exception:
            self._identity_interrupted = True
            raise

    def _require_active_game(self) -> None:
        if self.victory is not None:
            raise UseRejected("identity game has ended; no further prototype actions are accepted")
        if self._identity_interrupted:
            raise UseRejected("identity death settlement failed; the prototype table is closed")

    def enter_play(self, turn: int, player: PlayerId) -> None:
        """Open a distinct play-phase instance for a living player.

        Each call allocates a new phase token regardless of turn number. The
        prototype has no skill or scheduler support for reopening a phase;
        callers must open each real phase once. Turn numbers are recorded in
        the trace and the token owns Slash use accounting. A terminal identity
        table rejects every further phase opening.
        """

        self._require_active_game()
        if player not in self.state.players or not self.state.players[player].alive:
            raise UseRejected("a dead or unknown player cannot start a play phase")
        self._play_phase_token += 1
        self.runtime.set_phase_context(turn, player, "play")

    async def enter_play_effect(self, turn: int, player: PlayerId) -> None:
        """Effect-mediated play-phase entry used inside a driven game run."""

        self._require_active_game()
        if player not in self.state.players or not self.state.players[player].alive:
            raise UseRejected("a dead or unknown player cannot start a play phase")
        self._play_phase_token += 1
        await self.runtime.set_phase_context_effect(turn, player, "play")

    def _require_supported_table(self) -> None:
        self._require_active_game()
        if self.state.cards_in(ZoneRef(ZoneKind.PROCESSING)):
            raise UseRejected("the prototype has no workflow for cards left in processing")
        for player in self.state.players.values():
            if player.skills:
                raise UseRejected("skills are outside this prototype slice")
            equipment = self.state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, player.id))
            if equipment:
                for equipped in equipment:
                    name = self.state.cards[equipped].name
                    if (
                        not is_candidate_mount(name)
                        and not is_supported_candidate_weapon(name)
                        and not is_supported_candidate_armor(name)
                    ):
                        raise UseRejected(
                            "equipment effects are outside this prototype slice; only passive "
                            "candidate mounts, self-contained candidate weapons "
                            "诸葛连弩/古锭刀/寒冰剑/贯石斧/青釭剑/麒麟弓/朱雀羽扇 and "
                            "candidate armors "
                            "八卦阵/仁王盾/藤甲 are supported"
                        )
                try:
                    equipped_mounts(self.state, player.id)
                    equipped_weapon(self.state, player.id)
                    equipped_armor(self.state, player.id)
                except (EquipmentGeometryError, ArmorEffectError) as error:
                    raise UseRejected(f"unsupported equipment state: {error}") from error
            if self.state.cards_in(ZoneRef(ZoneKind.JUDGE, player.id)):
                raise UseRejected("judgment-area cards are outside this prototype slice")

    def _require_play_card(
        self,
        user: PlayerId,
        card: CardId,
        name: str | frozenset[str],
        *,
        label: str = "杀",
    ) -> None:
        if user not in self.state.players or not self.state.players[user].alive:
            raise UseRejected("only a living player may use a card")
        if self.state.current_player != user or self.state.current_phase != "play":
            raise UseRejected("prototype card uses require the user's own entered play phase")
        if card not in self.state.hand(user):
            raise UseRejected("the physical card is not in the user's hand")
        actual = self.state.cards[card].name
        if isinstance(name, str):
            if actual != name:
                raise UseRejected(f"this prototype action requires a physical {name}")
        elif actual not in name:
            raise UseRejected(f"this prototype action requires a physical {label}")

    async def _resolve_nullification(
        self, target_card: CardId
    ) -> tuple[bool, tuple[NullificationUse, ...]]:
        """Resolve one before-effect response window around ``target_card``.

        The selected historical draft (``sn=112``) orders multiple characters
        responding at one timing from the current turn player counterclockwise
        (ascending prototype seats). The draft explicitly notes that some
        online implementations use a different Wuxie prompt; this candidate
        follows the general rule, starting every nested window afresh at the
        turn player. Each living player holding at least one physical
        无懈可击 is offered their own cards once. Declines advance the cursor;
        the first actual use immediately starts the nested use flow of that
        无懈可击, whose target is ``target_card``. As in the draft's
        before-effect flow (``sn=117``), the outer window ends when that
        response card's use flow finishes, so it does not resume for others.

        Returns ``(canceled, uses)`` where ``canceled`` says whether an
        effective 无懈可击 took effect against ``target_card``, and ``uses``
        contains every commitment in this nested chain in chronological order.
        The caller has already put ``target_card`` in the public processing
        zone. A rejected policy answer propagates without rolling back an
        already accepted use; processing cards then make the table fail closed.
        """

        state = self.state
        processing = state.cards_in(ZoneRef(ZoneKind.PROCESSING))
        if target_card not in processing:
            raise RuleViolation("prototype nullification target must be in processing")
        current = state.current_player
        if current is None:
            raise RuleViolation("prototype nullification requires a current turn player")
        seats = tuple(
            player.id
            for player in sorted(state.players.values(), key=lambda item: item.seat)
            if player.alive
        )
        if current not in seats:
            raise RuleViolation("prototype nullification requires a living current turn player")
        positions = {player: index for index, player in enumerate(seats)}
        target_name = state.cards[target_card].name
        cursor = current
        for _ in range(len(seats)):
            responder = cursor
            held_nullifiers = tuple(
                card for card in state.hand(responder) if state.cards[card].name == NULLIFY
            )
            chosen: CardId | None = None
            if held_nullifiers:
                options: tuple[ChoiceOption[CardId], ...] = tuple(
                    ChoiceOption(f"使用{describe(state.cards[card])}", card)
                    for card in held_nullifiers
                )
                chosen = await self.context.choose(
                    responder,
                    Optional(
                        f"是否使用一张【无懈可击】抵消【{target_name}】？",
                        Options("请选择要使用的【无懈可击】", options),
                    ),
                    reason="standard_military.prototype/nullify",
                )
            if chosen is not None:
                if chosen not in held_nullifiers or chosen not in state.hand(responder):
                    raise UseRejected("nullification response no longer selects a held 无懈可击")
                await self.runtime.move_cards(
                    (chosen,),
                    ZoneRef(ZoneKind.PROCESSING),
                    reason="basic-use prototype: commit 无懈可击 use",
                    actor=responder,
                )
                canceled_nested, nested_uses = await self._resolve_nullification(chosen)
                effective = not canceled_nested
                disposition = "takes effect" if effective else "is canceled"
                await self.runtime.move_cards(
                    (chosen,),
                    ZoneRef(ZoneKind.DISCARD),
                    reason=f"basic-use prototype: 无懈可击 {disposition}; placed in discard",
                    actor=responder,
                )
                committed = NullificationUse(responder, chosen, target_card, effective)
                return effective, (committed, *nested_uses)
            cursor = seats[(positions[responder] + 1) % len(seats)]
        return False, ()

    async def use_slash(self, user: PlayerId, card: CardId, target: PlayerId) -> BasicUseResult:
        """Use a physical Slash face against one living target in candidate range.

        ``杀`` requests typed normal damage, ``火杀`` fire damage and ``雷杀``
        thunder damage. Candidate directed distance must not exceed base one
        or the equipped supported weapon's printed range. One Slash per entered
        play phase is allowed unless an equipped candidate 诸葛连弩 removes
        that limit. Base one damage may gain +1 from armed Wine and, when an
        equipped candidate 古锭刀's owner damages a target whose hand is empty
        at application, its printed +1. An equipped candidate 麒麟弓 offers
        its owner an optional confirm after positive damage to discard one
        target mount card (choosing among two when present). Candidate 仁王盾
        invalidates a black physical Slash against its owner as target;
        candidate 藤甲 invalidates a normal Slash and adds +1 to incoming
        fire damage (not thunder or outgoing damage). Candidate 青釭剑 makes
        its owner's Slash ignore the target's armor: no armor invalidation,
        no 八卦阵 offer and no 藤甲 fire bonus. Candidate 八卦阵, worn by the
        target, first asks that
        owner whether to perform a judgment whenever a 闪 is needed and the
        shared judgment operation has a card to supply. Accepting reveals and
        discards the actual top judgment card through ``RuleContext.judge``:
        red (heart/diamond) yields a virtual Evade, returning ``evaded`` with
        no physical ``response_card`` and leaving the hand untouched; black
        continues to the ordinary physical-闪 question or damage. Declining
        performs no judgment and continues the same way. Candidate 贯石斧,
        after either a physical 闪 or red 八卦阵 virtual 闪 and while the
        target is alive, asks its wearer to optionally discard two own cards
        from hand/equipment to restore this Slash's damage; the forced damage
        retains the preceding response/judgment observation. No skill, chained
        elemental transmission or other armor/weapon effect is applied; Duel
        damage never receives either weapon or armor modifiers. The use is
        committed by recording this phase's Slash count and moving
        the physical card to the public processing area before asking for
        Evade. A policy error or illegal response after commitment aborts the
        action without rolling back that use; the card stays in processing and
        the table then rejects further prototype actions. Lethal damage
        delegates to :func:`resolve_basic_dying` through this table's explicit
        context, not the fixture dying defaults. If this user committed Wine
        method 1 in the same turn and this is their next Slash, the Wine bonus
        is consumed on commitment, whatever the damage nature or whether Evade
        later cancels the Slash. Armor invalidation is observed only after
        that commitment: it returns ``invalidated`` without asking for Evade
        or requesting damage, and the physical Slash is discarded. A judgment
        performed for 八卦阵 is reported in ``bagua_judgment`` and as the
        public ``judgment`` trace event; it is one-shot and never offers the
        armor again while that same judgment is being performed. The
        ``damaged`` result carries the typed damage nature and
        ``damage.dying`` outcome when lethal.
        """

        self._require_supported_table()
        self._require_play_card(user, card, SLASH_FACES)
        if target not in self.state.players or not self.state.players[target].alive:
            raise UseRejected("Slash target must be another living player")
        if target == user:
            raise UseRejected("Slash target must be another living player")
        if self.state.players[target].health <= 0:
            raise UseRejected("Slash target must have positive health")
        try:
            distance = candidate_distance(self.state, user, target).distance
            weapon = equipped_weapon(self.state, user)
            armor = equipped_armor(self.state, target)
        except EquipmentGeometryError as error:  # pragma: no cover - table check rejects first
            raise UseRejected(f"unsupported equipment geometry: {error}") from error
        except ArmorEffectError as error:  # pragma: no cover - table check rejects first
            raise UseRejected(f"unsupported armor state: {error}") from error
        ignores_target_armor = weapon is not None and weapon.ignores_target_armor
        attack_range = 1 if weapon is None else weapon.attack_range
        if distance > attack_range:
            raise UseRejected(
                f"target is outside prototype candidate attack range {attack_range} "
                "after mount distance and supported printed weapon range"
            )
        mark = f"slash_used_phase_{self._play_phase_token}"
        used_this_phase = self.runtime.mark(user, MARK_NAMESPACE, mark)
        if used_this_phase != 0 and (weapon is None or not weapon.ignores_slash_limit):
            raise UseRejected("prototype permits one Slash use per entered play phase")

        await self.runtime.set_mark_effect(user, MARK_NAMESPACE, mark, used_this_phase + 1)
        pending_key = "wine_pending_turn_plus_one"
        bonus = self.runtime.mark(user, MARK_NAMESPACE, pending_key) == self.state.turn_number + 1
        if bonus:
            # The next Slash declared this turn consumes Wine method 1 even if
            # an Evade later cancels that Slash.
            await self.runtime.set_mark_effect(user, MARK_NAMESPACE, pending_key, 0)
        await self.runtime.move_cards(
            (card,),
            ZoneRef(ZoneKind.PROCESSING),
            reason="basic-use prototype: commit Slash use",
            actor=user,
        )
        nature = _SLASH_DAMAGE_NATURE[self.state.cards[card].name]
        nature_changed_by: str | None = None
        if (
            weapon is not None
            and weapon.changes_normal_slash_to_fire
            and self.state.cards[card].name == SLASH
            and await self.context.confirm(
                user,
                "是否发动【朱雀羽扇】将普通【杀】改为火【杀】？",
                reason="standard_military.prototype/zhuque_fan",
                accept_label="发动朱雀羽扇",
                decline_label="不发动",
            )
        ):
            nature = DamageNature.FIRE
            nature_changed_by = "朱雀羽扇"
        if (
            not ignores_target_armor
            and armor is not None
            and armor_invalidates_slash(armor, self.state.cards[card], nature=nature)
        ):
            await self.runtime.move_cards(
                (card,),
                ZoneRef(ZoneKind.DISCARD),
                reason=f"basic-use prototype: candidate {armor.name} makes Slash ineffective",
                actor=user,
            )
            return BasicUseResult(
                "invalidated",
                user,
                card,
                (target,),
                nature_changed_by=nature_changed_by,
            )

        bagua_judgment: BaguaJudgment | None = None
        response_card: CardId | None = None
        evaded = False
        if not ignores_target_armor and armor is not None and armor.optional_judgment_evade:
            # The shared Judge action needs at least one card in deck or
            # discard; do not offer an activation that cannot execute. The
            # Slash itself is already in processing, not a judgment card source.
            can_judge = bool(
                self.state.cards_in(ZoneRef(ZoneKind.DECK))
                or self.state.cards_in(ZoneRef(ZoneKind.DISCARD))
            )
            if can_judge:
                armor_card = next(
                    item
                    for item in self.state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, target))
                    if self.state.cards[item].name == armor.name
                )
                if await self.context.confirm(
                    target,
                    "是否发动【八卦阵】进行判定？若判定结果为红色，视为打出一张【闪】。",
                    reason="standard_military.prototype/bagua",
                    accept_label="发动八卦阵",
                    decline_label="不发动",
                ):
                    # This one-shot path has no re-entry between the answer and
                    # the judgment result, so the armor cannot trigger again
                    # during its own judgment. A red result finishes this
                    # Evade need with a virtual card and no hand card is moved.
                    judged = await self.context.judge(target, reason="八卦阵")
                    produced = armor_judgment_evades(armor, judged)
                    bagua_judgment = BaguaJudgment(
                        owner=target,
                        armor_card=armor_card,
                        judgment_card=judged.id,
                        name=judged.name,
                        suit=judged.suit,
                        rank=judged.rank,
                        red=is_red(judged),
                        produced_evade=produced,
                    )
                    evaded = produced

        if not evaded:
            evades = tuple(
                option
                for option in self.state.hand(target)
                if self.state.cards[option].name == EVADE
            )
            chosen: CardId | None = None
            if evades:
                options: tuple[ChoiceOption[CardId], ...] = tuple(
                    ChoiceOption(f"打出{describe(self.state.cards[current])}", current)
                    for current in evades
                )
                chosen = await self.context.choose(
                    target,
                    Optional(
                        "是否打出一张「闪」抵消此【杀】？",
                        Options("请选择要打出的「闪」", options),
                    ),
                    reason="standard_military.prototype/evade",
                )
            if chosen is not None:
                if chosen not in evades or chosen not in self.state.hand(target):
                    raise UseRejected("response no longer selects an Evade held by the target")
                await self.runtime.move_cards(
                    (chosen,),
                    ZoneRef(ZoneKind.DISCARD),
                    reason="basic-use prototype: Evade responds to Slash",
                    actor=target,
                )
                response_card = chosen
                evaded = True

        forced_by: str | None = None
        discarded_cards: tuple[CardId, ...] = ()
        if evaded:
            forced = await self._resolve_prototype_axe(user, target, weapon)
            if forced is None:
                await self.runtime.move_cards(
                    (card,),
                    ZoneRef(ZoneKind.DISCARD),
                    reason="basic-use prototype: Slash evaded and placed in discard",
                    actor=user,
                )
                return BasicUseResult(
                    "evaded",
                    user,
                    card,
                    (target,),
                    response_card=response_card,
                    bagua_judgment=bagua_judgment,
                    nature_changed_by=nature_changed_by,
                )
            discarded_cards = forced
            forced_by = "贯石斧"

        if (
            weapon is not None
            and weapon.prevent_slash_damage_discard_count > 0
            and (
                self.state.hand(target) or self.state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, target))
            )
            and await self.context.confirm(
                user,
                "是否发动【寒冰剑】防止此伤害，依次弃置目标两张牌？",
                reason="standard_military.prototype/hanbing_sword",
                accept_label="发动寒冰剑",
                decline_label="不发动",
            )
        ):
            discarded: list[CardId] = []
            for index in range(weapon.prevent_slash_damage_discard_count):
                chosen_card = await self._choose_target_area_card(
                    user,
                    target,
                    prompt=f"请选择要弃置的目标第{index + 1}张牌",
                    reason="standard_military.prototype/hanbing_sword_choice",
                )
                if chosen_card is None:
                    break
                await self.runtime.move_cards(
                    (chosen_card,),
                    ZoneRef(ZoneKind.DISCARD),
                    reason="basic-use prototype: 寒冰剑 discards target card",
                    actor=user,
                )
                discarded.append(chosen_card)
            await self.runtime.move_cards(
                (card,),
                ZoneRef(ZoneKind.DISCARD),
                reason="basic-use prototype: Slash damage prevented and placed in discard",
                actor=user,
            )
            return BasicUseResult(
                "prevented",
                user,
                card,
                (target,),
                bagua_judgment=bagua_judgment,
                nature_changed_by=nature_changed_by,
                prevented_by="寒冰剑",
                discarded_cards=tuple(discarded),
            )
        amount = 2 if bonus else 1
        if weapon is not None and weapon.empty_hand_slash_bonus and not self.state.hand(target):
            # Candidate 古锭刀 contribution is applied only to damage actually
            # about to be dealt by this Slash; armor invalidation and a played
            # Evade have already returned above.
            amount += weapon.empty_hand_slash_bonus
        if not ignores_target_armor and armor is not None and nature is DamageNature.FIRE:
            # Only the armor worn by the receiving target can add fire damage.
            amount += armor.fire_damage_bonus
        damage = await self.context.damage(
            user,
            target,
            amount,
            nature=nature,
            card=card,
        )
        discarded_mount: CardId | None = None
        if (
            weapon is not None
            and weapon.discards_mount_on_slash_damage
            and damage.dealt > 0
            and self.state.players[target].alive
        ):
            mounts = tuple(
                item
                for item in self.state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, target))
                if is_candidate_mount(self.state.cards[item].name)
            )
            if mounts and await self.context.confirm(
                user,
                "是否发动【麒麟弓】弃置目标装备区里的一张坐骑牌？",
                reason="standard_military.prototype/qilin_bow",
                accept_label="发动麒麟弓",
                decline_label="不发动",
            ):
                if len(mounts) == 1:
                    chosen_mount = mounts[0]
                else:
                    mount_options = tuple(
                        ChoiceOption(f"坐骑：{describe(self.state.cards[item])}", item)
                        for item in mounts
                    )
                    chosen_mount = await self.context.choose(
                        user,
                        Options("请选择要弃置的一张坐骑牌", mount_options),
                        reason="standard_military.prototype/qilin_bow_choice",
                    )
                    if chosen_mount not in mounts or chosen_mount not in self.state.cards_in(
                        ZoneRef(ZoneKind.EQUIPMENT, target)
                    ):
                        raise UseRejected(
                            "Qilin Bow choice no longer selects an equipped target mount"
                        )
                await self.runtime.move_cards(
                    (chosen_mount,),
                    ZoneRef(ZoneKind.DISCARD),
                    reason="basic-use prototype: 麒麟弓 discards target mount",
                    actor=user,
                )
                discarded_mount = chosen_mount
        await self.runtime.move_cards(
            (card,),
            ZoneRef(ZoneKind.DISCARD),
            reason="basic-use prototype: Slash settled and placed in discard",
            actor=user,
        )
        return BasicUseResult(
            "damaged",
            user,
            card,
            (target,),
            damage=damage,
            response_card=response_card,
            bagua_judgment=bagua_judgment,
            discarded_mount=discarded_mount,
            nature_changed_by=nature_changed_by,
            forced_by=forced_by,
            discarded_cards=discarded_cards,
        )

    async def use_duel(self, user: PlayerId, card: CardId, target: PlayerId) -> BasicUseResult:
        """Use 决斗 against any other living target, with nested 无懈可击 first.

        The physical Duel is committed to processing and passes through the
        same candidate before-effect nullification chain as 无中生有. An
        effective outermost 无懈可击 cancels it without any Slash request.
        Otherwise the target is asked first and the two participants alternate
        optional responses to actually play a held Slash card (normal, fire or
        thunder face) to discard. No card means no empty decision; declining
        keeps every held card. The first participant not to play takes one
        normal damage from the other participant as the Duel's effect, then
        the Duel moves to discard even if that damage was lethal.

        These are plays ("打出"), not Slash uses ("使用"): they do not write
        the phase Slash mark, do not consume Wine method 1's armed bonus, and
        Wine does not increase this Duel's damage. Illegal Slash responses
        propagate as rejected decisions after the Duel was committed and do
        not roll back its processing state. Other players are not asked for
        Slash; no distance limit, skills, elemental damage or multi-target
        Duel variants participate.
        """

        self._require_supported_table()
        self._require_play_card(user, card, DUEL)
        if target not in self.state.players or not self.state.players[target].alive:
            raise UseRejected("Duel target must be another living player")
        if target == user:
            raise UseRejected("Duel target must be another living player")
        await self.runtime.move_cards(
            (card,),
            ZoneRef(ZoneKind.PROCESSING),
            reason="basic-use prototype: commit 决斗 use",
            actor=user,
        )
        canceled, nullifications = await self._resolve_nullification(card)
        if canceled:
            await self.runtime.move_cards(
                (card,),
                ZoneRef(ZoneKind.DISCARD),
                reason="basic-use prototype: 决斗 canceled by 无懈可击; placed in discard",
                actor=user,
            )
            return BasicUseResult("nullified", user, card, (target,), nullifications=nullifications)

        played: list[DuelSlash] = []
        responder = target
        other = user
        while True:
            slash_cards = tuple(
                held
                for held in self.state.hand(responder)
                if self.state.cards[held].name in SLASH_FACES
            )
            chosen: CardId | None = None
            if slash_cards:
                options: tuple[ChoiceOption[CardId], ...] = tuple(
                    ChoiceOption(f"打出{describe(self.state.cards[held])}", held)
                    for held in slash_cards
                )
                chosen = await self.context.choose(
                    responder,
                    Optional(
                        "是否打出一张【杀】响应【决斗】？",
                        Options("请选择要打出的【杀】", options),
                    ),
                    reason="standard_military.prototype/duel_slash",
                )
            if chosen is None:
                break
            if chosen not in slash_cards or chosen not in self.state.hand(responder):
                raise UseRejected("duel response no longer selects a held 杀")
            await self.runtime.move_cards(
                (chosen,),
                ZoneRef(ZoneKind.DISCARD),
                reason="basic-use prototype: Slash played in response to Duel",
                actor=responder,
            )
            played.append(DuelSlash(responder, chosen))
            responder, other = other, responder

        damage = await self.context.damage(
            other, responder, 1, nature=DamageNature.NORMAL, card=card
        )
        await self.runtime.move_cards(
            (card,),
            ZoneRef(ZoneKind.DISCARD),
            reason="basic-use prototype: Duel resolved and placed in discard",
            actor=user,
        )
        return BasicUseResult(
            "damaged",
            user,
            card,
            (target,),
            damage=damage,
            duel_slashes=tuple(played),
            nullifications=nullifications,
        )

    async def _choose_hidden_target_hand_card(
        self, user: PlayerId, target: PlayerId, *, prompt: str, reason: str
    ) -> CardId | None:
        """Let ``user`` pick an actual target hand card without seeing its face.

        All offered cards have the same public label; only the per-decision
        handles distinguish their hidden values. No decision is made when the
        target's hand is empty. The caller rechecks that the returned actual
        card is still held before moving it.
        """

        held = tuple(self.state.hand(target))
        if not held:
            return None
        options: tuple[ChoiceOption[CardId], ...] = tuple(
            ChoiceOption("目标的一张暗置手牌", card) for card in held
        )
        chosen = await self.context.choose(user, Options(prompt, options), reason=reason)
        if chosen not in held or chosen not in self.state.hand(target):
            raise UseRejected("hidden-hand choice no longer selects a card held by the target")
        return chosen

    async def _resolve_prototype_axe(
        self,
        user: PlayerId,
        target: PlayerId,
        weapon: EquippedWeapon | None,
    ) -> tuple[CardId, ...] | None:
        """Offer 贯石斧's optional discard-two forced damage after an Evade."""

        if weapon is None or not weapon.forces_damage_after_evade:
            return None
        if not self.state.players[target].alive:
            return None
        own_cards = len(self.state.hand(user)) + len(
            self.state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, user))
        )
        if own_cards < 2:
            return None
        if not await self.context.confirm(
            user,
            "是否发动【贯石斧】弃置两张牌，使此【杀】仍然造成伤害？",
            reason="standard_military.prototype/guan_shi_axe",
            accept_label="发动贯石斧",
            decline_label="不发动",
        ):
            return None
        discarded: list[CardId] = []
        for index in range(2):
            held = tuple(self.state.hand(user))
            equipped = tuple(self.state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, user)))
            options: tuple[ChoiceOption[CardId], ...] = tuple(
                ChoiceOption(f"手牌：{describe(self.state.cards[card])}", card) for card in held
            ) + tuple(
                ChoiceOption(f"装备区：{describe(self.state.cards[card])}", card)
                for card in equipped
            )
            chosen = await self.context.choose(
                user,
                Options(f"请选择要弃置的第{index + 1}张牌", options),
                reason="standard_military.prototype/guan_shi_axe_choice",
            )
            if (chosen in held and chosen in self.state.hand(user)) or (
                chosen in equipped
                and chosen in self.state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, user))
            ):
                pass
            else:
                raise UseRejected("Guan Shi Axe choice no longer selects a card held by the user")
            await self.runtime.move_cards(
                (chosen,),
                ZoneRef(ZoneKind.DISCARD),
                reason="basic-use prototype: 贯石斧 discards cost card",
                actor=user,
            )
            discarded.append(chosen)
        return tuple(discarded)

    async def _choose_target_area_card(
        self, user: PlayerId, target: PlayerId, *, prompt: str, reason: str
    ) -> CardId | None:
        """Let ``user`` pick one target hand or equipment card via opaque options."""

        held = tuple(self.state.hand(target))
        equipped = tuple(self.state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, target)))
        if not held and not equipped:
            return None
        options: tuple[ChoiceOption[CardId], ...] = tuple(
            ChoiceOption("目标的一张暗置手牌", card) for card in held
        ) + tuple(
            ChoiceOption(f"装备区：{describe(self.state.cards[card])}", card) for card in equipped
        )
        chosen = await self.context.choose(user, Options(prompt, options), reason=reason)
        if (chosen in held and chosen in self.state.hand(target)) or (
            chosen in equipped
            and chosen in self.state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, target))
        ):
            return chosen
        raise UseRejected("area choice no longer selects a card held by the target")

    async def use_dismantle(self, user: PlayerId, card: CardId, target: PlayerId) -> BasicUseResult:
        """Use 过河拆桥 to discard one hidden hand card of another living target.

        Only the hand area is selectable; passive candidate mounts may be
        equipped elsewhere on the table, but this trick does not choose
        equipment or judgment cards. The target must hold at least one hand
        card at commit and may be at any candidate distance. After a canceled nullification
        exchange the target might have spent its last hand card; then no
        choice is made and the resolved trick returns ``status="no_card"``.
        Otherwise the user chooses one of the target's actual hand cards by
        opaque handle and identical hidden labels, and it moves to discard.
        """

        self._require_supported_table()
        self._require_play_card(user, card, DISMANTLE)
        if target not in self.state.players or not self.state.players[target].alive:
            raise UseRejected("过河拆桥 target must be another living player")
        if target == user:
            raise UseRejected("过河拆桥 target must be another living player")
        if not self.state.hand(target):
            raise UseRejected("过河拆桥 target must have a hand card in this prototype")
        await self.runtime.move_cards(
            (card,),
            ZoneRef(ZoneKind.PROCESSING),
            reason="basic-use prototype: commit 过河拆桥 use",
            actor=user,
        )
        canceled, nullifications = await self._resolve_nullification(card)
        if canceled:
            await self.runtime.move_cards(
                (card,),
                ZoneRef(ZoneKind.DISCARD),
                reason="basic-use prototype: 过河拆桥 canceled by 无懈可击; placed in discard",
                actor=user,
            )
            return BasicUseResult("nullified", user, card, (target,), nullifications=nullifications)
        chosen = await self._choose_hidden_target_hand_card(
            user,
            target,
            prompt="请选择要弃置的目标手牌",
            reason="standard_military.prototype/dismantle_hand",
        )
        if chosen is None:
            await self.runtime.move_cards(
                (card,),
                ZoneRef(ZoneKind.DISCARD),
                reason="basic-use prototype: 过河拆桥 resolved with no target hand card",
                actor=user,
            )
            return BasicUseResult("no_card", user, card, (target,), nullifications=nullifications)
        await self.runtime.move_cards(
            (chosen,),
            ZoneRef(ZoneKind.DISCARD),
            reason="basic-use prototype: 过河拆桥 discards chosen target hand card",
            actor=user,
        )
        await self.runtime.move_cards(
            (card,),
            ZoneRef(ZoneKind.DISCARD),
            reason="basic-use prototype: 过河拆桥 resolved and placed in discard",
            actor=user,
        )
        return BasicUseResult(
            "discarded",
            user,
            card,
            (target,),
            nullifications=nullifications,
            target_hand_card=chosen,
        )

    async def use_snatch(self, user: PlayerId, card: CardId, target: PlayerId) -> BasicUseResult:
        """Use 顺手牵羊 to gain one hidden hand card at prototype base distance one.

        Hand area only, another living target with at least one hand card, and
        the candidate directed distance after passive equipped mounts must
        equal one. Shares the
        same candidate nested nullification handling and hidden-hand choice as
        :meth:`use_dismantle`; the chosen actual card is appended to the user's
        hand instead of being discarded. If a failed nullification exchange
        emptied the target's hand, returns ``status="no_card"`` and gains
        nothing. The trick itself always leaves processing to discard once
        resolved or canceled.
        """

        self._require_supported_table()
        self._require_play_card(user, card, SNATCH)
        if target not in self.state.players or not self.state.players[target].alive:
            raise UseRejected("顺手牵羊 target must be another living player")
        if target == user:
            raise UseRejected("顺手牵羊 target must be another living player")
        try:
            distance = candidate_distance(self.state, user, target).distance
        except EquipmentGeometryError as error:  # pragma: no cover - table check rejects first
            raise UseRejected(f"unsupported equipment geometry: {error}") from error
        if distance != 1:
            raise UseRejected(
                "顺手牵羊 target must be at prototype candidate distance 1 after mounts"
            )
        if not self.state.hand(target):
            raise UseRejected("顺手牵羊 target must have a hand card in this prototype")
        await self.runtime.move_cards(
            (card,),
            ZoneRef(ZoneKind.PROCESSING),
            reason="basic-use prototype: commit 顺手牵羊 use",
            actor=user,
        )
        canceled, nullifications = await self._resolve_nullification(card)
        if canceled:
            await self.runtime.move_cards(
                (card,),
                ZoneRef(ZoneKind.DISCARD),
                reason="basic-use prototype: 顺手牵羊 canceled by 无懈可击; placed in discard",
                actor=user,
            )
            return BasicUseResult("nullified", user, card, (target,), nullifications=nullifications)
        chosen = await self._choose_hidden_target_hand_card(
            user,
            target,
            prompt="请选择要获得的目标手牌",
            reason="standard_military.prototype/snatch_hand",
        )
        if chosen is None:
            await self.runtime.move_cards(
                (card,),
                ZoneRef(ZoneKind.DISCARD),
                reason="basic-use prototype: 顺手牵羊 resolved with no target hand card",
                actor=user,
            )
            return BasicUseResult("no_card", user, card, (target,), nullifications=nullifications)
        await self.runtime.move_cards(
            (chosen,),
            ZoneRef(ZoneKind.HAND, user),
            reason="basic-use prototype: 顺手牵羊 gains chosen target hand card",
            actor=user,
        )
        await self.runtime.move_cards(
            (card,),
            ZoneRef(ZoneKind.DISCARD),
            reason="basic-use prototype: 顺手牵羊 resolved and placed in discard",
            actor=user,
        )
        return BasicUseResult(
            "gained",
            user,
            card,
            (target,),
            nullifications=nullifications,
            target_hand_card=chosen,
        )

    async def use_equip(self, user: PlayerId, card: CardId) -> BasicUseResult:
        """Equip a candidate mount, weapon or armor into an empty printed slot.

        Requires the living user's own entered play phase and a real physical
        candidate mount (赤兔/大宛/紫骍 offensive or 的卢/绝影/爪黄飞电/骅骝
        defensive), supported candidate weapon (诸葛连弩, 古锭刀, 寒冰剑, 贯石斧, 青釭剑,
        麒麟弓 or 朱雀羽扇) or supported candidate armor (八卦阵, 仁王盾 or 藤甲) in hand. The
        corresponding printed slot must be empty: replacement is not
        implemented. The physical card moves directly from hand to the public
        equipment zone; it is not a trick, so no nullification chain is opened
        and no usage counter is written. Those weapons and armors are admitted
        only because their normalized effects fit events this prototype can
        produce; other weapons, armor (白银狮子) and treasures remain rejected
        rather than treated as stat-only cards. Candidate mounts contribute
        directional distance; the two weapons contribute printed range and
        their documented Slash count/damage effects; 八卦阵 contributes its
        optional red-judgment virtual Evade, while 仁王盾/藤甲 contribute only
        their documented incoming-Slash invalidation or incoming-fire effect.
        All general skills are ignored.
        """

        self._require_supported_table()
        allowed = candidate_mount_names() | candidate_weapon_names() | candidate_armor_names()
        self._require_play_card(user, card, allowed, label="可执行的候选装备")
        name = self.state.cards[card].name
        mount_kind = printed_mount_kind(name)
        if mount_kind is not None:
            kind: str = mount_kind
            occupied = any(item.kind == kind for item in equipped_mounts(self.state, user))
        elif is_supported_candidate_weapon(name):
            kind = "weapon"
            try:
                occupied = equipped_weapon(self.state, user) is not None
            except EquipmentGeometryError as error:  # pragma: no cover - table validated
                raise UseRejected(f"unsupported equipment geometry: {error}") from error
        elif is_supported_candidate_armor(name):
            kind = "armor"
            try:
                occupied = equipped_armor(self.state, user) is not None
            except ArmorEffectError as error:  # pragma: no cover - table validated
                raise UseRejected(f"unsupported armor state: {error}") from error
        else:  # pragma: no cover - physical-card name checked above
            raise UseRejected("use_equip requires a physical supported candidate equipment card")
        if occupied:
            raise UseRejected(
                f"prototype does not implement replacing an occupied {kind} equipment slot"
            )
        await self.runtime.move_cards(
            (card,),
            ZoneRef(ZoneKind.EQUIPMENT, user),
            reason=f"basic-use prototype: equip candidate {kind} {name}",
            actor=user,
        )
        return BasicUseResult("equipped", user, card, (user,))

    async def use_wine(self, user: PlayerId, card: CardId) -> BasicUseResult:
        """Use Wine method 1 once per turn in the user's own play phase.

        The physical Wine is committed to discard and arms +1 base damage for
        that user's next Slash committed in the same turn instance. Wine itself
        contributes only that +1; candidate 古锭刀 or target 藤甲 may add their
        own increments to a Slash that actually settles. Wine method 2 is
        offered separately by :func:`resolve_basic_dying` only to a dying
        player itself and never counts as this method's once-per-turn use.
        """

        self._require_supported_table()
        self._require_play_card(user, card, WINE)
        if self.state.players[user].health <= 0:
            raise UseRejected("Wine method 1 needs a living user not in dying")
        used_key = f"wine_method1_used_turn_{self.state.turn_number}"
        if self.runtime.mark(user, MARK_NAMESPACE, used_key) != 0:
            raise UseRejected("Wine method 1 is limited to once per turn")
        await self.runtime.set_mark_effect(user, MARK_NAMESPACE, used_key, 1)
        await self.runtime.set_mark_effect(
            user, MARK_NAMESPACE, "wine_pending_turn_plus_one", self.state.turn_number + 1
        )
        await self.runtime.move_cards(
            (card,),
            ZoneRef(ZoneKind.DISCARD),
            reason="basic-use prototype: Wine method 1 used; next Slash this turn +1",
            actor=user,
        )
        return BasicUseResult("wine_armed", user, card, (user,))

    async def use_peach(self, user: PlayerId, card: CardId) -> BasicUseResult:
        """Recover one health for the play-phase user if wounded; never while dying."""

        self._require_supported_table()
        self._require_play_card(user, card, PEACH)
        player = self.state.players[user]
        if player.health <= 0 or player.health >= player.max_health:
            raise UseRejected("Peach in play phase needs a living wounded user")
        await self.runtime.move_cards(
            (card,),
            ZoneRef(ZoneKind.DISCARD),
            reason="basic-use prototype: Peach used for recovery",
            actor=user,
        )
        recovery = await self.context.recover_health(user, 1, reason="Peach recovery", actor=user)
        return BasicUseResult("healed", user, card, (user,), recovery=recovery)

    async def use_insight(self, user: PlayerId, card: CardId) -> BasicUseResult:
        """Use 无中生有 with nested 无懈可击 responses before its draw effect.

        The pre-commit deck check still requires two existing deck cards even
        if the trick later gets canceled: recycling is outside this slice.
        After the physical trick is committed to processing, every living
        seat may use actual 无懈可击 cards through the candidate nested window
        in :meth:`_resolve_nullification`. An uncanceled 无懈可击 chain ends in
        ``status="nullified"`` with no draw; otherwise the real top two cards
        are drawn and the trick goes to discard after its effect. Either way
        the physical trick leaves processing only when its use flow finishes.
        "无中生有" is never itself an available Wuxie response; only physical
        无懈可击 in hand can be committed. Skills, other tricks, recycling and
        multi-target timing are not modeled by this candidate.
        """

        self._require_supported_table()
        self._require_play_card(user, card, INSIGHT)
        deck = self.state.cards_in(ZoneRef(ZoneKind.DECK))
        if len(deck) < 2:
            raise UseRejected("prototype draw needs two cards already in the deck; no recycle")
        await self.runtime.move_cards(
            (card,),
            ZoneRef(ZoneKind.PROCESSING),
            reason="basic-use prototype: commit 无中生有 use",
            actor=user,
        )
        canceled, nullifications = await self._resolve_nullification(card)
        if canceled:
            await self.runtime.move_cards(
                (card,),
                ZoneRef(ZoneKind.DISCARD),
                reason="basic-use prototype: 无中生有 canceled by 无懈可击; placed in discard",
                actor=user,
            )
            return BasicUseResult("nullified", user, card, (user,), nullifications=nullifications)
        drawn = await self.runtime.draw_cards(
            user, 2, reason="basic-use prototype: 无中生有 draws 2"
        )
        await self.runtime.move_cards(
            (card,),
            ZoneRef(ZoneKind.DISCARD),
            reason="basic-use prototype: 无中生有 resolved and placed in discard",
            actor=user,
        )
        return BasicUseResult(
            "drawn", user, card, (user,), drawn=drawn, nullifications=nullifications
        )


__all__ = [
    "DISMANTLE",
    "DUEL",
    "EVADE",
    "FIRE_SLASH",
    "INSIGHT",
    "MARK_NAMESPACE",
    "NULLIFY",
    "PEACH",
    "PROTOTYPE_RULES_VERSION",
    "SLASH",
    "SLASH_FACES",
    "SNATCH",
    "THUNDER_SLASH",
    "WINE",
    "BaguaJudgment",
    "BasicUsePrototype",
    "BasicUseResult",
    "DuelSlash",
    "IdentityDeathSettlement",
    "NullificationUse",
    "UseRejected",
    "alive_distance",
    "resolve_basic_dying",
]
