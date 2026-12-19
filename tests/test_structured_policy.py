"""Structured development policy and development-replay integrity tests."""

from __future__ import annotations

from dataclasses import replace
from typing import Any, cast

import pytest

from sgs.contracts.action import ActionView
from sgs.contracts.choice import ChoiceView, OptionView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import (
    DecisionContext,
    DecisionRequest,
    Observation,
    PlayerView,
    VisibleCard,
)
from sgs.rules.standard_military.loop import PLAY_ACTION_REASON
from sgs.simulation.production import (
    DevelopmentConfig,
    run_development_game,
    structured_policy_factory,
)
from sgs.strategy.policies import StructuredDevelopmentPolicy
from sgs.strategy.sdk.policy import run_policy
from sgs.trace.replay import ReplayMismatch

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)


def _observation(*, p1_hand: tuple[VisibleCard, ...] = ()) -> Observation:
    return Observation(
        observer=P1,
        turn=1,
        phase="play",
        active_player=P1,
        alive=(P1, P2, P3),
        players=(
            PlayerView(P1, "one", 2, 4, True, len(p1_hand), p1_hand),
            PlayerView(P2, "two", 1, 4, True, 1, None),
            PlayerView(P3, "three", 4, 4, True, 1, None),
        ),
    )


def _request(reason: str = PLAY_ACTION_REASON) -> DecisionRequest:
    return DecisionRequest(
        DecisionContext(
            decision_id=1,
            player=P1,
            reason=reason,
            turn=1,
            phase="play",
        ),
        "options",
    )


def _use_card_view(
    name: str,
    *,
    targets: tuple[int, ...],
    materials: list[dict[str, object]] | None = None,
) -> ActionView:
    return ActionView(
        "use_card",
        (
            ("user", int(P1)),
            ("name", name),
            ("operation", "use"),
            ("materials", materials or []),
            ("targets", list(targets)),
            ("selections", []),
            ("source_skill", None),
            ("source_instance", None),
            ("waivers", []),
        ),
    )


def _commit_card_view(
    name: str,
    *,
    purpose: str = "dying_rescue",
    beneficiary: int | None = None,
) -> ActionView:
    return ActionView(
        "commit_card",
        (
            ("player", int(P1)),
            ("name", name),
            ("operation", "use"),
            ("material_count", 1),
            (
                "materials",
                [
                    {
                        "id": 1,
                        "name": name,
                        "suit": "heart",
                        "rank": 1,
                        "zone": "hand",
                    }
                ],
            ),
            ("virtual", False),
            ("source_skill", None),
            ("source_instance", None),
            ("purpose", purpose),
            ("beneficiary", beneficiary),
        ),
    )


def _select_card_view(
    name: str,
    *,
    intent: str,
    visibility: str = "own",
) -> ActionView:
    return ActionView(
        "select_card",
        (
            ("visibility", visibility),
            ("zone", "hand"),
            ("intent", intent),
            ("card", {"name": name, "suit": "heart", "rank": 1}),
        ),
    )


def test_structured_policy_ranks_actions_without_using_labels() -> None:
    choice = ChoiceView(
        "options",
        "任意提示文字",
        options=(
            OptionView(
                "h1",
                "结束出牌",
                action=_use_card_view("桃", targets=(int(P1),)),
            ),
            OptionView(
                "h2",
                "使用桃",
                action=ActionView("end_play", (("player", int(P1)),)),
            ),
            OptionView(
                "h3",
                "使用杀",
                action=_use_card_view("杀", targets=(int(P2),)),
            ),
        ),
    )

    selected = run_policy(StructuredDevelopmentPolicy(), _observation(), _request(), choice)

    assert selected == pick("h1")


def test_structured_policy_selects_weakest_structured_slash_target() -> None:
    choice = ChoiceView(
        "options",
        "选择目标",
        options=(
            OptionView(
                "strong",
                "只受一点威胁的座位",
                action=_use_card_view("杀", targets=(int(P3),)),
            ),
            OptionView(
                "weak",
                "看起来安全的座位",
                action=_use_card_view("杀", targets=(int(P2),)),
            ),
        ),
    )

    selected = run_policy(StructuredDevelopmentPolicy(), _observation(), _request(), choice)

    assert selected == pick("weak")


def test_structured_policy_uses_commit_card_semantics_not_response_labels() -> None:
    choice = ChoiceView(
        "options",
        "选择响应牌",
        options=(
            OptionView(
                "kill",
                "使用桃",
                action=_commit_card_view("杀", purpose="slash_play"),
            ),
            OptionView(
                "heal",
                "使用杀",
                action=_commit_card_view("桃", beneficiary=int(P1)),
            ),
        ),
    )

    selected = run_policy(
        StructuredDevelopmentPolicy(),
        _observation(),
        _request("standard_military.basic/dying_rescue"),
        choice,
    )

    assert selected == pick("heal")


