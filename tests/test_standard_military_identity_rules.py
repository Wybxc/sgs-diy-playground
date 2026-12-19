"""Production eight-seat identity mode: setup, observation, death and victory."""

from __future__ import annotations

from typing import Any

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import EventRecord
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import DamageNature, RecoveryOutcome, RuleViolation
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
from sgs.rules.standard_military.actions import generate_play_actions
from sgs.rules.standard_military.basic import (
    PEACH,
    SLASH,
    BasicCardRules,
    BasicRuleViolation,
    BasicUseStatus,
)
from sgs.rules.standard_military.delayed import INDULGENCE, LIGHTNING
from sgs.rules.standard_military.identity import (
    IDENTITY_DEATH_EVENT,
    IDENTITY_VICTORY_EVENT,
    IdentityDeathSettlement,
    assign_identity_roles,
    identity_deaths,
    identity_interrupted,
    identity_roster,
    identity_victory,
)
from sgs.rules.standard_military.loop import (
    PHASE_END_EVENT,
    PHASE_START_EVENT,
    PLAY_ACTION_REASON,
    run_game,
)
from sgs.rules.standard_military.observation import build_production_observation
from sgs.rules.standard_military.phases import TURN_PHASES, TurnPhaseRules
from sgs.rules.standard_military.play import CHAIN_KEY, CHAIN_NAMESPACE
from sgs.rules.standard_military.tricks import (
    ARCHERY,
    DISMANTLE,
    DUEL,
    INSIGHT,
    NULLIFY,
    TrickCardRules,
    TrickRuleViolation,
)
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_rule_multi_target_death import KillTargetOnEvent
from tests.test_standard_military_basic_rules import _runtime

P1, P2, P3, P4, P5, P6, P7, P8 = (PlayerId(index) for index in range(1, 9))
PIDS = (P1, P2, P3, P4, P5, P6, P7, P8)
SEATS = tuple(range(1, 9))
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
SILVER_LION = "白银狮子"


def _identity_runtime(
    hands: dict[int, tuple[str, ...]] | None = None,
    *,
    policies: dict[PlayerId, ScriptedPolicy] | None = None,
) -> tuple[Any, BasicCardRules, Any, dict[int, list[CardId]]]:
    runtime, rules, recorder, ids = _runtime(hands or {}, policies=policies, seats=SEATS)
    lord = assign_identity_roles(runtime.state, ROSTER)
    assert lord == P1
    runtime.observer = build_production_observation
    return runtime, rules, recorder, ids


def _events(recorder: Any) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def _assert_no_event_opened_after_victory(recorder: Any) -> None:
    events = _events(recorder)
    victories = [event for event in events if event.timing == IDENTITY_VICTORY_EVENT]
    assert len(victories) == 1
    victory = victories[0]
    assert not [event for event in events if event.seq > victory.seq]


def test_assign_identity_roles_applies_lord_bonus_and_validates_setup() -> None:
    runtime, _rules, _recorder, _ids = _runtime({}, seats=SEATS)
    state = runtime.state
    assert identity_roster(state) is None

    lord = assign_identity_roles(state, ROSTER)

    assert lord == P1
    assert all(state.players[player].role == ROSTER[player].value for player in PIDS)
    assert (state.players[P1].health, state.players[P1].max_health) == (5, 5)
    assert all(
        (state.players[player].health, state.players[player].max_health) == (4, 4)
        for player in PIDS
        if player != P1
    )
    assert identity_roster(state) == ROSTER
    assert identity_deaths(runtime) == () and identity_victory(runtime) is None
    assert identity_interrupted(runtime) is False
    assert state.hand(P1) == () and len(state.cards_in(ZoneRef(ZoneKind.DECK))) == 161

    def rejected(roles: dict[PlayerId, Any], pattern: str, *, prepare: Any = None) -> None:
        fresh, _fresh_rules, _fresh_recorder, _fresh_ids = _runtime({}, seats=SEATS)
        if prepare is not None:
            prepare(fresh)
        before = fresh.state.snapshot()
        with pytest.raises(IdentityContractError, match=pattern):
            assign_identity_roles(fresh.state, roles)
        assert fresh.state.snapshot() == before
        assert all(player.role is None for player in fresh.state.players.values())

    bad_counts = dict(ROSTER)
    bad_counts[P4] = Role.LOYALIST
    rejected(bad_counts, "identity role counts")
    wrong_lord = dict(ROSTER)
    wrong_lord[P1], wrong_lord[P2] = wrong_lord[P2], wrong_lord[P1]
    rejected(wrong_lord, "lord to occupy the first seat")
    bad_keys = {**ROSTER}
    del bad_keys[P8]
    bad_keys[PlayerId(9)] = Role.RENEGADE
    rejected(bad_keys, "match the seated players exactly")
    malformed: dict[PlayerId, Any] = {**ROSTER, P4: "rebel"}
    rejected(malformed, "unknown role")
    rejected(
        ROSTER,
        "full health",
        prepare=lambda fresh: fresh.change_health(P1, -1, reason="test setup"),
    )
    rejected(
        ROSTER,
        "before the game starts",
        prepare=lambda fresh: enter_play(fresh, 1, 1),
    )

    assigned_runtime, _, _, _ = _runtime({}, seats=SEATS)
    assign_identity_roles(assigned_runtime.state, ROSTER)
    before = assigned_runtime.state.snapshot()
    with pytest.raises(IdentityContractError, match="already assigned"):
        assign_identity_roles(assigned_runtime.state, ROSTER)
    assert assigned_runtime.state.snapshot() == before

    short_runtime, _, _, _ = _runtime({1: (PEACH,), 2: ()}, seats=(1, 2))
    with pytest.raises(IdentityContractError, match="exactly 8 seated"):
        assign_identity_roles(short_runtime.state, ROSTER)


