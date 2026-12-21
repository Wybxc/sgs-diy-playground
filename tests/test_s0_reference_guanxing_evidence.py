"""Independent full-duty evidence for standard/標 诸葛亮 观星 and the full general.

Source: bahamut-2018.3-16 sn=125 standard/標 诸葛亮 (Shu, male, maximum health
3) lists 观星 and locked 空城. At the start of the prepare phase the owner may
put the top X cards of the draw pile face-down into the processing zone
(visible to the owner), where X=min{number of living characters,5}; the owner
then puts any number on top of the draw pile and the rest on the bottom, with
the placement order decided by the owner (sn=117). sn=110 excludes dead
characters from "characters count" and gives the shared draw-pile refill rule.
The oracle derives expected orders, decisions, attribution and terminal
behavior from those clauses and scenario inputs.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Any

from generals.zhuge_liang import GUANXING, KONGCHENG, ZhugeLiang
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.observation import DecisionRequest, Observation
from sgs.contracts.trace import DecisionRecord, EventRecord, InvocationRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.rules.outcome import GameDraw
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, SkillTag
from sgs.rules.standard_military.observation import build_production_observation
from sgs.rules.standard_military.phases import PLAY_PHASE
from tests.helpers import ScriptedPolicy
from tests.test_s0_reference_general_evidence import (
    _book,
    _grant,
    _runtime,
    _start_phase_event,
)

P1, P2 = PlayerId(1), PlayerId(2)
DECK = ZoneRef(ZoneKind.DECK)
DISCARD = ZoneRef(ZoneKind.DISCARD)
PROCESSING = ZoneRef(ZoneKind.PROCESSING)
ACTIVATE_CONTEXT = f"{GUANXING}/activate"
TOP_CONTEXT = f"{GUANXING}/top"
BOTTOM_CONTEXT = f"{GUANXING}/bottom"
ACTIVATE_LABELS = ("发动【观星】", "不发动")
ACCEPT = ("opportunity", "started", "committed", "completed")
DECLINE = ("opportunity", "started", "declined", "completed")


class _GuanxingPolicy:
    def __init__(
        self,
        *,
        accept: bool,
        top_positions: tuple[int, ...],
        bottom_positions: tuple[int, ...] = (),
    ) -> None:
        self.accept = accept
        self.top_positions = top_positions
        self.bottom_positions = bottom_positions
        self.runtime: Any = None
        self.decision_reasons: list[str] = []
        self.activation_labels: tuple[str, ...] = ()
        self.owner_processing: list[tuple[int, ...]] = []
        self.peer_processing: list[tuple[int, ...]] = []

    def __call__(
        self, observation: Observation, request: DecisionRequest, view: ChoiceView
    ) -> Selection:
        reason = request.context.reason
        labels = tuple(option.label for option in view.options)
        self.decision_reasons.append(reason)
        if reason == ACTIVATE_CONTEXT:
            assert view.kind == "options"
            assert labels == ACTIVATE_LABELS
            self.activation_labels = labels
            return pick(view.options[0 if self.accept else 1].handle)
        assert self.accept and self.runtime is not None
        self.owner_processing.append(tuple(card.id for card in observation.processing))
        peer = self.runtime.observer(self.runtime, P2)
        self.peer_processing.append(tuple(card.id for card in peer.processing))
        if reason == TOP_CONTEXT:
            assert view.kind == "subset"
            assert view.minimum == 0 and view.maximum == len(view.options)
            return Selection(
                "list",
                items=tuple(pick(view.options[index].handle) for index in self.top_positions),
            )
        if reason == BOTTOM_CONTEXT:
            assert view.kind == "subset"
            assert view.minimum == len(view.options) == view.maximum
            return Selection(
                "list",
                items=tuple(pick(view.options[index].handle) for index in self.bottom_positions),
            )
        raise AssertionError(f"unexpected decision {reason}")


@dataclass(frozen=True, slots=True)
class GuanxingObservation:
    scenario: str
    invocation_statuses: tuple[str, ...]
    decision_reasons: tuple[str, ...]
    activation_labels: tuple[str, ...]
    owner_processing_slots: tuple[tuple[int, ...], ...]
    peer_processing_slots: tuple[tuple[int, ...], ...]
    move_shape: tuple[tuple[tuple[int, str, str, None], ...], ...]
    deck_after_slots: tuple[int, ...]
    hand_empty: bool
    processing_empty: bool
    all_attributed: bool
    terminal_kind: str | None
    invariants_clean: bool


_EXPECTED: dict[str, dict[str, Any]] = {
    "accepted_all_top_reversed": {
        "statuses": ACCEPT,
        "reasons": (ACTIVATE_CONTEXT, TOP_CONTEXT),
        "viewed": 2,
        "top_positions": (1, 0),
        "bottom_positions": (),
        "terminal": None,
    },
    "accepted_zero_top_order_bottom": {
        "statuses": ACCEPT,
        "reasons": (ACTIVATE_CONTEXT, TOP_CONTEXT, BOTTOM_CONTEXT),
        "viewed": 2,
        "top_positions": (),
        "bottom_positions": (1, 0),
        "terminal": None,
    },
    "accepted_partial_top_and_bottom": {
        "statuses": ACCEPT,
        "reasons": (ACTIVATE_CONTEXT, TOP_CONTEXT, BOTTOM_CONTEXT),
        "viewed": 4,
        "top_positions": (2, 0),
        "bottom_positions": (1, 0),
        "terminal": None,
    },
    "accepted_cap_five": {
        "statuses": ACCEPT,
        "reasons": (ACTIVATE_CONTEXT, TOP_CONTEXT, BOTTOM_CONTEXT),
        "viewed": 5,
        "top_positions": (4,),
        "bottom_positions": (3, 2, 1, 0),
        "terminal": None,
    },
    "accepted_dead_excluded": {
        "statuses": ACCEPT,
        "reasons": (ACTIVATE_CONTEXT, TOP_CONTEXT),
        "viewed": 2,
        "top_positions": (0, 1),
        "bottom_positions": (),
        "terminal": None,
    },
    "declined": {
        "statuses": DECLINE,
        "reasons": (ACTIVATE_CONTEXT,),
        "viewed": 0,
        "top_positions": (),
        "bottom_positions": (),
        "terminal": None,
    },
    "short_deck_draw": {
        "statuses": ("opportunity", "started", "committed", "terminated"),
        "reasons": (ACTIVATE_CONTEXT,),
        "viewed": 0,
        "top_positions": (),
        "bottom_positions": (),
        "terminal": "draw",
    },
}


def _expected_deck_slots(
    *,
    total: int,
    viewed: int,
    top_positions: tuple[int, ...],
    bottom_positions: tuple[int, ...],
) -> tuple[int, ...]:
    remaining = tuple(index for index in range(viewed) if index not in top_positions)
    bottom = tuple(remaining[index] for index in bottom_positions) if remaining else ()
    return (*top_positions, *range(viewed, total), *bottom)


def _violations(observation: GuanxingObservation) -> set[str]:
    expected = _EXPECTED.get(observation.scenario)
    if expected is None:
        return {"W0_SCENARIO"}
    violations: set[str] = set()
    if observation.invocation_statuses != expected["statuses"]:
        violations.add("W1_INVOCATION")
    if observation.decision_reasons != expected["reasons"]:
        violations.add("W2_DECISIONS")
    if observation.activation_labels != ACTIVATE_LABELS:
        violations.add("W3_LABELS")
    viewed = expected["viewed"]
    viewed_slots = tuple(range(viewed))
    if expected["reasons"] == (ACTIVATE_CONTEXT,):
        expected_owner: tuple[tuple[int, ...], ...] = ()
    else:
        selection_count = 2 if len(expected["reasons"]) == 3 else 1
        expected_owner = (viewed_slots,) * selection_count
    if observation.owner_processing_slots != expected_owner:
        violations.add("W4_OWNER_PRIVACY")
    if observation.peer_processing_slots != ((),) * len(expected_owner):
        violations.add("W5_PEER_PRIVACY")
    total = len(observation.deck_after_slots)
    expected_deck = _expected_deck_slots(
        total=total,
        viewed=viewed,
        top_positions=expected["top_positions"],
        bottom_positions=expected["bottom_positions"],
    )
    if observation.deck_after_slots != expected_deck:
        violations.add("W6_DECK_ORDER")
    if viewed:
        top = expected["top_positions"]
        bottom = tuple(index for index in viewed_slots if index not in top)
        if bottom:
            remaining = tuple(index for index in viewed_slots if index not in top)
            bottom_order = tuple(remaining[index] for index in expected["bottom_positions"])
        else:
            bottom_order = ()
        expected_moves: list[tuple[tuple[int, str, str, None], ...]] = [
            tuple((index, "deck", "processing", None) for index in viewed_slots)
        ]
        if top:
            expected_moves.append(tuple((index, "processing", "deck", None) for index in top))
        if bottom_order:
            expected_moves.append(
                tuple((index, "processing", "deck", None) for index in bottom_order)
            )
        expected_move_shape = tuple(expected_moves)
    else:
        expected_move_shape = ()
    if observation.move_shape != expected_move_shape:
        violations.add("W7_MOVES")
    if not observation.hand_empty:
        violations.add("W8_HAND")
    if not observation.processing_empty:
        violations.add("W9_PROCESSING")
    if not observation.all_attributed:
        violations.add("W10_ATTRIBUTION")
    if observation.terminal_kind != expected["terminal"]:
        violations.add("W11_TERMINAL")
    if not observation.invariants_clean:
        violations.add("W12_INVARIANTS")
    return violations


@dataclass(frozen=True, slots=True)
class _Scenario:
    seats: tuple[int, ...] = (1, 2)
    dead: tuple[int, ...] = ()
    accept: bool = True
    top_positions: tuple[int, ...] = ()
    bottom_positions: tuple[int, ...] = ()
    short_deck: bool = False


_SCENARIOS: dict[str, _Scenario] = {
    "accepted_all_top_reversed": _Scenario(top_positions=(1, 0)),
    "accepted_zero_top_order_bottom": _Scenario(
        top_positions=(),
        bottom_positions=(1, 0),
    ),
    "accepted_partial_top_and_bottom": _Scenario(
        seats=(1, 2, 3, 4),
        top_positions=(2, 0),
        bottom_positions=(1, 0),
    ),
    "accepted_cap_five": _Scenario(
        seats=(1, 2, 3, 4, 5, 6, 7, 8),
        top_positions=(4,),
        bottom_positions=(3, 2, 1, 0),
    ),
    "accepted_dead_excluded": _Scenario(seats=(1, 2, 3), dead=(3,), top_positions=(0, 1)),
    "declined": _Scenario(accept=False),
    "short_deck_draw": _Scenario(short_deck=True),
}


def _run(scenario: str) -> GuanxingObservation:
    spec = _SCENARIOS[scenario]
    policy = _GuanxingPolicy(
        accept=spec.accept,
        top_positions=spec.top_positions,
        bottom_positions=spec.bottom_positions,
    )
    runtime, recorder, _ids = _runtime(
        {},
        seats=spec.seats,
        book=_book(ZhugeLiang),
        policy=ScriptedPolicy(policy),
    )
    policy.runtime = runtime
    state = runtime.state
    initial_deck = state.cards_in(DECK)
    slot_of = {card: index for index, card in enumerate(initial_deck)}
    for seat in spec.dead:
        state.players[PlayerId(seat)].alive = False
    if spec.short_deck:
        state.move_cards(initial_deck[1:], ZoneRef(ZoneKind.HAND, P2))
    _grant(state, P1, GUANXING)
    runtime.set_phase_context(1, P1, "prepare")
    runtime.observer = build_production_observation
    _start_phase_event(runtime, P1, "prepare")
    invocations = [
        record
        for record in recorder.records
        if isinstance(record, InvocationRecord) and record.skill == GUANXING
    ]
    invocation_ids = {record.invocation_id for record in invocations}
    decisions = [
        record
        for record in recorder.records
        if isinstance(record, DecisionRecord) and record.source_skill == GUANXING
    ]
    moved = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord)
        and record.timing == "cards_moved"
        and record.source_skill == GUANXING
    ]
    all_attributed = all(
        record.invocation_id is not None and record.invocation_id in invocation_ids
        for record in (*decisions, *moved)
    )
    move_shape = tuple(
        tuple(
            (
                slot_of[CardId(int(item["card"]))],
                str(item["from_kind"]),
                str(item["to_kind"]),
                None,
            )
            for item in record.payload["moves"]
        )
        for record in moved
    )
    return GuanxingObservation(
        scenario=scenario,
        invocation_statuses=tuple(record.status for record in invocations),
        decision_reasons=tuple(record.context for record in decisions),
        activation_labels=policy.activation_labels,
        owner_processing_slots=tuple(
            tuple(slot_of[CardId(card)] for card in snapshot)
            for snapshot in policy.owner_processing
        ),
        peer_processing_slots=tuple(
            tuple(slot_of[CardId(card)] for card in snapshot) for snapshot in policy.peer_processing
        ),
        move_shape=move_shape,
        deck_after_slots=tuple(slot_of[card] for card in state.cards_in(DECK)),
        hand_empty=state.hand(P1) == (),
        processing_empty=state.cards_in(PROCESSING) == (),
        all_attributed=all_attributed,
        terminal_kind="draw" if isinstance(runtime.terminal, GameDraw) else None,
        invariants_clean=state.invariant_violations() == [],
    )


def test_guanxing_production_scenarios_match_source_oracle() -> None:
    for scenario in _EXPECTED:
        observation = _run(scenario)
        assert _violations(observation) == set(), (scenario, observation)


def test_guanxing_scope_requires_owner_prepare_phase_survival_and_grant() -> None:
    for phase, actor, grant in (
        (PLAY_PHASE, P1, True),
        ("prepare", P2, True),
        ("prepare", P1, False),
    ):
        policy = _GuanxingPolicy(accept=True, top_positions=())
        runtime, recorder, _ids = _runtime(
            {},
            seats=(1, 2),
            book=_book(ZhugeLiang),
            policy=ScriptedPolicy(policy),
        )
        policy.runtime = runtime
        if grant:
            _grant(runtime.state, P1, GUANXING)
        runtime.set_phase_context(1, actor, phase)
        _start_phase_event(runtime, actor, phase)
        assert not [
            record
            for record in recorder.records
            if isinstance(record, InvocationRecord) and record.skill == GUANXING
        ]
        assert policy.decision_reasons == []
    policy = _GuanxingPolicy(accept=True, top_positions=())
    runtime, recorder, _ids = _runtime(
        {},
        seats=(1, 2),
        book=_book(ZhugeLiang),
        policy=ScriptedPolicy(policy),
    )
    state = runtime.state
    _grant(state, P1, GUANXING)
    state.players[P1].alive = False
    runtime.set_phase_context(1, P2, "prepare")
    _start_phase_event(runtime, P2, "prepare")
    assert policy.decision_reasons == []


def test_guanxing_refill_keeps_existing_top_and_conserves_cards() -> None:
    policy = _GuanxingPolicy(accept=True, top_positions=(), bottom_positions=(1, 0))
    runtime, recorder, _ids = _runtime(
        {},
        seats=(1, 2),
        book=_book(ZhugeLiang),
        policy=ScriptedPolicy(policy),
    )
    policy.runtime = runtime
    state = runtime.state
    original = state.cards_in(DECK)
    kept_top = original[0]
    recycled = original[1:4]
    state.move_cards(original[4:], ZoneRef(ZoneKind.HAND, P2))
    state.move_cards(recycled, DISCARD)
    _grant(state, P1, GUANXING)
    runtime.set_phase_context(1, P1, "prepare")
    runtime.observer = build_production_observation
    _start_phase_event(runtime, P1, "prepare")
    final_deck = state.cards_in(DECK)
    assert len(final_deck) == 4
    assert state.cards_in(PROCESSING) == ()
    assert state.hand(P1) == ()
    assert final_deck[-1] == kept_top
    assert set(final_deck[:-1]) == set(recycled)
    view_events = [
        record
        for record in recorder.records
        if isinstance(record, EventRecord)
        and record.timing == "cards_moved"
        and record.source_skill == GUANXING
    ]
    reveal = next(
        record.payload["moves"]
        for record in view_events
        if any(move["to_kind"] == "processing" for move in record.payload["moves"])
    )
    assert next(move["card"] for move in reveal) == kept_top
    assert len(reveal) == 2
    assert state.invariant_violations() == []


def test_guanxing_oracle_rejects_counterfactual_mutations() -> None:
    valid = _run("accepted_partial_top_and_bottom")
    assert _violations(valid) == set()
    for mutated, code in (
        (replace(valid, scenario="unknown"), "W0_SCENARIO"),
        (replace(valid, invocation_statuses=DECLINE), "W1_INVOCATION"),
        (replace(valid, decision_reasons=(ACTIVATE_CONTEXT,)), "W2_DECISIONS"),
        (replace(valid, activation_labels=("是", "否")), "W3_LABELS"),
        (replace(valid, owner_processing_slots=()), "W4_OWNER_PRIVACY"),
        (replace(valid, peer_processing_slots=(((0,),),)), "W5_PEER_PRIVACY"),
        (replace(valid, deck_after_slots=tuple(reversed(valid.deck_after_slots))), "W6_DECK_ORDER"),
        (replace(valid, move_shape=()), "W7_MOVES"),
        (replace(valid, hand_empty=False), "W8_HAND"),
        (replace(valid, processing_empty=False), "W9_PROCESSING"),
        (replace(valid, all_attributed=False), "W10_ATTRIBUTION"),
        (replace(valid, terminal_kind="draw"), "W11_TERMINAL"),
        (replace(valid, invariants_clean=False), "W12_INVARIANTS"),
    ):
        assert code in _violations(mutated)


@dataclass(frozen=True, slots=True)
class ZhugeLiangDefinitionFact:
    name: str
    faction: str
    max_health: int
    skill_ids: tuple[str, ...]
    skill_names: tuple[str, ...]
    tags: tuple[frozenset[SkillTag], ...]


def _definition_violations(fact: ZhugeLiangDefinitionFact) -> set[str]:
    violations: set[str] = set()
    if fact.name != "诸葛亮":
        violations.add("ZD1_NAME")
    if fact.faction != "蜀":
        violations.add("ZD2_FACTION")
    if fact.max_health != 3:
        violations.add("ZD3_HEALTH")
    if fact.skill_ids != (str(GUANXING), str(KONGCHENG)):
        violations.add("ZD4_SKILLS")
    if fact.skill_names != ("观星", "空城"):
        violations.add("ZD5_SKILL_NAMES")
    if fact.tags != (frozenset(), frozenset({SkillTag.LOCKED})):
        violations.add("ZD6_TAGS")
    return violations


def test_zhuge_liang_full_definition_matches_source_oracle() -> None:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-guanxing-definition",
            version="1",
            generals=(ZhugeLiang,),
        ),
        digest="f" * 64,
    )
    bundle = registry.resolve()
    definition = bundle.general("诸葛亮")
    fact = ZhugeLiangDefinitionFact(
        definition.name,
        definition.faction,
        definition.max_health,
        tuple(str(skill) for skill in definition.skills),
        tuple(bundle.skill(skill).display_name for skill in definition.skills),
        tuple(bundle.skill(skill).tags for skill in definition.skills),
    )
    assert definition.initial_skills == (GUANXING, KONGCHENG)
    assert definition.gender == "male"
    assert _definition_violations(fact) == set()
    for mutated, code in (
        (replace(fact, name="卧龙"), "ZD1_NAME"),
        (replace(fact, faction="魏"), "ZD2_FACTION"),
        (replace(fact, max_health=4), "ZD3_HEALTH"),
        (replace(fact, skill_ids=(str(KONGCHENG),)), "ZD4_SKILLS"),
        (replace(fact, skill_names=("空城", "观星")), "ZD5_SKILL_NAMES"),
        (
            replace(
                fact,
                tags=(frozenset({SkillTag.LOCKED}), frozenset()),
            ),
            "ZD6_TAGS",
        ),
    ):
        assert code in _definition_violations(mutated)


def test_zhuge_liang_compiled_skill_order_and_tags_match_source() -> None:
    compiled = ZhugeLiang.compile()
    assert [skill.id for skill in compiled.skills] == [GUANXING, KONGCHENG]
    assert [skill.display_name for skill in compiled.skills] == ["观星", "空城"]
    assert compiled.skills[0].tags == frozenset()
    assert compiled.skills[1].tags == frozenset({SkillTag.LOCKED})
    assert len(compiled.skills[0].triggers) == 1
    assert len(compiled.skills[1].target_rules) == 1
