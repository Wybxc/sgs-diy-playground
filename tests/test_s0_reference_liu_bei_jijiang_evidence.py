"""Independent full-duty evidence for standard/標 刘备 激将.

Source: bahamut-2018.3-16 sn=125 standard/標 刘备 激将 ("when you need to use
or play a Slash, not because of responding to 激将 or 勤王, you may ask other
Shu characters to choose whether to play a Slash"), with sn=117's committed
use/play and view-as material rules and sn=112's ordered response windows.
The oracle below derives decisions, movement, attribution and target outcomes
without consulting production code.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, fields, replace
from typing import Any

import pytest

from generals.guan_yu import WUSHENG, GuanYu
from generals.liu_bei import JIJIANG, RENDE, LiuBei
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, InvocationRecord
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import GameState, PlayerState, SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import (
    CardOperation,
    CardRequest,
    RuleContext,
    RuleViolation,
    ViewAsContext,
    ViewAsOrigin,
)
from sgs.rules.domain.cardplay import CommitCard
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook, SkillTag
from sgs.rules.standard_military import build_target_deck
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.play import ClosedPlayRules, install_standard_military_session
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from sgs.simulation.production import DevelopmentConfig, run_development_game
from sgs.simulation.runner import build_observation
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive, enter_play

P1, P2, P3, P4 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4)
SLASHES = ("杀", "火杀", "雷杀")
TARGET_REASON = "standard.jijiang/target"
ASSIST_REASON = "standard.jijiang/assist"
DUEL_REASON = "standard_military.tricks/duel_slash"
BORROW_REASON = "standard_military.tricks/borrow_sword_slash"


def _options(choice: ChoiceView) -> tuple[Any, ...]:
    if choice.kind == "optional" and len(choice.children) == 1:
        return choice.children[0].options
    if choice.kind in ("options", "subset"):
        return choice.options
    return ()


def _action_kinds(choice: ChoiceView) -> tuple[str, ...]:
    return tuple("" if option.action is None else option.action.kind for option in _options(choice))


class _QueuedPolicy:
    def __init__(self, actions: dict[int, tuple[str, ...]]) -> None:
        self.actions = {seat: deque(values) for seat, values in actions.items()}
        self.calls: list[tuple[int, str, ChoiceView]] = []

    def __call__(
        self,
        _observation: Observation,
        request: DecisionRequest,
        choice: ChoiceView,
    ) -> Selection:
        player = int(request.context.player)
        self.calls.append((player, request.context.reason, choice))
        queue = self.actions.get(player, deque())
        action = queue.popleft() if queue else "decline"
        if action == "decline":
            return Selection("none")
        options = (
            tuple(option for group in choice.children for option in group.options)
            if choice.kind == "optional"
            else choice.options
        )
        selected: Any | None
        if action.startswith("target:"):
            label = action.removeprefix("target:")
            selected = next((option for option in options if option.label == label), None)
        elif action == "assist":
            selected = next(
                (
                    option
                    for option in options
                    if option.action is not None and option.action.kind == "assist_response"
                ),
                None,
            )
        elif action == "converted":
            selected = next((option for option in options if "视为" in option.label), None)
        elif action == "card":
            selected = next(
                (
                    option
                    for option in options
                    if option.action is not None and option.action.kind == "commit_card"
                ),
                None,
            )
        else:
            raise AssertionError(f"unknown queued action {action!r}")
        if selected is None:
            raise AssertionError(
                f"queued action {action!r} absent for {player} at {request.context.reason}"
            )
        if choice.kind == "optional":
            return Selection("some", items=(pick(selected.handle),))
        return Selection("list", items=(pick(selected.handle),))


@dataclass(frozen=True, slots=True)
class ScenarioSpec:
    mode: str
    seats: tuple[int, ...]
    factions: dict[int, str]
    hands: dict[int, tuple[str, ...]]
    equipment: dict[int, tuple[str, ...]]
    skills: dict[int, tuple[SkillId, ...]]
    actions: dict[int, tuple[str, ...]]


def _book() -> RuleBook:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.s0-liu-bei-jijiang-evidence",
        version="1",
        generals=(LiuBei, GuanYu),
    )
    registry.install(package, digest="d" * 64)
    return RuleBook(registry.resolve())


def _build_runtime(
    spec: ScenarioSpec,
) -> tuple[GameRuntime, MemoryRecorder, dict[int, list[CardId]], dict[tuple[int, SkillId], int]]:
    cards = build_target_deck()
    available: dict[str, deque[CardId]] = {}
    for card in cards:
        available.setdefault(card.name, deque()).append(card.id)
    placed: set[CardId] = set()

    def take(names: tuple[str, ...]) -> list[CardId]:
        picked: list[CardId] = []
        for name in names:
            assert available[name], f"target deck has no remaining {name!r}"
            card_id = available[name].popleft()
            picked.append(card_id)
            placed.add(card_id)
        return picked

    hand_ids = {seat: take(spec.hands.get(seat, ())) for seat in spec.seats}
    equipment_ids = {seat: take(spec.equipment.get(seat, ())) for seat in spec.seats}
    next_instance = 1
    identities: dict[tuple[int, SkillId], int] = {}
    players: list[PlayerState] = []
    for seat in spec.seats:
        grants: list[SkillGrant] = []
        for skill in spec.skills.get(seat, ()):
            grants.append(SkillGrant(next_instance, skill))
            identities[(seat, skill)] = next_instance
            next_instance += 1
        players.append(
            PlayerState(
                PlayerId(seat),
                f"seat-{seat}",
                seat,
                health=4,
                max_health=4,
                faction=spec.factions.get(seat, "群"),
                skills=grants,
            )
        )
    state = GameState(cards, tuple(players))
    state.place_new_cards(
        tuple(card.id for card in cards if card.id not in placed),
        ZoneRef(ZoneKind.DECK),
    )
    for seat in spec.seats:
        if hand_ids[seat]:
            state.place_new_cards(tuple(hand_ids[seat]), ZoneRef(ZoneKind.HAND, PlayerId(seat)))
        if equipment_ids[seat]:
            state.place_new_cards(
                tuple(equipment_ids[seat]),
                ZoneRef(ZoneKind.EQUIPMENT, PlayerId(seat)),
            )
    recorder = MemoryRecorder()
    policy = ScriptedPolicy(_QueuedPolicy(spec.actions))
    runtime = GameRuntime(
        game_id="s0-liu-bei-jijiang-evidence",
        rules_version="s0-liu-bei-jijiang-evidence-not-admitted",
        seed=97,
        state=state,
        scheduler=TurnScheduler(
            ("play",),
            tuple(PlayerId(seat) for seat in spec.seats),
            lambda player: state.players[player].alive,
        ),
        triggers=_book(),
        decision_oracle=PolicyDecisionOracle({PlayerId(seat): policy for seat in spec.seats}),
        chance_oracle=SeededChanceOracle(97),
        recorder=recorder,
        observer=build_observation,
    )
    install_standard_military_session(runtime)
    return runtime, recorder, hand_ids, identities


@dataclass(frozen=True, slots=True)
class JijiangObservation:
    scenario: str
    decisions: tuple[tuple[int, str, tuple[str, ...]], ...]
    accepted_decisions: tuple[bool, ...]
    jijiang_invocations: tuple[tuple[int, str], ...]
    uses: tuple[tuple[int, str, str, int | None, str | None, tuple[int, ...]], ...]
    healths: tuple[tuple[int, int], ...]
    hand_names: tuple[tuple[int, tuple[str, ...]], ...]
    discard_names: tuple[str, ...]
    processing_count: int


def _observe(name: str, spec: ScenarioSpec) -> JijiangObservation:
    runtime, recorder, hand_ids, _identities = _build_runtime(spec)
    rules = ClosedPlayRules(runtime)
    if spec.mode == "active":
        enter_play(runtime, 1, 1)
        actions = tuple(
            action
            for action in generate_play_actions(rules, P1).iter_actions()
            if isinstance(action, UseActive) and action.skill == JIJIANG
        )
        assert len(actions) == 1
        drive(runtime, execute_play_action(rules, P1, actions[0]))
    elif spec.mode == "duel":
        enter_play(runtime, 2, 1)
        duel = hand_ids[2][0]
        drive(
            runtime,
            use_card(
                rules,
                UseCardRequest(
                    user=P2,
                    name="决斗",
                    materials=(duel,),
                    targets=(P1,),
                    reason="test/use-Duel",
                ),
            ),
        )
    elif spec.mode == "borrow":
        enter_play(runtime, 2, 1)
        borrow = hand_ids[2][0]
        drive(
            runtime,
            use_card(
                rules,
                UseCardRequest(
                    user=P2,
                    name="借刀杀人",
                    materials=(borrow,),
                    targets=(P1,),
                    selections=(P2,),
                    reason="test/use-Borrow-Sword",
                ),
            ),
        )
    else:
        raise AssertionError(spec.mode)
    state = runtime.state
    records = recorder.records
    decisions = tuple(
        (int(record.player), record.context, _action_kinds(record.view))
        for record in records
        if isinstance(record, DecisionRecord)
    )
    accepted = tuple(
        bool(record.accepted) for record in records if isinstance(record, DecisionRecord)
    )
    invocations = tuple(
        (int(record.owner), record.status)
        for record in records
        if isinstance(record, InvocationRecord) and record.skill == JIJIANG
    )
    ledger = RuleContext(runtime).card_uses
    seen_uses: dict[int, Any] = {}
    for seat in spec.seats:
        for use in ledger.uses_in_phase(
            player=PlayerId(seat),
            turn_number=1,
            phase="play",
            names=None,
        ):
            seen_uses[int(use.id)] = use
    uses = tuple(
        (
            int(use.user),
            use.logical.operation.value,
            use.logical.name,
            None if use.logical.provided_by is None else int(use.logical.provided_by),
            None if use.logical.source_skill is None else str(use.logical.source_skill),
            tuple(int(target) for target in use.targets),
        )
        for _, use in sorted(seen_uses.items())
    )
    return JijiangObservation(
        scenario=name,
        decisions=decisions,
        accepted_decisions=accepted,
        jijiang_invocations=invocations,
        uses=uses,
        healths=tuple((seat, state.players[PlayerId(seat)].health) for seat in spec.seats),
        hand_names=tuple(
            (
                seat,
                tuple(sorted(state.cards[card].name for card in state.hand(PlayerId(seat)))),
            )
            for seat in spec.seats
        ),
        discard_names=tuple(
            sorted(state.cards[card].name for card in state.cards_in(ZoneRef(ZoneKind.DISCARD)))
        ),
        processing_count=len(state.cards_in(ZoneRef(ZoneKind.PROCESSING))),
    )


DEFAULT_SKILLS = (RENDE, JIJIANG)

ACTIVE_SCENARIOS: dict[str, ScenarioSpec] = {
    "physical_provider": ScenarioSpec(
        "active",
        (1, 2, 3),
        {1: "蜀", 2: "群", 3: "蜀"},
        {3: ("杀",)},
        {},
        {1: DEFAULT_SKILLS},
        {1: ("target:seat-2",), 3: ("card",)},
    ),
    "converted_provider": ScenarioSpec(
        "active",
        (1, 2, 3),
        {1: "蜀", 2: "群", 3: "蜀"},
        {3: ("桃",)},
        {},
        {1: DEFAULT_SKILLS, 3: (WUSHENG,)},
        {1: ("target:seat-2",), 3: ("converted",)},
    ),
    "decline_then_next_shu": ScenarioSpec(
        "active",
        (1, 2, 3, 4),
        {1: "蜀", 2: "蜀", 3: "蜀", 4: "群"},
        {2: ("杀",), 3: ("火杀",)},
        {},
        {1: DEFAULT_SKILLS},
        {1: ("target:seat-4",), 2: ("decline",), 3: ("card",)},
    ),
    "non_shu_skipped": ScenarioSpec(
        "active",
        (1, 2, 3, 4),
        {1: "蜀", 2: "吴", 3: "蜀", 4: "群"},
        {2: ("杀",), 3: ("杀",)},
        {},
        {1: DEFAULT_SKILLS},
        {1: ("target:seat-4",), 3: ("card",)},
    ),
    "no_provider_card": ScenarioSpec(
        "active",
        (1, 2, 3),
        {1: "蜀", 2: "群", 3: "蜀"},
        {},
        {},
        {1: DEFAULT_SKILLS},
        {1: ("target:seat-2",)},
    ),
}

ACTIVE_EXPECTED: dict[str, JijiangObservation] = {
    "physical_provider": JijiangObservation(
        "physical_provider",
        (
            (1, TARGET_REASON, ("", "")),
            (3, ASSIST_REASON, ("commit_card",)),
        ),
        (True, True),
        ((1, "committed"), (1, "started"), (1, "completed")),
        ((1, "use", "杀", 3, None, (2,)),),
        ((1, 4), (2, 3), (3, 4)),
        ((1, ()), (2, ()), (3, ())),
        ("杀",),
        0,
    ),
    "converted_provider": JijiangObservation(
        "converted_provider",
        (
            (1, TARGET_REASON, ("", "")),
            (3, ASSIST_REASON, ("commit_card",)),
        ),
        (True, True),
        ((1, "committed"), (1, "started"), (1, "completed")),
        ((1, "use", "杀", 3, str(WUSHENG), (2,)),),
        ((1, 4), (2, 3), (3, 4)),
        ((1, ()), (2, ()), (3, ())),
        ("桃",),
        0,
    ),
    "decline_then_next_shu": JijiangObservation(
        "decline_then_next_shu",
        (
            (1, TARGET_REASON, ("", "")),
            (2, ASSIST_REASON, ("commit_card",)),
            (3, ASSIST_REASON, ("commit_card",)),
        ),
        (True, True, True),
        ((1, "committed"), (1, "started"), (1, "completed")),
        ((1, "use", "火杀", 3, None, (4,)),),
        ((1, 4), (2, 4), (3, 4), (4, 3)),
        ((1, ()), (2, ("杀",)), (3, ()), (4, ())),
        ("火杀",),
        0,
    ),
    "non_shu_skipped": JijiangObservation(
        "non_shu_skipped",
        (
            (1, TARGET_REASON, ("", "")),
            (3, ASSIST_REASON, ("commit_card",)),
        ),
        (True, True),
        ((1, "committed"), (1, "started"), (1, "completed")),
        ((1, "use", "杀", 3, None, (4,)),),
        ((1, 4), (2, 4), (3, 4), (4, 3)),
        ((1, ()), (2, ("杀",)), (3, ()), (4, ())),
        ("杀",),
        0,
    ),
    "no_provider_card": JijiangObservation(
        "no_provider_card",
        ((1, TARGET_REASON, ("", "")),),
        (True,),
        ((1, "committed"), (1, "started"), (1, "completed")),
        (),
        ((1, 4), (2, 4), (3, 4)),
        ((1, ()), (2, ()), (3, ())),
        (),
        0,
    ),
}

RESPONSE_SCENARIOS: dict[str, ScenarioSpec] = {
    "duel_play": ScenarioSpec(
        "duel",
        (1, 2, 3),
        {1: "蜀", 2: "群", 3: "蜀"},
        {2: ("决斗",), 3: ("杀",)},
        {},
        {1: DEFAULT_SKILLS, 3: (JIJIANG,)},
        {1: ("assist",), 3: ("card",)},
    ),
    "borrow_sword_use_converted": ScenarioSpec(
        "borrow",
        (1, 2, 3),
        {1: "蜀", 2: "群", 3: "蜀"},
        {2: ("借刀杀人",), 3: ("桃",)},
        {1: ("青龙偃月刀",)},
        {1: DEFAULT_SKILLS, 3: (WUSHENG,)},
        {1: ("assist",), 3: ("converted",)},
    ),
}

RESPONSE_EXPECTED: dict[str, JijiangObservation] = {
    "duel_play": JijiangObservation(
        "duel_play",
        (
            (1, DUEL_REASON, ("assist_response",)),
            (3, ASSIST_REASON, ("commit_card",)),
        ),
        (True, True),
        ((1, "committed"), (1, "started"), (1, "completed")),
        (
            (2, "use", "决斗", None, None, (1,)),
            (1, "play", "杀", 3, None, ()),
        ),
        ((1, 4), (2, 3), (3, 4)),
        ((1, ()), (2, ()), (3, ())),
        ("决斗", "杀"),
        0,
    ),
    "borrow_sword_use_converted": JijiangObservation(
        "borrow_sword_use_converted",
        (
            (1, BORROW_REASON, ("assist_response",)),
            (3, ASSIST_REASON, ("commit_card",)),
        ),
        (True, True),
        ((1, "committed"), (1, "started"), (1, "completed")),
        (
            (2, "use", "借刀杀人", None, None, (1,)),
            (1, "use", "杀", 3, str(WUSHENG), (2,)),
        ),
        ((1, 4), (2, 3), (3, 4)),
        ((1, ()), (2, ()), (3, ())),
        ("借刀杀人", "桃"),
        0,
    ),
}


def _violations(actual: JijiangObservation, expected: JijiangObservation) -> set[str]:
    return {
        field.name.upper()
        for field in fields(JijiangObservation)
        if getattr(actual, field.name) != getattr(expected, field.name)
    }


def test_jijiang_active_scenarios_match_independent_source_oracle() -> None:
    for name, spec in ACTIVE_SCENARIOS.items():
        actual = _observe(name, spec)
        assert _violations(actual, ACTIVE_EXPECTED[name]) == set(), name


def test_jijiang_response_scenarios_match_independent_source_oracle() -> None:
    for name, spec in RESPONSE_SCENARIOS.items():
        actual = _observe(name, spec)
        assert _violations(actual, RESPONSE_EXPECTED[name]) == set(), name


def _mutate(value: Any) -> Any:
    if isinstance(value, bool):
        return not value
    if isinstance(value, int):
        return value + 1
    if isinstance(value, str):
        return value + "-mutated"
    if isinstance(value, tuple):
        return (*value, ("MUTATED",))
    if value is None:
        return "MUTATED"
    return "MUTATED"


def test_jijiang_oracle_rejects_counterfactual_mutations() -> None:
    for scenarios, expected_map in (
        (ACTIVE_SCENARIOS, ACTIVE_EXPECTED),
        (RESPONSE_SCENARIOS, RESPONSE_EXPECTED),
    ):
        for name, spec in scenarios.items():
            actual = _observe(name, spec)
            expected = expected_map[name]
            for field in fields(JijiangObservation):
                if field.name == "scenario":
                    continue
                mutated = replace(
                    expected,
                    **{field.name: _mutate(getattr(expected, field.name))},
                )
                assert field.name.upper() in _violations(actual, mutated), (
                    name,
                    field.name,
                )


def _slash_actions(runtime: GameRuntime, rules: ClosedPlayRules) -> tuple[tuple[str, str], ...]:
    actions: list[tuple[str, str]] = []
    for action in generate_play_actions(rules, P1).iter_actions():
        if isinstance(action, UseActive) and action.skill == JIJIANG:
            actions.append(("active", str(action.skill)))
        elif isinstance(action, UseCardRequest):
            actions.append(("use", action.name))
    return tuple(actions)


def test_jijiang_shares_slash_limit_and_uses_concrete_phase_scope() -> None:
    spec = ScenarioSpec(
        "active",
        (1, 2, 3),
        {1: "蜀", 2: "群", 3: "蜀"},
        {1: ("杀",), 3: ("杀",)},
        {},
        {1: DEFAULT_SKILLS},
        {1: ("target:seat-2",), 3: ("card",)},
    )
    runtime, recorder, hand_ids, _ = _build_runtime(spec)
    rules = ClosedPlayRules(runtime)
    enter_play(runtime, 1, 1)
    assert _slash_actions(runtime, rules) == (
        ("use", "杀"),
        ("use", "杀"),
        ("active", str(JIJIANG)),
    )
    active = next(
        action
        for action in generate_play_actions(rules, P1).iter_actions()
        if isinstance(action, UseActive) and action.skill == JIJIANG
    )
    drive(runtime, execute_play_action(rules, P1, active))
    assert runtime.state.players[P2].health == 3
    assert runtime.state.hand(P1) == tuple(hand_ids[1])
    assert _slash_actions(runtime, rules) == ()
    assert runtime.state.turn_number == 1
    phase_before = runtime.phase_instance
    enter_play(runtime, 1, 1)
    assert runtime.phase_instance > phase_before
    assert _slash_actions(runtime, rules) == (
        ("use", "杀"),
        ("use", "杀"),
        ("active", str(JIJIANG)),
    )
    decisions = tuple(
        (int(record.player), record.context)
        for record in recorder.records
        if isinstance(record, DecisionRecord)
    )
    assert (1, TARGET_REASON) in decisions
    assert sum(1 for player, _ in decisions if player == 1) == 1


def test_jijiang_requires_other_shu_and_legal_in_range_target() -> None:
    no_shu = ScenarioSpec(
        "active",
        (1, 2, 3),
        {1: "蜀", 2: "群", 3: "吴"},
        {3: ("杀",)},
        {},
        {1: DEFAULT_SKILLS},
        {},
    )
    runtime, recorder, _hands, _ = _build_runtime(no_shu)
    rules = ClosedPlayRules(runtime)
    enter_play(runtime, 1, 1)
    assert _slash_actions(runtime, rules) == ()
    assert (
        drive(
            runtime,
            RuleContext(runtime).request_card(
                CardRequest(
                    player=P1,
                    names=frozenset(SLASHES),
                    operation=CardOperation.PLAY,
                    prompt="是否打出【杀】？",
                    options_prompt="请选择【杀】",
                    label_prefix="打出",
                    reason="test/no-shu-helper",
                )
            ),
        )
        is None
    )
    assert not any(isinstance(record, DecisionRecord) for record in recorder.records)

    ranged = ScenarioSpec(
        "active",
        (1, 2, 3, 4),
        {1: "蜀", 2: "群", 3: "蜀", 4: "群"},
        {3: ("杀",)},
        {},
        {1: DEFAULT_SKILLS},
        {1: ("target:seat-4",), 3: ("card",)},
    )
    ranged_runtime, ranged_recorder, _hands, _ = _build_runtime(ranged)
    ranged_rules = ClosedPlayRules(ranged_runtime)
    enter_play(ranged_runtime, 1, 1)
    ranged_action = next(
        action
        for action in generate_play_actions(ranged_rules, P1).iter_actions()
        if isinstance(action, UseActive) and action.skill == JIJIANG
    )
    drive(ranged_runtime, execute_play_action(ranged_rules, P1, ranged_action))
    first_view = next(
        record.view
        for record in ranged_recorder.records
        if isinstance(record, DecisionRecord) and record.context == TARGET_REASON
    )
    assert tuple(option.label for option in first_view.options) == ("seat-2", "seat-4")


def test_jijiang_revoked_grant_offers_neither_active_nor_assistance() -> None:
    spec = ScenarioSpec(
        "active",
        (1, 2, 3),
        {1: "蜀", 2: "群", 3: "蜀"},
        {3: ("杀",)},
        {},
        {1: DEFAULT_SKILLS},
        {},
    )
    runtime, recorder, _hands, identities = _build_runtime(spec)
    instance = identities[(1, JIJIANG)]
    drive(runtime, runtime.revoke_skill_effect(P1, instance, reason="test: revoke 激将"))
    rules = ClosedPlayRules(runtime)
    enter_play(runtime, 1, 1)
    assert _slash_actions(runtime, rules) == ()
    request = CardRequest(
        player=P1,
        names=frozenset(SLASHES),
        operation=CardOperation.PLAY,
        prompt="是否打出【杀】？",
        options_prompt="请选择【杀】",
        label_prefix="打出",
        reason="test/revoked-jijiang",
    )
    assert drive(runtime, RuleContext(runtime).request_card(request)) is None
    assert not any(isinstance(record, DecisionRecord) for record in recorder.records)


def test_liubei_compiles_complete_metadata_and_provider_operation() -> None:
    compiled = LiuBei.compile()
    definition = compiled.definition
    assert (
        definition.id,
        definition.name,
        definition.faction,
        definition.gender,
        definition.max_health,
    ) == ("standard.liu_bei", "刘备", "蜀", "male", 4)
    assert definition.skills == (RENDE, JIJIANG)
    assert definition.initial_skills == (RENDE, JIJIANG)
    jijiang_def = next(skill for skill in compiled.skills if skill.id == JIJIANG)
    assert jijiang_def.display_name == "激将"
    assert jijiang_def.tags == frozenset((SkillTag.LORD,))
    assert jijiang_def.active is not None
    assert len(jijiang_def.response_assists) == 1
    assist = jijiang_def.response_assists[0]
    assert assist.operations == frozenset((CardOperation.USE, CardOperation.PLAY))
    assert assist.provider_operation is CardOperation.PLAY


def test_liubei_real_identity_setup_keeps_jijiang_only_on_lord() -> None:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.liu-bei-lord-initialization",
        version="1",
        generals=(LiuBei,),
    )
    registry.install(package, digest="e" * 64)
    content = registry.resolve()
    definition = content.general("刘备")
    assert definition.skills == definition.initial_skills == (RENDE, JIJIANG)
    run = run_development_game(
        DevelopmentConfig(
            seed=1,
            game_id="liu-bei-lord-only",
            max_phases=1,
            max_actions=1,
            generals=("刘备",) * 8,
        ),
        content=content,
    )
    assert run.trace.final_state is not None
    players = run.trace.final_state["players"]
    assert [skill for _instance, skill in players["1"]["skills"]] == [RENDE, JIJIANG]
    assert all(
        [skill for _instance, skill in players[str(seat)]["skills"]] == [RENDE]
        for seat in range(2, 9)
    )


def test_assisted_provider_operation_keeps_play_conversion_distinct_from_owner_use() -> None:
    spec = ScenarioSpec(
        "active",
        (1, 2, 3),
        {1: "蜀", 2: "群", 3: "蜀"},
        {3: ("桃",)},
        {},
        {1: DEFAULT_SKILLS, 3: (WUSHENG,)},
        {},
    )
    runtime, _recorder, hand_ids, identities = _build_runtime(spec)
    context = RuleContext(runtime)
    card = hand_ids[3][0]
    wusheng_instance = identities[(3, WUSHENG)]
    with pytest.raises(RuleViolation, match="not currently offered"):
        CommitCard(
            player=P3,
            name="杀",
            materials=(card,),
            operation=CardOperation.USE,
            source_skill=WUSHENG,
            source_instance=wusheng_instance,
            reason="test/wrong-offer-operation",
            _view_as_context=ViewAsContext(
                operation=CardOperation.USE,
                origin=ViewAsOrigin.REQUESTED,
            ),
        ).preview(context)
    offered = CommitCard(
        player=P3,
        name="杀",
        materials=(card,),
        operation=CardOperation.USE,
        source_skill=WUSHENG,
        source_instance=wusheng_instance,
        reason="test/provider-play-offer",
        _offer_operation=CardOperation.PLAY,
        _view_as_context=ViewAsContext(
            operation=CardOperation.PLAY,
            origin=ViewAsOrigin.REQUESTED,
        ),
    ).preview(context)
    assert offered.name == "杀"
    assert offered.operation is CardOperation.USE
    assert offered.source_skill == WUSHENG
    assert offered.materials == (card,)
    assert runtime.state.location_of(card) == ZoneRef(ZoneKind.HAND, P3)
