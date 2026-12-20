"""Independent full-duty evidence for three production target weapon cards.

The source table is derived from bahamut-2018.3-16 sn=123 (the selected
界限突破/1V1/3V3/國-標 labeled weapon entries), sn=121 (the three Slash faces
share the logical name Slash), and sn=112 topic 2 (unexecutable stepwise
options are skipped). All observations are taken from real production
EquipmentCardRules and BasicCardRules executions on the target deck.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.standard_military.actions import generate_play_actions
from sgs.rules.standard_military.basic import (
    FIRE_SLASH,
    PEACH,
    SLASH,
    THUNDER_SLASH,
    WINE,
    BasicCardRules,
    BasicRuleViolation,
    BasicUseStatus,
)
from sgs.rules.standard_military.equipment import (
    CIXIONG,
    FANGTIAN,
    GUDINGDAO,
    ZHUGE_CROSSBOW,
    EquipmentCardRules,
    EquipUseStatus,
)
from sgs.rules.standard_military.usage import UseCardRequest
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

P1, P2, P3, P4, P5 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4), PlayerId(5)
DISCARD = ZoneRef(ZoneKind.DISCARD)
PROCESSING = ZoneRef(ZoneKind.PROCESSING)
CIXIONG_REASON = "standard_military.weapon/cixiong_swords"
CIXIONG_CHOICE_REASON = "standard_military.weapon/cixiong_swords_choice"
CIXIONG_DISCARD_REASON = "standard_military.weapon/cixiong_swords_discard"
INSIGHT = "无中生有"


@dataclass(frozen=True, slots=True)
class CrossbowObservation:
    attack_range: int
    owner_limit_unlimited: bool
    other_limit: int | None
    wine_armed: str
    wine_second_blocked: bool
    slash_statuses: tuple[str, ...]
    faces_used: tuple[str, ...]
    after_replacement_blocked: bool
    unarmed_first_succeeded: bool
    unarmed_second_blocked: bool
    no_pending_or_duplicate_material: bool
    invariants_clean: bool


def _crossbow_violations(observation: CrossbowObservation) -> set[str]:
    violations: set[str] = set()
    if observation.attack_range != 1:
        violations.add("Z1_RANGE")
    if not observation.owner_limit_unlimited:
        violations.add("Z2_OWNER_UNLIMITED")
    if observation.other_limit != 1:
        violations.add("Z3_OTHER_OWNER_SCOPE")
    if observation.wine_armed != BasicUseStatus.WINE_ARMED.value:
        violations.add("Z4_WINE_FIRST")
    if not observation.wine_second_blocked:
        violations.add("Z5_WINE_LIMIT_STILL_ONE")
    expected_statuses = (BasicUseStatus.DAMAGED.value,) * 3
    if observation.slash_statuses != expected_statuses:
        violations.add("Z6_THREE_SLASHES")
    if observation.faces_used != (SLASH, FIRE_SLASH, THUNDER_SLASH):
        violations.add("Z7_ALL_SLASH_FACES")
    if not observation.after_replacement_blocked:
        violations.add("Z8_REPLACEMENT_RESTORES_LIMIT")
    if not observation.unarmed_first_succeeded or not observation.unarmed_second_blocked:
        violations.add("Z9_BASE_LIMIT_CONTROL")
    if not observation.no_pending_or_duplicate_material:
        violations.add("Z10_MATERIAL_CONSERVATION")
    if not observation.invariants_clean:
        violations.add("Z11_INVARIANTS")
    return violations


@dataclass(frozen=True, slots=True)
class CixiongObservation:
    scenario: str
    decision_contexts: tuple[tuple[int, str], ...]
    target_choice_labels: tuple[str, ...]
    outcome_status: str
    choice: str | None
    owner_hand_count: int
    target_hand_count: int
    target_health: int
    owner_draw_events: int
    extra_discard_cards: int
    all_decisions_accepted: bool
    invariants_clean: bool


EXPECTED_CIXIONG: dict[str, dict[str, Any]] = {
    "discard": {
        "decision_contexts": (
            (1, CIXIONG_REASON),
            (2, CIXIONG_CHOICE_REASON),
            (2, CIXIONG_DISCARD_REASON),
        ),
        "target_choice_labels": ("弃置一张手牌", "令其摸一张牌"),
        "outcome_status": BasicUseStatus.DAMAGED.value,
        "choice": "discard_hand_card",
        "owner_hand_count": 0,
        "target_hand_count": 1,
        "target_health": 3,
        "owner_draw_events": 0,
        "extra_discard_cards": 1,
    },
    "owner_draws": {
        "decision_contexts": ((1, CIXIONG_REASON), (2, CIXIONG_CHOICE_REASON)),
        "target_choice_labels": ("弃置一张手牌", "令其摸一张牌"),
        "outcome_status": BasicUseStatus.DAMAGED.value,
        "choice": "owner_draws",
        "owner_hand_count": 1,
        "target_hand_count": 2,
        "target_health": 3,
        "owner_draw_events": 1,
        "extra_discard_cards": 0,
    },
    "handless_target": {
        "decision_contexts": ((1, CIXIONG_REASON), (2, CIXIONG_CHOICE_REASON)),
        "target_choice_labels": ("令其摸一张牌",),
        "outcome_status": BasicUseStatus.DAMAGED.value,
        "choice": "owner_draws",
        "owner_hand_count": 1,
        "target_hand_count": 0,
        "target_health": 3,
        "owner_draw_events": 1,
        "extra_discard_cards": 0,
    },
    "declined": {
        "decision_contexts": ((1, CIXIONG_REASON),),
        "target_choice_labels": (),
        "outcome_status": BasicUseStatus.DAMAGED.value,
        "choice": None,
        "owner_hand_count": 0,
        "target_hand_count": 2,
        "target_health": 3,
        "owner_draw_events": 0,
        "extra_discard_cards": 0,
    },
    "same_sex": {
        "decision_contexts": (),
        "target_choice_labels": (),
        "outcome_status": BasicUseStatus.DAMAGED.value,
        "choice": None,
        "owner_hand_count": 0,
        "target_hand_count": 2,
        "target_health": 3,
        "owner_draw_events": 0,
        "extra_discard_cards": 0,
    },
    "unknown_gender": {
        "decision_contexts": (),
        "target_choice_labels": (),
        "outcome_status": BasicUseStatus.DAMAGED.value,
        "choice": None,
        "owner_hand_count": 0,
        "target_hand_count": 2,
        "target_health": 3,
        "owner_draw_events": 0,
        "extra_discard_cards": 0,
    },
    "not_weapon_owner": {
        "decision_contexts": (),
        "target_choice_labels": (),
        "outcome_status": BasicUseStatus.DAMAGED.value,
        "choice": None,
        "owner_hand_count": 0,
        "target_hand_count": 2,
        "target_health": 3,
        "owner_draw_events": 0,
        "extra_discard_cards": 0,
    },
}


def _cixiong_violations(observation: CixiongObservation) -> set[str]:
    violations: set[str] = set()
    expected = EXPECTED_CIXIONG.get(observation.scenario)
    if expected is None:
        return {"C0_SCENARIO"}
    for field, code in (
        ("decision_contexts", "C1_DECISIONS"),
        ("target_choice_labels", "C2_OPTIONS"),
        ("outcome_status", "C3_OUTCOME"),
        ("choice", "C4_CHOSEN_BRANCH"),
        ("owner_hand_count", "C5_OWNER_HAND"),
        ("target_hand_count", "C6_TARGET_HAND"),
        ("target_health", "C7_HEALTH"),
        ("owner_draw_events", "C8_DRAW"),
        ("extra_discard_cards", "C9_DISCARD"),
    ):
        if getattr(observation, field) != expected[field]:
            violations.add(code)
    if not observation.all_decisions_accepted:
        violations.add("C10_DECISION_REJECTED")
    if not observation.invariants_clean:
        violations.add("C11_INVARIANTS")
    return violations


@dataclass(frozen=True, slots=True)
class FangtianObservation:
    attack_range: int
    last_hand_target_tuples: tuple[tuple[int, ...], ...]
    extra_hand_target_tuples: tuple[tuple[int, ...], ...]
    five_player_max_targets: int
    five_player_target_tuple_count: int
    no_weapon_target_tuples: tuple[tuple[int, ...], ...]
    shared_use_identity: bool
    effect_targets: tuple[int, ...]
    result_statuses: tuple[str, ...]
    target_healths: tuple[int, ...]
    slash_count_mark: int
    second_slash_after_multi_blocked: bool
    wrong_order_rejected_before_commit: bool
    material_conserved: bool
    invariants_clean: bool


def _fangtian_violations(observation: FangtianObservation) -> set[str]:
    violations: set[str] = set()
    if observation.attack_range != 4:
        violations.add("F1_RANGE")
    expected_single = tuple((target,) for target in (2, 3, 4))
    expected_multi = (
        (2, 3),
        (2, 4),
        (3, 4),
        (2, 3, 4),
    )
    if observation.last_hand_target_tuples != (*expected_single, *expected_multi):
        violations.add("F2_LAST_HAND_TARGET_SET")
    if observation.extra_hand_target_tuples != expected_single:
        violations.add("F3_EXTRA_HAND_DISABLES_MULTI")
    if observation.five_player_max_targets != 3:
        violations.add("F4_CAP_IS_THREE_TARGETS")
    if observation.five_player_target_tuple_count != 14:
        violations.add("F5_FIVE_PLAYER_COMBINATIONS")
    if observation.no_weapon_target_tuples != ((2,), (4,)):
        violations.add("F6_WEAPON_REQUIRED")
    if not observation.shared_use_identity:
        violations.add("F7_ONE_USE_ONE_COMMIT")
    if observation.effect_targets != (2, 3, 4):
        violations.add("F8_ACTION_ORDER")
    if observation.result_statuses != (BasicUseStatus.DAMAGED.value,) * 3:
        violations.add("F9_RESULTS")
    if observation.target_healths != (3, 3, 3):
        violations.add("F10_TARGET_HEALTH")
    if observation.slash_count_mark != 1:
        violations.add("F11_ONE_SLASH_USE_COUNT")
    if not observation.second_slash_after_multi_blocked:
        violations.add("F12_LIMIT_CONSUMED_ONCE")
    if not observation.wrong_order_rejected_before_commit:
        violations.add("F13_ACTION_ORDER_REJECTION")
    if not observation.material_conserved:
        violations.add("F14_MATERIAL_CONSERVATION")
    if not observation.invariants_clean:
        violations.add("F15_INVARIANTS")
    return violations


def _unexpected(*_args: Any) -> Selection:
    raise AssertionError("policy was not expected to be asked")


def _option(view: ChoiceView, label: str) -> Selection:
    assert view.kind == "options"
    for option in view.options:
        if option.label == label:
            return pick(option.handle)
    raise AssertionError(f"option {label!r} missing from {[item.label for item in view.options]}")


class _CixiongPolicy:
    def __init__(self, *, accept: bool, target_choice: str = "owner_draws") -> None:
        self.accept = accept
        self.target_choice = target_choice

    def __call__(
        self, _observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        reason = request.context.reason
        if reason == CIXIONG_REASON:
            assert [option.label for option in view.options] == ["发动雌雄双股剑", "不发动"]
            return _option(view, "发动雌雄双股剑" if self.accept else "不发动")
        if reason == CIXIONG_CHOICE_REASON:
            if self.target_choice == "discard":
                return _option(view, "弃置一张手牌")
            return _option(view, "令其摸一张牌")
        if reason == CIXIONG_DISCARD_REASON:
            return pick(view.options[0].handle)
        raise AssertionError(f"unexpected decision {reason}")


def _runtime(
    hands: dict[int, tuple[str, ...]],
    *,
    seats: tuple[int, ...] = (1, 2),
    policies: dict[PlayerId, ScriptedPolicy] | None = None,
) -> tuple[Any, BasicCardRules, Any, dict[int, list[CardId]]]:
    return _basic_runtime(hands, policies=policies, seats=seats)


def _equip(runtime: Any, rules: BasicCardRules, player: PlayerId, card: CardId) -> None:
    outcome = drive(runtime, EquipmentCardRules(runtime).use_equip(player, card))
    assert outcome.status is EquipUseStatus.EQUIPPED


def _propagates(operation: Any) -> bool:
    try:
        operation()
    except BasicRuleViolation:
        return True
    return False


def _observe_crossbow() -> CrossbowObservation:
    runtime, rules, _recorder, ids = _runtime(
        {
            1: (
                ZHUGE_CROSSBOW,
                SLASH,
                FIRE_SLASH,
                THUNDER_SLASH,
                SLASH,
                WINE,
                WINE,
                GUDINGDAO,
            ),
            2: (),
        }
    )
    state = runtime.state
    state.players[P2].max_health = 12
    state.players[P2].health = 12
    crossbow, normal, fire, thunder, spare, wine_one, wine_two, gudingdao = ids[1]
    enter_play(runtime, 1, 1)
    _equip(runtime, rules, P1, crossbow)
    owner_unlimited = rules.context.queries.use_limit(P1, SLASH) is None
    other_limit = rules.context.queries.use_limit(P2, SLASH)
    attack_range = rules.context.queries.attack_range(P1)
    wine_outcome = drive(runtime, rules.use_wine(P1, wine_one))
    wine_second_blocked = _propagates(lambda: drive(runtime, rules.use_wine(P1, wine_two)))
    outcomes = (
        drive(runtime, rules.use_slash(P1, normal, P2)),
        drive(runtime, rules.use_slash(P1, fire, P2)),
        drive(runtime, rules.use_slash(P1, thunder, P2)),
    )
    _equip(runtime, rules, P1, gudingdao)
    after_replacement_blocked = _propagates(lambda: drive(runtime, rules.use_slash(P1, spare, P2)))
    # The rejected spare Slash and unused second Wine stay in hand; committed
    # materials settle to discard and processing returns empty.
    conserved = (
        spare in state.hand(P1)
        and wine_two in state.hand(P1)
        and normal in state.cards_in(DISCARD)
        and fire in state.cards_in(DISCARD)
        and thunder in state.cards_in(DISCARD)
        and state.cards_in(PROCESSING) == ()
    )

    control_runtime, control_rules, _recorder, control_ids = _runtime({1: (SLASH, SLASH), 2: ()})
    enter_play(control_runtime, 1, 1)
    first = drive(control_runtime, control_rules.use_slash(P1, control_ids[1][0], P2))
    second_blocked = _propagates(
        lambda: drive(control_runtime, control_rules.use_slash(P1, control_ids[1][1], P2))
    )
    return CrossbowObservation(
        attack_range=attack_range,
        owner_limit_unlimited=owner_unlimited,
        other_limit=other_limit,
        wine_armed=wine_outcome.status.value,
        wine_second_blocked=wine_second_blocked,
        slash_statuses=tuple(outcome.status.value for outcome in outcomes),
        faces_used=tuple(outcome.committed.logical.name for outcome in outcomes),
        after_replacement_blocked=after_replacement_blocked,
        unarmed_first_succeeded=first.status is BasicUseStatus.DAMAGED,
        unarmed_second_blocked=second_blocked,
        no_pending_or_duplicate_material=conserved,
        invariants_clean=not state.invariant_violations(),
    )


def _observe_cixiong(scenario: str) -> CixiongObservation:
    target_hand: tuple[str, ...]
    target_hand = () if scenario == "handless_target" else (PEACH, INSIGHT)
    hands: dict[int, tuple[str, ...]]
    if scenario in {"discard", "owner_draws", "handless_target"}:
        hands = {1: (CIXIONG, SLASH), 2: target_hand}
    elif scenario == "not_weapon_owner":
        hands = {1: (SLASH,), 2: (CIXIONG, PEACH, INSIGHT)}
    else:
        hands = {1: (CIXIONG, SLASH), 2: target_hand}
    if scenario == "discard":
        policies = {
            P1: ScriptedPolicy(_CixiongPolicy(accept=True, target_choice="discard")),
            P2: ScriptedPolicy(_CixiongPolicy(accept=True, target_choice="discard")),
        }
    elif scenario in {"owner_draws", "handless_target"}:
        policies = {
            P1: ScriptedPolicy(_CixiongPolicy(accept=True, target_choice="owner_draws")),
            P2: ScriptedPolicy(_CixiongPolicy(accept=True, target_choice="owner_draws")),
        }
    elif scenario == "declined":
        policies = {
            P1: ScriptedPolicy(_CixiongPolicy(accept=False)),
            P2: ScriptedPolicy(_unexpected),
        }
    else:
        policies = {P1: ScriptedPolicy(_unexpected), P2: ScriptedPolicy(_unexpected)}
    runtime, rules, recorder, ids = _runtime(hands, policies=policies)
    state = runtime.state
    if scenario == "not_weapon_owner":
        enter_play(runtime, 2, 1)
        _equip(runtime, rules, P2, ids[2][0])
        p1_slash = ids[1][0]
        enter_play(runtime, 1, 2)
    else:
        p1_slash = ids[1][1]
        enter_play(runtime, 1, 1)
        _equip(runtime, rules, P1, ids[1][0])
    if scenario in {"same_sex", "not_weapon_owner"}:
        state.players[P1].gender = "male"
        state.players[P2].gender = "male" if scenario == "same_sex" else "female"
    elif scenario == "unknown_gender":
        state.players[P1].gender = "male"
        state.players[P2].gender = None
    else:
        state.players[P1].gender = "male"
        state.players[P2].gender = "female"
    if scenario == "not_weapon_owner":
        outcome = drive(runtime, rules.use_slash(P1, p1_slash, P2))
    else:
        outcome = drive(runtime, rules.use_slash(P1, p1_slash, P2))
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    choice_record = next(
        (record for record in decisions if record.context == CIXIONG_CHOICE_REASON), None
    )
    choice_labels = (
        ()
        if choice_record is None
        else tuple(option.label for option in choice_record.view.options)
    )
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    owner_draws = sum(
        1
        for event in events
        if event.timing == "cards_drawn" and event.payload.get("player") == int(P1)
    )
    effect = outcome.cixiong_swords
    discarded_cards = state.cards_in(DISCARD)
    extra_discards = len(discarded_cards) - sum(
        1 for card in discarded_cards if state.cards[card].name == SLASH
    )
    return CixiongObservation(
        scenario=scenario,
        decision_contexts=tuple((int(record.player), record.context) for record in decisions),
        target_choice_labels=choice_labels,
        outcome_status=outcome.status.value,
        choice=None if effect is None else effect.choice.value,
        owner_hand_count=len(state.hand(P1)),
        target_hand_count=len(state.hand(P2)),
        target_health=state.players[P2].health,
        owner_draw_events=owner_draws,
        extra_discard_cards=extra_discards,
        all_decisions_accepted=all(record.accepted for record in decisions),
        invariants_clean=not state.invariant_violations(),
    )


def _slash_target_tuples(
    runtime: Any, rules: BasicCardRules, player: PlayerId
) -> tuple[tuple[int, ...], ...]:
    actions = [
        action
        for action in generate_play_actions(rules, player).iter_actions()
        if isinstance(action, UseCardRequest) and action.name in {SLASH, FIRE_SLASH, THUNDER_SLASH}
    ]
    return tuple(tuple(int(target) for target in action.targets) for action in actions)


def _observe_fangtian() -> FangtianObservation:
    runtime, rules, _recorder, ids = _runtime(
        {1: (FANGTIAN, SLASH), 2: (), 3: (), 4: ()},
        seats=(1, 2, 3, 4),
    )
    state = runtime.state
    weapon, slash = ids[1]
    enter_play(runtime, 1, 1)
    _equip(runtime, rules, P1, weapon)
    attack_range = rules.context.queries.attack_range(P1)
    last_hand_targets = _slash_target_tuples(runtime, rules, P1)
    ledger = rules.context.card_uses
    outcome = drive(runtime, rules.use_slash_targets(P1, slash, (P2, P3, P4)))
    shared = (
        outcome.use.targets == (P2, P3, P4)
        and len(outcome.effects) == 3
        and len({effect.use for effect in outcome.effects}) == 1
        and all(not ledger.is_pending(effect) for effect in outcome.effects)
    )
    # A legal single-target Slash in the next play phase would consume another
    # use; inside this concrete play phase the multi-target use already
    # consumed the ordinary cap.
    replacement = next(
        card for card in state.cards_in(ZoneRef(ZoneKind.DECK)) if state.cards[card].name == SLASH
    )
    state.move_cards((replacement,), ZoneRef(ZoneKind.HAND, P1))
    second_blocked = _propagates(lambda: drive(runtime, rules.use_slash(P1, replacement, P2)))
    mark_value = next(
        value
        for (owner, namespace, name), value in state.marks.items()
        if owner == P1
        and namespace == "standard_military.basic.rules"
        and name.startswith(f"slash_used:phase:{runtime.phase_instance}:")
    )
    wrong_runtime, wrong_rules, _wrong_recorder, wrong_ids = _runtime(
        {1: (FANGTIAN, SLASH), 2: (), 3: ()},
        seats=(1, 2, 3),
    )
    wrong_state = wrong_runtime.state
    enter_play(wrong_runtime, 1, 1)
    _equip(wrong_runtime, wrong_rules, P1, wrong_ids[1][0])
    before = wrong_state.snapshot()
    records_before = len(_wrong_recorder.records)
    wrong_order_blocked = _propagates(
        lambda: drive(
            wrong_runtime,
            wrong_rules.use_slash_targets(P1, wrong_ids[1][1], (P3, P2)),
        )
    )
    wrong_order_clean = (
        wrong_order_blocked
        and wrong_state.snapshot() == before
        and len(_wrong_recorder.records) == records_before
    )

    extra_runtime, extra_rules, _extra_recorder, extra_ids = _runtime(
        {1: (FANGTIAN, SLASH, PEACH), 2: (), 3: (), 4: ()},
        seats=(1, 2, 3, 4),
    )
    enter_play(extra_runtime, 1, 1)
    _equip(extra_runtime, extra_rules, P1, extra_ids[1][0])
    extra_hand_targets = _slash_target_tuples(extra_runtime, extra_rules, P1)

    five_runtime, five_rules, _five_recorder, five_ids = _runtime(
        {1: (FANGTIAN, SLASH), 2: (), 3: (), 4: (), 5: ()},
        seats=(1, 2, 3, 4, 5),
    )
    enter_play(five_runtime, 1, 1)
    _equip(five_runtime, five_rules, P1, five_ids[1][0])
    five_targets = _slash_target_tuples(five_runtime, five_rules, P1)

    no_weapon_runtime, no_weapon_rules, _no_weapon_recorder, _no_weapon_ids = _runtime(
        {1: (SLASH,), 2: (), 3: (), 4: ()},
        seats=(1, 2, 3, 4),
    )
    enter_play(no_weapon_runtime, 1, 1)
    no_weapon_targets = _slash_target_tuples(no_weapon_runtime, no_weapon_rules, P1)
    conserved = (
        slash in state.cards_in(DISCARD)
        and state.cards_in(PROCESSING) == ()
        and replacement in state.hand(P1)
        and len(state.hand(P1)) == 1
    )
    return FangtianObservation(
        attack_range=attack_range,
        last_hand_target_tuples=last_hand_targets,
        extra_hand_target_tuples=extra_hand_targets,
        five_player_max_targets=max(len(targets) for targets in five_targets),
        five_player_target_tuple_count=len(five_targets),
        no_weapon_target_tuples=no_weapon_targets,
        shared_use_identity=shared,
        effect_targets=tuple(
            int(effect.target) for effect in outcome.effects if effect.target is not None
        ),
        result_statuses=tuple(result.status.value for result in outcome.results),
        target_healths=tuple(state.players[target].health for target in (P2, P3, P4)),
        slash_count_mark=mark_value,
        second_slash_after_multi_blocked=second_blocked,
        wrong_order_rejected_before_commit=wrong_order_clean,
        material_conserved=conserved,
        invariants_clean=not state.invariant_violations(),
    )


def test_zhu_ge_crossbow_matches_independent_source_oracle() -> None:
    observation = _observe_crossbow()

    assert _crossbow_violations(observation) == set()


def test_cixiong_swords_matches_independent_source_oracle() -> None:
    for scenario in EXPECTED_CIXIONG:
        observation = _observe_cixiong(scenario)
        assert _cixiong_violations(observation) == set(), scenario


def test_fangtian_halberd_matches_independent_source_oracle() -> None:
    observation = _observe_fangtian()

    assert _fangtian_violations(observation) == set()


def test_weapon_source_oracles_reject_counterfactual_mutations() -> None:
    crossbow = _observe_crossbow()
    assert _crossbow_violations(crossbow) == set()
    assert "Z5_WINE_LIMIT_STILL_ONE" in _crossbow_violations(
        replace(crossbow, wine_second_blocked=False)
    )
    assert "Z8_REPLACEMENT_RESTORES_LIMIT" in _crossbow_violations(
        replace(crossbow, after_replacement_blocked=False)
    )
    assert "Z10_MATERIAL_CONSERVATION" in _crossbow_violations(
        replace(crossbow, no_pending_or_duplicate_material=False)
    )

    cixiong = _observe_cixiong("handless_target")
    assert _cixiong_violations(cixiong) == set()
    assert "C2_OPTIONS" in _cixiong_violations(
        replace(cixiong, target_choice_labels=("弃置一张手牌", "令其摸一张牌"))
    )
    assert "C5_OWNER_HAND" in _cixiong_violations(replace(cixiong, owner_hand_count=0))
    assert "C10_DECISION_REJECTED" in _cixiong_violations(
        replace(cixiong, all_decisions_accepted=False)
    )

    fangtian = _observe_fangtian()
    assert _fangtian_violations(fangtian) == set()
    assert "F3_EXTRA_HAND_DISABLES_MULTI" in _fangtian_violations(
        replace(
            fangtian,
            extra_hand_target_tuples=((2,), (3,), (4,), (2, 3)),
        )
    )
    assert "F11_ONE_SLASH_USE_COUNT" in _fangtian_violations(replace(fangtian, slash_count_mark=3))
    assert "F13_ACTION_ORDER_REJECTION" in _fangtian_violations(
        replace(fangtian, wrong_order_rejected_before_commit=False)
    )
