"""Production table validation and card/skill co-running tests."""

from __future__ import annotations

import pytest

from generals.xia_hou_dun import GANGLIE, XiahouDun
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.state import GameState, SkillGrant, ZoneKind, ZoneRef
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.basic import (
    PEACH,
    SLASH,
    BasicCardRules,
    BasicRuleViolation,
    BasicUseStatus,
)
from sgs.rules.standard_military.play import TableValidator
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2 = PlayerId(1), PlayerId(2)


def _book(*generals: type[object]) -> RuleBook:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.production-skill-table",
        version="1",
        generals=generals,
    )
    registry.install(package, digest="e" * 64)
    return RuleBook(registry.resolve())


def _force_non_heart_top(state: GameState) -> int:
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    target = next(card for card in deck if state.cards[card].suit != "heart")
    prefix = deck[: deck.index(target)]
    if prefix:
        state.move_cards(prefix, ZoneRef(ZoneKind.DISCARD))
        state.move_cards(prefix, ZoneRef(ZoneKind.DECK))
    return target


def test_table_validator_checks_table_completeness_without_requiring_phase() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (SLASH,), 2: ()})
    state = runtime.state
    assert state.current_player is None
    validator = TableValidator(runtime, BasicRuleViolation)

    validator.validate()

    with pytest.raises(BasicRuleViolation, match="entered play phase"):
        rules._require_supported_table()
    card = ids[1][0]
    state.move_cards((card,), ZoneRef(ZoneKind.JUDGE, P1))
    with pytest.raises(BasicRuleViolation, match="judgment-area"):
        validator.validate()


def test_production_slash_triggers_defined_ganglie_skill_and_nested_damage() -> None:
    def zhang_fei(
        _observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert request.context.reason == "standard.ganglie/choose_one"
        for option in view.options:
            if "受到" in option.label:
                return pick(option.handle)
        raise AssertionError("Ganglie damage option was not offered")

    def xiahou_dun(
        _observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert request.context.reason == "standard.ganglie/activate"
        assert view.kind == "options"
        assert [option.label for option in view.options] == ["发动【刚烈】", "不发动"]
        return pick(view.options[0].handle)

    runtime, _basic, recorder, ids = _runtime(
        {1: (SLASH, PEACH, PEACH), 2: (PEACH,)},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(zhang_fei), P2: ScriptedPolicy(xiahou_dun)},
    )
    runtime.triggers = _book(XiahouDun)
    runtime.state.players[P2].skills.append(SkillGrant(1, GANGLIE))
    state = runtime.state
    _force_non_heart_top(state)
    slash = ids[1][0]
    rules = BasicCardRules(runtime)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert state.players[P2].health == 3
    assert state.players[P1].health == 3
    assert state.hand(P1) == (ids[1][1], ids[1][2])
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert [(record.player, record.context) for record in decisions] == [
        (P2, "standard.ganglie/activate"),
        (P1, "standard.ganglie/choose_one"),
    ]
    assert all(record.source_skill == GANGLIE for record in decisions)
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    assert any(event.timing == "judgment" for event in events)
    after_events = [event for event in events if event.timing == "damage.after"]
    assert len(after_events) == 2
    outer = next(event for event in after_events if event.source_skill is None)
    inner = next(event for event in after_events if event.source_skill == GANGLIE)
    assert outer.payload["source"] == int(P1) and outer.payload["target"] == int(P2)
    assert inner.payload["source"] == int(P2) and inner.payload["target"] == int(P1)
    assert outer.seq < inner.seq
    invocations = [r for r in recorder.ordered() if isinstance(r, InvocationRecord)]
    assert [(r.status, r.owner, r.skill) for r in invocations] == [
        ("opportunity", P2, GANGLIE),
        ("started", P2, GANGLIE),
        ("committed", P2, GANGLIE),
        ("completed", P2, GANGLIE),
    ]
