"""One declaration feeds real active execution and the policy-visible menu."""

from __future__ import annotations

import json
from dataclasses import replace
from typing import Any, cast

import pytest

from generals.huang_gai import KUROU, HuangGai
from sgs.contracts.action import ActionView, SelfResourceStep, UseActiveActionView
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import EventRecord, InvocationRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.authoring import General, OncePerPhase, Skill, draw, lose_health
from sgs.rules.domain import RuleViolation
from sgs.rules.outcome import GameDraw
from sgs.rules.sdk import ContentError, RuleBook
from sgs.rules.standard_military.actions import (
    UseActive,
    describe_play_action_view,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.observation import build_production_observation
from tests.helpers import drive, enter_play
from tests.test_standard_military_basic_rules import _runtime
from tests.test_trigger_limits import _bundle

A, B, C = PlayerId(1), PlayerId(2), PlayerId(3)
RISK = SkillId("test.sequence/risk")


class Original(General):
    id = "test.sequence"
    name = "执炬"
    faction = "test"
    max_health = 4

    risk = Skill("取火", id=RISK)
    light = risk.active_sequence(
        draw(1),
        lose_health(2),
        draw(3),
        key="light",
        when=lambda owner: owner.is_play_phase(),
        limit=OncePerPhase(),
    )


def _game(other: str = "闪"):
    runtime, rules, recorder, _ = _runtime(
        {2: (other,)},
        seats=(1, 2, 3),
        triggers=RuleBook(_bundle(Original, HuangGai)),
    )
    enter_play(runtime, 1)
    return runtime, rules, recorder


def _actions(rules: Any, actor: PlayerId = A) -> list[UseActive]:
    return [
        action
        for action in generate_play_actions(rules, actor).iter_actions()
        if isinstance(action, UseActive)
    ]


def _visible(rules: Any, action: UseActive) -> UseActiveActionView:
    desc = describe_play_action_view(rules, action)
    assert isinstance(desc, UseActiveActionView)
    return desc


def test_granted_sequence_orders_atomic_effects_and_charges_once_per_grant() -> None:
    runtime, rules, recorder = _game()
    first = runtime.grant_skill(A, RISK)
    second = runtime.grant_skill(A, RISK)
    offers = {a.instance: a for a in _actions(rules)}
    assert set(offers) == {first, second}
    action = offers[second]
    desc = _visible(rules, action)
    assert desc.steps == (draw(1), lose_health(2), draw(3))
    assert desc.instance == second and desc.player == A and desc.offer_key == "light"
    assert runtime.player(A).health == 4 and not runtime.state.hand(A)
    drive(runtime, execute_play_action(rules, A, action))
    assert runtime.player(A).health == 2 and len(runtime.state.hand(A)) == 4
    assert _actions(rules) == [offers[first]]
    events = [
        e
        for e in recorder.ordered()
        if isinstance(e, EventRecord) and e.timing in ("health.changed", "cards_drawn")
    ]
    assert [e.timing for e in events] == ["cards_drawn", "health.changed", "cards_drawn"]
    assert all(e.source_skill == RISK and e.actor == A for e in events)
    assert events[1].payload["health_delta"] == -2
    assert len({e.invocation_id for e in events}) == 1
    with pytest.raises(RuleViolation, match="no longer legal"):
        drive(runtime, execute_play_action(rules, A, action))


def test_public_steps_do_not_predict_a_private_rescue_or_reveal_other_hands() -> None:
    projected = []
    for card, alive in (("桃", True), ("闪", False)):
        runtime, rules, recorder = _game(card)
        runtime.grant_skill(A, KUROU)
        runtime.player(A).health = 1
        (action,) = _actions(rules)
        desc = _visible(rules, action)
        projected.append((build_production_observation(runtime, A), desc))
        assert desc.steps == (lose_health(1), draw(2))
        assert action.offer.label == "苦肉：失去1点体力，然后摸两张牌"
        drive(runtime, execute_play_action(rules, A, action))
        assert runtime.player(A).alive is alive
        assert len(runtime.state.hand(A)) == (2 if alive else 0)
        invocations = [
            e for e in recorder.ordered() if isinstance(e, InvocationRecord) and e.skill == KUROU
        ]
        assert [r.status for r in invocations] == ["committed", "started", "completed"]
    assert projected[0] == projected[1]


def test_swapping_cost_steps_or_reusing_a_revoked_grant_cannot_execute() -> None:
    runtime, rules, _ = _game()
    grant = runtime.grant_skill(A, KUROU)
    (original,) = _actions(rules)
    for changes in ((draw(2),), tuple(reversed(original.offer.steps)), ()):
        bad = replace(original, offer=replace(original.offer, steps=changes))
        with pytest.raises(RuleViolation, match="no longer legal"):
            drive(runtime, execute_play_action(rules, A, bad))
    runtime.revoke_skill(A, grant, reason="expired")
    runtime.grant_skill(A, KUROU)
    with pytest.raises(RuleViolation, match="no longer legal"):
        drive(runtime, execute_play_action(rules, A, original))
    assert runtime.player(A).health == 4 and not runtime.state.hand(A)


def test_outer_sequence_cannot_charge_health_after_terminal_draw() -> None:
    runtime, rules, recorder = _game()
    runtime.grant_skill(A, RISK)
    deck = runtime.state.cards_in(ZoneRef(ZoneKind.DECK))
    runtime.state.move_cards(deck, ZoneRef(ZoneKind.HAND, C))
    (action,) = _actions(rules)
    assert isinstance(drive(runtime, execute_play_action(rules, A, action)), GameDraw)
    assert runtime.player(A).health == 4 and not runtime.state.hand(A)
    assert not any(
        isinstance(e, EventRecord) and e.timing == "health.changed" for e in recorder.records
    )


def test_original_and_legacy_views_round_trip_without_mutable_aliases() -> None:
    legacy = UseActiveActionView(player=1, skill="test", instance=9, offer_key="a")
    assert "steps" not in dict(legacy.parameters)
    modern = UseActiveActionView(
        player=1, skill="test", instance=9, offer_key="a", steps=(draw(1),)
    )
    for view in (legacy, modern):
        assert ActionView.from_dict(json.loads(json.dumps(view.to_dict()))) == view
    external = cast(Any, modern.to_dict())
    external["parameters"]["steps"][0]["amount"] = 99
    assert modern.steps == (draw(1),)
    assert modern.get("steps") == [{"kind": "draw_cards", "amount": 1}]


@pytest.mark.parametrize(
    "steps",
    [
        None,
        [],
        "none",
        [1],
        [{"kind": "lose_health", "amount": 1, "hidden": 42}],
        [{"kind": "not_known", "amount": 1}],
        [{"kind": "draw_cards", "amount": True}],
    ],
)
def test_action_reader_rejects_ambiguous_or_private_step_payloads(steps: Any) -> None:
    view = UseActiveActionView(player=1, skill="test", instance=9, offer_key="a")
    data = cast(Any, view.to_dict())
    data["parameters"]["steps"] = steps
    with pytest.raises(ValueError):
        ActionView.from_dict(data)


def test_sequence_declaration_checks_names_amounts_and_position() -> None:
    skill = Skill("火")
    with pytest.raises(ContentError, match=r"火.*step 2"):
        skill.active_sequence(draw(1), cast(Any, "draw"), key="a", when=lambda _: True)
    with pytest.raises(ContentError, match=r"火.*key"):
        skill.active_sequence(draw(1), key="", when=lambda _: True)
    with pytest.raises(ContentError, match=r"火.*at least one"):
        skill.active_sequence(key="a", when=lambda _: True)
    for value in (0, -1, True, 2.0):
        with pytest.raises(ValueError, match="positive"):
            draw(cast(Any, value))
    with pytest.raises(ValueError, match="unknown"):
        SelfResourceStep(cast(Any, "bad"), 1)
