"""贯石斧 pays both cards atomically, then terminal settlement stops damage."""

from __future__ import annotations

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import EventRecord
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.identity import Victory, VictoryReason, WinningSide
from sgs.rules.standard_military.basic import (
    EVADE,
    PEACH,
    SLASH,
    WINE,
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

AXE = "贯石斧"
AXE_REASON = "standard_military.weapon/guan_shi_axe"
AXE_CHOICE_REASON = "standard_military.weapon/guan_shi_axe_choice"
COST_REASON = "standard_military.weapon/Guan Shi Axe discards cost card"


class _AxePolicy:
    def __init__(self) -> None:
        self.choices = 0

    def __call__(
        self, observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert observation.observer == P1
        reason = request.context.reason
        if reason == "standard_military.basic/dying_rescue":
            assert view.kind == "optional"
            return Selection("none")
        if reason == AXE_REASON:
            assert view.kind == "options"
            assert [option.label for option in view.options] == ["发动贯石斧", "不发动"]
            return pick(view.options[0].handle)
        assert reason == AXE_CHOICE_REASON
        assert view.kind == "subset"
        self.choices += 1
        return Selection(
            "list",
            items=(pick(view.options[0].handle), pick(view.options[1].handle)),
        )


def _equip_from_deck(state: GameState, name: str) -> CardId:
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    return card


def test_guan_shi_axe_stops_cost_after_terminal_in_first_discard() -> None:
    policy = _AxePolicy()
    runtime, rules, recorder, ids = _identity_runtime(
        {1: (SLASH, PEACH, WINE), 2: (EVADE,)},
        policies={P1: ScriptedPolicy(policy)},
    )
    state = runtime.state
    slash, first, second = ids[1]
    evade = ids[2][0]
    _equip_from_deck(state, AXE)
    runtime.change_health(P1, -4, reason="test setup")
    runtime.triggers = KillTargetOnEvent(
        lambda event: event.timing == "cards_moved" and event.payload.get("reason") == COST_REASON,
        P1,
    )
    enter_play(runtime, P1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome == Victory(
        WinningSide.REBELS,
        REBELS,
        VictoryReason.REBELS_ON_LORD_DEATH,
    )
    assert policy.choices == 1
    assert not state.players[P1].alive
    assert state.players[P2].health == 4
    assert state.hand(P1) == ()
    assert first in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert second in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert evade in state.cards_in(ZoneRef(ZoneKind.DISCARD))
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
