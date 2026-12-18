"""Trace v6 and from-start replay for the nonformal target-deck prototype."""

from __future__ import annotations

import copy
from dataclasses import replace
from typing import Any

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, StateRecord, apply_operations
from sgs.engine.state import Card
from sgs.rules.domain import DamageNature, describe
from sgs.rules.identity import (
    DeathConsequences,
    Role,
    Victory,
    VictoryReason,
    WinningSide,
)
from sgs.rules.standard_military import build_target_deck
from sgs.simulation import (
    PROTOTYPE_SCENARIO,
    PrototypeAction,
    PrototypeConfig,
    replay_prototype,
    run_prototype_game,
)
from sgs.simulation.standard_military_basic_use import (
    DUEL,
    EVADE,
    PEACH,
    PROTOTYPE_RULES_VERSION,
    SLASH,
    WINE,
    BasicUsePrototype,
    IdentityDeathSettlement,
)
from sgs.strategy.sdk.policy import Policy
from sgs.trace.replay import Playback, ReplayMismatch
from sgs.trace.serde import (
    document_from_json,
    document_to_json,
    with_replaced_selection,
)
from tests.helpers import ScriptedPolicy
from tests.test_standard_military_basic_use import P1, P2, _named, _one

P3, P4, P5, P6, P7, P8 = (PlayerId(index) for index in range(3, 9))
PIDS = (P1, P2, P3, P4, P5, P6, P7, P8)


def _leading(deck: tuple[Card, ...], *cards: Card) -> tuple[Card, ...]:
    leading_ids = {card.id for card in cards}
    return (*cards, *(card for card in deck if card.id not in leading_ids))


