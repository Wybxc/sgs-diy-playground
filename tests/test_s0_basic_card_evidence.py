"""Independent source-derived evidence for basic cards 闪, 桃 and 酒.

The expectations are derived from bahamut-2018.3-16 sn=121 (the three basic
card entries), sn=117 (target-before-effect response flow and separate card-use
settlement), sn=118 N (dying response cards), and sn=120 footnote [36]
(Wine method 1 is once per turn, not once per phase). All observations use the
production BasicCardRules and Duel/skill paths on the real target deck.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import pytest

from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import (
    DamageNature,
    RecoveryQuery,
    ResponsePurpose,
)
from sgs.rules.domain.player import BoundPlayer
from sgs.rules.sdk import (
    ContentRegistry,
    ExtensionPackage,
    General,
    RuleBook,
    Skill,
)
from sgs.rules.standard_military.actions import generate_play_actions
from sgs.rules.standard_military.basic import (
    EVADE,
    FIRE_SLASH,
    PEACH,
    SLASH,
    THUNDER_SLASH,
    WINE,
    BasicRuleViolation,
    BasicUseStatus,
)
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
DISCARD = ZoneRef(ZoneKind.DISCARD)
PROCESSING = ZoneRef(ZoneKind.PROCESSING)
EVADE_REASON = "standard_military.basic/evade"
DYING_REASON = "standard_military.basic/dying_rescue"
PEACH_ONLY_BONUS = SkillId("test.s0-basic-evidence.peach-only-bonus")
WINE_ONCE_PER_TURN_ERROR = "already used Wine method 1 this turn"


def _pick_first(
    _observation: Observation, _request: DecisionRequest, choice: ChoiceView
) -> Selection:
    if choice.kind == "optional":
        return Selection("some", items=(pick(choice.children[0].options[0].handle),))
    if choice.kind == "options":
        return pick(choice.options[0].handle)
    return pick(choice.options[0].handle)


def _decline(
    _observation: Observation, _request: DecisionRequest, _choice: ChoiceView
) -> Selection:
    return Selection("none")


def _events(recorder: Any) -> list[EventRecord]:
    return [record for record in recorder.records if isinstance(record, EventRecord)]


def _decisions(recorder: Any) -> list[DecisionRecord]:
    return [record for record in recorder.records if isinstance(record, DecisionRecord)]


def _card_names(state: Any, zone: ZoneRef) -> tuple[str, ...]:
    return tuple(state.cards[card].name for card in state.cards_in(zone))


def _book(*generals: type[General]) -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-basic-card-evidence",
            version="1",
            generals=generals,
        ),
        digest="6" * 64,
    )
    return RuleBook(registry.resolve())


class _PeachOnlyBonusGeneral(General):
    """A source-shaped counterexample: only a card actually named Peach is +1."""

    id = "test.s0-basic-evidence.peach-only-bonus-general"
    name = "peach-bonus-probe"
    faction = "test"
    max_health = 4

    bonus_skill = Skill("桃识别探针", id=PEACH_ONLY_BONUS)

    @bonus_skill.recovery_rule(
        layer=0,
        priority=0,
        bonus=1,
        reason="仅实际牌名为桃的濒死救援获得加成",
    )
    def only_peach(self: BoundPlayer, query: RecoveryQuery) -> bool:
        return bool(
            query.card_name == PEACH
            and query.purpose is ResponsePurpose.DYING_RESCUE
            and query.user.id == self.id
            and query.target.id == self.id
        )


@dataclass(frozen=True, slots=True)
class EvadeObservation:
    scenario: str
    decision_actors: tuple[int, ...]
    decision_contexts: tuple[str, ...]
    outsider_retained: bool
    status: str
    target_health: int
    response_name: str | None
    response_operation: str | None
    response_user: int | None
    response_materials_are_chosen: bool
    response_targets: tuple[int, ...] | None
    target_hand_count: int
    discard_materials: tuple[CardId, ...]
    pending_effects: int
    open_resolutions: bool
    invariants_clean: bool
    target_evade: CardId | None
    slash_card: CardId


_EXPECTED_EVADE: dict[str, dict[str, Any]] = {
    "played": {
        "decision_actors": (int(P2),),
        "decision_contexts": (EVADE_REASON,),
        "outsider_retained": True,
        "status": BasicUseStatus.EVADED.value,
        "target_health": 4,
        "response_name": EVADE,
        "response_operation": "play",
        "response_user": int(P2),
        "response_materials_are_chosen": True,
        "response_targets": (),
        "target_hand_count": 0,
    },
    "declined": {
        "decision_actors": (int(P2),),
        "decision_contexts": (EVADE_REASON,),
        "outsider_retained": True,
        "status": BasicUseStatus.DAMAGED.value,
        "target_health": 3,
        "response_name": None,
        "response_operation": None,
        "response_user": None,
        "response_materials_are_chosen": False,
        "response_targets": None,
        "target_hand_count": 1,
    },
    "only_target": {
        "decision_actors": (),
        "decision_contexts": (),
        "outsider_retained": True,
        "status": BasicUseStatus.DAMAGED.value,
        "target_health": 3,
        "response_name": None,
        "response_operation": None,
        "response_user": None,
        "response_materials_are_chosen": False,
        "response_targets": None,
        "target_hand_count": 0,
    },
}


def _evade_violations(observation: EvadeObservation) -> set[str]:
    expected = _EXPECTED_EVADE.get(observation.scenario)
    if expected is None:
        return {"E0_SCENARIO"}
    violations: set[str] = set()
    if (
        observation.decision_actors != expected["decision_actors"]
        or observation.decision_contexts != expected["decision_contexts"]
        or not observation.outsider_retained
    ):
        violations.add("E1_TARGET_ONLY_RESPONSE_WINDOW")
    if (
        observation.status != expected["status"]
        or observation.target_health != expected["target_health"]
    ):
        violations.add("E2_CANCEL_OR_DAMAGE")
    if (
        observation.response_name != expected["response_name"]
        or observation.response_operation != expected["response_operation"]
        or observation.response_materials_are_chosen
        is not expected["response_materials_are_chosen"]
    ):
        violations.add("E3_SEPARATE_PLAY_RESPONSE")
    if (
        observation.response_user != expected["response_user"]
        or observation.response_targets != expected["response_targets"]
    ):
        violations.add("E4_RESPONSE_USER_AND_TARGET")
    if observation.target_hand_count != expected["target_hand_count"]:
        violations.add("E5_MATERIAL_CONSERVATION")
    expected_discard = (
        (observation.target_evade, observation.slash_card)
        if observation.scenario == "played" and observation.target_evade is not None
        else (observation.slash_card,)
    )
    if observation.discard_materials != expected_discard:
        violations.add("E6_RESOLUTION_DISCARD")
    if observation.pending_effects or observation.open_resolutions:
        violations.add("E7_LEDGER_CLOSURE")
    if not observation.invariants_clean:
        violations.add("E8_INVARIANTS")
    return violations


def _observe_evade(scenario: str) -> EvadeObservation:
    hands: dict[int, tuple[str, ...]]
    policies: dict[PlayerId, ScriptedPolicy]
    if scenario == "only_target":
        hands = {1: (SLASH,), 3: (EVADE,)}
        policies = {}
    else:
        hands = {1: (SLASH,), 2: (EVADE,), 3: (EVADE,)}
        policies = {P2: ScriptedPolicy(_pick_first if scenario == "played" else _decline)}
    runtime, rules, recorder, ids = _basic_runtime(
        hands,
        seats=(1, 2, 3),
        policies=policies,
    )
    state = runtime.state
    slash = ids[1][0]
    target_evade = ids[2][0] if 2 in ids else None
    outsider_evade = ids[3][0]
    enter_play(runtime, 1, 1)

    outcome = drive(runtime, rules.use_slash(P1, slash, P2))
    response = outcome.response
    response_use = outcome.response_use
    decisions = _decisions(recorder)
    pending = sum(int(rules.context.card_uses.is_pending(effect)) for effect in outcome.effects)
    return EvadeObservation(
        scenario=scenario,
        decision_actors=tuple(int(record.player) for record in decisions),
        decision_contexts=tuple(record.context for record in decisions),
        outsider_retained=state.hand(P3) == (outsider_evade,),
        status=outcome.status.value,
        target_health=state.players[P2].health,
        response_name=None if response is None else response.logical.name,
        response_operation=None if response is None else response.logical.operation.value,
        response_user=None if response_use is None else int(response_use.user),
        response_materials_are_chosen=bool(
            response is not None
            and target_evade is not None
            and response.logical.materials == (target_evade,)
            and target_evade in ids[2]
        ),
        response_targets=None
        if response_use is None
        else tuple(int(x) for x in response_use.targets),
        target_hand_count=len(state.hand(P2)),
        discard_materials=tuple(state.cards_in(DISCARD)),
        pending_effects=pending,
        open_resolutions=bool(rules.context.resolutions.stack),
        invariants_clean=state.invariant_violations() == [],
        target_evade=target_evade,
        slash_card=slash,
    )


def test_evade_full_duty_physical_response_matches_source_oracle() -> None:
    for scenario in _EXPECTED_EVADE:
        observation = _observe_evade(scenario)
        assert _evade_violations(observation) == set(), observation


def test_evade_oracle_rejects_counterfactual_mutations() -> None:
    observation = _observe_evade("played")
    assert _evade_violations(observation) == set()
    cases = [
        (replace(observation, scenario="unknown"), "E0_SCENARIO"),
        (replace(observation, decision_actors=(3,)), "E1_TARGET_ONLY_RESPONSE_WINDOW"),
        (replace(observation, outsider_retained=False), "E1_TARGET_ONLY_RESPONSE_WINDOW"),
        (
            replace(observation, status=BasicUseStatus.DAMAGED.value, target_health=3),
            "E2_CANCEL_OR_DAMAGE",
        ),
        (replace(observation, response_operation="use"), "E3_SEPARATE_PLAY_RESPONSE"),
        (replace(observation, response_materials_are_chosen=False), "E3_SEPARATE_PLAY_RESPONSE"),
        (replace(observation, response_user=1), "E4_RESPONSE_USER_AND_TARGET"),
        (replace(observation, response_targets=(1,)), "E4_RESPONSE_USER_AND_TARGET"),
        (replace(observation, target_hand_count=1), "E5_MATERIAL_CONSERVATION"),
        (
            replace(observation, discard_materials=(observation.slash_card,)),
            "E6_RESOLUTION_DISCARD",
        ),
        (replace(observation, pending_effects=1), "E7_LEDGER_CLOSURE"),
        (replace(observation, invariants_clean=False), "E8_INVARIANTS"),
    ]
    for mutated, code in cases:
        assert code in _evade_violations(mutated)


def test_physical_evade_is_not_a_proactive_play_card() -> None:
    runtime, rules, _recorder, ids = _basic_runtime({1: (EVADE,), 2: (SLASH,)})
    state = runtime.state
    enter_play(runtime, 1, 1)
    actions = tuple(generate_play_actions(rules, P1).iter_actions())
    assert not any(
        isinstance(action, UseCardRequest) and action.name == EVADE for action in actions
    )
    before = state.snapshot()
    records = len(_recorder.records)
    request = UseCardRequest(
        user=P1,
        name=EVADE,
        materials=(ids[1][0],),
        targets=(P1,),
        reason="test/s0-proactive-evade",
    )
    with pytest.raises(BasicRuleViolation):
        drive(runtime, use_card(rules, request))
    assert state.snapshot() == before and len(_recorder.records) == records


@dataclass(frozen=True, slots=True)
class PeachObservation:
    scenario: str
    statuses: tuple[str, ...]
    healths: tuple[int, ...]
    hand_sizes: tuple[int, ...]
    decision_contexts: tuple[str, ...]
    dying_present: bool
    dying_rescued: bool
    dying_died: bool
    rescue_rescuer: int | None
    rescue_use_complete: bool
    commit_names: tuple[str, ...]
    commit_operations: tuple[str, ...]
    discard_names: tuple[str, ...]
    pending_effects: int
    open_resolutions: bool
    invariants_clean: bool
    rejected_without_change: bool | None


_EXPECTED_PEACH: dict[str, dict[str, Any]] = {
    "active_twice": {
        "statuses": (BasicUseStatus.RECOVERED.value, BasicUseStatus.RECOVERED.value),
        "healths": (4, 4),
        "hand_sizes": (0, 0),
        "decision_contexts": (),
        "dying_present": False,
        "dying_rescued": False,
        "dying_died": False,
        "rescue_rescuer": None,
        "rescue_use_complete": False,
        "commit_names": (PEACH, PEACH),
        "commit_operations": ("use", "use"),
        "discard_names": (PEACH, PEACH),
        "rejected_without_change": None,
    },
    "dying_self": {
        "statuses": (BasicUseStatus.DAMAGED.value,),
        "healths": (4, 1),
        "hand_sizes": (0, 0),
        "decision_contexts": (DYING_REASON,),
        "dying_present": True,
        "dying_rescued": True,
        "dying_died": False,
        "rescue_rescuer": int(P2),
        "rescue_use_complete": True,
        "commit_names": (SLASH, PEACH),
        "commit_operations": ("use", "use"),
        "discard_names": (PEACH, SLASH),
        "rejected_without_change": None,
    },
    "dying_other": {
        "statuses": (BasicUseStatus.DAMAGED.value,),
        "healths": (4, 1),
        "hand_sizes": (0, 0),
        "decision_contexts": (DYING_REASON,),
        "dying_present": True,
        "dying_rescued": True,
        "dying_died": False,
        "rescue_rescuer": int(P1),
        "rescue_use_complete": True,
        "commit_names": (SLASH, PEACH),
        "commit_operations": ("use", "use"),
        "discard_names": (PEACH, SLASH),
        "rejected_without_change": None,
    },
    "active_full": {
        "statuses": (),
        "healths": (4, 4),
        "hand_sizes": (1, 0),
        "decision_contexts": (),
        "dying_present": False,
        "dying_rescued": False,
        "dying_died": False,
        "rescue_rescuer": None,
        "rescue_use_complete": False,
        "commit_names": (),
        "commit_operations": (),
        "discard_names": (),
        "rejected_without_change": True,
    },
    "active_wrong_target": {
        "statuses": (),
        "healths": (2, 4),
        "hand_sizes": (1, 0),
        "decision_contexts": (),
        "dying_present": False,
        "dying_rescued": False,
        "dying_died": False,
        "rescue_rescuer": None,
        "rescue_use_complete": False,
        "commit_names": (),
        "commit_operations": (),
        "discard_names": (),
        "rejected_without_change": True,
    },
}


def _peach_violations(observation: PeachObservation) -> set[str]:
    expected = _EXPECTED_PEACH.get(observation.scenario)
    if expected is None:
        return {"P0_SCENARIO"}
    violations: set[str] = set()
    for field, code in (
        ("statuses", "P1_USE_OUTCOME"),
        ("healths", "P2_RECOVERY_BOUND"),
        ("hand_sizes", "P3_MATERIAL_CONSERVATION"),
        ("decision_contexts", "P4_RESCUE_DECISION"),
        ("dying_present", "P5_DYING_CONTEXT"),
        ("dying_rescued", "P5_DYING_CONTEXT"),
        ("dying_died", "P5_DYING_CONTEXT"),
        ("rescue_rescuer", "P6_DYING_CARD_USE"),
        ("rescue_use_complete", "P6_DYING_CARD_USE"),
        ("commit_names", "P7_COMMIT_SEQUENCE"),
        ("commit_operations", "P7_COMMIT_SEQUENCE"),
        ("discard_names", "P8_DISCARD_ORDER"),
        ("rejected_without_change", "P9_REJECTION_WITHOUT_MUTATION"),
    ):
        if getattr(observation, field) != expected[field]:
            violations.add(code)
    if observation.pending_effects or observation.open_resolutions:
        violations.add("P10_LEDGER_CLOSURE")
    if not observation.invariants_clean:
        violations.add("P11_INVARIANTS")
    return violations


def _observe_peach(scenario: str) -> PeachObservation:
    hands: dict[int, tuple[str, ...]]
    policies: dict[PlayerId, ScriptedPolicy]
    if scenario == "active_twice":
        hands = {1: (PEACH, PEACH), 2: ()}
        policies = {}
    elif scenario == "dying_self":
        hands = {1: (SLASH,), 2: (PEACH,)}
        policies = {P2: ScriptedPolicy(_pick_first)}
    elif scenario == "dying_other":
        hands = {1: (SLASH, PEACH), 2: ()}
        policies = {P1: ScriptedPolicy(_pick_first)}
    elif scenario in {"active_full", "active_wrong_target"}:
        hands = {1: (PEACH,), 2: ()}
        policies = {}
    else:
        raise AssertionError(scenario)
    runtime, rules, recorder, ids = _basic_runtime(hands, seats=(1, 2), policies=policies)
    state = runtime.state
    outcomes: list[Any] = []
    rejected = False
    rejected_clean: bool | None = None
    if scenario == "active_twice":
        state.players[P1].health = 2
        enter_play(runtime, 1, 1)
        for card in ids[1]:
            outcomes.append(drive(runtime, rules.use_peach(P1, card)))
    elif scenario in {"dying_self", "dying_other"}:
        state.players[P2].health = 1
        enter_play(runtime, 1, 1)
        outcomes.append(drive(runtime, rules.use_slash(P1, ids[1][0], P2)))
    elif scenario == "active_full":
        enter_play(runtime, 1, 1)
        before, record_count = state.snapshot(), len(recorder.records)
        try:
            drive(runtime, rules.use_peach(P1, ids[1][0]))
        except BasicRuleViolation:
            rejected = True
            rejected_clean = state.snapshot() == before and len(recorder.records) == record_count
    else:
        state.players[P1].health = 2
        enter_play(runtime, 1, 1)
        before, record_count = state.snapshot(), len(recorder.records)
        request = UseCardRequest(
            user=P1,
            name=PEACH,
            materials=(ids[1][0],),
            targets=(P2,),
            reason="test/s0-peach-wrong-target",
        )
        try:
            drive(runtime, use_card(rules, request))
        except BasicRuleViolation:
            rejected = True
            rejected_clean = state.snapshot() == before and len(recorder.records) == record_count
    dying = outcomes[0].damage.dying if outcomes and outcomes[0].damage is not None else None
    rescue = dying.rescues[0] if dying is not None and dying.rescues else None
    pending = sum(
        int(rules.context.card_uses.is_pending(effect))
        for outcome in outcomes
        for effect in outcome.effects
    )
    if rescue is not None and rescue.effect is not None:
        pending += int(rules.context.card_uses.is_pending(rescue.effect))
    commits = [event for event in _events(recorder) if event.timing == "card_committed"]
    decisions = _decisions(recorder)
    return PeachObservation(
        scenario=scenario,
        statuses=tuple(outcome.status.value for outcome in outcomes),
        healths=(state.players[P1].health, state.players[P2].health),
        hand_sizes=(len(state.hand(P1)), len(state.hand(P2))),
        decision_contexts=tuple(record.context for record in decisions),
        dying_present=dying is not None,
        dying_rescued=bool(dying is not None and dying.rescued),
        dying_died=bool(dying is not None and dying.died),
        rescue_rescuer=None if rescue is None else int(rescue.rescuer),
        rescue_use_complete=bool(
            rescue is not None and rescue.use is not None and rescue.effect is not None
        ),
        commit_names=tuple(str(event.payload["name"]) for event in commits),
        commit_operations=tuple(str(event.payload["operation"]) for event in commits),
        discard_names=_card_names(state, DISCARD),
        pending_effects=pending,
        open_resolutions=bool(rules.context.resolutions.stack),
        invariants_clean=state.invariant_violations() == [],
        rejected_without_change=rejected_clean if rejected else None,
    )


def test_peach_full_duty_active_and_dying_methods_match_source_oracle() -> None:
    for scenario in _EXPECTED_PEACH:
        observation = _observe_peach(scenario)
        assert _peach_violations(observation) == set(), observation


def test_peach_oracle_rejects_counterfactual_mutations() -> None:
    observation = _observe_peach("dying_self")
    assert _peach_violations(observation) == set()
    cases = [
        (replace(observation, scenario="unknown"), "P0_SCENARIO"),
        (replace(observation, statuses=(BasicUseStatus.RECOVERED.value,)), "P1_USE_OUTCOME"),
        (replace(observation, healths=(4, 2)), "P2_RECOVERY_BOUND"),
        (replace(observation, hand_sizes=(0, 1)), "P3_MATERIAL_CONSERVATION"),
        (replace(observation, decision_contexts=()), "P4_RESCUE_DECISION"),
        (replace(observation, dying_rescued=False), "P5_DYING_CONTEXT"),
        (replace(observation, dying_died=True), "P5_DYING_CONTEXT"),
        (replace(observation, rescue_rescuer=1), "P6_DYING_CARD_USE"),
        (replace(observation, rescue_use_complete=False), "P6_DYING_CARD_USE"),
        (replace(observation, commit_operations=("play", "use")), "P7_COMMIT_SEQUENCE"),
        (replace(observation, discard_names=(SLASH, PEACH)), "P8_DISCARD_ORDER"),
        (replace(observation, pending_effects=1), "P10_LEDGER_CLOSURE"),
        (replace(observation, invariants_clean=False), "P11_INVARIANTS"),
        (
            replace(_observe_peach("active_full"), rejected_without_change=False),
            "P9_REJECTION_WITHOUT_MUTATION",
        ),
    ]
    for mutated, code in cases:
        assert code in _peach_violations(mutated)


@dataclass(frozen=True, slots=True)
class WineMethodOneObservation:
    first_status: str
    second_same_phase_blocked: bool
    second_new_phase_same_turn_blocked: bool
    failed_second_preserved_state: bool
    boosted_status: str
    boosted_wine_bonus: int
    boosted_requested: int
    boosted_nature: str
    unboosted_status: str
    unboosted_requested: int
    next_turn_wine_status: str
    pending_effects: int
    open_resolutions: bool
    invariants_clean: bool


def _wine_method_one_violations(observation: WineMethodOneObservation) -> set[str]:
    expected = {
        "first_status": BasicUseStatus.WINE_ARMED.value,
        "second_same_phase_blocked": True,
        "second_new_phase_same_turn_blocked": True,
        "failed_second_preserved_state": True,
        "boosted_status": BasicUseStatus.DAMAGED.value,
        "boosted_wine_bonus": 1,
        "boosted_requested": 2,
        "boosted_nature": DamageNature.NORMAL.value,
        "unboosted_status": BasicUseStatus.DAMAGED.value,
        "unboosted_requested": 1,
        "next_turn_wine_status": BasicUseStatus.WINE_ARMED.value,
    }
    violations: set[str] = set()
    if observation.first_status != expected["first_status"]:
        violations.add("W1_ARM")
    if (
        not observation.second_same_phase_blocked
        or not observation.second_new_phase_same_turn_blocked
    ):
        violations.add("W2_ONCE_PER_TURN_SCOPE")
    if not observation.failed_second_preserved_state:
        violations.add("W3_REJECT_BEFORE_MUTATION")
    if (
        observation.boosted_status != expected["boosted_status"]
        or observation.boosted_wine_bonus != expected["boosted_wine_bonus"]
        or observation.boosted_requested != expected["boosted_requested"]
        or observation.boosted_nature != expected["boosted_nature"]
    ):
        violations.add("W4_NEXT_SLASH_BASE_BONUS")
    if (
        observation.unboosted_status != expected["unboosted_status"]
        or observation.unboosted_requested != expected["unboosted_requested"]
    ):
        violations.add("W5_BONUS_NOT_RECYCLED")
    if observation.next_turn_wine_status != expected["next_turn_wine_status"]:
        violations.add("W8_NEW_TURN_RESET")
    if observation.pending_effects or observation.open_resolutions:
        violations.add("W6_LEDGER_CLOSURE")
    if not observation.invariants_clean:
        violations.add("W7_INVARIANTS")
    return violations


def _observe_wine_method_one() -> WineMethodOneObservation:
    runtime, rules, recorder, ids = _basic_runtime(
        {1: (WINE, WINE, SLASH, SLASH), 2: ()},
        seats=(1, 2),
    )
    state = runtime.state
    state.players[P2].max_health = 8
    state.players[P2].health = 8
    first_wine, second_wine, boosted_slash, later_slash = ids[1]
    enter_play(runtime, 1, 1)
    first = drive(runtime, rules.use_wine(P1, first_wine))

    before = state.snapshot()
    records = len(recorder.records)
    try:
        drive(runtime, rules.use_wine(P1, second_wine))
    except BasicRuleViolation as error:
        same_phase = WINE_ONCE_PER_TURN_ERROR in str(error)
    else:
        same_phase = False
    preserved_after_same = state.snapshot() == before and len(recorder.records) == records

    # Same turn id but a new concrete play phase: Wine method 1 remains turn-scoped.
    enter_play(runtime, 1, 1)
    before_new_phase = state.snapshot()
    records_new_phase = len(recorder.records)
    try:
        drive(runtime, rules.use_wine(P1, second_wine))
    except BasicRuleViolation as error:
        new_phase_same_turn = WINE_ONCE_PER_TURN_ERROR in str(error)
    else:
        new_phase_same_turn = False
    preserved_after_new_phase = (
        state.snapshot() == before_new_phase and len(recorder.records) == records_new_phase
    )

    boosted = drive(runtime, rules.use_slash(P1, boosted_slash, P2))
    assert boosted.damage is not None

    # A second concrete phase in the same turn can use Slash again, but the
    # already-consumed Wine bonus does not apply to this unrelated Slash.
    enter_play(runtime, 1, 1)
    unboosted = drive(runtime, rules.use_slash(P1, later_slash, P2))
    assert unboosted.damage is not None

    # A new turn resets method 1.
    enter_play(runtime, 1, 2)
    next_turn_wine = drive(runtime, rules.use_wine(P1, second_wine))
    assert next_turn_wine.status is BasicUseStatus.WINE_ARMED

    return WineMethodOneObservation(
        first_status=first.status.value,
        second_same_phase_blocked=same_phase,
        second_new_phase_same_turn_blocked=new_phase_same_turn,
        failed_second_preserved_state=preserved_after_same and preserved_after_new_phase,
        boosted_status=boosted.status.value,
        boosted_wine_bonus=boosted.wine_bonus,
        boosted_requested=boosted.damage.requested,
        boosted_nature=boosted.damage.nature.value,
        unboosted_status=unboosted.status.value,
        unboosted_requested=unboosted.damage.requested,
        next_turn_wine_status=next_turn_wine.status.value,
        pending_effects=sum(
            int(rules.context.card_uses.is_pending(effect))
            for outcome in (first, boosted, unboosted, next_turn_wine)
            for effect in outcome.effects
        ),
        open_resolutions=bool(rules.context.resolutions.stack),
        invariants_clean=state.invariant_violations() == [],
    )


def test_wine_method1_scope_and_next_slash_bonus_match_source_oracle() -> None:
    observation = _observe_wine_method_one()
    assert _wine_method_one_violations(observation) == set(), observation


def test_wine_method1_oracle_rejects_counterfactual_mutations() -> None:
    observation = _observe_wine_method_one()
    assert _wine_method_one_violations(observation) == set()
    cases = [
        (replace(observation, first_status=BasicUseStatus.DAMAGED.value), "W1_ARM"),
        (replace(observation, second_new_phase_same_turn_blocked=False), "W2_ONCE_PER_TURN_SCOPE"),
        (replace(observation, failed_second_preserved_state=False), "W3_REJECT_BEFORE_MUTATION"),
        (replace(observation, boosted_wine_bonus=2), "W4_NEXT_SLASH_BASE_BONUS"),
        (replace(observation, unboosted_requested=2), "W5_BONUS_NOT_RECYCLED"),
        (
            replace(observation, next_turn_wine_status=BasicUseStatus.DAMAGED.value),
            "W8_NEW_TURN_RESET",
        ),
        (replace(observation, pending_effects=1), "W6_LEDGER_CLOSURE"),
        (replace(observation, invariants_clean=False), "W7_INVARIANTS"),
    ]
    for mutated, code in cases:
        assert code in _wine_method_one_violations(mutated)


@pytest.mark.parametrize(
    ("face", "nature"),
    [
        (SLASH, DamageNature.NORMAL),
        (FIRE_SLASH, DamageNature.FIRE),
        (THUNDER_SLASH, DamageNature.THUNDER),
    ],
)
def test_wine_method1_next_slash_bonus_applies_to_every_face_and_is_consumed_if_evaded(
    face: str, nature: DamageNature
) -> None:
    runtime, rules, _recorder, ids = _basic_runtime(
        {1: (WINE, face, SLASH), 2: (EVADE,)},
        seats=(1, 2),
        policies={P2: ScriptedPolicy(_pick_first)},
    )
    state = runtime.state
    state.players[P2].max_health = 8
    state.players[P2].health = 8
    wine, boosted_slash, later_slash = ids[1]
    enter_play(runtime, 1, 1)
    drive(runtime, rules.use_wine(P1, wine))
    evaded = drive(runtime, rules.use_slash(P1, boosted_slash, P2))
    assert evaded.status is BasicUseStatus.EVADED
    assert evaded.wine_bonus == 1 and evaded.damage is None
    assert state.players[P2].health == 8
    enter_play(runtime, 1, 2)
    later = drive(runtime, rules.use_slash(P1, later_slash, P2))
    assert later.damage is not None
    assert (later.wine_bonus, later.damage.requested, later.damage.nature) == (
        0,
        1,
        DamageNature.NORMAL,
    )
    assert state.players[P2].health == 7

    direct_runtime, direct_rules, _direct_recorder, direct_ids = _basic_runtime(
        {1: (WINE, face), 2: ()},
        seats=(1, 2),
    )
    direct_state = direct_runtime.state
    direct_state.players[P2].max_health = 8
    direct_state.players[P2].health = 8
    direct_wine, direct_slash = direct_ids[1]
    enter_play(direct_runtime, 1, 1)
    drive(direct_runtime, direct_rules.use_wine(P1, direct_wine))
    direct = drive(direct_runtime, direct_rules.use_slash(P1, direct_slash, P2))
    assert direct.damage is not None
    assert (direct.wine_bonus, direct.damage.requested, direct.damage.nature) == (
        1,
        2,
        nature,
    )


def test_wine_method1_rejects_wrong_target_outside_phase_and_zero_health_without_mutation() -> None:
    runtime, rules, recorder, ids = _basic_runtime({1: (WINE,), 2: ()}, seats=(1, 2))
    state = runtime.state
    wine = ids[1][0]
    before, count = state.snapshot(), len(recorder.records)
    with pytest.raises(BasicRuleViolation):
        drive(runtime, rules.use_wine(P1, wine))
    assert state.snapshot() == before and len(recorder.records) == count
    enter_play(runtime, 1, 1)
    before, count = state.snapshot(), len(recorder.records)
    request = UseCardRequest(
        user=P1,
        name=WINE,
        materials=(wine,),
        targets=(P2,),
        reason="test/s0-wine-wrong-target",
    )
    with pytest.raises(BasicRuleViolation):
        drive(runtime, use_card(rules, request))
    assert state.snapshot() == before and len(recorder.records) == count
    state.players[P1].health = 0
    before = state.snapshot()
    with pytest.raises(BasicRuleViolation):
        drive(runtime, rules.use_wine(P1, wine))
    assert state.snapshot() == before and len(recorder.records) == count


@dataclass(frozen=True, slots=True)
class WineMethodTwoObservation:
    scenario: str
    decision_actors: tuple[int, ...]
    decision_contexts: tuple[str, ...]
    commit_names: tuple[str, ...]
    commit_operations: tuple[str, ...]
    dying_present: bool
    dying_rescued: bool
    dying_died: bool
    health_after: int
    rescue_requested: int | None
    rescue_recovered: int | None
    wine_remaining: bool
    pending_effects: int
    open_resolutions: bool
    invariants_clean: bool


_EXPECTED_WINE_TWO: dict[str, dict[str, Any]] = {
    "self_wine": {
        "decision_actors": (int(P2),),
        "decision_contexts": (DYING_REASON,),
        "commit_names": (SLASH, WINE),
        "commit_operations": ("use", "use"),
        "dying_present": True,
        "dying_rescued": True,
        "dying_died": False,
        "health_after": 1,
        "rescue_requested": 1,
        "rescue_recovered": 1,
        "wine_remaining": False,
    },
    "other_wine_unavailable": {
        "decision_actors": (),
        "decision_contexts": (),
        "commit_names": (SLASH,),
        "commit_operations": ("use",),
        "dying_present": True,
        "dying_rescued": False,
        "dying_died": True,
        "health_after": 0,
        "rescue_requested": None,
        "rescue_recovered": None,
        "wine_remaining": True,
    },
}


def _wine_two_violations(observation: WineMethodTwoObservation) -> set[str]:
    expected = _EXPECTED_WINE_TWO.get(observation.scenario)
    if expected is None:
        return {"D0_SCENARIO"}
    violations: set[str] = set()
    for field, code in (
        ("decision_actors", "D1_SELF_ONLY_RESPONSE"),
        ("decision_contexts", "D1_SELF_ONLY_RESPONSE"),
        ("commit_names", "D2_RESCUE_CARD_COMMIT"),
        ("commit_operations", "D2_RESCUE_CARD_COMMIT"),
        ("dying_present", "D3_DYING_OUTCOME"),
        ("dying_rescued", "D3_DYING_OUTCOME"),
        ("dying_died", "D3_DYING_OUTCOME"),
        ("health_after", "D4_RECOVERY_AMOUNT"),
        ("rescue_requested", "D4_RECOVERY_AMOUNT"),
        ("rescue_recovered", "D4_RECOVERY_AMOUNT"),
        ("wine_remaining", "D5_CARD_CONSUMPTION_ONLY_WHEN_USED"),
    ):
        if getattr(observation, field) != expected[field]:
            violations.add(code)
    if observation.pending_effects or observation.open_resolutions:
        violations.add("D6_LEDGER_CLOSURE")
    if not observation.invariants_clean:
        violations.add("D7_INVARIANTS")
    return violations


def _observe_wine_two(scenario: str) -> WineMethodTwoObservation:
    if scenario == "self_wine":
        runtime, rules, recorder, ids = _basic_runtime(
            {1: (SLASH,), 2: (WINE,)},
            seats=(1, 2),
            policies={P2: ScriptedPolicy(_pick_first)},
            triggers=_book(_PeachOnlyBonusGeneral),
        )
        runtime.state.players[P2].skills.append(SkillGrant(1, PEACH_ONLY_BONUS))
        wine = ids[2][0]
    else:
        runtime, rules, recorder, ids = _basic_runtime(
            {1: (SLASH, WINE), 2: ()},
            seats=(1, 2),
        )
        wine = ids[1][1]
    state = runtime.state
    state.players[P2].health = 1
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, rules.use_slash(P1, ids[1][0], P2))
    assert outcome.damage is not None and outcome.damage.dying is not None
    dying = outcome.damage.dying
    rescue = dying.rescues[0] if dying.rescues else None
    pending = sum(int(rules.context.card_uses.is_pending(effect)) for effect in outcome.effects)
    if rescue is not None and rescue.effect is not None:
        pending += int(rules.context.card_uses.is_pending(rescue.effect))
    commits = [event for event in _events(recorder) if event.timing == "card_committed"]
    decisions = _decisions(recorder)
    return WineMethodTwoObservation(
        scenario=scenario,
        decision_actors=tuple(int(record.player) for record in decisions),
        decision_contexts=tuple(record.context for record in decisions),
        commit_names=tuple(str(event.payload["name"]) for event in commits),
        commit_operations=tuple(str(event.payload["operation"]) for event in commits),
        dying_present=True,
        dying_rescued=dying.rescued,
        dying_died=dying.died,
        health_after=state.players[P2].health,
        rescue_requested=None if rescue is None else rescue.recovery.requested,
        rescue_recovered=None if rescue is None else rescue.recovery.recovered,
        wine_remaining=wine in state.hand(P1 if scenario != "self_wine" else P2),
        pending_effects=pending,
        open_resolutions=bool(rules.context.resolutions.stack),
        invariants_clean=state.invariant_violations() == [],
    )


def test_wine_method2_self_only_and_real_card_attribution_match_source_oracle() -> None:
    for scenario in _EXPECTED_WINE_TWO:
        observation = _observe_wine_two(scenario)
        assert _wine_two_violations(observation) == set(), observation


def test_wine_method2_oracle_rejects_counterfactual_mutations() -> None:
    observation = _observe_wine_two("self_wine")
    assert _wine_two_violations(observation) == set()
    cases = [
        (replace(observation, scenario="unknown"), "D0_SCENARIO"),
        (
            replace(observation, decision_contexts=("standard_military.basic/evade",)),
            "D1_SELF_ONLY_RESPONSE",
        ),
        (replace(observation, commit_operations=("use", "play")), "D2_RESCUE_CARD_COMMIT"),
        (replace(observation, dying_rescued=False, dying_died=True), "D3_DYING_OUTCOME"),
        (replace(observation, rescue_recovered=2), "D4_RECOVERY_AMOUNT"),
        (replace(observation, wine_remaining=True), "D5_CARD_CONSUMPTION_ONLY_WHEN_USED"),
        (replace(observation, pending_effects=1), "D6_LEDGER_CLOSURE"),
        (replace(observation, invariants_clean=False), "D7_INVARIANTS"),
    ]
    for mutated, code in cases:
        assert code in _wine_two_violations(mutated)
