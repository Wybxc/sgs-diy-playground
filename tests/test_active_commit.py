from __future__ import annotations

from typing import Any

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, InvocationRecord, StateRecord
from sgs.engine.errors import DecisionRejectedError
from sgs.engine.state import Card, ZoneKind, ZoneRef
from sgs.rules.authoring import (
    ActiveOffer,
    BoundPlayer,
    CardZone,
    General,
    OncePerTurn,
    RuleContext,
    SelectedCards,
    SelectOwnCards,
    active_execute,
    active_offers,
)
from sgs.rules.fixture.constants import EVADE, INSIGHT, MEND, STRIKE, ZHIHENG
from sgs.rules.fixture.rules import UseActive, execute_action, generate_actions
from sgs.rules.sdk import (
    ONCE_PER_TURN_COUNTER,
    ContentError,
    ContentRegistry,
    ExtensionPackage,
)
from tests.helpers import ScriptedPolicy, build_runtime, drive, enter_play

P1 = PlayerId(1)
P2 = PlayerId(2)
DISCARD = ZoneRef(ZoneKind.DISCARD)
HAND = ZoneRef(ZoneKind.HAND, P1)
EQUIPMENT = ZoneRef(ZoneKind.EQUIPMENT, P1)


def _cards() -> tuple[Card, ...]:
    return (
        Card(CardId(1), STRIKE, "spade", 7),
        Card(CardId(2), EVADE, "heart", 2),
        Card(CardId(3), MEND, "heart", 3),
        Card(CardId(4), "青龙偃月刀", "spade", 5),
        Card(CardId(5), EVADE, "diamond", 2),
        Card(CardId(6), MEND, "heart", 4),
        Card(CardId(7), STRIKE, "club", 2),
        Card(CardId(8), INSIGHT, "heart", 7),
    )


def _zhiheng_actions(runtime: Any, rules: Any) -> list[UseActive]:
    enter_play(runtime, 1)
    return [
        option.value
        for option in generate_actions(runtime, rules, P1)
        if isinstance(option.value, UseActive) and option.value.skill == ZHIHENG
    ]


