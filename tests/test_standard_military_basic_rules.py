"""Production basic-card slice tests on real physical target-deck cards.

These are direct rule-layer tests of ``BasicCardRules``. They do not invoke
``BasicUsePrototype``, do not claim a frozen S0 contract and do not change the
admission ledger or coverage count.
"""

from __future__ import annotations

from collections import defaultdict, deque
from typing import Any

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardEffectId, CardId, CardUseId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import EventRecord
from sgs.engine.errors import DecisionRejectedError
from sgs.engine.events import GameEvent, TriggerInvocation, TriggerSource
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import GameState, PlayerState, SkillGrant, Suit, ZoneKind, ZoneRef
from sgs.rules.domain import (
    CARD_COMMITTED_EVENT,
    CardColor,
    CardFace,
    CardOperation,
    DamageNature,
    LogicalCard,
    RuleViolation,
    is_black,
    is_red,
)
from sgs.rules.sdk import ContentRegistry, RuleBook, SkillDef, VirtualCard
from sgs.rules.standard_military import build_target_deck
from sgs.rules.standard_military.basic import (
    EVADE,
    FIRE_SLASH,
    PEACH,
    SLASH,
    THUNDER_SLASH,
    WINE,
    BasicCardRules,
    BasicRuleViolation,
    BasicUseStatus,
    seat_distance,
)
from sgs.rules.standard_military.usage import (
    UseCardRequest,
    UsePermission,
    UseWaiver,
    plan_card_use,
    use_card,
)
from sgs.simulation.runner import build_observation
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive, enter_play, first_option

P1, P2, P3, P4 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4)


def _decline(
    _observation: Observation, _request: DecisionRequest, _choice: ChoiceView
) -> Selection:
    return Selection("none")


def _accept_first(
    _observation: Observation, _request: DecisionRequest, choice: ChoiceView
) -> Selection:
    if choice.kind == "optional":
        child = choice.children[0]
        return Selection("some", items=(pick(child.options[0].handle),))
    return first_option(choice)


class MarkProbe:
    """Trigger source that snapshots rule marks whenever a window opens."""

    def __init__(self) -> None:
        self.windows: list[tuple[str, dict[tuple[PlayerId, str, str], int]]] = []

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        del timing
        self.windows.append((event.timing, dict(state.marks)))
        return ()


def _mark_value(marks: dict[tuple[PlayerId, str, str], int], player: PlayerId, key: str) -> int:
    prefix = f"{key}:"
    for (owner, _namespace, name), value in marks.items():
        if owner == player and name.startswith(prefix):
            return value
    return 0


def _runtime(
    hands: dict[int, tuple[str, ...]],
    *,
    policies: dict[PlayerId, ScriptedPolicy] | None = None,
    seats: tuple[int, ...] = (1, 2),
    triggers: TriggerSource | None = None,
) -> tuple[GameRuntime, BasicCardRules, MemoryRecorder, dict[int, list[CardId]]]:
    cards = build_target_deck()
    available: dict[str, deque[CardId]] = defaultdict(deque)
    for card in cards:
        available[card.name].append(card.id)
    hand_ids: dict[int, list[CardId]] = {}
    chosen: set[CardId] = set()
    for raw_player, names in hands.items():
        picked: list[CardId] = []
        for name in names:
            assert available[name], f"target deck has no remaining {name}"
            card_id = available[name].popleft()
            picked.append(card_id)
            chosen.add(card_id)
        hand_ids[raw_player] = picked
    players = tuple(
        PlayerState(PlayerId(seat), f"seat-{seat}", seat, health=4, max_health=4) for seat in seats
    )
    state = GameState(cards, players)
    state.place_new_cards(
        tuple(card.id for card in cards if card.id not in chosen), ZoneRef(ZoneKind.DECK)
    )
    for raw_player, ids in hand_ids.items():
        state.place_new_cards(tuple(ids), ZoneRef(ZoneKind.HAND, PlayerId(raw_player)))
    empty_rules = RuleBook(ContentRegistry().resolve())
    recorder = MemoryRecorder()
    selected_policies: dict[PlayerId, Any] = {
        player.id: ScriptedPolicy(_accept_first) for player in players
    }
    if policies is not None:
        selected_policies.update(policies)
    runtime = GameRuntime(
        game_id="formal-basic-rules-test",
        rules_version="basic-slice-not-admitted",
        seed=13,
        state=state,
        scheduler=TurnScheduler(
            ("play",), tuple(player.id for player in players), lambda who: state.players[who].alive
        ),
        triggers=empty_rules if triggers is None else triggers,
        decision_oracle=PolicyDecisionOracle(selected_policies),
        chance_oracle=SeededChanceOracle(13),
        recorder=recorder,
        observer=build_observation,
    )
    return runtime, BasicCardRules(runtime), recorder, hand_ids


class _TwoMaterialConversionSource:
    """Synthetic conversion source for exercising production card-use paths."""

    def __init__(
        self,
        materials: tuple[CardId, ...],
        skill: SkillId,
        *,
        name: str,
        use: str,
        effective_face: CardFace | None = None,
    ) -> None:
        self.materials = materials
        self.skill = skill
        self.name = name
        self.use = use
        self.effective_face = effective_face

    def collect(
        self, timing: str, event: GameEvent, state: GameState
    ) -> tuple[TriggerInvocation, ...]:
        del timing, event, state
        return ()

    def definition(self, skill: SkillId) -> object | None:
        return object() if skill == self.skill else None

    def virtual_cards(self, _state: GameState, _player: PlayerId, use: str):
        if use != self.use:
            return ()
        return (
            VirtualCard(
                name=self.name,
                materials=self.materials,
                use=use,
                source_skill=self.skill,
                source_instance=1,
                effective_face=self.effective_face,
            ),
        )


