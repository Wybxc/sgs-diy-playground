"""Candidate identity runtime on the target-deck prototype, not formal mode coverage.

The eight-seat layer uses the pure ``sgs.rules.identity`` contract. Tests build
real initial hands, then return those cards to the deck bottom only as explicit
test isolation so each lethal action starts from known hands. Victory fixtures
that directly mark other seats dead are pure terminal scenarios, not replays
of complete games.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import EventRecord
from sgs.engine.errors import DeckExhaustedError
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import DyingOutcome, DyingRescue, RecoveryOutcome
from sgs.rules.identity import (
    DeathConsequences,
    DrawReward,
    ForcedDiscard,
    IdentityContractError,
    Role,
    Victory,
    VictoryReason,
    WinningSide,
)
from sgs.rules.standard_military import build_target_deck
from sgs.simulation.standard_military_basic_use import (
    DUEL,
    EVADE,
    INSIGHT,
    PEACH,
    PROTOTYPE_RULES_VERSION,
    SLASH,
    BasicUsePrototype,
    IdentityDeathSettlement,
    UseRejected,
)
from tests.helpers import ScriptedPolicy, drive
from tests.test_standard_military_basic_use import (
    P1,
    P2,
    P3,
    P4,
    _discard,
    _give,
    _one,
    _processing,
    _table,
)

P5, P6, P7, P8 = PlayerId(5), PlayerId(6), PlayerId(7), PlayerId(8)
PIDS = (P1, P2, P3, P4, P5, P6, P7, P8)
ROSTER: dict[PlayerId, Role] = {
    P1: Role.LORD,
    P2: Role.LOYALIST,
    P3: Role.LOYALIST,
    P4: Role.REBEL,
    P5: Role.REBEL,
    P6: Role.REBEL,
    P7: Role.REBEL,
    P8: Role.RENEGADE,
}
REBELS = frozenset({P4, P5, P6, P7})
LORD_SIDE = frozenset({P1, P2, P3})
type Responder = Callable[[Observation, DecisionRequest, ChoiceView], Selection]


def _identity_table(
    responder: Responder | None = None, *, roles: dict[PlayerId, Role] | None = None
) -> BasicUsePrototype:
    def unexpected(*_args: Any) -> Selection:
        raise AssertionError("policy was not expected to be asked")

    policy = ScriptedPolicy(unexpected if responder is None else responder)
    table = BasicUsePrototype(
        {player: policy for player in PIDS},
        players=8,
        roles=ROSTER if roles is None else roles,
    )
    # These are the real four cards each seat was dealt. The tests only park
    # them at the bottom of the deck to isolate hands for the action under test.
    for player in PIDS:
        dealt = table.state.hand(player)
        assert len(dealt) == 4
        table.state.move_cards(dealt, ZoneRef(ZoneKind.DECK), placement="append")
    return table


def _deck(table: BasicUsePrototype) -> tuple[CardId, ...]:
    return table.state.cards_in(ZoneRef(ZoneKind.DECK))


def _only_alive(table: BasicUsePrototype, *living: PlayerId) -> None:
    for player in PIDS:
        table.state.players[player].alive = player in living


def test_identity_constructor_validates_roster_lord_seat_deal_and_preserves_role_free_tables() -> (
    None
):
    policy = ScriptedPolicy(lambda *_args: Selection("none"))
    policies = {player: policy for player in PIDS}
    with pytest.raises(IdentityContractError, match="exactly eight players"):
        BasicUsePrototype({P1: policy, P2: policy, P3: policy}, players=3, roles=ROSTER)

    invalid_counts = dict(ROSTER)
    invalid_counts[P4] = Role.LOYALIST
    with pytest.raises(IdentityContractError, match="identity role counts"):
        BasicUsePrototype(policies, players=8, roles=invalid_counts)

    wrong_seats = {PlayerId(9) if player == P8 else player: role for player, role in ROSTER.items()}
    with pytest.raises(IdentityContractError, match=r"unexpected \[9\], absent \[8\]"):
        BasicUsePrototype(policies, players=8, roles=wrong_seats)

    wrong_lord = dict(ROSTER)
    wrong_lord[P1], wrong_lord[P2] = wrong_lord[P2], wrong_lord[P1]
    with pytest.raises(IdentityContractError, match="lord to be first player seat 1"):
        BasicUsePrototype(policies, players=8, roles=wrong_lord)

    with pytest.raises(IdentityContractError, match="initial deal of four"):
        BasicUsePrototype(policies, players=8, roles=ROSTER, deal=0)

    malformed_roles: Any = {**ROSTER, P4: "rebel"}
    with pytest.raises(IdentityContractError, match="unknown role"):
        BasicUsePrototype(policies, players=8, roles=malformed_roles)

    role_free = _table()
    assert role_free.roles is None and role_free.victory is None
    assert role_free.identity_deaths == []
    assert role_free.runtime.rules_version == PROTOTYPE_RULES_VERSION
    assert all(
        seat.role is None and seat.health == seat.max_health == 4
        for seat in role_free.state.players.values()
    )
    for player in (P1, P2, P3):
        observation = role_free.observe(player)
        assert all(
            view.own_role is None and view.revealed_role is None for view in observation.players
        )
    with pytest.raises(ValueError, match="known seated player"):
        role_free.observe(PlayerId(99))


def test_identity_setup_health_and_private_role_observation_do_not_leak_other_roles() -> None:
    table = _identity_table()
    assert table.roles == ROSTER and table.victory is None and table.identity_deaths == []
    assert table.runtime.rules_version == PROTOTYPE_RULES_VERSION
    assert table.rules.skills == {} and table.state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    for player in PIDS:
        seat = table.state.players[player]
        assert seat.role == ROSTER[player].value and seat.alive
        assert (seat.health, seat.max_health) == ((5, 5) if player == P1 else (4, 4))
        assert table.state.hand(player) == ()
    assert len(_deck(table)) == 161 and _discard(table) == ()
    for observer in PIDS:
        observation = table.observe(observer)
        assert observation.observer == observer and observation.alive == PIDS
        assert observation.public_events == ()
        by_id = {view.id: view for view in observation.players}
        for player, view in by_id.items():
            assert view.own_role == (ROSTER[observer].value if player == observer else None)
            assert view.revealed_role == ("lord" if player == P1 else None)
            assert view.hand == (() if player == observer else None)
            assert view.hand_count == 0
    with pytest.raises(ValueError, match="known seated player"):
        table.observe(PlayerId(99))


@pytest.mark.parametrize(
    "killer",
    [pytest.param(P1, id="lord"), pytest.param(P2, id="loyalist"), pytest.param(P8, id="renegade")],
)
def test_killing_a_rebel_makes_any_living_killer_draw_the_real_top_three(killer: PlayerId) -> None:
    deck = build_target_deck()
    duel = _one(deck, DUEL)
    inert_evade, inert_insight = _one(deck, EVADE), _one(deck, INSIGHT)
    table = _identity_table()
    _give(table, killer, duel)
    _give(table, P4, inert_evade, inert_insight)
    table.runtime.change_health(P4, -3, reason="test setup: rebel at one health")
    expected_reward = _deck(table)[:3]
    assert len(expected_reward) == 3
    table.enter_play(1, killer)

    result = drive(table.runtime, table.use_duel(killer, duel.id, P4))

    assert result.status == "damaged" and result.user == killer and result.targets == (P4,)
    assert result.damage is not None and result.damage.dying == DyingOutcome(
        target=P4, source=killer, entered_at_health=0, rescues=(), died=True, health_after=0
    )
    assert not table.state.players[P4].alive and table.state.hand(P4) == ()
    assert table.state.hand(killer) == expected_reward
    assert _discard(table) == (inert_evade.id, inert_insight.id, duel.id)
    assert _processing(table) == ()
    consequence = DeathConsequences(
        deceased=P4,
        revealed_role=Role.REBEL,
        draw_reward=DrawReward(killer, 3),
    )
    assert table.identity_deaths == [IdentityDeathSettlement(consequence, drawn=expected_reward)]
    assert table.victory is None
    timings = [
        record.timing for record in table.recorder.records if isinstance(record, EventRecord)
    ]
    assert timings.index("death") < timings.index("cards_drawn")


def test_rescued_rebel_is_not_a_kill_and_receives_no_reward_reveal_or_victory() -> None:
    deck = build_target_deck()
    duel, peach = _one(deck, DUEL), _one(deck, PEACH)
    asked: list[PlayerId] = []

    def self_rescue(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert observation.observer == P4
        assert request.context.reason == "standard_military.prototype/dying_rescue"
        assert view.kind == "optional" and len(view.children) == 1
        inner = view.children[0]
        assert inner.kind == "options" and len(inner.options) == 1
        own = next(player for player in observation.players if player.id == observation.observer)
        assert own.alive and own.health == 0 and own.own_role == "rebel"
        assert own.revealed_role is None
        lord = next(player for player in observation.players if player.id == P1)
        assert lord.revealed_role == "lord" and lord.own_role is None
        assert all(player.own_role is None for player in observation.players if player.id != P4)
        asked.append(observation.observer)
        return Selection("some", items=(pick(inner.options[0].handle),))

    table = _identity_table(self_rescue)
    _give(table, P1, duel)
    _give(table, P4, peach)
    table.runtime.change_health(P4, -3, reason="test setup: rebel at one health")
    table.enter_play(1, P1)
    deck_before = _deck(table)

    result = drive(table.runtime, table.use_duel(P1, duel.id, P4))

    recovery = RecoveryOutcome(P4, 1, 0, 1, 1)
    assert result.status == "damaged" and result.damage is not None
    assert result.damage.dying == DyingOutcome(
        target=P4,
        source=P1,
        entered_at_health=0,
        rescues=(DyingRescue(P4, peach.id, recovery),),
        died=False,
        health_after=1,
    )
    assert result.damage.hp_after_resolution == 1 and result.damage.alive_after_resolution
    assert asked == [P4] and table.state.players[P4].alive
    assert table.state.players[P4].health == 1 and table.state.hand(P4) == ()
    assert table.state.hand(P1) == () and _deck(table) == deck_before
    assert _discard(table) == (peach.id, duel.id) and _processing(table) == ()
    assert table.identity_deaths == [] and table.victory is None
    for observer in PIDS:
        observed = {view.id: view for view in table.observe(observer).players}
        assert observed[P4].revealed_role is None
        assert observed[P4].own_role == ("rebel" if observer == P4 else None)


def test_lord_killing_loyalist_forced_discards_remaining_hand_and_publicly_reveals_death() -> None:
    deck = build_target_deck()
    slash = _one(deck, SLASH)
    first_leftover, second_leftover = _one(deck, INSIGHT, 0), _one(deck, INSIGHT, 1)
    target_card = _one(deck, INSIGHT, 2)
    table = _identity_table()
    _give(table, P1, slash, first_leftover, second_leftover)
    _give(table, P2, target_card)
    table.runtime.change_health(P2, -3, reason="test setup: loyalist at one health")
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    assert (
        result.status == "damaged" and result.damage is not None and result.damage.dying is not None
    )
    assert result.damage.dying.died
    assert not table.state.players[P2].alive and table.state.players[P1].alive
    assert table.state.hand(P1) == () and table.state.hand(P2) == ()
    assert _discard(table) == (target_card.id, first_leftover.id, second_leftover.id, slash.id)
    consequence = DeathConsequences(
        deceased=P2,
        revealed_role=Role.LOYALIST,
        forced_discard=ForcedDiscard(P1, ("hand", "equipment", "judge")),
    )
    assert table.identity_deaths == [
        IdentityDeathSettlement(consequence, discarded=(first_leftover.id, second_leftover.id))
    ]
    assert table.victory is None
    for observer in PIDS:
        observation = table.observe(observer)
        for view in observation.players:
            publicly_revealed = view.id in (P1, P2)
            assert view.revealed_role == (ROSTER[view.id].value if publicly_revealed else None)
            assert view.own_role == (ROSTER[observer].value if view.id == observer else None)


def test_nonlord_killing_loyalist_has_no_identity_reward_or_penalty() -> None:
    deck = build_target_deck()
    slash, leftover = _one(deck, SLASH), _one(deck, EVADE)
    target_card = _one(deck, INSIGHT)
    table = _identity_table()
    _give(table, P3, slash, leftover)
    _give(table, P2, target_card)
    table.runtime.change_health(P2, -3, reason="test setup: loyalist at one health")
    table.enter_play(1, P3)

    result = drive(table.runtime, table.use_slash(P3, slash.id, P2))

    assert (
        result.status == "damaged" and result.damage is not None and result.damage.dying is not None
    )
    assert result.damage.dying.died and not table.state.players[P2].alive
    assert table.state.hand(P3) == (leftover.id,)
    assert _discard(table) == (target_card.id, slash.id)
    assert table.identity_deaths == [
        IdentityDeathSettlement(DeathConsequences(deceased=P2, revealed_role=Role.LOYALIST))
    ]
    assert table.victory is None


def test_lord_killed_while_other_players_live_gives_rebels_victory_and_closes_table() -> None:
    deck = build_target_deck()
    duel = _one(deck, DUEL)
    table = _identity_table()
    _give(table, P4, duel)
    table.runtime.change_health(P1, -4, reason="test setup: lord at one health")
    table.enter_play(1, P4)

    result = drive(table.runtime, table.use_duel(P4, duel.id, P1))

    assert result.status == "damaged" and result.user == P4 and result.targets == (P1,)
    assert (
        result.damage is not None and result.damage.dying is not None and result.damage.dying.died
    )
    assert not table.state.players[P1].alive and table.state.hand(P4) == ()
    assert _discard(table) == (duel.id,) and _processing(table) == ()
    assert table.identity_deaths == [
        IdentityDeathSettlement(DeathConsequences(deceased=P1, revealed_role=Role.LORD))
    ]
    assert table.victory == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )

    before_state, before_records = table.state.snapshot(), list(table.recorder.records)
    with pytest.raises(UseRejected, match="identity game has ended"):
        table.enter_play(2, P4)
    with pytest.raises(UseRejected, match="identity game has ended"):
        drive(table.runtime, table.use_wine(P4, CardId(999_999)))
    with pytest.raises(UseRejected, match="identity game has ended"):
        drive(table.runtime, table.use_slash(P4, CardId(999_999), P1))
    with pytest.raises(UseRejected, match="identity game has ended"):
        drive(table.runtime, table.use_duel(P4, CardId(999_999), P1))
    with pytest.raises(UseRejected, match="identity game has ended"):
        drive(table.runtime, table.use_insight(P4, CardId(999_999)))
    with pytest.raises(UseRejected, match="identity game has ended"):
        drive(table.runtime, table.use_dismantle(P4, CardId(999_999), P3))
    with pytest.raises(UseRejected, match="identity game has ended"):
        drive(table.runtime, table.use_snatch(P4, CardId(999_999), P3))
    with pytest.raises(UseRejected, match="identity game has ended"):
        drive(table.runtime, table.use_peach(P4, CardId(999_999)))
    assert table.state.snapshot() == before_state
    assert table.recorder.records == before_records


def test_dead_lord_with_sole_surviving_renegade_gives_renegade_alone_victory() -> None:
    deck = build_target_deck()
    duel = _one(deck, DUEL)
    table = _identity_table()
    _give(table, P8, duel)
    _only_alive(table, P1, P8)
    table.runtime.change_health(P1, -4, reason="test setup: lord at one health")
    table.enter_play(1, P8)

    result = drive(table.runtime, table.use_duel(P8, duel.id, P1))

    assert (
        result.status == "damaged" and result.damage is not None and result.damage.dying is not None
    )
    assert result.damage.dying.died and not table.state.players[P1].alive
    assert table.state.hand(P8) == () and _discard(table) == (duel.id,)
    assert table.identity_deaths == [
        IdentityDeathSettlement(DeathConsequences(deceased=P1, revealed_role=Role.LORD))
    ]
    assert table.victory == Victory(
        WinningSide.RENEGADE,
        frozenset({P8}),
        VictoryReason.LONE_RENEGADE_SURVIVES,
    )
    renegade_view = table.observe(P8)
    assert renegade_view.alive == (P8,)
    assert renegade_view.players[-1].own_role == "renegade"
    assert all(view.own_role is None for view in renegade_view.players[:-1])


def test_lord_killing_last_threat_draws_rebate_then_lord_side_wins_including_dead_loyalist() -> (
    None
):
    deck = build_target_deck()
    duel = _one(deck, DUEL)
    table = _identity_table()
    _give(table, P1, duel)
    _only_alive(table, P1, P3, P7)
    table.runtime.change_health(P7, -3, reason="test setup: last living rebel at one health")
    expected_reward = _deck(table)[:3]
    table.enter_play(1, P1)

    result = drive(table.runtime, table.use_duel(P1, duel.id, P7))

    assert (
        result.status == "damaged" and result.damage is not None and result.damage.dying is not None
    )
    assert result.damage.dying.died and not table.state.players[P7].alive
    assert table.state.hand(P1) == expected_reward
    assert _discard(table) == (duel.id,)
    consequence = DeathConsequences(
        deceased=P7,
        revealed_role=Role.REBEL,
        draw_reward=DrawReward(P1, 3),
    )
    assert table.identity_deaths == [IdentityDeathSettlement(consequence, drawn=expected_reward)]
    assert table.victory == Victory(
        WinningSide.LORD_SIDE,
        LORD_SIDE,
        VictoryReason.THREATS_ELIMINATED,
    )
    # P2 was marked dead only to pose this terminal state; both loyalists win.
    assert table.observe(P3).alive == (P1, P3)


def test_lord_death_with_all_rebels_dead_still_gives_rebels_side_victory() -> None:
    deck = build_target_deck()
    duel = _one(deck, DUEL)
    table = _identity_table()
    _give(table, P2, duel)
    _only_alive(table, P1, P2)
    table.runtime.change_health(P1, -4, reason="test setup: lord at one health")
    table.enter_play(1, P2)

    result = drive(table.runtime, table.use_duel(P2, duel.id, P1))

    assert (
        result.status == "damaged" and result.damage is not None and result.damage.dying is not None
    )
    assert result.damage.dying.died and table.observe(P2).alive == (P2,)
    assert table.state.hand(P2) == () and table.identity_deaths == [
        IdentityDeathSettlement(DeathConsequences(deceased=P1, revealed_role=Role.LORD))
    ]
    assert table.victory == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )


def test_short_deck_rebel_reward_fails_after_confirmed_death_and_leaves_table_closed() -> None:
    deck = build_target_deck()
    duel = _one(deck, DUEL)
    table = _identity_table()
    _give(table, P1, duel)
    table.runtime.change_health(P4, -3, reason="test setup: rebel at one health")
    available = _deck(table)
    table.state.move_cards(available[2:], ZoneRef(ZoneKind.DISCARD), placement="append")
    assert len(_deck(table)) == 2
    table.enter_play(1, P1)

    with pytest.raises(DeckExhaustedError, match="deck has 2 cards but 3 were requested"):
        drive(table.runtime, table.use_duel(P1, duel.id, P4))

    assert not table.state.players[P4].alive and table.state.hand(P4) == ()
    assert table.state.hand(P1) == () and _processing(table) == (duel.id,)
    assert table.identity_deaths == [] and table.victory is None
    before_state = table.state.snapshot()
    with pytest.raises(UseRejected, match="death settlement failed"):
        table.enter_play(2, P1)
    with pytest.raises(UseRejected, match="death settlement failed"):
        drive(table.runtime, table.use_wine(P1, CardId(999_999)))
    assert table.state.snapshot() == before_state
