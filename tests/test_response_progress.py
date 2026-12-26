"""Consecutive responses expose progress, never another seat's ability to pay."""

from __future__ import annotations

from typing import Any

import pytest

from generals.cao_cao import HUJIA, CaoCao
from generals.lv_bu import WUSHUANG, LvBu
from sgs.contracts.action import ActionView, CommitCardActionView, ResponseProgress
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.standard_military.basic import EVADE, SLASH, BasicUseStatus
from sgs.rules.standard_military.tricks import DUEL, TrickCardRules
from sgs.trace.serde import record_from_dict, record_to_dict
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _accept_first, _runtime
from tests.test_standard_military_wushuang_rules import P1, P2, P3, _book


def _actions(recorder: Any) -> list[CommitCardActionView]:
    result: list[CommitCardActionView] = []
    for r in recorder.records:
        if isinstance(r, DecisionRecord):
            assert record_from_dict(record_to_dict(r)) == r
            if r.view.kind != "optional":
                continue
            actions = [o.action.typed() for o in r.view.children[0].options if o.action is not None]
            commits = [a for a in actions if isinstance(a, CommitCardActionView)]
            if commits:
                assert len({c.response_progress for c in commits}) == 1
                result.append(commits[0])
    return result


def test_slash_progress_tracks_successful_responses_and_keeps_partial_play_legal() -> None:
    for n in (1, 2):
        runtime, rules, recorder, ids = _runtime(
            {1: (SLASH,), 2: (EVADE,) * n}, triggers=_book(LvBu)
        )
        runtime.grant_skill(P1, WUSHUANG)
        enter_play(runtime)
        result = drive(runtime, rules.use_slash(P1, ids[1][0], P2))
        assert result.status is (BasicUseStatus.DAMAGED if n == 1 else BasicUseStatus.EVADED)
        assert [a.response_progress for a in _actions(recorder)] == [
            ResponseProgress(2, k) for k in range(n)
        ]
        assert not runtime.state.hand(P2)
        assert runtime.state.invariant_violations() == []


def test_duel_restarts_each_sides_requirement_on_each_exchange() -> None:
    runtime, _, recorder, ids = _runtime(
        {1: (DUEL, SLASH, SLASH), 2: (SLASH, SLASH, SLASH)}, triggers=_book(LvBu)
    )
    for who in (P1, P2):
        runtime.grant_skill(who, WUSHUANG)
    enter_play(runtime)
    result = drive(runtime, TrickCardRules(runtime).use_duel(P1, ids[1][0], P2))
    assert [item.player for item in result.duel_slashes] == [P2, P2, P1, P1, P2]
    assert [(a.player, a.response_progress) for a in _actions(recorder)] == [
        (p, ResponseProgress(2, k)) for p, k in [(P2, 0), (P2, 1), (P1, 0), (P1, 1), (P2, 0)]
    ]
    assert runtime.state.players[P2].health == 3


def test_assistance_declaration_is_independent_of_private_materials() -> None:
    def refuse_aid(o: Observation, r: DecisionRequest, c: ChoiceView) -> Selection:
        if c.kind == "optional":
            first = c.children[0].options[0].action
            if first is not None and first.kind == "assist_response":
                return Selection("none")
        return _accept_first(o, r, c)

    views = []
    for hidden in (SLASH, EVADE):
        runtime, rules, recorder, ids = _runtime(
            {1: (SLASH,), 2: (EVADE,), 3: (hidden,)},
            seats=(1, 2, 3),
            triggers=_book(LvBu, CaoCao),
            policies={P2: ScriptedPolicy(refuse_aid)},
        )
        runtime.state.players[P3].faction = "魏"
        runtime.grant_skill(P1, WUSHUANG)
        runtime.grant_skill(P2, HUJIA)
        enter_play(runtime)
        drive(runtime, rules.use_slash(P1, ids[1][0], P2))
        (commit,) = _actions(recorder)
        assert commit.response_progress == ResponseProgress(2, 0, other_routes=True)
        assert runtime.state.hand(P3) == tuple(ids[3])
        views.append([r.view for r in recorder.records if isinstance(r, DecisionRecord)])
    assert views[0] == views[1]


def test_enabled_judgment_route_survives_decline_and_is_not_an_extra_payment() -> None:
    def decline_armor(o: Observation, r: DecisionRequest, c: ChoiceView) -> Selection:
        if "bagua" in r.context.reason:
            return pick(c.options[-1].handle)
        return _accept_first(o, r, c)

    runtime, rules, recorder, ids = _runtime(
        {1: (SLASH,), 2: (EVADE, "八卦阵")},
        triggers=_book(LvBu),
        policies={P2: ScriptedPolicy(decline_armor)},
    )
    runtime.grant_skill(P1, WUSHUANG)
    runtime.state.move_cards((ids[2][1],), ZoneRef(ZoneKind.EQUIPMENT, P2))
    enter_play(runtime)
    result = drive(runtime, rules.use_slash(P1, ids[1][0], P2))
    (commit,) = _actions(recorder)
    assert commit.response_progress == ResponseProgress(2, 0, other_routes=True)
    assert not result.bagua_judgments and result.status is BasicUseStatus.DAMAGED


def test_progress_is_optional_strict_and_immutable_across_wire_roundtrips() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: (EVADE,)})
    enter_play(runtime)
    drive(runtime, rules.use_slash(P1, ids[1][0], P2))
    (action,) = _actions(recorder)
    assert action.response_progress is None
    raw = action.to_dict()
    for invalid in (
        None,
        {},
        {"required": 2, "completed": 0, "other_routes": False, "secret": True},
        {"required": True, "completed": 0, "other_routes": False},
        {"required": 1, "completed": 1, "other_routes": False},
        {"required": 2, "completed": -1, "other_routes": False},
        {"required": 2, "completed": False, "other_routes": False},
        {"required": 2, "completed": 1, "other_routes": 1},
    ):
        raw["parameters"]["response_progress"] = invalid
        with pytest.raises(ValueError):
            ActionView.from_dict(raw)
    raw["parameters"]["response_progress"] = ResponseProgress(3, 1).to_dict()
    view = ActionView.from_dict(raw)
    raw["parameters"]["response_progress"]["required"] = 99
    assert isinstance(view, CommitCardActionView)
    assert view.response_progress.remaining == 2
