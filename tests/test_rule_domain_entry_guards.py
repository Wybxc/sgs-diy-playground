"""Direct domain entry guards for dead actors and terminal-closed settlement."""

from __future__ import annotations

from typing import Any

import pytest

from sgs.contracts.ids import PlayerId
from sgs.rules.domain import (
    CardOperation,
    CardRequest,
    ResponseOffer,
    ResponseOutcome,
    ResponseStatus,
    RuleContext,
    RuleViolation,
    request_response,
)
from sgs.rules.domain.cardrequest import request_card
from sgs.rules.domain.dying import die
from sgs.rules.domain.judgment import perform_judgment, perform_judgment_result
from sgs.rules.domain.recovery import recover_health, validate_recovery
from sgs.rules.identity import Victory, VictoryReason, WinningSide
from sgs.rules.standard_military.identity import identity_victory
from tests.helpers import drive, enter_play
from tests.test_standard_military_identity_rules import (
    P1,
    P2,
    P4,
    REBELS,
    _identity_runtime,
)

EVADE = "闪"


def _card_request(player: PlayerId = P4) -> CardRequest:
    return CardRequest(
        player=player,
        names=frozenset((EVADE,)),
        operation=CardOperation.PLAY,
        prompt="是否打出一张【闪】？",
        options_prompt="请选择要打出的【闪】",
        label_prefix="打出",
        reason="test.domain-entry-guard",
    )


def _terminal_identity_runtime() -> tuple[Any, Any, Any, dict[int, list[Any]]]:
    runtime, rules, recorder, ids = _identity_runtime({2: (EVADE,), 4: (EVADE,)})
    runtime.change_health(P1, -4, reason="test setup")
    enter_play(runtime, P1, 1)
    drive(runtime, rules.context.resolve_damage(P1, P1, 4))
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    return runtime, rules, recorder, ids


def test_direct_judgment_rejects_dead_and_unknown_players_without_mutation() -> None:
    runtime, rules, recorder, _ids = _identity_runtime({})
    state = runtime.state
    runtime.set_alive(P4, False, reason="test setup")
    before = state.snapshot()
    records_before = len(recorder.records)

    for call in (
        lambda: perform_judgment_result(rules.context, P4, reason="test dead judgment"),
        lambda: perform_judgment(rules.context, P4, reason="test dead judgment"),
        lambda: perform_judgment_result(
            rules.context, PlayerId(99), reason="test unknown judgment"
        ),
    ):
        with pytest.raises(RuleViolation, match="unavailable player"):
            drive(runtime, call())

    assert state.snapshot() == before
    assert len(recorder.records) == records_before


def test_direct_recovery_rejects_post_terminal_call_without_mutation() -> None:
    runtime, rules, recorder, _ids = _terminal_identity_runtime()
    state = runtime.state
    before = state.snapshot()
    records_before = len(recorder.records)

    with pytest.raises(RuleViolation, match="closed"):
        validate_recovery(rules.context, P2, 1)
    with pytest.raises(RuleViolation, match="closed"):
        drive(
            runtime,
            recover_health(
                rules.context,
                P2,
                1,
                reason="test post-terminal recovery",
            ),
        )

    assert state.snapshot() == before
    assert len(recorder.records) == records_before


def test_direct_death_cleanup_rejects_post_terminal_call_without_mutation() -> None:
    runtime, rules, recorder, _ids = _terminal_identity_runtime()
    state = runtime.state
    before = state.snapshot()
    records_before = len(recorder.records)

    with pytest.raises(RuleViolation, match="closed"):
        drive(runtime, die(rules.context, P4, None))

    assert state.snapshot() == before
    assert len(recorder.records) == records_before


def test_request_card_rejects_dead_and_post_terminal_requester_without_decision() -> None:
    runtime, rules, recorder, _ids = _identity_runtime({4: (EVADE,)})
    state = runtime.state
    runtime.set_alive(P4, False, reason="test setup")
    before = state.snapshot()
    records_before = len(recorder.records)

    with pytest.raises(RuleViolation, match="unavailable player"):
        drive(runtime, request_card(rules.context, _card_request(P4)))
    assert state.snapshot() == before
    assert len(recorder.records) == records_before

    terminal_runtime, terminal_rules, terminal_recorder, _terminal_ids = (
        _terminal_identity_runtime()
    )
    terminal_state = terminal_runtime.state
    terminal_before = terminal_state.snapshot()
    terminal_records_before = len(terminal_recorder.records)
    with pytest.raises(RuleViolation, match="closed"):
        drive(terminal_runtime, request_card(terminal_rules.context, _card_request(P4)))
    assert terminal_state.snapshot() == terminal_before
    assert len(terminal_recorder.records) == terminal_records_before


class _CountingOffer:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def available(self, ctx: RuleContext, request: CardRequest) -> bool:
        del ctx, request
        self.calls.append("available")
        return True

    async def offer(self, ctx: RuleContext, request: CardRequest) -> ResponseOutcome:
        del ctx, request
        self.calls.append("offer")
        return ResponseOutcome(ResponseStatus.GENERATED)


@pytest.mark.parametrize("requester_case", ["dead", "unknown", "terminal"])
def test_request_response_never_offers_to_unavailable_requester(requester_case: str) -> None:
    runtime, rules, _recorder, _ids = _identity_runtime({2: (EVADE,), 4: (EVADE,)})
    if requester_case == "terminal":
        runtime.change_health(P1, -4, reason="test setup")
        enter_play(runtime, P1, 1)
        drive(runtime, rules.context.resolve_damage(P1, P1, 4))
        requester = P4
    else:
        requester = P4 if requester_case == "dead" else PlayerId(99)
        if requester_case == "dead":
            runtime.set_alive(P4, False, reason="test setup")
    offer: ResponseOffer = _CountingOffer()
    raw = offer

    if requester_case == "terminal":
        with pytest.raises(RuleViolation, match="closed"):
            drive(
                runtime,
                request_response(rules.context, _card_request(requester), (raw,)),
            )
    else:
        result = drive(
            runtime,
            request_response(rules.context, _card_request(requester), (raw,)),
        )
        assert result.status is ResponseStatus.UNAVAILABLE
    assert isinstance(raw, _CountingOffer) and raw.calls == []
