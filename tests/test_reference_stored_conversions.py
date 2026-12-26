"""The same fixed-material rule applies to six reference skills and assisted responses."""

from __future__ import annotations

import pytest

from generals.cao_cao import HUJIA
from generals.da_qiao import GUOSE, DaQiao
from generals.gan_ning import QIXI, GanNing
from generals.guan_yu import WUSHENG, GuanYu
from generals.hua_tuo import JIJIU, HuaTuo
from generals.zhao_yun import LONGDAN, ZhaoYun
from generals.zhen_ji import QINGGUO, ZhenJi
from sgs.contracts.action import CommitCardActionView, UseCardActionView
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.authoring import General
from sgs.rules.domain import CardOperation, CardRequest, RuleContext
from sgs.rules.standard_military.actions import describe_play_action_view, generate_play_actions
from sgs.rules.standard_military.basic import BasicUseStatus
from sgs.rules.standard_military.observation import build_production_observation
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from tests.helpers import drive, enter_play
from tests.test_s0_reference_cao_cao_hujia_evidence import _build_runtime, _options
from tests.test_s0_reference_daqiao_guose_evidence import _find_card
from tests.test_s0_reference_general_evidence import _book, _grant
from tests.test_standard_military_basic_rules import _runtime
from tests.test_standard_military_delayed_tricks import _enter_judge
from tests.test_standard_military_warehouse import DISCARD, OX, P1, P2, SLOT, STORAGE

P3 = PlayerId(3)


@pytest.mark.parametrize(
    ("general", "skill", "suit", "face", "logical"),
    [
        (GuanYu, WUSHENG, "heart", "桃", "杀"),
        (ZhaoYun, LONGDAN, "heart", "闪", "杀"),
        (GanNing, QIXI, "spade", "杀", "过河拆桥"),
        (DaQiao, GUOSE, "diamond", "杀", "乐不思蜀"),
    ],
)
def test_stored_proactive_conversion_preserves_face_and_executes(
    general: type[General],
    skill: SkillId,
    suit: str,
    face: str,
    logical: str,
) -> None:
    runtime, rules, _log, ids = _runtime({1: (OX,), 2: ("酒",)}, triggers=_book(general))
    runtime.observer = build_production_observation
    state = runtime.state
    [ox] = ids[1]
    state.move_cards((ox,), SLOT)
    payment = _find_card(state, name=face, suit=suit)
    state.move_cards((payment,), STORAGE, container=ox)
    _grant(state, P1, skill)
    enter_play(runtime)
    assert state.hand(P1) == ()
    [offer] = [
        a
        for a in generate_play_actions(rules, P1)
        if isinstance(a, UseCardRequest) and a.source_skill == skill and a.materials == (payment,)
    ]
    view = describe_play_action_view(rules, offer)
    assert (
        isinstance(view, UseCardActionView) and view.source_skill == skill and view.name == logical
    )
    [material] = view.materials
    assert (material.id, material.zone, material.name, material.suit) == (
        payment,
        "warehouse",
        face,
        suit,
    )
    result = drive(runtime, use_card(rules, offer))
    assert result.use.logical.name == logical and result.use.logical.materials == (payment,)
    assert result.use.logical.source_instance == 1
    assert result.committed.moves[0].from_container_holder == P1
    if skill == GUOSE:
        assert state.judge_placements[payment].name == logical
        assert state.locations[payment] == ZoneRef(ZoneKind.JUDGE, P2)
        _scheduler, phases = _enter_judge(runtime, P2, order=(P2, P1))
        [judged] = drive(runtime, phases.resolve_judge_phase(P2)).resolutions
        assert judged.card == payment and judged.name == logical
    elif skill == QIXI:
        assert state.hand(P2) == () and ids[2][0] in state.cards_in(DISCARD)
    else:
        assert result.outcome.status is BasicUseStatus.DAMAGED and state.players[P2].health == 3
    assert state.locations[payment] == DISCARD and state.locations[ox] == SLOT
    assert (
        state.cards[payment].name == face
        and not state.containers
        and not state.invariant_violations()
    )


@pytest.mark.parametrize(("general", "skill"), [(ZhenJi, QINGGUO), (ZhaoYun, LONGDAN)])
def test_stored_response_is_bound_to_real_grant(
    general: type[General],
    skill: SkillId,
) -> None:
    runtime, rules, recorder, ids = _runtime({1: (OX,), 2: ("杀",)}, triggers=_book(general))
    runtime.observer = build_production_observation
    state = runtime.state
    [ox] = ids[1]
    state.move_cards((ox,), SLOT)
    pay = _find_card(state, name="杀", suit="spade")
    state.move_cards((pay,), STORAGE, container=ox)
    _grant(state, P1, skill)
    enter_play(runtime, 2)
    result = drive(runtime, rules.use_slash(P2, ids[2][0], P1))
    assert result.status is BasicUseStatus.EVADED and state.players[P1].health == 4
    [record] = [r for r in recorder.ordered() if isinstance(r, DecisionRecord)]
    [option] = _options(record.view)
    action = option.action
    assert isinstance(action, CommitCardActionView)
    assert (action.source_skill, action.source_instance, action.name, action.operation) == (
        skill,
        1,
        "闪",
        "play",
    )
    assert action.materials[0].id == pay and action.materials[0].zone == "warehouse"
    assert state.locations[pay] == DISCARD and state.locations[ox] == SLOT
    assert state.hand(P1) == () and not state.invariant_violations()


def test_jijiu_can_rescue_from_storage_without_losing_the_treasure() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (OX, "无中生有"), 2: ("杀",)}, seats=(1, 2, 3), triggers=_book(HuaTuo)
    )
    runtime.observer = build_production_observation
    state = runtime.state
    ox, pay = ids[1]
    state.move_cards((ox,), SLOT)
    state.move_cards((pay,), STORAGE, container=ox)
    _grant(state, P1, JIJIU)
    state.players[P3].health = 1
    enter_play(runtime, 2)
    hit = drive(runtime, rules.use_slash(P2, ids[2][0], P3))
    assert hit.damage.dying.rescued and state.players[P3].health == 1
    [rescue] = hit.damage.dying.rescues
    assert rescue.rescuer == P1 and rescue.use.logical.source_skill == JIJIU
    assert rescue.use.logical.materials == (pay,) and state.locations[pay] == DISCARD
    [commit] = [
        r
        for r in recorder.records
        if isinstance(r, EventRecord) and r.timing == "card_committed" and r.source_skill == JIJIU
    ]
    assert commit.payload["name"] == "桃" and commit.payload["materials"] == [pay]
    assert state.locations[ox] == SLOT and not state.invariant_violations()


@pytest.mark.parametrize("operation", [CardOperation.USE, CardOperation.PLAY])
def test_hujia_requester_view_is_independent_of_helper_stored_conversion(
    operation: CardOperation,
) -> None:
    public = []
    for suit in ("spade", "diamond"):
        runtime, log, ids, grants = _build_runtime(
            hands={1: (), 2: (), 3: (OX,)},
            factions={1: "魏", 2: "群", 3: "魏"},
            skills={1: (HUJIA,), 3: (QINGGUO,)},
            actions={1: ("assist",), 3: ("converted",)},
            seats=(1, 2, 3),
        )
        runtime.observer = build_production_observation
        state = runtime.state
        [ox] = ids[3]
        pay = _find_card(state, name="杀", suit=suit)
        state.move_cards((ox,), ZoneRef(ZoneKind.EQUIPMENT, P3))
        state.move_cards((pay,), STORAGE, container=ox)
        request = CardRequest(
            player=P1,
            names=frozenset(("闪",)),
            operation=operation,
            prompt="协助响应",
            options_prompt="选择",
            label_prefix="回应",
            reason="test.materials/assist",
        )
        public.append(build_production_observation(runtime, P1))
        committed = drive(runtime, RuleContext(runtime).request_card(request))
        decisions = [r for r in log.ordered() if isinstance(r, DecisionRecord)]
        public.append(decisions[0].view)
        assert decisions[0].player == P1
        if suit == "diamond":
            assert committed is None and len(decisions) == 1 and state.stored_under(ox) == (pay,)
            continue
        assert len(decisions) == 2 and decisions[1].player == P3
        [option] = _options(decisions[1].view)
        assert option.action.source_skill == QINGGUO
        assert option.action.source_instance == grants[QINGGUO]
        assert option.action.materials[0].zone == "warehouse"
        assert committed.logical.provided_by == P3 and committed.logical.operation == operation
        assert committed.moves[0].from_container_holder == P3 and committed.logical.materials == (
            pay,
        )
        assert state.hand(P3) == () and not state.invariant_violations()
    assert public[:2] == public[2:]
