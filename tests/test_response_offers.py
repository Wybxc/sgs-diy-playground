"""Tests for ordered ResponseOffer attempts and generated virtual CardUse identity."""

from __future__ import annotations

from sgs.contracts.ids import PlayerId
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import (
    CardOperation,
    CardRequest,
    CardResponseOffer,
    ResponseOffer,
    ResponseOutcome,
    ResponseStatus,
    RuleContext,
    request_response,
)
from sgs.rules.identity import Victory, VictoryReason, WinningSide
from sgs.rules.standard_military.basic import EVADE, SLASH, BasicUseStatus
from sgs.rules.standard_military.identity import identity_victory
from tests.helpers import drive, enter_play
from tests.test_standard_military_armor_rules import _force_top, _table
from tests.test_standard_military_basic_rules import _runtime
from tests.test_standard_military_identity_rules import P1 as LORD
from tests.test_standard_military_identity_rules import REBELS, _identity_runtime

P1, P2 = PlayerId(1), PlayerId(2)


class _ScriptedOffer:
    def __init__(
        self,
        outcome: ResponseOutcome,
        *,
        is_available: bool = True,
        calls: list[str] | None = None,
        name: str = "scripted",
    ) -> None:
        self.outcome = outcome
        self.is_available = is_available
        self.calls = [] if calls is None else calls
        self.name = name

    def available(self, ctx: RuleContext, request: CardRequest) -> bool:
        del ctx, request
        return self.is_available

    async def offer(self, ctx: RuleContext, request: CardRequest) -> ResponseOutcome:
        del ctx, request
        self.calls.append(self.name)
        return self.outcome


def test_bagua_red_virtual_evade_has_card_use_identity_under_effect_frame() -> None:
    runtime, basic, _recorder, ids, responder, bagua = _table({1: (SLASH,), 2: ()})
    state = runtime.state
    (slash,) = ids[1]
    _force_top(state, red=True)
    responder.bagua_answers.append(True)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, basic.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.EVADED
    assert outcome.response is None and outcome.response_use is not None
    virtual = outcome.response_use
    assert virtual.logical.name == EVADE
    assert virtual.logical.operation is CardOperation.PLAY
    assert virtual.logical.materials == ()
    assert virtual.logical.generated_by == "八卦阵"
    assert virtual.logical.virtual and virtual.user == P2
    assert virtual.resolution is not None
    resolutions = basic.context.resolutions
    assert resolutions.stack == ()
    lineage = resolutions.lineage(virtual.resolution)
    assert [frame.kind for frame in lineage] == ["card_use", "card_effect", "card_use"]
    assert lineage[-1].parent == outcome.effects[0].resolution
    assert outcome.bagua is not None and outcome.bagua.armor_card == bagua
    assert outcome.bagua.produced_evade


def test_request_response_tries_offers_in_order_and_continues_after_attempt_failure() -> None:
    runtime, rules, _recorder, ids = _runtime({2: (EVADE,)}, seats=(1, 2))
    evade = ids[2][0]
    request = CardRequest(
        player=P2,
        names=frozenset((EVADE,)),
        operation=CardOperation.PLAY,
        prompt="是否打出一张【闪】？",
        options_prompt="请选择要打出的【闪】",
        label_prefix="打出",
        reason="test.response",
    )
    calls: list[str] = []
    first = _ScriptedOffer(
        ResponseOutcome(ResponseStatus.ATTEMPT_FAILED),
        calls=calls,
        name="attempt",
    )
    after = _ScriptedOffer(
        ResponseOutcome(ResponseStatus.GENERATED),
        calls=calls,
        name="after",
    )
    offers: tuple[ResponseOffer, ...] = (first, CardResponseOffer(), after)

    result = drive(runtime, request_response(rules.context, request, offers))

    assert result.status is ResponseStatus.COMMITTED
    assert result.committed is not None
    committed = result.committed
    assert committed.logical.name == EVADE
    assert committed.logical.materials == (evade,)
    assert calls == ["attempt"]
    assert runtime.state.cards_in(ZoneRef(ZoneKind.HAND, P2)) == ()
    assert runtime.state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (evade,)


def test_request_response_skips_unavailable_and_stops_on_decline_or_exhaustion() -> None:
    runtime, rules, _recorder, ids = _runtime({}, seats=(1, 2, 3))
    del ids
    request = CardRequest(
        player=P2,
        names=frozenset((EVADE,)),
        operation=CardOperation.PLAY,
        prompt="是否打出一张【闪】？",
        options_prompt="请选择要打出的【闪】",
        label_prefix="打出",
        reason="test.response",
    )
    calls: list[str] = []
    unavailable = _ScriptedOffer(
        ResponseOutcome(ResponseStatus.COMMITTED),
        is_available=False,
        calls=calls,
        name="unavailable",
    )
    decline = _ScriptedOffer(
        ResponseOutcome(ResponseStatus.DECLINED),
        calls=calls,
        name="decline",
    )
    after = _ScriptedOffer(
        ResponseOutcome(ResponseStatus.GENERATED),
        calls=calls,
        name="after",
    )
    offers: tuple[ResponseOffer, ...] = (unavailable, decline, after)
    result = drive(runtime, request_response(rules.context, request, offers))
    assert result.status is ResponseStatus.DECLINED
    assert calls == ["decline"]


class _TerminalizingOffer:
    def __init__(self, calls: list[str]) -> None:
        self.calls = calls

    def available(self, ctx: RuleContext, request: CardRequest) -> bool:
        del ctx, request
        return True

    async def offer(self, ctx: RuleContext, request: CardRequest) -> ResponseOutcome:
        del request
        self.calls.append("terminal")
        await ctx.resolve_damage(LORD, LORD, 4)
        return ResponseOutcome(ResponseStatus.ATTEMPT_FAILED)


def test_request_response_stops_after_offer_triggered_terminal_victory() -> None:
    runtime, rules, _recorder, _ids = _identity_runtime({})
    runtime.change_health(LORD, -4, reason="test setup")
    enter_play(runtime, 1, 1)
    request = CardRequest(
        player=P2,
        names=frozenset((EVADE,)),
        operation=CardOperation.PLAY,
        prompt="是否打出一张【闪】？",
        options_prompt="请选择要打出的【闪】",
        label_prefix="打出",
        reason="test.response",
    )
    calls: list[str] = []
    after = _ScriptedOffer(
        ResponseOutcome(ResponseStatus.GENERATED),
        calls=calls,
        name="after",
    )
    offers: tuple[ResponseOffer, ...] = (_TerminalizingOffer(calls), after)

    result = drive(runtime, request_response(rules.context, request, offers))

    assert result == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert calls == ["terminal"]
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