def _events(recorder: MemoryRecorder) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


@pytest.mark.parametrize(
    ("face", "nature"),
    [
        (SLASH, DamageNature.NORMAL),
        (FIRE_SLASH, DamageNature.FIRE),
        (THUNDER_SLASH, DamageNature.THUNDER),
    ],
)
def test_physical_slash_faces_commit_once_and_request_typed_base_damage(
    face: str, nature: DamageNature
) -> None:
    runtime, rules, recorder, ids = _runtime({1: (face, PEACH), 2: ()})
    state = runtime.state
    enter_play(runtime, 1, 1)
    slash = ids[1][0]

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert (outcome.user, outcome.targets) == (P1, (P2,))
    assert outcome.committed.logical.name == face
    assert outcome.committed.logical.operation is CardOperation.USE
    assert outcome.committed.logical.materials == (slash,)
    assert not outcome.committed.logical.virtual
    assert outcome.response is None and outcome.wine_bonus == 0
    damage = outcome.damage
    assert damage is not None
    assert (damage.requested, damage.dealt, damage.nature) == (1, 1, nature)
    assert (damage.hp_before, damage.hp_after_application, damage.hp_after_resolution) == (4, 3, 3)
    assert damage.dying is None and damage.target_alive
    assert state.hand(P1) == (ids[1][1],)
    assert state.hand(P2) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (slash,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []

    events = _events(recorder)
    commit = next(event for event in events if event.timing == "card_committed")
    assert commit.id == outcome.committed.event_id
    assert commit.actor == P1 and commit.source_card == slash
    assert commit.payload == {
        "player": 1,
        "name": face,
        "operation": "use",
        "materials": [int(slash)],
        "virtual": False,
        "source_instance": None,
    }
    assert all("prototype" not in (event.summary or "").lower() for event in events)


def test_successful_evade_is_a_separate_physical_play_and_prevents_damage() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: (EVADE, EVADE)})
    state = runtime.state
    enter_play(runtime, 1, 1)
    slash = ids[1][0]
    played, retained = ids[2]

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.EVADED
    assert outcome.damage is None and outcome.recovery is None
    assert outcome.response is not None
    assert outcome.response.logical.operation is CardOperation.PLAY
    assert outcome.response.logical.name == EVADE
    assert outcome.response.logical.materials == (played,)
    assert not outcome.response.logical.virtual
    assert state.hand(P2) == (retained,)
    assert (state.players[P1].health, state.players[P2].health) == (4, 4)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (played, slash)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    commits = [event for event in _events(recorder) if event.timing == "card_committed"]
    assert [
        (event.actor, event.payload["operation"], event.payload["name"]) for event in commits
    ] == [
        (P1, "use", SLASH),
        (P2, "play", EVADE),
    ]
    assert all(event.source_skill is None for event in commits)
    assert state.invariant_violations() == []


def test_two_material_converted_evade_discards_every_committed_material() -> None:
    skill = SkillId("test.synthetic.two-material-evade")

    def choose_conversion(
        _observation: Observation, _request: DecisionRequest, choice: ChoiceView
    ) -> Selection:
        return Selection("some", items=(pick(choice.children[0].options[-1].handle),))

    runtime, rules, _recorder, ids = _runtime(
        {1: (SLASH,), 2: (EVADE, WINE)},
        policies={P2: ScriptedPolicy(choose_conversion)},
    )
    state = runtime.state
    first, second = ids[2]
    state.players[P2].skills.append(SkillGrant(1, skill))
    runtime.triggers = _TwoMaterialConversionSource(
        (first, second), skill, name=EVADE, use="respond"
    )
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, ids[1][0], P2))

    assert outcome.status is BasicUseStatus.EVADED
    assert outcome.response is not None
    assert outcome.response.logical.materials == (first, second)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (first, second, ids[1][0])
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_two_material_converted_slash_plans_purely_and_uses_shared_executor() -> None:
    skill = SkillId("test.synthetic.two-material-slash")
    runtime, rules, recorder, ids = _runtime({1: (SLASH, WINE), 2: ()})
    state = runtime.state
    first, second = ids[1]
    state.players[P1].skills.append(SkillGrant(1, skill))
    rulebook = runtime.triggers
    assert isinstance(rulebook, RuleBook)
    rulebook.skills[skill] = SkillDef(skill, "合成两材料转换")
    runtime.triggers = _TwoMaterialConversionSource((first, second), skill, name=SLASH, use="play")
    enter_play(runtime, 1, 1)
    request = UseCardRequest(
        user=P1,
        name=SLASH,
        materials=(first, second),
        targets=(P2,),
        source_skill=skill,
        source_instance=1,
        reason="test/two-material-slash",
    )
    before = state.snapshot()
    records_before = len(recorder.records)

    plan = plan_card_use(rules, request)

    assert plan is not None
    assert state.snapshot() == before
    assert len(recorder.records) == records_before
    execution = drive(runtime, use_card(rules, request))

    assert execution.committed.logical.materials == (first, second)
    assert execution.committed.logical.source_skill == skill
    assert execution.committed.logical.source_instance == 1
    assert execution.outcome.status is BasicUseStatus.DAMAGED
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (first, second)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.players[P2].health == 3
    assert state.invariant_violations() == []


