"""Production rule-layer tests for the 借刀杀人 trick."""

from __future__ import annotations

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, ResolutionId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.runtime import GameRuntime
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import CardOperation, DamageNature, Resolution, describe, is_red
from sgs.rules.standard_military.basic import (
    EVADE,
    FIRE_SLASH,
    PEACH,
    SLASH,
    SLASH_FACES,
    BasicCardRules,
    BasicUseStatus,
)
from sgs.rules.standard_military.equipment import (
    BAGUA,
    GUDINGDAO,
    QINGGANG,
    ZHUGE_CROSSBOW,
)
from sgs.rules.standard_military.play import BAGUA_REASON
from sgs.rules.standard_military.tricks import (
    BORROW_SWORD,
    NULLIFY,
    TrickCardRules,
    TrickRuleViolation,
    TrickUseStatus,
)
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _mark_value
from tests.test_standard_military_tricks import _runtime as _tricks_runtime

P1, P2, P3, P4 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4)
NULLIFY_REASON = "standard_military.tricks/nullify"
BORROW_SLASH_REASON = "standard_military.tricks/borrow_sword_slash"
BORROW_EVADE_REASON = "standard_military.basic/evade"
QILIN_REASON = "standard_military.weapon/qilin_bow"
ZHUQUE_REASON = "standard_military.weapon/zhuque_fan"
HANBING_REASON = "standard_military.weapon/hanbing_sword"
HANBING_CHOICE_REASON = "standard_military.weapon/hanbing_sword_choice"
GUAN_SHI_AXE_REASON = "standard_military.weapon/guan_shi_axe"
GUAN_SHI_AXE_CHOICE_REASON = "standard_military.weapon/guan_shi_axe_choice"
FORGED = "forged"


