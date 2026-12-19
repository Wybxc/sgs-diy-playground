"""Quantitative policy-side option scores kept separate from rule trace facts."""

from __future__ import annotations

import json

from sgs.contracts.action import CommitCardActionView, UseCardActionView
from sgs.contracts.choice import ChoiceView, OptionView, Selection, legal_selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import (
    DecisionContext,
    DecisionRequest,
    Observation,
    PlayerView,
)
from sgs.strategy.policies import CognitiveStructuredPolicy, PolicyScoreSnapshot
from sgs.strategy.policies.structured import StructuredDevelopmentPolicy
from sgs.strategy.sdk.policy import run_policy

P1, P2, P3, P4 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4)


def _request(*, reason: str = "standard_military.play_action") -> DecisionRequest:
    return DecisionRequest(
        DecisionContext(1, P1, reason, 1, "play"),
        "options",
    )


def _observation(*, healths: dict[PlayerId, int] | None = None) -> Observation:
    healths = {} if healths is None else healths
    return Observation(
        observer=P1,
        turn=1,
        phase="play",
        active_player=P1,
        alive=(P1, P2, P3, P4),
        players=tuple(
            PlayerView(
                seat,
                f"seat-{int(seat)}",
                healths.get(seat, 4),
                4,
                True,
                0,
                (),
            )
            for seat in (P1, P2, P3, P4)
        ),
    )


def _slash(target: PlayerId) -> UseCardActionView:
    return UseCardActionView(
        user=int(P1),
        name="杀",
        operation="use",
        materials=(),
        targets=(int(target),),
        selections=(),
        source_skill=None,
        source_instance=None,
        waivers=(),
    )


def _target_choice(targets: tuple[PlayerId, ...]) -> ChoiceView:
    return ChoiceView(
        "options",
        "选择目标",
        options=tuple(
            OptionView(f"p{int(target)}", f"目标{int(target)}", action=_slash(target))
            for target in targets
        ),
    )


def test_option_decision_records_selected_runner_up_and_tie_margin() -> None:
    policy = CognitiveStructuredPolicy(resource_model=None)
    observation = _observation(healths={P2: 1})

    selected = run_policy(policy, observation, _request(), _target_choice((P3, P2)))

    assert selected == pick("p2")
    rationale = policy.telemetry.decisions[-1]
    snapshot = rationale.score_snapshot
    assert snapshot == PolicyScoreSnapshot(
        selected_score=102,
        runner_up_score=93,
        score_margin=9,
        compared_options=2,
    )
    assert rationale.to_dict()["score_snapshot"] == {
        "selected_score": 102,
        "runner_up_score": 93,
        "score_margin": 9,
        "compared_options": 2,
    }
    assert (
        json.loads(json.dumps(policy.telemetry.to_dict(), ensure_ascii=False))["decisions"][-1][
            "score_snapshot"
        ]
        == rationale.to_dict()["score_snapshot"]
    )
    base = StructuredDevelopmentPolicy()
    base_selection = run_policy(base, observation, _request(), _target_choice((P3, P2)))
    assert base_selection == selected

    tied = run_policy(policy, observation, _request(), _target_choice((P3, P4)))
    assert tied == pick("p3")
    tie = policy.telemetry.decisions[-1].score_snapshot
    assert tie is not None
    assert tie.selected_score == tie.runner_up_score == 93
    assert tie.score_margin == 0 and tie.compared_options == 2

    single = run_policy(policy, observation, _request(), _target_choice((P3,)))
    assert single == pick("p3")
    only = policy.telemetry.decisions[-1].score_snapshot
    assert only is not None
    assert only.selected_score == 93
    assert only.runner_up_score is None and only.score_margin is None
    assert only.compared_options == 1


def test_optional_response_records_inner_option_margin_while_non_option_choices_do_not() -> None:
    policy = CognitiveStructuredPolicy(resource_model=None)
    observation = _observation(healths={P1: 2})
    response = ChoiceView(
        "optional",
        "是否响应",
        children=(
            ChoiceView(
                "options",
                "选择响应牌",
                options=(
                    OptionView(
                        "slash",
                        "打出杀",
                        action=CommitCardActionView(
                            player=int(P1),
                            name="杀",
                            operation="play",
                            material_count=1,
                            virtual=False,
                            source_skill=None,
                            source_instance=None,
                        ),
                    ),
                    OptionView(
                        "peach",
                        "使用桃",
                        action=CommitCardActionView(
                            player=int(P1),
                            name="桃",
                            operation="use",
                            material_count=1,
                            virtual=False,
                            source_skill=None,
                            source_instance=None,
                        ),
                    ),
                ),
            ),
        ),
    )
    request = DecisionRequest(
        DecisionContext(1, P1, "test/response", 1, "play"),
        "optional",
    )

    selected = run_policy(policy, observation, request, response)

    assert selected == Selection("some", items=(pick("peach"),))
    snapshot = policy.telemetry.decisions[-1].score_snapshot
    assert snapshot is not None
    assert snapshot.selected_score == 125
    assert snapshot.runner_up_score == 85
    assert snapshot.score_margin == 40 and snapshot.compared_options == 2

    subset = ChoiceView(
        "subset",
        "选择弃置",
        options=response.children[0].options,
        minimum=1,
        maximum=1,
    )
    run_policy(policy, observation, _request(), subset)
    assert policy.telemetry.decisions[-1].score_snapshot is None

    opaque = ChoiceView(
        "options",
        "约束选项",
        options=response.children[0].options,
        opaque_constraints=True,
    )
    assert run_policy(policy, observation, _request(), opaque) == legal_selection()
    assert policy.telemetry.decisions[-1].score_snapshot is None
