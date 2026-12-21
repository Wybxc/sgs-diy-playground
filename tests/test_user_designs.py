"""Production checks for snapshots of the user's authored Three Kingdoms DIY designs."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pytest

from experiments.original_designs.cao_cao import MOU_CI
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord, RuleEffectRecord
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.authoring import (
    BoundPlayer,
    General,
    PublicSourceZone,
    Skill,
    UsePermission,
    UseWaiver,
)
from sgs.rules.domain import (
    CardOperation,
    CardRequest,
    ObtainPublicCard,
    ResponsePurpose,
    RuleViolation,
    UseCardRequest,
    request_card,
    rule_effect_ledger,
)
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook, VirtualCard
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.rules.standard_military.actions import execute_play_action, generate_play_actions
from sgs.rules.standard_military.basic import EVADE, PEACH, SLASH, BasicUseStatus
from sgs.rules.standard_military.usage import use_card
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _accept_first, _runtime

P1, P2, P3, P4 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4)
ROOT = Path(__file__).resolve().parents[1]
CAO_CAO_SOURCE = ROOT / "experiments" / "original_designs" / "cao_cao.py"
_SMUGGLED_RESPONSE = SkillId("test.user_designs.smuggled_response")


def _select_first_list(
    observation: Observation, request: DecisionRequest, choice: ChoiceView
) -> Selection:
    if choice.kind == "subset":
        return Selection("list", items=(pick(choice.options[0].handle),))
    return _accept_first(observation, request, choice)


def _equip(runtime: Any, player: PlayerId, name: str) -> CardId:
    state = runtime.state
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def _content() -> Any:
    return ExtensionLoader().load_paths([CAO_CAO_SOURCE])


class _SmuggledResponseGeneral(General):
    id = "test.user-design.smuggled-response"
    name = "synthetic-smuggled-response"
    faction = "test"
    max_health = 4

    smuggle = Skill("smuggle", id=_SMUGGLED_RESPONSE)

    @smuggle.view_as()
    def response_as_slash(self: BoundPlayer, use: str) -> Iterable[VirtualCard]:
        if use != "respond" or not self.equipment:
            return ()
        return (
            VirtualCard(
                name=SLASH,
                materials=(self.equipment[0],),
                use=use,
                permission=UsePermission(frozenset({UseWaiver.USE_LIMIT})),
            ),
        )


def _smuggling_book() -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.user-design.smuggled-response",
            version="1",
            generals=(_SmuggledResponseGeneral,),
        ),
        digest="9" * 64,
    )
    return RuleBook(registry.resolve())


def test_cao_cao_mou_ci_obtains_equipment_at_play_start_as_independent_ability() -> None:
    runtime, _rules, recorder, _ids = _runtime(
        {1: (), 2: (), 3: ()},
        seats=(1, 2, 3),
        policies={P1: ScriptedPolicy(_select_first_list)},
        triggers=RuleBook(_content()),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, MOU_CI))
    armor = _equip(runtime, P2, "八卦阵")

    drive(
        runtime,
        runtime.dispatch(
            "phase.start",
            actor=P1,
            targets=(P1,),
            summary="进入出牌阶段",
            payload={"player": int(P1), "phase": "play", "turn": 1, "phase_id": 1},
        ),
    )

    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == ()
    assert state.hand(P1) == (armor,)
    assert state.hand(P2) == ()
    assert state.invariant_violations() == []
    invocations = [record for record in recorder.records if isinstance(record, InvocationRecord)]
    assert [record.status for record in invocations if record.skill == MOU_CI] == [
        "opportunity",
        "started",
        "committed",
        "completed",
    ]
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    invocation_id = next(
        record.invocation_id for record in invocations if record.status == "committed"
    )
    moved = next(
        record
        for record in events
        if record.timing == "cards_moved" and record.source_skill == MOU_CI
    )
    assert moved.invocation_id == invocation_id
    [move] = moved.payload["moves"]
    assert move["card"] == int(armor)
    assert (move["from_kind"], move["from_owner"]) == ("equipment", int(P2))
    assert (move["to_kind"], move["to_owner"]) == ("hand", int(P1))
    assert rule_effect_ledger(runtime).active == ()


def test_cao_cao_mou_ci_conversion_ignores_range_and_slash_limit_and_cannot_be_answered() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (SLASH,), 2: (EVADE, EVADE), 3: (EVADE,), 4: ()},
        seats=(1, 2, 3, 4),
        triggers=RuleBook(_content()),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, MOU_CI))
    armor = _equip(runtime, P1, "八卦阵")
    physical_slash = ids[1][0]
    p3_evade = ids[3][0]
    enter_play(runtime, 1, 1)

    first = drive(runtime, rules.use_slash(P1, physical_slash, P2))
    assert first.status is BasicUseStatus.EVADED
    space = generate_play_actions(rules, P1)
    [converted] = [
        action
        for action in space.iter_actions()
        if isinstance(action, UseCardRequest)
        and action.source_skill == MOU_CI
        and action.targets == (P3,)
    ]
    assert converted.materials == (armor,)
    assert converted.permission.waives(UseWaiver.TARGET_RANGE)
    assert converted.permission.waives(UseWaiver.USE_LIMIT)
    assert len(converted.rule_effects) == 1

    drive(runtime, execute_play_action(rules, P1, converted))

    assert state.players[P2].health == 4
    assert state.players[P3].health == 3
    assert state.hand(P3) == (p3_evade,)
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    discarded = state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert physical_slash in discarded and armor in discarded
    assert state.invariant_violations() == []
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert not [
        record
        for record in decisions
        if record.player == P3 and record.context == "standard_military.basic/evade"
    ]
    effects = [record for record in recorder.records if isinstance(record, RuleEffectRecord)]
    assert [record.action for record in effects] == ["applied", "revoked"]
    assert effects[0].rule_effect_id == effects[1].rule_effect_id
    assert effects[0].correlation_use is not None and effects[0].correlation_use >= 2
    assert effects[0].source.startswith(f"skill:{MOU_CI}#instance:1")
    assert effects[0].source.endswith(f"@use:{int(effects[0].correlation_use)}")
    committed = next(
        record
        for record in recorder.records
        if isinstance(record, EventRecord)
        and record.timing == "card_committed"
        and record.source_skill == MOU_CI
    )
    assert committed.payload["virtual"] is True
    assert committed.payload["materials"] == [int(armor)]
    assert rule_effect_ledger(runtime).active == ()


def test_cao_cao_mou_ci_converts_equipment_cards_in_hand() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: ("八卦阵", "青釭剑", SLASH, "无中生有"), 2: (EVADE, EVADE)},
        seats=(1, 2),
        triggers=RuleBook(_content()),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, MOU_CI))
    armor, sword, physical_slash, insight = ids[1]
    enter_play(runtime, 1, 1)

    converted = [
        action
        for action in generate_play_actions(rules, P1).iter_actions()
        if isinstance(action, UseCardRequest)
        and action.source_skill == MOU_CI
        and action.targets == (P2,)
    ]
    assert {action.materials for action in converted} == {(armor,), (sword,)}
    assert all(
        action.name == SLASH
        and action.permission.waives(UseWaiver.TARGET_RANGE)
        and action.permission.waives(UseWaiver.USE_LIMIT)
        for action in converted
    )
    assert all(action.materials[0] not in {physical_slash, insight} for action in converted)

    chosen = next(action for action in converted if action.materials == (armor,))
    drive(runtime, execute_play_action(rules, P1, chosen))

    assert state.players[P2].health == 3
    assert armor in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert set(state.hand(P1)) == {sword, physical_slash, insight}
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert not [
        record
        for record in recorder.records
        if isinstance(record, DecisionRecord)
        and record.player == P2
        and record.context == "standard_military.basic/evade"
    ]
    effects = [record for record in recorder.records if isinstance(record, RuleEffectRecord)]
    assert [record.action for record in effects] == ["applied", "revoked"]
    assert effects[0].correlation_use is not None
    assert effects[0].correlation_use == effects[1].correlation_use
    assert effects[0].source.startswith(f"skill:{MOU_CI}#instance:1")
    assert rule_effect_ledger(runtime).active == ()
    assert state.invariant_violations() == []


def test_public_card_obtain_revalidates_live_public_zone_at_submission() -> None:
    runtime, rules, _recorder, _ids = _runtime({1: (), 2: ()}, seats=(1, 2))
    state = runtime.state
    armor = _equip(runtime, P2, "八卦阵")
    action = ObtainPublicCard(
        actor=P1,
        source_owner=P2,
        card=armor,
        source_zone=PublicSourceZone.EQUIPMENT,
        reason="测试：提交前材料离开公开区域",
    ).bind(rules.context)
    state.move_cards((armor,), ZoneRef(ZoneKind.DISCARD))
    before = state.snapshot()

    try:
        drive(runtime, action)
    except RuleViolation as error:
        assert "no longer in the declared public source zone" in str(error)
    else:
        raise AssertionError("stale public-card source must be rejected")
    assert state.snapshot() == before


def test_mou_ci_does_not_apply_a_weapon_effect_after_using_it_as_material() -> None:
    runtime, rules, recorder, _ids = _runtime(
        {1: (), 2: (EVADE,)},
        seats=(1, 2),
        triggers=RuleBook(_content()),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, MOU_CI))
    weapon = _equip(runtime, P1, "青釭剑")
    armor = _equip(runtime, P2, "仁王盾")
    enter_play(runtime, 1, 1)

    converted = next(
        action
        for action in generate_play_actions(rules, P1).iter_actions()
        if isinstance(action, UseCardRequest)
        and action.source_skill == MOU_CI
        and action.targets == (P2,)
    )
    execution = drive(runtime, use_card(rules, converted))

    assert execution.outcome.status is BasicUseStatus.INVALIDATED
    assert execution.outcome.invalidated_by == "仁王盾"
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == (armor,)
    assert weapon in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert state.players[P2].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert rule_effect_ledger(runtime).active == ()
    assert state.invariant_violations() == []
    effect_records = [record for record in recorder.records if isinstance(record, RuleEffectRecord)]
    assert {record.modifier_kind for record in effect_records} <= {"response_rule"}
    assert all(
        not record.source.startswith("standard_military.weapon/qinggang")
        for record in effect_records
    )


def test_nonmatching_response_request_ignores_proactive_conversion_declarations() -> None:
    runtime, rules, _recorder, _ids = _runtime(
        {1: (), 2: ()},
        seats=(1, 2),
        triggers=RuleBook(_content()),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, MOU_CI))
    armor = _equip(runtime, P1, "八卦阵")
    enter_play(runtime, 1, 1)

    committed = drive(
        runtime,
        request_card(
            rules.context,
            CardRequest(
                player=P1,
                names=frozenset({PEACH}),
                operation=CardOperation.USE,
                purpose=ResponsePurpose.DYING_RESCUE,
                prompt="是否打出【桃】？",
                options_prompt="请选择【桃】",
                label_prefix="打出",
                reason="test.nonmatching-response",
            ),
        ),
    )

    assert committed is None
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == (armor,)
    assert state.invariant_violations() == []


def test_matching_response_offer_still_rejects_proactive_declarations() -> None:
    book = _smuggling_book()
    runtime, rules, _recorder, _ids = _runtime(
        {1: (), 2: ()},
        seats=(1, 2),
        triggers=book,
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, _SMUGGLED_RESPONSE))
    _equip(runtime, P1, "八卦阵")
    enter_play(runtime, 1, 1)
    assert len(book.virtual_cards(state, P1, "respond")) == 1

    with pytest.raises(RuleViolation, match="cannot carry proactive use permissions"):
        drive(
            runtime,
            request_card(
                rules.context,
                CardRequest(
                    player=P1,
                    names=frozenset({SLASH}),
                    operation=CardOperation.PLAY,
                    purpose=ResponsePurpose.SLASH_PLAY,
                    prompt="是否打出【杀】？",
                    options_prompt="请选择【杀】",
                    label_prefix="打出",
                    reason="test.smuggled-response",
                ),
            ),
        )
