"""Production rule-layer tests for the 麒麟弓 optional mount-discard effect."""

from __future__ import annotations

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import describe
from sgs.rules.standard_military.basic import (
    EVADE,
    FIRE_SLASH,
    SLASH,
    BasicCardRules,
    BasicUseStatus,
)
from sgs.rules.standard_military.play import CHAIN_KEY, CHAIN_NAMESPACE
from sgs.rules.standard_military.tricks import BORROW_SWORD, DUEL, TrickCardRules
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime
from tests.test_standard_military_borrow_sword import (
    _equip as _borrow_equip,
)
from tests.test_standard_military_borrow_sword import (
    _runtime as _borrow_runtime,
)

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
QILIN = "麒麟弓"
QILIN_REASON = "standard_military.weapon/qilin_bow"
QILIN_CHOICE_REASON = "standard_military.weapon/qilin_bow_choice"
OFFENSIVE = "赤兔"
DEFENSIVE = "的卢"


class QilinResponder:
    """Script 麒麟弓 confirm/choose answers for the attacking player."""

    def __init__(self, *, accept: bool, mount_index: int | None = None) -> None:
        self.accept = accept
        self.mount_index = mount_index
        self.asked: list[tuple[PlayerId, str]] = []
        self.views: list[ChoiceView] = []

    def __call__(
        self, observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        reason = request.context.reason
        self.asked.append((observation.observer, reason))
        self.views.append(view)
        if reason == QILIN_REASON:
            assert observation.observer == P1
            assert view.kind == "options"
            assert [option.label for option in view.options] == ["发动麒麟弓", "不发动"]
            return pick(view.options[0 if self.accept else 1].handle)
        assert reason == QILIN_CHOICE_REASON
        assert observation.observer == P1 and self.mount_index is not None
        assert view.kind == "options"
        return pick(view.options[self.mount_index].handle)


def _runtime(
    hands: dict[int, tuple[str, ...]],
    *,
    responder: QilinResponder | None = None,
    seats: tuple[int, ...] = (1, 2),
) -> tuple[GameRuntime, BasicCardRules, MemoryRecorder, dict[int, list[CardId]]]:
    policies: dict[PlayerId, ScriptedPolicy] | None = None
    if responder is not None:
        policies = {P1: ScriptedPolicy(responder)}
    return _basic_runtime(hands, policies=policies, seats=seats)


def _equip_from_deck(state: GameState, player: PlayerId, name: str) -> CardId:
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def _decisions(recorder: MemoryRecorder) -> list[DecisionRecord]:
    return [record for record in recorder.records if isinstance(record, DecisionRecord)]


def test_qilin_bow_offers_and_discards_single_target_mount_after_damage() -> None:
    responder = QilinResponder(accept=True)
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: ()}, responder=responder)
    state = runtime.state
    slash = ids[1][0]
    _equip_from_deck(state, P1, QILIN)
    mount = _equip_from_deck(state, P2, OFFENSIVE)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert outcome.discarded_mount == mount
    assert state.players[P2].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (mount, slash)
    assert responder.asked == [(P1, QILIN_REASON)]
    [decision] = _decisions(recorder)
    assert decision.player == P1 and decision.context == QILIN_REASON


def test_qilin_bow_decline_keeps_target_mount() -> None:
    responder = QilinResponder(accept=False)
    runtime, rules, _recorder, ids = _runtime({1: (SLASH,), 2: ()}, responder=responder)
    state = runtime.state
    slash = ids[1][0]
    _equip_from_deck(state, P1, QILIN)
    mount = _equip_from_deck(state, P2, OFFENSIVE)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.discarded_mount is None
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == (mount,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (slash,)
    assert responder.asked == [(P1, QILIN_REASON)]


def test_qilin_bow_lets_owner_choose_between_two_target_mounts() -> None:
    responder = QilinResponder(accept=True, mount_index=1)
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: ()}, responder=responder)
    state = runtime.state
    slash = ids[1][0]
    _equip_from_deck(state, P1, QILIN)
    offensive = _equip_from_deck(state, P2, OFFENSIVE)
    defensive = _equip_from_deck(state, P2, DEFENSIVE)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.discarded_mount == defensive
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == (offensive,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (defensive, slash)
    assert responder.asked == [(P1, QILIN_REASON), (P1, QILIN_CHOICE_REASON)]
    choice_view = responder.views[1]
    assert [option.label for option in choice_view.options] == [
        f"坐骑：{describe(state.cards[offensive])}",
        f"坐骑：{describe(state.cards[defensive])}",
    ]
    assert [record.context for record in _decisions(recorder)] == [
        QILIN_REASON,
        QILIN_CHOICE_REASON,
    ]


def test_qilin_bow_does_not_ask_without_target_mount_or_after_evade() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH,)}, responder=None)
    state = runtime.state
    slash = ids[1][0]
    _equip_from_deck(state, P1, QILIN)
    enter_play(runtime, 1, 1)

    no_mount = drive(runtime, rules.use_slash(P1, slash, P2))

    assert no_mount.status is BasicUseStatus.DAMAGED
    assert no_mount.discarded_mount is None
    assert _decisions(recorder) == []

    responder = QilinResponder(accept=True)
    runtime2, rules2, _recorder2, ids2 = _runtime({1: (SLASH,), 2: (EVADE,)}, responder=responder)
    state2 = runtime2.state
    slash2 = ids2[1][0]
    _equip_from_deck(state2, P1, QILIN)
    mount = _equip_from_deck(state2, P2, OFFENSIVE)
    enter_play(runtime2, 1, 1)

    evaded = drive(runtime2, rules2.use_slash(P1, slash2, P2))

    assert evaded.status is BasicUseStatus.EVADED
    assert evaded.discarded_mount is None
    assert state2.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == (mount,)
    assert responder.asked == []


