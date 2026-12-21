"""Independent full-duty evidence for standard/標 曹操 护驾 and its definition.

Source: bahamut-2018.3-16 sn=124 standard/標 曹操's 护驾 ("when you need to
use or play an Evade, not because of responding to 护驾, you may ask another
Wei character to play an Evade"), read with sn=117's use/play/material rules,
sn=112's current-turn anchored response order and sn=118 O's terminal
boundary. The oracle below derives decisions, attribution, movement and
boundaries from those clauses without calling production helper predictions.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, fields, replace
from typing import Any

import pytest

from generals.cao_cao import HUJIA, JIANXIONG, CaoCao
from generals.zhen_ji import QINGGUO, ZhenJi
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.randomness import SeededChanceOracle
from sgs.engine.runtime import GameRuntime
from sgs.engine.scheduler import TurnScheduler
from sgs.engine.state import GameState, PlayerState, SkillGrant, ZoneKind, ZoneRef
from sgs.rules.domain import (
    CardOperation,
    CardRequest,
    RuleContext,
    RuleViolation,
    open_committed_use,
)
from sgs.rules.domain.cardplay import CommitAssistedCard
from sgs.rules.sdk import (
    ContentRegistry,
    ExtensionPackage,
    RuleBook,
    SkillTag,
)
from sgs.rules.standard_military import build_target_deck
from sgs.rules.standard_military.basic import BasicCardRules
from sgs.rules.standard_military.play import install_standard_military_session
from sgs.simulation.production import DevelopmentConfig, run_development_game
from sgs.simulation.runner import build_observation
from sgs.strategy.sdk.oracle import PolicyDecisionOracle
from sgs.trace.recorder import MemoryRecorder
from tests.helpers import ScriptedPolicy, drive, enter_play

P1, P2, P3, P4 = PlayerId(1), PlayerId(2), PlayerId(3), PlayerId(4)
DECK = ZoneRef(ZoneKind.DECK)
HAND_P1 = ZoneRef(ZoneKind.HAND, P1)
HAND_P2 = ZoneRef(ZoneKind.HAND, P2)
HAND_P3 = ZoneRef(ZoneKind.HAND, P3)
HAND_P4 = ZoneRef(ZoneKind.HAND, P4)
DISCARD = ZoneRef(ZoneKind.DISCARD)
PROCESSING = ZoneRef(ZoneKind.PROCESSING)
EVADE_REASON = "standard_military.basic/evade"
ASSIST_REASON = "standard.hujia/assist"


def _options(choice: ChoiceView) -> tuple[Any, ...]:
    if choice.kind == "optional" and len(choice.children) == 1:
        return choice.children[0].options
    if choice.kind == "options":
        return choice.options
    return ()


def _action_kinds(choice: ChoiceView) -> tuple[str, ...]:
    return tuple("" if option.action is None else option.action.kind for option in _options(choice))


class _QueuedPolicy:
    def __init__(self, actions: dict[int, deque[str]]) -> None:
        self.actions = actions
        self.calls: list[tuple[int, str, tuple[str, ...]]] = []

    def __call__(
        self,
        _observation: Observation,
        request: DecisionRequest,
        choice: ChoiceView,
    ) -> Selection:
        player = int(request.context.player)
        self.calls.append((player, request.context.reason, _action_kinds(choice)))
        queue = self.actions.get(player, deque())
        action = queue.popleft() if queue else "decline"
        if action == "decline":
            return Selection("none")
        options = _options(choice)
        if action == "assist":
            expected_kind = "assist_response"
            selected = next(
                (
                    option
                    for option in options
                    if option.action is not None and option.action.kind == expected_kind
                ),
                None,
            )
        elif action == "converted":
            selected = next((option for option in options if "视为" in option.label), None)
        else:
            selected = next(
                (
                    option
                    for option in options
                    if option.action is not None and option.action.kind == "commit_card"
                ),
                None,
            )
        if selected is None:
            return Selection("none")
        return Selection("some", items=(pick(selected.handle),))


def _book(*generals: type[object]) -> RuleBook:
    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.s0-cao-cao-hujia-evidence",
        version="1",
        generals=generals or (CaoCao, ZhenJi),
    )
    registry.install(package, digest="c" * 64)
    return RuleBook(registry.resolve())


def _build_runtime(
    *,
    hands: dict[int, tuple[str, ...]],
    factions: dict[int, str],
    skills: dict[int, tuple[SkillId, ...]],
    actions: dict[int, tuple[str, ...]],
    seats: tuple[int, ...],
    revoke_hujia: bool = False,
) -> tuple[GameRuntime, MemoryRecorder, dict[int, list[CardId]], dict[SkillId, int]]:
    cards = build_target_deck()
    available: dict[str, deque[CardId]] = {}
    for physical in cards:
        available.setdefault(physical.name, deque()).append(physical.id)
    chosen: set[CardId] = set()
    hand_ids: dict[int, list[CardId]] = {}
    for raw_player, names in hands.items():
        picked: list[CardId] = []
        for name in names:
            assert available[name], f"target deck has no remaining {name}"
            card_id = available[name].popleft()
            picked.append(card_id)
            chosen.add(card_id)
        hand_ids[raw_player] = picked
    next_instance = 1
    identities: dict[SkillId, int] = {}
    players: list[PlayerState] = []
    for raw_player in seats:
        grants: list[SkillGrant] = []
        for skill in skills.get(raw_player, ()):
            grants.append(SkillGrant(next_instance, skill))
            identities[skill] = next_instance
            next_instance += 1
        players.append(
            PlayerState(
                PlayerId(raw_player),
                f"seat-{raw_player}",
                raw_player,
                health=4,
                max_health=4,
                faction=factions[raw_player],
                skills=grants,
            )
        )
    state = GameState(cards, tuple(players))
    state.place_new_cards(tuple(card.id for card in cards if card.id not in chosen), DECK)
    for raw_player, card_ids in hand_ids.items():
        state.place_new_cards(tuple(card_ids), ZoneRef(ZoneKind.HAND, PlayerId(raw_player)))
    recorder = MemoryRecorder()
    queued = {int(player): deque(sequence) for player, sequence in actions.items()}
    policy = ScriptedPolicy(_QueuedPolicy(queued))
    runtime = GameRuntime(
        game_id="s0-cao-cao-hujia-evidence",
        rules_version="s0-cao-cao-hujia-evidence-not-admitted",
        seed=71,
        state=state,
        scheduler=TurnScheduler(
            ("play",),
            tuple(PlayerId(seat) for seat in seats),
            lambda player: state.players[player].alive,
        ),
        triggers=_book(),
        decision_oracle=PolicyDecisionOracle({PlayerId(seat): policy for seat in seats}),
        chance_oracle=SeededChanceOracle(71),
        recorder=recorder,
        observer=build_observation,
    )
    install_standard_military_session(runtime)
    if revoke_hujia:
        instance = identities[HUJIA]
        drive(
            runtime,
            runtime.revoke_skill_effect(P1, instance, reason="test: revoke 护驾 before response"),
        )
    return runtime, recorder, hand_ids, identities


@dataclass(frozen=True, slots=True)
class ScenarioSpec:
    seats: tuple[int, ...]
    factions: dict[int, str]
    hands: dict[int, tuple[str, ...]]
    skills: dict[int, tuple[SkillId, ...]]
    actions: dict[int, tuple[str, ...]]
    revoke_hujia: bool = False


SCENARIOS: dict[str, ScenarioSpec] = {
    "physical_assist": ScenarioSpec(
        seats=(1, 2, 3),
        factions={1: "魏", 2: "吴", 3: "魏"},
        hands={1: (), 2: ("杀",), 3: ("闪",)},
        skills={1: (HUJIA,)},
        actions={1: ("assist",), 3: ("card",)},
    ),
    "own_card_kept": ScenarioSpec(
        seats=(1, 2, 3),
        factions={1: "魏", 2: "吴", 3: "魏"},
        hands={1: ("闪",), 2: ("杀",), 3: ("闪",)},
        skills={1: (HUJIA,)},
        actions={1: ("assist",), 3: ("card",)},
    ),
    "fallback_to_own": ScenarioSpec(
        seats=(1, 2, 3),
        factions={1: "魏", 2: "吴", 3: "魏"},
        hands={1: ("闪",), 2: ("杀",), 3: ()},
        skills={1: (HUJIA,)},
        actions={1: ("assist", "card")},
    ),
    "no_provider_card": ScenarioSpec(
        seats=(1, 2, 3),
        factions={1: "魏", 2: "吴", 3: "魏"},
        hands={1: (), 2: ("杀",), 3: ()},
        skills={1: (HUJIA,)},
        actions={1: ("assist",)},
    ),
    "non_wei_excluded": ScenarioSpec(
        seats=(1, 2, 3),
        factions={1: "魏", 2: "吴", 3: "吴"},
        hands={1: (), 2: ("杀",), 3: ("闪",)},
        skills={1: (HUJIA,)},
        actions={},
    ),
    "revoked_grant": ScenarioSpec(
        seats=(1, 2, 3),
        factions={1: "魏", 2: "吴", 3: "魏"},
        hands={1: (), 2: ("杀",), 3: ("闪",)},
        skills={1: (HUJIA,)},
        actions={},
        revoke_hujia=True,
    ),
    "converted_provider": ScenarioSpec(
        seats=(1, 2, 3),
        factions={1: "魏", 2: "吴", 3: "魏"},
        hands={1: (), 2: ("杀",), 3: ("决斗",)},
        skills={1: (HUJIA,), 3: (QINGGUO,)},
        actions={1: ("assist",), 3: ("converted",)},
    ),
    "decline_then_second_wei": ScenarioSpec(
        seats=(1, 2, 3, 4),
        factions={1: "魏", 2: "魏", 3: "魏", 4: "吴"},
        hands={1: (), 2: ("杀", "闪"), 3: ("闪",), 4: ("闪",)},
        skills={1: (HUJIA,)},
        actions={1: ("assist",), 2: ("decline",), 3: ("card",)},
    ),
}


@dataclass(frozen=True, slots=True)
class HujiaObservation:
    scenario: str
    decisions: tuple[tuple[int, str, tuple[str, ...]], ...]
    all_decisions_accepted: bool
    hujia_invocations: tuple[str, ...]
    response_commit: tuple[int, int | None, str, str | None, bool] | None
    response_use: tuple[int, int | None, str, str | None] | None
    owner_health: int
    owner_hand_names: tuple[str, ...]
    other_hands: tuple[tuple[int, tuple[str, ...]], ...]
    discard_names: tuple[str, ...]
    processing_count: int
    slash_evaded: bool
    slash_status: str


def _observe(name: str, spec: ScenarioSpec) -> HujiaObservation:
    runtime, recorder, hand_ids, _identities = _build_runtime(
        hands=spec.hands,
        factions=spec.factions,
        skills=spec.skills,
        actions=spec.actions,
        seats=spec.seats,
        revoke_hujia=spec.revoke_hujia,
    )
    slash = hand_ids[2][0]
    enter_play(runtime, 2, 1)
    outcome = drive(
        runtime,
        BasicCardRules(runtime).use_slash(P2, slash, P1),
    )
    state = runtime.state
    records = recorder.records
    decisions = tuple(
        (
            int(record.player),
            record.context,
            _action_kinds(record.view),
        )
        for record in records
        if isinstance(record, DecisionRecord)
    )
    all_accepted = all(record.accepted for record in records if isinstance(record, DecisionRecord))
    invocations = tuple(
        record.status
        for record in records
        if isinstance(record, InvocationRecord) and record.skill == HUJIA
    )
    commit_records = [
        record
        for record in records
        if isinstance(record, EventRecord)
        and record.timing == "card_committed"
        and record.payload.get("name") == "闪"
    ]
    response_commit = None
    if commit_records:
        record = commit_records[-1]
        assert record.actor is not None
        response_commit = (
            int(record.actor),
            None
            if record.payload.get("provided_by") is None
            else int(record.payload["provided_by"]),
            str(record.payload["name"]),
            None if record.source_skill is None else str(record.source_skill),
            bool(record.payload.get("virtual")),
        )
    uses = RuleContext(runtime).card_uses.uses_in_phase(
        player=P1,
        turn_number=1,
        phase="play",
        names=("闪",),
    )
    response_use = None
    if uses:
        use = uses[-1]
        response_use = (
            int(use.user),
            None if use.logical.provided_by is None else int(use.logical.provided_by),
            use.logical.name,
            None if use.logical.source_skill is None else str(use.logical.source_skill),
        )
    return HujiaObservation(
        scenario=name,
        decisions=decisions,
        all_decisions_accepted=all_accepted,
        hujia_invocations=invocations,
        response_commit=response_commit,
        response_use=response_use,
        owner_health=state.players[P1].health,
        owner_hand_names=tuple(sorted(state.cards[card].name for card in state.hand(P1))),
        other_hands=tuple(
            (
                seat,
                tuple(sorted(state.cards[card].name for card in state.hand(PlayerId(seat)))),
            )
            for seat in spec.seats
            if seat != 1
        ),
        discard_names=tuple(sorted(state.cards[card].name for card in state.cards_in(DISCARD))),
        processing_count=len(state.cards_in(PROCESSING)),
        slash_evaded=bool(outcome.evaded),
        slash_status=outcome.status.value,
    )


EXPECTED: dict[str, HujiaObservation] = {
    "physical_assist": HujiaObservation(
        "physical_assist",
        ((1, EVADE_REASON, ("assist_response",)), (3, ASSIST_REASON, ("commit_card",))),
        True,
        ("committed", "started", "completed"),
        (1, 3, "闪", None, False),
        (1, 3, "闪", None),
        4,
        (),
        ((2, ()), (3, ())),
        ("杀", "闪"),
        0,
        True,
        "evaded",
    ),
    "own_card_kept": HujiaObservation(
        "own_card_kept",
        (
            (1, EVADE_REASON, ("commit_card", "assist_response")),
            (3, ASSIST_REASON, ("commit_card",)),
        ),
        True,
        ("committed", "started", "completed"),
        (1, 3, "闪", None, False),
        (1, 3, "闪", None),
        4,
        ("闪",),
        ((2, ()), (3, ())),
        ("杀", "闪"),
        0,
        True,
        "evaded",
    ),
    "fallback_to_own": HujiaObservation(
        "fallback_to_own",
        (
            (1, EVADE_REASON, ("commit_card", "assist_response")),
            (1, EVADE_REASON, ("commit_card",)),
        ),
        True,
        ("committed", "started", "completed"),
        (1, None, "闪", None, False),
        (1, None, "闪", None),
        4,
        (),
        ((2, ()), (3, ())),
        ("杀", "闪"),
        0,
        True,
        "evaded",
    ),
    "no_provider_card": HujiaObservation(
        "no_provider_card",
        ((1, EVADE_REASON, ("assist_response",)),),
        True,
        ("committed", "started", "completed"),
        None,
        None,
        3,
        (),
        ((2, ()), (3, ())),
        ("杀",),
        0,
        False,
        "damaged",
    ),
    "non_wei_excluded": HujiaObservation(
        "non_wei_excluded",
        (),
        True,
        (),
        None,
        None,
        3,
        (),
        ((2, ()), (3, ("闪",))),
        ("杀",),
        0,
        False,
        "damaged",
    ),
    "revoked_grant": HujiaObservation(
        "revoked_grant",
        (),
        True,
        (),
        None,
        None,
        3,
        (),
        ((2, ()), (3, ("闪",))),
        ("杀",),
        0,
        False,
        "damaged",
    ),
    "converted_provider": HujiaObservation(
        "converted_provider",
        ((1, EVADE_REASON, ("assist_response",)), (3, ASSIST_REASON, ("commit_card",))),
        True,
        ("committed", "started", "completed"),
        (1, 3, "闪", "standard.qingguo", True),
        (1, 3, "闪", "standard.qingguo"),
        4,
        (),
        ((2, ()), (3, ())),
        ("决斗", "杀"),
        0,
        True,
        "evaded",
    ),
    "decline_then_second_wei": HujiaObservation(
        "decline_then_second_wei",
        (
            (1, EVADE_REASON, ("assist_response",)),
            (2, ASSIST_REASON, ("commit_card",)),
            (3, ASSIST_REASON, ("commit_card",)),
        ),
        True,
        ("committed", "started", "completed"),
        (1, 3, "闪", None, False),
        (1, 3, "闪", None),
        4,
        (),
        ((2, ("闪",)), (3, ()), (4, ("闪",))),
        ("杀", "闪"),
        0,
        True,
        "evaded",
    ),
}


def _violations(actual: HujiaObservation, expected: HujiaObservation) -> set[str]:
    return {
        field.name.upper()
        for field in fields(HujiaObservation)
        if getattr(actual, field.name) != getattr(expected, field.name)
    }


def test_hujia_production_scenarios_match_independent_source_oracle() -> None:
    for name, spec in SCENARIOS.items():
        actual = _observe(name, spec)
        assert _violations(actual, EXPECTED[name]) == set(), name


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


def test_hujia_oracle_rejects_counterfactual_mutations() -> None:
    for name, spec in SCENARIOS.items():
        actual = _observe(name, spec)
        expected = EXPECTED[name]
        for field in fields(HujiaObservation):
            if field.name == "scenario":
                continue
            mutated = replace(
                EXPECTED[name], **{field.name: _mutate(getattr(expected, field.name))}
            )
            assert field.name.upper() in _violations(actual, mutated), (name, field.name)


def test_hujia_supports_formal_use_and_never_recurses_into_helper_assistance() -> None:
    runtime, recorder, hand_ids, _ = _build_runtime(
        hands={1: (), 2: (), 3: ("闪",)},
        factions={1: "魏", 2: "群", 3: "魏"},
        skills={1: (HUJIA,), 3: (HUJIA,)},
        actions={1: ("assist",), 3: ("card",)},
        seats=(1, 2, 3),
    )
    request = CardRequest(
        player=P1,
        names=frozenset(("闪",)),
        operation=CardOperation.USE,
        prompt="test: need to use Evade",
        options_prompt="test: select Evade",
        label_prefix="使用",
        reason="test.hujia/use",
        commit_reason="test.hujia/use-commit",
    )
    committed = drive(runtime, RuleContext(runtime).request_card(request))
    assert committed is not None
    assert committed.logical.name == "闪"
    assert committed.logical.operation is CardOperation.USE
    assert committed.logical.provided_by == P3
    assert committed.logical.materials == (hand_ids[3][0],)
    assert runtime.state.location_of(hand_ids[3][0]) == PROCESSING
    decisions = tuple(
        (int(record.player), record.context, _action_kinds(record.view))
        for record in recorder.records
        if isinstance(record, DecisionRecord)
    )
    assert decisions == (
        (1, "test.hujia/use", ("assist_response",)),
        (3, ASSIST_REASON, ("commit_card",)),
    )
    hujia_invocations = tuple(
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == HUJIA
    )
    assert [record.owner for record in hujia_invocations] == [P1, P1, P1]
    assert [record.status for record in hujia_invocations] == [
        "committed",
        "started",
        "completed",
    ]


def test_hujia_ignores_wrong_name_operation_and_missing_helpers() -> None:
    runtime, recorder, hand_ids, _ = _build_runtime(
        hands={1: (), 2: ("杀",), 3: ("闪",)},
        factions={1: "魏", 2: "吴", 3: "魏"},
        skills={1: (HUJIA,)},
        actions={},
        seats=(1, 2, 3),
    )
    for names, operation in (
        (frozenset(("杀",)), CardOperation.PLAY),
        (frozenset(("桃",)), CardOperation.USE),
    ):
        request = CardRequest(
            player=P1,
            names=names,
            operation=operation,
            prompt="test: request response",
            options_prompt="test: select response",
            label_prefix="打出",
            reason="test.hujia/wrong-request",
        )
        assert drive(runtime, RuleContext(runtime).request_card(request)) is None
    assert not any(isinstance(record, DecisionRecord) for record in recorder.records)
    assert hand_ids[3][0] in runtime.state.hand(P3)
    assert not any(
        record.timing == "card_committed"
        for record in recorder.records
        if isinstance(record, EventRecord)
    )


def test_hujia_assisted_commit_revalidates_scope_provider_ownership_and_reuse() -> None:
    runtime, recorder, hand_ids, identities = _build_runtime(
        hands={1: (), 2: ("闪",), 3: ("闪",)},
        factions={1: "魏", 2: "吴", 3: "魏"},
        skills={1: (HUJIA,)},
        actions={},
        seats=(1, 2, 3),
    )
    request = CardRequest(
        player=P1,
        names=frozenset(("闪",)),
        operation=CardOperation.PLAY,
        prompt="test: need Evade",
        options_prompt="test: select Evade",
        label_prefix="打出",
        reason="test.hujia/scope",
    )
    outside = CommitAssistedCard(
        user=P1,
        provider=P3,
        assist_skill=HUJIA,
        assist_instance=identities[HUJIA],
        assist_spec_index=0,
        request=request,
        name="闪",
        materials=(hand_ids[3][0],),
        operation=CardOperation.PLAY,
        reason="test: forged outside assistance",
        _view_as_context=request.view_as_context,
    )
    with pytest.raises(RuleViolation, match="active assistance invocation"):
        drive(runtime, outside.bind(RuleContext(runtime)))
    assert runtime.state.location_of(hand_ids[3][0]) == HAND_P3
    assert not any(
        record.timing == "card_committed"
        for record in recorder.records
        if isinstance(record, EventRecord)
    )

    def attempt(provider: PlayerId, card: CardId) -> None:
        action = CommitAssistedCard(
            user=P1,
            provider=provider,
            assist_skill=HUJIA,
            assist_instance=identities[HUJIA],
            assist_spec_index=0,
            request=request,
            name="闪",
            materials=(card,),
            operation=CardOperation.PLAY,
            reason="test: invalid provider",
            _view_as_context=request.view_as_context,
        )

        async def run_handler(_scope: Any) -> None:
            await action.bind(RuleContext(runtime))

        async def program() -> None:
            await runtime.run_committed_invocation_effect(
                skill=HUJIA,
                owner=P1,
                instance=identities[HUJIA],
                counter=None,
                counter_scope="turn",
                run_handler=run_handler,
            )

        with pytest.raises(RuleViolation, match="condition does not accept this provider"):
            drive(runtime, program())

    attempt(P2, hand_ids[2][0])
    assert runtime.state.location_of(hand_ids[2][0]) == HAND_P2
    assert runtime.state.location_of(hand_ids[3][0]) == HAND_P3

    # A real shared request produces a one-shot authorized commitment for P1,
    # with P3's material as its provider; wrong user and reuse fail closed.
    runtime2, _recorder2, hand_ids2, _ = _build_runtime(
        hands={1: (), 2: ("杀",), 3: ("闪",)},
        factions={1: "魏", 2: "吴", 3: "魏"},
        skills={1: (HUJIA,)},
        actions={1: ("assist",), 3: ("card",)},
        seats=(1, 2, 3),
    )
    committed = drive(
        runtime2,
        RuleContext(runtime2).request_card(replace(request, operation=CardOperation.PLAY)),
    )
    assert committed is not None
    context = RuleContext(runtime2)
    with (
        pytest.raises(RuleViolation, match="belongs to player 1, not 2"),
        open_committed_use(context, committed, P2),
    ):
        pass
    with open_committed_use(context, committed, P1) as settlement:
        assert settlement.use.user == P1
        assert settlement.use.logical.provided_by == P3
    with (
        pytest.raises(RuleViolation, match="already has a CardUse"),
        open_committed_use(context, committed, P1),
    ):
        pass
    assert hand_ids2[3][0] in runtime2.state.cards


def test_cao_cao_definition_and_real_identity_initialization_match_source() -> None:
    compiled = CaoCao.compile()
    definition = compiled.definition
    assert (
        definition.id,
        definition.name,
        definition.faction,
        definition.gender,
        definition.max_health,
    ) == ("standard.cao_cao", "曹操", "魏", "male", 4)
    assert definition.skills == (JIANXIONG, HUJIA)
    assert definition.initial_skills == (JIANXIONG, HUJIA)
    by_id = {skill.id: skill for skill in compiled.skills}
    assert by_id[JIANXIONG].display_name == "奸雄"
    assert by_id[JIANXIONG].tags == frozenset()
    assert len(by_id[JIANXIONG].triggers) == 1
    assert by_id[HUJIA].display_name == "护驾"
    assert by_id[HUJIA].tags == frozenset({SkillTag.LORD})
    assert len(by_id[HUJIA].response_assists) == 1
    assist = by_id[HUJIA].response_assists[0]
    assert assist.names == frozenset(("闪",))
    assert assist.operations == frozenset({CardOperation.USE, CardOperation.PLAY})

    registry = ContentRegistry()
    package = ExtensionPackage.from_generals(
        name="test.cao-cao-production-definition",
        version="1",
        generals=(CaoCao,),
    )
    registry.install(package, digest="d" * 64)
    content = registry.resolve()
    run = run_development_game(
        DevelopmentConfig(
            seed=1,
            game_id="cao-cao-hujia-initialization",
            max_phases=1,
            max_actions=1,
            generals=("曹操",) * 8,
        ),
        content=content,
    )
    assert run.trace.final_state is not None
    players = run.trace.final_state["players"]
    assert [skill for _instance, skill in players["1"]["skills"]] == [
        JIANXIONG,
        HUJIA,
    ]
    assert all(
        [skill for _instance, skill in players[str(seat)]["skills"]] == [JIANXIONG]
        for seat in range(2, 9)
    )


def test_hujia_public_option_exposes_no_hidden_material_or_helper_identity() -> None:
    runtime, recorder, hand_ids, _ = _build_runtime(
        hands={1: (), 2: ("杀",), 3: ("闪",)},
        factions={1: "魏", 2: "吴", 3: "魏"},
        skills={1: (HUJIA,)},
        actions={1: ("decline",)},
        seats=(1, 2, 3),
    )
    request = CardRequest(
        player=P1,
        names=frozenset(("闪",)),
        operation=CardOperation.PLAY,
        prompt="test: public view",
        options_prompt="test: select",
        label_prefix="打出",
        reason="test.hujia/public-view",
    )
    assert drive(runtime, RuleContext(runtime).request_card(request)) is None
    owner_decision = next(
        record
        for record in recorder.records
        if isinstance(record, DecisionRecord) and record.player == P1
    )
    option = _options(owner_decision.view)[0]
    assert option.action is not None
    assert option.action.kind == "assist_response"
    params = dict(option.action.parameters)
    assert set(params) == {"player", "skill", "instance", "names", "operation", "purpose"}
    serialized = repr(option)
    assert str(hand_ids[3][0]) not in serialized
    assert "seat-3" not in serialized
    assert option.label == "发动【护驾】令其他角色提供【闪】"
