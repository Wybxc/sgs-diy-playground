"""Tests for the shared CardUse settlement executor in the domain layer."""

from __future__ import annotations

import pytest

from sgs.contracts.ids import CardEffectId, CardId, CardUseId, PlayerId, ResolutionId
from sgs.contracts.trace import EventRecord, ResolutionRecord
from sgs.rules.domain import (
    CardEffectStatus,
    CardOperation,
    LogicalCard,
    RuleContext,
    RuleViolation,
    open_committed_use,
    open_virtual_use,
    settle_card_use,
)
from sgs.rules.standard_military.basic import PEACH, SLASH, BasicCardRules
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2 = PlayerId(1), PlayerId(2)


def test_settle_card_use_opens_frame_and_identity_before_commit_events() -> None:
    runtime, _basic, recorder, ids = _runtime({1: (SLASH,), 2: ()})
    rules = BasicCardRules(runtime)
    state = runtime.state
    enter_play(runtime, 1, 1)
    slash = ids[1][0]

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    ordered = recorder.ordered()
    open_index = next(
        index
        for index, record in enumerate(ordered)
        if isinstance(record, ResolutionRecord)
        and record.action == "opened"
        and record.frame_kind == "card_use"
    )
    close_index = next(
        index
        for index, record in enumerate(ordered)
        if isinstance(record, ResolutionRecord)
        and record.action == "closed"
        and record.frame_kind == "card_use"
    )
    open_seq = ordered[open_index].seq
    moved_index = next(
        index
        for index, record in enumerate(ordered)
        if isinstance(record, EventRecord)
        and record.timing == "cards_moved"
        and record.seq > open_seq
    )
    committed_index = next(
        index
        for index, record in enumerate(ordered)
        if isinstance(record, EventRecord)
        and record.timing == "card_committed"
        and record.seq > open_seq
    )
    assert open_index < moved_index < committed_index < close_index
    use_open = ordered[open_index]
    assert isinstance(use_open, ResolutionRecord)
    assert use_open.resolution_id == ResolutionId(1)
    assert outcome.use.resolution == ResolutionId(1)
    assert state.cards[slash].name == SLASH


def test_settle_card_use_rejects_before_opening_frame_or_ledger_identity() -> None:
    runtime, _basic, recorder, _ids = _runtime({1: (SLASH,), 2: ()})
    context = RuleContext.wrap(runtime)
    before_records = len(recorder.records)
    before_state = runtime.state.snapshot()
    wrong_card = CardId(999999)

    async def attempt() -> None:
        async with settle_card_use(
            context,
            player=P1,
            name=SLASH,
            materials=(wrong_card,),
            reason="test/invalid-commit",
        ):
            raise AssertionError("rejected commit must not enter the settlement body")

    with pytest.raises(RuleViolation):
        drive(runtime, attempt())

    assert len(recorder.records) == before_records
    assert runtime.state.snapshot() == before_state
    with pytest.raises(ValueError, match="unknown card use"):
        context.card_uses.use(CardUseId(1))


def test_effect_context_closes_as_settled_or_aborted_without_pending_leak() -> None:
    runtime, _basic, _recorder, ids = _runtime({1: (PEACH, PEACH), 2: ()})
    context = RuleContext.wrap(runtime)
    runtime.state.players[P1].health = 3
    peach, second_peach = ids[1]
    observed: list[CardEffectId] = []

    async def normal() -> None:
        async with settle_card_use(
            context,
            player=P1,
            name=PEACH,
            materials=(peach,),
            targets=(P1,),
            reason="test/normal",
        ) as settlement:
            with settlement.effect(target=P1) as effect:
                observed.append(effect.id)
                assert context.card_uses.is_pending(effect)
            assert not context.card_uses.is_pending(effect)
            assert context.card_uses.effect_status(effect) is CardEffectStatus.SETTLED

    drive(runtime, normal())
    assert observed == [CardEffectId(1)]
    assert context.resolutions.stack == ()
    assert context.resolutions.outcome(ResolutionId(2)) == "settled"

    async def failing() -> None:
        async with settle_card_use(
            context,
            player=P1,
            name=PEACH,
            materials=(second_peach,),
            targets=(P1,),
            reason="test/failing",
        ) as settlement:
            with settlement.effect(target=P1) as effect:
                observed.append(effect.id)
                raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        drive(runtime, failing())
    assert observed == [CardEffectId(1), CardEffectId(2)]
    effect_id = observed[-1]
    aborted = context.card_uses.effect(effect_id)
    assert not context.card_uses.is_pending(aborted)
    assert context.card_uses.effect_status(aborted) is CardEffectStatus.ABORTED
    assert context.resolutions.stack == ()
    assert context.resolutions.outcome(ResolutionId(4)) == "aborted"


