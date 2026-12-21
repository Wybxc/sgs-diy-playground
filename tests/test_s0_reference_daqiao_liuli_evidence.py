"""Independent full-duty evidence for standard/標 大乔 流离.

Source: ``bahamut-2018.3-16`` sn=126 標準/標大喬's 流離 and sn=117's target
list examples, read with sn=112's ordered response principle and sn=118 O's
terminal closure.  The oracle below derives expected observations from those
rules and scenario inputs, not from production helper outputs:

* when the owner becomes a Slash target, they may discard one hand/equipment
  card and choose a living replacement that is a legal target of that Slash
  and lies in the owner's attack range; the distance restriction on the
  original Slash's legality does not control this transfer;
* the old target entry is removed, a fresh entry for the replacement is
  inserted and the whole live target list is stably ordered from the current
  turn player, so duplicate target characters remain separate entries;
* a new entry gets its own target-becoming opportunity; after all becoming
  opportunities, the target-after window and per-entry effects follow the
  reordered list;
* the committed CardUse keeps its original targets as history, while the
  transfer and final effects use the live list.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import pytest

from generals.da_qiao import GUOSE, LIULI, DaQiao
from generals.zhuge_liang import KONGCHENG, ZhugeLiang
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, CardUseId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.authoring import CARD_TARGET, CARD_TARGET_BECOMING, BoundPlayer
from sgs.rules.domain import RuleContext, RuleViolation
from sgs.rules.sdk import General, Skill
from sgs.rules.standard_military.basic import MultiTargetSlashOutcome
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from tests.helpers import ScriptedPolicy, drive, enter_play, first_option
from tests.test_s0_reference_general_evidence import _book
from tests.test_standard_military_basic_rules import _runtime

P1, P2, P3, P4 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4)
DISCARD = ZoneRef(ZoneKind.DISCARD)


class _LiuliPolicy:
    """Scripted policy recording public decision contexts and choices."""

    def __init__(
        self,
        *,
        accept: bool = True,
        target_index: int = 0,
        discard_index: int = 0,
    ) -> None:
        self.accept = accept
        self.target_index = target_index
        self.discard_index = discard_index

    def __call__(
        self,
        _observation: Observation,
        request: DecisionRequest,
        view: ChoiceView,
    ) -> Selection:
        reason = request.context.reason
        if reason == f"{LIULI}/activate" and view.kind == "options":
            return pick(view.options[0 if self.accept else 1].handle)
        if reason in {f"{LIULI}/target", f"{LIULI}/discard"} and view.kind == "subset":
            index = self.target_index if reason.endswith("/target") else self.discard_index
            return Selection(
                "list",
                items=(pick(view.options[min(index, len(view.options) - 1)].handle),),
            )
        if view.kind == "optional":
            return Selection("none")
        return first_option(view)


@dataclass(frozen=True, slots=True)
class LiuliObservation:
    scenario: str
    opened_targets: tuple[int, ...]
    source_targets: tuple[int, ...]
    outcome_targets: tuple[int, ...]
    statuses: tuple[str, ...]
    effect_targets: tuple[tuple[int, int], ...]
    becoming: tuple[tuple[int, int], ...]
    after_targets: tuple[int, ...]
    transfers: tuple[tuple[int, int, int, int, int, tuple[int, ...]], ...]
    card_use_ids: tuple[int, ...]
    liuli_decisions: tuple[str, ...]
    liuli_invocations: tuple[str, ...]
    healths: tuple[int, ...]
    cost_moved: bool
    cost_still_held: bool
    invariants_clean: bool


_EXPECTED: dict[str, dict[str, Any]] = {
    "transfer_out_of_user_range": {
        "source_targets": (2,),
        "outcome_targets": (3,),
        "statuses": ("damaged",),
        "effect_targets": ((3, 0),),
        "becoming": ((2, 1), (3, 2)),
        "after_targets": (3,),
        "transfers": ((2, 3, 1, 2, 1, (3,)),),
        "liuli_decisions": (
            "standard.liuli/activate",
            "standard.liuli/target",
            "standard.liuli/discard",
        ),
        "liuli_invocations": (
            "opportunity",
            "started",
            "committed",
            "completed",
        ),
        "healths": (4, 4, 3, 4),
        "cost_moved": True,
    },
    "decline_keeps_target": {
        "source_targets": (2,),
        "outcome_targets": (2,),
        "statuses": ("damaged",),
        "effect_targets": ((2, 0),),
        "becoming": ((2, 1),),
        "after_targets": (2,),
        "transfers": (),
        "liuli_decisions": ("standard.liuli/activate",),
        "liuli_invocations": (
            "opportunity",
            "started",
            "declined",
            "completed",
        ),
        "healths": (4, 3, 4, 4),
        "cost_moved": False,
    },
    "no_cost_card_skips": {
        "source_targets": (2,),
        "outcome_targets": (2,),
        "statuses": ("damaged",),
        "effect_targets": ((2, 0),),
        "becoming": ((2, 1),),
        "after_targets": (2,),
        "transfers": (),
        "liuli_decisions": (),
        "liuli_invocations": ("opportunity", "started", "completed"),
        "healths": (4, 3, 4, 4),
        "cost_moved": False,
    },
    "no_in_range_candidate_skips": {
        "source_targets": (2,),
        "outcome_targets": (2,),
        "statuses": ("damaged",),
        "effect_targets": ((2, 0),),
        "becoming": ((2, 1),),
        "after_targets": (2,),
        "transfers": (),
        "liuli_decisions": (),
        "liuli_invocations": ("opportunity", "started", "completed"),
        "healths": (4, 3),
        "cost_moved": False,
    },
    "multi_duplicate_new_first": {
        "source_targets": (2, 3),
        "outcome_targets": (3, 3),
        "statuses": ("damaged", "damaged"),
        "effect_targets": ((3, 0), (3, 1)),
        "becoming": ((2, 1), (3, 3), (3, 2)),
        "after_targets": (3, 3),
        "transfers": ((2, 3, 1, 3, 1, (3, 3)),),
        "liuli_decisions": (
            "standard.liuli/activate",
            "standard.liuli/target",
            "standard.liuli/discard",
        ),
        "liuli_invocations": (
            "opportunity",
            "started",
            "committed",
            "completed",
        ),
        "healths": (4, 4, 2, 4),
        "cost_moved": True,
    },
    "multi_duplicate_old_first": {
        "source_targets": (2, 3),
        "outcome_targets": (2, 2),
        "statuses": ("damaged", "damaged"),
        "effect_targets": ((2, 0), (2, 1)),
        "becoming": ((2, 1), (3, 2), (2, 3)),
        "after_targets": (2, 2),
        "transfers": ((3, 2, 2, 3, 1, (2, 2)),),
        "liuli_decisions": (
            "standard.liuli/activate",
            "standard.liuli/target",
            "standard.liuli/discard",
        ),
        "liuli_invocations": (
            "opportunity",
            "started",
            "committed",
            "completed",
        ),
        "healths": (4, 2, 4, 4),
        "cost_moved": True,
    },
    "silver_lion_cost_recovers_before_transfer": {
        "source_targets": (2,),
        "outcome_targets": (3,),
        "statuses": ("damaged",),
        "effect_targets": ((3, 0),),
        "becoming": ((2, 1), (3, 2)),
        "after_targets": (3,),
        "transfers": ((2, 3, 1, 2, 1, (3,)),),
        "liuli_decisions": (
            "standard.liuli/activate",
            "standard.liuli/target",
            "standard.liuli/discard",
        ),
        "liuli_invocations": (
            "opportunity",
            "started",
            "committed",
            "completed",
        ),
        "healths": (4, 3, 3, 4),
        "cost_moved": True,
    },
    "other_holder_with_liuli_transfers": {
        "source_targets": (4,),
        "outcome_targets": (3,),
        "statuses": ("damaged",),
        "effect_targets": ((3, 0),),
        "becoming": ((4, 1), (3, 2)),
        "after_targets": (3,),
        "transfers": ((4, 3, 1, 2, 1, (3,)),),
        "liuli_decisions": (
            "standard.liuli/activate",
            "standard.liuli/target",
            "standard.liuli/discard",
        ),
        "liuli_invocations": (
            "opportunity",
            "started",
            "committed",
            "completed",
        ),
        "healths": (4, 4, 3, 4),
        "cost_moved": True,
    },
}


def _rule_violations(observation: LiuliObservation) -> set[str]:
    expected = _EXPECTED.get(observation.scenario)
    if expected is None:
        return {"L0_SCENARIO"}
    violations: set[str] = set()
    if observation.opened_targets != expected["source_targets"]:
        violations.add("L1_OPENED_TARGETS")
    if observation.source_targets != expected["source_targets"]:
        violations.add("L2_COMMITTED_USE_TARGETS")
    if observation.outcome_targets != expected["outcome_targets"]:
        violations.add("L3_OUTCOME_TARGETS")
    if observation.statuses != expected["statuses"]:
        violations.add("L4_OUTCOME_STATUSES")
    if observation.effect_targets != expected["effect_targets"]:
        violations.add("L5_EFFECT_TARGETS")
    if observation.becoming != expected["becoming"]:
        violations.add("L6_BECOMING_SEQUENCE")
    if observation.after_targets != expected["after_targets"]:
        violations.add("L7_AFTER_TARGET_ORDER")
    if observation.transfers != expected["transfers"]:
        violations.add("L8_TRANSFERS")
    if observation.card_use_ids != (1,):
        violations.add("L9_USE_ID")
    if observation.liuli_decisions != expected["liuli_decisions"]:
        violations.add("L10_DECISIONS")
    if observation.liuli_invocations != expected["liuli_invocations"]:
        violations.add("L11_INVOCATIONS")
    if observation.healths != expected["healths"]:
        violations.add("L12_HEALTH")
    if observation.cost_moved != expected["cost_moved"]:
        violations.add("L13_COST_MOVED")
    if observation.cost_moved and observation.cost_still_held:
        violations.add("L14_COST_DUPLICATED")
    if not observation.invariants_clean:
        violations.add("L15_INVARIANTS")
    return violations


def _equip(runtime: Any, player: PlayerId, name: str) -> CardId:
    state = runtime.state
    deck = set(state.cards_in(ZoneRef(ZoneKind.DECK)))
    card = next(card.id for card in state.cards.values() if card.id in deck and card.name == name)
    state.move_cards((card,), ZoneRef(ZoneKind.EQUIPMENT, player))
    return card


def _run_scenario(scenario: str) -> LiuliObservation:
    seats: tuple[int, ...]
    hands: dict[int, tuple[str, ...]]
    if scenario == "no_in_range_candidate_skips":
        seats = (1, 2)
        hands = {1: ("杀",), 2: ("桃",)}
    elif scenario == "multi_duplicate_new_first":
        seats = (1, 2, 3, 4)
        hands = {1: ("杀",), 2: ("桃",)}
    elif scenario == "multi_duplicate_old_first":
        seats = (1, 2, 3, 4)
        hands = {1: ("杀",), 3: ("桃",)}
    elif scenario == "silver_lion_cost_recovers_before_transfer":
        seats = (1, 2, 3, 4)
        hands = {1: ("杀",)}
    elif scenario == "other_holder_with_liuli_transfers":
        seats = (1, 2, 3, 4)
        hands = {1: ("杀",), 4: ("桃",)}
    elif scenario == "no_cost_card_skips":
        seats = (1, 2, 3, 4)
        hands = {1: ("杀",)}
    else:
        seats = (1, 2, 3, 4)
        hands = {1: ("杀",), 2: ("桃",)}

    accept = scenario != "decline_keeps_target"
    policy = _LiuliPolicy(accept=accept)
    runtime, basic, recorder, hand_ids = _runtime(
        hands,
        seats=seats,
        policies={player: ScriptedPolicy(policy) for player in map(PlayerId, seats)},
        triggers=_book(DaQiao, ZhugeLiang),
    )
    state = runtime.state
    cost_card: CardId | None = None
    user = P1
    targets: tuple[PlayerId, ...] = (P2,)
    if scenario == "silver_lion_cost_recovers_before_transfer":
        state.players[P2].health = 2
        cost_card = _equip(runtime, P2, "白银狮子")
        state.players[P2].skills.append(SkillGrant(1, LIULI))
    elif scenario == "other_holder_with_liuli_transfers":
        user, targets = P1, (P4,)
        cost_card = hand_ids[4][0]
        state.players[P4].skills.append(SkillGrant(1, LIULI))
    elif scenario in {"multi_duplicate_new_first", "multi_duplicate_old_first"}:
        _equip(runtime, P1, "方天画戟")
        targets = (P2, P3)
        if scenario == "multi_duplicate_new_first":
            state.players[P2].skills.append(SkillGrant(1, LIULI))
            cost_card = hand_ids[2][0]
        else:
            state.players[P3].skills.append(SkillGrant(1, LIULI))
            cost_card = hand_ids[3][0]
    elif scenario == "no_cost_card_skips":
        state.players[P2].skills.append(SkillGrant(1, LIULI))
    elif scenario in {"no_in_range_candidate_skips", "decline_keeps_target"}:
        state.players[P2].skills.append(SkillGrant(1, LIULI))
        cost_card = hand_ids[2][0]
    else:
        state.players[P2].skills.append(SkillGrant(1, LIULI))
        cost_card = hand_ids[2][0]
    enter_play(runtime, 1, 1)

    execution = drive(
        runtime,
        use_card(
            basic,
            UseCardRequest(
                user=user,
                name="杀",
                materials=(hand_ids[1][0],),
                targets=targets,
                reason="test/liuli-scenario",
            ),
        ),
    )
    outcome = execution.outcome
    if isinstance(outcome, MultiTargetSlashOutcome):
        statuses = tuple(result.status.value for result in outcome.results)
        outcome_targets = tuple(int(target) for target in outcome.targets)
    else:
        statuses = (outcome.status.value,)
        outcome_targets = tuple(int(target) for target in outcome.targets)
    ordered = recorder.ordered()
    events = tuple(record for record in ordered if isinstance(record, EventRecord))
    use_id = int(execution.use.id)
    opened = next(
        event
        for event in events
        if event.timing == "card_use.opened" and event.payload["card_use"] == use_id
    )
    opened_targets = tuple(int(target) for target in opened.payload["targets"])
    becoming = tuple(
        (int(event.payload["target"]), int(event.payload["target_entry"]))
        for event in events
        if event.timing == "card.target_becoming" and event.payload["card_use"] == use_id
    )
    after_targets = tuple(
        int(event.payload["target"])
        for event in events
        if event.timing == "card.target" and event.payload.get("card_use") == use_id
    )
    transfers = tuple(
        (
            int(event.payload["from_target"]),
            int(event.payload["to_target"]),
            int(event.payload["from_entry"]),
            int(event.payload["to_entry"]),
            1 if event.payload.get("discard") is not None else 0,
            tuple(int(target) for target in event.payload["order"]),
        )
        for event in events
        if event.timing == "card.target_transferred" and event.payload["card_use"] == use_id
    )
    decisions = tuple(
        record.context
        for record in ordered
        if isinstance(record, DecisionRecord) and record.context.startswith(str(LIULI))
    )
    invocations = tuple(
        str(record.status)
        for record in ordered
        if isinstance(record, InvocationRecord) and record.skill == LIULI
    )
    cost_moved = cost_card is not None and cost_card in state.cards_in(DISCARD)
    cost_still_held = cost_card is not None and (
        cost_card in state.hand(P2)
        or cost_card in state.cards_in(ZoneRef(ZoneKind.EQUIPMENT, P2))
        or (scenario == "other_holder_with_liuli_transfers" and cost_card in state.hand(P4))
    )
    effects = tuple((int(effect.target), effect.order) for effect in execution.effects)
    return LiuliObservation(
        scenario=scenario,
        opened_targets=opened_targets,
        source_targets=tuple(int(target) for target in execution.use.targets),
        outcome_targets=outcome_targets,
        statuses=statuses,
        effect_targets=effects,
        becoming=becoming,
        after_targets=after_targets,
        transfers=transfers,
        card_use_ids=tuple(
            int(event.payload["card_use"])
            for event in events
            if event.timing == "card_use.opened" and event.payload["card_use"] == use_id
        ),
        liuli_decisions=decisions,
        liuli_invocations=invocations,
        healths=tuple(
            state.players[PlayerId(seat)].health
            for seat in range(1, (2 if scenario == "no_in_range_candidate_skips" else 4) + 1)
        ),
        cost_moved=cost_moved,
        cost_still_held=cost_still_held,
        invariants_clean=not state.invariant_violations(),
    )


def test_liuli_production_scenarios_match_source_oracle() -> None:
    for scenario in _EXPECTED:
        observation = _run_scenario(scenario)
        assert _rule_violations(observation) == set(), (scenario, observation)


def test_liuli_oracle_rejects_counterfactual_mutations() -> None:
    valid = _run_scenario("transfer_out_of_user_range")
    assert "L1_OPENED_TARGETS" in _rule_violations(replace(valid, opened_targets=(3,)))
    assert "L2_COMMITTED_USE_TARGETS" in _rule_violations(replace(valid, source_targets=(3,)))
    assert "L3_OUTCOME_TARGETS" in _rule_violations(replace(valid, outcome_targets=(2,)))
    assert "L4_OUTCOME_STATUSES" in _rule_violations(replace(valid, statuses=("evaded",)))
    assert "L5_EFFECT_TARGETS" in _rule_violations(replace(valid, effect_targets=((2, 0),)))
    assert "L6_BECOMING_SEQUENCE" in _rule_violations(replace(valid, becoming=((2, 1),)))
    assert "L7_AFTER_TARGET_ORDER" in _rule_violations(replace(valid, after_targets=(2,)))
    assert "L8_TRANSFERS" in _rule_violations(replace(valid, transfers=()))
    assert "L10_DECISIONS" in _rule_violations(
        replace(valid, liuli_decisions=("standard.liuli/activate",))
    )
    assert "L11_INVOCATIONS" in _rule_violations(
        replace(valid, liuli_invocations=("opportunity", "started"))
    )
    assert "L12_HEALTH" in _rule_violations(replace(valid, healths=(4, 4, 4, 4)))
    assert "L13_COST_MOVED" in _rule_violations(replace(valid, cost_moved=False))
    assert "L14_COST_DUPLICATED" in _rule_violations(replace(valid, cost_still_held=True))
    assert "L15_INVARIANTS" in _rule_violations(replace(valid, invariants_clean=False))


def test_liuli_respects_live_non_distance_target_prohibition() -> None:
    runtime, basic, recorder, hand_ids = _runtime(
        {1: ("杀",), 2: ("桃",)},
        seats=(1, 2, 3, 4),
        policies={player: ScriptedPolicy(_LiuliPolicy()) for player in (P1, P2, P3, P4)},
        triggers=_book(DaQiao, ZhugeLiang),
    )
    state = runtime.state
    state.players[P2].skills.append(SkillGrant(1, LIULI))
    state.players[P3].skills.append(SkillGrant(1, KONGCHENG))
    # P3 is at distance one from P2 but has no hand, so 空城 forbids it as a
    # target; P4 is distance two from P2 and outside its attack range.
    enter_play(runtime, 1, 1)
    execution = drive(
        runtime,
        use_card(
            basic,
            UseCardRequest(
                user=P1,
                name="杀",
                materials=(hand_ids[1][0],),
                targets=(P2,),
                reason="test/liuli-kongcheng",
            ),
        ),
    )
    assert execution.outcome.targets == (P2,)
    assert state.players[P2].health == 3
    assert state.hand(P2) == tuple(hand_ids[2])
    assert not [
        record
        for record in recorder.records
        if isinstance(record, DecisionRecord) and record.context.startswith(str(LIULI))
    ]
    assert state.hand(P2) == tuple(hand_ids[2])

    # Giving P3 a card removes the live 空城 prohibition and offers P3 alone.
    runtime2, basic2, _recorder2, hand_ids2 = _runtime(
        {1: ("杀",), 2: ("桃",), 3: ("桃",)},
        seats=(1, 2, 3, 4),
        policies={player: ScriptedPolicy(_LiuliPolicy()) for player in (P1, P2, P3, P4)},
        triggers=_book(DaQiao, ZhugeLiang),
    )
    state2 = runtime2.state
    state2.players[P2].skills.append(SkillGrant(1, LIULI))
    state2.players[P3].skills.append(SkillGrant(1, KONGCHENG))
    enter_play(runtime2, 1, 1)
    execution2 = drive(
        runtime2,
        use_card(
            basic2,
            UseCardRequest(
                user=P1,
                name="杀",
                materials=(hand_ids2[1][0],),
                targets=(P2,),
                reason="test/liuli-kongcheng-open",
            ),
        ),
    )
    assert execution2.outcome.targets == (P3,)
    assert state2.players[P3].health == 3
    assert state2.players[P2].health == 4


def test_liuli_requires_live_grant_on_the_becoming_target() -> None:
    runtime, basic, recorder, hand_ids = _runtime(
        {1: ("杀",), 2: ("桃",), 4: ("桃",)},
        seats=(1, 2, 3, 4),
        policies={player: ScriptedPolicy(_LiuliPolicy()) for player in (P1, P2, P3, P4)},
        triggers=_book(DaQiao),
    )
    state = runtime.state
    # Granting 流离 to another player does not make it available to P2.
    state.players[P4].skills.append(SkillGrant(1, LIULI))
    enter_play(runtime, 1, 1)
    execution = drive(
        runtime,
        use_card(
            basic,
            UseCardRequest(
                user=P1,
                name="杀",
                materials=(hand_ids[1][0],),
                targets=(P2,),
                reason="test/liuli-wrong-holder",
            ),
        ),
    )
    assert execution.outcome.targets == (P2,)
    assert state.players[P2].health == 3
    assert state.hand(P2) == tuple(hand_ids[2])
    assert not [
        record
        for record in recorder.records
        if isinstance(record, DecisionRecord) and record.context.startswith(str(LIULI))
    ]

    runtime2, basic2, recorder2, hand_ids2 = _runtime(
        {1: ("杀",), 2: ("桃",)},
        seats=(1, 2, 3, 4),
        policies={player: ScriptedPolicy(_LiuliPolicy()) for player in (P1, P2, P3, P4)},
        triggers=_book(DaQiao),
    )
    state2 = runtime2.state
    state2.players[P2].skills.append(SkillGrant(1, LIULI))
    state2.players[P2].skills.clear()
    enter_play(runtime2, 1, 1)
    execution2 = drive(
        runtime2,
        use_card(
            basic2,
            UseCardRequest(
                user=P1,
                name="杀",
                materials=(hand_ids2[1][0],),
                targets=(P2,),
                reason="test/liuli-revoked",
            ),
        ),
    )
    assert execution2.outcome.targets == (P2,)
    assert state2.players[P2].health == 3
    assert not [
        record
        for record in recorder2.records
        if isinstance(record, EventRecord) and record.timing == "card.target_becoming"
    ]


def test_daqiao_full_reference_class_metadata_and_grants() -> None:
    compiled = DaQiao.compile()
    definition = compiled.definition
    assert (definition.id, definition.name, definition.faction) == (
        "standard.da_qiao",
        "大乔",
        "吴",
    )
    assert definition.gender == "female" and definition.max_health == 3
    assert definition.skills == (GUOSE, LIULI)
    assert definition.initial_skills == (GUOSE, LIULI)
    assert [skill.display_name for skill in compiled.skills] == ["国色", "流离"]
    assert [skill.tags for skill in compiled.skills] == [frozenset(), frozenset()]
    assert compiled.skills[1].triggers[0].timing == "card.target_becoming"


def test_liuli_root_context_cannot_invoke_transfer_action() -> None:
    runtime, _basic, _recorder, _hand_ids = _runtime(
        {},
        seats=(1, 2, 3, 4),
        triggers=_book(DaQiao),
    )
    before = runtime.state.snapshot()

    from sgs.rules.domain import TransferCardTarget

    with pytest.raises(RuleViolation, match="active skill invocation"):
        drive(
            runtime,
            TransferCardTarget(
                actor=P2,
                card_use=CardUseId(1),
                replacement=P3,
                reason="forged transfer",
            ).execute(RuleContext(runtime)),
        )
    assert runtime.state.snapshot() == before


def _probe_slash_target(owner: BoundPlayer, event: Any) -> bool:
    payload = getattr(event, "payload", None)
    return bool(
        owner.alive
        and isinstance(payload, dict)
        and payload.get("target") == int(owner.id)
        and payload.get("name") in {"杀", "火杀", "雷杀"}
    )


PROBE_OUT_OF_RANGE = SkillId("test.liuli-probe.out-of-range")
PROBE_UNOWNED_DISCARD = SkillId("test.liuli-probe.unowned-discard")
PROBE_WRONG_WINDOW = SkillId("test.liuli-probe.wrong-window")
PROBE_USER_REPLACEMENT = SkillId("test.liuli-probe.user-replacement")
PROBE_DOUBLE_TRANSFER = SkillId("test.liuli-probe.double-transfer")


class _OutOfRangeProbe(General):
    id = "test.liuli-probe.out-of-range.general"
    name = "流离越界探针"
    faction = "test"
    max_health = 4

    probe = Skill("越界转移", id=PROBE_OUT_OF_RANGE)

    @probe.trigger(CARD_TARGET_BECOMING.where(_probe_slash_target))
    async def bad_transfer(self: BoundPlayer, event: Any) -> None:
        await self.commit_skill()
        card_use = CardUseId(int(event.payload["card_use"]))
        await self.transfer_card_target(
            card_use,
            self.player(P4),
            discard=self.hand[0],
            within_attack_range=True,
            message="越界转移探针",
        )


class _UnownedDiscardProbe(General):
    id = "test.liuli-probe.unowned-discard.general"
    name = "流离弃牌探针"
    faction = "test"
    max_health = 4

    probe = Skill("无主代价", id=PROBE_UNOWNED_DISCARD)

    @probe.trigger(CARD_TARGET_BECOMING.where(_probe_slash_target))
    async def bad_transfer(self: BoundPlayer, event: Any) -> None:
        await self.commit_skill()
        card_use = CardUseId(int(event.payload["card_use"]))
        await self.transfer_card_target(
            card_use,
            self.player(P3),
            discard=CardId(999999),
            within_attack_range=True,
            message="无主代价探针",
        )


class _WrongWindowProbe(General):
    id = "test.liuli-probe.wrong-window.general"
    name = "流离时机探针"
    faction = "test"
    max_health = 4

    probe = Skill("过期窗口", id=PROBE_WRONG_WINDOW)

    @probe.trigger(CARD_TARGET.where(_probe_slash_target))
    async def bad_transfer(self: BoundPlayer, event: Any) -> None:
        await self.commit_skill()
        card_use = CardUseId(int(event.payload["card_use"]))
        await self.transfer_card_target(
            card_use,
            self.player(P3),
            discard=self.hand[0],
            within_attack_range=True,
            message="过期窗口探针",
        )


class _UserReplacementProbe(General):
    id = "test.liuli-probe.user-replacement.general"
    name = "流离转移给使用者探针"
    faction = "test"
    max_health = 4

    probe = Skill("转移给使用者", id=PROBE_USER_REPLACEMENT)

    @probe.trigger(CARD_TARGET_BECOMING.where(_probe_slash_target))
    async def bad_transfer(self: BoundPlayer, event: Any) -> None:
        await self.commit_skill()
        card_use = CardUseId(int(event.payload["card_use"]))
        await self.transfer_card_target(
            card_use,
            self.player(P1),
            discard=self.hand[0],
            within_attack_range=True,
            message="转移给使用者探针",
        )


class _DoubleTransferProbe(General):
    id = "test.liuli-probe.double-transfer.general"
    name = "流离重复转移探针"
    faction = "test"
    max_health = 4

    probe = Skill("重复转移", id=PROBE_DOUBLE_TRANSFER)

    @probe.trigger(CARD_TARGET_BECOMING.where(_probe_slash_target))
    async def bad_transfer(self: BoundPlayer, event: Any) -> None:
        await self.commit_skill()
        card_use = CardUseId(int(event.payload["card_use"]))
        await self.transfer_card_target(
            card_use,
            self.player(P3),
            within_attack_range=True,
            message="重复转移探针",
        )
        await self.transfer_card_target(
            card_use,
            self.player(P3),
            within_attack_range=True,
            message="重复转移探针",
        )


@pytest.mark.parametrize(
    ("probe", "skill_id", "pattern"),
    [
        (_OutOfRangeProbe, PROBE_OUT_OF_RANGE, "outside the target transfer actor"),
        (_UnownedDiscardProbe, PROBE_UNOWNED_DISCARD, "discard cost is no longer held"),
        (_WrongWindowProbe, PROBE_WRONG_WINDOW, "no open target-designation window"),
        (_UserReplacementProbe, PROBE_USER_REPLACEMENT, "cannot designate the Slash user"),
        (_DoubleTransferProbe, PROBE_DOUBLE_TRANSFER, "no longer in the live target list"),
    ],
)
def test_liuli_transfer_action_rejects_forged_or_stale_invocation(
    probe: type[General],
    skill_id: SkillId,
    pattern: str,
) -> None:
    runtime, basic, recorder, hand_ids = _runtime(
        {1: ("杀",), 2: ("桃",)},
        seats=(1, 2, 3, 4),
        triggers=_book(probe),
    )
    state = runtime.state
    state.players[P2].skills.append(SkillGrant(1, skill_id))
    enter_play(runtime, 1, 1)
    with pytest.raises(RuleViolation, match=pattern):
        drive(
            runtime,
            use_card(
                basic,
                UseCardRequest(
                    user=P1,
                    name="杀",
                    materials=(hand_ids[1][0],),
                    targets=(P2,),
                    reason="test/liuli-forged",
                ),
            ),
        )
    transferred = [
        record
        for record in recorder.ordered()
        if isinstance(record, EventRecord) and record.timing == "card.target_transferred"
    ]
    if probe is _DoubleTransferProbe:
        assert len(transferred) == 1
        assert basic.context.card_uses.current_targets(CardUseId(1)) == (P3,)
    else:
        assert transferred == []
        assert tuple(state.hand(P2)) == tuple(hand_ids[2])
    assert state.players[P2].health == 4
    assert state.players[P3].health == 4
