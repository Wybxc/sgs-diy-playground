"""Independent full-matrix evidence for shared card-use windows.

Source expectations come from ``bahamut-2018.3-16`` sn=116 (use flow),
sn=117 (use/play distinction, target list and per-target settlement),
sn=112 (inserted settlement) and sn=118 O (terminal closure). The oracle below
does not call production planners; it derives each window order, frame parent,
card destination, formal-use opening and nested response condition from the
scenario's declared inputs and public trace/ledger facts.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

import pytest

from generals.gan_ning import QIXI, GanNing
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, CardUseId, PlayerId, ResolutionId, SkillId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import EventRecord, ResolutionRecord
from sgs.engine.state import SkillGrant, ZoneKind, ZoneRef
from sgs.rules.authoring import BoundPlayer, General, Skill
from sgs.rules.domain import CardUse, RuleViolation, is_black
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.actions import (
    UseActive,
    execute_play_action,
    generate_play_actions,
)
from sgs.rules.standard_military.basic import EVADE, SLASH, BasicCardRules
from sgs.rules.standard_military.delayed import INDULGENCE, DelayedTrickUseOutcome
from sgs.rules.standard_military.tricks import (
    DUEL,
    NULLIFY,
    SAVAGE,
    AreaTrickUseOutcome,
    GeneratedDuelUseOutcome,
    NullificationUse,
    TrickCardRules,
)
from sgs.rules.standard_military.usage import UseCardRequest, use_card
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime as _basic_runtime

P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
PROCESSING = ZoneRef(ZoneKind.PROCESSING)
DISCARD = ZoneRef(ZoneKind.DISCARD)
DECK = ZoneRef(ZoneKind.DECK)
GEN_DUEL = SkillId("test.card-use-matrix.generated-duel")
CAPTURED: list[Any] = []


def _accept_first(
    _observation: Observation, _request: DecisionRequest, view: ChoiceView
) -> Selection:
    if view.kind == "optional":
        assert len(view.children) == 1 and view.children[0].kind == "options"
        return Selection("some", items=(pick(view.children[0].options[0].handle),))
    if view.kind in {"options", "subset"}:
        return pick(view.options[0].handle)
    raise AssertionError(f"unexpected choice kind {view.kind}")


def _book(*generals: type[General]) -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-card-use-window-matrix",
            version="1",
            generals=generals,
        ),
        digest="a" * 64,
    )
    return RuleBook(registry.resolve())


class _GeneratedDuelCauser(General):
    id = "test.card-use-matrix.causer"
    name = "card-use-matrix-causer"
    faction = "test"
    max_health = 4

    cause = Skill("生成决斗", id=GEN_DUEL)

    @cause.active(offer="令一名角色对另一名角色使用无实体牌【决斗】", when=lambda self: True)
    async def cause_duel(self: BoundPlayer) -> None:
        CAPTURED.append(
            await self.request_generated_card_use(
                self.player(P2),
                DUEL,
                (P3,),
                reason="test/card-use-matrix/generated-duel",
            )
        )


@dataclass(frozen=True, slots=True)
class MatrixObservation:
    scenario: str
    opened_uses: tuple[
        tuple[str, int, str, tuple[int, ...], tuple[int, ...], str | None, str | None], ...
    ]
    committed_names: tuple[str, ...]
    target_event_targets: tuple[int, ...]
    main_use: tuple[int, str, str, tuple[int, ...], tuple[int, ...], str | None, str | None]
    main_effects: tuple[tuple[int, int], ...]
    main_effect_parents_ok: bool
    secondary_uses: tuple[tuple[str, str], ...]
    nested_uses_in_scope: bool
    secondary_materials_settled: bool
    nullification_links_ok: bool
    sequence: tuple[int | None, ...]
    main_destination: str
    pending_effects: int
    resolutions_empty: bool
    health: tuple[int, ...]
    invariants_clean: bool


@dataclass(frozen=True, slots=True)
class MatrixExpectation:
    scenario: str
    opened_uses: tuple[
        tuple[str, int, str, tuple[int, ...], tuple[int, ...], str | None, str | None], ...
    ]
    committed_names: tuple[str, ...]
    target_event_targets: tuple[int, ...]
    main_use: tuple[int, str, str, tuple[int, ...], tuple[int, ...], str | None, str | None]
    main_effects: tuple[tuple[int, int], ...]
    secondary_uses: tuple[tuple[str, str], ...]
    main_destination: str
    health: tuple[int, ...]
    has_physical_commit: bool


def _move_matches(
    event: EventRecord,
    *,
    card: CardId,
    to_kind: str,
    from_kind: str | None = None,
    to_owner: PlayerId | None = None,
) -> bool:
    moves = event.payload.get("moves")
    if not isinstance(moves, list):
        return False
    for move in moves:
        if not isinstance(move, dict):
            continue
        if move.get("card") != int(card) or move.get("to_kind") != to_kind:
            continue
        if from_kind is not None and move.get("from_kind") != from_kind:
            continue
        if to_owner is not None and move.get("to_owner") != int(to_owner):
            continue
        return True
    return False


def _observe_scenario(
    *,
    scenario: str,
    runtime: Any,
    rules: Any,
    recorder: Any,
    main_use: CardUse,
    main_effects: tuple[Any, ...],
    main_material: CardId | None,
    expected_main_destination: str,
    secondary_uses: tuple[CardUse, ...],
    nullifications: tuple[NullificationUse, ...],
    health: tuple[int, ...],
    expected: MatrixExpectation,
) -> MatrixObservation:
    state = runtime.state
    resolutions = rules.context.resolutions
    ledger = rules.context.card_uses
    ordered = recorder.ordered()
    events = tuple(record for record in ordered if isinstance(record, EventRecord))
    resolution_records = tuple(record for record in ordered if isinstance(record, ResolutionRecord))

    def resolution_seq(resolution_id: ResolutionId, action: str) -> int:
        return int(
            next(
                record.seq
                for record in resolution_records
                if record.resolution_id == resolution_id and record.action == action
            )
        )

    use_open_seq = (
        None if main_use.resolution is None else resolution_seq(main_use.resolution, "opened")
    )
    use_close_seq = (
        None if main_use.resolution is None else resolution_seq(main_use.resolution, "closed")
    )
    opened_uses = tuple(
        (
            str(event.payload["name"]),
            int(event.payload["user"]),
            str(event.payload["operation"]),
            tuple(int(card) for card in event.payload["materials"]),
            tuple(int(player) for player in event.payload["targets"]),
            event.payload.get("source_skill"),
            event.payload.get("generated_by"),
        )
        for event in events
        if event.timing == "card_use.opened"
    )
    committed_names = tuple(
        str(event.payload["name"]) for event in events if event.timing == "card_committed"
    )
    target_events = tuple(
        event
        for event in events
        if event.timing == "card.target" and event.payload.get("card_use") == int(main_use.id)
    )
    target_event_targets = tuple(int(event.payload["target"]) for event in target_events)

    main_open_event = next(
        (
            int(event.seq)
            for event in events
            if event.timing == "card_use.opened"
            and event.payload.get("card_use") == int(main_use.id)
        ),
        None,
    )
    main_commit_event = next(
        (
            int(event.seq)
            for event in events
            if event.timing == "card_committed"
            and event.payload.get("name") == main_use.logical.name
            and (use_open_seq is None or int(event.seq) > use_open_seq)
        ),
        None,
    )
    main_move_seq: int | None = None
    main_dest_seq: int | None = None
    if main_material is not None:
        main_move_seq = min(
            (
                int(event.seq)
                for event in events
                if event.timing == "cards_moved"
                and _move_matches(
                    event,
                    card=main_material,
                    from_kind="hand",
                    to_kind="processing",
                )
            ),
            default=None,
        )
        if expected_main_destination == "discard":
            main_dest_seq = min(
                (
                    int(event.seq)
                    for event in events
                    if event.timing == "cards_moved"
                    and _move_matches(
                        event,
                        card=main_material,
                        from_kind="processing",
                        to_kind="discard",
                    )
                ),
                default=None,
            )
            actual_destination = (
                "discard" if main_material in state.cards_in(DISCARD) else "missing"
            )
        elif expected_main_destination == "judge:2":
            main_dest_seq = min(
                (
                    int(event.seq)
                    for event in events
                    if event.timing == "cards_moved"
                    and _move_matches(
                        event,
                        card=main_material,
                        from_kind="processing",
                        to_kind="judge",
                        to_owner=P2,
                    )
                ),
                default=None,
            )
            actual_destination = (
                "judge:2"
                if main_material in state.cards_in(ZoneRef(ZoneKind.JUDGE, P2))
                else "missing"
            )
        else:
            actual_destination = "unexpected"
    else:
        actual_destination = (
            "none"
            if main_use.logical.generated_by is not None and main_use.logical.materials == ()
            else "unexpected"
        )

    effect_frame_ids = {
        effect.resolution for effect in main_effects if effect.resolution is not None
    }
    effect_parents_ok = all(
        effect.resolution is not None
        and resolutions.get(effect.resolution).parent == main_use.resolution
        for effect in main_effects
    )
    effect_open_seqs = tuple(
        resolution_seq(effect.resolution, "opened")
        for effect in main_effects
        if effect.resolution is not None
    )
    effect_close_seqs = tuple(
        resolution_seq(effect.resolution, "closed")
        for effect in main_effects
        if effect.resolution is not None
    )
    first_effect_open = min(effect_open_seqs, default=None)
    last_effect_close = max(effect_close_seqs, default=None)

    secondary_nested = True
    secondary_settled = True
    for secondary in secondary_uses:
        if secondary.resolution is None:
            secondary_nested = False
            continue
        open_seq = resolution_seq(secondary.resolution, "opened")
        close_seq = resolution_seq(secondary.resolution, "closed")
        lineage_ids = {frame.id for frame in resolutions.lineage(secondary.resolution)}
        if not (lineage_ids & effect_frame_ids):
            secondary_nested = False
        if (
            first_effect_open is not None
            and last_effect_close is not None
            and not (first_effect_open < open_seq < close_seq < last_effect_close)
        ):
            secondary_nested = False
        for material in secondary.logical.materials:
            if material in state.cards_in(PROCESSING) or material not in state.cards_in(DISCARD):
                secondary_settled = False

    targets_expected_for_nullify = (
        []
        if not nullifications
        else [main_effects[0].id] + [item.effect.id for item in nullifications[:-1]]
    )
    actual_nullify_targets = [item.effect.target_effect for item in nullifications]
    nullification_links_ok = actual_nullify_targets == targets_expected_for_nullify

    pending_effects = sum(1 for effect in main_effects if ledger.is_pending(effect))
    pending_effects += sum(1 for item in nullifications if ledger.is_pending(item.effect))
    sequence = (
        use_open_seq,
        main_move_seq,
        main_commit_event,
        main_open_event,
        None if not target_events else int(target_events[0].seq),
        None if not target_events else int(target_events[-1].seq),
        first_effect_open,
        last_effect_close,
        main_dest_seq,
        use_close_seq,
    )
    observation = MatrixObservation(
        scenario=scenario,
        opened_uses=opened_uses,
        committed_names=committed_names,
        target_event_targets=target_event_targets,
        main_use=(
            int(main_use.user),
            main_use.logical.name,
            main_use.logical.operation.value,
            tuple(int(card) for card in main_use.logical.materials),
            tuple(int(player) for player in main_use.targets),
            None if main_use.logical.source_skill is None else str(main_use.logical.source_skill),
            main_use.logical.generated_by,
        ),
        main_effects=tuple(
            (int(effect.target), int(effect.order))
            for effect in main_effects
            if effect.target is not None
        ),
        main_effect_parents_ok=effect_parents_ok,
        secondary_uses=tuple(
            (use.logical.name, use.logical.operation.value) for use in secondary_uses
        ),
        nested_uses_in_scope=secondary_nested,
        secondary_materials_settled=secondary_settled,
        nullification_links_ok=nullification_links_ok,
        sequence=sequence,
        main_destination=actual_destination,
        pending_effects=pending_effects,
        resolutions_empty=resolutions.stack == (),
        health=health,
        invariants_clean=state.invariant_violations() == [],
    )
    return observation


def _violations(observation: MatrixObservation, expected: MatrixExpectation) -> set[str]:
    violations: set[str] = set()
    if observation.scenario != expected.scenario:
        return {"M0_SCENARIO"}
    if observation.opened_uses != expected.opened_uses:
        violations.add("M1_OPENED_FACTS")
    if observation.committed_names != expected.committed_names:
        violations.add("M2_COMMIT_FACTS")
    if observation.target_event_targets != expected.target_event_targets:
        violations.add("M3_TARGET_ORDER")
    if observation.main_use != expected.main_use:
        violations.add("M3_MAIN_USE")
    if observation.main_effects != expected.main_effects:
        violations.add("M3_EFFECT_TARGET_ORDER")
    if not observation.main_effect_parents_ok:
        violations.add("M3_EFFECT_FRAME_PARENT")
    if observation.secondary_uses != expected.secondary_uses:
        violations.add("M4_RESPONSE_USES")
    if not observation.nested_uses_in_scope:
        violations.add("M4_NESTED_SCOPE")
    if not observation.secondary_materials_settled:
        violations.add("M4_RESPONSE_SETTLEMENT")
    if not observation.nullification_links_ok:
        violations.add("M4_NULLIFICATION_LINK")
    if observation.main_destination != expected.main_destination:
        violations.add("M5_MAIN_DESTINATION")

    (
        use_open,
        main_move,
        commit,
        opened,
        first_target,
        last_target,
        first_effect_open,
        last_effect_close,
        main_dest,
        use_close,
    ) = observation.sequence

    def integer_values(
        values: tuple[int | None, ...],
    ) -> tuple[int, ...] | None:
        if any(value is None for value in values):
            return None
        return tuple(value for value in values if value is not None)

    if expected.scenario == "delayed_indulgence":
        ordered = integer_values(
            (use_open, main_move, commit, opened, first_target, last_target, main_dest, use_close)
        )
        if ordered is None or first_effect_open is not None or last_effect_close is not None:
            violations.add("M2_SEQUENCE")
        else:
            start, move, paid, announced, first, last, placed, end = ordered
            if not start < move < paid < announced < first <= last < placed < end:
                violations.add("M2_SEQUENCE")
    elif expected.has_physical_commit:
        ordered = integer_values(
            (
                use_open,
                main_move,
                commit,
                opened,
                first_target,
                last_target,
                first_effect_open,
                last_effect_close,
                main_dest,
                use_close,
            )
        )
        if ordered is None:
            violations.add("M2_SEQUENCE")
        else:
            (
                use_open_value,
                main_move_value,
                commit_value,
                opened_value,
                first_target_value,
                last_target_value,
                first_effect_open_value,
                last_effect_close_value,
                main_dest_value,
                use_close_value,
            ) = ordered
            if not (
                use_open_value
                < main_move_value
                < commit_value
                < opened_value
                < first_target_value
                <= last_target_value
                < first_effect_open_value
                <= last_effect_close_value
                < main_dest_value
                < use_close_value
            ):
                violations.add("M2_SEQUENCE")
    else:
        ordered = integer_values(
            (
                use_open,
                opened,
                first_target,
                last_target,
                first_effect_open,
                last_effect_close,
                use_close,
            )
        )
        if ordered is None or main_move is not None or commit is not None or main_dest is not None:
            violations.add("M2_SEQUENCE")
        else:
            (
                use_open_value,
                opened_value,
                first_target_value,
                last_target_value,
                first_effect_open_value,
                last_effect_close_value,
                use_close_value,
            ) = ordered
            if not (
                use_open_value
                < opened_value
                < first_target_value
                <= last_target_value
                < first_effect_open_value
                <= last_effect_close_value
                < use_close_value
            ):
                violations.add("M2_SEQUENCE")

    if observation.health != expected.health:
        violations.add("M5_HEALTH")
    if (
        observation.pending_effects
        or not observation.resolutions_empty
        or not observation.invariants_clean
    ):
        violations.add("M6_CLOSURE")
    return violations


def _physical_slash_evade() -> tuple[MatrixObservation, MatrixExpectation]:
    runtime, rules, recorder, ids = _basic_runtime(
        {1: (SLASH,), 2: (EVADE,)},
        seats=(1, 2),
        policies={P2: ScriptedPolicy(_accept_first)},
    )
    slash, evade = ids[1][0], ids[2][0]
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, BasicCardRules(runtime).use_slash(P1, slash, P2))
    secondary = (outcome.response_use,) if outcome.response_use is not None else ()
    expected = MatrixExpectation(
        scenario="physical_slash_evade",
        opened_uses=((SLASH, int(P1), "use", (int(slash),), (int(P2),), None, None),),
        committed_names=(SLASH, EVADE),
        target_event_targets=(int(P2),),
        main_use=(int(P1), SLASH, "use", (int(slash),), (int(P2),), None, None),
        main_effects=((int(P2), 0),),
        secondary_uses=((EVADE, "play"),),
        main_destination="discard",
        health=(4, 4),
        has_physical_commit=True,
    )
    observation = _observe_scenario(
        scenario="physical_slash_evade",
        runtime=runtime,
        rules=rules,
        recorder=recorder,
        main_use=outcome.use,
        main_effects=outcome.effects,
        main_material=slash,
        expected_main_destination="discard",
        secondary_uses=secondary,
        nullifications=(),
        health=(4, 4),
        expected=expected,
    )
    assert evade not in runtime.state.hand(P2)
    return observation, expected


def _multi_target_nullify() -> tuple[MatrixObservation, MatrixExpectation]:
    runtime, rules, recorder, ids = _basic_runtime(
        {1: (SAVAGE,), 2: (NULLIFY,), 3: ()},
        seats=(1, 2, 3),
        policies={P2: ScriptedPolicy(_accept_first)},
    )
    savage = ids[1][0]
    nullify = ids[2][0]
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, TrickCardRules(runtime).use_savage(P1, savage))
    secondary = tuple(
        rules.context.card_uses.use(item.effect.use) for item in outcome.nullifications
    )
    expected = MatrixExpectation(
        scenario="multi_target_nullify",
        opened_uses=(
            (SAVAGE, int(P1), "use", (int(savage),), (int(P2), int(P3)), None, None),
            (NULLIFY, int(P2), "use", (int(nullify),), (), None, None),
        ),
        committed_names=(SAVAGE, NULLIFY),
        target_event_targets=(int(P2), int(P3)),
        main_use=(int(P1), SAVAGE, "use", (int(savage),), (int(P2), int(P3)), None, None),
        main_effects=((int(P2), 0), (int(P3), 1)),
        secondary_uses=((NULLIFY, "use"),),
        main_destination="discard",
        health=(4, 4, 3),
        has_physical_commit=True,
    )
    observation = _observe_scenario(
        scenario="multi_target_nullify",
        runtime=runtime,
        rules=rules,
        recorder=recorder,
        main_use=outcome.use,
        main_effects=outcome.effects,
        main_material=savage,
        expected_main_destination="discard",
        secondary_uses=secondary,
        nullifications=outcome.nullifications,
        health=(4, 4, 3),
        expected=expected,
    )
    assert nullify not in runtime.state.hand(P2)
    return observation, expected


def _generated_duel() -> tuple[MatrixObservation, MatrixExpectation]:
    CAPTURED.clear()
    runtime, rules, recorder, _ids = _basic_runtime(
        {1: (), 2: (), 3: ()},
        seats=(1, 2, 3),
        triggers=_book(_GeneratedDuelCauser),
    )
    runtime.state.players[P1].skills.append(SkillGrant(1, GEN_DUEL))
    enter_play(runtime, 1, 1)
    action = next(
        action
        for action in generate_play_actions(rules, P1).iter_actions()
        if isinstance(action, UseActive) and action.skill == GEN_DUEL
    )
    drive(runtime, execute_play_action(rules, P1, action))
    execution = CAPTURED[0]
    assert isinstance(execution.outcome, GeneratedDuelUseOutcome)
    expected = MatrixExpectation(
        scenario="generated_duel",
        opened_uses=((DUEL, int(P2), "use", (), (int(P3),), None, str(GEN_DUEL)),),
        committed_names=(),
        target_event_targets=(int(P3),),
        main_use=(int(P2), DUEL, "use", (), (int(P3),), None, str(GEN_DUEL)),
        main_effects=((int(P3), 0),),
        secondary_uses=(),
        main_destination="none",
        health=(4, 4, 3),
        has_physical_commit=False,
    )
    observation = _observe_scenario(
        scenario="generated_duel",
        runtime=runtime,
        rules=rules,
        recorder=recorder,
        main_use=execution.use,
        main_effects=execution.effects,
        main_material=None,
        expected_main_destination="none",
        secondary_uses=(),
        nullifications=(),
        health=(4, 4, 3),
        expected=expected,
    )
    return observation, expected


def _delayed_indulgence() -> tuple[MatrixObservation, MatrixExpectation]:
    runtime, rules, recorder, ids = _basic_runtime(
        {1: (INDULGENCE,), 2: (), 3: ()},
        seats=(1, 2, 3),
    )
    indulgence = ids[1][0]
    enter_play(runtime, 1, 1)
    outcome = drive(runtime, TrickCardRules(runtime).use_indulgence(P1, indulgence, P2))
    assert isinstance(outcome, DelayedTrickUseOutcome)
    expected = MatrixExpectation(
        scenario="delayed_indulgence",
        opened_uses=((INDULGENCE, int(P1), "use", (int(indulgence),), (int(P2),), None, None),),
        committed_names=(INDULGENCE,),
        target_event_targets=(int(P2),),
        main_use=(int(P1), INDULGENCE, "use", (int(indulgence),), (int(P2),), None, None),
        main_effects=(),
        secondary_uses=(),
        main_destination="judge:2",
        health=(4, 4, 4),
        has_physical_commit=True,
    )
    observation = _observe_scenario(
        scenario="delayed_indulgence",
        runtime=runtime,
        rules=rules,
        recorder=recorder,
        main_use=outcome.use,
        main_effects=outcome.effects,
        main_material=indulgence,
        expected_main_destination="judge:2",
        secondary_uses=(),
        nullifications=(),
        health=(4, 4, 4),
        expected=expected,
    )
    return observation, expected


def _converted_dismantle() -> tuple[MatrixObservation, MatrixExpectation]:
    runtime, rules, recorder, _ids = _basic_runtime(
        {1: (), 2: ("桃",), 3: ()},
        seats=(1, 2, 3),
        policies={P1: ScriptedPolicy(_accept_first)},
        triggers=_book(GanNing),
    )
    state = runtime.state
    black = next(
        card
        for card in state.cards_in(DECK)
        if is_black(state.cards[card]) and state.cards[card].name not in {"过河拆桥", "顺手牵羊"}
    )
    state.move_cards((black,), ZoneRef(ZoneKind.HAND, P1))
    state.players[P1].skills.append(SkillGrant(1, QIXI))
    enter_play(runtime, P1, 1)
    request = next(
        action
        for action in generate_play_actions(rules, P1).iter_actions()
        if isinstance(action, UseCardRequest)
        and action.name == "过河拆桥"
        and action.source_skill == QIXI
    )
    execution = drive(runtime, use_card(rules, request))
    assert isinstance(execution.outcome, AreaTrickUseOutcome)
    expected = MatrixExpectation(
        scenario="converted_dismantle",
        opened_uses=(("过河拆桥", int(P1), "use", (int(black),), (int(P2),), str(QIXI), None),),
        committed_names=("过河拆桥",),
        target_event_targets=(int(P2),),
        main_use=(int(P1), "过河拆桥", "use", (int(black),), (int(P2),), str(QIXI), None),
        main_effects=((int(P2), 0),),
        secondary_uses=(),
        main_destination="discard",
        health=(4, 4, 4),
        has_physical_commit=True,
    )
    observation = _observe_scenario(
        scenario="converted_dismantle",
        runtime=runtime,
        rules=rules,
        recorder=recorder,
        main_use=execution.use,
        main_effects=execution.effects,
        main_material=black,
        expected_main_destination="discard",
        secondary_uses=(),
        nullifications=(),
        health=(4, 4, 4),
        expected=expected,
    )
    return observation, expected


def _scenarios() -> tuple[tuple[MatrixObservation, MatrixExpectation], ...]:
    return (
        _physical_slash_evade(),
        _multi_target_nullify(),
        _generated_duel(),
        _delayed_indulgence(),
        _converted_dismantle(),
    )


def test_common_card_use_window_matrix_matches_independent_oracle() -> None:
    observations = _scenarios()
    assert {observation.scenario for observation, _ in observations} == {
        "physical_slash_evade",
        "multi_target_nullify",
        "generated_duel",
        "delayed_indulgence",
        "converted_dismantle",
    }
    for observation, expected in observations:
        assert _violations(observation, expected) == set(), (observation.scenario, observation)


def test_card_use_window_matrix_oracle_rejects_counterfactual_mutations() -> None:
    observations = _scenarios()
    by_name = {
        observation.scenario: (observation, expected) for observation, expected in observations
    }
    slash, slash_expected = by_name["physical_slash_evade"]
    assert "M1_OPENED_FACTS" in _violations(replace(slash, opened_uses=()), slash_expected)
    delayed, delayed_expected = _delayed_indulgence()
    assert "M2_SEQUENCE" in _violations(
        replace(delayed, sequence=(*delayed.sequence[:6], 100, 101, *delayed.sequence[8:])),
        delayed_expected,
    )
    assert "M2_SEQUENCE" in _violations(
        replace(delayed, sequence=(*delayed.sequence[:8], None, delayed.sequence[-1])),
        delayed_expected,
    )
    assert "M3_EFFECT_TARGET_ORDER" in _violations(
        replace(delayed, main_effects=((int(P2), 0),)),
        delayed_expected,
    )
    assert "M2_SEQUENCE" in _violations(
        replace(
            slash,
            sequence=(slash.sequence[1], slash.sequence[0], *slash.sequence[2:]),
        ),
        slash_expected,
    )
    assert "M3_TARGET_ORDER" in _violations(
        replace(slash, target_event_targets=(int(P1),)), slash_expected
    )
    assert "M3_EFFECT_FRAME_PARENT" in _violations(
        replace(slash, main_effect_parents_ok=False), slash_expected
    )
    assert "M4_RESPONSE_USES" in _violations(
        replace(slash, secondary_uses=(("闪", "use"),)), slash_expected
    )
    assert "M4_NESTED_SCOPE" in _violations(
        replace(slash, nested_uses_in_scope=False), slash_expected
    )
    assert "M4_RESPONSE_SETTLEMENT" in _violations(
        replace(slash, secondary_materials_settled=False), slash_expected
    )
    assert "M5_MAIN_DESTINATION" in _violations(
        replace(slash, main_destination="judge:2"), slash_expected
    )
    assert "M6_CLOSURE" in _violations(replace(slash, pending_effects=1), slash_expected)

    multi, multi_expected = by_name["multi_target_nullify"]
    assert "M3_TARGET_ORDER" in _violations(
        replace(multi, target_event_targets=tuple(reversed(multi.target_event_targets))),
        multi_expected,
    )
    assert "M4_NULLIFICATION_LINK" in _violations(
        replace(multi, nullification_links_ok=False), multi_expected
    )
    generated, generated_expected = by_name["generated_duel"]
    assert "M2_COMMIT_FACTS" in _violations(
        replace(generated, committed_names=("决斗",)), generated_expected
    )
    converted, converted_expected = by_name["converted_dismantle"]
    assert "M1_OPENED_FACTS" in _violations(
        replace(
            converted,
            opened_uses=(
                (
                    converted.opened_uses[0][0],
                    converted.opened_uses[0][1],
                    converted.opened_uses[0][2],
                    converted.opened_uses[0][3],
                    converted.opened_uses[0][4],
                    None,
                    None,
                ),
            ),
        ),
        converted_expected,
    )


def test_reversed_multi_target_request_has_no_card_use_window_or_trace() -> None:
    runtime, rules, recorder, ids = _basic_runtime(
        {1: ("铁索连环",), 2: (), 3: (), 4: ()},
        seats=(1, 2, 3, 4),
    )
    state = runtime.state
    card = ids[1][0]
    enter_play(runtime, 1, 1)
    before = state.snapshot()
    records = len(recorder.records)
    with pytest.raises(RuleViolation, match="action order"):
        drive(
            runtime,
            use_card(
                rules,
                UseCardRequest(
                    user=P1,
                    name="铁索连环",
                    materials=(card,),
                    targets=(P3, P2),
                    reason="standard_military.tricks/use-Iron-Chain",
                ),
            ),
        )
    assert state.snapshot() == before
    assert len(recorder.records) == records
    assert rules.context.resolutions.stack == ()
    with pytest.raises(ValueError, match="unknown card use"):
        rules.context.card_uses.use(CardUseId(1))
    assert state.invariant_violations() == []