def _converted_pair_runtime(
    tag: str,
    colors: tuple[CardColor, CardColor],
    *,
    effective_face: CardFace | None = None,
) -> tuple[GameRuntime, BasicCardRules, MemoryRecorder, SkillId, tuple[CardId, CardId]]:
    runtime, rules, recorder, _ids = _runtime({1: (), 2: ()})
    state = runtime.state
    materials: list[CardId] = []
    for wanted in colors:
        card = next(
            card
            for card in state.cards.values()
            if card.id in state.cards_in(ZoneRef(ZoneKind.DECK))
            and (CardColor.RED if is_red(card) else CardColor.BLACK) is wanted
        )
        state.move_cards((card.id,), ZoneRef(ZoneKind.HAND, P1))
        materials.append(card.id)
    pair = (materials[0], materials[1])
    skill = SkillId(f"test.synthetic.multi-material-face.{tag}")
    state.players[P1].skills.append(SkillGrant(1, skill))
    rulebook = runtime.triggers
    assert isinstance(rulebook, RuleBook)
    rulebook.skills[skill] = SkillDef(skill, "合成多材料牌面")
    runtime.triggers = _TwoMaterialConversionSource(
        pair,
        skill,
        name=SLASH,
        use="play",
        effective_face=effective_face,
    )
    renwang = next(card for card in state.cards.values() if card.name == "仁王盾")
    state.move_cards((renwang.id,), ZoneRef(ZoneKind.EQUIPMENT, P2))
    enter_play(runtime, 1, 1)
    return runtime, rules, recorder, skill, pair


def _conversion_request(
    materials: tuple[CardId, CardId], skill: SkillId, reason: str
) -> UseCardRequest:
    return UseCardRequest(
        user=P1,
        name=SLASH,
        materials=materials,
        targets=(P2,),
        source_skill=skill,
        source_instance=1,
        reason=reason,
    )


def test_unresolved_effective_color_fails_closed_before_renwang_commit() -> None:
    unresolved = CardFace(SLASH, suit_resolved=False, rank_resolved=False, color_resolved=False)
    runtime, rules, recorder, skill, materials = _converted_pair_runtime(
        "unresolved", (CardColor.BLACK, CardColor.BLACK), effective_face=unresolved
    )
    state = runtime.state
    request = _conversion_request(materials, skill, "test/unresolved-multi-material-color")
    before = state.snapshot()
    records_before = len(recorder.records)

    with pytest.raises(BasicRuleViolation, match="explicit effective color"):
        drive(runtime, use_card(rules, request))

    assert state.snapshot() == before
    assert len(recorder.records) == records_before
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()


def test_resolved_attribute_less_face_is_distinct_from_unresolved_color_and_suit() -> None:
    no_attributes = CardFace(SLASH, None, None)
    unresolved = CardFace(SLASH, None, None, suit_resolved=False)

    assert no_attributes.color_resolved is True and no_attributes.color is None
    assert is_red(no_attributes) is False and is_black(no_attributes) is False
    assert unresolved.color_resolved is False
    assert is_red(unresolved) is None and is_black(unresolved) is None


@pytest.mark.parametrize(
    ("colors", "expected_color", "expected_status"),
    [
        ((CardColor.BLACK, CardColor.BLACK), CardColor.BLACK, BasicUseStatus.INVALIDATED),
        ((CardColor.RED, CardColor.RED), CardColor.RED, BasicUseStatus.DAMAGED),
        ((CardColor.RED, CardColor.BLACK), None, BasicUseStatus.DAMAGED),
    ],
)
def test_default_multimaterial_face_derives_only_agreeing_material_color(
    colors: tuple[CardColor, CardColor],
    expected_color: CardColor | None,
    expected_status: BasicUseStatus,
) -> None:
    tag = f"{colors[0].value}-{colors[1].value}"
    runtime, rules, _recorder, skill, materials = _converted_pair_runtime(tag, colors)
    state = runtime.state

    execution = drive(
        runtime,
        use_card(rules, _conversion_request(materials, skill, f"test/multi-material/{tag}")),
    )

    face = execution.committed.logical.face
    assert face.color == expected_color and face.color_resolved is True
    assert face.suit is None and face.suit_resolved is True
    assert face.rank is None and face.rank_resolved is True
    assert execution.outcome.status is expected_status
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()


def test_zero_material_logical_face_has_no_color_suit_or_rank() -> None:
    logical = LogicalCard(SLASH, CardOperation.USE, (), generated_by="synthetic")

    face = logical.face

    assert face == CardFace(SLASH, None, None)
    assert face.color_resolved is True and face.color is None
    assert face.suit_resolved is True and face.rank_resolved is True
    assert is_red(face) is False and is_black(face) is False


def test_card_face_rejects_conflicting_or_partially_unresolved_color() -> None:
    with pytest.raises(ValueError, match="conflicts with its defined suit"):
        CardFace(SLASH, "spade", 7, color=CardColor.RED)
    with pytest.raises(ValueError, match="cannot carry a value"):
        CardFace(SLASH, color=CardColor.BLACK, color_resolved=False)


def test_explicit_effective_color_rewrite_drives_renwang_without_suit() -> None:
    rewritten = CardFace(SLASH, suit=None, rank=None, color=CardColor.BLACK)
    runtime, rules, _recorder, skill, materials = _converted_pair_runtime(
        "rewritten-black",
        (CardColor.RED, CardColor.RED),
        effective_face=rewritten,
    )
    state = runtime.state

    execution = drive(
        runtime,
        use_card(rules, _conversion_request(materials, skill, "test/color-rewrite")),
    )

    assert execution.committed.logical.face == rewritten
    assert execution.outcome.status is BasicUseStatus.INVALIDATED
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()


