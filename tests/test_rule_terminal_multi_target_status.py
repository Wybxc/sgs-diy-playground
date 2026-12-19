"""Terminal closure marks interrupted multi-target trick outcomes unavailable."""

from __future__ import annotations

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.identity import Victory, VictoryReason, WinningSide
from sgs.rules.standard_military.identity import identity_victory
from sgs.rules.standard_military.tricks import (
    ARCHERY,
    HARVEST,
    IRON_CHAIN,
    PEACH_GARDEN,
    TrickCardRules,
    TrickUseStatus,
)
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_rule_multi_target_death import KillTargetOnEvent
from tests.test_standard_military_identity_rules import (
    P1,
    P4,
    P5,
    REBELS,
    _identity_runtime,
)

NULLIFY_REASON = "standard_military.tricks/nullify"
GAIN_REASON = "standard_military.tricks/Harvest gains chosen revealed card"


def _accept_nullify(
    observation: Observation, request: DecisionRequest, view: ChoiceView
) -> Selection:
    del observation
    assert request.context.reason == NULLIFY_REASON
    assert view.kind == "optional" and view.children
    inner = view.children[0]
    return Selection("some", items=(pick(inner.options[0].handle),))


def _victory() -> Victory:
    return Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )


def test_archery_terminal_during_target_damage_returns_unavailable_with_partial_results() -> None:
    runtime, _rules, _recorder, ids = _identity_runtime({4: (ARCHERY,)})
    state = runtime.state
    archery = ids[4][0]
    runtime.change_health(P1, -4, reason="test setup")
    enter_play(runtime, P4, 1)

    outcome = drive(runtime, TrickCardRules(runtime).use_archery(P4, archery))

    assert outcome.status is TrickUseStatus.UNAVAILABLE
    assert [result.target for result in outcome.results] == [
        PlayerId(5),
        PlayerId(6),
        PlayerId(7),
        PlayerId(8),
        P1,
    ]
    assert identity_victory(runtime) == _victory()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (archery,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.invariant_violations() == []


def test_peach_garden_terminal_during_recovery_returns_unavailable_with_partial_results() -> None:
    runtime, _rules, _recorder, ids = _identity_runtime({4: (PEACH_GARDEN,)})
    state = runtime.state
    peach_garden = ids[4][0]
    runtime.change_health(P1, -4, reason="test setup")
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "healed" and event.targets == (P1,),
        P1,
    )
    enter_play(runtime, P4, 1)

    outcome = drive(runtime, TrickCardRules(runtime).use_peach_garden(P4, peach_garden))

    assert outcome.status is TrickUseStatus.UNAVAILABLE
    assert [result.target for result in outcome.results] == [
        P4,
        P5,
        PlayerId(6),
        PlayerId(7),
        PlayerId(8),
        P1,
    ]
    assert outcome.results[-1].recovery is not None
    assert identity_victory(runtime) == _victory()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (peach_garden,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.invariant_violations() == []


def test_iron_chain_terminal_during_target_nullification_returns_unavailable() -> None:
    runtime, _rules, _recorder, ids = _identity_runtime(
        {4: (IRON_CHAIN,), 5: ("无懈可击",)},
        policies={P5: ScriptedPolicy(_accept_nullify)},
    )
    state = runtime.state
    iron_chain = ids[4][0]
    nullify = ids[5][0]
    runtime.change_health(P1, -4, reason="test setup")
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "card_committed" and event.source_card == nullify,
        P1,
    )
    enter_play(runtime, P4, 1)

    outcome = drive(
        runtime,
        TrickCardRules(runtime).use_iron_chain(P4, iron_chain, (P5,)),
    )

    assert outcome.status is TrickUseStatus.UNAVAILABLE
    assert outcome.results == ()
    assert identity_victory(runtime) == _victory()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (iron_chain, nullify)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.invariant_violations() == []


def test_harvest_terminal_during_target_gain_returns_unavailable_with_partial_results() -> None:
    runtime, _rules, _recorder, ids = _identity_runtime({4: (HARVEST,)})
    state = runtime.state
    harvest = ids[4][0]
    runtime.change_health(P1, -4, reason="test setup")
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "cards_moved" and event.payload.get("reason") == GAIN_REASON,
        P1,
    )
    enter_play(runtime, P4, 1)

    outcome = drive(runtime, TrickCardRules(runtime).use_harvest(P4, harvest))

    assert outcome.status is TrickUseStatus.UNAVAILABLE
    assert len(outcome.revealed) == 8
    assert [result.target for result in outcome.results] == [P4]
    assert outcome.results[0].chosen is not None
    assert identity_victory(runtime) == _victory()
    assert harvest in state.cards_in(ZoneRef(ZoneKind.PROCESSING))
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.invariant_violations() == []
