"""Reproducible inputs and coverage of an executed S0 conformance suite.

The gate can recompute the input hashes and required test selectors without
importing pytest, extension code, or the simulation engine. Only the developer
runner can observe the actual test phases. CI compares the fresh execution to
the checked-in record. Neither a matching hash nor a passing test establishes
that a rule interpretation is true.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

EVIDENCE_SCHEMA = "sgs.s0.rule-test-evidence/1"
EVIDENCE_FILENAME = "verified-tests.json"
SELECTOR = re.compile(r"tests/test_[a-zA-Z0-9_]+\.py::test_[a-zA-Z0-9_]+")


class EvidenceError(ValueError):
    """The repository's conformance evidence cannot be used."""


def digest(data: object) -> str:
    raw = json.dumps(data, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(raw.encode()).hexdigest()


def _tree(root: Path, paths: Iterable[Path]) -> str:
    files = {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in paths
    }
    if not files:
        raise EvidenceError(f"empty evidence input under {root}")
    return digest(files)


def rule_hash(root: Path) -> str:
    """Scope the executable rules independently of strategy/reporting edits."""

    return _tree(
        root,
        (
            path
            for name in (
                "generals",
                "src/sgs/engine",
                "src/sgs/effects",
                "src/sgs/rules",
                "src/sgs/contracts",
            )
            for path in (root / name).rglob("*.py")
        ),
    )


def input_hashes(root: Path, s0: Path) -> dict[str, str]:
    """Bind the whole implementation and helper trees, not just named functions.

    Frozen outputs and generated audit reports are deliberately excluded.
    They refer to the results of this run, never the other way round.
    """

    files = {
        name: _tree(root, (root / name).rglob("*.py")) for name in ("src/sgs", "generals", "tests")
    }
    files["audit"] = _tree(
        s0,
        [
            s0 / "obligation-audit.json",
            s0 / "review-map.candidate.json",
            *(p for p in (s0 / "manifest").glob("*.json") if p.name != "requirements.frozen.json"),
        ],
    )
    files["runner"] = _tree(
        root,
        [
            root / "experiments/verify_rule_evidence.py",
            root / "pyproject.toml",
            root / "uv.lock",
        ],
    )
    return files


def _selectors(value: object, label: str) -> list[str]:
    if (
        not isinstance(value, list)
        or not value
        or not all(isinstance(node, str) and SELECTOR.fullmatch(node) for node in value)
    ):
        raise EvidenceError(f"{label}: expected whole pytest functions in tests/")
    if len(set(value)) != len(value):
        raise EvidenceError(f"{label}: duplicate test reference")
    return value


@dataclass(frozen=True)
class RuleTestPlan:
    full: frozenset[str]
    supplementary: frozenset[str]

    @classmethod
    def from_inputs(cls, policy: Mapping[str, Any], reviews: Mapping[str, Any]) -> RuleTestPlan:
        obligations = policy.get("obligations")
        checks = reviews.get("reviews")
        if (
            not isinstance(obligations, dict)
            or not obligations
            or not isinstance(checks, list)
            or not checks
        ):
            raise EvidenceError("missing obligations or reviews")
        full: set[str] = set()
        extra: set[str] = set()
        for label, entry in obligations.items():
            if not isinstance(entry, dict):
                raise EvidenceError(f"invalid obligation {label}")
            full.update(_selectors(entry.get("full_duty_tests"), label))
        for review in checks:
            if not isinstance(review, dict):
                raise EvidenceError("invalid review")
            extra.update(_selectors(review.get("evidence_tests"), str(review.get("id"))))
        return cls(frozenset(full), frozenset(extra - full))

    @classmethod
    def load(cls, s0: Path) -> RuleTestPlan:
        return cls.from_inputs(
            json.loads((s0 / "obligation-audit.json").read_text(encoding="utf-8")),
            json.loads((s0 / "review-map.candidate.json").read_text(encoding="utf-8")),
        )

    @property
    def required(self) -> frozenset[str]:
        return self.full | self.supplementary

    def selected(self, collected: Iterable[str]) -> list[str]:
        names = self.required
        found: set[str] = set()
        cases: set[str] = set()
        for case in collected:
            if not isinstance(case, str):
                raise EvidenceError("expected a pytest node id")
            name, bracket, tail = case.partition("[")
            if name not in names:
                continue
            if bracket and not tail.endswith("]"):
                raise EvidenceError(f"malformed parameter id: {case}")
            if case in cases:
                raise EvidenceError(f"duplicate case: {case}")
            cases.add(case)
            found.add(name)
        missing = sorted(names - found)
        if missing:
            raise EvidenceError(f"{len(missing)} uncollected test(s), starting with {missing[0]}")
        return sorted(cases)

    def record(self, passed: Iterable[str], inputs: dict[str, str]) -> dict[str, Any]:
        cases = self.selected(passed)
        full_cases = sum(case.partition("[")[0] in self.full for case in cases)
        return {
            "schema": EVIDENCE_SCHEMA,
            "inputs": inputs,
            "full_duty": {"functions": len(self.full), "cases": full_cases},
            "additional_review": {
                "functions": len(self.supplementary),
                "cases": len(cases) - full_cases,
            },
            "required_phases": ["setup", "call", "teardown"],
            "passed": cases,
        }

    def validate(self, raw: object, inputs: dict[str, str]) -> None:
        if not isinstance(raw, dict) or not isinstance(raw.get("passed"), list):
            raise EvidenceError("missing verified test results")
        if raw.get("inputs") != inputs:
            raise EvidenceError("test evidence no longer matches the source inputs")
        if digest(raw) != digest(self.record(raw["passed"], inputs)):
            raise EvidenceError("test evidence has inconsistent schema, selectors or counts")


def checked_bindings(
    policy: dict[str, Any],
    required_ids: set[str],
) -> dict[str, tuple[tuple[str, ...], tuple[str, ...]]]:
    """Read complete, source-confirmed bindings without executing the package."""

    entries = policy.get("obligations")
    interpretations = policy.get("interpretations")
    if (
        not isinstance(entries, dict)
        or set(entries) != required_ids
        or not isinstance(interpretations, dict)
    ):
        raise EvidenceError("audit obligations do not match the frozen catalog")
    result: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {}
    for key, entry in entries.items():
        if not isinstance(entry, dict):
            raise EvidenceError(f"invalid audit obligation {key}")
        refs = entry.get("interpretation_refs")
        baseline = entry.get("baseline")
        work = entry.get("production")
        if (
            entry.get("spec_complete") is not True
            or not isinstance(baseline, dict)
            or baseline.get("status") != "confirmed"
            or not baseline.get("conditions")
            or not isinstance(refs, list)
            or not refs
            or any(
                not isinstance(ref, str)
                or not isinstance(interpretations.get(ref), dict)
                or interpretations[ref].get("status") != "confirmed"
                for ref in refs
            )
            or not isinstance(work, dict)
            or work.get("status") != "complete"
            or work.get("remaining") != []
            or not isinstance(entry.get("oracle"), str)
            or not entry["oracle"].strip()
        ):
            raise EvidenceError(f"{key} is not an audited complete obligation")
        paths = work.get("paths")
        if (
            not isinstance(paths, list)
            or not paths
            or any(not isinstance(p, str) or not p.strip() for p in paths)
            or len(paths) != len(set(paths))
        ):
            raise EvidenceError(f"{key} needs unique production references")
        result[key] = (tuple(paths), tuple(_selectors(entry.get("full_duty_tests"), key)))
    return result
