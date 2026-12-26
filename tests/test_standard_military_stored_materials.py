"""Physical stored cards go through ordinary use, play and material authorization."""

from __future__ import annotations

from dataclasses import replace

import pytest

from sgs.contracts.action import CommitCardActionView, UseCardActionView
from sgs.contracts.ids import PlayerId
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.domain import (
    CapabilityCategory,
    CardOperation,
    CardRequest,
    DisableCapabilities,
    RuleContext,
    RuleViolation,
)
from sgs.rules.domain.actions import DiscardHandCards, ObtainHandCard
from sgs.rules.domain.cardoptions import material_view
from sgs.rules.standard_military.actions import (
    describe_play_action_view,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.basic import BasicUseStatus
from sgs.rules.standard_military.observation import build_production_observation
from sgs.rules.standard_military.tricks import TrickCardRules
from sgs.rules.standard_military.usage import RecastRequest, UseCardRequest
from tests.helpers import drive, enter_play
from tests.test_s0_reference_cao_cao_hujia_evidence import HUJIA, _build_runtime, _options
from tests.test_standard_military_basic_rules import _runtime
from tests.test_standard_military_warehouse import (
    DISCARD,
    OTHER,
    OX,
    P1,
    P2,
    PROCESSING,
    SLOT,
    STORAGE,
    _store,
)


@pytest.mark.parametrize(
    "face", ["杀", "雷杀", "火杀", "桃", "酒", "八卦阵", "无中生有", "决斗", "乐不思蜀", "铁索连环"]
)
def test_stored_physical_card_uses_normal_proposal_commit_and_resolution(face: str) -> None:
    runtime, rules, log, ids = _runtime({1: (OX, face)})
    runtime.observer = build_production_observation
    state = runtime.state
    ox, pay = ids[1]
    state.move_cards((ox,), SLOT)
    state.players[P1].health = 3
    enter_play(runtime)
    _store(rules, pay)
    assert state.hand(P1) == () and rules.context.use_or_play_cards(P1) == (pay,)
    space = generate_play_actions(rules, P1)
    actions = [a for a in space if isinstance(a, UseCardRequest) and a.materials == (pay,)]
    assert actions
    if face == "铁索连环":
        assert not any(isinstance(a, RecastRequest) for a in space)
        before = state.snapshot()
        with pytest.raises(RuleViolation, match="recast requires"):
            drive(runtime, TrickCardRules(runtime).recast_iron_chain(P1, pay))
        assert state.snapshot() == before
    action = actions[0]
    view = describe_play_action_view(rules, action)
    assert isinstance(view, UseCardActionView) and view.name == face
    assert len(view.materials) == 1 and view.materials[0].zone == "warehouse"
    assert view.materials[0].id == pay and view.materials[0].name == face
    drive(runtime, execute_play_action(rules, P1, action))
    assert not state.stored_under(ox) and state.location_of(ox) == SLOT
    assert state.location_of(pay) == (
        SLOT if face == "八卦阵" else ZoneRef(ZoneKind.JUDGE, P2) if face == "乐不思蜀" else DISCARD
    )
    assert not state.cards_in(PROCESSING) and not state.invariant_violations()
    commits = [
        e for e in log.ordered() if isinstance(e, EventRecord) and e.timing == "card_committed"
    ]
    assert len(commits) == 1 and commits[0].payload["materials"] == [pay]
    assert not commits[0].payload["virtual"]
    (move,) = [
        m
        for e in log.ordered()
        if isinstance(e, EventRecord) and e.timing == "cards_moved"
        for m in e.payload["moves"]
        if m["from_kind"] == "warehouse"
    ]
    assert move["from_owner"] is None and move["from_container_holder"] == P1
    assert move["from_container"] == ox and move["to_kind"] == "processing"


def test_stored_evade_is_playable_but_never_a_hand_card_or_public_face() -> None:
    runtime, rules, log, ids = _runtime({1: ("杀",), 2: (OX, "闪")})
    runtime.observer = build_production_observation
    state = runtime.state
    ox, evade = ids[2]
    state.move_cards((ox,), OTHER)
    enter_play(runtime, 2)
    _store(rules, evade, P2)
    assert not state.hand(P2)
    with pytest.raises(ValueError, match="not visible"):
        material_view(state, evade, observer=P1, context=rules.context)
    with pytest.raises(ValueError, match="not visible"):
        material_view(state, evade, observer=P2)
    enter_play(runtime)
    outcome = drive(runtime, rules.use_slash(P1, ids[1][0], P2))
    assert outcome.status is BasicUseStatus.EVADED and state.players[P2].health == 4
    assert state.location_of(evade) == DISCARD and not state.containers
    responses = [
        o.action
        for r in log.ordered()
        if isinstance(r, DecisionRecord) and r.player == P2
        for child in r.view.children
        for o in child.options
        if isinstance(o.action, CommitCardActionView)
    ]
    assert len(responses) == 1
    assert responses[0].name == "闪" and responses[0].materials[0].zone == "warehouse"
    assert not state.invariant_violations()


def test_loss_or_suppression_of_access_rejects_stale_offers_without_consumption() -> None:
    runtime, rules, log, ids = _runtime({1: (OX, "杀")})
    state = runtime.state
    ox, slash = ids[1]
    state.move_cards((ox,), SLOT)
    enter_play(runtime)
    _store(rules, slash)
    (action,) = (a for a in generate_play_actions(rules, P1) if isinstance(a, UseCardRequest))
    disabled = drive(
        runtime,
        rules.context.apply_rule_effect(
            subject=P1,
            source="test.disabled-storage",
            modifier=DisableCapabilities(CapabilityCategory.TREASURE),
        ),
    )

    def reject() -> None:
        snapshot = state.snapshot()
        start = len(log.records)
        assert not any(isinstance(a, UseCardRequest) for a in generate_play_actions(rules, P1))
        with pytest.raises(RuleViolation, match="hand"):
            drive(runtime, execute_play_action(rules, P1, action))
        with pytest.raises(ValueError, match="not visible"):
            describe_play_action_view(rules, action)
        assert state.snapshot() == snapshot and len(log.records) == start

    reject()
    drive(runtime, rules.context.revoke_rule_effect(disabled))
    drive(runtime, runtime.move_cards((ox,), OTHER, reason="direct transfer"))
    reject()
    enter_play(runtime, 2)
    outcome = drive(runtime, rules.use_slash(P2, slash, P1))
    assert outcome.status is BasicUseStatus.DAMAGED
    (move,) = outcome.committed.moves
    assert move.from_zone == STORAGE and move.from_container_holder == P2
    request = UseCardRequest(
        user=P2,
        name="杀",
        materials=(slash,),
        targets=(P1,),
        reason="origin test",
        committed=outcome.committed,
    )
    for forged in (replace(move, from_container_holder=P1), replace(move, from_container=None)):
        with pytest.raises(ValueError, match="must own"):
            replace(request, committed=replace(outcome.committed, moves=(forged,)))


def test_whole_hand_bonus_and_empty_hand_damage_ignore_storage() -> None:
    runtime, rules, _, ids = _runtime({1: (OX, "方天画戟", "杀", "火杀")}, seats=(1, 2, 3))
    state = runtime.state
    ox, weapon, stored, held = ids[1]
    state.move_cards((ox, weapon), SLOT)
    enter_play(runtime)
    _store(rules, stored)
    offered = [a for a in generate_play_actions(rules, P1) if isinstance(a, UseCardRequest)]
    multi = [a for a in offered if len(a.targets) > 1]
    assert len(multi) == 1 and multi[0].materials == (held,)
    assert not any(a.materials == (stored,) and len(a.targets) > 1 for a in offered)

    runtime, rules, _, ids = _runtime({1: (OX, "酒"), 2: ("古锭刀", "杀")})
    state = runtime.state
    ox, wine = ids[1]
    weapon, slash = ids[2]
    state.move_cards((ox,), SLOT)
    state.move_cards((weapon,), OTHER)
    enter_play(runtime)
    _store(rules, wine)
    enter_play(runtime, 2)
    outcome = drive(runtime, rules.use_slash(P2, slash, P1))
    assert outcome.damage is not None and outcome.damage.dealt == 2
    assert not state.hand(P1) and state.stored_under(ox) == (wine,)


@pytest.mark.parametrize("operation", [CardOperation.USE, CardOperation.PLAY])
def test_assistance_never_projects_provider_storage_and_retains_material_operator(
    operation: CardOperation,
) -> None:
    public = []
    for face in ("闪", "杀"):
        runtime, log, ids, _ = _build_runtime(
            hands={1: (), 2: (), 3: (OX, face)},
            factions={1: "魏", 2: "群", 3: "魏"},
            skills={1: (HUJIA,)},
            actions={1: ("assist",), 3: ("card",)},
            seats=(1, 2, 3),
        )
        runtime.observer = build_production_observation
        state = runtime.state
        helper = PlayerId(3)
        ox, pay = ids[3]
        state.move_cards((ox,), ZoneRef(ZoneKind.EQUIPMENT, helper))
        state.move_cards((pay,), STORAGE, container=ox)
        assert not state.hand(helper)
        request = CardRequest(
            player=P1,
            names=frozenset(("闪",)),
            operation=operation,
            prompt="需要回应",
            options_prompt="选择",
            label_prefix="回应",
            reason="test.storage/assist",
        )
        ctx = RuleContext(runtime)
        public.append(build_production_observation(runtime, P1))
        committed = drive(runtime, ctx.request_card(request))
        decisions = [r for r in log.ordered() if isinstance(r, DecisionRecord)]
        public.append(decisions[0].view)
        assert decisions[0].player == P1 and "warehouse" not in repr(decisions[0].view)
        if face == "杀":
            assert committed is None and state.stored_under(ox) == (pay,) and len(decisions) == 1
            continue
        assert committed is not None and committed.logical.provided_by == helper
        assert committed.logical.operation == operation
        assert state.location_of(pay) == PROCESSING
        assert committed.moves[0].from_container_holder == helper
        assert decisions[1].player == helper
        offer = _options(decisions[1].view)[0].action
        assert isinstance(offer, CommitCardActionView)
        assert offer.materials[0].id == pay and offer.materials[0].zone == "warehouse"
    assert public[:2] == public[2:]


def test_storage_cannot_pay_hand_cost_or_be_taken_from_hand() -> None:
    runtime, rules, _, ids = _runtime({1: (OX, "杀")})
    state = runtime.state
    ox, slash = ids[1]
    state.move_cards((ox,), SLOT)
    enter_play(runtime)
    _store(rules, slash)
    assert rules.context.use_or_play_cards(P1) == (slash,)
    assert not DiscardHandCards(P1, 1, "cost", "test/cost").available(rules.context)
    assert not ObtainHandCard(P2, P1, slash).available(rules.context)
    assert state.stored_under(ox) == (slash,)
