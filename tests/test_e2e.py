from __future__ import annotations

import copy
from dataclasses import replace
from typing import Any

import pytest

from sgs.contracts.choice import Selection
from sgs.contracts.ids import PlayerId
from sgs.contracts.trace import (
    ChanceRecord,
    DecisionRecord,
    EventRecord,
    InvocationRecord,
    StateRecord,
    TraceDocument,
    apply_changes,
)
from sgs.rules.fixture.constants import GANGLIE, ZHIHENG
from sgs.simulation import FixtureConfig, replay_fixture, run_fixture_game
from sgs.strategy.policies import DemoPolicy
from sgs.trace.replay import ReplayMismatch
from sgs.trace.serde import (
    document_from_json,
    document_to_json,
    with_replaced_chance,
    with_replaced_selection,
)


def policies() -> dict[PlayerId, DemoPolicy]:
    return {PlayerId(1): DemoPolicy(1), PlayerId(2): DemoPolicy(2)}


def run_demo(generals: tuple[str, str] = ("关羽", "张飞"), seed: int = 7) -> TraceDocument:
    return run_fixture_game(
        FixtureConfig(seed=seed, generals=generals, game_id=f"demo-{generals[0]}-{generals[1]}"),
        policies(),
    ).document


def events(document: TraceDocument, timing: str) -> list[EventRecord]:
    return [
        record
        for record in document.records
        if isinstance(record, EventRecord) and record.timing == timing
    ]


def test_real_general_game_runs_to_completion_with_rich_trace() -> None:
    document = run_demo(("孙权", "夏侯惇"), 7)
    assert document.outcome is not None and document.outcome["reason"] == "last_alive"
    winner = PlayerId(int(document.outcome["winner"]))
    assert document.final_state is not None
    alive = [int(pid) for pid, state in document.final_state["players"].items() if state["alive"]]
    assert alive == [int(winner)]
    assert document.policies == {"1": "fixture-demo@1", "2": "fixture-demo@1"}
    assert document.rules_version.startswith("sgs.fixture.standard-skills==")
    assert "#" in document.rules_version

    sequences = [record.seq for record in document.records]
    assert sequences == list(range(1, len(document.records) + 1))
    assert len(document.initial_state["zones"]["deck:"]) == 57
    assert any(record.kind == "state" for record in document.records)
    assert events(document, "turn.started") and events(document, "death")
    assert events(document, "damage.before") and events(document, "dying.enter")
    assert events(document, "judgment")
    chanced = next(record for record in document.records if isinstance(record, ChanceRecord))
    assert chanced.stream == "shuffle:deck"
    assert chanced.lower <= chanced.result <= chanced.upper

    all_event_ids: set[int] = set()
    for record in document.records:
        if isinstance(record, EventRecord):
            if record.parent is not None:
                assert record.parent in all_event_ids
            all_event_ids.add(record.id)
        elif isinstance(record, DecisionRecord) and record.event_id is not None:
            assert record.event_id in all_event_ids


def test_trace_replays_event_for_event_after_json_roundtrip() -> None:
    original = run_demo(("孙权", "夏侯惇"), 7)
    restored = document_from_json(document_to_json(original))
    assert restored == original
    replayed = replay_fixture(restored)
    assert replayed.document == original
    assert replayed.runtime.state.snapshot() == original.final_state
    assert replayed.rules.version == original.rules_version


def test_state_diffs_recorded_in_trace_reconstruct_final_state() -> None:
    document = run_demo(("关羽", "孙权"), 3)
    rebuilt: dict[str, Any] = copy.deepcopy(document.initial_state)
    for record in document.records:
        if isinstance(record, StateRecord):
            apply_changes(rebuilt, record.operations)
    assert rebuilt == document.final_state


def test_same_seed_and_fixture_policies_reproduce_identical_game() -> None:
    first = run_demo(("孙权", "夏侯惇"), 11)
    second = run_demo(("孙权", "夏侯惇"), 11)
    assert first == second
    different = run_demo(("孙权", "夏侯惇"), 12)
    assert different.records != first.records


