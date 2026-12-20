"""Passive candidate mounts in the target-deck prototype, not formal equipment rules."""

from __future__ import annotations

from typing import Any

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import DyingOutcome
from sgs.rules.identity import DeathConsequences, ForcedDiscard, Role
from sgs.rules.standard_military import build_target_deck
from sgs.rules.standard_military.geometry import candidate_distance
from sgs.simulation import (
    PrototypeAction,
    PrototypeConfig,
    replay_prototype,
    run_prototype_game,
)
from sgs.simulation.standard_military_basic_use import (
    INSIGHT,
    PROTOTYPE_RULES_VERSION,
    SLASH,
    BasicUseResult,
    IdentityDeathSettlement,
    UseRejected,
)
from sgs.trace.serde import document_from_json, document_to_json
from tests.helpers import ScriptedPolicy, drive
from tests.test_standard_military_basic_use import (
    P1,
    P2,
    P3,
    _assert_rejected_without_change,
    _decisions,
    _discard,
    _give,
    _one,
    _processing,
    _table,
)
from tests.test_standard_military_identity_prototype import _identity_table


def _equipment(table: Any, player: PlayerId) -> tuple[int, ...]:
    return tuple(int(card) for card in table.state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, player)))


def _slot_snapshot(table: Any) -> tuple[dict[str, Any], int]:
    return table.state.snapshot(), len(table.recorder.records)


def test_use_equip_moves_real_passive_mounts_to_empty_slots_and_rejects_other_cards() -> None:
    deck = build_target_deck()
    offensive, defensive = _one(deck, "赤兔"), _one(deck, "的卢")
    second_offensive = _one(deck, "大宛")
    # These three remain outside the executable equipment subset; 八卦阵,
    # 仁王盾 and 藤甲 are supported candidate armors and are tested separately.
    weapon, armor, treasure = (
        _one(deck, "青龙偃月刀"),
        _one(deck, "白银狮子"),
        _one(deck, "木牛流马"),
    )
    table = _table(players=4)
    _give(table, P1, weapon, armor, treasure, offensive, defensive, second_offensive)
    table.enter_play(1, P1)

    for card in (weapon, armor, treasure):
        _assert_rejected_without_change(
            table,
            table.use_equip(P1, card.id),
            "requires a physical 可执行的候选装备",
        )
    assert _equipment(table, P1) == () and _discard(table) == () and _processing(table) == ()

    first = drive(table.runtime, table.use_equip(P1, offensive.id))
    assert first == BasicUseResult("equipped", P1, offensive.id, (P1,))
    assert _equipment(table, P1) == (int(offensive.id),)
    assert _discard(table) == () and _processing(table) == ()
    assert table.state.hand(P1) == (
        weapon.id,
        armor.id,
        treasure.id,
        defensive.id,
        second_offensive.id,
    )

    second = drive(table.runtime, table.use_equip(P1, defensive.id))
    assert second == BasicUseResult("equipped", P1, defensive.id, (P1,))
    assert _equipment(table, P1) == (int(offensive.id), int(defensive.id))
    assert _discard(table) == () and _decisions(table) == []
    # A third real mount for the already occupied offensive slot cannot replace it.
    _assert_rejected_without_change(
        table,
        table.use_equip(P1, second_offensive.id),
        "does not implement replacing an occupied offensive_mount",
    )
    assert table.state.hand(P1) == (weapon.id, armor.id, treasure.id, second_offensive.id)
    assert table.state.players[P1].skills == []


def test_use_equip_requires_own_phase_physical_hand_mount_and_clean_table() -> None:
    deck = build_target_deck()
    offensive, another = _one(deck, "赤兔"), _one(deck, "大宛")
    slash = _one(deck, SLASH)
    table = _table(players=4)
    _give(table, P1, offensive, another)
    _give(table, P2, slash)
    # No entered play phase yet.
    with pytest.raises(UseRejected, match="own entered play phase"):
        drive(table.runtime, table.use_equip(P1, offensive.id))
    table.enter_play(1, P2)
    snapshot, count = _slot_snapshot(table)
    with pytest.raises(UseRejected, match="own entered play phase"):
        drive(table.runtime, table.use_equip(P1, offensive.id))
    assert table.state.snapshot() == snapshot and len(table.recorder.records) == count
    table.enter_play(2, P1)
    with pytest.raises(UseRejected, match="not in the user's hand"):
        drive(table.runtime, table.use_equip(P1, slash.id))
    with pytest.raises(UseRejected, match="own entered play phase"):
        drive(table.runtime, table.use_equip(P2, offensive.id))
    assert _equipment(table, P1) == _equipment(table, P2) == ()
    assert table.state.hand(P1) == (offensive.id, another.id)
    assert table.state.hand(P2) == (slash.id,)


