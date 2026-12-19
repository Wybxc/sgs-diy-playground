"""Trick plans revalidate committed materials before opening effect frames."""

from __future__ import annotations

from typing import Any

import pytest

from sgs.contracts.trace import EventRecord, ResolutionRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.identity import Victory, VictoryReason, WinningSide
from sgs.rules.standard_military.delayed import DelayedTrickUseStatus
from sgs.rules.standard_military.identity import identity_victory
from sgs.rules.standard_military.tricks import (
    TrickCardRules,
    TrickRuleViolation,
    TrickUseStatus,
)
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import drive, enter_play
from tests.test_rule_equipment_revalidation import MoveCardOnCommit
from tests.test_rule_multi_target_death import KillTargetOnEvent
from tests.test_standard_military_identity_rules import (
    P1,
    P4,
    P5,
    P6,
    P8,
    REBELS,
    _identity_runtime,
)

TRICK_NAMES = (
    "无中生有",
    "决斗",
    "火攻",
    "过河拆桥",
    "顺手牵羊",
    "五谷丰登",
    "铁索连环",
    "借刀杀人",
    "桃园结义",
    "南蛮入侵",
    "万箭齐发",
    "乐不思蜀",
)


def _run_trick(name: str, runtime: Any, card: Any) -> Any:
    state = runtime.state
    rules = TrickCardRules(runtime)
    if name == "无中生有":
        return rules.use_insight(P1, card)
    if name == "决斗":
        return rules.use_duel(P1, card, P4)
    if name == "火攻":
        return rules.use_fire_attack(P1, card, P4)
    if name == "过河拆桥":
        return rules.use_dismantle(P1, card, P4)
    if name == "顺手牵羊":
        return rules.use_snatch(P1, card, P8)
    if name == "五谷丰登":
        return rules.use_harvest(P1, card)
    if name == "铁索连环":
        return rules.use_iron_chain(P1, card, (P4,))
    if name == "借刀杀人":
        weapon = next(
            held
            for held in state.cards_in(ZoneRef(ZoneKind.DECK))
            if state.cards[held].name == "诸葛连弩"
        )
        state.move_cards((weapon,), ZoneRef(ZoneKind.EQUIPMENT, P4))
        return rules.use_borrow_sword(P1, card, P4, P5)
    if name == "桃园结义":
        return rules.use_peach_garden(P1, card)
    if name == "南蛮入侵":
        return rules.use_savage(P1, card)
    if name == "万箭齐发":
        return rules.use_archery(P1, card)
    assert name == "乐不思蜀"
    return rules.use_indulgence(P1, card, P4)


def _events(recorder: MemoryRecorder) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def _opened_effect_frames_after_victory(recorder: MemoryRecorder) -> list[ResolutionRecord]:
    victory = next(record for record in _events(recorder) if record.timing == "identity.victory")
    return [
        record
        for record in recorder.records
        if isinstance(record, ResolutionRecord)
        and record.frame_kind == "card_effect"
        and record.action == "opened"
        and record.seq > victory.seq
    ]


@pytest.mark.parametrize("name", TRICK_NAMES)
def test_terminal_on_main_trick_commit_returns_unavailable_without_effect_frame(
    name: str,
) -> None:
    runtime, _rules, recorder, ids = _identity_runtime({1: (name,), 4: ("杀",), 8: ("酒",)})
    state = runtime.state
    card = ids[1][0]
    runtime.change_health(P1, -4, reason="test setup")
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "card_committed" and event.source_card == card,
        P1,
    )
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, _run_trick(name, runtime, card))

    expected_status = (
        DelayedTrickUseStatus.UNAVAILABLE if name == "乐不思蜀" else TrickUseStatus.UNAVAILABLE
    )
    assert outcome.status is expected_status
    assert outcome.effects == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (card,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.JUDGE, P4)) == ()
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert _opened_effect_frames_after_victory(recorder) == []
    assert state.invariant_violations() == []


@pytest.mark.parametrize("name", TRICK_NAMES)
def test_main_trick_material_moved_on_commit_is_rejected_before_effect(name: str) -> None:
    runtime, _rules, _recorder, ids = _identity_runtime({1: (name,), 4: ("杀",), 8: ("酒",)})
    state = runtime.state
    card = ids[1][0]
    trigger = MoveCardOnCommit(
        source_card=card,
        card=card,
        destination=ZoneRef(ZoneKind.HAND, P6),
    )
    runtime.triggers = trigger
    enter_play(runtime, P1, 1)

    with pytest.raises(TrickRuleViolation, match="no longer in processing"):
        drive(runtime, _run_trick(name, runtime, card))

    assert trigger.applied
    assert state.hand(P6) == (card,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.invariant_violations() == []
