"""寒冰剑 stops its sequential discard choices when a discard event ends settlement."""

from __future__ import annotations

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import EventRecord
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.identity import Victory, VictoryReason, WinningSide
from sgs.rules.standard_military.basic import (
    PEACH,
    SLASH,
    WINE,
    BasicUseStatus,
)
from sgs.rules.standard_military.identity import identity_victory
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_rule_multi_target_death import KillTargetOnEvent
from tests.test_standard_military_identity_rules import (
    P1,
    P2,
    REBELS,
    _identity_runtime,
)

HANBING = "寒冰剑"
HANBING_REASON = "standard_military.weapon/hanbing_sword"
HANBING_CHOICE_REASON = "standard_military.weapon/hanbing_sword_choice"
DISCARD_REASON = "standard_military.weapon/Ice Sword discards target card"


class _HanbingPolicy:
    def __init__(self) -> None:
        self.choices = 0

    def __call__(
        self, observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert observation.observer == P1
        reason = request.context.reason
        if reason == HANBING_REASON:
            assert view.kind == "options"
            assert [option.label for option in view.options] == ["发动寒冰剑", "不发动"]
            return pick(view.options[0].handle)
        assert reason == HANBING_CHOICE_REASON
        self.choices += 1
        assert view.kind == "options" and view.options
        return pick(view.options[0].handle)


def _equip_from_deck(state: GameState, player: PlayerId, name: str) -> CardId:
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def test_hanbing_sword_stops_second_choice_after_terminal_in_first_discard() -> None:
    policy = _HanbingPolicy()
    runtime, rules, recorder, ids = _identity_runtime(
        {1: (SLASH,), 2: (PEACH, WINE)},
        policies={P1: ScriptedPolicy(policy)},
    )
    state = runtime.state
    slash = ids[1][0]
    first, second = ids[2]
    _equip_from_deck(state, P1, HANBING)
    runtime.change_health(P1, -4, reason="test setup")
    runtime.triggers = KillTargetOnEvent(
        lambda event: (
            event.timing == "cards_moved" and event.payload.get("reason") == DISCARD_REASON
        ),
        P1,
    )
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.PREVENTED
    assert outcome.prevented_by == HANBING
    assert outcome.discarded_cards == (first,)
    assert policy.choices == 1
    assert not state.players[P1].alive
    assert state.hand(P2) == (second,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (slash,)
    assert identity_victory(runtime) == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    victory = next(event for event in events if event.timing == "identity.victory")
    assert not [event for event in events if event.seq > victory.seq]
    assert state.invariant_violations() == []
