"""Production tests for 貂蝉·离间 through the shared material-less card-use path."""

from __future__ import annotations

from typing import Any

import pytest

from generals.diao_chan import LIJIAN, DiaoChan
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, CardUseId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import CARD_TARGET_EVENT, CardUseLedger
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.basic import BasicRuleViolation
from sgs.rules.standard_military.tricks import DUEL
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

P1, P2, P3, P4 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4)


def _book() -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.production-lijian",
            version="1",
            generals=(DiaoChan,),
        ),
        digest="f" * 64,
    )
    return RuleBook(registry.resolve())


def _pick_for_choice(choice: ChoiceView) -> Selection:
    if choice.kind == "subset":
        return Selection("list", items=(pick(choice.options[0].handle),))
    if choice.kind == "optional":
        child = choice.children[0]
        assert child.kind == "options"
        return Selection("some", items=(pick(child.options[0].handle),))
    return pick(choice.options[0].handle)


def _default_chooser(
    _observation: Observation, _request: DecisionRequest, choice: ChoiceView
) -> Selection:
    return _pick_for_choice(choice)


def _runtime(
    hands: dict[int, tuple[str, ...]],
    *,
    seats: tuple[int, ...] = (1, 2, 3),
    genders: dict[int, str] | None = None,
    policies: dict[PlayerId, ScriptedPolicy] | None = None,
    with_skill: bool = True,
) -> tuple[Any, Any, Any, dict[int, list[CardId]]]:
    selected_policies: dict[PlayerId, ScriptedPolicy] = {
        PlayerId(seat): ScriptedPolicy(_default_chooser) for seat in seats
    }
    if policies is not None:
        selected_policies.update(policies)
    runtime, rules, recorder, ids = _basic_runtime(
        hands,
        seats=seats,
        policies=selected_policies,
        triggers=_book(),
    )
    state = runtime.state
    for seat in seats:
        state.players[PlayerId(seat)].gender = "female" if seat == 1 else "male"
    for raw, gender in (genders or {}).items():
        state.players[PlayerId(raw)].gender = gender
    if with_skill:
        state.players[P1].skills.append(SkillGrant(1, LIJIAN))
    return runtime, rules, recorder, ids


def _lijian_actions(rules: Any, player: PlayerId = P1) -> tuple[UseActive, ...]:
    return tuple(
        action
        for action in generate_play_actions(rules, player).iter_actions()
        if isinstance(action, UseActive) and action.skill == LIJIAN
    )


def _lijian_action(rules: Any, player: PlayerId = P1) -> UseActive:
    matches = _lijian_actions(rules, player)
    assert len(matches) == 1
    return matches[0]


def _events(recorder: Any, timing: str | None = None) -> list[EventRecord]:
    return [
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and (timing is None or record.timing == timing)
    ]


def _decisions(recorder: Any) -> list[DecisionRecord]:
    return [record for record in recorder.records if isinstance(record, DecisionRecord)]


def test_lijian_real_play_path_discards_cost_and_causes_materialless_duel() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: ("闪",), 2: ("杀",), 3: ("杀",)},
    )
    state = runtime.state
    cost = ids[1][0]
    p2_slash, p3_slash = ids[2][0], ids[3][0]
    assert all(
        state.cards[card].name != DUEL for player in (P1, P2, P3) for card in state.hand(player)
    )
    enter_play(runtime, 1, 1)

    drive(runtime, execute_play_action(rules, P1, _lijian_action(rules)))

    assert state.hand(P1) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        cost,
        p3_slash,
        p2_slash,
    )
    assert state.players[P2].health == 4
    assert state.players[P3].health == 3
    assert state.invariant_violations() == []
    decisions = _decisions(recorder)
    assert [(record.player, record.context) for record in decisions] == [
        (P1, "standard.lijian/discard"),
        (P1, "standard.lijian/actor"),
        (P1, "standard.lijian/target"),
        (P3, "standard_military.tricks/duel_slash"),
        (P2, "standard_military.tricks/duel_slash"),
    ]
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == LIJIAN
    ]
    assert [record.status for record in invocations] == ["committed", "started", "completed"]
    assert all(record.owner == P1 for record in invocations)
    targets = [
        event for event in _events(recorder, CARD_TARGET_EVENT) if event.payload["name"] == DUEL
    ]
    assert len(targets) == 1
    target_event = targets[0]
    assert target_event.actor == P2 and target_event.targets == (P3,)
    assert target_event.payload == {
        "target": int(P3),
        "user": int(P2),
        "name": DUEL,
        "suit": None,
        "black": False,
        "color": None,
        "color_resolved": True,
        "virtual": True,
        "materials": [],
        "card_use": target_event.payload["card_use"],
        "order": 0,
    }
    ledger = rules.context.card_uses
    assert isinstance(ledger, CardUseLedger)
    generated_use = ledger.use(CardUseId(int(target_event.payload["card_use"])))
    assert generated_use.user == P2
    assert generated_use.targets == (P3,)
    assert generated_use.logical.name == DUEL
    assert generated_use.logical.operation.value == "use"
    assert generated_use.logical.materials == ()
    assert generated_use.logical.generated_by == str(LIJIAN)
    authorization = ledger.generated_use_authorization(generated_use.id)
    assert authorization.user == P2 and authorization.generated_by == str(LIJIAN)
    assert authorization.logical == generated_use.logical
    commitments = _events(recorder, "card_committed")
    assert [(event.actor, event.payload["name"]) for event in commitments] == [
        (P3, "杀"),
        (P2, "杀"),
    ]
    damage = _events(recorder, "damage.after")
    assert len(damage) == 1
    assert damage[0].actor == P2 and damage[0].targets == (P3,)
    assert damage[0].source_card is None
    assert damage[0].payload["source"] == int(P2)
    assert damage[0].payload["target"] == int(P3)
    assert damage[0].payload["card"] is None
    assert damage[0].payload["amount"] == 1
    assert damage[0].payload["nature"] == "normal"
    assert damage[0].invocation_id == invocations[0].invocation_id
    assert rules.context.resolutions.stack == ()


