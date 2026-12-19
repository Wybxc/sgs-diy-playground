"""Public and opaque selection constraints, availability, and policy behavior."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from sgs.contracts.choice import (
    ChoiceView,
    SamePropertyConstraint,
    Selection,
)
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, InvocationRecord
from sgs.effects import ChoiceUnavailableError
from sgs.engine.state import GameState, PlayerState, SkillGrant
from sgs.rules.authoring import (
    AtLeast,
    Between,
    BoundPlayer,
    Exactly,
    General,
    RuleViolation,
    SameBy,
    Skill,
    select,
    select_cards,
)
from sgs.rules.domain.selection import selection_available
from sgs.rules.fixture.rules import execute_action
from sgs.strategy.policies import StructuredDevelopmentPolicy, UniformPolicy
from sgs.strategy.sdk.policy import Policy
from sgs.trace.serde import view_from_dict, view_to_dict
from tests.helpers import ScriptedPolicy, build_runtime, drive, enter_play
from tests.test_selection_spec import _active_offers, _bundle, _Bystander, _cards

P1 = PlayerId(1)


def _same_remainder(value: int) -> int:
    return value % 3


class _CapturingPolicy:
    policy_id = "capturing-test"
    version = "1"

    def __init__(self, delegate: Policy, seen: list[ChoiceView]) -> None:
        self._delegate = delegate
        self._seen = seen

    async def decide(
        self, observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        self._seen.append(choice)
        return await self._delegate.decide(observation, request, choice)


def _run_single_selection(
    policy_factory: Callable[[], Policy],
    *,
    spec_factory: Callable[[BoundPlayer], Any],
    hand: tuple[int, ...] = (1, 2, 3, 4, 5),
    skill_id: str,
) -> tuple[list[ChoiceView], list[tuple[Any, ...] | None], list[Any]]:
    skill = SkillId(skill_id)
    declaration = Skill("约束选择探针", id=skill)
    received: list[tuple[Any, ...] | None] = []

    class Probe(General):
        id = f"{skill_id}.owner"
        name = skill_id
        faction = "test"
        max_health = 4

        declared = declaration

        @declaration.active(offer="约束选择", when=lambda self: self.is_play_phase())
        async def pick(self: BoundPlayer) -> None:
            received.append(await self.select(spec_factory(self)))

    seen: list[ChoiceView] = []
    runtime, rules, recorder = build_runtime(
        generals=(skill_id, "selection-bystander"),
        cards=_cards(),
        hands={1: hand},
        bundle=_bundle(Probe, _Bystander),
        policies={P1: _CapturingPolicy(policy_factory(), seen)},
    )
    enter_play(runtime, 1)
    offer = _active_offers(runtime, rules, skill)[0]
    drive(runtime, execute_action(runtime, rules, P1, offer))
    return seen, received, list(recorder.records)


def test_public_same_suit_constraint_is_serialized_visible_and_satisfied_by_both_policies() -> None:
    for policy_factory in (
        lambda: UniformPolicy(17),
        StructuredDevelopmentPolicy,
    ):
        seen, received, records = _run_single_selection(
            policy_factory,
            spec_factory=lambda owner: select_cards(
                owner.hand,
                count=Exactly(2),
                prompt="选择两张同花色手牌",
                key="same_suit",
            ).same_property("suit"),
            skill_id=f"test.selection.public_suit.{policy_factory().policy_id}",
        )

        assert len(seen) == 1
        view = seen[0]
        assert view.kind == "subset" and (view.minimum, view.maximum) == (2, 2)
        assert view.constraints == (SamePropertyConstraint("suit"),)
        assert view.opaque_constraints is False
        assert all(
            [item.name for item in option.properties] == ["name", "suit", "rank"]
            for option in view.options
        )
        assert all("id" not in [item.name for item in option.properties] for option in view.options)
        restored = view_from_dict(view_to_dict(view))
        assert restored == view
        [selected] = received
        assert selected is not None and len(selected) == 2
        state = {card.id: card for card in _cards()}
        # CardIds are private rule-side values; only their visible suits matter.
        assert len({state[card].suit for card in selected}) == 1
        decisions = [record for record in records if isinstance(record, DecisionRecord)]
        assert len(decisions) == 1 and decisions[0].accepted
        assert decisions[0].selected is not None
        assert decisions[0].selected.kind == "list"


def test_opaque_constraint_keeps_predicate_private_and_uses_explicit_legal_completion() -> None:
    for policy_factory in (
        lambda: UniformPolicy(23),
        StructuredDevelopmentPolicy,
    ):
        seen, received, records = _run_single_selection(
            policy_factory,
            spec_factory=lambda _owner: select(
                (1, 4, 7, 2, 5),
                count=Between(2, 3),
                prompt="选择同余项",
                label=str,
                key="same",
            ).where_group(SameBy(_same_remainder)),
            skill_id=f"test.selection.private_relation.{policy_factory().policy_id}",
            hand=(),
        )

        assert len(seen) == 1
        view = seen[0]
        assert view.constraints == ()
        assert view.opaque_constraints is True
        assert all(option.properties == () for option in view.options)
        assert "remainder" not in repr(view)
        assert view_from_dict(view_to_dict(view)) == view
        [selected] = received
        assert selected is not None and 2 <= len(selected) <= 3
        assert len({value % 3 for value in selected}) == 1
        decisions = [record for record in records if isinstance(record, DecisionRecord)]
        assert len(decisions) == 1 and decisions[0].accepted
        assert decisions[0].selected == Selection("legal")


def test_public_and_private_constraints_find_later_legal_completion() -> None:
    for policy_factory in (
        lambda: UniformPolicy(31),
        StructuredDevelopmentPolicy,
    ):
        seen, received, records = _run_single_selection(
            policy_factory,
            spec_factory=lambda _owner: (
                select(
                    (1, 3, 2),
                    count=Exactly(2),
                    prompt="从混合顺序中选择公开同组且私有的两项",
                    label=str,
                    public=lambda value: {"group": "allowed" if value in (1, 2) else "other"},
                    key="public_private",
                )
                .same_property("group")
                .where_group(SameBy(lambda value: value in (1, 2)))
            ),
            skill_id=f"test.selection.public_private.{policy_factory().policy_id}",
            hand=(),
        )

        assert len(seen) == 1
        view = seen[0]
        assert view.constraints == (SamePropertyConstraint("group"),)
        assert view.opaque_constraints is True
        assert [option.label for option in view.options] == ["1", "3", "2"]
        # The first enumerated pair (1, 3) violates the public group. Legal
        # completion must skip it and reach the later valid pair (1, 2).
        [selected] = received
        assert selected is not None and set(selected) == {1, 2}
        decisions = [record for record in records if isinstance(record, DecisionRecord)]
        assert len(decisions) == 1 and decisions[0].accepted
        assert decisions[0].selected == Selection("legal")


def test_multi_stage_public_constraint_choices_have_independent_views_and_decisions() -> None:
    skill = SkillId("test.selection.multi_stage")
    declaration = Skill("两段同花色选择", id=skill)
    received: list[tuple[CardId, ...] | None] = []

    class MultiStage(General):
        id = "test.selection.multi_stage.owner"
        name = "multi-stage"
        faction = "test"
        max_health = 4

        declared = declaration

        @declaration.active(offer="连续两次选择", when=lambda self: self.is_play_phase())
        async def pick(self: BoundPlayer) -> None:
            for key in ("first", "second"):
                received.append(
                    await self.select(
                        select_cards(
                            self.hand,
                            count=Between(1, 2),
                            prompt=f"{key} 同花色选择",
                            key=key,
                        ).same_property("suit")
                    )
                )

    seen: list[ChoiceView] = []
    runtime, rules, recorder = build_runtime(
        generals=("multi-stage", "selection-bystander"),
        cards=_cards(),
        hands={1: (1, 2, 3, 4, 5)},
        bundle=_bundle(MultiStage, _Bystander),
        policies={P1: _CapturingPolicy(StructuredDevelopmentPolicy(), seen)},
    )
    enter_play(runtime, 1)
    offer = _active_offers(runtime, rules, skill)[0]
    drive(runtime, execute_action(runtime, rules, P1, offer))

    assert len(seen) == 2
    assert seen[0].prompt == "first 同花色选择"
    assert seen[1].prompt == "second 同花色选择"
    assert seen[0].options[0].handle != seen[1].options[0].handle
    assert all(view.constraints == (SamePropertyConstraint("suit"),) for view in seen)
    assert all(value is not None and 1 <= len(value) <= 2 for value in received)
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert len(decisions) == 2 and all(record.accepted for record in decisions)
    assert [record.context for record in decisions] == [
        f"{skill}/first",
        f"{skill}/second",
    ]


def _assert_impossible_selection_is_unavailable(spec_factory: Callable[[], Any], tag: str) -> None:
    skill = SkillId(f"test.selection.impossible.{tag}")
    declaration = Skill("无解选择", id=skill)

    class Probe(General):
        id = f"{skill}.owner"
        name = tag
        faction = "test"
        max_health = 4

        declared = declaration

        @declaration.active(
            offer="无解参数选择",
            when=lambda self: self.is_play_phase(),
            parameters=spec_factory(),
        )
        async def precommit(self: BoundPlayer, selected: tuple[Any, ...]) -> None:
            del selected

    def never_called(
        _observation: Observation, _request: DecisionRequest, _view: ChoiceView
    ) -> Selection:
        raise AssertionError("an unsatisfiable selection must not ask the policy")

    runtime, rules, recorder = build_runtime(
        generals=(tag, "selection-bystander"),
        cards=_cards(),
        hands={1: (1, 2, 5)},
        bundle=_bundle(Probe, _Bystander),
        policies={P1: ScriptedPolicy(never_called)},
    )
    enter_play(runtime, 1)
    assert _active_offers(runtime, rules, skill) == []
    assert not [record for record in recorder.records if isinstance(record, DecisionRecord)]


def test_unsatisfiable_public_and_private_constraints_block_offer_before_policy() -> None:
    _assert_impossible_selection_is_unavailable(
        lambda: select_cards(
            (CardId(1), CardId(2), CardId(5)),
            count=Exactly(2),
            prompt="没有同花色两张牌",
            key="none",
        ).same_property("suit"),
        "public",
    )
    _assert_impossible_selection_is_unavailable(
        lambda: select(
            (1, 2, 3),
            count=Exactly(2),
            prompt="没有同余组合",
            key="none",
        ).where_group(SameBy(lambda value: value % 3)),
        "private",
    )


def test_public_constraint_availability_does_not_enumerate_and_private_search_is_bounded() -> None:
    skill = SkillId("test.selection.availability")
    p1 = PlayerId(1)
    state = GameState(
        cards=(),
        players=(PlayerState(p1, "one", 1, 4, 4),),
    )
    state.players[p1].skills.append(SkillGrant(1, skill))

    public_spec = select(
        tuple(range(40)),
        count=AtLeast(10),
        prompt="公开属性分组",
        public=lambda value: {"parity": value % 2},
    ).same_property("parity")
    assert selection_available(
        state,
        actor=p1,
        spec=public_spec,
        skill=skill,
        instance=1,
    )

    private_spec = select(
        tuple(range(20)),
        count=AtLeast(10),
        prompt="不可满足的私有谓词",
    ).where_group(lambda values: False)
    with pytest.raises(ChoiceUnavailableError, match="exceeded 4096 combinations"):
        selection_available(
            state,
            actor=p1,
            spec=private_spec,
            skill=skill,
            instance=1,
        )


def test_in_handler_unsatisfiable_choice_fails_before_decision_record() -> None:
    skill = SkillId("test.selection.inside_impossible")
    declaration = Skill("进入后无解选择", id=skill)

    class InsideImpossible(General):
        id = "test.selection.inside_impossible.owner"
        name = "inside-impossible"
        faction = "test"
        max_health = 4

        declared = declaration

        @declaration.active(offer="进入后请求无解组合", when=lambda self: self.is_play_phase())
        async def pick(self: BoundPlayer) -> None:
            await self.select(
                select(
                    (1, 2, 3),
                    count=Exactly(2),
                    prompt="没有同余组合",
                    key="none",
                ).where_group(SameBy(lambda value: value % 3))
            )

    runtime, rules, recorder = build_runtime(
        generals=("inside-impossible", "selection-bystander"),
        cards=_cards(),
        bundle=_bundle(InsideImpossible, _Bystander),
    )
    enter_play(runtime, 1)
    offer = _active_offers(runtime, rules, skill)[0]
    with pytest.raises(RuleViolation, match=r"cannot offer at least 2 candidate"):
        drive(runtime, execute_action(runtime, rules, P1, offer))
    assert not [record for record in recorder.records if isinstance(record, DecisionRecord)]
    statuses = [
        record.status for record in recorder.records if isinstance(record, InvocationRecord)
    ]
    assert statuses == ["committed", "started", "failed"]
