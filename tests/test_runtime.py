from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import pytest

from sgs.contracts.choice import ChoiceOption, ChoiceView, Options, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionContext, DecisionRequest, Observation
from sgs.contracts.trace import (
    ChanceRecord,
    DecisionRecord,
    EventRecord,
    InsertValue,
    StateRecord,
    TraceRecord,
)
from sgs.effects import UnhandledEffectError
from sgs.engine.effects import Choose
from sgs.engine.errors import DecisionRejectedError, DeckExhaustedError
from sgs.engine.events import GameEvent, TriggerInvocation
from sgs.engine.randomness import PortableStream, SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import Card, GameState, Suit, ZoneKind, ZoneRef
from sgs.rules.fixture.cards import card_from_spec, fixture_deck
from sgs.rules.fixture.constants import INSIGHT, MEND, STRIKE
from sgs.rules.fixture.rules import build_observation, make_rulebook, make_scheduler, make_state
from sgs.rules.sdk.registry import RuleDefinitionError
from sgs.strategy.policies import DemoPolicy
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.strategy.sdk.policy import run_policy
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, build_runtime, drive

P1 = PlayerId(1)
P2 = PlayerId(2)
DECK = ZoneRef(ZoneKind.DECK)
DISCARD = ZoneRef(ZoneKind.DISCARD)
HAND1 = ZoneRef(ZoneKind.HAND, P1)


def real_card(card_id: int, name: str, suit: Suit = "spade", rank: int = 7) -> Card:
    return card_from_spec(card_id, name, suit, rank)


def manual_runtime(
    cards: tuple[Card, ...], triggers: Any, recorder: MemoryRecorder | Any
) -> GameRuntime:
    state = make_state(cards)
    rules = make_rulebook()
    return GameRuntime(
        game_id="manual-test",
        rules_version=rules.version,
        seed=1,
        state=state,
        scheduler=make_scheduler(state),
        triggers=triggers,
        decision_oracle=PolicyDecisionOracle({P1: DemoPolicy(1), P2: DemoPolicy(2)}),
        chance_oracle=SeededChanceOracle(1),
        recorder=recorder,
        observer=build_observation,
    )


def test_batch_move_records_one_event_and_an_ordered_state_diff() -> None:
    cards = (
        real_card(1, STRIKE, "spade", 7),
        real_card(2, MEND, "heart", 3),
        real_card(3, MEND, "heart", 4),
    )
    runtime, _rules, recorder = build_runtime(cards=cards)
    drive(
        runtime,
        runtime.move_cards(
            (CardId(1), CardId(2)), HAND1, reason="test move", actor=P1, placement="append"
        ),
    )
    ordered = recorder.ordered()
    assert [type(record) for record in ordered] == [StateRecord, EventRecord]
    state_record, event_record = ordered
    assert isinstance(state_record, StateRecord)
    assert state_record.reason == "test move"
    assert any(
        isinstance(change, InsertValue)
        and change.path == ("zones", "hand:1", 0)
        and change.value == 1
        for change in state_record.operations
    )
    assert isinstance(event_record, EventRecord)
    assert event_record.timing == "cards_moved"
    assert event_record.actor == P1 and event_record.targets == (P1,)
    assert event_record.payload["reason"] == "test move"
    assert [move["card"] for move in event_record.payload["moves"]] == [1, 2]
    assert runtime.state.invariant_violations() == []


def test_insufficient_draw_is_an_explicit_failure_without_partial_moves() -> None:
    runtime, _rules, recorder = build_runtime(
        cards=(real_card(1, STRIKE), real_card(2, MEND, "heart", 3))
    )
    before = runtime.state.snapshot()
    with pytest.raises(DeckExhaustedError):
        drive(runtime, runtime.draw_cards(P1, 3, reason="too many"))
    assert runtime.state.snapshot() == before
    assert recorder.records == []


