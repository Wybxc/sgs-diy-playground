"""Independent conformance evidence for production nested 无懈可击 chains."""

from __future__ import annotations

import ast
import importlib
import json
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from sgs.contracts.choice import Selection
from sgs.contracts.ids import CardId, PlayerId
from sgs.contracts.trace import DecisionRecord
from sgs.engine.state import ZoneKind, ZoneRef
from sgs.experiment import evaluate_admission, load_candidate_catalog, load_ledger
from sgs.rules.standard_military.tricks import (
    INSIGHT,
    NULLIFY,
    TrickUseOutcome,
    TrickUseStatus,
)
from tests.helpers import drive, enter_play
from tests.test_standard_military_tricks import (
    P1,
    _responder_runtime,
)

ROOT = Path(__file__).resolve().parents[1]
S0 = ROOT / "rulesets" / "standard-military" / "s0"
MAP_PATH = S0 / "review-map.candidate.json"
DECK = ZoneRef(ZoneKind.DECK)
DISCARD = ZoneRef(ZoneKind.DISCARD)
PROCESSING = ZoneRef(ZoneKind.PROCESSING)


@dataclass(frozen=True, slots=True)
class NullificationChainObservation:
    base_card: CardId
    committed_chain: tuple[CardId, ...]
    effectiveness: tuple[bool, ...]
    effect_links_valid: bool
    status: str
    discard: tuple[CardId, ...]
    drawn: tuple[CardId, ...]
    initial_deck: tuple[CardId, ...]
    processing: tuple[CardId, ...]
    observed_processing_prefixes: tuple[tuple[CardId, ...], ...]
    expected_processing_prefixes: tuple[tuple[CardId, ...], ...]
    pending_effects: int


def _chain_violations(observation: NullificationChainObservation) -> set[str]:
    """Check distilled source constraints without calling production settlement."""

    violations: set[str] = set()
    length = len(observation.committed_chain)
    expected_effectiveness = tuple((length - index) % 2 == 1 for index in range(length))
    if observation.effectiveness != expected_effectiveness:
        violations.add("N1")
    if not observation.effect_links_valid:
        violations.add("N2")
    if observation.observed_processing_prefixes != observation.expected_processing_prefixes:
        violations.add("N2")
    expected_discard = (*reversed(observation.committed_chain), observation.base_card)
    if observation.discard != expected_discard or observation.processing:
        violations.add("N3")
    base_takes_effect = length % 2 == 0
    expected_drawn = observation.initial_deck[:2] if base_takes_effect else ()
    expected_status = (
        TrickUseStatus.DRAWN.value if base_takes_effect else TrickUseStatus.NULLIFIED.value
    )
    if observation.drawn != expected_drawn or observation.status != expected_status:
        violations.add("N4")
    if observation.pending_effects:
        violations.add("N4")
    return violations


def _run_chain(
    *,
    hands: dict[int, tuple[str, ...]],
    actions: tuple[tuple[int, str | None], ...],
) -> NullificationChainObservation:
    runtime, rules, recorder, ids, responder = _responder_runtime(hands)
    state = runtime.state
    insight = ids[1][0]
    remaining = {player: list(cards) for player, cards in ids.items()}
    script: list[tuple[PlayerId, CardId | None]] = []
    used_cards: list[CardId] = []
    for raw_player, name in actions:
        player = PlayerId(raw_player)
        if name is None:
            script.append((player, None))
            continue
        card = next(
            candidate for candidate in remaining[raw_player] if state.cards[candidate].name == name
        )
        remaining[raw_player].remove(card)
        script.append((player, card))
        used_cards.append(card)
    committed_chain = tuple(used_cards)
    responder.script.extend(script)
    enter_play(runtime, 1, 1)
    initial_deck = state.cards_in(DECK)
    expected_prefixes: list[tuple[CardId, ...]] = []
    used_so_far: list[CardId] = []
    for _player, action in script:
        expected_prefixes.append((insight, *used_so_far))
        if action is not None:
            used_so_far.append(action)
    assert tuple(used_so_far) == committed_chain

    outcome = drive(runtime, rules.use_insight(P1, insight))
    assert isinstance(outcome, TrickUseOutcome)
    decisions = [record for record in recorder.records if isinstance(record, DecisionRecord)]
    assert len(decisions) == len(responder.observations) == len(script)
    observed_prefixes = tuple(
        tuple(card.id for card in observation.processing) for observation in responder.observations
    )
    effect_ids = (outcome.effects[0].id, *(item.effect.id for item in outcome.nullifications))
    actual_targets = tuple(item.effect.target_effect for item in outcome.nullifications)
    effect_links_valid = actual_targets == effect_ids[: len(outcome.nullifications)]
    for decision, (_player, action) in zip(decisions, script, strict=True):
        assert decision.accepted
        if action is None:
            assert decision.selected == Selection("none")
        else:
            assert decision.selected != Selection("none")
    pending = sum(
        int(rules.context.card_uses.is_pending(effect))
        for effect in (outcome.effects[0], *(item.effect for item in outcome.nullifications))
    )
    observation = NullificationChainObservation(
        base_card=insight,
        committed_chain=committed_chain,
        effectiveness=tuple(item.effective for item in outcome.nullifications),
        effect_links_valid=effect_links_valid,
        status=outcome.status.value,
        discard=state.cards_in(DISCARD),
        drawn=outcome.drawn,
        initial_deck=initial_deck,
        processing=state.cards_in(PROCESSING),
        observed_processing_prefixes=observed_prefixes,
        expected_processing_prefixes=tuple(expected_prefixes),
        pending_effects=pending,
    )
    assert state.invariant_violations() == []
    assert responder.script == []
    return observation


