"""Independent evidence for within-actor response category priority.

Source: ``bahamut-2018.3-16 sn=112`` chapter 2 I.2(3) and the 曹操 example:
when a character can act in one timing the order is 武将技能/效果 >
装备技能/效果 > 使用牌/牌效果 > 流程操作, and once a lower category is
reached the higher category is not reopened. The example specifically has
曹操 try 护驾, then 八卦阵, then a physical 闪; after 八卦阵 is chosen, 护驾
has no later timing.
"""

from __future__ import annotations

import ast
import importlib
import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from generals.cao_cao import HUJIA, CaoCao
from sgs.contracts.choice import ChoiceView, Selection, pick
from sgs.contracts.ids import PlayerId
from sgs.contracts.trace import InvocationRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.experiment import evaluate_admission, load_candidate_catalog, load_ledger
from sgs.rules.domain import Suit
from sgs.rules.sdk import ContentRegistry, ExtensionPackage, RuleBook
from sgs.rules.standard_military.play import BAGUA_REASON
from tests.helpers import ScriptedPolicy, drive, enter_play
from tests.test_standard_military_basic_rules import _runtime

ROOT = Path(__file__).resolve().parents[1]
S0 = ROOT / "rulesets" / "standard-military" / "s0"
MAP_PATH = S0 / "review-map.candidate.json"
P1, P2, P3 = PlayerId(1), PlayerId(2), PlayerId(3)
BLACK_SUITS = frozenset({Suit.SPADE, Suit.CLUB})
DECK = ZoneRef(ZoneKind.DECK)
DISCARD = ZoneRef(ZoneKind.DISCARD)
PROCESSING = ZoneRef(ZoneKind.PROCESSING)
P1_EQUIPMENT = ZoneRef(ZoneKind.EQUIPMENT, P1)


def _book() -> RuleBook:
    registry = ContentRegistry()
    registry.install(
        ExtensionPackage.from_generals(
            name="test.s0-trigger-category",
            version="1",
            generals=(CaoCao,),
        ),
        digest="4" * 64,
    )
    return RuleBook(registry.resolve())


def _options(choice: ChoiceView) -> tuple[Any, ...]:
    if choice.kind == "optional" and len(choice.children) == 1:
        return choice.children[0].options
    if choice.kind == "options":
        return choice.options
    return ()


def _action_kinds(choice: ChoiceView) -> tuple[str, ...]:
    return tuple("" if option.action is None else option.action.kind for option in _options(choice))


class _CategoryChooser:
    """Choose by category while recording every rank/offer it sees."""

    def __init__(self, *, assist: bool, bagua: bool, card: bool) -> None:
        self.accept = {"assist": assist, "bagua": bagua, "card": card}
        self.steps: list[str] = []
        self.card_menu_had_assist = False

    def __call__(self, _observation: Any, request: Any, choice: ChoiceView) -> Selection:
        if request.context.player != P1:
            return Selection("none")
        kinds = _action_kinds(choice)
        if "assist_response" in kinds:
            step = "assist"
            self.steps.append(step)
            if not self.accept[step]:
                return Selection("none")
            option = next(
                item
                for item in _options(choice)
                if item.action is not None and item.action.kind == "assist_response"
            )
            return Selection("some", items=(pick(option.handle),))
        if request.context.reason == BAGUA_REASON:
            step = "bagua"
            self.steps.append(step)
            assert choice.kind == "options" and len(choice.options) == 2
            return pick(choice.options[0 if self.accept[step] else 1].handle)
        if "commit_card" in kinds:
            step = "card"
            self.steps.append(step)
            self.card_menu_had_assist = self.card_menu_had_assist or ("assist_response" in kinds)
            if not self.accept[step]:
                return Selection("none")
            option = next(
                item
                for item in _options(choice)
                if item.action is not None and item.action.kind == "commit_card"
            )
            return Selection("some", items=(pick(option.handle),))
        return Selection("none")


@dataclass(frozen=True, slots=True)
class CategoryScenario:
    name: str
    own_hand: tuple[str, ...]
    helper_hand: tuple[str, ...]
    top_color: str | None
    accept_assist: bool
    accept_bagua: bool
    accept_card: bool