def test_synthetic_attribute_less_multimaterial_slash_reaches_renwang_capability() -> None:
    skill = SkillId("test.synthetic.attribute-less-multi-material-face")
    runtime, rules, _recorder, ids = _runtime({1: (SLASH, WINE), 2: ()})
    state = runtime.state
    materials = tuple(ids[1])
    face = CardFace(SLASH, None, None)
    state.players[P1].skills.append(SkillGrant(1, skill))
    rulebook = runtime.triggers
    assert isinstance(rulebook, RuleBook)
    rulebook.skills[skill] = SkillDef(skill, "合成无牌面属性转换")
    runtime.triggers = _TwoMaterialConversionSource(
        materials, skill, name=SLASH, use="play", effective_face=face
    )
    renwang = next(card for card in state.cards.values() if card.name == "仁王盾")
    state.move_cards((renwang.id,), ZoneRef(ZoneKind.EQUIPMENT, P2))
    enter_play(runtime, 1, 1)
    request = UseCardRequest(
        user=P1,
        name=SLASH,
        materials=materials,
        targets=(P2,),
        source_skill=skill,
        source_instance=1,
        reason="test/attribute-less-multi-material-face",
    )

    execution = drive(runtime, use_card(rules, request))

    assert execution.committed.logical.face == face
    assert execution.outcome.status is BasicUseStatus.DAMAGED
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == materials


def test_explicit_multi_material_suit_drives_renwang_invalidation() -> None:
    skill = SkillId("test.synthetic.explicit-multi-material-suit")
    runtime, rules, _recorder, ids = _runtime({1: (SLASH, WINE), 2: ()})
    state = runtime.state
    first, second = ids[1]
    first_suit = state.cards[first].suit
    effective_suit: Suit = "spade" if first_suit in {"heart", "diamond"} else "heart"
    effective_face = CardFace(SLASH, effective_suit, 8)
    state.players[P1].skills.append(SkillGrant(1, skill))
    rulebook = runtime.triggers
    assert isinstance(rulebook, RuleBook)
    rulebook.skills[skill] = SkillDef(skill, "显式逻辑花色转换")
    runtime.triggers = _TwoMaterialConversionSource(
        (first, second),
        skill,
        name=SLASH,
        use="play",
        effective_face=effective_face,
    )
    renwang = next(card for card in state.cards.values() if card.name == "仁王盾")
    state.move_cards((renwang.id,), ZoneRef(ZoneKind.EQUIPMENT, P2))
    enter_play(runtime, 1, 1)
    request = UseCardRequest(
        user=P1,
        name=SLASH,
        materials=(first, second),
        targets=(P2,),
        source_skill=skill,
        source_instance=1,
        reason="test/explicit-multi-material-suit",
    )

    execution = drive(runtime, use_card(rules, request))

    assert execution.committed.logical.face == effective_face
    if effective_suit in {"spade", "club"}:
        assert execution.outcome.status is BasicUseStatus.INVALIDATED
    else:
        assert execution.outcome.status is BasicUseStatus.DAMAGED
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()


def test_failed_two_material_slash_keeps_commit_cost_and_reports_failure() -> None:
    skill = SkillId("test.synthetic.failed-two-material-slash")

    def invalid_evade(
        _observation: Observation, _request: DecisionRequest, _choice: ChoiceView
    ) -> Selection:
        return Selection("some", items=(Selection("option", handle="stale-handle"),))

    runtime, rules, recorder, ids = _runtime(
        {1: (SLASH, WINE), 2: (EVADE,)},
        policies={P2: ScriptedPolicy(invalid_evade)},
    )
    state = runtime.state
    first, second = ids[1]
    state.players[P1].skills.append(SkillGrant(1, skill))
    rulebook = runtime.triggers
    assert isinstance(rulebook, RuleBook)
    rulebook.skills[skill] = SkillDef(skill, "合成两材料失败测试")
    runtime.triggers = _TwoMaterialConversionSource((first, second), skill, name=SLASH, use="play")
    enter_play(runtime, 1, 1)
    request = UseCardRequest(
        user=P1,
        name=SLASH,
        materials=(first, second),
        targets=(P2,),
        source_skill=skill,
        source_instance=1,
        reason="test/failing-two-material-slash",
    )

    with pytest.raises(DecisionRejectedError):
        drive(runtime, use_card(rules, request))

    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == (first, second)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == ()
    assert _mark_value(state.marks, P1, "slash_used") == 1
    [committed] = [event for event in _events(recorder) if event.timing == "card_committed"]
    assert committed.source_skill == skill
    assert committed.payload["materials"] == [int(first), int(second)]
    assert state.invariant_violations() == []


def test_precommitted_two_material_slash_uses_the_same_resolver() -> None:
    skill = SkillId("test.synthetic.precommitted-two-material-slash")
    runtime, rules, _recorder, ids = _runtime({1: (SLASH, WINE), 2: ()})
    state = runtime.state
    first, second = ids[1]
    state.players[P1].skills.append(SkillGrant(1, skill))
    rulebook = runtime.triggers
    assert isinstance(rulebook, RuleBook)
    rulebook.skills[skill] = SkillDef(skill, "合成两材料强制转换")
    runtime.triggers = _TwoMaterialConversionSource((first, second), skill, name=SLASH, use="play")
    enter_play(runtime, 1, 1)

    permission = UsePermission(frozenset((UseWaiver.USE_LIMIT, UseWaiver.WINE)))

    async def commit_then_use():
        committed = await rules.context.commit_card(
            P1,
            SLASH,
            (first, second),
            operation=CardOperation.USE,
            source_skill=skill,
            source_instance=1,
            reason="test/precommit-two-material-slash",
        )
        ordinary = UseCardRequest.for_committed(
            committed,
            user=P1,
            targets=(P2,),
            reason="test/resolve-precommitted-two-material-slash",
        )
        with pytest.raises(BasicRuleViolation, match="unsettled rule costs"):
            await use_card(rules, ordinary)
        assert _mark_value(state.marks, P1, "slash_used") == 0
        request = UseCardRequest.for_committed(
            committed,
            user=P1,
            targets=(P2,),
            reason="test/resolve-precommitted-two-material-slash-with-waiver",
            permission=permission,
        )
        return await use_card(rules, request), request

    execution, request = drive(runtime, commit_then_use())

    assert execution.committed.logical.materials == (first, second)
    assert execution.outcome.status is BasicUseStatus.DAMAGED
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (first, second)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert _mark_value(state.marks, P1, "slash_used") == 0
    assert state.invariant_violations() == []
    before = state.snapshot()
    records_before = len(_events(_recorder))

    with pytest.raises(BasicRuleViolation, match="already has a CardUse"):
        drive(runtime, use_card(rules, request))

    assert state.snapshot() == before
    assert len(_events(_recorder)) == records_before