def test_production_observation_hides_living_roles_and_reveals_lord_and_dead() -> None:
    runtime, _rules, _recorder, ids = _identity_runtime({2: (PEACH,), 4: (SLASH,), 5: ("闪",)})
    state = runtime.state
    runtime.set_alive(P4, False, reason="test setup")
    peach = ids[2][0]
    slash = ids[4][0]

    observation = build_production_observation(runtime, P2)
    assert observation.observer == P2
    assert observation.alive == tuple(player for player in PIDS if player != P4)
    views = {view.id: view for view in observation.players}
    own = views[P2]
    assert own.own_role == "loyalist" and own.revealed_role is None
    assert own.hand is not None
    assert [card.id for card in own.hand] == [peach]
    assert own.hand_count == 1
    lord = views[P1]
    assert lord.revealed_role == "lord" and lord.own_role is None and lord.hand is None
    dead = views[P4]
    assert dead.revealed_role == "rebel" and dead.own_role is None and dead.hand is None
    assert dead.hand_count == 1 and state.hand(P4) == (slash,)
    for player in (P3, P5, P6, P7, P8):
        assert views[player].revealed_role is None
        assert views[player].own_role is None
        assert views[player].hand is None

    lord_observation = build_production_observation(runtime, P1)
    lord_own = next(view for view in lord_observation.players if view.id == P1)
    assert lord_own.own_role == "lord" and lord_own.revealed_role == "lord"
    assert all(view.own_role is None for view in lord_observation.players if view.id != P1)
    with pytest.raises(ValueError, match="known seated player"):
        build_production_observation(runtime, PlayerId(99))

    role_free, _rf_rules, _rf_recorder, _rf_ids = _runtime({1: (PEACH,)}, seats=(1, 2))
    plain = build_production_observation(role_free, P2)
    assert all(view.own_role is None and view.revealed_role is None for view in plain.players)
    assert plain.players[0].hand is None and plain.players[1].hand == ()


