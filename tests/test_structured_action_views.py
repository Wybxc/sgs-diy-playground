"""Structured policy-visible semantics for production play-action choices."""

from __future__ import annotations

import json

from generals.sun_quan import ZHIHENG, SunQuan
from sgs.contracts.action import ActionView
from sgs.contracts.choice import ChoiceView, Options, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord
from sgs.engine.state import SkillGrant
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.actions import (
    EndPlay,
    UseActive,
    action_choice_options,
    generate_play_actions,
)
from sgs.rules.standard_military.basic import PEACH, SLASH, WINE
from sgs.rules.standard_military.equipment import BAGUA
from sgs.rules.standard_military.loop import PLAY_ACTION_REASON
from sgs.rules.standard_military.usage import RecastRequest, UseCardRequest
from sgs.trace.serde import record_from_dict, record_to_dict
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2 = PlayerId(1), PlayerId(2)


def _book(*generals: type[object]) -> RuleBook:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.structured-action-views",
        version="1",
        generals=generals,
    )
    registry.install(package, digest="d" * 64)
    return RuleBook(registry.resolve())


def test_play_action_choices_include_structured_views_for_every_card_action() -> None:
    runtime, rules, _recorder, ids = _runtime(
        {1: (SLASH, WINE, PEACH, BAGUA), 2: ()},
        seats=(1, 2),
    )
    state = runtime.state
    state.players[P1].health = 3
    slash, wine, peach, bagua = ids[1]
    enter_play(runtime, P1, 1)
    space = generate_play_actions(rules, P1)
    options = action_choice_options(rules, space)

    assert len(options) == len(space)
    by_action = {option.value: option for option in options}
    assert all(option.action is not None for option in options)
    assert by_action[EndPlay(P1)].action == ActionView(
        "end_play",
        (("player", int(P1)),),
    )

    slash_request = next(
        action
        for action in space
        if isinstance(action, UseCardRequest) and action.materials == (slash,)
    )
    slash_view = by_action[slash_request].action
    assert slash_view == ActionView(
        "use_card",
        (
            ("user", int(P1)),
            ("name", SLASH),
            ("operation", "use"),
            (
                "materials",
                [
                    {
                        "id": int(slash),
                        "name": SLASH,
                        "suit": state.cards[slash].suit,
                        "rank": state.cards[slash].rank,
                        "zone": "hand",
                    }
                ],
            ),
            ("targets", [int(P2)]),
            ("selections", []),
            ("source_skill", None),
            ("source_instance", None),
            ("waivers", []),
        ),
    )
    assert slash_view is not None and slash_view.get("name") == state.cards[slash].name

    wine_request = next(
        action
        for action in space
        if isinstance(action, UseCardRequest) and action.materials == (wine,)
    )
    peach_request = next(
        action
        for action in space
        if isinstance(action, UseCardRequest) and action.materials == (peach,)
    )
    equip_request = next(
        action
        for action in space
        if isinstance(action, UseCardRequest) and action.materials == (bagua,)
    )
    # Semantics come from action fields, not localized prompt or label text.
    wine_view = by_action[wine_request].action
    peach_view = by_action[peach_request].action
    equip_view = by_action[equip_request].action
    assert wine_view is not None and wine_view.get("targets") == [int(P1)]
    assert peach_view is not None and peach_view.get("targets") == [int(P1)]
    assert equip_view is not None
    assert equip_view.get("materials") == [
        {
            "id": int(bagua),
            "name": BAGUA,
            "suit": state.cards[bagua].suit,
            "rank": state.cards[bagua].rank,
            "zone": "hand",
        }
    ]


def test_play_action_views_cover_recast_and_active_skill_semantics() -> None:
    runtime, rules, _recorder, _ids = _runtime(
        {1: ("铁索连环", PEACH), 2: ()},
        seats=(1, 2),
        triggers=_book(SunQuan),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, ZHIHENG))
    enter_play(runtime, P1, 1)
    space = generate_play_actions(rules, P1)
    options = action_choice_options(rules, space)
    by_action = {option.value: option for option in options}

    recast = next(action for action in space if isinstance(action, RecastRequest))
    active = next(action for action in space if isinstance(action, UseActive))
    recast_view = by_action[recast].action
    active_view = by_action[active].action

    assert recast_view is not None
    assert recast_view.kind == "recast_card"
    assert recast_view.get("user") == int(P1)
    assert recast_view.get("name") == "铁索连环"
    materials = recast_view.get("materials")
    assert isinstance(materials, list) and materials[0]["zone"] == "hand"
    assert active_view == ActionView(
        "use_active",
        (
            ("player", int(P1)),
            ("skill", str(ZHIHENG)),
            ("instance", 1),
            ("offer_key", active.offer.key),
        ),
    )


def test_decision_trace_preserves_structured_play_action_views() -> None:
    captured: list[ChoiceView] = []

    def choose_end(
        _observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert request.context.reason == PLAY_ACTION_REASON
        captured.append(view)
        end = next(option for option in view.options if option.action is not None)
        assert isinstance(end.action, ActionView)
        assert end.action.kind == "end_play"
        assert end.action.get("player") == int(P1)
        return pick(end.handle)

    runtime, rules, recorder, _ids = _runtime(
        {1: (SLASH,), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(choose_end)},
    )
    enter_play(runtime, P1, 1)
    space = generate_play_actions(rules, P1)

    chosen = drive(
        runtime,
        runtime.choose(
            P1,
            Options("请选择出牌阶段行动", action_choice_options(rules, space)),
            reason=PLAY_ACTION_REASON,
        ),
    )

    assert chosen == EndPlay(P1)
    [decision] = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert decision.view == captured[0]
    assert all(option.action is not None for option in decision.view.options)
    raw = json.loads(json.dumps(record_to_dict(decision)))
    assert record_from_dict(raw) == decision