def test_equipped_offensive_mount_extends_outgoing_slash_range_to_distance_two() -> None:
    deck = build_target_deck()
    mount, slash = _one(deck, "赤兔"), _one(deck, SLASH)
    target_card = _one(deck, INSIGHT)
    table = _table(players=4)
    _give(table, P1, mount, slash)
    _give(table, P3, target_card)
    table.enter_play(1, P1)

    equipped = drive(table.runtime, table.use_equip(P1, mount.id))
    assert equipped.status == "equipped"
    assert candidate_distance(table.state, P1, P3).distance == 1
    result = drive(table.runtime, table.use_slash(P1, slash.id, P3))

    assert result.status == "damaged" and result.targets == (P3,)
    assert result.damage is not None
    assert (result.damage.requested, result.damage.dealt, result.damage.hp_after_resolution) == (
        1,
        1,
        3,
    )
    assert table.state.players[P3].health == 3 and table.state.hand(P3) == (target_card.id,)
    assert table.state.hand(P1) == () and _equipment(table, P1) == (int(mount.id),)
    assert _discard(table) == (slash.id,) and _processing(table) == ()
    assert table.runtime.rules_version == PROTOTYPE_RULES_VERSION


def test_defensive_mount_blocks_incoming_slash_and_snatch_but_not_owner_outgoing() -> None:
    deck = build_target_deck()
    defense, owner_slash = _one(deck, "的卢"), _one(deck, SLASH, 1)
    incoming_slash, snatch = _one(deck, SLASH), _one(deck, "顺手牵羊")
    secret = _one(deck, INSIGHT)
    table = _table(players=4)
    _give(table, P2, defense, owner_slash, secret)
    table.enter_play(1, P2)
    assert drive(table.runtime, table.use_equip(P2, defense.id)).status == "equipped"
    _give(table, P1, incoming_slash, snatch)
    table.enter_play(2, P1)

    assert candidate_distance(table.state, P1, P2).distance == 2
    snapshot, count = _slot_snapshot(table)
    with pytest.raises(
        UseRejected,
        match="candidate attack range 1 after mount distance and supported printed weapon range",
    ):
        drive(table.runtime, table.use_slash(P1, incoming_slash.id, P2))
    with pytest.raises(UseRejected, match="candidate distance 1 after mounts"):
        drive(table.runtime, table.use_snatch(P1, snatch.id, P2))
    assert table.state.snapshot() == snapshot and len(table.recorder.records) == count
    assert table.state.players[P2].health == 4 and table.state.hand(P1) == (
        incoming_slash.id,
        snatch.id,
    )

    # The same defensive mount does not lengthen P2's own outgoing distance.
    table.enter_play(3, P2)
    outgoing = drive(table.runtime, table.use_slash(P2, owner_slash.id, P1))
    assert outgoing.status == "damaged" and outgoing.damage is not None
    assert outgoing.damage.hp_after_resolution == 3
    assert table.state.players[P1].health == 3
    assert _equipment(table, P2) == (int(defense.id),)


