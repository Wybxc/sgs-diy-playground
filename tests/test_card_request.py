"""Unit and integration tests for the unified CardRequest response operation."""

from __future__ import annotations

from typing import Any

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.engine.errors import DecisionRejectedError
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import CardOperation, CardRequest, describe, request_card
from sgs.rules.standard_military.basic import (
    EVADE,
    FIRE_SLASH,
    PEACH,
    SLASH,
    BasicCardRules,
    BasicUseStatus,
)
from sgs.rules.standard_military.tricks import NULLIFY
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_tricks import _decisions, _events, _runtime

P1, P2 = PlayerId(1), PlayerId(2)


def _accept_first(
    _observation: Observation, _request: DecisionRequest, choice: ChoiceView
) -> Selection:
    inner = choice.children[0]
    return Selection("some", items=(pick(inner.options[0].handle),))


def _decline(
    _observation: Observation, _request: DecisionRequest, _choice: ChoiceView
) -> Selection:
    return Selection("none")


def _request(**overrides: Any) -> CardRequest:
    values: dict[str, Any] = {
        "player": P1,
        "names": frozenset({PEACH}),
        "operation": CardOperation.USE,
        "prompt": "是否使用一张【桃】？",
        "options_prompt": "选择要使用的牌",
        "label_prefix": "使用",
        "reason": "test/request",
    }
    values.update(overrides)
    return CardRequest(**values)


def test_card_request_validates_constructor_fields() -> None:
    good = _request()
    assert good.commit_reason is None

    for overrides in (
        {"player": True},
        {"player": "1"},
        {"names": frozenset()},
        {"names": frozenset({" "})},
        {"names": {"桃"}},
        {"operation": "use"},
        {"prompt": "  "},
        {"options_prompt": ""},
        {"label_prefix": ""},
        {"reason": ""},
        {"commit_reason": " "},
    ):
        with pytest.raises(ValueError):
            _request(**overrides)


def test_request_card_returns_none_without_decision_when_player_has_no_matching_card() -> None:
    runtime, rules, recorder, ids = _runtime({1: (NULLIFY,), 2: (PEACH,)})
    state = runtime.state
    before = state.snapshot()
    initial_records = len(recorder.records)

    result = drive(runtime, rules.context.request_card(_request(player=P1)))
    via_function = drive(runtime, request_card(rules.context, _request(player=P1)))

    assert result is None and via_function is None
    assert state.snapshot() == before and len(recorder.records) == initial_records
    assert _decisions(recorder) == []
    assert state.hand(P1) == (ids[1][0],)


def test_request_card_decline_records_decision_and_keeps_the_card() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (PEACH, SLASH), 2: ()}, policy=ScriptedPolicy(_decline)
    )
    state = runtime.state
    peach, slash = ids[1]

    result = drive(runtime, rules.context.request_card(_request()))

    assert result is None
    assert state.hand(P1) == (peach, slash)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    [decision] = _decisions(recorder)
    assert (decision.player, decision.accepted, decision.selected) == (
        P1,
        True,
        Selection("none"),
    )
    assert decision.context == "test/request"


