from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any, cast

import pytest

from sgs.contracts.ids import PlayerId
from sgs.rules.identity import (
    STANDARD_EIGHT_PLAYER_IDENTITY,
    DeathConsequences,
    DrawReward,
    ForcedDiscard,
    IdentityContractError,
    Role,
    Victory,
    VictoryReason,
    WinningSide,
    death_consequences,
    lord_max_health,
    revealed_roles,
    validate_role_assignment,
    victory,
)

ROOT = Path(__file__).resolve().parents[1]
IDENTITY_MANIFEST = (
    ROOT / "rulesets" / "standard-military" / "s0" / "manifest" / "identity.candidate.json"
)


def roster() -> dict[PlayerId, Role]:
    """Canonical eight-seat example; the lord is deliberately not seat one."""

    return {
        PlayerId(1): Role.LOYALIST,
        PlayerId(2): Role.REBEL,
        PlayerId(3): Role.LORD,
        PlayerId(4): Role.REBEL,
        PlayerId(5): Role.LOYALIST,
        PlayerId(6): Role.RENEGADE,
        PlayerId(7): Role.REBEL,
        PlayerId(8): Role.REBEL,
    }


def everyone() -> set[PlayerId]:
    return set(roster())


LORD_PLAYER = PlayerId(3)
LOYALISTS = frozenset({PlayerId(1), PlayerId(3), PlayerId(5)})
REBELS = frozenset({PlayerId(2), PlayerId(4), PlayerId(7), PlayerId(8)})
RENEGADE = PlayerId(6)


def test_contract_matches_candidate_manifest_and_records_resolved_selection_scope() -> None:
    data: dict[str, Any] = json.loads(IDENTITY_MANIFEST.read_text(encoding="utf-8"))
    contract = STANDARD_EIGHT_PLAYER_IDENTITY
    assert data["schema"] == "sgs.s0.identity-mode.candidate/1"
    assert data["status"] == "candidate-not-locked"
    assert data["id"] == contract.id
    assert data["ruleset"] == contract.ruleset
    assert data["player_count"] == contract.player_count == 8
    assert [(item["role"], item["count"]) for item in data["role_counts"]] == [
        (role.value, count) for role, count in contract.role_counts
    ]
    assert contract.role_counts == (
        (Role.LORD, 1),
        (Role.LOYALIST, 2),
        (Role.REBEL, 4),
        (Role.RENEGADE, 1),
    )
    assert Counter(contract.role_deck()) == Counter(
        {Role.LORD: 1, Role.LOYALIST: 2, Role.REBEL: 4, Role.RENEGADE: 1}
    )
    assert len(contract.role_deck()) == 8

    setup = data["setup"]
    assert setup["lord_is_first_player"] is contract.lord_is_first_player is True
    assert setup["initial_hand_size_each"] == contract.initial_hand_size == 4
    assert setup["lord_max_health_bonus"] == contract.lord_max_health_bonus == 1
    assert setup["lord_public_at_start"] is contract.lord_public_at_start is True
    assert setup["hidden_roles_reveal_on_death"] is contract.hidden_roles_reveal_on_death
    assert setup["role_assignment"] == "uniform_random_without_replacement"
    assert data["death_consequences"]["killer_of_rebel_draws"] == contract.rebel_kill_draw_count
    assert contract.rebel_kill_draw_count == 3
    assert tuple(data["death_consequences"]["lord_kills_loyalist_discard_zones"]) == (
        contract.lord_kills_loyalist_discard_zones
    )
    assert contract.lord_kills_loyalist_discard_zones == ("hand", "equipment", "judge")
    assert data["victory"]["otherwise"] == "game_continues"

    # Selection is resolved from the selected baseline, not the secondary
    # summaries that disagreed before ADR-0005.
    selection = data["selection"]
    assert selection["status"] == "resolved-from-selected-baseline"
    assert selection["baseline_locator"] == "bahamut-2018.3-16 sn=115 A.3"
    assert selection["procedure"]["lord_offer"] == {
        "lord_skill_generals": 3,
        "other_generals": 2,
        "choices": 1,
    }
    assert selection["procedure"]["other_players"] == {
        "offer_each": 3,
        "choices_each": 1,
        "reveal": "simultaneous_after_all_others_choose",
    }
    [selection_decision] = selection["scope_decisions"]
    assert selection_decision["id"] == "scope:mode:eight-player:general-selection"
    assert len(data["sources"]) == 5
    assert len(data["requirements"]) == 6
    assert all(item["id"].startswith("mode:eight-player:") for item in data["requirements"])