class BorrowResponder:
    """Script 无懈可击, Borrow Sword Slash, Evade and 八卦阵 answers."""

    def __init__(self, state: GameState) -> None:
        self._state = state
        self.nullify_script: list[tuple[PlayerId, CardId | str | None]] = []
        self.slash_script: list[tuple[PlayerId, CardId | str | None]] = []
        self.evade_script: list[tuple[PlayerId, CardId | str | None]] = []
        self.bagua_answers: list[bool] = []
        self.qilin_answers: list[bool] = []
        self.zhuque_answers: list[bool] = []
        self.hanbing_answers: list[bool] = []
        self.hanbing_choice_indexes: list[int] = []
        self.guan_shi_axe_answers: list[bool] = []
        self.guan_shi_axe_choice_indexes: list[int] = []
        self.asked: list[tuple[PlayerId, str]] = []
        self.views: list[ChoiceView] = []

    def __call__(
        self, observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        assert observation.observer == request.context.player
        reason = request.context.reason
        self.asked.append((observation.observer, reason))
        self.views.append(choice)
        if reason == BAGUA_REASON:
            assert choice.kind == "options"
            assert [option.label for option in choice.options] == ["发动八卦阵", "不发动"]
            accepted = self.bagua_answers.pop(0)
            return pick(choice.options[0 if accepted else 1].handle)
        if reason == QILIN_REASON:
            assert choice.kind == "options"
            assert [option.label for option in choice.options] == ["发动麒麟弓", "不发动"]
            accepted = self.qilin_answers.pop(0)
            return pick(choice.options[0 if accepted else 1].handle)
        if reason == ZHUQUE_REASON:
            assert choice.kind == "options"
            assert [option.label for option in choice.options] == ["发动朱雀羽扇", "不发动"]
            accepted = self.zhuque_answers.pop(0)
            return pick(choice.options[0 if accepted else 1].handle)
        if reason == HANBING_REASON:
            assert choice.kind == "options"
            assert [option.label for option in choice.options] == ["发动寒冰剑", "不发动"]
            accepted = self.hanbing_answers.pop(0)
            return pick(choice.options[0 if accepted else 1].handle)
        if reason == HANBING_CHOICE_REASON:
            assert choice.kind == "options"
            index = self.hanbing_choice_indexes.pop(0)
            return pick(choice.options[index].handle)
        if reason == GUAN_SHI_AXE_REASON:
            assert choice.kind == "options"
            assert [option.label for option in choice.options] == ["发动贯石斧", "不发动"]
            accepted = self.guan_shi_axe_answers.pop(0)
            return pick(choice.options[0 if accepted else 1].handle)
        if reason == GUAN_SHI_AXE_CHOICE_REASON:
            assert choice.kind == "subset"
            first = self.guan_shi_axe_choice_indexes.pop(0)
            second = self.guan_shi_axe_choice_indexes.pop(0)
            assert first != second
            return Selection(
                "list",
                items=(
                    pick(choice.options[first].handle),
                    pick(choice.options[second].handle),
                ),
            )
        if reason == NULLIFY_REASON:
            script = self.nullify_script
            prefix, names = "使用", frozenset({NULLIFY})
        elif reason == BORROW_SLASH_REASON:
            script = self.slash_script
            prefix, names = "使用", SLASH_FACES
        else:
            assert reason == BORROW_EVADE_REASON
            script = self.evade_script
            prefix, names = "打出", frozenset({EVADE})
        assert script, f"policy was asked more times than scripted for {reason}"
        expected, action = script.pop(0)
        assert observation.observer == expected
        assert choice.kind == "optional"
        inner = choice.children[0]
        assert inner.kind == "options"
        if action is None:
            return Selection("none")
        if action == FORGED:
            return Selection("some", items=(Selection("option", handle="d1:forged"),))
        assert isinstance(action, int)
        held = [
            card
            for card in self._state.hand(observation.observer)
            if self._state.cards[card].name in names
        ]
        assert len(inner.options) == len(held)
        index = held.index(action)
        assert inner.options[index].label == f"{prefix}{describe(self._state.cards[action])}"
        return Selection("some", items=(pick(inner.options[index].handle),))


def _runtime(
    hands: dict[int, tuple[str, ...]], *, seats: tuple[int, ...] = (1, 2, 3)
) -> tuple[
    GameRuntime,
    TrickCardRules,
    MemoryRecorder,
    dict[int, list[CardId]],
    BorrowResponder,
]:
    holder: list[BorrowResponder] = []
    policy = ScriptedPolicy(lambda *args: holder[0](*args))
    runtime, rules, recorder, ids = _tricks_runtime(hands, policy=policy, seats=seats)
    responder = BorrowResponder(runtime.state)
    holder.append(responder)
    return runtime, rules, recorder, ids, responder


def _equip(state: GameState, player: PlayerId, name: str) -> CardId:
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def _force_top(state: GameState, *, red: bool) -> CardId:
    deck = state.cards_in(ZoneRef(ZoneKind.DECK))
    target = next(card for card in deck if is_red(state.cards[card]) == red)
    prefix = deck[: deck.index(target)]
    if prefix:
        state.move_cards(prefix, ZoneRef(ZoneKind.DISCARD))
        state.move_cards(prefix, ZoneRef(ZoneKind.DECK))
    return target


def _decisions(recorder: MemoryRecorder) -> list[DecisionRecord]:
    return [record for record in recorder.records if isinstance(record, DecisionRecord)]


def _events(recorder: MemoryRecorder) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def test_borrow_sword_forces_target_slash_and_victim_evades_with_card_identities() -> None:
    runtime, rules, recorder, ids, responder = _runtime(
        {1: (BORROW_SWORD,), 2: (SLASH,), 3: (EVADE,)}
    )
    state = runtime.state
    borrow = ids[1][0]
    slash = ids[2][0]
    evade = ids[3][0]
    weapon = _equip(state, P2, ZHUGE_CROSSBOW)
    responder.slash_script.append((P2, slash))
    responder.evade_script.append((P3, evade))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_borrow_sword(P1, borrow, P2, P3))

    assert outcome.status is TrickUseStatus.RESOLVED
    assert (outcome.user, outcome.targets, outcome.victim) == (P1, (P2,), P3)
    assert outcome.weapon is None and outcome.nullifications == ()
    forced = outcome.slash
    assert forced is not None
    assert (forced.attacker, forced.victim) == (P2, P3)
    assert forced.committed.logical.operation is CardOperation.USE
    assert forced.committed.logical.name == SLASH
    assert forced.committed.logical.materials == (slash,)
    assert forced.evaded and forced.damage is None
    assert forced.evade is not None and forced.evade.logical.materials == (evade,)
    assert forced.response_use is not None
    assert forced.bagua is None
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == (weapon,)
    assert state.hand(P2) == () and state.hand(P3) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (evade, slash, borrow)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert [record.context for record in _decisions(recorder)] == [
        BORROW_SLASH_REASON,
        BORROW_EVADE_REASON,
    ]
    assert responder.asked == [(P2, BORROW_SLASH_REASON), (P3, BORROW_EVADE_REASON)]
    assert outcome.use.resolution == ResolutionId(1)
    assert outcome.effects[0].resolution == ResolutionId(2)
    assert forced.use.resolution == ResolutionId(3)
    assert forced.effect.resolution == ResolutionId(4)
    assert forced.response_use.resolution == ResolutionId(5)
    resolutions = rules.context.resolutions
    assert resolutions.stack == ()
    assert resolutions.lineage(ResolutionId(5)) == (
        Resolution(ResolutionId(1), "card_use", None),
        Resolution(ResolutionId(2), "card_effect", ResolutionId(1)),
        Resolution(ResolutionId(3), "card_use", ResolutionId(2)),
        Resolution(ResolutionId(4), "card_effect", ResolutionId(3)),
        Resolution(ResolutionId(5), "card_use", ResolutionId(4)),
    )


