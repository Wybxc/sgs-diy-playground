"""Production rule-layer tests for 铁索连环 and chained elemental propagation."""

from __future__ import annotations

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, ResolutionId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import DamageNature, describe
from sgs.rules.standard_military.basic import (
    FIRE_SLASH,
    PEACH,
    SLASH,
    THUNDER_SLASH,
    BasicCardRules,
    BasicUseStatus,
)
from sgs.rules.standard_military.play import (
    CHAIN_KEY,
    CHAIN_NAMESPACE,
    is_chained,
)
from sgs.rules.standard_military.tricks import (
    IRON_CHAIN,
    IRON_CHAIN_CARD_RULE,
    NULLIFY,
    TrickCardRules,
    TrickRuleViolation,
    TrickUseStatus,
)
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_tricks import _runtime as _tricks_runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
NULLIFY_REASON = "standard_military.tricks/nullify"
IRON_CHAIN_REASON = "standard_military.tricks/iron_chain_choice"
FORGED = "forged"


class ChainResponder:
    """Script 无懈可击 and 铁索连环 chain/unchain target choices."""

    def __init__(self, state: GameState) -> None:
        self._state = state
        self.nullify_script: list[tuple[PlayerId, CardId | str | None]] = []
        self.chain_script: list[tuple[PlayerId, bool | str]] = []
        self.asked: list[tuple[PlayerId, str]] = []
        self.views: list[ChoiceView] = []

    def __call__(
        self, observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        assert observation.observer == request.context.player
        reason = request.context.reason
        self.asked.append((observation.observer, reason))
        self.views.append(choice)
        if reason == IRON_CHAIN_REASON:
            assert choice.kind == "options"
            assert [option.label for option in choice.options] == [
                "横置（进入连环状态）",
                "重置（解除连环状态）",
            ]
            expected, action = self.chain_script.pop(0)
            assert observation.observer == expected
            if action == FORGED:
                return Selection("option", handle="d1:forged")
            assert isinstance(action, bool)
            return pick(choice.options[0 if action else 1].handle)
        assert reason == NULLIFY_REASON
        assert choice.kind == "optional"
        expected, action = self.nullify_script.pop(0)
        assert observation.observer == expected
        inner = choice.children[0]
        assert inner.kind == "options"
        if action is None:
            return Selection("none")
        if action == FORGED:
            return Selection("some", items=(Selection("option", handle="d1:forged"),))
        assert isinstance(action, int)
        held = [
            card for card in self._state.hand(expected) if self._state.cards[card].name == NULLIFY
        ]
        index = held.index(action)
        assert inner.options[index].label == f"使用{describe(self._state.cards[action])}"
        return Selection("some", items=(pick(inner.options[index].handle),))


def _runtime(
    hands: dict[int, tuple[str, ...]], *, seats: tuple[int, ...] = (1, 2, 3)
) -> tuple[
    GameRuntime,
    TrickCardRules,
    BasicCardRules,
    MemoryRecorder,
    dict[int, list[CardId]],
    ChainResponder,
]:
    holder: list[ChainResponder] = []
    policy = ScriptedPolicy(lambda *args: holder[0](*args))
    runtime, rules, recorder, ids = _tricks_runtime(hands, policy=policy, seats=seats)
    responder = ChainResponder(runtime.state)
    holder.append(responder)
    return runtime, rules, BasicCardRules(runtime), recorder, ids, responder


def _decisions(recorder: MemoryRecorder) -> list[DecisionRecord]:
    return [record for record in recorder.records if isinstance(record, DecisionRecord)]


def _events(recorder: MemoryRecorder) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def test_iron_chain_targets_choose_chain_and_unchain_with_identity_and_frames() -> None:
    runtime, rules, _basic, recorder, ids, responder = _runtime({1: (IRON_CHAIN, IRON_CHAIN)})
    state = runtime.state
    first, second = ids[1]
    responder.chain_script.extend([(P1, True), (P2, True), (P2, False)])
    enter_play(runtime, 1, 1)

    first_outcome = drive(runtime, rules.use_iron_chain(P1, first, (P1, P2)))

    assert first_outcome.status is TrickUseStatus.RESOLVED
    assert first_outcome.targets == (P1, P2)
    assert [
        (item.target, item.canceled, item.chained_before, item.chained_after)
        for item in first_outcome.results
    ] == [
        (P1, False, False, True),
        (P2, False, False, True),
    ]
    assert first_outcome.nullifications == ()
    assert is_chained(state, P1) and is_chained(state, P2) and not is_chained(state, P3)
    assert runtime.mark(P1, CHAIN_NAMESPACE, CHAIN_KEY) == 1
    assert first_outcome.use.targets == (P1, P2)
    assert first_outcome.use.resolution == ResolutionId(1)
    assert [effect.resolution for effect in first_outcome.effects] == [
        ResolutionId(2),
        ResolutionId(3),
    ]
    resolutions = rules.context.resolutions
    assert resolutions.stack == ()
    for effect in first_outcome.effects:
        frame = resolutions.get(ResolutionId(effect.resolution))
        assert frame.kind == "card_effect" and frame.parent == ResolutionId(1)

    second_outcome = drive(runtime, rules.use_iron_chain(P1, second, (P2,)))

    assert second_outcome.targets == (P2,)
    assert [
        (item.target, item.canceled, item.chained_before, item.chained_after)
        for item in second_outcome.results
    ] == [
        (P2, False, True, False),
    ]
    assert is_chained(state, P1) and not is_chained(state, P2)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (first, second)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert [record.context for record in _decisions(recorder)] == [IRON_CHAIN_REASON] * 3
    assert responder.asked == [
        (P1, IRON_CHAIN_REASON),
        (P2, IRON_CHAIN_REASON),
        (P2, IRON_CHAIN_REASON),
    ]
    assert rules.context.resolutions.stack == ()


def test_iron_chain_per_target_nullification_cancels_choice_and_leaves_status() -> None:
    runtime, rules, _basic, recorder, ids, responder = _runtime({1: (IRON_CHAIN,), 2: (NULLIFY,)})
    state = runtime.state
    iron = ids[1][0]
    nullify = ids[2][0]
    responder.nullify_script.append((P2, nullify))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_iron_chain(P1, iron, (P2,)))

    assert outcome.status is TrickUseStatus.RESOLVED
    assert [
        (item.target, item.canceled, item.chained_before, item.chained_after)
        for item in outcome.results
    ] == [
        (P2, True, False, False),
    ]
    [item] = outcome.nullifications
    assert (item.user, item.card, item.effective) == (P2, nullify, True)
    assert not is_chained(state, P2)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (nullify, iron)
    assert [record.context for record in _decisions(recorder)] == [NULLIFY_REASON]
    assert responder.asked == [(P2, NULLIFY_REASON)]


