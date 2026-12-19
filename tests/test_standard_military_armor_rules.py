"""Production rule-layer tests for an equipped 八卦阵 optional judgment response.

These directly exercise ``BasicCardRules.use_slash`` and
``TrickCardRules.use_archery`` on the target deck. They use the normalized
candidate armor entry for 八卦阵 (still not a frozen S0 contract) and do not
change admission or coverage.
"""

from __future__ import annotations

from typing import Any

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, ResolutionId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import CardOperation, Resolution, describe, is_red
from sgs.rules.standard_military.basic import (
    SLASH,
    BasicCardRules,
    BasicRuleViolation,
    BasicUseStatus,
)
from sgs.rules.standard_military.play import BAGUA_REASON
from sgs.rules.standard_military.tricks import ARCHERY, TrickCardRules, TrickUseStatus
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

P1, P2 = PlayerId(1), PlayerId(2)
EVADE = "闪"
PEACH = "桃"
BASIC_EVADE_REASON = "standard_military.basic/evade"
ARCHERY_EVADE_REASON = "standard_military.tricks/archery_evade"
FORGED = "forged"


class ArmorResponder:
    """Scripted confirm and Evade answers for production 八卦阵 tests."""

    def __init__(self) -> None:
        self.bagua_answers: list[bool] = []
        self.evade_answers: list[int | str | None] = []
        self.bagua_asked: list[tuple[PlayerId, str]] = []
        self.bagua_views: list[ChoiceView] = []
        self.evade_asked: list[tuple[PlayerId, str]] = []
        self.evade_views: list[ChoiceView] = []

    def __call__(
        self, observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        assert observation.observer == request.context.player
        if request.context.reason == BAGUA_REASON:
            assert self.bagua_answers, "policy was asked for 八卦阵 more times than scripted"
            assert choice.kind == "options"
            assert [option.label for option in choice.options] == ["发动八卦阵", "不发动"]
            assert all(option.action is None for option in choice.options)
            accepted = self.bagua_answers.pop(0)
            self.bagua_asked.append((observation.observer, choice.prompt))
            self.bagua_views.append(choice)
            return pick(choice.options[0 if accepted else 1].handle)
        assert request.context.reason in (BASIC_EVADE_REASON, ARCHERY_EVADE_REASON)
        assert self.evade_answers, "policy was asked for Evade more times than scripted"
        assert choice.kind == "optional"
        inner = choice.children[0]
        assert inner.kind == "options"
        assert all(option.label.startswith("打出") for option in inner.options)
        action = self.evade_answers.pop(0)
        self.evade_asked.append((observation.observer, choice.prompt))
        self.evade_views.append(choice)
        if action is None:
            return Selection("none")
        if action == FORGED:
            return Selection("some", items=(Selection("option", handle="d1:forged"),))
        assert isinstance(action, int)
        return Selection("some", items=(pick(inner.options[action].handle),))


def _table(
    hands: dict[int, tuple[str, ...]],
    *,
    seats: tuple[int, ...] = (1, 2),
    bagua_owner: PlayerId = P2,
) -> tuple[
    GameRuntime,
    BasicCardRules,
    MemoryRecorder,
    dict[int, list[CardId]],
    ArmorResponder,
    CardId,
]:
    holder: list[ArmorResponder] = []
    policy = ScriptedPolicy(lambda *args: holder[0](*args))
    runtime, basic, recorder, ids = _basic_runtime(
        hands,
        policies={PlayerId(seat): policy for seat in seats},
        seats=seats,
    )
    responder = ArmorResponder()
    holder.append(responder)
    state = runtime.state
    bagua = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == "八卦阵"
    )
    state.move_cards((bagua,), ZoneRef(ZoneKind.EQUIPMENT, bagua_owner))
    return runtime, basic, recorder, ids, responder, bagua


def _force_top(state: Any, *, red: bool) -> CardId:
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    target = next(card for card in deck if is_red(state.cards[card]) == red)
    prefix = deck[: deck.index(target)]
    if prefix:
        state.move_cards(prefix, ZoneRef(ZoneKind.DISCARD))
        state.move_cards(prefix, ZoneRef(ZoneKind.DECK))
    return target


def _decisions(recorder: Any) -> list[DecisionRecord]:
    return [record for record in recorder.records if isinstance(record, DecisionRecord)]


