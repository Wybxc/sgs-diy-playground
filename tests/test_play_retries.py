"""A failed voluntary offer remains legal. Only its visible policy rank changes."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from sgs.contracts.action import ActionView, UseActiveActionView
from sgs.contracts.choice import ChoiceView, OptionView, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import Observation, PublicEvent
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.simulation.policy_experiment import summarize_policy_telemetry
from sgs.simulation.production import DevelopmentConfig, run_development_game
from sgs.strategy.policies import CognitiveStructuredPolicy, StructuredDevelopmentPolicy
from sgs.strategy.sdk.policy import run_policy
from tests.test_structured_policy import P1, P2, _observation, _request


def _menu(order: int, *instances: int) -> ChoiceView:
    return ChoiceView(
        "options",
        f"menu {order}",
        options=(
            OptionView(f"stop-{order}", "same", action=ActionView("end_play", (("player", 1),))),
            *(
                OptionView(
                    f"offer-{order}-{instance}",
                    "same",
                    action=UseActiveActionView(
                        player=1, skill="test.any", instance=instance, offer_key="chosen"
                    ),
                )
                for instance in instances
            ),
        ),
    )


def _choose(policy: StructuredDevelopmentPolicy, view: Observation, n: int, *instances: int):
    request = _request()
    request = replace(request, context=replace(request.context, decision_id=n))
    return run_policy(policy, view, request, _menu(n, *instances))


@pytest.mark.parametrize("kind", [StructuredDevelopmentPolicy, CognitiveStructuredPolicy])
def test_distinct_grants_can_each_try_and_nested_decisions_dont_clear_memory(kind) -> None:
    policy = kind()
    view = _observation()
    assert _choose(policy, view, 1, 8, 9) == pick("offer-1-8")
    inner = ChoiceView("options", "", options=(OptionView("cost", "same"),))
    assert run_policy(policy, view, _request("test.any/cost"), inner) == pick("cost")
    assert _choose(policy, view, 3, 8, 9) == pick("offer-3-9")
    assert _choose(policy, view, 4, 8, 9) == pick("stop-4")
    if isinstance(policy, CognitiveStructuredPolicy):
        last = policy.telemetry.decisions[-1]
        assert last.skipped_retries == (("offer-4-8", 1), ("offer-4-9", 3))
        assert not last.covered and last.fallback == "unchanged_play"
        assert last.score_snapshot is not None and last.score_snapshot.compared_options == 1
    # An explicitly new decision sequence cannot inherit a previous game's attempt.
    assert _choose(policy, view, 1, 8, 9) == pick("offer-1-8")


@pytest.mark.parametrize("change", ["new_offer", "turn", "hand", "event", "observer"])
def test_real_changes_reopen_the_same_ability(change: str) -> None:
    policy = StructuredDevelopmentPolicy()
    before = _observation()
    assert _choose(policy, before, 8, 1) == pick("offer-8-1")
    after = before
    instances: tuple[int, ...] = (1,)
    if change == "new_offer":
        instances = (1, 3)
    elif change == "turn":
        after = replace(before, turn=before.turn + 1)
    elif change == "hand":
        one, two, three = before.players
        after = replace(before, players=(one, replace(two, hand_count=2), three))
    elif change == "event":
        after = replace(before, public_events=(PublicEvent(1, "card.target", P1, (P2,), ""),))
    else:
        after = replace(before, observer=P2, active_player=P2)
    assert _choose(policy, after, 9, *instances) == pick("offer-9-1")


def test_eight_seat_unanswered_use_can_still_be_chosen_but_policy_stops() -> None:
    content = ExtensionLoader().load_paths([Path(__file__).resolve().parents[1] / "generals"])
    policies: dict[PlayerId, CognitiveStructuredPolicy] = {}

    def factory(_game: str, player: PlayerId, _seed: int) -> CognitiveStructuredPolicy:
        policy = policies[player] = CognitiveStructuredPolicy()
        return policy

    config = DevelopmentConfig(
        seed=18,
        policy="structured",
        max_phases=6,
        max_actions=30,
        generals=("刘备", "诸葛亮", "大乔", "夏侯惇", "司马懿", "吕布", "甄姬", "华佗"),
    )
    run = run_development_game(config, factory, content=content)
    trace = run.trace
    assert trace.outcome is not None
    assert trace.outcome["stop_reason"] == "max_phases"  # one turn, never a victory sample
    summary = summarize_policy_telemetry(policies, trace)
    (sample,) = summary["skipped_retries"]
    assert sample["player"] == 1
    decisions = {d.decision_id: d for d in trace.decisions}
    earlier = decisions[sample["attempted_at"]]
    later = decisions[sample["decision_id"]]
    assert earlier.context == later.context == "standard_military.play_action"
    assert earlier.selected is not None and later.selected is not None
    initial = next(o.action for o in earlier.view.options if o.handle == earlier.selected.handle)
    assert isinstance(initial, UseActiveActionView) and initial.skill == "standard.jijiang"
    assert next(o.action for o in later.view.options if o.handle == sample["handle"]) == initial
    actual = next(o.action for o in later.view.options if o.handle == later.selected.handle)
    assert actual is not None and actual.kind == "end_play"
    assert summary["trace_decision_links"]["selection_mismatches"] == 0
    assert run_development_game(config, factory, content=content, replay=trace).trace == trace
