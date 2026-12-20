"""Production evidence for the authored Dong Zhuo 暴袭 black-target window."""

from __future__ import annotations

from collections import deque
from pathlib import Path
from typing import Any

import pytest

from experiments.original_designs.dong_zhuo import BAO_XI, JIAN_JI
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import CARD_TARGET_EVENT, CardColor, CardFace
from sgs.rules.sdk import SkillDef, VirtualCard
from sgs.rules.sdk.loader import ExtensionLoader
from sgs.rules.sdk.types import ViewAsCapability
from sgs.rules.standard_military.basic import SLASH, BasicUseStatus
from sgs.rules.standard_military.tricks import TrickCardRules
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from tests.helpers import ScriptedPolicy, drive, enter_play, first_option
from tests.test_standard_military_basic_rules import _runtime

P1, P2 = PlayerId(1), PlayerId(2)
ROOT = Path(__file__).resolve().parents[1]
DONG_ZHUO_SOURCE = ROOT / "experiments" / "original_designs" / "dong_zhuo.py"
BLACK = frozenset({"spade", "club"})
RED = frozenset({"heart", "diamond"})


class _RaidPolicy:
    def __init__(self, answers: tuple[bool, ...]) -> None:
        self.answers = deque(answers)
        self.activations: list[str] = []
        self.selections: list[str] = []

    def __call__(
        self, _observation: Observation, request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        reason = request.context.reason
        if reason == f"{BAO_XI}/activate":
            self.activations.append(reason)
            accept = self.answers.popleft()
            return pick(choice.options[0 if accept else 1].handle)
        if reason == f"{BAO_XI}/discard":
            self.selections.append(reason)
            if choice.kind == "subset":
                return Selection("list", items=(pick(choice.options[0].handle),))
            return first_option(choice)
        return first_option(choice)


def _rule_book() -> Any:
    from sgs.rules.sdk import RuleBook

    return RuleBook(ExtensionLoader().load_paths([DONG_ZHUO_SOURCE]))


def _take(runtime: Any, name: str, suits: frozenset[str]) -> CardId:
    state = runtime.state
    deck = set(state.cards_in(ZoneRef(ZoneKind.DECK)))
    card = next(
        card
        for card in state.cards.values()
        if card.id in deck and card.name == name and card.suit in suits
    )
    return card.id


def _give(runtime: Any, player: PlayerId, name: str, suits: frozenset[str]) -> CardId:
    card = _take(runtime, name, suits)
    runtime.state.move_cards((card,), ZoneRef(ZoneKind.HAND, player))
    return card


def _give_any(runtime: Any, player: PlayerId, suits: frozenset[str]) -> CardId:
    state = runtime.state
    deck = set(state.cards_in(ZoneRef(ZoneKind.DECK)))
    card = next(card.id for card in state.cards.values() if card.id in deck and card.suit in suits)
    state.move_cards((card,), ZoneRef(ZoneKind.HAND, player))
    return card


def _runtime_with_baoxi(policy: _RaidPolicy, *, triggers: Any = None) -> tuple[Any, Any, Any]:
    runtime, basic, recorder, _ids = _runtime(
        {},
        seats=(1, 2),
        policies={P1: ScriptedPolicy(policy), P2: ScriptedPolicy(policy)},
        triggers=_rule_book() if triggers is None else triggers,
    )
    runtime.state.players[P1].skills.append(SkillGrant(1, BAO_XI))
    enter_play(runtime, 1, 1)
    return runtime, basic, recorder


def test_baoxi_discards_pays_damage_and_gains_max_health_then_turn_limit_suppresses() -> None:
    policy = _RaidPolicy((True,))
    runtime, basic, recorder = _runtime_with_baoxi(policy)
    state = runtime.state
    slash = _give(runtime, P1, "杀", BLACK)
    cost = _give(runtime, P1, "桃", RED)

    outcome = drive(runtime, basic.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert state.players[P1].max_health == 5
    assert state.players[P2].health == 2
    assert cost in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    invocations = [
        record.status
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == BAO_XI
    ]
    assert invocations == ["opportunity", "started", "committed", "completed"]
    targets = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == CARD_TARGET_EVENT
    ]
    assert len(targets) == 1
    assert targets[0].payload["black"] is True and targets[0].payload["target"] == int(P2)
    assert policy.activations == [f"{BAO_XI}/activate"]
    assert policy.selections == [f"{BAO_XI}/discard"]
    assert state.invariant_violations() == []

    # A second black card targeting P2 in the same turn does not re-open 暴袭.
    duel = _give(runtime, P1, "决斗", BLACK)
    _give(runtime, P1, "酒", RED)
    drive(runtime, TrickCardRules(runtime).use_duel(P1, duel, P2))
    assert len(policy.activations) == 1 and len(policy.selections) == 1
    assert state.players[P1].max_health == 5
    assert (
        len(
            [
                r
                for r in recorder.records
                if isinstance(r, EventRecord) and r.timing == CARD_TARGET_EVENT
            ]
        )
        == 2
    )


def test_baoxi_decline_does_not_charge_and_next_black_target_can_commit() -> None:
    policy = _RaidPolicy((False, True))
    runtime, basic, recorder = _runtime_with_baoxi(policy)
    state = runtime.state
    slash = _give(runtime, P1, "杀", BLACK)
    cost = _give(runtime, P1, "桃", RED)
    duel = _give(runtime, P1, "决斗", BLACK)
    spare = _give(runtime, P1, "酒", RED)

    drive(runtime, basic.use_slash(P1, slash, P2))
    assert state.players[P1].max_health == 4
    assert cost in state.hand(P1)
    drive(runtime, TrickCardRules(runtime).use_duel(P1, duel, P2))

    assert state.players[P1].max_health == 5
    assert cost in state.cards_in(ZoneRef(ZoneKind.DISCARD))
    assert spare in state.hand(P1)
    committed = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord)
        and record.skill == BAO_XI
        and record.status == "committed"
    ]
    declined = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord)
        and record.skill == BAO_XI
        and record.status == "declined"
    ]
    assert len(committed) == len(declined) == 1
    decisions = [r for r in recorder.records if isinstance(r, DecisionRecord)]
    assert sum(r.context == f"{BAO_XI}/discard" for r in decisions) == 1
    assert state.invariant_violations() == []