def test_role_assignment_requires_exact_multiset_and_finds_unique_lord() -> None:
    roles = roster()
    assert validate_role_assignment(roles) == LORD_PLAYER
    assert len(roles) == 8

    missing = roster()
    del missing[PlayerId(8)]
    with pytest.raises(IdentityContractError, match="needs 8 seated players"):
        validate_role_assignment(missing)

    no_lord = roster()
    no_lord[PlayerId(3)] = Role.LOYALIST
    no_lord[PlayerId(1)] = Role.REBEL
    with pytest.raises(IdentityContractError, match="role counts need 1 lord"):
        validate_role_assignment(no_lord)

    two_loyals_as_rebels = roster()
    two_loyals_as_rebels[PlayerId(1)] = Role.LORD
    with pytest.raises(IdentityContractError, match="role counts need 1 lord"):
        validate_role_assignment(two_loyals_as_rebels)

    extra = dict(roles)
    extra[PlayerId(9)] = Role.REBEL
    with pytest.raises(IdentityContractError, match="needs 8 seated players"):
        validate_role_assignment(extra)

    malformed: dict[PlayerId, Any] = dict(roles)
    malformed[PlayerId(1)] = "loyalist"
    with pytest.raises(IdentityContractError, match="unknown role"):
        validate_role_assignment(cast("dict[PlayerId, Role]", malformed))

    malformed_id: dict[Any, Role] = {
        ("not-a-player" if player == PlayerId(1) else player): role
        for player, role in roles.items()
    }
    with pytest.raises(IdentityContractError, match="invalid player id"):
        validate_role_assignment(cast("dict[PlayerId, Role]", malformed_id))


@pytest.mark.parametrize(("base", "expected"), [(3, 4), (4, 5), (1, 2)])
def test_eight_player_lord_adds_one_maximum_health(base: int, expected: int) -> None:
    assert lord_max_health(base) == expected


@pytest.mark.parametrize("bad", [0, -1, True, False])
def test_lord_health_bonus_rejects_non_positive_or_boolean_values(bad: Any) -> None:
    with pytest.raises(IdentityContractError, match="positive integer"):
        lord_max_health(bad)


def test_only_lord_and_dead_players_are_in_the_public_identity_projection() -> None:
    roles = roster()
    at_start = revealed_roles(roles, alive=everyone())
    assert at_start == {LORD_PLAYER: Role.LORD}

    alive = {PlayerId(2), PlayerId(3), PlayerId(4), PlayerId(7), PlayerId(8)}
    dead = {PlayerId(1), PlayerId(5), RENEGADE}
    public = revealed_roles(roles, alive=alive)
    assert public == {
        LORD_PLAYER: Role.LORD,
        PlayerId(1): Role.LOYALIST,
        PlayerId(5): Role.LOYALIST,
        RENEGADE: Role.RENEGADE,
    }
    assert set(public) == {LORD_PLAYER} | dead
    assert all(alive_player not in public for alive_player in alive - {LORD_PLAYER})

    # Even if the lord has died he remains revealed; every other living role
    # remains hidden. The projection never leaks survivors' roles.
    after_lord_death = revealed_roles(roles, alive={PlayerId(1), PlayerId(6)})
    assert after_lord_death == {
        LORD_PLAYER: Role.LORD,
        PlayerId(2): Role.REBEL,
        PlayerId(4): Role.REBEL,
        PlayerId(5): Role.LOYALIST,
        PlayerId(7): Role.REBEL,
        PlayerId(8): Role.REBEL,
    }

    with pytest.raises(IdentityContractError, match="outside the roster"):
        revealed_roles(roles, alive={PlayerId(99)})
    with pytest.raises(IdentityContractError, match="needs 8 seated players"):
        revealed_roles({LORD_PLAYER: Role.LORD}, alive={LORD_PLAYER})


