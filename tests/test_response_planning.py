"""Independent menu enumeration and real consecutive-response decisions."""

from __future__ import annotations

from dataclasses import replace
from itertools import combinations
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from generals.lv_bu import WUSHUANG, LvBu
from sgs.contracts.action import CommitCardActionView, MaterialView, ResponseProgress
from sgs.contracts.choice import ChoiceView, OptionView, Selection, pick
from sgs.contracts.ids import SkillId
from sgs.contracts.trace import DecisionRecord
from sgs.rules.standard_military.basic import EVADE, SLASH
from sgs.rules.standard_military.tricks import DUEL, TrickCardRules
from sgs.strategy.cognition import CognitionContribution, CognitionEstimate, ResponseLikelihoodQuery
from sgs.strategy.policies import BeliefStructuredPolicy, CognitiveStructuredPolicy
from sgs.strategy.response_planning import plan_response_materials
from sgs.strategy.sdk.policy import run_policy
from sgs.strategy.valuation import PublicResourceModel
from tests.helpers import drive, enter_play
from tests.test_public_resource_valuation import _observation, _request
from tests.test_standard_military_basic_rules import _runtime
from tests.test_standard_military_wushuang_rules import P1, P2, _book

FIRST_PAYMENT = ResponseProgress(2, 0)


def _menu(
    costs: list[set[int]],
    progress: ResponseProgress | None = FIRST_PAYMENT,
    *,
    beneficiary: int = 1,
) -> ChoiceView:
    options = tuple(
        OptionView(
            str(i),
            "label unrelated to the response",
            action=CommitCardActionView(
                player=1,
                name="opaque",
                operation="play",
                material_count=len(group),
                materials=tuple(
                    MaterialView(card, "cost", "club", 3, "hand") for card in sorted(group)
                ),
                virtual=True,
                source_skill="test.swap",
                source_instance=1,
                purpose="test.response",
                beneficiary=beneficiary,
                source_player=2,
                response_to="question",
                response_progress=progress,
            ),
        )
        for i, group in enumerate(costs)
    )
    return ChoiceView(
        "optional", "test", children=(ChoiceView("options", "test", options=options),)
    )


@given(
    st.lists(st.sets(st.integers(1, 9), min_size=1, max_size=4), min_size=1, max_size=8),
    st.integers(2, 5),
)
def test_plans_match_independent_exhaustive_material_allocation(
    costs: list[set[int]], needed: int
) -> None:
    plan = plan_response_materials(P1, _menu(costs, ResponseProgress(needed + 1, 1)))
    assert plan is not None
    expected = set()
    for indices in combinations(range(len(costs)), needed):
        if all(costs[i].isdisjoint(costs[j]) for i, j in combinations(indices, 2)):
            expected.update(indices)
    assert {int(o.handle) for o in plan.compatible} == expected


def test_overlapping_conversions_keep_original_handles_and_report_excluded_alternatives() -> None:
    policy = CognitiveStructuredPolicy()
    menu = _menu([{1, 2}, {1}, {2}])
    original = menu.children[0].options
    selected = run_policy(policy, _observation(), _request(), menu)
    assert selected == Selection("some", items=(pick("1"),))
    assert menu.children[0].options == original and len(original) == 3
    rationale = policy.telemetry.decisions[-1]
    assert rationale.response_gate is not None and rationale.response_gate.accepted
    assert dict(rationale.response_gate.payment_counts) == {
        "required": 2,
        "completed": 0,
        "offered": 3,
        "compatible_first": 2,
    }
    assert rationale.score_snapshot is not None and rationale.score_snapshot.compared_options == 2


def test_mixed_or_partial_visibility_abstains_and_authored_preferences_can_pay_anyway() -> None:
    menu = _menu([{7}])
    for unknown in (
        _menu([{7}], None),
        _menu([{7}], ResponseProgress(2, 0, True)),
        _menu([{7}], ResponseProgress(2, 1)),
        _menu([{7}], beneficiary=2),
        _menu([set()]),
        replace(menu, opaque_constraints=True),
        _menu([{i} for i in range(1, 11)], ResponseProgress(10, 0)),
    ):
        assert plan_response_materials(P1, unknown) is None
    assert plan_response_materials(P2, menu) is None
    skill = SkillId("test.reward")
    contribution = CognitionContribution(
        contribution_id="test.partial",
        version="1",
        skill_id=skill,
        evaluate=lambda _, q: (
            CognitionEstimate(0.9, 1.0, "benefit for a single payment")
            if isinstance(q, ResponseLikelihoodQuery)
            and q.response_progress == ResponseProgress(2, 0)
            else None
        ),
    )
    policy = CognitiveStructuredPolicy(contributions=(contribution,))
    assert (
        run_policy(policy, _observation(p1_skills=(str(skill),)), _request(), menu).kind == "some"
    )
    assert policy.telemetry.decisions[-1].sources == ("test.partial@1",)
    assert run_policy(policy, _observation(), _request(), menu) == Selection("none")
    assert run_policy(policy, _observation(p2_hand_count=9), _request(), menu) == Selection("none")


@pytest.mark.parametrize("name", [SLASH, DUEL])
@pytest.mark.parametrize("count", [1, 2])
def test_resource_flag_changes_only_insufficient_self_payments_in_live_windows(
    name: str, count: int
) -> None:
    first_views = []
    models = []
    for enabled in (False, True):
        model = PublicResourceModel(plan_consecutive_responses=enabled)
        models.append(model)
        policy = BeliefStructuredPolicy(resource_model=model)
        seats: dict[Any, Any] = {P2: policy}
        runtime, rules, recorder, ids = _runtime(
            {1: (name,), 2: ((EVADE if name == SLASH else SLASH),) * count},
            triggers=_book(LvBu),
            policies=seats,
        )
        runtime.grant_skill(P1, WUSHUANG)
        enter_play(runtime)
        if name == SLASH:
            drive(runtime, rules.use_slash(P1, ids[1][0], P2))
        else:
            drive(runtime, TrickCardRules(runtime).use_duel(P1, ids[1][0], P2))
        first = next(r for r in recorder.records if isinstance(r, DecisionRecord))
        first_views.append(first.view)
        expected_decline = enabled and count == 1
        assert first.accepted and first.selected is not None
        assert (first.selected.kind == "none") == expected_decline
        gate = policy.telemetry.decisions[0].response_gate
        if expected_decline:
            assert gate and gate.mode == "disjoint_response_materials" and not gate.accepted
            assert gate.to_dict()["payment_counts"]["compatible_first"] == 0
            assert policy.telemetry.decisions[0].score_snapshot is None
        else:
            assert gate is None
        assert len(runtime.state.hand(P2)) == int(expected_decline)
        assert runtime.state.players[P2].health == (3 if count == 1 else 4)
        assert runtime.state.invariant_violations() == []
    assert first_views[0] == first_views[1]
    assert models[0].source != models[1].source
    assert models[0].manifest() | {"plan_consecutive_responses": True} == models[1].manifest()
