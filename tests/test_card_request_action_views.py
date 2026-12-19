"""Structured commit views on physical and converted CardRequest offers."""

from __future__ import annotations

import json
from typing import Any

from sgs.contracts.action import ActionView
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import (
    CardOperation,
    CardRequest,
    ResponsePurpose,
    RuleContext,
    request_card,
)
from sgs.rules.standard_military.basic import SLASH
from sgs.trace.serde import record_from_dict, record_to_dict
from tests.helpers import ScriptedPolicy, build_runtime, drive

P1, P2 = PlayerId(1), PlayerId(2)


def _request(**overrides: Any) -> CardRequest:
    values: dict[str, Any] = {
        "player": P1,
        "names": frozenset({"桃"}),
        "operation": CardOperation.USE,
        "prompt": "是否使用【桃】？",
        "options_prompt": "选择要使用的牌",
        "label_prefix": "使用",
        "reason": "test/card-request-action-view",
    }
    values.update(overrides)
    return CardRequest(**values)


def _capture_first(
    seen: list[ChoiceView],
) -> ScriptedPolicy:
    def choose(
        _observation: Observation, _request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        seen.append(choice)
        inner = choice.children[0]
        return Selection("some", items=(pick(inner.options[0].handle),))

    return ScriptedPolicy(choose)


def test_physical_card_request_option_has_structured_commit_view_and_trace_roundtrip() -> None:
    seen: list[ChoiceView] = []
    runtime, _rules, recorder = build_runtime(
        generals=("关羽", "张飞"),
        policies={P1: _capture_first(seen)},
    )
    state = runtime.state
    peach = next(
        card for card in state.cards.values() if card.name == "桃" and card.suit == "heart"
    )
    state.move_cards((peach.id,), ZoneRef(ZoneKind.HAND, P1))
    request = _request(
        purpose=ResponsePurpose.DYING_RESCUE,
        beneficiary=P1,
    )

    committed = drive(runtime, request_card(RuleContext.wrap(runtime), request))

    assert committed is not None and committed.logical.name == "桃"
    assert len(seen) == 1 and seen[0].kind == "optional"
    inner = seen[0].children[0]
    assert inner.kind == "options" and len(inner.options) == 1
    assert inner.options[0].action == ActionView(
        "commit_card",
        (
            ("player", int(P1)),
            ("name", "桃"),
            ("operation", "use"),
            ("material_count", 1),
            (
                "materials",
                [
                    {
                        "id": int(peach.id),
                        "name": "桃",
                        "suit": "heart",
                        "rank": peach.rank,
                        "zone": "hand",
                    }
                ],
            ),
            ("virtual", False),
            ("source_skill", None),
            ("source_instance", None),
            ("purpose", "dying_rescue"),
            ("beneficiary", int(P1)),
        ),
    )
    [decision] = [item for item in recorder.records if isinstance(item, DecisionRecord)]
    raw = json.loads(json.dumps(record_to_dict(decision)))
    assert record_from_dict(raw) == decision


def test_converted_card_request_option_has_skill_material_and_purpose_semantics() -> None:
    seen: list[ChoiceView] = []
    runtime, _rules, _recorder = build_runtime(
        generals=("关羽", "张飞"),
        policies={P1: _capture_first(seen)},
    )
    state = runtime.state
    red_evade = next(
        card
        for card in state.cards.values()
        if card.name == "闪" and card.suit in {"heart", "diamond"}
    )
    state.move_cards((red_evade.id,), ZoneRef(ZoneKind.HAND, P1))
    request = _request(
        names=frozenset({SLASH}),
        operation=CardOperation.PLAY,
        purpose=ResponsePurpose.SLASH_PLAY,
        beneficiary=P2,
    )

    committed = drive(runtime, request_card(RuleContext.wrap(runtime), request))

    assert committed is not None and committed.logical.name == SLASH
    assert committed.logical.virtual and committed.logical.source_skill is not None
    [option] = seen[0].children[0].options
    view = option.action
    assert view is not None and view.kind == "commit_card"
    assert view.get("name") == SLASH
    assert view.get("operation") == "play"
    assert view.get("material_count") == 1
    assert view.get("materials") == [
        {
            "id": int(red_evade.id),
            "name": "闪",
            "suit": red_evade.suit,
            "rank": red_evade.rank,
            "zone": "hand",
        }
    ]
    assert view.get("virtual") is True
    assert view.get("source_skill") == str(committed.logical.source_skill)
    assert view.get("source_instance") == committed.logical.source_instance
    assert view.get("purpose") == "slash_play"
    assert view.get("beneficiary") == int(P2)