@pytest.mark.parametrize(
    "killer", [PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(5), PlayerId(6), PlayerId(7)]
)
def test_any_killer_of_a_rebel_draws_three_cards_including_lord_and_rebels(
    killer: PlayerId,
) -> None:
    consequence = death_consequences(roster(), deceased=PlayerId(8), killer=killer)
    assert consequence == DeathConsequences(
        deceased=PlayerId(8),
        revealed_role=Role.REBEL,
        draw_reward=DrawReward(killer, 3),
        forced_discard=None,
    )


def test_rebel_killed_without_a_source_gives_no_reward_but_is_revealed() -> None:
    consequence = death_consequences(roster(), deceased=PlayerId(8), killer=None)
    assert consequence.revealed_role is Role.REBEL
    assert consequence.draw_reward is None
    assert consequence.forced_discard is None


def test_self_kill_does_not_create_killer_rewards_or_penalties() -> None:
    rebel_suicide = death_consequences(roster(), deceased=PlayerId(8), killer=PlayerId(8))
    assert rebel_suicide == DeathConsequences(
        deceased=PlayerId(8),
        revealed_role=Role.REBEL,
        draw_reward=None,
        forced_discard=None,
    )
    loyalist_suicide = death_consequences(roster(), deceased=PlayerId(5), killer=PlayerId(5))
    assert loyalist_suicide.draw_reward is None
    assert loyalist_suicide.forced_discard is None


def test_only_the_lord_killing_a_loyalist_discards_all_character_area_cards() -> None:
    lord_kills = death_consequences(roster(), deceased=PlayerId(1), killer=LORD_PLAYER)
    assert lord_kills == DeathConsequences(
        deceased=PlayerId(1),
        revealed_role=Role.LOYALIST,
        draw_reward=None,
        forced_discard=ForcedDiscard(LORD_PLAYER, ("hand", "equipment", "judge")),
    )
    for other_killer in (PlayerId(2), PlayerId(5), RENEGADE):
        consequence = death_consequences(roster(), deceased=PlayerId(1), killer=other_killer)
        assert consequence.revealed_role is Role.LOYALIST
        assert consequence.draw_reward is None
        assert consequence.forced_discard is None
    no_source = death_consequences(roster(), deceased=PlayerId(1), killer=None)
    assert no_source.forced_discard is None

    lord_kills_renegade = death_consequences(roster(), deceased=RENEGADE, killer=LORD_PLAYER)
    assert lord_kills_renegade.revealed_role is Role.RENEGADE
    assert lord_kills_renegade.draw_reward is None
    assert lord_kills_renegade.forced_discard is None

    lord_kills_rebel = death_consequences(roster(), deceased=PlayerId(8), killer=LORD_PLAYER)
    assert lord_kills_rebel.draw_reward == DrawReward(LORD_PLAYER, 3)
    assert lord_kills_rebel.forced_discard is None


def test_death_consequences_reject_unknown_players() -> None:
    with pytest.raises(IdentityContractError, match="deceased player"):
        death_consequences(roster(), deceased=PlayerId(9), killer=LORD_PLAYER)
    with pytest.raises(IdentityContractError, match="killer"):
        death_consequences(roster(), deceased=PlayerId(8), killer=PlayerId(9))


def assert_victory(
    result: Victory | None, side: WinningSide, winners: frozenset[PlayerId], reason: VictoryReason
) -> None:
    assert result == Victory(side=side, winners=winners, reason=reason)


def test_game_continues_while_lord_and_any_threat_are_alive() -> None:
    roles = roster()
    assert victory(roles, alive=everyone()) is None
    assert victory(roles, alive={LORD_PLAYER, PlayerId(2)}) is None
    assert victory(roles, alive={LORD_PLAYER, RENEGADE}) is None
    assert victory(roles, alive={LORD_PLAYER, PlayerId(2), RENEGADE}) is None
    # Loyalists dying does not end the game while a threat survives.
    assert victory(roles, alive={LORD_PLAYER, PlayerId(8)}) is None


