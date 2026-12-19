"""Structured semantics for concrete card-selection choices in production rules."""

from __future__ import annotations

from sgs.contracts.action import ActionView
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import RuleContext
from sgs.rules.standard_military.basic import EVADE, PEACH, SLASH, WINE
from sgs.rules.standard_military.phases import TurnPhaseRules
from sgs.rules.standard_military.play import TableValidator
from sgs.rules.standard_military.tricks import TrickCardArea, choose_target_area_card
from tests.helpers import ScriptedPolicy, build_runtime, drive
from tests.test_standard_military_basic_rules import _runtime

P1, P2 = PlayerId(1), PlayerId(2)


def test_discard_phase_card_options_carry_own_face_and_discard_intent() -> None:
    seen: list[ChoiceView] = []

    def choose(
        _observation: Observation, _request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        seen.append(choice)
        return Selection(
            "list",
            items=tuple(pick(option.handle) for option in choice.options[: choice.minimum]),
        )

    runtime, rules, _recorder, ids = _runtime(
        {1: (PEACH, SLASH, WINE, EVADE), 2: ()},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(choose)},
    )
    state = runtime.state
    state.players[P1].health = 1
    runtime.set_phase_context(1, P1, "discard")
    TableValidator(runtime, rules.violation).validate()

    outcome = drive(runtime, TurnPhaseRules(runtime).resolve_discard_phase(P1))

    assert len(outcome.discarded) == 3
    assert len(seen) == 1 and seen[0].kind == "subset"
    views = [option.action for option in seen[0].options]
    assert all(view is not None and view.kind == "select_card" for view in views)
    assert all(view is not None and view.get("visibility") == "own" for view in views)
    assert all(view is not None and view.get("zone") == "hand" for view in views)
    assert all(view is not None and view.get("intent") == "discard" for view in views)
    cards: list[dict[str, object]] = []
    for view in views:
        assert view is not None
        card = view.get("card")
        assert isinstance(card, dict)
        cards.append(card)
    assert all("id" not in card for card in cards)
    assert {card["name"] for card in cards} == {PEACH, SLASH, WINE, EVADE}
    assert [view.get("card") for view in views if view is not None] == [
        {
            "name": state.cards[card].name,
            "suit": state.cards[card].suit,
            "rank": state.cards[card].rank,
        }
        for card in ids[1]
    ]


def test_target_area_choice_distinguishes_hidden_hand_from_public_equipment() -> None:
    seen: list[ChoiceView] = []

    def choose_equipment(
        _observation: Observation, _request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        seen.append(choice)
        return pick(choice.options[-1].handle)

    runtime, rules, _recorder, ids = _runtime(
        {1: ("过河拆桥",), 2: ("闪", "八卦阵")},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(choose_equipment)},
    )
    state = runtime.state
    hidden_card, equipment = ids[2]
    state.move_cards((equipment,), ZoneRef(ZoneKind.EQUIPMENT, P2))

    picked = drive(
        runtime,
        choose_target_area_card(
            rules,
            P1,
            P2,
            prompt="请选择目标区域内一张牌",
            reason="test/choose-target-area",
        ),
    )

    assert picked == (equipment, TrickCardArea.EQUIPMENT)
    [view] = seen
    assert len(view.options) == 2
    assert view.options[0].action == ActionView(
        "select_card",
        (
            ("visibility", "hidden"),
            ("zone", "hand"),
            ("intent", "choose"),
            ("card", None),
        ),
    )
    assert view.options[1].action == ActionView(
        "select_card",
        (
            ("visibility", "public"),
            ("zone", "equipment"),
            ("intent", "choose"),
            (
                "card",
                {
                    "name": "八卦阵",
                    "suit": state.cards[equipment].suit,
                    "rank": state.cards[equipment].rank,
                },
            ),
        ),
    )
    assert hidden_card != equipment


def test_author_discard_hand_action_offers_structured_own_hand_choices() -> None:
    seen: list[ChoiceView] = []

    def choose_two(
        _observation: Observation, _request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        seen.append(choice)
        return Selection(
            "list",
            items=tuple(pick(option.handle) for option in reversed(choice.options)),
        )

    runtime, _rules, _recorder = build_runtime(
        generals=("关羽", "张飞"),
        policies={P1: ScriptedPolicy(choose_two)},
    )
    state = runtime.state
    owned = tuple(card.id for card in state.cards.values())[:2]
    state.move_cards(owned, ZoneRef(ZoneKind.HAND, P1))

    discarded = drive(
        runtime,
        RuleContext.wrap(runtime).discard_hand_cards(
            P1,
            count=2,
            prompt="弃置两张手牌",
            reason="test/author-discard",
        ),
    )

    assert set(discarded) == set(owned)
    [view] = seen
    assert view.kind == "subset" and len(view.options) == 2
    assert [option.action for option in view.options] == [
        ActionView(
            "select_card",
            (
                ("visibility", "own"),
                ("zone", "hand"),
                ("intent", "discard"),
                (
                    "card",
                    {
                        "name": state.cards[card].name,
                        "suit": state.cards[card].suit,
                        "rank": state.cards[card].rank,
                    },
                ),
            ),
        )
        for card in owned
    ]