def test_borrow_sword_target_declines_and_weapon_moves_to_user_hand() -> None:
    runtime, rules, _recorder, ids, responder = _runtime({1: (BORROW_SWORD,), 2: (SLASH,)})
    state = runtime.state
    borrow = ids[1][0]
    slash = ids[2][0]
    weapon = _equip(state, P2, GUDINGDAO)
    responder.slash_script.append((P2, None))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_borrow_sword(P1, borrow, P2, P3))

    assert outcome.status is TrickUseStatus.RESOLVED
    assert outcome.slash is None and outcome.weapon == weapon
    assert outcome.nullifications == ()
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == ()
    assert state.hand(P1) == (weapon,)
    assert state.hand(P2) == (slash,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (borrow,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert responder.asked == [(P2, BORROW_SLASH_REASON)]


def test_borrow_sword_without_target_slash_transfers_weapon_without_asking() -> None:
    runtime, rules, recorder, ids, _responder = _runtime({1: (BORROW_SWORD,), 2: ()})
    state = runtime.state
    borrow = ids[1][0]
    weapon = _equip(state, P2, ZHUGE_CROSSBOW)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_borrow_sword(P1, borrow, P2, P3))

    assert outcome.status is TrickUseStatus.RESOLVED
    assert outcome.slash is None and outcome.weapon == weapon
    assert state.hand(P1) == (weapon,)
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == ()
    assert _decisions(recorder) == []


def test_borrow_sword_forced_fire_slash_uses_gudingdao_bonus_on_handless_victim() -> None:
    runtime, rules, _recorder, ids, responder = _runtime({1: (BORROW_SWORD,), 2: (FIRE_SLASH,)})
    state = runtime.state
    borrow = ids[1][0]
    fire_slash = ids[2][0]
    weapon = _equip(state, P2, GUDINGDAO)
    responder.slash_script.append((P2, fire_slash))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_borrow_sword(P1, borrow, P2, P3))

    forced = outcome.slash
    assert forced is not None and not forced.evaded
    damage = forced.damage
    assert damage is not None
    assert (damage.requested, damage.dealt, damage.nature) == (2, 2, DamageNature.FIRE)
    assert state.players[P3].health == 2
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == (weapon,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (fire_slash, borrow)
    assert state.hand(P2) == ()
    assert responder.asked == [(P2, BORROW_SLASH_REASON)]


def test_borrow_sword_nullification_cancels_without_slash_or_weapon_transfer() -> None:
    runtime, rules, recorder, ids, responder = _runtime(
        {1: (BORROW_SWORD,), 2: (NULLIFY, SLASH, PEACH)}
    )
    state = runtime.state
    borrow = ids[1][0]
    nullify, slash, peach = ids[2]
    weapon = _equip(state, P2, GUDINGDAO)
    responder.nullify_script.append((P2, nullify))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_borrow_sword(P1, borrow, P2, P3))

    assert outcome.status is TrickUseStatus.NULLIFIED
    assert outcome.slash is None and outcome.weapon is None
    [item] = outcome.nullifications
    assert (item.user, item.card, item.effective) == (P2, nullify, True)
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == (weapon,)
    assert state.hand(P2) == (slash, peach)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (nullify, borrow)
    assert [record.context for record in _decisions(recorder)] == [NULLIFY_REASON]
    assert responder.asked == [(P2, NULLIFY_REASON)]