@pytest.mark.parametrize("killer", [P1, P2, P8])
def test_killing_a_rebel_draws_top_three_after_death_and_records_settlement(
    killer: PlayerId,
) -> None:
    runtime, _rules, recorder, ids = _identity_runtime({int(killer): (DUEL,)})
    state = runtime.state
    duel = ids[int(killer)][0]
    runtime.change_health(P4, -3, reason="test setup")
    expected_reward = state.cards_in(ZoneRef(ZoneKind.DECK))[:3]
    assert len(expected_reward) == 3
    enter_play(runtime, killer, 1)

    outcome = drive(runtime, TrickCardRules(runtime).use_duel(killer, duel, P4))

    assert outcome.damage is not None and outcome.damage.dying is not None
    assert outcome.damage.dying.died and outcome.damage.dying.source == killer
    assert not state.players[P4].alive and state.hand(P4) == ()
    assert state.hand(killer) == expected_reward
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (duel,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    settlement = IdentityDeathSettlement(
        DeathConsequences(
            deceased=P4,
            revealed_role=Role.REBEL,
            draw_reward=DrawReward(killer, 3),
        ),
        drawn=expected_reward,
    )
    assert identity_deaths(runtime) == (settlement,)
    assert identity_victory(runtime) is None
    assert state.invariant_violations() == []

    events = _events(recorder)
    timings = [event.timing for event in events]
    assert timings.index("cards_drawn") < timings.index(IDENTITY_DEATH_EVENT)
    assert timings.index(IDENTITY_DEATH_EVENT) < timings.index("death")
    settled = next(event for event in events if event.timing == IDENTITY_DEATH_EVENT)
    assert settled.targets == (P4,) and settled.actor == killer
    assert settled.payload["deceased"] == int(P4)
    assert settled.payload["revealed_role"] == "rebel"
    assert settled.payload["draw_reward"] == {"player": int(killer), "count": 3}
    assert settled.payload["forced_discard"] is None
    assert settled.payload["drawn"] == [int(card) for card in expected_reward]
    assert settled.payload["discarded"] == [] and settled.payload["recoveries"] == []
    assert "victory" not in settled.payload
    assert IDENTITY_VICTORY_EVENT not in timings


def test_nonterminal_death_cleans_then_rewards_before_death_after_event() -> None:
    runtime, _rules, recorder, ids = _identity_runtime({1: (DUEL,), 4: (INSIGHT,)})
    state = runtime.state
    duel, held_insight = ids[1][0], ids[4][0]
    runtime.change_health(P4, -3, reason="test setup")
    enter_play(runtime, P1, 1)

    drive(runtime, TrickCardRules(runtime).use_duel(P1, duel, P4))

    assert not state.players[P4].alive
    assert len(state.hand(P1)) == 3
    events = _events(recorder)
    cleanup = next(
        event
        for event in events
        if event.timing == "cards_moved"
        and event.payload.get("reason") == "死亡角色弃置手牌、装备区与判定区牌"
    )
    reward = next(event for event in events if event.timing == "cards_drawn")
    revealed = next(event for event in events if event.timing == IDENTITY_DEATH_EVENT)
    death_after = next(event for event in events if event.timing == "death")
    damage_after = next(event for event in events if event.timing == "damage.after")
    assert cleanup.seq < reward.seq < revealed.seq < death_after.seq < damage_after.seq
    assert cleanup.parent == reward.parent == revealed.parent == death_after.parent
    assert damage_after.parent == death_after.parent
    assert damage_after.actor == P1 and damage_after.targets == (P4,)
    assert damage_after.payload["alive"] is False
    assert [int(card) for card in state.cards_in(ZoneRef(ZoneKind.DISCARD))] == [
        int(held_insight),
        int(duel),
    ]


def test_lord_killing_loyalist_discards_hand_and_equipment_with_silver_lion_recovery() -> None:
    runtime, _rules, recorder, ids = _identity_runtime({1: (DUEL, INSIGHT)})
    state = runtime.state
    duel, insight = ids[1]
    silver = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == SILVER_LION
    )
    state.move_cards((silver,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    runtime.change_health(P1, -1, reason="test setup")
    runtime.change_health(P2, -3, reason="test setup")
    assert state.players[P1].health == 4
    enter_play(runtime, P1, 1)

    drive(runtime, TrickCardRules(runtime).use_duel(P1, duel, P2))

    assert not state.players[P2].alive
    assert state.players[P1].health == 5
    assert state.hand(P1) == ()
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (insight, silver, duel)
    settlement = IdentityDeathSettlement(
        DeathConsequences(
            deceased=P2,
            revealed_role=Role.LOYALIST,
            forced_discard=ForcedDiscard(P1, ("hand", "equipment")),
        ),
        discarded=(insight, silver),
        recoveries=(RecoveryOutcome(P1, 1, 4, 5, 1),),
    )
    assert identity_deaths(runtime) == (settlement,)
    assert identity_victory(runtime) is None
    settled = next(event for event in _events(recorder) if event.timing == IDENTITY_DEATH_EVENT)
    assert settled.payload["forced_discard"] == {
        "player": int(P1),
        "zones": ["hand", "equipment"],
    }
    assert settled.payload["discarded"] == [int(insight), int(silver)]
    assert settled.payload["recoveries"] == [{"target": int(P1), "recovered": 1, "health_after": 5}]


def test_nonlord_killing_loyalist_has_no_identity_reward_or_penalty() -> None:
    runtime, _rules, _recorder, ids = _identity_runtime({3: (DUEL, INSIGHT)})
    state = runtime.state
    duel, insight = ids[3]
    runtime.change_health(P2, -3, reason="test setup")
    enter_play(runtime, P3, 1)

    drive(runtime, TrickCardRules(runtime).use_duel(P3, duel, P2))

    assert not state.players[P2].alive
    assert state.hand(P3) == (insight,)
    assert identity_deaths(runtime) == (
        IdentityDeathSettlement(DeathConsequences(P2, Role.LOYALIST)),
    )
    assert identity_victory(runtime) is None


def test_nonterminal_rebel_self_kill_gives_no_reward_and_closes_cleanly() -> None:
    runtime, rules, _recorder, ids = _identity_runtime({4: (INSIGHT,)})
    state = runtime.state
    runtime.change_health(P4, -3, reason="test setup")
    insight = ids[4][0]
    enter_play(runtime, P4, 1)

    outcome = drive(runtime, rules.context.resolve_damage(P4, P4, 1))

    assert outcome.dying is not None and outcome.dying.died
    assert not state.players[P4].alive
    assert state.hand(P4) == () and state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (insight,)
    assert identity_deaths(runtime) == (IdentityDeathSettlement(DeathConsequences(P4, Role.REBEL)),)
    assert identity_interrupted(runtime) is False
    assert identity_victory(runtime) is None
    assert state.invariant_violations() == []


def test_lord_death_gives_rebels_victory_and_closes_further_actions() -> None:
    runtime, rules, recorder, ids = _identity_runtime({4: (DUEL,), 1: (INSIGHT,)})
    state = runtime.state
    runtime.change_health(P1, -4, reason="test setup")
    assert state.players[P1].health == 1
    enter_play(runtime, P4, 1)

    outcome = drive(runtime, TrickCardRules(runtime).use_duel(P4, ids[4][0], P1))

    assert outcome.damage is not None and outcome.damage.dying is not None
    assert outcome.damage.dying.died and not state.players[P1].alive
    # Immediate identity victory stops before leave-field cleanup or damage.after.
    assert state.hand(P1) == (ids[1][0],)
    assert identity_deaths(runtime) == (IdentityDeathSettlement(DeathConsequences(P1, Role.LORD)),)
    victory = Victory(WinningSide.REBELS, REBELS, VictoryReason.REBELS_ON_LORD_DEATH)
    assert identity_victory(runtime) == victory
    events = _events(recorder)
    timings = [event.timing for event in events]
    assert "death" not in timings and "damage.after" not in timings
    assert IDENTITY_DEATH_EVENT in timings and IDENTITY_VICTORY_EVENT in timings
    assert timings.index(IDENTITY_DEATH_EVENT) < timings.index(IDENTITY_VICTORY_EVENT)
    won = next(event for event in events if event.timing == IDENTITY_VICTORY_EVENT)
    assert won.payload == {
        "side": "rebels",
        "winners": [int(player) for player in sorted(REBELS)],
        "reason": "lord_dead_without_lone_renegade",
    }

    before = state.snapshot()
    record_count = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match="identity game has ended"):
        drive(runtime, TrickCardRules(runtime).use_duel(P4, CardId(999_999), P1))
    with pytest.raises(BasicRuleViolation, match="identity game has ended"):
        drive(runtime, BasicCardRules(runtime).use_peach(P4, CardId(999_999)))
    with pytest.raises(BasicRuleViolation, match="identity game has ended"):
        generate_play_actions(BasicCardRules(runtime), P4)
    with pytest.raises(RuleViolation, match="settlement is closed"):
        drive(runtime, rules.context.resolve_damage(P4, P2, 1))
    assert state.snapshot() == before and len(recorder.records) == record_count


def test_dead_lord_with_sole_surviving_renegade_gives_renegade_victory() -> None:
    runtime, _rules, _recorder, ids = _identity_runtime({8: (DUEL,)})
    for player in (P2, P3, P4, P5, P6, P7):
        runtime.set_alive(player, False, reason="test setup")
    runtime.change_health(P1, -4, reason="test setup")
    enter_play(runtime, P8, 1)

    drive(runtime, TrickCardRules(runtime).use_duel(P8, ids[8][0], P1))

    assert identity_deaths(runtime) == (IdentityDeathSettlement(DeathConsequences(P1, Role.LORD)),)
    assert identity_victory(runtime) == Victory(
        WinningSide.RENEGADE,
        frozenset({P8}),
        VictoryReason.LONE_RENEGADE_SURVIVES,
    )
    observation = build_production_observation(runtime, P8)
    assert observation.alive == (P8,)
    own = next(view for view in observation.players if view.id == P8)
    assert own.own_role == "renegade" and own.revealed_role is None
    assert all(view.own_role is None for view in observation.players if view.id != P8)
    lord = next(view for view in observation.players if view.id == P1)
    assert lord.revealed_role == "lord"


def test_lord_killing_last_threat_ends_before_reward_or_leave_cleanup() -> None:
    runtime, rules, recorder, ids = _identity_runtime({1: (DUEL,), 4: (INSIGHT,)})
    state = runtime.state
    for player in (P2, P5, P6, P7, P8):
        runtime.set_alive(player, False, reason="test setup")
    runtime.change_health(P4, -3, reason="test setup")
    deceased_card = ids[4][0]
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, TrickCardRules(runtime).use_duel(P1, ids[1][0], P4))

    assert not state.players[P4].alive
    assert outcome.damage is not None and outcome.damage.dying is not None
    assert outcome.damage.dying.died
    # The confirm-identity terminal check happens before the leave-field
    # cleanup and before a killer's draw reward. No damage.after follows it.
    assert state.hand(P1) == ()
    assert state.hand(P4) == (deceased_card,)
    settlement = IdentityDeathSettlement(
        DeathConsequences(
            P4,
            Role.REBEL,
            draw_reward=DrawReward(P1, 3),
        ),
    )
    assert identity_deaths(runtime) == (settlement,)
    assert identity_victory(runtime) == Victory(
        WinningSide.LORD_SIDE,
        LORD_SIDE,
        VictoryReason.THREATS_ELIMINATED,
    )
    events = _events(recorder)
    timings = [event.timing for event in events]
    assert "death" not in timings and "damage.after" not in timings
    assert "cards_drawn" not in timings
    settled = next(event for event in events if event.timing == IDENTITY_DEATH_EVENT)
    assert settled.payload["drawn"] == [] and settled.payload["discarded"] == []
    assert settled.payload["victory"]["side"] == "lord_side"
    with pytest.raises(RuleViolation, match="settlement is closed"):
        drive(runtime, rules.context.resolve_damage(P1, P3, 1))