def test_two_material_converted_slash_opens_one_effect_per_target() -> None:
    skill = SkillId("test.synthetic.two-material-multi-target-slash")
    runtime, rules, _recorder, ids = _runtime({1: (SLASH, WINE), 2: (), 3: ()}, seats=(1, 2, 3))
    state = runtime.state
    first, second = ids[1]
    state.players[P1].skills.append(SkillGrant(1, skill))
    rulebook = runtime.triggers
    assert isinstance(rulebook, RuleBook)
    rulebook.skills[skill] = SkillDef(skill, "合成两材料多目标转换")
    runtime.triggers = _TwoMaterialConversionSource((first, second), skill, name=SLASH, use="play")
    halberd = next(card for card in state.cards.values() if card.name == "方天画戟")
    state.move_cards((halberd.id,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    enter_play(runtime, 1, 1)

    execution = drive(
        runtime,
        use_card(
            rules,
            UseCardRequest(
                user=P1,
                name=SLASH,
                materials=(first, second),
                targets=(P2, P3),
                source_skill=skill,
                source_instance=1,
                reason="test/two-material-multi-target-slash",
            ),
        ),
    )

    assert execution.committed.logical.materials == (first, second)
    assert tuple(effect.target for effect in execution.effects) == (P2, P3)
    assert tuple(result.status for result in execution.outcome.results) == (
        BasicUseStatus.DAMAGED,
        BasicUseStatus.DAMAGED,
    )
    assert state.players[P2].health == state.players[P3].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (first, second)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert state.invariant_violations() == []


def test_declining_actual_evade_retains_hand_and_suffers_damage() -> None:
    runtime, rules, _recorder, ids = _runtime(
        {1: (SLASH,), 2: (EVADE,)},
        policies={P2: ScriptedPolicy(_decline)},
    )
    state = runtime.state
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, ids[1][0], P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.response is None and outcome.damage is not None
    assert outcome.damage.dealt == 1
    assert state.hand(P2) == (ids[2][0],)
    assert state.players[P2].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (ids[1][0],)


def test_target_without_evade_gets_no_decision_and_base_distance_uses_living_circle() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: (), 3: (), 4: ()}, seats=(1, 2, 3, 4))
    state = runtime.state
    enter_play(runtime, 1, 1)
    assert seat_distance(state, P1, P2) == 1
    assert seat_distance(state, P1, P3) == 2
    assert seat_distance(state, P1, P4) == 1
    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match="base attack range one"):
        drive(runtime, rules.use_slash(P1, ids[1][0], P3))
    assert state.snapshot() == before and len(recorder.records) == initial_records

    state.players[P2].alive = False
    assert seat_distance(state, P1, P3) == 1
    outcome = drive(runtime, rules.use_slash(P1, ids[1][0], P3))
    assert outcome.status is BasicUseStatus.DAMAGED and outcome.damage is not None
    assert outcome.damage.target_alive
    assert state.players[P3].health == 3
    assert not any(event.timing.startswith("decision") for event in _events(recorder))
    assert state.invariant_violations() == []


def test_all_slash_faces_share_turn_limit_which_expires_on_next_turn() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH, FIRE_SLASH, THUNDER_SLASH), 2: ()})
    state = runtime.state
    enter_play(runtime, 1, 1)
    first, second, third = ids[1]

    first_outcome = drive(runtime, rules.use_slash(P1, first, P2))
    assert first_outcome.damage is not None and state.players[P2].health == 3

    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match="already used a Slash in this play phase"):
        drive(runtime, rules.use_slash(P1, second, P2))
    assert state.snapshot() == before and len(recorder.records) == initial_records

    enter_play(runtime, 1, 2)
    second_outcome = drive(runtime, rules.use_slash(P1, second, P2))
    assert second_outcome.status is BasicUseStatus.DAMAGED and second_outcome.damage is not None
    assert second_outcome.damage.nature is DamageNature.FIRE
    assert second_outcome.damage.health_after == 2
    with pytest.raises(BasicRuleViolation, match="already used a Slash in this play phase"):
        drive(runtime, rules.use_slash(P1, third, P2))
    assert state.hand(P1) == (third,)


