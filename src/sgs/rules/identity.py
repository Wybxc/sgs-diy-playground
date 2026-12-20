"""Pure candidate contract for the standard eight-player identity mode (S0.3).

This module states the mode's role arithmetic, public reveal projection and
pure death/terminal obligations. It does not itself run an identity game:
the optional non-admitted target-deck prototype in
``sgs.simulation.standard_military_basic_use`` and the production rule slice
in ``sgs.rules.standard_military.identity`` compose these functions with real
state and card movement, but a formal complete mode, full zones and a mode
scheduler remain future work. It is deliberately separate from the
non-official duel fixture.

The values are a candidate consolidation from public rule summaries, awaiting
lock against one authoritative printing/errata profile (S0.1). Version-sensitive
general selection is intentionally not guessed here; see the accompanying S0
identity manifest. Only ``Role`` values, player ids and alive/dead facts enter
these functions; no hidden state or strategy is involved.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from sgs.contracts.ids import PlayerId


class Role(StrEnum):
    LORD = "lord"
    LOYALIST = "loyalist"
    REBEL = "rebel"
    RENEGADE = "renegade"


@dataclass(frozen=True, slots=True)
class IdentityModeContract:
    """Fixed eight-player rules that are independent of a general's skills."""

    id: str
    ruleset: str
    player_count: int
    role_counts: tuple[tuple[Role, int], ...]
    initial_hand_size: int
    lord_max_health_bonus: int
    lord_is_first_player: bool
    lord_public_at_start: bool
    hidden_roles_reveal_on_death: bool
    rebel_kill_draw_count: int
    lord_kills_loyalist_discard_zones: tuple[str, ...]

    def role_deck(self) -> tuple[Role, ...]:
        """Canonical undealt role cards; assignment randomises their order."""

        cards: list[Role] = []
        for role, count in self.role_counts:
            cards.extend([role] * count)
        return tuple(cards)


STANDARD_EIGHT_PLAYER_IDENTITY = IdentityModeContract(
    id="standard.identity.eight",
    ruleset="standard-military",
    player_count=8,
    role_counts=(
        (Role.LORD, 1),
        (Role.LOYALIST, 2),
        (Role.REBEL, 4),
        (Role.RENEGADE, 1),
    ),
    initial_hand_size=4,
    lord_max_health_bonus=1,
    lord_is_first_player=True,
    lord_public_at_start=True,
    hidden_roles_reveal_on_death=True,
    rebel_kill_draw_count=3,
    # "Discard all cards" uses the defined discard operation over the
    # character's areas: hand, equipment and judgment (sn=110, sn=114, sn=115).
    lord_kills_loyalist_discard_zones=("hand", "equipment", "judge"),
)


class IdentityContractError(ValueError):
    """A roster or question does not satisfy the eight-player identity contract."""


def validate_role_assignment(roles: Mapping[PlayerId, Role]) -> PlayerId:
    """Check the exact role multiset and return the unique lord's player id."""

    contract = STANDARD_EIGHT_PLAYER_IDENTITY
    if len(roles) != contract.player_count:
        msg = f"identity mode needs {contract.player_count} seated players, got {len(roles)}"
        raise IdentityContractError(msg)
    counts = {role: 0 for role in Role}
    lord: PlayerId | None = None
    for player, role in roles.items():
        if not isinstance(player, int) or isinstance(player, bool):
            msg = f"invalid player id {player!r}"
            raise IdentityContractError(msg)
        if not isinstance(role, Role):
            msg = f"player {player} has unknown role {role!r}"
            raise IdentityContractError(msg)
        counts[role] += 1
        if role is Role.LORD:
            lord = player
    for role, expected in contract.role_counts:
        if counts[role] != expected:
            msg = f"identity role counts need {expected} {role.value}(s), got {counts[role]}"
            raise IdentityContractError(msg)
    if lord is None:  # pragma: no cover - guarded by the exact counts above
        msg = "identity roster has no lord"
        raise IdentityContractError(msg)
    return lord


def lord_max_health(base_max_health: int) -> int:
    """Apply the eight-player lord bonus to a general's printed maximum health."""

    if (
        isinstance(base_max_health, bool)
        or not isinstance(base_max_health, int)
        or base_max_health <= 0
    ):
        msg = f"base maximum health must be a positive integer, got {base_max_health!r}"
        raise IdentityContractError(msg)
    return base_max_health + STANDARD_EIGHT_PLAYER_IDENTITY.lord_max_health_bonus


def revealed_roles(
    roles: Mapping[PlayerId, Role], *, alive: set[PlayerId] | frozenset[PlayerId]
) -> dict[PlayerId, Role]:
    """Project which identities are public to every player at this snapshot.

    The lord is public from setup. Every other living identity stays hidden;
    a dead player's identity is revealed. A caller must not pass a narrower
    observer view here: this is the common public projection, not a strategy
    observation containing private guesses.
    """

    lord = validate_role_assignment(roles)
    unknown = set(alive) - set(roles)
    if unknown:
        msg = f"alive set contains players outside the roster: {sorted(unknown)}"
        raise IdentityContractError(msg)
    public: dict[PlayerId, Role] = {}
    for player, role in roles.items():
        if player == lord or player not in alive:
            public[player] = role
    return public