def _scripted_run() -> tuple[PrototypeConfig, tuple[Policy, ...], list[str]]:
    deck = build_target_deck()
    slash_one, slash_two = _named(deck, SLASH)[0], _named(deck, SLASH)[1]
    evade, peach = _named(deck, EVADE)[0], _named(deck, PEACH)[0]
    wine, inert = _one(deck, WINE), _one(deck, DUEL)
    ordered = _leading(deck, slash_one, evade, slash_two, peach, wine, inert)
    asked: list[str] = []

    def answer(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        assert observation.observer == P2
        assert request.context.reason == "standard_military.prototype/evade"
        assert view.kind == "optional" and len(view.children) == 1
        inner = view.children[0]
        assert inner.kind == "options"
        assert [option.label for option in inner.options] == [f"打出{describe(evade)}"]
        own = next(player for player in observation.players if player.id == P2)
        assert own.hand is not None
        asked.append(f"{request.context.turn}:{len(own.hand)}")
        if len(asked) == 1:
            return Selection("none")
        return Selection("some", items=(pick(inner.options[0].handle),))

    policy = ScriptedPolicy(answer)
    actions = (
        PrototypeAction("enter_play", player=P1, turn=1),
        PrototypeAction("use_wine", player=P1, card=wine.id),
        PrototypeAction("use_slash", player=P1, card=slash_one.id, target=P2),
        PrototypeAction("enter_play", player=P2, turn=2),
        PrototypeAction("use_peach", player=P2, card=peach.id),
        PrototypeAction("enter_play", player=P1, turn=3),
        PrototypeAction("use_slash", player=P1, card=slash_two.id, target=P2),
    )
    config = PrototypeConfig(
        seed=41,
        game_id="prototype-replay-two-seat",
        players=2,
        deal=3,
        deck=ordered,
        actions=actions,
    )
    return config, (policy, policy), asked


def test_prototype_run_roundtrips_json_and_replays_actions_and_decisions() -> None:
    config, (first, second), asked = _scripted_run()
    original = run_prototype_game(config, {P1: first, P2: second})

    assert asked == ["1:3", "3:2"]
    assert original.document.game_id == "prototype-replay-two-seat"
    assert original.document.rules_version == PROTOTYPE_RULES_VERSION
    assert original.document.seed == 41
    assert original.document.policies == {"1": "test-script@1", "2": "test-script@1"}
    assert original.document.scenario["prototype"] == PROTOTYPE_SCENARIO
    assert original.document.scenario["players"] == 2
    assert original.document.scenario["deal"] == 3
    assert original.document.scenario["roles"] is None
    assert len(original.document.scenario["cards"]) == 161
    assert original.document.scenario["actions"][1] == {
        "action": "use_wine",
        "player": int(P1),
        "card": int(original.results[0].card),
        "target": None,
        "turn": None,
    }
    assert [result.status for result in original.results] == [
        "wine_armed",
        "damaged",
        "healed",
        "evaded",
    ]
    boosted, evaded = original.results[1], original.results[3]
    assert boosted.damage is not None and evaded.damage is None
    assert boosted.damage.requested == boosted.damage.dealt == 2
    assert boosted.damage.nature is DamageNature.NORMAL
    assert (boosted.damage.hp_before, boosted.damage.hp_after_resolution) == (4, 2)
    assert original.results[2].recovery is not None
    assert original.results[2].recovery.recovered == 1
    assert evaded.response_card is not None
    assert original.table.state.players[P2].health == 3
    assert original.table.state.hand(P1) == ()
    remaining_p2 = original.table.state.hand(P2)
    assert len(remaining_p2) == 1
    assert original.table.state.cards[remaining_p2[0]].name == DUEL
    final_state = original.document.final_state
    assert final_state is not None
    assert original.document.initial_state["zones"]["deck:"] == final_state["zones"]["deck:"]
    assert evaded.response_card is not None
    assert original.document.initial_state["zones"]["hand:2"] == [
        int(evaded.response_card),
        int(original.results[2].card),
        remaining_p2[0],
    ]
    assert final_state["players"]["2"]["health"] == 3
    assert original.document.outcome is not None
    raw_results = original.document.outcome["results"]
    assert isinstance(raw_results, list) and [item["status"] for item in raw_results] == [
        "wine_armed",
        "damaged",
        "healed",
        "evaded",
    ]
    assert raw_results[1]["damage"]["nature"] == "normal"
    assert raw_results[1]["damage"]["dying"] is None
    assert raw_results[2]["recovery"] == {
        "target": int(P2),
        "requested": 1,
        "health_before": 2,
        "health_after": 3,
        "recovered": 1,
    }
    assert original.document.outcome["victory"] is None
    assert original.document.outcome["identity_deaths"] == []
    assert "chance" not in {record.kind for record in original.document.records}
    decisions = original.document.decisions
    assert len(decisions) == 2
    assert [record.selected for record in decisions] == [
        Selection("none"),
        decisions[1].selected,
    ]
    assert decisions[1].selected is not None and decisions[1].selected.kind == "some"
    assert all(
        record.accepted and record.context == "standard_military.prototype/evade"
        for record in decisions
    )
    assert [record.seq for record in original.document.records] == list(
        range(1, len(original.document.records) + 1)
    )
    rebuilt = copy.deepcopy(original.document.initial_state)
    for record in original.document.records:
        if isinstance(record, StateRecord):
            apply_operations(rebuilt, record.operations)
    assert rebuilt == original.document.final_state

    text = document_to_json(original.document)
    restored = document_from_json(text)
    assert restored == original.document
    replayed = replay_prototype(restored)
    assert replayed.document == original.document
    assert replayed.results == original.results
    assert replayed.table.state.snapshot() == original.document.final_state
    assert replayed.table.recorder.ordered() == original.document.records
    assert replayed.table.victory is None and replayed.table.roles is None


def test_same_prototype_config_and_fresh_policies_reproduce_identical_trace() -> None:
    config, (first, second), _asked = _scripted_run()
    one = run_prototype_game(config, {P1: first, P2: second})
    same_config, (first_again, second_again), _asked_again = _scripted_run()
    assert same_config == config
    two = run_prototype_game(same_config, {P1: first_again, P2: second_again})
    assert one.document == two.document
    assert one.results == two.results
    # This prototype action path uses no randomness, so changing only the seed
    # changes metadata while records/results remain equal; each run still gets
    # fresh scripted policy closures.
    _, (third_first, third_second), _asked_third = _scripted_run()
    different = run_prototype_game(replace(config, seed=42), {P1: third_first, P2: third_second})
    assert different.document.records == one.document.records
    assert different.document.seed != one.document.seed


def test_replay_rejects_valid_but_different_selection_in_log() -> None:
    config, (first, second), _asked = _scripted_run()
    original = run_prototype_game(config, {P1: first, P2: second})
    declined = original.document.decisions[0]
    inner = declined.view.children[0]
    assert inner.kind == "options"
    changed = with_replaced_selection(
        original.document,
        declined,
        Selection("some", items=(pick(inner.options[0].handle),)),
    )
    with pytest.raises(ReplayMismatch):
        replay_prototype(changed)


def test_replay_rejects_forged_handle_in_log_as_illegal_not_state_divergence() -> None:
    config, (first, second), _asked = _scripted_run()
    original = run_prototype_game(config, {P1: first, P2: second})
    decision = original.document.decisions[1]
    assert isinstance(decision, DecisionRecord)
    forged = with_replaced_selection(
        original.document, decision, Selection("option", handle="d999:r:0")
    )
    with pytest.raises(ReplayMismatch, match="not legal on replay"):
        replay_prototype(forged)


def test_replay_rejects_tampered_initial_final_or_outcome_even_when_records_match() -> None:
    config, (first, second), _asked = _scripted_run()
    original = run_prototype_game(config, {P1: first, P2: second}).document
    assert original.initial_state is not None and original.final_state is not None
    assert original.outcome is not None

    changed_initial = copy.deepcopy(original.initial_state)
    changed_initial["players"]["1"]["health"] = 3
    with pytest.raises(ReplayMismatch, match="initial state"):
        replay_prototype(replace(original, initial_state=changed_initial))

    changed_final = copy.deepcopy(original.final_state)
    changed_final["turn"] = int(changed_final["turn"]) + 100
    with pytest.raises(ReplayMismatch, match="final state"):
        replay_prototype(replace(original, final_state=changed_final))

    changed_outcome = copy.deepcopy(original.outcome)
    changed_outcome["results"][1]["damage"]["dealt"] = 1
    with pytest.raises(ReplayMismatch, match="outcome"):
        replay_prototype(replace(original, outcome=changed_outcome))


def test_replay_rejects_wrong_version_missing_tag_and_truncated_script() -> None:
    config, (first, second), _asked = _scripted_run()
    original = run_prototype_game(config, {P1: first, P2: second}).document
    with pytest.raises(ReplayMismatch, match="rules version"):
        replay_prototype(
            replace(original, rules_version="standard_military.basic-use.prototype.v4")
        )
    with pytest.raises(ReplayMismatch, match="schema version"):
        replay_prototype(replace(original, schema_version=4))
    with pytest.raises(ReplayMismatch, match="prototype scenario"):
        replay_prototype(replace(original, scenario={"prototype": "something-else"}))
    truncated = dict(original.scenario, actions=original.scenario["actions"][:-1])
    with pytest.raises(ReplayMismatch, match="recorded decisions were not replayed"):
        replay_prototype(replace(original, scenario=truncated))


def _identity_run() -> tuple[PrototypeConfig, dict[PlayerId, Policy]]:
    cards = build_target_deck()
    wines, slashes = _named(cards, WINE), _named(cards, SLASH)
    # P2 (loyalist) gets two Wine + two Slash; P8 gets the final Slash.
    # Every other initial card is response-inert, so no unintended rescue arises.
    actors = (wines[0], wines[1], slashes[0], slashes[1], slashes[2])
    excluded = {"桃", "酒", "无懈可击", "闪", "杀", "火杀", "雷杀"}
    actor_ids = {card.id for card in actors}
    inert = [card for card in cards if card.id not in actor_ids and card.name not in excluded]
    assert len(inert) >= 27
    slots: list[Card | None] = [None] * 32
    # Eight-seat round-robin deal positions: seat s receives s-1, s+7, s+15, s+23.
    for offset, card in enumerate((wines[0], wines[1], slashes[0], slashes[1])):
        slots[1 + 8 * offset] = card
    for offset, card in enumerate((slashes[2], inert[0], inert[1], inert[2])):
        slots[7 + 8 * offset] = card
    inert_cursor = 3
    for position in range(32):
        if slots[position] is None:
            slots[position] = inert[inert_cursor]
            inert_cursor += 1
    leading = tuple(card for card in slots if card is not None)
    ordered = _leading(cards, *leading)
    roles = {
        P1: Role.LORD,
        P2: Role.LOYALIST,
        P3: Role.LOYALIST,
        P4: Role.REBEL,
        P5: Role.REBEL,
        P6: Role.REBEL,
        P7: Role.REBEL,
        P8: Role.RENEGADE,
    }
    actions = (
        PrototypeAction("enter_play", player=P2, turn=1),
        PrototypeAction("use_wine", player=P2, card=wines[0].id),
        PrototypeAction("use_slash", player=P2, card=slashes[0].id, target=P1),
        PrototypeAction("enter_play", player=P2, turn=2),
        PrototypeAction("use_wine", player=P2, card=wines[1].id),
        PrototypeAction("use_slash", player=P2, card=slashes[1].id, target=P1),
        PrototypeAction("enter_play", player=P8, turn=3),
        PrototypeAction("use_slash", player=P8, card=slashes[2].id, target=P1),
    )

    def unexpected(*_args: Any) -> Selection:
        raise AssertionError("no decisions expected on this lethal script")

    policy = ScriptedPolicy(unexpected)
    config = PrototypeConfig(
        seed=7,
        game_id="prototype-replay-identity-terminal",
        players=8,
        deal=4,
        deck=ordered,
        roles=roles,
        actions=actions,
    )
    return config, {player: policy for player in PIDS}


def test_identity_prototype_trace_roundtrips_and_replays_reward_free_terminal_victory() -> None:
    config, policies = _identity_run()
    original = run_prototype_game(config, policies)

    assert original.document.rules_version == PROTOTYPE_RULES_VERSION
    assert original.document.policies == {str(int(player)): "test-script@1" for player in PIDS}
    assert config.roles is not None
    assert original.document.scenario["roles"] == {
        str(int(player)): role.value for player, role in config.roles.items()
    }
    assert original.document.decisions == ()
    assert [result.status for result in original.results] == [
        "wine_armed",
        "damaged",
        "wine_armed",
        "damaged",
        "damaged",
    ]
    damage = [result.damage for result in original.results if result.damage is not None]
    assert [
        (item.requested, item.dealt, item.hp_before, item.hp_after_resolution) for item in damage
    ] == [
        (2, 2, 5, 3),
        (2, 2, 3, 1),
        (1, 1, 1, 0),
    ]
    final_damage = damage[-1]
    assert final_damage.nature is DamageNature.NORMAL and final_damage.dying is not None
    assert final_damage.dying.died and final_damage.dying.rescues == ()
    assert original.table.victory == Victory(
        WinningSide.REBELS,
        frozenset({P4, P5, P6, P7}),
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert original.table.identity_deaths == [
        IdentityDeathSettlement(DeathConsequences(deceased=P1, revealed_role=Role.LORD))
    ]
    assert original.document.final_state is not None
    assert original.document.final_state["players"]["1"]["alive"] is False
    assert original.document.final_state["players"]["1"]["role"] == "lord"
    assert original.document.final_state["players"]["8"]["alive"] is True
    assert original.document.outcome is not None
    assert original.document.outcome["victory"] == {
        "side": "rebels",
        "winners": [int(P4), int(P5), int(P6), int(P7)],
        "reason": "lord_dead_without_lone_renegade",
    }
    assert original.document.outcome["identity_deaths"] == [
        {
            "consequences": {
                "deceased": int(P1),
                "revealed_role": "lord",
                "draw_reward": None,
                "forced_discard": None,
            },
            "drawn": [],
            "discarded": [],
        }
    ]

    restored = document_from_json(document_to_json(original.document))
    assert restored == original.document
    replayed = replay_prototype(restored)
    assert replayed.document == original.document
    assert replayed.results == original.results
    assert replayed.table.victory == original.table.victory
    assert replayed.table.identity_deaths == original.table.identity_deaths
    assert replayed.table.state.snapshot() == original.document.final_state


def test_action_and_scenario_parsing_reject_malformed_commands_and_oracles() -> None:
    for kwargs in (
        {"action": "unknown", "player": 1},
        {"action": "enter_play", "player": 1},
        {"action": "enter_play", "player": 1, "turn": 1, "target": 2},
        {"action": "use_wine", "player": 1},
        {"action": "use_wine", "player": 1, "card": 1, "target": 2},
        {"action": "use_slash", "player": 1, "card": 1},
        {"action": "use_duel", "player": True, "card": 1, "target": 2},
        {"action": "use_snatch", "player": 1, "card": True, "target": 2},
        {"action": "use_peach", "player": 1, "card": 1, "turn": 1},
    ):
        bad: Any = kwargs
        with pytest.raises(ValueError):
            PrototypeAction(**bad)
    with pytest.raises(ValueError, match="unknown prototype action keys"):
        PrototypeAction.from_dict({"action": "use_wine", "player": 1, "card": 2, "extra": 3})
    with pytest.raises(ValueError, match="unknown prototype action"):
        PrototypeAction.from_dict({"action": "use_attack", "player": 1})

    config, (first, _second), _asked = _scripted_run()
    document = run_prototype_game(config, {P1: first, P2: first}).document
    malformed = dict(document.scenario, actions=[{"action": "use_wine", "player": 1}])
    with pytest.raises(ReplayMismatch, match="invalid prototype scenario"):
        replay_prototype(replace(document, scenario=malformed))
    invalid_roles: dict[str, Any] = {
        "prototype": PROTOTYPE_SCENARIO,
        "players": 8,
        "deal": 4,
        "roles": {"1": "not-a-role"},
        "cards": None,
        "actions": [],
    }
    with pytest.raises(ReplayMismatch, match="invalid prototype scenario"):
        replay_prototype(replace(document, scenario=invalid_roles))

    policy = ScriptedPolicy(lambda *_args: Selection("none"))
    with pytest.raises(ValueError, match="policies for every seat or a decision oracle"):
        BasicUsePrototype(players=2)
    with pytest.raises(ValueError, match="either public policies or a decision oracle"):
        BasicUsePrototype(
            {P1: policy, P2: policy},
            players=2,
            decision_oracle=Playback(document),
        )
    with pytest.raises(ValueError, match="missing \\(2,\\)"):
        BasicUsePrototype({P1: policy}, players=2)
