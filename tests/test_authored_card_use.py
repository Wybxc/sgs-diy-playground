"""Authors can request complete production card uses without hand-built settlement."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any, cast

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, RuleEffectRecord
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.authoring import (
    BoundPlayer,
    General,
    ResponsePurpose,
    ResponseRuleModifier,
    ResponseRuleOp,
    RuleViolation,
    Skill,
)
from sgs.rules.domain import (
    CARD_TARGET_EVENT,
    CardColor,
    CardFace,
    CardOperation,
    RuleContext,
    SkillContext,
    UseCardRequest,
    rule_effect_ledger,
)
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook, SelectOwnCards
from sgs.rules.sdk.types import CardZone, SelectedCards, VirtualCard
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.basic import EVADE, SLASH, BasicUseStatus
from tests.helpers import ScriptedPolicy, build_runtime, drive, enter_play
from tests.test_standard_military_basic_rules import _accept_first, _runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
MOU_CI = SkillId("test.authored.mou_ci")
FAR_MOU_CI = SkillId("test.authored.far_mou_ci")
FORGED = SkillId("test.authored.forged")
REWRITES_FACE = SkillId("test.authored.rewrites_face")
OTHER_SKILL = SkillId("test.authored.other")
_REWRITE_FACE = CardFace(SLASH, suit=None, rank=None, color=CardColor.BLACK)


def _book(*generals: type[General]) -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.authored-card-use",
            version="1",
            generals=generals,
        ),
        digest="7" * 64,
    )
    return RuleBook(registry.resolve())


def _equip_from_deck(runtime: Any, player: PlayerId, name: str) -> int:
    state = runtime.state
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def _active_action(rules: Any, player: PlayerId, skill: SkillId) -> UseActive:
    matches = [
        action
        for action in generate_play_actions(rules, player).iter_actions()
        if isinstance(action, UseActive) and action.skill == skill
    ]
    assert len(matches) == 1
    return matches[0]


def _select_first_list(
    observation: Observation, request: DecisionRequest, choice: ChoiceView
) -> Selection:
    if choice.kind == "subset":
        return Selection("list", items=(pick(choice.options[0].handle),))
    return _accept_first(observation, request, choice)


class _MouCiGeneral(General):
    id = "test.authored.mou-ci"
    name = "mou-ci-general"
    faction = "test"
    max_health = 4

    mou_ci = Skill("谋刺", id=MOU_CI)

    @mou_ci.view_as()
    def equips_as_slash(self: BoundPlayer, use: str) -> Iterable[VirtualCard]:
        if use != "play":
            return ()
        return tuple(VirtualCard(name=SLASH, materials=(card,), use=use) for card in self.equipment)

    @mou_ci.active(
        offer="谋刺：取用装备区一张牌视为【杀】并禁止本次响应",
        when=lambda self: self.is_play_phase() and bool(self.equipment),
        parameters=SelectOwnCards(
            prompt="谋刺：选择一件装备作为转化材料",
            zones=frozenset({CardZone.EQUIPMENT}),
            minimum=1,
            maximum=1,
            key="material",
            options_prompt="谋刺：请选择装备区的材料",
        ),
    )
    async def mou_ci_now(self: BoundPlayer, selected: SelectedCards) -> None:
        owner = self.id
        instance = self.instance
        effect = await self.apply_rule_effect(
            ResponseRuleModifier(
                op=ResponseRuleOp.FORBID,
                when=lambda query: (
                    query.purpose is ResponsePurpose.EVADE
                    and query.source_skill == MOU_CI
                    and query.source_instance == instance
                    and query.source is not None
                    and query.source.id == owner
                    and query.responder.id != owner
                ),
                layer=30,
                reason="谋刺：本次转化【杀】的响应窗口关闭",
            )
        )
        try:
            await self.use_card(
                SLASH,
                selected.cards,
                (P2,),
                converted=True,
                reason="test.authored.mou_ci/use",
            )
        finally:
            await self.revoke_rule_effect(effect)


class _FaceRewriteGeneral(General):
    id = "test.authored.face-rewrite"
    name = "face-rewrite-general"
    faction = "test"
    max_health = 4

    rewrite = Skill("改色转化", id=REWRITES_FACE)

    @rewrite.view_as()
    def convert_two_hand_cards(self: BoundPlayer, use: str) -> Iterable[VirtualCard]:
        cards = tuple(self.hand)
        if use != "play" or len(cards) != 2:
            return ()
        return (
            VirtualCard(
                name=SLASH,
                materials=cards,
                use=use,
                effective_face=_REWRITE_FACE,
            ),
        )


def test_authored_view_as_preserves_effective_face_into_production_card_target() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (SLASH, "酒"), 2: ()},
        triggers=_book(_FaceRewriteGeneral),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, REWRITES_FACE))
    enter_play(runtime, 1, 1)
    converted = next(
        action
        for action in generate_play_actions(rules, P1).iter_actions()
        if isinstance(action, UseCardRequest)
        and action.source_skill == REWRITES_FACE
        and action.targets == (P2,)
    )

    drive(runtime, execute_play_action(rules, P1, converted))

    assert converted.materials == tuple(ids[1])
    assert state.players[P2].health == 3
    [target] = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == CARD_TARGET_EVENT
    ]
    assert target.payload["black"] is True
    assert target.payload["color"] == "black"
    assert target.payload["color_resolved"] is True


def test_author_use_card_runs_full_converted_production_resolution_and_revokes_window() -> None:
    runtime, rules, recorder, _ids = _runtime(
        {1: (SLASH,), 2: (EVADE, EVADE)},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(_select_first_list)},
        triggers=_book(_MouCiGeneral),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, MOU_CI))
    armor = _equip_from_deck(runtime, P1, "八卦阵")
    physical_slash = _ids[1][0]
    enter_play(runtime, 1, 1)
    action = _active_action(rules, P1, MOU_CI)

    drive(runtime, execute_play_action(rules, P1, action))

    assert state.players[P2].health == 3
    assert state.hand(P2) == tuple(_ids[2])
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert armor in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert rule_effect_ledger(runtime).active == ()
    assert state.invariant_violations() == []

    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    response_decisions = [
        record
        for record in decisions
        if record.player == P2 and record.context == "standard_military.basic/evade"
    ]
    assert response_decisions == []
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    committed = next(record for record in events if record.timing == "card_committed")
    assert committed.source_skill == MOU_CI
    assert committed.source_card is None
    assert committed.payload["name"] == SLASH
    assert committed.payload["materials"] == [int(armor)]
    assert committed.payload["source_instance"] == 1
    assert committed.payload["virtual"] is True
    effect_records = [record for record in recorder.records if isinstance(record, RuleEffectRecord)]
    assert [record.action for record in effect_records] == ["applied", "revoked"]
    assert effect_records[0].source.startswith(f"skill:{MOU_CI}#instance:1@invocation:")
    assert effect_records[0].modifier_kind == "response_rule"

    # Once the authored use completes, the response restriction is gone and
    # the next ordinary Slash can be answered with an Evade.
    enter_play(runtime, P1, 2)
    outcome = drive(runtime, rules.use_slash(P1, physical_slash, P2))
    assert outcome.status is BasicUseStatus.EVADED
    assert len(state.hand(P2)) == 1
    assert state.players[P2].health == 3


class _FarMouCiGeneral(General):
    id = "test.authored.far-general"
    name = "far-general"
    faction = "test"
    max_health = 4

    far = Skill("远刺", id=FAR_MOU_CI)

    @far.view_as()
    def equipment_as_slash(self: BoundPlayer, use: str) -> Iterable[VirtualCard]:
        if use != "play":
            return ()
        return tuple(VirtualCard(name=SLASH, materials=(card,), use=use) for card in self.equipment)

    @far.active(
        offer="远刺：超距使用",
        when=lambda self: self.is_play_phase() and bool(self.equipment),
        parameters=SelectOwnCards(
            prompt="远刺：选择装备",
            zones=frozenset({CardZone.EQUIPMENT}),
            key="material",
        ),
    )
    async def far_now(self: BoundPlayer, selected: SelectedCards) -> None:
        await self.use_card(
            SLASH,
            selected.cards,
            (P3,),
            converted=True,
            reason="test.authored.far",
        )


def test_author_use_card_rejects_out_of_range_target_before_committing_material() -> None:
    runtime, rules, recorder, _ids = _runtime(
        {1: (), 2: (), 3: ()},
        seats=(1, 2, 3, 4),
        policies={P1: ScriptedPolicy(_select_first_list)},
        triggers=_book(_FarMouCiGeneral),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, FAR_MOU_CI))
    armor = _equip_from_deck(runtime, P1, "八卦阵")
    enter_play(runtime, 1, 1)
    action = _active_action(rules, P1, FAR_MOU_CI)
    before = state.snapshot()
    events_before = sum(isinstance(record, EventRecord) for record in recorder.records)

    with pytest.raises(RuleViolation, match="outside the base attack range"):
        drive(runtime, execute_play_action(rules, P1, action))

    assert state.snapshot() == before
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == (armor,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert rule_effect_ledger(runtime).active == ()
    assert sum(isinstance(record, EventRecord) for record in recorder.records) == events_before


class _ForgingGeneral(General):
    id = "test.authored.forging"
    name = "forging-general"
    faction = "test"
    max_health = 4

    forged = Skill("伪造归因", id=FORGED)

    @forged.active(offer="伪造归因", when=lambda self: True)
    async def forge(self: BoundPlayer) -> None:
        context = cast(SkillContext, self._context)
        request = UseCardRequest(
            user=self.id,
            name=SLASH,
            source_skill=OTHER_SKILL,
            source_instance=1,
            reason="forged attribution",
        )
        with pytest.raises(RuleViolation, match="does not match this skill invocation"):
            context.use_card(request)
        await self.set_counter("rejected", 1)


def test_forged_conversion_attribution_is_rejected_on_author_context() -> None:
    runtime, rules, _recorder, _ids = _runtime(
        {1: (), 2: ()},
        seats=(1, 2),
        triggers=_book(_ForgingGeneral),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, FORGED))
    enter_play(runtime, 1, 1)

    drive(runtime, execute_play_action(rules, P1, _active_action(rules, P1, FORGED)))

    assert runtime.counter(P1, 1, "rejected") == 1
    base = RuleContext.wrap(runtime)
    with pytest.raises(RuleViolation, match="requires an active skill invocation"):
        base.use_card(
            UseCardRequest(
                user=P1,
                name=SLASH,
                source_skill=OTHER_SKILL,
                source_instance=1,
                reason="forged base attribution",
            )
        )


def test_card_use_effect_fails_closed_without_an_installed_rule_packet_resolver() -> None:
    runtime, _rules, _recorder = build_runtime()
    context = RuleContext.wrap(runtime)
    effect = context.use_card(
        UseCardRequest(
            user=P1,
            name=SLASH,
            targets=(P2,),
            materials=(CardId(1),),
            operation=CardOperation.USE,
            reason="unconfigured resolver probe",
        )
    )

    with pytest.raises(RuleViolation, match="no card-use resolver"):
        drive(runtime, effect)
