"""Equipment-loss capabilities run for generic domain and converted-card moves."""

from __future__ import annotations

from collections.abc import Iterable

from generals.sun_quan import ZHIHENG, SunQuan
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import EventRecord
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.authoring import BoundPlayer, General
from sgs.rules.sdk import (
    ContentRegistry,
    ExtensionPackage,
    RuleBook,
    Skill,
    VirtualCard,
)
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1 = PlayerId(1)
SILVER_LION = "白银狮子"
CONVERT = SkillId("test.equipment-loss.convert")


def _book(general: type[object]) -> RuleBook:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.equipment-loss-moves",
        version="1",
        generals=(general,),
    )
    registry.install(package, digest="e" * 64)
    return RuleBook(registry.resolve())


class _ChooseFirstSubset:
    def __call__(
        self, observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        del observation
        assert request.context.reason == "standard.zhiheng/discard"
        assert view.kind == "subset" and view.options
        return Selection("list", items=(pick(view.options[0].handle),))


class _ConvertEquipment(General):
    id = "test.equipment_loss.convert_equipment"
    name = "convert-equipment"
    faction = "test"
    max_health = 4

    convert_skill = Skill("装备转化", id=CONVERT)

    @convert_skill.view_as()
    def convert(self: BoundPlayer, use: str) -> Iterable[VirtualCard]:
        if use == "play" and self.equipment:
            return (VirtualCard(name="杀", materials=(self.equipment[0],), use=use),)
        return ()


def _events(recorder: MemoryRecorder) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def test_zhiheng_discarding_equipped_silver_lion_runs_loss_recovery() -> None:
    runtime, rules, recorder, _ids = _runtime(
        {1: ()},
        seats=(1, 2),
        triggers=_book(SunQuan),
        policies={P1: ScriptedPolicy(_ChooseFirstSubset())},
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, ZHIHENG))
    silver = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == SILVER_LION
    )
    state.move_cards((silver,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    state.players[P1].health = 3
    enter_play(runtime, P1, 1)
    active_actions = tuple(
        action
        for action in generate_play_actions(rules, P1).iter_actions()
        if isinstance(action, UseActive) and action.skill == ZHIHENG
    )
    assert len(active_actions) == 1

    drive(runtime, execute_play_action(rules, P1, active_actions[0]))

    assert state.players[P1].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (silver,)
    assert len(state.hand(P1)) == 1
    healed = [
        event for event in _events(recorder) if event.timing == "healed" and event.targets == (P1,)
    ]
    assert len(healed) == 1
    [changed] = [item for item in _events(recorder) if item.timing == "health.changed"]
    for event in (changed, healed[0]):
        assert event.source_skill is None and event.payload["source_equipment"] == silver
        assert event.invocation_id is not None
    assert state.invariant_violations() == []


def test_commit_converted_equipment_runs_loss_recovery_before_commit_fact() -> None:
    runtime, rules, recorder, _ids = _runtime(
        {1: ()},
        seats=(1, 2),
        triggers=_book(_ConvertEquipment),
    )
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(1, CONVERT))
    silver = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == SILVER_LION
    )
    state.move_cards((silver,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    state.players[P1].health = 3

    committed = drive(
        runtime,
        rules.context.commit_card(
            P1,
            "杀",
            (silver,),
            source_skill=CONVERT,
            source_instance=1,
            reason="测试装备转化",
        ),
    )

    assert committed.logical.materials == (silver,)
    assert state.players[P1].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (silver,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    events = _events(recorder)
    healed = next(event for event in events if event.timing == "healed" and event.targets == (P1,))
    committed_event = next(event for event in events if event.timing == "card_committed")
    assert healed.seq < committed_event.seq
    assert state.invariant_violations() == []