def test_production_nullification_chains_match_independent_parity_and_lifo_oracle() -> None:
    one = _run_chain(
        hands={1: (INSIGHT,), 2: (NULLIFY,)},
        actions=((2, NULLIFY),),
    )
    assert _chain_violations(one) == set()
    two = _run_chain(
        hands={1: (INSIGHT,), 2: (NULLIFY,), 3: (NULLIFY,)},
        actions=((2, NULLIFY), (3, NULLIFY)),
    )
    assert _chain_violations(two) == set()
    three = _run_chain(
        hands={1: (INSIGHT, NULLIFY), 2: (NULLIFY,), 3: (NULLIFY,)},
        actions=((1, None), (2, NULLIFY), (1, NULLIFY), (3, NULLIFY)),
    )
    assert _chain_violations(three) == set()


def _valid_chain_observation() -> NullificationChainObservation:
    return NullificationChainObservation(
        base_card=CardId(10),
        committed_chain=(CardId(20), CardId(30), CardId(40)),
        effectiveness=(True, False, True),
        effect_links_valid=True,
        status=TrickUseStatus.NULLIFIED.value,
        discard=(CardId(40), CardId(30), CardId(20), CardId(10)),
        drawn=(),
        initial_deck=(CardId(1), CardId(2), CardId(3), CardId(4)),
        processing=(),
        observed_processing_prefixes=(
            (CardId(10),),
            (CardId(10),),
            (CardId(10), CardId(20)),
            (CardId(10), CardId(20), CardId(30)),
        ),
        expected_processing_prefixes=(
            (CardId(10),),
            (CardId(10),),
            (CardId(10), CardId(20)),
            (CardId(10), CardId(20), CardId(30)),
        ),
        pending_effects=0,
    )


def test_counterfactual_nullification_mutations_are_rejected_by_same_oracle() -> None:
    correct = _valid_chain_observation()
    assert _chain_violations(correct) == set()

    assert "N1" in _chain_violations(replace(correct, effectiveness=(True, True, True)))
    assert "N2" in _chain_violations(replace(correct, effect_links_valid=False))
    assert "N2" in _chain_violations(
        replace(
            correct,
            observed_processing_prefixes=((CardId(10),),) * 4,
        )
    )
    assert "N3" in _chain_violations(
        replace(
            correct,
            discard=(CardId(10), CardId(20), CardId(30), CardId(40)),
        )
    )
    assert "N3" in _chain_violations(replace(correct, processing=(CardId(10),)))
    assert "N4" in _chain_violations(replace(correct, drawn=(CardId(1), CardId(2)), status="drawn"))
    assert "N4" in _chain_violations(replace(correct, pending_effects=1))


def _test_nodes() -> set[str]:
    nodes: set[str] = set()
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                nodes.add(f"tests/{path.name}::{node.name}")
    return nodes


def test_nullification_chain_evidence_is_linked_and_admission_stays_blocked() -> None:
    data = json.loads(MAP_PATH.read_text(encoding="utf-8"))
    review = next(
        item for item in data["reviews"] if item["id"] == "review.nullification-chain-evidence"
    )
    assert review["obligation"] == "timing:nullification-and-invalidity"
    assert review["source_locator"].startswith(f"{data['baseline']} sn=117")
    verification = review["evidence_verification"]
    assert verification["test_module"] == "tests/test_s0_nullification_chain_evidence.py"
    assert {item["id"] for item in review["independent_expectations"]} == {
        "N1",
        "N2",
        "N3",
        "N4",
    }
    assert {item["id"] for item in review["counterfactual_mutations"]} == {
        "NM1",
        "NM2",
        "NM3",
        "NM4",
    }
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
    assert (report.required, report.covered) == (131, 0)
    assert verification["admission"] == {
        "status": "blocked",
        "formal_covered": False,
        "reason": (
            "ruleset remains candidate-not-locked; candidate obligation evidence "
            "does not change the 130-required/0-covered admission report"
        ),
    }