def test_shuffle_is_reproducible_from_seed_and_uses_recorded_chance() -> None:
    cards = fixture_deck()
    outcomes: list[tuple[list[int], list[ChanceRecord]]] = []
    for _ in range(2):
        runtime, _rules, recorder = build_runtime(cards=cards, seed=41)
        drive(runtime, runtime.shuffle_zone(DECK, reason="shuffle"))
        outcomes.append(
            (
                [int(card) for card in runtime.state.cards_in(DECK)],
                [record for record in recorder.records if isinstance(record, ChanceRecord)],
            )
        )
    assert outcomes[0][0] == outcomes[1][0]
    assert outcomes[0][1] == outcomes[1][1]
    assert len(outcomes[0][1]) == len(cards) - 1
    assert outcomes[0][1][0].stream == "shuffle:deck"
    other, _rules, _recorder = build_runtime(cards=cards, seed=42)
    drive(other, other.shuffle_zone(DECK, reason="shuffle"))
    assert [int(card) for card in other.state.cards_in(DECK)] != outcomes[0][0]


def test_portable_stream_and_seeded_oracle_do_not_depend_on_interpreter_random() -> None:
    stream = PortableStream(2026, "known")
    assert [stream.below(10) for _ in range(8)] == [2, 2, 8, 1, 7, 3, 0, 4]
    oracle = SeededChanceOracle(9)
    first = [oracle.answer("a", 3, 17, "first") for _ in range(5)]
    assert all(3 <= value <= 17 for value in first)
    assert first == [8, 15, 17, 7, 12]


def test_invalid_decision_is_rejected_recorded_and_changes_no_state() -> None:
    cards = (real_card(1, STRIKE), real_card(2, MEND, "heart", 3))
    forged = ScriptedPolicy(lambda observation, request, view: pick("d0:r:0"))
    runtime, _rules, recorder = build_runtime(
        cards=cards,
        hands={1: (1, 2)},
        policies={P1: forged, P2: DemoPolicy(2)},
    )
    before = runtime.state.snapshot()

    async def ask() -> Any:
        choice: Options[CardId] = Options(
            "选择一张手牌",
            (ChoiceOption("「杀」♠7", CardId(1)), ChoiceOption("「桃」♥3", CardId(2))),
        )
        return await runtime.choose(P1, choice, reason="test")

    with pytest.raises(DecisionRejectedError) as rejected:
        drive(runtime, ask())
    assert rejected.value.decision_id == 1
    assert "not an option" in rejected.value.reason
    assert runtime.state.snapshot() == before
    records = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert len(records) == 1
    record = records[0]
    assert record.accepted is False and record.selected == pick("d0:r:0")
    assert record.rejection_reason is not None
    assert [option.handle for option in record.view.options] == ["d1:r:0", "d1:r:1"]
    assert record.event_id is None


def test_observation_exposes_own_hand_but_only_counts_and_public_zones_elsewhere() -> None:
    cards = (
        real_card(1, MEND, "heart", 3),
        real_card(2, INSIGHT, "heart", 7),
        real_card(3, STRIKE, "club", 2),
        real_card(4, MEND, "heart", 4),
    )
    runtime, _rules, _recorder = build_runtime(cards=cards, hands={1: (1,), 2: (2,)})
    runtime.state.move_cards((CardId(3),), DISCARD)
    observation: Observation = build_observation(runtime, P1)
    mine = next(player for player in observation.players if player.id == P1)
    theirs = next(player for player in observation.players if player.id == P2)
    assert mine.hand is not None and [card.name for card in mine.hand] == ["桃"]
    assert theirs.hand is None and theirs.hand_count == 1
    assert [card.name for card in observation.discard] == ["杀"]
    assert [card.name for card in observation.processing] == []
    assert observation.deck_count == 1
    assert theirs.hand is None
    assert "无中生有" not in repr(observation)
    visible_ids = {
        card.id
        for player in observation.players
        for card in ((player.hand or ()) + player.equipment)
    } | {card.id for card in observation.discard + observation.processing}
    assert visible_ids == {CardId(1), CardId(3)}
    assert not hasattr(observation, "deck")