def test_offensive_mount_allows_snatch_at_former_distance_two_with_hidden_choice() -> None:
    deck = build_target_deck()
    mount, snatch = _one(deck, "紫骍"), _one(deck, "顺手牵羊")
    secret = _one(deck, INSIGHT)
    seen: list[tuple[PlayerId, str, Selection]] = []

    def choose_hidden(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert view.kind == "options" and len(view.options) == 1
        assert view.prompt == "请选择要获得的目标手牌"
        assert view.options[0].label == "目标的一张暗置手牌"
        selected = pick(view.options[0].handle)
        seen.append((observation.observer, request.context.reason, selected))
        return selected

    table = _table(choose_hidden, players=4)
    _give(table, P1, mount, snatch)
    _give(table, P3, secret)
    table.enter_play(1, P1)
    drive(table.runtime, table.use_equip(P1, mount.id))
    assert candidate_distance(table.state, P1, P3).distance == 1

    result = drive(table.runtime, table.use_snatch(P1, snatch.id, P3))

    assert result == BasicUseResult("gained", P1, snatch.id, (P3,), target_hand_card=secret.id)
    assert [observer for observer, _reason, _selected in seen] == [P1]
    assert seen[0][1] == "standard_military.prototype/snatch_hand"
    assert table.state.hand(P1) == (secret.id,) and table.state.hand(P3) == ()
    assert _equipment(table, P1) == (int(mount.id),) and _discard(table) == (snatch.id,)
    decisions = _decisions(table)
    assert len(decisions) == 1 and isinstance(decisions[0], DecisionRecord)
    assert decisions[0].accepted and decisions[0].selected == seen[0][2]


def test_confirmed_death_discards_hand_and_equipped_mount_together_before_final_slash() -> None:
    deck = build_target_deck()
    mount, inert = _one(deck, "大宛"), _one(deck, INSIGHT)
    slash = _one(deck, SLASH)
    table = _table(players=4)
    _give(table, P2, mount, inert)
    table.enter_play(1, P2)
    drive(table.runtime, table.use_equip(P2, mount.id))
    assert _equipment(table, P2) == (int(mount.id),) and table.state.hand(P2) == (inert.id,)
    _give(table, P1, slash)
    table.runtime.change_health(P2, -3, reason="test setup: mounted seat at one health")
    table.enter_play(2, P1)

    result = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    assert result.damage is not None and result.damage.dying == DyingOutcome(
        target=P2, source=P1, entered_at_health=0, rescues=(), died=True, health_after=0
    )
    assert not table.state.players[P2].alive
    assert table.state.hand(P2) == () and _equipment(table, P2) == ()
    assert _equipment(table, P1) == () and _processing(table) == ()
    assert _discard(table) == (inert.id, mount.id, slash.id)


def test_identity_lord_kills_loyalist_and_forced_discard_includes_real_equipped_mount() -> None:
    deck = build_target_deck()
    mount, leftover, slash = _one(deck, "赤兔"), _one(deck, INSIGHT), _one(deck, SLASH)
    target_card = _one(deck, INSIGHT, 2)
    table = _identity_table()
    _give(table, P1, mount, leftover, slash)
    _give(table, P2, target_card)
    table.runtime.change_health(P2, -3, reason="test setup: loyalist at one health")
    table.enter_play(1, P1)
    drive(table.runtime, table.use_equip(P1, mount.id))

    result = drive(table.runtime, table.use_slash(P1, slash.id, P2))

    assert (
        result.status == "damaged" and result.damage is not None and result.damage.dying is not None
    )
    assert result.damage.dying.died and not table.state.players[P2].alive
    assert _equipment(table, P1) == () and table.state.hand(P1) == ()
    assert _discard(table) == (target_card.id, leftover.id, mount.id, slash.id)
    consequence = DeathConsequences(
        deceased=P2,
        revealed_role=Role.LOYALIST,
        forced_discard=ForcedDiscard(P1, ("hand", "equipment", "judge")),
    )
    assert table.identity_deaths == [
        IdentityDeathSettlement(consequence, discarded=(leftover.id, mount.id))
    ]
    assert table.victory is None


def test_runner_records_and_replays_use_equip_into_real_equipment_zone() -> None:
    deck = build_target_deck()
    mount = _one(deck, "赤兔")
    ordered = (mount, *(card for card in deck if card.id != mount.id))

    def unexpected(*_args: Any) -> Selection:
        raise AssertionError("equipment use asks no player decision")

    policy = ScriptedPolicy(unexpected)
    config = PrototypeConfig(
        seed=19,
        game_id="prototype-replay-equip",
        players=2,
        deal=1,
        deck=ordered,
        actions=(
            PrototypeAction("enter_play", player=P1, turn=1),
            PrototypeAction("use_equip", player=P1, card=mount.id),
        ),
    )
    original = run_prototype_game(config, {P1: policy, P2: policy})
    [result] = original.results
    assert result == BasicUseResult("equipped", P1, mount.id, (P1,))
    assert original.document.rules_version == PROTOTYPE_RULES_VERSION
    assert original.document.final_state is not None
    assert original.document.final_state["zones"]["equipment:1"] == [int(mount.id)]
    assert original.document.final_state["zones"]["hand:1"] == []
    assert original.document.outcome is not None
    assert original.document.outcome["results"][0]["status"] == "equipped"
    assert original.document.scenario["actions"][1]["action"] == "use_equip"
    restored = document_from_json(document_to_json(original.document))
    replayed = replay_prototype(restored)
    assert replayed.results == original.results
    assert replayed.table.state.snapshot() == original.document.final_state
    assert _equipment(replayed.table, P1) == (int(mount.id),)


def test_unsupported_non_mount_equipment_on_table_still_fails_closed() -> None:
    deck = build_target_deck()
    weapon, slash = _one(deck, "青龙偃月刀"), _one(deck, SLASH)
    table = _table(players=4)
    _give(table, P1, slash)
    table.enter_play(1, P1)
    table.state.move_cards((weapon.id,), ZoneRef(ZoneKind.EQUIPMENT, P3))
    _assert_rejected_without_change(
        table,
        table.use_slash(P1, slash.id, P2),
        "equipment effects are outside this prototype slice; only passive candidate mounts",
    )
