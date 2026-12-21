"""Production rule-layer tests for 雌雄双股剑 and general gender metadata."""

from __future__ import annotations

from typing import Any

import pytest

from generals import GuanYu, ZhangFei
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.state import GameState, ZoneKind, ZoneRef
from sgs.rules.domain import DamageNature
from sgs.rules.fixture.package import fixture_bundle
from sgs.rules.sdk import ContentError, General
from sgs.rules.standard_military.basic import (
    PEACH,
    SLASH,
    BasicCardRules,
    BasicUseStatus,
    CixiongChoice,
    CixiongSwordsEffect,
)
from sgs.rules.standard_military.equipment import (
    CIXIONG,
    EquipmentCardRules,
    EquipUseStatus,
)
from sgs.rules.standard_military.geometry import (
    EquipmentGeometryError,
    candidate_attack_range,
    equipped_production_weapon,
    equipped_weapon,
)
from sgs.rules.standard_military.tricks import (
    BORROW_SWORD,
    TrickCardRules,
    TrickUseStatus,
)
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
CIXIONG_REASON = "standard_military.weapon/cixiong_swords"
CIXIONG_CHOICE_REASON = "standard_military.weapon/cixiong_swords_choice"
CIXIONG_DISCARD_REASON = "standard_military.weapon/cixiong_swords_discard"
BORROW_SLASH_REASON = "standard_military.tricks/borrow_sword_slash"


def _runtime(
    hands: dict[int, tuple[str, ...]],
    *,
    policies: dict[PlayerId, ScriptedPolicy] | None = None,
    seats: tuple[int, ...] = (1, 2),
) -> tuple[Any, BasicCardRules, Any, dict[int, list[CardId]]]:
    return _basic_runtime(hands, policies=policies, seats=seats)


def _equip(state: GameState, player: PlayerId, name: str = CIXIONG) -> CardId:
    card = next(
        item for item in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[item].name == name
    )
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def _decisions(recorder: Any) -> list[DecisionRecord]:
    return [record for record in recorder.records if isinstance(record, DecisionRecord)]


def _option(view: ChoiceView, label: str) -> Selection:
    assert view.kind == "options"
    for option in view.options:
        if option.label == label:
            return pick(option.handle)
    raise AssertionError(f"option {label!r} missing from {[item.label for item in view.options]}")


def _unexpected(*_args: Any) -> Selection:
    raise AssertionError("policy was not expected to be asked")


def test_general_gender_metadata_compiles_and_fixture_generals_have_expected_gender() -> None:
    genders = {definition.name: definition.gender for definition in fixture_bundle().generals}
    assert all(gender in {"male", "female"} for gender in genders.values())
    male_names = (
        "关羽",
        "张飞",
        "孙权",
        "夏侯惇",
        "黄盖",
        "周瑜",
        "华佗",
        "吕布",
        "赵云",
        "许褚",
        "郭嘉",
        "诸葛亮",
    )
    assert all(genders[name] == "male" for name in male_names)
    assert genders["甄姬"] == genders["貂蝉"] == genders["孙尚香"] == genders["大乔"] == "female"
    assert GuanYu.gender == ZhangFei.gender == "male"

    class FemaleGeneral(General):
        id = "test.female-general"
        name = "测试女将"
        faction = "吴"
        max_health = 3
        gender = "female"

    class InvalidGenderGeneral(General):
        id = "test.invalid-gender"
        name = "测试无效性别"
        faction = "群"
        max_health = 4
        gender = "other"

    compiled = FemaleGeneral.compile()
    assert compiled.definition.gender == "female"
    assert (compiled.definition.name, compiled.definition.max_health) == ("测试女将", 3)
    with pytest.raises(ContentError, match="gender must be"):
        InvalidGenderGeneral.compile()