def test_iron_chain_action_space_emits_each_subset_in_action_order_once() -> None:
    runtime, rules, _basic, _recorder, _ids, _responder = _runtime(
        {1: (IRON_CHAIN,), 2: (PEACH,), 3: (PEACH,)}
    )
    enter_play(runtime, 1, 1)

    requests = IRON_CHAIN_CARD_RULE.propose(rules, P1)

    assert [request.targets for request in requests] == [
        (P1,),
        (P2,),
        (P3,),
        (P1, P2),
        (P1, P3),
        (P2, P3),
    ]


@pytest.mark.parametrize("targets", [(P2, P1), (P3, P2)])
def test_iron_chain_rejects_reversed_target_order_before_commit(
    targets: tuple[PlayerId, ...],
) -> None:
    runtime, rules, _basic, recorder, ids, _responder = _runtime(
        {1: (IRON_CHAIN, PEACH), 2: (PEACH,), 3: (PEACH,)}
    )
    state = runtime.state
    iron, retained = ids[1]
    enter_play(runtime, 1, 1)
    before = state.snapshot()
    record_count = len(recorder.records)

    with pytest.raises(TrickRuleViolation, match="action order"):
        drive(runtime, rules.use_iron_chain(P1, iron, targets))

    assert state.snapshot() == before
    assert state.hand(P1) == (iron, retained)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert len(recorder.records) == record_count