def test_lijian_is_once_per_play_phase_and_offers_again_in_a_new_play_phase() -> None:
    runtime, rules, _recorder, ids = _runtime({1: ("闪", "桃"), 2: (), 3: ()})
    state = runtime.state
    first_cost, second_cost = ids[1]
    enter_play(runtime, 1, 1)
    drive(runtime, execute_play_action(rules, P1, _lijian_action(rules)))
    assert state.players[P3].health == 3
    assert _lijian_actions(rules) == ()
    assert state.hand(P1) == (second_cost,)
    assert first_cost in state.cards_in(ZoneRef(ZoneKind.DISCARD))

    enter_play(runtime, 1, 1)
    drive(runtime, execute_play_action(rules, P1, _lijian_action(rules)))

    assert state.players[P3].health == 2
    assert _lijian_actions(rules) == ()
    assert state.hand(P1) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD))[:2] == (first_cost, second_cost)
    assert state.players[P2].health == 4
    assert state.invariant_violations() == []


def test_lijian_offer_requires_own_play_phase_grant_card_and_two_living_males() -> None:
    runtime, rules, _recorder, _ids = _runtime(
        {1: ("闪",), 2: (), 3: ()},
        seats=(1, 2, 3, 4),
        genders={4: "female"},
    )
    state = runtime.state
    with pytest.raises(BasicRuleViolation, match="play actions require"):
        _lijian_actions(rules)
    enter_play(runtime, 1, 1)
    assert len(_lijian_actions(rules)) == 1

    state.players[P2].gender = "female"
    assert _lijian_actions(rules) == ()
    state.players[P2].gender = "male"
    state.players[P3].alive = False
    assert _lijian_actions(rules) == ()
    state.players[P3].alive = True
    state.players[P1].skills.clear()
    assert _lijian_actions(rules) == ()

    other_runtime, other_rules, _recorder2, _ids2 = _runtime(
        {1: (), 2: (), 3: ()},
    )
    enter_play(other_runtime, 1, 1)
    assert _lijian_actions(other_rules) == ()


def test_lijian_cost_may_come_from_own_equipment_zone() -> None:
    runtime, rules, _recorder, ids = _runtime({1: ("八卦阵",), 2: (), 3: ()})
    state = runtime.state
    armor = ids[1][0]
    state.move_cards((armor,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    enter_play(runtime, 1, 1)

    drive(runtime, execute_play_action(rules, P1, _lijian_action(rules)))

    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == ()
    assert armor in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert state.players[P3].health == 3
    assert state.invariant_violations() == []


def test_lijian_actor_and_target_selections_expose_only_living_males_and_distinct_targets() -> None:
    seen: list[tuple[str, list[str]]] = []

    def chooser(
        observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        reason = request.context.reason
        if reason == "standard.lijian/discard":
            assert choice.kind == "subset"
            return _pick_for_choice(choice)
        assert choice.kind == "subset"
        labels = [option.label for option in choice.options]
        if reason == "standard.lijian/actor":
            selected = next(option.handle for option in choice.options if option.label == "seat-3")
        elif reason == "standard.lijian/target":
            selected = next(option.handle for option in choice.options if option.label == "seat-2")
        else:
            if choice.kind == "optional":
                return Selection("none")
            return pick(choice.options[0].handle)
        seen.append((reason, labels))
        return Selection("list", items=(pick(selected),))

    # Give the chooser a default for nested response requests without breaking
    # the selected-target assertions above.
    def dispatch_chooser(
        observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        if request.context.reason.startswith("standard.lijian/"):
            return chooser(observation, request, choice)
        return _pick_for_choice(choice)

    runtime, rules, _recorder, _ids = _runtime(
        {1: ("闪",), 2: (), 3: (), 4: ()},
        seats=(1, 2, 3, 4),
        genders={4: "female"},
        policies={P1: ScriptedPolicy(dispatch_chooser)},
    )
    state = runtime.state
    state.players[P4].alive = False
    enter_play(runtime, 1, 1)

    drive(runtime, execute_play_action(rules, P1, _lijian_action(rules)))

    assert seen == [
        ("standard.lijian/actor", ["seat-2", "seat-3"]),
        ("standard.lijian/target", ["seat-2"]),
    ]
    assert state.players[P1].health == 4
    assert state.players[P2].health == 3
    assert state.players[P3].health == 4