def test_basic_uses_open_card_use_and_effect_identities_for_wine_slash_peach() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (WINE, SLASH, PEACH), 2: ()})
    state = runtime.state
    state.players[P1].health = 3
    enter_play(runtime, 1, 1)
    wine, slash, peach = ids[1]
    ledger = rules.context.card_uses

    armed = drive(runtime, rules.use_wine(P1, wine))
    assert armed.status is BasicUseStatus.WINE_ARMED
    assert (armed.use.id, armed.effects[0].id) == (CardUseId(1), CardEffectId(1))
    assert (armed.use.user, armed.use.targets) == (P1, (P1,))
    assert armed.use.logical == armed.committed.logical
    assert (
        armed.effects[0].use,
        armed.effects[0].target,
        armed.effects[0].order,
    ) == (armed.use.id, P1, 0)
    assert not ledger.is_pending(armed.effects[0])
    assert ledger.use(armed.use.id) == armed.use
    assert ledger.effect(armed.effects[0].id) == armed.effects[0]

    hit = drive(runtime, rules.use_slash(P1, slash, P2))
    assert hit.status is BasicUseStatus.DAMAGED and hit.damage is not None
    assert (hit.use.id, hit.effects[0].id) == (CardUseId(2), CardEffectId(2))
    assert (hit.use.user, hit.use.targets) == (P1, (P2,))
    assert hit.use.logical == hit.committed.logical
    assert (
        hit.effects[0].use,
        hit.effects[0].target,
        hit.effects[0].order,
    ) == (hit.use.id, P2, 0)
    assert not ledger.is_pending(hit.effects[0])
    assert state.players[P2].health == 2

    healed = drive(runtime, rules.use_peach(P1, peach))
    assert healed.status is BasicUseStatus.RECOVERED and healed.recovery is not None
    assert (healed.use.id, healed.effects[0].id) == (CardUseId(3), CardEffectId(3))
    assert (healed.use.user, healed.use.targets) == (P1, (P1,))
    assert healed.use.logical == healed.committed.logical
    assert (
        healed.effects[0].use,
        healed.effects[0].target,
        healed.effects[0].order,
    ) == (healed.use.id, P1, 0)
    assert not ledger.is_pending(healed.effects[0])
    assert ledger.use(healed.use.id) == healed.use
    assert ledger.effect(healed.effects[0].id) == healed.effects[0]
    assert state.players[P1].health == 4
    assert state.invariant_violations() == []


def test_evaded_slash_closes_its_effect_identity_and_returns_play_response() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (SLASH,), 2: (EVADE,)})
    state = runtime.state
    enter_play(runtime, 1, 1)
    slash = ids[1][0]
    evade = ids[2][0]
    ledger = rules.context.card_uses

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.EVADED
    assert (outcome.use.id, outcome.effects[0].id) == (CardUseId(1), CardEffectId(1))
    assert outcome.use.logical == outcome.committed.logical
    assert outcome.use.targets == (P2,)
    assert outcome.response is not None
    assert outcome.response.logical.operation is CardOperation.PLAY
    assert outcome.response.logical.materials == (evade,)
    assert not ledger.is_pending(outcome.effects[0])
    assert ledger.use(outcome.use.id) == outcome.use
    assert ledger.effect(outcome.effects[0].id) == outcome.effects[0]
    assert state.players[P2].health == 4
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (evade, slash)


def test_wine_commit_records_use_and_pending_bonus_before_any_trigger_window() -> None:
    probe = MarkProbe()
    runtime, rules, _recorder, ids = _runtime({1: (WINE, PEACH), 2: ()}, triggers=probe)
    enter_play(runtime, 1, 1)
    wine, _peach = ids[1]

    assert drive(runtime, rules.use_wine(P1, wine)).status is BasicUseStatus.WINE_ARMED
    timings = [timing for timing, _marks in probe.windows]
    assert timings[:2] == ["cards_moved", CARD_COMMITTED_EVENT]
    for _timing, marks in probe.windows[:2]:
        assert _mark_value(marks, P1, "wine_used") == 1
        assert _mark_value(marks, P1, "wine_pending") == 2


def test_slash_commit_charges_limit_and_consumes_wine_before_any_trigger_window() -> None:
    probe = MarkProbe()
    runtime, rules, _recorder, ids = _runtime({1: (WINE, SLASH), 2: ()}, triggers=probe)
    enter_play(runtime, 1, 1)
    wine, slash = ids[1]

    assert drive(runtime, rules.use_wine(P1, wine)).status is BasicUseStatus.WINE_ARMED
    assert _mark_value(probe.windows[0][1], P1, "wine_pending") == 2
    probe.windows.clear()

    assert drive(runtime, rules.use_slash(P1, slash, P2)).status is BasicUseStatus.DAMAGED
    assert probe.windows, "the Slash settlement must open trigger windows"
    assert probe.windows[0][0] == "cards_moved"
    for timing, marks in probe.windows:
        assert _mark_value(marks, P1, "slash_used") == 1, timing
        assert _mark_value(marks, P1, "wine_pending") == 0, timing


def test_wine_once_per_turn_adds_one_base_damage_to_next_slash() -> None:
    runtime, rules, recorder, ids = _runtime({1: (WINE, SLASH, WINE), 2: ()})
    state = runtime.state
    enter_play(runtime, 1, 1)
    wine, slash, second_wine = ids[1]

    armed = drive(runtime, rules.use_wine(P1, wine))
    assert armed.status is BasicUseStatus.WINE_ARMED
    assert (
        armed.committed.logical.name == WINE
        and armed.committed.logical.operation is CardOperation.USE
    )
    assert armed.targets == (P1,) and armed.wine_bonus == 1
    assert state.hand(P1) == (slash, second_wine)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (wine,)

    hit = drive(runtime, rules.use_slash(P1, slash, P2))
    assert hit.status is BasicUseStatus.DAMAGED and hit.damage is not None
    assert hit.wine_bonus == 1
    assert (
        hit.damage.requested,
        hit.damage.dealt,
        hit.damage.hp_before,
        hit.damage.health_after,
    ) == (
        2,
        2,
        4,
        2,
    )
    assert hit.damage.nature is DamageNature.NORMAL and hit.damage.dying is None
    assert state.hand(P1) == (second_wine,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (wine, slash)

    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match="already used Wine method 1 this turn"):
        drive(runtime, rules.use_wine(P1, second_wine))
    assert state.snapshot() == before and len(recorder.records) == initial_records
    assert state.invariant_violations() == []