def test_qilin_bow_attack_range_five_reaches_distance_three_target() -> None:
    runtime, rules, _recorder, ids = _runtime(
        {1: (SLASH,), 2: (), 3: (), 4: ()}, responder=None, seats=(1, 2, 3, 4, 5, 6)
    )
    state = runtime.state
    slash = ids[1][0]
    _equip_from_deck(state, P1, QILIN)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, PlayerId(4)))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert state.players[PlayerId(4)].health == 3


def test_borrow_sword_forced_slash_triggers_attacker_qilin_bow_mount_discard() -> None:
    runtime, rules, _recorder, ids, responder = _borrow_runtime({1: (BORROW_SWORD,), 2: (), 3: ()})
    state = runtime.state
    borrow = ids[1][0]
    slash = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == SLASH
    )
    state.move_cards((slash,), ZoneRef(ZoneKind.HAND, P2))
    _borrow_equip(state, P2, QILIN)
    mount = _borrow_equip(state, P3, OFFENSIVE)
    responder.slash_script.append((P2, slash))
    responder.qilin_answers.append(True)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_borrow_sword(P1, borrow, P2, P3))

    forced = outcome.slash
    assert forced is not None
    assert forced.damage is not None and forced.damage.dealt == 1
    assert forced.discarded_mount == mount
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P3)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (mount, slash, borrow)
    assert (P2, QILIN_REASON) in responder.asked


def test_qilin_bow_lethal_slash_offers_before_health_deduction_and_discards_mount() -> None:
    """Historical 造成伤害时❷ precedes HP deduction and dying cleanup."""

    responder = QilinResponder(accept=True)
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: ()}, responder=responder)
    state = runtime.state
    slash = ids[1][0]
    _equip_from_deck(state, P1, QILIN)
    mount = _equip_from_deck(state, P2, OFFENSIVE)
    state.players[P2].health = 1
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.discarded_mount == mount
    assert not state.players[P2].alive and state.players[P2].health == 0
    assert state.locations[mount] == ZoneRef(ZoneKind.DISCARD)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (mount, slash)
    assert responder.asked == [(P1, QILIN_REASON)]
    decisions = _decisions(recorder)
    assert [(record.player, record.context) for record in decisions] == [(P1, QILIN_REASON)]
    damage_after = next(
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "damage.after"
    )
    assert decisions[0].seq < damage_after.seq


def test_qilin_bow_lethal_decline_is_an_effect_choice_not_a_missing_opportunity() -> None:
    responder = QilinResponder(accept=False)
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: ()}, responder=responder)
    state = runtime.state
    slash = ids[1][0]
    _equip_from_deck(state, P1, QILIN)
    mount = _equip_from_deck(state, P2, OFFENSIVE)
    state.players[P2].health = 1
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.discarded_mount is None
    assert not state.players[P2].alive
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (mount, slash)
    assert responder.asked == [(P1, QILIN_REASON)]
    decisions = _decisions(recorder)
    assert [(record.player, record.context) for record in decisions] == [(P1, QILIN_REASON)]
    damage_after = next(
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "damage.after"
    )
    assert decisions[0].seq < damage_after.seq


def test_qilin_bow_does_not_trigger_on_duel_damage() -> None:
    responder = QilinResponder(accept=True)
    runtime, _basic, recorder, ids = _runtime(
        {1: (DUEL,), 2: ()}, responder=responder, seats=(1, 2)
    )
    state = runtime.state
    duel = ids[1][0]
    _equip_from_deck(state, P1, QILIN)
    mount = _equip_from_deck(state, P2, OFFENSIVE)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, TrickCardRules(runtime).use_duel(P1, duel, P2))

    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert responder.asked == []
    assert state.players[P2].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == (mount,)
    assert _decisions(recorder) == []


def test_qilin_bow_does_not_trigger_for_chained_follow_up_damage() -> None:
    responder = QilinResponder(accept=True)
    runtime, rules, recorder, ids = _runtime(
        {1: (FIRE_SLASH,), 2: (), 3: ()}, responder=responder, seats=(1, 2, 3)
    )
    state = runtime.state
    fire_slash = ids[1][0]
    _equip_from_deck(state, P1, QILIN)
    mount = _equip_from_deck(state, P3, OFFENSIVE)
    runtime.set_mark(P2, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    runtime.set_mark(P3, CHAIN_NAMESPACE, CHAIN_KEY, 1)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, fire_slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.damage is not None
    assert [item.hp_reduced for item in outcome.damage.follow_up] == [1]
    assert responder.asked == []
    assert state.players[P2].health == 3
    assert state.players[P3].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P3)) == (mount,)
    assert _decisions(recorder) == []
