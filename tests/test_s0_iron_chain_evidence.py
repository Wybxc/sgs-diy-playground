"""Independent source-derived evidence for 铁索连环 and its recast operation.

Expectations come from the selected 2018 identity-mode Iron Chain entry
(sn=122), the choice-operation rule and worked A/B/C example (sn=113), the
横置/重置 definitions (sn=114), the recast flow (sn=117) and the shared
target/use/nullification rules. GLTJK 3.0 is only a version cross-check.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, replace
from typing import Any

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.standard_military.play import is_chained
from sgs.rules.standard_military.tricks import IRON_CHAIN, NULLIFY, TrickCardRules
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
_NULLIFY_REASON = "standard_military.tricks/nullify"
_IRON_CHAIN_REASON = "standard_military.tricks/iron_chain_choice"


def _events(recorder: Any) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def _decisions(recorder: Any) -> list[DecisionRecord]:
    return [record for record in recorder.records if isinstance(record, DecisionRecord)]


def _card_id(
    ids: dict[int, list[CardId]],
    hands: dict[int, tuple[str, ...]],
    player: int,
    name: str,
) -> CardId:
    return ids[player][hands[player].index(name)]


class _NullifierPolicy:
    def __init__(self, steps: tuple[tuple[int, bool], ...] = ()) -> None:
        self.steps = deque(steps)

    def __call__(
        self, observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert request.context.reason == _NULLIFY_REASON
        assert self.steps, "unexpected non-nullify or excess decision"
        expected, accept = self.steps.popleft()
        assert observation.observer == PlayerId(expected)
        if not accept:
            return Selection("none")
        assert view.kind == "optional"
        inner = view.children[0]
        assert inner.kind == "options" and len(inner.options) == 1
        return Selection("some", items=(pick(inner.options[0].handle),))


@dataclass(frozen=True, slots=True)
class IronChainUseObservation:
    user: int
    base_card: int
    targets: tuple[int, ...]
    use_targets: tuple[int, ...]
    effect_targets: tuple[int, ...]
    results: tuple[tuple[int, bool, bool, bool], ...]
    chain_decisions: tuple[int, ...]
    nullify_decisions: tuple[int, ...]
    accepted_nullifiers: tuple[tuple[int, int], ...]
    nullify_effective: tuple[tuple[int, bool], ...]
    final_chain: tuple[tuple[int, bool], ...]
    discard: tuple[int, ...]
    processing: tuple[int, ...]
    pending_effects: int
    resolutions_empty: bool


@dataclass(frozen=True, slots=True)
class IronChainUseExpectation:
    targets: tuple[int, ...]
    effect_targets: tuple[int, ...]
    results: tuple[tuple[int, bool, bool, bool], ...]
    chain_decisions: tuple[int, ...]
    nullify_decisions: tuple[int, ...]
    accepted_nullifiers: tuple[tuple[int, int], ...]
    nullify_effective: tuple[tuple[int, bool], ...]
    final_chain: tuple[tuple[int, bool], ...]
    discard: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class RecastObservation:
    user: int
    card: int
    drawn: tuple[int, ...]
    deck_before: tuple[int, ...]
    deck_after: tuple[int, ...]
    hand_after: tuple[int, ...]
    discard: tuple[int, ...]
    processing: tuple[int, ...]
    decision_count: int
    card_commit_count: int
    event_timings: tuple[str, ...]
    resolutions_empty: bool


def _observe_use(
    rules: TrickCardRules,
    state: Any,
    recorder: Any,
    ids: dict[int, list[CardId]],
    hands: dict[int, tuple[str, ...]],
    *,
    user: int,
    card_name_index: int,
    targets: tuple[int, ...],
) -> IronChainUseObservation:
    base_card = ids[user][card_name_index]
    outcome = drive(
        rules.runtime,
        rules.use_iron_chain(
            PlayerId(user),
            base_card,
            tuple(PlayerId(target) for target in targets),
        ),
    )
    seats = sorted(int(player) for player in state.players)
    return IronChainUseObservation(
        user=user,
        base_card=int(base_card),
        targets=tuple(int(target) for target in outcome.targets),
        use_targets=tuple(int(target) for target in outcome.use.targets),
        effect_targets=tuple(int(effect.target) for effect in outcome.effects),
        results=tuple(
            (
                int(result.target),
                bool(result.canceled),
                bool(result.chained_before),
                bool(result.chained_after),
            )
            for result in outcome.results
        ),
        chain_decisions=tuple(
            int(record.player)
            for record in _decisions(recorder)
            if record.context == _IRON_CHAIN_REASON
        ),
        nullify_decisions=tuple(
            int(record.player)
            for record in _decisions(recorder)
            if record.context == _NULLIFY_REASON
        ),
        accepted_nullifiers=tuple(
            (int(item.user), int(item.card)) for item in outcome.nullifications
        ),
        nullify_effective=tuple(
            (int(item.user), bool(item.effective)) for item in outcome.nullifications
        ),
        final_chain=tuple((seat, is_chained(state, PlayerId(seat))) for seat in seats),
        discard=tuple(int(card) for card in state.cards_in(ZoneRef(ZoneKind.DISCARD))),
        processing=tuple(int(card) for card in state.cards_in(ZoneRef(ZoneKind.PROCESSING))),
        pending_effects=len(
            [effect for effect in outcome.effects if rules.context.card_uses.is_pending(effect)]
        ),
        resolutions_empty=rules.context.resolutions.stack == (),
    )


def _use_violations(
    observation: IronChainUseObservation, expected: IronChainUseExpectation
) -> set[str]:
    violations: set[str] = set()
    if observation.targets != expected.targets or observation.use_targets != expected.targets:
        violations.add("I1_TARGET_ORDER")
    if observation.effect_targets != expected.effect_targets:
        violations.add("I2_EFFECT_PARTICIPATION")
    if observation.results != expected.results:
        violations.add("I3_TOGGLE_OR_CANCEL")
    if observation.chain_decisions != expected.chain_decisions:
        violations.add("I4_NO_FAKE_CHAIN_CHOICE")
    if observation.nullify_decisions != expected.nullify_decisions:
        violations.add("I5_NULLIFY_PROMPTS")
    if (
        observation.accepted_nullifiers != expected.accepted_nullifiers
        or observation.nullify_effective != expected.nullify_effective
    ):
        violations.add("I6_NULLIFY_PARITY")
    if observation.final_chain != expected.final_chain:
        violations.add("I7_FINAL_CHAIN_STATE")
    if observation.discard != expected.discard or observation.processing:
        violations.add("I8_MATERIAL_SETTLEMENT")
    if observation.pending_effects or not observation.resolutions_empty:
        violations.add("I9_LEDGER_CLOSURE")
    return violations


def test_iron_chain_abc_example_forces_only_the_executable_toggle() -> None:
    hands: dict[int, tuple[str, ...]] = {1: (IRON_CHAIN, IRON_CHAIN), 2: (), 3: ()}
    runtime, _basic, recorder, ids = _runtime(
        hands,
        seats=(1, 2, 3),
        policies={player: ScriptedPolicy(_NullifierPolicy()) for player in (P1, P2, P3)},
    )
    state = runtime.state
    rules = TrickCardRules(runtime)
    enter_play(runtime, 1, 1)
    first_card = _card_id(ids, hands, 1, IRON_CHAIN)
    second_card = ids[1][1]

    first = _observe_use(
        rules,
        state,
        recorder,
        ids,
        hands,
        user=1,
        card_name_index=0,
        targets=(1, 2),
    )
    first_expected = IronChainUseExpectation(
        targets=(1, 2),
        effect_targets=(1, 2),
        results=((1, False, False, True), (2, False, False, True)),
        chain_decisions=(),
        nullify_decisions=(),
        accepted_nullifiers=(),
        nullify_effective=(),
        final_chain=((1, True), (2, True), (3, False)),
        discard=(first_card,),
    )
    assert _use_violations(first, first_expected) == set(), first
    assert second_card != first_card

    second = _observe_use(
        rules,
        state,
        recorder,
        ids,
        hands,
        user=1,
        card_name_index=1,
        targets=(2, 3),
    )
    second_expected = IronChainUseExpectation(
        targets=(2, 3),
        effect_targets=(2, 3),
        results=((2, False, True, False), (3, False, False, True)),
        chain_decisions=(),
        nullify_decisions=(),
        accepted_nullifiers=(),
        nullify_effective=(),
        final_chain=((1, True), (2, False), (3, True)),
        discard=(first_card, second_card),
    )
    assert _use_violations(second, second_expected) == set(), second
    assert is_chained(state, P1) and not is_chained(state, P2) and is_chained(state, P3)
    assert state.invariant_violations() == []


def test_iron_chain_nullification_leaves_one_target_unchanged_and_toggles_the_other() -> None:
    hands: dict[int, tuple[str, ...]] = {1: (IRON_CHAIN,), 2: (NULLIFY,), 3: ()}
    policy = _NullifierPolicy(steps=((2, True),))
    runtime, _basic, recorder, ids = _runtime(
        hands,
        seats=(1, 2, 3),
        policies={
            player: ScriptedPolicy(policy if player == P2 else _NullifierPolicy())
            for player in (P1, P2, P3)
        },
    )
    state = runtime.state
    rules = TrickCardRules(runtime)
    enter_play(runtime, 1, 1)
    base = _card_id(ids, hands, 1, IRON_CHAIN)
    nullify = _card_id(ids, hands, 2, NULLIFY)

    observation = _observe_use(
        rules,
        state,
        recorder,
        ids,
        hands,
        user=1,
        card_name_index=0,
        targets=(2, 3),
    )
    expected = IronChainUseExpectation(
        targets=(2, 3),
        effect_targets=(2, 3),
        results=((2, True, False, False), (3, False, False, True)),
        chain_decisions=(),
        nullify_decisions=(2,),
        accepted_nullifiers=((2, nullify),),
        nullify_effective=((2, True),),
        final_chain=((1, False), (2, False), (3, True)),
        discard=(nullify, base),
    )
    assert _use_violations(observation, expected) == set(), observation
    assert state.invariant_violations() == []


def test_iron_chain_recast_moves_then_draws_without_card_use_or_decision() -> None:
    hands: dict[int, tuple[str, ...]] = {1: (IRON_CHAIN,), 2: ()}
    runtime, _basic, recorder, ids = _runtime(
        hands,
        seats=(1, 2),
        policies={player: ScriptedPolicy(_NullifierPolicy()) for player in (P1, P2)},
    )
    state = runtime.state
    rules = TrickCardRules(runtime)
    enter_play(runtime, 1, 1)
    card = _card_id(ids, hands, 1, IRON_CHAIN)
    deck_before = tuple(int(item) for item in state.cards_in(ZoneRef(ZoneKind.DECK)))
    outcome = drive(runtime, rules.recast_iron_chain(P1, card))
    events = _events(recorder)
    observation = RecastObservation(
        user=int(outcome.user),
        card=int(outcome.card),
        drawn=tuple(int(item) for item in outcome.drawn),
        deck_before=deck_before,
        deck_after=tuple(int(item) for item in state.cards_in(ZoneRef(ZoneKind.DECK))),
        hand_after=tuple(int(item) for item in state.hand(P1)),
        discard=tuple(int(item) for item in state.cards_in(ZoneRef(ZoneKind.DISCARD))),
        processing=tuple(int(item) for item in state.cards_in(ZoneRef(ZoneKind.PROCESSING))),
        decision_count=len(_decisions(recorder)),
        card_commit_count=sum(1 for event in events if event.timing == "card_committed"),
        event_timings=tuple(event.timing for event in events),
        resolutions_empty=rules.context.resolutions.stack == (),
    )
    expected = RecastObservation(
        user=1,
        card=int(card),
        drawn=(deck_before[0],),
        deck_before=deck_before,
        deck_after=deck_before[1:],
        hand_after=(deck_before[0],),
        discard=(int(card),),
        processing=(),
        decision_count=0,
        card_commit_count=0,
        event_timings=("cards_moved", "cards_moved", "cards_drawn"),
        resolutions_empty=True,
    )
    assert observation == expected, observation
    assert state.invariant_violations() == []


def test_iron_chain_counterfactual_mutations_are_rejected_by_same_oracle() -> None:
    hands: dict[int, tuple[str, ...]] = {1: (IRON_CHAIN,), 2: (NULLIFY,), 3: ()}
    policy = _NullifierPolicy(steps=((2, True),))
    runtime, _basic, recorder, ids = _runtime(
        hands,
        seats=(1, 2, 3),
        policies={
            player: ScriptedPolicy(policy if player == P2 else _NullifierPolicy())
            for player in (P1, P2, P3)
        },
    )
    state = runtime.state
    rules = TrickCardRules(runtime)
    enter_play(runtime, 1, 1)
    observation = _observe_use(
        rules,
        state,
        recorder,
        ids,
        hands,
        user=1,
        card_name_index=0,
        targets=(2, 3),
    )
    nullify = _card_id(ids, hands, 2, NULLIFY)
    base = _card_id(ids, hands, 1, IRON_CHAIN)
    expected = IronChainUseExpectation(
        targets=(2, 3),
        effect_targets=(2, 3),
        results=((2, True, False, False), (3, False, False, True)),
        chain_decisions=(),
        nullify_decisions=(2,),
        accepted_nullifiers=((2, nullify),),
        nullify_effective=((2, True),),
        final_chain=((1, False), (2, False), (3, True)),
        discard=(nullify, base),
    )
    assert _use_violations(observation, expected) == set()
    assert "I1_TARGET_ORDER" in _use_violations(
        replace(observation, targets=(3, 2), use_targets=(3, 2)), expected
    )
    assert "I2_EFFECT_PARTICIPATION" in _use_violations(
        replace(observation, effect_targets=(2,)), expected
    )
    assert "I3_TOGGLE_OR_CANCEL" in _use_violations(
        replace(
            observation,
            results=((2, True, False, True), (3, False, False, True)),
        ),
        expected,
    )
    assert "I3_TOGGLE_OR_CANCEL" in _use_violations(
        replace(
            observation,
            results=((2, True, False, False), (3, False, False, False)),
        ),
        expected,
    )
    assert "I4_NO_FAKE_CHAIN_CHOICE" in _use_violations(
        replace(observation, chain_decisions=(2, 3)), expected
    )
    assert "I5_NULLIFY_PROMPTS" in _use_violations(
        replace(observation, nullify_decisions=()), expected
    )
    assert "I6_NULLIFY_PARITY" in _use_violations(
        replace(observation, nullify_effective=((2, False),)), expected
    )
    assert "I7_FINAL_CHAIN_STATE" in _use_violations(
        replace(observation, final_chain=((1, False), (2, True), (3, True))), expected
    )
    assert "I8_MATERIAL_SETTLEMENT" in _use_violations(
        replace(observation, processing=(base,)), expected
    )
    assert "I8_MATERIAL_SETTLEMENT" in _use_violations(
        replace(observation, discard=(base, nullify)), expected
    )
    assert "I9_LEDGER_CLOSURE" in _use_violations(
        replace(observation, resolutions_empty=False), expected
    )
