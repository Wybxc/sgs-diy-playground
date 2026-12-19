"""Session-bound one-shot authorization for precommitted production card uses."""

from __future__ import annotations

from dataclasses import replace

import pytest

from sgs.contracts.ids import EventId, PlayerId
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import (
    CardOperation,
    LogicalCard,
    RuleViolation,
    open_committed_use,
    open_virtual_use,
)
from sgs.rules.domain.cardplay import CommittedCard
from sgs.rules.standard_military.basic import SLASH, BasicRuleViolation
from sgs.rules.standard_military.usage import (
    UseCardRequest,
    UsePermission,
    UseWaiver,
    use_card,
)
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2 = PlayerId(1), PlayerId(2)


def _slash_runtime():
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: ()})
    enter_play(runtime, 1, 1)
    return runtime, rules, recorder, ids[1][0]


def test_precommitted_production_use_consumes_session_authorization_once() -> None:
    runtime, rules, recorder, slash = _slash_runtime()
    state = runtime.state
    ledger = rules.context.card_uses
    committed = drive(
        runtime,
        rules.context.commit_card(P1, SLASH, (slash,), reason="test/precommit-slash"),
    )
    assert not committed.commit_hook_applied
    assert not ledger.has_commit_use(committed.event_id)
    assert "_authorization_token" not in repr(committed)
    reconstructed = CommittedCard(committed.logical, committed.moves, committed.event_id)
    assert reconstructed == committed
    request = UseCardRequest.for_committed(
        committed,
        user=P1,
        targets=(P2,),
        reason="test/use-precommitted-slash",
        permission=UsePermission(frozenset((UseWaiver.USE_LIMIT, UseWaiver.WINE))),
    )

    execution = drive(runtime, use_card(rules, request))

    assert execution.committed == committed
    assert state.players[P2].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (slash,)
    assert ledger.has_commit_use(committed.event_id)
    assert ledger.use_for_commit(committed.event_id) == execution.use
    before = state.snapshot()
    record_count = len(recorder.records)

    with pytest.raises(BasicRuleViolation, match="already has a CardUse"):
        drive(runtime, use_card(rules, request))

    assert state.snapshot() == before
    assert len(recorder.records) == record_count


def test_copying_an_authorized_record_does_not_create_a_second_use() -> None:
    runtime, rules, _recorder, slash = _slash_runtime()
    state = runtime.state
    committed = drive(
        runtime,
        rules.context.commit_card(P1, SLASH, (slash,), reason="test/copy-commit"),
    )
    first_copy = replace(committed)
    second_copy = replace(committed)
    permission = UsePermission(frozenset((UseWaiver.USE_LIMIT, UseWaiver.WINE)))
    first_request = UseCardRequest.for_committed(
        first_copy,
        user=P1,
        targets=(P2,),
        reason="test/use-copied-commit",
        permission=permission,
    )
    second_request = UseCardRequest.for_committed(
        second_copy,
        user=P1,
        targets=(P2,),
        reason="test/reuse-copied-commit",
        permission=permission,
    )

    drive(runtime, use_card(rules, first_request))
    before = state.snapshot()

    with pytest.raises(BasicRuleViolation, match="already has a CardUse"):
        drive(runtime, use_card(rules, second_request))

    assert state.snapshot() == before
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (slash,)


def test_foreign_game_commit_instance_is_rejected_even_for_equal_records() -> None:
    runtime_a, rules_a, _recorder_a, slash_a = _slash_runtime()
    runtime_b, rules_b, _recorder_b, slash_b = _slash_runtime()
    committed_a = drive(
        runtime_a,
        rules_a.context.commit_card(P1, SLASH, (slash_a,), reason="test/foreign-a"),
    )
    committed_b = drive(
        runtime_b,
        rules_b.context.commit_card(P1, SLASH, (slash_b,), reason="test/foreign-b"),
    )
    assert committed_a.event_id == committed_b.event_id
    assert committed_a.logical == committed_b.logical
    assert committed_a.moves == committed_b.moves
    foreign_request = UseCardRequest.for_committed(
        committed_a,
        user=P1,
        targets=(P2,),
        reason="test/foreign-use-in-b",
        permission=UsePermission(frozenset((UseWaiver.USE_LIMIT, UseWaiver.WINE))),
    )
    before = runtime_b.state.snapshot()

    with pytest.raises(RuleViolation, match="does not carry this game session"):
        drive(runtime_b, use_card(rules_b, foreign_request))

    assert runtime_b.state.snapshot() == before
    assert not rules_b.context.card_uses.has_commit_use(committed_b.event_id)
    local_request = UseCardRequest.for_committed(
        committed_b,
        user=P1,
        targets=(P2,),
        reason="test/local-use-in-b",
        permission=UsePermission(frozenset((UseWaiver.USE_LIMIT, UseWaiver.WINE))),
    )
    execution = drive(runtime_b, use_card(rules_b, local_request))
    assert execution.committed == committed_b
    assert runtime_b.state.players[P2].health == 3


