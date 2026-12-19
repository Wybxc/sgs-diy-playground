"""Skill contexts inherit the production runtime's installed dying profile."""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from typing import Any, cast

import pytest

from generals.xia_hou_dun import GANGLIE, XiahouDun
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord
from sgs.engine.state import GameState, SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain.context_profiles import ContextProfiles
from sgs.rules.domain.session import get_session
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.basic import PEACH, SLASH, BasicCardRules
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2 = PlayerId(1), PlayerId(2)


def _book() -> RuleBook:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.production-skill-dying",
        version="1",
        generals=(XiahouDun,),
    )
    registry.install(package, digest="f" * 64)
    return RuleBook(registry.resolve())


def _force_non_heart_top(state: GameState) -> None:
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    target = next(card for card in deck if state.cards[card].suit != "heart")
    prefix = deck[: deck.index(target)]
    if prefix:
        state.move_cards(prefix, ZoneRef(ZoneKind.DISCARD))
        state.move_cards(prefix, ZoneRef(ZoneKind.DECK))


def test_skill_caused_lethal_damage_uses_production_dying_profile_and_structured_rescue() -> None:
    rescue_views: list[ChoiceView] = []

    def xiahou_dun(
        _observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        if request.context.reason == "standard.ganglie/activate":
            return pick(view.options[0].handle)
        if request.context.reason == "standard_military.basic/dying_rescue":
            rescue_views.append(view)
            return Selection("none")
        raise AssertionError(f"unexpected decision {request.context.reason}")

    runtime, _basic, recorder, ids = _runtime(
        {1: (SLASH,), 2: (PEACH,)},
        seats=(1, 2),
        policies={P2: ScriptedPolicy(xiahou_dun)},
        triggers=_book(),
    )
    state = runtime.state
    state.players[P1].health = 1
    state.players[P2].skills.append(SkillGrant(1, GANGLIE))
    _force_non_heart_top(state)
    rules = BasicCardRules(runtime)
    profiles = get_session(runtime).profile
    assert isinstance(profiles, ContextProfiles)
    assert profiles.dying is not None
    with pytest.raises(FrozenInstanceError):
        cast(Any, profiles).dying = None
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, rules.use_slash(P1, ids[1][0], P2))

    assert outcome.status.value == "damaged"
    assert state.players[P2].health == 3
    assert not state.players[P1].alive
    assert state.hand(P2) == (ids[2][0],)
    assert len(rescue_views) == 1
    [inner] = rescue_views[0].children
    [option] = inner.options
    assert option.action is not None and option.action.kind == "commit_card"
    assert option.action.get("name") == PEACH
    assert option.action.get("purpose") == "dying_rescue"
    assert option.action.get("beneficiary") == int(P1)
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    contexts = [record.context for record in decisions]
    assert "standard.ganglie/activate" in contexts
    assert contexts.count("standard_military.basic/dying_rescue") == 1
    assert "dying_rescue" not in contexts
    assert state.invariant_violations() == []