def test_production_geometry_and_equipment_accept_cixiong_swords_profile() -> None:
    runtime, _rules, _recorder, ids = _runtime({1: (CIXIONG, PEACH)})
    state = runtime.state
    weapon, peach = ids[1]
    enter_play(runtime, 1, 1)
    equip_rules = EquipmentCardRules(runtime)

    outcome = drive(runtime, equip_rules.use_equip(P1, weapon))

    assert outcome.status is EquipUseStatus.EQUIPPED
    assert outcome.equipped == weapon
    assert state.hand(P1) == (peach,)
    assert state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P1)) == (weapon,)
    profile = equipped_production_weapon(state, P1)
    assert profile is not None
    assert profile.name == CIXIONG and profile.attack_range == 2
    assert profile.sex_difference_choice
    assert not profile.ignores_slash_limit
    assert not profile.ignores_target_armor
    assert not profile.changes_normal_slash_to_fire
    assert not profile.forces_damage_after_evade
    assert not profile.follow_up_slash_on_evade
    assert candidate_attack_range(state, P1).attack_range == 2
    with pytest.raises(EquipmentGeometryError, match="outside the implemented candidate subset"):
        equipped_weapon(state, P1)


def test_cixiong_swords_target_discards_hand_card_before_slash_resolution() -> None:
    def p1_policy(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert observation.observer == P1
        assert request.context.reason == CIXIONG_REASON
        assert [option.label for option in view.options] == ["发动雌雄双股剑", "不发动"]
        return _option(view, "发动雌雄双股剑")

    def p2_policy(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert observation.observer == P2
        reason = request.context.reason
        if reason == CIXIONG_CHOICE_REASON:
            assert view.kind == "options"
            assert [option.label for option in view.options] == [
                "弃置一张手牌",
                "令其摸一张牌",
            ]
            return _option(view, "弃置一张手牌")
        assert reason == CIXIONG_DISCARD_REASON
        assert view.kind == "options"
        for option in view.options:
            if "桃" in option.label:
                return pick(option.handle)
        raise AssertionError("Peach was not offered for discard")

    runtime, _rules, recorder, ids = _runtime(
        {1: (SLASH,), 2: (PEACH, "无中生有")},
        policies={P1: ScriptedPolicy(p1_policy), P2: ScriptedPolicy(p2_policy)},
    )
    state = runtime.state
    slash, peach, insight = ids[1][0], ids[2][0], ids[2][1]
    state.players[P1].gender = "male"
    state.players[P2].gender = "female"
    _equip(state, P1)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, _rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.damage is not None and outcome.damage.dealt == 1
    assert outcome.cixiong_swords == CixiongSwordsEffect(
        P2, CixiongChoice.DISCARD_HAND_CARD, discarded=peach
    )
    assert state.players[P2].health == 3
    assert state.hand(P2) == (insight,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (peach, slash)
    assert [(record.player, record.context) for record in _decisions(recorder)] == [
        (P1, CIXIONG_REASON),
        (P2, CIXIONG_CHOICE_REASON),
        (P2, CIXIONG_DISCARD_REASON),
    ]
    assert state.invariant_violations() == []


def test_cixiong_swords_handless_target_can_only_let_owner_draw() -> None:
    def p1_policy(
        _observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert request.context.reason == CIXIONG_REASON
        return _option(view, "发动雌雄双股剑")

    def p2_policy(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert observation.observer == P2
        assert request.context.reason == CIXIONG_CHOICE_REASON
        assert [option.label for option in view.options] == ["令其摸一张牌"]
        return _option(view, "令其摸一张牌")

    runtime, rules, recorder, ids = _runtime(
        {1: (SLASH,)},
        policies={P1: ScriptedPolicy(p1_policy), P2: ScriptedPolicy(p2_policy)},
    )
    state = runtime.state
    slash = ids[1][0]
    state.players[P1].gender = "male"
    state.players[P2].gender = "female"
    _equip(state, P1)
    expected_draw = state.cards_in(ZoneRef(ZoneKind.DECK))[0]
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.cixiong_swords == CixiongSwordsEffect(
        P2, CixiongChoice.OWNER_DRAWS, drawn=(expected_draw,)
    )
    assert state.hand(P1) == (expected_draw,)
    assert state.hand(P2) == () and state.players[P2].health == 3
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (slash,)
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    draws = [event for event in events if event.timing == "cards_drawn"]
    assert draws and draws[-1].payload == {"player": int(P1), "count": 1}
    assert state.invariant_violations() == []


def test_cixiong_swords_owner_can_decline_and_target_is_not_asked() -> None:
    def p1_policy(
        _observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert request.context.reason == CIXIONG_REASON
        return _option(view, "不发动")

    runtime, rules, recorder, ids = _runtime(
        {1: (SLASH,), 2: (PEACH,)},
        policies={P1: ScriptedPolicy(p1_policy), P2: ScriptedPolicy(_unexpected)},
    )
    state = runtime.state
    slash, peach = ids[1][0], ids[2][0]
    state.players[P1].gender = "male"
    state.players[P2].gender = "female"
    _equip(state, P1)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.cixiong_swords is None
    assert state.hand(P2) == (peach,)
    assert [(record.player, record.context) for record in _decisions(recorder)] == [
        (P1, CIXIONG_REASON)
    ]


@pytest.mark.parametrize(
    ("owner_gender", "target_gender"),
    [("male", "male"), ("female", "female"), ("male", None), (None, "female"), ("other", "female")],
)
def test_cixiong_swords_does_not_trigger_without_opposite_known_genders(
    owner_gender: str | None, target_gender: str | None
) -> None:
    runtime, rules, recorder, ids = _runtime(
        {1: (SLASH,), 2: (PEACH,)},
        policies={P1: ScriptedPolicy(_unexpected), P2: ScriptedPolicy(_unexpected)},
    )
    state = runtime.state
    slash, peach = ids[1][0], ids[2][0]
    state.players[P1].gender = owner_gender
    state.players[P2].gender = target_gender
    _equip(state, P1)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))

    assert outcome.status is BasicUseStatus.DAMAGED
    assert outcome.cixiong_swords is None
    assert state.hand(P2) == (peach,)
    assert _decisions(recorder) == []


def test_borrow_sword_forced_slash_can_trigger_cixiong_swords() -> None:
    def p2_policy(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert observation.observer == P2
        reason = request.context.reason
        if reason == BORROW_SLASH_REASON:
            assert view.kind == "optional"
            inner = view.children[0]
            return Selection("some", items=(pick(inner.options[0].handle),))
        assert reason == CIXIONG_REASON
        return _option(view, "发动雌雄双股剑")

    def p3_policy(
        observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        assert observation.observer == P3
        assert request.context.reason == CIXIONG_CHOICE_REASON
        assert [option.label for option in view.options] == ["令其摸一张牌"]
        return _option(view, "令其摸一张牌")

    runtime, _basic, _recorder, ids = _runtime(
        {1: (BORROW_SWORD,), 2: (SLASH,), 3: ()},
        policies={P2: ScriptedPolicy(p2_policy), P3: ScriptedPolicy(p3_policy)},
        seats=(1, 2, 3),
    )
    state = runtime.state
    borrow, slash = ids[1][0], ids[2][0]
    state.players[P2].gender = "male"
    state.players[P3].gender = "female"
    _equip(state, P2)
    expected_draw = state.cards_in(ZoneRef(ZoneKind.DECK))[0]
    rules = TrickCardRules(runtime)
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_borrow_sword(P1, borrow, P2, P3))

    assert outcome.status is TrickUseStatus.RESOLVED
    forced = outcome.slash
    assert forced is not None
    assert forced.cixiong_swords == CixiongSwordsEffect(
        P3, CixiongChoice.OWNER_DRAWS, drawn=(expected_draw,)
    )
    assert forced.damage is not None and forced.damage.dealt == 1
    assert forced.damage.nature is DamageNature.NORMAL
    assert state.players[P3].health == 3
    assert state.hand(P2) == (expected_draw,)
    assert state.cards_in(ZoneRef(ZoneKind.DISCARD)) == (slash, borrow)
    assert state.hand(P1) == () and state.hand(P3) == ()
    assert state.invariant_violations() == []
