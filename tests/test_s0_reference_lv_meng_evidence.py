"""Independent full-duty evidence for standard/標 吕蒙 克己 and the full general.

Source: bahamut-2018.3-16 sn=126 standard/標 吕蒙 (Wu, male, maximum health
4) declares 克己: before the discard phase starts, if the owner has not used
or played a Slash during the play phase, the owner may skip that discard
phase. sn=115 places triggered skills at the before-start and start phase
timings; sn=121 treats 杀, 火杀 and 雷杀 as 【杀】; sn=120 notes [35] treats a
used/played logical Slash uniformly, including converted cards. The oracle
below derives decisions, phase boundaries, hand-size effects and turn
boundaries from those clauses and scenario inputs.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from generals.guan_yu import WUSHENG, GuanYu
from generals.lv_meng import KE_JI, LvMeng
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, SkillTag
from sgs.rules.standard_military.loop import (
    PHASE_SKIPPED_EVENT,
    PLAY_ACTION_REASON,
    TURN_END_EVENT,
    run_game,
)
from sgs.rules.standard_military.phases import (
    DISCARD_PHASE,
    TURN_PHASES,
)
from tests.helpers import ScriptedPolicy, drive
from tests.test_s0_reference_general_evidence import _book
from tests.test_standard_military_basic_rules import _runtime

P1, P2 = PlayerId(1), PlayerId(2)
DECK = ZoneRef(ZoneKind.DECK)
DISCARD = ZoneRef(ZoneKind.DISCARD)
KEJI_REASON = f"{KE_JI}/activate"
KEJI_LABELS = ("发动【克己】", "不发动")
ACCEPT = ("opportunity", "started", "committed", "completed")
DECLINE = ("opportunity", "started", "declined", "completed")
PLAY_REASON = PLAY_ACTION_REASON
DUEL_REASON = "standard_military.tricks/duel_slash"
DISCARD_REASON = "standard_military.phases/discard_choice"


class _KejiPolicy:
    def __init__(
        self,
        *,
        player: PlayerId,
        accept_keji: bool = True,
        play_choice: str | None = None,
        play_choice_turns: tuple[int, ...] = (),
        answer_duel: bool = False,
    ) -> None:
        self.player = player
        self.accept_keji = accept_keji
        self.play_choice = play_choice
        self.play_choice_turns = set(play_choice_turns)
        self.answer_duel = answer_duel
        self.play_decisions = 0
        self.keji_labels: list[tuple[str, ...]] = []
        self.reasons: list[str] = []

    def __call__(
        self, _observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        reason = request.context.reason
        self.reasons.append(reason)
        if reason == PLAY_REASON:
            self.play_decisions += 1
            if self.play_choice is not None and (
                not self.play_choice_turns or self.play_decisions in self.play_choice_turns
            ):
                matches = [
                    option
                    for option in view.options
                    if self.play_choice in option.label and option.label != "结束出牌"
                ]
                if matches:
                    return pick(matches[0].handle)
            ending = next(option for option in view.options if option.label == "结束出牌")
            return pick(ending.handle)
        if reason == KEJI_REASON:
            labels = tuple(option.label for option in view.options)
            self.keji_labels.append(labels)
            return pick(view.options[0 if self.accept_keji else 1].handle)
        if reason == DUEL_REASON and self.answer_duel:
            options_view = view.children[0] if view.kind == "optional" else view
            matches = [option for option in options_view.options if option.label.startswith("打出")]
            if matches:
                selected = pick(matches[0].handle)
                if view.kind == "optional":
                    return Selection("some", items=(selected,))
                return selected
        if reason == DISCARD_REASON:
            chosen = getattr(view, "minimum", 0)
            return Selection(
                "list",
                items=tuple(pick(option.handle) for option in view.options[:chosen]),
            )
        if view.kind == "optional":
            return Selection("none")
        if view.kind == "options":
            return pick(view.options[0].handle)
        if view.kind == "subset":
            return Selection(
                "list",
                items=tuple(
                    pick(option.handle)
                    for option in view.options[: max(0, getattr(view, "minimum", 0))]
                ),
            )
        return pick(view.options[0].handle)


@dataclass(frozen=True, slots=True)
class KejiObservation:
    scenario: str
    keji_labels: tuple[tuple[str, ...], ...]
    invocation_statuses: tuple[tuple[str, ...], ...]
    before_start_discard_count: int
    discard_start_count: int
    discard_end_count: int
    discard_skipped_count: int
    discard_choice_count: int
    phases_played: int
    turns_started: int
    turn_ends: int
    p1_hand_after: int
    invariants_clean: bool


_SCENARIOS: dict[str, dict[str, Any]] = {
    "accepted_no_slash": {
        "hand": ("闪", "桃", "酒", "无中生有"),
        "health": 1,
        "grant": True,
        "accept": True,
        "max_phases": 5,
        "labels": (KEJI_LABELS,),
        "statuses": (ACCEPT,),
        "expected": {
            "before": 1,
            "discard_start": 0,
            "discard_end": 0,
            "skipped": 1,
            "choice": 0,
            "phases": 5,
            "turns": 1,
            "turn_ends": 1,
            "hand": 6,
        },
    },
    "declined_no_slash": {
        "hand": ("闪", "桃", "酒", "无中生有"),
        "health": 1,
        "grant": True,
        "accept": False,
        "max_phases": 6,
        "labels": (KEJI_LABELS,),
        "statuses": (DECLINE,),
        "expected": {
            "before": 1,
            "discard_start": 1,
            "discard_end": 1,
            "skipped": 0,
            "choice": 1,
            "phases": 6,
            "turns": 1,
            "turn_ends": 1,
            "hand": 1,
        },
    },
    "slash_used_normal": {
        "hand": ("杀", "闪", "桃", "酒"),
        "health": 1,
        "grant": True,
        "play_choice": "杀",
        "max_phases": 6,
        "labels": (),
        "statuses": (),
        "expected": {
            "before": 1,
            "discard_start": 1,
            "discard_end": 1,
            "skipped": 0,
            "choice": 1,
            "phases": 6,
            "turns": 1,
            "turn_ends": 1,
            "hand": 1,
        },
    },
    "slash_used_fire": {
        "hand": ("火杀", "闪", "桃", "酒"),
        "health": 1,
        "grant": True,
        "play_choice": "火杀",
        "max_phases": 6,
        "labels": (),
        "statuses": (),
        "expected": {
            "before": 1,
            "discard_start": 1,
            "discard_end": 1,
            "skipped": 0,
            "choice": 1,
            "phases": 6,
            "turns": 1,
            "turn_ends": 1,
            "hand": 1,
        },
    },
    "slash_used_thunder": {
        "hand": ("雷杀", "闪", "桃", "酒"),
        "health": 1,
        "grant": True,
        "play_choice": "雷杀",
        "max_phases": 6,
        "labels": (),
        "statuses": (),
        "expected": {
            "before": 1,
            "discard_start": 1,
            "discard_end": 1,
            "skipped": 0,
            "choice": 1,
            "phases": 6,
            "turns": 1,
            "turn_ends": 1,
            "hand": 1,
        },
    },
    "slash_used_converted_wusheng": {
        "hand": ("桃", "闪", "酒", "无中生有"),
        "health": 1,
        "grant": True,
        "extra_skill": WUSHENG,
        "play_choice": "武圣",
        "max_phases": 6,
        "labels": (),
        "statuses": (),
        "expected": {
            "before": 1,
            "discard_start": 1,
            "discard_end": 1,
            "skipped": 0,
            "choice": 1,
            "phases": 6,
            "turns": 1,
            "turn_ends": 1,
            "hand": 1,
        },
    },
    "slash_played_in_duel": {
        "hand": ("决斗", "杀", "闪", "桃", "酒"),
        "p2_hand": ("杀",),
        "health": 1,
        "grant": True,
        "play_choice": "决斗",
        "answer_duel": True,
        "p2_answer_duel": True,
        "max_phases": 6,
        "labels": (),
        "statuses": (),
        "expected": {
            "before": 1,
            "discard_start": 1,
            "discard_end": 1,
            "skipped": 0,
            "choice": 1,
            "phases": 6,
            "turns": 1,
            "turn_ends": 1,
            "hand": 1,
        },
    },
    "opponent_slash_not_counted": {
        "hand": ("决斗", "闪", "桃", "酒"),
        "p2_hand": ("杀",),
        "health": 2,
        "grant": True,
        "accept": True,
        "play_choice": "决斗",
        "p2_answer_duel": True,
        "max_phases": 5,
        "labels": (KEJI_LABELS,),
        "statuses": (ACCEPT,),
        "expected": {
            "before": 1,
            "discard_start": 0,
            "discard_end": 0,
            "skipped": 1,
            "choice": 0,
            "phases": 5,
            "turns": 1,
            "turn_ends": 1,
            "hand": 5,
        },
    },
    "previous_turn_slash_not_counted": {
        "hand": ("杀", "闪", "桃", "酒"),
        "health": 1,
        "grant": True,
        "accept": True,
        "play_choice": "杀",
        "play_choice_turns": (1,),
        "max_phases": 17,
        "labels": (KEJI_LABELS,),
        "statuses": (ACCEPT,),
        "expected": {
            "before": 2,
            "discard_start": 1,
            "discard_end": 1,
            "skipped": 1,
            "choice": 1,
            "phases": 17,
            "turns": 3,
            "turn_ends": 2,
            "hand": 3,
        },
    },
    "no_grant": {
        "hand": ("闪", "桃", "酒", "无中生有"),
        "health": 1,
        "grant": False,
        "max_phases": 6,
        "labels": (),
        "statuses": (),
        "expected": {
            "before": 1,
            "discard_start": 1,
            "discard_end": 1,
            "skipped": 0,
            "choice": 1,
            "phases": 6,
            "turns": 1,
            "turn_ends": 1,
            "hand": 1,
        },
    },
}


def _clear_remaining_deck_slashes(state: Any) -> None:
    slashes = tuple(
        card for card in state.cards_in(DECK) if state.cards[card].name in {"杀", "火杀", "雷杀"}
    )
    if slashes:
        state.move_cards(slashes, DISCARD)


def _run(scenario: str) -> KejiObservation:
    spec = _SCENARIOS[scenario]
    p1_policy = _KejiPolicy(
        player=P1,
        accept_keji=bool(spec.get("accept", True)),
        play_choice=spec.get("play_choice"),
        play_choice_turns=tuple(spec.get("play_choice_turns", ())),
        answer_duel=bool(spec.get("answer_duel", False)),
    )
    p2_policy = _KejiPolicy(
        player=P2,
        accept_keji=False,
        answer_duel=bool(spec.get("p2_answer_duel", False)),
    )
    runtime, _basic, recorder, _ids = _runtime(
        {1: spec["hand"], 2: spec.get("p2_hand", ())},
        seats=(1, 2),
        policies={
            P1: ScriptedPolicy(p1_policy),
            P2: ScriptedPolicy(p2_policy),
        },
        triggers=_book(LvMeng, GuanYu),
    )
    state = runtime.state
    state.players[P1].health = int(spec["health"])
    if spec.get("grant", True):
        state.players[P1].skills.append(SkillGrant(1, KE_JI))
    if extra := spec.get("extra_skill"):
        state.players[P1].skills.append(SkillGrant(2, extra))
    _clear_remaining_deck_slashes(state)
    runtime.scheduler = TurnScheduler(
        TURN_PHASES,
        (P1, P2),
        lambda player: state.players[player].alive,
    )
    result = drive(runtime, run_game(runtime, max_phases=int(spec["max_phases"])))
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == KE_JI
    ]
    statuses: list[tuple[str, ...]] = []
    seen_ids: list[Any] = []
    for record in invocations:
        if record.invocation_id not in seen_ids:
            seen_ids.append(record.invocation_id)
            statuses.append(())
        index = seen_ids.index(record.invocation_id)
        statuses[index] = (*statuses[index], record.status)
    events = [record for record in recorder.records if isinstance(record, EventRecord)]
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    return KejiObservation(
        scenario=scenario,
        keji_labels=tuple(p1_policy.keji_labels),
        invocation_statuses=tuple(statuses),
        before_start_discard_count=sum(
            1
            for event in events
            if event.timing == "phase.before_start"
            and event.actor == P1
            and event.payload.get("phase") == DISCARD_PHASE
        ),
        discard_start_count=sum(
            1
            for event in events
            if event.timing == "phase.start"
            and event.actor == P1
            and event.payload.get("phase") == DISCARD_PHASE
        ),
        discard_end_count=sum(
            1
            for event in events
            if event.timing == "phase.end"
            and event.actor == P1
            and event.payload.get("phase") == DISCARD_PHASE
        ),
        discard_skipped_count=sum(
            1
            for event in events
            if event.timing == PHASE_SKIPPED_EVENT
            and event.actor == P1
            and event.payload.get("phase") == DISCARD_PHASE
        ),
        discard_choice_count=sum(
            1
            for decision in decisions
            if decision.player == P1 and decision.context == DISCARD_REASON
        ),
        phases_played=int(result.phases_played),
        turns_started=int(result.turns_started),
        turn_ends=sum(
            1 for event in events if event.timing == TURN_END_EVENT and event.actor == P1
        ),
        p1_hand_after=len(state.hand(P1)),
        invariants_clean=state.invariant_violations() == [],
    )


def _violations(observation: KejiObservation) -> set[str]:
    spec = _SCENARIOS.get(observation.scenario)
    if spec is None:
        return {"K0_SCENARIO"}
    expected = spec["expected"]
    violations: set[str] = set()
    if observation.keji_labels != spec["labels"]:
        violations.add("K1_ACTIVATION_LABELS")
    if observation.invocation_statuses != spec["statuses"]:
        violations.add("K2_INVOCATION")
    if observation.before_start_discard_count != expected["before"]:
        violations.add("K3_BEFORE_START")
    if observation.discard_start_count != expected["discard_start"]:
        violations.add("K4_DISCARD_START")
    if observation.discard_end_count != expected["discard_end"]:
        violations.add("K5_DISCARD_END")
    if observation.discard_skipped_count != expected["skipped"]:
        violations.add("K6_SKIPPED")
    if observation.discard_choice_count != expected["choice"]:
        violations.add("K7_DISCARD_CHOICE")
    if observation.phases_played != expected["phases"]:
        violations.add("K8_PHASE_BUDGET")
    if observation.turns_started != expected["turns"]:
        violations.add("K9_TURNS")
    if observation.turn_ends != expected["turn_ends"]:
        violations.add("K10_TURN_ENDS")
    if observation.p1_hand_after != expected["hand"]:
        violations.add("K11_HAND")
    if not observation.invariants_clean:
        violations.add("K12_INVARIANTS")
    return violations


def test_keji_production_scenarios_match_source_oracle() -> None:
    for scenario in _SCENARIOS:
        observation = _run(scenario)
        assert _violations(observation) == set(), (scenario, observation)


def test_keji_oracle_rejects_counterfactual_mutations() -> None:
    valid = _run("accepted_no_slash")
    assert _violations(valid) == set()
    for mutated, code in (
        (replace(valid, scenario="unknown"), "K0_SCENARIO"),
        (replace(valid, keji_labels=()), "K1_ACTIVATION_LABELS"),
        (replace(valid, invocation_statuses=(DECLINE,)), "K2_INVOCATION"),
        (replace(valid, before_start_discard_count=0), "K3_BEFORE_START"),
        (replace(valid, discard_start_count=1), "K4_DISCARD_START"),
        (replace(valid, discard_end_count=1), "K5_DISCARD_END"),
        (replace(valid, discard_skipped_count=0), "K6_SKIPPED"),
        (replace(valid, discard_choice_count=1), "K7_DISCARD_CHOICE"),
        (replace(valid, phases_played=6), "K8_PHASE_BUDGET"),
        (replace(valid, turns_started=2), "K9_TURNS"),
        (replace(valid, turn_ends=0), "K10_TURN_ENDS"),
        (replace(valid, p1_hand_after=1), "K11_HAND"),
        (replace(valid, invariants_clean=False), "K12_INVARIANTS"),
    ):
        assert code in _violations(mutated)


@dataclass(frozen=True, slots=True)
class LvMengDefinitionFact:
    name: str
    faction: str
    max_health: int
    skill_ids: tuple[str, ...]
    skill_names: tuple[str, ...]
    tags: tuple[frozenset[SkillTag], ...]
    initial_ids: tuple[str, ...]


def _definition_violations(fact: LvMengDefinitionFact) -> set[str]:
    violations: set[str] = set()
    if fact.name != "吕蒙":
        violations.add("LD1_NAME")
    if fact.faction != "吴":
        violations.add("LD2_FACTION")
    if fact.max_health != 4:
        violations.add("LD3_HEALTH")
    if fact.skill_ids != (str(KE_JI),):
        violations.add("LD4_SKILLS")
    if fact.skill_names != ("克己",):
        violations.add("LD5_SKILL_NAMES")
    if fact.tags != (frozenset(),):
        violations.add("LD6_TAGS")
    if fact.initial_ids != (str(KE_JI),):
        violations.add("LD7_INITIAL")
    return violations


def test_lv_meng_full_definition_matches_source_oracle() -> None:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-lv-meng-definition",
            version="1",
            generals=(LvMeng,),
        ),
        digest="c" * 64,
    )
    bundle = registry.resolve()
    definition = bundle.general("吕蒙")
    fact = LvMengDefinitionFact(
        definition.name,
        definition.faction,
        definition.max_health,
        tuple(str(skill) for skill in definition.skills),
        tuple(bundle.skill(skill).display_name for skill in definition.skills),
        tuple(bundle.skill(skill).tags for skill in definition.skills),
        tuple(str(skill) for skill in definition.initial_skills),
    )
    assert definition.gender == "male"
    assert _definition_violations(fact) == set()
    for mutated, code in (
        (replace(fact, name="吕子明"), "LD1_NAME"),
        (replace(fact, faction="蜀"), "LD2_FACTION"),
        (replace(fact, max_health=3), "LD3_HEALTH"),
        (replace(fact, skill_ids=()), "LD4_SKILLS"),
        (replace(fact, skill_names=("克己", "勤学")), "LD5_SKILL_NAMES"),
        (replace(fact, tags=(frozenset({SkillTag.LOCKED}),)), "LD6_TAGS"),
        (replace(fact, initial_ids=()), "LD7_INITIAL"),
    ):
        assert code in _definition_violations(mutated)


def test_lv_meng_compiled_definition_is_complete() -> None:
    compiled = LvMeng.compile()
    assert [skill.id for skill in compiled.skills] == [KE_JI]
    assert [skill.display_name for skill in compiled.skills] == ["克己"]
    assert compiled.skills[0].tags == frozenset()
    assert compiled.definition.initial_skills == (KE_JI,)
    assert len(compiled.skills[0].triggers) == 1
    pattern = compiled.skills[0].triggers[0].pattern
    assert pattern is not None and pattern.timing == "phase.before_start"
