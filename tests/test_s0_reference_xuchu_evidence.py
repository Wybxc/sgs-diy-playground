"""Independent full-duty evidence for standard/標 许褚 裸衣.

The source expectations are derived from the selected ``bahamut-2018.3-16``
baseline: sn=124 lists standard/標 许褚 as Wei, male, max health 4 with the
single skill 裸衣; its standard/標 text makes the draw-phase rated-draw
reduction optional and, when accepted, adds one to damage caused this turn
by the owner's execution of a Slash or Duel effect. sn=110 defines the rated
draw count and sn=118 distinguishes the damage-causing card effect from
other sources. The oracle below uses only scenario inputs and observed trace
facts, not production helper results, and rejects counterfactual mutations.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from generals.xu_chu import LUOYI, XuChu
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, InvocationRecord, RuleEffectRecord
from sgs.rules.domain import DRAW_PHASE_BODY_EVENT, TURN_BEFORE_END_EVENT, RuleEffectEvent
from sgs.rules.domain.context_profiles import wrap_runtime_context
from sgs.rules.standard_military.basic import BasicCardRules
from sgs.rules.standard_military.phases import DRAW_PHASE, TurnPhaseRules
from sgs.rules.standard_military.tricks import TrickCardRules
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_s0_reference_general_evidence import (
    _book,
    _end_phase_rule_event,
    _runtime,
    _start_phase_event,
)

P1, P2 = PlayerId(1), PlayerId(2)
LUOYI_REASON = f"{LUOYI}/activate"
ACCEPT_DECISIONS = ("opportunity", "started", "committed", "completed")
DECLINE_DECISIONS = ("opportunity", "started", "declined", "completed")
LABELS = ("发动【裸衣】", "不发动")


class _LuoyiPolicy:
    def __init__(self, accept: bool) -> None:
        self.accept = accept
        self.labels: dict[str, tuple[str, ...]] = {}

    def __call__(
        self, _observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        if request.context.reason == LUOYI_REASON:
            assert view.kind == "options"
            labels = tuple(option.label for option in view.options)
            self.labels[request.context.reason] = labels
            return pick(view.options[0 if self.accept else 1].handle)
        if view.kind == "optional":
            return Selection("none")
        if view.kind in {"options", "subset"}:
            return pick(view.options[0].handle)
        raise AssertionError(f"unexpected decision {request.context.reason}")


def _effective_damage(outcome: Any) -> int:
    damage = getattr(outcome, "damage", None)
    return 0 if damage is None else int(damage.dealt)


@dataclass(frozen=True, slots=True)
class LuoyiObservation:
    scenario: str
    decision_reasons: tuple[str, ...]
    activation_labels: tuple[tuple[str, ...], ...]
    invocation_statuses: tuple[str, ...]
    effect_actions: tuple[tuple[str, str], ...]
    draw_count_seen: int
    cards_drawn: int
    damage_dealt: int
    target_health_after: int
    invariants_clean: bool


_SLASH_FACES = ("杀", "火杀", "雷杀")
_EXPECTED: dict[str, dict[str, Any]] = {
    "accepted_draw": {
        "statuses": ACCEPT_DECISIONS,
        "effects": (
            ("numeric_modifier", "applied"),
            ("damage_rule", "applied"),
            ("numeric_modifier", "revoked"),
        ),
        "draw_count": 1,
        "drawn": 1,
        "damage": 0,
        "target_health": 4,
    },
    "declined_draw": {
        "statuses": DECLINE_DECISIONS,
        "effects": (),
        "draw_count": 2,
        "drawn": 2,
        "damage": 0,
        "target_health": 4,
    },
    **{
        f"accepted_{face}": {
            "statuses": ACCEPT_DECISIONS,
            "effects": (
                ("numeric_modifier", "applied"),
                ("damage_rule", "applied"),
                ("numeric_modifier", "revoked"),
            ),
            "draw_count": 1,
            "drawn": 1,
            "damage": 2,
            "target_health": 2,
        }
        for face in _SLASH_FACES
    },
    "declined_slash": {
        "statuses": DECLINE_DECISIONS,
        "effects": (),
        "draw_count": 2,
        "drawn": 2,
        "damage": 1,
        "target_health": 3,
    },
    "accepted_duel": {
        "statuses": ACCEPT_DECISIONS,
        "effects": (
            ("numeric_modifier", "applied"),
            ("damage_rule", "applied"),
            ("numeric_modifier", "revoked"),
        ),
        "draw_count": 1,
        "drawn": 1,
        "damage": 2,
        "target_health": 2,
    },
    "accepted_savage": {
        "statuses": ACCEPT_DECISIONS,
        "effects": (
            ("numeric_modifier", "applied"),
            ("damage_rule", "applied"),
            ("numeric_modifier", "revoked"),
        ),
        "draw_count": 1,
        "drawn": 1,
        "damage": 1,
        "target_health": 3,
    },
    "accepted_opponent_slash": {
        "statuses": ACCEPT_DECISIONS,
        "effects": (
            ("numeric_modifier", "applied"),
            ("damage_rule", "applied"),
            ("numeric_modifier", "revoked"),
        ),
        "draw_count": 1,
        "drawn": 1,
        "damage": 1,
        "target_health": 3,
    },
    "accepted_turn_ended_slash": {
        "statuses": ACCEPT_DECISIONS,
        "effects": (
            ("numeric_modifier", "applied"),
            ("damage_rule", "applied"),
            ("numeric_modifier", "revoked"),
            ("damage_rule", "revoked"),
        ),
        "draw_count": 1,
        "drawn": 1,
        "damage": 1,
        "target_health": 3,
    },
    "accepted_revoked_grant_slash": {
        "statuses": ACCEPT_DECISIONS,
        "effects": (
            ("numeric_modifier", "applied"),
            ("damage_rule", "applied"),
            ("numeric_modifier", "revoked"),
        ),
        "draw_count": 1,
        "drawn": 1,
        "damage": 2,
        "target_health": 2,
    },
}


def _oracle_violations(observation: LuoyiObservation) -> set[str]:
    expected = _EXPECTED.get(observation.scenario)
    if expected is None:
        return {"L0_UNKNOWN_SCENARIO"}
    violations: set[str] = set()
    if observation.decision_reasons != (LUOYI_REASON,):
        violations.add("L1_DECISION_SCOPE")
    if observation.activation_labels != (LABELS,):
        violations.add("L2_DECISION_LABELS")
    if observation.invocation_statuses != expected["statuses"]:
        violations.add("L3_INVOCATION")
    if observation.effect_actions != expected["effects"]:
        violations.add("L4_EFFECT_LIFECYCLE")
    if observation.draw_count_seen != expected["draw_count"]:
        violations.add("L5_DRAW_COUNT")
    if observation.cards_drawn != expected["drawn"]:
        violations.add("L6_ACTUAL_DRAW")
    if observation.damage_dealt != expected["damage"]:
        violations.add("L7_DAMAGE")
    if observation.target_health_after != expected["target_health"]:
        violations.add("L8_TARGET_HEALTH")
    if not observation.invariants_clean:
        violations.add("L9_INVARIANTS")
    return violations


def _run_scenario(scenario: str) -> LuoyiObservation:
    accept = not scenario.startswith("declined")
    policy = _LuoyiPolicy(accept)
    face = scenario.removeprefix("accepted_")
    if scenario in {"accepted_draw", "declined_draw"}:
        hand1: tuple[str, ...] = ()
        hand2: tuple[str, ...] = ()
    elif face in _SLASH_FACES or scenario == "declined_slash":
        hand1 = ("杀" if scenario == "declined_slash" else face,)
        hand2 = ()
    elif scenario in {"accepted_duel", "accepted_savage"}:
        hand1 = ("决斗" if scenario == "accepted_duel" else "南蛮入侵",)
        hand2 = ()
    elif scenario == "accepted_opponent_slash":
        hand1 = ()
        hand2 = ("杀",)
    elif scenario in {"accepted_turn_ended_slash", "accepted_revoked_grant_slash"}:
        hand1 = ("杀",)
        hand2 = ()
    else:
        raise AssertionError(scenario)

    runtime, recorder, ids = _runtime(
        {1: hand1, 2: hand2},
        book=_book(XuChu),
        policy=ScriptedPolicy(policy),
    )
    state = runtime.state
    grant_instance = runtime.grant_skill(P1, LUOYI)
    rules = TurnPhaseRules(runtime)
    runtime.set_phase_context(1, P1, DRAW_PHASE)
    _start_phase_event(runtime, P1, DRAW_PHASE, timing=DRAW_PHASE_BODY_EVENT)
    count_before = rules.context.queries.draw_count(P1)
    draw_outcome = drive(runtime, rules.resolve_draw_phase(P1))
    _end_phase_rule_event(runtime, P1)

    damage = 0
    target = P2
    if scenario in {"accepted_draw", "declined_draw"}:
        pass
    elif scenario == "declined_slash" or face in _SLASH_FACES:
        enter_play(runtime, 1, 1)
        outcome = drive(runtime, BasicCardRules(runtime).use_slash(P1, ids[1][0], P2))
        damage = _effective_damage(outcome)
    elif scenario == "accepted_duel":
        enter_play(runtime, 1, 1)
        outcome = drive(runtime, TrickCardRules(runtime).use_duel(P1, ids[1][0], P2))
        damage = _effective_damage(outcome)
    elif scenario == "accepted_savage":
        enter_play(runtime, 1, 1)
        outcome = drive(runtime, TrickCardRules(runtime).use_savage(P1, ids[1][0]))
        damage = sum(
            int(result.damage.dealt) for result in outcome.results if result.damage is not None
        )
    elif scenario == "accepted_opponent_slash":
        enter_play(runtime, 2, 1)
        outcome = drive(runtime, BasicCardRules(runtime).use_slash(P2, ids[2][0], P1))
        damage = _effective_damage(outcome)
        target = P1
    elif scenario == "accepted_turn_ended_slash":
        drive(
            runtime,
            wrap_runtime_context(runtime).signal_rule_event(
                RuleEffectEvent(TURN_BEFORE_END_EVENT, subject=P1)
            ),
        )
        enter_play(runtime, 1, 2)
        outcome = drive(runtime, BasicCardRules(runtime).use_slash(P1, ids[1][0], P2))
        damage = _effective_damage(outcome)
    elif scenario == "accepted_revoked_grant_slash":
        drive(runtime, runtime.revoke_skill_effect(P1, grant_instance, reason="lose after draw"))
        assert state.grant_of(P1, grant_instance) is None
        enter_play(runtime, 1, 1)
        outcome = drive(runtime, BasicCardRules(runtime).use_slash(P1, ids[1][0], P2))
        damage = _effective_damage(outcome)
    else:
        raise AssertionError(scenario)

    decisions = [
        record
        for record in recorder.records
        if isinstance(record, DecisionRecord)
        and record.source_skill is not None
        and str(record.source_skill) == str(LUOYI)
    ]
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == LUOYI
    ]
    effects = [
        record
        for record in recorder.records
        if isinstance(record, RuleEffectRecord) and "skill:standard.luoyi" in record.source
    ]
    return LuoyiObservation(
        scenario=scenario,
        decision_reasons=tuple(record.context for record in decisions),
        activation_labels=tuple(policy.labels.values()),
        invocation_statuses=tuple(record.status for record in invocations),
        effect_actions=tuple((record.modifier_kind, record.action) for record in effects),
        draw_count_seen=count_before,
        cards_drawn=len(draw_outcome.drawn),
        damage_dealt=damage,
        target_health_after=state.players[target].health,
        invariants_clean=not state.invariant_violations(),
    )


def test_xuchu_luoyi_production_scenarios_match_source_oracle() -> None:
    for scenario in _EXPECTED:
        observation = _run_scenario(scenario)
        assert _oracle_violations(observation) == set(), (scenario, observation)


def test_xuchu_luoyi_oracle_rejects_counterfactual_mutations() -> None:
    valid = _run_scenario("accepted_杀")
    assert "L1_DECISION_SCOPE" in _oracle_violations(replace(valid, decision_reasons=("wrong",)))
    assert "L2_DECISION_LABELS" in _oracle_violations(
        replace(valid, activation_labels=(("接受", "拒绝"),))
    )
    assert "L3_INVOCATION" in _oracle_violations(
        replace(valid, invocation_statuses=DECLINE_DECISIONS)
    )
    assert "L4_EFFECT_LIFECYCLE" in _oracle_violations(
        replace(valid, effect_actions=(("damage_rule", "applied"),))
    )
    assert "L5_DRAW_COUNT" in _oracle_violations(replace(valid, draw_count_seen=2))
    assert "L6_ACTUAL_DRAW" in _oracle_violations(replace(valid, cards_drawn=2))
    assert "L7_DAMAGE" in _oracle_violations(replace(valid, damage_dealt=1))
    assert "L8_TARGET_HEALTH" in _oracle_violations(replace(valid, target_health_after=3))
    assert "L9_INVARIANTS" in _oracle_violations(replace(valid, invariants_clean=False))


def test_xuchu_definition_matches_selected_standard_baseline() -> None:
    compiled = XuChu.compile()
    definition = compiled.definition
    assert (definition.id, definition.name, definition.faction) == (
        "standard.xu_chu",
        "许褚",
        "魏",
    )
    assert definition.gender == "male" and definition.max_health == 4
    assert definition.skills == (LUOYI,)
    assert definition.initial_skills == (LUOYI,)
    assert len(compiled.skills) == 1
    skill = compiled.skills[0]
    assert (skill.display_name, skill.tags) == ("裸衣", frozenset())
    assert len(skill.triggers) == 1 and skill.triggers[0].timing == DRAW_PHASE_BODY_EVENT
    assert not skill.modifiers and not skill.active and not skill.view_as