def test_wine_bonus_is_consumed_by_an_evaded_slash() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (WINE, SLASH, SLASH), 2: (EVADE,)})
    state = runtime.state
    enter_play(runtime, 1, 1)
    wine, first_slash, second_slash = ids[1]

    assert drive(runtime, rules.use_wine(P1, wine)).status is BasicUseStatus.WINE_ARMED
    evaded = drive(runtime, rules.use_slash(P1, first_slash, P2))
    assert evaded.status is BasicUseStatus.EVADED
    assert evaded.damage is None and evaded.wine_bonus == 1
    assert (state.players[P1].health, state.players[P2].health) == (4, 4)

    # Next turn the Slash limit resets, but the consumed Wine cannot add again.
    enter_play(runtime, 1, 2)
    hit = drive(runtime, rules.use_slash(P1, second_slash, P2))
    assert hit.status is BasicUseStatus.DAMAGED and hit.damage is not None
    assert (hit.wine_bonus, hit.damage.requested, hit.damage.dealt) == (0, 1, 1)
    assert state.players[P2].health == 3


def test_unused_wine_bonus_expires_on_next_turn() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (WINE, SLASH), 2: ()})
    enter_play(runtime, 1, 1)
    wine, slash = ids[1]
    assert drive(runtime, rules.use_wine(P1, wine)).status is BasicUseStatus.WINE_ARMED
    enter_play(runtime, 1, 2)
    outcome = drive(runtime, rules.use_slash(P1, slash, P2))
    assert outcome.status is BasicUseStatus.DAMAGED and outcome.damage is not None
    assert (outcome.wine_bonus, outcome.damage.requested, outcome.damage.dealt) == (0, 1, 1)
    assert runtime.state.players[P2].health == 3


def test_peach_recovers_one_for_wounded_user_only_and_full_health_rejects_without_change() -> None:
    runtime, rules, recorder, ids = _runtime({1: (PEACH, PEACH), 2: ()})
    state = runtime.state
    state.players[P1].health = 2
    enter_play(runtime, 1, 1)
    first, second = ids[1]

    healed = drive(runtime, rules.use_peach(P1, first))
    assert healed.status is BasicUseStatus.RECOVERED
    assert healed.committed.logical.name == PEACH
    assert healed.recovery is not None
    assert (
        healed.recovery.requested,
        healed.recovery.health_before,
        healed.recovery.health_after,
        healed.recovery.recovered,
    ) == (
        1,
        2,
        3,
        1,
    )
    assert healed.targets == (P1,) and healed.damage is None
    assert state.hand(P1) == (second,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (first,)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    assert any(event.timing == "healed" for event in _events(recorder))

    state.players[P1].health = state.players[P1].max_health
    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match="wounded user"):
        drive(runtime, rules.use_peach(P1, second))
    assert state.snapshot() == before and len(recorder.records) == initial_records


@pytest.mark.parametrize(
    ("method", "message"),
    [
        ("wrong-phase", "own entered play phase"),
        ("wrong-player", "own entered play phase"),
        ("wrong-hand", "not in the user's hand"),
        ("wrong-face", "does not accept the physical card face"),
        ("dead-target", "positive health"),
        ("self-target", "another living player"),
    ],
)
def test_illegal_basic_uses_are_rejected_before_movement_and_leave_no_records(
    method: str, message: str
) -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH, WINE, PEACH), 2: (SLASH,)})
    state = runtime.state
    enter_play(runtime, 1, 1)
    slash, _wine, peach = ids[1]
    if method == "wrong-phase":
        enter_play(runtime, 1, 1)
        state.current_phase = "discard"
        program = rules.use_slash(P1, slash, P2)
    elif method == "wrong-player":
        program = rules.use_wine(P2, ids[2][0])
    elif method == "wrong-hand":
        program = rules.use_slash(P1, ids[2][0], P2)
    elif method == "wrong-face":
        program = rules.use_slash(P1, peach, P2)
    elif method == "dead-target":
        state.players[P2].alive = False
        program = rules.use_slash(P1, slash, P2)
    else:
        program = rules.use_slash(P1, slash, P1)
    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match=message):
        drive(runtime, program)
    assert state.snapshot() == before and len(recorder.records) == initial_records


def test_unsupported_table_features_fail_closed_before_any_use() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH, SLASH), 2: (EVADE,)})
    state = runtime.state
    enter_play(runtime, 1, 1)
    slash, spare = ids[1]
    state.move_cards((spare,), ZoneRef(ZoneKind.EQUIPMENT, P1))
    before = state.snapshot()
    initial_records = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match="does not implement equipment"):
        drive(runtime, rules.use_slash(P1, slash, P2))
    assert state.snapshot() == before and len(recorder.records) == initial_records

    state.move_cards((spare,), ZoneRef(ZoneKind.HAND, P1))
    state.players[P1].skills.append(SkillGrant(1, SkillId("standard.wusheng")))
    before_skill = state.snapshot()
    initial_skill_records = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match="does not execute granted skills"):
        drive(runtime, rules.use_slash(P1, slash, P2))
    assert state.snapshot() == before_skill and len(recorder.records) == initial_skill_records

    state.players[P1].skills.clear()
    state.move_cards((slash,), ZoneRef(ZoneKind.PROCESSING))
    before_pending = state.snapshot()
    initial_pending_records = len(recorder.records)
    with pytest.raises(BasicRuleViolation, match="processing is not empty"):
        drive(runtime, rules.use_slash(P1, spare, P2))
    assert state.snapshot() == before_pending and len(recorder.records) == initial_pending_records

    assert isinstance(BasicRuleViolation("x"), RuleViolation)


