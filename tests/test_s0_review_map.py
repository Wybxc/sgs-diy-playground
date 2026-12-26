"""Structural validation of the candidate shared-settlement review map."""

from __future__ import annotations

import ast
import importlib
import json
from pathlib import Path
from typing import Any

from sgs.experiment import evaluate_admission, load_candidate_catalog, load_ledger
from sgs.rules.standard_military import BASELINE

ROOT = Path(__file__).resolve().parents[1]
S0 = ROOT / "rulesets" / "standard-military" / "s0"
REVIEW_MAP = S0 / "review-map.candidate.json"
VALID_STATUSES = {
    "pass_narrow",
    "fixed_deviation",
    "deviation_open",
    "implementation_missing",
    "evidence_insufficient",
    "version_ambiguous",
}
REQUIRED_FRAMEWORK_STATUSES = {"pass_narrow", "fixed_deviation", "deviation_open"}


def _load_map() -> dict[str, Any]:
    data = json.loads(REVIEW_MAP.read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def _test_functions() -> set[str]:
    nodes: set[str] = set()
    for path in sorted((ROOT / "tests").glob("test_*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test_"):
                nodes.add(f"tests/{path.name}::{node.name}")
    return nodes


def _resolve_symbol(spec: str) -> None:
    assert ":" in spec, spec
    module_name, attribute = spec.split(":", 1)
    module = importlib.import_module(module_name)
    target: Any = module
    for part in attribute.split("."):
        assert hasattr(target, part), f"unknown review-map symbol {spec!r}"
        target = getattr(target, part)


def test_review_map_is_candidate_only_and_does_not_change_admission_gate() -> None:
    data = _load_map()
    assert data["schema"] == "sgs.s0.shared-settlement-review-map/1"
    assert data["status"] == "candidate-review-only"
    assert data["baseline"] == BASELINE == "bahamut-2018.3-16"
    assert data["ruleset"] == "standard-military"
    assert data["formal_admission"] is False
    assert data["coverage_gate_effect"] == "none"
    assert set(data["status_definitions"]) == VALID_STATUSES

    ledger_raw = json.loads((S0 / "coverage.candidate.json").read_text(encoding="utf-8"))
    assert ledger_raw["entries"] == []
    catalog = load_candidate_catalog(S0 / "manifest")
    ledger = load_ledger(S0 / "coverage.candidate.json")
    report = evaluate_admission(catalog, ledger)
    assert catalog.status == "candidate-not-locked"
    assert report.status == "blocked"
    assert (report.required, report.covered) == (131, 0)
    assert "RULESET_NOT_FROZEN" in {issue.code for issue in report.issues}


def test_review_map_covers_shared_candidate_obligations_with_real_evidence() -> None:
    data = _load_map()
    catalog = load_candidate_catalog(S0 / "manifest")
    requirement_ids = {requirement.id for requirement in catalog.requirements}
    required_shared = {
        "timing:turn-phases",
        "timing:delayed-trick-judgment",
        "timing:draw-and-deck-recycle",
        "timing:card-use-windows",
        "timing:inserted-and-multi-target",
        "timing:trigger-order",
        "timing:dynamic-skill-membership",
        "timing:damage-windows",
        "timing:dying-interruption",
        "timing:death-and-terminal",
        "timing:nullification-and-invalidity",
        "timing:attribute-and-linked-chain",
        "modifier:composition-and-conflict",
        "modifier:official-keys-and-scope",
        "counter:grant-instance-scope",
        "counter:turn-phase-lifecycle",
    }
    known_tests = _test_functions()
    seen_ids: set[str] = set()
    seen_obligations: set[str] = set()
    for review in data["reviews"]:
        review_id = review["id"]
        assert isinstance(review_id, str) and review_id not in seen_ids
        seen_ids.add(review_id)
        status = review["status"]
        assert status in VALID_STATUSES, (review_id, status)
        assert review["constraint"].strip() and review["note"].strip()
        assert review["source_locator"].strip()
        obligation = review["obligation"]
        if obligation is None:
            assert review.get("category") == "framework-invariant"
            assert status in REQUIRED_FRAMEWORK_STATUSES
            assert review["source_locator"].startswith("project ")
        else:
            assert obligation in requirement_ids, (review_id, obligation)
            seen_obligations.add(obligation)
            assert review["source_locator"].startswith("bahamut-2018.3-16 ")
        implementation = review["implementation"]
        evidence = review["evidence_tests"]
        assert implementation and evidence
        for spec in implementation:
            _resolve_symbol(spec)
        for node_id in evidence:
            assert node_id in known_tests, f"missing review-map test {node_id}"
        assert isinstance(review["remaining"], list)
    assert required_shared <= seen_obligations
    assert "mode:eight-player:death-consequences" in seen_obligations
