"""Own public steps are a price signal, never an extra legality condition."""

from __future__ import annotations

from dataclasses import replace

import pytest

from sgs.contracts.action import ActionView, SelfResourceStep, UseActiveActionView
from sgs.contracts.choice import ChoiceView, OptionView, pick
from sgs.rules.authoring import draw, lose_health
from sgs.simulation.policy_experiment import summarize_policy_telemetry
from sgs.strategy.policies import CognitiveStructuredPolicy, StructuredDevelopmentPolicy
from sgs.strategy.sdk.policy import run_policy
from sgs.strategy.valuation import PublicResourceModel
from tests.test_structured_policy import P1, _observation, _request


def _active(*steps: SelfResourceStep, player: int = 1) -> UseActiveActionView:
    return UseActiveActionView(
        player=player, skill="example.other", instance=3, offer_key="x", steps=steps
    )


def _menu(*steps: SelfResourceStep) -> ChoiceView:
    return ChoiceView(
        "options",
        "unknown",
        options=(
            OptionView("stop", "equal", action=ActionView("end_play", (("player", 1),))),
            OptionView("risk", "equal", action=_active(*steps)),
        ),
    )


@pytest.mark.parametrize(
    ("hp", "score", "draws", "selected"),
    [
        (4, 15, 2, "risk"),
        (3, 15, 2, "risk"),
        (2, -20, 2, "stop"),
        (1, -150, 0, "stop"),
    ],
)
def test_visible_loss_is_scored_even_for_unchosen_offers(hp, score, draws, selected) -> None:
    view = _observation()
    actor, *others = view.players
    view = replace(view, players=(replace(actor, health=hp), *others))
    menu = _menu(lose_health(1), draw(2))
    for policy in (StructuredDevelopmentPolicy(), CognitiveStructuredPolicy()):
        assert run_policy(policy, view, _request(), menu) == pick(selected)
        assert len(menu.options) == 2
        if isinstance(policy, CognitiveStructuredPolicy):
            rationale = policy.telemetry.decisions[-1]
            assert rationale.covered and rationale.fallback is None
            assert rationale.sources == (PublicResourceModel().source,)
            (row,) = summarize_policy_telemetry({P1: policy})["resource_scores"]
            assert row["handle"] == "risk" and row["decision_id"] == 1
            assert row["draws_before_dying"] == draws
            assert row["resource_score"] == row["total_score"] == score
            assert row["selected"] == (selected == "risk")
            assert row["reaches_dying"] == (hp == 1)


def test_steps_before_possible_dying_count_once_later_benefits_are_not_presumed() -> None:
    view = _observation()  # 2 HP
    model = PublicResourceModel()
    a = model.active_resources(view, _active(draw(2), lose_health(2), draw(100)))
    b = model.active_resources(view, _active(draw(1), draw(1), lose_health(1), lose_health(1)))
    assert a is not None and a == b
    assert (a.draws, a.draw_credit, a.health_cost, a.loss_cost, a.score) == (2, 65, 2, 200, -135)
    pure = model.active_resources(view, _active(draw(1)))
    assert pure is not None and pure.score == 60
    assert model.active_resources(view, _active(lose_health(1), player=2)) is None
    assert model.active_resources(view, _active()) is None


def test_versioned_single_switch_keeps_unpriced_baseline_and_unknown_offer_visible() -> None:
    off = PublicResourceModel(plan_active_resources=False)
    on = PublicResourceModel()
    assert on.source != off.source
    assert off.manifest() | {"plan_active_resources": True} == on.manifest()
    with pytest.raises(TypeError, match="plan_active_resources"):
        PublicResourceModel(plan_active_resources=1)  # ty: ignore[invalid-argument-type]
    for model, menu in (
        (off, _menu(lose_health(2), draw(1))),
        (None, _menu(lose_health(2))),
        (on, _menu()),
    ):
        policy = CognitiveStructuredPolicy(resource_model=model)
        assert run_policy(policy, _observation(), _request(), menu) == pick("risk")
        evidence = policy.telemetry.decisions[-1]
        assert not evidence.covered and evidence.fallback == "no_cognitive_contribution"
        assert not evidence.resource_scores