@pytest.mark.parametrize(
    ("slash_face", "nature"),
    [(FIRE_SLASH, DamageNature.FIRE), (THUNDER_SLASH, DamageNature.THUNDER)],
)
def test_chained_elemental_slash_propagates_same_damage_and_unchains_everyone(
    slash_face: str, nature: DamageNature
) -> None:
    runtime, rules, basic, _recorder, ids, responder = _runtime({1: (IRON_CHAIN, slash_face)})
    state = runtime.state
    iron, slash = ids[1]
    responder.chain_script.extend([(P1, True), (P2, True)])
    enter_play(runtime, 1, 1)
    drive(runtime, rules.use_iron_chain(P1, iron, (P1, P2)))
    assert is_chained(state, P1) and is_chained(state, P2)

    outcome = drive(runtime, basic.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    damage = outcome.damage
    assert damage is not None
    assert (damage.requested, damage.dealt, damage.nature) == (1, 1, nature)
    assert len(damage.follow_up) == 1
    follow = damage.follow_up[0]
    assert (follow.requested, follow.dealt, follow.nature) == (1, 1, nature)
    assert state.players[P1].health == 3
    assert state.players[P2].health == 3
    assert state.players[P3].health == 4
    assert not is_chained(state, P1) and not is_chained(state, P2) and not is_chained(state, P3)
    assert runtime.mark(P1, CHAIN_NAMESPACE, CHAIN_KEY) == 0
    assert runtime.mark(P2, CHAIN_NAMESPACE, CHAIN_KEY) == 0
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (iron, slash)
    assert rules.context.resolutions.stack == ()


def test_normal_slash_on_chained_target_does_not_propagate_or_unchain() -> None:
    runtime, rules, basic, _recorder, ids, responder = _runtime({1: (IRON_CHAIN, SLASH)})
    state = runtime.state
    iron, slash = ids[1]
    responder.chain_script.extend([(P1, True), (P2, True)])
    enter_play(runtime, 1, 1)
    drive(runtime, rules.use_iron_chain(P1, iron, (P1, P2)))

    outcome = drive(runtime, basic.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.damage is not None
    assert outcome.damage.dealt == 1 and outcome.damage.follow_up == ()
    assert state.players[P1].health == 4 and state.players[P2].health == 3
    assert is_chained(state, P1) and is_chained(state, P2)


def test_lethal_elemental_chain_damage_still_propagates_before_unchaining() -> None:
    runtime, rules, basic, _recorder, ids, responder = _runtime({1: (IRON_CHAIN, FIRE_SLASH)})
    state = runtime.state
    iron, slash = ids[1]
    state.players[P2].health = 1
    responder.chain_script.extend([(P1, True), (P2, True)])
    enter_play(runtime, 1, 1)
    drive(runtime, rules.use_iron_chain(P1, iron, (P1, P2)))

    outcome = drive(runtime, basic.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    damage = outcome.damage
    assert damage is not None and damage.dying is not None and damage.dying.died
    assert not state.players[P2].alive
    assert len(damage.follow_up) == 1 and damage.follow_up[0].dealt == 1
    assert state.players[P1].health == 3 and state.players[P3].health == 4
    assert not is_chained(state, P1) and not is_chained(state, P2)


_IRON_CHAIN_ILLEGAL_CASES = [
    ("wrong-phase", (2,), "own entered play phase"),
    ("wrong-player", (3,), "own entered play phase"),
    ("wrong-hand", (2,), "not in the user's hand"),
    ("wrong-face", (2,), "does not accept the physical card face"),
    ("unknown-card", (2,), "unknown physical card"),
    ("no-targets", (), "one or two distinct living players"),
    ("three-targets", (1, 2, 3), "one or two distinct living players"),
    ("duplicate-targets", (2, 2), "one or two distinct living players"),
    ("dead-target", (2,), "one or two distinct living players"),
    ("unknown-target", (99,), "one or two distinct living players"),
]


@pytest.mark.parametrize(("method", "targets", "message"), _IRON_CHAIN_ILLEGAL_CASES)
def test_illegal_iron_chain_requests_are_rejected_before_movement_and_leave_no_records(
    method: str, targets: tuple[int, ...], message: str
) -> None:
    runtime, rules, _basic, recorder, ids, _responder = _runtime(
        {1: (IRON_CHAIN, PEACH), 2: (PEACH,), 3: (PEACH,)}
    )
    state = runtime.state
    card, peach = ids[1]
    enter_play(runtime, 1, 1)
    converted = tuple(PlayerId(target) for target in targets)
    if method == "wrong-phase":
        state.current_phase = "discard"
        program = rules.use_iron_chain(P1, card, converted)
    elif method == "wrong-player":
        program = rules.use_iron_chain(P2, ids[2][0], converted)
    elif method == "wrong-hand":
        program = rules.use_iron_chain(P1, ids[2][0], converted)
    elif method == "wrong-face":
        program = rules.use_iron_chain(P1, peach, converted)
    elif method == "unknown-card":
        program = rules.use_iron_chain(P1, CardId(999), converted)
    elif method == "dead-target":
        state.players[P2].alive = False
        program = rules.use_iron_chain(P1, card, converted)
    else:
        program = rules.use_iron_chain(P1, card, converted)
    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match=message):
        drive(runtime, program)
    assert state.snapshot() == before and len(recorder.records) == initial_records
    assert state.hand(P1) == (card, peach)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()


def test_recast_iron_chain_discards_it_then_draws_top_without_card_use() -> None:
    runtime, rules, _basic, recorder, ids, responder = _runtime(
        {1: (IRON_CHAIN, PEACH)}, seats=(1, 2)
    )
    state = runtime.state
    iron_chain, peach = ids[1]
    enter_play(runtime, 1, 1)
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))

    outcome = drive(runtime, rules.recast_iron_chain(P1, iron_chain))

    assert (outcome.user, outcome.card, outcome.drawn) == (P1, iron_chain, (deck_before[0],))
    assert state.hand(P1) == (peach, deck_before[0])
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before[1:]
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (iron_chain,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []
    assert responder.asked == [] and _decisions(recorder) == []
    assert [event.timing for event in _events(recorder)] == [
        "cards_moved",
        "cards_moved",
        "cards_drawn",
    ]
    assert rules.context.resolutions.stack == ()


def test_recast_iron_chain_can_repeat_and_never_asks_nullify_holders() -> None:
    runtime, rules, _basic, recorder, ids, responder = _runtime(
        {1: (IRON_CHAIN, IRON_CHAIN, PEACH), 2: (NULLIFY,)}, seats=(1, 2)
    )
    state = runtime.state
    first, second, peach = ids[1]
    enter_play(runtime, 1, 1)
    deck_before = state.cards_in(ZoneRef(ZoneKind.DECK))

    first_outcome = drive(runtime, rules.recast_iron_chain(P1, first))
    second_outcome = drive(runtime, rules.recast_iron_chain(P1, second))

    assert first_outcome.drawn == (deck_before[0],)
    assert second_outcome.drawn == (deck_before[1],)
    assert state.hand(P1) == (peach, deck_before[0], deck_before[1])
    assert state.hand(P2) == (ids[2][0],)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (first, second)
    assert state.cards_in(ZoneRef(ZoneKind.DECK)) == deck_before[2:]
    assert responder.asked == [] and _decisions(recorder) == []
    assert not any(event.timing == "card_committed" for event in _events(recorder))


_RECAST_ILLEGAL_CASES = [
    ("wrong-phase", "own entered play phase"),
    ("wrong-player", "own entered play phase"),
    ("wrong-hand", "not in the user's hand"),
    ("wrong-face", "does not accept the physical card face"),
    ("unknown-card", "unknown physical card"),
]


@pytest.mark.parametrize(("method", "message"), _RECAST_ILLEGAL_CASES)
def test_illegal_recast_requests_are_rejected_before_movement_and_leave_no_records(
    method: str, message: str
) -> None:
    runtime, rules, _basic, recorder, ids, _responder = _runtime(
        {1: (IRON_CHAIN, PEACH), 2: (PEACH,)}, seats=(1, 2)
    )
    state = runtime.state
    iron_chain, peach = ids[1]
    enter_play(runtime, 1, 1)
    if method == "wrong-phase":
        state.current_phase = "discard"
        program = rules.recast_iron_chain(P1, iron_chain)
    elif method == "wrong-player":
        program = rules.recast_iron_chain(P2, ids[2][0])
    elif method == "wrong-hand":
        program = rules.recast_iron_chain(P1, ids[2][0])
    elif method == "wrong-face":
        program = rules.recast_iron_chain(P1, peach)
    else:
        program = rules.recast_iron_chain(P1, CardId(999))
    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match=message):
        drive(runtime, program)
    assert state.snapshot() == before and len(recorder.records) == initial_records
    assert state.hand(P1) == (iron_chain, peach)


def test_recast_iron_chain_refills_empty_draw_pile_from_discard() -> None:
    runtime, rules, _basic, _recorder, ids, _responder = _runtime(
        {1: (IRON_CHAIN, PEACH)}, seats=(1, 2)
    )
    state = runtime.state
    iron_chain, peach = ids[1]
    state.move_cards(state.cards_in(ZoneRef(ZoneKind.DECK)), ZoneRef(ZoneKind.DISCARD))
    enter_play(runtime, 1, 1)
    all_cards = set(state.cards)
    outcome = drive(runtime, rules.recast_iron_chain(P1, iron_chain))

    assert len(outcome.drawn) == 1
    assert state.hand(P1) == (peach, outcome.drawn[0])
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert set(state.cards_in(ZoneRef(ZoneKind.DECK))) | set(state.hand(P1)) == all_cards
    assert state.invariant_violations() == []
