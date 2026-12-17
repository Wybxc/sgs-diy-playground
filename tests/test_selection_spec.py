from __future__ import annotations

from dataclasses import FrozenInstanceError
from typing import Any, cast

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, InvocationRecord
from sgs.engine.errors import DecisionRejectedError
from sgs.engine.state import Card
from sgs.rules.authoring import (
    AtLeast,
    AtMost,
    Between,
    BoundPlayer,
    Cardinality,
    Exactly,
    General,
    OncePerTurn,
    RuleViolation,
    SameBy,
    SelectionSpec,
    Skill,
    select,
    select_cards,
)
from sgs.rules.domain import Suit, is_red
from sgs.rules.fixture.rules import UseActive, execute_action, generate_actions
from sgs.rules.sdk import (
    ONCE_PER_TURN_COUNTER,
    ContentBundle,
    ContentError,
    ContentRegistry,
    ExtensionPackage,
)
from tests.helpers import ScriptedPolicy, build_runtime, drive, enter_play

P1 = PlayerId(1)
P2 = PlayerId(2)


def _cards() -> tuple[Card, ...]:
    return (
        Card(CardId(1), "杀", "spade", 7),
        Card(CardId(2), "闪", "heart", 2),
        Card(CardId(3), "桃", "heart", 3),
        Card(CardId(4), "青龙偃月刀", "spade", 5),
        Card(CardId(5), "闪", "diamond", 2),
        Card(CardId(6), "桃", "heart", 4),
        Card(CardId(7), "杀", "club", 2),
        Card(CardId(8), "无中生有", "heart", 7),
    )


def _bundle(*classes: type[General]) -> ContentBundle:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(name="test.selection", version="1", generals=classes),
        digest="c" * 64,
    )
    return registry.resolve()


class _Bystander(General):
    id = "test.selection.bystander"
    name = "selection-bystander"
    faction = "test"
    max_health = 4


def _active_offers(runtime: Any, rules: Any, skill: SkillId) -> list[UseActive]:
    return [
        option.value
        for option in generate_actions(runtime, rules, P1)
        if isinstance(option.value, UseActive) and option.value.skill == skill
    ]


def test_cardinality_and_selection_spec_are_immutable_narrowing_values() -> None:
    assert Exactly(1) == Cardinality(1, 1)
    assert Between(2, 4).upper_for(10) == 4
    assert AtLeast(2).upper_for(3) == 3 and AtLeast(2).maximum is None
    assert AtMost(2).minimum == 0 and AtMost(2).maximum == 2
    for make in (
        lambda: Cardinality(-1, 1),
        lambda: Cardinality(cast(Any, 1.5), 2),
        lambda: Cardinality(2, 1),
        lambda: Cardinality(True, 2),
        lambda: Exactly(False),
        lambda: Between(0, True),
        lambda: AtLeast(-1),
    ):
        with pytest.raises(ValueError, match=r"selection (minimum|maximum)"):
            make()

    numbers = (3, 1, 2)
    broad = select(
        numbers,
        count=Between(1, 2),
        prompt="选择数字",
        label=lambda value: f"数字{value}",
        detail=lambda value: "奇数" if value % 2 else "偶数",
        key="number",
    )
    odd = broad.where(lambda value: value % 2 == 1).where(lambda value: value >= 3)
    assert broad.predicates == ()
    assert len(odd.predicates) == 2
    assert isinstance(odd, SelectionSpec)
    assert odd.prompt == "选择数字" and odd.key == "number"
    assert odd.source == numbers
    with pytest.raises(FrozenInstanceError):
        cast(Any, broad).optional = True
    with pytest.raises(ValueError, match="element filter"):
        broad.where(cast(Any, 3))

    # Eager iterables are snapshotted, including one-shot generators, so a
    # declared space is reusable for availability and a later real decision.
    generator = (value for value in ("甲", "乙"))
    frozen = select(generator, prompt="选择角色", key="pick")
    assert frozen.source == ("甲", "乙")

    for source in ("abc", b"abc", 7):
        with pytest.raises(ValueError, match="source"):
            select(cast(Any, source), prompt="非法来源")
    for kwargs in (
        {"prompt": ""},
        {"prompt": "合法", "options_prompt": " "},
        {"prompt": "合法", "count": 1},
        {"prompt": "合法", "optional": 1},
        {"prompt": "合法", "key": "bad/key"},
        {"prompt": "合法", "label": 3},
        {"prompt": "合法", "detail": "not callable"},
    ):
        with pytest.raises(ValueError):
            select(numbers, **cast(Any, kwargs))