def test_lethal_slash_self_wine_rescue_restores_health_and_consumes_real_card() -> None:
    runtime, rules, recorder, ids = _runtime({1: (SLASH,), 2: (WINE,)})
    state = runtime.state
    state.players[P2].health = 1
    enter_play(runtime, 1, 1)
    slash = ids[1][0]
    wine = ids[2][0]

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED and outcome.damage is not None
    damage = outcome.damage
    assert (damage.requested, damage.dealt, damage.health_after, damage.target_alive) == (
        1,
        1,
        1,
        True,
    )
    dying = damage.dying
    assert dying is not None and dying.rescued and not dying.died
    assert (dying.target, dying.source, dying.entered_at_health) == (P2, P1, 0)
    assert [(rescue.rescuer, rescue.card) for rescue in dying.rescues] == [(P2, wine)]
    rescue = dying.rescues[0].recovery
    assert (rescue.health_before, rescue.health_after, rescue.recovered) == (0, 1, 1)
    assert state.players[P2].alive and state.players[P2].health == 1
    assert state.hand(P2) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (wine, slash)
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    commits = [event for event in _events(recorder) if event.timing == "card_committed"]
    assert [
        (event.actor, event.payload["name"], event.payload["operation"]) for event in commits
    ] == [
        (P1, SLASH, "use"),
        (P2, WINE, "use"),
    ]
    assert all(event.source_skill is None for event in commits)
    assert state.invariant_violations() == []


def test_other_rescuer_single_peach_rescues_damage_floored_at_zero_and_keeps_extra() -> None:
    runtime, rules, recorder, ids = _runtime({1: (WINE, SLASH, PEACH, PEACH), 2: ()})
    state = runtime.state
    state.players[P2].health = 1
    enter_play(runtime, 1, 1)
    wine, slash, first_peach, second_peach = ids[1]

    assert drive(runtime, rules.use_wine(P1, wine)).status is BasicUseStatus.WINE_ARMED
    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED and outcome.damage is not None
    damage = outcome.damage
    assert (damage.requested, damage.dealt, damage.hp_after_application, damage.hp_reduced) == (
        2,
        2,
        0,
        1,
    )
    assert (damage.hp_after_resolution, damage.health_after, damage.target_alive) == (1, 1, True)
    dying = damage.dying
    assert dying is not None and dying.rescued and not dying.died
    assert (dying.entered_at_health, dying.health_after) == (0, 1)
    assert [(item.rescuer, item.card) for item in dying.rescues] == [(P1, first_peach)]
    assert [
        (item.recovery.health_before, item.recovery.health_after, item.recovery.recovered)
        for item in dying.rescues
    ] == [(0, 1, 1)]
    assert state.players[P2].alive and state.players[P2].health == 1
    assert state.hand(P1) == (second_peach,)
    assert state.hand(P2) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (
        wine,
        first_peach,
        slash,
    )
    assert state.cards_in(ZoneRef(ZoneKind.PROCESSING)) == ()
    rescue_events = [
        event
        for event in _events(recorder)
        if event.timing == CARD_COMMITTED_EVENT and event.payload["name"] == PEACH
    ]
    assert len(rescue_events) == 1
    assert all(event.actor == P1 and event.source_skill is None for event in rescue_events)
    assert state.invariant_violations() == []


def test_source_can_use_peach_to_save_its_target_before_damage_flow_finishes() -> None:
    runtime, rules, _recorder, ids = _runtime({1: (SLASH, PEACH), 2: ()})
    state = runtime.state
    state.players[P2].health = 1
    enter_play(runtime, 1, 1)
    slash, peach = ids[1]

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED and outcome.damage is not None
    dying = outcome.damage.dying
    assert dying is not None and dying.rescued
    assert dying.rescues == (dying.rescues[0],)
    assert (dying.rescues[0].rescuer, dying.rescues[0].card) == (P1, peach)
    assert dying.source == P1 and state.players[P2].alive
    assert state.players[P2].health == 1 and state.hand(P1) == ()
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (peach, slash)


def test_declined_rescues_death_discards_target_cards_but_retains_attacker_peach() -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (SLASH, PEACH), 2: (PEACH, WINE)},
        policies={P1: ScriptedPolicy(_decline), P2: ScriptedPolicy(_decline)},
    )
    state = runtime.state
    state.players[P2].health = 1
    enter_play(runtime, 1, 1)
    slash, attacker_peach = ids[1]
    target_peach, target_wine = ids[2]

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED and outcome.damage is not None
    damage = outcome.damage
    assert (damage.hp_after_application, damage.hp_after_resolution) == (0, 0)
    assert not damage.target_alive
    dying = damage.dying
    assert dying is not None and dying.died and not dying.rescued
    assert (dying.target, dying.entered_at_health, dying.health_after) == (P2, 0, 0)
    assert dying.rescues == ()
    assert not state.players[P2].alive and state.hand(P2) == ()
    assert state.hand(P1) == (attacker_peach,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (target_peach, target_wine, slash)
    events = _events(recorder)
    assert any(event.timing == "death" and event.targets == (P2,) for event in events)
    commits = [
        event for event in events if event.timing == CARD_COMMITTED_EVENT and event.actor == P2
    ]
    assert commits == []
    assert state.invariant_violations() == []