def test_effect_context_marks_terminal_interruption_and_stays_unmatchable() -> None:
    runtime, _basic, _recorder, ids = _runtime({1: (PEACH,), 2: ()})
    context = RuleContext.wrap(runtime)
    runtime.state.players[P1].health = 3
    peach = ids[1][0]

    async def terminating() -> str:
        async with settle_card_use(
            context,
            player=P1,
            name=PEACH,
            materials=(peach,),
            targets=(P1,),
            reason="test/terminal-effect",
        ) as settlement:
            with settlement.effect(target=P1) as effect:
                await runtime.terminate_effect("terminal-test")
                raise AssertionError(f"terminal must not resume past {effect!r}")
        raise AssertionError("terminal must not resume settlement")

    assert drive(runtime, terminating()) == "terminal-test"
    effect = context.card_uses.effect(CardEffectId(1))
    assert not context.card_uses.is_pending(effect)
    assert context.card_uses.effect_status(effect) is CardEffectStatus.TERMINATED
    assert context.resolutions.stack == ()
    assert context.resolutions.outcome(ResolutionId(2)) == "terminated"
    assert context.resolutions.outcome(ResolutionId(1)) == "terminated"
    with pytest.raises(ValueError, match="not pending"):
        context.card_uses.open_effect(
            context.card_uses.use(CardUseId(1)),
            target_effect=effect.id,
        )


def test_open_committed_use_wraps_existing_commit_and_manages_effects() -> None:
    runtime, _basic, _recorder, ids = _runtime({1: (PEACH,), 2: ()})
    context = RuleContext.wrap(runtime)
    runtime.state.players[P1].health = 3
    peach = ids[1][0]
    committed = drive(
        runtime,
        context.commit_card(P1, PEACH, (peach,), reason="test/external-commit"),
    )

    with open_committed_use(context, committed, P1, targets=(P1,)) as settlement:
        assert settlement.committed == committed
        assert settlement.use.logical == committed.logical
        assert settlement.use.targets == (P1,)
        assert settlement.use.resolution == ResolutionId(1)
        with settlement.effect(target=P1) as effect:
            assert context.card_uses.is_pending(effect)
        assert not context.card_uses.is_pending(effect)
        assert settlement.effects == [effect]
    assert context.resolutions.stack == ()
    assert context.card_uses.use(CardUseId(1)) == settlement.use
    assert context.resolutions.outcome(ResolutionId(1)) == "settled"


def test_open_virtual_use_requires_generated_material_less_logical_card() -> None:
    runtime, _basic, _recorder, _ids = _runtime({1: ("闪",), 2: ()})
    context = RuleContext.wrap(runtime)
    logical = LogicalCard("闪", CardOperation.PLAY, (), generated_by="八卦阵")

    with open_virtual_use(context, logical, P1) as use:
        assert use.logical == logical
        assert use.targets == ()
        assert use.resolution == ResolutionId(1)
    assert context.resolutions.stack == ()

    physical = LogicalCard("闪", CardOperation.PLAY, (CardId(1),))
    with (
        pytest.raises(ValueError, match="virtual generated use"),
        open_virtual_use(context, physical, P1),
    ):
        raise AssertionError("invalid virtual use must not open a frame")