SCENARIOS: dict[str, CategoryScenario] = {
    "skill_declined_equipment_declined_card": CategoryScenario(
        "skill_declined_equipment_declined_card",
        own_hand=("闪",),
        helper_hand=("闪",),
        top_color=None,
        accept_assist=False,
        accept_bagua=False,
        accept_card=True,
    ),
    "no_provider_equipment_black_card": CategoryScenario(
        "no_provider_equipment_black_card",
        own_hand=("闪",),
        helper_hand=(),
        top_color="black",
        accept_assist=True,
        accept_bagua=True,
        accept_card=True,
    ),
    "helper_skill_short_circuits_equipment": CategoryScenario(
        "helper_skill_short_circuits_equipment",
        own_hand=("闪",),
        helper_hand=("闪",),
        top_color="black",
        accept_assist=True,
        accept_bagua=True,
        accept_card=True,
    ),
    "no_provider_equipment_red_virtual": CategoryScenario(
        "no_provider_equipment_red_virtual",
        own_hand=(),
        helper_hand=(),
        top_color="red",
        accept_assist=True,
        accept_bagua=True,
        accept_card=False,
    ),
}


@dataclass(frozen=True, slots=True)
class CategoryObservation:
    scenario: str
    p1_steps: tuple[str, ...]
    card_menu_had_assist: bool
    evaded: bool
    owner_hand: tuple[str, ...]
    helper_hand: tuple[str, ...]
    armor_equipped: bool
    judgment_red: bool | None
    processing_count: int
    hujia_invocations: tuple[str, ...]


def _force_top_color(runtime: Any, color: str) -> None:
    state = runtime.state
    want_black = color == "black"
    card = next(
        item
        for item in state.cards_in(DECK)
        if (state.cards[item].suit in BLACK_SUITS) is want_black
        and state.cards[item].name != "八卦阵"
    )
    state.move_cards((card,), DISCARD, placement="append")
    state.move_cards((card,), DECK, placement="top")


def _observe(spec: CategoryScenario) -> CategoryObservation:
    chooser = _CategoryChooser(
        assist=spec.accept_assist,
        bagua=spec.accept_bagua,
        card=spec.accept_card,
    )
    runtime, rules, recorder, ids = _runtime(
        {1: spec.own_hand, 2: ("杀",), 3: spec.helper_hand},
        seats=(1, 2, 3),
        triggers=_book(),
        policies={P1: ScriptedPolicy(chooser)},
    )
    state = runtime.state
    state.players[P1].faction = "魏"
    state.players[P3].faction = "魏"
    state.players[P2].faction = "吴"
    runtime.grant_skill(P1, HUJIA)
    bagua = next(card for card in state.cards_in(DECK) if state.cards[card].name == "八卦阵")
    state.move_cards((bagua,), P1_EQUIPMENT)
    if spec.top_color is not None:
        _force_top_color(runtime, spec.top_color)
    enter_play(runtime, 2, 1)
    outcome = drive(runtime, rules.use_slash(P2, ids[2][0], P1))
    return CategoryObservation(
        scenario=spec.name,
        p1_steps=tuple(chooser.steps),
        card_menu_had_assist=chooser.card_menu_had_assist,
        evaded=outcome.evaded,
        owner_hand=tuple(sorted(state.cards[card].name for card in state.hand(P1))),
        helper_hand=tuple(sorted(state.cards[card].name for card in state.hand(P3))),
        armor_equipped=bagua in state.cards_in(P1_EQUIPMENT),
        judgment_red=None if not outcome.bagua_judgments else outcome.bagua_judgments[0].red,
        processing_count=len(state.cards_in(PROCESSING)),
        hujia_invocations=tuple(
            record.status
            for record in recorder.records
            if isinstance(record, InvocationRecord)
            and record.skill == HUJIA
            and record.status in {"committed", "started", "completed", "declined"}
        ),
    )