def test_lord_death_without_lone_renegade_still_gives_rebels_victory() -> None:
    runtime, _rules, _recorder, ids = _identity_runtime({2: (DUEL,)})
    for player in (P4, P5, P6, P7, P8):
        runtime.set_alive(player, False, reason="test setup")
    runtime.change_health(P1, -4, reason="test setup")
    enter_play(runtime, P2, 1)

    drive(runtime, TrickCardRules(runtime).use_duel(P2, ids[2][0], P1))

    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )


def test_rescued_rebel_has_no_death_settlement_and_sees_private_role() -> None:
    seen: list[PlayerId] = []

    def rescue(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        assert request.context.reason == "standard_military.basic/dying_rescue"
        assert observation.observer == P4
        own = next(item for item in observation.players if item.id == P4)
        assert own.own_role == "rebel" and own.revealed_role is None
        lord = next(item for item in observation.players if item.id == P1)
        assert lord.revealed_role == "lord" and lord.own_role is None
        assert all(item.own_role is None for item in observation.players if item.id != P4)
        assert all(item.revealed_role is None for item in observation.players if item.id != P1)
        seen.append(request.context.player)
        assert view.kind == "optional"
        inner = view.children[0]
        return Selection("some", items=(pick(inner.options[0].handle),))

    runtime, _rules, _recorder, ids = _identity_runtime(
        {1: (DUEL,), 4: (PEACH,)},
        policies={P4: ScriptedPolicy(rescue)},
    )
    state = runtime.state
    duel, peach = ids[1][0], ids[4][0]
    runtime.change_health(P4, -3, reason="test setup")
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, TrickCardRules(runtime).use_duel(P1, duel, P4))

    assert seen == [P4]
    assert outcome.damage is not None and outcome.damage.dying is not None
    assert not outcome.damage.dying.died and outcome.damage.dying.health_after == 1
    assert state.players[P4].alive and state.players[P4].health == 1
    assert state.hand(P4) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (peach, duel)
    assert identity_deaths(runtime) == () and identity_victory(runtime) is None


def test_rebel_reward_uses_shared_refill_and_preserves_existing_top_cards() -> None:
    runtime, _rules, _recorder, ids = _identity_runtime({1: (DUEL,)})
    state = runtime.state
    runtime.change_health(P4, -3, reason="test setup")
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    existing_top = deck[:2]
    recycled_pool = set(deck[2:])
    state.move_cards(deck[2:], ZoneRef(ZoneKind.DISCARD), placement="append")
    enter_play(runtime, P1, 1)

    drive(runtime, TrickCardRules(runtime).use_duel(P1, ids[1][0], P4))

    assert not state.players[P4].alive
    assert identity_interrupted(runtime) is False and identity_victory(runtime) is None
    [settlement] = identity_deaths(runtime)
    assert len(settlement.drawn) == 3
    assert settlement.drawn[:2] == existing_top
    assert settlement.drawn[2] in recycled_pool
    assert state.hand(P1) == settlement.drawn
    assert state.invariant_violations() == []


def test_exhausted_draw_and_discard_piles_fail_rebel_reward_and_close_table() -> None:
    def decline(_observation: Any, _request: Any, _view: Any) -> Selection:
        return Selection("none")

    runtime, _rules, recorder, ids = _identity_runtime(
        {1: (DUEL,)},
        policies={P8: ScriptedPolicy(decline)},
    )
    state = runtime.state
    runtime.change_health(P4, -3, reason="test setup")
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    state.move_cards(deck[2:], ZoneRef(ZoneKind.HAND, P8), placement="append")
    assert len(state.cards_in(ZoneRef(ZoneKind.DECK))) == 2
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    enter_play(runtime, P1, 1)

    with pytest.raises(RuleViolation, match="not enough cards in draw and discard piles"):
        drive(runtime, TrickCardRules(runtime).use_duel(P1, ids[1][0], P4))

    assert not state.players[P4].alive
    assert identity_interrupted(runtime) is True
    assert identity_deaths(runtime) == () and identity_victory(runtime) is None
    before = state.snapshot()
    record_count = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match="identity table is closed"):
        drive(runtime, TrickCardRules(runtime).use_duel(P1, CardId(999_999), P4))
    with pytest.raises(BasicRuleViolation, match="identity table is closed"):
        generate_play_actions(BasicCardRules(runtime), P1)
    assert state.snapshot() == before and len(recorder.records) == record_count


