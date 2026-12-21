"""Independent evidence for the shared judgment before-result window.

The source expectations come from ``bahamut-2018.3-16`` sn=118 G, which separates
judgment reveal, the pre-result replacement window, result determination and
the post-result triggers. Synthetic mandatory rule programs and a test-local
observation oracle exercise the production ``perform_judgment_result`` path.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import pytest

from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.trace import EventRecord, InvocationRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.authoring import (
    JUDGMENT_BEFORE_RESULT,
    JUDGMENT_RESULT,
    BoundPlayer,
    General,
    Judgment,
    JudgmentProposal,
    PublicSourceZone,
    RuleViolation,
    Skill,
    TriggerActivation,
    set_mark,
)
from sgs.rules.domain import ReplaceJudgmentCard, RuleContext
from sgs.rules.standard_military.basic import BasicCardRules
from tests.helpers import drive
from tests.test_s0_reference_general_evidence import _book, _runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
PROCESSING = ZoneRef(ZoneKind.PROCESSING)
DISCARD = ZoneRef(ZoneKind.DISCARD)
RESULT_MARK = "judgment_result_card"
RESULT_MARK_NAMESPACE = "test.judgment"

REPLACE_1 = SkillId("test.judgment.replace-1")
REPLACE_2 = SkillId("test.judgment.replace-2")
CLAIM_RESULT = SkillId("test.judgment.claim-result")
BAD_OWNER = SkillId("test.judgment.bad-owner")
STALE_EXPECTATION = SkillId("test.judgment.stale-expected")
KILL_ON_BEFORE_RESULT = SkillId("test.judgment.kill-before-result")


class _FirstReplacement(General):
    id = "test.judgment.first"
    name = "first-replacement"
    faction = "test"
    max_health = 4

    replace = Skill("第一次替换", id=REPLACE_1)

    @replace.trigger(
        JUDGMENT_BEFORE_RESULT.where(lambda self, event: event.name == "闪" and bool(self.hand)),
        activation=TriggerActivation.MANDATORY,
    )
    async def apply_first(self: BoundPlayer, event: JudgmentProposal) -> None:
        await self.replace_judgment_card(
            self.hand[0],
            expected_card=event.card,
            message="证据：第一次替换判定牌",
        )


class _SecondReplacement(General):
    id = "test.judgment.second"
    name = "second-replacement"
    faction = "test"
    max_health = 4

    replace = Skill("第二次替换", id=REPLACE_2)

    @replace.trigger(
        JUDGMENT_BEFORE_RESULT.where(lambda self, event: event.name == "杀" and bool(self.hand)),
        activation=TriggerActivation.MANDATORY,
    )
    async def apply_second(self: BoundPlayer, event: JudgmentProposal) -> None:
        await self.replace_judgment_card(
            self.hand[0],
            expected_card=event.card,
            message="证据：第二次替换判定牌",
        )


class _ResultClaimant(General):
    id = "test.judgment.claim"
    name = "result-claimant"
    faction = "test"
    max_health = 4

    claim = Skill("取得最终判定牌", id=CLAIM_RESULT)

    @claim.trigger(
        JUDGMENT_RESULT.where(lambda self, event: event.player == self.id),
        activation=TriggerActivation.MANDATORY,
    )
    async def claim_result(self: BoundPlayer, event: Judgment) -> None:
        await set_mark(self, RESULT_MARK, int(event.card), namespace=RESULT_MARK_NAMESPACE)
        await self.obtain_card(
            event.card,
            from_zone=PublicSourceZone.PROCESSING,
            message="证据：取得最终判定牌",
        )


class _ForeignCardReplacement(General):
    id = "test.judgment.foreign"
    name = "foreign-replacement"
    faction = "test"
    max_health = 4

    replace = Skill("非法替换他人牌", id=BAD_OWNER)

    @replace.trigger(
        JUDGMENT_BEFORE_RESULT.where(lambda self, event: bool(event.name)),
        activation=TriggerActivation.MANDATORY,
    )
    async def replace_foreign(self: BoundPlayer, event: JudgmentProposal) -> None:
        other = next(player for player in self.players if player.id != self.id and player.hand)
        await self.replace_judgment_card(other.hand[0], expected_card=event.card)


class _StaleExpectedReplacement(General):
    id = "test.judgment.stale"
    name = "stale-expected"
    faction = "test"
    max_health = 4

    replace = Skill("过期判定预期", id=STALE_EXPECTATION)

    @replace.trigger(
        JUDGMENT_BEFORE_RESULT.where(lambda self, event: bool(self.hand)),
        activation=TriggerActivation.MANDATORY,
    )
    async def replace_stale(self: BoundPlayer, _event: JudgmentProposal) -> None:
        await self.replace_judgment_card(
            self.hand[0],
            expected_card=self.hand[0],
            message="证据：错误预期",
        )


class _KillOnBeforeResult(General):
    id = "test.judgment.kill-before"
    name = "kill-before-result"
    faction = "test"
    max_health = 4

    collapse = Skill("判定结果前死亡", id=KILL_ON_BEFORE_RESULT)

    @collapse.trigger(
        JUDGMENT_BEFORE_RESULT.where(lambda self, event: event.player == self.id),
        activation=TriggerActivation.MANDATORY,
    )
    async def collapse_now(self: BoundPlayer, _event: JudgmentProposal) -> None:
        await self.lose_health(self.hp, message="证据：判定结果前离场")


@dataclass(frozen=True, slots=True)
class ExpectedJudgment:
    initial: CardId
    replacements: tuple[CardId, ...]
    final_name: str
    final_suit: str
    final_rank: int

    @property
    def final(self) -> CardId:
        return self.replacements[-1] if self.replacements else self.initial


@dataclass(frozen=True, slots=True)
class JudgmentWindowObservation:
    before_timing: str | None
    final_timing: str | None
    before_card: CardId | None
    final_card: CardId | None
    original_card: CardId | None
    final_name: str | None
    final_suit: str | None
    final_rank: int | None
    replacement_chain: tuple[int, ...]
    before_seq: int
    replacement_move_seqs: tuple[int, ...]
    final_seq: int
    final_discard_seq: int | None
    initial_in_discard: bool
    replacement_cards_in_discard: tuple[CardId, ...]
    final_in_discard: bool
    final_in_hand: bool
    processing_empty: bool
    result_mark: int
    stale_invocation_statuses: tuple[str, ...]
    invariants_clean: bool


def _oracle_violations(
    observation: JudgmentWindowObservation,
    expected: ExpectedJudgment,
    *,
    claimed: bool,
) -> set[str]:
    violations: set[str] = set()
    if observation.before_timing != "judgment.before_result":
        violations.add("J1_BEFORE_WINDOW")
    if observation.final_timing != "judgment":
        violations.add("J2_FINAL_EVENT")
    if observation.before_card != expected.final or observation.final_card != expected.final:
        violations.add("J3_FINAL_CARD")
    if observation.original_card != expected.initial:
        violations.add("J5_ORIGINAL_IDENTITY")
    if not (observation.before_seq < min(observation.replacement_move_seqs, default=10**9)):
        violations.add("J1_BEFORE_WINDOW")
    if (expected.replacements and not observation.replacement_move_seqs) or any(
        seq >= observation.final_seq for seq in observation.replacement_move_seqs
    ):
        violations.add("J4_REPLACEMENT_MOVES")
    if observation.replacement_chain != tuple(int(card) for card in expected.replacements):
        violations.add("J4_REPLACEMENT_CHAIN")
    expected_final = expected.final
    if (
        observation.final_card != expected_final
        or observation.final_name != expected.final_name
        or observation.final_suit != expected.final_suit
        or observation.final_rank != expected.final_rank
    ):
        violations.add("J3_FINAL_CARD")
    if observation.final_discard_seq is None and not claimed:
        violations.add("J6_FINAL_DISCARD")
    if (
        observation.final_discard_seq is not None
        and observation.final_discard_seq <= observation.final_seq
    ):
        violations.add("J6_FINAL_DISCARD")
    if expected.replacements and not observation.initial_in_discard:
        violations.add("J7_OLD_CARD_DISCARD")
    if any(
        card not in observation.replacement_cards_in_discard for card in expected.replacements[:-1]
    ):
        violations.add("J7_OLD_CARD_DISCARD")
    if claimed:
        if observation.final_discard_seq is not None:
            violations.add("J8_CLAIM_FINAL")
        if not observation.final_in_hand or observation.final_in_discard:
            violations.add("J8_CLAIM_FINAL")
        if observation.result_mark != int(expected_final):
            violations.add("J8_CLAIM_FINAL")
    else:
        if observation.final_in_hand or observation.final_in_discard is False:
            violations.add("J6_FINAL_DISCARD")
        if observation.result_mark != 0:
            violations.add("J8_CLAIM_FINAL")
    if not observation.processing_empty:
        violations.add("J9_CLEAN_ZONES")
    if not observation.invariants_clean:
        violations.add("J10_INVARIANTS")
    return violations


def _put_on_deck_top(state: Any, card: CardId) -> None:
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    if card in deck:
        state.move_cards((card,), ZoneRef(ZoneKind.DISCARD))
    state.move_cards((card,), ZoneRef(ZoneKind.DECK), placement="top")


def _next_card(
    state: Any,
    *,
    name: str | None = None,
    suit: str | None = None,
    exclude: frozenset[CardId] = frozenset(),
) -> CardId:
    for card_id in state.cards_in(ZoneRef(ZoneKind.DECK)):
        card = state.cards[card_id]
        if card_id in exclude:
            continue
        if name is not None and card.name != name:
            continue
        if suit is not None and card.suit != suit:
            continue
        return card_id
    raise AssertionError("target deck has no matching card")


def _grant(state: Any, player: PlayerId, instance: int, skill: SkillId) -> None:
    from sgs.engine.state import SkillGrant

    state.players[player].skills.append(SkillGrant(instance, skill))


def _run_observation(
    *,
    general_types: tuple[type[General], ...],
    grants: dict[PlayerId, tuple[tuple[int, SkillId], ...]],
    hand_names: dict[PlayerId, tuple[str, ...]],
    initial_name: str,
    judge: PlayerId,
) -> tuple[JudgmentWindowObservation, ExpectedJudgment, Any]:
    runtime, recorder, _ids = _runtime(
        {},
        seats=(int(P1), int(P2), int(P3)),
        book=_book(*general_types),
    )
    state = runtime.state
    for player, entries in grants.items():
        for instance, skill in entries:
            _grant(state, player, instance, skill)
    used: set[CardId] = set()
    initial = _next_card(state, name=initial_name)
    used.add(initial)
    hand_cards: list[CardId] = []
    for player, names in hand_names.items():
        for name in names:
            card = _next_card(state, name=name, exclude=frozenset(used))
            used.add(card)
            hand_cards.append(card)
            state.move_cards((card,), ZoneRef(ZoneKind.HAND, player))
    _put_on_deck_top(state, initial)
    BasicCardRules(runtime)
    result = drive(runtime, RuleContext(runtime).judge(judge, reason="证据判定"))
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    before = next(
        (event for event in events if event.timing == "judgment.before_result"),
        None,
    )
    final = next((event for event in events if event.timing == "judgment"), None)
    assert final is not None
    observed_replacements = tuple(
        CardId(int(item["card"])) for item in final.payload.get("replacements", ())
    )
    expected_replacements = tuple(hand_cards)
    final_expected = expected_replacements[-1] if expected_replacements else initial
    expected_face = state.cards[final_expected]
    expected = ExpectedJudgment(
        initial,
        expected_replacements,
        expected_face.name,
        expected_face.suit,
        expected_face.rank,
    )
    replacement_reasons = {
        "证据：第一次替换判定牌",
        "证据：第二次替换判定牌",
    }
    replacement_moves = tuple(
        int(event.seq)
        for event in events
        if event.timing == "cards_moved" and event.payload.get("reason") in replacement_reasons
    )
    discard = state.cards_in(DISCARD)
    hand = state.hand(judge)
    final_discard = next(
        (
            int(event.seq)
            for event in events
            if event.timing == "cards_moved" and event.payload.get("reason") == "判定牌进入弃牌堆"
        ),
        None,
    )
    stale = tuple(
        record.status
        for record in recorder.records
        if isinstance(record, InvocationRecord)
        and record.skill == STALE_EXPECTATION
        and record.status in {"opportunity", "started", "committed"}
    )
    observation = JudgmentWindowObservation(
        before_timing=None if before is None else before.timing,
        final_timing=final.timing,
        before_card=None if before is None else CardId(int(before.payload["card"])),
        final_card=CardId(int(final.payload["card"])),
        original_card=CardId(int(final.payload.get("original_card", final.payload["card"]))),
        final_name=str(final.payload["name"]),
        final_suit=str(final.payload["suit"]),
        final_rank=int(final.payload["rank"]),
        replacement_chain=observed_replacements,
        before_seq=10**9 if before is None else int(before.seq),
        replacement_move_seqs=replacement_moves,
        final_seq=int(final.seq),
        final_discard_seq=final_discard,
        initial_in_discard=initial in discard,
        replacement_cards_in_discard=tuple(
            card for card in discard if card in observed_replacements
        ),
        final_in_discard=expected.final in discard,
        final_in_hand=expected.final in hand,
        processing_empty=not state.cards_in(PROCESSING),
        result_mark=int(state.marks.get((judge, RESULT_MARK_NAMESPACE, RESULT_MARK), 0)),
        stale_invocation_statuses=stale,
        invariants_clean=state.invariant_violations() == [],
    )
    return observation, expected, result


def test_judgment_without_replacement_keeps_final_window_and_discard_order() -> None:
    runtime, recorder, _ids = _runtime(
        {}, seats=(int(P1), int(P2), int(P3)), book=_book(_ResultClaimant)
    )
    state = runtime.state
    _grant(state, P2, 1, CLAIM_RESULT)
    initial = _next_card(state, name="闪")
    _put_on_deck_top(state, initial)
    BasicCardRules(runtime)

    result = drive(runtime, RuleContext(runtime).judge(P2, reason="无替换判定"))

    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    timings = [event.timing for event in events]
    assert timings.index("judgment.before_result") < timings.index("judgment")
    assert result.id == initial
    final = next(event for event in events if event.timing == "judgment")
    assert final.payload == {
        "player": int(P2),
        "reason": "无替换判定",
        "card": int(initial),
        "name": state.cards[initial].name,
        "suit": state.cards[initial].suit,
        "rank": state.cards[initial].rank,
        "heart": state.cards[initial].suit == "heart",
    }
    assert initial in state.hand(P2)
    assert initial not in state.cards_in(DISCARD)
    assert not state.cards_in(PROCESSING)
    assert int(state.marks[(P2, RESULT_MARK_NAMESPACE, RESULT_MARK)]) == int(initial)
    assert state.invariant_violations() == []


def test_single_replacement_updates_final_result_and_preserves_both_cards() -> None:
    runtime, recorder, _ids = _runtime({}, seats=(int(P1), int(P2)), book=_book(_FirstReplacement))
    state = runtime.state
    _grant(state, P1, 1, REPLACE_1)
    initial = _next_card(state, name="闪")
    replacement = _next_card(state, name="杀")
    _put_on_deck_top(state, initial)
    state.move_cards((replacement,), ZoneRef(ZoneKind.HAND, P1))
    BasicCardRules(runtime)

    result = drive(runtime, RuleContext(runtime).judge(P2, reason="单次替换"))

    final = next(
        event
        for event in recorder.records
        if isinstance(event, EventRecord) and event.timing == "judgment"
    )
    assert result.id == replacement
    assert final.payload["original_card"] == int(initial)
    assert final.payload["card"] == int(replacement)
    assert final.payload["name"] == state.cards[replacement].name
    assert final.payload["suit"] == state.cards[replacement].suit
    assert final.payload["rank"] == state.cards[replacement].rank
    assert final.payload["replacements"] == [
        {
            "previous": int(initial),
            "card": int(replacement),
            "actor": int(P1),
            "source_skill": str(REPLACE_1),
        }
    ]
    assert state.cards_in(DISCARD) == (initial, replacement)
    assert not state.cards_in(PROCESSING)
    assert state.invariant_violations() == []


def test_sequential_replacements_observe_updated_name_and_claim_final_card() -> None:
    runtime, recorder, _ids = _runtime(
        {},
        seats=(int(P1), int(P2), int(P3)),
        book=_book(_FirstReplacement, _SecondReplacement, _ResultClaimant),
    )
    state = runtime.state
    _grant(state, P1, 1, REPLACE_1)
    _grant(state, P2, 2, REPLACE_2)
    _grant(state, P3, 3, CLAIM_RESULT)
    initial = _next_card(state, name="闪")
    first = _next_card(state, name="杀")
    second = _next_card(state, name="桃", exclude=frozenset({initial, first}))
    _put_on_deck_top(state, initial)
    state.move_cards((first,), ZoneRef(ZoneKind.HAND, P1))
    state.move_cards((second,), ZoneRef(ZoneKind.HAND, P2))
    BasicCardRules(runtime)

    result = drive(runtime, RuleContext(runtime).judge(P3, reason="顺序替换与取得"))

    assert result.id == second
    final = next(
        event
        for event in recorder.records
        if isinstance(event, EventRecord) and event.timing == "judgment"
    )
    assert [item["card"] for item in final.payload["replacements"]] == [
        int(first),
        int(second),
    ]
    assert state.cards_in(DISCARD) == (initial, first)
    assert state.hand(P3) == (second,)
    assert not state.cards_in(PROCESSING)
    assert int(state.marks[(P3, RESULT_MARK_NAMESPACE, RESULT_MARK)]) == int(second)
    assert state.invariant_violations() == []


def test_judgment_window_oracle_rejects_counterfactual_mutations() -> None:
    observation, expected, _result = _run_observation(
        general_types=(_FirstReplacement, _SecondReplacement, _ResultClaimant),
        grants={
            P1: ((1, REPLACE_1),),
            P2: ((2, REPLACE_2),),
            P3: ((3, CLAIM_RESULT),),
        },
        hand_names={P1: ("杀",), P2: ("桃",)},
        initial_name="闪",
        judge=P3,
    )
    assert _oracle_violations(observation, expected, claimed=True) == set()
    assert "J3_FINAL_CARD" in _oracle_violations(
        replace(observation, final_name="错名"), expected, claimed=True
    )
    assert "J4_REPLACEMENT_CHAIN" in _oracle_violations(
        replace(observation, replacement_chain=expected.replacements[:-1]),
        expected,
        claimed=True,
    )
    assert "J5_ORIGINAL_IDENTITY" in _oracle_violations(
        replace(observation, original_card=CardId(999)), expected, claimed=True
    )
    assert "J6_FINAL_DISCARD" in _oracle_violations(
        replace(observation, final_discard_seq=None),
        expected,
        claimed=False,
    )
    assert "J7_OLD_CARD_DISCARD" in _oracle_violations(
        replace(observation, initial_in_discard=False), expected, claimed=True
    )
    assert "J8_CLAIM_FINAL" in _oracle_violations(
        replace(observation, final_in_hand=False, result_mark=0),
        expected,
        claimed=True,
    )


def test_replacement_requires_owned_card_expected_identity_and_open_window() -> None:
    runtime, _recorder, _ids = _runtime({}, seats=(int(P1), int(P2)), book=_book(_FirstReplacement))
    state = runtime.state
    _grant(state, P1, 1, REPLACE_1)
    initial = _next_card(state, name="闪")
    replacement = _next_card(state, name="杀")
    _put_on_deck_top(state, initial)
    state.move_cards((replacement,), ZoneRef(ZoneKind.HAND, P1))
    BasicCardRules(runtime)
    ctx = RuleContext(runtime)
    action = ReplaceJudgmentCard(P1, replacement, "证据：窗口外替换")
    assert action.available(ctx) is False
    before = state.snapshot()
    with pytest.raises(RuleViolation, match=r"only available during judgment\.before_result"):
        drive(runtime, action.bind(ctx))
    assert state.snapshot() == before

    foreign_runtime, _foreign_recorder, _foreign_ids = _runtime(
        {},
        seats=(int(P1), int(P2)),
        book=_book(_ForeignCardReplacement),
    )
    foreign_state = foreign_runtime.state
    _grant(foreign_state, P1, 1, BAD_OWNER)
    initial_foreign = _next_card(foreign_state, name="闪")
    foreign_card = _next_card(foreign_state, name="杀")
    _put_on_deck_top(foreign_state, initial_foreign)
    foreign_state.move_cards((foreign_card,), ZoneRef(ZoneKind.HAND, P2))
    BasicCardRules(foreign_runtime)
    with pytest.raises(RuleViolation, match="actor's hand or equipment zone"):
        drive(foreign_runtime, RuleContext(foreign_runtime).judge(P2, reason="非法牌"))
    assert foreign_card in foreign_state.hand(P2)
    assert initial_foreign in foreign_state.cards_in(PROCESSING)

    stale_runtime, _stale_recorder, _stale_ids = _runtime(
        {},
        seats=(int(P1), int(P2)),
        book=_book(_StaleExpectedReplacement),
    )
    stale_state = stale_runtime.state
    _grant(stale_state, P1, 1, STALE_EXPECTATION)
    initial_stale = _next_card(stale_state, name="闪")
    stale_card = _next_card(stale_state, name="杀")
    _put_on_deck_top(stale_state, initial_stale)
    stale_state.move_cards((stale_card,), ZoneRef(ZoneKind.HAND, P1))
    BasicCardRules(stale_runtime)
    with pytest.raises(RuleViolation, match="changed before replacement executed"):
        drive(stale_runtime, RuleContext(stale_runtime).judge(P2, reason="过期预期"))
    assert stale_card in stale_state.hand(P1)
    assert initial_stale in stale_state.cards_in(PROCESSING)


def test_nonterminal_death_during_before_result_keeps_one_judgment_disposal() -> None:
    runtime, recorder, _ids = _runtime(
        {},
        seats=(int(P1), int(P2)),
        book=_book(_KillOnBeforeResult),
    )
    state = runtime.state
    _grant(state, P2, 1, KILL_ON_BEFORE_RESULT)
    initial = _next_card(state, name="闪")
    _put_on_deck_top(state, initial)
    BasicCardRules(runtime)
    runtime.set_phase_context(1, P1, "prepare")

    result = drive(runtime, RuleContext(runtime).judge(P2, reason="判定前离场"))

    assert result.id == initial
    assert not state.players[P2].alive
    assert not state.cards_in(PROCESSING)
    assert initial in state.cards_in(DISCARD)
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    timings = [event.timing for event in events]
    assert timings.count("judgment.before_result") == 1
    assert timings.count("judgment") == 1
    assert timings.count("death") == 1
    assert timings.index("death") < timings.index("judgment")
    disposal = [
        event
        for event in events
        if event.timing == "cards_moved" and event.payload.get("reason") == "判定牌进入弃牌堆"
    ]
    assert len(disposal) == 1
    assert state.invariant_violations() == []