EXPECTED: dict[str, CategoryObservation] = {
    "skill_declined_equipment_declined_card": CategoryObservation(
        "skill_declined_equipment_declined_card",
        ("assist", "bagua", "card"),
        False,
        True,
        (),
        ("闪",),
        True,
        None,
        0,
        (),
    ),
    "no_provider_equipment_black_card": CategoryObservation(
        "no_provider_equipment_black_card",
        ("assist", "bagua", "card"),
        False,
        True,
        (),
        (),
        True,
        False,
        0,
        ("committed", "started", "completed"),
    ),
    "helper_skill_short_circuits_equipment": CategoryObservation(
        "helper_skill_short_circuits_equipment",
        ("assist",),
        False,
        True,
        ("闪",),
        (),
        True,
        None,
        0,
        ("committed", "started", "completed"),
    ),
    "no_provider_equipment_red_virtual": CategoryObservation(
        "no_provider_equipment_red_virtual",
        ("assist", "bagua"),
        False,
        True,
        (),
        (),
        True,
        True,
        0,
        ("committed", "started", "completed"),
    ),
}


def _violations(actual: CategoryObservation, expected: CategoryObservation) -> set[str]:
    codes: set[str] = set()
    if actual.p1_steps != expected.p1_steps:
        codes.add("TC1")
    if actual.card_menu_had_assist is not expected.card_menu_had_assist:
        codes.add("TC2")
    if actual.evaded != expected.evaded:
        codes.add("TC3")
    if actual.owner_hand != expected.owner_hand or actual.helper_hand != expected.helper_hand:
        codes.add("TC4")
    if actual.armor_equipped != expected.armor_equipped:
        codes.add("TC4")
    if actual.judgment_red != expected.judgment_red:
        codes.add("TC5")
    if actual.processing_count != expected.processing_count:
        codes.add("TC4")
    if actual.hujia_invocations != expected.hujia_invocations:
        codes.add("TC6")
    return codes


def test_response_category_priority_matches_source_oracle() -> None:
    for name, spec in SCENARIOS.items():
        actual = _observe(spec)
        assert _violations(actual, EXPECTED[name]) == set(), name


def test_response_category_mutations_are_rejected_by_same_oracle() -> None:
    for name, spec in SCENARIOS.items():
        actual = _observe(spec)
        valid = EXPECTED[name]
        steps = list(valid.p1_steps)
        if len(steps) >= 2:
            steps[0], steps[1] = steps[1], steps[0]
            assert "TC1" in _violations(actual, replace(valid, p1_steps=tuple(steps)))
        assert "TC2" in _violations(actual, replace(valid, card_menu_had_assist=True))
        assert "TC3" in _violations(actual, replace(valid, evaded=not valid.evaded))
        assert "TC4" in _violations(actual, replace(valid, armor_equipped=False))
        assert "TC4" in _violations(actual, replace(valid, processing_count=1))
        assert "TC5" in _violations(
            actual,
            replace(valid, judgment_red=None if valid.judgment_red is not None else False),
        )
        assert "TC6" in _violations(
            actual,
            replace(valid, hujia_invocations=(*valid.hujia_invocations, "extra")),
        )


def test_category_evidence_is_linked_and_gate_stays_blocked() -> None:
    data = json.loads(MAP_PATH.read_text(encoding="utf-8"))
    review = next(item for item in data["reviews"] if item["id"] == "review.trigger-category-order")
    assert review["obligation"] == "timing:trigger-order"
    verification = review["evidence_verification"]
    assert verification["test_module"] == "tests/test_s0_trigger_category_evidence.py"
    known_tests = _test_nodes()
    for node_id in review["evidence_tests"]:
        assert node_id in known_tests
    for spec in review["implementation"]:
        module_name, attribute = spec.split(":", 1)
        target: Any = importlib.import_module(module_name)
        for part in attribute.split("."):
            assert hasattr(target, part), spec
            target = getattr(target, part)
    catalog = load_candidate_catalog(S0 / "manifest")
    ledger = load_ledger(S0 / "coverage.candidate.json")
    report = evaluate_admission(catalog, ledger)
    assert ledger.entries == ()
    assert catalog.status == "candidate-not-locked"
    assert report.status == "blocked"
    assert (report.required, report.covered) == (130, 0)


def _test_nodes() -> set[str]:
    nodes: set[str] = set()
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                nodes.add(f"tests/{path.name}::{node.name}")
    return nodes