def test_terminal_identity_victory_stops_chained_damage_propagation() -> None:
    runtime, rules, _recorder, _ids = _identity_runtime({})
    state = runtime.state
    runtime.set_mark(P1, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    runtime.set_mark(P2, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    runtime.change_health(P1, -4, reason="test setup")
    enter_play(runtime, P4, 1)

    outcome = drive(
        runtime,
        rules.context.resolve_damage(P4, P1, 1, nature=DamageNature.THUNDER),
    )

    assert not state.players[P1].alive
    assert state.players[P2].alive and state.players[P2].health == 4
    assert outcome.follow_up == ()
    assert runtime.mark(P1, CHAIN_NAMESPACE, CHAIN_KEY) == 0
    assert runtime.mark(P2, CHAIN_NAMESPACE, CHAIN_KEY) == 1
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )


def test_terminal_identity_victory_stops_remaining_area_trick_targets() -> None:
    runtime, _rules, recorder, ids = _identity_runtime({4: (ARCHERY,), 2: ("闪",)})
    state = runtime.state
    archery, evade = ids[4][0], ids[2][0]
    runtime.change_health(P1, -4, reason="test setup")
    enter_play(runtime, P4, 1)

    outcome = drive(runtime, TrickCardRules(runtime).use_archery(P4, archery))

    assert not state.players[P1].alive
    assert state.players[P2].alive and state.players[P2].health == 4
    assert state.hand(P2) == (evade,)
    assert len(outcome.targets) == 7 and len(outcome.results) == 5
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (archery,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    _assert_no_event_opened_after_victory(recorder)


def test_run_game_stops_on_lethal_lightning_identity_victory() -> None:
    runtime, _rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    lightning = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == LIGHTNING
    )
    state.move_cards((lightning,), ZoneRef(ZoneKind.JUDGE, P1))
    judgement = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].suit == "spade" and 2 <= state.cards[card].rank <= 9
    )
    state.move_cards((judgement,), ZoneRef(ZoneKind.DISCARD))
    state.move_cards((judgement,), ZoneRef(ZoneKind.DECK), placement="top")
    runtime.change_health(P1, -4, reason="test setup")
    runtime.scheduler = TurnScheduler(TURN_PHASES, PIDS, lambda player: state.players[player].alive)

    result = drive(runtime, run_game(runtime, max_phases=20))

    assert result.stop_reason == "identity_victory"
    assert result.phases_played == 2 and result.turns_started == 1
    assert result.actions_taken == 0
    assert result.alive == tuple(player for player in PIDS if player != P1)
    assert result.victory == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert identity_victory(runtime) == result.victory
    assert identity_deaths(runtime) == (IdentityDeathSettlement(DeathConsequences(P1, Role.LORD)),)
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)) == (lightning,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (judgement,)
    events = _events(recorder)
    phases_started = [
        event.payload["phase"] for event in events if event.timing == PHASE_START_EVENT
    ]
    phases_ended = [event.payload["phase"] for event in events if event.timing == PHASE_END_EVENT]
    assert phases_started == ["prepare", "judge"] and phases_ended == ["prepare"]
    assert any(event.timing == IDENTITY_VICTORY_EVENT for event in events)
    assert not any(event.timing == "delayed_trick.resolved" for event in events)
    _assert_no_event_opened_after_victory(recorder)


def test_run_game_stops_immediately_after_terminal_play_action() -> None:
    def choose_duel(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert observation.observer == P1
        if request.context.reason != PLAY_ACTION_REASON:
            raise AssertionError(f"unexpected decision {request.context.reason}")
        for option in view.options:
            if "决斗" in option.label and "seat-4" in option.label:
                return pick(option.handle)
        raise AssertionError("Duel action missing")

    runtime, _rules, recorder, ids = _identity_runtime(
        {1: (DUEL,)},
        policies={P1: ScriptedPolicy(choose_duel)},
    )
    state = runtime.state
    duel = ids[1][0]
    for player in (P2, P3, P5, P6, P7, P8):
        runtime.set_alive(player, False, reason="test setup")
    runtime.change_health(P4, -3, reason="test setup")
    runtime.scheduler = TurnScheduler(("play",), PIDS, lambda player: state.players[player].alive)

    result = drive(runtime, run_game(runtime, max_phases=10))

    assert result.stop_reason == "identity_victory"
    assert result.phases_played == 1 and result.turns_started == 1
    assert result.actions_taken == 1 and result.alive == (P1,)
    assert result.victory == Victory(
        WinningSide.LORD_SIDE,
        LORD_SIDE,
        VictoryReason.THREATS_ELIMINATED,
    )
    assert state.hand(P1) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (duel,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    settlement = identity_deaths(runtime)[0]
    assert settlement.consequences == DeathConsequences(
        P4, Role.REBEL, draw_reward=DrawReward(P1, 3)
    )
    assert settlement.drawn == ()
    events = _events(recorder)
    assert not any(
        event.timing == PHASE_END_EVENT and event.payload["phase"] == "play" for event in events
    )
    _assert_no_event_opened_after_victory(recorder)


def test_terminal_identity_victory_stops_outer_slash_discard() -> None:
    runtime, rules, recorder, ids = _identity_runtime({1: (SLASH,)})
    state = runtime.state
    slash = ids[1][0]
    for player in (P2, P3, P5, P6, P7, P8):
        runtime.set_alive(player, False, reason="test setup")
    runtime.change_health(P4, -3, reason="test setup")
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P4))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert outcome.damage.dying is not None and outcome.damage.dying.died
    assert not state.players[P4].alive
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (slash,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert identity_victory(runtime) == Victory(
        WinningSide.LORD_SIDE,
        LORD_SIDE,
        VictoryReason.THREATS_ELIMINATED,
    )
    _assert_no_event_opened_after_victory(recorder)
    assert state.invariant_violations() == []


def test_terminal_victory_during_nullification_stops_chain_and_outer_cleanup() -> None:
    def use_nullify(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert observation.observer == P5
        assert request.context.reason == "standard_military.tricks/nullify"
        assert view.kind == "optional"
        return Selection("some", items=(pick(view.children[0].options[0].handle),))

    runtime, _rules, recorder, ids = _identity_runtime(
        {4: (ARCHERY,), 5: (NULLIFY,), 6: (NULLIFY,)},
        policies={P5: ScriptedPolicy(use_nullify)},
    )
    state = runtime.state
    archery, first_nullify, counter_nullify = ids[4][0], ids[5][0], ids[6][0]
    runtime.change_health(P1, -4, reason="test setup")
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "card_committed" and event.source_card == first_nullify,
        P1,
    )
    enter_play(runtime, P4, 1)

    outcome = drive(runtime, TrickCardRules(runtime).use_archery(P4, archery))

    assert outcome.targets == (P5, P6, P7, P8, P1, P2, P3)
    assert outcome.results == ()
    assert len(outcome.effects) == 1 and outcome.effects[0].target == P5
    assert not state.players[P1].alive
    assert state.players[P5].alive and state.players[P5].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (archery, first_nullify)
    assert state.hand(P6) == (counter_nullify,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    _assert_no_event_opened_after_victory(recorder)
    assert state.invariant_violations() == []


def test_terminal_victory_during_delayed_trick_judgment_stops_card_and_skip_work() -> None:
    runtime, _rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    indulgence = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == INDULGENCE
    )
    state.move_cards((indulgence,), ZoneRef(ZoneKind.JUDGE, P1))
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    non_heart_index = next(
        index for index, card in enumerate(deck) if state.cards[card].suit != "heart"
    )
    if non_heart_index:
        prefix = deck[:non_heart_index]
        state.move_cards(prefix, ZoneRef(ZoneKind.DISCARD))
        state.move_cards(prefix, ZoneRef(ZoneKind.DECK))
    judgment_card = state.cards_in(ZoneRef(ZoneKind.DECK))[0]
    runtime.change_health(P1, -4, reason="test setup")
    runtime.set_phase_context(1, P1, "judge")
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "judgment" and event.targets == (P1,),
        P1,
    )

    outcome = drive(runtime, TurnPhaseRules(runtime).resolve_judge_phase(P1))

    assert not state.players[P1].alive
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert outcome.judged == (indulgence,)
    [resolution] = outcome.resolutions
    assert resolution.judgment == judgment_card
    assert resolution.skipped_phase is None and resolution.skipped_phase_id is None
    assert resolution.damage is None
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (judgment_card,)
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)) == (indulgence,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert "delayed_trick.resolved" not in [event.timing for event in _events(recorder)]
    _assert_no_event_opened_after_victory(recorder)
    assert state.invariant_violations() == []


def test_terminal_victory_during_judge_nullification_stops_before_judgment() -> None:
    def use_nullify(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert observation.observer == P4
        assert request.context.reason == "standard_military.tricks/nullify"
        assert view.kind == "optional"
        return Selection("some", items=(pick(view.children[0].options[0].handle),))

    runtime, _rules, recorder, ids = _identity_runtime(
        {4: (NULLIFY,)},
        policies={P4: ScriptedPolicy(use_nullify)},
    )
    state = runtime.state
    nullify = ids[4][0]
    indulgence = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == INDULGENCE
    )
    state.move_cards((indulgence,), ZoneRef(ZoneKind.JUDGE, P1))
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))
    runtime.change_health(P1, -4, reason="test setup")
    runtime.set_phase_context(1, P1, "judge")
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "card_committed" and event.source_card == nullify,
        P1,
    )

    outcome = drive(runtime, TurnPhaseRules(runtime).resolve_judge_phase(P1))

    assert not state.players[P1].alive
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert outcome.judged == (indulgence,)
    [resolution] = outcome.resolutions
    assert resolution.judgment is None and resolution.judgment_suit is None
    assert resolution.skipped_phase is None and resolution.skipped_phase_id is None
    assert resolution.damage is None and resolution.nullifications == ()
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)) == (indulgence,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (nullify,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    timings = [event.timing for event in _events(recorder)]
    assert "judgment" not in timings and "delayed_trick.resolved" not in timings
    _assert_no_event_opened_after_victory(recorder)
    assert state.invariant_violations() == []


def test_terminal_victory_during_delayed_trick_discard_stops_phase_skip() -> None:
    runtime, _rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    indulgence = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == INDULGENCE
    )
    state.move_cards((indulgence,), ZoneRef(ZoneKind.JUDGE, P1))
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    non_heart_index = next(
        index for index, card in enumerate(deck) if state.cards[card].suit != "heart"
    )
    if non_heart_index:
        prefix = deck[:non_heart_index]
        state.move_cards(prefix, ZoneRef(ZoneKind.DISCARD))
        state.move_cards(prefix, ZoneRef(ZoneKind.DECK))
    runtime.change_health(P1, -4, reason="test setup")
    runtime.set_phase_context(1, P1, "judge")
    runtime.triggers = KillTargetOnEvent(
        lambda event: (
            event.timing == "cards_moved"
            and event.payload.get("reason")
            == "standard_military.delayed/Indulgence settled to discard"
        ),
        P1,
    )

    outcome = drive(runtime, TurnPhaseRules(runtime).resolve_judge_phase(P1))

    assert not state.players[P1].alive
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    [resolution] = outcome.resolutions
    assert resolution.judgment is not None
    assert resolution.skipped_phase is None and resolution.skipped_phase_id is None
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)) == ()
    assert indulgence in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert "delayed_trick.resolved" not in [event.timing for event in _events(recorder)]
    _assert_no_event_opened_after_victory(recorder)
    assert state.invariant_violations() == []