def test_structured_policy_orders_card_choices_by_structured_intent() -> None:
    policy = StructuredDevelopmentPolicy()
    observation = _observation()
    discard = ChoiceView(
        "subset",
        "弃置两张",
        options=(
            OptionView(
                "peach",
                "任意标签一",
                action=_select_card_view("桃", intent="discard"),
            ),
            OptionView(
                "slash",
                "任意标签二",
                action=_select_card_view("杀", intent="discard"),
            ),
            OptionView(
                "evade",
                "任意标签三",
                action=_select_card_view("闪", intent="discard"),
            ),
        ),
        minimum=2,
        maximum=2,
    )
    gain = ChoiceView(
        "options",
        "获得一张",
        options=(
            OptionView(
                "slash",
                "先出现的杀",
                action=_select_card_view("杀", intent="gain", visibility="public"),
            ),
            OptionView(
                "peach",
                "后出现的桃",
                action=_select_card_view("桃", intent="gain", visibility="public"),
            ),
        ),
    )
    reveal = ChoiceView(
        "options",
        "展示一张",
        options=(
            OptionView(
                "peach",
                "任意一",
                action=_select_card_view("桃", intent="reveal"),
            ),
            OptionView(
                "slash",
                "任意二",
                action=_select_card_view("杀", intent="reveal"),
            ),
        ),
    )

    discarded = policy._select(observation, _request(), discard)
    gained = policy._select(observation, _request(), gain)
    revealed = policy._select(observation, _request(), reveal)

    assert discarded == Selection("list", items=(pick("slash"), pick("evade")))
    assert gained == pick("peach")
    assert revealed == pick("slash")


def test_structured_policy_handles_optional_nullify_evade_subset_and_product() -> None:
    policy = StructuredDevelopmentPolicy()
    inner = ChoiceView(
        "options",
        "选择响应牌",
        options=(OptionView("a", "任意甲"), OptionView("b", "任意乙")),
    )
    optional = ChoiceView("optional", "是否响应", children=(inner,))
    observation = _observation()

    nullify = run_policy(
        policy,
        observation,
        _request("standard_military.tricks/nullify"),
        optional,
    )
    evade = run_policy(
        policy,
        observation,
        _request("standard_military.basic/evade"),
        optional,
    )
    subset = ChoiceView(
        "subset",
        "选择两张",
        options=inner.options,
        minimum=2,
        maximum=2,
    )
    product = ChoiceView("product", "组合", children=(subset, optional))

    assert nullify == Selection("none")
    assert evade == Selection("some", items=(pick("a"),))
    assert policy._select(observation, _request(), subset) == Selection(
        "list", items=(pick("a"), pick("b"))
    )
    selected_product = policy._select(observation, _request(), product)
    assert selected_product.kind == "tuple"
    assert selected_product.items[0] == Selection("list", items=(pick("a"), pick("b")))
    assert selected_product.items[1] == Selection("some", items=(pick("a"),))


def test_structured_development_run_is_reproducible_and_replayable() -> None:
    config = DevelopmentConfig(
        seed=41,
        game_id="structured-development",
        max_phases=24,
        policy="structured",
    )

    first = run_development_game(config)
    second = run_development_game(config)

    assert first.status == second.status == "capped"
    assert first.trace.records == second.trace.records
    assert first.trace.final_state == second.trace.final_state
    assert first.trace.outcome is not None and first.trace.outcome["actions_taken"] > 0
    assert all(version == "structured-development@1" for version in first.trace.policies.values())
    play_decisions = [
        record for record in first.trace.decisions if record.context == PLAY_ACTION_REASON
    ]
    assert play_decisions
    assert all(
        option.action is not None for decision in play_decisions for option in decision.view.options
    )
    assert run_development_game(config, replay=first.trace) == first
    assert structured_policy_factory(config.game_id, P1, config.seed).policy_id == (
        "structured-development"
    )


def test_development_replay_rejects_policy_rules_initial_state_and_schema_drift() -> None:
    config = DevelopmentConfig(seed=43, game_id="replay-integrity", max_phases=2)
    trace = run_development_game(config).trace

    mismatches = (
        (
            replace(trace, policies={"1": "different@1"}),
            "policy versions differ",
        ),
        (
            replace(trace, rules_version="different-rules"),
            "rules version differs",
        ),
        (
            replace(trace, initial_state={}),
            "initial state differs",
        ),
        (
            replace(trace, schema_version=trace.schema_version - 1),
            "unsupported trace schema",
        ),
    )
    for tampered, message in mismatches:
        with pytest.raises(ReplayMismatch, match=message):
            run_development_game(config, replay=tampered)


def test_development_config_rejects_unknown_policy() -> None:
    with pytest.raises(ValueError, match="policy"):
        DevelopmentConfig(policy=cast(Any, "unknown"))
