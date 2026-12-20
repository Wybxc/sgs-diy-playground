"""Unit and integration tests for the unified CardRequest response operation."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import pytest

from generals.guan_yu import WUSHENG
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardEffectId, CardId, CardUseId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.engine.errors import DecisionRejectedError
from sgs.engine.state import Card, ZoneKind, ZoneRef
from sgs.rules.authoring import BoundPlayer
from sgs.rules.domain import (
    CardFace,
    CardOperation,
    CardRequest,
    LogicalCard,
    ResponsePurpose,
    RuleContext,
    RuleViolation,
    describe,
    request_card,
)
from sgs.rules.sdk import (
    ContentBundle,
    ContentRegistry,
    ExtensionPackage,
    General,
    Skill,
    VirtualCard,
)
from sgs.rules.standard_military.basic import (
    EVADE,
    FIRE_SLASH,
    PEACH,
    SLASH,
    BasicCardRules,
    BasicUseStatus,
)
from sgs.rules.standard_military.tricks import NULLIFY
from tests.helpers import ScriptedPolicy, build_runtime, drive, enter_play
from tests.test_standard_military_tricks import _decisions, _events, _runtime

P1, P2 = PlayerId(1), PlayerId(2)


FORGE_RESPONSE = SkillId("test.card-request.forge")
forge_response_skill = Skill("响应铸牌", id=FORGE_RESPONSE)


class RequestForgeProbe(General):
    """Test-only provider: one equipped material plus one hand card become 桃."""

    id = "test.card-request.forge-probe"
    name = "request-forge-probe"
    faction = "test"
    max_health = 4

    forge = forge_response_skill

    @forge_response_skill.view_as()
    def convert(self: BoundPlayer, use: str) -> Iterable[VirtualCard]:
        if use != "play" or not self.equipment or not self.hand:
            return ()
        return (VirtualCard(name="桃", materials=(self.equipment[0], self.hand[0]), use=use),)


class RequestOther(General):
    id = "test.card-request.other"
    name = "request-other"
    faction = "test"
    max_health = 4


def _forge_bundle() -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.card-request",
            version="1",
            generals=(RequestForgeProbe, RequestOther),
        ),
        digest="d" * 64,
    )
    return registry.resolve()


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
    assert good.purpose is ResponsePurpose.OTHER
    assert (good.source_card, good.source_use, good.source_effect, good.beneficiary) == (
        None,
        None,
        None,
        None,
    )

    contextual = _request(
        purpose=ResponsePurpose.EVADE,
        source_card=CardId(7),
        source_use=CardUseId(2),
        source_effect=CardEffectId(3),
        beneficiary=P2,
    )
    assert contextual.purpose is ResponsePurpose.EVADE
    assert (contextual.source_card, contextual.source_use, contextual.source_effect) == (
        CardId(7),
        CardUseId(2),
        CardEffectId(3),
    )
    assert contextual.beneficiary == P2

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
        {"purpose": "evade"},
        {"source_card": True},
        {"source_card": 0},
        {"source_use": -1},
        {"source_effect": "3"},
        {"beneficiary": False},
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


def test_request_card_offers_real_wusheng_converted_play_and_commits_with_attribution() -> None:
    cards = (
        Card(CardId(1), "闪", "heart", 2),
        Card(CardId(2), "桃", "diamond", 3),
        Card(CardId(3), "杀", "spade", 7),
        Card(CardId(4), "酒", "spade", 9),
    )
    seen: list[tuple[Observation, DecisionRequest, ChoiceView]] = []

    def inspect(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        seen.append((observation, request, view))
        inner = view.children[0]
        assert [option.label for option in inner.options] == [
            f"打出{describe(state.cards[CardId(3)])}",
            f"打出{describe(state.cards[CardId(1)])}（视为杀）",
            f"打出{describe(state.cards[CardId(2)])}（视为杀）",
        ]
        return Selection("some", items=(pick(inner.options[1].handle),))

    runtime, _rules, recorder = build_runtime(
        cards=cards,
        hands={P1: (1, 2, 3, 4)},
        policies={P1: ScriptedPolicy(inspect), P2: ScriptedPolicy(_accept_first)},
    )
    state = runtime.state
    instance = next(grant.instance for grant in state.players[P1].skills if grant.skill == WUSHENG)

    result = drive(
        runtime,
        request_card(
            RuleContext.wrap(runtime),
            _request(
                player=P1,
                names=frozenset({SLASH}),
                operation=CardOperation.PLAY,
                prompt="是否打出一张【杀】响应【决斗】？",
                options_prompt="请选择要打出的【杀】",
                label_prefix="打出",
                reason="test/duel",
                commit_reason="test/commit-converted",
            ),
        ),
    )

    assert len(seen) == 1
    observation, request, _view = seen[0]
    assert observation.observer == P1 and request.context.reason == "test/duel"
    own = next(player for player in observation.players if player.id == P1)
    assert own.hand is not None and [card.id for card in own.hand] == [1, 2, 3, 4]
    other = next(player for player in observation.players if player.id == P2)
    assert other.hand is None
    assert result is not None
    assert result.logical == LogicalCard(
        "杀",
        CardOperation.PLAY,
        (CardId(1),),
        WUSHENG,
        instance,
        effective_face=CardFace("杀", state.cards[CardId(1)].suit, state.cards[CardId(1)].rank),
    )
    assert result.logical.virtual
    assert state.hand(P1) == (CardId(2), CardId(3), CardId(4))
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (CardId(1),)
    events = _events(recorder)
    assert [event.timing for event in events] == ["cards_moved", "card_committed"]
    commit = events[1]
    assert commit.id == result.event_id and commit.summary == "test/commit-converted"
    assert commit.source_card is None and commit.source_skill == WUSHENG
    assert commit.payload == {
        "player": 1,
        "name": "杀",
        "operation": "play",
        "materials": [1],
        "virtual": True,
        "source_instance": instance,
    }
    [decision] = _decisions(recorder)
    assert decision.player == P1 and decision.accepted and decision.context == "test/duel"


def test_request_card_operation_selects_wusheng_use_or_respond_offer() -> None:
    cards = (
        Card(CardId(1), "闪", "heart", 2),
        Card(CardId(2), "桃", "diamond", 3),
    )
    runtime, _rules, recorder = build_runtime(
        cards=cards,
        hands={P1: (1, 2)},
        policies={P1: ScriptedPolicy(_accept_first), P2: ScriptedPolicy(_accept_first)},
    )
    state = runtime.state
    ctx = RuleContext.wrap(runtime)
    grant = next(grant for grant in state.players[P1].skills if grant.skill == WUSHENG)
    instance = grant.instance

    # Outside the play phase the use-side provider offers nothing and no
    # physical Slash is held, so no decision is opened.
    no_offer = drive(
        runtime,
        request_card(
            ctx,
            _request(
                player=P1,
                names=frozenset({SLASH}),
                operation=CardOperation.USE,
                prompt="是否使用一张【杀】？",
                options_prompt="请选择要使用的【杀】",
                label_prefix="使用",
            ),
        ),
    )
    assert no_offer is None
    assert _decisions(recorder) == [] and _events(recorder) == []

    played = drive(
        runtime,
        request_card(
            ctx,
            _request(
                player=P1,
                names=frozenset({SLASH}),
                operation=CardOperation.PLAY,
                prompt="是否打出一张【杀】？",
                options_prompt="请选择要打出的【杀】",
                label_prefix="打出",
            ),
        ),
    )
    assert played is not None
    assert played.logical == LogicalCard(
        "杀",
        CardOperation.PLAY,
        (CardId(1),),
        WUSHENG,
        instance,
        effective_face=CardFace("杀", state.cards[CardId(1)].suit, state.cards[CardId(1)].rank),
    )

    enter_play(runtime, 1, 1)
    used = drive(
        runtime,
        request_card(
            ctx,
            _request(
                player=P1,
                names=frozenset({SLASH}),
                operation=CardOperation.USE,
                prompt="是否使用一张【杀】？",
                options_prompt="请选择要使用的【杀】",
                label_prefix="使用",
            ),
        ),
    )
    assert used is not None
    assert used.logical == LogicalCard(
        "杀",
        CardOperation.USE,
        (CardId(2),),
        WUSHENG,
        instance,
        effective_face=CardFace("杀", state.cards[CardId(2)].suit, state.cards[CardId(2)].rank),
    )
    assert state.hand(P1) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (CardId(1), CardId(2))


def test_request_card_multi_material_converted_offer_uses_equipment_and_commits_atomically() -> (
    None
):
    cards = (
        Card(CardId(1), "杀", "spade", 7),
        Card(CardId(2), "闪", "heart", 2),
        Card(CardId(3), "酒", "spade", 9),
    )
    seen_labels: list[list[str]] = []

    def inspect(
        _observation: Observation, _request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        inner = view.children[0]
        seen_labels.append([option.label for option in inner.options])
        return Selection("some", items=(pick(inner.options[0].handle),))

    runtime, _rules, recorder = build_runtime(
        generals=("request-forge-probe", "request-other"),
        bundle=_forge_bundle(),
        cards=cards,
        hands={P1: (2, 3)},
        policies={P1: ScriptedPolicy(inspect), P2: ScriptedPolicy(_accept_first)},
    )
    state = runtime.state
    state.move_cards((CardId(1),), ZoneRef(ZoneKind.EQUIPMENT, P1))
    instance = next(
        grant.instance for grant in state.players[P1].skills if grant.skill == FORGE_RESPONSE
    )

    result = drive(
        runtime,
        request_card(
            RuleContext.wrap(runtime),
            _request(
                player=P1,
                names=frozenset({PEACH}),
                operation=CardOperation.USE,
                prompt="是否使用一张【桃】？",
                options_prompt="选择要使用的牌",
                label_prefix="使用",
                reason="test/forge",
            ),
        ),
    )

    assert seen_labels == [
        [f"使用{describe(state.cards[CardId(1)])}+{describe(state.cards[CardId(2)])}（视为桃）"]
    ]
    assert result is not None
    assert result.logical == LogicalCard(
        "桃",
        CardOperation.USE,
        (CardId(1), CardId(2)),
        FORGE_RESPONSE,
        instance,
        effective_face=CardFace("桃", None, None),
    )
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == ()
    assert state.hand(P1) == (CardId(3),)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (CardId(1), CardId(2))
    events = _events(recorder)
    assert [event.timing for event in events] == ["cards_moved", "card_committed"]
    commit = events[1]
    assert commit.source_card is None and commit.source_skill == FORGE_RESPONSE
    assert commit.payload["materials"] == [1, 2]
    assert commit.payload["virtual"] is True and commit.payload["source_instance"] == instance


def test_request_card_converted_selection_is_revalidated_at_commit() -> None:
    cards = (Card(CardId(1), "闪", "heart", 2),)

    def revoke(observation: Observation, request: DecisionRequest, choice: ChoiceView) -> Selection:
        state.players[P1].skills.clear()
        return _accept_first(observation, request, choice)

    runtime, _rules, recorder = build_runtime(
        cards=cards,
        hands={P1: (1,)},
        policies={P1: ScriptedPolicy(revoke), P2: ScriptedPolicy(_accept_first)},
    )
    state = runtime.state

    with pytest.raises(RuleViolation, match="does not hold skill"):
        drive(
            runtime,
            request_card(
                RuleContext.wrap(runtime),
                _request(
                    player=P1,
                    names=frozenset({SLASH}),
                    operation=CardOperation.PLAY,
                    prompt="是否打出一张【杀】？",
                    options_prompt="请选择要打出的【杀】",
                    label_prefix="打出",
                    reason="test/revoke",
                ),
            ),
        )

    assert state.hand(P1) == (CardId(1),)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert _events(recorder) == []
    [decision] = _decisions(recorder)
    assert decision.player == P1 and decision.accepted and decision.context == "test/revoke"