def test_terminal_victory_during_equipment_discard_stops_equipment_loss_recovery() -> None:
    runtime, _rules, recorder, ids = _identity_runtime({4: (DISMANTLE,)})
    state = runtime.state
    dismantle = ids[4][0]
    silver = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == SILVER_LION
    )
    state.move_cards((silver,), ZoneRef(ZoneKind.EQUIPMENT, P2))
    runtime.change_health(P1, -4, reason="test setup")
    runtime.change_health(P2, -1, reason="test setup")
    rules = TrickCardRules(runtime)
    runtime.triggers = KillTargetOnEvent(
        lambda event: (
            event.timing == "cards_moved"
            and event.payload.get("reason")
            == "standard_military.tricks/Dismantle discards chosen target equipment card"
        ),
        P1,
    )
    enter_play(runtime, P4, 1)

    outcome = drive(runtime, rules.use_dismantle(P4, dismantle, P2))

    assert outcome.status.value == "discarded"
    assert outcome.chosen == silver and outcome.recovery is None
    assert not state.players[P1].alive
    assert state.players[P2].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == ()
    assert silver in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (dismantle,)
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert "healed" not in [event.timing for event in _events(recorder)]
    _assert_no_event_opened_after_victory(recorder)
    assert state.invariant_violations() == []