@dataclass(frozen=True, slots=True)
class DrawReward:
    player: PlayerId
    count: int


@dataclass(frozen=True, slots=True)
class ForcedDiscard:
    player: PlayerId
    zones: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class DeathConsequences:
    """Pure obligations created when one identified player dies.

    The runtime that executes them must first finish death-triggered skills
    that apply before identity rewards/penalties, and must stop for terminal
    victory at the required point. This value only fixes *who* is owed which
    identity consequence from the recorded killer and roles.
    """

    deceased: PlayerId
    revealed_role: Role
    draw_reward: DrawReward | None = None
    forced_discard: ForcedDiscard | None = None


def death_consequences(
    roles: Mapping[PlayerId, Role], *, deceased: PlayerId, killer: PlayerId | None
) -> DeathConsequences:
    """Derive identity rewards/penalties for one death; do not mutate state."""

    validate_role_assignment(roles)
    if deceased not in roles:
        msg = f"deceased player {deceased!r} is not in the identity roster"
        raise IdentityContractError(msg)
    if killer is not None and killer not in roles:
        msg = f"killer {killer!r} is not in the identity roster"
        raise IdentityContractError(msg)
    contract = STANDARD_EIGHT_PLAYER_IDENTITY
    deceased_role = roles[deceased]
    draw: DrawReward | None = None
    discard: ForcedDiscard | None = None
    # The historical death flow excludes the deceased themself from killer
    # rewards/penalties ("self-kill" does not count as a killer).
    actionable_killer = killer if killer != deceased else None
    if actionable_killer is not None and deceased_role is Role.REBEL:
        draw = DrawReward(actionable_killer, contract.rebel_kill_draw_count)
    if (
        actionable_killer is not None
        and deceased_role is Role.LOYALIST
        and roles[actionable_killer] is Role.LORD
    ):
        discard = ForcedDiscard(actionable_killer, contract.lord_kills_loyalist_discard_zones)
    return DeathConsequences(
        deceased=deceased,
        revealed_role=deceased_role,
        draw_reward=draw,
        forced_discard=discard,
    )


class WinningSide(StrEnum):
    LORD_SIDE = "lord_side"
    REBELS = "rebels"
    RENEGADE = "renegade"


class VictoryReason(StrEnum):
    THREATS_ELIMINATED = "all_rebels_and_renegades_dead"
    LONE_RENEGADE_SURVIVES = "lone_renegade_survives_lord"
    REBELS_ON_LORD_DEATH = "lord_dead_without_lone_renegade"


@dataclass(frozen=True, slots=True)
class Victory:
    side: WinningSide
    winners: frozenset[PlayerId]
    reason: VictoryReason


def victory(
    roles: Mapping[PlayerId, Role], *, alive: set[PlayerId] | frozenset[PlayerId]
) -> Victory | None:
    """Evaluate terminal identity victory from the roles and living players.

    Precedence:
    1. If the lord is dead: a sole surviving renegade wins alone; in every
       other case the rebel side wins, even if every rebel is already dead
       (including simultaneous total annihilation).
    2. Otherwise, if no rebel or renegade remains alive, lord and loyalists
       win, including loyalists who already died.
    3. Otherwise the game is not over.

    The first branch prevents a dead lord from satisfying the lord-side
    condition. A victory is immediate; the caller must not continue ordinary
    settlement after this returns a value.
    """

    lord = validate_role_assignment(roles)
    unknown = set(alive) - set(roles)
    if unknown:
        msg = f"alive set contains players outside the roster: {sorted(unknown)}"
        raise IdentityContractError(msg)

    if lord not in alive:
        survivors = tuple(player for player in roles if player in alive)
        if len(survivors) == 1 and roles[survivors[0]] is Role.RENEGADE:
            sole = survivors[0]
            return Victory(
                WinningSide.RENEGADE,
                frozenset({sole}),
                VictoryReason.LONE_RENEGADE_SURVIVES,
            )
        rebels = frozenset(player for player, role in roles.items() if role is Role.REBEL)
        return Victory(
            WinningSide.REBELS,
            rebels,
            VictoryReason.REBELS_ON_LORD_DEATH,
        )

    threats_alive = any(roles[player] in (Role.REBEL, Role.RENEGADE) for player in alive)
    if threats_alive:
        return None
    lord_side = frozenset(
        player for player, role in roles.items() if role in (Role.LORD, Role.LOYALIST)
    )
    return Victory(
        WinningSide.LORD_SIDE,
        lord_side,
        VictoryReason.THREATS_ELIMINATED,
    )