def test_in_handler_selection_uses_opaque_card_handles_and_narrowed_generic_space() -> None:
    skill = SkillId("test.selection.in_handler")
    picked: list[tuple[tuple[CardId, ...], tuple[int, ...] | None]] = []

    def choose(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        del observation
        if request.context.reason == f"{skill}/red":
            assert view.kind == "subset" and (view.minimum, view.maximum) == (1, 2)
            assert view.prompt == "选择至多两张红色牌"
            options = tuple(view.options)
            assert [option.label for option in options] == ["「闪」♥2", "「桃」♥3", "「闪」♦2"]
            assert len({option.handle for option in options}) == 3
            assert all("" in option.detail for option in options)
            # Handles are decision-scoped opaque tokens, not physical card IDs.
            assert all(option.handle.startswith("d1:r.items:") for option in options)
            assert {option.handle for option in options}.isdisjoint({"2", "3", "5"})
            return Selection("list", items=(pick(options[0].handle), pick(options[2].handle)))
        assert request.context.reason == f"{skill}/number"
        assert view.kind == "subset" and (view.minimum, view.maximum) == (1, 1)
        assert view.prompt == "选择奇数"
        assert [(option.label, option.detail) for option in view.options] == [
            ("数字3", "奇数"),
            ("数字7", "奇数"),
        ]
        return Selection("list", items=(pick(view.options[1].handle),))

    picker_declaration = Skill("选牌探针", id=skill)

    class Picker(General):
        id = "test.selection.in_handler_owner"
        name = "selection-picker"
        faction = "test"
        max_health = 4

        declaration = picker_declaration

        @declaration.active(
            offer="选牌探针：依次选择红色牌与奇数", when=lambda self: self.is_play_phase()
        )
        async def pick(self: BoundPlayer) -> None:
            deselectable = select_cards(
                self.hand,
                count=Between(1, 2),
                prompt="选择至多两张红色牌",
                key="red",
            ).where(lambda card: is_red(self.card(card)))
            red = await self.select(deselectable)
            numbers = await self.select(
                select(
                    (3, 7, 8),
                    count=Exactly(1),
                    prompt="选择奇数",
                    label=lambda value: f"数字{value}",
                    detail=lambda value: "奇数" if value % 2 else "偶数",
                    key="number",
                ).where(lambda value: value % 2 == 1)
            )
            picked.append((cast(tuple[CardId, ...], red), numbers))

    runtime, rules, recorder = build_runtime(
        generals=("selection-picker", "selection-bystander"),
        cards=_cards(),
        hands={1: (1, 2, 3, 4, 5), 2: (6, 7, 8)},
        bundle=_bundle(_Bystander, Picker),
        policies={P1: ScriptedPolicy(choose), P2: ScriptedPolicy(choose)},
    )
    enter_play(runtime, 1)
    offers = _active_offers(runtime, rules, skill)
    assert len(offers) == 1
    before = runtime.state.snapshot()

    drive(runtime, execute_action(runtime, rules, P1, offers[0]))

    # Selecting inside a handler chooses values; it does not itself move cards.
    assert runtime.state.snapshot() == before
    assert picked == [((CardId(2), CardId(5)), (7,))]
    records = list(recorder.ordered())
    invocations = [record for record in records if isinstance(record, InvocationRecord)]
    assert [record.status for record in invocations] == ["committed", "started", "completed"]
    invocation_id = invocations[0].invocation_id
    assert all(record.invocation_id == invocation_id for record in invocations)
    decisions = [record for record in records if isinstance(record, DecisionRecord)]
    assert [record.context for record in decisions] == [f"{skill}/red", f"{skill}/number"]
    assert all(record.accepted and record.source_skill == skill for record in decisions)
    assert all(record.invocation_id == invocation_id for record in decisions)
    assert invocations[1].seq < decisions[0].seq < decisions[1].seq < invocations[2].seq


def test_precommit_selection_accepts_lazy_readonly_source_cancel_and_shared_counter() -> None:
    skill = SkillId("test.selection.precommit")
    received: list[tuple[CardId, ...]] = []
    answers = iter((None, "「桃」♥3"))

    def choose(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        del observation
        assert request.context.reason == f"{skill}/pick"
        assert request.context.invocation_id is None
        assert view.kind == "optional" and view.prompt == "选择一张手牌"
        child = view.children[0]
        assert child.kind == "subset" and (child.minimum, child.maximum) == (1, 1)
        assert child.prompt == "请选择要交出的手牌"
        assert [option.label for option in child.options] == [
            "「杀」♠7",
            "「闪」♥2",
            "「桃」♥3",
            "「青龙偃月刀」♠5",
        ]
        wanted = next(answers)
        if wanted is None:
            return Selection("none")
        handle = next(option.handle for option in child.options if option.label == wanted)
        listed = Selection("list", items=(pick(handle),))
        return Selection("some", items=(listed,))

    def candidate_hand(owner: BoundPlayer) -> tuple[CardId, ...]:
        # The lazy resolver is evaluated against an actual read-only grant view.
        assert owner.hand == (CardId(1), CardId(2), CardId(3), CardId(4))
        assert owner.card(CardId(3)).suit == Suit.HEART.value
        return owner.hand

    precommit_declaration = Skill("预选探针", id=skill)

    class Precommit(General):
        id = "test.selection.precommit_owner"
        name = "selection-precommit"
        faction = "test"
        max_health = 4

        declaration = precommit_declaration

        @declaration.active(
            offer="预选探针：选择一张手牌",
            when=lambda self: self.is_play_phase(),
            parameters=select_cards(
                candidate_hand,
                count=Exactly(1),
                prompt="选择一张手牌",
                options_prompt="请选择要交出的手牌",
                key="pick",
                optional=True,
            ),
            limit=OncePerTurn(),
        )
        async def hand_over(self: BoundPlayer, selected: tuple[CardId, ...]) -> None:
            received.append(selected)

    runtime, rules, recorder = build_runtime(
        generals=("selection-precommit", "selection-bystander"),
        cards=_cards(),
        hands={1: (1, 2, 3, 4), 2: (5, 6, 7, 8)},
        bundle=_bundle(_Bystander, Precommit),
        policies={P1: ScriptedPolicy(choose), P2: ScriptedPolicy(choose)},
    )
    enter_play(runtime, 1)
    offers = _active_offers(runtime, rules, skill)
    assert len(offers) == 1
    offer = offers[0]
    before = runtime.state.snapshot()

    drive(runtime, execute_action(runtime, rules, P1, offer))

    # Explicit cancellation before commit does not enter the handler or charge.
    assert received == [] and runtime.state.snapshot() == before
    assert runtime.counter(P1, offer.instance, ONCE_PER_TURN_COUNTER) == 0
    first_stages = [record for record in recorder.records if isinstance(record, InvocationRecord)]
    assert [record.status for record in first_stages] == ["declined"]
    first_decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert len(first_decisions) == 1 and first_decisions[0].invocation_id is None
    assert len(_active_offers(runtime, rules, skill)) == 1

    drive(runtime, execute_action(runtime, rules, P1, offer))

    assert received == [(CardId(3),)]
    # Choosing parameters is not discarding them or changing any card zone/health;
    # only the declared committed-use counter and its scope marker changed.
    assert runtime.state.snapshot()["players"] == before["players"]
    assert runtime.state.hand(P1) == (CardId(1), CardId(2), CardId(3), CardId(4))
    assert runtime.counter(P1, offer.instance, ONCE_PER_TURN_COUNTER) == 1
    assert _active_offers(runtime, rules, skill) == []
    stages = [record for record in recorder.records if isinstance(record, InvocationRecord)]
    accepted = stages[len(first_stages) :]
    assert [record.status for record in accepted] == ["committed", "started", "completed"]
    assert len({record.invocation_id for record in accepted}) == 1
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert len(decisions) == 2
    assert decisions[1].accepted and decisions[1].invocation_id is None
    assert decisions[1].source_skill == skill
    assert first_decisions[0].seq < first_stages[0].seq
    assert decisions[1].seq < accepted[0].seq < accepted[1].seq < accepted[2].seq


def test_insufficient_or_hidden_filtered_candidates_prevent_offer_and_invocation_decisions() -> (
    None
):
    precheck_skill = SkillId("test.selection.precheck")
    inside_skill = SkillId("test.selection.inside")

    def black_only(owner: BoundPlayer) -> tuple[CardId, ...]:
        # Only one red card exists in the actor's hand, below Exactly(2).
        return tuple(card for card in owner.hand if is_red(owner.card(card)))

    precheck_probe = Skill("候选不足预检", id=precheck_skill)
    inside_probe = Skill("候选不足进入后", id=inside_skill)

    class Insufficient(General):
        id = "test.selection.insufficient_owner"
        name = "selection-insufficient"
        faction = "test"
        max_health = 4

        precheck_declaration = precheck_probe
        inside_declaration = inside_probe

        @precheck_declaration.active(
            offer="候选不足时不可选",
            when=lambda self: self.is_play_phase(),
            parameters=select_cards(
                black_only,
                count=Exactly(2),
                prompt="选择两张红色牌",
                key="red",
            ),
        )
        async def choose_red(self: BoundPlayer, selected: tuple[CardId, ...]) -> None:
            del self, selected

        @inside_declaration.active(
            offer="进入后请求两张红色牌", when=lambda self: self.is_play_phase()
        )
        async def choose_later(self: BoundPlayer) -> None:
            await self.select(
                select_cards(
                    self.hand,
                    count=Exactly(2),
                    prompt="选择两张红色牌",
                    key="red_later",
                ).where(lambda card: is_red(self.card(card)))
            )

    def never_called(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        del observation, request, view
        raise AssertionError("an unavailable selection must not ask the policy")

    runtime, rules, recorder = build_runtime(
        generals=("selection-insufficient", "selection-bystander"),
        cards=_cards(),
        hands={1: (1, 2), 2: (6, 7, 8)},
        bundle=_bundle(Insufficient, _Bystander),
        policies={P1: ScriptedPolicy(never_called), P2: ScriptedPolicy(never_called)},
    )
    enter_play(runtime, 1)

    # The pre-commit space is filtered before offer generation. One eligible
    # red card cannot satisfy Exactly(2), so there is no offer and no question.
    assert _active_offers(runtime, rules, precheck_skill) == []
    assert not [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert not [record for record in recorder.records if isinstance(record, InvocationRecord)]

    inside_offers = _active_offers(runtime, rules, inside_skill)
    assert len(inside_offers) == 1
    with pytest.raises(RuleViolation, match=r"cannot offer at least 2 candidate"):
        drive(runtime, execute_action(runtime, rules, P1, inside_offers[0]))
    # No parameter was selected or offered. The already-entered unparameterized
    # active handler reports a failed invocation, not a fabricated decline.
    assert not [record for record in recorder.records if isinstance(record, DecisionRecord)]
    stages = [record for record in recorder.records if isinstance(record, InvocationRecord)]
    assert [record.status for record in stages] == ["committed", "started", "failed"]
    assert all(record.skill == inside_skill and record.owner == P1 for record in stages)
    assert len({record.invocation_id for record in stages}) == 1
    assert runtime.state.hand(P1) == (CardId(1), CardId(2))


def test_selection_is_not_a_second_policy_interface_and_invalid_answers_are_rejected() -> None:
    skill = SkillId("test.selection.reject")
    reject_declaration = Skill("拒绝非法答案", id=skill)

    class Strict(General):
        id = "test.selection.reject_owner"
        name = "selection-reject"
        faction = "test"
        max_health = 4

        declaration = reject_declaration

        @declaration.active(offer="选择两个不同候选", when=lambda self: self.is_play_phase())
        async def choose(self: BoundPlayer) -> None:
            await self.select(select((10, 20, 30), count=Exactly(2), prompt="选择两项", key="two"))

    def wrong_shape(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        del observation, request
        assert view.kind == "subset" and (view.minimum, view.maximum) == (2, 2)
        return Selection("list", items=(pick(view.options[0].handle),))

    runtime, rules, recorder = build_runtime(
        generals=("selection-reject", "selection-bystander"),
        cards=_cards(),
        bundle=_bundle(_Bystander, Strict),
        policies={P1: ScriptedPolicy(wrong_shape), P2: ScriptedPolicy(wrong_shape)},
    )
    enter_play(runtime, 1)
    offer = _active_offers(runtime, rules, skill)[0]
    with pytest.raises(DecisionRejectedError, match=r"selected 1 options, allowed 2\.\.2"):
        drive(runtime, execute_action(runtime, rules, P1, offer))
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert len(decisions) == 1 and not decisions[0].accepted
    assert decisions[0].context == f"{skill}/two" and decisions[0].source_skill == skill
    stages = [record for record in recorder.records if isinstance(record, InvocationRecord)]
    assert [record.status for record in stages] == ["committed", "started", "failed"]
    assert len({record.invocation_id for record in stages}) == 1


def test_selection_active_requires_matching_handler_annotation_and_declaration() -> None:
    annotation_declaration = Skill("类型校验")

    class WrongAnnotation(General):
        id = "test.selection.annotation_owner"
        name = "selection-wrong-annotation"
        faction = "test"
        max_health = 4

        declaration = annotation_declaration

        @declaration.active(
            offer="错误注解",
            when=lambda self: self.is_play_phase(),
            parameters=select((1, 2), prompt="选一个"),
        )
        async def choose(self: BoundPlayer, selected: int) -> None:
            del self, selected

    with pytest.raises(ContentError, match=r"annotate selected as a tuple"):
        WrongAnnotation.compile()

    with pytest.raises(ContentError, match="SelectOwnCards or SelectionSpec"):
        annotation_declaration.active(
            offer="非法参数声明",
            when=lambda self: self.is_play_phase(),
            parameters=cast(Any, 7),
        )


def test_group_constraints_narrow_combinations_immutably_not_individual_options() -> None:
    same_remainder = SameBy(lambda value: value % 3)
    assert callable(same_remainder)
    assert same_remainder(()) and same_remainder((4,))
    assert same_remainder((1, 4, 7)) is True
    assert same_remainder((1, 3, 4)) is False
    with pytest.raises(ValueError, match="SameBy key must be callable"):
        SameBy(cast(Any, 3))

    broad = select((1, 4, 7, 2, 5), count=Between(2, 3), prompt="选择同余项", label=str)
    grouped = broad.where_group(same_remainder)
    combined = grouped.where_group(lambda values: sum(values) <= 11)
    assert broad.group_predicates == () and broad.predicates == ()
    assert grouped.group_predicates == (same_remainder,)
    assert len(combined.group_predicates) == 2
    assert combined.count == broad.count and combined.source == broad.source
    assert combined.where(lambda value: value != 2).group_predicates == combined.group_predicates
    with pytest.raises(FrozenInstanceError):
        cast(Any, broad).group_predicates = (same_remainder,)
    with pytest.raises(ValueError, match="group filter must be callable"):
        broad.where_group(cast(Any, "same suit"))


def test_runtime_relation_accepts_only_tuple_satisfying_same_by() -> None:
    skill = SkillId("test.selection.relation_valid")
    chosen_values: list[tuple[int, ...] | None] = []

    def choose(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        del observation
        assert request.context.reason == f"{skill}/same"
        assert view.kind == "subset" and (view.minimum, view.maximum) == (2, 3)
        # Tuple constraints deliberately do not prune individual options in this
        # slice: every candidate is shown, while invalid combinations are rejected.
        assert [option.label for option in view.options] == ["1", "4", "7", "2", "5"]
        return Selection("list", items=(pick(view.options[0].handle), pick(view.options[1].handle)))

    dec = Skill("同余关系探针", id=skill)

    class RelationProbe(General):
        id = "test.selection.relation_valid_owner"
        name = "selection-relation-valid"
        faction = "test"
        max_health = 4

        declaration = dec

        @dec.active(offer="选择同余的两项", when=lambda self: self.is_play_phase())
        async def pick_same(self: BoundPlayer) -> None:
            chosen_values.append(
                await self.select(
                    select(
                        (1, 4, 7, 2, 5),
                        count=Between(2, 3),
                        prompt="选择同余项",
                        label=str,
                        key="same",
                    ).where_group(SameBy(lambda value: value % 3))
                )
            )

    runtime, rules, recorder = build_runtime(
        generals=("selection-relation-valid", "selection-bystander"),
        cards=_cards(),
        bundle=_bundle(RelationProbe, _Bystander),
        policies={P1: ScriptedPolicy(choose), P2: ScriptedPolicy(choose)},
    )
    enter_play(runtime, 1)
    offer = _active_offers(runtime, rules, skill)[0]
    before = runtime.state.snapshot()
    drive(runtime, execute_action(runtime, rules, P1, offer))

    assert chosen_values == [(1, 4)] and runtime.state.snapshot() == before
    stages = [record for record in recorder.records if isinstance(record, InvocationRecord)]
    assert [record.status for record in stages] == ["committed", "started", "completed"]
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert len(decisions) == 1 and decisions[0].accepted
    assert decisions[0].context == f"{skill}/same" and decisions[0].source_skill == skill
    assert decisions[0].invocation_id == stages[0].invocation_id


def test_runtime_relation_rejects_invalid_combination_through_existing_decision_engine() -> None:
    skill = SkillId("test.selection.relation_invalid")
    chosen_values: list[tuple[int, ...] | None] = []

    def choose(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        del observation, request
        assert [option.label for option in view.options] == ["1", "4", "7", "2", "5"]
        return Selection("list", items=(pick(view.options[0].handle), pick(view.options[3].handle)))

    dec = Skill("非法关系组合探针", id=skill)

    class RelationProbe(General):
        id = "test.selection.relation_invalid_owner"
        name = "selection-relation-invalid"
        faction = "test"
        max_health = 4

        declaration = dec

        @dec.active(offer="选择同余的两项", when=lambda self: self.is_play_phase())
        async def pick_same(self: BoundPlayer) -> None:
            chosen_values.append(
                await self.select(
                    select(
                        (1, 4, 7, 2, 5),
                        count=Between(2, 3),
                        prompt="选择同余项",
                        label=str,
                        key="same",
                    ).where_group(SameBy(lambda value: value % 3))
                )
            )

    runtime, rules, recorder = build_runtime(
        generals=("selection-relation-invalid", "selection-bystander"),
        cards=_cards(),
        hands={1: (1, 2, 3)},
        bundle=_bundle(RelationProbe, _Bystander),
        policies={P1: ScriptedPolicy(choose), P2: ScriptedPolicy(choose)},
    )
    enter_play(runtime, 1)
    offer = _active_offers(runtime, rules, skill)[0]
    before = runtime.state.snapshot()
    with pytest.raises(DecisionRejectedError, match="does not satisfy a declared relation"):
        drive(runtime, execute_action(runtime, rules, P1, offer))

    assert chosen_values == [] and runtime.state.snapshot() == before
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert len(decisions) == 1 and not decisions[0].accepted
    assert decisions[0].rejection_reason is not None
    assert "does not satisfy a declared relation" in decisions[0].rejection_reason
    assert decisions[0].source_skill == skill
    stages = [record for record in recorder.records if isinstance(record, InvocationRecord)]
    assert [record.status for record in stages] == ["committed", "started", "failed"]
    assert decisions[0].invocation_id == stages[0].invocation_id
    assert all(record.invocation_id == stages[0].invocation_id for record in stages)


def test_precommit_relation_uses_lazy_readonly_values_and_invalid_answer_never_consumes_limit() -> (
    None
):
    skill = SkillId("test.selection.relation_precommit")
    received: list[tuple[tuple[int, str], ...]] = []
    answers = iter(((0, 1), (1, 2)))

    def choose(observation: Observation, request: DecisionRequest, view: ChoiceView) -> Selection:
        del observation
        assert request.context.reason == f"{skill}/suits"
        assert request.context.invocation_id is None
        assert view.kind == "subset" and (view.prompt, view.minimum, view.maximum) == (
            "选择两张同花色值",
            2,
            2,
        )
        assert [option.label for option in view.options] == ["spade", "heart", "heart"]
        indices = next(answers)
        return Selection("list", items=tuple(pick(view.options[index].handle) for index in indices))

    dec = Skill("预选关系探针", id=skill)

    class RelationPrecommit(General):
        id = "test.selection.relation_precommit_owner"
        name = "selection-relation-precommit"
        faction = "test"
        max_health = 4

        declaration = dec

        @dec.active(
            offer="预选两张同花色值",
            when=lambda self: self.is_play_phase(),
            parameters=select(
                lambda owner: tuple((int(card), str(owner.card(card).suit)) for card in owner.hand),
                count=Exactly(2),
                prompt="选择两张同花色值",
                label=lambda candidate: candidate[1],
                key="suits",
            ).where_group(SameBy(lambda candidate: candidate[1])),
            limit=OncePerTurn(),
        )
        async def pick_pair(self: BoundPlayer, selected: tuple[tuple[int, str], ...]) -> None:
            received.append(selected)

    runtime, rules, recorder = build_runtime(
        generals=("selection-relation-precommit", "selection-bystander"),
        cards=_cards(),
        hands={1: (1, 2, 3), 2: (4, 5, 6)},
        bundle=_bundle(RelationPrecommit, _Bystander),
        policies={P1: ScriptedPolicy(choose), P2: ScriptedPolicy(choose)},
    )
    enter_play(runtime, 1)
    offer = _active_offers(runtime, rules, skill)[0]
    before = runtime.state.snapshot()

    # Different suits are rejected by the decoder before commit or charging.
    with pytest.raises(DecisionRejectedError, match="does not satisfy a declared relation"):
        drive(runtime, execute_action(runtime, rules, P1, offer))
    assert received == [] and runtime.state.snapshot() == before
    assert runtime.counter(P1, offer.instance, ONCE_PER_TURN_COUNTER) == 0
    assert not [record for record in recorder.records if isinstance(record, InvocationRecord)]
    first_decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert len(first_decisions) == 1 and not first_decisions[0].accepted
    assert first_decisions[0].source_skill == skill and first_decisions[0].invocation_id is None
    assert len(_active_offers(runtime, rules, skill)) == 1

    # Same-suit values now pass the same relation, then commit and charge once.
    drive(runtime, execute_action(runtime, rules, P1, offer))
    assert received == [((2, "heart"), (3, "heart"))]
    assert runtime.state.snapshot()["players"] == before["players"]
    assert runtime.counter(P1, offer.instance, ONCE_PER_TURN_COUNTER) == 1
    stages = [record for record in recorder.records if isinstance(record, InvocationRecord)]
    assert [record.status for record in stages] == ["committed", "started", "completed"]
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert len(decisions) == 2 and decisions[1].accepted and decisions[1].invocation_id is None
    assert decisions[1].source_skill == skill
    assert _active_offers(runtime, rules, skill) == []
