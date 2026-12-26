"""Fixed-size material selection on the production entry points. See sn=114 and sn=123."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

from sgs.contracts.action import CommitCardActionView, UseCardActionView
from sgs.contracts.ids import CardId, SkillId
from sgs.contracts.trace import DecisionRecord, EventRecord, StateRecord, apply_operations
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.authoring import BoundPlayer, General, Skill, view_as
from sgs.rules.domain import (
    CapabilityCategory,
    CardOperation,
    CommitCard,
    DisableCapabilities,
    RuleViolation,
    ViewAsContext,
    virtual_card_offers,
)
from sgs.rules.sdk import ContentError, RuleDefinitionError, VirtualCard
from sgs.rules.standard_military.actions import describe_play_action_view, generate_play_actions
from sgs.rules.standard_military.basic import BasicUseStatus
from sgs.rules.standard_military.observation import build_production_observation
from sgs.rules.standard_military.tricks import TrickCardRules
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from tests.helpers import drive, enter_play
from tests.test_s0_reference_daqiao_guose_evidence import _find_card
from tests.test_s0_reference_general_evidence import _book, _grant
from tests.test_standard_military_basic_rules import _runtime
from tests.test_standard_military_warehouse import (
    DISCARD,
    OTHER,
    OX,
    OX_MARK,
    P1,
    P2,
    PROCESSING,
    SLOT,
    STORAGE,
)

SPEAR = "丈八蛇矛"
PAIR = SkillId("test.materials.pair")
ALL = SkillId("test.materials.all")
BAD = SkillId("test.materials.bad")


class _Pair(General):
    """Synthetic design. Combine a diamond equip with one diamond hand material."""

    id = "test.materials.smith"
    name = "铸火"
    faction = "test"
    max_health = 4
    pair = Skill("合辉", id=PAIR)

    @pair.view_as(material_count=2)
    def convert(self: BoundPlayer, use: str) -> tuple[VirtualCard, ...]:
        return tuple(
            VirtualCard("火杀", (equip, material), use)
            for equip in self.equipment
            for material in self.view_as_hand
            if self.card(equip).suit == self.card(material).suit == "diamond"
        )

    @view_as(ALL, "尽出")
    def all_cards(self: BoundPlayer, use: str) -> tuple[VirtualCard, ...]:
        # Legacy all-hand semantics must never see the supplemental pool.
        context = self.view_as_context
        assert context is None or not context.storage_for(self.id)
        return (VirtualCard("杀", self.hand, use),) if self.hand else ()


def _smith():
    book = _book(_Pair)
    runtime, rules, log, ids = _runtime({1: (OX,)}, triggers=book)
    runtime.observer = build_production_observation
    state = runtime.state
    [ox] = ids[1]
    state.move_cards((ox,), SLOT)
    payment = _find_card(state, name="杀", suit="diamond")
    spare = _find_card(state, name="桃", suit="heart")
    state.move_cards((payment, spare), STORAGE, container=ox)
    _grant(state, P1, PAIR)
    state.players[P1].skills.append(SkillGrant(2, ALL))
    enter_play(runtime)
    return runtime, rules, log, ox, payment, spare


def test_combined_container_and_stored_conversion_commits_before_remaining_loss() -> None:
    runtime, rules, log, ox, payment, spare = _smith()
    state = runtime.state
    cap = _Pair.compile().skills[0].view_as_capability
    assert cap is not None and cap.material_count == 2
    assert state.hand(P1) == ()
    assert not runtime.triggers.virtual_cards(state, P1, "play")
    choices = [
        a
        for a in generate_play_actions(rules, P1)
        if isinstance(a, UseCardRequest) and a.source_skill
    ]
    [action] = choices
    assert action.source_skill == PAIR and action.source_instance == 1
    assert action.name == "火杀" and action.materials == (ox, payment)
    view = describe_play_action_view(rules, action)
    assert isinstance(view, UseCardActionView)
    assert [m.zone for m in view.materials] == ["equipment", "warehouse"]
    snapshot = state.snapshot()
    start = len(log.records)
    result = drive(runtime, use_card(rules, action))
    assert result.outcome.status is BasicUseStatus.DAMAGED
    assert state.players[P2].health == 3
    assert result.use.logical.materials == (ox, payment)
    first, second = result.committed.moves
    assert first.from_zone == SLOT and second.from_zone == STORAGE
    assert second.from_container == ox and second.from_container_holder == P1
    assert state.cards_in(DISCARD) == (spare, ox, payment)
    assert not state.containers and not state.cards_in(PROCESSING) and state.marks[OX_MARK] == 1
    events = []
    for record in log.ordered()[start:]:
        if isinstance(record, StateRecord):
            apply_operations(snapshot, record.operations)
        if isinstance(record, EventRecord) and record.timing == "cards_moved":
            events.append(record)
    outer, loss, settlement = events
    assert loss.parent == outer.id and outer.seq < loss.seq < settlement.seq
    assert [[m["card"] for m in e.payload["moves"]] for e in events] == [
        [ox, payment],
        [spare],
        [ox, payment],
    ]
    assert snapshot == state.snapshot() and not state.invariant_violations()


def test_all_hand_conversion_excludes_storage_even_when_counts_happen_to_match() -> None:
    runtime, rules, _log, ox, payment, spare = _smith()
    state = runtime.state
    held = (_find_card(state, name="酒"), _find_card(state, name="闪"))
    state.move_cards(held, ZoneRef(ZoneKind.HAND, P1))
    [action] = [
        a
        for a in generate_play_actions(rules, P1)
        if isinstance(a, UseCardRequest) and a.source_skill == ALL
    ]
    assert action.materials == held
    for forged in ((payment, spare), (held[0], payment)):
        with pytest.raises(RuleViolation, match="currently offered"):
            drive(runtime, use_card(rules, replace(action, materials=forged)))
    result = drive(runtime, use_card(rules, action))
    assert result.use.logical.materials == held and state.hand(P1) == ()
    assert state.stored_under(ox) == (payment, spare)
    assert state.cards_in(DISCARD) == held


@pytest.mark.parametrize("storage_count", [1, 2])
@pytest.mark.parametrize("respond", [False, True])
def test_spear_selection_includes_authorized_storage_for_use_and_response(
    storage_count: int,
    respond: bool,
) -> None:
    runtime, rules, log, ids = _runtime({1: (OX, SPEAR, "桃", "闪"), 2: ("决斗",)})
    runtime.observer = build_production_observation
    state = runtime.state
    ox, weapon, peach, evade = ids[1]
    state.move_cards((ox, weapon), SLOT)
    materials = (peach, evade)
    state.move_cards(materials[-storage_count:], STORAGE, container=ox)
    assert state.hand(P1) == materials[:-storage_count]
    if respond:
        enter_play(runtime, 2)
        result = drive(runtime, TrickCardRules(runtime).use_duel(P2, ids[2][0], P1))
        [slash] = result.duel_slashes
        assert slash.player == P1 and slash.use.logical.operation is CardOperation.PLAY
        assert slash.use.logical.source_equipment == weapon and slash.materials == materials
        [view] = [
            o.action
            for r in log.records
            if isinstance(r, DecisionRecord) and r.player == P1
            for child in r.view.children
            for o in child.options
            if isinstance(o.action, CommitCardActionView)
        ]
    else:
        enter_play(runtime)
        [action] = [
            a
            for a in generate_play_actions(rules, P1)
            if isinstance(a, UseCardRequest) and a.source_equipment == weapon
        ]
        view = describe_play_action_view(rules, action)
        result = drive(runtime, use_card(rules, action))
        assert result.use.logical.operation is CardOperation.USE
        assert (
            result.use.logical.source_equipment == weapon
            and result.use.logical.materials == materials
        )
    assert isinstance(view, (UseCardActionView, CommitCardActionView))
    assert view.name == "杀" and tuple(m.id for m in view.materials) == materials
    assert [m.zone for m in view.materials] == ["hand"] * (2 - storage_count) + [
        "warehouse"
    ] * storage_count
    assert state.players[P2].health == 3 and state.players[P1].health == 4
    assert not state.hand(P1) and not state.stored_under(ox) and not state.invariant_violations()
    assert all(m in state.cards_in(DISCARD) for m in materials)


def test_stored_conversion_rechecks_suppression_transfer_and_retained_query() -> None:
    runtime, rules, log, ox, payment, spare = _smith()
    state = runtime.state
    context = rules.context
    [request] = [
        a
        for a in generate_play_actions(rules, P1)
        if isinstance(a, UseCardRequest) and a.source_skill == PAIR
    ]
    stale = replace(ViewAsContext.proactive(), _storage=(P1, (payment, spare)))

    def query():
        return virtual_card_offers(
            runtime.triggers, state, P1, "play", view_as=stale, context=context
        )

    assert query()[0].materials == (ox, payment)
    # An unbound inspection cannot carry a previous answer across calls.
    assert not virtual_card_offers(runtime.triggers, state, P1, "play", view_as=stale)
    disabled = drive(
        runtime,
        context.apply_rule_effect(
            subject=P1,
            source="test.storage-suppression",
            modifier=DisableCapabilities(CapabilityCategory.TREASURE),
        ),
    )

    def rejected() -> None:
        before = state.snapshot()
        start = len(log.records)
        assert not query()
        with pytest.raises(RuleViolation, match="currently offered"):
            drive(runtime, use_card(rules, request))
        reason = "not visible" if state.location_of(ox) == SLOT else "must belong"
        with pytest.raises(ValueError, match=reason):
            describe_play_action_view(rules, request)
        assert before == state.snapshot() and len(log.records) == start

    rejected()
    drive(runtime, context.revoke_rule_effect(disabled))
    assert query()[0].materials == (ox, payment)
    drive(runtime, runtime.move_cards((ox,), OTHER, reason="test: new holder"))
    rejected()
    assert state.stored_under(ox) == (payment, spare)
    state.players[P2].skills.append(SkillGrant(3, PAIR))
    enter_play(runtime, 2)
    [new] = [
        a
        for a in generate_play_actions(rules, P2)
        if isinstance(a, UseCardRequest) and a.source_skill == PAIR
    ]
    assert new.source_instance == 3 and new.materials == (ox, payment)
    result = drive(runtime, use_card(rules, new))
    assert result.committed.moves[1].from_container_holder == P2
    assert state.players[P1].health == 3 and state.invariant_violations() == []


@pytest.mark.parametrize("value", [True, False, 0, -2, 2.0, "2"])
def test_invalid_declaration_is_rejected_before_play(value: Any) -> None:
    with pytest.raises(ContentError, match="material_count"):
        view_as(BAD, "数量", material_count=value)
    with pytest.raises(ContentError, match="material_count"):
        Skill("数量", id=BAD).view_as(material_count=value)
    with pytest.raises(ValueError, match="material_count"):
        VirtualCard("杀", (CardId(1), CardId(2)), material_count=value)


@pytest.mark.parametrize(
    "defect", ["wrong_size", "undeclared", "other_player", "undeclared_card", "outside_zone"]
)
def test_provider_errors_identify_the_skill_before_any_payment(defect: str) -> None:
    size = None if defect in {"undeclared", "undeclared_card"} else 2

    class Broken(General):
        id = "test.materials.invalid"
        name = "测试"
        max_health = 4
        faction = "test"

        @view_as(BAD, "受限转化", material_count=size)
        def convert(self: BoundPlayer, use: str) -> tuple[VirtualCard, ...]:
            if defect == "wrong_size":
                return (VirtualCard("杀", self.view_as_hand[:1], use),)
            if defect == "undeclared":
                return (VirtualCard("杀", self.view_as_hand, use),)
            if defect == "undeclared_card":
                return (VirtualCard("杀", self.hand, use, material_count=1),)
            if defect == "other_player":
                return (VirtualCard("杀", self.player(P2).view_as_hand, use),)
            return (VirtualCard("杀", (self.hand[0], self.player(P2).hand[0]), use),)

    book = _book(Broken)
    runtime, rules, log, _ = _runtime({1: ("桃",), 2: ("闪",)}, triggers=book)
    _grant(runtime.state, P1, BAD)
    enter_play(runtime)
    before = runtime.state.snapshot()
    start = len(log.records)
    error = {
        "wrong_size": (ContentError, "expected 2 materials"),
        "undeclared": (RuleViolation, "view_as_hand"),
        "other_player": (RuleViolation, "view_as_hand"),
        "undeclared_card": (ContentError, "declare material_count"),
        "outside_zone": (RuleDefinitionError, "hand or equipment"),
    }
    cls, match = error[defect]
    with pytest.raises(cls, match=f"test.materials.bad.*{match}"):
        generate_play_actions(rules, P1)
    assert before == runtime.state.snapshot() and len(log.records) == start


@pytest.mark.parametrize("count", [None, 2])
def test_legacy_provider_cannot_claim_storage_by_returning_an_exact_tuple(
    count: int | None,
) -> None:
    runtime, rules, log, ox, payment, _spare = _smith()

    class ForgedSource:
        def virtual_cards(self, *_args: Any) -> tuple[VirtualCard, ...]:
            return (
                VirtualCard(
                    "火杀",
                    (ox, payment),
                    source_skill=PAIR,
                    source_instance=1,
                    material_count=count,
                ),
            )

    runtime.triggers = ForgedSource()
    start = len(log.records)
    state = runtime.state
    before = state.snapshot()
    forged = CommitCard(
        P1,
        "火杀",
        (ox, payment),
        source_skill=PAIR,
        source_instance=1,
        _view_as_context=ViewAsContext.proactive(),
    )
    with pytest.raises(RuleViolation, match="requires a live fixed-size offer"):
        forged.preview(rules.context)
    assert state.snapshot() == before and len(log.records) == start