def test_borrow_sword_forced_slash_offers_victim_equipped_bagua_judgment() -> None:
    runtime, rules, recorder, ids, responder = _runtime(
        {1: (BORROW_SWORD,), 2: (SLASH,), 3: (PEACH,)}
    )
    state = runtime.state
    borrow = ids[1][0]
    slash = ids[2][0]
    peach = ids[3][0]
    weapon = _equip(state, P2, ZHUGE_CROSSBOW)
    bagua = _equip(state, P3, BAGUA)
    judgment = _force_top(state, red=True)
    responder.slash_script.append((P2, slash))
    responder.bagua_answers.append(True)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_borrow_sword(P1, borrow, P2, P3))

    forced = outcome.slash
    assert forced is not None and forced.evaded
    assert forced.evade is None and forced.response_use is not None
    assert forced.response_use.logical.name == EVADE
    assert forced.response_use.logical.operation is CardOperation.PLAY
    assert forced.response_use.logical.materials == ()
    assert forced.response_use.logical.generated_by == BAGUA
    assert forced.bagua is not None
    assert (forced.bagua.owner, forced.bagua.armor_card) == (P3, bagua)
    assert forced.bagua.judgment_card == judgment
    assert forced.bagua.red and forced.bagua.produced_evade
    assert state.hand(P3) == (peach,)
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2)) == (weapon,)
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P3)) == (bagua,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (judgment, slash, borrow)
    judgments = [event for event in _events(recorder) if event.timing == "judgment"]
    assert len(judgments) == 1 and judgments[0].actor == P3
    assert judgments[0].source_card == judgment
    assert responder.asked == [
        (P2, BORROW_SLASH_REASON),
        (P3, BAGUA_REASON),
    ]
    assert rules.context.resolutions.stack == ()


_BORROW_ILLEGAL_CASES = [
    ("wrong-phase", "own entered play phase"),
    ("wrong-player", "own entered play phase"),
    ("wrong-hand", "not in the user's hand"),
    ("wrong-face", "does not accept the physical card face"),
    ("unknown-card", "unknown physical card"),
    ("self-target", "target must be another living player with positive health"),
    ("dead-target", "target must be another living player with positive health"),
    ("unknown-target", "target must be another living player with positive health"),
    ("no-weapon-target", "must have an equipped supported weapon"),
    ("victim-equals-target", "victim must be another living player with positive health"),
    ("dead-victim", "victim must be another living player with positive health"),
    ("unknown-victim", "victim must be another living player with positive health"),
    ("out-of-range-victim", "must be within the target's attack range"),
]


@pytest.mark.parametrize(("method", "message"), _BORROW_ILLEGAL_CASES)
def test_illegal_borrow_sword_requests_are_rejected_before_movement_and_leave_no_records(
    method: str, message: str
) -> None:
    runtime, rules, recorder, ids, _responder = _runtime(
        {1: (BORROW_SWORD, PEACH), 2: (SLASH, PEACH), 3: (PEACH,), 4: (PEACH,)},
        seats=(1, 2, 3, 4),
    )
    state = runtime.state
    card, peach = ids[1]
    if method != "no-weapon-target":
        _equip(state, P2, ZHUGE_CROSSBOW)
    enter_play(runtime, 1, 1)
    if method == "wrong-phase":
        state.current_phase = "discard"
        program = rules.use_borrow_sword(P1, card, P2, P3)
    elif method == "wrong-player":
        program = rules.use_borrow_sword(P2, ids[2][0], P3, P4)
    elif method == "wrong-hand":
        program = rules.use_borrow_sword(P1, ids[2][0], P2, P3)
    elif method == "wrong-face":
        program = rules.use_borrow_sword(P1, peach, P2, P3)
    elif method == "unknown-card":
        program = rules.use_borrow_sword(P1, CardId(999), P2, P3)
    elif method == "dead-target":
        state.players[P2].alive = False
        program = rules.use_borrow_sword(P1, card, P2, P3)
    elif method == "unknown-target":
        program = rules.use_borrow_sword(P1, card, PlayerId(99), P3)
    elif method == "self-target":
        program = rules.use_borrow_sword(P1, card, P1, P3)
    elif method == "no-weapon-target":
        program = rules.use_borrow_sword(P1, card, P2, P3)
    elif method == "victim-equals-target":
        program = rules.use_borrow_sword(P1, card, P2, P2)
    elif method == "dead-victim":
        state.players[P3].alive = False
        program = rules.use_borrow_sword(P1, card, P2, P3)
    elif method == "unknown-victim":
        program = rules.use_borrow_sword(P1, card, P2, PlayerId(99))
    else:
        program = rules.use_borrow_sword(P1, card, P2, P4)
    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(TrickRuleViolation, match=message):
        drive(runtime, program)
    assert state.snapshot() == before and len(recorder.records) == initial_records
    assert state.hand(P1) == (card, peach)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()


def test_borrow_sword_forced_slash_ignores_target_wine_limit_and_off_turn_phase() -> None:
    runtime, rules, _recorder, ids, responder = _runtime(
        {1: (BORROW_SWORD,), 2: (SLASH, SLASH, "酒")}
    )
    state = runtime.state
    borrow = ids[1][0]
    used_slash, forced_slash, wine = ids[2]
    _equip(state, P2, QINGGANG)
    enter_play(runtime, 2, 1)
    basic_rules = BasicCardRules(runtime)
    first = drive(runtime, basic_rules.use_slash(P2, used_slash, P1))
    assert first.status is BasicUseStatus.DAMAGED
    armed = drive(runtime, basic_rules.use_wine(P2, wine))
    assert armed.status is BasicUseStatus.WINE_ARMED
    assert _mark_value(state.marks, P2, "slash_used") == 1
    assert _mark_value(state.marks, P2, "wine_pending") == 2
    assert state.players[P1].health == 3

    responder.slash_script.append((P2, forced_slash))
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_borrow_sword(P1, borrow, P2, P3))

    assert outcome.status is TrickUseStatus.RESOLVED
    forced = outcome.slash
    assert forced is not None
    assert (forced.attacker, forced.victim) == (P2, P3)
    assert forced.committed.logical.materials == (forced_slash,)
    assert forced.committed.logical.name == SLASH
    assert not forced.evaded and forced.evade is None
    assert forced.damage is not None
    assert forced.damage.dealt == 1
    assert forced.damage.nature is DamageNature.NORMAL
    assert state.players[P3].health == 3
    assert _mark_value(state.marks, P2, "slash_used") == 1
    assert _mark_value(state.marks, P2, "wine_pending") == 2
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        used_slash,
        wine,
        forced_slash,
        borrow,
    )
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []
