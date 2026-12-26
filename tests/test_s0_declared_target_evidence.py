"""Checks at designation, not after payment. sn=117, sn=122, sn=123 and sn=125."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from generals.da_qiao import LIULI, DaQiao
from generals.guan_yu import WUSHENG, GuanYu
from generals.liu_bei import JIJIANG, LiuBei
from generals.zhuge_liang import KONGCHENG, ZhugeLiang
from sgs.contracts.action import CommitCardActionView
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import CardOperation, CardRequest, ResponsePurpose, RuleViolation
from sgs.rules.domain.carduse import open_committed_use
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.play import ClosedPlayRules
from sgs.rules.standard_military.tricks import BORROW_SWORD_SLASH_PERMISSION, TrickCardRules
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_s0_reference_daqiao_liuli_evidence import P1, P2, P3, _equip, _LiuliPolicy
from tests.test_s0_reference_general_evidence import _book
from tests.test_s0_reference_liu_bei_jijiang_evidence import _options, _QueuedPolicy
from tests.test_standard_military_basic_rules import _accept_first, _runtime

BLADE = "青龙偃月刀"
FOLLOW = "standard_military.weapon/qinglong_blade"
ARMED = "standard_military.tricks/borrow_sword_slash"


def _table(hands: dict[int, tuple[str, ...]], policy: Any = _accept_first):
    runtime, rules, recorder, ids = _runtime(
        hands,
        seats=(1, 2, 3),
        triggers=_book(DaQiao, ZhugeLiang, LiuBei, GuanYu),
        policies={p: ScriptedPolicy(policy) for p in (P1, P2, P3)},
    )
    for member in runtime.state.players.values():
        member.faction = "蜀"
    enter_play(runtime, 1, 1)
    return runtime, rules, recorder, ids


def _events(recorder: Any, timing: str) -> list[EventRecord]:
    return [r for r in recorder.records if isinstance(r, EventRecord) and r.timing == timing]


def _offers(recorder: Any, reason: str) -> list[DecisionRecord]:
    return [r for r in recorder.records if isinstance(r, DecisionRecord) and r.context == reason]


def _target(record: DecisionRecord) -> int | None:
    options = _options(record.view)
    assert len(options) == 1 and options[0].action is not None
    view = options[0].action.typed()
    assert isinstance(view, CommitCardActionView)
    return view.use_target


def test_blade_designates_only_evader_then_allows_a_live_liuli_transfer() -> None:
    first = True

    def respond(obs: Any, req: Any, view: Any):
        nonlocal first
        if req.context.reason.startswith(f"{LIULI}/"):
            result = _LiuliPolicy(accept=not first)(obs, req, view)
            first = False
            return result
        return _accept_first(obs, req, view)

    runtime, rules, recorder, ids = _table({1: ("杀", "杀"), 2: ("闪", "桃")}, respond)
    runtime.grant_skill(P2, LIULI)
    _equip(runtime, P1, BLADE)
    result = drive(runtime, rules.use_slash(P1, ids[1][0], P2))
    assert result.evaded and result.follow_up_slash.targets == (P3,)
    assert [runtime.state.players[p].health for p in (P1, P2, P3)] == [4, 4, 3]
    a, b = _events(recorder, "card_use.opened")
    assert a.targets == b.targets == (P2,)
    assert b.payload["materials"] == [ids[1][1]]
    (follow,) = _offers(recorder, FOLLOW)
    assert _target(follow) == P2
    (change,) = _events(recorder, "card.target_transferred")
    assert change.source_skill == LIULI
    assert (change.payload["from_target"], change.payload["to_target"]) == (P2, P3)
    assert change.payload["discard"] == ids[2][1]
    assert change.payload["card_use"] == b.payload["card_use"] != a.payload["card_use"]
    hit = _events(recorder, "card.target")[-1]
    assert hit.targets == (P3,) and hit.payload["card_use"] == change.payload["card_use"]
    assert follow.seq < b.seq < change.seq < hit.seq
    assert not runtime.state.invariant_violations()


@pytest.mark.parametrize("route", ["hand", "converted", "assisted"])
def test_last_evade_closes_illegal_follow_up_before_any_invitation_or_cost(route: str) -> None:
    hands: dict[int, tuple[str, ...]] = {1: ("杀", "杀"), 2: ("闪",)}
    if route == "converted":
        hands[1] = ("杀", "无中生有")
    if route == "assisted":
        hands = {1: ("杀",), 2: ("闪",), 3: ("杀",)}
    runtime, rules, recorder, ids = _table(hands)
    runtime.grant_skill(P2, KONGCHENG)
    if route == "converted":
        runtime.grant_skill(P1, WUSHENG)
    if route == "assisted":
        runtime.grant_skill(P1, JIJIANG)
    _equip(runtime, P1, BLADE)
    result = drive(runtime, rules.use_slash(P1, ids[1][0], P2))
    assert result.evaded and result.follow_up_slash is None
    assert not _offers(recorder, FOLLOW) and not _offers(recorder, f"{JIJIANG}/assist")
    assert not runtime.state.hand(P2)
    assert runtime.state.hand(P1) == tuple(ids[1][1:])
    assert runtime.state.hand(P3) == tuple(ids.get(3, ()))
    assert len(_events(recorder, "card_committed")) == 2
    assert not runtime.state.cards_in(ZoneRef(ZoneKind.PROCESSING))
    assert not runtime.state.invariant_violations()


def test_borrow_sword_filters_prohibited_victim_in_generator_and_before_commit() -> None:
    runtime, _, recorder, ids = _table({1: ("借刀杀人",), 2: ("杀",)})
    runtime.grant_skill(P3, KONGCHENG)
    _equip(runtime, P2, BLADE)
    rules = TrickCardRules(runtime)
    choices = [
        a.selections
        for a in generate_play_actions(rules, P1).iter_actions()
        if isinstance(a, UseCardRequest)
    ]
    assert choices == [(P1,)]
    with pytest.raises(RuleViolation, match="legal Slash target"):
        drive(runtime, rules.use_borrow_sword(P1, ids[1][0], P2, P3))
    assert runtime.state.hand(P1) == tuple(ids[1])
    assert not _events(recorder, "card_committed") and not _offers(recorder, ARMED)


def test_borrow_sword_owner_becomes_empty_after_designation_and_receives_weapon() -> None:
    runtime, _, recorder, ids = _table({1: ("借刀杀人",), 2: ("杀",)})
    runtime.grant_skill(P1, KONGCHENG)
    weapon = _equip(runtime, P2, BLADE)
    rules = TrickCardRules(runtime)
    assert (P1,) in [
        a.selections
        for a in generate_play_actions(rules, P1).iter_actions()
        if isinstance(a, UseCardRequest)
    ]
    drive(runtime, rules.use_borrow_sword(P1, ids[1][0], P2, P1))
    assert not _offers(recorder, ARMED)
    assert len(_events(recorder, "card_committed")) == 1
    assert runtime.state.hand(P2) == tuple(ids[2]) and runtime.state.hand(P1) == (weapon,)
    assert not runtime.state.invariant_violations()


def test_jijiang_preserves_designation_when_target_provides_their_last_slash() -> None:
    runtime, _, recorder, ids = _table(
        {2: ("杀",)}, _QueuedPolicy({1: ("target:seat-2",), 2: ("card",)})
    )
    runtime.grant_skill(P1, JIJIANG)
    runtime.grant_skill(P2, KONGCHENG)
    rules = ClosedPlayRules(runtime)
    active = next(
        a
        for a in generate_play_actions(rules, P1).iter_actions()
        if isinstance(a, UseActive) and a.skill == JIJIANG
    )
    drive(runtime, execute_play_action(rules, P1, active))
    (designation,) = _offers(recorder, f"{JIJIANG}/target")
    (offer,) = _offers(recorder, f"{JIJIANG}/assist")
    (commit,) = _events(recorder, "card_committed")
    (opened,) = _events(recorder, "card_use.opened")
    assert designation.seq < offer.seq < commit.seq < opened.seq
    assert _target(offer) == commit.payload["declared_target"] == P2
    assert commit.actor == P1 and commit.payload["provided_by"] == P2
    assert commit.payload["materials"] == ids[2] and not runtime.state.hand(P2)
    assert opened.targets == (P2,) and runtime.state.players[P2].health == 3
    assert not runtime.state.invariant_violations()


def test_fixed_request_cannot_be_retargeted_or_forged_after_payment() -> None:
    runtime, rules, recorder, ids = _table({1: ("杀",)})
    request = CardRequest(
        player=P1,
        names=frozenset({"杀"}),
        operation=CardOperation.USE,
        prompt="选择",
        options_prompt="杀",
        label_prefix="使用",
        reason="test/request",
        purpose=ResponsePurpose.SLASH_USE,
        use_target=P2,
    )
    with pytest.raises(ValueError, match="USE"):
        replace(request, operation=CardOperation.PLAY)
    with pytest.raises(ValueError, match="positive"):
        replace(request, use_target=True)
    paid = drive(runtime, rules.context.request_card(request))
    assert paid.declared_target == P2 and paid.logical.materials == tuple(ids[1])
    wrong = UseCardRequest.for_committed(paid, user=P1, targets=(P3,))
    with pytest.raises(RuleViolation, match="declared target"):
        drive(runtime, use_card(rules, wrong))
    with (
        pytest.raises(RuleViolation, match="declared target"),
        open_committed_use(rules.context, paid, P1, targets=(P3,)),
    ):
        pytest.fail("retargeted precommit reached a real frame")
    with pytest.raises(RuleViolation, match="authorized commit instance"):
        forged = replace(paid, declared_target=P3)
        drive(runtime, use_card(rules, replace(wrong, committed=forged)))
    assert not _events(recorder, "card_use.opened")
    ok = UseCardRequest.for_committed(paid, user=P1, targets=(P2,))
    # A target snapshot grants no waiver for an unrelated ordinary Slash.
    with pytest.raises(RuleViolation, match="unsettled rule costs"):
        drive(runtime, use_card(rules, ok))
    forced = replace(ok, permission=BORROW_SWORD_SLASH_PERMISSION)
    drive(runtime, use_card(rules, forced))
    with pytest.raises(RuleViolation, match="already has a CardUse"):
        drive(runtime, use_card(rules, forced))
    assert runtime.state.players[P2].health == 3 and runtime.state.players[P3].health == 4
    assert not runtime.state.invariant_violations()