def test_one_trace_supports_several_analyses_without_resimulating() -> None:
    document = run_demo(("孙权", "夏侯惇"), 7)
    assert document.outcome is not None and int(document.outcome["winner"]) in (1, 2)
    activations = [
        record
        for record in document.records
        if isinstance(record, InvocationRecord)
        and record.skill == ZHIHENG
        and record.status == "committed"
    ]
    judgments = events(document, "judgment")
    ganglie_decisions = [
        record
        for record in document.records
        if isinstance(record, DecisionRecord) and record.source_skill == GANGLIE
    ]
    refused = [
        record
        for record in ganglie_decisions
        if record.context == "standard.ganglie/activate"
        and record.selected is not None
        and record.selected.handle == record.view.options[-1].handle
    ]
    cards_moved = sum(len(event.payload["moves"]) for event in events(document, "cards_moved"))
    assert activations and judgments and ganglie_decisions
    assert len(refused) == 0
    assert cards_moved > 100
    assert all(record.accepted for record in document.records if isinstance(record, DecisionRecord))


def test_two_demo_pairings_together_exercise_all_four_real_skills() -> None:
    guan_yu = run_demo(("关羽", "孙权"), 3)
    virtual_used = [
        event
        for event in events(guan_yu, "card_used")
        if event.payload.get("virtual") is True and event.source_skill is not None
    ]
    assert virtual_used and str(virtual_used[0].source_skill) == "standard.wusheng"

    sun_quan = run_demo(("孙权", "夏侯惇"), 7)
    assert any(
        isinstance(record, InvocationRecord)
        and record.skill == ZHIHENG
        and record.status == "committed"
        for record in sun_quan.records
    )
    assert events(sun_quan, "judgment")


def test_champion_uses_paoxiao_repeatedly_in_one_turn() -> None:
    # 张飞 vs 关羽: two 杀 must be recorded in one play phase without any count reset.
    document = run_demo(("张飞", "关羽"), 7)
    used = events(document, "card_used")
    by_turn: dict[int, list[int]] = {}
    for event in used:
        if event.payload.get("name") == "杀" and event.actor == PlayerId(1):
            turn = next(
                int(item.payload["turn_id"])
                for item in reversed(events(document, "turn.started"))
                if item.actor == PlayerId(1) and item.id <= event.id
            )
            by_turn.setdefault(turn, []).append(int(event.id))
    assert any(len(entries) >= 2 for entries in by_turn.values())


def test_valid_but_tampered_decision_is_detected_on_replay() -> None:
    original = run_demo(("孙权", "夏侯惇"), 7)
    activation = next(
        record
        for record in original.records
        if isinstance(record, DecisionRecord) and record.context == "standard.ganglie/activate"
    )
    assert activation.selected is not None and activation.selected.kind == "option"
    tampered = with_replaced_selection(original, activation, Selection("none"))
    with pytest.raises(ReplayMismatch):
        replay_fixture(tampered)


def test_forged_handle_in_log_is_detected_as_replay_failure() -> None:
    original = run_demo(("关羽", "张飞"), 7)
    decision = next(
        record
        for record in original.records
        if isinstance(record, DecisionRecord) and len(record.view.options) > 1
    )
    tampered = with_replaced_selection(original, decision, Selection("option", handle="d999:r:0"))
    with pytest.raises(ReplayMismatch, match="not legal on replay"):
        replay_fixture(tampered)


def test_tampered_random_result_is_detected_even_within_recorded_bounds() -> None:
    original = run_demo(("关羽", "张飞"), 7)
    chance = next(record for record in original.records if isinstance(record, ChanceRecord))
    replacement = chance.result + 1 if chance.result < chance.upper else chance.lower
    assert replacement != chance.result
    tampered = with_replaced_chance(original, chance, replacement)
    with pytest.raises(ReplayMismatch):
        replay_fixture(tampered)


def test_tampered_final_snapshot_or_outcome_is_rejected_even_if_records_match() -> None:
    original = run_demo(("关羽", "张飞"), 7)
    assert original.final_state is not None and original.outcome is not None
    changed_state = copy.deepcopy(original.final_state)
    changed_state["turn"] = int(changed_state["turn"]) + 100
    with pytest.raises(ReplayMismatch, match="final state"):
        replay_fixture(replace(original, final_state=changed_state))
    with pytest.raises(ReplayMismatch, match="outcome"):
        replay_fixture(replace(original, outcome={"winner": 99, "reason": "tampered"}))


def test_unsupported_rules_version_is_rejected_before_playback() -> None:
    original = run_demo()
    with pytest.raises(ReplayMismatch, match="rules version"):
        replay_fixture(replace(original, rules_version="different"))