def test_wrong_operator_and_tampered_commit_records_are_rejected() -> None:
    runtime, rules, recorder, slash = _slash_runtime()
    state = runtime.state
    committed = drive(
        runtime,
        rules.context.commit_card(P1, SLASH, (slash,), reason="test/operator"),
    )
    before = state.snapshot()
    record_count = len(recorder.records)

    with pytest.raises(ValueError, match="user must own every committed material"):
        UseCardRequest.for_committed(
            committed,
            user=P2,
            targets=(P2,),
            reason="test/wrong-operator-request",
        )

    async def use_as_other_player() -> None:
        with open_committed_use(rules.context, committed, P2):
            pass

    with pytest.raises(RuleViolation, match="belongs to player 1, not 2"):
        drive(runtime, use_as_other_player())

    forged_moves = tuple(
        replace(move, from_zone=ZoneRef(ZoneKind.HAND, P2)) for move in committed.moves
    )
    forged = replace(committed, moves=forged_moves)
    forged_request = UseCardRequest.for_committed(
        forged,
        user=P2,
        targets=(P1,),
        reason="test/forged-owner",
    )
    with pytest.raises(RuleViolation, match="does not match its authorized commit instance"):
        drive(runtime, use_card(rules, forged_request))

    forged_logical = replace(
        committed,
        logical=replace(committed.logical, operation=CardOperation.PLAY),
    )
    forged_logical_request = UseCardRequest.for_committed(
        forged_logical,
        user=P1,
        targets=(P2,),
        reason="test/forged-logical",
    )
    with pytest.raises(RuleViolation, match="does not match its authorized commit instance"):
        drive(runtime, use_card(rules, forged_logical_request))

    stale_event = replace(committed, event_id=EventId(999))
    stale_request = UseCardRequest.for_committed(
        stale_event,
        user=P1,
        targets=(P2,),
        reason="test/stale-event",
    )
    with pytest.raises(RuleViolation, match="does not match its authorized commit instance"):
        drive(runtime, use_card(rules, stale_request))

    reconstructed = CommittedCard(committed.logical, committed.moves, committed.event_id)
    reconstructed_request = UseCardRequest.for_committed(
        reconstructed,
        user=P1,
        targets=(P2,),
        reason="test/reconstructed-record",
    )
    with pytest.raises(RuleViolation, match="does not carry this game session"):
        drive(runtime, use_card(rules, reconstructed_request))

    assert state.snapshot() == before
    assert len(recorder.records) == record_count


def test_precommitted_commit_hook_is_rejected_without_consuming_permission() -> None:
    runtime, rules, recorder, slash = _slash_runtime()
    state = runtime.state
    hook_calls: list[str] = []
    committed = drive(
        runtime,
        rules.context.commit_card(
            P1,
            SLASH,
            (slash,),
            reason="test/hooked-precommit",
            on_commit=lambda: hook_calls.append("charged"),
        ),
    )
    assert hook_calls == ["charged"]
    assert committed.commit_hook_applied
    before = state.snapshot()
    record_count = len(recorder.records)
    request = UseCardRequest.for_committed(
        committed,
        user=P1,
        targets=(P2,),
        reason="test/hooked-precommit-use",
        permission=UsePermission(frozenset((UseWaiver.USE_LIMIT, UseWaiver.WINE))),
    )

    with pytest.raises(BasicRuleViolation, match="already applied a rule commit hook"):
        drive(runtime, use_card(rules, request))

    assert state.snapshot() == before
    assert len(recorder.records) == record_count
    assert not rules.context.card_uses.has_commit_use(committed.event_id)


def test_generated_virtual_use_records_traceable_session_authorization() -> None:
    runtime, rules, _recorder, _ids = _runtime({1: ("闪",), 2: ()})
    logical = LogicalCard("闪", CardOperation.PLAY, (), generated_by="八卦阵")

    async def open_virtual():
        with open_virtual_use(rules.context, logical, P1) as use:
            authorization = rules.context.card_uses.generated_use_authorization(use.id)
            return use, authorization

    use, authorization = drive(runtime, open_virtual())

    assert use.logical == logical and use.user == P1
    assert authorization.use_id == use.id
    assert authorization.user == P1
    assert authorization.generated_by == "八卦阵"
    assert authorization.logical == logical
    assert rules.context.resolutions.stack == ()