def test_recording_failure_propagates_and_is_not_reported_as_a_game_outcome() -> None:
    class RecorderBoom(RuntimeError):
        pass

    class FailingRecorder:
        def add(self, record: TraceRecord) -> None:
            del record
            raise RecorderBoom

    cards = (real_card(1, STRIKE), real_card(2, MEND, "heart", 3))
    runtime = manual_runtime(cards, make_rulebook(), FailingRecorder())
    with pytest.raises(RecorderBoom):
        drive(runtime, runtime.move_cards((CardId(1),), HAND1, reason="move"))


def test_unknown_granted_skill_is_an_error_not_an_empty_skill() -> None:
    cards = fixture_deck()[:4]
    rules = make_rulebook()
    runtime = manual_runtime(cards, rules, MemoryRecorder())
    from sgs.engine.state import SkillGrant

    runtime.state.players[P1].skills.append(SkillGrant(77, SkillId("standard.not_implemented")))
    with pytest.raises(RuleDefinitionError, match="not implemented"):
        drive(runtime, runtime.dispatch("probe", actor=P1, summary="probe"))


@dataclass
class NestedTriggers:
    table: dict[str, tuple[TriggerInvocation, ...]]

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        del event, state
        return self.table.get(timing, ())


def test_nested_dispatch_keeps_parent_links_and_exposes_mutable_cancellation() -> None:
    cards = (real_card(1, STRIKE),)

    async def outer_handler(
        runtime: GameRuntime, event: GameEvent, player: PlayerId, instance: int | None
    ) -> None:
        del player, instance
        assert not event.cancelled
        nested = await runtime.dispatch(
            "inner", actor=P2, targets=(P1,), summary="inner", payload={"value": 2}
        )
        assert nested.parent == event.id
        event.cancelled = nested.cancelled
        event.payload["observed_inner"] = nested.id == 2

    async def inner_handler(
        runtime: GameRuntime, event: GameEvent, player: PlayerId, instance: int | None
    ) -> None:
        del runtime, player, instance
        event.payload["value"] += 3
        event.cancelled = True

    triggers = NestedTriggers(
        {
            "outer": (
                TriggerInvocation(
                    SkillId("test.outer"),
                    P1,
                    None,
                    (0,),
                    outer_handler,
                    declaration_id="test.outer",
                ),
            ),
            "inner": (
                TriggerInvocation(
                    SkillId("test.inner"),
                    P2,
                    None,
                    (0,),
                    inner_handler,
                    declaration_id="test.inner",
                ),
            ),
        }
    )
    recorder = MemoryRecorder()
    runtime = manual_runtime(cards, triggers, recorder)

    async def program() -> GameEvent:
        return await runtime.dispatch(
            "outer", actor=P1, targets=(P1,), summary="outer", payload={"value": 1}
        )

    outer = drive(runtime, program())
    assert outer.cancelled and outer.payload == {"value": 1, "observed_inner": True}
    events = [record for record in recorder.ordered() if isinstance(record, EventRecord)]
    assert [
        (event.timing, int(event.id), None if event.parent is None else int(event.parent))
        for event in events
    ] == [("outer", 1, None), ("inner", 2, 1)]
    assert events[0].payload == {"value": 1, "observed_inner": True}
    assert events[1].payload == {"value": 5}
    assert runtime.current_event is None


def test_policy_handler_rejects_rule_effects_instead_of_answering_them() -> None:
    class ConfusedPolicy:
        policy_id = "confused"
        version = "1"

        async def decide(self, observation: Any, request: Any, choice: Any) -> Any:
            del observation, request, choice
            return await Choose(P1, Options("x", (ChoiceOption("a", 1),)), "not allowed")

    runtime, _rules, _recorder = build_runtime(cards=fixture_deck()[:2])
    observation = build_observation(runtime, P1)
    view = ChoiceView("options", "x", options=())
    request = DecisionRequest(DecisionContext(1, P1, "test", 0, ""), "options")
    with pytest.raises(UnhandledEffectError):
        run_policy(ConfusedPolicy(), observation, request, view)