def test_terminal_victory_during_identity_penalty_stops_outer_death_and_record() -> None:
    runtime, _rules, recorder, ids = _identity_runtime({1: (DUEL, INSIGHT)})
    state = runtime.state
    duel, insight = ids[1]
    silver = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == SILVER_LION
    )
    state.move_cards((silver,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    runtime.change_health(P1, -1, reason="test setup")
    runtime.change_health(P2, -3, reason="test setup")
    rules = TrickCardRules(runtime)
    runtime.triggers = KillTargetOnEvent(
        lambda event: (
            event.timing == "cards_moved"
            and event.payload.get("reason")
            == "standard_military.identity/lord killed a loyalist; discard hand and equipment"
        ),
        P1,
    )
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, rules.use_duel(P1, duel, P2))

    assert outcome.damage is not None and outcome.damage.dying is not None
    assert not state.players[P1].alive and not state.players[P2].alive
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert [item.consequences.deceased for item in identity_deaths(runtime)] == [P1]
    assert insight in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert silver in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (duel,)
    events = _events(recorder)
    assert "death" not in [event.timing for event in events]
    settled = [event for event in events if event.timing == IDENTITY_DEATH_EVENT]
    assert [event.targets for event in settled] == [(P1,)]
    assert "healed" not in [event.timing for event in events]
    _assert_no_event_opened_after_victory(recorder)
    assert state.invariant_violations() == []


def test_terminal_victory_during_judgment_reveal_move_stops_before_judgment_event() -> None:
    runtime, _rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    indulgence = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == INDULGENCE
    )
    state.move_cards((indulgence,), ZoneRef(ZoneKind.JUDGE, P1))
    judgment_card = state.cards_in(ZoneRef(ZoneKind.DECK))[0]
    runtime.change_health(P1, -4, reason="test setup")
    runtime.set_phase_context(1, P1, "judge")
    runtime.triggers = KillTargetOnEvent(
        lambda event: (
            event.timing == "cards_moved"
            and event.payload.get("reason") == "判定：【乐不思蜀】判定"
        ),
        P1,
    )

    outcome = drive(runtime, TurnPhaseRules(runtime).resolve_judge_phase(P1))

    assert not state.players[P1].alive
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    [resolution] = outcome.resolutions
    assert resolution.judgment == judgment_card
    assert resolution.skipped_phase is None and resolution.skipped_phase_id is None
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (judgment_card,)
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P1)) == (indulgence,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    timings = [event.timing for event in _events(recorder)]
    assert "judgment" not in timings and "delayed_trick.resolved" not in timings
    _assert_no_event_opened_after_victory(recorder)
    assert state.invariant_violations() == []


def test_run_game_stops_before_phase_resolution_when_phase_start_ends_game() -> None:
    runtime, _rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    runtime.change_health(P1, -4, reason="test setup")
    runtime.scheduler = TurnScheduler(TURN_PHASES, PIDS, lambda player: state.players[player].alive)
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "phase.start" and event.payload.get("phase") == "prepare",
        P1,
    )

    result = drive(runtime, run_game(runtime, max_phases=10))

    assert result.stop_reason == "identity_victory"
    assert result.phases_played == 1 and result.turns_started == 1
    assert result.actions_taken == 0
    assert not state.players[P1].alive
    assert result.victory == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    timings = [event.timing for event in _events(recorder)]
    assert "phase.end" not in timings and "cards_drawn" not in timings
    assert "judgment" not in timings and "phase.skipped" not in timings
    _assert_no_event_opened_after_victory(recorder)
    assert state.invariant_violations() == []


