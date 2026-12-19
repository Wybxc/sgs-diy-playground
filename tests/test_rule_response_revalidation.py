"""Response commitments revalidate processing ownership and terminal closure."""

from __future__ import annotations

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import EventRecord, ResolutionRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.identity import Victory, VictoryReason, WinningSide
from sgs.rules.standard_military.identity import identity_victory
from sgs.rules.standard_military.tricks import TrickCardRules, TrickRuleViolation
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_rule_equipment_revalidation import MoveCardOnCommit
from tests.test_rule_multi_target_death import KillTargetOnEvent
from tests.test_standard_military_identity_rules import (
    P1,
    P4,
    P5,
    P6,
    REBELS,
    _identity_runtime,
)


def _accept_first_option(
    observation: Observation, request: DecisionRequest, view: ChoiceView
) -> Selection:
    del observation
    assert request.context.reason in {
        "standard_military.tricks/duel_slash",
        "standard_military.tricks/archery_evade",
        "standard_military.tricks/nullify",
        "standard_military.tricks/borrow_sword_slash",
    }
    assert view.kind == "optional" and view.children
    inner = view.children[0]
    assert inner.kind == "options" and inner.options
    return Selection("some", items=(pick(inner.options[0].handle),))


def _events(recorder: MemoryRecorder) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def _opened_resolutions_after_victory(recorder: MemoryRecorder) -> list[ResolutionRecord]:
    victory = next(record for record in _events(recorder) if record.timing == "identity.victory")
    return [
        record
        for record in recorder.records
        if isinstance(record, ResolutionRecord)
        and record.action == "opened"
        and record.seq > victory.seq
    ]


def test_nullification_material_removed_from_processing_is_rejected_not_discarded_again() -> None:
    runtime, _rules, _recorder, ids = _identity_runtime(
        {4: ("万箭齐发",), 5: ("无懈可击",)},
        policies={P5: ScriptedPolicy(_accept_first_option)},
    )
    state = runtime.state
    archery, nullify = ids[4][0], ids[5][0]
    trigger = MoveCardOnCommit(
        source_card=nullify,
        card=nullify,
        destination=ZoneRef(ZoneKind.HAND, P6),
    )
    runtime.triggers = trigger
    enter_play(runtime, P4, 1)

    with pytest.raises(TrickRuleViolation, match="no longer in processing"):
        drive(runtime, TrickCardRules(runtime).use_archery(P4, archery))

    assert trigger.applied
    assert state.hand(P6) == (nullify,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (archery,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.invariant_violations() == []


def test_terminal_victory_during_duel_slash_commit_opens_no_response_use() -> None:
    runtime, _rules, recorder, ids = _identity_runtime(
        {1: ("决斗",), 4: ("杀",)},
        policies={P4: ScriptedPolicy(_accept_first_option)},
    )
    state = runtime.state
    duel, slash = ids[1][0], ids[4][0]
    runtime.change_health(P1, -4, reason="test setup")
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "card_committed" and event.source_card == slash,
        P1,
    )
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, TrickCardRules(runtime).use_duel(P1, duel, P4))

    assert outcome == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (duel, slash)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert _opened_resolutions_after_victory(recorder) == []
    assert state.invariant_violations() == []


def test_terminal_victory_during_evade_response_commit_opens_no_response_use() -> None:
    runtime, _rules, recorder, ids = _identity_runtime(
        {4: ("万箭齐发",), 5: ("闪",)},
        policies={P5: ScriptedPolicy(_accept_first_option)},
    )
    state = runtime.state
    archery, evade = ids[4][0], ids[5][0]
    runtime.change_health(P1, -4, reason="test setup")
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "card_committed" and event.source_card == evade,
        P1,
    )
    enter_play(runtime, P4, 1)

    outcome = drive(runtime, TrickCardRules(runtime).use_archery(P4, archery))

    assert outcome == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (archery, evade)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert _opened_resolutions_after_victory(recorder) == []
    assert state.invariant_violations() == []


def test_terminal_victory_during_borrow_sword_slash_commit_returns_unavailable() -> None:
    runtime, _rules, recorder, ids = _identity_runtime(
        {1: ("借刀杀人",), 4: ("杀",)},
        policies={P4: ScriptedPolicy(_accept_first_option)},
    )
    state = runtime.state
    borrow, slash = ids[1][0], ids[4][0]
    weapon = next(
        card
        for card in state.cards_in(ZoneRef(ZoneKind.DECK))
        if state.cards[card].name == "诸葛连弩"
    )
    state.move_cards((weapon,), ZoneRef(ZoneKind.EQUIPMENT, P4))
    runtime.change_health(P1, -4, reason="test setup")
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "card_committed" and event.source_card == slash,
        P1,
    )
    enter_play(runtime, P1, 1)

    outcome = drive(
        runtime,
        TrickCardRules(runtime).use_borrow_sword(P1, borrow, P4, P5),
    )

    assert outcome == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P4)) == (weapon,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (borrow, slash)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert _opened_resolutions_after_victory(recorder) == []
    assert state.invariant_violations() == []