def test_zhiheng_params_from_hand_and_equipment_are_accepted_before_commit() -> None:
    chosen_labels = ("「杀」♠7", "「桃」♥3", "「青龙偃月刀」♠5")

    def choose(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        del observation
        assert request.context.reason == "standard.zhiheng/discard"
        assert request.context.invocation_id is None
        assert view.kind == "subset" and view.minimum == 1 and view.maximum == 4
        handles = []
        for wanted in chosen_labels:
            handle = next(option.handle for option in view.options if option.label == wanted)
            handles.append(pick(handle))
        return Selection("list", items=tuple(handles))

    runtime, rules, recorder = build_runtime(
        generals=("孙权", "夏侯惇"),
        cards=_cards(),
        hands={1: (1, 2, 3, 4)},
        policies={P1: ScriptedPolicy(choose), P2: ScriptedPolicy(lambda *_: pick("unused"))},
    )
    state = runtime.state
    state.move_cards((CardId(4),), EQUIPMENT)
    offers = _zhiheng_actions(runtime, rules)
    assert len(offers) == 1
    offer = offers[0]

    drive(runtime, execute_action(runtime, rules, P1, offer))

    assert state.cards_in(DISCARD) == (1, 3, 4)
    assert state.cards_in(HAND) == (2, 5, 6, 7)
    assert state.cards_in(EQUIPMENT) == ()
    assert runtime.counter(P1, offer.instance, ONCE_PER_TURN_COUNTER) == 1

    records = list(recorder.records)
    decision = next(record for record in records if isinstance(record, DecisionRecord))
    stages = [record for record in records if isinstance(record, InvocationRecord)]
    assert decision.context == "standard.zhiheng/discard"
    assert decision.source_skill == ZHIHENG and decision.invocation_id is None
    assert decision.accepted
    assert [record.status for record in stages] == ["committed", "started", "completed"]
    assert len({record.invocation_id for record in stages}) == 1
    committed, started, completed = stages
    assert decision.seq < committed.seq < started.seq < completed.seq

    counter_charge = next(
        record
        for record in records
        if isinstance(record, StateRecord)
        and record.reason == f"set counter {ONCE_PER_TURN_COUNTER}"
    )
    assert counter_charge.invocation_id is None
    assert decision.seq < counter_charge.seq < committed.seq < started.seq
    # Costs and draws belong to the committed handler, not its pre-commit question.
    discarded = next(
        record
        for record in records
        if isinstance(record, StateRecord) and record.reason == "制衡：弃置牌"
    )
    assert discarded.invocation_id == committed.invocation_id
    assert started.seq < discarded.seq
    assert not [
        option
        for option in generate_actions(runtime, rules, P1)
        if isinstance(option.value, UseActive) and option.value.skill == ZHIHENG
    ]


def test_zhiheng_offers_and_commits_with_only_equipment_available() -> None:
    def choose(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        del observation
        assert request.context.reason == "standard.zhiheng/discard"
        assert request.context.invocation_id is None
        assert view.kind == "subset" and (view.minimum, view.maximum) == (1, 1)
        assert [option.label for option in view.options] == ["「青龙偃月刀」♠5"]
        return Selection("list", items=(pick(view.options[0].handle),))

    runtime, rules, recorder = build_runtime(
        generals=("孙权", "夏侯惇"),
        cards=_cards(),
        hands={1: (4,)},
        policies={P1: ScriptedPolicy(choose), P2: ScriptedPolicy(choose)},
    )
    runtime.state.move_cards((CardId(4),), EQUIPMENT)
    offers = _zhiheng_actions(runtime, rules)
    assert len(offers) == 1 and "装备区" in offers[0].offer.label

    drive(runtime, execute_action(runtime, rules, P1, offers[0]))

    assert runtime.state.cards_in(EQUIPMENT) == ()
    assert runtime.state.cards_in(DISCARD) == (4,)
    assert len(runtime.state.hand(P1)) == 1
    assert runtime.counter(P1, offers[0].instance, ONCE_PER_TURN_COUNTER) == 1
    stages = [record for record in recorder.records if isinstance(record, InvocationRecord)]
    assert [record.status for record in stages] == ["committed", "started", "completed"]


def test_optional_parameter_decline_is_recorded_without_handler_or_counter() -> None:
    calls: list[tuple[CardId, ...]] = []
    skill = SkillId("test.active.optional")

    class OptionalProbe(General):
        id = "test.active.optional_general"
        name = "active-optional-probe"
        faction = "test"
        max_health = 4

        @active_offers(skill, "optional probe")
        def offers(
            self, ctx: RuleContext, player: PlayerId, instance: int
        ) -> tuple[ActiveOffer, ...]:
            del instance
            if ctx.is_play_phase(player) and ctx.hand(player):
                return (ActiveOffer("optional", "探针：可选择取消"),)
            return ()

        @active_execute(
            skill,
            "optional probe",
            parameters=SelectOwnCards(
                prompt="探针：选择一张牌，或不发动",
                zones=frozenset({CardZone.HAND}),
                optional=True,
                key="cards",
            ),
            limit=OncePerTurn(),
        )
        async def execute(self: BoundPlayer, selected: SelectedCards) -> None:
            calls.append(selected.cards)
            await self.record_use(summary="不应到达")

    class Other(General):
        id = "test.active.optional_other"
        name = "active-optional-other"
        faction = "test"
        max_health = 4

    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.active.optional", version="1", generals=(Other, OptionalProbe)
        ),
        digest="a" * 64,
    )

    def decline(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        del observation
        assert request.context.reason == "test.active.optional/cards"
        assert request.context.invocation_id is None
        assert view.kind == "optional"
        return Selection("none")

    runtime, rules, recorder = build_runtime(
        generals=("active-optional-probe", "active-optional-other"),
        cards=_cards(),
        hands={1: (1, 2)},
        bundle=registry.resolve(),
        policies={P1: ScriptedPolicy(decline), P2: ScriptedPolicy(decline)},
    )
    enter_play(runtime, 1)
    offers = [
        option.value
        for option in generate_actions(runtime, rules, P1)
        if isinstance(option.value, UseActive) and option.value.skill == skill
    ]
    assert len(offers) == 1
    snapshot = runtime.state.snapshot()

    drive(runtime, execute_action(runtime, rules, P1, offers[0]))

    assert calls == [] and runtime.state.snapshot() == snapshot
    assert runtime.counter(P1, offers[0].instance, ONCE_PER_TURN_COUNTER) == 0
    stages = [record for record in recorder.records if isinstance(record, InvocationRecord)]
    assert [record.status for record in stages] == ["declined"]
    assert stages[0].skill == skill and stages[0].owner == P1
    assert not [
        record for record in recorder.records if getattr(record, "timing", "") == "skill_used"
    ]
    # The offer remains available because no activation was committed or charged.
    assert any(
        isinstance(option.value, UseActive) and option.value.skill == skill
        for option in generate_actions(runtime, rules, P1)
    )


def test_rejected_parameter_selection_does_not_commit_or_charge_zhiheng() -> None:
    def invalid(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        del observation, request, view
        return Selection("none")

    runtime, rules, recorder = build_runtime(
        generals=("孙权", "夏侯惇"),
        cards=_cards(),
        hands={1: (1, 2, 3)},
        policies={P1: ScriptedPolicy(invalid), P2: ScriptedPolicy(invalid)},
    )
    offers = _zhiheng_actions(runtime, rules)
    assert len(offers) == 1
    snapshot = runtime.state.snapshot()
    with pytest.raises(DecisionRejectedError, match="expected a list of options"):
        drive(runtime, execute_action(runtime, rules, P1, offers[0]))
    assert runtime.state.snapshot() == snapshot
    assert runtime.counter(P1, offers[0].instance, ONCE_PER_TURN_COUNTER) == 0
    assert not [record for record in recorder.records if isinstance(record, InvocationRecord)]
    decision = next(record for record in recorder.records if isinstance(record, DecisionRecord))
    assert not decision.accepted and decision.invocation_id is None
    assert decision.source_skill == ZHIHENG


def test_committed_handler_failure_keeps_commit_and_consumes_limit() -> None:
    calls: list[tuple[CardId, ...]] = []
    skill = SkillId("test.active.failing")

    class FailingAfterCommit(General):
        id = "test.active.failing_general"
        name = "active-failing-probe"
        faction = "test"
        max_health = 4

        @active_offers(skill, "failing probe")
        def offers(
            self, ctx: RuleContext, player: PlayerId, instance: int
        ) -> tuple[ActiveOffer, ...]:
            del instance
            if ctx.is_play_phase(player) and ctx.hand(player):
                return (ActiveOffer("fail", "探针：提交后失败"),)
            return ()

        @active_execute(
            skill,
            "failing probe",
            parameters=SelectOwnCards(
                prompt="探针：选择一张牌", zones=frozenset({CardZone.HAND}), key="cards"
            ),
            limit=OncePerTurn(),
        )
        async def execute(self: BoundPlayer, selected: SelectedCards) -> None:
            calls.append(selected.cards)
            raise LookupError("committed probe failed")

    class Other(General):
        id = "test.active.failing_other"
        name = "active-failing-other"
        faction = "test"
        max_health = 4

    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.active.failing", version="1", generals=(Other, FailingAfterCommit)
        ),
        digest="b" * 64,
    )

    def choose(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        del observation, request
        assert view.kind == "subset"
        return Selection("list", items=(pick(view.options[0].handle),))

    runtime, rules, recorder = build_runtime(
        generals=("active-failing-probe", "active-failing-other"),
        cards=_cards(),
        hands={1: (1, 2)},
        bundle=registry.resolve(),
        policies={P1: ScriptedPolicy(choose), P2: ScriptedPolicy(choose)},
    )
    enter_play(runtime, 1)
    offers = [
        option.value
        for option in generate_actions(runtime, rules, P1)
        if isinstance(option.value, UseActive) and option.value.skill == skill
    ]
    assert len(offers) == 1
    with pytest.raises(LookupError, match="committed probe failed"):
        drive(runtime, execute_action(runtime, rules, P1, offers[0]))

    assert len(calls) == 1 and len(calls[0]) == 1
    stages = [record for record in recorder.records if isinstance(record, InvocationRecord)]
    assert [record.status for record in stages] == ["committed", "started", "failed"]
    assert len({record.invocation_id for record in stages}) == 1
    assert runtime.counter(P1, offers[0].instance, ONCE_PER_TURN_COUNTER) == 1
    assert not [
        option
        for option in generate_actions(runtime, rules, P1)
        if isinstance(option.value, UseActive) and option.value.skill == skill
    ]


def test_active_declarations_validate_before_a_skill_can_be_compiled() -> None:
    zones = frozenset({CardZone.HAND})
    with pytest.raises(ValueError, match="positive integer"):
        SelectOwnCards(prompt="x", zones=zones, minimum=0)
    with pytest.raises(ValueError, match="maximum"):
        SelectOwnCards(prompt="x", zones=zones, minimum=2, maximum=1)
    with pytest.raises(ValueError, match="non-empty frozenset"):
        SelectOwnCards(prompt="x", zones=frozenset())

    with pytest.raises(ValueError, match="positive integer"):
        SelectOwnCards(prompt="x", zones=zones, minimum=True)
    with pytest.raises(ValueError, match="local key or label"):
        SelectOwnCards(prompt="x", zones=zones, key="bad/key")
    with pytest.raises(ValueError, match="origin zone"):
        SelectedCards((CardId(1), CardId(1)), (CardZone.HAND, CardZone.HAND))

    with pytest.raises(ContentError, match="limit needs pre-commit parameters"):

        class MissingParameters(General):
            id = "test.active.invalid_limit"
            name = "invalid-limit"
            faction = "test"
            max_health = 4

            @active_execute(SkillId("test.active.bare"), "bare", limit=OncePerTurn())
            async def execute(self: BoundPlayer, offer: Any) -> None:
                del self, offer

    with pytest.raises(ContentError, match="BoundPlayer self annotation"):

        class WrongAnnotation(General):
            id = "test.active.invalid_annotation"
            name = "invalid-annotation"
            faction = "test"
            max_health = 4

            @active_offers(SkillId("test.active.bare"), "bare")
            def offers(
                self, ctx: RuleContext, player: PlayerId, instance: int
            ) -> tuple[ActiveOffer, ...]:
                del ctx, player, instance
                return ()

            @active_execute(
                SkillId("test.active.bare"),
                "bare",
                parameters=SelectOwnCards(prompt="x", zones=zones),
            )
            async def execute(self, offer: Any) -> None:
                del self, offer

        WrongAnnotation.compile()