def test_request_card_accepts_commits_with_declared_operation_and_reasons() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (PEACH, SLASH), 2: ()}, policy=ScriptedPolicy(_accept_first)
    )
    state = runtime.state
    peach, retained = ids[1]

    result = drive(
        runtime,
        rules.context.request_card(
            _request(operation=CardOperation.PLAY, commit_reason="test/commit")
        ),
    )

    assert result is not None
    assert result.logical.name == PEACH
    assert result.logical.operation is CardOperation.PLAY
    assert result.logical.materials == (peach,)
    assert not result.logical.virtual
    assert state.hand(P1) == (retained,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (peach,)
    events = _events(recorder)
    assert [event.timing for event in events] == ["cards_moved", "card_committed"]
    commit = events[1]
    assert commit.id == result.event_id
    assert commit.actor == P1 and commit.source_card == peach
    assert commit.summary == "test/commit"
    assert commit.payload["operation"] == "play"
    assert commit.payload["name"] == PEACH
    [decision] = _decisions(recorder)
    assert decision.player == P1 and decision.accepted and decision.context == "test/request"


def test_request_card_defaults_commit_reason_to_decision_reason() -> None:
    runtime, rules, recorder, ids = _runtime({1: (PEACH,), 2: ()})

    result = drive(runtime, rules.context.request_card(_request()))

    assert result is not None
    assert result.logical.operation is CardOperation.USE
    commit = next(event for event in _events(recorder) if event.timing == "card_committed")
    assert commit.summary == "test/request"
    assert ids[1][0] not in runtime.state.hand(P1)


def test_request_card_offers_only_matching_own_hand_cards_with_public_labels() -> None:
    seen: list[tuple[Observation, DecisionRequest, ChoiceView]] = []

    def inspect(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        seen.append((observation, request, view))
        assert observation.observer == P1
        assert request.context.reason == "test/duel"
        assert view.prompt == "是否打出一张【杀】响应【决斗】？"
        inner = view.children[0]
        assert inner.prompt == "请选择要打出的【杀】"
        assert [option.label for option in inner.options] == [
            f"打出{describe(state.cards[normal])}",
            f"打出{describe(state.cards[fire])}",
        ]
        own = next(player for player in observation.players if player.id == P1)
        assert own.hand is not None
        assert [card.id for card in own.hand] == [evade, normal, fire, peach]
        other = next(player for player in observation.players if player.id == P2)
        assert other.hand is None and other.hand_count == 1
        return Selection("some", items=(pick(inner.options[1].handle),))

    runtime, rules, _recorder, ids = _runtime(
        {1: (EVADE, SLASH, FIRE_SLASH, PEACH), 2: (SLASH,)}, policy=ScriptedPolicy(inspect)
    )
    state = runtime.state
    evade, normal, fire, peach = ids[1]

    result = drive(
        runtime,
        rules.context.request_card(
            _request(
                names=frozenset({SLASH, FIRE_SLASH}),
                operation=CardOperation.PLAY,
                prompt="是否打出一张【杀】响应【决斗】？",
                options_prompt="请选择要打出的【杀】",
                label_prefix="打出",
                reason="test/duel",
            )
        ),
    )

    assert len(seen) == 1
    assert result is not None and result.logical.materials == (fire,)
    assert state.hand(P1) == (evade, normal, peach)


def test_request_card_forged_answer_is_rejected_without_moving_the_card() -> None:
    def forged(*_args: Any) -> Selection:
        return Selection("some", items=(Selection("option", handle="d1:forged"),))

    runtime, rules, recorder, ids = _runtime({1: (PEACH,), 2: ()}, policy=ScriptedPolicy(forged))
    state = runtime.state
    peach = ids[1][0]

    with pytest.raises(DecisionRejectedError):
        drive(runtime, rules.context.request_card(_request()))

    assert state.hand(P1) == (peach,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    [decision] = _decisions(recorder)
    assert decision.player == P1 and not decision.accepted and decision.rejection_reason


def test_production_response_windows_use_card_request_reasons() -> None:
    runtime, _rules, recorder, ids = _runtime(
        {1: (SLASH,), 2: (EVADE,)}, policy=ScriptedPolicy(_accept_first)
    )
    basic = BasicCardRules(runtime)
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, basic.use_slash(P1, ids[1][0], P2))

    assert outcome.status is BasicUseStatus.EVADED
    [decision] = _decisions(recorder)
    assert decision.context == "standard_military.basic/evade"
    commits = [event for event in _events(recorder) if event.timing == "card_committed"]
    assert [event.summary for event in commits] == [
        "standard_military.basic/use-Slash:杀",
        "standard_military.basic/play-Evade",
    ]