def test_red_card_target_does_not_open_baoxi() -> None:
    policy = _RaidPolicy(())
    runtime, basic, recorder = _runtime_with_baoxi(policy)
    state = runtime.state
    slash = _give(runtime, P1, "杀", RED)

    drive(runtime, basic.use_slash(P1, slash, P2))

    assert policy.activations == []
    assert state.players[P1].max_health == 4
    assert not [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == BAO_XI
    ]
    target = next(
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == CARD_TARGET_EVENT
    )
    assert target.payload["black"] is False and target.payload["suit"] in RED


@pytest.mark.parametrize(
    (
        "material_colors",
        "effective_face",
        "expected_black",
        "expected_color",
        "expected_resolved",
        "expected_trigger",
    ),
    (
        ((BLACK, BLACK), None, True, "black", True, True),
        ((RED, RED), None, False, "red", True, False),
        ((RED, BLACK), None, False, None, True, False),
        (
            (RED, RED),
            CardFace(SLASH, suit=None, rank=None, color=CardColor.BLACK),
            True,
            "black",
            True,
            True,
        ),
        (
            (BLACK, BLACK),
            CardFace(SLASH, suit=None, rank=None, color=CardColor.RED),
            False,
            "red",
            True,
            False,
        ),
        (
            (BLACK, BLACK),
            CardFace(SLASH, suit_resolved=False, rank_resolved=False, color_resolved=False),
            None,
            None,
            False,
            False,
        ),
    ),
    ids=("same-black", "same-red", "mixed", "rewrite-black", "rewrite-red", "unresolved"),
)
def test_baoxi_uses_committed_logical_color_not_single_material_heuristic(
    material_colors: tuple[frozenset[str], frozenset[str]],
    effective_face: CardFace | None,
    expected_black: bool | None,
    expected_color: str | None,
    expected_resolved: bool,
    expected_trigger: bool,
) -> None:
    tag = f"{'-'.join(sorted(material_colors[0]))}-{'-'.join(sorted(material_colors[1]))}"
    policy = _RaidPolicy((True,) if expected_trigger else ())
    book = _rule_book()
    runtime, basic, recorder = _runtime_with_baoxi(policy, triggers=book)
    state = runtime.state
    materials = (
        _give_any(runtime, P1, material_colors[0]),
        _give_any(runtime, P1, material_colors[1]),
    )
    _give_any(runtime, P1, RED)
    skill = SkillId(f"test.synthetic.card-target-face.{tag}")
    state.players[P1].skills.append(SkillGrant(2, skill))

    def provider(
        _state: Any,
        player: PlayerId,
        instance: int,
        use: str,
        view_as: Any,
    ) -> tuple[VirtualCard, ...]:
        del view_as
        if player != P1 or instance != 2 or use != "play":
            return ()
        return (
            VirtualCard(
                name=SLASH,
                materials=materials,
                use=use,
                source_skill=skill,
                source_instance=instance,
                effective_face=effective_face,
            ),
        )

    book.skills[skill] = SkillDef(
        skill,
        "合成牌面转换",
        capabilities=(ViewAsCapability(provider),),
    )
    outcome = drive(
        runtime,
        use_card(
            basic,
            UseCardRequest(
                user=P1,
                name=SLASH,
                materials=materials,
                targets=(P2,),
                source_skill=skill,
                source_instance=2,
                reason="test/baoxi-logical-face",
            ),
        ),
    )

    assert outcome.outcome.status is BasicUseStatus.DAMAGED
    [target] = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == CARD_TARGET_EVENT
    ]
    assert target.payload["suit"] is None
    assert target.payload["black"] is expected_black
    assert target.payload["color"] == expected_color
    assert target.payload["color_resolved"] is expected_resolved
    assert bool(policy.activations) is expected_trigger
    assert state.players[P1].max_health == (5 if expected_trigger else 4)
    assert state.invariant_violations() == []


def test_baoxi_growth_triggers_awakened_jian_ji_draw_exactly_once() -> None:
    policy = _RaidPolicy((True,))
    runtime, basic, recorder = _runtime_with_baoxi(policy)
    state = runtime.state
    state.players[P1].skills.append(SkillGrant(2, JIAN_JI))
    slash = _give(runtime, P1, "杀", BLACK)
    _give(runtime, P1, "桃", RED)

    drive(runtime, basic.use_slash(P1, slash, P2))

    assert (state.players[P1].health, state.players[P1].max_health) == (4, 5)
    assert len(state.hand(P1)) == 1
    changed = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord)
        and record.timing == "health.changed"
        and record.targets == (P1,)
    ]
    assert len(changed) == 1
    assert changed[0].payload["health_delta"] == 0
    assert changed[0].payload["max_health_delta"] == 1
    drawn = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord) and record.timing == "cards_drawn"
    ]
    assert len(drawn) == 1
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == JIAN_JI
    ]
    assert [record.status for record in invocations] == [
        "opportunity",
        "started",
        "committed",
        "completed",
    ]