def test_terminal_victory_during_dying_rescue_heal_stops_rescue_discard() -> None:
    def use_peach(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert observation.observer == P1
        assert request.context.reason == "standard_military.basic/dying_rescue"
        assert view.kind == "optional"
        return Selection("some", items=(pick(view.children[0].options[0].handle),))

    runtime, _rules, recorder, ids = _identity_runtime(
        {1: (PEACH,), 4: (DUEL,)},
        policies={P1: ScriptedPolicy(use_peach)},
    )
    state = runtime.state
    peach, duel = ids[1][0], ids[4][0]
    runtime.change_health(P1, -4, reason="test setup")
    runtime.change_health(P2, -3, reason="test setup")
    rules = TrickCardRules(runtime)
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "healed" and event.targets == (P2,),
        P1,
    )
    enter_play(runtime, P4, 1)

    outcome = drive(runtime, rules.use_duel(P4, duel, P2))

    assert outcome.damage is not None and outcome.damage.dying is not None
    dying = outcome.damage.dying
    assert dying.rescued and not dying.died
    assert len(dying.rescues) == 1 and dying.rescues[0].card == peach
    assert state.players[P2].alive and state.players[P2].health == 1
    assert not state.players[P1].alive
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (duel, peach)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    _assert_no_event_opened_after_victory(recorder)
    assert state.invariant_violations() == []


def test_terminal_victory_during_rescue_commit_does_not_confirm_target_death() -> None:
    def use_peach(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert observation.observer == P1
        assert request.context.reason == "standard_military.basic/dying_rescue"
        assert view.kind == "optional"
        return Selection("some", items=(pick(view.children[0].options[0].handle),))

    runtime, _rules, recorder, ids = _identity_runtime(
        {1: (PEACH,), 4: (DUEL,)},
        policies={P1: ScriptedPolicy(use_peach)},
    )
    state = runtime.state
    peach, duel = ids[1][0], ids[4][0]
    runtime.change_health(P1, -4, reason="test setup")
    runtime.change_health(P2, -3, reason="test setup")
    rules = TrickCardRules(runtime)
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "card_committed" and event.source_card == peach,
        P1,
    )
    enter_play(runtime, P4, 1)

    outcome = drive(runtime, rules.use_duel(P4, duel, P2))

    assert outcome.damage is not None and outcome.damage.dying is not None
    dying = outcome.damage.dying
    assert not dying.died and dying.health_after == 0 and dying.rescues == ()
    assert dying.aborted_by_terminal is True
    assert state.players[P2].alive and state.players[P2].health == 0
    assert not state.players[P1].alive
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert [item.consequences.deceased for item in identity_deaths(runtime)] == [P1]
    settled = [event for event in _events(recorder) if event.timing == IDENTITY_DEATH_EVENT]
    assert [event.targets for event in settled] == [(P1,)]
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (duel, peach)
    assert "death" not in [event.timing for event in _events(recorder)]
    _assert_no_event_opened_after_victory(recorder)
    assert state.invariant_violations() == []


def test_terminal_victory_during_damage_before_window_stops_hp_application() -> None:
    runtime, rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    runtime.change_health(P1, -4, reason="test setup")
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "damage.before" and event.targets == (P2,),
        P1,
    )
    enter_play(runtime, P4, 1)

    outcome = drive(runtime, rules.context.resolve_damage(P4, P2, 1))

    assert not state.players[P1].alive
    assert state.players[P2].alive and state.players[P2].health == 4
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert outcome.requested == 1
    assert outcome.dealt == 0 and outcome.hp_reduced == 0
    assert outcome.hp_after_application == 4 and outcome.hp_after_resolution == 4
    assert outcome.alive_after_resolution and outcome.dying is None
    events = _events(recorder)
    assert not [
        event for event in events if event.timing == "damage.after" and event.targets == (P2,)
    ]
    _assert_no_event_opened_after_victory(recorder)
    assert state.invariant_violations() == []


def test_terminal_victory_during_dying_enter_skips_rescue_requests() -> None:
    rescue_prompts: list[str] = []

    def record_rescue(
        _observation: Observation, _request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        rescue_prompts.append(view.prompt)
        return Selection("none")

    runtime, _rules, _recorder, ids = _identity_runtime(
        {3: (PEACH,), 4: (DUEL,)},
        policies={P3: ScriptedPolicy(record_rescue)},
    )
    state = runtime.state
    duel = ids[4][0]
    runtime.change_health(P1, -4, reason="test setup")
    runtime.change_health(P2, -3, reason="test setup")
    rules = TrickCardRules(runtime)
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "dying.enter" and event.targets == (P2,),
        P1,
    )
    enter_play(runtime, P4, 1)

    outcome = drive(runtime, rules.use_duel(P4, duel, P2))

    assert len(rescue_prompts) == 1
    assert "seat-1" in rescue_prompts[0] and "seat-2" not in rescue_prompts[0]
    assert outcome.damage is not None and outcome.damage.dying is not None
    dying = outcome.damage.dying
    assert dying.aborted_by_terminal is True
    assert not dying.died and dying.health_after == 0 and dying.rescues == ()
    assert state.players[P2].alive and state.players[P2].health == 0
    assert state.players[P3].alive and state.hand(P3) == (ids[3][0],)
    assert not state.players[P1].alive
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (duel,)
    _assert_no_event_opened_after_victory(_recorder)
    assert state.invariant_violations() == []


def test_run_game_skips_phase_body_when_phase_start_kills_current_player() -> None:
    runtime, _rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    order = (P4, P1, P2, P3, P5, P6, P7, P8)
    runtime.scheduler = TurnScheduler(
        TURN_PHASES, order, lambda player: state.players[player].alive
    )
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "phase.start" and event.payload.get("phase") == "prepare",
        P4,
    )

    result = drive(runtime, run_game(runtime, max_phases=1))

    assert result.stop_reason == "max_phases"
    assert result.phases_played == 1 and result.turns_started == 1
    assert result.actions_taken == 0
    assert not state.players[P4].alive and state.players[P1].alive
    assert identity_victory(runtime) is None
    events = _events(recorder)
    assert [
        event.payload["phase"]
        for event in events
        if event.timing == PHASE_START_EVENT and event.actor == P4
    ] == ["prepare"]
    assert [
        event for event in events if event.timing == PHASE_END_EVENT and event.actor == P4
    ] == []
    assert state.invariant_violations() == []