def test_lord_side_wins_when_all_rebels_and_renegade_are_dead_including_dead_loyalists() -> None:
    roles = roster()
    for alive in (
        {LORD_PLAYER},
        {LORD_PLAYER, PlayerId(1)},
        {LORD_PLAYER, PlayerId(1), PlayerId(5)},
        {LORD_PLAYER, PlayerId(5)},
    ):
        assert_victory(
            victory(roles, alive=alive),
            WinningSide.LORD_SIDE,
            LOYALISTS,
            VictoryReason.THREATS_ELIMINATED,
        )
    # The renegade alone being dead is not enough: any living rebel keeps it going.
    assert victory(roles, alive={LORD_PLAYER, PlayerId(2)}) is None


def test_sole_surviving_renegade_wins_alone_when_the_lord_is_dead() -> None:
    result = victory(roster(), alive={RENEGADE})
    assert_victory(
        result,
        WinningSide.RENEGADE,
        frozenset({RENEGADE}),
        VictoryReason.LONE_RENEGADE_SURVIVES,
    )
    assert result is not None and result.winners == {RENEGADE}


@pytest.mark.parametrize(
    "alive",
    [
        frozenset(),
        {PlayerId(1)},
        {PlayerId(2)},
        {RENEGADE, PlayerId(1)},
        {RENEGADE, PlayerId(2)},
        {PlayerId(1), PlayerId(2)},
        {PlayerId(4), PlayerId(7), PlayerId(8)},
        {PlayerId(1), PlayerId(5), RENEGADE},
    ],
)
def test_when_lord_dies_and_renegade_is_not_sole_survivor_all_rebels_are_winners(
    alive: frozenset[PlayerId],
) -> None:
    roles = roster()
    assert LORD_PLAYER not in alive
    assert_victory(
        victory(roles, alive=alive),
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )


def test_all_rebels_can_be_dead_and_still_win_on_lord_death_or_total_annihilation() -> None:
    roles = roster()
    alive_with_only_enemies_of_rebels = {PlayerId(1), PlayerId(5)}  # lord dead; two loyalists
    result = victory(roles, alive=alive_with_only_enemies_of_rebels)
    assert result is not None
    assert result.side is WinningSide.REBELS
    assert result.winners == REBELS
    assert result.winners.isdisjoint(alive_with_only_enemies_of_rebels)

    nobody = frozenset[PlayerId]()
    all_dead = victory(roles, alive=nobody)
    assert_victory(
        all_dead,
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )


def test_all_256_alive_subsets_obey_the_terminal_partition() -> None:
    roles = roster()
    ordered = list(roles)
    threats = {player for player, role in roles.items() if role in (Role.REBEL, Role.RENEGADE)}
    for mask in range(1 << 8):
        alive = {ordered[index] for index in range(8) if mask & (1 << index)}
        result = victory(roles, alive=alive)
        lord_alive = LORD_PLAYER in alive
        if lord_alive and alive & threats:
            assert result is None
            continue
        assert result is not None
        assert result.winners  # a real winning side is never empty
        assert result.winners <= set(roles)
        if not lord_alive:
            only_renegade = alive == {RENEGADE}
            if only_renegade:
                assert result.side is WinningSide.RENEGADE
                assert result.winners == {RENEGADE}
            else:
                assert result.side is WinningSide.REBELS
                assert result.winners == REBELS
        else:
            assert result.side is WinningSide.LORD_SIDE
            assert result.winners == LOYALISTS


def test_victory_rejects_alive_players_outside_roster_or_incomplete_roster() -> None:
    with pytest.raises(IdentityContractError, match="outside the roster"):
        victory(roster(), alive={PlayerId(99)})
    broken = roster()
    del broken[PlayerId(8)]
    with pytest.raises(IdentityContractError, match="needs 8 seated players"):
        victory(broken, alive=set(broken))
