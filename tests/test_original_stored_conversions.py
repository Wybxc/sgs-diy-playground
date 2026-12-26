"""Original designs inherit the active holder's fixed-size material scope."""

from __future__ import annotations

import pytest

from experiments.original_designs.cao_cao import MOU_CI
from experiments.original_designs.guo_jia import SHENG_LUN, YI_JI
from sgs.contracts.ids import PlayerId
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.sdk import RuleBook
from sgs.rules.standard_military.actions import execute_play_action
from sgs.rules.standard_military.observation import build_production_observation
from sgs.rules.standard_military.usage import use_card
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_guo_jia_design import _accept_and_choose_first, _book, _yi_ji_action
from tests.test_guo_jia_sheng_lun import _cards, _physical, _use_requests
from tests.test_standard_military_basic_rules import _runtime
from tests.test_standard_military_warehouse import DISCARD, OTHER, OX, P1, P2, SLOT, STORAGE
from tests.test_user_designs import _content

P3 = PlayerId(3)


def test_mou_ci_stored_equipment_respects_type_order_and_response_lock() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (OX, "八卦阵", "青釭剑", "桃"), 2: ("闪",)}, triggers=RuleBook(_content())
    )
    runtime.observer = build_production_observation
    state = runtime.state
    ox, armor, weapon, peach = ids[1]
    state.players[P1].skills.append(SkillGrant(1, MOU_CI))
    state.move_cards((ox,), SLOT)
    state.move_cards((weapon, peach), STORAGE, container=ox)
    enter_play(runtime)
    offers = [
        a for a in _use_requests(rules, P1) if a.source_skill == MOU_CI and a.targets == (P2,)
    ]
    assert [offer.materials for offer in offers] == [(ox,), (armor,), (weapon,)]
    assert state.hand(P1) == (armor,)
    result = drive(runtime, use_card(rules, offers[-1]))
    assert result.use.logical.name == "杀" and result.use.logical.source_skill == MOU_CI
    assert result.committed.moves[0].from_container_holder == P1
    assert not any(isinstance(r, DecisionRecord) and r.player == P2 for r in recorder.records)
    assert state.players[P2].health == 3 and state.hand(P2) == tuple(ids[2])
    assert state.stored_under(ox) == (peach,) and state.locations[weapon] == DISCARD
    assert state.locations[ox] == SLOT and not state.invariant_violations()


@pytest.mark.parametrize("stored_count", [1, 2])
@pytest.mark.parametrize("response", [False, True])
def test_sheng_lun_recipient_uses_own_materials_after_donor_leaves(
    stored_count: int, response: bool
) -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (), 2: (OX,), 3: ("无中生有",)},
        seats=(1, 2, 3),
        policies={P1: ScriptedPolicy(_accept_and_choose_first)},
        triggers=_book(),
    )
    runtime.observer = build_production_observation
    state = runtime.state
    [ox] = ids[2]
    pair = _cards("闪", count=2, suit="heart")
    [other_suit] = _cards("闪", suit="diamond")
    state.move_cards((ox,), OTHER)
    if stored_count == 1:
        state.move_cards(pair[:1], ZoneRef(ZoneKind.HAND, P2))
    state.move_cards((*pair[-stored_count:], other_suit), STORAGE, container=ox)
    state.players[P1].skills.extend((SkillGrant(1, SHENG_LUN), SkillGrant(2, YI_JI)))
    state.players[P1].health = state.players[P1].max_health = 1
    enter_play(runtime)
    assert not any(a.source_skill == SHENG_LUN for a in _use_requests(rules, P1))
    grant = _yi_ji_action(rules, P1)
    assert grant is not None
    drive(runtime, execute_play_action(rules, P1, grant))
    assert not state.players[P1].alive
    [holder] = state.players[P2].skills
    assert holder.skill == SHENG_LUN
    assert len(state.hand(P2)) == 2 - stored_count
    if response:
        enter_play(runtime, 3, 2)
        request = _physical(rules, P3, "无中生有", ids[3][0], (P3,))
        execution = drive(runtime, use_card(rules, request))
        [reply] = execution.outcome.nullifications
        assert reply.user == P2 and reply.effective and reply.materials == pair
        logical = "无懈可击"
    else:
        enter_play(runtime, 2, 2)
        logical = "无中生有"
        options = [a for a in _use_requests(rules, P2) if a.source_skill == SHENG_LUN]
        assert {a.materials for a in options} == {pair}
        [offer] = [a for a in options if a.name == logical]
        assert offer.source_instance == holder.instance
        execution = drive(runtime, use_card(rules, offer))
        assert execution.use.logical.materials == pair and len(state.hand(P2)) == 2
    [commit] = [
        r
        for r in recorder.records
        if isinstance(r, EventRecord)
        and r.timing == "card_committed"
        and r.source_skill == SHENG_LUN
    ]
    assert commit.payload["name"] == logical and tuple(commit.payload["materials"]) == pair
    assert state.stored_under(ox) == (other_suit,)
    assert all(state.locations[card] == DISCARD for card in pair)
    assert state.locations[ox] == OTHER and not state.invariant_violations()