def _events(recorder: Any) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def test_bagua_red_judgment_evades_slash_without_consuming_hand_or_armor() -> None:
    runtime, basic, recorder, ids, responder, bagua = _table({1: (SLASH,), 2: (EVADE,)})
    state = runtime.state
    (slash,) = ids[1]
    (evade,) = ids[2]
    judgment = _force_top(state, red=True)
    responder.bagua_answers.append(True)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, basic.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.EVADED
    assert outcome.response is None and outcome.response_use is not None
    virtual_use = outcome.response_use
    assert virtual_use.logical.name == EVADE
    assert virtual_use.logical.operation is CardOperation.PLAY
    assert virtual_use.logical.materials == () and virtual_use.logical.generated_by == "八卦阵"
    assert virtual_use.logical.virtual and virtual_use.user == P2
    assert outcome.damage is None
    assert outcome.bagua is not None
    assert outcome.bagua.owner == P2 and outcome.bagua.armor_card == bagua
    assert outcome.bagua.judgment_card == judgment
    assert outcome.bagua.red and outcome.bagua.produced_evade
    assert state.hand(P2) == (evade,)
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == (bagua,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (judgment, slash)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert responder.evade_asked == []
    assert [record.context for record in _decisions(recorder)] == [BAGUA_REASON]
    assert responder.bagua_asked[0][0] == P2
    judgments = [event for event in _events(recorder) if event.timing == "judgment"]
    assert len(judgments) == 1
    assert judgments[0].actor == P2 and judgments[0].source_card == judgment
    assert judgments[0].payload["reason"] == "八卦阵"
    assert judgments[0].payload["heart"] is True
    resolutions = basic.context.resolutions
    assert resolutions.stack == ()
    assert resolutions.lineage(ResolutionId(3)) == (
        Resolution(ResolutionId(1), "card_use", None),
        Resolution(ResolutionId(2), "card_effect", ResolutionId(1)),
        Resolution(ResolutionId(3), "judgment", ResolutionId(2)),
    )


def test_bagua_black_judgment_continues_to_physical_evade_with_card_use() -> None:
    runtime, basic, recorder, ids, responder, bagua = _table({1: (SLASH,), 2: (EVADE, PEACH)})
    state = runtime.state
    (slash,) = ids[1]
    evade, peach = ids[2]
    judgment = _force_top(state, red=False)
    responder.bagua_answers.append(True)
    responder.evade_answers.append(0)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, basic.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.EVADED
    assert outcome.response is not None and outcome.response_use is not None
    assert outcome.response.logical.materials == (evade,)
    use = basic.context.card_uses.use(outcome.response_use.id)
    assert (use.user, use.targets) == (P2, ())
    assert outcome.bagua is not None and outcome.bagua.armor_card == bagua
    assert outcome.bagua.judgment_card == judgment
    assert not outcome.bagua.red and not outcome.bagua.produced_evade
    assert state.hand(P2) == (peach,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (judgment, evade, slash)
    assert [record.context for record in _decisions(recorder)] == [
        BAGUA_REASON,
        BASIC_EVADE_REASON,
    ]
    assert [option.label for option in responder.evade_views[0].children[0].options] == [
        "打出" + describe(state.cards[evade])
    ]
    resolutions = basic.context.resolutions
    assert resolutions.stack == ()
    assert resolutions.get(ResolutionId(4)) == Resolution(
        ResolutionId(4), "card_use", ResolutionId(2)
    )


def test_bagua_black_judgment_without_evade_still_records_judgment_on_damage() -> None:
    runtime, basic, recorder, ids, responder, _bagua = _table({1: (SLASH,), 2: (PEACH,)})
    state = runtime.state
    (slash,) = ids[1]
    (peach,) = ids[2]
    judgment = _force_top(state, red=False)
    responder.bagua_answers.append(True)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, basic.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert outcome.bagua is not None and outcome.bagua.judgment_card == judgment
    assert not outcome.bagua.red and not outcome.bagua.produced_evade
    assert state.players[P2].health == 3
    assert state.hand(P2) == (peach,)
    assert responder.evade_asked == []
    assert [record.context for record in _decisions(recorder)] == [BAGUA_REASON]
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (judgment, slash)


def test_declining_bagua_does_not_judge_and_uses_physical_evade_request() -> None:
    runtime, basic, recorder, ids, responder, _bagua = _table({1: (SLASH,), 2: (EVADE,)})
    state = runtime.state
    (slash,) = ids[1]
    (evade,) = ids[2]
    judgment = _force_top(state, red=True)
    responder.bagua_answers.append(False)
    responder.evade_answers.append(0)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, basic.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.EVADED
    assert outcome.bagua is None
    assert outcome.response is not None and outcome.response.logical.materials == (evade,)
    assert state.cards_in(ZoneRef(ZoneKind.DECK))[0] == judgment
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (evade, slash)
    assert all(event.timing != "judgment" for event in _events(recorder))
    assert [record.context for record in _decisions(recorder)] == [
        BAGUA_REASON,
        BASIC_EVADE_REASON,
    ]


def test_bagua_recycles_nonempty_discard_when_draw_pile_is_empty() -> None:
    runtime, basic, recorder, ids, responder, _bagua = _table({1: (SLASH,), 2: (EVADE,)})
    state = runtime.state
    (slash,) = ids[1]
    (evade,) = ids[2]
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    judgment = next(card for card in deck if is_red(state.cards[card]))
    state.move_cards((judgment,), ZoneRef(ZoneKind.DISCARD))
    state.move_cards(
        tuple(card for card in deck if card != judgment),
        ZoneRef(ZoneKind.HAND, P1),
    )
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (judgment,)
    responder.bagua_answers.append(True)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, basic.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.EVADED
    assert outcome.bagua is not None
    assert outcome.bagua.judgment_card == judgment
    assert outcome.bagua.red and outcome.bagua.produced_evade
    assert outcome.response is None
    assert responder.bagua_asked == [
        (P2, "是否发动【八卦阵】进行判定？若判定结果为红色，视为打出一张【闪】。")
    ]
    assert responder.evade_asked == []
    assert [record.context for record in _decisions(recorder)] == [BAGUA_REASON]
    assert state.hand(P2) == (evade,)
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (judgment, slash)
    judgment_events = [event for event in _events(recorder) if event.timing == "judgment"]
    assert len(judgment_events) == 1
    assert judgment_events[0].actor == P2 and judgment_events[0].source_card == judgment
    assert state.invariant_violations() == []


def test_bagua_is_not_offered_when_draw_and_discard_piles_are_both_empty() -> None:
    runtime, basic, recorder, ids, responder, _bagua = _table({1: (SLASH,), 2: (EVADE,)})
    state = runtime.state
    (slash,) = ids[1]
    (evade,) = ids[2]
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    state.move_cards(deck, ZoneRef(ZoneKind.HAND, P1))
    responder.evade_answers.append(0)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, basic.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.EVADED
    assert outcome.bagua is None
    assert outcome.response is not None and outcome.response.logical.materials == (evade,)
    assert responder.bagua_asked == []
    assert [record.context for record in _decisions(recorder)] == [BASIC_EVADE_REASON]
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (evade, slash)
    assert all(event.timing != "judgment" for event in _events(recorder))
    assert state.invariant_violations() == []


def test_archery_evade_request_offers_bagua_red_judgment_virtual_evade() -> None:
    runtime, _basic, recorder, ids, responder, bagua = _table({1: (ARCHERY,), 2: (EVADE, PEACH)})
    state = runtime.state
    (archery,) = ids[1]
    evade, peach = ids[2]
    judgment = _force_top(state, red=True)
    responder.bagua_answers.append(True)
    rules = TrickCardRules(runtime)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_archery(P1, archery))

    assert outcome.status is TrickUseStatus.RESOLVED
    (result,) = outcome.results
    assert not result.canceled
    assert result.evade is None and result.damage is None
    assert result.response_use is not None
    assert result.response_use.logical.name == EVADE
    assert result.response_use.logical.materials == ()
    assert result.response_use.logical.generated_by == "八卦阵"
    assert result.bagua is not None and result.bagua.armor_card == bagua
    assert result.bagua.judgment_card == judgment
    assert result.bagua.red and result.bagua.produced_evade
    assert state.hand(P2) == (evade, peach)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (judgment, archery)
    assert responder.evade_asked == []
    assert [record.context for record in _decisions(recorder)] == [BAGUA_REASON]
    resolutions = rules.context.resolutions
    assert resolutions.stack == ()
    assert resolutions.lineage(ResolutionId(3)) == (
        Resolution(ResolutionId(1), "card_use", None),
        Resolution(ResolutionId(2), "card_effect", ResolutionId(1)),
        Resolution(ResolutionId(3), "judgment", ResolutionId(2)),
    )


def test_archery_evade_request_after_black_bagua_still_offers_physical_evade() -> None:
    runtime, _basic, recorder, ids, responder, _bagua = _table({1: (ARCHERY,), 2: (EVADE,)})
    state = runtime.state
    (archery,) = ids[1]
    (evade,) = ids[2]
    judgment = _force_top(state, red=False)
    responder.bagua_answers.append(True)
    responder.evade_answers.append(0)
    rules = TrickCardRules(runtime)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_archery(P1, archery))

    (result,) = outcome.results
    assert result.canceled is False
    assert result.evade == evade and result.response_use is not None
    assert result.damage is None
    assert result.bagua is not None and result.bagua.judgment_card == judgment
    assert not result.bagua.red and not result.bagua.produced_evade
    assert state.hand(P2) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (judgment, evade, archery)
    assert [record.context for record in _decisions(recorder)] == [
        BAGUA_REASON,
        ARCHERY_EVADE_REASON,
    ]


def test_two_bagua_cards_in_equipment_zone_fail_closed_before_any_use() -> None:
    runtime, basic, recorder, ids, _responder, _bagua = _table({1: (SLASH,), 2: ()})
    state = runtime.state
    (slash,) = ids[1]
    second = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == "八卦阵"
    )
    state.move_cards((second,), ZoneRef(ZoneKind.EQUIPMENT, P2))
    enter_play(runtime, 1, 1)
    before = state.snapshot()
    initial_records = len(recorder.records)

    with pytest.raises(BasicRuleViolation, match="does not implement equipment"):
        drive(runtime, basic.use_slash(P1, slash, P2))

    assert state.snapshot() == before and len(recorder.records) == initial_records
